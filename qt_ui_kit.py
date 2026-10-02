# -*- coding: utf-8 -*-
"""AstroImageFilter · Qt 控件构造辅助（兼容 qfluentwidgets 构造签名）

qfluentwidgets 的 PushButton / LineEdit / 各类 Label 构造函数只接受 parent，
文本与图标必须在构造完成后设置。这里提供统一的小工厂，避免界面代码里出现
"构造即传文本"的写法，也便于后续统一维护。

- PBtn   : 普通按钮 / 主按钮（可带 FluentIcon）
- TTBtn  : 透明工具按钮（可带 FluentIcon）
- Edit   : 单行输入框（可带初值 / 占位符）
- Lbl    : 各类标签（Strong/Body/Caption/Subtitle...）统一构造
- HSlider: 横向滑块
- accent_text_color      : 强调文字色（浅色 / 暗色各一套）
- make_scroll_theme_aware: 让 ScrollArea 底色随主题（修暗色白底残留）
- apply_splitter_style   : 分栏手柄配色随主题

修订记录：
  v3.0.0  首次加入，配合 Qt/Fluent 版 GUI 重置
  v3.0.1  加入主题自适应工具：accent_text_color / make_scroll_theme_aware /
          apply_splitter_style（修暗色模式下参数列白底残留）
"""

from PySide6.QtCore import Qt
from qfluentwidgets import (PushButton, PrimaryPushButton,
                            TransparentToolButton, LineEdit, Slider,
                            isDarkTheme)


def PBtn(text="", icon=None, primary=False, parent=None):
    """按钮：primary=True 用强调色主按钮。"""
    btn = PrimaryPushButton(parent) if primary else PushButton(parent)
    if icon is not None:
        btn.setIcon(icon)
    if text:
        btn.setText(text)
    return btn


def TTBtn(icon=None, parent=None):
    """透明工具按钮（无文字，仅图标）。"""
    btn = TransparentToolButton(parent)
    if icon is not None:
        btn.setIcon(icon)
    return btn


def Edit(text="", parent=None, placeholder=None):
    """单行输入框。"""
    ed = LineEdit(parent)
    if text != "" and text is not None:
        ed.setText(str(text))
    if placeholder:
        ed.setPlaceholderText(str(placeholder))
    return ed


def Lbl(cls, text="", parent=None):
    """标签：cls 传 qfluentwidgets 的标签类（StrongBodyLabel 等）。"""
    lb = cls(parent)
    if text != "" and text is not None:
        lb.setText(str(text))
    return lb


def HSlider(parent=None, minimum=0, maximum=100, value=0):
    """横向滑块。"""
    s = Slider(parent)
    s.setOrientation(Qt.Horizontal)
    s.setRange(int(minimum), int(maximum))
    s.setValue(int(value))
    return s


# ---------------------------------------------------------------------- #
# 主题自适应工具（v3.0.1：修暗色模式下「参数列白底残留」）
# ---------------------------------------------------------------------- #
def accent_text_color():
    """强调文字色：浅色 / 暗色各一套（页面内标题、预览提示等随主题取色）。"""
    return "#60cdff" if isDarkTheme() else "#005fb8"


def make_scroll_theme_aware(scroll):
    """让 ScrollArea 的底色随主题自适应（必须在 setWidget() 之后调用）。

    背景：ScrollArea 的视口与内容承载件是按 QPalette 取色的——只调
    qfluentwidgets 的 setTheme() 不会改 Qt 调色板，于是暗色下这两个部件
    仍是浅色（#f0f0f0 / #ffffff），表现为「参数列白底残留」。这里去掉滚动框
    边框，并把视口与承载件设为透明，让页面自身底色透上来。
    只影响滚动容器本身：卡片、输入框等自带主题样式表的子控件不受影响。
    """
    try:
        scroll.setStyleSheet(
            "QScrollArea{border:none;background:transparent;}"
            "QScrollArea > QWidget > QWidget{background:transparent;}")
        scroll.viewport().setAutoFillBackground(False)
        w = scroll.widget()
        if w is not None:
            w.setAutoFillBackground(False)
    except Exception:
        pass


def apply_splitter_style(splitter):
    """分栏手柄配色随主题（默认手柄按调色板画浅色线，暗色下会露出浅色分隔线）。"""
    if splitter is None:
        return
    try:
        color = "#3a3a3a" if isDarkTheme() else "#e3e6ea"
        splitter.setStyleSheet("QSplitter::handle{background:%s;}" % color)
    except Exception:
        pass
