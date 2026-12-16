# -*- coding: utf-8 -*-
"""project_model.datadir —— 数据目录的搬家 / 备份 / 恢复 / 素材路径重写（v3.1.66）

为什么有这一模块
----------------
用户 2026-10-19：「把拍摄项目保存信息的位置留下入口，方便用户寻找或者另外找个
地方保存，如果用户重装电脑也不会丢失项目信息……换一台电脑，项目信息保存的
文件夹直接拷贝出去能直接读取了」。

数据目录默认在 C 盘（`%APPDATA%\\AstroImageFilter`），重装系统会被格式化，
而项目库（`projects.json`，几十个项目、上万帧清单）恰恰是重新扫描才能重建、
重扫又要花很久的东西。于是：

1. **能搬**：`migrate_data_dir()` 把整个数据目录复制到别处，并在默认位置留
   一张指针（`paths.set_data_dir()`），以后都从新位置读写。
2. **能备份 / 恢复**：`backup_to()` / `restore_from()`，不搬家也能先存一份走。
3. **能改素材路径**：项目库里存的是**绝对路径**（`K:/seestar/IC 353_sub`），
   换电脑后盘符变了，项目列表读得出来但帧全找不到。`rewrite_prefix()` 一次性
   把旧前缀换成新的，不用逐个项目重新扫描。

三条设计约束
------------
- **项目库不拷文件、走「读 → 改 → 写」**：直接 `shutil.copy` 有可能拷到一个
  正在被写的半截文件（GUI 里随时可能落库）。读成内存对象再原子写，最坏情况
  是少最后几秒的改动，不会得到坏 JSON。
- **搬家 / 恢复都不删源文件**：安全优先。旧位置留着最多占几十 MB，删错了
  就是全丢。
- **恢复前先把现有数据备份到 `<当前目录>/backup_<时间>/`**：给误操作留退路。

与其它模块的边界
----------------
- 只做数据层（**不 import Qt**）；界面对话框全在 `settings_page_qt` 的
  `DataDirCard` 里。
- 读项目库一律走 `model.load_library()`，写走本模块内部 `_write_library()`
  （它要能写到**指定路径**，不能受 `config_dir()` 影响）。
"""
from i18n import t  # i18n
import json
import os
import shutil
import time

from .paths import (LIB_SCHEMA, config_dir, default_config_dir,
                    set_data_dir)

# 数据目录里要跟着搬的东西。
# · `process_files`：画布临时文件 / 老版本留下的过程产物。搬家时带上（用户口径是
#   「整个文件夹搬走」，漏一个目录反而让人以为丢东西）；备份时**不带**，备份只要
#   项目库 + 封面 + 设置，轻量、拷得快。
# · 日志（`error.log`）与历史 `*.bak*` 两份都不搬：前者跟着新位置重新长，后者是
#   一次性遗物。
DATA_FILES = ("projects.json", "settings.json", "config.json",
              "screen_presets.json")
DATA_DIRS = ("project_covers", "canvas_thumbs")
MOVE_DIRS = DATA_DIRS + ("process_files",)
LIBRARY_NAME = "projects.json"


# --------------------------------------------------------------------------- #
# 小工具
# --------------------------------------------------------------------------- #
def _abs(p):
    return os.path.abspath(os.path.expanduser(str(p or "").strip()))


def _same(a, b):
    """同一目录判据（Windows 大小写不敏感）。"""
    try:
        return os.path.normcase(_abs(a)) == os.path.normcase(_abs(b))
    except (OSError, ValueError):
        return False


def _inside(child, parent):
    """child 是否在 parent 里面（含相等）。"""
    c, p = os.path.normcase(_abs(child)), os.path.normcase(_abs(parent))
    if c == p:
        return True
    return c.startswith(p.rstrip("\\/") + os.sep)


def _load_library():
    """读当前项目库（函数内 import，避免包初始化时的模块环）。"""
    from .model import load_library
    return load_library()


def _write_library(path, projects):
    """原子写项目库到**指定路径**（不经 `config_dir()`）。"""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    payload = {"schema_version": LIB_SCHEMA, "projects": projects}
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def _copy_file(src, dst):
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    shutil.copy2(src, dst)
    return os.path.getsize(dst)


def _copy_dir(src, dst):
    """递归复制目录（目标已有同名文件就覆盖）；返回 `(文件数, 字节数)`。"""
    n, size = 0, 0
    if not os.path.isdir(src):
        return n, size
    for root, _dirs, files in os.walk(src):
        rel = os.path.relpath(root, src)
        out = dst if rel == "." else os.path.join(dst, rel)
        os.makedirs(out, exist_ok=True)
        for name in files:
            try:
                size += _copy_file(os.path.join(root, name),
                                   os.path.join(out, name))
                n += 1
            except OSError:
                pass          # 单个文件被占用 / 权限不足，别让整次备份失败
    return n, size


def dir_usage(path=""):
    """统计一个目录里有几个文件、共多少字节。返回 `(文件数, 字节数)`。"""
    root = path or config_dir()
    n, size = 0, 0
    for cur, _dirs, files in os.walk(root):
        for name in files:
            try:
                size += os.path.getsize(os.path.join(cur, name))
                n += 1
            except OSError:
                pass
    return n, size


def fmt_size(nbytes):
    """人读的大小串（B / KB / MB / GB）。"""
    n = float(nbytes or 0)
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return ("%d %s" % (n, unit)) if unit == "B" else ("%.1f %s" % (n, unit))
        n /= 1024.0
    return "%.1f GB" % n


# --------------------------------------------------------------------------- #
# 路径前缀重写
# --------------------------------------------------------------------------- #
def _rewrite_str(s, old, new):
    """把字符串里的 `old` 前缀换成 `new`；不是绝对路径 / 不匹配 → 原样返回。

    ⚠️ 比较必须**先归一化分隔符与大小写**：项目库里两种写法都有（老数据用
    `K:/seestar`、新写的用 `K:\\seestar`），直接比前缀会把一半路径漏掉。
    """
    if not isinstance(s, str) or not s or not os.path.isabs(s):
        return s, 0
    o = old.rstrip("\\/")
    so = os.path.normcase(s.replace("/", os.sep))
    oo = os.path.normcase(o.replace("/", os.sep))
    if len(so) < len(oo):
        return s, 0
    if so[:len(oo)] != oo:
        return s, 0
    tail = s[len(o):]
    if tail and tail[0] not in "\\/":
        return s, 0                      # `K:/seestar2` 不能被当成 `K:/seestar`
    # 换完之后统一成一个分隔符风格 —— 项目库里 `K:/x` 与 `K:\\x` 混着写，
    # 保留混写只会让下一次比较再出错。
    tail = tail.replace("/", os.sep).replace("\\", os.sep)
    return os.path.normpath(new).rstrip("\\/") + tail, 1


def _rewrite_obj(node, old, new):
    """递归改写 dict / list 里所有字符串值的路径前缀；返回改动条数。"""
    n = 0
    if isinstance(node, dict):
        for k, v in list(node.items()):
            if isinstance(v, str):
                nv, c = _rewrite_str(v, old, new)
                if c:
                    node[k] = nv
                    n += c
            elif isinstance(v, (dict, list)):
                n += _rewrite_obj(v, old, new)
    elif isinstance(node, list):
        for i, v in enumerate(node):
            if isinstance(v, str):
                nv, c = _rewrite_str(v, old, new)
                if c:
                    node[i] = nv
                    n += c
            elif isinstance(v, (dict, list)):
                n += _rewrite_obj(v, old, new)
    return n


def _count_str(node, old, new):
    """只统计不修改（`_rewrite_obj` 的只读版）。"""
    if isinstance(node, dict):
        return sum(_count_str(v, old, new) for v in node.values())
    if isinstance(node, list):
        return sum(_count_str(v, old, new) for v in node)
    if isinstance(node, str):
        return _rewrite_str(node, old, new)[1]
    return 0


def rewrite_prefix(old_root, new_root, apply=True):
    """把所有项目里的 `old_root` 前缀换成 `new_root`。

    返回 `(项目数, 路径条数, 错误串)`；`apply=False` 时只统计不落盘（给界面
    「预览影响」用）。这两个值在 apply=True 时也照实返回「实际改了多少」。
    """
    old, new = _abs(old_root), _abs(new_root)
    if not old or not new:
        return 0, 0, t("旧位置和新位置都要填")
    if _same(old, new):
        return 0, 0, t("旧位置和新位置相同，没有什么可改的")
    lib = _load_library()
    n_proj, n_path = 0, 0
    for p in lib:
        c = _count_str(p, old, new)
        if not c:
            continue
        n_proj += 1
        n_path += c
        if apply:
            _rewrite_obj(p, old, new)
    if not apply:
        return n_proj, n_path, ""
    if not n_path:
        return 0, 0, t("项目库里没有以这个旧位置开头的路径")
    try:
        _write_library(os.path.join(config_dir(), LIBRARY_NAME), lib)
    except Exception as e:
        return n_proj, n_path, t("写项目库失败：%s") % e
    return n_proj, n_path, ""


def suggest_old_root():
    """猜一个「该被替换掉的旧位置」——所有项目里已经找不到的素材目录的公共前缀。

    典型场景：换电脑后 `K:/seestar/IC 353_sub` 不存在了，这里返回
    `K:/seestar`（多个项目取公共前缀；只有一个项目时就是它的父目录）。
    猜不出来返回 ""（界面让用户手选）。
    """
    lib = _load_library()
    cands = []
    for p in lib:
        raw = str((p or {}).get("raw_dir") or "").strip()
        if not raw or os.path.isdir(raw):
            continue
        cands.append(raw)
    if not cands:
        # 退一步：项目里第一条帧路径目录
        for p in lib:
            for s in (p.get("sessions") or []):
                for f in (s.get("frames") or [])[:1]:
                    d = os.path.dirname(str((f or {}).get("path") or ""))
                    if d and not os.path.isdir(d):
                        cands.append(d)
                        break
                if cands:
                    break
            if cands:
                break
    if not cands:
        return ""
    if len(cands) == 1:
        return os.path.dirname(cands[0]) or cands[0]
    try:
        return os.path.commonpath(cands)
    except (ValueError, OSError):
        return ""


# --------------------------------------------------------------------------- #
# 搬家
# --------------------------------------------------------------------------- #
def migrate_data_dir(dst):
    """把当前数据目录整个搬到 `dst`，并让程序以后都用 `dst`。

    - 项目库走「读 → 改路径 → 写」，保证目标里是一份完整 JSON；
    - 旧位置的文件**不删**（安全）；
    - 成功后才写指针 —— 中途失败时程序仍读原位置，不会「两头都找不到库」。
    返回 `(ok, msg)`。
    """
    src = config_dir()
    dst = _abs(dst)
    if not dst:
        return False, t("没有指定新位置")
    if _same(src, dst):
        return False, t("新位置就是当前位置，不用搬")
    if _inside(dst, src) or _inside(src, dst):
        return False, (t("两个目录不能互相包含。请选一个独立文件夹"
                       "（别选在当前数据目录里面，也别把当前目录选在它里面）。"))
    try:
        os.makedirs(dst, exist_ok=True)
    except OSError as e:
        return False, t("创建目标文件夹失败：%s") % e
    if not os.access(dst, os.W_OK):
        return False, t("目标文件夹不可写：%s") % dst

    # ① 项目库：读成内存 → 改掉所有指向旧目录的绝对路径 → 原子写
    lib = _load_library()
    for p in lib:
        _rewrite_obj(p, src, dst)
    try:
        _write_library(os.path.join(dst, LIBRARY_NAME), lib)
    except Exception as e:
        return False, t("写项目库失败（目标盘满了 / 只读？）：%s") % e

    # ② 其它配置文件原样复制
    for name in DATA_FILES:
        if name == LIBRARY_NAME:
            continue
        s = os.path.join(src, name)
        if os.path.isfile(s):
            try:
                _copy_file(s, os.path.join(dst, name))
            except OSError as e:
                return False, t("复制 %s 失败：%s") % (name, e)

    # ③ 封面、画布缩略图与过程文件
    n_files, size = 0, 0
    for name in MOVE_DIRS:
        a, b = _copy_dir(os.path.join(src, name), os.path.join(dst, name))
        n_files += a
        size += b

    # ④ 最后才写指针
    if _same(dst, default_config_dir()):
        ok, msg = set_data_dir("")        # 搬回默认位置 → 指针该删掉，不留空指向
    else:
        ok, msg = set_data_dir(dst)
    if not ok:
        return False, t("文件已复制到新位置，但切换失败：%s") % msg
    return True, (t("已搬到 %s\n\n项目库 + %d 个封面/缓存文件（%s）。"
                  "旧位置的文件没有删除。") % (dst, n_files, fmt_size(size)))


# --------------------------------------------------------------------------- #
# 备份 / 恢复
# --------------------------------------------------------------------------- #
def backup_to(dst):
    """把当前数据目录整份复制到 `dst`（不搬家、不改指针）。返回 `(ok, msg)`。"""
    src = config_dir()
    dst = _abs(dst)
    if not dst:
        return False, t("没有指定备份到哪儿")
    if _same(src, dst) or _inside(dst, src):
        return False, t("备份文件夹不能是数据目录本身或它的子文件夹")
    try:
        os.makedirs(dst, exist_ok=True)
    except OSError as e:
        return False, t("创建备份文件夹失败：%s") % e
    if not os.access(dst, os.W_OK):
        return False, t("备份文件夹不可写：%s") % dst

    n, size = 0, 0
    for name in DATA_FILES:
        s = os.path.join(src, name)
        if os.path.isfile(s):
            try:
                size += _copy_file(s, os.path.join(dst, name))
                n += 1
            except OSError as e:
                return False, t("备份 %s 失败：%s") % (name, e)
    for name in DATA_DIRS:
        a, b = _copy_dir(os.path.join(src, name), os.path.join(dst, name))
        n += a
        size += b
    if not n:
        return False, t("当前数据目录里没有可备份的文件")
    return True, (t("已备份 %d 个文件（%s）到：\n%s\n\n"
                  "把这个文件夹拷到新电脑，用「从备份恢复」指过来即可。")
                  % (n, fmt_size(size), dst))


def restore_from(src):
    """从一个备份文件夹恢复（覆盖当前数据目录，**先把现有数据另存一份**）。

    恢复后会把库里所有以 `src` 开头的路径改成当前数据目录 —— 这样「把整个
    文件夹拷到新电脑再恢复」也能用。返回 `(ok, msg)`。
    """
    dst = config_dir()
    src = _abs(src)
    if not src or not os.path.isdir(src):
        return False, t("这个文件夹不存在：%s") % src
    if _same(src, dst):
        return False, t("这就是当前数据目录，不用恢复")
    lib_file = os.path.join(src, LIBRARY_NAME)
    if not os.path.isfile(lib_file):
        return False, t("这个文件夹里没有 %s，看起来不是数据目录的备份") % LIBRARY_NAME
    try:
        with open(lib_file, "r", encoding="utf-8-sig") as f:
            data = json.load(f)
        if not isinstance(data, dict) or not isinstance(data.get("projects"), list):
            return False, t("备份里的项目库格式不对（projects 不是列表），已放弃恢复")
    except Exception as e:
        return False, t("备份里的项目库读不出来：%s") % e

    # ① 现有数据先另存一份（同目录下 backup_<时间>），恢复错了还能回去
    stamp = time.strftime("%Y%m%d_%H%M%S")
    safety = os.path.join(dst, "backup_" + stamp)
    try:
        os.makedirs(safety, exist_ok=True)
        for name in DATA_FILES:
            s = os.path.join(dst, name)
            if os.path.isfile(s):
                _copy_file(s, os.path.join(safety, name))
        for name in DATA_DIRS:
            _copy_dir(os.path.join(dst, name), os.path.join(safety, name))
    except OSError:
        safety = ""                       # 存不下来也继续，下面会如实告诉用户

    # ② 覆盖
    for name in DATA_FILES:
        s = os.path.join(src, name)
        if os.path.isfile(s):
            try:
                _copy_file(s, os.path.join(dst, name))
            except OSError as e:
                return False, t("恢复 %s 失败：%s") % (name, e)
    for name in MOVE_DIRS:
        _copy_dir(os.path.join(src, name), os.path.join(dst, name))

    # ③ 备份里的路径可能指向另一台机器 / 另一个目录 → 改到当前数据目录
    n_proj, n_path = 0, 0
    try:
        lib = _load_library()
        for p in lib:
            c = _count_str(p, src, dst)
            if c:
                n_proj += 1
                n_path += c
                _rewrite_obj(p, src, dst)
        _write_library(os.path.join(dst, LIBRARY_NAME), lib)
    except Exception as e:
        return False, t("恢复完成但整理路径时出错：%s") % e

    extra = (t("\n其中 %d 个项目、%d 条路径已改到当前数据目录。") % (n_proj, n_path)
             if n_path else "")
    tail = (t("\n\n现有数据已另存到：%s") % safety) if safety else ""
    return True, t("已恢复，请重启程序。%s%s") % (extra, tail)
