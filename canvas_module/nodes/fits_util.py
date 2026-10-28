# -*- coding: utf-8 -*-
"""FITS 公共小工具 —— 「就地覆盖」这条路必须弄对的两件事。

只有两个出口：

    is_solved(path)     这张图有没有 WCS（= 有没有被「星点解析」解算过）
    save_targets(src)   siril 的 `save` 该写哪个名字、实际落到哪个文件

为什么单独放一个文件，而不是各节点各写一份
------------------------------------------
1. `is_solved` 被两个节点用**相反**的方向：`星点解析` 拿它跳过"已经解算过"的帧，
   `测光法色彩校准` 拿它跳过"还没解算"的帧 —— 同一个判据写两份，早晚会不一致；
2. `save_targets` 的扩展名规则是**真机实测出来的**，写错一次就是
   "静默写到另一个文件、原图根本没改"，两个节点都会中招。

`save` 的扩展名规则（siril 1.4.4 真机实测，2026-10-10）
-------------------------------------------------------
    save "o.fit"    →  o.fit          ┐ 以小写 .fit/.fits/.fts 结尾
    save "o.fits"   →  o.fits         ├ → **原样使用**（就地覆盖能成立）
    save "o.fts"    →  o.fts          ┘
    save "o3"       →  o3.fit         ┐ 其它一律**追加 .fit**
    save "o2.tif"   →  o2.tif.fit     ├ （大小写敏感：大写 .FITS → .FITS.fit）
    save "o6.FITS"  →  o6.FITS.fit    ┘

结论：**「就地覆盖」只在源名是小写 FITS 后缀时成立**。其它情况下实际落盘是
`<主干>.fit` —— 报给引擎、传下游的路径**必须是它**，否则下游读到的还是
没被改动过的那份原图，而原文件存在 → 引擎判"成功"。静默出错，最坏的一种。
"""

import os

# 这几个后缀（**必须小写**），siril 会原样使用 → 真·就地覆盖；
# 其它后缀 / 没后缀，siril 一律在后面追加 `.fit`（写成另一个文件）。
SAVE_KEEP_EXTS = (".fit", ".fits", ".fts")


def wcs_state(path):
    """读 FITS 头，判断有没有 WCS —— 返回 **True / False / None**。

    - `True`  确认有 WCS（`PLTSOLVD` 为真，或 `CTYPE1` 带 `RA---`）；
    - `False` 确认**没有** WCS（头读到了，但两个标记都没有）；
    - `None`  **不知道**（没装 astropy / 文件不存在 / 不是 FITS 头 / 头坏了）。

    为什么要有"不知道"这一档：两个调用方要的处理正好相反。
    「星点解析」把"不知道"当没解算（宁可多解一次）；
    「测光法色彩校准」若把"不知道"当没解算去**跳过**，那 `.tif`、`.png`、
    刚生成还没写完的 FITS 就会全被静默跳过 —— 用户只会看到一句
    "全部跳过"，却不知道是自己选错了文件还是程序抽风。所以那边只跳
    **确认没有 WCS** 的帧，其余交给 siril 去报错（错误看得见）。

    `False` 这个值本身也是有用的：它说明"文件读得动、就是没解算"。
    """
    try:
        from astropy.io import fits
    except ImportError:
        return None
    try:
        with fits.open(path, memmap=False) as hdul:
            h = hdul[0].header
    except Exception:                                   # noqa: BLE001
        return None
    try:
        if bool(h.get("PLTSOLVD", False)):
            return True
    except Exception:                                   # noqa: BLE001
        pass
    ctype1 = str(h.get("CTYPE1", "") or "").upper()
    return True if "RA---" in ctype1 else False


def is_solved(path):
    """这张图是不是**确认**已经解算过（`wcs_state() is True`）。

    判据取两个（有一个就算"解过"）：
        `PLTSOLVD` 为真 —— siril / astrometry 解完都会写这个布尔卡；
        `CTYPE1` 里带 `RA---` —— 天球坐标系的标志（如 `RA---TAN-SIP`）。

    读不到头（没装 astropy / 文件损坏 / 不是 FITS）一律当"没解算过"处理
    —— 对「星点解析」是安全的那一侧（宁可多解一次，也别把该干的活跳过）。
    要区分"确认没有"和"不知道"，用 `wcs_state()`。
    """
    return wcs_state(path) is True


def save_targets(src):
    """这一帧的 `save` 怎么拼 —— 返回 `(交给 siril 的名字, 实际落盘路径)`。

    - 源名是小写 `.fit`/`.fits`/`.fts` → 两个都是**源路径本身**（就地覆盖）。
    - 其它（大写后缀 / `.tif` / `.png` / 没后缀…）→ 剥掉原后缀交给 siril
      （它补 `.fit`），**实际落盘 = `<主干>.fit`，不是原文件**。

    ⚠️ 不能把整条路径转小写再判（`str(src).lower().endswith(...)`）：
    siril 是**大小写敏感**的，大写 `.FIT` 会被它写成 `.FIT.fit` ——
    转小写就把这种情况误判成"能就地覆盖"，等于把要修的 bug 又带回来。
    只取扩展名本身跟**小写**名单比。
    """
    stem, ext = os.path.splitext(str(src))
    if ext in SAVE_KEEP_EXTS:
        return src, src
    return stem, stem + ".fit"
