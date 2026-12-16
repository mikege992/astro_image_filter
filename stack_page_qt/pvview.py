# -*- coding: utf-8 -*-
"""stack_page_qt.pvview —— 预览画布（PvView）：缩放、平移与绘制。

（自原单文件 `stack_page_qt.py` 拆分而来；对外接口由包 `__init__` 再导出。）
"""
from i18n import t  # i18n
from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QSizePolicy, QWidget
from qfluentwidgets import isDarkTheme

from .utils import pil_to_pixmap


class PvView(QWidget):
    """成品/单帧预览：适配窗口居中显示，滚轮缩放、拖拽平移（不写盘）。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._pix = None
        self._pil = None            # v3.0.8：保留原始 PIL 供高质量重采样
        self._sc_pix = None         # v3.0.8：降采样结果缓存
        self._sc_key = None
        self._zoom = 1.0
        self._off_x = 0
        self._off_y = 0
        self._drag = None
        self.hint = t("堆栈完成后在此预览（滚轮缩放 / 拖拽平移）")
        self.setMinimumSize(240, 180)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMouseTracking(True)

    # ---- 数据 ---- #
    def set_pil(self, pil, reset_view=False):
        try:
            self._pix = pil_to_pixmap(pil)
        except Exception:
            self._pix = None
        self._pil = pil
        self._sc_pix = None         # 换图即作废缓存
        self._sc_key = None
        if reset_view:
            self._zoom = 1.0
            self._off_x = 0
            self._off_y = 0
        self.update()

    def clear(self, hint=None):
        self._pix = None
        self._pil = None
        self._sc_pix = None
        self._sc_key = None
        if hint is not None:
            self.hint = hint
        self._zoom = 1.0
        self._off_x = 0
        self._off_y = 0
        self.update()

    def has_image(self):
        return self._pix is not None

    def zoom_to(self, factor):
        self._zoom = max(0.05, min(12.0, float(factor)))
        self.update()

    def zoom_by(self, ratio):
        self.zoom_to(self._zoom * ratio)

    def fit(self):
        self._zoom = 1.0
        self._off_x = 0
        self._off_y = 0
        self.update()

    @property
    def zoom(self):
        return self._zoom

    # ---- 绘制 ---- #
    def _display_pix(self, nw, nh):
        """按目标尺寸取出用于绘制的 QPixmap（v3.0.8：修摩尔纹）。

        原先直接把整幅 QPixmap 交给 QPainter 缩到显示尺寸——Qt 的
        SmoothPixmapTransform 是双线性，把 4K 帧压到几百像素宽时相当于欠采样，
        星点密集区会出现摩尔纹 / 锯齿。这里在缩小显示时改由 PIL 用 LANCZOS
        （带 reducing_gap 预降采样）先算出目标尺寸的图，再做 1:1 绘制；
        放大显示（nw 不小于原宽）仍走原路径，避免无谓的重采样开销。
        """
        src = self._pil
        if src is None or nw >= int(src.size[0]):
            return self._pix
        key = (nw, nh)
        if self._sc_key == key and self._sc_pix is not None:
            return self._sc_pix
        try:
            resample = getattr(getattr(Image, "Resampling", Image), "LANCZOS")
        except Exception:
            resample = getattr(Image, "LANCZOS", getattr(Image, "BICUBIC", 3))
        try:
            small = src.resize((nw, nh), resample, reducing_gap=3.0)
        except TypeError:                 # 老版本 Pillow 无 reducing_gap 参数
            small = src.resize((nw, nh), resample)
        try:
            pix = pil_to_pixmap(small)
        except Exception:
            return self._pix
        self._sc_key = key
        self._sc_pix = pix
        return pix

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#00000000"))
        w, h = self.width(), self.height()
        if self._pix is None or self._pix.isNull():
            p.setPen(QColor("#7d9cc9" if isDarkTheme() else "#5f7ea8"))
            p.drawText(self.rect(), Qt.AlignCenter | Qt.TextWordWrap, self.hint)
            p.end()
            return
        base = min(max(80, w - 12) / self._pix.width(),
                   max(80, h - 12) / self._pix.height())
        z = base * self._zoom
        nw = max(1, int(self._pix.width() * z))
        nh = max(1, int(self._pix.height() * z))
        cx = (w - nw) // 2 + self._off_x
        cy = (h - nh) // 2 + self._off_y
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        p.drawPixmap(cx, cy, self._display_pix(nw, nh))
        p.end()

    # ---- 交互 ---- #
    def wheelEvent(self, ev):
        d = ev.angleDelta().y()
        if d:
            self.zoom_by(1.15 if d > 0 else 1 / 1.15)
        ev.accept()

    def mousePressEvent(self, ev):
        if ev.button() == Qt.LeftButton:
            self._drag = (ev.position().x(), ev.position().y(),
                          self._off_x, self._off_y)
            self.setCursor(Qt.ClosedHandCursor)

    def mouseMoveEvent(self, ev):
        if self._drag is not None:
            x0, y0, ox, oy = self._drag
            self._off_x = ox + int(ev.position().x() - x0)
            self._off_y = oy + int(ev.position().y() - y0)
            self.update()

    def mouseReleaseEvent(self, _ev):
        self._drag = None
        self.unsetCursor()
