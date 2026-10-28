# -*- coding: utf-8 -*-
"""画布模块 · 控件层。

本包内的文件职责边界：

    param_widgets.py    参数控件工厂：ParamSpec 声明 → 能点的控件 + 读值
    image_preview.py    缩略图显示：自动拉伸 + 等比缩放 + 角标
    histogram_widget.py 直方图（阶段七）
    curve_editor.py     曲线编辑器（v0.9.38）
    template_dialog.py  流程模板的四个小弹框：起名 / 重命名 / 删除确认 / 同名覆盖询问（v0.9.39、v0.9.45）

约定
----
1. 本层只做「显示 + 收集用户输入」，不生成图、不缓存、不执行处理；
2. 所有控件是**原生 QWidget**，样式靠 `#objectName` 选择器，
   绝不 `setStyleSheet` 到 qfluentwidgets 的控件上（AGENTS.md 铁律）；
3. 控件由 `graphics/node_item.py` 在节点**展开时创建、折叠时销毁**，
   因此构造函数要轻（不要在这里做 IO / 解码）。
"""

from .image_preview import ImagePreview, stretch_to_8bit
from .param_widgets import ParamPanel, ParamSpec

__all__ = ["ParamPanel", "ParamSpec", "ImagePreview", "stretch_to_8bit"]
