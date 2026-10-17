# -*- coding: utf-8 -*-
"""project_lib_qt.detail.groupmap —— 详情页「天区门槛漂移图」（v3.1.37）。

用户 2026-10-15 定案、2026-10-16 改位置：这张图**并在成品预览卡里**（同屏上下两块：
上面成品预览、下面漂移图），不再是门槛行下面「点小按钮就地展开」的块。

它回答的问题是「**门槛切在哪**」：把每一帧的拍摄指向按 (dRA·cosδ, dDec) 投到平面上，
按**拍摄夜**着色；图上叠一个与门槛同尺寸的虚线方框当尺子 —— 门槛数字一动，方框
立刻跟着变（纯内存重画，不等「重新分组」；真分组仍要点按钮）。

数据来源与成本：每帧的中心坐标只能**读帧头**得到（`pm.frame_pointing`）。NGC 1499
马赛克 6109 帧实测约 6~7s（J 盘）→ 必须**后台线程**读，读完**落盘缓存**
（`<过程文件目录>/group_map.json`，只存坐标，约 150KB）；素材没变就直接用缓存，
进页面秒开。缓存失效判据＝帧清单指纹（路径 + 夜标签的 md5）。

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
_CACHE_V = 1
# 同一夜一种颜色，按夜的先后循环；深色底上取中高明度
_NIGHT_COLORS = ("#60cdff", "#ffb900", "#9d7bff", "#6ccb5f",
                 "#ff8c66", "#ff6ea9", "#4fd1c5", "#b9b9b9")
# 图例最多列几夜（再多折叠成「+N 夜」）
_LEGEND_MAX = 6


class GroupMapView(QWidget):
    """天区门槛漂移图：散点（按夜着色）+ 门槛方框（尺子）。只读、无交互。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("groupMapView")
        self.setMinimumHeight(GROUPMAP_H)
        # v3.1.38：竖直方向**可拉伸** —— 切到「漂移图预览」时它就是预览卡的主体，
        # 铺满整块区域（原先 `setFixedHeight` 把它钉在 200 高，多出来的高度全白）。
        # 水平方向仍忽略 sizeHint —— 宽度纯由卡片分，防内容撑宽（v3.1.33 的教训）。
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Expanding)
        self._pts = []          # [(x_deg, y_deg, 夜序号)]，相对质心
        self._nights = []       # ["2026-09-12", ...]
        self._hx = self._hy = 0.0
        self._tol_pct = 0.0
        self._state = "empty"   # empty / loading / ready
        self._msg = ""

    # ---------------- 数据入口 ---------------- #
    def set_loading(self, msg="正在读取帧头…"):
        self._state = "loading"
        self._msg = msg
        self._pts = []
        self.update()

    def set_empty(self, msg):
        self._state = "empty"
        self._msg = msg
        self._pts = []
        self.update()

    def set_points(self, pts, nights, hx, hy, tol_pct=0.0):
        """灌入投影后的点。`pts` ＝ [(x_deg, y_deg, 夜序号)]，已相对质心。"""
        self._pts = list(pts)
        self._nights = list(nights)
        self._hx, self._hy = float(hx), float(hy)
        self._tol_pct = float(tol_pct)
        self._state = "ready"
        self._msg = ""
        self.update()

    def set_tol(self, hx, hy, tol_pct=0.0):
        """门槛改了 → 只换方框尺寸并重画（纯内存，不重读素材）。"""
        if (abs(hx - self._hx) < 1e-9 and abs(hy - self._hy) < 1e-9):
            return
        self._hx, self._hy = float(hx), float(hy)
        self._tol_pct = float(tol_pct)
        if self._state == "ready":
            self.update()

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

        pad = 20.0
        max_x = max([abs(x) for x, _y, _n in self._pts] + [self._hx, 1e-6])
        max_y = max([abs(y) for _x, y, _n in self._pts] + [self._hy, 1e-6])
        # 每方向都留 15% 余量，方框不至于贴着边框
        s = min((w - 2 * pad) / (2.0 * max_x * 1.15),
                (h - 2 * pad) / (2.0 * max_y * 1.15))
        cx, cy = w / 2.0, h / 2.0

        def to_px(x, y):
            return QPointF(cx + x * s, cy - y * s)      # 屏幕 y 向下 → 取负

        # ① 门槛方框（尺子）：边长 ＝ 门槛 hx × hy，以质心为锚（质心在画布中心）
        if self._hx > 0 and self._hy > 0:
            bw, bh = self._hx * s, self._hy * s
            p.setPen(QPen(QColor("#ffb900"), 1, Qt.DashLine))
            p.setBrush(Qt.NoBrush)
            p.drawRect(QRectF(cx - bw / 2.0, cy - bh / 2.0, bw, bh))

        # ② 散点：每帧一个，按夜上色
        p.setPen(Qt.NoPen)
        r = 2.0 if len(self._pts) < 1500 else 1.4
        for x, y, ni in self._pts:
            col = QColor(_NIGHT_COLORS[ni % len(_NIGHT_COLORS)])
            col.setAlpha(170)               # 叠得越多越亮 —— 密集处自己会「烧出来」
            p.setBrush(QBrush(col))
            p.drawEllipse(to_px(x, y), r, r)

        # ③ 右上角：门槛读数
        p.setPen(QPen(QColor("#cfcfcf")))
        txt = "门槛 %g%% ｜ %.3f° × %.3f° ｜ %d 帧 / %d 夜" % (
            self._tol_pct, self._hx, self._hy, len(self._pts), len(self._nights))
        p.drawText(QRectF(8, 6, w - 16, 16), Qt.AlignRight | Qt.AlignVCenter, txt)

        # ④ 左下角：夜图例
        p.setPen(QPen(QColor("#9a9a9a")))
        lx, ly = 10.0, h - 12.0
        for i, nm in enumerate(self._nights[:_LEGEND_MAX]):
            col = QColor(_NIGHT_COLORS[i % len(_NIGHT_COLORS)])
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(col))
            p.drawEllipse(QPointF(lx + 3.0, ly - 3.0), 3.0, 3.0)
            p.setPen(QPen(QColor("#9a9a9a")))
            # 夜标签只取「月-日」5 字：批次的 date 可能是跨夜名（如
            # `2026-09-12~2026-10-11`），整串会把图例挤成一团
            tag = nm[5:10] if len(nm) >= 10 else nm
            p.drawText(QPointF(lx + 10.0, ly), tag)
            lx += 10.0 + 6.0 * len(tag) + 14.0
        if len(self._nights) > _LEGEND_MAX:
            p.setPen(QPen(QColor("#9a9a9a")))
            p.drawText(QPointF(lx, ly), "+%d 夜" % (len(self._nights) - _LEGEND_MAX))


class _MapReader(QObject):
    """后台读帧头的结果回传口（emit 在子线程，Qt 会自动排队到主线程）。"""

    done = Signal(object)       # [(ra, dec, night, fx, fy), ...]


class _GroupMapMixin:
    """漂移图的数据准备：缓存读写 + 后台读帧头 + 与门槛框联动。"""

    # ---------------- 帧清单 / 缓存 ---------------- #
    def _groupmap_rows(self):
        """项目里所有可用帧 → [(path, 夜标签)]。夜标签取所属拍摄批次的日期。"""
        rows = []
        for s in ((self.proj or {}).get("sessions") or []):
            if not isinstance(s, dict):
                continue
            night = str(s.get("date") or "")
            for f in (s.get("frames") or []):
                p = f.get("path") if isinstance(f, dict) else None
                if p:
                    rows.append((p, night))
        return rows

    @staticmethod
    def _groupmap_fp(rows):
        """帧清单指纹 —— 素材增删 / 换夜即失效。"""
        h = hashlib.md5()
        for p, n in rows:
            h.update(p.encode("utf-8", "ignore"))
            h.update(b"\0")
            h.update((n or "").encode("utf-8", "ignore"))
            h.update(b"\1")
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
            pts = [(float(a), float(b), int(c)) for a, b, c in pts]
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
                           "pts": [[round(a, 5), round(b, 5), c] for a, b, c in pts]},
                          fh)
            os.replace(tmp, p)          # 先 .tmp 再替换（与 pm.save_stack_result 同规矩）
        except Exception:
            pass                        # 缓存写不进不算错：下次重读而已

    # ---------------- 装配 / 启动 ---------------- #
    def _groupmap_paint_ready(self):
        return bool(self.proj) and getattr(self, "gmap", None) is not None

    def _groupmap_start(self):
        """进详情页时调用：有缓存直接画，没有就后台读帧头。"""
        view = getattr(self, "gmap", None)
        if view is None:
            return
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

    def _groupmap_read_async(self, rows, fp):
        reader = _MapReader()
        # 信号跨线程 → 默认队列连接，槽在主线程执行
        reader.done.connect(lambda pts, f=fp: self._groupmap_on_read(pts, f))
        self._groupmap_reader = reader        # 持引用，别让 GC 收掉

        def _work():
            out = []
            for path, night in rows:
                try:
                    ra, dec, fx, fy = pm.frame_pointing(path)
                except Exception:
                    continue
                if ra is None or dec is None:
                    continue
                out.append((float(ra), float(dec), night,
                            float(fx or 0.0), float(fy or 0.0)))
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
        """把投影结果画到图上；门槛方框用框里当前的值。

        ⚠️ 必须在这里留一份 `self._groupmap_last` —— 门槛联想（`_groupmap_sync_tol`）
        要用它算方框。**缓存命中的路径也会走到这**（不经过 `_groupmap_on_read`），
        漏了这一步就会出现「读盘进页面时改门槛、方框不动」。
        """
        view = getattr(self, "gmap", None)
        if view is None or not data:
            return
        self._groupmap_last = data
        fx, fy = float(data.get("fx") or 0.0), float(data.get("fy") or 0.0)
        pct = self._groupmap_tol_pct()
        view.set_points(data["pts"], data["nights"],
                        fx * pct / 100.0, fy * pct / 100.0, pct)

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

    def _groupmap_sync_tol(self):
        """门槛框数字变了 → 只改方框（纯内存）。缓存没读过时什么都不做。"""
        view = getattr(self, "gmap", None)
        data = getattr(self, "_groupmap_last", None)
        if view is None or not data:
            return
        try:
            fx, fy = float(data.get("fx") or 0.0), float(data.get("fy") or 0.0)
            pct = self._groupmap_tol_pct()
            view.set_tol(fx * pct / 100.0, fy * pct / 100.0, pct)
        except Exception:
            pass


def _project_points(raw):
    """[(ra,dec,night,fx,fy)] → ([(x,y,夜序号)], [夜名], fx, fy)，以质心为原点。

    投影用 (dRA·cosδ, dDec)（度）—— 与 `pm._ang_offsets_deg` 同一口径，
    但要**带符号**（那个函数返回 abs，画图会丢方向）。夜名按**首次出现顺序**排，
    与 `_NIGHT_COLORS` 的顺序一一对应。
    """
    if not raw:
        return None
    nights = []
    for _ra, _dec, night, _fx, _fy in raw:
        if night not in nights:
            nights.append(night)
    nights.sort()                      # 按日期先后，图上颜色顺序才稳定
    idx = {n: i for i, n in enumerate(nights)}

    # 质心（简单平均；指向聚簇尺度远小于球面尺度，够用）
    ra0 = sum(r[0] for r in raw) / len(raw)
    dec0 = sum(r[1] for r in raw) / len(raw)
    cosd = math.cos(math.radians(dec0))
    pts = []
    for ra, dec, night, _fx, _fy in raw:
        x = pm._ang_sep_signed(ra, ra0) * cosd
        y = dec - dec0
        pts.append((x, y, idx[night]))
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
