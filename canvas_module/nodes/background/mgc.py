# -*- coding: utf-8 -*-
"""MGC 多尺度梯度校正 —— **占位节点，不可拖入画布**。

为什么是占位
------------
MGC（Multi-scale Gradient Correction）不是 siril 自带命令，它的实现分布在
不同的第三方脚本 / 独立程序里，本机 `siril-cli 1.4.4` 上实测**没有对应命令**：

    mgc / multiscale_gradient / mgcc    →  `Unknown command`

要把它做成真节点，需要先定下来三件事（都属于"外部依赖"，不是节点逻辑）：

1. **用哪个实现**：Siril 社区有几个不同作者的多尺度梯度脚本，算法与参数各异；
2. **怎么调用**：是 `pyscript` 跑 Python 脚本，还是要装独立可执行文件；
3. **参数怎么传**：每个实现的参数名与含义都不同。

在没有定下来之前**写成真节点只有一个后果**：生成一条必然报错的命令，
或者偷偷降级成别的处理（用户拿到不一样的结果却毫不知情）。

所以按用户确认的口径标成占位。`placeholder = True` → 工具箱标灰、拖不动。
把可用版本确定下来之后，只要把 `placeholder` 改 False 并补上
`to_siril_command()`，界面与引擎都不用动。
"""

from ...graphics.port_item import COLOR_FITS, GENERIC, MONO_FITS
from ...widgets.param_widgets import ParamSpec
from ..base import BaseNode
from ..base_node import CAT_BG


class MGCNode(BaseNode):

    node_type = "background/mgc"
    title = "MGC 多尺度梯度校正"
    category = CAT_BG

    inputs = [
        ("图像", GENERIC, False, True),
    ]
    outputs = [
        ("图像", GENERIC),
    ]

    params = [
        ParamSpec("尺度数", "int", default=4, minimum=1, maximum=12),
        ParamSpec("强度", "slider", default=0.5, minimum=0.0, maximum=1.0,
                  decimals=2),
        ParamSpec("保持色平衡", "check", default=True),
    ]

    description = ("（暂不可用）多尺度梯度校正 —— "
                   "需要先确定所用的第三方实现与调用方式")

    placeholder = True

    def to_siril_command(self, ctx):
        """占位节点不生成命令（理由见文件头）。"""
        return []

    def validate(self):
        return "该节点为占位实现：MGC 的第三方实现与调用方式尚未确定"
