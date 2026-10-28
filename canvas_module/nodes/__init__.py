# -*- coding: utf-8 -*-
"""画布模块 · 节点层。

本包内的文件职责边界：

    base_node.py        NodeSpec —— 一个节点"长什么样"的纯数据说明书
    base.py             BaseNode —— 一个节点"是谁 + 怎么执行"的父类
    node_registry.py    全局账本 —— 有哪些节点 / 按分类取 / 按名字搜
    specs_io.py         兼容层（旧导入路径转发，新代码别用）
    fits_util.py        FITS 公共小工具：解算过没 / save 写到哪个文件（两节点共用）
    io/                 文件输入输出节点（每个节点一个文件）
    crop/               裁剪与尺寸调整节点
    background/         背景与校准节点
    color/              色彩校准节点（v0.9.43 起：测光法色彩校准）
    channel/ stretch/ star/ enhancement/ graxpert/
                        同上，按 README 目录结构预留

两层写法（阶段八起）
--------------------
    NodeSpec  说明书：名字、端口、参数列表（纯数据，工具箱读它）
    BaseNode  会干活的类：说明书 + `to_siril_command(ctx)`（引擎读它）

工具箱只读说明书 → 不需要实例化任何节点就能把分类树列出来；
引擎只调 `to_siril_command()` → 加第 14 个节点不必改 `engine/` 一行。

约定
----
1. 本层是**数据层**，零 Qt 依赖，可脱离 QApplication 导入；
2. 加节点 = 在 `nodes/<分类>/` 下新建一个文件、写一个 `BaseNode` 子类、
   加进 `node_registry.NODE_CLASSES`；界面代码一行不改；
3. `node_type` 是存盘与执行链的唯一键，只增不改。
"""

from .base import BaseNode
from .base_node import CATEGORIES, NodeSpec
from .node_registry import (all_specs, categories, class_for, count,
                            instantiate, node_classes, real_specs, search,
                            spec_for)

__all__ = [
    "NodeSpec",
    "BaseNode",
    "CATEGORIES",
    "all_specs",
    "real_specs",
    "spec_for",
    "class_for",
    "node_classes",
    "instantiate",
    "categories",
    "search",
    "count",
]
