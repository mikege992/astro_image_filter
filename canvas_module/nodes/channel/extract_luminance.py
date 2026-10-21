# -*- coding: utf-8 -*-
"""分离亮度 —— 从一张彩色图里取出「不带颜色、只剩明暗」的那一层（L）。

先说清楚「L」到底是什么
----------------------
FITS 的第三维装的就是**亮度数字**，「红/绿/蓝」只是贴给每层的标签。
所以「L 层」不是一个新维度的东西，而是**把三个颜色层按某种规则折成一个明暗值**。
折法不同，出来的数值含义完全不同，这就是本节点给三档口径的原因。

三档口径
--------
   最大通道   max(R, G, B)
       天文圈最常用。暗弱星点如果只在某一个通道里冒出来，取平均会被另外两个
       通道拉低 → 找星时漏掉。取最大值是把"最亮的那个证据"留下。
       本项目的堆栈引擎就是这么做的（`astro_stack.py` 的 `frame_luma()`，
       注释原话是「避免暗弱星点被通道均值稀释」），选这一档与主程序同口径。
       ⚠️ 这是**工程取舍，不是物理亮度**：总光通量该按响应曲线加权积分。

   加权平均   0.2126R + 0.7152G + 0.0722B
       Rec.709 的亮度系数（作用于**线性** RGB）。接近人眼对三原色的敏感度：
       绿色权重最大，蓝色最小。想让"看起来的明暗"和别的软件一致就用这档。

   感知明度   Lab 色彩空间的 L*（0~100）
       由线性 Y 换算：`L* = 116·f(Y/Yn) − 16`，其中 `f(t)=t^(1/3)`（亮部）
       或 `7.787t + 16/116`（暗部）。它把人眼的**对数式**响应编进去了，
       暗部层次被拉开。适合直接拿去调曲线 / 看直方图。

★★ 关键区别：前两档输出是**线性**的，可以继续参与加法、缩放、叠合；
第三档输出是**非线性编码**过的，**绝对不能**和线性数据相加（会得到一张
既不是线性也不是 Lab 的怪图）。头卡里会给这档打 `COMMENT NONLINEAR`。

一个必须讲清的坑
----------------
从 RGB 算出来的 L **不能再叠回同一张彩色图**去"提细节"——那一步是

    新彩色 = 彩色 × (L / 彩色自己的明暗)

L 就是彩色自己算的，比值恒等于 1，画面一点都不会变。想让 L 真的带细节，
它必须来自**另一次曝光**（L 滤镜拍的那张，信噪比更高）。
本节点只负责"折出明暗"，不制造信息。

输入
----
3 通道彩色图（`(3,H,W)` 或 `(H,W,3)` 都认）；已经是单通道的图原样当 L 输出
（这时口径没有意义，结果行会照实说）。
"""

import os

import numpy as np

from ...graphics.port_item import GENERIC, MONO_FITS
from ...widgets.param_widgets import ParamSpec
from ..base import BaseNode
from ..base_node import CAT_CHANNEL
from .compose_color import normalize_scale
from .extract_ha_oiii import read_image, rgb_split

MODE_MAX = "最大通道"
MODE_WEIGHTED = "加权平均"
MODE_LAB = "感知明度"
MODES = (MODE_MAX, MODE_WEIGHTED, MODE_LAB)

# Rec.709 亮度系数（作用在**线性** RGB 上，不是 sRGB 编码值）
W_REC709 = (0.2126, 0.7152, 0.0722)

U16_MAX = 65535.0


# --------------------------------------------------------------------------- #
# 纯算术（不碰 Qt、不碰磁盘，单独可测）
# --------------------------------------------------------------------------- #
def luma_max(r, g, b):
    """逐元素取三通道最大值。"""
    return np.maximum(np.maximum(r, g), b)


def luma_weighted(r, g, b, weights=W_REC709):
    """线性加权平均（默认 Rec.709 系数）。"""
    wr, wg, wb = weights
    return (np.float32(wr) * r + np.float32(wg) * g + np.float32(wb) * b)


def lab_lightness(y):
    """线性亮度 `y`（0~1）→ Lab 明度 `L*`（0~100）。

    公式取自 CIE 1976 L*a*b* 的定义，白点取 `Yn=1`（即"最亮处为 100"）：

        f(t) = t^(1/3)                      t > (6/29)³ ≈ 0.008856
        f(t) = t/(3·(6/29)²) + 4/29         否则（暗部改线性段，避免无穷斜率）
        L*   = 116·f(t) − 16

    为什么要这个暗部分支：立方根在 0 附近斜率无穷大，纯黑附近的噪声会被
    放大成一片花花绿绿。线性段是 CIE 为了让暗部数值稳定而定的。
    """
    eps = (6.0 / 29.0) ** 3
    k = 1.0 / (3.0 * (6.0 / 29.0) ** 2)
    t = np.clip(y, 0.0, None).astype(np.float32)
    f = np.empty_like(t)
    np.cbrt(t, out=f)
    dark = t <= np.float32(eps)
    if dark.any():
        f[dark] = np.float32(k) * t[dark] + np.float32(4.0 / 29.0)
    return (np.float32(116.0) * f - np.float32(16.0)).astype(np.float32)


def compute(r, g, b, mode):
    """按口径算 L，返回 `(0~65535 的数组, 一句话说明, 是否非线性)`。"""
    if mode == MODE_WEIGHTED:
        v = luma_weighted(r, g, b)
        return np.clip(v, 0.0, U16_MAX), "加权平均 Rec.709（线性）", False
    if mode == MODE_LAB:
        y = np.clip(luma_weighted(r, g, b) / np.float32(U16_MAX), 0.0, 1.0)
        star = lab_lightness(y)
        # L* 是 0~100，映射回 16 位口径才能和别的图一样存
        return (star * np.float32(U16_MAX / 100.0),
                "感知明度 Lab L*（非线性，别与线性数据相加）", True)
    v = luma_max(r, g, b)
    return np.clip(v, 0.0, U16_MAX), "最大通道（线性）", False


def write_l_fits(path, arr, mode, nonlinear=False):
    """写单通道 16 位 FITS。头卡说明用的哪档口径。

    ⚠️ 头卡只许可打印 ASCII（astropy 遇中文直接抛），所以口径名在这里
    一律翻成英文，中文说明走 `ctx.extra["note"]`。
    """
    from astropy.io import fits

    names = {MODE_MAX: "MAX", MODE_WEIGHTED: "REC709", MODE_LAB: "LAB_L"}
    hdr = fits.Header()
    hdr["FILTER"] = ("L", "luminance channel")
    hdr["LUMAMODE"] = (names.get(mode, "MAX"), "luminance derivation")
    if nonlinear:
        hdr["COMMENT"] = "NONLINEAR: Lab L* encoded, do not add to linear data"
    hdr["HISTORY"] = "canvas_module extract_luminance (%s)" % names.get(mode, "MAX")
    data = np.clip(np.nan_to_num(np.asarray(arr, np.float32)), 0.0, U16_MAX)
    fits.PrimaryHDU(data.astype(np.uint16), header=hdr).writeto(
        str(path), overwrite=True)
    return data.shape


# --------------------------------------------------------------------------- #
# 节点
# --------------------------------------------------------------------------- #
class ExtractLuminanceNode(BaseNode):
    """一张彩色图 → 一张单通道 L。"""

    node_type = "channel/extract_luminance"
    title = "分离亮度"
    category = CAT_CHANNEL

    # 输入标 GENERIC：可能是 (3,H,W) 立方体、也可能是 (H,W,3)，
    # 甚至是已经灰度化的单通道图（原样当 L 输出）。
    inputs = [
        ("彩色", GENERIC, False, True),
    ]
    outputs = [
        ("L", MONO_FITS),
    ]

    params = [
        ParamSpec("口径", "combo", default=MODE_MAX, choices=MODES),
    ]

    description = ("从彩色图折出不带颜色的明暗层：最大通道（保暗弱星点）、"
                   "加权平均（接近人眼）、感知明度（Lab L*，适合调曲线）")

    # ---------------------------------------------------------------- #
    def process(self, ctx):
        src = ctx.first_input()
        if not src or not os.path.exists(src):
            ctx.extra["note"] = "没有输入素材"
            return None

        data, _header = read_image(src)
        if data is None:
            ctx.extra["note"] = "读不到图像数据（不是 FITS，或缺 astropy）"
            return None

        mode = str(ctx.p("口径", MODE_MAX) or MODE_MAX)
        if mode not in MODES:
            mode = MODE_MAX
        nonlinear = False

        if data.ndim == 2:
            # 已经是单通道：口径无从谈起，原样交出去（不假装做过换算）
            luma = normalize_scale(data)
            how = "输入本身就是单通道，原样作为 L"
            mode = MODE_MAX
        else:
            chans = rgb_split(data)
            if chans is None:
                ctx.extra["note"] = "通道布局认不出来：%s" % (data.shape,)
                return None
            r, g, b = [normalize_scale(np.asarray(c, np.float32)) for c in chans]
            luma, how, nonlinear = compute(r, g, b, mode)

        folder = os.path.dirname(ctx.output) or ctx.work_dir
        os.makedirs(folder, exist_ok=True)
        target = ctx.output or os.path.join(
            folder, "n%02d_luminance.fit" % int(ctx.index))
        try:
            h, w = write_l_fits(target, luma, mode, nonlinear)
        except Exception as e:                           # noqa: BLE001
            ctx.extra["note"] = "写 L 通道失败：%s" % e
            return None

        ctx.extra["note"] = "%s · %d×%d" % (how, w, h)
        ctx.set_outputs([target])
        return target

    # ---------------------------------------------------------------- #
    def validate(self):
        """口径必须是三档之一（存盘里可能留下旧值）。"""
        for p in self.params:
            if p.name == "口径" and p.default not in MODES:
                return "口径只能是：%s" % " / ".join(MODES)
        return None
