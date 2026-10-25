# -*- coding: utf-8 -*-
"""广义双曲拉伸（GHS）—— Siril 的 Generalised Hyperbolic Stretch 对话框同款。

一句话原理
----------
GHS 把「线性 / 对数 / 幂」三种拉伸用一条公式连起来，由两个数定形状：

    D  拉伸量（0~10，内部按 e^D-1 换算，所以是**指数级**的强度）
    B  局部指数，选函数族：-1 对数 / 0 指数 / >0 幂律（Siril 取值 0~15）
    SP 支点——曲线拐点落在哪个输入值上（暗星云取小，亮星系取大）
    LP / HP 暗部 / 亮部保护段：低于 LP 或高于 HP 的部分保持线性，不硬拉

除了「广义双曲」（PAYNE 正向/反向）两种主型，对话框里还有 asinh 正向/反向
两种变体和纯线性（只留黑场 BP）。本节点五种全做。

算法出处
--------
Siril master `src/filters/ght.c`（命令 `ghs` / `seqghs`）。这里是按源码
逐行重写的 numpy 版本，不调 siril：连 master 里 ``GHT_DISPATCH`` 宏漏掉
LINEAR 分支那个不可达 bug 都不复刻（路由保证 LINEAR 走逐通道路径）。

**D 是用户值**：Siril 在命令与对话框两处都做 ``params->D = expm1(D)``
（command.c:3534、g4_histogram.c:1951），节点滑杆显示的也是用户值，
内部换算只发生在数学层。

数据口径
--------
读入 0~1，写 32 位浮点 FITS（0~1）。色彩模型四种（独立通道 / 人眼亮度 /
平均亮度 / 饱和度）+ 裁剪四种（裁剪 / 重标定 / 全局重标定 / RGB 混合）
与 Siril 对话框逐项对应；默认值与 Siril 一致（独立通道 + RGB 混合）。
"""

import os

import numpy as np

from ...graphics.port_item import GENERIC
from ...widgets.param_widgets import ParamSpec
from ..base import BaseNode
from ..base_node import CAT_STRETCH
from . import ght_math
from .stretch_io import product_path, read_normalized, split_channels, write_f32

# 拉伸类型（与 ght.h 的 STRETCH_* 同序，值只增不改）
_TYPES = ("广义双曲", "广义双曲（反向）", "asinh", "asinh（反向）", "线性")
_TYPE_VALUE = {
    "广义双曲": ght_math.STRETCH_PAYNE_NORMAL,
    "广义双曲（反向）": ght_math.STRETCH_PAYNE_INVERSE,
    "asinh": ght_math.STRETCH_ASINH,
    "asinh（反向）": ght_math.STRETCH_INVASINH,
    "线性": ght_math.STRETCH_LINEAR,
}
# 非线性四种（D/SP/LP/HP 只在这几种下有意义；B 只有 PAYNE 两型用）
_NONLINEAR = _TYPES[:4]
_PAYNE = _TYPES[:2]

# 色彩模型（ght.h 的 COL_* 同序）
_COLOURS = ("独立通道", "人眼亮度", "平均亮度", "饱和度")
_COLOUR_VALUE = {
    "独立通道": ght_math.COL_INDEP,
    "人眼亮度": ght_math.COL_HUMANLUM,
    "平均亮度": ght_math.COL_EVENLUM,
    "饱和度": ght_math.COL_SAT,
}
# 裁剪模式（ght.h 的 clip_mode_t 同序）
_CLIPS = ("裁剪", "重标定", "全局重标定", "RGB 混合")
_CLIP_VALUE = {
    "裁剪": ght_math.CLIP,
    "重标定": ght_math.RESCALE,
    "全局重标定": ght_math.RESCALEGLOBAL,
    "RGB 混合": ght_math.RGBBLEND,
}


class GhtStretchNode(BaseNode):
    """GHS 拉伸：一个 D 定强度、一个 B 定函数族、SP 定拐点。"""

    node_type = "stretch/ght"
    title = "广义双曲拉伸"
    category = CAT_STRETCH

    inputs = [
        ("图像", GENERIC, False, True),
    ]
    outputs = [
        ("图像", GENERIC),
    ]

    params = [
        ParamSpec("拉伸类型", "combo", default="广义双曲", choices=_TYPES),
        # D：Siril 对话框默认 0（恒等），这里给 3 —— 开箱就能看出效果，
        # 用户再按图调。范围与命令一致：0~10（0 = 不动）。
        ParamSpec("拉伸量 D", "slider", default=3.0, minimum=0.0,
                  maximum=10.0, step=0.1, decimals=1,
                  show_when=("拉伸类型", _NONLINEAR)),
        ParamSpec("局部指数 B", "slider", default=6.0, minimum=0.0,
                  maximum=15.0, step=0.1, decimals=1,
                  show_when=("拉伸类型", _PAYNE)),
        ParamSpec("支点 SP", "slider", default=0.15, minimum=0.0,
                  maximum=1.0, step=0.01, decimals=2,
                  show_when=("拉伸类型", _NONLINEAR)),
        ParamSpec("暗部保护 LP", "slider", default=0.0, minimum=0.0,
                  maximum=1.0, step=0.01, decimals=2,
                  show_when=("拉伸类型", _NONLINEAR)),
        ParamSpec("亮部保护 HP", "slider", default=1.0, minimum=0.0,
                  maximum=1.0, step=0.01, decimals=2,
                  show_when=("拉伸类型", _NONLINEAR)),
        ParamSpec("黑场 BP", "slider", default=0.0, minimum=0.0,
                  maximum=1.0, step=0.01, decimals=2,
                  show_when=("拉伸类型", ("线性",))),
        ParamSpec("色彩模型", "combo", default="独立通道", choices=_COLOURS),
        ParamSpec("裁剪模式", "combo", default="RGB 混合", choices=_CLIPS),
    ]

    description = ("GHS：D 定强度（指数级）、B 定函数族、SP 定拐点。默认"
                   " D=3 / B=6 / SP=0.15 适合暗星云；要压亮部核心就把 D 调小")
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

        stype = _TYPE_VALUE.get(str(ctx.p("拉伸类型", "广义双曲") or "广义双曲"),
                                ght_math.STRETCH_PAYNE_NORMAL)
        D = float(ctx.p("拉伸量 D", 3.0) or 0.0)
        # B 只对 PAYNE 两型有效（Siril 命令校验里其它型强制 B=0）
        B = float(ctx.p("局部指数 B", 6.0) or 0.0) if stype in (
            ght_math.STRETCH_PAYNE_NORMAL, ght_math.STRETCH_PAYNE_INVERSE) else 0.0
        LP = float(ctx.p("暗部保护 LP", 0.0) or 0.0)
        SP = float(ctx.p("支点 SP", 0.15) or 0.0)
        HP = float(ctx.p("亮部保护 HP", 1.0) or 1.0)
        BP = float(ctx.p("黑场 BP", 0.0) or 0.0)
        colour = _COLOUR_VALUE.get(str(ctx.p("色彩模型", "独立通道") or "独立通道"),
                                   ght_math.COL_INDEP)
        clip = _CLIP_VALUE.get(str(ctx.p("裁剪模式", "RGB 混合") or "RGB 混合"),
                               ght_math.RGBBLEND)

        # LP <= SP <= HP（Siril 命令的同一条约束）。滑杆互不相约束，
        # 这里就近夹并照实报，不让用户以为"参数没生效"。
        fixed = ""
        if stype != ght_math.STRETCH_LINEAR:
            if LP > HP:
                LP = HP
                fixed = "（LP 超过 HP，已拉平）"
            if SP < LP:
                SP, fixed = LP, "（SP 小于 LP，已抬到 LP）"
            elif SP > HP:
                SP, fixed = HP, "（SP 大于 HP，已压到 HP）"

        try:
            outs = ght_math.apply_ght(chans, stype, D, B, LP, SP, HP, BP,
                                      colour, clip)
        except Exception as e:                           # noqa: BLE001
            ctx.extra["note"] = "GHS 计算失败：%s" % e
            return None

        out = outs[0] if len(outs) == 1 else np.stack(outs, axis=0)
        path = product_path(ctx, "ghs")
        ok, err = write_f32(path, out, "ghs D=%g B=%g LP=%g SP=%g HP=%g BP=%g" % (
            D, B, LP, SP, HP, BP))
        if not ok:
            ctx.extra["note"] = err
            return None

        ctx.set_outputs([path])
        ctx.extra["note"] = "%s · D=%g B=%g SP=%g%s · %d 通道 %d×%d" % (
            how, D, B, SP, fixed, len(outs), out.shape[-1], out.shape[-2])
        return path

    # ---------------------------------------------------------------- #
    def validate(self):
        for p in self.params:
            if p.name == "拉伸量 D":
                v = float(p.default)
                if v < 0.0 or v > 10.0:
                    return "拉伸量 D 只能在 0~10 之间"
            if p.name == "局部指数 B":
                v = float(p.default)
                if v < 0.0 or v > 15.0:
                    return "局部指数 B 只能在 0~15 之间"
        return None
