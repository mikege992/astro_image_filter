# -*- coding: utf-8 -*-
"""Siril 脚本（.ssf）生成器 —— 把「一串命令」写成 siril 认得的脚本文件。

职责（只做一件事）
------------------
拼 `.ssf` 文本、写文件、必要时清理。
**它不知道节点是什么、也不启动任何进程**（那是 `workflow_engine` / `siril_runner`）。

为什么是「每个节点一份脚本」而不是「全流程一份」
------------------------------------------------
用户口径：**单个节点要调 siril 就单独生成一份、单独执行一次**；全流程打包只负责
把节点**串联**起来（决定先后顺序、把上一个的输出喂给下一个），不是把所有命令
塞进同一个文件。理由：
1. 一个节点出错时，日志天然是"这个节点 + 它的脚本"，定位到具体脚本只要一眼；
2. 单节点可重跑——改了「拉伸」的参数，不必把前面的加载、校准全部重算；
3. 节点产物必须落盘（下一个节点要读），所以本来就无法回避多次启动的这一层开销；
4. 每个节点能各用各的工作目录与参数，不受同一个脚本的全局状态干扰。

与「全流程一份」相比多出的代价是**多次进程启动**（每次约几十到几百毫秒）。
对天文后期这种"一张图跑几秒到几分钟"的场景，这点启动开销可以忽略。

.ssf 语法要点（siril 官方脚本格式）
-----------------------------------
    requires 1.2.0            # 最低 siril 版本，不满足直接拒绝执行
    cd "D:/work"              # 切工作目录（路径要引号）
    load "a.fit"              # 载入
    autostretch -linked       # 一条命令一行
    save "b.fit"              # 保存

规则：
- **一行一条命令**，行内以 `#` 开头是注释；
- 路径含空格 / 中文 / 反斜杠时必须加引号，且**反斜杠要转成正斜杠**——
  siril 在 Windows 上也接受 `/`，但会被反斜杠转义坑到（`\t` 被当成制表符）；
- `requires` 必放第一行（siril 会先校验版本，避免用错版本跑出奇怪结果）；
- 脚本文件用 **UTF-8 无 BOM + CRLF** 保存：siril 在 Windows 上对 CRLF 更稳，
  而带 BOM 会让第一行 `requires` 识别失败（这是社区里常见的坑）。

与其它文件的关系
----------------
- 被 `engine/workflow_engine.py` 调用（每个「要调 siril」的节点调一次）；
- 生成的脚本路径由 `data/temp_manager.py` 分配；
- 脚本内容由各节点自己提供（`NodeSpec` / 节点实现里的命令列表）。
"""

import os

# 最低 siril 版本要求（写进 requires 第一行）。
# 选 1.2.0 的理由：该版本起 `requires` 指令与脚本引擎行为稳定，
# 且覆盖了本项目要用的 autostretch / plate solve 等命令。
SIRIL_MIN_VERSION = "1.2.0"

# 脚本换行：CRLF（Windows 上 siril 最稳；Linux/macOS 的 siril 也接受）
LINE_ENDING = "\r\n"

# 脚本扩展名
SSF_EXT = ".ssf"


class SsfError(Exception):
    """脚本生成期的错误（命令为空、路径非法等）。"""


def quote(path):
    """把路径转成 siril 脚本里安全的写法：正斜杠 + 双引号包裹。

    为什么必须做两件事：
    1. 反斜杠 → 正斜杠：`C:\\temp\\a.fit` 里的 `\\t` 会被 siril 的转义逻辑
       当成制表符，路径直接失效（Windows 用户最容易踩的坑）；
    2. 加引号：路径含空格（"Program Files"）或中文时不加引号会被切成两段参数。

    引号内的双引号本身按 siril 习惯用反斜杠转义。
    """
    s = str(path or "").replace("\\", "/")
    s = s.replace('"', '\\"')
    return '"%s"' % s


def make_command(name, *args):
    """拼一条命令。

    参数若是字符串且**看起来像路径**就自动加引号；数字 / 布尔 / 已经是
    带引号的字符串原样输出。判断"像路径"的口径：含 `/` 或 `\\`，
    或结尾是已知图像扩展名。
    """
    parts = [str(name)]
    for a in args:
        if a is None:
            continue
        if isinstance(a, bool):
            parts.append("1" if a else "0")
        elif isinstance(a, (int, float)):
            parts.append(("%g" % a) if isinstance(a, float) else str(a))
        else:
            s = str(a)
            if s.startswith('"') and s.endswith('"'):
                parts.append(s)
            elif _looks_like_path(s):
                parts.append(quote(s))
            else:
                parts.append(s)
    return " ".join(parts)


def _looks_like_path(s):
    """粗判一个字符串是不是路径（用于决定要不要加引号）。"""
    if "/" in s or "\\" in s:
        return True
    low = s.lower()
    for ext in (".fit", ".fits", ".fts", ".tif", ".tiff", ".png", ".jpg", ".jpeg"):
        if low.endswith(ext):
            return True
    return False


def build(commands, work_dir=None, requires=SIRIL_MIN_VERSION,
          header=None):
    """"把命令列表拼成一份完整的 `.ssf` 文本。

    Args:
        commands: 命令列表。元素可以是
            - 字符串：原样作为一行（调用方自己保证格式）；
            - `(名称, 参数...)` 元组：走 `make_command()` 自动加引号；
            - None / 空串：忽略（方便节点按条件拼接）。
        work_dir: 若非空，插入一行 `cd "..."`（让脚本里所有相对路径都相对它）。
        requires: 版本要求；传 None / 空串则不写 requires 行。
        header: 额外的注释行列表（会以 `#` 开头写进脚本顶部）。

    Returns:
        完整的脚本文本（含末尾换行）。

    为什么 commands 允许混合"字符串"和"元组"：有些命令的参数是**运行时才拼**的
    复杂表达式，硬套 `make_command` 反而绕；给调用方留一个直写字符串的口子。
    """
    lines = []

    # 注释头：写清"这是谁生成的、属于哪个节点"，方便人肉排查
    lines.append("# 由 AstroImageFilter 画布模块自动生成")
    lines.append("# 本文件请勿手工编辑——每次执行都会覆盖")
    for h in (header or []):
        lines.append("# " + str(h).strip())
    lines.append("")

    if requires:
        lines.append("requires %s" % requires)
    if work_dir:
        lines.append("cd %s" % quote(work_dir))
    if requires or work_dir:
        lines.append("")

    n_cmd = 0
    for c in commands:
        if c is None:
            continue
        if isinstance(c, str):
            s = c.strip()
            if not s:
                continue
            lines.append(s)
        else:
            parts = list(c)
            if not parts:
                continue
            lines.append(make_command(parts[0], *parts[1:]))
        n_cmd += 1

    if n_cmd == 0:
        raise SsfError("脚本里一条命令都没有（节点的命令列表是空的）")

    lines.append("")
    # 收尾注释：告诉用户这次执行产物在哪，便于核对
    lines.append("# ---- 脚本结束 ----")

    return LINE_ENDING.join(lines) + LINE_ENDING


def write(path, commands, work_dir=None, requires=SIRIL_MIN_VERSION,
          header=None, encoding="utf-8"):
    """生成并写入 `.ssf` 文件，返回文件路径。

    编码固定 **UTF-8 无 BOM**：siril 把 BOM 当成命令内容的一部分，
    会让第一行 `requires` 解析失败（实测报 "unknown command"）。
    Python 的 `"utf-8"` 就是无 BOM；**绝不要用 `"utf-8-sig"`**。
    """
    text = build(commands, work_dir=work_dir, requires=requires, header=header)
    d = os.path.dirname(os.path.abspath(path))
    if d:
        try:
            os.makedirs(d, exist_ok=True)
        except OSError:
            pass
    with open(path, "w", encoding=encoding, newline="") as f:
        f.write(text)
    return path


def read(path, encoding="utf-8"):
    """读回脚本内容（供界面「查看脚本」按钮 / 失败时贴日志用）。"""
    with open(path, "r", encoding=encoding, errors="replace") as f:
        return f.read()


def preview(commands, work_dir=None, requires=SIRIL_MIN_VERSION, header=None):
    """只拼文本不写文件（界面预览用）。"""
    return build(commands, work_dir=work_dir, requires=requires, header=header)
