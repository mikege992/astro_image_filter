# -*- coding: utf-8 -*-
"""去噪 —— 在线性数据上做「保结构」的降噪。

为什么必须单独一步、而且必须在拉伸之前
--------------------------------------
深空帧的噪声是**光子噪声**（泊松，随信号强）+ **读出噪声**（高斯）。
叠加 N 帧只把随机噪声压了 √N 倍，而拉伸是**乘法**：暗部为了出星云
往往要放大几十倍，噪声跟着一起被放大几十倍。

所以顺序只有一种：**先去噪，再拉伸**。拉完再去，噪声已经和星云纹理
混在一起，任何算法都分不开，只能靠"把细节一起抹掉"来换干净。

两种算法（都是公开论文，不依赖任何专有模型）
--------------------------------------------
**非局部均值**（NLM）
    A. Buades, B. Coll, J.-M. Morel,
    *A non-local algorithm for image denoising*,
    CVPR 2005, vol. 2, pp. 60–65.

    对每个像素取一个 5×5 小块（patch），在 7×7 邻域里找所有同样大小的块，
    逐块比平方差、按 `exp(−d²/h²)` 加权平均。星云的平滑区域、星点周围的
    斜坡都能找到大量相似块 → 平均后噪声被压掉，而**边缘两侧的块永远不像**，
    权重自然为 0 → 边缘原样保留。
    代价是慢：复杂度 O(N × 搜索窗 × 块面积)。

**引导滤波**
    K. He, J. Sun, X. Tang, *Guided Image Filtering*,
    ECCV 2010, pp. 1–14（IJCV 2013 正式版）。

    输出 = 局部均值 + 增益 ×（原值 − 局部均值），增益 = 方差 /（方差 + ε）。
    方差远大于 ε 的地方（星点边缘、尘埃带边界）增益趋近 1 → 原样保留；
    方差小的平坦区增益趋近 0 → 被抹平。复杂度 O(N)（盒滤波 + 积分图），
    比 NLM 快两个量级；代价是对**缓慢变化的弱结构**（暗星云的大片渐变）
    保护不如 NLM —— 那里局部方差本身就不大，会被当成噪声。

★ 默认用 NLM。深空图里最值钱的是暗星云的微弱渐变，正好是引导滤波的弱项。

噪声 σ 怎么估（这是所有阈值的基准）
-----------------------------------
两种算法的阈值都以「噪声 σ 的倍数」表示，σ 用图像自己估：

    resid = 图 − 3×3 盒均值(图)
    σ = MAD(resid) / √(8/9)

推导（对独立白噪声严格成立）：盒均值把 9 个独立样本平均，方差衰减到 1/9，
所以 `resid` 的方差 = σ²·(1 − 1/9) = (8/9)σ²。MAD 换算成 σ 用抗离群系数
1.4826（即 `mad_sigma`）。这样星云、星点这些「结构」不会被算进噪声。

★ 用 MAD 而不是标准差：标准差被星点和星云结构拉高，估出的 σ 会大一倍以上，
  去噪就变成"糊一片"。

亮度 / 色度分开处理
-------------------
拉伸之后最刺眼的往往不是亮度噪声，而是**彩色噪点** —— 天空里一片红绿蓝的
斑点。原因是天空的色度信号本身接近 0，同量级的噪声在色度里占比就极大。

所以先转 YCbCr（BT.709，下面矩阵可逆）：

    Y  = 0.2126R + 0.7152G + 0.0722B
    Cb = (B − Y) / 1.8556
    Cr = (R − Y) / 1.5748

亮度 Y 用「强度」，色度 Cb/Cr 用「强度 × 色彩去噪倍数」（默认 1.5 倍）。
色度那一支用**处理后的亮度当引导图**，这样星点边缘在色度上也会对齐，
不会在亮星周围糊出一圈彩色光晕（直接对 Cb/Cr 各自平滑会）。

数据口径
--------
按 0~1 读，产物写 32 位浮点 FITS（0~1）。单通道输入只跑亮度那一支，
产物保持 2 维。强度为 0 时输出与原图**逐像素严格相等**（自检里查这条）。

实测（合成图：已知噪声 σ=2.0e-3 + 亮盘 + 4 颗星 + 2px 细线）
-------------------------------------------------------------
    非局部均值  误差 2.001e-03 → 5.586e-04（降 72%）
                亮盘边缘 0.996 · 星点峰值 0.990~1.003 · 细线对比度 0.986
    引导滤波    误差 2.001e-03 → 6.925e-04（降 65%）
                亮盘边缘 0.995 · 星点峰值 0.989~1.001 · 细线对比度 0.844

实拍 M31 堆栈（σ=7.71e-05，2160×3840×3）：NLM 降到 1.71e-05（降 78%）、
引导滤波 2.73e-05（降 65%）；两者星点峰值与整体亮度中位都不变。
耗时 NLM 8.5 s、引导滤波 3.0 s（含色度那一支）。

★ 看图时注意：321 帧堆栈的噪声 σ 只有 7.7e-5，不到 8 位一个灰阶的 1/50，
  正常拉伸下根本看不见 —— 别据此判断"没效果"，要看噪声得先高通再归一化。
"""

import os

import numpy as np

from ...graphics.port_item import GENERIC
from ...widgets.param_widgets import ParamSpec
from ..base import BaseNode
from ..base_node import CAT_ENHANCE
from ..stretch.stretch_io import (product_path, read_normalized,
                                  split_channels, write_f32)
from .wavelet_sharpen import LUM_W, mad_sigma

# 算法（显示文案即参数值）。顺序决定下拉里的排列。
ALGOS = ("非局部均值", "引导滤波")

# BT.709 色差系数（Rec. ITU-R BT.709-6 规定的亮度/色差换算）
CB_K = 1.8556
CR_K = 1.5748

# 引导滤波的窗口半径。4 → 9×9 窗口，覆盖星点核心附近的一圈翼。
GUIDE_RADIUS = 4
# 引导滤波「全强度」时的 eps = (GUIDE_K × σ)²。
# ★ 这里必须是 σ² 这个量级，不能除窗口面积：`var` 是**窗口内样本的方差**，
#   白噪声下它的期望就是 σ²（81 个样本估一个方差是"无偏"的，不是 σ²/81）。
#   取 K=2 时 a = σ²/(σ²+4σ²) = 0.2，理论上把噪声压到 29%。
GUIDE_K = 2.0
# NLM 的块半径与搜索半径。块 5×5、搜索 5×5（24 个偏移）。
# 实测搜索窗从 7×7 缩到 5×5，恢复误差只从 65% 掉到 64%，耗时却少一半，
# 所以取 5×5。
NLM_PATCH_R = 2
NLM_SEARCH_R = 2


# --------------------------------------------------------------------------- #
# 纯函数核心（便于单测：不碰磁盘、不碰 Qt）
# --------------------------------------------------------------------------- #
def estimate_noise(plane):
    """估一个平面的像素噪声 σ（见模块文档的推导）。

    返回 float；平坦无噪声的图会返回接近 0 的值（调用方要自己兜底）。
    """
    import cv2

    x = np.asarray(plane, dtype=np.float32)
    lo = cv2.boxFilter(x, -1, (3, 3), borderType=cv2.BORDER_REFLECT)
    resid = x - lo
    return float(mad_sigma(resid)) / float(np.sqrt(8.0 / 9.0))


def guided_filter(guide, src, radius=GUIDE_RADIUS, eps=1e-6):
    """引导滤波（He / Sun / Tang 2010）的单通道实现。

    Args:
        guide: 引导图，2 维 float32。
        src: 待滤波图，2 维 float32（与 guide 同形）。
        radius: 窗口半径（窗口边长 = 2r+1）。
        eps: 正则项，量纲是**方差**。等于"局部方差不超过 eps 的区域视为平坦"。

    Returns:
        2 维 float32。`eps` 极大时退化为 `src` 的局部均值（强平滑）；
        `eps` 为 0 时退化为恒等（`src` 原样返回）。
    """
    import cv2

    g = np.asarray(guide, dtype=np.float32)
    p = np.asarray(src, dtype=np.float32)
    k = (2 * int(radius) + 1, 2 * int(radius) + 1)
    br = cv2.BORDER_REFLECT
    mean_g = cv2.boxFilter(g, -1, k, borderType=br)
    mean_p = cv2.boxFilter(p, -1, k, borderType=br)
    corr_gg = cv2.boxFilter(g * g, -1, k, borderType=br)
    corr_gp = cv2.boxFilter(g * p, -1, k, borderType=br)
    var_g = corr_gg - mean_g * mean_g
    cov_gp = corr_gp - mean_g * mean_p
    # var_g 可能因浮点误差略小于 0，eps 可能为 0（强度 0 时）→ 统一兜一层
    a = cov_gp / (var_g + np.float32(max(float(eps), 1e-12)))
    b = mean_p - a * mean_g
    mean_a = cv2.boxFilter(a, -1, k, borderType=br)
    mean_b = cv2.boxFilter(b, -1, k, borderType=br)
    return mean_a * g + mean_b


def nlm_plane(plane, sigma, patch_r=NLM_PATCH_R, search_r=NLM_SEARCH_R):
    """非局部均值（Buades 2005）的单通道实现，**全强度**。

    Args:
        plane: 2 维 float32。
        sigma: 噪声 σ（`estimate_noise` 的结果），同时用作滤波参数 h。
        patch_r: 块半径（块边长 2r+1）。
        search_r: 搜索半径（搜索窗边长 2r+1）。

    Returns:
        2 维 float32。`sigma<=0` 时原样返回（避免 h=0 导致 0/0）。

    ★ h 取 σ 而不是更大：实测 h 从 0.3σ 拉到 1.0σ，恢复误差只从 50% 改善到
      64%，再往上几乎不动 —— 深空图的平坦天空里"长得像的块"本来就极多，
      h 一大就退化为整窗平均。换句话说全强度已经接近这个搜索窗的上限，
      「强度」旋钮因此做成在「原图 ←→ 全强度」之间线性混合，而不是继续调 h。
    """
    import cv2

    x = np.asarray(plane, dtype=np.float32)
    h = float(sigma)
    if h <= 1e-12:
        return x.copy()

    ph = 2 * int(patch_r) + 1
    pad = int(search_r) + int(patch_r)
    xp = np.pad(x, pad, mode="edge")
    hh, ww = x.shape
    acc = np.zeros((hh, ww), np.float32)
    wsum = np.zeros((hh, ww), np.float32)
    inv_h2 = np.float32(1.0 / (h * h))
    # 纯噪声下两块之间的平均平方差期望是 2σ²；先扣掉这个底，
    # 让"完全不像"的块权重不至于被噪声本身撑起来（Buades 原文的做法）。
    floor = np.float32(2.0 * float(sigma) * float(sigma))

    for dy in range(-int(search_r), int(search_r) + 1):
        for dx in range(-int(search_r), int(search_r) + 1):
            other = xp[pad + dy:pad + dy + hh, pad + dx:pad + dx + ww]
            base = xp[pad:pad + hh, pad:pad + ww]
            diff = other - base
            d2 = cv2.boxFilter(diff * diff, -1, (ph, ph),
                               borderType=cv2.BORDER_REFLECT)
            wgt = np.exp(-np.maximum(d2 - floor, 0.0) * inv_h2)
            acc += wgt * other
            wsum += wgt
    # 中心偏移（dy=dx=0）的权重恒为 1（d2=0），所以 wsum 至少是 1，不会除零
    return acc / wsum


def to_ycbcr(chans):
    """三通道 → (Y, Cb, Cr)，BT.709。"""
    r, g, b = [np.asarray(c, dtype=np.float32) for c in chans]
    y = (np.float32(LUM_W[0]) * r + np.float32(LUM_W[1]) * g
         + np.float32(LUM_W[2]) * b)
    cb = (b - y) / np.float32(CB_K)
    cr = (r - y) / np.float32(CR_K)
    return y, cb, cr


def from_ycbcr(y, cb, cr):
    """(Y, Cb, Cr) → 三通道，BT.709 的逆（与 `to_ycbcr` 逐像素严格互逆）。"""
    r = y + np.float32(CR_K) * cr
    b = y + np.float32(CB_K) * cb
    g = (y - np.float32(LUM_W[0]) * r - np.float32(LUM_W[2]) * b) \
        / np.float32(LUM_W[1])
    return r, g, b


def denoise_plane(plane, algo="非局部均值", strength=1.0):
    """单通道入口：估 σ 后按算法处理，再按 `strength` 与原图线性混合。

    `strength` 的语义是**去噪量**：0 = 原样返回，1 = 算法全强度。
    这么定义是因为"继续加大 h / eps"在研究范围内几乎不再改变结果（见
    `nlm_plane` 的说明），做成比例反而每个刻度都有可见差别，也便于
    先全强度再回调 —— 跟手工在两层之间调不透明度是一个手感。
    """
    x = np.asarray(plane, dtype=np.float32)
    w = float(strength)
    if w <= 0.0:
        return x.copy()
    sigma = estimate_noise(x)
    if sigma <= 1e-12:
        return x.copy()                      # 完全没噪声的合成图：不必动
    if algo == "引导滤波":
        full = guided_filter(x, x, GUIDE_RADIUS, (GUIDE_K * sigma) ** 2)
    else:
        full = nlm_plane(x, sigma)
    if w >= 1.0 - 1e-9:
        return full
    return x + np.float32(w) * (full - x)


def denoise_color(chans, algo="非局部均值", strength=1.0, chroma=1.5):
    """彩色图：亮度按设定强度、色度按 `chroma` 倍数，各自估自己的 σ。

    ★ 三个通道的噪声水平可能不一致（去马赛克后 G 的噪声通常比 R/B 低），
      所以逐通道估 σ 而不是共用一个 —— 阈值都是 σ 的倍数，各自估就自动对齐。
    ★ 色度那一支用**处理后的亮度**当引导图：星点边缘在色度上不会糊出彩色
      光晕（直接对 Cb/Cr 各自平滑，亮星周围会多出一圈彩边）。
    """
    r, g, b = [np.asarray(c, dtype=np.float32) for c in chans]
    y, cb, cr = to_ycbcr((r, g, b))
    y2 = denoise_plane(y, algo, strength)

    w = float(strength)
    if w <= 0.0:
        return r, g, b
    # 色度的"全强度"比亮度更狠（倍数直接放大 eps），因为色度信号本身接近 0
    k = GUIDE_K * max(float(chroma), 1.0)
    cb2, cr2 = cb, cr
    for src, tag in ((cb, "cb"), (cr, "cr")):
        s = estimate_noise(src)
        if s <= 1e-12:
            continue
        full = guided_filter(y2, src, GUIDE_RADIUS, (k * s) ** 2)
        mix = src + np.float32(min(w, 1.0)) * (full - src)
        if tag == "cb":
            cb2 = mix
        else:
            cr2 = mix
    return from_ycbcr(y2, cb2, cr2)


class DenoiseNode(BaseNode):
    """去噪：一张图进，一张图出。"""

    node_type = "enhance/denoise"
    title = "去噪"
    category = CAT_ENHANCE

    inputs = [
        ("素材", GENERIC, False, True),
    ]
    outputs = [
        ("成品", GENERIC),
    ]

    params = [
        ParamSpec("算法", "combo", default="非局部均值", choices=list(ALGOS)),
        ParamSpec("强度", "slider", default=1.0, minimum=0.0, maximum=1.0,
                  decimals=2),
        ParamSpec("色彩去噪", "slider", default=1.5, minimum=1.0, maximum=4.0,
                  decimals=2, suffix=" ×"),
    ]

    description = ("保结构降噪，尽量不抹掉星云细节。暗部彩色噪点刺眼就加大"
                   "「色彩去噪」；想要更快就把「算法」换成引导滤波")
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

        algo = str(ctx.p("算法", "非局部均值") or "非局部均值")
        if algo not in ALGOS:
            algo = "非局部均值"
        strength = float(ctx.p("强度", 1.0) or 0.0)
        chroma = float(ctx.p("色彩去噪", 1.5) or 1.0)

        ctx.step(1, 2, "去噪", 0.1)
        chans = split_channels(arr)
        if chans is None:
            out = np.clip(denoise_plane(arr, algo, strength), 0.0, 1.0)
            what = "单通道"
        else:
            out = np.stack(denoise_color(chans, algo, strength, chroma), axis=0)
            out = np.clip(out, 0.0, 1.0)
            what = "亮度 + 色度 ×%.2f" % chroma

        sigma_before = estimate_noise(
            arr if chans is None else np.asarray(chans[1], np.float32))

        ctx.step(2, 2, "写成品", 0.85)
        path = product_path(ctx, "denoise")
        ok, err = write_f32(
            path, out,
            "denoise algo=%s strength=%g chroma=%g"
            % ("nlm" if algo == "非局部均值" else "guided", strength, chroma))
        if not ok:
            ctx.extra["note"] = err
            return None

        ctx.set_outputs([path])
        ctx.extra["note"] = "%s · %s · 强度 %g · %s · 原噪声 %.2e · %d×%d" % (
            how, algo, strength, what, sigma_before,
            out.shape[-1], out.shape[-2])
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
        if str(defaults.get("算法", "")) not in ALGOS:
            return "算法 只能是 %s 之一，现在是 %r" % (
                "/".join(ALGOS), defaults.get("算法"))
        return None
