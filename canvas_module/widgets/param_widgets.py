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
    "float"   小数输入框（步进，值存 float）
    "combo"   下拉选择（值存字符串）
    "check"   开关（值存 bool）
    "text"    单行文本（值存字符串）
    "file"    「选择文件」按钮 + 选择摘要 + **首帧预览（居中）+ 放大按钮**
              值存**换行分隔的完整路径列表**（单帧就是一行）。
    "curve"   画布内嵌曲线编辑器（R/G/B 三条「输入→输出」曲线，
              左键加锚点 / 拖动 / 右键删）。值存一段 JSON 文本
              `{"R":[[x,y],...],"G":[...],"B":[...]}`（见 `curve_editor.py`）。

`"file"` 为什么值存"换行分隔的路径列表"
----------------------------------------
1. 存盘（`data/workflow_serializer.py`）只认「参数名 → 值」的字典，
   值必须是纯数据。路径列表拍成 `"a.fit\nb.fit"` 天然是字符串，
   不用给存盘层加"列表类型"；
2. 用户能看懂、能手工改、能复制粘贴（跟「手动采样点 DBE」的参数同思路）；
3. 单帧/多帧**共用同一个形状**——单帧就是只有一行的列表，
   消费方（节点实现）只需 `splitlines()` 一次，不必分两种情况。

与其它文件的关系
----------------
- 由 `graphics/node_item.py` 在展开时调用（`build_panel()`）；
- 节点规格在 `nodes/base_node.py` 里用 `ParamSpec` 描述参数；
- 将来 `engine/workflow_engine.py` 通过 `ParamPanel.values()` 读参数去执行。
"""

import os

from PySide6.QtCore import QPointF, QSize, Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog,
                               QHBoxLayout, QLabel, QLineEdit, QPushButton,
                               QSizePolicy, QSlider, QSpinBox, QVBoxLayout,
                               QWidget)

from .curve_editor import CURVE_H, CurveEditor

# --------------------------------------------------------------------------- #
# 尺寸（8pt 栅格：行高 24、控件高 24、行距 6、标签宽 76）
# --------------------------------------------------------------------------- #
ROW_H = 24
LABEL_W = 76
ROW_GAP = 6

# 「两行参数」用的小标签宽与行间距（目前只有 `coord` 用，v0.9.17）。
# 实测：可用内宽 = 196 - 76 - 6 = 114px；「赤经」24px、「赤纬」24px →
# 小标签给 30px、间距 4px，输入框还剩 80px。「20:58:00.00」量出来 65px，
# 够放；再长（如带两位小数的时角）也不会像原来那样把开头裁掉。
COORD_SUB_W = 30
COORD_GAP = 4

# 滑块内部用整数刻度换浮点值：Qt 的 QSlider 只有整数，浮点靠换算
SLIDER_TICKS = 1000

TEXT_COLOR = "#e6e6e6"
DIM_COLOR = "#9a9a9a"
EDIT_BG = "#2f2f2f"
EDIT_BORDER = "#3f3f3f"
ACCENT = "#4a9eff"

# 上面四个色值的**唯一出处**是 `ui/theme.py`（曲线编辑器也要用同一套）。
# 这里保留旧名字做别名，文件内与外部 `param_widgets.TEXT_COLOR` 之类的
# 引用都不用动。
from ..ui import theme as _theme  # noqa: E402

TEXT_COLOR = _theme.PARAM_TEXT
DIM_COLOR = _theme.PARAM_DIM
EDIT_BG = _theme.PARAM_EDIT_BG
EDIT_BORDER = _theme.PARAM_EDIT_BORDER
ACCENT = _theme.ACCENT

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
QPushButton#paramFileBtn {
    background: %(bg)s; color: %(text)s; border: 1px solid %(bd)s;
    border-radius: 4px; padding: 0 10px;
}
QPushButton#paramFileBtn:hover { border: 1px solid %(ac)s; }
QPushButton#paramFileBtn:pressed { background: #262626; }
/* 曲线编辑器的通道按钮（R/G/B/复位）：选中态用强调色描边，不加底色 ——
   底色会把按钮上的文字对比压掉，而这里的"选中"是常驻状态、需要一直可读。 */
QPushButton#paramCurveChan {
    background: %(bg)s; color: %(text)s; border: 1px solid %(bd)s;
    border-radius: 4px; padding: 0;
}
QPushButton#paramCurveChan:hover { border: 1px solid %(ac)s; }
QPushButton#paramCurveChan:checked { border: 1px solid %(ac)s; color: %(ac)s; }
QLabel#paramFileSummary { color: %(dim)s; }
/* 放大镜浮层：**背景全透明**，圆的底与镜圈都由 `_ZoomBadge.paintEvent` 自绘 */
QPushButton#paramFileZoom {
    background: transparent; border: none; padding: 0;
}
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
                 "choices", "decimals", "suffix", "file_mode", "file_filter",
                 "show_when", "placeholder", "choices_from")

    def __init__(self, name, ptype="slider", default=0.0, minimum=0.0,
                 maximum=1.0, step=1.0, choices=(), decimals=2, suffix="",
                 file_mode="both", file_filter="", show_when=None,
                 placeholder="", choices_from=""):
        """
        Args:
            name: 参数名（存盘用的键，也显示在左侧）。
            ptype: 取 slider / int / float / combo / check / text / file /
                coord / curve。
                `coord` = 一个参数、**上下两行**显示（赤经 / 赤纬），
                值仍是空格分隔的一串文本（v0.9.17，见 `_make_coord()`）。
                `curve` = 画布内嵌曲线编辑器，值是一段 JSON 文本
                （v0.9.38，见 `_make_curve()` / `curve_editor.py`）。
            default: 默认值。
            minimum / maximum: 数值型范围。
            step: 步进（int / float 用）。
            choices: combo 的候选项（字符串列表）。
            decimals: float 的小数位。
            suffix: 数值单位后缀（如 " 秒" / " %"）。
            file_mode: 仅 `ptype="file"` 用，决定弹出的选择框允许选什么：
                "file" 只选文件 / "dir" 只选文件夹 / "both" 两者都行。
            file_filter: 仅 `ptype="file"` 用，文件选择框的扩展名过滤串
                （如 `"图像文件 (*.fit *.fits *.fts *.tif *.tiff *.png *.jpg)"`）。
            show_when: 本行**什么时候才显示**（v0.9.16）。
                `None`（默认）= 一直显示。
                写成 `(其它参数名, 允许的值序列)`，例如
                `show_when=("格式", ("JPG",))` = 只有「格式」选了 JPG 才显示。
                隐藏的行**值照旧留着**（跟"开关关掉变灰不清值"一个口径），
                节点自己按需要读哪一项——隐藏不等于清零。
            placeholder: 仅 `ptype="text"` 用 —— 框里**没内容时**显示的灰色提示
                （v0.9.22）。宽度不够会按 `...` 省略（见 `_HintEdit`）。
                支持 `{src}` 占位符：由 `NodeItem._sync_param_hints()` 换成
                "上游源素材名"（拿不到就用「原素材名」）。
            choices_from: 仅 `ptype="combo"` 用 —— 选项**运行时才知道**时填这里
                （v0.9.46）。目前只有一个取值 `"frames"`：由界面按"上游接进来
                的帧文件名"现填（见 `NodeItem._sync_frame_choices`）。
                ⚠️ 用它时 `choices` 必须留空，两件事：
                  1. `clamp()` 只在校验非空 `choices` 时才把值打回默认，
                     空元组正好让"文件名"这种动态值原样通过；
                  2. 免得同一行出现"一半静态一半动态"的选项。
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
        self.file_mode = str(file_mode or "both").lower()
        self.file_filter = str(file_filter or "")
        self.show_when = show_when
        self.placeholder = str(placeholder or "")
        self.choices_from = str(choices_from or "")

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
            if self.ptype == "curve":
                # JSON 文本**原样透传**：脏数据的清洗在 `curve_editor._loads()`
                # 与节点侧的 `parse_curve()` 各做一次（都退回恒等线），
                # 这里再夹一层反而会把"用户刚拖到一半"的中间态改坏。
                return str(value or "")
            if self.ptype == "coord":
                # 归一成"两段、单个空格分隔"（与传给 siril 的写法一致）。
                # 只有一段时也算合法 —— 用户可以只填赤经，另一段留空，
                # 由 `split_coord()` 决定怎么解读。
                return " ".join(str(value or "").split())
            if self.ptype == "file":
                # 值统一成"换行分隔的路径列表"（见模块文档）。
                if isinstance(value, (list, tuple)):
                    lines = [str(v).strip() for v in value if str(v).strip()]
                    return "\n".join(lines)
                return str(value or "")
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


def _combo_select(box, value):
    """按值选中下拉项 —— **必须走这个，别直接用 `setCurrentText`**。

    为什么（v0.9.16 实测）：本控件是**不可编辑**的 QComboBox，
    `setCurrentText()` 之后那行文字会一直带"被选中"的高亮（深蓝底），
    在节点里看着像被人点了一下（「FITS 位深」显示「跟随源图」时最明显）。
    `setCurrentIndex()` 没有这个副作用。

    另一个好处：它是按位置选，语义明确 —— 找不到就退回第 0 项，
    不会像 `setCurrentText` 那样"悄悄不生效"。
    """
    i = box.findText(str(value))
    box.setCurrentIndex(i if i >= 0 else 0)


def _fit_popup_width(box, items):
    """把下拉**展开列表**撑到能放下最长的选项（v0.9.53）。

    为什么要有：参数区只有 114px 宽，而「参考帧」的选项是一整串文件名
    （`stack_g13_hudie2-1_206f_LP_20261027_233055_16bit.fits`）—— 列表宽度
    默认跟着输入框走，28 个选项全被裁成同一个开头，等于没法分辨、没法选。

    只撑**弹层**，不动输入框本身（节点宽度是按 8pt 栅格算好的，撑宽会破版）。
    上限 700px：本机最长素材名 62 字符 ≈ 500px，700 留够余量；再长就靠悬停看全文。
    """
    try:
        fm = box.fontMetrics()
        # ×1.28：`fontMetrics()` 量出来比实际渲染偏窄（QSS 里的字体它没算进去），
        # 实测按它给宽度，行尾的 `_16bit.fits` 还是会被切掉。
        need = int(max([fm.horizontalAdvance(str(t)) for t in items] or [0]) * 1.28) + 56
        box.view().setMinimumWidth(max(int(min(need, 700)), int(box.width())))
        # 单项悬停提示：列表再宽也总有更长的名字，鼠标停一下就能看全
        for i, it in enumerate(items):
            box.setItemData(i, str(it), Qt.ToolTipRole)
    except Exception:                            # noqa: BLE001
        pass


def _make_combo(spec, on_change):
    box = QComboBox()
    box.setObjectName("paramEdit")
    for c in spec.choices:
        box.addItem(str(c))
    # 悬停看全文：列表里被省略成 `stack_g13_hudie2…` 时，鼠标停一下就能认全
    box.currentTextChanged.connect(lambda t: box.setToolTip(str(t)))
    box.currentTextChanged.connect(lambda t: on_change(spec.name, t))
    _combo_select(box, spec.default)

    def _set_choices(items, notify=True):
        """换掉全部选项，尽量保住当前选中的那个值（v0.9.46）。

        供"选项运行时才知道"的下拉用（`ParamSpec.choices_from`）。三条讲究：

        1. **整段 blockSignals**：`clear()` + `addItem()` 会把 currentIndex
           从 -1 一路顶到 0，中间每一步都发 `currentTextChanged`，值会被
           反复写进节点（还会顺带触发别人的显隐重算）。只在最后手动通知一次。
        2. **原来的值还在就保住**：上游换了素材但文件名没变时，用户的
           选择不该被重置成第一项。
        3. **值从"空"变成第一项时要通知**：节点刚建出来时下拉是空的、
           参数值是空串；填进选项后显示的是第一项，但如果不通知，节点里存的
           还是空串 —— 界面上看着选了第一帧，存盘却是空的。
        """
        cur = box.currentText()
        items = [str(v) for v in (items or [])]
        box.blockSignals(True)
        try:
            box.clear()
            for it in items:
                box.addItem(it)
            if cur and cur in items:
                _combo_select(box, cur)
        finally:
            box.blockSignals(False)
        _fit_popup_width(box, items)
        if notify and box.currentText() != cur:
            on_change(spec.name, box.currentText())

    _fit_popup_width(box, spec.choices)
    return box, {"get": lambda: box.currentText(),
                 "set": lambda v: _combo_select(box, spec.clamp(v)),
                 "set_choices": _set_choices,
                 "widget": box}


def _make_check(spec, on_change):
    box = QCheckBox()
    box.setObjectName("paramEdit")
    box.setChecked(bool(spec.default))
    box.toggled.connect(lambda on: on_change(spec.name, on))
    return box, {"get": lambda: box.isChecked(),
                 "set": lambda v: box.setChecked(bool(spec.clamp(v))),
                 "widget": box}


class _HintEdit(QLineEdit):
    """框里没内容时显示灰色提示的输入框（v0.9.22）。

    为什么要子类化：`QLineEdit.setPlaceholderText()` 在宽度不够时是**直接裁掉
    右边**、不给省略号；用户明确要求"超出输入框长度时用 `...` 代替"。所以这里
    记住原始提示文字，每次尺寸变化都按当前可用宽度重新 `elidedText()` 一次。
    """

    HINT_PAD = 12          # 没给可用宽度时，按自身宽度减这个数估算

    def __init__(self, hint="", parent=None):
        super().__init__(parent)
        self._hint = str(hint or "")
        self._avail = 0.0      # 外部给的可用宽度（0 = 按自身宽度估）
        self._apply_hint()

    def setHint(self, hint, avail=None):
        """更新提示文字（`avail` = 可用宽度，给了就按它省略）。

        ⚠️ 为什么需要外部给宽度：`QGraphicsProxyWidget` 里的控件在**真正显示
        之前**不派发 `resizeEvent`（实测：`resize()` 后 `placeholderText()`
        纹丝不动），只靠自身宽度会算出"框很宽、不用省略"的假结论。
        """
        hint = str(hint or "")
        if avail is not None:
            self._avail = float(avail)
        if hint == self._hint and avail is None:
            return
        self._hint = hint
        self._apply_hint()

    def hint(self):
        return self._hint

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        self._apply_hint()

    def _apply_hint(self):
        if not self._hint:
            super().setPlaceholderText("")
            return
        w = self._avail or (self.width() - self.HINT_PAD)
        if w <= 0:
            # 宽度还不知道（控件刚建好）→ 先原样放上，等有宽度了再省略
            super().setPlaceholderText(self._hint)
            return
        super().setPlaceholderText(
            self.fontMetrics().elidedText(self._hint, Qt.ElideRight, w))


def _make_text(spec, on_change):
    box = _HintEdit(spec.placeholder)
    box.setObjectName("paramEdit")
    box.setText(str(spec.default))
    box.textChanged.connect(lambda t: on_change(spec.name, t))
    return box, {"get": lambda: box.text(),
                 "set": lambda v: box.setText(str(spec.clamp(v))),
                 "hint": box.setHint,
                 "widget": box}


def _make_curve(spec, on_change):
    """画布内嵌曲线编辑器（v0.9.38，「曲线变换」节点用）。

    它**就是一个普通参数**：值是一段 JSON 文本，`get()` 拿出去给节点解析、
    `set()` 由存盘回填——所以序列化、校验、显隐（`show_when`）这些机制
    一行都不用改，全按字符串走。

    行高由 `curve_editor.CURVE_H` 单点定义（`row_height()` 也读它），
    「算出来的高」与「摆出来的高」不会对不上。
    """
    ed = CurveEditor()
    ed.value_changed.connect(lambda t: on_change(spec.name, t))
    ed.set_text(spec.clamp(spec.default))
    return ed, {"get": ed.get,
                "set": lambda v: ed.set_text(spec.clamp(v)),
                "widget": ed}


# --------------------------------------------------------------------------- #
# 坐标（两行显示，但仍是一个参数）
# --------------------------------------------------------------------------- #
def split_coord(text):
    """把「中心坐标」的一串文本拆成 `(赤经, 赤纬)` 两段（**唯一出口**）。

    值的写法与传给 siril 的完全一致：两段、空格分隔，例如
    `"20:58:00 +44:20:00"` 或 `"314.5 +44.33"`。

    只按**第一个空白**拆，最多两段：
        ""                     → ("",     "")         空
        "314.5"                → ("314.5","")         只填了赤经
        "20:58:00 +44:20:00"   → ("20:58:00","+44:20:00")

    为什么只拆第一段（不拆成 3 段以上）：赤纬里绝不会出现空格，而用户可能
    手滑多打空格，多出来的部分原样并进赤纬 —— 宁可让 siril 去报错，
    也不要我们**悄悄丢掉**用户输入的内容。
    """
    parts = str(text or "").split(None, 1)
    ra = parts[0] if len(parts) > 0 else ""
    # 第二段要把尾部空白去掉（`split(None, 1)` 会把剩下的原样留着）
    dec = parts[1].strip() if len(parts) > 1 else ""
    return ra, dec


def join_coord(ra, dec):
    """把两段拼回一串文本（`split_coord()` 的逆操作，**唯一出口**）。

    两段都空 → 空串（表示"用图里的 RA/DEC"，与原来"留空"的语义完全一致）；
    只填一段 → 就只出那一段。
    """
    return " ".join(p for p in (str(ra or "").strip(), str(dec or "").strip())
                    if p)


def _make_coord(spec, on_change):
    """「赤经 / 赤纬」上下两行的文本控件（v0.9.17，用户要求）。

    为什么要两行（用户报的现象）：坐标写成一行 `20:58:00 +44:20:00` 时，
    文字宽 109px 而输入框可用宽只有 102px → **开头那两个字符被裁掉**，
    用户看不见自己填了什么。而标签列缩不了（全项目 38 个参数名里最长的
    两个正好要 72px，`LABEL_W`=76 只剩 4px 余量），所以只能让这个参数
    自己占两行。

    ⚠️ **它仍然是一个参数、一个值**：`get()` 把两行拼回 `"RA DEC"`，
    `set()` 拆开填进两行。参数名、默认值、传给 siril 的写法**都没变**——
    这样命令生成、校验、存盘一律不用动（用户口径："其他地方不动"）。
    """
    outer = QWidget()
    lay = QVBoxLayout(outer)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(COORD_GAP)

    boxes = {}
    for key, cap, hint in (("ra", "赤经", "20:58:00 或 314.5（十进制度数）"),
                           ("dec", "赤纬", "+44:20:00 或 +44.33")):
        row = QWidget(outer)
        rl = QHBoxLayout(row)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(COORD_GAP)

        lb = QLabel(cap, row)
        lb.setObjectName("paramLabel")
        lb.setFixedWidth(COORD_SUB_W)
        lb.setFixedHeight(ROW_H)
        lb.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)

        box = QLineEdit(row)
        box.setObjectName("paramEdit")
        box.setFixedHeight(ROW_H)
        # ⚠️ **框里刻意不放灰色提示**（v0.9.24 用户口径）。
        # 原因：提示原文是 `20:58:00 或 314.5（十进制度数）`，框里装不下会被
        # 省略成 `20:58:00…` —— 那样子跟"上次跑剩下的真实坐标"一模一样，
        # 用户会误以为值没被清掉（他截图问过）。格式说明改挂在 tooltip 上，
        # 悬停才出现，不占框、不会被误认。
        box.setToolTip("%s：%s" % (cap, hint))
        # 输入框**不许按内容要宽度**（跟其它控件一个口径）：内容长时靠
        # 光标滚动，而不是把节点撑破。
        box.setMinimumWidth(0)
        box.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)

        rl.addWidget(lb, 0)
        rl.addWidget(box, 1)
        row.setFixedHeight(ROW_H)
        lay.addWidget(row)
        boxes[key] = box

    def _on_edit(_t):
        on_change(spec.name, join_coord(boxes["ra"].text(), boxes["dec"].text()))

    boxes["ra"].textChanged.connect(_on_edit)
    boxes["dec"].textChanged.connect(_on_edit)

    def _set(v):
        ra, dec = split_coord(spec.clamp(v))
        # 只在真的不一样时才 setText —— 避免"设置值 → 发信号 → 又被设置"
        # 这种来回抖动（虽然 `_loading` 已经挡住了对外信号，但省下无谓的重排）。
        if boxes["ra"].text() != ra:
            boxes["ra"].setText(ra)
        if boxes["dec"].text() != dec:
            boxes["dec"].setText(dec)

    return outer, {"get": lambda: join_coord(boxes["ra"].text(),
                                            boxes["dec"].text()),
                   "set": _set,
                   "widget": boxes["ra"],
                   "ra": boxes["ra"], "dec": boxes["dec"]}


class _ElidedLabel(QLabel):
    """一行放不下就把中间打省略号的 QLabel。

    为什么不能直接用 QLabel 装长文本（v0.9.4 修的就是这个）
    ------------------------------------------------------
    QLabel 拿到长文本时，`minimumSizeHint()` 会**等于整段文字的宽度**。
    它被塞进 `QGraphicsProxyWidget` 里时，这个"最小宽度"会一路往上顶：
    参数面板的最小宽 → 代理控件的实际宽 → 比节点框还宽。

    后果（实测，v0.9.3 的真机截图）：一条 55 字的文件名把参数面板从 196px
    顶到 502px。节点框边框还画在 220px 处，但里面的控件按 502px 排版——
        摘要文字：从框里伸出去一大截，盖到旁边的节点上；
        首帧预览：被挤到框外（或只露出一条边），看着就是"预览没了"；
        水平居中：按 502px 居中，相对节点框自然偏得没影了。
    三个症状一个根因，所以在这里一次性解决。

    两件事一起做：
    1. 宽度策略设成 `Ignored` —— 布局不再理会它的 sizeHint/minimumSizeHint，
       该多宽就多宽（配合 `setFixedHeight`，高度仍是我们算好的死值）；
    2. 文字自己在 `resizeEvent` 里用 `QFontMetrics.elidedText` 裁 ——
       拿到多少宽度就裁到多少宽度，永远不出框。

    省略号打在**中间**（`Qt.ElideMiddle`）：文件名的头（拍摄目标/序号）和
    尾（扩展名）都有信息量，从尾巴截会把 `.fit` 一起吃掉。
    全文照旧放 tooltip（见 `_refresh()`），悬停能看全。
    """

    def __init__(self, text="", parent=None):
        super().__init__(parent)
        self._full = str(text or "")
        # 宽度不受内容约束，高度由外部 setFixedHeight 定死（节点总高要能提前算）
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.setMinimumWidth(0)
        self._apply()

    def setText(self, text):
        """记全文，再按当前宽度裁一遍。"""
        self._full = str(text or "")
        self._apply()

    def full_text(self):
        """未裁过的全文（tooltip / 验证脚本用）。"""
        return self._full

    def minimumSizeHint(self):
        """最小宽度恒为 0。

        为什么必须覆写（而不是只设 `setSizePolicy(Ignored)` + `setMinimumWidth(0)`）：
        `minimumSizeHint()` 是**独立于 minimumSize 的另一个量**，QLabel 的实现
        永远返回"整段文字的尺寸"，怎么设策略都不变。布局在找面板的最小宽时
        会取各行的 `minimumSizeHint()`，所以只要它还报 648，面板的最小宽就是
        648 —— `Ignored` 只保证"布局给它多少它就用多少"，管不住"面板自己要多少"。
        覆写成 0 才是从根上说了不算。
        """
        return QSize(0, self.minimumHeight())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._apply()

    def _apply(self):
        # 留 2px：免得抗锯齿后的最后一个字正好压着边框
        fm = self.fontMetrics()
        super().setText(fm.elidedText(self._full, Qt.ElideMiddle,
                                      max(0, self.width() - 2)))


# --------------------------------------------------------------------------- #
# "file" 控件：按钮 + 选择摘要 + 首帧预览（居中）+ 右上角放大镜浮层
# --------------------------------------------------------------------------- #
# 首帧预览宽度 = **节点内容宽度**（v0.9.28 用户口径「导入图片按节点宽度缩放」）。
#
# 节点总宽 220（`node_item.NODE_W`），左右各留 12px 内边距（`node_item.PAD_X`），
# 内容区正好 196 —— 参数标签、控件都落在这条左右边线上，预览图也用同一条，
# 整块看起来才齐。
# ⚠️ 这是与图形层**同一口径的第二处写法**（本文件刻意不 import 图形层，
# 见模块文档），改节点宽度时两处要一起改。
FILE_PREV_FILL_W = 196
# 预览行高**兜底值**：只在"素材比例还不知道"时用得上（节点还没建参数面板时
# 提前算总高，见 `node_item._extra_height_from_values()`）。正好等于默认占位图
# （`thumbnail_cache` 的 392×280）铺到 196 宽时的高度：196×280/392 = 140。
# 真有图之后行高按图片比例现算，见 `preview_box()`。
FILE_PREV_FALLBACK_H = 140
# 向缩略图缓存**索图的盒子尺寸**（v0.9.28）：预览宽度既然顶满内容宽，盒子就得
# 给足高度（宽 2 倍、高 4 倍内容宽），竖版素材才拿得到 2 倍超采样、放大不糊。
# 缓存返回的图**自带源图宽高比**，盒子只影响清晰度、不影响比例。
FILE_PREV_GEN_W = FILE_PREV_FILL_W * 2
FILE_PREV_GEN_H = FILE_PREV_FILL_W * 4
# 摘要固定高度（**必须固定**：节点总高靠 `row_height()` 提前算，浮动高度会把预览裁掉）
FILE_SUMMARY_H = 16

# 放大窗口里的取图尺寸（比预览格大得多：预览格才 188 宽，直接用它会糊）
DIALOG_THUMB_SIZE = (1600, 1200)


def preview_box(pw, ph):
    """按源图宽高比算预览格该占多大（**宽顶满节点内容宽**，高按比例）。

    v0.9.28 用户口径：「导入图片按照节点块的宽度缩放…节点块高度适配图片的高度」。
    所以不再有"长边顶上限"这一说 ——

        - 宽度**恒为** `FILE_PREV_FILL_W`（= 节点内容宽 196）；
        - 高度 = 宽 × 源高 / 源宽（保比例，**不设上限**）。

    为什么不再保证"高度 ≤ 预览行高"（v0.9.15 的老约束）：预览行高现在
    **反过来跟着这里算出的高度走** —— `_refresh_preview()` 里
    `prev_row.setFixedHeight(ph)`，节点总高再向 `ParamPanel.extra_height()`
    要（句柄 `preview_height`）。所以约束方向反过来了，不需要兜底。

    兜底：极端比例也不会算出 0 宽 / 0 高（至少 1px）。
    """
    pw = max(1, int(pw))
    ph = max(1, int(ph))
    w = FILE_PREV_FILL_W
    h = max(1, int(round(w * ph / float(pw))))
    return w, h
# tooltip 里最多列几个文件名（多帧动辄上千，全列出来 tooltip 会长到没法用）
FILE_TIP_MAX = 20

# 放大镜浮层：正方形边长 + 距预览格上/右边缘的缝隙
ZOOM_BADGE = 22
ZOOM_BADGE_GAP = 3


class _ZoomBadge(QPushButton):
    """预览图右上角的圆形放大镜浮层。

    为什么自绘放大镜而不写"放大"两个字
    -----------------------------------
    1. 图只有 96×128，右上角再塞一个 52×24 的文字按钮会把画面压掉一大块；
       22×22 的圆章只盖住一个角，图片主体全露着。
    2. **不依赖字体**：离屏环境下 `QFontDatabase.families()` 是空的，
       任何文字/字体图标都会渲染成方块；`QPainter` 画出来的线不受影响。
    3. 本模块刻意不 import 主程序的图标工具（`qt_ui_kit` / qfw `FluentIcon`），
       否则画布模块就没法脱离主程序单独运行了。

    形状：一个圆 + 圆内一道斜柄（经典放大镜）。悬停时底色提亮 + 描边转强调色。
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFlat(True)
        self.setAttribute(Qt.WA_Hover, True)
        self._hover = False

    def enterEvent(self, event):
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event):
        """画一个放大镜（圆 + 斜柄），不画任何文字。"""
        from PySide6.QtGui import QColor, QPainter, QPen
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        s = float(min(self.width(), self.height()))
        # 底板：半透明深色圆片（压在图上也看得清，又不挡图）
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, 150 if not self._hover else 185))
        p.drawEllipse(0, 0, int(s), int(s))
        # 镜圈：圆 + 斜柄。半径/柄位按边长比例算，改 ZOOM_BADGE 会自动跟着变
        r = s * 0.26
        cx, cy = s * 0.44, s * 0.44
        col = QColor("#ffffff") if not self._hover else QColor(ACCENT)
        pen = QPen(col, max(1.4, s * 0.085))
        pen.setCapStyle(Qt.RoundCap)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(QPointF(cx, cy), r, r)
        p.drawLine(QPointF(cx + r * 0.72, cy + r * 0.72),
                   QPointF(s * 0.80, s * 0.80))
        p.end()


def _make_file(spec, on_change, on_toggle=None):
    """造 `file` 类型控件（「加载 FITS」的参数「导入素材」用的就是它）。

    形态（自上而下，v0.9.5 起）：
        [ 选择文件 ]                         按钮，点了弹系统选择框
        「3 帧：Light_0001.fit、…」            一行选择摘要（名字 + 数量）
                [ 首帧预览         🔍 ]        预览格**独占整行、真水平居中**；
                                              🔍 是浮在它**右上角**的放大镜
                                              （点它或点图本身都能开大图窗口）

    为什么只显示首帧（用户口径）：导入多帧时会横排一长串缩略图，把节点撑得
    很宽很花；用户要的是"知道选了哪批素材"——**首帧 + 帧数**就够判断了。
    要看细节就点放大镜，那是另一件事（`widgets/image_dialog.py`）。

    为什么要预览而不是一个按钮了事：用户选完必须**看得见选中了什么**——
    只给个按钮的话，选完和没选在界面上长得一样，误操作率极高。

    ⚠️ **没选素材时预览行整行不占高度**（v0.9.5）：显隐一变就通过
    `handle["on_toggle"]` 通知 `ParamPanel` → `NodeItem` 重算节点高度，
    否则空节点底下会空着一大块（用户报过）。
    """
    w = QWidget()
    lay = QVBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(4)

    files = [ln.strip() for ln in str(spec.default or "").splitlines()
             if ln.strip()]
    # 放大窗口：**由本控件持有引用**（不持有的话窗口会被回收、一闪而过）。
    # 已开着时换图复用同一个窗口，不重复弹（用户会以为程序卡了）。
    dlg_holder = {"dlg": None}

    # 预览行的"当前状态"：显示与否 + 行高（v0.9.28）。
    #
    # 为什么自己记账而不是现问控件：
    #   1. **行高是节点总高的一份输入**（`ParamPanel.extra_height()` → 句柄
    #      `preview_height`），必须是"我们设成多少就是多少"；
    #   2. 面板还没显示出来时 `prev_row.isVisible()` / `height()` 都不可靠
    #      （QWidget 的可见性要看整条祖先链），而算高度这一步**可能在显示之前**
    #      就被问到（建面板时 `NodeItem._sync_widgets()` 立刻要总高）。
    prev_state = {"shown": False, "row_h": FILE_PREV_FALLBACK_H}

    # ---- 按钮 ----
    # 文字用「选择文件」而不是参数名「导入素材」（v0.9.10 用户口径）：
    # 左侧标签已经写着「导入素材」，按钮再写一遍就重名了，看起来像两个标签、
    # 不知道哪个能点。改成动词短语「选择文件」，一眼就知道右边这个是可以点的。
    btn = QPushButton("选择文件")
    btn.setObjectName("paramFileBtn")
    btn.setCursor(Qt.PointingHandCursor)
    btn.setFixedHeight(ROW_H)
    btn.setToolTip("选择单个 / 多个文件，或一整个文件夹\n"
                   "选文件夹会往里递归找所有子文件夹里的图像")

    # ---- 摘要（名字 / 数量） ----
    #
    # **刻意单行 + 固定高度**（不用 setWordWrap）：多行文本的高度随内容变，
    # 而节点的总高是靠 `row_height(spec)` 提前算出来的——算不准就会把预览
    # 裁掉一截。放不下时用省略号，全文放 tooltip 里（悬停就能看全）。
    # 用 `_ElidedLabel` 而不是素 QLabel：长文件名必须**自己裁**，否则它的
    # 最小宽度会把整个参数面板顶宽、把预览挤到框外（详见类文档）。
    summary = _ElidedLabel()
    summary.setObjectName("paramFileSummary")
    summary.setFixedHeight(FILE_SUMMARY_H)
    summary.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)

    # ---- 首帧预览（**整行水平居中**）+ 右上角浮层放大镜 ----
    #
    # v0.9.5 布局：预览行里**只有预览格本身**，所以它是真居中。
    # 放大镜按钮不再占一行位置，而是**贴在预览格右上角当浮层**（`setParent(prev)`）。
    # 为什么：v0.9.4 把「预览 + 放大」当一组居中，结果**预览图本身偏左 29px**
    # （实测：图中心 69 / 面板中心 98）——用户一眼就看出"没居中"。
    # 放大镜浮到图上之后，图独占整行、想不居中都难。
    prev_row = QWidget()
    prev_lay = QHBoxLayout(prev_row)
    prev_lay.setContentsMargins(0, 0, 0, 0)
    prev_lay.setSpacing(0)

    prev = QLabel()
    prev.setObjectName("paramFilePrev")
    prev.setFixedSize(FILE_PREV_FILL_W, FILE_PREV_FALLBACK_H)
    prev.setAlignment(Qt.AlignCenter)
    prev.setStyleSheet(
        "background:#252525; border:1px solid #454545;"
        " border-radius:3px; color:#6a6a6a;")

    # 左右各加 stretch 把预览格推到中间（**行里只有它一个**，所以是真的居中）
    prev_lay.addStretch(1)
    prev_lay.addWidget(prev, 0)
    prev_lay.addStretch(1)
    prev_row.setFixedHeight(FILE_PREV_FALLBACK_H)
    prev_row.setVisible(False)

    # 放大镜：**预览格的子控件**（所以坐标相对预览格），浮在右上角。
    # 用自绘矢量放大镜而不是文字/字体图标：
    #   1. 本模块刻意不依赖主程序（不 import `qt_ui_kit` / qfw 的 FluentIcon）；
    #   2. 离屏环境没有字体，字体图标会变方块 —— 画出来的图形不受影响；
    #   3. 矢量在任何缩放下都清晰（画布本身可 0.05~8 倍缩放）。
    zoom_btn = _ZoomBadge(prev)
    zoom_btn.setObjectName("paramFileZoom")
    zoom_btn.setCursor(Qt.PointingHandCursor)
    zoom_btn.setFixedSize(ZOOM_BADGE, ZOOM_BADGE)
    # 贴在右上角（留 2px 缝，免得压着预览格的圆角边框）
    zoom_btn.move(FILE_PREV_FILL_W - ZOOM_BADGE - ZOOM_BADGE_GAP, ZOOM_BADGE_GAP)
    zoom_btn.raise_()
    zoom_btn.setToolTip("在新窗口里放大查看首帧")

    lay.addWidget(btn)
    lay.addWidget(summary)

    def _first_pixmap(size=None):
        """取首帧的图（v0.9.15 起是**真图**：读源文件 → 自动拉伸）。

        Args:
            size: 目标盒子尺寸；默认按预览格给（2 倍图，兼顾高分屏清晰度）。
                放大窗口传更大的尺寸（`DIALOG_THUMB_SIZE`），否则放大后糊。

        图来源：`data/thumbnail_cache.get_thumbnail()`。返回的图**自带源图
        宽高比** —— 调用方靠它给预览格定尺寸（`preview_box()`）。
        源文件读不到时那边会退回占位图；连占位图都拿不到才是 None。
        """
        if not files:
            return None
        try:
            from ..data import thumbnail_cache as tc
            # 索图盒子用 `FILE_PREV_GEN_W/H`（v0.9.28）：预览顶满内容宽之后，
            # 竖版素材要铺到 196×N，盒子必须给足高度才不至于被降采样糊掉。
            return tc.get_thumbnail(
                files[0], {"_file_thumb": 1},
                size=size or (FILE_PREV_GEN_W, FILE_PREV_GEN_H))
        except Exception:                               # noqa: BLE001
            return None

    def _refresh_preview():
        """刷新首帧预览格。**只画首帧**（多帧也只画这一张）。

        v0.9.28 起预览格**宽度恒为节点内容宽**（`FILE_PREV_FILL_W`），高度按
        素材比例现算、**不设上限**（用户口径「按节点宽度缩放…节点高度适配
        图片高度」）。于是预览行高度会随素材变 —— 高度一变就得通知外面
        （`on_toggle`）让节点重算总高，否则节点框还按旧高度画，预览会被
        下边框裁掉。

        通知口径：**显隐变了 / 行高变了**任意一件都要通知（`changed`）。
        以前只判显隐（那时行高是常量 128，不会变）。
        """
        n = len(files)
        show = n > 0
        changed = False
        if prev_state["shown"] != show:
            prev_state["shown"] = show
            prev_row.setVisible(show)
            changed = True
        if n == 0:
            if changed and on_toggle is not None:
                on_toggle()
            return
        pix = _first_pixmap()
        if pix is not None and not pix.isNull():
            # 预览格：宽顶满内容宽、高按素材比例（`preview_box()` 不设高度上限）
            pw, ph = preview_box(pix.width(), pix.height())
            prev.setFixedSize(pw, ph)
            zoom_btn.move(pw - ZOOM_BADGE - ZOOM_BADGE_GAP, ZOOM_BADGE_GAP)
            zoom_btn.raise_()
            prev.setPixmap(pix.scaled(max(1, pw - 2), max(1, ph - 2),
                                      Qt.KeepAspectRatio,
                                      Qt.SmoothTransformation))
        else:
            ph = FILE_PREV_FALLBACK_H
            prev.setFixedSize(FILE_PREV_FILL_W, ph)
            prev.setPixmap(QPixmap())        # 清掉旧图，否则会留残影
            prev.setText("?")
        if prev_state["row_h"] != ph:
            prev_state["row_h"] = ph
            prev_row.setFixedHeight(ph)      # 行高跟着图走（节点总高的输入）
            changed = True
        prev.setToolTip("第 1 帧 / 共 %d 帧\n%s"
                        % (n, files[0]) if n > 1 else files[0])
        if changed and on_toggle is not None:
            on_toggle()

    def _refresh():
        """按当前选择刷新摘要与首帧预览。"""
        n = len(files)
        if n == 0:
            summary.setText("未选择")
            summary.setToolTip("")
        else:
            names = [os.path.basename(p) for p in files]
            if n == 1:
                summary.setText(names[0])
            else:
                # 只报"几帧 + 头两个名字"，剩下的交给 `_ElidedLabel` 按实际
                # 宽度裁 —— 界面宽度（约 114px）不归这里管，这里只管给全文。
                summary.setText("%d 帧：%s" % (n, "、".join(names[:2])))
            # 全文塞 tooltip（悬停看全）。**必须封顶**：扫一个文件夹动辄上千帧，
            # 全列出来 tooltip 会长到屏幕外、反而看不到开头。
            if n > FILE_TIP_MAX:
                summary.setToolTip(
                    "\n".join(files[:FILE_TIP_MAX])
                    + "\n…… 共 %d 帧，其余略" % n)
            else:
                summary.setToolTip("\n".join(files))
        _refresh_preview()
        # 放大窗口开着的话跟着换图（用户改了选择就应当看到新的那张）
        dlg = dlg_holder.get("dlg")
        if dlg is not None and dlg.isVisible():
            _sync_dialog(dlg)

    def _sync_dialog(dlg):
        """把当前首帧与说明同步给放大窗口。

        取图用**更大的尺寸**（`DIALOG_THUMB_SIZE`）：预览格最宽才 188，
        直接拿它铺满放大窗口会糊成一团。
        """
        from .image_dialog import frame_caption
        pix = _first_pixmap(DIALOG_THUMB_SIZE)
        dlg.set_image(pix)
        dlg.set_title(os.path.basename(files[0]) if files else "")
        dlg.set_caption(frame_caption(1, len(files), files[0] if files else ""))

    def _zoom():
        """打开 / 复用放大窗口。"""
        from .image_dialog import ImageDialog
        dlg = dlg_holder.get("dlg")
        if dlg is None:
            dlg = ImageDialog(None)
            dlg_holder["dlg"] = dlg
        _sync_dialog(dlg)
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()

    zoom_btn.clicked.connect(_zoom)
    # 点预览格也能放大（用户的第一反应就是点图，不该逼他去找按钮）
    prev.mousePressEvent = lambda ev: _zoom()

    def _set_files(paths, emit):
        """写入选中的路径（emit=True 时通知外面值变了）。"""
        del files[:]
        for p in paths or []:
            s = str(p).strip()
            if s and s not in files:
                files.append(s)
        _refresh()
        if emit:
            on_change(spec.name, "\n".join(files))

    def _pick():
        """弹系统选择框：多选文件 / 选文件夹，两条路都通。"""
        mode = spec.file_mode
        if mode == "dir":
            p = QFileDialog.getExistingDirectory(w, "选择素材文件夹", "")
            if p:
                _set_files([p], True)
            return
        filt = spec.file_filter or "所有文件 (*)"
        if mode == "file":
            paths, _ = QFileDialog.getOpenFileNames(w, "选择素材文件", "", filt)
            if paths:
                _set_files(paths, True)
            return
        # both：先按多选文件开；用户想选文件夹时，在对话框里自己切到目录模式
        # （QFileDialog 的非原生对话框带这个能力；Windows 原生也支持）。
        paths, _ = QFileDialog.getOpenFileNames(
            w, "选择素材文件（可多选；也可切换到文件夹）", "", filt)
        if paths:
            _set_files(paths, True)

    btn.clicked.connect(_pick)
    _refresh()

    return w, {"get": lambda: "\n".join(files),
               "set": lambda v: _set_files(spec.clamp(v).splitlines(), False),
               "widget": btn,
               # 首帧预览行**单独交出去**：由 `ParamPanel` 跨整行摆放，
               # 这样才能在节点里真正水平居中（挂在本容器里会被左侧标签列挤偏）。
               "preview_row": prev_row,
               # 预览行当前显不显示 —— `ParamPanel` 用它算这一块占不占高度
               # （v0.9.5：没选素材时整行收起，节点跟着变矮）
               # v0.9.28 改读 `prev_state`：`isVisible()` 在面板显示之前恒为
               # 假（要看整条祖先链），而算高度可能比显示更早发生。
               "row_shown": (lambda: bool(prev_state["shown"])),
               # 预览行当前**实际高度**（v0.9.28）—— 预览顶满内容宽、高按素材
               # 比例放开之后，行高不再是一个常量，节点总高必须向这里取。
               "preview_height": (lambda: float(prev_state["row_h"]))}


def build_widget(spec, on_change, on_toggle=None):
    """按声明造一个控件，返回 (外层容器, 取值/赋值句柄)。

    句柄是个小 dict：`get()` 读当前值、`set(v)` 写值、`widget` 是控件本身。
    这样调用方不必区分类型——`ParamPanel` 就是这么统一处理的。

    Args:
        on_change: 值变了通知外面（参数名, 新值）。
        on_toggle: **控件显隐变化**通知外面（v0.9.5）。目前只有 `file` 用：
            预览行的出现/收起会改变它占的高度，节点必须重算总高，
            否则"没选素材"的空节点底下会空出一整行。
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
    elif spec.ptype == "file":
        inner, handle = _make_file(spec, on_change, on_toggle)
    elif spec.ptype == "coord":
        inner, handle = _make_coord(spec, on_change)
    elif spec.ptype == "curve":
        inner, handle = _make_curve(spec, on_change)
    else:
        inner, handle = _make_text(spec, on_change)
    # 兜底：控件容器**不许因为内容长而要求更宽**（v0.9.4）。
    # 参数面板是被 `QGraphicsProxyWidget` 按节点算出的矩形（220-12*2=196px）
    # 硬摆上去的，控件若报出更大的最小宽度，就会伸到节点框外面去。
    # 真实宽度由 `ParamPanel` 的布局分配，容器只需老实接受。
    inner.setMinimumWidth(0)
    inner.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
    return inner, handle


def row_height(spec):
    """一个参数行该占多高。

    绝大多数参数就是一行（`ROW_H` 24）；`file` 控件是「按钮 + 摘要 +
    可能出现的缩略图条」三段，**必须报真实高度**——否则嵌在节点里的控件
    会被 24px 的行高裁掉，用户只看到按钮、看不到自己选了哪些帧。

    `NodeItem._params_height()` 会按这个值算节点总高（两边口径必须一致）。
    """
    if spec.ptype == "file":
        # 按钮 24 + 间距 4 + 摘要 FILE_SUMMARY_H
        # 预览行不在这里算——它是 `handle["preview_row"]` 单独交给 `ParamPanel`
        # 另起一行摆放的（见 `node_item._params_height()` 的 `file_extra_h`）。
        # 各段高度全部写成常量/固定值，保证"算出来的" == "摆出来的"。
        return ROW_H + 4 + FILE_SUMMARY_H
    if spec.ptype == "coord":
        # 上下两行（赤经 / 赤纬），每行 24 + 中间间距（v0.9.17）。
        # ⚠️ 与 `_make_coord()` 里摆出来的必须一模一样：两行各 `ROW_H`、
        # `lay.setSpacing(COORD_GAP)`。
        return ROW_H * 2 + COORD_GAP
    if spec.ptype == "curve":
        # 整块高度由 `curve_editor.CURVE_H` 单点定义（v0.9.38）——
        # 「算出来的高」与「摆出来的高」读同一个常量，不会对不上。
        return CURVE_H
    return ROW_H


def row_extra_height(spec, shown=True, row_h=None):
    """某个参数行**之外**额外占多高（目前只有 `file` 的首帧预览行）。

    与 `row_height()` 分开的理由：预览行不挂在参数行内，而是由 `ParamPanel`
    另起一行摆放（为了跨整行居中）；算总高时两笔要分别加，不能混在一个函数里
    —— 混在一起的话，摆放与计算就成了两处，早晚对不上。

    Args:
        shown: **预览行当前是否显示**（v0.9.5）。没选素材时它是收起的，
            这时必须报 0 —— 否则空节点底下会空出一整行（用户报过）。
            这个是"运行时状态"，只有拿到面板句柄的调用方（`ParamPanel` /
            `NodeItem`）才知道，所以做成参数而不是写死在函数里。
        row_h: 预览行**当前的实际高度**（v0.9.28）。预览图现在按节点宽度放大、
            高度随素材比例变（`preview_box()`），行高不再是常量 —— 由调用方
            从面板句柄取（`ParamPanel.extra_height()` 走 `preview_height`）。
            给不出（面板还没建 / 只有参数值可看）就用兜底值
            `FILE_PREV_FALLBACK_H`，等面板建好会自动纠正。
    """
    if spec.ptype == "file" and shown:
        return ROW_GAP + (FILE_PREV_FALLBACK_H if row_h is None else float(row_h))
    return 0


def param_visible(spec, values):
    """这一行参数**当前该不该显示**（v0.9.16，唯一判据）。

    规则只看 `spec.show_when`：
        None                 → 永远显示（绝大多数参数）；
        (其它参数名, 允许值)  → 那个参数的**当前值**在允许值里才显示。

    拿不到那个参数的值时**按显示处理**：宁可多显示一行，也不要因为
    "值还没填好"把行藏没了（藏没了用户就没法改回来）。

    ⚠️ 隐藏**不清值** —— 被藏起来的参数值照旧留在面板里，切回该格式时
    原样回来。节点侧读不到"这个参数值是哪次填的"，所以**不要**用隐藏
    来表达"这次不生效、请当成空"。要表达"不生效"，在节点里按格式判断。
    """
    cond = getattr(spec, "show_when", None)
    if not cond:
        return True
    try:
        other, allowed = cond
    except (TypeError, ValueError):
        return True
    if not isinstance(values, dict):
        return True
    cur = values.get(str(other), None)
    if cur is None:
        return True
    try:
        return str(cur) in tuple(str(a) for a in allowed)
    except TypeError:
        return True


def rows_height(specs, values=None, visible=None):
    """参数行区该占多高（**只算当前显示的行**，v0.9.16）。

    与 `row_height()` / `row_extra_height()` 同一套口径，是"行区高度"的
    唯一出处：`ParamPanel.rows_height()` 与 `NodeItem._params_height()`
    都从这里取，避免两处各算一遍、显隐一变就对不上。

    Args:
        specs: ParamSpec 列表。
        values: 参数名 → 当前值（用来判断显隐）。`visible` 给了就忽略它。
        visible: 可选的 `fn(参数名) -> bool`；给了就以它为准（面板用它问
            控件的真实状态）。
    """
    if visible is None:
        vis = [s for s in specs if param_visible(s, values)]
    else:
        vis = [s for s in specs if visible(s.name)]
    if not vis:
        return 0.0
    h = sum(row_height(s) for s in vis)
    return h + (len(vis) - 1) * ROW_GAP


class ParamPanel(QWidget):
    """一组参数控件的容器（左标签 + 右控件，每行一个参数）。

    对外信号：
        value_changed(str, object) —— 用户改了某个参数（参数名, 新值）
        layout_changed()           —— 控件的**显隐**变了、面板需要的高度变了
                                      （v0.9.5；目前只有 `file` 的预览行会触发）
    """

    value_changed = Signal(str, object)
    layout_changed = Signal()

    def __init__(self, specs, values=None, parent=None):
        """
        Args:
            specs: ParamSpec 列表。
            values: 可选的初值字典（参数名 → 值）；缺的用 spec.default。
        """
        super().__init__(parent)
        self.setObjectName("paramPanel")
        self.setStyleSheet(PARAM_QSS)
        # 面板本身也不许按内容要求最小宽度（v0.9.4）：它挂在
        # `QGraphicsProxyWidget` 上，是被"按节点算出的矩形"硬摆的。
        # 一旦它报出比那个矩形更大的最小宽度，子控件就会溢出节点框。
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self._specs = list(specs)
        self._handles = {}
        self._rows = {}                # 参数名 → 该行的容器控件
        self._hidden = set()           # 当前被隐藏的参数名（v0.9.16）
        # 防止 set_values() 批量回填时把 value_changed 疯发一轮（会污染节点状态）
        self._loading = False

        from PySide6.QtWidgets import QVBoxLayout
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(ROW_GAP)

        # ⚠️ **建行的全过程按"正在装载"处理**（v0.9.16 实测踩到）。
        #
        # 控件一造出来就会发信号：`QComboBox.addItem()` 会把 currentIndex
        # 从 -1 顶到 0 → `currentTextChanged` → `_emit_change` → 这里会顺带
        # 调一次 `_apply_visibility()`。问题是那时候**行才建了一两个**：
        # 它照样把 8 个参数该不该显示全算了出来（值只读得到已建好的那几个），
        # 于是 `_hidden` 提前定死；等最后真正那次调用时状态"没变"、直接返回,
        # **后建的行永远没被藏起来** —— 现象是「保存图像」选 FITS 时
        # 8 行全画了出来（节点框只有 4 行高，下面几行伸到框外）。
        # 所以这里把整段循环挡在 `_loading` 后面，最后统一算一次显隐。
        self._loading = True
        try:
            self._build_rows(lay)
        finally:
            self._loading = False

        if values:
            self.set_values(values)
        # 初始显隐：**不发信号**（这时候是构造期，外面的代理还没摆好；
        # 高度由 `rows_height()` 现算，不需要谁来通知）
        self._apply_visibility(emit=False)

    def _build_rows(self, lay):
        """把每个参数造成"标签 + 控件"一行，按序放进 `lay`。"""
        for spec in self._specs:
            row = QWidget(self)
            rl = QHBoxLayout(row)
            rl.setContentsMargins(0, 0, 0, 0)
            rl.setSpacing(6)

            lb = QLabel(spec.name, row)
            lb.setObjectName("paramLabel")
            lb.setFixedWidth(LABEL_W)
            # 标签文字与右侧控件的**首行**在同一水平线上居中（v0.9.10 用户报错）。
            #
            # 之前 `file` 行用的是文字 `AlignTop`：标签会被拉伸到**整行**高度，文字
            # 顶在行最上沿 —— 而右侧按钮的文字是在自己的 24px 里竖直居中的，
            # 两者对不齐（截图里"导入素材"和按钮文字没在一条水平线上）。
            # 现在：标签**固定高 24**（= ROW_H，跟按钮一样高）+ 文字在标签内居中，
            # 并且把**标签控件本身**在行里**顶对齐**（`rl.setAlignment(lb, AlignTop)`）——
            # 这一步是关键：`file` 行整体比 24 高（按钮+摘要+预览），QHBoxLayout 默认
            # 会把控件**竖直居中**到整行 → 标签就被挤到行中间（实测 y=10），跟顶部的
            # 按钮错开。顶对齐后标签 y=0，与按钮同一条水平线。
            lb.setFixedHeight(ROW_H)
            lb.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)

            inner, handle = build_widget(spec, self._emit_change,
                                         self._emit_layout_changed)
            self._handles[spec.name] = handle
            self._rows[spec.name] = row

            rl.addWidget(lb, 0)
            rl.addWidget(inner, 1)
            # 标签顶对齐整行（见上）；右侧控件容器保持默认（它自带 24px 按钮在顶部）。
            rl.setAlignment(lb, Qt.AlignTop)
            # 行容器同样不许按内容要宽度（同上，v0.9.4）
            row.setMinimumWidth(0)
            row.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            # 行高按控件真实需要给（file 是多行控件，见 row_height()）
            row.setFixedHeight(row_height(spec))
            lay.addWidget(row)

            # `file` 控件额外带一条「首帧预览 + 放大」行：它必须**跨整行**宽度
            # 才能在节点里真正水平居中（挂在内侧控件里会被左侧标签列挤偏）。
            extra = handle.get("preview_row")
            if extra is not None:
                extra.setMinimumWidth(0)
                extra.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
                lay.addWidget(extra)

    # ---------------- 读数 / 写数 ---------------- #
    def values(self):
        """读全部参数（参数名 → 值）。**含隐藏的行**——隐藏不等于清零。"""
        return {name: h["get"]() for name, h in self._handles.items()}

    def values_visible(self):
        """只读**当前显示**的参数（给"界面上能看见的就是这些"用）。"""
        return {n: v for n, v in self.values().items() if n not in self._hidden}

    def rows_height(self):
        """当前**实际显示**的参数行区占多高（v0.9.16）。

        节点算总高时用这个，而不是"把每行都算上"。跟 `NodeItem._params_height()`
        是同一口径（都走 `rows_height()`），显隐一变两边一起变。
        """
        return rows_height(self._specs,
                           visible=lambda n: n not in self._hidden)

    def row_visible(self, name):
        """某个参数行现在显示着没（外部/自检查状态用）。"""
        return name not in self._hidden

    def set_hint(self, name, text, avail=None):
        """更新某个参数的灰色提示（v0.9.22）。

        `avail` = 控件可用宽度（px），给了就按它把过长的提示省略成 `…`。
        只有带提示的输入框（`_HintEdit`）认这个；别的控件返回 False，
        **不算错误** —— 调用方（`NodeItem._sync_param_hints`）只是挨个试。
        """
        h = self._handles.get(name)
        if h is not None and "hint" in h:
            h["hint"](text, avail)
            return True
        return False

    def hint_of(self, name):
        """取某个参数当前的提示文字（自检 / 调试用）。空串 = 没有提示。"""
        h = self._handles.get(name)
        if h is not None and "widget" in h:
            fn = getattr(h["widget"], "hint", None)
            if callable(fn):
                return fn()
        return ""

    def set_choices(self, name, items, notify=True):
        """换掉某个下拉框的全部选项（v0.9.46）。

        只有 `ptype="combo"` 的控件认这个；其它类型返回 False，**不算错误**
        —— 调用方（`NodeItem._sync_frame_choices`）只是挨个试。

        `notify=False` 时连"值变了"都不通知：批量重建行的时候用得上
        （那时外面的节点对象还没准备好接收）。
        """
        h = self._handles.get(name)
        if h is not None and "set_choices" in h:
            h["set_choices"](items, notify)
            return True
        return False

    def choices_of(self, name):
        """取某个下拉框当前的选项列表（自检用）。不是下拉框返回空列表。"""
        h = self._handles.get(name)
        if h is not None and "widget" in h:
            box = h["widget"]
            fn = getattr(box, "count", None)
            if callable(fn):
                return [box.itemText(i) for i in range(box.count())]
        return []

    def set_values(self, values):
        """批量回填（不会触发 value_changed）。"""
        self._loading = True
        try:
            for name, h in self._handles.items():
                if name in (values or {}):
                    h["set"](values[name])
        finally:
            self._loading = False
        # 值变了可能改变谁该显示（比如「格式」从 FITS 换成 JPG）
        self._apply_visibility(emit=False)

    def set_value(self, name, value):
        """回填单个参数。"""
        h = self._handles.get(name)
        if h is not None:
            self._loading = True
            try:
                h["set"](value)
            finally:
                self._loading = False
        # 同上：这个值可能是别人的显隐开关（例如「格式」）
        self._apply_visibility(emit=True)

    def specs(self):
        return list(self._specs)

    def extra_height(self):
        """本面板里"参数行之外"的附加块当前一共占多高（v0.9.5）。

        节点算总高时用：`file` 的预览行没选素材时是收起的，那一段就不该算。
        **显隐与行高都问句柄**（`row_shown` / `preview_height`），不猜：
        预览行高 v0.9.28 起随素材比例变（宽顶满节点内容宽），不再是常量。
        """
        h = 0.0
        for spec in self._specs:
            if spec.name in self._hidden:
                continue
            shown = True
            row_h = None
            hh = self._handles.get(spec.name) or {}
            probe = hh.get("row_shown")
            if callable(probe):
                shown = bool(probe())
            probe_h = hh.get("preview_height")
            if callable(probe_h):
                row_h = float(probe_h())
            h += row_extra_height(spec, shown, row_h)
        return h

    def _apply_visibility(self, emit=True):
        """按当前值重算"谁该显示"，藏起/放回对应的行（v0.9.16）。

        行容器一 `setVisible(False)` 就自动退出布局占位，所以不需要额外的
        占位逻辑；但**节点总高是我们自己算的**，必须告诉外面重算一次，
        否则行藏了、节点框还留着那块高度（用户报过预览行的同类问题）。

        `emit=False` 用于构造/批量回填：这时候外面还没准备好接信号，
        高度反正由 `rows_height()` 现算，没人接也不会错。
        """
        want_hidden = set()
        vals = self.values()
        for spec in self._specs:
            if not param_visible(spec, vals):
                want_hidden.add(spec.name)
        if want_hidden == self._hidden:
            return
        self._hidden = want_hidden
        for name, row in self._rows.items():
            # ⚠️ **无条件**设一次，不要用 `row.isVisible() != show` 去"省"这一次调用：
            # 面板还没显示出来时 `isVisible()` 恒为 False（它看的是整条祖先链），
            # 于是 `show=False` 也判成"没变化"→ 该藏的行根本没藏（实测踩到）。
            row.setVisible(name not in want_hidden)

        # ⚠️ **必须先把布局立刻重算一遍，再通知外面**（v0.9.16 实测踩到）。
        #
        # 刚 `setVisible(False)` 的行，此刻**还挂在布局的"最小高度"里**（Qt 把
        # 布局重算排成了延后事件）。外面收到 `layout_changed` 去 `resize()` 时
        # 就会被这个陈旧的最小高度顶住、**缩不下去** —— 现象是：该收的行确实收了、
        # 节点框也确实变矮了（高度是我们自己算的），但面板本身还是旧高度、
        # 行被摊开摆，**最后一行露到节点框外面**（用户报的 PNG 那张截图就是这个）。
        # `activate()` 让布局立即按新显隐重算，外面再 resize 就能缩到位。
        lay = self.layout()
        if lay is not None:
            lay.activate()

        if emit and not self._loading:
            self.layout_changed.emit()

    def _emit_change(self, name, value):
        if self._loading:
            return
        self.value_changed.emit(name, value)
        # 值可能决定别人的显隐（「格式」就是这样）→ 先更新显隐，再报布局变了
        self._apply_visibility()

    def _emit_layout_changed(self):
        """控件显隐变了 → 通知外面重算高度（`_loading` 期间不发）。"""
        if self._loading:
            return
        self.layout_changed.emit()
