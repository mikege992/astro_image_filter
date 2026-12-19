# -*- coding: utf-8 -*-
"""HEALPix 核心映射（纯 numpy，无第三方依赖）—— 给 HiPS 底图用。

星图底图来自 China-VO 的 DSS2 彩色 HiPS 巡天，瓦片就是 HEALPix 网格上每个
基像素（Nside = 2^order）展开的 512×512 图。要把瓦片贴回天空，必须能
「天球坐标 → HEALPix 像素 + 像素内连续坐标」。

坐标约定（与 HiPS 一致）：
  - 天球：J2000 赤经 ra（度，0~360）、赤纬 dec（度，-90~90）
  - 像素顺序：NESTED（HiPS 只用 NESTED）
  - 像素内连续坐标 (fx, fy) ∈ [0,1)：对应 tile 图像里 (列, 行) 的比例位置，
    由 hips.py 负责最终的行列方向。

算法依据 Gorski et al. 2005（HEALPix 核心映射）；`_dev` 校验脚本用
`astropy-healpix` 作为标准答案逐像素比对（仅测试用，不是运行依赖）。
"""

import numpy as np

_HALF_PI = np.pi / 2.0
_TWO_PI = 2.0 * np.pi
_TWO_THIRD = 2.0 / 3.0


def _spread_bits(v, nbits):
    """把 v 的 nbits 个低位以 2 位为间隔散开（Morton 编码用）。"""
    v = np.asarray(v, dtype=np.int64)
    out = np.zeros(v.shape, dtype=np.int64)
    for b in range(int(nbits)):
        out |= ((v >> b) & 1) << (2 * b)
    return out


def nest_index(ix, iy, face, order):
    """(ix, iy, face) → NESTED 索引。ix/iy ∈ [0, Nside)，face ∈ [0, 12)。"""
    ix = np.asarray(ix, dtype=np.int64)
    iy = np.asarray(iy, dtype=np.int64)
    face = np.asarray(face, dtype=np.int64)
    nside = 1 << int(order)
    ip = _spread_bits(ix, order) | (_spread_bits(iy, order) << 1)
    return (face * nside * nside + ip).astype(np.int64)


def ang2pix_nest(ra_deg, dec_deg, order, local=False):
    """天球坐标 → NESTED 像素号；local=True 时同时返回像素内连续坐标。

    参数
    ----
    ra_deg, dec_deg : 数组（任意形状），度
    order : HEALPix order（Nside = 2^order）
    local : True 时返回 (ipix, fx, fy)

    返回
    ----
    ipix : int64
    fx, fy : float64 ∈ [0,1)，像素内 x（沿 ix 增大方向）、y（沿 iy 增大方向）
    """
    ra = np.radians(np.asarray(ra_deg, dtype=np.float64)) % _TWO_PI
    dec = np.radians(np.asarray(dec_deg, dtype=np.float64))
    z = np.sin(dec)
    nside = 1 << int(order)

    tt = ra / _HALF_PI                 # [0, 4)
    za = np.abs(z)

    # --- 赤道带：|z| <= 2/3 ---
    eq = za <= _TWO_THIRD
    temp1 = nside * (0.5 + tt)
    temp2 = nside * z * 0.75
    jp_f = temp1 - temp2               # 上升边（连续）
    jm_f = temp1 + temp2               # 下降边（连续）
    ifp = np.floor(jp_f).astype(np.int64) // nside
    ifm = np.floor(jm_f).astype(np.int64) // nside
    face_e = np.where(ifp == ifm, ifp | 4, np.where(ifp < ifm, ifp, ifm + 8))
    jm_i = np.floor(jm_f).astype(np.int64)
    jp_i = np.floor(jp_f).astype(np.int64)
    ix_e = jm_i & (nside - 1)
    iy_e = nside - (jp_i & (nside - 1)) - 1

    # --- 极冠：|z| > 2/3 ---
    tt_i = np.floor(tt).astype(np.int64)
    ntt = np.clip(tt_i, 0, 3)
    tp = tt - ntt
    tmp = nside * np.sqrt(np.maximum(3.0 * (1.0 - za), 0.0))
    jp_c = tp * tmp
    jm_c = (1.0 - tp) * tmp
    jp_c = np.minimum(jp_c, nside - 1e-12)
    jm_c = np.minimum(jm_c, nside - 1e-12)
    face_p = np.where(z >= 0, ntt, ntt + 8)
    # 北极冠：ix/iy 由 jm/jp 反向编号；南极冠：直接按 (jp, jm) 正向编号
    # （与 astropy-healpix 逐点比对确认）
    north = z >= 0
    ix_n = nside - np.floor(jm_c).astype(np.int64) - 1
    iy_n = nside - np.floor(jp_c).astype(np.int64) - 1
    ix_s = np.floor(jp_c).astype(np.int64)
    iy_s = np.floor(jm_c).astype(np.int64)
    ix_p = np.where(north, ix_n, ix_s)
    iy_p = np.where(north, iy_n, iy_s)

    face = np.where(eq, face_e, face_p)
    ix = np.where(eq, ix_e, ix_p)
    iy = np.where(eq, iy_e, iy_p)
    ipix = nest_index(ix, iy, face, order)

    if not local:
        return ipix
    # 像素内连续比例（沿 ix / 沿 iy 增大的方向，∈[0,1)）
    # 赤道带：x 来自 jm（mod nside）；y 沿 -jp 方向
    x_e = np.mod(jm_f, nside)
    y_e = np.mod(nside - jp_f, nside)
    fx_e = x_e - np.floor(x_e)
    fy_e = y_e - np.floor(y_e)
    jp_frac = jp_c - np.floor(jp_c)
    jm_frac = jm_c - np.floor(jm_c)
    # 北：ix/iy 随 jm/jp 反向；南：正向
    fx_n, fy_n = 1.0 - jm_frac, 1.0 - jp_frac
    fx_s, fy_s = jp_frac, jm_frac
    fx_p = np.where(north, fx_n, fx_s)
    fy_p = np.where(north, fy_n, fy_s)
    fx = np.where(eq, fx_e, fx_p)
    fy = np.where(eq, fy_e, fy_p)
    # 边界（分数恰为 0 且连续值落在格点）：夹回 [0,1)
    fx = np.clip(fx, 0.0, 1.0 - 1e-12)
    fy = np.clip(fy, 0.0, 1.0 - 1e-12)
    return ipix, fx, fy
