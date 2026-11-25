# -*- coding: utf-8 -*-
"""④ 星图页 —— 把项目按目标坐标自动贴到真实星图上。

底图与「拍摄计划」工具同源：Aladin Lite + 国家天文台 China-VO 的 DSS2 彩色
巡天瓦片。看到的星点、星云都是巡天照片，不是程序画的点。

这一页只读：不写任何项目数据；没有坐标的项目不上图（不猜位置）。
"""

import json
import math
import os
import traceback

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

import catalog as cat
import project_model as pm
import ui_metrics as M
from qt_ui_kit import Edit

from . import coords, tiles

# 与「拍摄计划」工具同一个源：国内可直连，瓦片约 40KB / 0.3 秒
SURVEY = "https://hips.china-vo.org/m/CDS_P_DSS2_color"
DEFAULT_FOV = 3.0          # 搜到目标后拉近到多少度
CACHE_MB = 400             # 底图瓦片本地缓存上限
DEFAULT_FOV_WH = (2.24, 3.99)   # 帧记录没带视场时按这个贴（本机 S30 Pro 实测值）
SEARCH_W = 216                  # 悬浮搜索框宽（够放「NGC 7000」这类编号即可）
SEARCH_H = 35                   # 输入框自身固定 33 高，卡片再容 1px 边


class SkymapPage(QWidget):
    """星图页。网页与浏览器内核**首次进入本页时才创建** —— 启动速度不受影响。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("skymapPage")
        self._view = None
        self._built = False
        self._fitted = False
        self._warmer = None
        self._note_timer = QTimer(self)
        self._note_timer.setSingleShot(True)
        self._note_timer.timeout.connect(self._clear_note)
        self._build()

    # ------------------------------------------------------------------ 界面
    def _build(self):
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        self.holder = QLabel("正在连接星图…", self)
        self.holder.setAlignment(Qt.AlignCenter)
        self.holder.setStyleSheet("color:#5f6470;font-size:13px;")
        lay.addWidget(self.holder, 1)

        # 搜索框做成压在地图上的小浮层：不占一行高度，整块画面交给星图。
        # 底色由外层小卡片画（输入框自己是透明底，否则 qfluentwidgets 会把它涂回主题色）
        self.card = QWidget(self)
        self.card.setObjectName("skySearchCard")
        self.card.setAttribute(Qt.WA_StyledBackground, True)
        self.card.setStyleSheet(
            "#skySearchCard { background: rgba(18, 20, 26, 238);"
            " border: 1px solid rgba(255, 255, 255, 46); border-radius: 8px; }")
        self.card.setFixedSize(SEARCH_W, SEARCH_H)

        self.search = Edit(parent=self.card, placeholder="搜目标 / 编号")
        self.search.setToolTip("输目标名或编号，回车定位；也认「赤经 赤纬」")
        self.search.setGeometry(1, 1, SEARCH_W - 2, SEARCH_H - 2)
        self.search.setStyleSheet(
            "QLineEdit { background: transparent; border: none;"
            " padding: 0 8px; color: #e6ecf6; font-size: 12px; }")
        pal = self.search.palette()
        pal.setColor(QPalette.PlaceholderText, QColor(150, 158, 174))
        self.search.setPalette(pal)
        self.search.returnPressed.connect(self._on_search)
        self.card.hide()            # 星图建好才放出来；没有内核时不留一个空框

        self.note = QLabel("", self)
        self.note.setAttribute(Qt.WA_StyledBackground, True)
        self.note.setStyleSheet(
            "color:#d8e0ee;font-size:12px;background:rgba(16,18,24,228);"
            "border-radius:6px;padding:4px 9px;")
        self.note.hide()

    # -------------------------------------------------------------- 生命周期
    def showEvent(self, ev):
        super().showEvent(ev)
        if not self._built:
            self._built = True
            QTimer.singleShot(0, self._build_view)
        else:
            QTimer.singleShot(0, self._push_projects)
            QTimer.singleShot(0, self._push_feather)   # 设置里可能刚改过
            QTimer.singleShot(0, self._push_site)      # 观测地点同上

    def _build_view(self):
        try:
            from PySide6.QtWebEngineCore import QWebEngineProfile, QWebEngineSettings
            from PySide6.QtWebEngineWidgets import QWebEngineView
        except Exception:
            traceback.print_exc()
            self.holder.setText("这台机器上的运行环境缺少星图组件，星图页无法显示")
            return

        self._setup_profile(QWebEngineProfile)
        view = QWebEngineView(self)
        st = view.settings()
        # 网页是本地文件，必须放行远程瓦片请求，否则底图永远空白
        st.setAttribute(QWebEngineSettings.WebAttribute.JavascriptEnabled, True)
        st.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, True)
        st.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls, True)
        view.loadFinished.connect(self._on_load_finished)

        lay = self.layout()
        lay.removeWidget(self.holder)
        self.holder.hide()
        lay.addWidget(view, 1)
        self._view = view
        self.card.show()
        self._place_overlay()       # 网页是后建的，压回去，否则浮层被盖住

        html = os.path.join(os.path.dirname(os.path.abspath(__file__)), "viewer.html")
        view.setUrl(QUrl.fromLocalFile(html))

    # ------------------------------------------------------- 悬浮搜索框定位
    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        self._place_overlay()

    def _place_overlay(self):
        x, y = M.GAP_LG, M.GAP_MD
        self.card.move(x, y)
        self.note.adjustSize()
        self.note.move(x, y + SEARCH_H + M.GAP_XS)
        self._lift_overlay()

    def _lift_overlay(self):
        """浮层必须一直在这块网页之上（网页重排会把自己提到前面）。"""
        self.card.raise_()
        if self.note.isVisible():
            self.note.raise_()

    @staticmethod
    def _setup_profile(profile_cls):
        """底图瓦片存到本机，第二次看同一片天区直接读盘。失败不影响显示。"""
        try:
            prof = profile_cls.defaultProfile()
            try:
                prof.setHttpCacheType(profile_cls.HttpCacheType.DiskHttpCache)
                prof.setHttpCacheMaximumSize(CACHE_MB * 1024 * 1024)
            except Exception:
                pass
            try:
                path = os.path.join(pm.config_dir(), "skymap_cache")
                os.makedirs(path, exist_ok=True)
                prof.setHttpCachePath(path)
            except Exception:
                pass
            # 右下角两个开关（坐标网 / 地面）的状态存在网页的 localStorage 里；
            # 不指定持久目录的话默认是「下次启动就忘」，用户每次进来都得重开。
            try:
                store = os.path.join(pm.config_dir(), "skymap_store")
                os.makedirs(store, exist_ok=True)
                prof.setPersistentStoragePath(store)
            except Exception:
                pass
        except Exception:
            traceback.print_exc()

    def _on_load_finished(self, ok):
        if not ok:
            return
        self._push_projects()
        self._push_feather()
        self._push_site()
        self._place_overlay()       # 网页接管焦点后会把自己提到前面，浮层再压一次

    # ---------------------------------------------------------- 贴图边缘柔化
    def _push_feather(self):
        """把「全局设置 → 界面与显示 → 星图贴图」里的柔化宽度发给网页。"""
        if self._view is None:
            return
        try:
            js = "window.aifSetFeather(%d);" % int(pm.skymap_feather())
            self._view.page().runJavaScript(js)
        except Exception:
            traceback.print_exc()

    def set_feather(self, pct):
        """设置页改完即时生效（没建网页时只记在磁盘，下次进来自然读得到）。

        ⚠️ 这里**不**负责落盘：写配置只有 `pm.set_skymap_feather()` 一个出口。
        """
        if self._view is None:
            return
        try:
            self._view.page().runJavaScript(
                "window.aifSetFeather(%d);" % int(pm.normalize_skymap_feather(pct)))
        except Exception:
            traceback.print_exc()

    # -------------------------------------------------------------- 观测地点
    def _push_site(self):
        """把「地面」层要用的观测地点发给网页（地平线画在哪儿由它算）。"""
        if self._view is None:
            return
        try:
            lat, lon = pm.skymap_site()
            self._safe_js("window.aifSetSite(%f,%f);" % (lat, lon))
        except Exception:
            traceback.print_exc()

    def set_site(self, lat, lon):
        """设置页改完地点即时生效（没建网页时只记在磁盘）。

        ⚠️ 同样不落盘：写配置只有 `pm.set_skymap_site()` 一个出口。
        """
        if self._view is None:
            return
        try:
            self._safe_js("window.aifSetSite(%f,%f);"
                          % (pm.normalize_skymap_lat(lat),
                             pm.normalize_skymap_lon(lon)))
        except Exception:
            traceback.print_exc()

    # -------------------------------------------------------------- 项目上星图
    def _push_projects(self):
        if self._view is None:
            return
        rows, projs = self._collect()
        if not rows:
            return
        js = "window.aifAddProjects(%s);" % json.dumps(rows, ensure_ascii=False)
        try:
            self._view.page().runJavaScript(js)
        except Exception:
            traceback.print_exc()
            return
        if not self._fitted:
            self._fitted = True
            self._fit_all(rows)
        self._warm(projs)

    def _warm(self, projs):
        """后台把「原图 → 高清贴图」补齐；每转好一张就替换网页上那张。

        首次进星图页要解二十几张原图（每张几十 MB），跑在主线程会把界面冻住，
        所以丢后台串行做；底图本身也要几秒才铺满，这段时间正好用上。
        """
        todo = [(uid, p) for uid, p, hit in projs if not hit]
        if not todo:
            return
        if self._warmer is None:
            self._warmer = tiles.Warmer(self)
        self._warmer.start(todo, self._on_tile_ready)

    def _on_tile_ready(self, uid, url):
        if self._view is None:
            return
        self._safe_js("window.aifSetTile(%s,%s);"
                      % (json.dumps(uid, ensure_ascii=False),
                         json.dumps(url, ensure_ascii=False)))

    def _fit_all(self, rows):
        """打开就先落在「最近改过的那个项目」上。

        项目散在全天，一屏装不下；落在最近拍的那个，一进来就是自己刚弄完的东西，
        圆点在眼前也看得见。想鸟瞰全部滚一下滚轮即可。

        为什么要连发两次：底图刚就绪时画布还没量完尺寸，这个时刻设的视野会被
        随后的首次布局顶回去。两次都成功也只是把视野设成同一个值，没有副作用。
        """
        try:
            newest = max(rows, key=lambda r: r.get("mtime") or "")
            js = "window.aifGoto(%f,%f,%f);" % (newest["ra"], newest["dec"], 22.0)
        except Exception:
            traceback.print_exc()
            return
        for delay_ms in (1500, 4000):
            QTimer.singleShot(delay_ms, lambda s=js: self._safe_js(s))

    def _safe_js(self, js):
        if self._view is None:
            return
        try:
            self._view.page().runJavaScript(js)
        except Exception:
            pass

    @staticmethod
    def _collect():
        """项目库 → 星图标记。

        坐标来源按可靠性依次退让（与详情页漂移图同一套口径）：
          1. 项目里手填的赤经赤纬；
          2. 扫描留下的帧记录（真实拍摄位置，一项目取所有帧的圆周平均；
             马赛克会落在整片中间，正是想要的位置）；
          3. 实在没有坐标的，读一帧的文件头补（只读一帧，不逐帧开文件）；
          4. 项目名查星表兜底。
        四级都拿不到 → 该项目不上图，**不猜位置**。
        """
        try:
            projects = pm.load_library()
        except Exception:
            traceback.print_exc()
            return [], []
        out, kept = [], []
        for p in projects or []:
            if not isinstance(p, dict):
                continue
            t = p.get("target") or {}
            name = str(t.get("name") or p.get("name") or "").strip()
            if not name:
                continue
            pair = SkymapPage._where(p)
            if pair is None:
                continue
            # 帧头缺坐标时有些设备会写 0/0，那不是真位置（几内亚湾上空），剔掉
            if abs(pair[0]) < 1e-6 and abs(pair[1]) < 1e-6:
                continue
            constellation = str(t.get("constellation") or "").strip()
            fw, fh = SkymapPage._fov_of(p)
            uid = str(p.get("id") or name)
            hit = tiles.quick_url(p)
            kept.append((uid, p, bool(hit)))
            out.append({"id": uid, "name": name,
                        "ra": round(pair[0], 5), "dec": round(pair[1], 5),
                        "info": constellation,
                        "fw": round(fw, 4), "fh": round(fh, 4),
                        # 命中高清缓存就直接用；没命中先拿缩略图顶上，后台补高清
                        "url": hit or SkymapPage._thumb_url(p),
                        "mtime": str(p.get("modified") or "")})
        return out, kept

    @staticmethod
    def _where(proj):
        t = proj.get("target") or {}
        pair = coords.parse_pair(t.get("ra"), t.get("dec"))
        if pair is not None:
            return pair
        pair = SkymapPage._from_frames(proj)
        if pair is not None:
            return pair
        return SkymapPage._from_catalog(t.get("name") or proj.get("name"))

    @staticmethod
    def _circ_mean(ras, decs):
        """赤经按圆周平均 —— 跨 0° 时算术平均会跳到 180° 外。"""
        s = sum(math.sin(math.radians(r)) for r in ras)
        c = sum(math.cos(math.radians(r)) for r in ras)
        return math.degrees(math.atan2(s, c)) % 360.0, sum(decs) / len(decs)

    @staticmethod
    def _from_frames(proj):
        ras, decs, spare = [], [], ""
        for g in proj.get("sessions") or []:
            if not isinstance(g, dict):
                continue
            for f in g.get("frames") or []:
                if not isinstance(f, dict):
                    continue
                ra, dec = f.get("ra"), f.get("dec")
                if isinstance(ra, (int, float)) and isinstance(dec, (int, float)):
                    ras.append(float(ra))
                    decs.append(float(dec))
                elif not spare:
                    spare = str(f.get("path") or "")
        if ras:
            return SkymapPage._circ_mean(ras, decs)
        if spare:
            return SkymapPage._from_header(spare)
        return None

    @staticmethod
    def _from_header(path):
        """只读一帧的头（前 64 个块），拿到指向就返回。文件不在就跳过。"""
        try:
            if not path or not os.path.isfile(path):
                return None
            from project_model import frames as F
            ra, dec, _fx, _fy = F.pointing_from_cards(F.read_fits_cards(path))
            if ra is None or dec is None:
                return None
            return float(ra) % 360.0, float(dec)
        except Exception:
            return None

    @staticmethod
    def _from_catalog(name):
        try:
            info = cat.lookup_object(name)
        except Exception:
            return None
        if not info:
            return None
        try:
            return float(info["ra_deg"]) % 360.0, float(info["dec_deg"])
        except Exception:
            return None

    @staticmethod
    def _fov_of(proj):
        """这张照片占多大天区 = 单帧视场 + 全部帧的散布范围。

        只按单帧算，拼接出来的作品会被严重低估：本机实测 NGC 6960 实际 4.1°×4.7°，
        按单帧只有 2.24°×3.99°（不到四分之一）。所以取全部帧中心的包围盒，再加一帧。
        单帧项目（M31、M 42 这类）帧都在原地，算出来与单帧一致，不受影响。
        """
        fw, fh = DEFAULT_FOV_WH
        got = False
        ras, decs = [], []
        for g in proj.get("sessions") or []:
            if not isinstance(g, dict):
                continue
            for f in g.get("frames") or []:
                if not isinstance(f, dict):
                    continue
                if not got:
                    fx, fy = f.get("fov_x"), f.get("fov_y")
                    if (isinstance(fx, (int, float)) and isinstance(fy, (int, float))
                            and fx > 0 and fy > 0):
                        fw, fh = float(fx), float(fy)
                        got = True
                ra, dec = f.get("ra"), f.get("dec")
                if isinstance(ra, (int, float)) and isinstance(dec, (int, float)):
                    ra, dec = float(ra), float(dec)
                    # 帧头缺坐标时有些设备会写 0/0，别让它把包围盒撑到赤道去
                    if abs(ra) < 1e-6 and abs(dec) < 1e-6:
                        continue
                    ras.append(ra)
                    decs.append(dec)
        if len(ras) < 2:
            return fw, fh
        cosd = math.cos(math.radians(sum(decs) / len(decs)))
        if abs(cosd) < 1e-4:
            return fw, fh
        base = ras[0]
        xs = [((r - base + 180.0) % 360.0 - 180.0) * cosd for r in ras]
        return fw + abs(max(xs) - min(xs)), fh + abs(max(decs) - min(decs))

    @staticmethod
    def _thumb_url(proj):
        """素材的 480×640 封面缩略图 —— 原图还没转好、或原图缺失时的退路。"""
        path = str(proj.get("cover_file") or "").strip()
        if not path or not os.path.isfile(path):
            return ""
        return tiles.file_url(path)

    # ------------------------------------------------------------------ 搜索
    def _on_search(self):
        text = (self.search.text() or "").strip()
        if not text or self._view is None:
            return
        info = None
        try:
            info = cat.lookup_object(text)
        except Exception:
            info = None
        if info:
            ra, dec = float(info["ra_deg"]), float(info["dec_deg"])
            label = str(info.get("name") or text)
        else:
            parts = text.replace("，", " ").replace(",", " ").split()
            pair = coords.parse_pair(parts[0], parts[1]) if len(parts) == 2 else None
            if pair is None:
                self._say("没找到「%s」" % text)
                return
            ra, dec = pair
            label = "%.3f° / %.3f°" % (ra, dec)
        js = "window.aifGoto(%f,%f,%f);" % (ra, dec, DEFAULT_FOV)
        try:
            self._view.page().runJavaScript(js)
        except Exception:
            traceback.print_exc()
            return
        self._say(label)

    def _say(self, text):
        if not text:
            self._clear_note()
            return
        self.note.setText(text)
        self._place_overlay()
        self.note.show()
        self.note.raise_()
        self._note_timer.start(2500)

    def _clear_note(self):
        self.note.setText("")
        self.note.hide()
