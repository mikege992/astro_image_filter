# -*- coding: utf-8 -*-
"""星图画布 —— 原生 Qt/QPainter 重写（替代 QtWebEngine + Aladin Lite + viewer.html）。

功能与旧网页版一一对应：
  · 底图：China-VO DSS2 彩色 HiPS 巡天瓦片（TAN 投影、北朝上、东在左）
  · 项目成品贴图：按四角真实天球坐标仿射贴合、边缘柔化、透明度、项目名标签、
    从项目库跳入时 8 秒高亮描边；没有封面的项目画青色圆点，点击弹名字
  · 图层（右下角「图层」按钮，状态存 config_dir/skymap_ui.json）：
    坐标网 / 地面（地平线+时刻）/ 星座与连线 / 恒星名 / 深空编号 / 项目名
  · 月亮圆盘（低精度位置 + 相位）
  · 鼠标拖动平移、滚轮缩放（锚在鼠标下）、右下角视野刻度（− 值 +）
  · 右下角贴图透明度：悬停展开滑条（10%~100%）
  · 左上角搜索框与底部时间条不在这里 —— 它们是 page.py 里的 Qt 控件
"""

import json
import math
import os
import time
import traceback

import numpy as np
from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, Qt, QTimer, QUrl
from PySide6.QtGui import (QColor, QFont, QFontMetrics, QImage, QImageReader,
                           QPainter, QPainterPath, QPen, QPolygonF, QTransform)
from PySide6.QtWidgets import QWidget

import project_model as pm
from i18n import t

from . import hips as hipsmod
from . import skycalc as sky
from .projection import TanView

SURVEY = "https://hips.china-vo.org/m/CDS_P_DSS2_color"
BG = "#0a0b0e"

FOV_MIN = 0.01
FOV_MAX = 120.0
FOV_STEP = 1.25

# 图层顺序与默认值（键与原 localStorage 一一对应）
LAYER_ORDER = ("grid", "ground", "cons", "stars", "dso", "names")
LAYER_TEXTS = {
    "grid": "天幕坐标网",
    "ground": "地面",
    "cons": "星座与连线",
    "stars": "恒星名",
    "dso": "深空编号",
    "names": "项目名",
}
_UI_DEFAULT = {"grid": False, "ground": False, "cons": False, "stars": False,
               "dso": False, "names": True, "tile_alpha": 100}

_FAMILY = "Microsoft YaHei"


def _ui_path():
    return os.path.join(pm.config_dir(), "skymap_ui.json")


def _load_ui():
    d = dict(_UI_DEFAULT)
    try:
        with open(_ui_path(), "r", encoding="utf-8") as f:
            raw = json.load(f)
        if isinstance(raw, dict):
            for k in LAYER_ORDER:
                if k in raw:
                    d[k] = bool(raw[k])
            if "tile_alpha" in raw:
                try:
                    v = int(float(raw["tile_alpha"]))
                    d["tile_alpha"] = max(10, min(100, v))
                except (TypeError, ValueError):
                    pass
    except Exception:
        pass
    return d


def _save_ui(d):
    try:
        path = _ui_path()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=1)
        os.replace(tmp, path)
    except Exception:
        traceback.print_exc()


def _font(px, bold=False):
    f = QFont(_FAMILY)
    f.setPixelSize(int(px))
    f.setWeight(QFont.DemiBold if bold else QFont.Normal)
    return f


def _rgba(r, g, b, a=255):
    return QColor(int(r), int(g), int(b), int(a))


def _num(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _fmt_fov(fov):
    if fov >= 10:
        return "%d°" % int(round(fov))
    if fov >= 1:
        return "%.1f°" % fov
    return "%.2f°" % fov


class _Tile(object):
    __slots__ = ("uid", "data", "url", "base_img", "feather_img", "feather_pct")

    def __init__(self, uid, data):
        self.uid = uid
        self.data = dict(data)
        self.url = ""
        self.base_img = None
        self.feather_img = None
        self.feather_pct = None


class SkymapCanvas(QWidget):
    """星图主画布。接口保持旧 page.py 的下发语义（set_projects/goto/set_feather…）。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("skymapCanvas")
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMinimumSize(120, 120)

        ui = _load_ui()
        self._show = {k: bool(ui.get(k, _UI_DEFAULT[k])) for k in LAYER_ORDER}
        self._alpha_pct = int(ui.get("tile_alpha", 100))
        self._alpha = self._alpha_pct / 100.0

        # 视野
        self._ra = 0.0
        self._dec = 0.0
        self._fov = 60.0

        # 数据
        self._tiles = {}              # uid -> _Tile
        self._dots = {}               # uid -> data dict（没有封面）
        self._focus_uid = ""
        self._focus_timer = QTimer(self)
        self._focus_timer.setSingleShot(True)
        self._focus_timer.timeout.connect(self._clear_focus)

        self._feather = 0
        try:
            self._feather = int(pm.skymap_feather())
        except Exception:
            pass
        try:
            self._site = tuple(float(v) for v in pm.skymap_site())
        except Exception:
            self._site = (39.904, 116.407)
        self._t_override = None

        self._hips = hipsmod.HipsClient(SURVEY, self)
        self._hips.changed.connect(self._on_hips_changed)

        # 底图缓存
        self._bg_sig = None
        self._bg_qimg = None
        self._ensure_sig = None
        self._hint = t("正在连接星图…")
        self._hint_clear_timer = QTimer(self)
        self._hint_clear_timer.setSingleShot(True)
        self._hint_clear_timer.timeout.connect(self._clear_hint)
        self._offline_timer = QTimer(self)
        self._offline_timer.setSingleShot(True)
        self._offline_timer.timeout.connect(self._check_offline)
        self._offline_timer.start(12000)

        # 交互状态
        self._fast = False
        self._fast_timer = QTimer(self)
        self._fast_timer.setSingleShot(True)
        self._fast_timer.timeout.connect(self._end_fast)
        self._last_paint = 0.0
        self._ensure_ts = 0.0
        self._drag_frame_timer = QTimer(self)
        self._drag_frame_timer.setSingleShot(True)
        self._drag_frame_timer.timeout.connect(self._on_drag_frame)
        self._drag = None
        self._dragged = False
        self._slider_drag = False
        self._popup_uid = None
        self._panel_open = False
        self._alpha_open = False
        self._alpha_close_timer = QTimer(self)
        self._alpha_close_timer.setSingleShot(True)
        self._alpha_close_timer.timeout.connect(self._close_alpha_anim)
        self._hover = None
        self._layout_sig = None
        self._layout_cache = None

        # 定时刷新：地面随时间漂（5 分钟）；失败瓦片冷却到期后重试（30 秒）
        self._ground_refresh = QTimer(self)
        self._ground_refresh.setInterval(300000)
        self._ground_refresh.timeout.connect(self._on_ground_tick)
        self._retry_timer = QTimer(self)
        self._retry_timer.setInterval(30000)
        self._retry_timer.timeout.connect(self._on_retry_tick)

        self.user_moved = False          # 用户亲手拖动/缩放过（入页自动定位就别再抢视野）

    # ================================================================== 对外接口
    def set_projects(self, rows):
        """项目清单整体对齐（新增 / 更新 / 撤掉）。rows 字段同 page._collect()。"""
        rows = [r for r in (rows or []) if isinstance(r, dict) and r.get("id")]
        keep = {}
        for r in rows:
            keep[str(r["id"])] = r

        for uid in list(self._tiles):
            if uid not in keep:
                del self._tiles[uid]
        for uid in list(self._dots):
            if uid not in keep:
                del self._dots[uid]
        if self._focus_uid and self._focus_uid not in keep:
            self._clear_focus()

        for uid, p in keep.items():
            url = str(p.get("url") or "")
            if uid in self._tiles:
                self._update_tile(uid, p)
                continue
            if uid in self._dots:
                if url:
                    del self._dots[uid]
                    self._add_tile(uid, p)
                else:
                    d = self._dots[uid]
                    for k in ("ra", "dec", "name", "info"):
                        if k in p:
                            d[k] = p[k]
                continue
            if url:
                self._add_tile(uid, p)
            else:
                self._dots[uid] = self._pick_fields(p)

        if self._popup_uid and self._popup_uid not in keep:
            self._popup_uid = None
        self._invalidate_bg()
        self.update()

    def goto(self, ra, dec, fov=None):
        ra = float(ra) % 360.0
        dec = max(-89.999, min(89.999, float(dec)))
        if fov is not None:
            self._fov = max(FOV_MIN, min(FOV_MAX, float(fov)))
        self._ra, self._dec = ra, dec
        self._on_view_changed()

    def focus_tile(self, uid):
        uid = str(uid or "")
        if not uid or (uid not in self._tiles and uid not in self._dots):
            return
        self._focus_uid = uid
        self._focus_timer.start(8000)
        self.update()

    def set_tile_url(self, uid, url):
        uid = str(uid or "")
        if not url:
            return
        t_obj = self._tiles.get(uid)
        if t_obj is None:
            return
        if t_obj.url == url:
            return
        t_obj.url = url
        t_obj.base_img = self._load_image(url)
        t_obj.feather_img = None
        t_obj.feather_pct = None
        self._invalidate_bg()
        self.update()

    def set_feather(self, pct):
        try:
            v = max(0, min(40, int(pct)))
        except (TypeError, ValueError):
            v = 0
        if v != self._feather:
            self._feather = v
            for t_obj in self._tiles.values():
                t_obj.feather_img = None
                t_obj.feather_pct = None
        self.update()

    def set_site(self, lat, lon):
        try:
            self._site = (float(lat), float(lon))
        except (TypeError, ValueError):
            return
        self.update()

    def set_time(self, ms):
        """ms=None 跟电脑时钟；否则固定时刻（毫秒）。"""
        self._t_override = None if ms is None else int(ms)
        self.update()

    # 生命周期配套（由 page 转发）
    def on_show(self):
        self._ground_refresh.start()
        self._retry_timer.start()
        self.update()

    def on_hide(self):
        self._ground_refresh.stop()
        self._retry_timer.stop()
        self._panel_open = False
        self._alpha_open = False
        self._alpha_close_timer.stop()
        self._drag = None
        self._slider_drag = False
        self._fast = False
        self._fast_timer.stop()

    # ================================================================== 内部工具
    def _now_ms(self):
        if self._t_override is not None:
            return int(self._t_override)
        import time as _time
        return int(_time.time() * 1000)

    @staticmethod
    def _pick_fields(p):
        d = {}
        for k in ("id", "name", "info", "ra", "dec", "fw", "fh", "rot", "par", "corners"):
            if k in p:
                d[k] = p[k]
        return d

    def _add_tile(self, uid, p):
        t_obj = _Tile(uid, self._pick_fields(p))
        url = str(p.get("url") or "")
        t_obj.url = url
        t_obj.base_img = self._load_image(url)
        self._tiles[uid] = t_obj

    def _update_tile(self, uid, p):
        t_obj = self._tiles[uid]
        for k in ("name", "info", "ra", "dec", "fw", "fh", "rot", "par", "corners"):
            if k in p:
                t_obj.data[k] = p[k]
        url = str(p.get("url") or "")
        if url and url != t_obj.url:
            t_obj.url = url
            t_obj.base_img = self._load_image(url)
            t_obj.feather_img = None
            t_obj.feather_pct = None

    @staticmethod
    def _load_image(url):
        """file:// URL 或本地路径 → QImage；失败返回 None。"""
        try:
            if str(url).startswith("file:"):
                path = QUrl(url).toLocalFile()
            else:
                path = str(url)
            if not path or not os.path.isfile(path):
                return None
            rd = QImageReader(path)
            rd.setAutoTransform(True)
            img = rd.read()
            if img is None or img.isNull():
                return None
            return img.convertToFormat(QImage.Format_ARGB32)
        except Exception:
            return None

    @staticmethod
    def _apply_feather(img, pct):
        """按 CSS 的横竖两向线性渐变交集做边缘柔化（0~40%）。"""
        w, h = img.width(), img.height()
        if w <= 0 or h <= 0 or pct <= 0:
            return img
        try:
            rgba = img.convertToFormat(QImage.Format_RGBA8888)
            buf = np.frombuffer(rgba.constBits(), dtype=np.uint8, count=w * h * 4)
            arr = buf.reshape(h, w, 4)
            f = max(1e-6, min(0.40, float(pct) / 100.0))
            x = (np.arange(w, dtype=np.float32) + 0.5) / float(w)
            y = (np.arange(h, dtype=np.float32) + 0.5) / float(h)
            ax = np.clip(np.minimum(x / f, (1.0 - x) / f), 0.0, 1.0)
            ay = np.clip(np.minimum(y / f, (1.0 - y) / f), 0.0, 1.0)
            alpha = arr[..., 3].astype(np.float32) / 255.0
            m = (ay[:, None] * ax[None, :]) * alpha
            out = np.empty((h, w, 4), dtype=np.uint8)
            out[..., 0:3] = arr[..., 0:3]
            out[..., 3] = np.clip(m * 255.0 + 0.5, 0, 255).astype(np.uint8)
            buf = out.tobytes()      # ⚠️ 同 _background：先保活再 copy
            qimg = QImage(buf, w, h, 4 * w, QImage.Format_RGBA8888)
            return qimg.copy()
        except Exception:
            traceback.print_exc()
            return img

    def _tile_render_image(self, t_obj):
        if t_obj.base_img is None:
            return None
        if self._feather <= 0:
            return t_obj.base_img
        if t_obj.feather_img is not None and t_obj.feather_pct == self._feather:
            return t_obj.feather_img
        t_obj.feather_img = self._apply_feather(t_obj.base_img, self._feather)
        t_obj.feather_pct = self._feather
        return t_obj.feather_img

    def _invalidate_bg(self):
        self._bg_sig = None

    # ================================================================== 底图
    def _ensure_tiles(self, view, W, H):
        now = time.perf_counter()
        if self._drag is not None and now - self._ensure_ts < 0.12:
            return                    # 拖动中最多每 120ms 评估一次可见瓦片
        sig = (round(view.ra, 5), round(view.dec, 5),
               round(view.fov, 5), W, H)
        if sig == self._ensure_sig:
            return
        self._ensure_sig = sig
        self._ensure_ts = now
        order = hipsmod.choose_order(view.fov, W)
        tiles = self._hips.visible_tiles(view, order, 24.0)
        self._hips.ensure(order, tiles)

    # ------------------------------------------------------- 拖动帧率与采样步长
    @staticmethod
    def _drag_step(W, H):
        """拖动/缩放中的底图采样步长：总采样点数压在 ~20 万以内（约 10~15ms/帧）。"""
        area = max(1, int(W) * int(H))
        st = int(math.ceil(math.sqrt(area / 200000.0)))
        return max(4, min(8, st))

    @staticmethod
    def _idle_step(W, H):
        """静止后的采样步长：1600×950 以内全分辨率；更大窗口隔一个像素采（约 1/4 耗时）。"""
        return 1 if int(W) * int(H) <= 1800000 else 2

    def _request_drag_frame(self):
        """拖动中合帧：最多约 30 帧/秒，鼠标事件再密也不会每事件都整幅重绘。"""
        due = 0.028 - (time.perf_counter() - self._last_paint)
        if due <= 0.003:
            self.update()
        elif not self._drag_frame_timer.isActive():
            self._drag_frame_timer.start(max(1, int(due * 1000)))

    def _on_drag_frame(self):
        self.update()

    def _background(self, view, W, H, step):
        order = hipsmod.choose_order(view.fov, W)
        sig = (round(view.ra, 6), round(view.dec, 6), round(view.fov, 6),
               W, H, step, order, self._hips.version)
        if sig == self._bg_sig and self._bg_qimg is not None:
            return self._bg_qimg
        # step>1 时只取粗采样小块，放大交给 QPainter（最近邻/平滑），省一次整幅拷贝
        arr = self._hips.render(view, order, step, upsample=(step == 1))
        hh, ww = arr.shape[0], arr.shape[1]
        buf = arr.tobytes()          # ⚠️ QImage 不接管外部缓冲：必须活到 copy() 结束
        qimg = QImage(buf, ww, hh, 3 * ww, QImage.Format_RGB888).copy()
        self._bg_sig = sig
        self._bg_qimg = qimg
        return qimg

    def _on_hips_changed(self):
        self._invalidate_bg()
        if self._hint and not self._hint_clear_timer.isActive():
            # 第一张瓦片到了：0.9 秒后把「正在连接星图…」收掉
            self._hint_clear_timer.start(900)
        if self._drag is not None:
            self._request_drag_frame()
        else:
            self.update()

    def _clear_hint(self):
        self._hint = ""
        self.update()

    def _check_offline(self):
        if self._hint and self._hips.version == 0:
            self._hint = t("底图需要联网加载（hips.china-vo.org），当前连不上")
            self.update()

    def _on_retry_tick(self):
        if self._hips._cool:
            self._ensure_sig = None
            self.update()

    def _on_ground_tick(self):
        if self._show.get("ground") and self._t_override is None:
            self.update()

    # ================================================================== 投影/几何
    def _view(self, W=None, H=None):
        W = self.width() if W is None else W
        H = self.height() if H is None else H
        return TanView(self._ra, self._dec, self._fov, W, H)

    def _on_view_changed(self):
        self._popup_uid = None
        self.update()

    @staticmethod
    def _tile_box(t_obj):
        d = t_obj.data
        fw = _num(d.get("fw")) or 0.0
        fh = _num(d.get("fh")) or 0.0
        ra = _num(d.get("ra")) or 0.0
        dec = _num(d.get("dec")) or 0.0
        corners = d.get("corners")
        if isinstance(corners, (list, tuple)) and len(corners) == 4:
            try:
                cs = [[float(c[0]), float(c[1])] for c in corners]
                return {"ra": ra, "dec": dec, "fw": fw, "fh": fh, "corners": cs}
            except (TypeError, ValueError, IndexError):
                pass
        img = t_obj.base_img
        if img is not None and fh > 0 and fw > 0:
            iw, ih = img.width(), img.height()
            if iw > 0 and ih > 0:
                R = float(iw) / float(ih)
                if abs(R - fw / fh) / (fw / fh) > 0.12:
                    if fw >= fh:
                        fh = fw / R
                    else:
                        fw = fh * R
        return {"ra": ra, "dec": dec, "fw": fw, "fh": fh, "corners": None}

    @staticmethod
    def _tile_corners(bx):
        if bx.get("corners"):
            return bx["corners"]
        cosd = math.cos(math.radians(bx["dec"]))
        if not math.isfinite(cosd) or abs(cosd) < 1e-4:
            return None
        fw, fh = bx["fw"], bx["fh"]
        hw, hh = fw / 2.0, fh / 2.0
        th = math.radians(float(bx.get("rot") or 0.0))
        par = float(bx.get("par") or 0.0)
        upx, upy = math.sin(th), math.cos(th)
        if par < 0:
            rx, ry = math.cos(th), -math.sin(th)
        else:
            rx, ry = -math.cos(th), math.sin(th)
        dx, dy = -upx, -upy
        out = []
        for sx, sy in ((-1, -1), (1, -1), (-1, 1), (1, 1)):
            ex = sx * hw * rx + sy * hh * dx
            ey = sx * hw * ry + sy * hh * dy
            out.append([bx["ra"] + ex / cosd, bx["dec"] + ey])
        return out

    # ================================================================== 绘制：总入口
    def paintEvent(self, ev):
        p = QPainter(self)
        try:
            p.fillRect(self.rect(), QColor(BG))
            W, H = self.width(), self.height()
            if W < 2 or H < 2:
                return
            view = TanView(self._ra, self._dec, self._fov, W, H)
            self._ensure_tiles(view, W, H)
            step = self._drag_step(W, H) if self._fast else self._idle_step(W, H)
            self._last_paint = time.perf_counter()
            bg = self._background(view, W, H, step)
            if bg.width() == W and bg.height() == H:
                p.drawImage(0, 0, bg)
            else:
                # 粗采样小块铺满整幅：拖动用最近邻（快），静止放大用平滑
                p.setRenderHint(QPainter.SmoothPixmapTransform, not self._fast)
                p.drawImage(QRect(0, 0, W, H), bg)
                p.setRenderHint(QPainter.SmoothPixmapTransform, False)

            ms = self._now_ms()
            lat, lon = self._site
            lst = sky.lst_hours(ms, lon)
            ground_on = bool(self._show.get("ground"))

            self._draw_tiles(p, view, W, H, lat, lst, ground_on)
            self._draw_dots(p, view, W, H)
            if self._show.get("grid"):
                self._draw_grid(p, view, W, H)
            self._draw_sky_labels(p, view, W, H, ms, lat, lst)
            if ground_on:
                self._draw_ground(p, view, W, H, self._fast, lat, lst)
            self._draw_hint(p, W, H)
            self._draw_controls(p, W, H)
            self._draw_popup(p, view, W, H)
        except Exception:
            traceback.print_exc()
        finally:
            p.end()

    # ================================================================== 绘制：项目贴图
    def _scalar_proj(self, view):
        """返回 (proj_one, alt_one)：纯 Python 标量投影（比 numpy 逐点快得多）。"""
        lam = view._lam
        s0 = view._s0
        c0 = view._c0
        a0 = math.radians(view.ra)
        w2 = view.w * 0.5
        h2 = view.h * 0.5
        rad = math.radians
        sin = math.sin
        cos = math.cos
        deg = math.degrees
        asin = math.asin
        lat = self._site[0]
        lon = self._site[1]
        lst = sky.lst_hours(self._now_ms(), lon)
        la = rad(lat)
        sla, cla = sin(la), cos(la)

        def proj_one(ra, dec):
            dra = rad(ra) - a0
            dd = rad(dec)
            sd, cd = sin(dd), cos(dd)
            cosc = s0 * sd + c0 * cd * cos(dra)
            if cosc <= 0.0:
                return None
            xi = cd * sin(dra) / cosc
            eta = (c0 * sd - s0 * cd * cos(dra)) / cosc
            return w2 - xi / lam, h2 - eta / lam

        def alt_one(ra, dec):
            dd = rad(dec)
            ha = rad(lst * 15.0 - ra)
            s = sla * sin(dd) + cla * cos(dd) * cos(ha)
            if s > 1.0:
                s = 1.0
            elif s < -1.0:
                s = -1.0
            return deg(asin(s))

        return proj_one, alt_one

    def _draw_tiles(self, p, view, W, H, lat, lst, ground_on):
        show_names = bool(self._show.get("names"))
        alpha = self._alpha
        name_font = _font(11)
        fm_name = QFontMetrics(name_font)
        tag_h = fm_name.height() + 4
        for uid, t_obj in self._tiles.items():
            img = None
            d = t_obj.data
            ra_c = _num(d.get("ra"))
            dec_c = _num(d.get("dec"))
            if ra_c is None or dec_c is None:
                continue
            bx = self._tile_box(t_obj)
            if ground_on:
                alt = float(sky.alt_of(bx["ra"], bx["dec"], lat, lst))
                if alt + 0.5 * math.hypot(bx["fw"], bx["fh"]) < 0.0:
                    continue
            corners = self._tile_corners(bx)
            if not corners:
                continue
            pts = []
            bad = False
            for cra, cdec in corners:
                pp = view.world2pix_xy(cra, cdec)
                if pp is None:
                    bad = True
                    break
                pts.append(pp)
            if bad:
                continue
            p0, p1, p2, p3 = pts
            w = math.hypot(p1[0] - p0[0], p1[1] - p0[1])
            h = math.hypot(p2[0] - p0[0], p2[1] - p0[1])
            if not (w > 6.0) or not (h > 6.0):
                continue
            if w > W * 20 or h > H * 20:
                continue
            minx = min(q[0] for q in pts)
            maxx = max(q[0] for q in pts)
            miny = min(q[1] for q in pts)
            maxy = max(q[1] for q in pts)
            if maxx < 0 or minx > W or maxy < 0 or miny > H:
                continue
            img = self._tile_render_image(t_obj)     # 只对真的在屏内的贴图做柔化/取图
            if img is None:
                continue

            ma = (p1[0] - p0[0]) / w
            mb = (p1[1] - p0[1]) / w
            mc = (p2[0] - p0[0]) / h
            md = (p2[1] - p0[1]) / h
            tr = QTransform(ma, mb, mc, md, p0[0], p0[1])
            p.save()
            p.setOpacity(alpha)
            p.setRenderHint(QPainter.SmoothPixmapTransform, True)
            p.setTransform(tr)
            p.drawImage(QRectF(0.0, 0.0, w, h), img)
            p.restore()

            if show_names and w > 74 and h > 74:
                name = str(d.get("name") or "")
                if name:
                    padx = max(6.0, min(w * 0.05, 48.0))
                    pady = max(8.0, min(h * 0.17, 90.0))
                    lx = max(p0[0] + padx, 6.0)
                    ly = max(p0[1] + pady, 6.0)
                    if lx > W - 130:
                        lx = max(6.0, W - 130.0)
                    if ly > H - 26:
                        ly = max(6.0, H - 26.0)
                    if lx < 240 and ly < 56:
                        ly = 62.0
                    tw = fm_name.horizontalAdvance(name)
                    rect = QRectF(lx, ly, tw + 12.0, tag_h)
                    p.save()
                    p.setOpacity(alpha)
                    p.setPen(Qt.NoPen)
                    p.setBrush(_rgba(8, 10, 14, 140))
                    p.drawRoundedRect(rect, 4.0, 4.0)
                    p.setFont(name_font)
                    p.setPen(_rgba(223, 233, 248, 255))
                    p.drawText(rect, int(Qt.AlignLeft | Qt.AlignVCenter), name)
                    p.restore()

            if uid == self._focus_uid:
                poly = QPolygonF([QPointF(*p0), QPointF(*p1), QPointF(*p3), QPointF(*p2)])
                p.save()
                p.setBrush(Qt.NoBrush)
                p.setPen(QPen(_rgba(90, 150, 255, 70), 8.0))
                p.drawPolygon(poly)
                p.setPen(QPen(_rgba(122, 178, 255, 242), 2.0))
                p.drawPolygon(poly)
                p.restore()

    # ================================================================== 绘制：圆点 + 弹窗
    def _dot_items(self):
        out = []
        for uid, d in self._dots.items():
            out.append((uid, d))
        for uid, t_obj in self._tiles.items():
            if t_obj.base_img is None:
                out.append((uid, t_obj.data))
        return out

    def _draw_dot(self, p, x, y):
        p.save()
        p.setPen(QPen(_rgba(0, 224, 255, 170), 1.0))
        p.setBrush(_rgba(0, 224, 255, 210))
        p.drawEllipse(QPointF(x, y), 5.5, 5.5)
        p.restore()

    def _draw_dots(self, p, view, W, H):
        for uid, d in self._dot_items():
            ra = _num(d.get("ra"))
            dec = _num(d.get("dec"))
            if ra is None or dec is None:
                continue
            pp = view.world2pix_xy(ra, dec)
            if pp is None:
                continue
            x, y = pp
            if x < -10 or x > W + 10 or y < -10 or y > H + 10:
                continue
            self._draw_dot(p, x, y)

    def _dot_at(self, pos):
        view = TanView(self._ra, self._dec, self._fov, self.width(), self.height())
        best, best_d = None, 22.0
        for uid, d in self._dot_items():
            ra = _num(d.get("ra"))
            dec = _num(d.get("dec"))
            if ra is None or dec is None:
                continue
            pp = view.world2pix_xy(ra, dec)
            if pp is None:
                continue
            dd = math.hypot(pp[0] - pos.x(), pp[1] - pos.y())
            if dd <= best_d:
                best, best_d = uid, dd
        return best

    def _draw_popup(self, p, view, W, H):
        uid = self._popup_uid
        if not uid:
            return
        d = None
        if uid in self._dots:
            d = self._dots[uid]
        elif uid in self._tiles:
            d = self._tiles[uid].data
        if not d:
            return
        ra = _num(d.get("ra"))
        dec = _num(d.get("dec"))
        if ra is None or dec is None:
            return
        pp = view.world2pix_xy(ra, dec)
        if pp is None:
            return
        x, y = pp
        title = str(d.get("name") or "")
        desc = str(d.get("info") or "")
        f_t = _font(12, bold=True)
        f_d = _font(11)
        fm_t, fm_d = QFontMetrics(f_t), QFontMetrics(f_d)
        tw = fm_t.horizontalAdvance(title)
        dw = fm_d.horizontalAdvance(desc) if desc else 0
        bw = max(tw, dw, 40) + 20.0
        bh = 8.0 + fm_t.height() + ((4.0 + fm_d.height()) if desc else 0.0) + 6.0
        bx = min(max(x + 14.0, 6.0), max(6.0, W - bw - 6.0))
        by = min(max(y - bh * 0.5, 6.0), max(6.0, H - bh - 6.0))
        p.save()
        p.setPen(QPen(_rgba(255, 255, 255, 52), 1.0))
        p.setBrush(_rgba(22, 24, 30, 242))
        p.drawRoundedRect(QRectF(bx, by, bw, bh), 8.0, 8.0)
        p.setFont(f_t)
        p.setPen(_rgba(230, 236, 246, 255))
        p.drawText(QRectF(bx + 10.0, by + 6.0, bw - 20.0, fm_t.height()),
                   int(Qt.AlignLeft | Qt.AlignVCenter), title)
        if desc:
            p.setFont(f_d)
            p.setPen(_rgba(152, 165, 187, 255))
            p.drawText(QRectF(bx + 10.0, by + 6.0 + fm_t.height() + 4.0, bw - 20.0, fm_d.height()),
                       int(Qt.AlignLeft | Qt.AlignVCenter), desc)
        p.restore()

    # ================================================================== 绘制：坐标网
    def _draw_grid(self, p, view, W, H):
        fov = view.fov
        c_ra, c_dec = view.ra, view.dec
        gap = 30 if fov > 90 else (20 if fov > 40 else (10 if fov > 15 else (5 if fov > 6 else 2)))
        half = fov * 0.95
        cosc = math.cos(math.radians(c_dec))
        samp = max(1.0, fov / 45.0)
        margin = 3000.0
        path = QPainterPath()

        def add_line(ra_arr, dec_arr):
            xs, ys = view.world2pix(ra_arr, dec_arr)
            started = False
            for xx, yy in zip(xs.tolist(), ys.tolist()):
                if (not math.isfinite(xx) or not math.isfinite(yy)
                        or xx < -margin or xx > W + margin
                        or yy < -margin or yy > H + margin):
                    started = False
                    continue
                if started:
                    path.lineTo(xx, yy)
                else:
                    path.moveTo(xx, yy)
                    started = True

        # 赤纬圈
        dec = -85
        while dec <= 85:
            if abs(dec - c_dec) <= half + gap:
                n = int(360.0 / samp) + 1
                ra_arr = np.linspace(0.0, 360.0, n)
                add_line(ra_arr, np.full(n, float(dec)))
            dec += gap
        # 赤经圈
        decs = np.linspace(-85.0, 85.0, int(170.0 / samp) + 1)
        ra = 0
        while ra < 360:
            dr = ((ra - c_ra + 540.0) % 360.0) - 180.0
            if abs(dr) * abs(cosc) <= half + gap:
                add_line(np.full(decs.size, float(ra)), decs)
            ra += gap
        p.save()
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(_rgba(128, 152, 198, 82), 1.0))
        p.drawPath(path)
        p.restore()

    # ================================================================== 绘制：天空标签 + 月亮
    def _draw_sky_labels(self, p, view, W, H, ms, lat, lst):
        proj_one, alt_one = self._scalar_proj(view)
        ground_on = bool(self._show.get("ground"))
        fov = view.fov
        c_ra, c_dec = view.ra, view.dec
        # 月亮先画（不受天体名开关控制）
        self._draw_moon(p, ms, lat, lst, ground_on, proj_one, alt_one, W, H)

        show = self._show
        if not (show.get("cons") or show.get("stars") or show.get("dso")):
            return
        if fov > 150:
            return
        D = sky.load_sky_data()
        mag_star = 2.8 if fov > 60 else (3.8 if fov > 30 else (4.6 if fov > 14 else (5.2 if fov > 6 else 6.0)))
        mag_dso = 6.5 if fov > 24 else (8.5 if fov > 12 else 11.0)
        with_lines = fov <= 60.0
        half = fov * 1.15
        clip_ground = ground_on

        used = set()
        CW, CH = 26.0, 15.0

        def free_cells(x, y, w, h):
            i0 = int(math.floor(x / CW))
            i1 = int(math.floor((x + w) / CW))
            j0 = int(math.floor(y / CH))
            j1 = int(math.floor((y + h) / CH))
            keys = []
            for i in range(i0, i1 + 1):
                for j in range(j0, j1 + 1):
                    if (i, j) in used:
                        return False
                    keys.append((i, j))
            for k in keys:
                used.add(k)
            return True

        def project(ra, dec):
            if sky.ang_sep(c_ra, c_dec, ra, dec) > half:
                return None
            if clip_ground and alt_one(ra, dec) < 0.0:
                return None
            pp = proj_one(ra, dec)
            if pp is None:
                return None
            x, y = pp
            if x < -60 or x > W + 60 or y < -30 or y > H + 30:
                return None
            return x, y

        def put(txt, x, y, color, font, fm, align="left"):
            if not txt:
                return False
            w = fm.horizontalAdvance(txt)
            bx = x - w / 2.0 if align == "center" else (x - w if align == "right" else x)
            if bx < 2 or bx + w > W - 2 or y < 7 or y > H - 7:
                return False
            if not free_cells(bx - 3, y - 8, w + 6, 16):
                return False
            rect = QRectF(bx - 3.0, y - 8.0, w + 6.0, 16.0)
            p.setPen(Qt.NoPen)
            p.setBrush(_rgba(6, 8, 12, 133))
            p.drawRoundedRect(rect, 4.0, 4.0)
            p.setFont(font)
            p.setPen(color)
            p.drawText(QPointF(bx, y + (fm.ascent() - fm.descent()) / 2.0), txt)
            return True

        fc = _font(13)
        fs = _font(12)
        fd = _font(11)
        fmc, fms, fmd = QFontMetrics(fc), QFontMetrics(fs), QFontMetrics(fd)

        # 1) 星座连线
        if show.get("cons") and with_lines and D["lines"]:
            path = QPainterPath()
            xs = []
            for seg in D["lines"]:
                started = False
                for k in range(0, len(seg) - 1, 2):
                    q = project(float(seg[k]), float(seg[k + 1]))
                    if q is None:
                        started = False
                        continue
                    if started:
                        path.lineTo(q[0], q[1])
                    else:
                        path.moveTo(q[0], q[1])
                        started = True
            p.save()
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(_rgba(104, 148, 216, 82), 1.0))
            p.drawPath(path)
            p.restore()

        # 2) 星座名
        if show.get("cons"):
            cons = D["cons"]
            for i in range(len(cons["ra"])):
                cp = project(float(cons["ra"][i]), float(cons["dec"][i]))
                if cp is None:
                    continue
                put(cons["cn"][i], cp[0], cp[1], _rgba(150, 192, 250, 235), fc, fmc, "center")

        # 3) 深空编号
        if show.get("dso"):
            dso = D["dso"]
            names = dso["name"]
            mags = dso["mag"]
            for i in range(len(names)):
                if float(mags[i]) > mag_dso:
                    break
                dp = project(float(dso["ra"][i]), float(dso["dec"][i]))
                if dp is None:
                    continue
                put(names[i], dp[0] + 5.0, dp[1], _rgba(255, 206, 140, 235), fd, fmd, "left")

        # 4) 恒星名
        if show.get("stars"):
            st = D["stars"]
            for i in range(len(st["mag"])):
                if float(st["mag"][i]) > mag_star:
                    break
                sp = project(float(st["ra"][i]), float(st["dec"][i]))
                if sp is None:
                    continue
                nm = st["cn"][i] or st["west"][i]
                col = _rgba(216, 234, 255, 237)
                fnt, fmnt = fs, fms
                if not nm and st["bayer"][i]:
                    nm = st["bayer"][i] + ((" " + st["constell"][i]) if st["constell"][i] else "")
                    col = _rgba(184, 202, 228, 184)
                    fnt, fmnt = fd, fmd
                if nm:
                    put(nm, sp[0] + 5.0, sp[1], col, fnt, fmnt, "left")

    def _draw_moon(self, p, ms, lat, lst, ground_on, proj_one, alt_one, W, H):
        mp = sky.moon_pos(ms)
        if ground_on and alt_one(mp["ra"], mp["dec"]) < 0.0:
            return
        pp = proj_one(mp["ra"], mp["dec"])
        if pp is None:
            return
        x, y = pp
        if x < -24 or x > W + 24 or y < -24 or y > H + 24:
            return
        r = 9.0
        p.save()
        p.setPen(QPen(_rgba(232, 238, 250, 102), 1.0))
        p.setBrush(_rgba(12, 14, 20, 173))
        p.drawEllipse(QPointF(x, y), r, r)
        tval = math.acos(max(-1.0, min(1.0, 1.0 - 2.0 * float(mp["phase"]))))
        rx = r * math.cos(tval)
        sgn = 1.0 if mp["waxing"] else -1.0
        n = 24
        pts = []
        for i in range(n + 1):
            a1 = -math.pi / 2.0 + math.pi * i / n
            pts.append(QPointF(x + sgn * r * math.cos(a1), y + r * math.sin(a1)))
        for i in range(n, -1, -1):
            a2 = -math.pi / 2.0 + math.pi * i / n
            pts.append(QPointF(x + sgn * rx * math.cos(a2), y + r * math.sin(a2)))
        p.setPen(Qt.NoPen)
        p.setBrush(_rgba(246, 240, 214, 242))
        p.drawPolygon(QPolygonF(pts))
        p.setFont(_font(11))
        p.setPen(_rgba(246, 240, 214, 235))
        fm = QFontMetrics(_font(11))
        p.drawText(QPointF(x + r + 4.0, y + fm.ascent() / 2.0 - 1.0), t("月亮"))
        p.restore()

    # ================================================================== 绘制：地面层
    def _draw_ground(self, p, view, W, H, fast, lat, lst):
        p.save()
        p.setRenderHint(QPainter.Antialiasing, True)
        proj_one, alt_one = self._scalar_proj(view)

        # 粗采样：整屏在天上 / 整屏在地下直接判
        probes = [(0, 0), (W - 1, 0), (0, H - 1), (W - 1, H - 1),
                  (W * 0.5, 0), (W * 0.5, H - 1), (0, H * 0.5),
                  (W - 1, H * 0.5), (W * 0.5, H * 0.5)]
        any_above = any_below = False
        for px, py in probes:
            ra, dec = view.pix2world_xy(px, py)
            a = float(sky.alt_of(ra, dec, lat, lst))
            if a > 0:
                any_above = True
            else:
                any_below = True
        if not any_below:
            p.restore()
            return
        fill_col = _rgba(7, 8, 12, 251)
        if not any_above:
            p.fillRect(0, 0, W, H, fill_col)
            p.restore()
            return

        step_x = 16 if fast else 8
        step_y = 32 if fast else 20

        def alt_at(x, y):
            ra, dec = view.pix2world_xy(x, y)
            return float(sky.alt_of(ra, dec, lat, lst))

        cols = []
        for x in range(0, W + 1, step_x):
            # 先粗扫
            ys = []
            y = 0
            while y <= H:
                ys.append(y)
                y += step_y
            if ys[-1] != H:
                ys.append(H)
            prev_a = None
            prev_y = 0
            start = None
            spans = []
            for yy in ys:
                a = alt_at(x, yy)
                if prev_a is None:
                    if a < 0:
                        start = 0
                    prev_a = a
                    prev_y = yy
                    continue
                if (a < 0) != (prev_a < 0):
                    lo, hi = prev_y, yy
                    for _k in range(5):
                        mid = (lo + hi) / 2.0
                        am = alt_at(x, mid)
                        if (am < 0) == (prev_a < 0):
                            lo = mid
                        else:
                            hi = mid
                    edge = int(round(hi))
                    if prev_a < 0:
                        spans.append([0 if start is None else start, edge])
                        start = None
                    else:
                        start = edge
                prev_a = a
                prev_y = yy
            if prev_a is not None and prev_a < 0:
                spans.append([0 if start is None else start, H])
            if spans:
                cols.append((float(x), spans))

        if not cols:
            p.restore()
            return

        # 画地面：每列画成梯形、相邻列共享边，一次 fill
        path = QPainterPath()
        ncols = len(cols)
        for i in range(ncols):
            cx, sp = cols[i]
            if i + 1 < ncols:
                nx, nsp = cols[i + 1]
            else:
                nx, nsp = float(W), None
            for j, (y0, y1) in enumerate(sp):
                if nsp is not None and len(nsp) == len(sp):
                    n0, n1 = nsp[j]
                else:
                    n0, n1 = y0, y1
                path.moveTo(cx, y0)
                path.lineTo(nx, n0)
                path.lineTo(nx, n1)
                path.lineTo(cx, y1)
                path.closeSubpath()
        p.setPen(Qt.NoPen)
        p.setBrush(fill_col)
        p.drawPath(path)

        # 地平线描边
        line_path = QPainterPath()
        for m in range(ncols - 1):
            ax, a = cols[m]
            bx, b = cols[m + 1]
            if len(a) != len(b):
                continue
            for n in range(len(a)):
                if a[n][0] > 0.5 and abs(a[n][0] - b[n][0]) < 80:
                    line_path.moveTo(ax, a[n][0])
                    line_path.lineTo(bx, b[n][0])
                if a[n][1] < H - 0.5 and abs(a[n][1] - b[n][1]) < 80:
                    line_path.moveTo(ax, a[n][1])
                    line_path.lineTo(bx, b[n][1])
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(_rgba(126, 156, 210, 102), 1.0))
        p.drawPath(line_path)

        # 四个方向字
        dir_font = _font(14, bold=True)
        fm = QFontMetrics(dir_font)
        p.setFont(dir_font)
        for txt, az in (("北", 0), ("东", 90), ("南", 180), ("西", 270)):
            hp = sky.horizon_point(float(az), lat, lst)
            if hp is None:
                continue
            pp = view.world2pix_xy(hp[0], hp[1])
            if pp is None:
                continue
            px, py = pp
            if px < 10 or px > W - 10 or py < 10 or py > H - 10:
                continue
            below = alt_at(px, py + 24.0)
            ty = py + (22.0 if below < 0 else -22.0)
            label = t(txt)
            tw = fm.horizontalAdvance(label)
            rect = QRectF(px - tw / 2.0 - 5.0, ty - 9.0, tw + 10.0, 19.0)
            p.setPen(Qt.NoPen)
            p.setBrush(_rgba(6, 8, 12, 189))
            p.drawRoundedRect(rect, 4.0, 4.0)
            p.setPen(_rgba(206, 228, 255, 242))
            p.drawText(rect, int(Qt.AlignCenter), label)
        p.restore()

    # ================================================================== 绘制：提示文字
    def _draw_hint(self, p, W, H):
        if not self._hint:
            return
        p.save()
        p.setFont(_font(13))
        p.setPen(_rgba(95, 100, 112, 255))
        p.drawText(QRectF(0, 0, W, H), int(Qt.AlignCenter), self._hint)
        p.restore()

    # ================================================================== 右下角控件
    def _controls_layout(self, W, H):
        key = (W, H, self._panel_open, self._alpha_open,
               tuple(self._show.get(k, False) for k in LAYER_ORDER))
        if key == self._layout_sig and self._layout_cache is not None:
            return self._layout_cache
        f11 = _font(11)
        fm = QFontMetrics(f11)
        d = {}

        # --- 图层按钮（右下，bottom 44 / right 12）---
        bt = t("图层")
        btn_w = 10 + 6 + 5 + fm.horizontalAdvance(bt) + 10
        btn_h = 26
        btn = QRect(W - 12 - btn_w, H - 44 - btn_h, btn_w, btn_h)
        d["layers_btn"] = btn
        # --- 图层面板 ---
        maxw = 0
        for k in LAYER_ORDER:
            tw = fm.horizontalAdvance(t(LAYER_TEXTS[k]))
            maxw = max(maxw, 8 + 11 + 7 + tw + 8)
        pw = max(132, maxw) + 12
        ph = 6 * 26 + 12
        panel = QRect(W - 12 - pw, H - 44 - 32 - ph, pw, ph)
        d["panel"] = panel
        rows = []
        for i in range(6):
            rows.append(QRect(panel.x() + 6, panel.y() + 6 + i * 26, panel.width() - 12, 26))
        d["rows"] = rows

        # --- 透明度控件（bottom 78 / right 12）---
        ah = 26
        ax_right = W - 12
        abox = QRect(ax_right - (158 if self._alpha_open else 28), H - 78 - ah,
                     158 if self._alpha_open else 28, ah)
        d["alpha_box"] = abox
        icon_rect = QRect(abox.x() + abox.width() - 26, abox.y(), 26, ah)
        d["alpha_icon"] = icon_rect
        if self._alpha_open:
            slider = QRect(abox.x(), abox.y(), 92, ah)
            valrect = QRect(abox.x() + 92, abox.y(), 38, ah)
        else:
            slider = QRect(abox.x(), abox.y(), 0, 0)
            valrect = QRect(abox.x(), abox.y(), 0, 0)
        d["slider"] = slider
        d["valrect"] = valrect

        # --- 视野刻度（bottom 10 / right 14）---
        fw_, fh_ = 104, 26
        fbox = QRect(W - 14 - fw_, H - 10 - fh_, fw_, fh_)
        d["fov_box"] = fbox
        d["fov_minus"] = QRect(fbox.x(), fbox.y(), 26, fh_)
        d["fov_plus"] = QRect(fbox.x() + fw_ - 26, fbox.y(), 26, fh_)

        self._layout_sig = key
        self._layout_cache = d
        return d

    def _draw_alpha_control(self, p, lay):
        """右下角贴图透明度：收起只露图标，悬停展开滑条（10%~100%）。"""
        f11 = _font(11)
        hover = self._hover
        p.save()
        ab = lay["alpha_box"]
        icon = lay["alpha_icon"]
        dim = self._alpha_pct < 100
        open_ = self._alpha_open
        p.setPen(QPen(_rgba(120, 175, 255, 115) if dim else _rgba(255, 255, 255, 82 if hover == "alpha" else 46), 1.0))
        p.setBrush(_rgba(18, 20, 26, 235))
        p.drawRoundedRect(QRectF(ab), 7.0, 7.0)

        # 图标（16×16 视框里画）
        ic_col = _rgba(183, 212, 255, 255) if (open_ or dim) else _rgba(147, 160, 184, 255)
        ix = icon.x() + (icon.width() - 16) / 2.0
        iy = icon.y() + (icon.height() - 16) / 2.0
        p.save()
        p.translate(ix, iy)
        path = QPainterPath()
        path.addRoundedRect(QRectF(2.2, 2.2, 11.6, 11.6), 2.6, 2.6)
        p.setPen(QPen(ic_col, 1.25))
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)
        half = QPainterPath()
        half.moveTo(8.0, 2.2)
        half.lineTo(11.2, 2.2)
        half.arcTo(QRectF(11.2, 2.2, 2.6, 2.6), 90, -90)
        half.lineTo(13.8, 11.2)
        half.arcTo(QRectF(11.2, 11.2, 2.6, 2.6), 0, -90)
        half.lineTo(8.0, 13.8)
        half.closeSubpath()
        c2 = QColor(ic_col)
        c2.setAlpha(217)
        p.setPen(Qt.NoPen)
        p.setBrush(c2)
        p.drawPath(half)
        p.restore()

        if open_:
            val_c = _rgba(207, 224, 255, 255) if True else _rgba(147, 160, 184, 255)
            p.setFont(f11)
            p.setPen(val_c)
            vr = lay["valrect"]
            p.drawText(QRectF(vr.x(), vr.y(), vr.width() - 8, vr.height()),
                       int(Qt.AlignRight | Qt.AlignVCenter), "%d%%" % self._alpha_pct)
            sl = lay["slider"]
            track_x = sl.x() + 6.0
            track_w = sl.width() - 12.0
            thumb_x = track_x + track_w * ((self._alpha_pct - 10) / 90.0)
            cy = sl.y() + sl.height() / 2.0
            frac = (self._alpha_pct - 10) / 90.0
            p.setPen(Qt.NoPen)
            p.setBrush(_rgba(255, 255, 255, 56))
            p.drawRoundedRect(QRectF(track_x, cy - 2.0, track_w, 4.0), 2.0, 2.0)
            p.setBrush(QColor("#6aa6ff"))
            p.drawRoundedRect(QRectF(track_x, cy - 2.0, track_w * frac, 4.0), 2.0, 2.0)
            p.setPen(QPen(_rgba(255, 255, 255, 191), 1.0))
            p.setBrush(QColor("#7db0ff"))
            p.drawEllipse(QPointF(thumb_x, cy), 6.0, 6.0)
        p.restore()

    def _draw_controls(self, p, W, H):
        lay = self._controls_layout(W, H)
        f11 = _font(11)
        fm = QFontMetrics(f11)
        p.save()

        # ---- 视野刻度 ----
        fb = lay["fov_box"]
        hover = self._hover
        p.setOpacity(0.75)
        p.setPen(QPen(_rgba(255, 255, 255, 46), 1.0))
        p.setBrush(_rgba(18, 20, 26, 200))
        p.drawRoundedRect(QRectF(fb), 7.0, 7.0)
        p.setFont(f11)
        for key, txt in (("fov_minus", "−"), ("fov_plus", "+")):
            r = lay[key]
            if hover == key:
                p.setPen(Qt.NoPen)
                p.setBrush(_rgba(255, 255, 255, 22))
                p.drawRoundedRect(QRectF(r).adjusted(2, 2, -2, -2), 5.0, 5.0)
            p.setPen(_rgba(207, 224, 255, 255) if hover == key else _rgba(147, 160, 184, 255))
            p.drawText(QRectF(r), int(Qt.AlignCenter), txt)
        p.setPen(_rgba(147, 160, 184, 255))
        mid = QRectF(fb.x() + 26, fb.y(), fb.width() - 52, fb.height())
        p.drawText(mid, int(Qt.AlignCenter), _fmt_fov(self._fov))
        p.setOpacity(1.0)

        self._draw_alpha_control(p, lay)

        # ---- 图层按钮 ----
        btn = lay["layers_btn"]
        any_on = any(self._show.get(k, False) for k in LAYER_ORDER)
        hover_btn = (hover == "layers_btn")
        if any_on:
            p.setBrush(_rgba(44, 86, 158, 235))
            p.setPen(QPen(_rgba(120, 175, 255, 140), 1.0))
            tc = _rgba(234, 243, 255, 255)
            dc = _rgba(234, 243, 255, 255)
        else:
            p.setBrush(_rgba(18, 20, 26, 235))
            p.setPen(QPen(_rgba(255, 255, 255, 82 if hover_btn else 46), 1.0))
            tc = _rgba(207, 224, 255, 255) if hover_btn else _rgba(147, 160, 184, 255)
            dc = _rgba(147, 160, 184, 128)
        p.drawRoundedRect(QRectF(btn), 7.0, 7.0)
        p.setPen(Qt.NoPen)
        if any_on:
            p.setBrush(_rgba(234, 243, 255, 45))
            p.drawEllipse(QPointF(btn.x() + 13.0, btn.y() + btn.height() / 2.0), 4.5, 4.5)
        p.setBrush(dc)
        p.drawEllipse(QPointF(btn.x() + 13.0, btn.y() + btn.height() / 2.0), 3.0, 3.0)
        p.setFont(f11)
        p.setPen(tc)
        tx = btn.x() + 10 + 6 + 5
        p.drawText(QRectF(tx, btn.y(), btn.width() - (tx - btn.x()) - 6, btn.height()),
                   int(Qt.AlignLeft | Qt.AlignVCenter), t("图层"))

        # ---- 图层面板 ----
        if self._panel_open:
            pn = lay["panel"]
            p.setPen(Qt.NoPen)
            p.setBrush(_rgba(0, 0, 0, 70))
            p.drawRoundedRect(QRectF(pn).adjusted(-2, 0, 2, 4), 10.0, 10.0)
            p.setPen(QPen(_rgba(255, 255, 255, 41), 1.0))
            p.setBrush(_rgba(16, 18, 24, 247))
            p.drawRoundedRect(QRectF(pn), 9.0, 9.0)
            p.setFont(f11)
            for i, k in enumerate(LAYER_ORDER):
                r = lay["rows"][i]
                rh = (hover == ("layer_row", i))
                on = bool(self._show.get(k, False))
                if rh:
                    p.setPen(Qt.NoPen)
                    p.setBrush(_rgba(255, 255, 255, 18))
                    p.drawRoundedRect(QRectF(r), 6.0, 6.0)
                cb = QRectF(r.x() + 8.0, r.y() + (r.height() - 11) / 2.0, 11.0, 11.0)
                if on:
                    p.setPen(QPen(QColor("#7fb4ff"), 1.0))
                    p.setBrush(QColor("#5c9dff"))
                else:
                    p.setPen(QPen(_rgba(255, 255, 255, 89), 1.0))
                    p.setBrush(Qt.NoBrush)
                p.drawRoundedRect(cb, 3.0, 3.0)
                p.setPen(_rgba(234, 243, 255, 255) if (on or rh) else _rgba(147, 160, 184, 255))
                p.drawText(QRectF(r.x() + 8.0 + 11.0 + 7.0, r.y(),
                                  r.width() - 26.0, r.height()),
                           int(Qt.AlignLeft | Qt.AlignVCenter), t(LAYER_TEXTS[k]))

        p.restore()

    # ================================================================== 交互
    def _hit_control(self, pos):
        """返回命中的控件名（字符串/元组），没有返回 None。"""
        lay = self._controls_layout(self.width(), self.height())
        # 图层面板打开时压在最上层：它与透明度控件有 26px 重叠（与原 CSS 同坐标）
        if self._panel_open:
            for i in range(6):
                if lay["rows"][i].contains(pos):
                    return ("layer_row", i)
            if lay["panel"].contains(pos):
                return "panel_bg"
        if lay["layers_btn"].contains(pos):
            return "layers_btn"
        if self._alpha_open and lay["slider"].contains(pos):
            return "slider"
        if lay["alpha_box"].contains(pos):
            return "alpha"
        if lay["fov_minus"].contains(pos):
            return "fov_minus"
        if lay["fov_plus"].contains(pos):
            return "fov_plus"
        if lay["fov_box"].contains(pos):
            return "fov_box"
        return None

    def _set_alpha_from_x(self, x):
        lay = self._controls_layout(self.width(), self.height())
        sl = lay["slider"]
        track_x = sl.x() + 6.0
        track_w = max(1.0, sl.width() - 12.0)
        frac = (x - track_x) / track_w
        frac = max(0.0, min(1.0, frac))
        pct = int(round(10 + frac * 90))
        if pct != self._alpha_pct:
            self._alpha_pct = pct
            self._alpha = pct / 100.0
            self.update()

    def _toggle_layer(self, key):
        if key not in self._show:
            return
        self._show[key] = not bool(self._show[key])
        self._save_ui_state()
        self.update()

    def _save_ui_state(self):
        d = {k: bool(self._show.get(k, False)) for k in LAYER_ORDER}
        d["tile_alpha"] = int(self._alpha_pct)
        _save_ui(d)

    def _zoom_step(self, factor):
        """以视野中心为锚按倍率缩放（右下角 −/+ 按钮）。"""
        self.user_moved = True
        new_fov = max(FOV_MIN, min(FOV_MAX, self._fov * factor))
        if abs(new_fov - self._fov) < 1e-9:
            return
        self._fov = new_fov
        self._on_view_changed()

    def _close_alpha_anim(self):
        if not self._slider_drag:
            self._alpha_open = False
            self.update()

    def _clear_focus(self):
        if self._focus_uid:
            self._focus_uid = ""
            self.update()

    def _end_fast(self):
        if self._drag is not None:        # 还按着鼠标：不细化，松手后再来
            self._fast_timer.start(160)
            return
        if self._fast:
            self._fast = False
            self.update()

    def mousePressEvent(self, ev):
        if ev.button() != Qt.LeftButton:
            super().mousePressEvent(ev)
            return
        pos = ev.position().toPoint()
        W, H = self.width(), self.height()
        lay = self._controls_layout(W, H)

        # 点面板/按钮外 → 收起面板
        if self._panel_open:
            inside = (lay["panel"].contains(pos) or lay["layers_btn"].contains(pos))
            if not inside:
                self._panel_open = False
                self.update()
                ev.accept()
                return

        hit = self._hit_control(pos)
        if hit is not None:
            if isinstance(hit, tuple) and hit[0] == "layer_row":
                self._toggle_layer(LAYER_ORDER[hit[1]])
            elif hit == "layers_btn":
                self._panel_open = not self._panel_open
                self.update()
            elif hit == "slider":
                self._slider_drag = True
                self._set_alpha_from_x(pos.x())
            elif hit == "alpha":
                self._alpha_open = True
                self.update()
            elif hit == "fov_minus":
                self._zoom_step(1.0 / FOV_STEP)
            elif hit == "fov_plus":
                self._zoom_step(FOV_STEP)
            ev.accept()
            return

        # 圆点 → 弹窗
        if self._popup_uid:
            self._popup_uid = None
            self.update()
        uid = self._dot_at(pos)
        if uid is not None:
            self._popup_uid = uid
            self.update()
            ev.accept()
            return

        # 拖动平移
        self._drag = (pos, self._ra, self._dec, self._fov, W, H)
        self._dragged = False
        self.setCursor(Qt.ClosedHandCursor)
        ev.accept()

    def mouseMoveEvent(self, ev):
        pos = ev.position().toPoint()
        W, H = self.width(), self.height()
        lay = self._controls_layout(W, H)

        # 透明度控件：移上去展开、移开 320ms 收起（图层面板压在上面时不算）
        over_alpha = lay["alpha_box"].contains(pos)
        if self._panel_open and lay["panel"].contains(pos):
            over_alpha = False
        if over_alpha and not self._alpha_open:
            self._alpha_open = True
            self._alpha_close_timer.stop()
            self.update()
            lay = self._controls_layout(W, H)
        elif self._alpha_open and not over_alpha and not self._slider_drag:
            if not self._alpha_close_timer.isActive():
                self._alpha_close_timer.start(320)
        if over_alpha:
            self._alpha_close_timer.stop()

        # 悬停态（按钮/行/滑块）
        hov = None
        if self._panel_open:
            for i in range(6):
                if lay["rows"][i].contains(pos):
                    hov = ("layer_row", i)
                    break
        covered = self._panel_open and lay["panel"].contains(pos)
        if hov is None and not covered:
            if lay["layers_btn"].contains(pos):
                hov = "layers_btn"
            elif self._alpha_open and lay["slider"].contains(pos):
                hov = "slider"
            elif lay["alpha_box"].contains(pos):
                hov = "alpha"
            elif lay["fov_minus"].contains(pos):
                hov = "fov_minus"
            elif lay["fov_plus"].contains(pos):
                hov = "fov_plus"
        if hov != self._hover:
            self._hover = hov
            self.update()

        if self._slider_drag:
            self._set_alpha_from_x(pos.x())
            ev.accept()
            return

        if self._drag is not None:
            start, ra0, dec0, fov0, W0, H0 = self._drag
            dx = pos.x() - start.x()
            dy = pos.y() - start.y()
            if not self._dragged and (abs(dx) + abs(dy)) >= 3:
                self._dragged = True
                self.user_moved = True
                self._fast = True
                self._fast_timer.start(160)
            if self._dragged:
                view0 = TanView(ra0, dec0, fov0, W0, H0)
                ra, dec = view0.pix2world_xy(W0 * 0.5 - dx, H0 * 0.5 - dy)
                self._ra = ra
                self._dec = max(-89.999, min(89.999, dec))
                self._popup_uid = None
                self._fast = True              # 按住期间始终粗采样（每动一下重启定时）
                self._fast_timer.start(160)
                self._request_drag_frame()
            ev.accept()
            return

        # 光标
        clickable = hov is not None
        if clickable:
            self.setCursor(Qt.PointingHandCursor)
        else:
            self.setCursor(Qt.ArrowCursor)
        super().mouseMoveEvent(ev)

    def mouseReleaseEvent(self, ev):
        if ev.button() == Qt.LeftButton:
            if self._slider_drag:
                self._slider_drag = False
                self._save_ui_state()
                ev.accept()
                return
            if self._drag is not None:
                self._drag = None
                self._dragged = False
                self.setCursor(Qt.ArrowCursor)
                self._fast_timer.start(20)     # 稍后把拖动粗渲染换成细渲染
                ev.accept()
                return
        super().mouseReleaseEvent(ev)

    def leaveEvent(self, ev):
        if self._alpha_open and not self._slider_drag:
            self._alpha_close_timer.start(320)
        if self._hover is not None:
            self._hover = None
            self.update()
        super().leaveEvent(ev)

    def wheelEvent(self, ev):
        delta = ev.angleDelta().y()
        if delta == 0:
            super().wheelEvent(ev)
            return
        notches = delta / 120.0
        self.user_moved = True
        new_fov = self._fov * (0.9 ** notches)
        new_fov = max(FOV_MIN, min(FOV_MAX, new_fov))
        if abs(new_fov - self._fov) < 1e-9:
            ev.accept()
            return
        W, H = self.width(), self.height()
        mx = ev.position().x()
        my = ev.position().y()
        # 缩放的锚点：让鼠标下的那个天体停在原像素上。TAN 投影对两端的切平面
        # 尺度不对称（cos δ 不同），直接套对称公式会有零点几度偏移，所以用
        # 「按新视场投影 → 像素误差平移中心」迭代 3 次收敛到亚像素。
        view = TanView(self._ra, self._dec, self._fov, W, H)
        ra_m, dec_m = view.pix2world_xy(mx, my)
        ra_c, dec_c = self._ra, self._dec
        for _ in range(4):
            v_new = TanView(ra_c, dec_c, new_fov, W, H)
            p1 = v_new.world2pix_xy(ra_m, dec_m)
            if p1 is None:
                break
            dx = p1[0] - mx
            dy = p1[1] - my
            if abs(dx) < 0.05 and abs(dy) < 0.05:
                break
            ra_c, dec_c = v_new.pix2world_xy(W * 0.5 + dx, H * 0.5 + dy)
        self._ra = float(ra_c) % 360.0
        self._dec = max(-89.999, min(89.999, float(dec_c)))
        self._fov = new_fov
        self._fast = True
        self._fast_timer.start(160)
        self._popup_uid = None
        self._request_drag_frame()
        ev.accept()
