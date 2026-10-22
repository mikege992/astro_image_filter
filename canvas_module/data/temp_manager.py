# -*- coding: utf-8 -*-
"""临时文件管理 —— 「过程文件放哪、叫什么名、什么时候清」的唯一出处。

职责（只做一件事）
------------------
给执行引擎分配**过程文件路径**，并在流程结束后按策略清理。
**它不生成图、不调 siril**（那是 `engine/` 的事），只管路径与生命周期。

目录口径为什么跟主程序一致
--------------------------
主程序（`project_model.default_process_dir()`）约定：过程文件放
**源帧目录下的 `process_files/`**。画布模块作为主程序的一部分，必须复用同一
口径——否则同一个项目会出现 `process_files/` 和 `temp_process/` 两套目录，
用户搞不清该删哪个，磁盘也会多占一份。

这里**不 import `project_model`**（会让画布模块反向依赖主程序、破坏「
`python canvas_module/main.py` 可独立运行」这条约定），而是照抄判定逻辑并
注释来源。三处口径（本文件 / `project_model` / `thumbnail_cache`）必须一致。

为什么过程文件名要带「节点序号 + 节点名」
-----------------------------------------
1. 调试时打开 `process_files/` 一眼看出是哪个节点产出的；
2. 排序后天然就是执行顺序，方便人肉核对拓扑排序对不对；
3. 节点重跑时旧文件被同名覆盖，不会越堆越多。

为什么默认**不自动删**
----------------------
过程文件往往就是用户想要的结果（拉伸后的图、去噪结果）。执行完就删掉，
用户回头想看中间结果就没法看了。所以默认保留，只在用户显式调用
`clean()` 或引擎参数 `cleanup=True` 时才删。

与其它文件的关系
----------------
- 被 `engine/workflow_engine.py` 使用（每个节点执行前要一个输出路径）；
- 单独执行「加载 FITS」节点时也要用（源图目录 → process_files/）。
"""

import os
import re
import sys
import time

# 过程文件目录名（与主程序 `project_model.default_process_dir()` 一致）
PROCESS_DIRNAME = "process_files"

# 节点产物文件名前缀 —— 带它才能一眼看出"这是画布生成的中间产物"
NODE_PREFIX = "n"

# 产物账本（引擎记账用：哪个节点上一轮写出了哪些文件）。放在过程目录里、
# 下划线开头与 `n01_xxx.fit` 区分。用户清理产物时它要一起走——否则里面
# 会躺一堆指向已删文件的记录。
INDEX_NAME = "_node_products.json"

# 文件名里不允许出现的字符（Windows 比 POSIX 严格，统一按 Windows 来）
_BAD_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')

# 文件名长度上限（留出扩展名与目录路径的余量）
_MAX_STEM = 60


def sanitize(name, fallback="node"):
    """把节点名洗成**能安全当文件名**的字符串。

    中文保留（Windows / macOS / Linux 都支持 UTF-8 文件名，本项目标题就是中文，
    强行转拼音反而让用户对不上号）；只剥掉文件系统的非法字符与控制字符。
    """
    s = _BAD_CHARS.sub("_", str(name or "").strip())
    s = s.strip(" .")            # Windows 不允许结尾的点与空格
    s = re.sub(r"[\s_]+", "_", s)
    if not s:
        s = fallback
    return s[:_MAX_STEM]


def config_dir():
    """与 `project_model.config_dir()` / `thumbnail_cache.config_dir()` 同一口径。

    过程文件本身**不放**这里（放源图旁边），但节点没给源路径时需要一个兜底
    工作目录，用同一套规则才不会到处拉屎。
    """
    override = os.environ.get("ASTRO_FILTER_CONFIG_DIR")
    if override:
        return override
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
    return os.path.join(base, "AstroImageFilter")


def frames_dir(path):
    """从一个文件（或目录）推出「源帧所在目录」。

    执行引擎手里通常是一个 FITS 文件路径，要往上找一层才是帧目录。
    目录本来就传目录时原样返回；空值返回空串（由调用方决定兜底）。
    """
    if not path:
        return ""
    p = str(path)
    if os.path.isdir(p):
        return p
    parent = os.path.dirname(p)
    return parent


def process_dir(src_path=None, override=None, create=True):
    """算出（并按需创建）过程文件目录。

    Args:
        src_path: 源文件或源目录路径；用它定位 `process_files/`。
        override: 显式指定的目录（非空则**完全采用**，不再拼 process_files）。
            给将来设置页「自定义过程目录」留的口子。
        create: 是否顺手创建目录。

    Returns:
        过程文件目录的绝对路径。

    兜底顺序：override → 源图旁 process_files/ → 配置目录下 process_files/。
    为什么要有兜底：用户可能拖了一个"还没有选源文件"的节点就点运行；
    返回空串会让下游到处判空，不如给一个确定且可写的位置。
    """
    if override:
        d = str(override)
    else:
        fd = frames_dir(src_path)
        if fd:
            d = os.path.join(fd, PROCESS_DIRNAME)
        else:
            d = os.path.join(config_dir(), PROCESS_DIRNAME)
    if create:
        try:
            os.makedirs(d, exist_ok=True)
        except OSError:
            pass
    return d


def node_output_path(src_path, index, node_name, ext=".fit", override=None,
                     tag=""):
    """给第 `index` 个节点的产物分配一个路径。

    命名：`n{序号:02d}_{节点名}{_tag}{扩展名}`，例如
    `n01_加载_FITS.fit` / `n03_拉伸_星点蒙版.fit`（同节点多输出时用 tag 区分）。

    为什么序号**从 1 开始、补零到两位**：排序后就是执行顺序，
    超过 99 个节点时补零失效但排序仍然正确（字符串比较下 "100" < "99" 需要
    补到三位……这里直接按两位补，超过 99 的极端流程不作为目标场景）。
    """
    d = process_dir(src_path, override=override)
    stem = "%s%02d_%s" % (NODE_PREFIX, int(index), sanitize(node_name))
    if tag:
        stem += "_" + sanitize(tag)
    return os.path.join(d, stem + ext)


def script_path(src_path, index, node_name, override=None):
    """给第 `index` 个节点分配一份 `.ssf` 脚本路径。

    脚本与产物放同一个目录：一次执行的所有痕迹集中在一处，
    用户想复现问题，把整个 process_files/ 打包发过来就够了。
    """
    d = process_dir(src_path, override=override)
    stem = "%s%02d_%s" % (NODE_PREFIX, int(index), sanitize(node_name))
    return os.path.join(d, stem + ".ssf")


def log_path(src_path, override=None, stamp=None):
    """全流程日志文件路径（每次运行一份，带时间戳，便于对比两次执行）。"""
    d = process_dir(src_path, override=override)
    if stamp is None:
        stamp = time.strftime("%Y%m%d_%H%M%S")
    return os.path.join(d, "run_%s.log" % stamp)


def list_products(src_path=None, override=None):
    """列出已有的过程文件（供界面「清理」按钮显示条数/大小）。"""
    d = process_dir(src_path, override=override, create=False)
    out = []
    try:
        for n in os.listdir(d):
            # 下划线打头的是引擎内部文件（产物账本 `_node_products.json`），
            # 不是产物，别算进用户看到的"过程文件"列表里
            if n.startswith("_"):
                continue
            p = os.path.join(d, n)
            if os.path.isfile(p):
                try:
                    out.append((p, os.path.getsize(p)))
                except OSError:
                    out.append((p, 0))
    except OSError:
        pass
    return sorted(out)


def clean(src_path=None, override=None, only_canvas=True):
    """清理过程文件。返回 (删掉的文件数, 释放的字节数)。

    Args:
        only_canvas: True（默认）只删**本模块生成的**文件（`.ssf`、
            `run_*.log`、以 `n` + 两位数字开头的产物），保留用户自己放进来的东西。
            这是默认值——用户目录里可能有别的手工文件，一把梭删除会把
            不该删的删掉（本项目对"自动删用户文件"零容忍）。
    """
    d = process_dir(src_path, override=override, create=False)
    n = 0
    size = 0
    try:
        names = os.listdir(d)
    except OSError:
        return 0, 0
    for name in names:
        p = os.path.join(d, name)
        if not os.path.isfile(p):
            continue
        if only_canvas and not _is_canvas_product(name):
            continue
        try:
            sz = os.path.getsize(p)
            os.remove(p)
            n += 1
            size += sz
        except OSError:
            pass
    # 产物都没了，账本里记的路径也就全失效了 —— 一起删掉，
    # 免得它越攒越大、里面躺一堆指向已删文件的记录。
    if n:
        try:
            os.remove(os.path.join(d, INDEX_NAME))
            n += 1
        except OSError:
            pass
    return n, size


def _is_canvas_product(name):
    """判定一个文件名是不是本模块生成的（清理时的白名单）。"""
    if name.endswith(".ssf"):
        return True
    if name.startswith("run_") and name.endswith(".log"):
        return True
    return bool(re.match(r"^n\d+_", name))
