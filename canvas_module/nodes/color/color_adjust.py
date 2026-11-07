# -*- coding: utf-8 -*-
"""色彩微调 —— 饱和度 / 对比度（在 CIE L*a*b* 里做，不动色相）。

做什么
------
两件事，都在**感知均匀**的色彩空间里做，所以"加饱和"不会把暗部压死、
"加对比"不会把颜色一起推歪：

1. **饱和度**：把 a、b 两个色度分量按同一比例放大/缩小。
   L*a*b* 里 a、b 是笛卡尔坐标，到中性轴的距离 C=√(a²+b²) 就是彩度，
   角度 h=atan2(b,a) 就是色相。a、b 同乘以 s → C 变 s 倍、**h 一点不变**。
   这是"只动饱和度、不偏色"最干净的定义。
2. **对比度**：只动 L（明度），按"围绕中间调枢轴的幂曲线"压暗影、提亮部。

为什么用 L*a*b* 而不是直接在 RGB 上乘
--------------------------------------
在 RGB 上直接乘一个系数，通道之间会互相挤到 0 或 1，饱和的星点会先掉
一种颜色、色相整个跑掉（"越调越花"就是这么来的）。L*a*b* 把"亮多少"
和"有多彩"拆成两组独立的量，分开动互不干扰。

算法出处（公开、可查）
----------------------
1. **CIE 1976 L*a*b***：国际照明委员会标准色彩空间，明度与色度分离。
2. **sRGB ↔ XYZ 转换矩阵**：IEC 61966-2-1（sRGB 标准）给出的 D65 基色矩阵，
   本文件用的是 Bruce Lindbloom 公开发表、被广泛引用的那一组数值。
3. **枢轴幂曲线**：编辑器里通用的"对比度（带枢轴）"。它把 0、枢轴、1 三个点
   钉住不动，枢轴处的斜率正好等于参数 γ —— 所以 γ=1 是原样，γ>1 就是加对比，
   而且**永远不裁**（0 还是 0，1 还是 1）。

**枢轴自动取图像明度中位**（见 `auto_pivot`），不设手动旋钮。原因：深空图的
明度中位常在 0.2~0.3，若按常规取固定的 0.5 当枢轴，加对比等于把整张图往下压，
用户看到的是"变暗"而不是"对比变高"。放在中位上，天空亮度原地不动、亮处往上
走，才是"拉对比度"该有的样子。想要别的枢轴，用「曲线」节点。

「保护已饱和」为什么默认开
--------------------------
真实星点的核心本来就接近色域边界，再乘 1.5 会直接撞出去被裁，结果就是
核心变色。开启后按 `w = 1/(1+(C/30)²)` 给权重：彩度低的地方按满强度加，
彩度已经很高的地方几乎不再加。这就是通常说的"自然饱和度（vibrance）"。

数据口径
--------
读入 0~1，写出 32 位浮点 FITS（0~1），与其它画布节点一致。
单通道图没有颜色可分，只做对比度，不做饱和度。
"""

import os

import numpy as np

from ...graphics.port_item import GENERIC
from ...widgets.param_widgets import ParamSpec
from ..base import BaseNode
from ..base_node import CAT_COLOR
from ..stretch.stretch_io import (product_path, read_normalized, split_channels,
                                  write_f32)

# sRGB(D65) → XYZ，IEC 61966-2-1 / Bruce Lindbloom 公开发表的数值
M_RGB2XYZ = np.array([[0.4124564, 0.3575761, 0.1804375],
                      [0.2126729, 0.7151522, 0.0721750],
                      [0.0193339, 0.1191920, 0.9503041]], dtype=np.float32)
M_XYZ2RGB = np.linalg.inv(M_RGB2XYZ.astype(np.float64)).astype(np.float32)
# D65 参考白
WHITE = np.array([0.95047, 1.00000, 1.08883], dtype=np.float32)

# CIE 定义里那个分段的常数
_EPS = 216.0 / 24389.0          # (6/29)³
_KAPPA = 24389.0 / 27.0

# 「保护已饱和」的拐点：彩度到 60 时只给一半强度，再往上迅速收敛。
# （L*a*b* 里彩度 0~128；星云常在 10~40，高饱和星点 80 以上）
VIBRANCE_C0 = 60.0


# --------------------------------------------------------------------------- #
# 纯函数核心（便于单测：不碰磁盘、不碰 Qt）
# --------------------------------------------------------------------------- #
def rgb_to_lab(rgb):
    """`(3,H,W)` 或 `(3,N)` 的 0~1 RGB → L*a*b*（L 0~100，a/b 约 ±128）。"""
    rgb = np.asarray(rgb, dtype=np.float32)
    flat = rgb.reshape(3, -1)
    xyz = np.einsum("ij,jn->in", M_RGB2XYZ, flat) / WHITE[:, None]

    f = np.where(xyz > _EPS, np.cbrt(np.maximum(xyz, 0.0)),
                 xyz * (_KAPPA / 116.0) + 16.0 / 116.0)
    fx, fy, fz = f
    lab = np.stack([116.0 * fy - 16.0, 500.0 * (fx - fy), 200.0 * (fy - fz)])
    return lab.reshape((3,) + rgb.shape[1:])


def lab_to_rgb(lab):
    """L*a*b* → 0~1 的 RGB（已裁到色域内）。"""
    lab = np.asarray(lab, dtype=np.float32)
    flat = lab.reshape(3, -1)
    l, a, b = flat

    fy = (l + 16.0) / 116.0
    fx = fy + a / 500.0
    fz = fy - b / 200.0
    f = np.stack([fx, fy, fz])
    f3 = f * f * f
    xyz = np.where(f3 > _EPS, f3, (116.0 * f - 16.0) / _KAPPA) * WHITE[:, None]

    rgb = np.einsum("ij,jn->in", M_XYZ2RGB, xyz)
    return np.clip(rgb.reshape((3,) + lab.shape[1:]), 0.0, 1.0)


def contrast_curve(x, gamma=1.0, pivot=0.5):
    """枢轴幂曲线：0→0、pivot→pivot、1→1，pivot 处斜率 = gamma，永不裁。

    `gamma>1` 加对比（暗更暗、亮更亮），`gamma<1` 减对比，`gamma=1` 原样。
    """
    x = np.asarray(x, dtype=np.float32)
    p = float(np.clip(pivot, 1e-4, 1.0 - 1e-4))
    g = float(max(gamma, 1e-3))
    if abs(g - 1.0) < 1e-6:
        return x.copy()
    lo = p * np.power(np.clip(x, 0.0, None) / p, g)
    hi = 1.0 - (1.0 - p) * np.power(np.clip(1.0 - x, 0.0, None) / (1.0 - p), g)
    return np.where(x < p, lo, hi).astype(np.float32)


def auto_pivot(luminance_01):
    """把枢轴放在图像的明度中位上（深空图通常就是天空电平）。

    为什么不用固定的 0.5：深空图的明度中位常在 0.2~0.3，拿 0.5 当枢轴加对比，
    等于把整张图往下压 —— 看起来是"变暗"而不是"对比变高"。放在中位上，
    天空亮度原地不动、亮处往上走，这才是用户说的"拉对比度"。
    """
    p = float(np.median(luminance_01))
    return float(np.clip(p, 0.02, 0.90))


def scale_chroma(a, b, amount=1.0, protect=True):
    """a、b 同乘一个系数（色相不变）；`protect` 时按彩度自动收力。"""
    a = np.asarray(a, dtype=np.float32)
    b = np.asarray(b, dtype=np.float32)
    s = float(amount)
    if abs(s - 1.0) < 1e-6:
        return a, b
    if not protect:
        return a * np.float32(s), b * np.float32(s)
    c = np.sqrt(a * a + b * b)
    w = 1.0 / (1.0 + (c / np.float32(VIBRANCE_C0)) ** 2)
    k = np.float32(1.0) + (np.float32(s) - np.float32(1.0)) * w
    return a * k, b * k


def adjust_color(rgb, saturation=1.0, contrast=1.0, pivot=None, protect=True):
    """三通道一起调：先按 L 做对比度，再按 a/b 做饱和度。返回 `(3,H,W)`。

    `pivot=None` 表示自动取图像明度中位（见 `auto_pivot`）。
    """
    lab = rgb_to_lab(rgb)
    l01 = np.clip(lab[0], 0.0, 100.0) / 100.0
    if abs(float(contrast) - 1.0) > 1e-6:
        p = auto_pivot(l01) if pivot is None else pivot
        lab[0] = contrast_curve(l01, contrast, p) * 100.0
    lab[1], lab[2] = scale_chroma(lab[1], lab[2], saturation, protect)
    return lab_to_rgb(lab)


class ColorAdjustNode(BaseNode):
    """色彩微调：饱和度与对比度分开调，色相不会被带歪。"""

    node_type = "color/adjust"
    title = "色彩微调"
    category = CAT_COLOR

    inputs = [
        ("图像", GENERIC, False, True),
    ]
    outputs = [
        ("图像", GENERIC),
    ]

    params = [
        ParamSpec("饱和度", "slider", default=1.0, minimum=0.0, maximum=3.0,
                  decimals=2),
        ParamSpec("对比度", "slider", default=1.0, minimum=0.2, maximum=3.0,
                  decimals=2),
        ParamSpec("保护已饱和", "check", default=True),
    ]

    description = ("饱和与对比分开调，色相不动：饱和度只放大彩度，对比度只动明度、"
                   "且围绕图像明度中位拉开，所以天空亮度不变。星点层用它提饱和度和对比度")
    needs_siril = False

    # ---------------------------------------------------------------- #
    def process(self, ctx):
        src = ctx.first_input()
        if not src or not os.path.exists(src):
            ctx.extra["note"] = "没有输入素材"
            return None

        arr, _header, how = read_normalized(src)
        if arr is None:
            ctx.extra["note"] = how
            return None

        sat = float(ctx.p("饱和度", 1.0) or 0.0)
        con = float(ctx.p("对比度", 1.0) or 1.0)
        protect = bool(ctx.p("保护已饱和", True))

        chans = split_channels(arr)
        if chans is None:
            ctx.step(1, 2, "对比度", 0.3)
            out2 = contrast_curve(arr, con, auto_pivot(arr))
            ctx.step(2, 2, "收尾", 0.9)
            out = np.clip(out2, 0.0, 1.0)
            what = "单通道·只做对比度"
        else:
            ctx.step(1, 2, "转 L*a*b* 并调色", 0.3)
            out = adjust_color(np.stack([np.asarray(c, np.float32)
                                         for c in chans], axis=0),
                               sat, con, None, protect)
            ctx.step(2, 2, "收尾", 0.9)
            what = "RGB"

        path = product_path(ctx, "color_adjust")
        ok, err = write_f32(
            path, out,
            "color_adjust sat=%g contrast=%g protect=%d"
            % (sat, con, 1 if protect else 0))
        if not ok:
            ctx.extra["note"] = err
            return None

        ctx.set_outputs([path])
        ctx.extra["note"] = "%s · %s · 饱和 %g · 对比 %g · %d×%d" % (
            how, what, sat, con, out.shape[-1], out.shape[-2])
        return path

    # ---------------------------------------------------------------- #
    def validate(self):
        """参数自检：默认值必须落在滑块范围内。"""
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
        if not isinstance(defaults.get("保护已饱和"), bool):
            return "保护已饱和 应该是开关值"
        return None
