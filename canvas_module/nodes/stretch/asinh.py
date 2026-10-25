# -*- coding: utf-8 -*-
"""反双曲正弦拉伸（asinh）—— Siril 的 Asinh Transformation 对话框同款。

一句话原理
----------
普通拉伸（幂/对数）在暗部抬得慢、亮部压得快，asinh 在**接近 0 时近似线性、
在大值处近似对数**，两头都照顾到：

    out = asinh(β·x) / asinh(β)        （x 已扣掉黑场并归一）

Siril 的实现不是直接套这个公式，而是把它改写成「按亮度比例缩放」：
先算整像素的加权亮度 x，求缩放系数 k = asinh(βx)/(x·asinh β)，
三个通道都乘同一个 k —— 所以 asinh 拉伸**天然保色相**，
不会像逐通道拉伸那样把蓝天拉成紫色。

算法出处
--------
Siril master `src/filters/asinh.c`（命令 `asinh`）。这里是按源码重写的
numpy 版本，不调 siril：一张图进一张图出，起进程比算本身还慢。
黑场偏移、人眼/均权、四种裁剪模式全部照搬，连 RGBBLEND 的
「tf 存因子而非独立拉伸值」这个源码细节也照搬（数学上它退化为裁剪）。

数据口径
--------
读入 0~1（16 位文件自动除 65535），写出 32 位浮点 FITS（0~1），
与 siril 的拉伸输出同口径——下游「保存图像」负责换位深。
"""

import os

import numpy as np

from ...graphics.port_item import GENERIC
from ...widgets.param_widgets import ParamSpec
from ..base import BaseNode
from ..base_node import CAT_STRETCH
from . import asinh_math
from .stretch_io import product_path, read_normalized, split_channels, write_f32

# 裁剪模式（与 siril 的 clip_mode_t 同序，值只增不改）
_CLIP_MODES = ("裁剪", "重标定", "全局重标定", "RGB 混合")
_MODE_VALUE = {
    "裁剪": asinh_math.CLIP,
    "重标定": asinh_math.RESCALE,
    "全局重标定": asinh_math.RESCALEGLOBAL,
    "RGB 混合": asinh_math.RGBBLEND,
}


class AsinhStretchNode(BaseNode):
    """asinh 拉伸：暗部线性、亮部对数，且保色相。"""

    node_type = "stretch/asinh"
    title = "反双曲正弦拉伸"
    category = CAT_STRETCH

    inputs = [
        ("图像", GENERIC, False, True),
    ]
    outputs = [
        ("图像", GENERIC),
    ]

    params = [
        ParamSpec("拉伸强度", "slider", default=10.0, minimum=1.0,
                  maximum=1000.0, step=1.0, decimals=1),
        ParamSpec("黑场偏移", "slider", default=0.0, minimum=0.0,
                  maximum=0.9, step=0.01, decimals=2),
        ParamSpec("人眼加权", "check", default=False),
        ParamSpec("裁剪模式", "combo", default="RGB 混合", choices=_CLIP_MODES),
    ]

    description = ("asinh 拉伸：暗部接近线性、亮部接近对数，按亮度整体缩放"
                   "所以保色相。强度 10 是 Siril 默认值，星云很暗时可以试 30~100")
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

        beta = float(ctx.p("拉伸强度", 10.0) or 10.0)
        offset = float(ctx.p("黑场偏移", 0.0) or 0.0)
        human = bool(ctx.p("人眼加权", False))
        mode = _MODE_VALUE.get(str(ctx.p("裁剪模式", "RGB 混合") or "RGB 混合"),
                               asinh_math.RGBBLEND)

        try:
            outs = asinh_math.apply_asinh(chans, beta, offset, human, mode)
        except Exception as e:                           # noqa: BLE001
            ctx.extra["note"] = "asinh 计算失败：%s" % e
            return None

        out = outs[0] if len(outs) == 1 else np.stack(outs, axis=0)
        path = product_path(ctx, "asinh")
        ok, err = write_f32(path, out, "asinh beta=%g offset=%g mode=%s" % (beta, offset, mode))
        if not ok:
            ctx.extra["note"] = err
            return None

        ctx.set_outputs([path])
        ctx.extra["note"] = "%s · β=%g 偏移=%g · %d 通道 %d×%d" % (
            how, beta, offset, len(outs), out.shape[-1], out.shape[-2])
        return path

    # ---------------------------------------------------------------- #
    def validate(self):
        for p in self.params:
            if p.name == "拉伸强度":
                v = float(p.default)
                if v < 1.0:
                    return "拉伸强度至少是 1（小于 1 时 asinh 会反向压缩）"
        return None
