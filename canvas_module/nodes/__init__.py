# -*- coding: utf-8 -*-
"""画布模块 · 节点层。

本包内的文件职责边界：

    base_node.py        NodeSpec —— 一个节点"长什么样"的纯数据说明书
    node_registry.py    全局账本 —— 有哪些节点 / 按分类取 / 按名字搜
    specs_io.py         文件输入输出分类的规格（阶段三：2 个真节点）
    io/                 文件输入输出节点（阶段五起，每个节点一个文件）
    crop/ background/ calibration/ channel/ stretch/ star/ enhancement/
    graxpert/           同上，按 README 目录结构预留

约定
----
1. 本层是**数据层**，零 Qt 依赖，可脱离 QApplication 导入；
2. 加节点 = 往 `node_registry` 里加规格，界面代码一行不改；
3. `node_type` 是存盘与执行链的唯一键，只增不改。
"""

from .base_node import CATEGORIES, NodeSpec
from .node_registry import (all_specs, categories, count, real_specs, search,
                            spec_for)

__all__ = [
    "NodeSpec",
    "CATEGORIES",
    "all_specs",
    "real_specs",
    "spec_for",
    "categories",
    "search",
    "count",
]
