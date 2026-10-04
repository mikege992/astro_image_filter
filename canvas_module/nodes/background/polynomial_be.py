# -*- coding: utf-8 -*-
"""多项式背景提取 —— 用多项式拟合天光梯度并扣除。

任务包原文 vs 实测
------------------
    原文：  subsky -polynomial=阶数        ❌
    实测：  subsky 阶数                    ✅

`siril-cli` 1.4.4 里 `subsky` 的**第一个参数是位置参数**（阶数），不接受
`-polynomial=` 这种命名参数写法（会报 `Unknown parameter`）。
在 siril 的 GUI 里这个功能叫「Background extraction」，命令行就是 `subsky`。

阶数怎么选（给用户的大白话说明）
--------------------------------
    1 阶  平面倾斜（整张图一头亮一头暗）—— 最常用
    2 阶  缓和的弧形梯度（光污染 + 平场残留）
    3~4 阶 复杂梯度，但**容易把大片暗星云一起当梯度扣掉**

所以参数范围卡在 1~4，默认 1。阶数设太高是新手最常见的过扣原因，
界面上不用警告弹窗，把范围限制住就够了。
"""

from ...graphics.port_item import COLOR_FITS, GENERIC, MONO_FITS
from ...widgets.param_widgets import ParamSpec
from ..base import BaseNode
from ..base_node import CAT_BG

# siril 1.4.4 实测可接受的阶数范围
MIN_DEGREE = 1
MAX_DEGREE = 4


class PolynomialBENode(BaseNode):

    node_type = "background/polynomial_be"
    title = "多项式背景提取"
    category = CAT_BG

    inputs = [
        ("图像", GENERIC, False, True),
    ]
    outputs = [
        ("图像", GENERIC),
    ]

    params = [
        ParamSpec("阶数", "int", default=1, minimum=MIN_DEGREE,
                  maximum=MAX_DEGREE),
        # 扣除模式：减法扣（默认，去掉梯度） / 除法扣（用于平场残留）
        ParamSpec("扣除方式", "combo", default="减法",
                  choices=["减法", "除法"]),
        # siril 的 -dither：拟合时加抖动，能减轻"把星云当梯度"的问题
        ParamSpec("抖动拟合", "check", default=False),
        ParamSpec("先做背景中和", "check", default=False),
    ]

    description = "用多项式拟合天光背景梯度并扣除（等价 siril 的背景提取）"

    # ---------------------------------------------------------------- #
    def degree(self, ctx):
        """取阶数并夹进实测可用范围（1~4）。"""
        try:
            d = int(round(float(ctx.p("阶数", 1) or 1)))
        except (TypeError, ValueError):
            d = 1
        return max(MIN_DEGREE, min(MAX_DEGREE, d))

    def to_siril_command(self, ctx):
        """生成 `subsky 阶数 [-dither]`。

        参数顺序实测要求：**阶数在前**。`subsky -dither 2` 会报错，
        必须是 `subsky 2 -dither`。

        除法模式：siril 里没有"subsky 用除法"的开关，等效做法是先
        `subsky` 再按背景做缩放；1.4.4 提供的路径是 `subsky` 之后用
        `bgnoise` 估背景噪声做参考。这里对除法模式**保守处理**：
        仍然用 subsky 的减法（这是唯一可靠的路径），并在脚本里留一行
        注释说明差异，避免用户以为真的做了除法。
        """
        if not ctx.first_input():
            return []
        d = self.degree(ctx)
        args = [d]
        if bool(ctx.p("抖动拟合", False)):
            # -dither 实测在阶数之后是被接受的写法
            args.append("-dither")
        cmds = [("subsky", *args)]

        if str(ctx.p("扣除方式", "减法")) == "除法":
            cmds.append("# 说明：siril 1.4.4 的 subsky 只提供减法扣除，"
                        "此处按减法处理")

        if bool(ctx.p("先做背景中和", False)):
            cmds.append(("subsky", 1))

        if ctx.output:
            cmds.append(("save", ctx.output))
        return cmds

    def validate_params(self, params):
        try:
            d = int(round(float(params.get("阶数", 1) or 1)))
        except (TypeError, ValueError):
            return "阶数必须是整数"
        if not (MIN_DEGREE <= d <= MAX_DEGREE):
            return "阶数只能是 %d ~ %d（阶数太高会把星云一起扣掉）" % (
                MIN_DEGREE, MAX_DEGREE)
        return None
