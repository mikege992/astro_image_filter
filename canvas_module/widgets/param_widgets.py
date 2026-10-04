# -*- coding: utf-8 -*-
"""参数控件工厂 —— 把「参数定义」变成「能点的控件」。

职责（只做一件事）
------------------
提供 `ParamSpec`（一个参数的声明）和 `build_widget()`（按声明造控件）、
`ParamPanel`（一组参数的容器，负责排布与取值）。
**它不知道节点是什么、也不执行任何处理**——只管"让用户改得动、读得出"。

为什么用真 QWidget 而不是全部自绘
---------------------------------
滑块拖动、下拉展开、文本框输入（含中文输入法候选窗）这些交互，Qt 原生控件
已经做得很好；全部自绘意味着要重新实现 IME、焦点链、键盘导航、无障碍，
成本远大于收益。唯一代价是节点多时略有开销，用**折叠时销毁、展开时才创建**
（见 `graphics/node_item.py` 的挂载逻辑）就能把常态成本压到接近零。
风格统一的问题用统一的 QSS 解决（本文件底部 `PARAM_QSS`），不靠自绘。

为什么参数要声明式（`ParamSpec`）而不是直接写控件代码
------------------------------------------------------
1. 节点规格（`nodes/base_node.py`）里只写"我要一个叫 XX 的滑块，0~1，默认 5"，
   界面层统一翻译——加参数不用碰任何界面代码；
2. 存盘（`data/workflow_serializer.py`）只需要「参数名 → 值」的字典，
   声明式天然就是这个形状；
3. 校验规则（范围、类型）集中在一处，不会每个节点各写一遍。

参数类型
--------
    "slider"  滑块 + 数值显示（最常用；值存 float）
    "int"     整数输入框（步进，值存 int）
    "float"   小数输入框（值存 float）
    "combo"   下拉选择（值存字符串）
    "check"   开关（值存 bool）
    "text"    单行文本（值存字符串）

与其它文件的关系
----------------
- 由 `graphics/node_item.py` 在展开时调用（`build_panel()`）；
- 节点规格在 `nodes/base_node.py` 里用 `ParamSpec` 描述参数；
- 将来 `engine/workflow_engine.py` 通过 `ParamPanel.values()` 读参数去执行。
"""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QHBoxLayout,
                               QLabel, QLineEdit, QSlider, QSpinBox, QWidget)

# --------------------------------------------------------------------------- #
# 尺寸（8pt 栅格：行高 24、控件高 24、行距 6、标签宽 76）
# --------------------------------------------------------------------------- #
ROW_H = 24
LABEL_W = 76
ROW_GAP = 6

# 滑块内部用整数刻度换浮点值：Qt 的 QSlider 只有整数，浮点靠换算
SLIDER_TICKS = 1000

TEXT_COLOR = "#e6e6e6"
DIM_COLOR = "#9a9a9a"
EDIT_BG = "#2f2f2f"
EDIT_BORDER = "#3f3f3f"
ACCENT = "#4a9eff"

# 统一 QSS：**只作用于本文件造出来的原生控件**（挂在自己的 objectName 上），
# 绝不 setStyleSheet 到 qfluentwidgets 的控件上（AGENTS.md 铁律）。
PARAM_QSS = """
QWidget#paramPanel { background: transparent; }
QLabel#paramLabel { color: %(dim)s; }
QLabel#paramValue { color: %(text)s; }
QLineEdit#paramEdit, QSpinBox#paramEdit, QDoubleSpinBox#paramEdit {
    background: %(bg)s; color: %(text)s; border: 1px solid %(bd)s;
    border-radius: 4px; padding: 0 6px; min-height: 22px; max-height: 22px;
}
QLineEdit#paramEdit:focus, QSpinBox#paramEdit:focus, QDoubleSpinBox#paramEdit:focus {
    border: 1px solid %(ac)s;
}
QComboBox#paramEdit {
    background: %(bg)s; color: %(text)s; border: 1px solid %(bd)s;
    border-radius: 4px; padding: 0 6px; min-height: 22px; max-height: 22px;
}
QComboBox#paramEdit QAbstractItemView {
    background: %(bg)s; color: %(text)s;
    selection-background-color: rgba(96,205,255,0.22);
}
QComboBox#paramEdit:focus { border: 1px solid %(ac)s; }
QCheckBox#paramEdit { color: %(text)s; }
QSlider#paramSlider::groove:horizontal {
    height: 4px; background: #4a4a4a; border-radius: 2px;
}
QSlider#paramSlider::sub-page:horizontal {
    height: 4px; background: %(ac)s; border-radius: 2px;
}
QSlider#paramSlider::handle:horizontal {
    width: 10px; margin: -5px 0; background: #d0d0d0; border-radius: 3px;
}
QSlider#paramSlider::handle:horizontal:hover { background: #ffffff; }
""" % {"text": TEXT_COLOR, "dim": DIM_COLOR, "bg": EDIT_BG,
       "bd": EDIT_BORDER, "ac": ACCENT}


class ParamSpec(object):
    """一个参数的声明（纯数据）。"""

    __slots__ = ("name", "ptype", "default", "minimum", "maximum", "step",
                 "choices", "decimals", "suffix")

    def __init__(self, name, ptype="slider", default=0.0, minimum=0.0,
                 maximum=1.0, step=1.0, choices=(), decimals=2, suffix=""):
        """
        Args:
            name: 参数名（存盘用的键，也显示在左侧）。
            ptype: 取 slider / int / float / combo / check / text。
            default: 默认值。
            minimum / maximum: 数值型范围。
            step: 步进（int / float 用）。
            choices: combo 的候选项（字符串列表）。
            decimals: float 的小数位。
            suffix: 数值单位后缀（如 " 秒" / " %"）。
        """
        self.name = name
        self.ptype = ptype
        self.default = default
        self.minimum = minimum
        self.maximum = maximum
        self.step = step
        self.choices = tuple(choices)
        self.decimals = int(decimals)
        self.suffix = suffix

    def clamp(self, value):
        """把一个值夹进合法范围并按类型归一（存盘 / 执行前统一走这里）。"""
        try:
            if self.ptype == "check":
                return bool(value)
            if self.ptype == "combo":
                s = str(value)
                if self.choices and s not in self.choices:
                    return str(self.default)
                return s
            if self.ptype == "text":
                return str(value)
            if self.ptype == "int":
                return int(max(self.minimum, min(self.maximum, int(round(float(value))))))
            # slider / float
            v = float(value)
            return float(max(self.minimum, min(self.maximum, v)))
        except (TypeError, ValueError):
            return self.default


# --------------------------------------------------------------------------- #
# 控件工厂
# --------------------------------------------------------------------------- #
def _make_slider(spec, on_change):
    w = QWidget()
    lay = QHBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(6)

    s = QSlider(Qt.Horizontal)
    s.setObjectName("paramSlider")
    s.setRange(0, SLIDER_TICKS)
    s.setFixedHeight(ROW_H)

    val = QLabel()
    val.setObjectName("paramValue")
    val.setFixedWidth(46)
    val.setAlignment(Qt.AlignRight | Qt.AlignVCenter)

    span = float(spec.maximum) - float(spec.minimum)

    def to_tick(v):
        if span <= 0:
            return 0
        return int(round((float(v) - spec.minimum) / span * SLIDER_TICKS))

    def from_tick(t):
        return spec.minimum + (float(t) / SLIDER_TICKS) * span

    def fmt(v):
        return "%.*f%s" % (spec.decimals, v, spec.suffix)

    s.setValue(to_tick(spec.default))
    val.setText(fmt(spec.default))

    def _on_slide(t):
        v = from_tick(t)
        val.setText(fmt(v))
        on_change(spec.name, v)

    s.valueChanged.connect(_on_slide)

    lay.addWidget(s, 1)
    lay.addWidget(val, 0)
    return w, {"get": lambda: from_tick(s.value()),
               "set": lambda v: s.setValue(to_tick(spec.clamp(v))),
               "widget": s}


def _make_spin(spec, on_change, is_float):
    box = QDoubleSpinBox() if is_float else QSpinBox()
    box.setObjectName("paramEdit")
    box.setRange(spec.minimum, spec.maximum)
    if is_float:
        box.setDecimals(spec.decimals)
        box.setSingleStep(spec.step)
    else:
        box.setSingleStep(int(spec.step) or 1)
    if spec.suffix:
        box.setSuffix(spec.suffix)
    box.setValue(spec.default)
    box.valueChanged.connect(lambda v: on_change(spec.name, v))
    return box, {"get": lambda: box.value(),
                 "set": lambda v: box.setValue(spec.clamp(v)),
                 "widget": box}


def _make_combo(spec, on_change):
    box = QComboBox()
    box.setObjectName("paramEdit")
    for c in spec.choices:
        box.addItem(str(c))
    if spec.default in spec.choices:
        box.setCurrentText(str(spec.default))
    box.currentTextChanged.connect(lambda t: on_change(spec.name, t))
    return box, {"get": lambda: box.currentText(),
                 "set": lambda v: box.setCurrentText(str(spec.clamp(v))),
                 "widget": box}


def _make_check(spec, on_change):
    box = QCheckBox()
    box.setObjectName("paramEdit")
    box.setChecked(bool(spec.default))
    box.toggled.connect(lambda on: on_change(spec.name, on))
    return box, {"get": lambda: box.isChecked(),
                 "set": lambda v: box.setChecked(bool(spec.clamp(v))),
                 "widget": box}


def _make_text(spec, on_change):
    box = QLineEdit()
    box.setObjectName("paramEdit")
    box.setText(str(spec.default))
    box.textChanged.connect(lambda t: on_change(spec.name, t))
    return box, {"get": lambda: box.text(),
                 "set": lambda v: box.setText(str(spec.clamp(v))),
                 "widget": box}


def build_widget(spec, on_change):
    """按声明造一个控件，返回 (外层容器, 取值/赋值句柄)。

    句柄是个小 dict：`get()` 读当前值、`set(v)` 写值、`widget` 是控件本身。
    这样调用方不必区分类型——`ParamPanel` 就是这么统一处理的。
    """
    if spec.ptype == "slider":
        inner, handle = _make_slider(spec, on_change)
    elif spec.ptype == "int":
        inner, handle = _make_spin(spec, on_change, is_float=False)
    elif spec.ptype == "float":
        inner, handle = _make_spin(spec, on_change, is_float=True)
    elif spec.ptype == "combo":
        inner, handle = _make_combo(spec, on_change)
    elif spec.ptype == "check":
        inner, handle = _make_check(spec, on_change)
    else:
        inner, handle = _make_text(spec, on_change)
    return inner, handle


class ParamPanel(QWidget):
    """一组参数控件的容器（左标签 + 右控件，每行一个参数）。

    对外信号：
        value_changed(str, object) —— 用户改了某个参数（参数名, 新值）
    """

    value_changed = Signal(str, object)

    def __init__(self, specs, values=None, parent=None):
        """
        Args:
            specs: ParamSpec 列表。
            values: 可选的初值字典（参数名 → 值）；缺的用 spec.default。
        """
        super().__init__(parent)
        self.setObjectName("paramPanel")
        self.setStyleSheet(PARAM_QSS)
        self._specs = list(specs)
        self._handles = {}
        # 防止 set_values() 批量回填时把 value_changed 疯发一轮（会污染节点状态）
        self._loading = False

        from PySide6.QtWidgets import QVBoxLayout
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(ROW_GAP)

        for spec in self._specs:
            row = QWidget(self)
            rl = QHBoxLayout(row)
            rl.setContentsMargins(0, 0, 0, 0)
            rl.setSpacing(6)

            lb = QLabel(spec.name, row)
            lb.setObjectName("paramLabel")
            lb.setFixedWidth(LABEL_W)

            inner, handle = build_widget(spec, self._emit_change)
            self._handles[spec.name] = handle

            rl.addWidget(lb, 0)
            rl.addWidget(inner, 1)
            row.setFixedHeight(ROW_H)
            lay.addWidget(row)

        if values:
            self.set_values(values)

    # ---------------- 读数 / 写数 ---------------- #
    def values(self):
        """读全部参数（参数名 → 值）。"""
        return {name: h["get"]() for name, h in self._handles.items()}

    def set_values(self, values):
        """批量回填（不会触发 value_changed）。"""
        self._loading = True
        try:
            for name, h in self._handles.items():
                if name in (values or {}):
                    h["set"](values[name])
        finally:
            self._loading = False

    def set_value(self, name, value):
        """回填单个参数。"""
        h = self._handles.get(name)
        if h is not None:
            self._loading = True
            try:
                h["set"](value)
            finally:
                self._loading = False

    def specs(self):
        return list(self._specs)

    def _emit_change(self, name, value):
        if self._loading:
            return
        self.value_changed.emit(name, value)
