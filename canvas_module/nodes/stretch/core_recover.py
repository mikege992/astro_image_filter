# -*- coding: utf-8 -*-
"""核心还原 —— 把过曝的核心从同一张数据里「救」回来，暗部一点都不动。

要解决的问题
------------
深空拉伸里有一个绕不开的取舍：把暗部云气抬到看得见，曲线就必须在天空以上
非常陡；同一个陡度会让亮部一路压平，核心变成一整片 255，什么细节都不剩。

在 8 位图上，这件事没有两全的曲线解：只要核心要出层次，它就得低于 255，
而它周围那一圈已经被推到 255 的"亮墙"又不肯让位 —— 贴进去的核心比周围暗，
看起来就是一口灰锅（实测核心亮带 0.0000）。

这里换一个维度：**不按亮度分界，按空间分界**。
以最亮区域的重心为圆心做一个径向渐变，在圆心附近做两件事：

    ① 把那块白压下来一点点（`压制强度`，默认 18%）—— 让出顶部空间；
    ② 把「低黑点拉伸」里的高频细节按同样的径向权重注进去 —— 补回层次。

径向渐变跨 20%~25% 短边，足够缓，看不出圆形痕迹；而暗部（径向权重为 0 的
地方）一个像素都不动，暗云、尘埃带、星点全部保持原样。

为什么细节要从另一遍拉伸取
--------------------------
主拉伸已经把核心压平了，它自己不含可恢复的层次。参考拉伸把黑点降到主黑点的
一半（`核心余量` 固定 0.5），顶部留出了 ~0.1 的跨度，那里才有真细节。
两者来自同一份线性数据，所以不是"造假"，是把被压缩掉的信息换个位置放回去。

参数
----
    目标背景   主拉伸把天空落在哪（0.13 与「中间调拉伸」的自动口径一致）
    压制强度   圆心处压掉多少（0 = 不压，0.18 默认；再大核心会发灰）
    半径       径向渐变的作用半径，按**短边百分比**给（默认 25%）
    细节增益   注入的细节强度（1.0 为原样）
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
DROP_DEFAULT = 0.18
RADIUS_PCT_DEFAULT = 25.0
GAIN_DEFAULT = 1.0
CORE_RATIO = 0.5          # 参考拉伸的黑点 = 主黑点 × 该值（固定，不开放）
SHADOWS_CLIP = -2.8       # 自动拉伸的黑场裁剪（与 mtf_math 一致）
DETAIL_FRAC = 0.008       # 细节半径 = 短边 × 该值（1811 → 约 14.5 像素）


def _midtone(lo, x, target):
    """反解中间调：把去黑点归一化后的 x 送到 target。"""
    xp = (x - lo) / max(1.0 - lo, 1e-9)
    xp = min(max(xp, 0.0), 1.0)
    a, b = 1e-7, 0.999999
    for _ in range(80):
        m = (a + b) / 2.0
        o = ((m - 1.0) * xp) / ((2.0 * m - 1.0) * xp - m)
        if o > target:
            a = m
        else:
            b = m
    return (a + b) / 2.0


def _luminance(stack):
    return (LUM_W[0] * stack[0] + LUM_W[1] * stack[1] + LUM_W[2] * stack[2])


def _blur(plane, sigma):
    import cv2
    return cv2.GaussianBlur(np.asarray(plane, np.float32), (0, 0), float(sigma))


def recover_core(chans, target=TARGET_DEFAULT, drop=DROP_DEFAULT,
                 radius_pct=RADIUS_PCT_DEFAULT, gain=GAIN_DEFAULT):
    """主拉伸 + 径向压顶 + 注入参考拉伸的细节。

    Returns:
        (输出 (C,H,W), 说明 dict)。没有可识别的核心时返回原主拉伸结果，
        `info["center"]` 为 None（表示没找到核心，未做任何修改）。
    """
    stack = np.stack([np.asarray(c, np.float32) for c in chans], 0)
    lum = _luminance(stack) if len(chans) == 3 else stack[0]

    params = mtf_math.estimate_params(list(chans), linked=True,
                                     shadows_clipping=SHADOWS_CLIP,
                                     target_bg=target)
    lo, m, hi = (float(params[0]), float(params[1]), float(params[2]))
    main = np.stack(mtf_math.apply_mtf(list(chans), (lo, m, hi)), 0)

    h, w = lum.shape[-2], lum.shape[-1]
    short = float(min(h, w))
    info = {"lo": lo, "m": m, "center": None, "radius": 0.0, "drop": 0.0}

    core = lum > 0.5
    if not core.any() or drop <= 0.0:
        return np.clip(main, 0, 1).astype(np.float32), info

    ys, xs = np.nonzero(core)
    cy, cx = float(ys.mean()), float(xs.mean())

    lo2 = lo * CORE_RATIO
    m2 = _midtone(lo2, float(np.median(lum)), target)
    ref = np.stack(mtf_math.apply_mtf(list(chans), (lo2, m2, hi)), 0)
    yref = _luminance(ref) if len(chans) == 3 else ref[0]
    detail = yref - _blur(yref, max(3.0, short * DETAIL_FRAC))

    radius = max(8.0, float(radius_pct) / 100.0 * short)
    yy = np.arange(h, dtype=np.float32)[:, None]
    xx = np.arange(w, dtype=np.float32)[None, :]
    r = np.sqrt((yy - cy) ** 2 + (xx - cx) ** 2)
    t = np.clip(r / radius, 0.0, 1.0)
    mask = 1.0 - (t * t * (3.0 - 2.0 * t))

    out = main - mask[None] * float(drop) + (mask * float(gain))[None] * detail[None]
    info.update({"center": (cy, cx), "radius": radius, "drop": float(drop)})
    return np.clip(out, 0, 1).astype(np.float32), info


class CoreRecoverNode(BaseNode):
    """核心还原：暗部不动，把过曝核心的层次从同一份数据里找回来。"""

    node_type = "stretch/core_recover"
    title = "核心还原"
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
        ParamSpec("压制强度", "slider", default=DROP_DEFAULT,
                  minimum=0.0, maximum=0.50, step=0.01, decimals=2),
        ParamSpec("半径", "slider", default=RADIUS_PCT_DEFAULT,
                  minimum=5.0, maximum=60.0, step=1.0, decimals=0),
        ParamSpec("细节增益", "slider", default=GAIN_DEFAULT,
                  minimum=0.0, maximum=2.0, step=0.05, decimals=2),
    ]

    description = ("先按自动口径整体拉伸（暗部照旧），再以最亮区域为圆心做径向压制，"
                   "把低黑点拉伸里的核心细节注回去。暗部一个像素都不动")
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
        if chans is None:
            chans = [np.asarray(arr, np.float32)]
        else:
            chans = [np.asarray(c, np.float32) for c in chans]

        target = float(ctx.p("目标背景", TARGET_DEFAULT) or TARGET_DEFAULT)
        drop = float(ctx.p("压制强度", DROP_DEFAULT))
        pct = float(ctx.p("半径", RADIUS_PCT_DEFAULT))
        gain = float(ctx.p("细节增益", GAIN_DEFAULT))

        ctx.step(1, 2, "拉两遍并回填核心", 0.2)
        try:
            out, info = recover_core(chans, target, drop, pct, gain)
        except ValueError as e:
            ctx.extra["note"] = "拉伸失败：%s" % e
            return None

        ctx.step(2, 2, "写成品", 0.85)
        path = product_path(ctx, "core_recover")
        ok, err = write_f32(
            path, out,
            "core_recover target=%.3f drop=%.2f radius=%.0fpx gain=%.2f "
            "lo=%.4f m=%.4f"
            % (target, drop, info["radius"], gain, info["lo"], info["m"]))
        if not ok:
            ctx.extra["note"] = err
            return None

        ctx.set_outputs([path])
        if info["center"] is None:
            note = "%s · 没找到亮核（>0.5），原样拉伸" % how
        else:
            note = ("%s · 天空→%.2f · 黑点 %.4f · 核心 (%.0f,%.0f) 半径 %.0f 压 %.0f%% · "
                    "%d 通道 %d×%d"
                    % (how, target, info["lo"], info["center"][0], info["center"][1],
                       info["radius"], drop * 100, out.shape[0],
                       out.shape[-1], out.shape[-2]))
        ctx.extra["note"] = note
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
        return None
