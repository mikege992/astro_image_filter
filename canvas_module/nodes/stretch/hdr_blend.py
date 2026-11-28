# -*- coding: utf-8 -*-
"""高光融合 —— 两种拉伸按亮度蒙版合成，暗部与亮部各取所需。

为什么一条曲线不够
------------------
拉伸是一条单调曲线，输出只有 0~1 这一段。同一条曲线要同时做到两件事：

    ① 把 1.5 倍天空的暗弱云气抬到「看得见」（约 0.4）；
    ② 把 40 倍天空的核心拉开层次（0.6 与 0.9 之间要分得开）。

①要求天空以上立刻很陡，②要求顶部不能平 —— 两者在同一段曲线上互相顶替。
实测（M42，1388 帧）：黑点取 0.020 时云气 0.40、核心只占 0.012 宽；黑点压到 0
核心能到 0.091 宽，但云气掉到 0.18。这是数学约束，不是参数没调好。

做法（天文后期的标准解法）
--------------------------
同一张线性图拉伸两遍：**主曲线**负责整体（保住云气），**核心曲线**黑点更低
（保住高光层次），再按**线性亮度**做一个平滑蒙版把两者合成。蒙版只看原始亮度，
所以接缝落在"本来就该过渡"的地方，不会出现圆环。

    out = 主曲线(x) · (1-m) + 核心曲线(x) · m
    m  = smoothstep(蒙版起点, 蒙版终点, 线性亮度)

主曲线的黑点不写死：按「最亮 0.1% 落到 0.90」反解 —— 比「中位 − 2.8σ」稳得多。
后者在超高信噪比的堆栈上（σ 只有天空的 0.2%）几乎正落在天空上，曲线在天空以上
指数爆炸，星云全挤进 0.9~1.0，颜色被压成白（M42 实测亮部 R/B 1.51 → 1.02）。
核心曲线的黑点 = 主黑点 × 「核心余量」。

参数
----
    目标背景   天空最终落在哪（0.13 左右；越大整幅越亮）
    核心余量   核心黑点 = 主黑点 × 该值；0 = 黑点压到 0（顶部最开），1 = 不分叉
    蒙版起点   线性亮度低于此值全用主曲线
    蒙版终点   线性亮度高于此值全用核心曲线
"""

import os

import numpy as np

from ...graphics.port_item import GENERIC
from ...widgets.param_widgets import ParamSpec
from ..base import BaseNode
from ..base_node import CAT_STRETCH
from ..enhance.wavelet_sharpen import LUM_W
from . import mtf_math
from .stretch_io import (product_path, read_normalized, split_channels,
                         write_f32)

TARGET_DEFAULT = 0.13
CORE_DEFAULT = 0.50
MASK_LO_DEFAULT = 0.22
MASK_HI_DEFAULT = 0.55
LIFT_DEFAULT = 0.95     # 「最亮 0.1%」落点：越大暗部越足、顶部余量越少
TOP_PCT = 99.9          # 「最亮」取哪个分位
TOP_OUT = 0.90          # 主曲线把它送到哪（剩 10% 给颜色和层次）


def _mtf_scalar(m, x):
    """单点 MTF（与 `mtf_math.apply_mtf` 同一公式，供反解用）。"""
    return ((m - 1.0) * x) / ((2.0 * m - 1.0) * x - m)


def solve_midtone(x_norm, target):
    """反解中间调：让归一化后的 x_norm 落到 target。"""
    a, b = 1e-7, 0.999999
    for _ in range(80):
        m = (a + b) / 2.0
        if _mtf_scalar(m, x_norm) > target:
            a = m
        else:
            b = m
    return (a + b) / 2.0


def curve_at(lo, m, x):
    """把 [lo, 1] 归一化后过 MTF。"""
    xp = (x - lo) / max(1.0 - lo, 1e-9)
    xp = min(max(xp, 0.0), 1.0)
    return _mtf_scalar(m, xp) if xp > 0 else 0.0


def solve_shadow(sky, top, target=TARGET_DEFAULT, want=TOP_OUT):
    """找黑点：让「最亮 top」落到 want，同时天空落到 target。

    f(lo) 随 lo 增大而增大（黑点越靠近天空，顶部压得越狠），所以二分。
    """
    lo_a, lo_b = 0.0, sky * 0.995
    for _ in range(60):
        lo = (lo_a + lo_b) / 2.0
        m = solve_midtone(max(sky - lo, 1e-9) / max(1.0 - lo, 1e-9), target)
        if curve_at(lo, m, top) < want:
            lo_a = lo
        else:
            lo_b = lo
    return (lo_a + lo_b) / 2.0


def blend_curves(chans, target=TARGET_DEFAULT, core_ratio=CORE_DEFAULT,
                 mask_lo=MASK_LO_DEFAULT, mask_hi=MASK_HI_DEFAULT,
                 lift=TOP_OUT):
    """两遍拉伸 + 亮度蒙版合成。

    Args:
        chans: 每通道一个 2 维 float 数组（0~1）。
        target: 天空最终落点。
        core_ratio: 核心黑点 = 主黑点 × 该值。
        mask_lo / mask_hi: 线性亮度蒙版的起止。
        lift: 「最亮 0.1%」落在哪（0.90~0.99）。越大整幅越亮、暗部云气越足，
            顶部落点越高、核心可用的余量越少。

    Returns:
        (输出数组 (C,H,W), 说明 dict)
    """
    stack = np.stack([np.asarray(c, np.float32) for c in chans], 0)
    if len(chans) == 3:
        lum = (LUM_W[0] * stack[0] + LUM_W[1] * stack[1]
               + LUM_W[2] * stack[2])
    else:
        lum = stack[0]

    sky = float(np.nanmedian(lum))
    top = float(np.nanpercentile(lum, TOP_PCT))
    if not np.isfinite(sky) or sky <= 0:
        raise ValueError("天空电平无效（%r）" % sky)

    lo_main = solve_shadow(sky, top, target, want=lift)
    m_main = solve_midtone(max(sky - lo_main, 1e-9) / max(1.0 - lo_main, 1e-9),
                           target)
    ratio = float(min(max(core_ratio, 0.0), 1.0))
    lo_core = lo_main * ratio
    m_core = solve_midtone(max(sky - lo_core, 1e-9) / max(1.0 - lo_core, 1e-9),
                           target)

    main = np.stack(mtf_math.apply_mtf(chans, (lo_main, m_main, 1.0)), 0)
    core = np.stack(mtf_math.apply_mtf(chans, (lo_core, m_core, 1.0)), 0) \
        if ratio < 0.999 else main

    t = (lum - float(mask_lo)) / max(float(mask_hi) - float(mask_lo), 1e-6)
    t = np.clip(t, 0.0, 1.0)
    mask = (t * t * (3.0 - 2.0 * t))[None]
    out = np.clip(main * (1.0 - mask) + core * mask, 0.0, 1.0)

    return out.astype(np.float32), {
        "sky": sky, "top": top, "lift": lift,
        "lo_main": lo_main, "m_main": m_main,
        "lo_core": lo_core, "m_core": m_core,
    }


class HdrBlendNode(BaseNode):
    """高光融合：一张线性图进，一张「暗部够亮、核心不糊」的图出。"""

    node_type = "stretch/hdr_blend"
    title = "高光融合"
    category = CAT_STRETCH

    inputs = [
        ("图像", GENERIC, False, True),
    ]
    outputs = [
        ("图像", GENERIC),
    ]

    params = [
        ParamSpec("目标背景", "slider", default=TARGET_DEFAULT,
                  minimum=0.05, maximum=0.30, step=0.005, decimals=3),
        ParamSpec("整体提亮", "slider", default=LIFT_DEFAULT,
                  minimum=0.80, maximum=0.999, step=0.001, decimals=3),
        ParamSpec("核心余量", "slider", default=CORE_DEFAULT,
                  minimum=0.0, maximum=1.0, step=0.05, decimals=2),
        ParamSpec("蒙版起点", "slider", default=MASK_LO_DEFAULT,
                  minimum=0.02, maximum=0.60, step=0.01, decimals=2),
        ParamSpec("蒙版终点", "slider", default=MASK_HI_DEFAULT,
                  minimum=0.05, maximum=0.90, step=0.01, decimals=2),
    ]

    description = ("同一张图拉伸两遍（主曲线保云气、核心曲线保高光层次），"
                   "再按线性亮度蒙版合成。代替「中间调拉伸」，专治核心白饼")
    params_tight = True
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

        chans = split_channels(arr)
        mono = chans is None
        if mono:
            chans = [np.asarray(arr, np.float32)]
        else:
            chans = [np.asarray(c, np.float32) for c in chans]

        target = float(ctx.p("目标背景", TARGET_DEFAULT) or TARGET_DEFAULT)
        ratio = float(ctx.p("核心余量", CORE_DEFAULT))
        mlo = float(ctx.p("蒙版起点", MASK_LO_DEFAULT))
        mhi = float(ctx.p("蒙版终点", MASK_HI_DEFAULT))
        lift = float(ctx.p("整体提亮", LIFT_DEFAULT))

        ctx.step(1, 2, "两遍拉伸", 0.2)
        try:
            out, info = blend_curves(chans, target, ratio, mlo, mhi, lift)
        except ValueError as e:
            ctx.extra["note"] = "拉伸失败：%s" % e
            return None

        ctx.step(2, 2, "写成品", 0.85)
        path = product_path(ctx, "hdr_blend")
        ok, err = write_f32(
            path, out,
            "hdr_blend target=%.3f lift=%.3f core=%.2f mask=%.2f~%.2f "
            "lo=%.4f/%.4f m=%.4f/%.4f"
            % (target, lift, ratio, mlo, mhi, info["lo_main"], info["lo_core"],
               info["m_main"], info["m_core"]))
        if not ok:
            ctx.extra["note"] = err
            return None

        ctx.set_outputs([path])
        ctx.extra["note"] = (
            "%s · 天空 %.5f → %.2f · 提亮 %.3f · 黑点 %.4f / %.4f · "
            "蒙版 %.2f~%.2f · %d 通道 %d×%d"
            % (how, info["sky"], target, lift, info["lo_main"], info["lo_core"],
               mlo, mhi, out.shape[0], out.shape[-1], out.shape[-2]))
        return path

    # ---------------------------------------------------------------- #
    def validate(self):
        defaults = self.default_params()
        for spec in self.params:
            val = defaults.get(spec.name, spec.default)
            try:
                val = float(val)
            except (TypeError, ValueError):
                return "%s 应该是数字，现在是 %r" % (spec.name, val)
            if not (spec.minimum <= val <= spec.maximum):
                return ("%s 默认值 %.3g 超出 %.3g~%.3g"
                        % (spec.name, val, spec.minimum, spec.maximum))
        if float(defaults.get("蒙版终点", MASK_HI_DEFAULT)) <= \
                float(defaults.get("蒙版起点", MASK_LO_DEFAULT)):
            return "蒙版终点要大于蒙版起点"
        return None
