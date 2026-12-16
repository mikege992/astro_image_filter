# -*- coding: utf-8 -*-
"""AstroImageFilter · Qt 控件构造辅助（兼容 qfluentwidgets 构造签名）

qfluentwidgets 的 PushButton / LineEdit / 各类 Label 构造函数只接受 parent，
文本与图标必须在构造完成后设置。这里提供统一的小工厂，避免界面代码里出现
"构造即传文本"的写法，也便于后续统一维护。

- PBtn   : 普通按钮 / 主按钮（可带 FluentIcon）
- TTBtn  : 透明工具按钮（可带 FluentIcon；外框统一 28×28）
- Edit   : 单行输入框（可带初值 / 占位符）
- Lbl    : 各类标签（Strong/Body/Caption/Subtitle...）统一构造
- HSlider: 横向滑块
- accent_text_color      : 强调文字色（浅色 / 暗色各一套）
- make_scroll_theme_aware: 让 ScrollArea 底色随主题（修暗色白底残留）
- apply_splitter_style   : 分栏手柄配色随主题
- make_scroll_area       : 滚动框唯一入口（Fluent ScrollArea）
- install_fluent_scrollbars: 视图滚动条唯一入口（给原生 QListWidget / QTreeWidget
                          等自带滚动条的视图换 Fluent 细条，**横竖都换**）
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
  v3.0.67 新增 make_scroll_area()：全项目**唯一**的滚动框创建入口（Fluent
          ScrollArea，自带主题适配与 WinUI 细滚动条）。此前项目详情页用的是
          原生 QScrollArea，滚动条样式与筛选页/堆栈页不一致——根因就是「同一个
          东西有两个做法」。以后一律走这个入口，由 _selftest_3067_consistency
          静态把关（禁止再直接 new 原生 QScrollArea / QMessageBox 等）。
  v3.0.68 新增 install_fluent_scrollbars()：**视图滚动条**的唯一入口。上一版只
          统一了「滚动框」，漏了 QListWidget / QTreeWidget 这类自带滚动条的视图
          （用户实测报「平铺视图右侧滚动条还是系统粗条」）。做法 = 把原生竖直条
          策略改 AlwaysOff，再浮一根 Fluent SmoothScrollBar 同步 range/value。
          护栏脚本相应扩 L 组。
  v3.1.56 横向条也一起换（用户：「横向滑动条样式和竖向滑动条不统一，改成竖向那种」
          —— 截图里帧组表底部还是带两端箭头的系统粗条）。原注释担心的「横向条
          被藏掉」不成立：Fluent 的 ScrollBar 与竖直条同一套实现，照样按 range
          自动显隐、拖动/点轨道/滚轮全通，只是把原生条改 AlwaysOff 后浮一根细条；
          不设横向也不需要横向的视图（如平铺）它自己就不显示。日志框是 NoWrap，
          长行本来就要横向滚 —— 一起换掉反而更对。
  v3.0.73 TTBtn() 统一设外框尺寸 M.ICON_BTN（28×28）。此前不设 → 走
          qfluentwidgets 默认 36×30，于是「谁忘了设谁就大一圈」（进度卡片的
          收起/隐藏、排队行的取消、项目页返回箭头都比项目页那批宽 8px）。
          这是「尺寸标准表里压根没有这一项」的后果，补上令牌后由本入口兜底。
"""

from i18n import t  # i18n
import ui_metrics as M   # v3.0.73：图标按钮边长令牌（尺寸的唯一出处）

from PySide6.QtCore import Qt, QEvent
from PySide6.QtWidgets import (QWidget, QFrame, QAbstractSlider,
                               QAbstractSpinBox, QComboBox, QLineEdit,
                               QPlainTextEdit, QTextEdit, QScrollArea)
from qfluentwidgets import (PushButton, PrimaryPushButton,
                            TransparentToolButton, LineEdit as FLineEdit, Slider,
                            ScrollArea, SmoothScrollBar, MessageBox, isDarkTheme)


def PBtn(text="", icon=None, primary=False, parent=None):
    """按钮：primary=True 用强调色主按钮。"""
    btn = PrimaryPushButton(parent) if primary else PushButton(parent)
    if icon is not None:
        btn.setIcon(icon)
    if text:
        btn.setText(text)
    return btn


def TTBtn(icon=None, parent=None):
    """透明工具按钮（无文字，仅图标）。

    尺寸统一为 `M.ICON_BTN`（28×28，与控件同高）——v3.0.73。
    此前这里不设尺寸，于是走 qfluentwidgets 默认的 36×30：凡是忘了显式设尺寸
    的图标按钮都比项目页那批（28×28）宽 8px、高 2px（用户实测报「收起 / 隐藏
    按钮好像有点大」）。收在本入口之后，新加的图标按钮不必再自己记得设。
    刻意在 setIcon 之后再 setFixedSize：qfluentwidgets 的 ToolButton 会在设图标
    时按 iconSize 调尺寸，顺序反了会被它盖掉。
    """
    btn = TransparentToolButton(parent)
    if icon is not None:
        btn.setIcon(icon)
    btn.setFixedSize(M.ICON_BTN, M.ICON_BTN)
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


def fmt_param_text(value, kind="float"):
    """参数值的显示文本（识别页与三档设置页**共用**，两处显示必须一模一样）。

    整数项不带小数点；小数项保留有效位、至少一位 —— 6.0 要显示成 "6.0" 而不是
    "6"，否则浮点项看起来像被程序悄悄改成了整数。value 为 None（留空＝不判）
    或无法转换时返回空串。
    """
    if value is None:
        return ""
    if kind == "int":
        try:
            return str(int(float(value)))
        except (TypeError, ValueError):
            return str(value)
    try:
        s = ("%.6f" % float(value)).rstrip("0").rstrip(".")
    except (TypeError, ValueError):
        return str(value)
    return s if "." in s else s + ".0"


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
# 滚动框（v3.0.67：全项目唯一入口）
#
# 为什么要有这个函数：全项目「滚动区」此前有两套做法——筛选页 / 堆栈页用 Fluent
# 的 ScrollArea（细滚动条、悬停才显形、自带主题适配），项目详情页却用 Qt 原生的
# QScrollArea（系统粗条 + 上下箭头按钮）。用户实测「项目页滚动条样式和另外两页不
# 一样」，根因就是同一个东西有两个做法。
#
# 约定：**任何需要滚动区的地方，一律调 make_scroll_area()**，不要直接
# QScrollArea() / ScrollArea()。由 _selftest_3067_consistency.py 静态把关。
# ---------------------------------------------------------------------- #
def make_scroll_area(parent=None, widget=None, h_off=True):
    """全项目统一的滚动框（Fluent ScrollArea）。

    - 自带主题适配（暗色不残留白底，无需再调 make_scroll_theme_aware）；
    - 滚动条为 WinUI 细条，与筛选页 / 堆栈页一致；
    - h_off=True 时关掉横向滚动条（参数区宽度由布局保证，不该出现横向条）。

    传 widget 时直接 setWidget；否则调用方拿到后自行 setWidget（须 setWidgetResizable）。
    """
    sc = ScrollArea(parent)
    sc.setWidgetResizable(True)
    sc.setFrameShape(QFrame.NoFrame)
    if h_off:
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    if widget is not None:
        sc.setWidget(widget)
    return sc


# ---------------------------------------------------------------------- #
# 视图滚动条（v3.0.68）：给「自带滚动条的原生视图」换 Fluent 滚动条
#
# 为什么还要有这个：make_scroll_area() 只管「滚动框」——那种「把一个 widget 塞
# 进去、由外部套一层」的场景。但 QListWidget / QTreeWidget / QTableWidget 这类
# **视图控件自己就带滚动条**，不归滚动框管。用户实测「项目库平铺视图的滚动条
# 样式还是系统粗条」，根因就是它。与滚动框是同一类问题（同一个东西两种做法），
# 所以同样收成一个入口。
#
# 做法：Fluent 的 ScrollBar 构造时会把宿主的原生滚动条策略改成 AlwaysOff，然后
# 自己在上面浮一根 WinUI 细条，并与原生条的 range/value 双向同步。竖直、横向各
# 一根 —— **两根都要换**（v3.1.56）：只换竖直的话，帧组表底部会留一根带两端箭头
# 的系统粗条，和右边那根细条摆在一起明显不是一套。
#
# 约定：**凡是用 QListWidget / QTreeWidget / QTableWidget（原生）的地方，建完
# 立刻调 install_fluent_scrollbars()**。Fluent 自带的 TableWidget 已经内置好，
# 无需调用。由 _selftest_3067_consistency.py 静态把关。
# ---------------------------------------------------------------------- #
def install_fluent_scrollbars(view, horizontal=True):
    """把原生视图（QListWidget / QTreeWidget / QPlainTextEdit / …）的滚动条换成 Fluent 细条。

    Args:
        view: 任何带滚动条的原生视图（QAbstractScrollArea / QAbstractItemView）。
        horizontal: 横向条要不要一起换（默认换；本版没有任何一处的横向条
            需要保留系统样式 —— 真要单独保留时才传 False）。

    Returns:
        list: 装上的 Fluent 滚动条（持有引用，防止被回收；失败返回 []）。
    """
    bars = []
    for orient in ([Qt.Vertical, Qt.Horizontal] if horizontal else [Qt.Vertical]):
        try:
            bars.append(SmoothScrollBar(orient, view))
        except Exception:
            pass
    return bars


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
    box.yesButton.setText(t("确定"))
    box.cancelButton.setText(t("取消"))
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


def make_message_box(title, text, parent=None, yes=None, cancel=None,
                     hide_cancel=False):
    """构造一个**尚未弹出**的 MessageBox（v3.0.67：唯一弹窗构造入口）。

    给需要自定义按钮文案 / 自定义第三按钮 / 需要介入按钮点击的场景用——
    这类场景无法用 ask/warn/err 一步封装，但仍必须走这里构造，避免各处
    再写裸 MessageBox（由 _selftest_3067_consistency 静态把关）。

    - yes / cancel：按钮文案，传 None 用 Fluent 默认（"确定" / "取消"）；
    - hide_cancel=True：隐藏取消按钮（单按钮提示框）。
    返回 box，调用方自行 `if box.exec(): ...` / 取按钮做进一步接线。
    """
    box = MessageBox(title, text, parent)
    if yes is not None:
        box.yesButton.setText(yes)
    if cancel is not None:
        box.cancelButton.setText(cancel)
    if hide_cancel:
        box.hideCancelButton()
    return box

