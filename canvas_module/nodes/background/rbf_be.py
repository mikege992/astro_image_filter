# -*- coding: utf-8 -*-
"""RBF 背景提取（径向基函数拟合） —— **占位节点，不可拖入画布**。

为什么做成占位
--------------
任务包原文给的语法是：

    subsky -rbf -smooth=...

但**在 siril-cli 1.4.4 上实测不成立**：
    subsky -rbf 1        → `Unknown parameter 1`
    subsky 1 -rbf        → `Unknown parameter -rbf`

也就是说本机这个版本里 `subsky` **不接受 `-rbf` 参数**（RBF 是 siril 的
GUI 里 "Background extraction → RBF" 的选项，命令行版本没暴露出来）。

这种情况下有三种做法：

    A. 生成 `subsky -rbf` —— 必然报错，用户点了运行只会看到一堆红字；
    B. 偷偷降级成 `subsky 阶数` —— 用户以为自己用的是 RBF，结果是多项式，
       结果不一样却没有任何提示，这比报错更糟（**骗人**）；
    C. 标成占位、不可拖 —— 用户点不动，就不会白跑一趟。

本项目选 **C**（用户确认的口径）。等将来 siril 命令行支持 RBF，
或者接上 SetiAstro 的脚本时，把 `placeholder` 改回 False 并补上
`to_siril_command()` 即可，其它代码一行不用动。

仍然保留成"一个真正的节点类"而不是从注册表里删掉，是为了：
1. 用户能看到这个功能在规划中，而不是以为项目漏了它；
2. 分类树的外形与 README 的目录结构一致；
3. 补实现时只是填方法，不用重新建文件。
"""

from ...graphics.port_item import COLOR_FITS, GENERIC, MONO_FITS
from ...widgets.param_widgets import ParamSpec
from ..base import BaseNode
from ..base_node import CAT_BG


class RbfBENode(BaseNode):

    node_type = "background/rbf_be"
    title = "RBF 背景提取"
    category = CAT_BG

    inputs = [
        ("图像", GENERIC, False, True),
    ]
    outputs = [
        ("图像", GENERIC),
    ]

    params = [
        ParamSpec("平滑度", "slider", default=0.5, minimum=0.0, maximum=1.0,
                  decimals=2),
        ParamSpec("采样点数", "int", default=64, minimum=8, maximum=1024),
    ]

    description = ("（暂不可用）径向基函数背景提取 —— "
                   "当前 siril 命令行版本不支持 RBF 参数")

    # 关键：标成占位 → 工具箱标灰、拖不动
    placeholder = True
    needs_siril = True

    def to_siril_command(self, ctx):
        """占位节点不生成任何命令。

        故意返回空列表并**不抛异常**：万一有旧工作流里存了这个节点，
        运行时它会走本地分支、原样把图传下去，而不是让整条流程炸掉。
        """
        return []

    def validate(self):
        return "当前 siril 命令行版本不支持 RBF 背景提取，该节点暂不可用"
