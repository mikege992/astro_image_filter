# -*- coding: utf-8 -*-
"""缩星 —— 把所有星点按同一比例缩小，常用于星点太肥、盖住星云细节的场合。

做什么
------
输入一张**星点图**（「星点分离」的第 2 口，或任何以星点为主的图），输出同样
画幅的缩星图。原来直径 8px 的星点缩成约 6px，亮星峰值保持不变——只收半径，
不降亮度。

为什么放在「星点分离」之后
--------------------------
缩星必须作用在**只有星点**的层上：整幅图直接缩会把星云、星系的暗部结构
一起啃掉（那是形态学腐蚀的固有行为）。先分离、再缩星、再回贴，才能只动星点。

算法（灰度形态学腐蚀 + 峰值补偿，公开方法）
-------------------------------------------
    e = erode(star, 椭圆结构元半径 r)     # 光斑收缩约 r 像素
    e = e × (峰值(star) / 峰值(e))         # 峰值拉回，亮度不降
    out = star×(1−强度) + e×强度           # 强度做渐变，弱星掉太多就调低

腐蚀取局部最小值，所有亮斑按同一结构元收缩——这就是"所有星按同一比例缩"。
峰值补偿避免整层变暗；强度 < 1 时是半缩，能保住更多弱星。

两个旋钮都是 0 时逐像素恒等（自检里有这条）。

数据口径
--------
读入 0~1，写出 32 位浮点 FITS（0~1），与其它画布节点一致。逐通道独立腐蚀，
单通道输入保持 2 维。
"""

import os

import numpy as np

from ...graphics.port_item import GENERIC
from ...widgets.param_widgets import ParamSpec
from ..base import BaseNode
from ..base_node import CAT_STAR
from ..stretch.stretch_io import product_path, read_normalized, write_f32

try:
    import cv2
except Exception:                                           # noqa: BLE001
    cv2 = None
try:
    from scipy import ndimage as _ndi
except Exception:                                           # noqa: BLE001
    _ndi = None


def as_stack(arr):
    """统一成 `(C, H, W)`；单通道是 C=1。判据与 star_reblend 一致。"""
    a = np.asarray(arr, dtype=np.float32)
    if a.ndim == 2:
        return a[None, ...]
    if a.ndim != 3:
        raise ValueError("只认 2 维或 3 维图像，收到 %d 维" % a.ndim)
    if a.shape[-1] in (3, 4) and a.shape[-1] < a.shape[0] and a.shape[-1] < a.shape[1]:
        return np.moveaxis(a, -1, 0)
    return a


def _erode(plane, radius):
    """半径 r 的椭圆结构元灰度腐蚀。优先 cv2，退化到 scipy，再退化到分块最小值。"""
    r = int(radius)
    if r <= 0:
        return plane.copy()
    k = 2 * r + 1
    if cv2 is not None:
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))
        return cv2.erode(plane, kernel)
    if _ndi is not None:
        yy, xx = np.ogrid[-r:r + 1, -r:r + 1]
        kernel = (xx * xx + yy * yy) <= r * r
        return _ndi.grey_erosion(plane, footprint=kernel, mode="nearest").astype(np.float32)
    # 最后兜底： separable 最小值滤波（先纵后横）
    pad = np.pad(plane, ((r, r), (0, 0)), mode="edge")
    v = np.stack([pad[i:i + plane.shape[0]] for i in range(k)], axis=0).min(axis=0)
    pad = np.pad(v, ((0, 0), (r, r)), mode="edge")
    return np.stack([pad[:, j:j + plane.shape[1]] for j in range(k)], axis=1).min(axis=1).astype(np.float32)


def shrink_stars(stars, amount=2.0, strength=1.0):
    """核心：所有星点按同一比例缩。两个旋钮为 0 时逐像素恒等。

    Args:
        stars: 星点图，`(C,H,W)` 或 `(H,W)`。
        amount: 腐蚀半径（像素）。0 = 不缩。
        strength: 缩星强度 0~1。0 = 原样，1 = 完全缩；调低可保住弱星。
    """
    s = as_stack(stars)
    a = float(amount)
    w = float(strength)
    if a <= 0 or w <= 0:
        return s.copy()
    r = int(round(a))
    if r <= 0:
        return s.copy()
    w = min(w, 1.0)
    out = np.empty_like(s)
    for c in range(s.shape[0]):
        src = s[c]
        peak = float(np.max(src)) if src.size else 0.0
        if not np.isfinite(peak) or peak <= 0:
            out[c] = src
            continue
        e = _erode(src, r)
        pe = float(np.max(e))
        if np.isfinite(pe) and pe > 1e-8:
            e = e * np.float32(peak / pe)             # 峰值补偿：只缩半径，不降亮度
        e = np.clip(e, 0.0, 1.0)
        out[c] = np.clip(src * np.float32(1.0 - w) + e * np.float32(w), 0.0, 1.0)
    return out


class StarReduceNode(BaseNode):
    """缩星：星点图 → 缩星图。接在星点分离第 2 口与星点回贴之间。"""

    node_type = "star/star_reduce"
    title = "缩星"
    category = CAT_STAR

    inputs = [
        ("星点图", GENERIC, False, True),
    ]
    outputs = [
        ("缩星图", GENERIC),
    ]

    params = [
        ParamSpec("缩星量", "slider", default=2.0, minimum=0.0, maximum=6.0,
                  decimals=1, suffix=" px"),
        ParamSpec("强度", "slider", default=1.0, minimum=0.0, maximum=1.0,
                  decimals=2),
    ]

    description = ("把所有星点按同一比例缩小，亮星峰值不变。必须接在「星点分离」"
                   "的星点图这一路上，别接整幅图。「缩星量」是缩几个像素，"
                   "「强度」调低可保住弱星；两个都为 0 等于没缩")
    needs_siril = False

    # ---------------------------------------------------------------- #
    def process(self, ctx):
        src = ctx.first_input()
        if not src or not os.path.exists(src):
            ctx.extra["note"] = "没有输入星点图"
            return None
        arr, _header, how = read_normalized(src)
        if arr is None:
            ctx.extra["note"] = how
            return None

        amount = float(ctx.p("缩星量", 2.0) or 0.0)
        strength = float(ctx.p("强度", 1.0) or 0.0)

        ctx.step(1, 2, "缩星", 0.4)
        out = shrink_stars(arr, amount, strength)

        ctx.step(2, 2, "写产物", 0.8)
        path = product_path(ctx, "star_reduce")
        ok, err = write_f32(path, out,
                            "star_reduce amount=%.2f strength=%.2f" % (amount, strength))
        if not ok:
            ctx.extra["note"] = err
            return None

        ctx.set_outputs([path])
        ctx.extra["note"] = ("%s · 缩星量 %.1fpx 强度 %.2f · %d×%d"
                             % (how, amount, strength,
                                out.shape[-1], out.shape[-2]))
        return path

    # ---------------------------------------------------------------- #
    def validate(self):
        defaults = self.default_params()
        for spec in self.params:
            if spec.ptype not in ("slider", "int", "float"):
                continue
            try:
                val = float(defaults.get(spec.name, spec.default))
            except (TypeError, ValueError):
                return "%s 应该是数字，现在是 %r" % (
                    spec.name, defaults.get(spec.name))
            if not (spec.minimum <= val <= spec.maximum):
                return "%s 默认值 %.3g 超出 %.3g~%.3g" % (
                    spec.name, val, spec.minimum, spec.maximum)
        return None
