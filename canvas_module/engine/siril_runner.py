# -*- coding: utf-8 -*-
"""siril-cli 进程封装 —— 启动、读输出、判定成功、支持取消。

职责（只做一件事）
------------------
把「一份 .ssf 脚本」变成「一次子进程调用」，并把输出按行吐回来。
**它不知道节点、不做拓扑排序、不生成脚本**。

为什么用 `subprocess.Popen` 而不是 `subprocess.run`
---------------------------------------------------
`siril` 处理一张图要几秒到几分钟，`run()` 会把整个过程堵死、界面直接假死。
`Popen` 可以**逐行读输出**：界面能实时看到进度日志，用户能中途取消，
节点状态也能从"执行中"平滑过渡到"完成"。这是本文件存在的唯一理由。

为什么把 stdout 和 stderr 合并
------------------------------
siril 的进度信息（`Reading...` / `Processing...`）走 stdout，
错误信息走 stderr，而两条流的内容**按时间先后交错才读得懂**。
分开读会得到两份时序错乱的日志。合并成一个管道（`stderr=STDOUT`）
是唯一能得到正确顺序的做法。

为什么读输出要另开一条流
------------------------
`Popen` 的 stdout 是**阻塞**的：siril 不换行，`readline()` 就一直等。
所以真正的执行放在**工作线程**里（`WorkflowEngine` 那条线程），
本模块只提供 `iter_lines()` 这个逐行迭代器，由调用方决定在哪个线程跑。
本模块**自己不起线程**——那样调用方就无法控制取消时机了。

为什么判定成功要同时看返回码和关键字
------------------------------------
siril 在部分错误下仍返回 0（例如脚本里的命令名拼错，它只是打印一句
提示然后继续）。只信返回码会**把失败当成功**，流水线继续用坏数据往下跑，
最后在很远的节点报一个莫名其妙的错。所以这里额外扫一遍输出里的
错误关键字（`Error` / `cannot` / `failed` / `No such file`），
两者都是"成功"才判定成功。

与其它文件的关系
----------------
- 被 `engine/workflow_engine.py` 调用（每个要调 siril 的节点调一次）；
- 脚本由 `engine/ssf_generator.py` 生成；
- 路径配置从主程序设置页读（当前阶段从 `ENGINE` 配置节读，读不到就明确报错）。
"""

import os
import re
import shutil
import subprocess
import sys
import threading

# 找不到 siril 时的报错文案（界面直接显示，所以写给用户看，不写术语）
MSG_NO_PATH = ("没有配置 siril-cli 的路径，无法执行。"
               "请到「设置」里填写 siril-cli 的位置。")
MSG_NO_FILE = "配置的 siril-cli 路径不存在：%s"

# 输出里的错误关键字（大小写不敏感）。命中即认为这一步失败了，
# 即使进程返回码是 0 —— 见模块文档"为什么判定成功要同时看返回码和关键字"。
ERROR_KEYWORDS = (
    "error", "cannot ", "can't ", "failed", "failure",
    "no such file", "not found", "unable to", "invalid",
    "aborting", "fatal",
)

# 这些关键字虽然含上面的词，但其实是**正常**输出（避免误判成失败）。
# 例：siril 会打印 "0 errors" 或 "no error" 作为正常结束语。
#
# ⚠️ 白名单只放**整句**，绝不放宽 "error" 本身 —— 放宽一个词，真错误就再也
# 报不出来了。每加一条都要能说清"这句话不可能出现在真错误里"。
ERROR_WHITELIST = (
    "0 error", "no error", "errors: 0", "no such keyword",
    # pcc 每帧都会打一行星点统计：
    #   `Distribution of errors: 1588 没有错误, 1572 不在区域, 49 内半径太小…`
    # 这里数的是「各类星点为什么被排除」，跟成败毫无关系。
    # v0.9.44 实测：28 帧 pcc 全部成功，就因这一行被判成「脚本报错（返回码 0）」，
    # 运行条报红、产物也不进账本，用户以为整批白跑了。
    "distribution of errors",
)


def _looks_like_error(line):
    """判断一行输出是不是错误行（先过白名单，再查关键字）。"""
    low = line.lower()
    for w in ERROR_WHITELIST:
        if w in low:
            return False
    return any(k in low for k in ERROR_KEYWORDS)


# --------------------------------------------------------------------------- #
# 输出精简（v0.9.24）
# --------------------------------------------------------------------------- #
# 用户口径（2026-10-10）：「日志里的消息有点太复杂了，精简一些」。
#
# siril 每跑一次会刷 25~56 行，绝大多数是**跑腿话**：启动横幅、支持的文件
# 类型、色彩管理、`正在运行命令：xxx`、进度百分比、退出前的 `closing pipes`…
# 真正有用的就几行（解算结果、保存了哪个文件、失败原因），埋在里面反而看不见。
#
# 这里的做法是**拉黑**（不是白名单）：只掐掉确知无用的行，其余（包括所有
# 错误与警告）一律照旧显示 —— 用了白名单，siril 一旦改了措辞，新出现的
# 重要信息就会被静默吞掉，那种错最难查。
#
# ⚠️ **只影响"显示"**：判定成败（`judge()`）与失败时贴给用户的诊断信息
# 用的都是**未经过滤的原始行**，所以精简不会让任何错误逃掉。
_ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")      # 终端控制序列
# 只剩控制串的残行：`[A[2KT`（光标上移 / 清行 + 一个残留字母）。
# 允许末尾挂**一个**字母 —— siril 的进度刷新会吐出这种东西。
_CTRL_ONLY_RE = re.compile(r"^(?:\[[0-9;?]*[A-Za-z])*[A-Za-z]?$")

NOISE_HINTS = (
    "welcome to siril",                    # 启动横幅
    "支持的文件类型",
    "设置当前工作目录",                     # 引擎已用 -d 指定，日志里刷 2~3 次
    "并行计算已启用",
    "启用色彩管理",
    "支持 jpeg icc",
    "正在运行命令：",                       # 命令回显（引擎自己已打印 `| cmd`）
    "running command ",
    "恭喜！此脚本在当前版本的",              # requires 校验通过
    "脚本执行成功完成",
    "closing pipes",
    "正在准备python虚拟环境",
    "正在检查 python 模块是否是最新的",
    "python模块已是最新",
    "hdu 1: type=",
    "总执行时间",                          # 与引擎自己报的"完成（N 秒）"重复
)


def clean_line(line):
    """去掉终端控制字符与首尾空白，返回可读文本（可能为空串）。"""
    s = _ANSI_RE.sub("", str(line if line is not None else ""))
    # 丢掉除制表符以外的控制字符（siril 的进度条会吐 \r 之类）
    s = "".join(ch for ch in s if ch == "\t" or ch >= " ")
    return s.strip()


def is_noise_line(line):
    """这行是不是"跑腿话"（该从界面日志里过滤掉）。"""
    s = clean_line(line)
    if len(s) < 2:                           # 空行 / 只剩一个字符的控制残渣
        return True
    if _CTRL_ONLY_RE.match(s):
        return True
    low = s.lower()
    if low.startswith("progress:"):          # 进度条（引擎有自己的进度）
        return True
    if s.startswith("#"):                    # 脚本注释被 siril 回显
        return True
    return any(h in low for h in NOISE_HINTS)


def display_line(line):
    """一行 siril 输出 → 给人看的文本；该过滤的返回 None。

    调用方（`workflow_engine._run_external`）拿它决定要不要往界面日志里推。
    """
    if is_noise_line(line):
        return None
    return clean_line(line)


def display_lines(lines):
    """批量版（自检 / 离线分析用）。"""
    out = []
    for ln in lines or ():
        s = display_line(ln)
        if s is not None:
            out.append(s)
    return out


class SirilNotFound(Exception):
    """siril-cli 未配置 / 路径不存在。"""


class RunResult(object):
    """一次子进程执行的结果（纯数据）。"""

    __slots__ = ("returncode", "lines", "ok", "message", "script", "cancelled")

    def __init__(self, returncode=-1, lines=None, ok=False, message="",
                 script="", cancelled=False):
        self.returncode = returncode
        self.lines = list(lines or [])
        self.ok = bool(ok)
        self.message = message
        self.script = script
        self.cancelled = bool(cancelled)

    def tail(self, n=20):
        """取最后 n 行输出（失败时贴给用户看，比贴全部日志有用）。"""
        return self.lines[-n:]

    def error_lines(self, limit=10):
        """挑出像错误的那些行，最多 limit 行。"""
        out = [ln for ln in self.lines if _looks_like_error(ln)]
        return out[-limit:]

    def __repr__(self):
        return ("RunResult(ok=%s, rc=%s, lines=%d)"
                % (self.ok, self.returncode, len(self.lines)))


# --------------------------------------------------------------------------- #
# 路径解析
# --------------------------------------------------------------------------- #
def find_siril_cli(explicit=None):
    """找出 siril-cli 可执行文件的路径。

    查找顺序（先明确、后猜测）：
        1. `explicit` 参数（界面设置项的值）—— **一旦给了就以它为准**，
           即使它不存在也**不再回退**到自动查找。理由：用户明确指定了路径后，
           如果那个路径坏了我们却悄悄用了另一个 siril，用户会拿到
           "我明明改成了 A，怎么跑的还是 B"这种极难排查的行为；
        2. 环境变量 `SIRIL_CLI`（方便命令行 / 自检脚本临时指定）；
        3. PATH 里找 `siril-cli` / `siril`（用户可能已加进系统 PATH）；
        4. 常见安装位置（Windows 的 Program Files、macOS 的 app 包、
           Linux 的 /usr/bin）扫一遍。

    找到就返回绝对路径；都找不到返回 None（**不抛异常**）——调用方要能用
    "找到了吗"来决定是执行还是提示用户去配置，不该用异常控制流程。
    """
    # 1) 显式指定：权威，不做任何猜测与回退
    if explicit:
        p = str(explicit)
        try:
            if os.path.isfile(p) and os.access(p, os.X_OK):
                return os.path.abspath(p)
        except OSError:
            pass
        return None

    cand = []

    env = os.environ.get("SIRIL_CLI")
    if env:
        cand.append(env)

    for exe in ("siril-cli", "siril-cli.exe", "siril", "siril.exe"):
        w = shutil.which(exe)
        if w:
            cand.append(w)

    # Windows 常见安装位置（只做低成本的目录探测，不做全盘搜索）
    if sys.platform == "win32":
        pf = os.environ.get("ProgramFiles", r"C:\Program Files")
        pfx86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
        for base in (pf, pfx86):
            for sub in ("Siril", os.path.join("Siril", "bin")):
                for exe in ("siril-cli.exe", "siril.exe"):
                    cand.append(os.path.join(base, sub, exe))
    else:
        for p in ("/usr/bin/siril-cli", "/usr/local/bin/siril-cli",
                  "/Applications/Siril.app/Contents/MacOS/siril-cli"):
            cand.append(p)

    for c in cand:
        try:
            if c and os.path.isfile(c) and os.access(c, os.X_OK):
                return os.path.abspath(c)
        except OSError:
            continue
    return None


def require_siril_cli(explicit=None):
    """同 `find_siril_cli`，但找不到就抛 `SirilNotFound`（给必须执行的场合用）。"""
    p = find_siril_cli(explicit)
    if not p:
        if explicit:
            raise SirilNotFound(MSG_NO_FILE % explicit)
        raise SirilNotFound(MSG_NO_PATH)
    return p


def build_argv(exe, script_path, extra=()):
    """拼出命令行参数。

    siril-cli 的脚本执行开关是 `-s`（script）。
    参数用**列表**形式传给 Popen，不拼成一整串字符串——
    否则路径里的空格会被 shell 拆开（Windows 尤其容易踩）。
    """
    return [str(exe), "-s", str(script_path)] + [str(x) for x in (extra or ())]


def build_argv_for_dir(exe, script_path, work_dir, extra=()):
    """同 `build_argv`，但**显式带上 `-d <工作目录>`**。

    为什么需要它（v0.9.12）：
        siril **自己**会把"上次用的工作目录"记进配置，下次启动先跳过去
        （日志里那句 `Setting CWD to '...'`）。即使我们用 `cwd=` 把**进程**
        的工作目录设对了，siril 启动时仍会先恢复它记忆里的旧目录 ——
        日志上看着像"跑的是别的项目"，容易误会。

    加 `-d` 后：siril 启动即切到本次工作目录，`Setting CWD to ...` 打印的
    就是**本次素材目录**，不再指向别的项目。

    ⚠️ 这是**临时改**：只对这一次进程生效，**不写** siril 的记忆配置。
    ⚠️ `-d` 必须排在 `-s` **前面**（siril 先定目录、再执行脚本；脚本里的
       相对路径是按工作目录解析的）。
    """
    argv = [str(exe)]
    if work_dir:
        argv += ["-d", str(work_dir)]
    argv += ["-s", str(script_path)]
    return argv + [str(x) for x in (extra or ())]


# --------------------------------------------------------------------------- #
# 执行
# --------------------------------------------------------------------------- #
def popen(exe, script_path, extra=(), cwd=None, env=None, work_dir=None):
    """启动 siril 进程，返回 `subprocess.Popen`。

    调用方拿到它之后用 `iter_lines()` 读输出、用 `wait()` 收返回码。
    这里**不做任何等待**——等待是调用方（工作线程）的事。

    Args:
        work_dir: 可选。给了就**额外**带上 `-d <work_dir>`（见 `build_argv_for_dir`），
            让 siril 启动即切到该目录，避免它先跳回自己记忆的旧目录
            （日志里的 `Setting CWD to ...` 就不再指别处）。
            **临时生效、不写 siril 配置**。
    """
    if work_dir:
        argv = build_argv_for_dir(exe, script_path, work_dir, extra)
    else:
        argv = build_argv(exe, script_path, extra)
    kw = dict(
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,     # 合并两条流，保证日志时序正确
        stdin=subprocess.DEVNULL,     # siril 偶尔会等输入，直接断掉免得卡死
        cwd=cwd or work_dir or os.path.dirname(os.path.abspath(script_path)) or None,
        env=env,
        bufsize=1,                    # 行缓冲：配合逐行读，日志实时刷新
        universal_newlines=True,      # 文本模式（自动按平台解码）
        encoding="utf-8",
        errors="replace",             # 输出里有非 UTF-8 字节时不要炸
    )
    if sys.platform == "win32":
        # 不弹黑框（这是 GUI 程序，弹出一堆 cmd 窗口很吓人）
        si = subprocess.STARTUPINFO()
        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        try:
            si.wShowWindow = subprocess.SW_HIDE
        except AttributeError:
            pass
        kw["startupinfo"] = si
        kw["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return subprocess.Popen(argv, **kw)


def iter_lines(proc, cancel_event=None):
    """逐行迭代子进程输出（生成器）。

    Args:
        proc: `Popen` 对象。
        cancel_event: 可选 `threading.Event`；被 set 时立刻停止迭代
            （用于"用户点了停止"）。**注意**：这里只停止读，不杀进程，
            杀进程由调用方 `terminate()`。

    Yields:
        去掉行尾换行的字符串。空行也照常吐出（保留日志的呼吸感）。

    为什么用生成器而不是"读完再返回列表"：天文处理动辄几分钟，
    界面要**边跑边显示日志**，必须一个字符一个字符地往前推。
    """
    if proc is None or proc.stdout is None:
        return
    try:
        for raw in proc.stdout:
            if cancel_event is not None and cancel_event.is_set():
                return
            yield raw.rstrip("\r\n")
    except (OSError, ValueError):
        # 进程被杀时管道会断，这是预期内的，不该冒泡成崩溃
        return


def terminate(proc, timeout=5.0):
    """尽力结束一个子进程（先温和后强硬），返回它最终的返回码。

    为什么先 `terminate` 再 `kill`：siril 收到终止信号时有机会收尾
    （关文件、清临时目录），直接 `kill` 可能留下半个文件。
    5 秒还不退就强杀——不能为了优雅把界面卡住。
    """
    if proc is None:
        return -1
    try:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                proc.kill()
                try:
                    proc.wait(timeout=timeout)
                except subprocess.TimeoutExpired:
                    pass
        return proc.returncode if proc.returncode is not None else -1
    except OSError:
        return -1


def run_script(exe, script_path, extra=(), on_line=None, cancel_event=None,
               cwd=None, env=None, timeout=None, collect=True):
    """一步到位地跑完一份脚本（**同步、阻塞**）。

    给"不需要实时日志"的场合用（例如自检脚本、命令行工具）。
    GUI 里请用 `popen()` + `iter_lines()`，否则界面会假死。

    Args:
        on_line: 每读一行的回调 `fn(line)`；可在里面更新界面。
        cancel_event: 传 `threading.Event` 可中断。
        timeout: 秒；超时则杀进程并按失败处理。
        collect: 是否把输出收进 `RunResult.lines`（长日志可设 False 省内存）。

    Returns:
        `RunResult`
    """
    try:
        proc = popen(exe, script_path, extra=extra, cwd=cwd, env=env)
    except OSError as e:
        return RunResult(-1, [], False, "启动 siril 失败：%s" % e,
                         script=script_path)

    lines = []
    timer = None
    timed_out = threading.Event()

    if timeout and timeout > 0:
        def _on_timeout():
            timed_out.set()
            terminate(proc)
        timer = threading.Timer(float(timeout), _on_timeout)
        timer.daemon = True
        timer.start()

    cancelled = False
    try:
        for line in iter_lines(proc, cancel_event=cancel_event):
            if collect:
                lines.append(line)
            if on_line is not None:
                try:
                    on_line(line)
                except Exception:
                    pass          # 回调里出错不该打断执行
        if cancel_event is not None and cancel_event.is_set():
            cancelled = True
            terminate(proc)
    finally:
        if timer is not None:
            timer.cancel()

    rc = proc.poll()
    if rc is None:
        rc = terminate(proc)

    if cancelled:
        return RunResult(rc, lines, False, "已取消", script=script_path,
                         cancelled=True)
    if timed_out.is_set():
        return RunResult(rc, lines, False, "执行超时（%s 秒）" % timeout,
                         script=script_path)

    return judge(rc, lines, script=script_path)


def judge(returncode, lines, script=""):
    """根据返回码 + 输出内容判定成功与否，组装 `RunResult`。

    判定规则（**两个条件都满足才算成功**）：
        1. 返回码 == 0；
        2. 输出里没有错误关键字（见 `ERROR_KEYWORDS`）。

    为什么要第 2 条：siril 对部分错误（命令名拼错、文件读不到但没崩）
    仍然返回 0，只信返回码会把失败当成功，坏数据继续往下流。
    """
    lines = list(lines or [])
    errs = [ln for ln in lines if _looks_like_error(ln)]

    if returncode != 0:
        msg = "siril 退出码 %s" % returncode
        if errs:
            msg += "：" + errs[-1].strip()
        return RunResult(returncode, lines, False, msg, script=script)

    if errs:
        # 返回码 0 但输出有错误 → 按失败处理，把最后一条错误当说明
        return RunResult(returncode, lines, False,
                         "脚本报错（返回码 0）：" + errs[-1].strip(),
                         script=script)

    return RunResult(0, lines, True, "完成", script=script)


def version(exe):
    """取 siril 版本号（形如 "1.2.0"）；失败返回空串。

    用于执行前的版本校验：脚本里写了 `requires 1.2.0`，
    本地版本太低会被 siril 拒绝——与其等着它报错，
    不如**先问一句**，给用户一句人话提示。
    """
    try:
        out = subprocess.run([str(exe), "--version"],
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             timeout=10, universal_newlines=True,
                             encoding="utf-8", errors="replace")
        txt = out.stdout or ""
    except (OSError, subprocess.SubprocessError):
        return ""
    # siril 的版本行形如 "siril 1.2.0" 或 "siril-cli 1.2.0-rc1"
    for token in txt.replace("-", " ").split():
        head = token.split("+")[0]
        bits = head.split(".")
        if len(bits) >= 2 and bits[0].isdigit() and bits[1].isdigit():
            # 只保留 主.次.修订 三段（siril 可能带 -rc1 之类的后缀）
            keep = []
            for b in head.split("."):
                if b.isdigit():
                    keep.append(b)
                else:
                    break
            if keep:
                while len(keep) < 3:
                    keep.append("0")
                return ".".join(keep[:3])
    return ""


def version_tuple(v):
    """把 "1.2.0" 变成 (1, 2, 0)，便于比较大小。"""
    out = []
    for part in str(v or "").split("."):
        digits = ""
        for ch in part:
            if ch.isdigit():
                digits += ch
            else:
                break
        out.append(int(digits) if digits else 0)
    while len(out) < 3:
        out.append(0)
    return tuple(out[:3])


def check_version(exe, minimum):
    """检查本地 siril 是否满足最低版本。返回 (是否满足, 本地版本字符串)。

    拿不到版本号时返回 `(True, "")` —— **宁可放行**：可能是版本输出格式变了，
    直接拦下会让用户完全无法执行。真跑不了时 siri 自己会报错。
    """
    v = version(exe)
    if not v:
        return True, ""
    return version_tuple(v) >= version_tuple(minimum), v
