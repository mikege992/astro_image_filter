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
from urllib.parse import quote

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

import catalog as cat
import project_model as pm
import ui_metrics as M
from qt_ui_kit import Edit

from . import coords

# 与「拍摄计划」工具同一个源：国内可直连，瓦片约 40KB / 0.3 秒
SURVEY = "https://hips.china-vo.org/m/CDS_P_DSS2_color"
DEFAULT_FOV = 3.0          # 搜到目标后拉近到多少度
CACHE_MB = 400             # 底图瓦片本地缓存上限
DEFAULT_FOV_WH = (2.24, 3.99)   # 帧记录没带视场时按这个贴（本机 S30 Pro 实测值）


class SkymapPage(QWidget):
    """星图页。网页与浏览器内核**首次进入本页时才创建** —— 启动速度不受影响。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("skymapPage")
        self._view = None
        self._built = False
        self._fitted = False
        self._note_timer = QTimer(self)
        self._note_timer.setSingleShot(True)
        self._note_timer.timeout.connect(lambda: self.note.setText(""))
        self._build()

    # ------------------------------------------------------------------ 界面
    def _build(self):
        lay = QVBoxLayout(self)
        lay.setContentsMargins(M.GAP_LG, M.GAP_SM, M.GAP_LG, M.GAP_LG)
        lay.setSpacing(M.GAP_SM)

        bar = QHBoxLayout()
        bar.setSpacing(M.TOOL_GAP)
        self.search = Edit(parent=self, placeholder="搜目标名 / 编号，回车定位")
        self.search.returnPressed.connect(self._on_search)
        bar.addWidget(self.search, 1)
        self.note = QLabel("", self)
        self.note.setStyleSheet("color:#8a8a94;font-size:12px;")
        bar.addWidget(self.note, 0)
        lay.addLayout(bar)

        self.holder = QLabel("正在连接星图…", self)
        self.holder.setAlignment(Qt.AlignCenter)
        self.holder.setStyleSheet("color:#5f6470;font-size:13px;")
        lay.addWidget(self.holder, 1)

    # -------------------------------------------------------------- 生命周期
    def showEvent(self, ev):
        super().showEvent(ev)
        if not self._built:
            self._built = True
            QTimer.singleShot(0, self._build_view)
        else:
            QTimer.singleShot(0, self._push_projects)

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

        html = os.path.join(os.path.dirname(os.path.abspath(__file__)), "viewer.html")
        view.setUrl(QUrl.fromLocalFile(html))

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
        except Exception:
            traceback.print_exc()

    def _on_load_finished(self, ok):
        if not ok:
            return
        self._push_projects()

    # -------------------------------------------------------------- 项目上星图
    def _push_projects(self):
        if self._view is None:
            return
        rows = self._collect()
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
            return []
        out = []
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
            out.append({"id": str(p.get("id") or name), "name": name,
                        "ra": round(pair[0], 5), "dec": round(pair[1], 5),
                        "info": constellation,
                        "fw": round(fw, 4), "fh": round(fh, 4),
                        "url": SkymapPage._cover_url(p),
                        "mtime": str(p.get("modified") or "")})
        return out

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
        """这张照片占多大天区 —— 用帧记录里的视场；没记录就按本机机型实测值。"""
        for g in proj.get("sessions") or []:
            if not isinstance(g, dict):
                continue
            for f in g.get("frames") or []:
                if not isinstance(f, dict):
                    continue
                fx, fy = f.get("fov_x"), f.get("fov_y")
                if (isinstance(fx, (int, float)) and isinstance(fy, (int, float))
                        and fx > 0 and fy > 0):
                    return float(fx), float(fy)
        return DEFAULT_FOV_WH

    @staticmethod
    def _cover_url(proj):
        """封面缩略图给网页用。没有封面的项目返回空串（那边退回画点）。"""
        path = str(proj.get("cover_file") or "").strip()
        if not path or not os.path.isfile(path):
            return ""
        try:
            return "file:///" + quote(path.replace("\\", "/"))
        except Exception:
            return ""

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
        self.note.setText(text)
        self._note_timer.start(2500)
