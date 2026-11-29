# -*- coding: utf-8 -*-
"""高光收敛 —— 管线的最后一步：把顶到 255 的那一小撮收下来。

为什么单独成节点、而且必须放在最后
----------------------------------
拉伸把星点推到 255 是正常的（它们本来就该亮），但整幅动不动就是一片纯白，
"死白"的像素数量会远多于星点本身 —— M42 实测占 0.3%，而官方三张成片都只有
0.03%。这个差距不在核心，在满天星点：核心可以靠「核心还原」压，星点不行，
它们散落在整幅图上。

放在拉伸节点里不管用：后面的对比度、小波锐化会把刚压下去的值**又顶回 1.0**
（实测 p99.9 从 0.961 反弹到 0.991）。所以这一步必须是管线末端。

算法
----
只压拐点以上的部分，拐点以下**逐像素不动**：

    d  = max(v - knee, 0)
    v' = v - d + d / (1 + d · strength)

knee=0.92、strength=12 时，1.0 → 0.96；0.92 以下的像素完全保持原值。
换来的效果是：暗部、星云、天空一个数都不变，只是不再有死白。

参数
----
    高光拐点   从哪个亮度开始压（0.92 默认；1.00 = 不压）
    拐点强度   压多狠（12 默认；0 = 关闭）
"""

import os

import numpy as np

from ...graphics.port_item import GENERIC
from ...widgets.param_widgets import ParamSpec
from ..base import BaseNode
from ..base_node import CAT_ENHANCE
from ..stretch.stretch_io import (product_path, read_normalized, split_channels,
                                  write_f32)

KNEE_DEFAULT = 0.92
STRENGTH_DEFAULT = 12.0


def highlight_rolloff(rgb, knee=KNEE_DEFAULT, strength=STRENGTH_DEFAULT):
    """只压拐点以上；拐点以下原样返回。"""
    if strength <= 0.0 or knee >= 1.0:
        return np.asarray(rgb, np.float32)
    d = np.maximum(rgb - float(knee), 0.0)
    return np.clip(rgb - d + d / (1.0 + d * float(strength)), 0.0, 1.0)


class HighlightRolloffNode(BaseNode):
    """高光收敛：把纯白收成 0.96，拐点以下不动。"""

    node_type = "enhance/highlight_rolloff"
    title = "高光收敛"
    category = CAT_ENHANCE

    inputs = [
        ("图像", GENERIC, False, True),
    ]
    outputs = [
        ("图像", GENERIC),
    ]

    params = [
        ParamSpec("高光拐点", "slider", default=KNEE_DEFAULT,
                  minimum=0.80, maximum=1.0, step=0.01, decimals=2),
        ParamSpec("拐点强度", "slider", default=STRENGTH_DEFAULT,
                  minimum=0.0, maximum=40.0, step=1.0, decimals=0),
    ]

    description = ("管线收尾：只把 0.92 以上的部分往回收（1.0 → 0.96），"
                   "拐点以下逐像素不动。必须放在锐化之后，否则会被顶回去")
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
        rgb = np.asarray(arr, np.float32) if mono else \
            np.stack([np.asarray(c, np.float32) for c in chans], 0)

        knee = float(ctx.p("高光拐点", KNEE_DEFAULT))
        strength = float(ctx.p("拐点强度", STRENGTH_DEFAULT))

        ctx.step(1, 2, "收高光", 0.3)
        out = highlight_rolloff(rgb, knee, strength)
        before = float((np.max(rgb, axis=0) >= 0.99).mean() * 100) if not mono \
            else float((rgb >= 0.99).mean() * 100)
        after = float((np.max(out, axis=0) >= 0.99).mean() * 100) if not mono \
            else float((out >= 0.99).mean() * 100)

        ctx.step(2, 2, "写成品", 0.85)
        path = product_path(ctx, "highlight_rolloff")
        ok, err = write_f32(path, out,
                            "highlight_rolloff knee=%.2f strength=%g"
                            % (knee, strength))
        if not ok:
            ctx.extra["note"] = err
            return None

        ctx.set_outputs([path])
        ctx.extra["note"] = ("%s · 拐点 %.2f/%.0f · 纯白 %.2f%% → %.2f%%"
                             % (how, knee, strength, before, after))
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
