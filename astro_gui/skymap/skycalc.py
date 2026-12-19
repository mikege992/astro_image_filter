# -*- coding: utf-8 -*-
"""星图的本地天体计算 + 离线星名数据（从原 viewer.html 的 JS 原样移植）。

包含：
  · 当地恒星时 / 高度角 / 地平线方位点（地面层用）
  · 月球低精度位置与相位（Meeus 简化式；月面圆盘用）
  · 球面角距
  · 离线星名数据 `sky_names.json`（Hipparcos ≤6 等 + 88 星座 + 梅西耶）
"""

import json
import math
import os

import numpy as np

_PI = math.pi
_R = math.pi / 180.0


# ------------------------------------------------------------------ 时间/地平
def julian_day(ms):
    return ms / 86400000.0 + 2440587.5


def lst_hours(ms, lon_deg):
    """当地恒星时（小时）。经度东正。"""
    jd = julian_day(ms)
    d = jd - 2451545.0
    T = d / 36525.0
    g = (280.46061837 + 360.98564736629 * d
         + 0.000387933 * T * T - T * T * T / 38710000.0)
    g = ((g % 360.0) + 360.0) % 360.0
    return ((((g + lon_deg) / 15.0) % 24.0) + 24.0) % 24.0


def alt_of(ra_deg, dec_deg, lat_deg, lst):
    """高度角（度）；正 = 在地平线上。支持数组；lst 单位小时。"""
    ha = np.radians(lst * 15.0 - np.asarray(ra_deg, dtype=np.float64))
    dd = np.radians(np.asarray(dec_deg, dtype=np.float64))
    la = np.radians(lat_deg)
    s = np.sin(la) * np.sin(dd) + np.cos(la) * np.cos(dd) * np.cos(ha)
    return np.degrees(np.arcsin(np.clip(s, -1.0, 1.0)))


def horizon_point(az_deg, lat_deg, lst):
    """地平线上某个方位角（正北 0、向东为正）对应的 (ra, dec)；无效时 None。"""
    if not (math.isfinite(lat_deg) and math.isfinite(lst)):
        return None
    az = az_deg * _R
    la = lat_deg * _R
    s = math.cos(la) * math.cos(az)
    if s > 1.0:
        s = 1.0
    elif s < -1.0:
        s = -1.0
    dec = math.asin(s) / _R
    if not math.isfinite(dec) or abs(dec) > 89.5:
        return None
    ha = math.atan2(-math.sin(az), -math.sin(la) * math.cos(az)) / _R
    ra = ((lst * 15.0 - ha) % 360.0 + 360.0) % 360.0
    return ra, dec


def ang_sep(ra1, dec1, ra2, dec2):
    """两点球面角距（度），标量。"""
    s = (math.sin(dec1 * _R) * math.sin(dec2 * _R)
         + math.cos(dec1 * _R) * math.cos(dec2 * _R) * math.cos((ra1 - ra2) * _R))
    return math.acos(max(-1.0, min(1.0, s))) / _R


# ------------------------------------------------------------------ 月球
def moon_pos(ms):
    """月球位置与相位（低精度，Meeus 第 47 章简化）。返回 dict(ra, dec, phase, waxing)。"""
    d = julian_day(ms) - 2451545.0
    T = d / 36525.0
    L = 218.3164477 + 481267.88123421 * T
    D = (297.8501921 + 445267.1114034 * T) * _R
    M = (357.5291092 + 35999.0502909 * T) * _R
    Mp = (134.9633964 + 477198.8675055 * T) * _R
    F = (93.2720950 + 483202.0175233 * T) * _R
    lon = (L + 6.289 * math.sin(Mp) + 1.274 * math.sin(2 * D - Mp)
           + 0.658 * math.sin(2 * D) + 0.214 * math.sin(2 * Mp)
           - 0.186 * math.sin(M) - 0.114 * math.sin(2 * F))
    lat = (5.128 * math.sin(F) + 0.281 * math.sin(Mp + F)
           + 0.278 * math.sin(Mp - F) + 0.173 * math.sin(2 * D - F))
    eps = (23.4392911 - 0.0130042 * T) * _R
    l = lon * _R
    b = lat * _R
    ra = math.atan2(math.sin(l) * math.cos(eps) - math.tan(b) * math.sin(eps),
                    math.cos(l)) / _R
    dec = math.asin(math.sin(b) * math.cos(eps)
                    + math.cos(b) * math.sin(eps) * math.sin(l)) / _R
    elong = (lon - (280.459 + 0.98564736 * d)) * _R
    phase = (1.0 - math.cos(elong)) / 2.0
    return {"ra": ((ra % 360.0) + 360.0) % 360.0, "dec": dec,
            "phase": phase, "waxing": math.sin(elong) > 0}


# ------------------------------------------------------------------ 星名数据
_SKY = None


def load_sky_data():
    """读离线星名数据（只读一次，进程内缓存）。返回 dict[str, numpy 数组]。

    字段与原 viewer.html 的 `window.AIF_SKY` 一致（顺序也没变）：
      stars: ra, dec, mag, west, cn, bayer, constellation（按星等升序）
      cons : ra, dec, abbr, cn, rank
      dso  : ra, dec, name, ngc, mag（按星等升序）
      lines: 每段一条折线，平铺 [ra1, dec1, ra2, dec2, ...]
    """
    global _SKY
    if _SKY is not None:
        return _SKY
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sky_names.json")
    with open(path, "r", encoding="utf-8") as f:
        d = json.load(f)

    def _arr(rows, n):
        rows = rows or []
        a = np.empty((len(rows), n), dtype=object)
        for i, r in enumerate(rows):
            for j in range(n):
                a[i, j] = r[j] if j < len(r) else ""
        return a

    stars = d.get("stars") or []
    stars = sorted(stars, key=lambda r: float(r[2]))      # 星等升序（可提前 break）
    cons = d.get("cons") or []
    dso = d.get("dso") or []
    dso = sorted(dso, key=lambda r: float(r[4]))

    def _num_col(rows, idx, mod=None):
        out = np.empty(len(rows), dtype=np.float64)
        for i, r in enumerate(rows):
            v = float(r[idx])
            if mod:
                v = v % mod
            out[i] = v
        return out

    def _str_col(rows, idx):
        out = []
        for r in rows:
            out.append(str(r[idx]) if idx < len(r) else "")
        return out

    s_ra = _num_col(stars, 0, 360.0)
    s_dec = _num_col(stars, 1)
    c_ra = _num_col(cons, 0, 360.0)
    c_dec = _num_col(cons, 1)
    d_ra = _num_col(dso, 0, 360.0)
    d_dec = _num_col(dso, 1)
    lines = []
    for seg in (d.get("lines") or []):
        a = np.asarray(seg, dtype=np.float64).copy()
        a[0::2] = np.mod(a[0::2], 360.0)                 # 赤经归一化到 0~360
        lines.append(a)

    _SKY = {
        "stars": {
            "ra": s_ra, "dec": s_dec,
            "mag": np.asarray([float(r[2]) for r in stars], dtype=np.float64),
            "west": _str_col(stars, 3), "cn": _str_col(stars, 4),
            "bayer": _str_col(stars, 5), "constell": _str_col(stars, 6),
        },
        "cons": {
            "ra": c_ra, "dec": c_dec,
            "abbr": _str_col(cons, 2), "cn": _str_col(cons, 3),
            "rank": [int(r[4]) if len(r) > 4 else 0 for r in cons],
        },
        "dso": {
            "ra": d_ra, "dec": d_dec,
            "name": _str_col(dso, 2), "ngc": _str_col(dso, 3),
            "mag": np.asarray([float(r[4]) for r in dso], dtype=np.float64),
        },
        "lines": lines,
    }
    return _SKY
