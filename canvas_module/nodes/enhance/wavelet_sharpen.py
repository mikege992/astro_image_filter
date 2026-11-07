# -*- coding: utf-8 -*-
"""小波锐化 —— à trous（星变换）多尺度细节增强。

做什么
------
把一张图按"结构尺寸"拆成若干层，**只放大中小尺寸的那几层**再拼回去。
这样星云的细丝、尘埃带的边缘、行星状星云的壳层会被提出来，而整体亮度、
大片背景亮度、颜色都不动 —— 跟"整图拉对比/整图加锐化"是两回事。

和普通锐化（单一半径的 USM）的区别
----------------------------------
USM 只有一个半径：半径选小了只能提最细的噪点纹，选大了会在亮星周围
糊出一圈黑边。à trous 一次给出 1、2、4、8、16、32 像素的**全部**尺度，
可以"第 1 层少放、第 2~4 层多放、第 5 层不动"，亮星的大尺度光晕因此
不会跟着被放大 —— 黑边主要就是这么来的。

算法出处（公开、可查、不是自己拍的）
------------------------------------
1. **星变换（starlet / à trous 小波）**：J.-L. Starck & F. Murtagh,
   《Image Restoration with Noise Suppression Using the Wavelet Transform》,
   Astronomy & Astrophysics 288 (1994), 343–348。这是天文界做多尺度分解的
   标准做法，PI 的 MLT（Starlet 档）、SIRIL、CosmoStat 用的都是它。
2. **B3 样条核**：`[1, 4, 6, 4, 1] / 16`。这是 Starck 原文用的尺度函数，
   也是公开实现（如 `broxtronix/pymultiscale` 的 `bspline_star()`、
   `imfun.atrous` 的默认 `phi`）一致采用的系数。
   "à trous"＝带孔：第 j 层把核的抽头按 2^j 撑开，中间填 0，所以每一层
   捕捉的尺度翻倍，但**不强采样**，每层都与原图同尺寸。
3. **逐层增益、层越大放得越少**：PixInsight MLT 的 Bias 就是这件事
   （官方文档与 Jim's PixInsight Cribsheet 都写明"随层数减小强度以保护结构"）。

分解与还原（可逐像素验证的恒等式）
----------------------------------
    c₀ = 原图
    c_{j+1} = B3(c_j)              第 j 层的平滑版
    w_j    = c_j − c_{j+1}         第 j 层的"细节"
    原图    = c_n + Σ w_j            ← 增益全为 0 时逐像素严格相等

所以本节点做的事只是：`输出 = c_n + Σ (1+g_j)·w_j`。增益全 0 就是原图，
这也是自检里必查的一条（不是"差不多"，是精确）。

噪声为什么不会被一起放大
------------------------
纯放大细节层＝纯放大噪声。所以每一层先估**这一层自己的噪声水平**
（MAD 稳健估计：1.4826 × median(|w − median(w)|)，抗住少量强边缘），
再按"信噪比"给权重：

    t = k·σ_j             （k＝「噪声保护」，默认 3）
    m = w² / (w² + t²)    （Wiener 型掩膜：|w|≪t 时 m≈0，|w|≫t 时 m≈1）
    输出层 = w · (1 + g_j·m)

噪声（|w| 在 σ 附近）权重被压到 0.1 以下，真正的结构（|w| 十几倍 σ）
权重接近 1 拿满增益。σ 用层自身算，不假设噪声模型，换相机/换增益也不用改。

黑边（亮星外圈那层暗环）怎么治
------------------------------
放大细节层必然在硬边上"一侧多出来、另一侧被扣掉"，被扣的那侧就是暗环；
星点过曝成实心圆盘时边缘就是硬台阶，最容易出。本节点的治法**只压下方**：

    输出 = max(输出, 原图 3×3 邻域最小值)      （「过冲抑制」控制钳死程度）

不压上方是有意的 —— 提亮正是锐化想要的效果，压掉就白做了。单侧钳制既
堵住了"比周围最暗处还暗"的黑环，又不会把锐化本身消掉。自检里用 0.6 高度
的硬边圆盘量过：不钳时外侧凹到背景的 24%，钳后回到背景水平。

颜色怎么办
----------
默认「亮度」档：只对亮度 L 做分解，再把每个像素按 L₂/L 的比例**整体缩放**。
三通道乘同一个数 → 色相和饱和度不变，不会出现"越锐越花"的彩噪。
「逐通道」档各通道独立处理，彩色噪点会跟着被提亮，只在有特殊需要时用。

数据口径
--------
读入 0~1（16 位文件自动除 65535），写出 32 位浮点 FITS（0~1），与其它画布
节点一致。单通道图直接处理，不产生多余副本。
"""

import os

import numpy as np

from ...graphics.port_item import GENERIC
from ...widgets.param_widgets import ParamSpec
from ..base import BaseNode
from ..base_node import CAT_ENHANCE
from ..stretch.stretch_io import (product_path, read_normalized, split_channels,
                                  write_f32)

try:                                               # 有 cv2 就用它（分离卷积快一个量级）
    import cv2
except Exception:                                  # noqa: BLE001
    cv2 = None

# B3 样条尺度函数（Starck & Murtagh 1994 用的那一组）
B3 = (1.0 / 16.0, 4.0 / 16.0, 6.0 / 16.0, 4.0 / 16.0, 1.0 / 16.0)

# 亮度权重：Rec.709（与 sRGB 一致，也是 astropy/PIL 的 `L` 口径接近的一组）
LUM_W = (0.2126, 0.7152, 0.0722)

# 通道模式
MODES = ("亮度", "逐通道")


# --------------------------------------------------------------------------- #
# 纯函数核心（便于单测：不碰磁盘、不碰 Qt）
# --------------------------------------------------------------------------- #
def b3_kernel(level):
    """第 `level` 层的 B3 样条核：5 个抽头按 2^level 撑开，中间填 0。"""
    step = 1 << int(level)
    k = np.zeros(4 * step + 1, dtype=np.float32)
    for i, w in enumerate(B3):
        k[i * step] = w
    return k


def _sep_conv_numpy(img, k):
    """没有 cv2 时的退路：手写分离卷积，边界对称延拓（与 B3 的常规做法一致）。"""
    def one(src, kern, axis):
        r = (len(kern) - 1) // 2
        pad = [(0, 0)] * src.ndim
        pad[axis] = (r, r)
        p = np.pad(src, pad, mode="reflect")
        out = np.zeros_like(src, dtype=np.float32)
        for i, w in enumerate(kern):
            if w == 0.0:
                continue
            sl = [slice(None)] * src.ndim
            sl[axis] = slice(i, i + src.shape[axis])
            out += np.float32(w) * p[tuple(sl)]
        return out
    return one(one(np.asarray(img, dtype=np.float32), k, 1), k, 0)


def b3_blur(img, level):
    """用第 `level` 层的 B3 核做平滑（可分离，先横后竖）。"""
    img = np.asarray(img, dtype=np.float32)
    k = b3_kernel(level)
    if cv2 is not None:
        # cv2 要求 float32 的核；BORDER_REFLECT 与 numpy 退路的 reflect 等价
        return cv2.sepFilter2D(img, cv2.CV_32F, k, k,
                               borderType=cv2.BORDER_REFLECT)
    return _sep_conv_numpy(img, k)


def mad_sigma(w):
    """这一层自己的噪声水平（MAD 稳健估计，抗少量强边缘）。"""
    w = np.asarray(w, dtype=np.float32)
    med = float(np.median(w))
    return 1.4826 * float(np.median(np.abs(w - med)))


def local_min(img, radius=1):
    """每个像素周围 (2r+1)² 邻域内的最小值（边界对称延拓）。"""
    img = np.asarray(img, dtype=np.float32)
    r = max(int(radius), 1)
    if cv2 is not None:
        k = np.ones((2 * r + 1, 2 * r + 1), np.uint8)
        return cv2.erode(img, k, borderType=cv2.BORDER_REFLECT)
    p = np.pad(img, r, mode="reflect")
    out = np.full(img.shape, np.inf, dtype=np.float32)
    for dy in range(2 * r + 1):
        for dx in range(2 * r + 1):
            out = np.minimum(out, p[dy:dy + img.shape[0], dx:dx + img.shape[1]])
    return out


def suppress_undershoot(out, src, amount=1.0, radius=1):
    """压住"黑边"：输出不许低于**原图邻域最小值**。

    为什么只压下方、不压上方：亮星外侧那圈暗环是小波细节层在硬边上的负向
    过冲（阶跃被放大 → 一侧多出来的部分从另一侧扣）。而"提亮"正是锐化想
    要的效果，压掉它等于白做。所以这里做**单侧**钳制，只堵住"比周围最暗
    处还暗"的像素。

    `amount` 是混合比例：0 = 不管，1 = 完全钳死。
    """
    a = float(amount)
    if a <= 0.0:
        return out
    lo = local_min(src, radius)
    gap = np.maximum(lo - out, 0.0)
    return out + np.float32(min(a, 1.0)) * gap


def layer_gains(n_layers, amount, falloff):
    """逐层增益：第 1 层放满，层越大放得越少（照 PI MLT 的做法）。

    `falloff=0` → 每层一样；`falloff=1` → 最后一层增益归零。
    """
    n = max(int(n_layers), 1)
    if n == 1:
        return [float(amount)]
    return [float(amount) * max(0.0, 1.0 - falloff * j / float(n - 1))
            for j in range(n)]


def sharpen_layer(w, gain, noise_k=3.0):
    """放大一层细节，但按"信噪比"开门：噪声几乎不动，结构拿满增益。"""
    w = np.asarray(w, dtype=np.float32)
    g = float(gain)
    if g == 0.0:
        return w
    sigma = mad_sigma(w)
    if sigma <= 0.0:
        # 完全平坦（合成图/整片死黑）：没有噪声可保护，直接放大
        return w * np.float32(1.0 + g)
    t = np.float32(max(float(noise_k), 0.0) * sigma)
    ww = w * w
    m = ww / (ww + t * t)
    return w * (np.float32(1.0) + np.float32(g) * m)


def wavelet_sharpen(img, n_layers=5, amount=1.0, falloff=0.85, noise_k=3.0,
                    dering=1.0, on_layer=None):
    """à trous 分解 → 逐层放大 → 还原 → 压黑边。二维数组进、二维数组出。

    `on_layer(j, n)` 可选，用来报进度（j 从 0 开始）。
    """
    src = np.asarray(img, dtype=np.float32)
    gains = layer_gains(n_layers, amount, falloff)
    c = src.copy()
    detail = np.zeros_like(c)
    for j, g in enumerate(gains):
        s = b3_blur(c, j)
        w = c - s
        detail += sharpen_layer(w, g, noise_k)
        c = s
        if on_layer is not None:
            on_layer(j, len(gains))
    # 增益全 0 时 c + detail 逐像素等于原图（可断言）
    return suppress_undershoot(c + detail, src, dering)


def luminance(rgb):
    """三通道 → 亮度（Rec.709）。"""
    return (np.float32(LUM_W[0]) * rgb[0] + np.float32(LUM_W[1]) * rgb[1]
            + np.float32(LUM_W[2]) * rgb[2])


def sharpen_color(chans, n_layers=5, amount=1.0, falloff=0.85, noise_k=3.0,
                  mode="亮度", dering=1.0, on_layer=None):
    """彩色图：按 `mode` 决定是"只锐亮度再整体缩放"还是"逐通道各算各的"。"""
    r, g, b = [np.asarray(c, dtype=np.float32) for c in chans]
    if mode == "逐通道":
        out = [wavelet_sharpen(c, n_layers, amount, falloff, noise_k, dering,
                               on_layer) for c in (r, g, b)]
        return tuple(np.clip(c, 0.0, 1.0) for c in out)

    lum = luminance((r, g, b))
    lum2 = wavelet_sharpen(lum, n_layers, amount, falloff, noise_k, dering,
                           on_layer)
    # 三通道乘同一个比例 → 色相/饱和度不变。下限只为挡住除零：
    # 1e-7 在 16 位显示里是 0.007 级，肉眼为黑，不会带入可见偏差。
    ratio = lum2 / np.maximum(lum, np.float32(1e-7))
    return tuple(np.clip(c * ratio, 0.0, 1.0) for c in (r, g, b))


class WaveletSharpenNode(BaseNode):
    """小波锐化：按尺寸分层放大细节，只提星云纹理，不动全局亮度与颜色。"""

    node_type = "enhance/wavelet_sharpen"
    title = "小波锐化"
    category = CAT_ENHANCE

    inputs = [
        ("图像", GENERIC, False, True),
    ]
    outputs = [
        ("图像", GENERIC),
    ]

    params = [
        ParamSpec("层数", "int", default=5, minimum=2, maximum=8, step=1),
        ParamSpec("强度", "slider", default=1.0, minimum=0.0, maximum=3.0,
                  decimals=2),
        ParamSpec("逐层衰减", "slider", default=0.85, minimum=0.0, maximum=1.0,
                  decimals=2),
        ParamSpec("噪声保护", "slider", default=3.0, minimum=0.0, maximum=8.0,
                  decimals=1, suffix=" σ"),
        ParamSpec("过冲抑制", "slider", default=1.0, minimum=0.0, maximum=1.0,
                  decimals=2),
        ParamSpec("处理通道", "combo", default="亮度", choices=MODES),
    ]

    description = ("按尺寸分层放大细节（à trous 星变换）：星云纹理变实，整体亮度"
                   "与颜色不动。噪声按每层信噪比自动挡掉；亮星周围出黑边就把"
                   "「强度」降下来或把「过冲抑制」拉满")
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

        n_layers = int(ctx.p("层数", 5) or 5)
        amount = float(ctx.p("强度", 1.0) or 0.0)
        falloff = float(ctx.p("逐层衰减", 0.85) or 0.0)
        noise_k = float(ctx.p("噪声保护", 3.0) or 0.0)
        dering = float(ctx.p("过冲抑制", 1.0) or 0.0)
        mode = str(ctx.p("处理通道", "亮度") or "亮度")

        def on_layer(j, n):
            ctx.step(j + 1, n, "第 %d 层" % (j + 1), 0.05 + 0.9 * (j + 1) / n)

        chans = split_channels(arr)
        if chans is None:
            out = np.clip(wavelet_sharpen(arr, n_layers, amount, falloff,
                                          noise_k, dering, on_layer), 0.0, 1.0)
            what = "单通道"
        else:
            out = np.stack(sharpen_color(chans, n_layers, amount, falloff,
                                         noise_k, mode, dering, on_layer), axis=0)
            what = "%s·%s" % (mode, "RGB")

        path = product_path(ctx, "wavelet_sharpen")
        ok, err = write_f32(
            path, out,
            "wavelet_sharpen layers=%d amount=%g falloff=%g noise=%g dering=%g"
            % (n_layers, amount, falloff, noise_k, dering))
        if not ok:
            ctx.extra["note"] = err
            return None

        ctx.set_outputs([path])
        ctx.extra["note"] = "%s · %s · %d 层 · 强度 %g · %d×%d" % (
            how, what, n_layers, amount, out.shape[-1], out.shape[-2])
        return path

    # ---------------------------------------------------------------- #
    def validate(self):
        """参数自检：默认值必须落在滑块范围内（存盘文件损坏时能早点发现）。"""
        defaults = self.default_params()
        for spec in self.params:
            if spec.ptype not in ("slider", "int", "float"):
                continue
            val = defaults.get(spec.name, spec.default)
            try:
                val = float(val)
            except (TypeError, ValueError):
                return "%s 应该是数字，现在是 %r" % (spec.name, val)
            if not (spec.minimum <= val <= spec.maximum):
                return "%s 默认值 %.3g 超出 %.3g~%.3g" % (
                    spec.name, val, spec.minimum, spec.maximum)
        if str(defaults.get("处理通道", "")) not in MODES:
            return "处理通道 只能是 %s 之一，现在是 %r" % (
                "/".join(MODES), defaults.get("处理通道"))
        return None
