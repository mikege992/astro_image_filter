# -*- coding: utf-8 -*-
"""project_model.cover —— 封面生成、堆栈成品识别与封面自动更新计划。

（自原单文件 `project_model.py` 拆分而来；对外接口由包 `__init__` 统一再导出。）
"""
from i18n import t  # i18n
import os
import re

def auto_cover(proj):
    """按优先级挑封面图路径，返回 (路径, 来源说明)。

    优先级（**v3.0.49 重排**——用户要求「自定义封面优先级最高」；v3.0.13~v3.0.48
    把「手动指定」排在最后，于是用户自己挑的图会被输出目录里的成片盖住）：
      1. 手动指定：proj["cover"]（用户选的那张，命中即返回，**连输出目录都不扫**）；
      2. 成片导出图：输出目录里最新的成品位图（PNG / JPG / TIF）——通常就是
         堆栈出图后再做后期、导出的那张（对应「堆栈预览图」这一级）；
      3. 堆栈成品图：输出目录里最新的 FITS（.fits/.fit/.fts），只取**一张**，
         绝不遍历 / 解码 / 合成全部帧；
      4. 都不存在 → 返回 ("", "")，界面用程序化星空占位（v3.0.49 起占位也会落盘）。

    判定「成片 vs 堆栈成品」用文件修改时间：位图比 FITS 新则视为成片导出
    （因为导出必然晚于堆栈）。目录不存在 / 为空时直接降级，不抛异常。

    Returns:
        (path, origin)：path 为 "" 表示没有可用封面；origin 是给界面显示的
        中文来源标记，如 "成片导出" / "堆栈成品" / "手动指定"。
    """
    if not isinstance(proj, dict):
        return "", ""
    # v3.0.49：手动指定提到第 1 级——命中就直接回，省掉一次输出目录扫描
    manual = (proj.get("cover") or "").strip()
    if manual and os.path.isfile(manual):
        return manual, t("手动指定")
    out_dir = ((proj.get("output") or {}).get("dir") or "").strip()
    BITMAP = (".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp")
    FITS = (".fits", ".fit", ".fts")
    img_path, img_mt = "", -1.0       # 最新的成片位图
    fits_path, fits_mt = "", -1.0     # 最新的堆栈成品 FITS
    if out_dir and os.path.isdir(out_dir):
        try:
            # v3.1.151：成品分三类落到子目录，根目录也照扫（旧成品还在根下）
            for _dir in product_dirs(out_dir):
              for fn in os.listdir(_dir):
                ext = os.path.splitext(fn)[1].lower()
                if ext not in BITMAP and ext not in FITS:
                    continue
                fp = os.path.join(_dir, fn)
                if not os.path.isfile(fp):
                    continue
                try:
                    mt = os.path.getmtime(fp)
                except OSError:
                    continue
                if ext in BITMAP:
                    if mt > img_mt:
                        img_path, img_mt = fp, mt
                elif mt > fits_mt:
                    fits_path, fits_mt = fp, mt
        except OSError:
            pass
    if img_path and img_mt >= fits_mt:
        return img_path, t("成片导出")
    if fits_path:
        return fits_path, t("堆栈成品")
    return "", ""
STACK_PRODUCT_RE = re.compile(
    r"_\d+f_[^_\\/]+_\d{8}_\d{6}(_16bit)?\.(png|jpe?g|tiff?|bmp|webp|fits?|fts)$",
    re.IGNORECASE)

# 封面可用的位图扩展名（封面要能直接看，FITS 不算）
COVER_BITMAP_EXTS = (".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp")


def product_dirs(root):
    """成品可能所在的目录清单：**根目录 + 分类子目录**（v3.1.151）。

    引擎把三类成品分别写进 `32bit_out` / `16bit_out` / `png_out`
    （见 `astro_stack.PRODUCT_SUBDIRS`）；改版前出的成品仍躺在根目录下。
    所以「找成品」的地方一律遍历本函数，别直接 `os.listdir(输出目录)` ——
    否则新产物扫不到（漂移图贴图 / 成品预览 / 封面会整片变空）。

    Args:
        root: 输出目录（项目里存的 `output.dir`）。

    Returns:
        list[str]: 实际存在的目录（根目录优先，顺序稳定）。都没有则返回 `[]`。
    """
    root = str(root or "").strip()
    if not root:
        return []
    out = []
    if os.path.isdir(root):
        out.append(root)
    try:
        from astro_stack import PRODUCT_SUBDIRS
        subs = list(PRODUCT_SUBDIRS.values())
    except Exception:
        # 引擎不在（例如只装了数据层的环境）→ 用同口径兜底，别让扫描整个失效
        subs = ["32bit_out", "16bit_out", "png_out"]
    for s in subs:
        p = os.path.join(root, s)
        if os.path.isdir(p):
            out.append(p)
    return out

COVER_ACTION_KEEP = "keep"        # 保留现有封面（自定义封面来自项目之外）
COVER_ACTION_SKIP = "skip"        # 不动（没有可用的新预览图）
COVER_ACTION_UPDATE = "update"    # 用最新预览图更新封面


def is_stack_product_file(path):
    """文件名是否符合引擎成品命名规则（v3.0.79）。

    Args:
        path: 文件名或完整路径。

    Returns:
        bool：符合 `_<N>f_<滤镜>_<时间戳>` 结尾（允许 `_16bit`；主体可带空格，
        `_g<N>` / `_seg<k>` 在前缀里不影响）→ True。
    """
    try:
        return bool(STACK_PRODUCT_RE.search(os.path.basename(str(path or ""))))
    except Exception:
        return False


def stack_product_dir(proj):
    """堆栈成品的落点目录 = 项目输出目录（未设置时返回 ""）。

    ⚠️ 为什么不拿素材目录兜底：引擎在 `out_dir` 为空时会把成品写回**源帧文件夹**，
    那里全是素材原帧——只靠命名规则过滤虽然安全，但「找最新一张」要遍历整个素材库，
    代价不划算；而本项目所有项目都设了输出目录。**未设输出目录的项目不自动更新封面**，
    属已知边界（要支持得先定「成品到底写去哪」这个口径）。
    """
    if not isinstance(proj, dict):
        return ""
    return str(((proj.get("output") or {}).get("dir")) or "").strip()


def latest_stack_preview(proj):
    """输出目录里最新的**堆栈成品位图**（v3.0.79）。

    只认引擎命名规则（`is_stack_product_file`）且扩展名是可看的位图，**不含 FITS**。

    Args:
        proj: 项目 dict。

    Returns:
        (path, mtime)：没有可用预览图时返回 ("", -1.0)。不抛异常。
    """
    d = stack_product_dir(proj)
    if not d or not os.path.isdir(d):
        return "", -1.0
    best, best_mt = "", -1.0
    try:
        # v3.1.151：根目录 + 分类子目录都扫（PNG 现在落在 png_out）
        for _dir in product_dirs(d):
          for fn in os.listdir(_dir):
            if os.path.splitext(fn)[1].lower() not in COVER_BITMAP_EXTS:
                continue
            if not is_stack_product_file(fn):
                continue
            fp = os.path.join(_dir, fn)
            if not os.path.isfile(fp):
                continue
            try:
                mt = os.path.getmtime(fp)
            except OSError:
                continue
            if mt > best_mt:
                best, best_mt = fp, mt
    except OSError:
        pass
    return best, best_mt


def cover_from_project_output(proj):
    """当前「自定义封面」是否**允许被自动更新接管**（v3.0.79）。

    用户口径分三类：
      ① 没设自定义封面（`cover` 为空）        → 允许（True）；
      ② 设了但那张图已经不在                   → 允许（True），视为失效；
      ③ 设的图**就在本项目输出目录里、且是引擎成品命名** → 允许（True）——它本来就是
         上一轮堆栈出的图，理应跟着更新；
      ④ 其余（用户从别处挑的图）               → 不允许（False），保留不动。

    Returns:
        bool：True = 自动封面更新可以接管。
    """
    manual = str((proj or {}).get("cover") or "").strip()
    if not manual:
        return True
    if not os.path.isfile(manual):
        return True
    d = stack_product_dir(proj)
    if not d:
        return False
    try:
        same = (os.path.normcase(os.path.abspath(os.path.dirname(manual)))
                == os.path.normcase(os.path.abspath(d)))
    except Exception:
        same = False
    if not same:
        return False
    return is_stack_product_file(manual)


def auto_cover_plan(proj):
    """**自动封面更新的唯一判定出口**（v3.0.79）。

    调用时机：一键执行 / 手动堆栈**成功出片**之后（失败、中止一律不调用）。
    界面拿到结果后照做即可 —— 条件判断一行都不在界面里。

    Returns:
        (action, path, reason)：
          · `COVER_ACTION_KEEP`   —— 保留现有封面（自定义封面来自项目之外）；
          · `COVER_ACTION_SKIP`   —— 不动（输出目录里没有可用的新图）；
          · `COVER_ACTION_UPDATE` —— 用 `path` 更新封面（path 非空）。
        `reason` 是给日志/提示用的中文说明。**任何异常都降级成 SKIP**。
    """
    try:
        if not cover_from_project_output(proj):
            return (COVER_ACTION_KEEP, "", t("自定义封面来自项目之外，保留不动"))
        path, _mt = latest_stack_preview(proj)
        if path:
            return (COVER_ACTION_UPDATE, path, t("用最新堆栈预览图更新封面"))
        # 没有引擎命名的预览图时，退一步看输出目录里是否有更新的成片位图
        # （用户自己后期导出的图，auto_cover 的第 2 级本来就认它）。
        auto, origin = auto_cover(proj)
        if auto and origin == t("成片导出"):
            return (COVER_ACTION_UPDATE, auto, t("用输出目录最新成片更新封面"))
        return (COVER_ACTION_SKIP, "", t("输出目录里没有可用的新预览图"))
    except Exception:
        return (COVER_ACTION_SKIP, "", t("封面判定异常，保持原封面"))


# --------------------------------------------------------------------------- #
# 使用暗平：按帧组自动判断（v3.0.57）
# --------------------------------------------------------------------------- #
# 用户：「使用暗平 根据帧组 自动判断要不要打开，只有亮场的话应该是关闭的」。
# 判定规则（与用户确认）：帧组里**存在 dark（暗场）或 flatdark（暗平）任一种**
# 就开，否则关——不要求同时有平场（平场由主校准库 / 同批帧另给，是另一件事）。
#
# 调用时机由界面层掌握：**只在新建项目首次自动扫描后调一次**（ProjectDetailView
# ._apply_auto_flat_dark）；已建项目（含用户手工设过的）一律不动，也不新增
# 「是否已经自动过」的数据字段——改了就是改了，界面所见即所得。

AUTO_FLATDARK_KINDS = ("dark", "flatdark")


def auto_use_flat_dark(proj):
    """按帧组判断「使用暗平」该不该开（v3.0.57）。

    Returns:
        bool：有 dark / flatdark 帧组 → True；否则（只有亮场 / 平场 / 偏置）→ False。
    """
    if not isinstance(proj, dict):
        return False
    for s in proj.get("sessions", []) or []:
        if not isinstance(s, dict):
            continue
        if str(s.get("kind") or "").strip().lower() in AUTO_FLATDARK_KINDS:
            return True
    return False
