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

⚠️ **本文件刻意不做任何 import**（v0.9.38）
-------------------------------------
原来这里有 `from .canvas_scene import CanvasScene` 等四行 re-export，
现已全部删除。原因是一条**循环导入链**：

    widgets（param_widgets / curve_editor）
      → `from ..ui import theme`（配色唯一出口）
        → 本文件开始执行 → toolbox_panel
          → `from ..nodes import node_registry`
            → nodes/io/load_fits
              → `from ...widgets.param_widgets import ParamSpec`
                → 而 param_widgets 还停在导入中途 → ImportError

只要**第一个**被 import 的是 `canvas_module.widgets`（而不是 ui / nodes），
这条链就会断 —— `python -c "from canvas_module.widgets import ParamPanel"`
直接崩。而那四行 re-export 全项目零处使用（调用方一律走
`canvas_module.ui.canvas_view` 这种完整模块路径），删掉不损失任何功能，
却让"先从哪个包 import"都能正常加载。

要拿里面的类，请 import 具体模块，例如：

    from canvas_module.ui.canvas_view import CanvasView
    from canvas_module.ui.theme import apply_dark_palette
"""

