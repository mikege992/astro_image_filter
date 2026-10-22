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
- **拉伸算法不再自己实现**：`stretch_to_8bit()` 转调主程序引擎的
  `astro_stack.stretch_to_8bit()`（v0.9.26 起），本文件的 `_stretch_simple()`
  只作引擎不可用时的兜底。

修订记录
--------
v0.9.26  2026-10-12  按用户反馈「加载 FITS 节点预览失败，显示成噪声」：
    ① `stretch_to_8bit()` 改为**复用主程序引擎**的 `astro_stack.stretch_to_8bit()`
      （0.5% / 99.6% / asinh 2.5，与 `project_lib_qt/cover.py` 同口径）——
      原实现的黑点取 0.15% 分位、对天文线性数据几乎等于按最暗最亮硬拉，
      结果就是一片噪声；
    ② 引擎那份只吃 3 维数组（2D 会在 `x[:, :, 0]` 越界），这里统一升维再降回；
    ③ 原实现保留为 `_stretch_simple()`，引擎 import 不到时自动降级，界面不白屏。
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

# 降级兜底（引擎不可用时）的裁剪比例：掐掉最暗 / 最亮的极小部分
BLACK_CLIP = 0.15     # 掐掉最暗的 15%
WHITE_CLIP = 0.02     # 掐掉最亮的 2%

# 自动拉伸参数：**与主程序同一口径**（见 `stretch_to_8bit` 的说明）。
# 取值来源 `project_lib_qt/cover.py`（项目封面渲染单帧 FITS 的那一处调用）。
LO_PCT = 0.5          # 黑点：0.5% 分位
HI_PCT = 99.6         # 白点：99.6% 分位
ASINH_K = 2.5         # asinh 强度

CORNER = 4.0


def engine_stretch():
    """取主程序引擎的自动拉伸函数；取不到返回 None。

    **这是全项目自动拉伸的唯一真出处** —— `H:\\astro_image_filter\\astro_stack.py`
    第 2172 行的 `stretch_to_8bit(hwc, lo_pct, hi_pct, asinh_k, neutralize, gain,
    lo_mode, lo_sigma)`。主程序的堆栈页预览、项目封面渲染都调它。

    为什么在这里再包一层而不是直接 import：画布模块要能**独立运行**
    （`python canvas_module/main.py`，见 main.py 的 sys.path 补丁），
    而引擎依赖 numpy / opencv，裁剪部署或依赖缺失时不许把界面拖下水——
    取不到就让 `stretch_to_8bit()` 退回本文件里的简化实现。
    """
    try:
        import astro_stack as astack
        return astack.stretch_to_8bit
    except Exception:                               # noqa: BLE001
        return None


def _stretch_simple(a):
    """本文件原有的简化实现（引擎不可用时的降级路径）。

    分位数掐两端（0.15% / 99.98%）→ 线性归一 → gamma 1/2.2。
    ⚠️ 这套参数对天文线性数据**几乎等于按 min/max 拉开**（0.15% 分位已经
    贴着最暗端），预览会显示成一片噪声——正是 v0.9.26 要修的问题，
    只作为兜底保留，正常路径不走它。
    """
    flat = a.reshape(-1)
    if not np.all(np.isfinite(flat)):
        flat = flat[np.isfinite(flat)]
        if flat.size == 0:
            return np.zeros_like(a, dtype=np.uint8)

    lo = float(np.percentile(flat, BLACK_CLIP * 100.0))
    hi = float(np.percentile(flat, 100.0 - WHITE_CLIP * 100.0))
    if hi <= lo:
        hi = lo + 1.0

    x = (a - lo) / (hi - lo)
    np.clip(x, 0.0, 1.0, out=x)
    x = np.power(x, 1.0 / 2.2)
    return (x * 255.0 + 0.5).astype(np.uint8)


def stretch_with(arr, lo_pct=LO_PCT, hi_pct=HI_PCT, gamma=ASINH_K):
    """按**指定**黑点 / 高光点 / 后拉伸强度做自动拉伸（0~255，uint8）。

    v0.9.33 从 `stretch_to_8bit()` 里拆出来的：预览节点要能调这三个数，
    而固定口径那一份仍要有人用（缩略图、加载节点首帧），所以参数化版本
    单独成函数，`stretch_to_8bit()` 变成"用默认值调它"。

    三个参数的口径与主程序完全一致（`astro_stack.stretch_to_8bit`）：
    `lo_pct` / `hi_pct` 是**分位数百分数**（0~100），`gamma` 是 asinh 强度。
    引擎那份只吃 3 维数组，2 维在这里升维、出来再降回。
    """
    a = np.asarray(arr, dtype=np.float32)
    if a.size == 0:
        return np.zeros_like(a, dtype=np.uint8)
    try:
        lo = float(lo_pct)
        hi = float(hi_pct)
        g = float(gamma)
    except (TypeError, ValueError):
        lo, hi, g = LO_PCT, HI_PCT, ASINH_K
    # 高光点必须大于黑点，否则分位区间为空 → 引擎会拉出全白/全黑
    if hi <= lo + 0.01:
        hi = min(100.0, lo + 0.01)

    fn = engine_stretch()
    if fn is not None:
        try:
            return fn(a if a.ndim == 3 else a[:, :, None], lo, hi, g)
        except Exception:                           # noqa: BLE001
            pass        # 引擎报错（数据异常 / 版本不符）→ 退回简化实现
    return _stretch_simple(a)


def stretch_to_8bit(arr):
    """把任意范围的图像数组**自动拉伸**到 0~255（uint8）。

    v0.9.26 起**复用主程序引擎的实现**（`astro_stack.stretch_to_8bit`），
    参数取默认的 0.5% / 99.6% / asinh 2.5（见 `stretch_with`）。
    """
    return stretch_with(arr, LO_PCT, HI_PCT, ASINH_K)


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
