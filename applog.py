# -*- coding: utf-8 -*-
"""applog —— 本项目**唯一**的日志出口（v3.0.70 新增）。

## 为什么单独一个模块

日志天然是「横切关注点」：GUI、流水线、引擎、数据层都想写它。如果放任各处
自己 open/写文件，就会变成第 5 种、第 6 种写法（本项目已有 `sig_log.emit` /
`log()` 回调 / `print` / `_write_error_log` / `_append_log` 五种），格式不统一、
留存策略各说各话。所以这里把**所有**与日志有关的决策一次收齐：

  · 放在哪个目录、叫什么名字、保留几份、超过多大怎么处理
  · 一行日志长什么样、时间戳怎么打
  · 崩溃兜底怎么装
  · 写盘失败怎么办

调用方只需要：`applog.open_run(...)` → 把已有的日志信号挂上去 →
`applog.finish(...)`。**调用方不写一行与格式/路径有关的代码。**

## 本模块的硬约束（改动时请守住）

1. **只用标准库**。禁止 import PySide6 / qfluentwidgets / 本项目任何模块
   —— 否则引擎（`astro_stack`）与数据层（`project_model`）将无法使用它，
   而且会引入循环依赖。
2. **任何函数都不许向外抛异常**。日志失败绝不能影响业务：写不进去就静默降级
   （退到 stderr）。所有公开函数都自带 try/except 兜底。
3. **不在文件头和日志里出现 `# -*- coding` 以外的敏感信息**；路径原样记录，
   方便用户直接复制定位。

## 三分类（与本项目其它部分的约定）

本模块实现其中的 ①②，③ 由数据层负责（`project_model` 的
`stack_result.json` / `screen_cache.json`）：

  ① **运行流水** run log —— 每次运行一份，跟着成品目录走。
       记「这次运行从开始到结束干了什么」：参数快照、起止时间、逐行过程、
       最后成没成。**出问题把这一份发出来就能定位**。→ `open_run()` / `RunLog`
  ② **错误与崩溃** error log —— 全局一份，长期滚动保留。
       记「程序自己出毛病了」：未捕获异常、崩溃现场、不该发生的内部错误。
       → `error()` / `install_crash_handler()`
  ③ **处理结果台账** ledger —— 跟项目走，由数据层维护（不在这里）。

三者边界：① 记正常流程走到哪一步；② 记程序出毛病；③ 记文件被怎么处置了。
`error.log` 与运行流水**故意分开**：前者要长期滚动、全局唯一，后者跟成品走、
可以随成品一起删。

## 与「报告导出」的区别（别再混淆）

筛选 CSV / 对齐报告 CSV 是**给人看的快照**，可从 ①③ 随时重新生成，不属于日志。
"""

from __future__ import annotations

import os
import re
import sys
import time
import threading
import traceback

# --------------------------------------------------------------------------- #
# 常量（想改口径只改这里）
# --------------------------------------------------------------------------- #

LOG_PREFIX = "log_"                 # 运行流水文件名前缀：log_<时间戳>_<类型>.txt
# 清理时**只认这个严格形状**（时间戳必须是 8 位日期 + 6 位时间）。这样用户自己
# 放在同目录下的 `log_笔记.txt` / `log.txt` 绝不会被误删 —— 只删本模块生成的。
RUN_NAME_RE = re.compile(r"^log_\d{8}_\d{6}_[^\\/:*?\"<>|\r\n]*\.txt$")
KEEP_RUNS = 20                      # 每个目录最多保留几份运行流水（超出删最旧）
MAX_RUN_BYTES = 8 * 1024 * 1024     # 单份运行流水上限，超了停止写入（防失控）
MAX_ERROR_BYTES = 2 * 1024 * 1024   # 全局错误日志上限，超了滚动成 error.log.1

APP_NAME = "AstroImageFilter"

_st_lock = threading.Lock()         # 写全局错误日志用
_cfg = {
    "config_dir": "",               # 权威配置目录（由 GUI 启动时注入）
    "app_version": "",              # 程序版本，写进运行流水头
    "engine_version": "",           # 引擎版本，写进运行流水头
}
_crash_installed = False
_t_fn = None                        # v3.1.246：英文界面时日志文字随界面语言（懒加载 i18n）


def _tr(s):
    """把一条日志文字按当前界面语言翻译（中文原样返回；i18n 不可用时原样返回）。

    只走 `i18n.t()`（纯标准库），不 import PySide6 / 本项目其它模块 —— 守住本模块
    「只用标准库」的约束；独立运行时没有 i18n 就退化成恒等。
    """
    global _t_fn
    try:
        if _t_fn is None:
            try:
                from i18n import t as _t
            except Exception:
                _t = None
            _t_fn = _t if _t is not None else (lambda x: x)
        return _t_fn(s) if isinstance(s, str) else s
    except Exception:
        return s


# --------------------------------------------------------------------------- #
# 配置注入
# --------------------------------------------------------------------------- #
def configure(config_dir=None, app_version=None, engine_version=None):
    """注入「权威口径」。GUI 启动时调用一次，之后全局生效。

    `config_dir` 之所以要注入而不是在本模块自己算：项目里已经有两处
    `config_dir()`（GUI 一份、数据层一份），再抄第三份只会多一处人肉同步点。
    这里只留一个**兜底**实现（`_fallback_config_dir`），仅在没有注入时使用
    （例如命令行直接跑引擎）。
    """
    if config_dir:
        _cfg["config_dir"] = str(config_dir)
    if app_version:
        _cfg["app_version"] = str(app_version)
    if engine_version:
        _cfg["engine_version"] = str(engine_version)


def platform_config_dir():
    """平台默认配置目录（**降级专用**，不含任何覆盖）。

    全项目只此一份平台算法 —— `astro_gui.config` 的兜底也复用这里，
    免得将来「macOS 路径要改」时漏改一处。
    """
    if sys.platform == "darwin":
        base = os.path.join(os.path.expanduser("~"), "Library",
                            "Application Support")
    elif sys.platform == "win32":
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
    else:
        base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(
            os.path.expanduser("~"), ".config")
    if not base:
        base = os.path.expanduser("~")
    return os.path.join(base, APP_NAME)


def _fallback_config_dir():
    """兜底配置目录（非权威）：环境变量 → 数据层 → 平台默认。

    v3.1.66：跟随数据层，用户把数据目录搬到别处后日志也跟着走
    （否则新位置一切正常、旧位置却还在长日志，排查时容易看错）。
    """
    base = os.environ.get("ASTRO_FILTER_CONFIG_DIR")
    if base:
        return base
    try:
        import project_model as _pm
        return _pm.config_dir()
    except Exception:
        pass
    return platform_config_dir()


def config_dir():
    return _cfg["config_dir"] or _fallback_config_dir()


# --------------------------------------------------------------------------- #
# ② 错误与崩溃日志
# --------------------------------------------------------------------------- #
def error_log_path():
    return os.path.join(config_dir(), "error.log")


def _rotate_error_log(path):
    """错误日志超大时滚动成 .1（只留一代，够用且不会无限占盘）。"""
    try:
        if os.path.getsize(path) > MAX_ERROR_BYTES:
            bak = path + ".1"
            if os.path.isfile(bak):
                os.remove(bak)
            os.replace(path, bak)
    except OSError:
        pass


def error(title, exc_info=None):
    """记一条错误。`exc_info` 传 `sys.exc_info()` 时连完整堆栈一起记。

    永不抛异常（日志失败不能影响业务）。返回实际写入的文本（便于自检）。
    """
    try:
        line = "[%s] %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), _tr(title))
        if exc_info:
            try:
                line += "".join(traceback.format_exception(*exc_info))
            except Exception:
                pass
        line += "\n"
    except Exception:
        return ""

    try:
        with _st_lock:
            path = error_log_path()
            d = os.path.dirname(path)
            if d:
                os.makedirs(d, exist_ok=True)
            _rotate_error_log(path)
            with open(path, "a", encoding="utf-8") as f:
                f.write(line)
    except Exception:
        pass
    try:
        sys.stderr.write(line)
    except Exception:
        pass
    return line


def _exc_name(value):
    try:
        return type(value).__name__ if value is not None else "?"
    except Exception:
        return "?"


def _hook_sys_exc(etype, value, tb):
    """`sys.excepthook`：主线程未捕获异常。"""
    error(_tr("主线程未捕获异常：%s") % _exc_name(value), (etype, value, tb))
    try:                       # 保留默认行为（控制台仍能看到）
        sys.__excepthook__(etype, value, tb)
    except Exception:
        pass


def _hook_thread_exc(args):
    """`threading.excepthook`：子线程未捕获异常。"""
    error(_tr("工作线程未捕获异常：%s") % _exc_name(args.exc_value),
          (args.exc_type, args.exc_value, args.exc_traceback))


def install_crash_handler():
    """装全局崩溃兜底（幂等）。GUI 启动时调用一次。

    没有它的话，Qt 版界面里任何没被主动接住的异常都会**静默消失**
    （`pythonw` 启动时连控制台都没有），这正是「失败被当成成功」能瞒过去的
    帮凶之一。旧版 Tk 界面早有这个兜底，Qt 版一直没有（v3.0.70 补上）。
    """
    global _crash_installed
    try:
        if not _crash_installed:
            sys.excepthook = _hook_sys_exc
            if hasattr(threading, "excepthook"):
                threading.excepthook = _hook_thread_exc
            _crash_installed = True
        error(_tr("程序启动（%s）") % (_cfg["app_version"] or _tr("版本未注入")))
    except Exception:
        pass


# --------------------------------------------------------------------------- #
# ① 运行流水
# --------------------------------------------------------------------------- #
class RunLog:
    """一次运行对应一份文件：`<输出目录>/log_<时间戳>_<类型>.txt`。

    用法（三行，调用方不碰任何格式/路径细节）::

        rl = applog.open_run(out_dir, "一键执行", head=["帧数：764"])
        worker.sig_log.connect(rl.write)      # 已有日志自动进文件
        applog.finish(rl, ok=True, msg="完成")

    `write()` 签名是 `(str) -> None`，所以可以直接当 Qt 槽用。
    """

    def __init__(self, path, kind=""):
        self.path = path
        self.kind = kind
        self._t0 = time.time()
        self._f = None
        self._lock = threading.Lock()
        self._bytes = 0
        self._full = False          # 超过 MAX_RUN_BYTES 后置位，只提示一次

    # -- 写 ---------------------------------------------------------------- #
    def write(self, msg):
        """写一行过程日志。永不抛异常；超限后静默停写（已记过提示）。"""
        try:
            self._write_raw("%s %s" % (time.strftime("%H:%M:%S"), _tr(msg)))
        except Exception:
            pass

    def event(self, name, **kv):
        """写一条结构化事件：`HH:MM:SS [阶段] 键=值 …`。"""
        try:
            parts = " ".join("%s=%s" % (k, v) for k, v in kv.items())
            self._write_raw("%s [%s] %s" % (time.strftime("%H:%M:%S"),
                                            _tr(name), parts))
        except Exception:
            pass

    def _write_raw(self, text):
        with self._lock:
            if self._f is None or self._full:
                return
            if self._bytes > MAX_RUN_BYTES:
                self._full = True
                try:
                    self._f.write(_tr("... 日志超过 %d MB，后续不再写入\n")
                                  % (MAX_RUN_BYTES // (1024 * 1024)))
                    self._f.flush()
                except Exception:
                    pass
                return
            line = text.rstrip("\n") + "\n"
            self._f.write(line)
            # 逐行 flush：进程被强杀 / 崩溃时，已经发生的事必须留在盘上
            self._f.flush()
            self._bytes += len(line.encode("utf-8", "replace"))

    # -- 收尾 -------------------------------------------------------------- #
    def finish(self, ok=True, msg=""):
        """写结束段并关文件。`ok=False` 表示这次运行失败/中止。"""
        try:
            self._write_raw("")
            self._write_raw(_tr("---- 结束 ----"))
            self._write_raw(_tr("结果：%s") % (_tr("成功") if ok else _tr("失败")))
            if msg:
                self._write_raw(_tr("说明：%s") % _tr(msg))
            self._write_raw(_tr("结束时间：%s ｜ 用时 %s")
                            % (time.strftime("%Y-%m-%d %H:%M:%S"),
                               self.elapsed_text()))
        except Exception:
            pass
        try:
            with self._lock:
                if self._f is not None:
                    self._f.close()
                    self._f = None
        except Exception:
            pass

    def elapsed_text(self):
        s = max(0, int(time.time() - self._t0))
        if s >= 3600:
            return "%dh%02dm%02ds" % (s // 3600, (s // 60) % 60, s % 60)
        if s >= 60:
            return "%dm%02ds" % (s // 60, s % 60)
        return "%ds" % s

    # -- 内部 -------------------------------------------------------------- #
    def _open(self, head=None):
        d = os.path.dirname(self.path)
        if d:
            os.makedirs(d, exist_ok=True)
        self._f = open(self.path, "w", encoding="utf-8")
        cfg_app = _cfg["app_version"] or "-"
        cfg_eng = _cfg["engine_version"] or "-"
        for line in (_tr("# %s 运行日志") % APP_NAME,
                     _tr("# 类型：%s") % (self.kind or "-"),
                     _tr("# 程序：v%s ｜ 堆栈引擎：%s") % (cfg_app, cfg_eng),
                     _tr("# 开始：%s") % time.strftime("%Y-%m-%d %H:%M:%S"),
                     _tr("# 本文件：%s") % self.path):
            self._f.write(line + "\n")
        for line in (head or []):
            self._f.write("# %s\n" % line)
        self._f.write(_tr("---- 过程 ----\n"))
        self._f.flush()


def _prune_runs(d, keep):
    """只清理**本模块生成的**运行流水（严格匹配 `log_*_*.txt`），保留最新 keep 份。

    绝不做通配删除：用户目录里可能有自己的 `log.txt` / `笔记.log`，不能误伤。
    """
    try:
        mine = []
        for n in os.listdir(d):
            if not RUN_NAME_RE.match(n):
                continue
            p = os.path.join(d, n)
            try:
                if os.path.isfile(p):
                    mine.append((os.path.getmtime(p), p))
            except OSError:
                continue
        mine.sort(reverse=True)
        for _m, p in mine[keep:]:
            try:
                os.remove(p)
            except OSError:
                pass
    except OSError:
        pass


def _safe_dir_name(text):
    """把类型名压成安全的文件名字段（中文保留，去掉路径分隔符等）。"""
    out = []
    for ch in str(text or ""):
        out.append(ch if (ch.isalnum() or ch in "-_") else "")
    return ("".join(out) or "run")[:24]


def open_run(out_dir, kind="", head=None, keep=None):
    """开一份运行流水；返回 `RunLog`，**任何失败都返回 None**（调用方无需判断）。

    Args:
        out_dir: 日志落点（约定＝本次运行的成品目录；空则返回 None）。
        kind   : 类型名，进文件名与文件头，如「一键执行」「筛选」「堆栈」。
        head   : 头部附加说明（参数快照等），逐行写成 `# …`。
        keep   : 该目录保留份数，默认 `KEEP_RUNS`。
    """
    try:
        d = str(out_dir or "").strip()
        if not d:
            return None
        if not os.path.isdir(d):
            os.makedirs(d, exist_ok=True)
        stamp = time.strftime("%Y%m%d_%H%M%S")
        name = "%s%s_%s.txt" % (LOG_PREFIX, stamp, _safe_dir_name(kind))
        rl = RunLog(os.path.join(d, name), kind=kind)
        # 同一秒内重复开（自检里常见）时加序号，避免互相覆盖
        seq = 1
        while os.path.exists(rl.path):
            rl.path = os.path.join(d, "%s%s_%s_%d.txt"
                                   % (LOG_PREFIX, stamp, _safe_dir_name(kind), seq))
            seq += 1
        rl._open(head)
        _prune_runs(d, KEEP_RUNS if keep is None else int(keep))
        return rl
    except Exception:
        return None


def finish(rl, ok=True, msg=""):
    """收尾（容忍 `rl is None`，所以调用点可以无条件调用）。"""
    if rl is None:
        return
    try:
        rl.finish(ok=ok, msg=msg)
    except Exception:
        pass


def run_dir_of(*candidates):
    """从若干个候选里挑第一个「像输出目录」的路径，供调用方决定日志落点。

    约定顺序由调用方给（例如 输出目录 → 首帧所在文件夹），这里只做一件事：
    归一化 + 保证目录存在。都没有则返回 ""。
    """
    for c in candidates:
        p = str(c or "").strip()
        if not p:
            continue
        p = os.path.normpath(p)
        if os.path.isdir(p):
            return p
        d = os.path.dirname(p)
        if d and os.path.isdir(d):
            return d
    return ""
