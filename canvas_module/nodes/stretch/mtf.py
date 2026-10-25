# -*- coding: utf-8 -*-
"""中间调传递函数拉伸（MTF）—— Siril 直方图对话框里的 Midtones 那套。

一句话原理
----------
MTF 是「一段输入区间 → 一段输出曲线」的映射：低于阴影的全压到 0，
高于高光的全抬到 1，中间按一条 S 形曲线走，曲率由**中间调**一个数决定：

    out = ((m-1)·xp) / (((2m-1)·xp) - m)      xp = (x-阴影)/(高光-阴影)

m < 0.5 把中间调**压暗**（m 越小暗部越沉），m > 0.5 抬亮。
它是 PixInsight 的 ScreenTransferFunction / Siril 的 AutoStretch 的核心——
「自动估算」勾上时就是 Siril 的 autostretch 口径：阴影取
「中位数 - 2.8σ」（σ 由 MAD×1.4826 估），中间调按「背景落在 0.25」反解。

算法出处
--------
Siril master `src/filters/mtf.c`（命令 `mtf`，常量在 `src/filters/mtf.h`：
AS_DEFAULT_SHADOWS_CLIPPING=-2.80、AS_DEFAULT_TARGET_BACKGROUND=0.25）。
不调 siril，本地 numpy 重写。

数据口径
--------
读入 0~1，写 32 位浮点 FITS（0~1）。「三通道关联」勾上时三通道共用
一组参数（Siril 默认，适合先出整体影调）；不勾则逐通道各算一组
（适合单独纠色偏 —— 比如蓝通道背景没压干净时单独动它）。
"""

import os

import numpy as np

from ...graphics.port_item import GENERIC
from ...widgets.param_widgets import ParamSpec
from ..base import BaseNode
from ..base_node import CAT_STRETCH
from . import mtf_math
from .stretch_io import product_path, read_normalized, split_channels, write_f32


class MtfStretchNode(BaseNode):
    """MTF 拉伸：一个中间调滑杆定 S 曲线，可自动估算（Siril autostretch）。"""

    node_type = "stretch/mtf"
    title = "中间调拉伸"
    category = CAT_STRETCH

    inputs = [
        ("图像", GENERIC, False, True),
    ]
    outputs = [
        ("图像", GENERIC),
    ]

    params = [
        ParamSpec("自动估算", "check", default=True),
        # 三个滑杆只在关掉自动估算时出现（值照旧留着，切回来原样）
        ParamSpec("阴影", "slider", default=0.0, minimum=0.0,
                  maximum=1.0, step=0.001, decimals=3,
                  show_when=("自动估算", (False,))),
        ParamSpec("中间调", "slider", default=0.5, minimum=0.01,
                  maximum=0.99, step=0.001, decimals=3,
                  show_when=("自动估算", (False,))),
        ParamSpec("高光", "slider", default=1.0, minimum=0.01,
                  maximum=1.0, step=0.001, decimals=3,
                  show_when=("自动估算", (False,))),
        ParamSpec("三通道关联", "check", default=True),
    ]

    description = ("MTF 中间调拉伸，勾「自动估算」就是 Siril 的 autostretch"
                   "（阴影取中位数-2.8σ、背景目标 0.25）；也可手动拖三个滑杆")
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
            chans = [arr]

        linked = bool(ctx.p("三通道关联", True)) and len(chans) == 3
        auto = bool(ctx.p("自动估算", True))
        if auto:
            try:
                # linked=True 返回一组 (阴影, 中间调, 高光)；
                # linked=False 返回逐通道各一组。
                est = mtf_math.estimate_params(chans, linked=linked)
            except Exception as e:                       # noqa: BLE001
                ctx.extra["note"] = "自动估算失败：%s" % e
                return None
            params = est
            how_params = "自动估算"
        else:
            lo = float(ctx.p("阴影", 0.0) or 0.0)
            m = float(ctx.p("中间调", 0.5) or 0.5)
            hi = float(ctx.p("高光", 1.0) or 1.0)
            one = (lo, m, hi)
            params = one if (linked or len(chans) == 1) else [one] * len(chans)
            how_params = "手动 阴影=%.3f 中间调=%.3f 高光=%.3f" % one

        try:
            outs = mtf_math.apply_mtf(chans, params)
        except Exception as e:                           # noqa: BLE001
            ctx.extra["note"] = "MTF 计算失败：%s" % e
            return None

        out = outs[0] if len(outs) == 1 else np.stack(outs, axis=0)
        path = product_path(ctx, "mtf")
        ok, err = write_f32(path, out, "mtf %s linked=%s" % (how_params, linked))
        if not ok:
            ctx.extra["note"] = err
            return None

        ctx.set_outputs([path])
        ctx.extra["note"] = "%s · %s%s · %d 通道 %d×%d" % (
            how, how_params, "" if linked else "（逐通道）",
            len(outs), out.shape[-1], out.shape[-2])
        return path

    # ---------------------------------------------------------------- #
    def validate(self):
        for p in self.params:
            if p.name in ("阴影", "高光"):
                v = float(p.default)
                if v < 0.0 or v > 1.0:
                    return "%s只能在 0~1 之间" % p.name
            if p.name == "中间调":
                v = float(p.default)
                if v <= 0.0 or v >= 1.0:
                    return "中间调必须在 0 和 1 之间（取 0 或 1 时曲线没有意义）"
        return None
