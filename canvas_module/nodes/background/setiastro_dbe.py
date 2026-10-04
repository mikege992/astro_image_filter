# -*- coding: utf-8 -*-
"""SetiAstro 自动 DBE —— **占位节点，不可拖入画布**。

任务包原文
----------
    pyscript SetiAstro_DBE.py

`pyscript` 命令本身在 1.4.4 上是**可用**的（实测：文件不存在时报
`file not found`，说明命令被正确识别、只是找不到脚本）。但要做成真节点，
还差三件这个阶段给不出的东西：

1. **脚本文件**：`SetiAstro_DBE.py` 不在 siril 自带目录里，得随本项目
   分发或者让用户自己指定路径 —— 属于"资源与配置"范畴，不是"节点逻辑"；
2. **参数怎么传**：siril 的 `pyscript` 只接受脚本路径，参数要通过
   `arg1=` / `arg2=` 这种形式传（不同脚本的参数名各不相同，取决于脚本作者）；
   没有看到脚本源码之前，参数名只能猜——**猜错了用户会得到一条看不出原因的报错**；
3. **耗时与许可**：SetiAstro 的脚本有自己的许可条款，随本项目打包需要单独确认。

所以按用户确认的口径：**标成占位、不可拖**。等把脚本文件与参数约定定下来
（例如"脚本放 `canvas_module/scripts/` 下，参数名从脚本的 argparse 里读"），
再改成真节点即可。

`placeholder = True` 的效果：工具箱里标灰、鼠标拖不动、工具提示写明原因。
"""

from ...graphics.port_item import COLOR_FITS, GENERIC, MONO_FITS
from ...widgets.param_widgets import ParamSpec
from ..base import BaseNode
from ..base_node import CAT_BG


class SetiAstroDBENode(BaseNode):

    node_type = "background/setiastro_dbe"
    title = "SetiAstro 自动 DBE"
    category = CAT_BG

    inputs = [
        ("图像", GENERIC, False, True),
    ]
    outputs = [
        ("图像", GENERIC),
    ]

    params = [
        ParamSpec("脚本路径", "text", default=""),
        ParamSpec("采样点数", "int", default=32, minimum=4, maximum=512),
        ParamSpec("平滑", "slider", default=0.5, minimum=0.0, maximum=1.0,
                  decimals=2),
    ]

    description = ("（暂不可用）调用 SetiAstro_DBE.py 做自动动态背景提取 —— "
                   "需要先确定脚本文件的获取与参数约定")

    placeholder = True

    def to_siril_command(self, ctx):
        """占位节点不生成命令（理由见 rbf_be.py 的说明）。

        这里特意**不**写"如果填了脚本路径就生成 pyscript"的分支：
        半成品比没有更容易误导——用户填了路径、命令也生成了，但参数名
        是猜的，跑起来报一个看不懂的错。宁可整条路都不通。
        """
        return []

    def validate(self):
        return "该节点为占位实现：SetiAstro 脚本的分发与参数约定尚未确定"
