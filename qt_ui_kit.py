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
- WheelRelay / install_wheel_relay : 滚轮转发（鼠标在输入框/滑块上也能滚参数区）
- ask / warn / err / info: 消息弹窗（统一深色样式与按钮文案）

修订记录：
  v3.0.0  首次加入，配合 Qt/Fluent 版 GUI 重置
  v3.0.1  加入主题自适应工具：accent_text_color / make_scroll_theme_aware /
          apply_splitter_style（修暗色模式下参数列白底残留）
  v3.0.66 结构整理：把原先在 astro_filter_gui_qt.py 与 stack_page_qt.py 各写了
          一份的 WheelRelay / install_wheel_relay 合并到这里（两份实现只差滚动
          步长，取「取较大者」）；新增 ask/warn/err/info 弹窗封装，取代两个页面
          各自维护的 _ask/_warn/_err/_info。
"""

from PySide6.QtCore import Qt, QEvent
from PySide6.QtWidgets import (QWidget, QFrame, QAbstractSlider,
                               QAbstractSpinBox, QComboBox, QLineEdit,
                               QPlainTextEdit, QTextEdit, QScrollArea)
from qfluentwidgets import (PushButton, PrimaryPushButton,
                            TransparentToolButton, LineEdit as FLineEdit, Slider,
                            MessageBox, isDarkTheme)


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
    ed = FLineEdit(parent)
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


# ---------------------------------------------------------------------- #
# 滚轮转发（v3.0.66：合并自 astro_filter_gui_qt.py 与 stack_page_qt.py 的两份实现）
#
# 背景：Qt 里未被消费的滚轮事件会向父级传播，但下拉框 / 滑块 / 输入框会自行
# 消费滚轮，导致鼠标停在这些控件上时左栏滚不动。这里显式过滤：除「输入类 /
# 滑块类」控件外，其余子控件的滚轮一律转给参数区滚动条。
#
# 原来两份实现只差滚动步长（gui 版「视口高/6、至少 30」，stack 版「单步×8、
# 至少 24」），这里取「取较大者」——步长只影响「滚一格跳多远」，取大者手感与
# 两份原实现都接近，不会让哪一页变得难滚。
# ---------------------------------------------------------------------- #
class WheelRelay(QFrame):
    """滚轮转发过滤器：除输入类 / 滑块类控件外，其余子控件的滚轮转给滚动条。"""

    _CONSUME = (QAbstractSlider, QAbstractSpinBox, QComboBox, QLineEdit,
                QPlainTextEdit, QTextEdit, QScrollArea)

    def __init__(self, scroll_area, parent=None):
        super().__init__(parent)
        self.sa = scroll_area

    def eventFilter(self, obj, ev):
        try:
            if ev.type() == QEvent.Wheel:
                if isinstance(obj, self._CONSUME):
                    return False           # 输入/滑块类自己处理（有焦点时才有意义）
                sb = self.sa.verticalScrollBar()
                dy = ev.angleDelta().y()
                if dy == 0:
                    return False
                steps = int(dy / 120) or (1 if dy > 0 else -1)
                # 前者 = 「滚一格约跳视口的 1/6」；后者 = 「滚一格约跳 8 个行高」。
                span = max(max(30, sb.pageStep() // 6),
                           int(sb.singleStep() * 8), 24)
                sb.setValue(sb.value() - steps * span)
                return True
        except Exception:
            pass
        return False


def install_wheel_relay(scroll_area):
    """把滚轮转发过滤器装到滚动区全部后代控件上。"""
    relay = WheelRelay(scroll_area)
    targets = [scroll_area.viewport(), scroll_area]
    inner = scroll_area.widget()
    if inner is not None:
        targets.append(inner)
        targets.extend(inner.findChildren(QWidget))
    for w in targets:
        try:
            w.installEventFilter(relay)
        except Exception:
            pass
    return relay


# ---------------------------------------------------------------------- #
# 消息弹窗（v3.0.66：取代两个页面各自维护的 _ask / _warn / _err / _info）
#
# 两个页面原来的实现逐字相同，只是取父窗口的方法叫法不同（gui 版 _win、
# stack 版 _parent_window）——这里统一收 parent 参数，由调用方决定传谁。
# 文案固定：ask = 确定/取消 两个按钮；warn/err/info = 单按钮。
# ---------------------------------------------------------------------- #
def ask(title, text, parent=None):
    """确认框：返回 True/False（点「确定」为 True）。"""
    box = MessageBox(title, text, parent)
    box.yesButton.setText("确定")
    box.cancelButton.setText("取消")
    return bool(box.exec())


def warn(title, text, parent=None):
    """提示框：只有一个按钮。"""
    box = MessageBox(title, text, parent)
    box.hideCancelButton()
    box.exec()


def err(title, text, parent=None):
    """错误框：只有一个按钮（与 warn 外观一致，语义区分开便于日后改样式）。"""
    box = MessageBox(title, text, parent)
    box.hideCancelButton()
    box.exec()


def info(title, text, parent=None):
    """信息框：与 warn 同一实现，保留独立入口。"""
    warn(title, text, parent)
