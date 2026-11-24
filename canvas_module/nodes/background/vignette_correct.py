# -*- coding: utf-8 -*-
"""渐晕校正 —— 修掉"中心亮、四边暗"的光学衰减。

为什么背景提取修不掉它
----------------------
背景提取拟合的是**天光梯度**（光害、月光，尺度大、幅度小），渐晕是**镜头的
余弦四次衰减**（中心最亮、四角最暗，幅度可达 20~40%）。两者的形状都能用
低阶多项式描述，但背景提取带「星云保护」—— 星云占满画面时，边缘的取样块
全部被判成星云剔掉，剩下的块只在中部，RBF 只能外推，边缘根本约束不到。

M31 实测：左边缘亮度 0.0956、右边缘 0.1016、中部 0.1108，边缘比中心暗
14%。背景提取扣完这 14% 还在，拉伸后就是一圈明显的暗带。

为什么取"分位"而不是"中位"
--------------------------
块中值在星云上会被抬起来。渐晕是光学量，只跟位置有关 —— 所以每块取
**低分位**（默认 20%）：天空像素一定比星云暗，20% 分位天然落在天空上，
星云再厚也带不偏（前提是块里天空像素超过 20%，M31 这种占满画面的也满足）。

为什么三通道共用同一个形状
--------------------------
渐晕是镜头和滤镜的**几何衰减**，不是颜色的性质。三个通道各自拟合一遍，
各自的噪声和星云污染会让形状产生细微差别，除回去时把背景搞出彩色斑块。
所以：用亮度取一个形状，三通道都除它。

为什么要在**线性域**除
----------------------
渐晕是乘性的（`测得 = 真值 × 衰减`），只有线性域里"相除"才是正确的反演。
拉伸之后数据被压成对数样，再除会过校正中心、欠校正边缘。

数据口径
--------
按 0~1 读，产物写 32 位浮点 FITS（0~1）。方案不可信时不写文件、返回 None
（可用块少于拟合所需项数、或拟合出来的面没有梯度）。
"""

import os

import numpy as np

from ...graphics.port_item import GENERIC
from ...widgets.param_widgets import ParamSpec
from ..base import BaseNode
from ..base_node import CAT_BG
from ..stretch.stretch_io import (product_path, read_normalized,
                                  split_channels, write_f32)
from ..enhance.wavelet_sharpen import luminance, mad_sigma
from .background_extract import upsample

NB_DEFAULT = 24
NB_MIN, NB_MAX = 8, 64
PCT_DEFAULT = 20.0
DEG_DEFAULT = 2
K_DEFAULT = 2.5

# 块里至少要有这么多像素才取分位（太少分位不稳）。
MIN_BLOCK_PX = 32

# 修正幅度上限：最暗处相对中位最多补这么多。
# ★ 星云和渐晕都是低频，星云占满画面时**本质上分不开** —— 星云会把中部的块
#   抬高，拟合误判成"中心更亮"，除回去连带把星云压掉（实测压 20%）。
#   实测真实设备的渐晕极限约 35%，所以超过就按比例压回来：宁可**欠校正**
#   （四周还剩一点暗），也不要**过校正**（把星云削平、把背景弄出亮角）。
DECAY_MAX = 0.35


# --------------------------------------------------------------------------- #
# 算法
# --------------------------------------------------------------------------- #
def block_percentile(y, n, pct):
    """切成 n×n 块，每块取 pct 分位。返回 (n,n)，像素不足的块为 NaN。"""
    y = np.asarray(y, np.float32)
    h, w = y.shape
    out = np.full((n, n), np.nan, np.float32)
    yi = np.linspace(0, h, n + 1).astype(np.int64)
    xi = np.linspace(0, w, n + 1).astype(np.int64)
    for i in range(n):
        y0, y1 = yi[i], max(yi[i] + 1, yi[i + 1])
        band = y[y0:y1]
        for j in range(n):
            x0, x1 = xi[j], max(xi[j] + 1, xi[j + 1])
            v = band[:, x0:x1].ravel()
            v = v[np.isfinite(v)]
            if v.size >= MIN_BLOCK_PX:
                out[i, j] = float(np.percentile(v, pct))
    return out


def _terms(u, v, deg):
    """二维多项式基：1, u, v, u², uv, v², …（deg 阶共 (deg+1)(deg+2)/2 项）。"""
    t = [np.ones_like(u)]
    for d in range(1, deg + 1):
        for i in range(d + 1):
            t.append(u ** (d - i) * v ** i)
    return np.stack(t, axis=-1)


def _low_mad_sigma(g, finite, med):
    """只用「比中位暗的那一半」估离散度。

    ★ 不能用全体的 MAD：星云是**让块变亮**的，星云占多数时会把 MAD 撑大两三倍，
      门槛跟着抬高，于是星云块照样混进拟合，把中心估得比真值高一倍多，除回去
      连星云一起压掉。渐晕只会让块变**暗**，所以看暗半侧才是纯天空的离散度。
    """
    lo = g[finite & (g <= med)]
    if lo.size < 4:
        return mad_sigma(g[finite])
    return 1.4826 * float(np.median(med - lo))


def fit_vignette(g, deg=DEG_DEFAULT, protect=True, k=K_DEFAULT, rounds=3):
    """把块分位拟合成一个渐晕面（归一化到中位=1）。

    星云保护分两轮，缺一轮就会过校正：
      第一轮按「值本身」剔 —— `g < 中位 + k·MAD`，剔掉整块被星云占住的；
      第二轮按「残差」剔 —— 拟合一次后，正残差明显的块是被星云**抬了一点点**
      的中部块，它们没超过第一轮的门槛，却足以把二次项顶反，让外推到中心的
      面高出真值一倍多。

    返回 (surf_n×n, 实际阶数, 用到的块数, 失败原因)。
    """
    n = g.shape[0]
    finite = np.isfinite(g)
    if int(finite.sum()) < 4:
        return None, deg, 0, "有效取样块太少（%d 块）" % int(finite.sum())

    yy, xx = np.mgrid[0:n, 0:n]
    u = ((xx + 0.5) / n - 0.5).astype(np.float64)
    v = ((yy + 0.5) / n - 0.5).astype(np.float64)

    med = float(np.nanmedian(g))
    ok = finite.copy()
    if protect:
        sig = _low_mad_sigma(g, finite, med)
        if sig > 0:
            ok &= g < med + float(k) * sig      # 只留天空块，剔掉星云块

    # 块不够就降阶：2 阶要 6 项，1 阶要 3 项
    use = int(deg)
    while use >= 1:
        need = (use + 1) * (use + 2) // 2
        if int(ok.sum()) >= need:
            break
        use -= 1
    if use < 1:
        return None, deg, int(ok.sum()), "可用块不足，拟合不出来"

    A = _terms(u, v, use)
    need = (use + 1) * (use + 2) // 2
    floor_keep = max(need, int(0.30 * int(finite.sum())))
    fit = None
    for r in range(max(1, int(rounds))):
        if int(ok.sum()) < need:
            break
        coef, *_ = np.linalg.lstsq(A[ok], g[ok].astype(np.float64), rcond=None)
        fit = A @ coef
        if not protect or r == max(1, int(rounds)) - 1:
            break
        resid = np.where(finite, g - fit, 0.0).astype(np.float32)
        sig_r = mad_sigma(resid[finite])
        if not np.isfinite(sig_r) or sig_r <= 0:
            break
        nok = ok & (np.abs(resid) < 3.0 * sig_r)
        if int(nok.sum()) < floor_keep or int((nok != ok).sum()) == 0:
            break
        ok = nok

    if fit is None:
        return None, use, int(ok.sum()), "拟合不出来"

    fit = fit.astype(np.float32)
    base = float(np.median(fit))
    if not np.isfinite(base) or base <= 1e-9:
        return None, use, int(ok.sum()), "拟合面电平异常"

    surf = fit / np.float32(base)
    # 物理约束：渐晕只会是「中心亮、四边暗」。反了说明这张图不适合做渐晕校正，
    # 硬除会把中心压暗、四边提亮，比不做更糟。
    c_i, c_j = n // 2, n // 2
    center = float(surf[c_i, c_j])
    corner = float((surf[0, 0] + surf[0, -1] + surf[-1, 0] + surf[-1, -1]) / 4.0)
    if corner > center * 1.02:
        return None, use, int(ok.sum()), (
            "拟合出的面是反的（四角 %.2f 比中心 %.2f 还亮），这张图不适合做渐晕校正"
            % (corner, center))
    return surf, use, int(ok.sum()), None


def clamp_shape(surf, limit=DECAY_MAX):
    """把修正幅度压到上限以内。返回 (面, 实际最暗处衰减比例, 是否被压过)。

    `surf` 已归一化到中位=1，所以中位就是 1：最暗处相对中位的衰减 = 1 − min。
    """
    s = np.asarray(surf, np.float32)
    lo = float(np.min(s))
    decay = max(0.0, 1.0 - lo)
    lim = float(max(0.0, min(0.95, limit)))
    if decay <= lim or decay <= 1e-9:
        return s, decay, False
    scale = lim / decay
    return (1.0 + (s - 1.0) * scale).astype(np.float32), lim, True


def vignette_shape(img, n=NB_DEFAULT, pct=PCT_DEFAULT, deg=DEG_DEFAULT,
                   protect=True, k=K_DEFAULT, clamp=DECAY_MAX):
    """算渐晕形状面（归一化到 1）。三通道共用一个形状。

    返回 (surf_fullsize, 信息字典) 或 (None, 信息字典)。
    """
    a = np.asarray(img, np.float32)
    if a.ndim == 3 and a.shape[0] == 3:
        y = luminance(a)
    elif a.ndim == 2:
        y = a
    else:
        return None, {"error": "只接受单通道或三通道图"}

    g = block_percentile(y, n, pct)
    fit, use_deg, nblk, err = fit_vignette(g, deg, protect, k)
    if fit is None:
        return None, {"error": err, "blocks": nblk}

    fit, decay, clamped = clamp_shape(fit, clamp)
    h, w = y.shape
    surf = upsample(fit, h, w)
    return surf, {"degree": use_deg, "blocks": nblk,
                  "ptp": float(np.ptp(surf)),
                  "decay": decay, "clamped": clamped,
                  "center": float(surf[h // 2, w // 2]),
                  "corner": float((surf[0, 0] + surf[0, -1] +
                                   surf[-1, 0] + surf[-1, -1]) / 4.0)}


def apply_vignette(img, surf):
    """线性域相除。三通道共用 surf（形状是几何量，不分通道）。"""
    a = np.asarray(img, np.float32)
    s = np.maximum(np.asarray(surf, np.float32), 1e-6)
    if a.ndim == 2:
        return np.clip(a / s, 0.0, 1.0)
    return np.clip(a / s[None, :, :], 0.0, 1.0)


def vignette_correct(img, n=NB_DEFAULT, pct=PCT_DEFAULT, deg=DEG_DEFAULT,
                     protect=True, k=K_DEFAULT, clamp=DECAY_MAX):
    """一步到位：算形状 + 除回去。返回 (成品, 信息)。"""
    surf, info = vignette_shape(img, n, pct, deg, protect, k, clamp)
    if surf is None:
        return None, info
    return apply_vignette(img, surf), info


# --------------------------------------------------------------------------- #
# 节点
# --------------------------------------------------------------------------- #
class VignetteCorrectNode(BaseNode):
    """渐晕校正：一张图进，一张四边提亮的图出。"""

    node_type = "background/vignette"
    title = "渐晕校正"
    category = CAT_BG

    inputs = [
        ("素材", GENERIC, False, True),
    ]
    outputs = [
        ("成品", GENERIC),
    ]

    params = [
        ParamSpec("分格数", "int", default=NB_DEFAULT,
                  minimum=NB_MIN, maximum=NB_MAX),
        ParamSpec("取样分位", "slider", default=PCT_DEFAULT, minimum=1.0,
                  maximum=50.0, decimals=0, suffix=" %"),
        ParamSpec("拟合阶数", "int", default=DEG_DEFAULT, minimum=1, maximum=3),
        ParamSpec("星云保护", "check", default=True),
        ParamSpec("保护力度", "slider", default=K_DEFAULT, minimum=1.0,
                  maximum=5.0, decimals=1, suffix=" σ"),
        ParamSpec("最大修正", "slider", default=DECAY_MAX * 100.0, minimum=5.0,
                  maximum=50.0, decimals=0, suffix=" %"),
        ParamSpec("修完裁边", "check", default=False),
    ]

    description = ("修掉四边发暗的暗角。用在线性数据上、背景提取之后。"
                   "星云占满画面时它会自动留一手（不把四周补过头），"
                   "四周还剩一圈暗就把「最大修正」调大")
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

        try:
            n = int(round(float(ctx.p("分格数", NB_DEFAULT) or NB_DEFAULT)))
        except (TypeError, ValueError):
            n = NB_DEFAULT
        n = max(NB_MIN, min(NB_MAX, n))
        try:
            pct = float(ctx.p("取样分位", PCT_DEFAULT) or PCT_DEFAULT)
        except (TypeError, ValueError):
            pct = PCT_DEFAULT
        pct = max(1.0, min(50.0, pct))
        try:
            deg = int(round(float(ctx.p("拟合阶数", DEG_DEFAULT) or DEG_DEFAULT)))
        except (TypeError, ValueError):
            deg = DEG_DEFAULT
        deg = max(1, min(3, deg))
        protect = bool(ctx.p("星云保护", True))
        try:
            k = float(ctx.p("保护力度", K_DEFAULT) or K_DEFAULT)
        except (TypeError, ValueError):
            k = K_DEFAULT
        k = max(1.0, min(5.0, k))
        try:
            clamp_pct = float(ctx.p("最大修正", DECAY_MAX * 100.0)
                              or DECAY_MAX * 100.0)
        except (TypeError, ValueError):
            clamp_pct = DECAY_MAX * 100.0
        clamp_pct = max(5.0, min(50.0, clamp_pct))

        ctx.step(1, 2, "拟合暗角", 0.2)
        out, info = vignette_correct(arr, n, pct, deg, protect, k,
                                     clamp_pct / 100.0)
        if out is None:
            ctx.extra["note"] = info.get("error", "渐晕拟合失败")
            return None

        # 双线性放大的格点会留折线毛刺，裁掉最外 0.5% 最省事
        if bool(ctx.p("修完裁边", False)):
            h, w = out.shape[-2], out.shape[-1]
            pad = int(round(min(h, w) * 0.005))
            if pad > 0:
                out = out[..., pad:h - pad, pad:w - pad]

        ctx.step(2, 2, "写成品", 0.85)
        path = product_path(ctx, "vignette")
        ok, err = write_f32(
            path, out, "vignette n=%d pct=%g deg=%d protect=%d k=%.1f"
            % (n, pct, deg, 1 if protect else 0, k))
        if not ok:
            ctx.extra["note"] = err
            return None

        ctx.set_outputs([path])
        ctx.extra["note"] = (
            "%s · %d 格 %g%% 分位 · %d 阶 · 用 %d 块 · 最暗处补 %.0f%%%s · "
            "中心 %.3f 四角 %.3f · %d×%d"
            % (how, n, pct, info["degree"], info["blocks"],
               100.0 * info["decay"],
               "（已压到上限）" if info.get("clamped") else "",
               info["center"], info["corner"], out.shape[-1], out.shape[-2]))
        return path

    # ---------------------------------------------------------------- #
    def validate(self):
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
        return None
