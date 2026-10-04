# -*- coding: utf-8 -*-
"""画布模块 · UI 层。

本包内的文件职责边界（后续阶段继续扩充）：

    canvas_scene.py    场景：画什么（网格 / 坐标轴 / 生成节点），不知道鼠标
    canvas_view.py     视口：怎么操作（缩放 / 平移 / 快捷键 / 接住拖放）
    toolbox_panel.py   工具箱：分类树 + 搜索 + 把节点"拖出去"
    run_bar.py         执行控制条：运行 / 停止 / 进度 / 日志（阶段七）
    main_window.py     独立运行时的窗口外壳（仅开发调试用）

约定：本层只做"画面与交互"，不写任何业务逻辑（节点清单在 `nodes/`，
执行在 `engine/`，文件读写在 `data/`，都不在这）。
"""

from .canvas_scene import CanvasScene
from .canvas_view import CanvasView
from .run_bar import RunBar
from .toolbox_panel import ToolboxPanel

__all__ = ["CanvasScene", "CanvasView", "ToolboxPanel", "RunBar"]

