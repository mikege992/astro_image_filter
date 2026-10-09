# -*- coding: utf-8 -*-
"""放大查看对话框 —— 点「放大」按钮时弹出的大图窗口。

职责（只做一件事）
------------------
把一张图**尽量大地**铺在一个独立窗口里给用户看，其余什么都不做：
不改图、不存图、不参与流程。看完关掉，流程继续。

为什么单独做一个文件
--------------------
节点里的预览格只有几十像素宽，是"知道有这张图"用的；真正要看清细节
（星点形状、拖线、对焦）必须放大。这个窗口就是那个"看清"的地方。

为什么不用 `QDialog` 而是 `QWidget` + 手动置顶
---------------------------------------------
本模块是**独立运行**的（不接入主程序时也有自己的窗口），用 `QDialog`
在无父窗口时会自己变成顶层窗口、行为跟 `QWidget` 一样；
而 `QDialog` 默认的浅色标题栏/圆角在深色主题下很突兀。
用 `QWidget` + `Qt.Window` 标志，配色完全由我们自己写死，最可控。

深色约定（与画布模块一致）
--------------------------
    BG      #1e1e1e   窗口底
    BAR     #2a2a2a   底部信息条
    BORDER  #454545   图框
"""

import os

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QWidget

BG = QColor("#1e1e1e")
BAR = QColor("#2a2a2a")
BORDER = QColor("#454545")
DIM = QColor("#a0a0a0")
TEXT = QColor("#e8e8e8")

BAR_H = 26.0            # 底部信息条高度
PAD = 8.0               # 图与窗口边缘的留白

# 窗口默认大小与最小大小（用户拖不到看不见的程度）
DEFAULT_W = 760
DEFAULT_H = 620
MIN_W = 360
MIN_H = 300


class ImageDialog(QWidget):
    """一个大图查看窗口：等比铺满 + 底部信息条 + Esc 关闭。

    用法::

        dlg = ImageDialog(pixmap, title="Light_0001.fit", caption="第 1 帧 / 共 1049 帧")
        dlg.show()          # 非模态：用户可以同时看画布
    """

    def __init__(self, pixmap, title="", caption="", parent=None):
        super().__init__(parent)
        self._src = None
        self._title = str(title or "")
        self._caption = str(caption or "")

        self.setWindowTitle(self._title or "放大查看")
        self.setWindowFlags(Qt.Window)
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet("QWidget#imageDialog { background: #1e1e1e; }")
        self.setObjectName("imageDialog")
        self.resize(DEFAULT_W, DEFAULT_H)
        self.setMinimumSize(MIN_W, MIN_H)

        self.set_image(pixmap)

    # ---------------- 对外 ---------------- #
    def set_image(self, pixmap):
        """换一张图（窗口已开时也能换）。"""
        if pixmap is None or (hasattr(pixmap, "isNull") and pixmap.isNull()):
            self._src = None
        else:
            self._src = QPixmap(pixmap)
        self.update()

    def set_title(self, text):
        self._title = str(text or "")
        self.setWindowTitle(self._title or "放大查看")
        self.update()

    def set_caption(self, text):
        self._caption = str(text or "")
        self.update()

    def has_image(self):
        return self._src is not None and not self._src.isNull()

    # ---------------- 交互 ---------------- #
    def keyPressEvent(self, event):
        """Esc 关窗（看图时手不离键盘，别逼用户去点关闭按钮）。"""
        if event.key() == Qt.Key_Escape:
            self.close()
            return
        super().keyPressEvent(event)

    def mouseDoubleClickEvent(self, event):
        """双击铺满 / 还原 —— 看图时的常用手势。"""
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()

    # ---------------- 绘制 ---------------- #
    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)

        w = float(self.width())
        h = float(self.height())
        img_r = QRectF(0.0, 0.0, w, h - BAR_H)

        # 图框底 + 边（图没铺满时能看到边界，不至于"图在哪"都找不着）
        p.setPen(QPen(BORDER, 1.0))
        p.setBrush(QColor("#141414"))
        p.drawRect(img_r.adjusted(0.5, 0.5, -0.5, -0.5))

        if self._src is None:
            p.setPen(QPen(DIM))
            p.drawText(img_r, Qt.AlignCenter, "（没有可显示的图像）")
        else:
            # 等比缩放铺满可视区（不放大超过原尺寸：放大了只会更糊，
            # "看清细节"靠的是把大图缩小到窗口，不是把小图吹大）。
            avail_w = max(1, int(img_r.width() - PAD * 2))
            avail_h = max(1, int(img_r.height() - PAD * 2))
            scaled = self._src.scaled(avail_w, avail_h,
                                      Qt.KeepAspectRatio,
                                      Qt.SmoothTransformation)
            x = img_r.x() + (img_r.width() - scaled.width()) / 2.0
            y = img_r.y() + (img_r.height() - scaled.height()) / 2.0
            p.drawPixmap(QPointF(x, y), scaled)

        # ---- 底部信息条 ----
        bar = QRectF(0.0, h - BAR_H, w, BAR_H)
        p.setPen(Qt.NoPen)
        p.setBrush(BAR)
        p.drawRect(bar)

        p.setPen(QPen(TEXT))
        f = p.font()
        f.setPointSizeF(8.5)
        p.setFont(f)
        left = self._caption
        # 标题只在 caption 里没有它的时候才拼上去——否则文件名会出现两遍
        # （调用方常把文件名同时放进 caption 与 title，实测就撞了）。
        if self._title and self._title not in left:
            left = ("%s ｜ %s" % (left, self._title)
                    if left else self._title)
        # 尺寸信息（"原图 WxH"）对天文用户有用：判断有没有被裁过
        if self._src is not None:
            left = "%s ｜ %d×%d" % (left, self._src.width(), self._src.height())
        p.drawText(bar.adjusted(10.0, 0.0, -10.0, 0.0),
                   Qt.AlignLeft | Qt.AlignVCenter, left)

        p.setPen(QPen(DIM))
        p.drawText(bar.adjusted(10.0, 0.0, -10.0, 0.0),
                   Qt.AlignRight | Qt.AlignVCenter,
                   "双击铺满 · Esc 关闭")
        p.end()


def show_image(pixmap, title="", caption="", parent=None):
    """便捷入口：开一个独立的放大窗口并返回它（**非模态**）。

    为什么非模态：用户看完大图往往还要继续在画布上操作，
    模态窗口会把画布挡住，必须关掉才能干活——很烦。
    返回对象由调用方持有（不持有的话窗口会立刻被垃圾回收、一闪而过）。
    """
    dlg = ImageDialog(pixmap, title=title, caption=caption, parent=parent)
    dlg.show()
    dlg.raise_()
    dlg.activateWindow()
    return dlg


def frame_caption(index, total, path=""):
    """拼一段"第 N 帧 / 共 M 帧 · 文件名"的说明（各处口径一致）。"""
    total = int(total or 0)
    if total <= 1:
        head = "单帧"
    else:
        head = "第 %d 帧 / 共 %d 帧" % (int(index or 1), total)
    name = os.path.basename(str(path or ""))
    return "%s ｜ %s" % (head, name) if name else head
