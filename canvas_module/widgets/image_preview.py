# -*- coding: utf-8 -*-
"""图像预览控件 —— 把缩略图"拉伸到看得清"再画出来。

职责（只做一件事）
------------------
给定一张原始缩略图（可能是线性数据，肉眼看几乎全黑），
把它**自动拉伸**到 0~255 的可视范围，然后按控件大小等比缩放居中画出来。
**它不负责生成图**（那是 `data/thumbnail_cache.py`）**也不负责缓存**。

为什么必须"自动拉伸"
--------------------
天文图像的原始数据是**线性的**，而我们眼睛感觉是**对数的**。一张深空照片的
亮度直方图极度偏暗——像素值大多挤在 0~2000（16 位满量程 65535），
直接按原值显示就是全黑。所有天文软件（Siril / PixInsight / ASIAIR）都会先做
一次自动拉伸（STF：Screen Transfer Function）才给用户看。
所以这不是"美化"，是**让图能被看见的必要步骤**。

为什么把"拉伸"和"显示"放一个控件里
----------------------------------
两者都只服务于"看得见"这一个目标，拆开反而要来回传数据。将来如果要做
用户可调的拉伸（曲线编辑器），再在这个控件上加一个"拉伸参数"入口即可，
不必拆文件。

与其它文件的关系
----------------
- 由 `graphics/node_item.py` 在展开态挂到缩略图区位置；
- 数据来自 `data/thumbnail_cache.get_thumbnail()`；
- 阶段七做直方图时，本控件的 `_stretch_to_8bit()` 逻辑会被 `widgets/histogram_widget.py`
  复用（届时抽成共享函数，现在只有一处用，不提前抽象）。
"""

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QWidget

# 边框与底色（与 node_item 的缩略图区配色一致）
BG = QColor("#252525")
BORDER = QColor("#454545")
DIM = QColor("#6a6a6a")
ACCENT = QColor("#4a9eff")

# 自动拉伸的裁剪比例（忽略最暗 / 最亮的极小部分，避免孤立噪点把对比度吃掉）
BLACK_CLIP = 0.15     # 掐掉最暗的 15%
WHITE_CLIP = 0.02     # 掐掉最亮的 2%

CORNER = 4.0


def stretch_to_8bit(arr):
    """把任意范围的灰度数组**自动拉伸**到 0~255（uint8）。

    算法（等价于 Siril 的 autostretch 思路，但简化）：
        1. 先掐掉两端的小比例极值（BLACK_CLIP / WHITE_CLIP 分位数），
           否则一个坏点就能把整张图压成灰；
        2. 用剩下的范围做线性归一；
        3. 开一次 gamma（1/2.2）—— 因为屏幕是 sRGB，
           线性数据直接显示会偏暗，这一步把中间调提亮到视觉正确。

    输入可以是 2D（灰度）或 3D（H,W,3）。返回同形状的 uint8。
    """
    a = np.asarray(arr, dtype=np.float32)
    if a.size == 0:
        return np.zeros_like(a, dtype=np.uint8)

    # 按分位数定黑白点（用 ravel 提速；NaN 先剔除）
    flat = a.reshape(-1)
    if not np.all(np.isfinite(flat)):
        flat = flat[np.isfinite(flat)]
        if flat.size == 0:
            return np.zeros_like(a, dtype=np.uint8)

    lo = float(np.percentile(flat, BLACK_CLIP * 100.0))
    hi = float(np.percentile(flat, 100.0 - WHITE_CLIP * 100.0))
    if hi <= lo:
        # 整张图一个亮度（比如纯黑 / 纯白）——直接给中灰，别除零
        hi = lo + 1.0

    x = (a - lo) / (hi - lo)
    np.clip(x, 0.0, 1.0, out=x)
    # gamma 1/2.2
    x = np.power(x, 1.0 / 2.2)
    return (x * 255.0 + 0.5).astype(np.uint8)


def qimage_from_array(arr):
    """numpy 灰度/RGB 数组 → QImage（**带拷贝**，否则数组回收后图会花）。"""
    a = np.ascontiguousarray(arr)
    if a.ndim == 2:
        h, w = a.shape
        qi = QImage(a.data, w, h, w, QImage.Format_Grayscale8)
    else:
        h, w, ch = a.shape
        if ch == 4:
            qi = QImage(a.data, w, h, w * 4, QImage.Format_RGBA8888)
        else:
            qi = QImage(a.data, w, h, w * 3, QImage.Format_RGB888)
    return qi.copy()


class ImagePreview(QWidget):
    """缩略图显示控件：自动拉伸 + 等比居中缩放。

    用法：
        pv = ImagePreview()
        pv.set_pixmap(thumb_pixmap)      # 原始缩略图（可以很暗）
        pv.set_caption("预览")            # 可选角标
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self._src = None          # 原始 QPixmap（未拉伸）
        self._shown = None        # 拉伸后 + 已缩放好的 QPixmap（缓存，避免每帧重算）
        self._caption = ""
        self._stretch = True      # 是否启用自动拉伸
        self._shown_for = None    # (控件宽, 控件高) —— 尺寸变了才重新缩放
        self.setMinimumHeight(60)
        self.setAttribute(Qt.WA_OpaquePaintEvent, False)

    # ---------------- 对外 ---------------- #
    def set_pixmap(self, pixmap, auto_stretch=True):
        """设置原始缩略图。会做自动拉伸（除非 auto_stretch=False）。"""
        self._stretch = bool(auto_stretch)
        if pixmap is None or (hasattr(pixmap, "isNull") and pixmap.isNull()):
            self._src = None
            self._shown = None
        else:
            self._src = QPixmap(pixmap)
            self._shown = self._prepare(self._src)
        self._shown_for = None      # 强制下次重算缩放
        self.update()

    def pixmap(self):
        """取当前原始图（未拉伸）。"""
        return self._src

    def set_caption(self, text):
        """左下角小字（如"未处理" / "已拉伸"）。"""
        self._caption = str(text or "")
        self.update()

    def has_image(self):
        return self._src is not None and not self._src.isNull()

    # ---------------- 拉伸 / 缩放 ---------------- #
    def _prepare(self, pix):
        """QPixmap → numpy → 自动拉伸 → QPixmap。"""
        if not self._stretch:
            return pix
        try:
            img = pix.toImage().convertToFormat(QImage.Format_RGB888)
            w, h = img.width(), img.height()
            if w <= 0 or h <= 0:
                return pix
            ptr = img.constBits()
            # Qt6 的 constBits 返回 memoryview，直接喂 numpy 需要指定行距
            arr = np.frombuffer(ptr, dtype=np.uint8, count=h * img.bytesPerLine())
            arr = arr.reshape(h, img.bytesPerLine())[:, :w * 3].reshape(h, w, 3)
            out = stretch_to_8bit(arr)
            return QPixmap.fromImage(qimage_from_array(out))
        except Exception:
            # 拉伸失败就退回原图——宁可暗一点，也不能白屏
            return pix

    def _scaled(self):
        """按当前控件尺寸等比缩放（缓存在 `_shown`）。"""
        if self._src is None:
            return None
        # 先把拉伸结果算出来（`_shown` 此时是拉伸后的原尺寸图）
        base = self._shown if self._shown is not None else self._src
        w = max(1, self.width())
        h = max(1, self.height())
        if self._shown_for == (w, h) and getattr(self, "_scaled_cache", None) is not None:
            return self._scaled_cache
        s = base.scaled(w, h, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        self._scaled_cache = s
        self._shown_for = (w, h)
        return s

    # ---------------- 绘制 ---------------- #
    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        r = QRectF(0.0, 0.0, float(self.width()), float(self.height()))

        # 底 + 边框（圆角，与节点里的缩略图区一致）
        p.setPen(QPen(BORDER, 1.0))
        p.setBrush(BG)
        p.drawRoundedRect(r.adjusted(0.5, 0.5, -0.5, -0.5), CORNER, CORNER)

        if self._src is None:
            p.setPen(QPen(DIM))
            p.drawText(r, Qt.AlignCenter, "（无预览）")
        else:
            scaled = self._scaled()
            if scaled is not None and not scaled.isNull():
                x = (self.width() - scaled.width()) / 2.0
                y = (self.height() - scaled.height()) / 2.0
                p.drawPixmap(QPointF(x, y), scaled)

        # 角标
        if self._caption:
            p.setPen(QPen(DIM))
            f = p.font()
            f.setPointSizeF(7.5)
            p.setFont(f)
            p.drawText(r.adjusted(6.0, 0.0, -6.0, -4.0),
                       Qt.AlignLeft | Qt.AlignBottom, self._caption)
        p.end()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._shown_for = None      # 尺寸变了，重算缩放
        self.update()
