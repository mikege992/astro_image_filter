# -*- coding: utf-8 -*-
"""基础裁剪 —— 按数值切一块矩形出来。

siril 命令（**1.4.4 实测**）
-----------------------------
    crop 宽 高 x y

**参数顺序是「宽 高 x y」，不是「x y 宽 高」**——这是任务包里最容易写错的一条，
实测 `crop 0 0 100 100`（按 x y w h 理解）会报参数错误。写在这里当路标。

x / y 是裁剪框左上角在原图里的坐标（从 0 开始）。
siril 自己会检查越界：宽高超出图像时它报错，所以这里只做基本自检。

坐标系提醒
----------
FITS 的像素坐标原点在**左上角**（与常见图像一致），y 向下增长。
这和天文图"南北"无关，纯粹是像素网格的方向。
"""

from ...graphics.port_item import COLOR_FITS, GENERIC, MONO_FITS
from ...widgets.param_widgets import ParamSpec
from ..base import BaseNode
from ..base_node import CAT_CROP


class BasicCropNode(BaseNode):

    node_type = "crop/basic_crop"
    title = "基础裁剪"
    category = CAT_CROP

    inputs = [
        ("图像", GENERIC, False, True),
    ]
    outputs = [
        ("图像", GENERIC),
    ]

    params = [
        ParamSpec("宽度", "int", default=500, minimum=1, maximum=100000),
        ParamSpec("高度", "int", default=500, minimum=1, maximum=100000),
        ParamSpec("X 起点", "int", default=0, minimum=0, maximum=100000),
        ParamSpec("Y 起点", "int", default=0, minimum=0, maximum=100000),
    ]

    description = "按数值裁出指定矩形区域（左上角起点 + 宽高）"

    # ---------------------------------------------------------------- #
    def box(self, ctx):
        """取出 (宽, 高, x, y)，并把"宽高至少为 1"这条底线守住。"""
        w = max(1, int(round(float(ctx.p("宽度", 500) or 500))))
        h = max(1, int(round(float(ctx.p("高度", 500) or 500))))
        x = max(0, int(round(float(ctx.p("X 起点", 0) or 0))))
        y = max(0, int(round(float(ctx.p("Y 起点", 0) or 0))))
        return w, h, x, y

    # ---------------------------------------------------------------- #
    def to_siril_command(self, ctx):
        if not ctx.first_input():
            return []
        w, h, x, y = self.box(ctx)
        cmds = [("crop", w, h, x, y)]
        if ctx.output:
            cmds.append(("save", ctx.output))
        return cmds

    # ---------------------------------------------------------------- #
    def validate_params(self, params):
        """参数自检（不依赖 ctx 的版本，界面上也能调）。

        只拦"必然失败"的输入：宽高为 0 siril 会直接报错，与其让它跑到
        一半才炸，不如在这里就给人一句听得懂的话。
        """
        try:
            w = int(round(float(params.get("宽度", 500) or 500)))
            h = int(round(float(params.get("高度", 500) or 500)))
        except (TypeError, ValueError):
            return "宽度 / 高度必须是数字"
        if w < 1 or h < 1:
            return "宽度与高度都必须大于 0"
        return None
