# -*- coding: utf-8 -*-
"""project_lib_qt.detail.groupmap —— 详情页「天区门槛漂移图」。

用户 2026-10-15 定案、2026-10-16 改位置：这张图**并在成品预览卡里**，是预览卡的
三个视图之一（原始帧 / 漂移图 / 成品图）。

它回答的问题是「**门槛切在哪、切完各片成品的画幅有多大**」：

  · **底层 = 原始帧分布**：每一帧画一个取景框（边长＝一整幅视场，中心＝该帧指向），
    只描边不填色，颜色**按所属分组**区分 —— 叠出来的「边」就是素材实际覆盖的天区，
    同色的一片就是最终会合成到一起的那一片。
  · **上层 = 分组结果**：每个分组在外面套一个**统一亮蓝色**的框，边长按**处理卡里的
    画幅档**折算（最小化＝交集 / 重心＝避开未覆盖角 / 最大化＝并集），所以框有多大
    就等于那一片出片时的画幅有多大。
  · **尺子 = 门槛框**：灰白虚线，边长＝视场 × 门槛%，以质心为锚；门槛数字一动它就变
    （纯内存重画，不等「重新分组」；真分组仍要点按钮）。

⚠️ 口径沿革：v3.1.37 首版画的是「每帧一个小散点」，6109 个点挤成一团、看不出取景
范围；用户 2026-10-17 指出「按夜画的框不对，要按原始帧分布画，分组结果统一亮蓝」，
v3.1.39 改成现在这样。

数据来源与成本：每帧的中心坐标只能**读帧头**得到（`pm.frame_pointing`）。NGC 1499
马赛克 6109 帧实测约 2.9s（J 盘）→ 必须**后台线程**读，读完**落盘缓存**
（`<过程文件目录>/group_map.json`，只存坐标，约 250KB）；素材与分组没变就直接用缓存，
进页面秒开。缓存失效判据＝帧清单指纹（路径 + 夜标签 + 组号 的 md5）。

（本模块是 `project_lib_qt/detail/` 的第五个 mixin，由 `page.ProjectDetailView` 组装。）
"""
import hashlib
import json
import math
import os
import threading

from PySide6.QtCore import QObject, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

import project_model as pm

# 图高下限（8pt 栅格，25 格）。v3.1.38 起漂移图**不再定死 200**：它和原始帧 /
# 成品图并列为预览卡的一个视图，切过去就吃满整张卡（`QSizePolicy.Expanding`），
# 这里只保一个「再挤也别小于 200」的下限。
GROUPMAP_H = 200
# 缓存（落在项目的过程文件目录；只存坐标，不存像素）
_CACHE_NAME = "group_map.json"
# v3.1.39：点从 (x, y, 夜) 变 (x, y, 夜, 组号) —— 旧缓存结构对不上，版本 +1 作废
_CACHE_V = 2
# 同一分组一种颜色，按组号循环；深色底上取中高明度。
# ★ 刻意**不含蓝青系** —— 蓝青留给「分组画幅」的亮蓝框，否则两种蓝叠在一起就分不清
#   哪条线是帧框、哪条是分组框（v3.1.39 首版就是被 #60cdff 撞花了）。
_GROUP_COLORS = ("#ffd60a", "#ff9f0a", "#30d158", "#bf5af2",
                 "#ff6b81", "#e5c07b", "#ff453a", "#c8c8c8")
# 没分到组的帧（组号 < 0）用这个灰
_NO_GROUP_COLOR = "#7a7a7a"
# 分组结果**统一**一个亮蓝（用户 2026-10-17 定：不按夜拆色）
_GROUP_COLOR = "#00c8ff"
# 门槛框：灰白虚线（用户 2026-10-17 定：原方案的「白／灰门槛框」，不用黄）
_TOL_COLOR = "#d8d8d8"
# 图例最多列几组（再多折叠成「+N 组」）
_LEGEND_MAX = 6


def _canvas_extent(mode, span_x, span_y, fx, fy):
    """该组按「画幅」档折算出的成品画幅大小（度）。

    Args:
        mode: `min` / `cog` / `max`，对应处理卡里的画幅下拉。
        span_x, span_y: 该组内帧指向的跨度（度）。
        fx, fy: 一整幅视场（度）。

    Returns:
        (宽, 高)：该组出片时的画幅在角度上的边长；`min` 档可能压到 0。
    """
    if mode == "min":                       # 最小化：全体帧公共交集
        return max(fx - span_x, 0.0), max(fy - span_y, 0.0)
    if mode == "cog":                       # 重心：避开未覆盖角（介于交集与并集之间）
        return max(fx - span_x / 2.0, 0.0), max(fy - span_y / 2.0, 0.0)
    return fx + span_x, fy + span_y         # 最大化：全体帧并集


class GroupMapView(QWidget):
    """天区门槛漂移图：逐帧取景框（按分组着色）+ 分组亮蓝框 + 门槛框（尺子）。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("groupMapView")
        self.setMinimumHeight(GROUPMAP_H)
        # v3.1.38：竖直方向**可拉伸** —— 切到「漂移图预览」时它就是预览卡的主体，
        # 铺满整块区域（原先 `setFixedHeight` 把它钉在 200 高，多出来的高度全白）。
        # 水平方向仍忽略 sizeHint —— 宽度纯由卡片分，防内容撑宽（v3.1.33 的教训）。
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Expanding)
        self._pts = []          # [(x_deg, y_deg, 夜序号, 组号)]，相对质心
        self._nights = []       # ["2026-09-12", ...]
        self._gboxes = []       # [(cx, cy, 宽, 高, 组号)] —— 每个分组一个亮蓝框
        self._fx = self._fy = 0.0      # 一整幅视场（逐帧框的边长）
        self._hx = self._hy = 0.0      # 门槛框边长 ＝ 视场 × 门槛%
        self._tol_pct = 0.0
        self._canvas_mode = "max"      # 画幅档：min / cog / max
        self._state = "empty"   # empty / loading / ready
        self._msg = ""

    # ---------------- 数据入口 ---------------- #
    def set_loading(self, msg="正在读取帧头…"):
        self._state = "loading"
        self._msg = msg
        self._pts = []
        self._gboxes = []
        self.update()

    def set_empty(self, msg):
        self._state = "empty"
        self._msg = msg
        self._pts = []
        self._gboxes = []
        self.update()

    def set_points(self, pts, nights, fx, fy, tol_pct=0.0, canvas_mode="max"):
        """灌入投影后的点。`pts` ＝ [(x_deg, y_deg, 夜序号, 组号)]，已相对质心。

        `fx` / `fy` 是**一整幅视场**（度）—— 逐帧取景框的边长；门槛框由它乘门槛%
        派生，所以改门槛时只调 `set_tol` 就够，不必重灌数据。
        """
        self._pts = list(pts)
        self._nights = list(nights)
        self._fx, self._fy = float(fx), float(fy)
        self._tol_pct = float(tol_pct)
        self._hx = self._fx * self._tol_pct / 100.0
        self._hy = self._fy * self._tol_pct / 100.0
        self._canvas_mode = canvas_mode or "max"
        self._rebuild_boxes()
        self._state = "ready"
        self._msg = ""
        self.update()

    def set_tol(self, tol_pct):
        """门槛改了 → 只换门槛框尺寸并重画（纯内存，不重读素材）。"""
        pct = float(tol_pct)
        hx, hy = self._fx * pct / 100.0, self._fy * pct / 100.0
        if (abs(hx - self._hx) < 1e-9 and abs(hy - self._hy) < 1e-9
                and abs(pct - self._tol_pct) < 1e-12):
            return
        self._hx, self._hy = hx, hy
        self._tol_pct = pct
        if self._state == "ready":
            self.update()

    def set_canvas_mode(self, mode):
        """处理卡里的画幅档变了 → 只重算分组框，不动门槛（纯内存）。"""
        mode = mode or "max"
        if mode == self._canvas_mode:
            return
        self._canvas_mode = mode
        self._rebuild_boxes()
        if self._state == "ready":
            self.update()

    # ---------------- 内部：分组框 ---------------- #
    def _rebuild_boxes(self):
        """按组号聚合帧点 → 每组一个框；框大小由画幅档折算。"""
        acc = {}
        for x, y, _ni, gi in self._pts:
            if gi < 0:
                continue
            a = acc.get(gi)
            if a is None:
                acc[gi] = [x, x, y, y]
            else:
                if x < a[0]:
                    a[0] = x
                elif x > a[1]:
                    a[1] = x
                if y < a[2]:
                    a[2] = y
                elif y > a[3]:
                    a[3] = y
        out = []
        for gi in sorted(acc):
            x0, x1, y0, y1 = acc[gi]
            bw, bh = _canvas_extent(self._canvas_mode, x1 - x0, y1 - y0,
                                    self._fx, self._fy)
            if bw <= 0 or bh <= 0:          # 最小化档被压没了：这一组画不出画幅
                continue
            out.append(((x0 + x1) / 2.0, (y0 + y1) / 2.0, bw, bh, gi))
        self._gboxes = out

    # ---------------- 绘制 ---------------- #
    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        w, h = max(1, self.width()), max(1, self.height())
        # 底：比卡片再深一档的圆角块（内嵌区的观感），边框与卡片同色系
        p.setPen(QPen(QColor("#3a3a3a"), 1))
        p.setBrush(QBrush(QColor("#232323")))
        p.drawRoundedRect(QRectF(0.5, 0.5, w - 1.0, h - 1.0), 6.0, 6.0)

        f = QFont(self.font())
        f.setPixelSize(11)
        p.setFont(f)

        if self._state != "ready" or not self._pts:
            p.setPen(QPen(QColor("#9a9a9a")))
            p.drawText(self.rect(), Qt.AlignCenter,
                       self._msg or ("正在读取帧头…" if self._state == "loading"
                                     else "还没有帧组 —— 先扫描素材"))
            return

        # 可视范围：逐帧框 / 分组框 / 门槛框，三者取并（框的**半边**也要算进去，
        # 否则靠边的框会被裁掉一半）
        hfx, hfy = self._fx / 2.0, self._fy / 2.0
        max_x = max([abs(x) + hfx for x, _y, _n, _g in self._pts] + [self._hx / 2.0, 1e-6])
        max_y = max([abs(y) + hfy for _x, y, _n, _g in self._pts] + [self._hy / 2.0, 1e-6])
        for gx, gy, bw, bh, _g in self._gboxes:
            max_x = max(max_x, abs(gx) + bw / 2.0)
            max_y = max(max_y, abs(gy) + bh / 2.0)
        pad = 18.0
        # 每方向留 12% 余量，框不至于贴着边框
        s = min((w - 2 * pad) / (2.0 * max_x * 1.12),
                (h - 2 * pad) / (2.0 * max_y * 1.12))
        cx0, cy0 = w / 2.0, h / 2.0

        def rect_of(x, y, bw, bh):
            """(中心, 宽, 高) → 屏幕矩形。屏幕 y 向下，故上下取反。"""
            tl = QPointF(cx0 + (x - bw / 2.0) * s, cy0 - (y + bh / 2.0) * s)
            br = QPointF(cx0 + (x + bw / 2.0) * s, cy0 - (y - bh / 2.0) * s)
            return QRectF(tl, br)

        # ① 原始帧分布：**每帧一个取景框**，只描边不填色，颜色按**所属分组**区分。
        #    框内是空的，所以中间区域留白、边线在「实际覆盖到的边缘」叠成一道亮边；
        #    同一片天区的帧是同色的，不同片一眼就能分开。
        n = len(self._pts)
        alpha = 22 if n <= 2000 else (14 if n <= 5000 else 10)
        if (not hasattr(self, "_frame_pens")
                or getattr(self, "_frame_alpha", None) != alpha):
            pens = []
            for c in _GROUP_COLORS:
                col = QColor(c)
                col.setAlpha(alpha)
                pens.append(QPen(col, 0.8))
            col = QColor(_NO_GROUP_COLOR)
            col.setAlpha(alpha)
            self._frame_pens = pens
            self._frame_pen_none = QPen(col, 0.8)
            self._frame_alpha = alpha
        pens = self._frame_pens
        pen_none = self._frame_pen_none
        p.setBrush(Qt.NoBrush)
        for x, y, _ni, gi in self._pts:
            p.setPen(pen_none if gi < 0 else pens[gi % len(pens)])
            p.drawRect(rect_of(x, y, self._fx, self._fy))

        # ② 分组结果：每组一个**统一亮蓝**框，边长＝该片成品画幅（按画幅档折算）
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(_GROUP_COLOR), 2.6))
        for gx, gy, bw, bh, _g in self._gboxes:
            p.drawRect(rect_of(gx, gy, bw, bh))

        # ③ 门槛框（尺子）：边长 ＝ 视场 × 门槛%，以质心为锚（质心在画布中心）
        if self._hx > 0 and self._hy > 0:
            p.setPen(QPen(QColor(_TOL_COLOR), 1.2, Qt.DashLine))
            p.setBrush(Qt.NoBrush)
            p.drawRect(rect_of(0.0, 0.0, self._hx, self._hy))

        # ④ 右下角：读数
        p.setPen(QPen(QColor("#cfcfcf")))
        txt = "门槛 %g%% ｜ 视场 %.3f° × %.3f° ｜ %d 组（画幅%s）｜ %d 帧 / %d 夜" % (
            self._tol_pct, self._fx, self._fy, len(self._gboxes),
            pm.CANVAS_VALUES.get(self._canvas_mode, self._canvas_mode).split("：")[0],
            len(self._pts), len(self._nights))
        p.drawText(QRectF(8, h - 22, w - 16, 16), Qt.AlignRight | Qt.AlignVCenter, txt)

        # ⑤ 左下角：分组图例（每组一色）+ 亮蓝说明
        lx, ly = 10.0, h - 12.0
        total_g = max([g for _x, _y, _n, g in self._pts] + [-1]) + 1
        for gi in range(min(total_g, _LEGEND_MAX)):
            col = QColor(_GROUP_COLORS[gi % len(_GROUP_COLORS)])
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(col))
            p.drawRect(QRectF(lx, ly - 8.0, 8.0, 8.0))
            p.setPen(QPen(QColor("#9a9a9a")))
            p.drawText(QPointF(lx + 12.0, ly), "组%d" % (gi + 1))
            lx += 42.0
        if total_g > _LEGEND_MAX:
            p.setPen(QPen(QColor("#9a9a9a")))
            p.drawText(QPointF(lx, ly), "+%d 组" % (total_g - _LEGEND_MAX))
            lx += 46.0
        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(QColor(_GROUP_COLOR)))
        p.drawRect(QRectF(lx, ly - 8.0, 8.0, 8.0))
        p.setPen(QPen(QColor("#9a9a9a")))
        p.drawText(QPointF(lx + 12.0, ly), "分组画幅")


class _MapReader(QObject):
    """后台读帧头的结果回传口（emit 在子线程，Qt 会自动排队到主线程）。"""

    done = Signal(object)       # [(ra, dec, night, fx, fy, 组号), ...]


class _GroupMapMixin:
    """漂移图的数据准备：缓存读写 + 后台读帧头 + 与门槛框 / 画幅档联动。"""

    # ---------------- 帧清单 / 缓存 ---------------- #
    def _groupmap_rows(self):
        """项目里所有可用帧 → [(path, 夜标签, 组号)]。

        夜标签取所属拍摄批次的日期；组号＝`sessions` 的下标（分组结果就是它）。
        """
        rows = []
        for gi, s in enumerate(((self.proj or {}).get("sessions") or [])):
            if not isinstance(s, dict):
                continue
            night = str(s.get("date") or "")
            for f in (s.get("frames") or []):
                p = f.get("path") if isinstance(f, dict) else None
                if p:
                    rows.append((p, night, gi))
        return rows

    @staticmethod
    def _groupmap_fp(rows):
        """帧清单指纹 —— 素材增删 / 换夜 / **重新分组**（组号或顺序变）即失效。"""
        h = hashlib.md5()
        for p, n, gi in rows:
            h.update(p.encode("utf-8", "ignore"))
            h.update(b"\0")
            h.update((n or "").encode("utf-8", "ignore"))
            h.update(b"\1")
            h.update(str(gi).encode("ascii", "ignore"))
            h.update(b"\2")
        return h.hexdigest()

    def _groupmap_cache_path(self):
        try:
            d = pm.process_dir_of(self.proj)
        except Exception:
            d = ""
        return os.path.join(d, _CACHE_NAME) if d else ""

    def _groupmap_read_cache(self, fp):
        p = self._groupmap_cache_path()
        if not p or not os.path.isfile(p):
            return None
        try:
            with open(p, encoding="utf-8") as fh:
                d = json.load(fh)
        except Exception:
            return None
        if not isinstance(d, dict) or d.get("v") != _CACHE_V or d.get("fp") != fp:
            return None
        pts = d.get("pts")
        nights = d.get("nights")
        if not isinstance(pts, list) or not isinstance(nights, list):
            return None
        try:
            pts = [(float(a), float(b), int(c), int(g)) for a, b, c, g in pts]
        except (TypeError, ValueError):
            return None
        return {"pts": pts, "nights": [str(x) for x in nights],
                "fx": float(d.get("fx") or 0.0), "fy": float(d.get("fy") or 0.0)}

    def _groupmap_write_cache(self, fp, pts, nights, fx, fy):
        p = self._groupmap_cache_path()
        if not p:
            return
        try:
            os.makedirs(os.path.dirname(p), exist_ok=True)
            tmp = p + ".tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump({"v": _CACHE_V, "fp": fp, "fx": fx, "fy": fy,
                           "nights": nights,
                           "pts": [[round(a, 5), round(b, 5), c, g]
                                   for a, b, c, g in pts]},
                          fh)
            os.replace(tmp, p)          # 先 .tmp 再替换（与 pm.save_stack_result 同规矩）
        except Exception:
            pass                        # 缓存写不进不算错：下次重读而已

    # ---------------- 装配 / 启动 ---------------- #
    def _groupmap_start(self):
        """进详情页时调用：有缓存直接画，没有就后台读帧头。"""
        view = getattr(self, "gmap", None)
        if view is None:
            return
        self._groupmap_wire_canvas()
        rows = self._groupmap_rows()
        if not rows:
            view.set_empty("还没有帧组 —— 先扫描素材")
            return
        fp = self._groupmap_fp(rows)
        cached = self._groupmap_read_cache(fp)
        if cached:
            self._groupmap_show(cached)
            return
        view.set_loading("正在读取帧头…（约 %d 帧）" % len(rows))
        self._groupmap_read_async(rows, fp)

    def _groupmap_wire_canvas(self):
        """把「画幅」下拉接到图上 —— 切一档，分组框大小立刻跟着变（幂等）。"""
        if getattr(self, "_groupmap_canvas_wired", False):
            return
        cb = (getattr(self, "_w", {}) or {}).get("canvas")
        if cb is None:
            return
        try:
            cb.currentTextChanged.connect(lambda _t: self._groupmap_sync_canvas())
            self._groupmap_canvas_wired = True
        except Exception:
            pass

    def _groupmap_read_async(self, rows, fp):
        reader = _MapReader()
        # 信号跨线程 → 默认队列连接，槽在主线程执行
        reader.done.connect(lambda pts, f=fp: self._groupmap_on_read(pts, f))
        self._groupmap_reader = reader        # 持引用，别让 GC 收掉

        def _work():
            out = []
            for path, night, gi in rows:
                try:
                    ra, dec, fx, fy = pm.frame_pointing(path)
                except Exception:
                    continue
                if ra is None or dec is None:
                    continue
                out.append((float(ra), float(dec), night,
                            float(fx or 0.0), float(fy or 0.0), gi))
            try:
                reader.done.emit(out)
            except RuntimeError:
                pass                          # 页面已销毁：静默丢弃

        threading.Thread(target=_work, name="groupmap-read",
                         daemon=True).start()

    def _groupmap_on_read(self, raw, fp):
        """子线程读完 → 投影 → 画 + 落缓存（都在主线程做，量很小）。"""
        view = getattr(self, "gmap", None)
        if view is None or not raw:
            if view is not None and not raw:
                view.set_empty("读不到帧头里的指向坐标（RA/DEC）")
            return
        data = _project_points(raw)
        if data is None:
            view.set_empty("帧头里没有可用的视场信息")
            return
        pts, nights, fx, fy = data
        self._groupmap_last = {"pts": pts, "nights": nights, "fx": fx, "fy": fy}
        self._groupmap_write_cache(fp, pts, nights, fx, fy)
        self._groupmap_show(self._groupmap_last)

    def _groupmap_show(self, data):
        """把投影结果画到图上；门槛框用框里当前的值、分组框用画幅档当前的值。

        ⚠️ 必须在这里留一份 `self._groupmap_last` —— 门槛 / 画幅联动都要用它。
        **缓存命中的路径也会走到这**（不经过 `_groupmap_on_read`），漏了这一步就会
        出现「读盘进页面时改门槛、框不动」。
        """
        view = getattr(self, "gmap", None)
        if view is None or not data:
            return
        self._groupmap_last = data
        fx, fy = float(data.get("fx") or 0.0), float(data.get("fy") or 0.0)
        pct = self._groupmap_tol_pct()
        view.set_points(data["pts"], data["nights"], fx, fy, pct,
                        self._groupmap_canvas_mode())

    def _groupmap_tol_pct(self):
        """门槛框里的当前值（读不到就用项目存的值，再不行用默认）。"""
        try:
            t = (self.tol_edit.text() or "").strip()
            if t:
                return pm.normalize_pointing_tol(float(t))
        except Exception:
            pass
        try:
            return pm.normalize_pointing_tol((self.proj or {}).get("pointing_tol_pct"))
        except Exception:
            return pm.DEFAULT_POINTING_TOL_PCT

    def _groupmap_canvas_mode(self):
        """处理卡里的画幅档（min / cog / max）；读不到按默认「最大化」。"""
        try:
            txt = (self._w["canvas"].currentText() or "").strip()
            for k, v in pm.CANVAS_VALUES.items():
                if v == txt:
                    return k
        except Exception:
            pass
        return "max"

    def _groupmap_sync_tol(self):
        """门槛框数字变了 → 只改门槛框（纯内存）。缓存没读过时什么都不做。"""
        view = getattr(self, "gmap", None)
        data = getattr(self, "_groupmap_last", None)
        if view is None or not data:
            return
        try:
            view.set_tol(self._groupmap_tol_pct())
        except Exception:
            pass

    def _groupmap_sync_canvas(self):
        """画幅档变了 → 只重算分组框大小（纯内存）。"""
        view = getattr(self, "gmap", None)
        if view is None:
            return
        try:
            view.set_canvas_mode(self._groupmap_canvas_mode())
        except Exception:
            pass


def _project_points(raw):
    """[(ra,dec,night,fx,fy,组号)] → ([(x,y,夜序号,组号)], [夜名], fx, fy)，以质心为原点。

    投影用 (dRA·cosδ, dDec)（度）—— 与 `pm._ang_offsets_deg` 同一口径，
    但要**带符号**（那个函数返回 abs，画图会丢方向）。夜名按**日期先后**排，
    与 `_GROUP_COLORS` 的顺序一一对应。
    """
    if not raw:
        return None
    nights = []
    for _ra, _dec, night, _fx, _fy, _g in raw:
        if night not in nights:
            nights.append(night)
    nights.sort()                      # 按日期先后，图上颜色顺序才稳定
    idx = {n: i for i, n in enumerate(nights)}

    # 质心（简单平均；指向聚簇尺度远小于球面尺度，够用）
    ra0 = sum(r[0] for r in raw) / len(raw)
    dec0 = sum(r[1] for r in raw) / len(raw)
    cosd = math.cos(math.radians(dec0))
    pts = []
    for ra, dec, night, _fx, _fy, gi in raw:
        x = pm._ang_sep_signed(ra, ra0) * cosd
        y = dec - dec0
        pts.append((x, y, idx[night], int(gi)))
    # 视场取「非零值的众数」—— 同批帧通常同尺寸，个别缺字段的帧不该拉偏门槛
    fx = _mode_fov([r[3] for r in raw])
    fy = _mode_fov([r[4] for r in raw])
    if fx <= 0 or fy <= 0:
        return None
    return pts, nights, fx, fy


def _mode_fov(vals):
    """一批视场值里取出现次数最多的那个（忽略 0）；全 0 → 0。"""
    cnt = {}
    for v in vals:
        if v > 0:
            k = round(float(v), 4)
            cnt[k] = cnt.get(k, 0) + 1
    if not cnt:
        return 0.0
    return max(cnt.items(), key=lambda kv: (kv[1], -kv[0]))[0]
