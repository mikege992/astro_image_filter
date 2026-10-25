# -*- coding: utf-8 -*-
"""画布内嵌曲线编辑器 —— 给「曲线变换」节点用的一个参数控件。

一句话
------
它就是 Siril 曲线对话框的缩小版：一块 124px 高的画布上画「输入→输出」
曲线，左键空白处加锚点、拖动锚点、右键删锚点；下面一排按钮切 R/G/B
通道和复位。**整个编辑器只是一个参数**，值是一段 JSON 文本
（`{"R":[[x,y],...],"G":[...],"B":[...]}`）——存盘、传给节点、校验
全都按字符串走，不用给存盘层加新类型。

为什么自己画而不用 Qt 的现成控件
--------------------------------
Qt 没有曲线编辑器控件；第三方库要么重要么丑。这里要画的东西很简单
（几条折线 + 几个圆点），`QPainter` 几十行就够，还能完全跟着项目的
深色风格走（色值全部取自 `ui/theme.py`，不另写一份）。

交互口径（与 Siril 曲线对话框对齐）
----------------------------------
    左键点空白  在该处加一个锚点并进入拖动；
    左键拖锚点  移动它（x 被夹在两个邻居之间，曲线不会交叉）；
    右键点锚点  删掉它（至少留 2 个，低于 2 个不许删）；
    下排按钮    R / G / B 切当前编辑的通道；「复位」把当前通道拉回恒等线。
三通道曲线同时显示（当前通道画粗些），锚点只画当前通道的。
"""

import json

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QHBoxLayout, QPushButton, QSizePolicy,
                               QVBoxLayout, QWidget)

from ..ui import theme

#: 整行高（按钮 22 + 间距 4 + 画布 124）。param_widgets.row_height() 也读它，
#: 「算出来的高」与「摆出来的高」必须同一处定义。
CURVE_H = 150.0

_CHANNELS = ("R", "G", "B")

# 三通道曲线色。这是**数据色**（跟图本身是什么颜色对应），不是界面色，
# 所以不进 theme；全项目只有这一处定义。
_CHAN_COLOR = {"R": QColor("#e06464"), "G": QColor("#64c464"), "B": QColor("#6496f0")}

_PAD = 6            # 画布内边距（给 2px 边框留位，顺便让锚点不贴边）
_HIT = 10.0         # 命中锚点的像素半径
_XEPS = 0.002       # 拖动时 x 与邻居的最小间距（保持递增）


def _clamp01(v):
    return 0.0 if v < 0.0 else (1.0 if v > 1.0 else v)


def _dumps(curves):
    """锚点 → 紧凑 JSON 文本（三位小数，文件里不存一堆浮点噪声）。"""
    return json.dumps(
        {ch: [[round(x, 3), round(y, 3)] for x, y in curves[ch]] for ch in _CHANNELS},
        ensure_ascii=False, separators=(",", ":"))


def _loads(text):
    """JSON 文本 → `{"R": [...], "G": [...], "B": [...]}`。脏数据退回恒等线。"""
    out = {}
    try:
        data = json.loads(text) if isinstance(text, str) else {}
    except (TypeError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    for ch in _CHANNELS:
        pts = []
        raw = data.get(ch)
        if isinstance(raw, (list, tuple)):
            for a in raw:
                try:
                    pts.append([_clamp01(float(a[0])), _clamp01(float(a[1]))])
                except (TypeError, ValueError, IndexError):
                    continue
        pts.sort(key=lambda p: p[0])
        out[ch] = pts if len(pts) >= 2 else [[0.0, 0.0], [1.0, 1.0]]
    return out


class _CurveCanvas(QWidget):
    """真正干活的画布：画曲线 + 处理鼠标。"""

    def __init__(self, editor, parent=None):
        super().__init__(parent)
        self._ed = editor
        self._drag = None            # 正在拖的锚点下标（当前通道）
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Expanding)
        self.setToolTip("左键空白处加锚点 · 拖动锚点 · 右键删锚点（至少留 2 个）\n"
                        "下排按钮切换 R/G/B 通道，「复位」拉回恒等线")

    # ---- 坐标换算（画布像素 ↔ 曲线坐标） ---- #
    def _rect(self):
        return self.rect().adjusted(_PAD, _PAD, -_PAD, -_PAD)

    def _to_px(self, x, y):
        r = self._rect()
        return QPointF(r.left() + x * r.width(), r.bottom() - y * r.height())

    def _to_val(self, p):
        r = self._rect()
        if r.width() <= 0 or r.height() <= 0:
            return 0.0, 0.0
        return (_clamp01((p.x() - r.left()) / r.width()),
                _clamp01((r.bottom() - p.y()) / r.height()))

    # ---- 画 ---- #
    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        outer = QRectF(self.rect()).adjusted(0, 0, -1, -1)
        p.setPen(QPen(QColor(theme.PARAM_EDIT_BORDER), 1))
        p.setBrush(QColor(theme.PARAM_EDIT_BG))
        p.drawRoundedRect(outer, 4, 4)
        p.setClipRect(outer.adjusted(1, 1, -1, -1))

        curves = self._ed.curves()
        active = self._ed.active_channel()

        # 恒等参考线（虚线）
        p.setPen(QPen(QColor(theme.PARAM_DIM), 1, Qt.DashLine))
        p.drawLine(self._to_px(0.0, 0.0), self._to_px(1.0, 1.0))

        # 三通道曲线（当前通道画粗）
        for ch in _CHANNELS:
            pts = curves[ch]
            if len(pts) < 2:
                continue
            path = QPainterPath()
            path.moveTo(self._to_px(pts[0][0], pts[0][1]))
            for x, y in pts[1:]:
                path.lineTo(self._to_px(x, y))
            p.setPen(QPen(_CHAN_COLOR[ch], 2 if ch == active else 1))
            p.drawPath(path)

        # 锚点只画当前通道的
        p.setPen(QPen(QColor(theme.WHITE), 1))
        p.setBrush(QColor(theme.ACCENT))
        for x, y in curves[active]:
            c = self._to_px(x, y)
            p.drawEllipse(c, 3.2, 3.2)
        p.end()

    # ---- 鼠标 ---- #
    def _nearest(self, pos):
        """当前通道里离 pos 最近的锚点下标；没有够近的返回 None。"""
        pts = self._ed.curves()[self._ed.active_channel()]
        best, best_d = None, _HIT
        for i, (x, y) in enumerate(pts):
            c = self._to_px(x, y)
            d = (QPointF(c.x() - pos.x(), c.y() - pos.y())).manhattanLength()
            if d < best_d:
                best, best_d = i, d
        return best

    def mousePressEvent(self, ev):
        if ev.button() == Qt.LeftButton:
            idx = self._nearest(ev.position())
            if idx is None:
                # 空白处：加一个锚点并立刻进入拖动
                x, y = self._to_val(ev.position())
                pts = self._ed.curves()[self._ed.active_channel()]
                new = [x, y]
                pts.append(new)
                pts.sort(key=lambda p: p[0])
                self._drag = pts.index(new)
                self.update()
                self._ed.emit_changed()
            else:
                self._drag = idx
        elif ev.button() == Qt.RightButton:
            idx = self._nearest(ev.position())
            if idx is not None:
                pts = self._ed.curves()[self._ed.active_channel()]
                if len(pts) > 2:            # 至少留 2 个，否则曲线没形状
                    del pts[idx]
                    self._drag = None
                    self.update()
                    self._ed.emit_changed()

    def mouseMoveEvent(self, ev):
        if self._drag is None:
            return
        x, y = self._to_val(ev.position())
        pts = self._ed.curves()[self._ed.active_channel()]
        i = self._drag
        if not (0 <= i < len(pts)):
            return
        # x 夹在两个邻居之间：曲线不允许交叉，也就不允许换序
        lo = pts[i - 1][0] + _XEPS if i > 0 else 0.0
        hi = pts[i + 1][0] - _XEPS if i < len(pts) - 1 else 1.0
        if hi < lo:
            hi = lo
        pts[i] = [min(max(x, lo), hi), y]
        self.update()
        self._ed.emit_changed()

    def mouseReleaseEvent(self, ev):
        if self._drag is not None:
            self._drag = None
            self._ed.emit_changed()


class CurveEditor(QWidget):
    """曲线编辑器容器（按钮排 + 画布）。对外的值就是 JSON 文本。"""

    value_changed = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._curves = _loads("")
        self._active = "R"

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)

        row = QWidget(self)
        rl = QHBoxLayout(row)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(4)
        self._btns = {}
        for ch in _CHANNELS:
            b = QPushButton(ch, row)
            b.setObjectName("paramCurveChan")
            b.setCheckable(True)
            b.setFixedSize(30, 22)
            b.clicked.connect(lambda _c=False, c=ch: self.set_active(c))
            self._btns[ch] = b
            rl.addWidget(b)
        rst = QPushButton("复位", row)
        rst.setObjectName("paramCurveChan")
        rst.setFixedSize(40, 22)
        rst.clicked.connect(self._reset_active)
        rl.addWidget(rst)
        rl.addStretch(1)

        self._canvas = _CurveCanvas(self, self)
        lay.addWidget(row)
        lay.addWidget(self._canvas, 1)

        self.setFixedHeight(int(CURVE_H))
        # 宽度由节点框决定，内容不许把节点撑破（与其它参数控件同口径）
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self._sync_buttons()

    # ---- 内部状态 ---- #
    def curves(self):
        return self._curves

    def active_channel(self):
        return self._active

    def set_active(self, ch):
        if ch in _CHANNELS and ch != self._active:
            self._active = ch
            self._sync_buttons()
            self._canvas.update()

    def _reset_active(self):
        self._curves[self._active] = [[0.0, 0.0], [1.0, 1.0]]
        self._canvas.update()
        self.emit_changed()

    def _sync_buttons(self):
        for ch, b in self._btns.items():
            b.setChecked(ch == self._active)

    # ---- 对外值 ---- #
    def get(self):
        return _dumps(self._curves)

    def set_text(self, text):
        self._curves = _loads(text)
        self._canvas.update()

    def emit_changed(self):
        self.value_changed.emit(self.get())
