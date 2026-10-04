# -*- coding: utf-8 -*-
"""画布模块 · 图元层。

本包内的文件职责边界：

    port_item.py        端口圆点：数据类型 → 颜色、圆心位置（连线锚点）
    node_item.py        节点框：标题栏 / 端口列 / 参数区 / 缩略图 / 执行按钮
    connection_item.py  连线：贝塞尔曲线、合法性判定、选中高亮
    preview_item.py     独立预览浮窗（阶段五之后，视需要）

约定
----
1. 本层只做「画出来 + 自身交互（拖拽 / 选中 / 折叠）」，不执行任何业务；
2. 端口颜色由数据类型决定、写死，不随主题变化（颜色在画布里是语义）；
3. 需要连线 / 执行时，由上层（`ui/canvas_scene.py`、`engine/`）读取本层对象的
   `output_port()` / `input_port()` / `node_type` / `params()`，本层不反向依赖上层；
4. **鼠标交互（拉线 / 命中 / 删除）统一在 `ui/canvas_view.py`**，
   本层只提供"画什么"和"能不能连"（`connection_item.rule_check`）。
"""

from .connection_item import ConnectionItem, bezier_path, rule_check
from .node_item import NodeItem
from .port_item import (COLOR_FITS, GENERIC, MONO_FITS, STAR_MASK, PortItem,
                        SIDE_INPUT, SIDE_OUTPUT)

__all__ = [
    "NodeItem",
    "PortItem",
    "ConnectionItem",
    "bezier_path",
    "rule_check",
    "COLOR_FITS",
    "MONO_FITS",
    "STAR_MASK",
    "GENERIC",
    "SIDE_INPUT",
    "SIDE_OUTPUT",
]
