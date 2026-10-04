# -*- coding: utf-8 -*-
"""背景中和 —— 把整体偏色 / 偏亮的背景拉回中性。

任务包原文 vs 实测
------------------
    原文：  bg_neutralize          ❌
    实测：  `Unknown command: 'bgneutralize' or not implemented yet`
            `bg_neutralize` 同样不存在

siril-cli **1.4.4 里没有"背景中和"这条命令**。siril GUI 里对应的功能是
「Image Processing → Background neutralization」，但命令行没暴露。

采用的近似方案（用户确认的**方案 A**）
--------------------------------------
用 **`subsky 1`**（1 阶多项式背景扣除）做近似：

    为什么要"中和"：一张图的背景（没有星光的区域）本应该是中性灰——
    R≈G≈B；实际因为光污染、滤镜偏差，背景会偏蓝或偏红。
    `subsky 1` 拟合并扣除一个平面梯度，它把背景拉平到接近零，
    对**单通道**图来说效果就等同于"背景归零/中和"；
    对**彩色**图的作用是压掉整体梯度（不是严格的通道间平衡，
    但比什么都不做接近目标）。

**这里如实告诉用户"用的是近似"**（写进 description 和界面工具提示），
而不是起一个叫"背景中和"的名字却偷偷做别的事——那样用户看到结果不对
也找不到原因。

将来 siril 命令行支持真正的 neutralization，或者接上 GraXpert 时，
把 `to_siril_command()` 换成对应的命令即可，节点名与参数都不用改。
"""

from ...graphics.port_item import COLOR_FITS, GENERIC, MONO_FITS
from ...widgets.param_widgets import ParamSpec
from ..base import BaseNode
from ..base_node import CAT_BG


class BackgroundNeutralizeNode(BaseNode):

    node_type = "background/neutralize"
    title = "背景中和（多项式近似）"
    category = CAT_BG

    inputs = [
        ("图像", GENERIC, False, True),
    ]
    outputs = [
        ("图像", GENERIC),
    ]

    params = [
        # 近似方案的核心就是把阶数固定在低阶：高阶会连信号一起改
        ParamSpec("强度阶数", "int", default=1, minimum=1, maximum=2),
        ParamSpec("附带背景提取", "check", default=False),
    ]

    description = ("把背景拉回中性（近似实现：用 subsky 1 做低阶背景扣除，"
                   "不是 siril 原生的 neutralization）")

    # ---------------------------------------------------------------- #
    def to_siril_command(self, ctx):
        """生成 `subsky 1`（低阶扣除 ≈ 背景拉平）。

        为什么顺序是「先中和、后提取」而不是反过来：中和的目的是把梯度压掉，
        压完再做一次高阶提取能看得更清楚。所以开了「附带背景提取」时，
        在 `subsky 1` 后面再跟一条 `subsky 2`。
        """
        if not ctx.first_input():
            return []

        deg = max(1, min(2, int(round(float(ctx.p("强度阶数", 1) or 1)))))
        cmds = [
            "# 近似实现：siril 1.4.4 没有 native 背景中和命令，"
            "此处用低阶 subsky 扣除代替",
            ("subsky", deg),
        ]
        if bool(ctx.p("附带背景提取", False)):
            cmds.append(("subsky", 2))

        if ctx.output:
            cmds.append(("save", ctx.output))
        return cmds
