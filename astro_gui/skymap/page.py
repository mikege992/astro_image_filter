# -*- coding: utf-8 -*-
"""④ 星图页 —— 把项目按目标坐标自动贴到真实星图上。

底图与「拍摄计划」工具同源：Aladin Lite + 国家天文台 China-VO 的 DSS2 彩色
巡天瓦片。看到的星点、星云都是巡天照片，不是程序画的点。

这一页只读：不写任何项目数据；没有坐标的项目不上图（不猜位置）。

修订：v3.1.225 2026-12-08 启动时静默预建网页，避免首次打开星图时主窗口闪一下。
       v3.1.227 2026-12-10 切页时用上一页画面短暂遮盖网页首次绘制的黑屏。
"""

from i18n import t  # i18n
import json
import math
import os
import time
import traceback

from PySide6.QtCore import QPoint, Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget

import catalog as cat
import project_model as pm
import ui_metrics as M
from qt_ui_kit import Edit, PBtn

from . import coords, tiles

# 与「拍摄计划」工具同一个源：国内可直连，瓦片约 40KB / 0.3 秒
SURVEY = "https://hips.china-vo.org/m/CDS_P_DSS2_color"
DEFAULT_FOV = 3.0          # 搜到目标后拉近到多少度
CACHE_MB = 400             # 底图瓦片本地缓存上限
DEFAULT_FOV_WH = (2.24, 3.99)   # 帧记录没带视场时按这个贴（本机 S30 Pro 实测值）
SEARCH_W = 216                  # 悬浮搜索框宽（够放「NGC 7000」这类编号即可）
SEARCH_H = 35                   # 输入框自身固定 33 高，卡片再容 1px 边
BAR_W = 330                     # 底部时间条宽（「设定 2026-11-25 17:02:31」＋坐标）
BAR_H = 28                      # 与输入控件同高
PANEL_W = 384                   # 时间 / 地点面板宽
SPEED_STEPS = (1, 60, 600)      # 时间快进倍率；1 = 不动（v3.1.195）

_CSS_CLOCK = "color:#e6ecf6;background:transparent;font-size:12px;"
_CSS_CLOCK_SET = "color:#e8b96a;background:transparent;font-size:12px;"
_CSS_SITE = "color:#98a5bb;background:transparent;font-size:12px;"
_CSS_TITLE = "color:#cdd6e6;background:transparent;font-size:12px;font-weight:600;"
_CSS_MODE = "color:#7f8ba0;background:transparent;font-size:11px;"
_CSS_FIELD = "color:#9aa6ba;background:transparent;font-size:12px;"
_CSS_HINT = "color:#7f8ba0;background:transparent;font-size:11px;"
_CSS_ERR = "color:#e08a6a;background:transparent;font-size:11px;"
_CSS_SPEED = ("QPushButton:checked { background: rgba(44, 86, 158, 235);"
              " border: 1px solid rgba(120, 175, 255, 150); color: #eaf3ff; }")

# 面板里认得的日期 / 时间写法（用户手打，宽一点没坏处）
_DT_FMT = ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d %H")


class _Clickable(QWidget):
    """整块卡片都能点（里面的 QLabel 不吃鼠标事件，会冒泡到这里）。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.on_click = None

    def mousePressEvent(self, ev):
        if ev.button() == Qt.LeftButton and callable(self.on_click):
            self.on_click()
        super().mousePressEvent(ev)


class _Scrim(QWidget):
    """面板打开时铺满整页的透明挡板：点空白处收起面板。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.on_click = None

    def mousePressEvent(self, ev):
        if callable(self.on_click):
            self.on_click()
        ev.accept()



class SkymapPage(QWidget):
    """星图页。网页与浏览器内核**首次进入本页时才创建** —— 启动速度不受影响。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("skymapPage")
        self._view = None
        self._built = False
        self._fitted = False
        self._warmer = None
        self._t_override = None     # None = 跟随电脑时钟；否则是设定的毫秒时间戳
        self._clock_mode = None     # 上次显示的是「实际」还是「设定」，只在变时改样式
        self._note_timer = QTimer(self)
        self._note_timer.setSingleShot(True)
        self._note_timer.timeout.connect(self._clear_note)
        self._clock = QTimer(self)
        self._clock.setInterval(1000)
        self._clock.timeout.connect(self._refresh_clock)
        # 快进：每秒把设定时刻往前推 speed 秒（v3.1.195）。1 = 不走表
        self._speed = 1
        self._speed_timer = QTimer(self)
        self._speed_timer.setInterval(1000)
        self._speed_timer.timeout.connect(self._tick_speed)
        self._build()

    # ------------------------------------------------------------------ 界面
    def _build(self):
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        self.holder = QLabel(t("正在连接星图…"), self)
        self.holder.setAlignment(Qt.AlignCenter)
        self.holder.setStyleSheet("color:#5f6470;font-size:13px;")
        lay.addWidget(self.holder, 1)

        # 切页占位：网页首次绘制会先清成纯黑（约 0.1 秒），用上一页画面盖住。
        # 必须是顶层透明输入窗口 —— 页面内的 QLabel 会被网页原生层压住。
        self.placeholder = QLabel(
            self, Qt.ToolTip | Qt.FramelessWindowHint | Qt.WindowTransparentForInput)
        self.placeholder.setObjectName("skySwitchPlaceholder")
        self.placeholder.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.placeholder.setFocusPolicy(Qt.NoFocus)
        self.placeholder.setScaledContents(True)
        self.placeholder.setStyleSheet("background:#101114;")
        self.placeholder.hide()
        self._placeholder_ready = False

        # 搜索框做成压在地图上的小浮层：不占一行高度，整块画面交给星图。
        # 底色由外层小卡片画（输入框自己是透明底，否则 qfluentwidgets 会把它涂回主题色）
        self.card = QWidget(self)
        self.card.setObjectName("skySearchCard")
        self.card.setAttribute(Qt.WA_StyledBackground, True)
        self.card.setStyleSheet(
            "#skySearchCard { background: rgba(18, 20, 26, 238);"
            " border: 1px solid rgba(255, 255, 255, 46); border-radius: 8px; }")
        self.card.setFixedSize(SEARCH_W, SEARCH_H)

        self.search = Edit(parent=self.card, placeholder=t("搜目标 / 编号"))
        self.search.setToolTip(t("输目标名或编号，回车定位；也认「赤经 赤纬」"))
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

        self._build_timebar()

    # ------------------------------------------------------ 时间 / 观测地点
    def _build_timebar(self):
        """底部中间：一条实时时钟 + 观测地点，点开就能改。

        星图里唯一跟「现在几点、站在哪儿」有关的是「地面」层（地平线会随时间转），
        原先既没地方看也没地方调，用户只能猜地平线对不对。
        """
        self.timebar = _Clickable(self)
        self.timebar.setObjectName("skyTimeBar")
        self.timebar.setAttribute(Qt.WA_StyledBackground, True)
        self.timebar.setStyleSheet(
            "#skyTimeBar { background: rgba(18, 20, 26, 238);"
            " border: 1px solid rgba(255, 255, 255, 46); border-radius: 8px; }")
        self.timebar.setCursor(Qt.PointingHandCursor)
        self.timebar.setFixedSize(BAR_W, BAR_H)
        self.timebar.on_click = self._toggle_panel

        hb = QHBoxLayout(self.timebar)
        hb.setContentsMargins(M.GAP_MD, 0, M.GAP_MD, 0)
        hb.setSpacing(M.GAP_SM)
        self.lb_clock = QLabel("", self.timebar)
        self.lb_clock.setStyleSheet(_CSS_CLOCK)
        sep = QFrame(self.timebar)
        sep.setFrameShape(QFrame.VLine)
        sep.setFixedSize(1, 12)
        sep.setStyleSheet("background: rgba(255, 255, 255, 40); border: none;")
        self.lb_site = QLabel("", self.timebar)
        self.lb_site.setStyleSheet(_CSS_SITE)
        hb.addWidget(self.lb_clock)
        hb.addWidget(sep)
        hb.addWidget(self.lb_site)
        hb.addStretch(1)
        self.timebar.hide()

        self.scrim = _Scrim(self)
        self.scrim.on_click = self._close_panel
        self.scrim.hide()

        self.panel = QWidget(self)
        self.panel.setObjectName("skyTimePanel")
        self.panel.setAttribute(Qt.WA_StyledBackground, True)
        self.panel.setStyleSheet(
            "#skyTimePanel { background: rgba(20, 22, 28, 246);"
            " border: 1px solid rgba(255, 255, 255, 52); border-radius: 10px; }")
        self.panel.setFixedWidth(PANEL_W)

        v = QVBoxLayout(self.panel)
        v.setContentsMargins(M.GAP_MD, M.GAP_MD, M.GAP_MD, M.GAP_MD)
        v.setSpacing(M.GAP_SM)

        r0 = QHBoxLayout()
        r0.setContentsMargins(0, 0, 0, 0)
        r0.setSpacing(M.GAP_SM)
        r0.addWidget(self._plabel(t("时间与观测地点"), title=True))
        r0.addStretch(1)
        self.lb_mode = QLabel("", self.panel)
        self.lb_mode.setStyleSheet(_CSS_MODE)
        r0.addWidget(self.lb_mode)
        v.addLayout(r0)

        r1 = QHBoxLayout()
        r1.setContentsMargins(0, 0, 0, 0)
        r1.setSpacing(M.GAP_SM)
        r1.addWidget(self._plabel(t("日期")))
        self.ed_date = Edit(parent=self.panel)
        self.ed_date.setFixedSize(112, M.CTRL_H)
        self.ed_date.setPlaceholderText("2026-11-25")
        r1.addWidget(self.ed_date)
        r1.addWidget(self._plabel(t("时间")))
        self.ed_time = Edit(parent=self.panel)
        self.ed_time.setFixedSize(78, M.CTRL_H)
        self.ed_time.setPlaceholderText("22:00")
        r1.addWidget(self.ed_time)
        r1.addStretch(1)
        v.addLayout(r1)

        r2 = QHBoxLayout()
        r2.setContentsMargins(0, 0, 0, 0)
        r2.setSpacing(M.GAP_XS)
        self.b_now = self._pbtn(t("回到现在"), 84)
        self.b_now.setToolTip(t("丢掉设定时刻，跟回电脑时钟"))
        self.b_now.clicked.connect(lambda: self._apply_time(None, t("已回到实际时间")))
        r2.addWidget(self.b_now)
        for text, hours in ((t("-1 天"), -24), (t("-1 时"), -1), (t("+1 时"), 1), (t("+1 天"), 24)):
            b = self._pbtn(text, 60)
            b.clicked.connect(lambda _=False, h=hours: self._nudge(h))
            r2.addWidget(b)
        r2.addStretch(1)
        v.addLayout(r2)

        r2b = QHBoxLayout()
        r2b.setContentsMargins(0, 0, 0, 0)
        r2b.setSpacing(M.GAP_XS)
        r2b.addWidget(self._plabel(t("快进")))
        self._speed_btns = {}
        for k in SPEED_STEPS:
            b = self._pbtn("1×" if k == 1 else "%d×" % k, 50)
            b.setCheckable(True)
            b.setStyleSheet(_CSS_SPEED)
            b.setToolTip(t("每秒往前走 %d 秒") % k if k > 1 else t("正常速度，时间不动"))
            b.clicked.connect(lambda _=False, sp=k: self._set_speed(sp))
            self._speed_btns[k] = b
            r2b.addWidget(b)
        r2b.addStretch(1)
        v.addLayout(r2b)

        line = QFrame(self.panel)
        line.setFrameShape(QFrame.HLine)
        line.setFixedHeight(1)
        line.setStyleSheet("background: rgba(255, 255, 255, 26); border: none;")
        v.addWidget(line)

        r3 = QHBoxLayout()
        r3.setContentsMargins(0, 0, 0, 0)
        r3.setSpacing(M.GAP_SM)
        r3.addWidget(self._plabel(t("纬度")))
        self.ed_lat = Edit(parent=self.panel)
        self.ed_lat.setFixedSize(76, M.CTRL_H)
        r3.addWidget(self.ed_lat)
        r3.addSpacing(M.GAP_SM)
        r3.addWidget(self._plabel(t("经度")))
        self.ed_lon = Edit(parent=self.panel)
        self.ed_lon.setFixedSize(76, M.CTRL_H)
        r3.addWidget(self.ed_lon)
        r3.addStretch(1)
        v.addLayout(r3)

        self.lb_msg = QLabel(t("北纬、东经为正；改完点「应用」"), self.panel)
        self.lb_msg.setStyleSheet(_CSS_HINT)
        v.addWidget(self.lb_msg)

        r4 = QHBoxLayout()
        r4.setContentsMargins(0, 0, 0, 0)
        r4.setSpacing(M.GAP_SM)
        r4.addStretch(1)
        self.b_cancel = self._pbtn(t("取消"), 64)
        self.b_cancel.clicked.connect(self._close_panel)
        r4.addWidget(self.b_cancel)
        self.b_apply = PBtn(t("应用"), primary=True, parent=self.panel)
        self.b_apply.setFixedSize(64, M.CTRL_H)
        self.b_apply.clicked.connect(self._apply_panel)
        r4.addWidget(self.b_apply)
        v.addLayout(r4)

        # 在任一格按回车就应用（用户改完时间习惯直接回车）
        for w in (self.ed_date, self.ed_time, self.ed_lat, self.ed_lon):
            w.returnPressed.connect(self._apply_panel)

        self.panel.hide()

    def _plabel(self, text, title=False):
        lb = QLabel(text, self.panel)
        lb.setStyleSheet(_CSS_TITLE if title else _CSS_FIELD)
        return lb

    def _pbtn(self, text, width):
        b = PBtn(text, parent=self.panel)
        b.setFixedSize(width, M.CTRL_H)
        return b

    # -------------------------------------------------------------- 生命周期
    def preload(self):
        """主窗口还没显示时静默建好网页。

        网页内核首次加载本地 HTML 会让外层原生窗口短暂隐藏再恢复（实测约 70ms），
        用户点进星图时就会看到整个界面闪一下。放到窗口显示前做，这笔开销落在
        启动过程里，切页时不再重建窗口。重复调用无副作用。
        """
        if self._built:
            return
        self._built = True
        self._build_view()

    def prepare_placeholder(self, source=None):
        """切进来前抓一张上一页画面，等页面显示后再盖上去。"""
        self._placeholder_ready = False
        self.placeholder.hide()
        if source is None or not source.isVisible():
            return
        try:
            pix = source.grab()
            if pix.isNull():
                return
            self.placeholder.setPixmap(pix)
            self._placeholder_ready = True
        except Exception:
            traceback.print_exc()

    def _show_placeholder(self):
        if not self._placeholder_ready:
            return
        pos = self.mapToGlobal(QPoint(0, 0))
        self.placeholder.setGeometry(pos.x(), pos.y(), self.width(), self.height())
        self.placeholder.show()
        self.placeholder.raise_()
        QTimer.singleShot(220, self._hide_placeholder)

    def _hide_placeholder(self):
        self._placeholder_ready = False
        self.placeholder.hide()

    def showEvent(self, ev):
        super().showEvent(ev)
        self._refresh_site_label()
        self._refresh_clock()
        self._clock.start()
        if not self._built:
            self._built = True
            QTimer.singleShot(0, self._build_view)
        else:
            QTimer.singleShot(0, self._push_projects)
            QTimer.singleShot(0, self._push_feather)   # 设置里可能刚改过
            QTimer.singleShot(0, self._push_site)      # 观测地点同上
            QTimer.singleShot(0, self._push_time)      # 网页若被重建过，时间也要重发
        if self._placeholder_ready:
            # 页面已经真正显示，这时再把占位层盖上去，避免被网页层压住。
            QTimer.singleShot(0, self._show_placeholder)

    def hideEvent(self, ev):
        self._clock.stop()
        self._set_speed(1)           # 离开星图页就停表，别让它在后台转一夜
        self._close_panel()
        self._hide_placeholder()
        super().hideEvent(ev)

    def _build_view(self):
        try:
            from PySide6.QtWebEngineCore import QWebEngineProfile, QWebEngineSettings
            from PySide6.QtWebEngineWidgets import QWebEngineView
        except Exception:
            traceback.print_exc()
            self.holder.setText(t("这台机器上的运行环境缺少星图组件，星图页无法显示"))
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
        self.timebar.show()
        self._refresh_site_label()
        self._refresh_clock()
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
        self._place_bar()
        self._lift_overlay()

    def _place_bar(self):
        """底部时间条居中；面板贴在它上方（窗口太矮时改落下方）。"""
        w = self.width()
        self.timebar.move(max(0, (w - BAR_W) // 2),
                          max(0, self.height() - BAR_H - M.GAP_MD))
        if self.panel.isVisible():
            self.panel.adjustSize()
            pw, ph = self.panel.width(), self.panel.height()
            px = max(M.GAP_SM, (w - pw) // 2)
            py = self.timebar.y() - ph - M.GAP_SM
            if py < M.GAP_SM:
                py = max(M.GAP_SM, self.timebar.y() + BAR_H + M.GAP_SM)
            self.panel.move(px, py)
        self.scrim.setGeometry(self.rect())

    def _lift_overlay(self):
        """浮层必须一直在这块网页之上（网页重排会把自己提到前面）。"""
        if self.scrim.isVisible():
            self.scrim.raise_()
        self.timebar.raise_()
        if self.panel.isVisible():
            self.panel.raise_()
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
        self._push_time()
        self._replay_focus()        # 第一次进页时那条定位指令在这里补做
        self._refresh_site_label()
        self._refresh_clock()
        self._place_overlay()       # 网页接管焦点后会把自己提到前面，浮层再压一次

    def _replay_focus(self):
        """重发上次「从项目库跳进来」的定位（页面刚建好时原来那条会丢掉）。"""
        g = getattr(self, "_focus_goto", None)
        if not g:
            return
        self._safe_js("window.aifGoto(%.5f, %.5f, %.3f);" % g)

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
        self._refresh_site_label()
        if self._view is None:
            return
        try:
            self._safe_js("window.aifSetSite(%f,%f);"
                          % (pm.normalize_skymap_lat(lat),
                             pm.normalize_skymap_lon(lon)))
        except Exception:
            traceback.print_exc()

    # ------------------------------------------------- 时间（地面层要用的）
    def _now_ms(self):
        """当前生效的时刻：有设定就用设定，否则用电脑时钟。"""
        return int(time.time() * 1000) if self._t_override is None else int(self._t_override)

    @staticmethod
    def _fmt_ms(ms, seconds=True):
        fmt = "%Y-%m-%d %H:%M:%S" if seconds else "%Y-%m-%d %H:%M"
        return time.strftime(fmt, time.localtime(ms / 1000.0))

    def _refresh_clock(self):
        """秒针每跳一次都走这里：刷新时间条文字，设定时刻用暖色区分。"""
        over = self._t_override is not None
        self.lb_clock.setText((t("设定 ") if over else "") + self._fmt_ms(self._now_ms()))
        if self._clock_mode != over:
            self._clock_mode = over
            self.lb_clock.setStyleSheet(_CSS_CLOCK_SET if over else _CSS_CLOCK)
        if self._speed > 1:
            self.lb_mode.setText(t("快进 ×%d") % self._speed)
        elif over:
            self.lb_mode.setText(t("已拨到设定时刻"))
        else:
            self.lb_mode.setText(t("跟随电脑时间"))
        self.timebar.setToolTip(
            t("点击设置星图时间与观测地点") if not over
            else (t("快进中；点击可改时刻或回到现在") if self._speed > 1
                  else t("当前是设定时刻（不是现在）；点击可改或回到现在")))

    def _refresh_site_label(self):
        try:
            lat, lon = pm.skymap_site()
        except Exception:
            traceback.print_exc()
            return
        self.lb_site.setText("%.3f°%s  %.3f°%s"
                             % (abs(lat), "N" if lat >= 0 else "S",
                                abs(lon), "E" if lon >= 0 else "W"))

    def _push_time(self):
        self._safe_js("window.aifSetTime(%s);"
                      % ("null" if self._t_override is None
                         else str(int(self._t_override))))

    def _apply_time(self, ms, msg=""):
        """把时间切成「跟随现在」（ms=None）或某个固定时刻。"""
        self._set_speed(1)               # 手动拨时间就先停表，免得刚设好就往前跑
        self._t_override = None if ms is None else int(ms)
        self._push_time()
        self._refresh_clock()
        self._close_panel()
        if msg:
            self._say(msg)

    def _set_speed(self, k):
        """切快进倍率。1× 就是停表 —— 时间停在设好的那一刻不动。"""
        self._speed = k if k in SPEED_STEPS else 1
        for kk, b in (getattr(self, "_speed_btns", None) or {}).items():
            b.setChecked(kk == self._speed)
        if self._speed > 1:
            # 快进得挂在一个具体时刻上：还没设过就现在这一刻开始
            if self._t_override is None:
                self._t_override = int(time.time() * 1000)
                self._push_time()
            self._speed_timer.start()
        else:
            self._speed_timer.stop()
        self._refresh_clock()

    def _tick_speed(self):
        """每秒把时刻往前推 speed 秒。地平线、贴图、月亮都跟着重算。"""
        if self._speed <= 1:
            self._speed_timer.stop()
            return
        if self._t_override is None:
            self._t_override = int(time.time() * 1000)
        self._t_override += self._speed * 1000
        self._push_time()
        self._refresh_clock()

    def _toggle_panel(self):
        if self.panel.isVisible():
            self._close_panel()
        else:
            self._open_panel()

    def _open_panel(self):
        self._fill_panel()
        self.panel.show()
        self.panel.adjustSize()
        self.scrim.setGeometry(self.rect())
        self.scrim.show()
        self._place_bar()
        self._lift_overlay()
        self.ed_date.setFocus()

    def _close_panel(self):
        self.panel.hide()
        self.scrim.hide()

    def _fill_panel(self):
        ms = self._now_ms()
        self._set_edits(ms)
        try:
            lat, lon = pm.skymap_site()
        except Exception:
            lat, lon = pm.SKYMAP_SITE_LAT_DEFAULT, pm.SKYMAP_SITE_LON_DEFAULT
        self.ed_lat.setText("%.3f" % lat)
        self.ed_lon.setText("%.3f" % lon)
        self._say_panel(t("北纬、东经为正；改完点「应用」"), ok=True)
        for kk, b in (getattr(self, "_speed_btns", None) or {}).items():
            b.setChecked(kk == self._speed)
        self._refresh_clock()

    def _set_edits(self, ms):
        self.ed_date.setText(time.strftime("%Y-%m-%d", time.localtime(ms / 1000.0)))
        self.ed_time.setText(time.strftime("%H:%M:%S", time.localtime(ms / 1000.0)))

    def _parse_edits(self):
        """日期 + 时间两个框 → 毫秒时间戳；认不出返回 None。"""
        d = (self.ed_date.text() or "").strip()
        _ts = (self.ed_time.text() or "").strip() or "00:00"
        if not d:
            return None
        d = (d.replace(t("年"), "-").replace(t("月"), "-").replace(t("日"), "")
              .replace("/", "-").replace(".", "-").replace(" ", ""))
        _ts = (_ts.replace("：", ":").replace(t("点"), ":").replace(t("时"), ":")
               .replace(t("分"), "").replace(" ", ""))
        for fmt in _DT_FMT:
            try:
                st = time.strptime(d + " " + _ts, fmt)
            except ValueError:
                continue
            try:
                return int(time.mktime(st) * 1000)
            except (OverflowError, OSError):
                return None
        return None

    def _nudge(self, hours):
        """往前往后推几个小时 —— 用户多半是「看看今晚十点」这种用法。"""
        ms = self._parse_edits()
        if ms is None:
            ms = self._now_ms()
        self._set_edits(ms + int(hours * 3600000))

    # ------------------------------------------------- 从项目库跳进来（v3.1.195）
    def focus_project(self, proj):
        """把视野收到这个项目的贴图上，并给它描一圈边。

        走的是搜索框同一条 `aifGoto`（前端会连续校正几次 FoV）。
        没有位置的项目星图本来就不画，这里直说，不让用户对着空白找。
        """
        if not isinstance(proj, dict):
            return False
        pair = self._where(proj)
        if pair is None:
            self._say(t("这个项目没有位置信息，星图上不显示它"))
            return False
        try:
            fw, fh = self._fov_of(proj)
        except Exception:
            fw = fh = 0.0
        span = max(fw or 0.0, fh or 0.0)
        fov = max(2.0, min(140.0, span * 1.8)) if span > 0 else 30.0
        uid = str(proj.get("id") or (proj.get("target") or {}).get("name") or "")
        self._focus_uid = uid
        self._focus_goto = (pair[0], pair[1], fov)
        self._safe_js("window.aifGoto(%.5f, %.5f, %.3f);" % (pair[0], pair[1], fov))
        if uid:
            self._safe_js("window.aifFocusTile(%s);" % json.dumps(uid))
        return True

    @staticmethod
    def _num(widget):
        txt = (widget.text() or "").strip().replace("，", ".").replace(",", ".")
        for ch in ("°", "N", "E", "S", "W", "n", "e", "s", "w"):
            txt = txt.replace(ch, "")
        try:
            v = float(txt)
        except ValueError:
            return None
        return v if v == v else None            # NaN

    def _say_panel(self, text, ok=False):
        self.lb_msg.setStyleSheet(_CSS_HINT if ok else _CSS_ERR)
        self.lb_msg.setText(text)

    def _apply_panel(self):
        ms = self._parse_edits()
        if ms is None:
            self._say_panel(t("日期或时间填得不对：日期像 2026-11-25，时间像 22:00"))
            return
        lat = self._num(self.ed_lat)
        lon = self._num(self.ed_lon)
        if lat is None or lon is None:
            self._say_panel(t("纬度和经度都要填数字，例如 39.904 / 116.407"))
            return
        if abs(lat) > pm.SKYMAP_SITE_LAT_LIMIT:
            self._say_panel(t("纬度超出范围：应在 -%.1f ~ %.1f 之间")
                            % (pm.SKYMAP_SITE_LAT_LIMIT, pm.SKYMAP_SITE_LAT_LIMIT))
            return
        if abs(lon) > pm.SKYMAP_SITE_LON_LIMIT:
            self._say_panel(t("经度超出范围：应在 -%.0f ~ %.0f 之间")
                            % (pm.SKYMAP_SITE_LON_LIMIT, pm.SKYMAP_SITE_LON_LIMIT))
            return
        if not pm.set_skymap_site(lat, lon):
            self._say_panel(t("写入配置失败——配置目录不可写？"))
            return
        self._refresh_site_label()
        try:
            lat, lon = pm.skymap_site()
            self._safe_js("window.aifSetSite(%f,%f);" % (lat, lon))
        except Exception:
            traceback.print_exc()
        # 与现在差不到一分半，就当用户是想「回到现在」，别在条上留个假的设定时刻
        real = abs(ms - int(time.time() * 1000)) < 90000
        self._t_override = None if real else ms
        self._push_time()
        self._refresh_clock()
        self._close_panel()
        self._say(t("已回到实际时间") if real
                  else t("星图时间已设为 %s") % self._fmt_ms(ms, seconds=False))

    # -------------------------------------------------------------- 项目上星图
    def _push_projects(self):
        if self._view is None:
            return
        rows, projs = self._collect()
        # 空清单也要下发：项目全删光时，网页正是靠这一条把残影清掉的
        js = "window.aifAddProjects(%s);" % json.dumps(rows, ensure_ascii=False)
        try:
            self._view.page().runJavaScript(js)
        except Exception:
            traceback.print_exc()
            return
        if rows and not self._fitted:
            self._fitted = True
            self._fit_all(rows)
        self._warm(projs)
        # 从项目库跳进来的那次：贴图刚加上，补一次高亮（v3.1.195）
        uid = getattr(self, "_focus_uid", "")
        if uid:
            self._safe_js("window.aifFocusTile(%s);" % json.dumps(uid))

    def refresh_projects(self):
        """设置里做完星点解析后回来：重新读库、把新的位置与大小推给网页。

        `aifAddProjects` 对已存在的贴图是「改坐标、不重复加」，所以这里直接重推即可。
        """
        if self._view is not None:
            self._push_projects()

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
                        # 星点解析给的倾斜角（0 = 图像上方正对天球北）；兜底算法一律 0
                        "rot": round(SkymapPage._rot_of(p), 2),
                        # 左右手性：-1 = 这张图是镜像的（东在右），0/+1 按正常（东在左）
                        "par": SkymapPage._par_of(p),
                        # 图像四角的天球坐标（解析时从标定文件直接算的）。有它网页就照
                        # 四角摆，不再靠「中心+倾角」推 —— 高赤纬大视场那套推法会偏
                        # 几百角秒。解析的是参考帧时不给：那一帧代表不了整片马赛克。
                        "corners": SkymapPage._corners_of(p),
                        # 命中高清缓存就直接用；没命中先拿缩略图顶上，后台补高清
                        "url": hit or SkymapPage._thumb_url(p),
                        "mtime": str(p.get("modified") or "")})
        return out, kept

    @staticmethod
    def _where(proj):
        _tgt = proj.get("target") or {}
        # v3.1.192：优先用在线星点解析的结果（真实中心）；没解过 / 图换了 → 原兜底。
        # 解析的是"参考帧"时它只是单帧，得用帧头相对差把中心挪到整片中心。
        res = SkymapPage._solved_of(proj)
        if res:
            try:
                ra, dec = float(res["ra"]), float(res["dec"])
            except (KeyError, TypeError, ValueError):
                ra = dec = None
            if ra is not None:
                # src 是存进项目 JSON 的数据值（中文原文），不能和翻译后的串比
                if str(res.get("src") or "") in ("参考帧", t("参考帧")):
                    dra, ddec = SkymapPage._ref_shift(proj, res.get("file") or "")
                    ra, dec = ra + dra, dec + ddec
                return ra % 360.0, dec
        pair = coords.parse_pair(_tgt.get("ra"), _tgt.get("dec"))
        if pair is not None:
            return pair
        pair = SkymapPage._from_frames(proj)
        if pair is not None:
            return pair
        return SkymapPage._from_catalog(_tgt.get("name") or proj.get("name"))

    @staticmethod
    def _solved_of(proj):
        """项目的星点解析结果；没配 / 过期 / 读崩一律 None（不影响兜底）。"""
        try:
            return pm.skymap_solve.solved(proj)
        except Exception:
            return None

    @staticmethod
    def _rot_of(proj):
        """贴图的倾斜角（度）。只有「整张图」解析出来的角度才算数。

        解析的是参考帧时，那个角度属于单帧：马赛克里各片朝不同方向，拿一帧的角度
        去转整片只会更歪，所以这种情况一律当 0（保持正南北）。
        """
        res = SkymapPage._solved_of(proj)
        if not res:
            return 0.0
        if str(res.get("src") or "") in ("参考帧", t("参考帧")):
            return 0.0
        try:
            v = float(res.get("orient") or 0.0)
        except (TypeError, ValueError):
            return 0.0
        if not math.isfinite(v):
            return 0.0
        return v % 360.0

    @staticmethod
    def _par_of(proj):
        """贴图的左右手性：-1 = 镜像（东在右），0 / +1 = 正常（东在左）。

        老结果没有这个字段（v3.1.206 之前解析的不存），一律返回 0 按正常处理；
        那些项目的解析结果本来就该作废重解。
        """
        res = SkymapPage._solved_of(proj)
        if not res:
            return 0
        try:
            return -1 if int(res.get("parity") or 0) < 0 else 0
        except (TypeError, ValueError):
            return 0

    @staticmethod
    def _corners_of(proj):
        """贴图四角的天球坐标 [[ra, dec] × 4]（左上 右上 左下 右下）；没有就给 None。

        解析时从标定文件直接算出来的，比「中心 + 倾角」推的准得多。老结果没有这
        一项，网页会退回旧推法（位置会差一点，不影响使用）。
        """
        res = SkymapPage._solved_of(proj)
        if not res:
            return None
        # 解析的是单帧参考帧时，那一帧代表不了整片马赛克（中心另做过偏移），
        # 四角会给错，宁可不给。
        if str(res.get("src") or "") in ("参考帧", t("参考帧")):
            return None
        cs = res.get("corners")
        if isinstance(cs, list) and len(cs) == 4:
            out = []
            for pt in cs:
                try:
                    out.append([round(float(pt[0]), 5), round(float(pt[1]), 5)])
                except (TypeError, ValueError, IndexError):
                    return None
            return out
        return None

    @staticmethod
    def _ref_shift(proj, ref_path):
        """单帧解析中心 → 整片中心的偏移（帧头相对差，单位度）。"""
        ras, decs = [], []
        rra = rdec = None
        want = os.path.normcase(os.path.abspath(ref_path)) if ref_path else ""
        for g in proj.get("sessions") or []:
            if not isinstance(g, dict):
                continue
            for f in g.get("frames") or []:
                if not isinstance(f, dict):
                    continue
                ra, dec = f.get("ra"), f.get("dec")
                if not (isinstance(ra, (int, float)) and isinstance(dec, (int, float))):
                    continue
                ras.append(float(ra))
                decs.append(float(dec))
                if want and os.path.normcase(os.path.abspath(str(f.get("path") or ""))) == want:
                    rra, rdec = float(ra), float(dec)
        if not ras or rra is None:
            return 0.0, 0.0
        cra, cdec = SkymapPage._circ_mean(ras, decs)
        return ((cra - rra + 180.0) % 360.0) - 180.0, cdec - rdec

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
        # v3.1.192：解析过的话，单帧视场改用真实像素尺度（角秒/像素 × 像素数）。
        # 若解析的是成品整张（封面 / 成品 PNG），那它就是**整个贴图**的大小，直接返回；
        # 只有解析参考帧（单帧）时才接着按帧包围盒往外扩。
        base = None
        res = SkymapPage._solved_of(proj)
        if res:
            try:
                base = (float(res["fw"]), float(res["fh"]))
            except (KeyError, TypeError, ValueError):
                base = None
        if base:
            if str(res.get("src") or "") not in ("参考帧", t("参考帧")):
                return base
        fw, fh = base if base else DEFAULT_FOV_WH
        got = bool(base)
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
                self._say(t("没找到「%s」") % text)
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
