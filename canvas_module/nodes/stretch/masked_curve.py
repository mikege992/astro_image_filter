# -*- coding: utf-8 -*-
"""蒙版曲线 —— 曲线只在暗部生效，亮部按亮度蒙版原样保住。

一句话原理
----------
普通「曲线变换」是**全图**套一条曲线：要抬暗云就得连星云本体一起抬，
主体因此发白。这个节点在曲线外面套一层亮度蒙版：

    w  = 1 - smoothstep(起点, 终点, 亮度)      # 越暗越接近 1，越亮越接近 0
    出 = 原图 × (1 - w) + 曲线(原图) × w

于是「暗云被抬多少」和「主体被抬多少」变成两个独立的事：
曲线画得再狠，只要亮度超过「终点」，那一片就是原图，一个像素都不动。

为什么要合并成一个节点
----------------------
独立「蒙版」节点只能生成一张灰度图，还得再配一个「混合」节点才能用，
链上要分叉再汇合、多两个框。这里把两步放进内部，输入输出都是一张图，
在模板里就占一个位置。

参数
----
`曲线` / `插值方式`：与「曲线变换」完全一致（三通道各一条、同一套插值）。
`蒙版起点`：亮度低于它的地方**整段曲线全量生效**（默认 0.05）。
`蒙版终点`：亮度高于它的地方**一点曲线都不生效**（默认 0.55）。
`蒙版方向`：保护亮部（默认，抬暗部用）/ 保护暗部（压亮部用）。
"""

import json
import os

import numpy as np

from ...graphics.port_item import GENERIC
from ...widgets.param_widgets import ParamSpec
from ..base import BaseNode
from ..base_node import CAT_STRETCH
from ..enhance.wavelet_sharpen import luminance
from . import curve_math
from .curve import _IDENTITY_JSON, _INTERPS, _INTERP_VALUE, parse_curve
from .stretch_io import product_path, read_normalized, split_channels, write_f32

MASK_LO_DEFAULT = 0.05      # 低于它 → 曲线全量
MASK_HI_DEFAULT = 0.55      # 高于它 → 曲线不生效
DIRECTIONS = ("保护亮部", "保护暗部")
DIRECT_DEFAULT = "保护亮部"


def mask_weight(plane, lo, hi, protect_bright=True):
    """按亮度算「要应用曲线的权重」。

    Args:
        plane: (H,W) 亮度，0~1。
        lo / hi: 蒙版起止。低于 lo 权重 1，高于 hi 权重 0。
        protect_bright: True = 保亮部（抬暗部时用）；False = 保暗部。

    Returns:
        (H,W) float32，0~1。
    """
    lo = float(lo)
    hi = float(hi)
    y = np.asarray(plane, np.float32)
    if hi <= lo:                       # 参数写反了就退化成二值，别炸
        step = (y < lo).astype(np.float32)
        return step if protect_bright else (1.0 - step)
    t = np.clip((y - lo) / (hi - lo), 0.0, 1.0)
    t = t * t * (3.0 - 2.0 * t)        # smoothstep：过渡没有折角
    return (1.0 - t) if protect_bright else t


def apply_masked_curve(chans, curves, algo, lo, hi, protect_bright=True):
    """曲线 + 亮度蒙版。返回 (C,H,W) float32，0~1。"""
    stack = np.stack([np.asarray(c, np.float32) for c in chans], 0)
    lum = luminance(stack) if stack.shape[0] >= 3 else stack[0]
    keys = ("R",) if stack.shape[0] == 1 else ("R", "G", "B")
    curved = []
    for key, ch in zip(keys, stack):
        lut = curve_math.build_lut(curves[key], algo)
        curved.append(curve_math.apply_lut(np.clip(ch, 0.0, 1.0), lut))
    out = np.stack(curved, 0)
    w = mask_weight(lum, lo, hi, protect_bright)[None]
    res = np.clip(stack * (1.0 - w) + out * w, 0.0, 1.0)
    # 单通道必须还原成 (H,W)：下游「合成彩色」按 2D 认通道布局，
    # 给它 (1,H,W) 会报「通道布局认不出来」（接在 Ha/OIII 分支上时必踩）。
    return res[0] if res.shape[0] == 1 else res


class MaskedCurveNode(BaseNode):
    """蒙版曲线：曲线只作用于暗部，主体按亮度蒙版保护。"""

    node_type = "stretch/masked_curve"
    title = "蒙版曲线"
    category = CAT_STRETCH

    inputs = [
        ("图像", GENERIC, False, True),
    ]
    outputs = [
        ("图像", GENERIC),
    ]

    params = [
        ParamSpec("曲线", "curve", default=_IDENTITY_JSON),
        ParamSpec("插值方式", "combo", default="Akima",
                  choices=[n for n, _ in _INTERPS]),
        ParamSpec("蒙版起点", "slider", default=MASK_LO_DEFAULT,
                  minimum=0.0, maximum=0.95, step=0.01, decimals=2),
        ParamSpec("蒙版终点", "slider", default=MASK_HI_DEFAULT,
                  minimum=0.05, maximum=1.0, step=0.01, decimals=2),
        ParamSpec("蒙版方向", "combo", default=DIRECT_DEFAULT,
                  choices=list(DIRECTIONS)),
    ]

    description = ("曲线只在蒙版范围内生效：默认保护亮部，抬暗云/尘埃时"
                   "主体一点不动。曲线与插值和「曲线变换」同一套")
    params_tight = True
    needs_siril = False
    resizable = True
    node_w = 300.0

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

        chans = split_channels(arr)
        if chans is None:
            chans = [arr]

        curves = parse_curve(ctx.p("曲线", _IDENTITY_JSON))
        algo = _INTERP_VALUE.get(str(ctx.p("插值方式", "Akima") or "Akima"),
                                 curve_math.ALGO_AKIMA)
        lo = float(ctx.p("蒙版起点", MASK_LO_DEFAULT))
        hi = float(ctx.p("蒙版终点", MASK_HI_DEFAULT))
        protect_hi = str(ctx.p("蒙版方向", DIRECT_DEFAULT)) != "保护暗部"

        try:
            out = apply_masked_curve(chans, curves, algo, lo, hi, protect_hi)
        except Exception as e:                          # noqa: BLE001
            ctx.extra["note"] = "蒙版曲线计算失败：%s" % e
            return None

        path = product_path(ctx, "masked_curve")
        ok, err = write_f32(path, out.astype(np.float32),
                            "masked_curve interp=%s mask=%.2f~%.2f %s" % (
                                algo, lo, hi,
                                "keep_hi" if protect_hi else "keep_lo"))
        if not ok:
            ctx.extra["note"] = err
            return None

        ctx.set_outputs([path])
        ch_n = 1 if out.ndim == 2 else out.shape[0]
        hh, ww = (out.shape[0], out.shape[1]) if out.ndim == 2 else out.shape[-2:]
        ctx.extra["note"] = "%s · %s · 蒙版 %.2f~%.2f（%s） · %d 通道 %d×%d" % (
            how, algo, lo, hi, "保亮部" if protect_hi else "保暗部",
            ch_n, ww, hh)
        return path

    # ---------------------------------------------------------------- #
    def validate(self):
        v = str(self.default_params().get("曲线", "") or "")
        try:
            data = json.loads(v)
        except (TypeError, ValueError):
            return "曲线参数不是合法 JSON"
        if not isinstance(data, dict):
            return "曲线参数必须是 JSON 对象"
        lo = float(self.default_params().get("蒙版起点", MASK_LO_DEFAULT))
        hi = float(self.default_params().get("蒙版终点", MASK_HI_DEFAULT))
        if hi <= lo:
            return "蒙版终点要大于起点（否则退化成硬边）"
        return None
