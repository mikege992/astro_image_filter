"""MTF（中间调传递函数）数学层 —— 逐行移植 Siril master ``src/filters/mtf.c``。

公式（mtf.c:104-106 / 126-135）::

    xp = clamp((x - lo) / (hi - lo), 0, 1)
    out = ((m - 1) * xp) / (((2m - 1) * xp) - m)

hi == lo 时 C 把 inv_range 设成 1，此时 xp 只能是 0 或 1，输出恒为 0 或 1
（mtf.c:94）；m == 1 时分子分母同为零，C 会算出 NaN，本模块按恒等处理
（Siril GUI 的中间调滑杆也不允许取 1）。

自动估算（mtf.c:299-365 / 419-480，默认值 AS_DEFAULT_SHADOWS_CLIPPING=-2.80、
AS_DEFAULT_TARGET_BACKGROUND=0.25、MAD_NORM=1.4826）::

    c0 = median + shadows_clipping * mad      # 逐通道算完后取平均（linked）
    midtones = MTF(median - c0, target_bg, 0, 1)
    shadows = c0, highlights = 1

反相图（所有通道中位数 > 0.5）时整套镜像：shadows=0、highlights=c1、
midtones = 1 - MTF(...)。
"""

import numpy as np

#: mtf.h:12-13
AS_DEFAULT_SHADOWS_CLIPPING = -2.80
AS_DEFAULT_TARGET_BACKGROUND = 0.25
#: core/siril.h:121
MAD_NORM = 1.4826


def mtf(x, m, lo, hi):
    """标量版 MTF()（mtf.c:126-135），供自检。"""
    if x <= lo:
        return 0.0
    if x >= hi:
        return 1.0
    xp = (x - lo) / (hi - lo)
    return ((m - 1.0) * xp) / (((2.0 * m - 1.0) * xp) - m)


def mtf_apply(x, m, lo, hi):
    """向量版（mtf.c:400-413 的 float 路径）。x 为 ndarray，返回 ndarray。"""
    inv_range = 1.0 / (hi - lo) if hi > lo else 1.0
    xp = np.clip((x - lo) * inv_range, 0.0, 1.0)
    if m == 1.0:
        # C 在这里会算出 0/0；MTF 的定义就是恒等
        return xp
    with np.errstate(all="ignore"):
        return ((m - 1.0) * xp) / (((2.0 * m - 1.0) * xp) - m)


def estimate_params(chans, linked=True, shadows_clipping=AS_DEFAULT_SHADOWS_CLIPPING,
                    target_bg=AS_DEFAULT_TARGET_BACKGROUND):
    """按 Siril 自动拉伸口径估 (shadows, midtones, highlights)。

    Args:
        chans: 通道列表（每项 2D ndarray，值域 [0,1]）。
        linked: True 三通道共用一组（mtf.c:299），False 逐通道各自一组
            （mtf.c:419）。
        shadows_clipping: 以 sigma 为单位的黑场裁剪点（默认 -2.80）。
        target_bg: 目标背景亮度（默认 0.25）。

    Returns:
        linked=True 时返回单个 ``(shadows, midtones, highlights)``；
        linked=False 时返回每通道一个的 list。
    """
    stats = []
    for ch in chans:
        a = np.asarray(ch, dtype=np.float64)
        median = float(np.median(a))
        mad = float(np.median(np.abs(a - median))) * MAD_NORM
        stats.append((median, mad))
    inverted = sum(1 for med, _ in stats if med > 0.5) >= len(stats)

    def _one(median, mad):
        if mad == 0.0:
            mad = 0.001  # mtf.c:329 的 breakdown 保护
        if not inverted:
            c0 = median + shadows_clipping * mad
            if c0 < 0.0:
                c0 = 0.0
            m2 = median - c0
            return (c0, mtf(m2, target_bg, 0.0, 1.0), 1.0)
        c1 = median - shadows_clipping * mad
        if c1 > 1.0:
            c1 = 1.0
        m2 = c1 - median
        return (0.0, 1.0 - mtf(m2, target_bg, 0.0, 1.0), c1)

    if linked:
        if inverted:
            # mtf.c:343-361（linked 反相分支）
            c1 = sum(med - shadows_clipping * mad for med, mad in stats) / len(stats)
            if c1 > 1.0:
                c1 = 1.0
            m2 = c1 - sum(med for med, _ in stats) / len(stats)
            return (0.0, 1.0 - mtf(m2, target_bg, 0.0, 1.0), c1)
        c0 = sum(med + shadows_clipping * mad for med, mad in stats) / len(stats)
        if c0 < 0.0:
            c0 = 0.0
        m2 = sum(med for med, _ in stats) / len(stats) - c0
        return (c0, mtf(m2, target_bg, 0.0, 1.0), 1.0)
    return [_one(med, mad) for med, mad in stats]


def apply_mtf(chans, params):
    """施加 MTF。

    Args:
        chans: 通道列表，每项 2D ndarray（值域任意，内部先夹 [0,1]）。
        params: linked 时是 ``(shadows, midtones, highlights)``（三通道共用）；
            unlinked 时是每通道一个的 list。

    Returns:
        与 ``chans`` 同形状的 list。
    """
    shape = chans[0].shape
    if isinstance(params, tuple):
        params = [params] * len(chans)
    outs = []
    for ch, (lo, m, hi) in zip(chans, params):
        x = np.clip(np.asarray(ch, dtype=np.float32), 0.0, 1.0)
        outs.append(np.clip(mtf_apply(x, m, lo, hi), 0.0, 1.0).reshape(shape))
    return outs
