# -*- coding: utf-8 -*-
"""astro_gui.preview —— 预览画布（PvView）与预览图生成线程（PreviewWorker）。

（自原单文件 `astro_filter_gui_qt.py` 拆分而来；对外接口由包 `__init__` 再导出。）
"""
from i18n import t  # i18n
import os

import cv2
import numpy as np
from PIL import Image

import astro_image_filter as af
from PySide6.QtCore import QThread, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPixmap
from PySide6.QtWidgets import QWidget
from qt_ui_kit import accent_text_color

from ._optional import stack_qt


if stack_qt is not None:
    PvView = stack_qt.PvView
else:                                        # 兜底：极简预览（仅显示图片）
    class PvView(QWidget):                   # pragma: no cover
        def __init__(self, parent=None):
            super().__init__(parent)
            self._pix = None
            self.hint = ""
            self._zoom = 1.0

        def set_pil(self, pil, reset_view=False):
            try:
                img = pil.convert("RGB")
                data = img.tobytes("raw", "RGB")
                qimg = QImage(data, img.width, img.height, img.width * 3,
                              QImage.Format_RGB888)
                self._pix = QPixmap.fromImage(qimg.copy())
            except Exception:
                self._pix = None
            self.update()

        def clear(self, hint=None):
            self._pix = None
            if hint is not None:
                self.hint = hint
            self.update()

        def has_image(self):
            return self._pix is not None

        @property                    # v3.0.75：与 stack_page_qt.PvView 同形（属性）
        def zoom(self):
            return self._zoom

        def zoom_by(self, ratio):
            self._zoom = max(0.05, min(12.0, self._zoom * ratio))
            self.update()

        def fit(self):
            self._zoom = 1.0
            self.update()

        def paintEvent(self, _ev):
            p = QPainter(self)
            if self._pix is None:
                p.setPen(QColor(accent_text_color()))   # v3.0.1：随主题取色
                p.drawText(self.rect(), Qt.AlignCenter | Qt.TextWordWrap, self.hint)
                return
            base = min(max(80, self.width() - 12) / self._pix.width(),
                       max(80, self.height() - 12) / self._pix.height())
            nw = max(1, int(self._pix.width() * base * self._zoom))
            nh = max(1, int(self._pix.height() * base * self._zoom))
            p.drawPixmap((self.width() - nw) // 2, (self.height() - nh) // 2, nw, nh, self._pix)
class PreviewWorker(QThread):
    """单帧预览工作线程：读图 + 灰度拉伸 + 星点标记（绿/红圈），结果经信号回传。"""

    sig_ok = Signal(object, object, object, object, str, str, str)
    sig_fail = Signal(str, str)
    # v3.1.171：一阶段回报 —— 只有画面（读图 + 拉伸），星点圈还没算。
    # 载荷：(黑白图, 路径, 一行说明)。用户点一行后约 0.3 秒就能看到图。
    sig_base = Signal(object, str, str)

    def __init__(self, row, params, marks, parent=None):
        super().__init__(parent)
        self._row = row
        self._params = params
        self._marks = marks
        # v3.1.65：连点表格行时会连着建好几个线程，先建的那个读盘最慢、最后才回
        # —— 结果就是「点了 B 行，画面却先显示 A 帧」。取消标志让被顶掉的那个
        # 在下一个断点直接退出，既省一次读盘/星点检测，也不再回一份过期结果。
        self._cancelled = False

    def cancel(self):
        self._cancelled = True

    def _given_up(self):
        return self._cancelled or self.isInterruptionRequested()

    def _is_elong(self, star):
        """复用引擎的拉线判据（小/大星点分开判定 + 双星粘连排除）"""
        try:
            return bool(af._is_elongated(star, self._params))
        except Exception:
            aspect = float(star.get("aspect", 1.0))
            thr = (self._params or {}).get("elongated_ratio", 2.2)
            return aspect >= float(thr)

    @staticmethod
    def _stretch_u8(chan, lo_pct=2.0, hi_pct=98.0, fallback=None):
        """单通道百分位拉伸到 0~255（与黑白预览同一口径）。

        fallback=(lo, hi) 是该通道自身没有动态范围时的兜底（纯色 / 死区通道）。
        少了这层兜底，hi<=lo 会走 max(hi-lo, 1e-6) 把整个通道压成全黑——
        纯色测试图上表现为「明明是红图却显示成黑图」。
        """
        lo, hi = np.percentile(chan, lo_pct), np.percentile(chan, hi_pct)
        if (not np.isfinite(lo)) or (not np.isfinite(hi)) or hi <= lo:
            if fallback is not None:
                lo, hi = fallback
        d = np.clip((np.asarray(chan, np.float32) - lo) / max(float(hi - lo), 1e-6), 0, 1)
        return (d * 255.0 + 0.5).astype(np.uint8)

    def _color_bgr(self, path):
        """取彩色显示用的 BGR uint8 数组（v3.0.8）。

        FITS 走堆栈引擎的 read_frame_hwc()：单通道 Bayer 帧按 BAYERPAT 去马赛克、
        彩色立方按 (3,H,W) 归一，与最终成品用同一套映射表，预览颜色与成品一致。
        其它格式（JPG / PNG / TIF）直接 cv2 读彩色，避免走引擎通道序被当成 RGB
        而红蓝互换。返回 (bgr, 备注)：拿不到彩色时 bgr=None、备注写原因。
        """
        ast = getattr(stack_qt, "ast", None) if stack_qt is not None else None
        ext = os.path.splitext(path)[1].lower()
        if ext in (".fits", ".fit", ".fts"):
            if ast is None:
                return None, t("堆栈引擎不可用，仅黑白")
            try:
                hwc, _layout = ast.read_frame_hwc(path, dict(ast.DEFAULTS))
            except Exception as exc:
                return None, t("彩色读取失败（%s），仅黑白") % type(exc).__name__
            if hwc is None or getattr(hwc, "ndim", 2) != 3 or hwc.shape[2] < 3:
                return None, t("该文件无彩色信息（灰度相机 / 无 BAYERPAT）")
            rgb = np.asarray(hwc[:, :, :3], np.float32)
            fb = (float(np.percentile(rgb, 2)), float(np.percentile(rgb, 98)))
            out = np.empty(rgb.shape[:2] + (3,), np.uint8)
            for c in range(3):
                out[:, :, c] = self._stretch_u8(rgb[:, :, c], fallback=fb)
            return np.ascontiguousarray(out[:, :, ::-1]), ""
        img = cv2.imread(path, cv2.IMREAD_COLOR)
        if img is None or getattr(img, "ndim", 2) != 3 or img.shape[2] < 3:
            return None, t("该文件无彩色信息，按黑白显示")
        fb = (float(np.percentile(img, 2)), float(np.percentile(img, 98)))
        out = np.empty(img.shape[:2] + (3,), np.uint8)
        for c in range(3):
            out[:, :, c] = self._stretch_u8(img[:, :, c], fallback=fb)
        return np.ascontiguousarray(out), ""

    @staticmethod
    def _bgr_to_pil(bgr):
        return Image.fromarray(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))

    def run(self):
        row = self._row
        path = row.get("path") or ""
        if self._given_up():        # v3.1.65：还没开读就被顶掉了
            return
        try:
            # v2.11.1：raw / meta 也要 —— 星点饱和判定必须按**原始 ADU** 比
            # 饱和线，只拿 gray（已拉伸进 0~1）会把亮星误判成饱和而漏标拉线
            loaded = af.load_image(path, return_meta=True, return_raw=True)
        except Exception as e:
            if not self._given_up():
                self.sig_fail.emit(t("预览失败: %s") % e, path)
            return
        if not loaded:
            if not self._given_up():
                self.sig_fail.emit(t("无法读取图像"), path)
            return
        gray, _meta, raw_gray = loaded
        if self._given_up():        # 读盘这一段最慢，读完先看一眼再去算星点
            return
        try:
            h, w = gray.shape
            # v3.1.171：分两段回报。①先把画面发出去（只读图 + 拉伸，约 0.3 秒），
            # ②星点圈算完再补一次（约 +0.7 秒）。点一行立刻能看到图，不必干等检测。
            lo, hi = np.percentile(gray, 2), np.percentile(gray, 98)
            disp = np.clip((gray - lo) / max(hi - lo, 1e-6), 0, 1)
            mono_bgr = cv2.cvtColor((disp * 255).astype(np.uint8),
                                    cv2.COLOR_GRAY2BGR)
            self.sig_base.emit(
                self._bgr_to_pil(mono_bgr), path,
                t("%s ｜ 判定=%s ｜ 尺寸 %d×%d ｜ 正在标记星点…")
                % (os.path.basename(path), row.get("verdict", "-"), w, h))
            if self._given_up():
                return

            # v3.1.171：星点**一律算**，不再看标记开关。旧写法开关关着就不检测，
            # 于是「关 → 开」时手里那张带圈的图根本没生成，切过去看到的还是原图
            # —— 表现得就像标记开关失效（开 → 关反而是好的，所以时灵时不灵）。
            stars = []
            n_elong = 0
            if self._params:
                gray_u8 = np.clip(gray * 255.0, 0, 255).astype(np.uint8)
                scale = 4
                small = cv2.resize(gray_u8, (max(2, w // scale), max(2, h // scale)),
                                   interpolation=cv2.INTER_AREA)
                small_bg = cv2.medianBlur(small, 31)
                bg_u8 = cv2.resize(small_bg, (w, h), interpolation=cv2.INTER_LINEAR)
                bg = bg_u8.astype(np.float32) / 255.0
                sub = gray - bg
                try:
                    # 饱和线用原始 ADU（raw_max × sat_level），与引擎
                    # analyze_image 同口径，预览标出的拉线才和表格统计一致
                    sat_line = (float(_meta.get("raw_max", 0.0))
                                * float(self._params.get("sat_level", 0.95))) \
                        if _meta.get("raw_max") else None
                    stars = af.detect_stars(sub, self._params,
                                            sat_line=sat_line,
                                            raw=raw_gray) or []
                except Exception:
                    stars = []
                for s in stars:
                    if self._is_elong(s):
                        n_elong += 1

            color_bgr, color_note = self._color_bgr(path)
            if self._given_up():    # 彩色彩样又读一次盘，回来再确认一次
                return

            def _mark(bgr):
                out = bgr.copy()
                for s in stars:
                    cx, cy = int(s.get("cx", 0)), int(s.get("cy", 0))
                    r = max(6, int(float(s.get("fwhm", 3.0)) * 1.5))
                    color = (0, 0, 255) if self._is_elong(s) else (0, 255, 0)   # BGR
                    cv2.circle(out, (cx, cy), r, color, 2)
                    cv2.circle(out, (cx, cy), 1, color, -1)
                return out

            plain_mono = self._bgr_to_pil(mono_bgr)
            marked_mono = self._bgr_to_pil(_mark(mono_bgr))
            if color_bgr is not None:
                plain_color = self._bgr_to_pil(color_bgr)
                marked_color = self._bgr_to_pil(_mark(color_bgr))
            else:
                plain_color = marked_color = None

            info = (t("%s ｜ 判定=%s ｜ 星点 %d（拉线 %d） ｜ 尺寸 %d×%d%s")
                    % (os.path.basename(path), row.get("verdict", "-"),
                       len(stars), n_elong, w, h,
                       (" ｜ " + color_note) if color_note else t(" ｜ 彩色可用")))
            self.sig_ok.emit(plain_mono, marked_mono, plain_color, marked_color,
                             info, path, "")
        except Exception as e:
            if not self._given_up():
                self.sig_fail.emit(t("预览渲染失败: %s") % e, path)
