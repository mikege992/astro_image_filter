# -*- coding: utf-8 -*-
"""TAN（心射切平面 / gnomonic）投影 —— 星图画布用，替代原 Aladin 的投影层。

约定（与原星图页一致）：
  · 屏幕 x 向右 = 赤经减小（**东在左**，天文底图的惯例）
  · 屏幕 y 向下 = 赤纬减小（北在上，lockNorthUp）
  · `fov` 是画面**水平宽度**对应的角度（度），与 aladin.getFov()[0] 同口径
  · 中心 (ra, dec) 是切点；画面像素尺度 λ = radians(fov) / 宽度

所有函数接受标量或 numpy 数组（广播）；`world2pix` 对落在背面的点返回 NaN。
"""

import math

import numpy as np


class TanView:
    """一次观测参数（中心 + 视场 + 画布尺寸）。不可变，由画布按需创建。"""

    __slots__ = ("ra", "dec", "fov", "w", "h", "_lam", "_s0", "_c0")

    def __init__(self, ra_deg, dec_deg, fov_deg, width, height):
        self.ra = float(ra_deg) % 360.0
        self.dec = max(-89.999999, min(89.999999, float(dec_deg)))
        self.fov = float(fov_deg)
        self.w = max(1, int(width))
        self.h = max(1, int(height))
        lam = math.radians(self.fov) / self.w
        self._lam = lam if lam > 0 else 1e-12
        d0 = math.radians(self.dec)
        self._s0 = math.sin(d0)
        self._c0 = math.cos(d0)

    # ------------------------------------------------------------- 正投影
    def world2pix(self, ra_deg, dec_deg):
        """(ra, dec) 度 → (x, y) 像素；背面的点返回 NaN。

        返回 (x, y)；传入数组时返回同形状数组。
        """
        ra = np.radians(np.asarray(ra_deg, dtype=np.float64))
        dec = np.radians(np.asarray(dec_deg, dtype=np.float64))
        a0 = math.radians(self.ra)
        dra = ra - a0
        sd = np.sin(dec)
        cd = np.cos(dec)
        cosc = self._s0 * sd + self._c0 * cd * np.cos(dra)
        valid = cosc > 0.0
        safe = np.where(valid, cosc, 1.0)
        xi = cd * np.sin(dra) / safe
        eta = (self._c0 * sd - self._s0 * cd * np.cos(dra)) / safe
        x = self.w * 0.5 - xi / self._lam
        y = self.h * 0.5 - eta / self._lam
        x = np.where(valid, x, np.nan)
        y = np.where(valid, y, np.nan)
        return x, y

    def world2pix_xy(self, ra_deg, dec_deg):
        """标量便捷版：返回 (x, y) 或 None（背面）。"""
        x, y = self.world2pix(ra_deg, dec_deg)
        xi, yi = float(x), float(y)
        if not (math.isfinite(xi) and math.isfinite(yi)):
            return None
        return xi, yi

    # ------------------------------------------------------------- 反投影
    def pix2world(self, x, y):
        """像素 → (ra_deg, dec_deg)；ra ∈ [0, 360)。任何像素都有效。"""
        xi = (self.w * 0.5 - np.asarray(x, dtype=np.float64)) * self._lam
        eta = (self.h * 0.5 - np.asarray(y, dtype=np.float64)) * self._lam
        rho = np.hypot(xi, eta)
        c = np.arctan(rho)
        sc = np.sin(c)
        cc = np.cos(c)
        safe = np.where(rho > 0.0, rho, 1.0)
        dec = np.arcsin(np.clip(cc * self._s0 + eta * sc * self._c0 / safe, -1.0, 1.0))
        ra = math.radians(self.ra) + np.arctan2(
            xi * sc, safe * cc * self._c0 - eta * sc * self._s0)
        return np.degrees(ra) % 360.0, np.degrees(dec)

    def pix2world_xy(self, x, y):
        """标量便捷版：像素 → (ra_deg, dec_deg)。"""
        ra, dec = self.pix2world(x, y)
        return float(ra), float(dec)

    def pix2world_rad_z(self, x, y):
        """像素 → (ra 弧度 ∈ [0,2π), sin(dec))，float32 快速版（底图重采样专用）。

        与 pix2world 数学等价，省掉 degrees/radians 往返与 asin/sin，float32
        足够（1e-6 级，远小于 HiPS 像素 0.001°）。坐标需要广播时传入 [1,n]/[n,1] 数组。
        """
        f32 = np.float32
        lam = f32(self._lam)
        s0 = f32(self._s0)
        c0 = f32(self._c0)
        a0 = f32(math.radians(self.ra))
        xi = (f32(self.w * 0.5) - np.asarray(x, dtype=f32)) * lam
        eta = (f32(self.h * 0.5) - np.asarray(y, dtype=f32)) * lam
        rho = np.sqrt(xi * xi + eta * eta)
        c = np.arctan(rho)
        sc = np.sin(c)
        cc = np.cos(c)
        inv = f32(1.0) / np.maximum(rho, f32(1e-12))
        z = cc * s0 + eta * (sc * c0) * inv
        np.clip(z, f32(-1.0), f32(1.0), out=z)
        phi = a0 + np.arctan2(xi * sc, rho * cc * c0 - eta * sc * s0)
        two_pi = f32(2.0 * math.pi)
        phi = np.ascontiguousarray(phi)
        neg = phi < 0
        if neg.any():
            phi[neg] += two_pi
        big = phi >= two_pi
        if big.any():
            phi[big] -= two_pi
        return phi, z


def offset_world(ra_deg, dec_deg, xi, eta):
    """从切点 (ra, dec) 沿切平面偏移 (xi 向东, eta 向北，弧度) 后的天球坐标。

    滚轮缩放时保持鼠标下的天体不动要用它反解新中心：
    新中心 = offset_world(鼠标点, −ξ_新, −η_新)。
    """
    rho = np.hypot(xi, eta)
    c = np.arctan(rho)
    sc = np.sin(c)
    cc = np.cos(c)
    safe = np.where(rho > 0.0, rho, 1.0)
    d0 = np.radians(np.asarray(dec_deg, dtype=np.float64))
    s0 = np.sin(d0)
    c0 = np.cos(d0)
    dec = np.arcsin(np.clip(cc * s0 + eta * sc * c0 / safe, -1.0, 1.0))
    ra = np.radians(np.asarray(ra_deg, dtype=np.float64)) + np.arctan2(
        xi * sc, safe * cc * c0 - eta * sc * s0)
    return np.degrees(ra) % 360.0, np.degrees(dec)
