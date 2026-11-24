# -*- coding: utf-8 -*-
"""星图贴图：把项目成品原图缩成「够贴图用的高清版」，缓存到本机。

为什么不把原图直接指给网页：成品原图中位 20MB、最大 621MB，一次贴二十几张
会把浏览器内核的内存打满。这里由 Qt 解码时按长边 TILE_MAX_EDGE 缩下来，
存成 JPEG（约 200KB）之后每次只读这张小图。

缓存键带源文件大小 + 修改时间：原图重出一版自动换新；没动过的项目第二次
进入星图页直接命中，不再解码。原图拿不到（路径失效、本身是 FITS）就返回
空串，由调用方退回 480×640 封面缩略图。
"""

import hashlib
import os
from urllib.parse import quote

from PySide6.QtCore import QObject, QRunnable, QSize, Qt, QThreadPool, Signal
from PySide6.QtGui import QImage, QImageReader

import project_model as pm

TILE_MAX_EDGE = 1600       # 贴图长边。22° 视场下每张约 250px，放大到 3° 也不糊
TILE_QUALITY = 88
TILE_VERSION = 1           # 改了缩放口径 / 画质就 +1，旧缓存自动作废

# 网页显示得了的格式
_BITMAP_EXT = (".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp")
# 堆栈成品：走引擎的读帧链路转位图（与项目封面同一口径）
_FITS_EXT = (".fits", ".fit", ".fts")


def file_url(path):
    """本地路径 → 网页可读的 file:// URL。"""
    try:
        return "file:///" + quote(os.path.abspath(path).replace("\\", "/"))
    except Exception:
        return ""


def cache_dir():
    d = os.path.join(pm.config_dir(), "skymap_covers")
    try:
        os.makedirs(d, exist_ok=True)
    except OSError:
        return ""
    return d if os.path.isdir(d) else ""


def source_of(proj):
    """成品原图：先用户手选的那张，再输出目录里最新的成片（与项目封面同一口径）。"""
    try:
        path, _origin = pm.auto_cover(proj)
    except Exception:
        return ""
    path = str(path or "").strip()
    if not path or not os.path.isfile(path):
        return ""
    if os.path.splitext(path)[1].lower() not in _BITMAP_EXT + _FITS_EXT:
        return ""
    return path


def _cache_file(src, folder):
    try:
        st = os.stat(src)
        raw = "%s|%d|%d|%d|%d" % (src, st.st_size, int(st.st_mtime),
                                  TILE_MAX_EDGE, TILE_VERSION)
    except OSError:
        return ""
    h = hashlib.sha1(raw.encode("utf-8", "replace")).hexdigest()[:16]
    return os.path.join(folder, h + ".jpg")


def _shrink(img):
    if max(img.width(), img.height()) <= TILE_MAX_EDGE:
        return img
    return img.scaled(QSize(TILE_MAX_EDGE, TILE_MAX_EDGE), Qt.KeepAspectRatio,
                      Qt.SmoothTransformation)


def _read_bitmap(src):
    """先走 Qt；Qt 读不了（高位深 / 压缩 TIFF）再交给 Pillow。"""
    img = _qt_bitmap(src)
    if img is not None:
        return img
    return _pil_bitmap(src)


def _qt_bitmap(src):
    """按需缩放解码。

    TIFF 这类插件不支持缩放读（实测 9876×5496 的 TIFF 带 scaledSize 直接报错），
    所以失败时退回整图解码再自己缩 —— 慢一点，但能出图。
    """
    rd = QImageReader(src)
    try:
        rd.setAutoTransform(True)          # 手机 / 相机拍的带 EXIF 方向
        sz = rd.size()
        if not sz.isValid() or sz.width() <= 0 or sz.height() <= 0:
            return None
        big = max(sz.width(), sz.height()) > TILE_MAX_EDGE
        if big:
            rd.setScaledSize(sz.scaled(QSize(TILE_MAX_EDGE, TILE_MAX_EDGE),
                                       Qt.KeepAspectRatio))
        img = rd.read()
    except Exception:
        return None
    if not img.isNull():
        return img
    if not big:
        return None
    try:
        rd2 = QImageReader(src)
        rd2.setAutoTransform(True)
        img = rd2.read()
    except Exception:
        return None
    return None if img.isNull() else _shrink(img)


def _pil_bitmap(src):
    """Pillow 兜底：Qt 的 TIFF 插件读不了高位深 / 浮点 TIF（实测报
    `Unable to read image data`），Pillow 能读，按分位数拉到 8bit 再缩。"""
    try:
        import astro_stack as astack
        import numpy as np
        from PIL import Image
        Image.MAX_IMAGE_PIXELS = None
        with Image.open(src) as im:
            im.load()
            if im.mode in ("RGB", "L", "P", "CMYK"):
                rgb = im.convert("RGB")
                q = QImage(rgb.tobytes(), rgb.width, rgb.height, 3 * rgb.width,
                           QImage.Format_RGB888).copy()
                return _shrink(q)
            a = np.asarray(im, dtype=np.float32)      # 16bit / float32 TIF
            if a.ndim == 2:
                a = np.repeat(a[:, :, None], 3, axis=2)
            elif a.shape[2] > 3:
                a = a[:, :, :3]
            img8 = astack.stretch_to_8bit(a, 0.5, 99.6, 2.5)
            hh, ww = img8.shape[:2]
            q = QImage(bytes(np.ascontiguousarray(img8).data), ww, hh, 3 * ww,
                       QImage.Format_RGB888).copy()
            return _shrink(q)
    except Exception:
        return None


def _fits_image(path):
    """堆栈成品 FITS → QImage。

    与项目封面走同一条读帧链路（去马赛克 + 百分位/asinh 拉伸），所以 Bayer 原始
    成品也能出图、颜色与缩略图一致。引擎只调用不修改。
    """
    import numpy as np
    import astro_stack as astack
    hwc, _layout = astack.read_frame_hwc(path, {"debayer": True, "bayer_pattern": "auto"})
    img8 = astack.stretch_to_8bit(hwc, 0.5, 99.6, 2.5)
    if img8.ndim == 2:                     # 灰度转 RGB
        img8 = np.repeat(img8[:, :, None], 3, axis=2)
    hh, ww = img8.shape[:2]
    return QImage(bytes(np.ascontiguousarray(img8).data), ww, hh, 3 * ww,
                  QImage.Format_RGB888).copy()      # copy 脱离 numpy 缓冲区


def build(src, out):
    """把原图缩到长边 TILE_MAX_EDGE 存 JPEG。成功返回 True。"""
    ext = os.path.splitext(src)[1].lower()
    if ext in _FITS_EXT:
        try:
            img = _fits_image(src)
        except Exception:
            return False
        if img.isNull():
            return False
        img = _shrink(img)
    else:
        img = _read_bitmap(src)
        if img is None:
            return False
    tmp = out + ".tmp"
    try:
        if not img.save(tmp, "JPG", TILE_QUALITY):
            return False
        os.replace(tmp, out)               # 先写临时文件再原子替换
        return True
    except Exception:
        try:
            os.remove(tmp)
        except OSError:
            pass
        return False


def ensure_url(proj):
    """确保贴图已生成，返回 URL；原图不可用返回空串。"""
    folder = cache_dir()
    if not folder:
        return ""
    src = source_of(proj)
    if not src:
        return ""
    out = _cache_file(src, folder)
    if not out:
        return ""
    if not (os.path.isfile(out) and os.path.getsize(out) > 0):
        if not build(src, out):
            return ""
    return file_url(out)


def quick_url(proj):
    """只查缓存、不做解码：命中就返回高清贴图，否则空串。"""
    folder = cache_dir()
    if not folder:
        return ""
    src = source_of(proj)
    if not src:
        return ""
    out = _cache_file(src, folder)
    if out and os.path.isfile(out) and os.path.getsize(out) > 0:
        return file_url(out)
    return ""


# ------------------------------------------------------------------ 后台预热
class _Signals(QObject):
    one = Signal(str, str)      # (项目 id, url)
    done = Signal()


class _Job(QRunnable):
    """串行把还没缓存的贴图生成出来。

    串行是刻意的：并行解几张 600MB 的原图会同时占住内存。每生成一张就回报
    一次，界面可以边出边贴，不必等全部跑完。
    """

    def __init__(self, items, signals):
        super().__init__()
        self._items = items
        self._sig = signals
        self.setAutoDelete(True)

    def run(self):
        for uid, proj in self._items:
            try:
                url = ensure_url(proj)
            except Exception:
                url = ""
            if url:
                try:
                    self._sig.one.emit(uid, url)
                except RuntimeError:
                    return          # 页面已销毁
        try:
            self._sig.done.emit()
        except RuntimeError:
            pass


class Warmer(QObject):
    """贴图预热的对外出口：`start(items, on_one, on_done)` 一次，内部串行跑完。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._sig = _Signals()
        self._busy = False
        self._on_one = None
        self._on_done = None
        self._sig.one.connect(self._handle_one)
        self._sig.done.connect(self._handle_done)

    @property
    def busy(self):
        return self._busy

    def start(self, items, on_one, on_done=None):
        """items: [(项目 id, 项目 dict)]；已在跑就忽略本次。"""
        if self._busy or not items:
            return False
        self._busy = True
        self._on_one = on_one
        self._on_done = on_done
        QThreadPool.globalInstance().start(_Job(list(items), self._sig))
        return True

    def _handle_one(self, uid, url):
        if self._on_one is not None:
            try:
                self._on_one(uid, url)
            except Exception:
                pass

    def _handle_done(self):
        self._busy = False
        cb, self._on_done = self._on_done, None
        self._on_one = None
        if cb is not None:
            try:
                cb()
            except Exception:
                pass
