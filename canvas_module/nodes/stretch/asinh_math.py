"""asinh（反双曲正弦）拉伸数学层 —— 逐行移植 Siril master ``src/filters/asinh.c``。

核心恒等式（asinh.c:69/107/158）：设
    prime = max(0, (v - offset) / (1 - offset))        # 黑场偏移
    k     = asinh(beta * x) / (x * asinh(beta))        # x 为 prime 的加权亮度
则每个通道输出 ``prime * k``——也就是"按亮度比例缩放"，所以 asinh 拉伸保色相。
beta == 0 时 k = 1（恒等），x == 0 时 k = 0（保黑）。

与 C 的差异：C 的两条路径对 even 权重写得不一样（ushort 路径 1/3、
float 路径 0.3333f），这里统一用 **0.3333**——实测 siril-cli 1.4.4 实际
算的就是这一档（16 位输入也会转 float），对上去才能逐元素一致；
输出统一夹到 [0,1]（RGBBLEND 的 tf 是因子而非独立拉伸值，数学上退化为
CLIP，见模块注释）。
"""

import numpy as np

from .ght_math import CLIP, RESCALE, RESCALEGLOBAL, RGBBLEND, rgbblend

#: Siril 的 even 权重。**注意是 0.3333 而不是 1/3**：
#: master 源码里两条路径写得不一样（`asinhlut_ushort` 用 `1.f/3.f`，
#: `asinhlut_float` 用 `0.3333f`），实测 siril-cli 1.4.4 对 16 位和 32 位
#: 输入走的都是 **0.3333** 那一档（16 位图也会转成 float 再算）。
#: 用 1/3 会引入约 1e-4 的系统性偏差（实测 2.4 LSB 均值），
#: 用 0.3333 则与 siril 逐元素一致（≤0.5 LSB）。
_EVEN = (0.3333, 0.3333, 0.3333)
_HUMAN = (0.2126, 0.7152, 0.0722)

CHUNK = 1 << 21


def _k_factor(x, beta):
    """asinh.c:69 的 k。x 为 prime 的加权亮度（ndarray）。"""
    if beta == 0.0:
        return np.ones_like(x)
    asinh_beta = np.arcsinh(beta)
    k = np.ones_like(x)
    nz = x != 0.0
    k[nz] = np.arcsinh(beta * x[nz]) / (x[nz] * asinh_beta)
    k[~nz] = 0.0
    return k


def apply_asinh(chans, beta, offset, human_luminance=False, clip_mode=RGBBLEND):
    """对图像施加 asinh 拉伸。

    Args:
        chans: 通道列表，每项 2D float32 ndarray（值域任意，内部先夹 [0,1]）。
        beta: 拉伸强度（>= 1；0 表示恒等）。
        offset: 黑场偏移（0~1）。
        human_luminance: True 用人眼权重，False 用均权。
        clip_mode: 四个裁剪模式之一。

    Returns:
        与 ``chans`` 同形状的 list，值域 [0,1]。
    """
    shape = chans[0].shape
    flat = [np.ascontiguousarray(ch, dtype=np.float32).ravel() for ch in chans]
    is_rgb = len(flat) == 3
    inv_1moffset = 1.0 / (1.0 - offset) if offset < 1.0 else 1.0
    factors = _HUMAN if human_luminance else _EVEN
    npx = flat[0].size

    def _prime(lo, hi):
        return [np.maximum(0.0, (np.clip(src[lo:hi], 0.0, 1.0) - offset) * inv_1moffset)
                for src in flat]

    if not is_rgb:
        # asinh.c:151-161（单通道）
        out = np.empty(npx, dtype=np.float32)
        for lo in range(0, npx, CHUNK):
            hi = min(lo + CHUNK, npx)
            p = _prime(lo, hi)[0]
            out[lo:hi] = np.clip(p * _k_factor(p, beta), 0.0, 1.0)
        return [out.reshape(shape)]

    outs = [np.empty(npx, dtype=np.float32) for _ in range(3)]

    if clip_mode == RESCALEGLOBAL:
        # asinh.c:234-263（两遍：先全局最大，再统一缩放）
        gmax = 0.0
        for lo in range(0, npx, CHUNK):
            hi = min(lo + CHUNK, npx)
            prime = _prime(lo, hi)
            x = factors[0] * prime[0] + factors[1] * prime[1] + factors[2] * prime[2]
            k = _k_factor(x, beta)
            gmax = max(gmax, float(np.max(
                np.minimum(1.0, np.maximum(prime[0] * k, np.maximum(prime[1] * k, prime[2] * k))))))
        inv_gmax = 1.0 / gmax if gmax > 0.0 else 1.0
        for lo in range(0, npx, CHUNK):
            hi = min(lo + CHUNK, npx)
            prime = _prime(lo, hi)
            x = factors[0] * prime[0] + factors[1] * prime[1] + factors[2] * prime[2]
            k = _k_factor(x, beta)
            for i in range(3):
                outs[i][lo:hi] = np.clip(prime[i] * k, 0.0, 1.0) * inv_gmax
        return [np.clip(o, 0.0, 1.0).reshape(shape) for o in outs]

    for lo in range(0, npx, CHUNK):
        hi = min(lo + CHUNK, npx)
        prime = _prime(lo, hi)
        x = factors[0] * prime[0] + factors[1] * prime[1] + factors[2] * prime[2]
        k = _k_factor(x, beta)
        if clip_mode == CLIP:
            # asinh.c:180-193
            for i in range(3):
                outs[i][lo:hi] = np.clip(prime[i] * k, 0.0, 1.0)
        elif clip_mode == RESCALE:
            # asinh.c:194-215
            sf = [np.maximum(0.0, prime[i] * k) for i in range(3)]
            mx = np.maximum(np.maximum(sf[0], sf[1]), sf[2])
            scale = np.where(mx > 1.0, 1.0 / np.where(mx > 1.0, mx, 1.0), 1.0)
            for i in range(3):
                outs[i][lo:hi] = sf[i] * scale
        else:  # RGBBLEND（asinh.c:216-233）
            sf = [np.clip(prime[i] * k, 0.0, 1.0) for i in range(3)]
            # tf 是**因子**（asinh(βp)/(p·asinh β) ≤ β/asinh β），不是独立拉伸值。
            # 数学上 tfmax ≥ 1 ≥ sfmax → rgbblend 的 k 恒为 1 → 输出即 sf，与 CLIP 等价。
            tf = [_k_factor(prime[i], beta) for i in range(3)]
            blended = rgbblend(sf, tf)
            for i in range(3):
                outs[i][lo:hi] = blended[i]
    return [np.clip(o, 0.0, 1.0).reshape(shape) for o in outs]
