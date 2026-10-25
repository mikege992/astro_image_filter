# -*- coding: utf-8 -*-
"""拉伸节点的公共读写 —— 读进来归一化到 0~1，写出去是 32 位浮点。

四个拉伸节点共用同一套口径（所以放一个文件，不各写一遍）：

    读：astropy 读第一份 2 维以上数据 → float32。
        峰値 > 1.5 判为 16 位口径（0~65535）→ 除 65535；
        否则判为 32 位口径（0~1）→ 原样。
        **为什么按峰値判而不看 BITPIX**：实测盘上大量"名义 16 位"的
        文件其实是 12/14 位数据（峰値几千），也有 float 文件装着 0~65535
        的老数据；BITPIX 在这些文件上都说自己是对的。峰値判据简单、
        且在模块内部闭环——我们自己写出去恒为 0~1，上游节点写出去
        恒为 16 位（`extract_ha_oiii` / `compose_color` 的 `to_u16`）。

    写：32 位浮点 FITS，值域 0~1（siril 拉伸输出同口径）。
        先写 `.tmp` 再 `os.replace`——半途断电不会留下半个产物文件，
        增量运行的账本（v0.9.37）也就不会把坏文件当成"已有产物"。

数组排布：单通道 `(H, W)`；彩色 `(C, H, W)`（astropy 读 FITS 彩色
就是 (3, H, W)，`rgb_split()` 也认这个排布）。
"""

import os

import numpy as np


def read_normalized(path):
    """读一张图 → `(数组 float32 已归一, 表头, 说明)`；失败第三项是原因。

    数组可能是 2 维（单通道）或 3 维（彩色，(C, H, W)）。
    """
    try:
        from astropy.io import fits
    except ImportError:
        return None, {}, "本机没有 astropy，读不了 FITS"
    try:
        with fits.open(str(path), memmap=False) as hdul:
            for hdu in hdul:
                data = getattr(hdu, "data", None)
                if data is not None and getattr(data, "ndim", 0) >= 2:
                    arr = np.asarray(data, dtype=np.float32)
                    header = hdu.header
                    break
            else:
                return None, {}, "文件里没有图像数据"
    except Exception as e:                                   # noqa: BLE001
        return None, {}, "读 FITS 失败：%s" % e

    arr = np.nan_to_num(arr, nan=0.0, posinf=1.0, neginf=0.0)
    finite = arr[np.isfinite(arr)]
    peak = float(finite.max()) if finite.size else 0.0
    if peak > 1.5:
        arr = arr * np.float32(1.0 / 65535.0)
        how = "16 位口径（峰 %.0f → 除 65535）" % peak
    else:
        how = "32 位口径（峰 %.3f，原样）" % peak
    return np.clip(arr, 0.0, 1.0), header, how


def split_channels(arr):
    """拆成 `(R, G, B)`；不是三通道返回 None。认 `(C,H,W)` 与 `(H,W,C)`。"""
    arr = np.asarray(arr)
    if arr.ndim != 3:
        return None
    s = arr.shape
    if s[0] in (3, 4) and s[0] < s[1] and s[0] < s[2]:
        return arr[0], arr[1], arr[2]          # FITS 常见的 (C, H, W)
    if s[-1] in (3, 4):
        return arr[..., 0], arr[..., 1], arr[..., 2]
    return None


def write_f32(path, arr, note=""):
    """写 32 位浮点 FITS（0~1）。先 `.tmp` 再 `os.replace`。"""
    try:
        from astropy.io import fits
    except ImportError:
        return False, "本机没有 astropy，写不了 FITS"
    arr = np.asarray(arr, dtype=np.float32)
    hdr = fits.Header()
    if note:
        # FITS 头只认可打印 ASCII：astropy 对非 ASCII 直接抛 ValueError
        # （v0.9.38 踩过——mtf 节点的中文备注把整个 process() 炸了）。
        # 中文备注照丢，只留英文/数字/符号。
        safe = "".join(ch for ch in str(note) if " " <= ch <= "~").strip()
        if safe:
            hdr["HISTORY"] = "canvas_module stretch: %s" % safe
    tmp = str(path) + ".tmp"
    try:
        fits.PrimaryHDU(arr, header=hdr).writeto(tmp, overwrite=True)
        os.replace(tmp, str(path))
    except OSError as e:
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except OSError:
            pass
        return False, "写 FITS 失败：%s" % e
    return True, ""


def product_path(ctx, suffix):
    """按引擎给的位置拼产物路径（`n<序号>_<后缀>.fit`，与其它节点同规矩）。"""
    folder = os.path.dirname(ctx.output) or ctx.work_dir
    return os.path.join(folder, "n%02d_%s.fit" % (int(ctx.index), suffix))
