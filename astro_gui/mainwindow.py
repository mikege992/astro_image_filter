# -*- coding: utf-8 -*-
"""astro_gui.mainwindow —— 主窗口（MainWindow）：顶部三页导航 + 全局设置浮层、主题与窗口几何。

（自原单文件 `astro_filter_gui_qt.py` 拆分而来；对外接口由包 `__init__` 再导出。）
"""
from i18n import t  # i18n
import json
import time
import traceback

from PySide6.QtCore import QRect, QRectF, QThread, QTimer, Qt
from PySide6.QtGui import QColor, QGuiApplication, QPainterPath, QPalette, QRegion
from PySide6.QtWidgets import (QApplication, QGridLayout, QHBoxLayout, QVBoxLayout,
                               QWidget)
from qfluentwidgets import (FluentIcon, FluentWindow,
                            SegmentedWidget, Theme, setTheme)
from qt_ui_kit import TTBtn, ask

import ui_metrics as M

from ._optional import project_lib, settings_page_qt, stack_qt

# v3.1.242：把「移到回收站」注入给项目页 —— `project_lib_qt` 不反向 import
# `astro_gui`（分层），扫描发现重复帧要删副本时用它。
try:
    from .trash import send_to_trash as _send_to_trash
    from project_lib_qt.detail import scan as _pl_scan
    _pl_scan.set_trash_fn(_send_to_trash)
except Exception:
    traceback.print_exc()
from .config import load_config, parse_geometry, save_config
from .styles import FILTER_SASH_MAX, FILTER_SASH_MIN
from .filterpage import FilterPageQt
from .pipeline import PipelineCard
from .mainwindow_pipeline import _PipelineHostMixin
from .mainwindow_selftest import _SelftestMixin
from .theme import FlatSegmented, _apply_tooltip_style, _dark_palette, _seg_clear
from .version import __version__


class _SettingsOverlay(QWidget):
    """全局设置的悬浮层（v3.1.12）：全窗遮罩 + 居中卡片。

    用户 2026-10-12 要求把「全局设置」从「整页替换」改成「浮在当前页之上的卡片」：
    底下那一页仍在（只是被遮罩压暗一档），关掉卡片就回到原处。这是**形态**改动，
    设置页内部（左侧分类 + 右侧内容）原样搬进来，一个字没改。

    · 遮罩＝本控件自己（半透明黑），点卡片以外的地方即关闭；
    · 卡片宽 = 窗口宽 × 76%，再受 `MAX_W`（960）封顶；高 = 窗口高 × 86%；
      两者都再受「窗口 - 2×MARGIN」限制，窗口很小也不会溢出；
    · 卡片用圆角 mask 裁切，免得内部方角内容把圆角顶出来；
    · 右上角一个 × 关闭按钮，浮在卡片上（不属于设置页本体）。

    v3.1.13（用户 2026-10-12）：原来宽高同用 86% 且**没有上限**，窗口一拉宽卡片就跟
    着变宽——而设置页右边那些参数卡本身有 820 上限、还左对齐，多出来的宽度全变成
    右边的空白，看着就是「太宽」。故宽度单独收窄并加封顶；高度用户没提，保持原样。

    ⚠️ 76% / 960 不是拍脑袋定的，是实测出来的**下限**：设置页右侧那张三档参数表
    （标签列 + 3 列 × `settings_page_qt.ScreenPresetCard.VALUE_COL_MIN_W`）最小要
    742px，对应卡片宽 ≥ 950px；再窄就会把「粗略」那一列切掉。所以改这两个常量前，
    先按这个口径重新量一次，别只看「好不好看」。
    """

    RATIO_W = 0.76
    RATIO_H = 0.86
    MAX_W = 960
    MARGIN = 16
    # v3.1.65：MIN_W 从 720 提到 950。720 是按「窗口很小也别太小」定的，
    # 但窗口最小宽是 1143，×76% ≈ 868 —— 比设置页需要的 950 还窄，
    # 于是每到窄窗口，「粗略」那一列就被切掉。改成按**内容下限**兜底。
    MIN_W = 950
    MIN_H = 460
    RADIUS = 12

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("settingsOverlay")
        # 原生控件自绘背景：深色下必须走 WA_StyledBackground，否则不画底（见项目约定）。
        self.setAttribute(Qt.WA_StyledBackground, True)
        # 遮罩用 120/255 的黑：底下那一页还看得见轮廓（这是「浮层」而非「换页」的
        # 关键观感），又不至于抢卡片的注意力。
        self.setStyleSheet("QWidget#settingsOverlay{background:rgba(0,0,0,120);}")

        lay = QGridLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        self.card = QWidget(self)
        self.card.setObjectName("settingsCard")
        self.card.setAttribute(Qt.WA_StyledBackground, True)
        self.card.setStyleSheet(
            "QWidget#settingsCard{background:#2b2b2b;"
            "border:1px solid #4a4a4a;border-radius:%dpx;}" % self.RADIUS)
        lay.addWidget(self.card, 0, 0, Qt.AlignCenter)

        self.card_layout = QVBoxLayout(self.card)
        self.card_layout.setContentsMargins(0, 0, 0, 0)
        self.card_layout.setSpacing(0)

        # 右上角关闭按钮：浮在卡片上，不参与设置页本体的布局。
        self.b_close = TTBtn(FluentIcon.CLOSE, self.card)
        self.b_close.setObjectName("btnCloseSettings")
        self.b_close.setToolTip(t("关闭（Esc）"))

        self.closeHook = None
        self.hide()

    def sync_size(self):
        """遮罩铺满本控件；卡片按比例居中。窗口尺寸变化时也要调一次。"""
        avail_w = max(240, self.width() - 2 * self.MARGIN)
        w = min(int(self.width() * self.RATIO_W), self.MAX_W)
        h = min(int(self.height() * self.RATIO_H), self.height() - 2 * self.MARGIN)
        # 窗口被压得很小的时候，比例值会小于可用空间——此时用「撑满可用空间」兜底。
        # v3.1.65：宽度兜底改成「内容下限 MIN_W，但不能超出可用宽度」，否则窄窗口
        # 下兜底值 720 反而低于设置页需要的 950，右列会被切。
        w = max(w, min(self.MIN_W, avail_w))
        w = min(w, avail_w)
        h = max(h, min(self.MIN_H, self.height()))
        self.card.setFixedSize(max(240, w), max(180, h))
        self._apply_mask()
        self.b_close.move(self.card.width() - self.b_close.width() - 12, 10)
        # ★ v3.1.15：× 必须提到卡片子控件的最上层。
        # 设置页（GlobalSettingsPage）是在 `addWidget` 之后才成为卡片兄弟控件的，
        # z 序天然高于此处先建好的 ×；而设置页铺满整张卡片 (0,0,W,H)，所以 × 那个
        # 位置实际被设置页顶部的说明文字（CaptionLabel）收走鼠标事件 —— 用户
        # 2026-10-12 报「关闭按钮点不到」，点下去一点反应没有就是这个原因。
        # raise_ 让 × 回到最上层；放在 sync_size 里是因为开卡、改窗口尺寸都会走它。
        self.b_close.raise_()

    def _apply_mask(self):
        """把卡片裁成圆角——mask 只作用于卡片本身，遮罩不受影响。"""
        try:
            path = QPainterPath()
            path.addRoundedRect(QRectF(self.card.rect()), self.RADIUS, self.RADIUS)
            self.card.setMask(QRegion(path.toFillPolygon().toPolygon()))
        except Exception:
            traceback.print_exc()

    def mousePressEvent(self, event):
        """点卡片以外（遮罩露出来的部分）＝关闭卡片。"""
        try:
            if not self.card.geometry().contains(event.position().toPoint()):
                if callable(self.closeHook):
                    self.closeHook()
                event.accept()
                return
        except Exception:
            traceback.print_exc()
        super().mousePressEvent(event)


class MainWindow(_PipelineHostMixin, _SelftestMixin, FluentWindow):
    """AstroImageFilter 主窗口（项目库 + 筛选识别 + 对齐堆栈 三个子页面）。

    v3.1.12：全局设置不再是第 ④ 页 —— 它是盖在窗口上的一层浮层（`_SettingsOverlay`），
    由右上角「设置」按钮开合；底下那一页不切走。
    """

    def __init__(self):
        super().__init__()
        # v3.0.97：关掉 Win11 的 mica 系统背景，窗口表面改由程序自己涂不透明深色。
        # mica 生效时窗口不画底、整块交给系统合成，启动瞬间只能靠系统那层玻璃兜着；
        # 关掉之后 `_normalBackgroundColor()` 返回 `_darkBackgroundColor`(#202020)，
        # 走的是和 Win7 / Win10 **完全相同**的路径——三个系统一套行为，不再有分支。
        self._disable_mica()
        self.setWindowTitle(t("AstroImageFilter v%s —— 天文摄影照片识别 / 对齐堆栈")
                            % __version__)
        self._status_text = t("就绪")
        # v3.0.11：项目库页挂在最前，作为进入项目的入口
        self.library_page = None
        if project_lib is not None:
            try:
                self.library_page = project_lib.ProjectLibraryPage(self)
                self.library_page.setObjectName("libraryPageQt")
                self.addSubInterface(self.library_page, FluentIcon.ALBUM,
                                     t("项目库"))
            except Exception:
                traceback.print_exc()
                self.library_page = None

        self.filter_page = FilterPageQt(self)
        self.filter_page.setObjectName("filterPageQt")
        # v3.1.86：手动筛选写回项目后，通知详情页重算「哪几组有变化」
        self.filter_page._screen_written_hook = self._on_manual_screen_written
        # ★ v3.1.123：从哪个项目点「手动筛选」跳过来 —— 筛完点「项目库」要回到它的详情页。
        #    "" = 这趟不是从详情页来的（或者已经用掉了）。
        self._manual_return_pid = ""
        self.addSubInterface(self.filter_page, FluentIcon.SEARCH, t("筛选识别"))

        self.stack_page = None
        if stack_qt is not None:
            try:
                self.stack_page = stack_qt.StackPageQt(self)
                self.stack_page.setObjectName("stackPageQt")
                self.addSubInterface(self.stack_page, FluentIcon.PHOTO, t("对齐堆栈"))
            except Exception:
                traceback.print_exc()
                self.stack_page = None

        # ④ 星图页（v3.1.247 起为原生 Qt 画布，不再使用 QtWebEngine）。
        # 仍保留「首次进入才创建」、不参与启动恢复（见 _last_page 白名单）。
        self.skymap_page = None
        try:
            from .skymap import SkymapPage
            self.skymap_page = SkymapPage(self)
            self.skymap_page.setObjectName("skymapPageQt")
            _sky_icon = getattr(FluentIcon, "GLOBE", None) or FluentIcon.PHOTO
            self.addSubInterface(self.skymap_page, _sky_icon, t("星图"))
        except Exception:
            traceback.print_exc()
            self.skymap_page = None

        # v3.0.76：全局设置。筛选参数三档预设从「项目详情 → 处理卡齿轮」搬到这里
        # ——那份配置本来就落在 config_dir()/screen_presets.json、所有项目共用一套，
        # 入口挂在单个项目里语义对不上（用户要求「入口调整为全局」）。项目详情里只
        # 留「选哪一档」的下拉框。
        # v3.1.12：形态由「整页（第 ④ 页）」改为**悬浮卡片**（用户 2026-10-12 要求）
        # ——不再 addSubInterface，改成覆盖在窗口上的一层浮层；设置内容原样搬进卡片。
        self.settings_page = None
        self.settings_overlay = None
        # v3.1.216：全局设置浮层**第一次打开时才建** —— 构造它要 2.3 秒，而启动时
        # 绝大多数人不看设置，白等这几秒不值得。懒建入口在 `_open_settings_card()`。

        # v3.0.1：页面切换导航从「左侧导航栏」改为「窗口顶部横向导航栏」
        self._setup_top_navigation()

        # v3.0.78：手动筛选 / 手动堆栈的执行事件**不再注入**进度卡片
        # （用户：「自动处理的悬浮框里，会显示手动执行的消息，不需要显示」）。
        # 页面的 _fire_pipeline 是 getattr 调用，没有 hook 就静默跳过；手动执行的
        # 状态本来就在各自页面的状态栏上（_on_batch_done → set_status）。

        # v3.0.79：栈页手动堆栈**成功出片**后，把成品目录回调回来刷新项目封面。
        # 这是**新的**独立 hook（`_cover_hook`），与被停用的 `_pipeline_hook` 无关：
        # 它不碰进度卡片，只做「按输出目录找项目 → 更新封面」一件事。
        if self.stack_page is not None:
            try:
                self.stack_page._cover_hook = self._on_manual_stack_done
            except Exception:
                traceback.print_exc()

        # v3.0.24：后台自动处理队列 + 左下角进度浮层卡片。
        # 队列直接调引擎（pipeline_runner），不占筛选/堆栈页 worker；
        # 卡片只消费队列信号呈现**自动处理**进度。
        import pipeline_runner as plr
        self.pipeline_queue = plr.ProjectPipelineQueue(self)
        self.pipeline_card = PipelineCard(self)
        self.pipeline_queue.sig_snapshot.connect(self.pipeline_card.on_snapshot)
        self.pipeline_queue.sig_stage.connect(self.pipeline_card.on_stage)
        # v3.1.82：引擎日志实时转发到浮层卡（让用户随时看到「它在算什么」）
        self.pipeline_queue.sig_log.connect(self.pipeline_card.on_log)
        # v3.0.72：片天区信息（第几片 / 共几片 / 本片帧数）
        self.pipeline_queue.sig_group.connect(self.pipeline_card.on_group)
        self.pipeline_queue.sig_project_done.connect(
            self.pipeline_card.on_project_done)
        # v3.0.79：队列里某个项目跑完后，按规则自动更新它的封面（只在成功时）。
        self.pipeline_queue.sig_project_done.connect(
            self._on_pipeline_project_done)
        # v3.0.99：每个项目结束弹一条完成提示（多通道，逐条排队，不再互相覆盖）
        self.pipeline_queue.sig_project_done.connect(
            self._on_pipeline_done_toast)

        # v3.0.8：产品只保留深色配色方案，浅色分支与切换入口一并移除
        self._theme = "dark"
        self._start_maximized = True   # v3.0.3：默认启动即最大化（_load_config 会按配置覆盖）
        self._normal_geom = None       # v3.0.3：普通窗口几何（最大化时回写 config 用）
        self._load_config()
        self._apply_app_palette(self._theme)
        self.filter_page.input_edit.textChanged.connect(
            lambda _t: self._on_input_changed())
        # v3.0.11：配置读完后再决定启动页（项目库 / 上次停留的页面）
        self._goto_start_page()

    # ------------------------------------------------------------------ #
    # 状态栏
    # ------------------------------------------------------------------ #
    def set_status(self, text):
        self._status_text = str(text)
        for page in (self.library_page, self.filter_page, self.stack_page):
            lb = getattr(page, "status_lb", None)
            if lb is not None:
                try:
                    lb.setText(self._status_text)
                except Exception:
                    pass

    def geometry_str(self):
        """返回用于写盘的窗口几何（v3.0.3）。

        最大化 / 全屏时改取「普通窗口几何」：优先 Qt 记录的 normalGeometry()，
        它无效时（窗口从未以普通状态显示过，例如「启动即最大化」）退回启动时由
        _apply_geometry() 记下的 _normal_geom。否则会把最大化尺寸写进 config.json，
        使下次「还原窗口」直接变成全屏大小，并覆盖用户此前调整过的大小 / 位置。
        """
        if self.isMaximized() or self.isFullScreen():
            ng = self.normalGeometry()
            if ng.width() > 0 and ng.height() > 0:
                return "%dx%d+%d+%d" % (ng.width(), ng.height(), ng.x(), ng.y())
            g = getattr(self, "_normal_geom", None)
            if g is not None and g.width() > 0 and g.height() > 0:
                return "%dx%d+%d+%d" % (g.width(), g.height(), g.x(), g.y())
        g = self.geometry()
        self._normal_geom = QRect(g)      # 非最大化：顺手记住当前普通几何
        return "%dx%d+%d+%d" % (g.width(), g.height(), g.x(), g.y())


    # ------------------------------------------------------------------ #
    # 主题
    # ------------------------------------------------------------------ #
    def apply_theme(self, name, save=False):
        """应用配色（v3.0.8：只保留深色，入参一律忽略）。

        保留 name / save 两个形参是为了不动既有调用点（配置回填、自检截图流程、
        主题刷新回调），但内部不再有浅色分支——任何时候都恒定应用深色。
        """
        name = "dark"
        self._theme = name
        setTheme(Theme.DARK)
        # 原生容器（ScroollArea 视口 / 参数容器 / 分栏）不在 styleSheetManager 内，
        # setTheme 不会更新它们，需手动同步调色板，否则深色下残留白底。
        self._apply_app_palette(name)
        # 主题切换后刷新表格配色与预览
        try:
            self.filter_page.refresh_table() if self.filter_page.rows else None
            self.filter_page._render_preview_now(reset=False)
        except Exception:
            pass
        for page in (self.library_page, self.filter_page, self.stack_page,
                     self.settings_page):
            fn = getattr(page, "refresh_theme_colors", None)
            if callable(fn):
                try:
                    fn()
                except Exception:
                    traceback.print_exc()
        if save:
            self.save_config_now()

    # ------------------------------------------------------------------ #
    # v3.0.1 顶部横向导航（隐藏 FluentWindow 左侧导航栏）
    # ------------------------------------------------------------------ #
    def _setup_top_navigation(self):
        """隐藏左侧 NavigationInterface，在窗口顶部自建 SegmentedWidget 切换两页。"""
        # 1) 顶部导航条
        # v3.0.11：导航增到三项，项目库在最前（没有项目库模块时自动退回两项）
        self.nav_seg = FlatSegmented(self)
        if self.library_page is not None:
            self.nav_seg.addItem("library", t("项目库"),
                                 lambda: self._switch_page("library"))
        self.nav_seg.addItem("filter", t("筛选识别"), lambda: self._switch_page("filter"))
        self.nav_seg.addItem("stack", t("对齐堆栈"), lambda: self._switch_page("stack"))
        if getattr(self, "skymap_page", None) is not None:
            self.nav_seg.addItem("skymap", t("星图"), lambda: self._switch_page("skymap"))
        self.nav_top = QWidget(self)
        top_lay = QHBoxLayout(self.nav_top)
        top_lay.setContentsMargins(M.GAP_LG, M.GAP_SM, M.GAP_LG, M.GAP_SM)
        top_lay.setSpacing(M.GAP_MD)
        top_lay.addWidget(self.nav_seg, 0, Qt.AlignVCenter)
        top_lay.addStretch(1)
        # v3.0.82：④ 全局设置从导航组里摘出来，单独放在**最右端**（用户要求）。
        # 它是设置、不是工作流水线的一步，与①②③并列会让导航语义变模糊；右侧本来
        # 就空着（v3.0.8 移除明暗切换按钮后一直留白）。两段的高亮互斥由
        # _sync_nav_highlight() 统一处理。
        self.nav_set = None
        # v3.1.226 修复：v3.1.216 把设置页改成懒建后，settings_page 启动恒为 None，
        # 这里原来的 `if settings_page is not None` 就让「设置」按钮再也不显示。
        # 按钮本身只是开合开关，不需要设置页已建好——无条件创建，点开时才懒建浮层。
        self.nav_set = FlatSegmented(self)
        # v3.1.12：设置已是悬浮卡片——这个按钮变成**开合开关**（点开再点关），
        # 不再切页；卡片打开时它高亮，关掉后高亮还给当前那一页。
        self.nav_set.addItem("settings", t("设置"),
                             lambda: self._toggle_settings_card())
        self.nav_set.setToolTip(t("全局设置（与所有项目共用的配置）"))
        top_lay.addWidget(self.nav_set, 0, Qt.AlignVCenter)

        # 2) 隐藏左栏，把 stackedWidget 取出，套上「顶部导航 + 页面堆栈」再放回 widgetLayout
        self.navigationInterface.hide()
        self.navigationInterface.setExpandWidth(0)
        stacked = self.stackedWidget
        # v3.0.10：关掉页面堆栈的弹入动画。FluentWindow 的 stackedWidget 内部是
        # PopUpAniStackedWidget，注册页面时默认 deltaY=76，切页会把新页先放到
        # y=+76px 再用 300ms 弹回——看起来就是「整页下拉一下」。关掉后直接切换。
        try:
            stacked.setAnimationEnabled(False)
        except Exception:
            pass
        try:
            self.widgetLayout.removeWidget(stacked)
        except Exception:
            pass
        body = QWidget(self)
        body_lay = QVBoxLayout(body)
        body_lay.setContentsMargins(0, 0, 0, 0)
        body_lay.setSpacing(0)
        body_lay.addWidget(self.nav_top)
        body_lay.addWidget(stacked, 1)
        self.widgetLayout.addWidget(body)
        self._top_body = body

        self.nav_seg.setCurrentItem("filter")
        try:
            stacked.setCurrentWidget(self.filter_page, False)
        except TypeError:
            stacked.setCurrentWidget(self.filter_page)

    def _switch_page(self, key):
        """顶部导航切换页面，后续接口直接走 stackedWidget，不依赖左栏导航记录。"""
        # v3.1.12：设置已不是「页」而是悬浮卡片 —— 走独立通道，不切页。
        if key == "settings":
            self._open_settings_card()
            return
        # v3.1.12：卡片开着时点 ①②③ → 先把卡片收掉，不在半空留一块面板。
        ov = getattr(self, "settings_overlay", None)
        if ov is not None and ov.isVisible():
            self._close_settings_card()
        # ★★ v3.1.156：离开「② 筛选识别」页前，把**手动改动**（双击改的判定、
        #    删掉的帧）一起写回项目。以前写回只发生在「识别跑完那一刻」，之后再改的
        #    只停在内存里 —— 返回项目详情页就没了。切走前补写一次（按键合并，
        #    别的组不受影响）。
        if key != "filter":
            fp = getattr(self, "filter_page", None)
            fn = getattr(fp, "flush_screen_to_project", None)
            if callable(fn):
                try:
                    fn()
                except Exception:
                    traceback.print_exc()
        # v3.0.26：从「项目库详情页」切走时，若配置有改动先问是否保存；
        # 用户取消则中止本次切换（导航高亮回到项目库）。
        # v3.1.65：原条件是 `key != "library"` —— 停在详情页时点「① 项目库」既不
        # 问保存也不回浏览页（看着像按钮失灵），改完的不保存就没了。现在点 ①
        # 也算「离开详情页」：先问保存，再退回列表。
        lp = self.library_page
        # ★★ v3.1.123：从「手动筛选」跳过来的 —— 回库页时直接落回**该项目的详情页**。
        #    两个都要绕过：① 不许问「是否保存离开」（用户不是要走，是要回去）；
        #    ② 不许退回项目清单。库页本来就还停在那个项目的详情上，把页面切回去就行。
        #    用完即清标记，下一次点「项目库」照旧回清单。
        _pid = getattr(self, "_manual_return_pid", "")
        if key == "library" and _pid and lp is not None and lp.in_detail():
            _dt = getattr(lp, "detail", None)
            _cur = str((getattr(_dt, "proj", None) or {}).get("id") or "")
            if _cur == _pid:
                self._manual_return_pid = ""
                try:
                    self.stackedWidget.setCurrentWidget(lp, False)
                except TypeError:
                    self.stackedWidget.setCurrentWidget(lp)
                except Exception:
                    traceback.print_exc()
                try:
                    lp.move(0, 0)
                except Exception:
                    pass
                self._sync_nav_highlight("library")
                self._last_page = "library"
                # 结论刚变了 → 让详情页重算「哪几组有变化」、刷新摘要与帧组表标记
                _fn = getattr(_dt, "_refresh_after_run", None)
                if callable(_fn):
                    try:
                        _fn()
                    except Exception:
                        traceback.print_exc()
                return
        _just_left = False
        if lp is not None:
            try:
                if lp.in_detail():
                    # ★★ v3.1.149：从「手动筛选」跳去 ② 筛选识别 时**不许卸载详情页**。
                    #   旧行为：这里无条件 request_leave_detail() → _leave_detail() 把库页
                    #   退回项目清单，于是筛完再点「项目库」时 in_detail() 已是 False，
                    #   下面由 `_manual_return_pid` 掌管的「直达详情」分支根本进不去，
                    #   只能落到清单（用户 2026-10-31 报的就是这个）。
                    #   现在：有改动照样问「是否保存」（不丢数据），只是不把详情页收起来。
                    _keep = (key == "filter"
                             and bool(getattr(self, "_manual_return_pid", "")))
                    if not lp.request_leave_detail(keep=_keep):
                        try:
                            self.nav_seg.setCurrentItem("library")
                        except Exception:
                            pass
                        return
                    _just_left = not _keep
                    # 去了 ②/③ 就说明这趟「手动筛选」的回程约定过期了 —— 清掉，
                    # 免得下次从同一个项目点「项目库」被误判成「刚筛完要回去」。
                    if not _keep:
                        self._manual_return_pid = ""
                elif getattr(self, "_manual_return_pid", ""):
                    # 详情页早就不在了（异常路径）→ 回程约定作废，别留着误触
                    self._manual_return_pid = ""
            except Exception:
                traceback.print_exc()
        if key == "skymap" and getattr(self, "skymap_page", None) is not None:
            page = self.skymap_page
        elif key == "stack":
            page = self.stack_page if self.stack_page is not None else self.filter_page
        elif key == "library":
            page = self.library_page if self.library_page is not None else self.filter_page
        else:
            page = self.filter_page
            key = "filter"
        # v3.1.227：切进星图前先抓下当前页画面，盖住网页首次绘制的黑帧。
        if key == "skymap" and page is not self.stackedWidget.currentWidget():
            fn = getattr(page, "prepare_placeholder", None)
            if callable(fn):
                try:
                    fn(self.stackedWidget.currentWidget())
                except Exception:
                    traceback.print_exc()
        # v3.0.10：显式 popOut=False——即便动画开关被重新打开也不再产生位移。
        try:
            self.stackedWidget.setCurrentWidget(page, False)
        except TypeError:
            # 旧版 StackedWidget.setCurrentWidget 不接受 popOut 参数
            self.stackedWidget.setCurrentWidget(page)
        except Exception:
            traceback.print_exc()
        # v3.0.10：兜底复位——万一此前有动画把页面挪到 y=76 后被打断（动画 stop /
        # 快速连点），位置不会自己回位，这里显式归零，页面永远贴在 (0,0)。
        if page is not None:
            try:
                page.move(0, 0)
            except Exception:
                pass
        # v3.0.7：切到②/③页时按①页最新结果刷新「可用帧」与帧列表，
        # 否则转过去看到的是上次（或初始）的 0 帧；项目库页刷新封面统计。
        if page is not None and page is not self.filter_page:
            fn = getattr(page, "refresh_source_info", None)
            if callable(fn):
                try:
                    fn()
                except Exception:
                    pass
        if page is not None and self.library_page is not None and page is self.library_page:
            # v3.1.65：刚从详情页退回时 `_leave_detail()` 已经刷过一遍，不再重复
            # （v3.0.31 记过：连刷两遍会让「返回项目库」明显卡一下）。
            if not _just_left:
                try:
                    self.library_page.refresh()
                except Exception:
                    pass
        # v3.0.82：两段导航互斥高亮（左侧①②③ / 右侧「设置」）——统一在这里收尾，
        # 免得每加一个切页入口就多一处判法。
        self._sync_nav_highlight(key)
        # v3.0.11：记住当前页，下次启动回到这里
        self._last_page = key


    def _sync_nav_highlight(self, key):
        """把「当前在哪一页」同步到顶部两段导航的高亮上（v3.0.82）。

        设置页独立成段后，两段必须**互斥**：在设置页时左侧不高亮、右侧高亮；回到
        工作页时相反。qfluentwidgets 的 SegmentedWidget 没有公开的「取消选中」接口，
        用模块级 _seg_clear() 处理。
        """
        try:
            if key == "settings":
                _seg_clear(self.nav_seg)
                if self.nav_set is not None:
                    self.nav_set.setCurrentItem("settings")
            else:
                if self.nav_set is not None:
                    _seg_clear(self.nav_set)
                if key in getattr(self.nav_seg, "items", {}):
                    self.nav_seg.setCurrentItem(key)
        except Exception:
            traceback.print_exc()

    # ------------------------------------------------------------------ #
    # v3.1.12 全局设置：悬浮卡片
    # ------------------------------------------------------------------ #
    def _build_settings_overlay(self):
        """建「全局设置」悬浮层：遮罩 + 居中卡片，卡片里装设置页本体。

        设置页不再是 stackedWidget 里的一页（不调 addSubInterface）——它现在只活在
        卡片里，由右上角「设置」按钮开合；底下那一页不切走、内容不动。
        """
        ov = _SettingsOverlay(self)
        self.settings_overlay = ov
        self.settings_page = settings_page_qt.GlobalSettingsPage(ov.card)
        self.settings_page.setObjectName("settingsPageQt")
        ov.card_layout.addWidget(self.settings_page)
        ov.closeHook = self._close_settings_card
        ov.b_close.clicked.connect(self._close_settings_card)
        # v3.1.185：设置里改「星图贴图 → 边缘柔化」后，正在看的星图页立刻跟着变
        card = getattr(self.settings_page, "skymap_card", None)
        if card is not None:
            try:
                card.featherSaved.connect(self._on_skymap_feather)
                card.siteSaved.connect(self._on_skymap_site)
            except Exception:
                traceback.print_exc()
        # v3.1.192：设置里做完星点解析 → 星图页立刻按新位置重贴
        sc = getattr(self.settings_page, "skymap_solve_card", None)
        if sc is not None:
            try:
                sc.solvedChanged.connect(self._on_skymap_solved)
            except Exception:
                traceback.print_exc()

    def _on_skymap_solved(self):
        page = getattr(self, "skymap_page", None)
        if page is None:
            return
        try:
            page.refresh_projects()
        except Exception:
            traceback.print_exc()

    def _on_skymap_feather(self, pct):
        """把设置页保存的柔化宽度转给星图页（页没建过就算了，下次进去自己读）。"""
        page = getattr(self, "skymap_page", None)
        if page is None:
            return
        try:
            page.set_feather(pct)
        except Exception:
            traceback.print_exc()

    def _on_skymap_site(self, lat, lon):
        """把设置页保存的观测地点转给星图页（地面层要用）。"""
        page = getattr(self, "skymap_page", None)
        if page is None:
            return
        try:
            page.set_site(lat, lon)
        except Exception:
            traceback.print_exc()

    def _toggle_settings_card(self):
        """「设置」按钮：开着就关，关着就开。"""
        ov = getattr(self, "settings_overlay", None)
        # v3.1.226 修复：懒建之后第一次点按钮时 ov 还没建（None），
        # 原来这里直接 return 会让第一次点击没反应。没建＝没打开，走打开流程去懒建。
        if ov is not None and ov.isVisible():
            self._close_settings_card()
        else:
            self._open_settings_card()

    def _open_settings_card(self):
        """打开设置卡片（不切页）：底下那一页保持原样，只是被遮罩压暗一档。"""
        ov = getattr(self, "settings_overlay", None)
        if ov is None and settings_page_qt is not None:
            # v3.1.216：懒建（构造里不建，省 2.3 秒启动时间）
            try:
                self._build_settings_overlay()
            except Exception:
                traceback.print_exc()
            ov = getattr(self, "settings_overlay", None)
        if ov is None:
            return
        # 从「项目库详情页」浮起卡片时，有未保存改动先问一句（与切页同一口径）。
        lp = self.library_page
        if lp is not None:
            try:
                if not lp.request_leave_detail():
                    return
            except Exception:
                traceback.print_exc()
        self._sync_settings_overlay()
        ov.show()
        ov.raise_()
        self._sync_nav_highlight("settings")

    def _close_settings_card(self):
        """关掉设置卡片；导航高亮还给当前停留的那一页。"""
        ov = getattr(self, "settings_overlay", None)
        if ov is None:
            return
        # v3.1.65：改过没点「保存」就关卡片（点遮罩 / 点 × / Esc 都会走到这里）
        # 原来一个字都不提，改动直接丢。先问一句，用户选择留下就不关。
        pg = getattr(self, "settings_page", None)
        try:
            dirty = bool(pg is not None and pg.is_dirty())
        except Exception:
            dirty = False
        if dirty:
            if not ask(t("设置还没保存"),
                       t("刚才改过的设置还没点「保存」，关掉就丢了。\n\n确定关闭吗？"),
                       self):
                return
            try:
                pg.mark_clean()
            except Exception:
                pass
        ov.hide()
        self._sync_nav_highlight(str(getattr(self, "_last_page", "") or "library"))

    def _sync_settings_overlay(self):
        """遮罩铺满窗口（标题栏那一档让出来），卡片按比例居中。

        标题栏不盖——否则浮层会把系统的最小化 / 关闭按钮一起挡住。
        """
        ov = getattr(self, "settings_overlay", None)
        if ov is None:
            return
        try:
            top = max(0, self.titleBar.height())
        except Exception:
            top = 0
        ov.setGeometry(0, top, self.width(), max(1, self.height() - top))
        ov.sync_size()

    # ------------------------------------------------------------------ #
    # v3.0.1 深色模式：原生容器调色板同步
    # ------------------------------------------------------------------ #
    def _apply_app_palette(self, name):
        """setTheme 不改 QApplication 调色板，这里手动同步，保证未注册 QSS 的原生容器
        （QScrollArea 视口 / 参数容器 / QFrame）在深色下不再残留白底。"""
        dark = (name == "dark")
        app = QApplication.instance()
        if dark:
            # v3.0.97：深色取值统一走 _dark_palette()（与启动前预热同一份）。
            pal = _dark_palette()
        else:
            pal = QPalette()
            # 浅色：还原系统标准调色板（避免残留上一次的暗色取值）
            if app is not None:
                try:
                    pal = app.style().standardPalette()
                except Exception:
                    pal = QPalette()
            else:
                pal = QPalette()
            pal.setColor(QPalette.Base, QColor(255, 255, 255))
            pal.setColor(QPalette.Window, QColor(243, 243, 243))
            pal.setColor(QPalette.WindowText, QColor(20, 20, 20))
            pal.setColor(QPalette.Text, QColor(20, 20, 20))
        if app is not None:
            app.setPalette(pal)
        self.setPalette(pal)
        # v3.0.58：原生悬停提示气泡统一深色。
        # 此前各处零散用 setToolTip（裸 Qt 原生提示），在 Windows 上 QToolTip 的
        # 底色由**系统主题**决定（实测 #ffffe1 淡黄），QApplication.setPalette 里
        # 设的 ToolTipBase 并不会被它采纳——于是深色界面里到处弹淡黄/白色的框
        # （v3.0.45 只把三处改成了 ToolTipFilter，治标不治本）。
        # 这里用应用级 QToolTip 样式表一次性根治：所有 setToolTip 的控件都跟主题。
        # v3.0.97：实现抽到模块级 _apply_tooltip_style()，启动前预热可复用同一份。
        if app is not None:
            _apply_tooltip_style(app, dark)
        # v3.0.41：顶层窗口开启「自动填充背景」。
        # Qt 的顶层窗口默认**不**用 QPalette.Window 绘制自身（调色板只被子控件
        # 继承），于是 showMaximized() 之后、子控件完成 polish / 布局之前，露出
        # 的是系统白底——用户看到的就是「主界面先全白一下」。打开自动填充后，
        # 窗口一出现即为深色。这里走调色板而不是 setStyleSheet：后者会整个替换
        # 掉 FluentWindow 自身的样式表，把 Fluent 控件打回 Qt 原生外观。
        self.setAutoFillBackground(True)
        # 页面内原生容器显式透出窗口背景
        for page in (self.filter_page, self.stack_page):
            for attr in ("scroll", "_param_panel", "_panel"):
                w = getattr(page, attr, None)
                if w is not None:
                    fn = getattr(w, "enableTransparentBackground", None)
                    if callable(fn):
                        try:
                            fn()
                        except Exception:
                            pass
        try:
            self.titleBar.update()
        except Exception:
            pass

    # ------------------------------------------------------------------ #
    # v3.0.97 启动底色：窗口表面恒由程序自己涂深色（Win7 / Win10 / Win11 一套行为）
    # ------------------------------------------------------------------ #
    def _disable_mica(self):
        """关掉 Win11 的 mica 系统背景（Win7 / Win10 上本就不生效，直接返回）。

        `FluentWidget.__init__` 默认 `setMicaEffectEnabled(True)`；开启后
        `_normalBackgroundColor()` 返回**全透明**，窗口自身那层 paintEvent 等于
        什么都没画，整块背景交给 DWM 的毛玻璃——系统还没把玻璃换成深色时，
        露出来的就是用户看到的白（最小化再还原会触发重新落地，所以那一下能恢复）。
        关掉后窗口按 `_darkBackgroundColor`(#202020) 自己涂满，与 Win10 表现一致。
        Windows 11 少一点点毛玻璃质感，但底色本来就是 #202020，肉眼几乎无差。
        """
        try:
            fn = getattr(self, "setMicaEffectEnabled", None)
            if callable(fn):
                fn(False)
        except Exception:
            traceback.print_exc()
        # 兜底：万一控件库改了实现、早退路径没把 _isMicaEnabled 置回 False，
        # 这里直接钉死，保证 _normalBackgroundColor() 一定走不透明分支。
        try:
            self._isMicaEnabled = False
        except Exception:
            pass

    def _confirm_dark_surface(self):
        """窗口首次显示时、首帧绘制**之前**再确认一遍表面（v3.0.97）。

        `setAutoFillBackground(True)` 管的是「paintEvent 尚未跑到那一帧」，而
        Fluent 窗口的底色是在 paintEvent 里按 `self.backgroundColor` 画的。
        这里把「原生句柄已创建 + DWM 状态已落地」之后再同步一次调色板并强制重绘，
        等于把「最小化再还原之后才变深色」那一下**主动提前**到启动时做掉，
        用户不需要再手动最小化。
        """
        try:
            self._disable_mica()
            self._apply_app_palette("dark")
            self.update()
            tb = getattr(self, "titleBar", None)
            if tb is not None:
                tb.update()
        except Exception:
            traceback.print_exc()

    def showEvent(self, event):
        # v3.0.97：只在**首次**显示时确认一次；此后最小化 / 还原不再重复这套。
        super().showEvent(event)
        if getattr(self, "_dark_surface_confirmed", False):
            return
        self._dark_surface_confirmed = True
        self._confirm_dark_surface()

    def resizeEvent(self, event):
        """左栏隐藏后标题栏不再需要为它留 46px 偏移。"""
        super().resizeEvent(event)
        try:
            self.titleBar.move(0, 0)
            self.titleBar.resize(self.width(), self.titleBar.height())
        except Exception:
            pass
        # v3.0.24：左下角进度浮层卡片随窗口重排
        card = getattr(self, "pipeline_card", None)
        if card is not None and card.isVisible():
            try:
                card.reposition()
            except Exception:
                pass
        # v3.1.12：设置悬浮卡片随窗口重排（遮罩铺满、卡片按比例居中）
        ov = getattr(self, "settings_overlay", None)
        if ov is not None and ov.isVisible():
            self._sync_settings_overlay()

    def keyPressEvent(self, event):
        """v3.1.12：设置卡片打开时，Esc 只关卡片（不关窗口、不退出程序）。"""
        ov = getattr(self, "settings_overlay", None)
        try:
            if (ov is not None and ov.isVisible()
                    and event.key() == Qt.Key_Escape):
                self._close_settings_card()
                event.accept()
                return
        except Exception:
            traceback.print_exc()
        super().keyPressEvent(event)

    # v3.0.8：toggle_theme() 随浅色模式一并移除（只保留深色，不再需要切换入口）

    # ------------------------------------------------------------------ #
    # 配置读写
    # ------------------------------------------------------------------ #
    def _load_config(self):
        cfg = load_config()
        self.apply_config(cfg)

    def apply_config(self, cfg):
        """把外部配置字典应用到两个页面（与旧 Tk 版键名一致，多余键忽略）。"""
        cfg = cfg if isinstance(cfg, dict) else {}
        if self.stack_page is not None:
            try:
                self.stack_page.apply_config(cfg.get("stack") if cfg else None)
            except Exception:
                traceback.print_exc()
        try:
            self.filter_page.apply_config(cfg or {})
        except Exception:
            traceback.print_exc()
        # 主题：v3.0.8 起只保留深色。config.json 的 "theme" 键照旧写入（保持向后
        # 兼容，旧配置也能直接载入），但读进来不再生效，一律按深色渲染。
        self.apply_theme("dark")
        # 窗口几何：按屏幕可用区钳制（尺寸不超可用区、位置不出屏幕）
        self._apply_geometry(cfg.get("geometry"))
        # v3.0.3：启动是否最大化。config.json 里没有 "maximized" 键（老配置 / 首次
        # 运行）一律默认最大化；用户取消最大化后关闭窗口会写回 False，下次按普通
        # 窗口启动并还原上面刚设好的尺寸与位置。
        mx = cfg.get("maximized") if isinstance(cfg, dict) else None
        self._start_maximized = True if mx is None else bool(mx)
        # 分栏位置（布局完成后再设）
        # v3.1.25：取出时也钳到合理区间 —— 旧配置里可能存着 136 这种「窗口被挤窄时
        # 被压出来的最小宽度」，直接照搬会让左栏永远宽不起来（存的一端在 cfg.py 同钳）。
        try:
            sash = int(cfg.get("sash"))
        except (TypeError, ValueError):
            sash = 0
        if sash > 0:
            sash = max(FILTER_SASH_MIN, min(FILTER_SASH_MAX, sash))
            QTimer.singleShot(300, lambda: self._set_sash(sash))
        if self.stack_page is not None:
            try:
                self.stack_page.refresh_source_info()
            except Exception:
                traceback.print_exc()
        # v3.0.11：上次停留的页面（只增键；缺失 / 非法一律 None，由 _goto_start_page
        # 决定默认页）。旧 config.json 没有这个键，行为不变（首次默认项目库）。
        # v3.1.12：设置改成悬浮卡片后**不再是可停留的页**——白名单里去掉 "settings"
        # （老配置里存着 "settings" 的会落到 None，启动回项目库，不会开机弹卡片）。
        lp = cfg.get("last_page") if isinstance(cfg, dict) else None
        self._last_page = lp if lp in ("library", "filter", "stack") else None

    def _goto_start_page(self):
        """启动页：优先上次停留的页面，首次运行进项目库（作为进入项目的入口）。"""
        key = str(getattr(self, "_last_page", "") or "")
        if key not in ("library", "filter", "stack"):
            key = "library" if self.library_page is not None else "filter"
        if key == "library" and self.library_page is None:
            key = "filter"
        # v3.0.82：高亮统一由 _switch_page() 收尾的 _sync_nav_highlight() 负责，
        # 这里不再重复设（此前对 "settings" 调 nav_seg.setCurrentItem 是空操作，
        # 设置页启动时左侧会残留高亮）。
        self._switch_page(key)

    def _set_sash(self, sash):
        try:
            sizes = self.filter_page._splitter.sizes()
            total = sum(sizes)
            if total > sash:
                self.filter_page._splitter.setSizes([sash, total - sash - sizes[2], sizes[2]])
        except Exception:
            pass

    def _apply_geometry(self, geo):
        """窗口几何：尺寸与位置一律钳制到屏幕可用区（修复跑到屏幕外 / 超大）。"""
        screen = QGuiApplication.primaryScreen()
        avail = screen.availableGeometry() if screen else QRect(0, 0, 1440, 940)
        parsed = parse_geometry(geo) if geo else None
        if not parsed:
            w = min(1520, avail.width() - 40)
            h = min(940, avail.height() - 40)
            self.resize(max(900, w), max(620, h))
            self._normal_geom = QRect(self.geometry())
            return
        w, h, x, y = parsed
        w = max(900, min(int(w), avail.width()))
        h = max(620, min(int(h), avail.height()))
        if x is None or y is None:
            self.resize(w, h)
            self._normal_geom = QRect(self.geometry())
            return
        x = max(avail.left(), min(int(x), avail.right() - w))
        y = max(avail.top(), min(int(y), avail.bottom() - h))
        self.setGeometry(x, y, w, h)
        # v3.0.3：记下「普通窗口几何」，供最大化时回写 config（见 geometry_str）
        self._normal_geom = QRect(self.geometry())

    def collect_config(self):
        cfg = self.filter_page.collect_config()
        cfg["theme"] = self._theme
        cfg["geometry"] = self.geometry_str()
        cfg["maximized"] = bool(self.isMaximized())   # v3.0.3：记住是否最大化启动
        # v3.0.11：只增键——记住上次停留的页面，下次启动直接回到那里
        cfg["last_page"] = str(getattr(self, "_last_page", "filter") or "filter")
        # v3.1.245：保留界面语言（设置页「界面语言」卡片写入 config.json；这里回写时别冲掉）
        try:
            _lc = load_config()
            if _lc.get("language"):
                cfg["language"] = _lc.get("language")
        except Exception:
            pass
        if self.stack_page is not None:
            try:
                cfg["stack"] = self.stack_page.collect_config()
            except Exception:
                traceback.print_exc()
        return cfg

    def save_config_now(self):
        save_config(self.collect_config())

    def closeEvent(self, ev):
        # v3.1.65：后台还有活在跑时先拦一下 —— QThread 在父对象析构时还在运行会
        # qFatal 直接崩进程（栈页/筛选页/一键执行都是这种结构）。这里先问、再
        # 让各线程收尾、最多等 4 秒；用户选「取消」则窗口不关。
        busy = self._busy_tasks()
        if busy:
            if not ask(t("还有任务在跑"),
                       t("下面这些任务还没结束：\n\n  · %s\n\n现在退出会中断它们"
                       "（已处理的帧不受影响，但本次不会出成品）。\n确定要退出吗？")
                       % "\n  · ".join(busy), self):
                ev.ignore()
                return
            self._stop_busy_tasks()
        # v3.0.26：停在项目详情页且有未保存改动时，先问是否保存（取消则不关窗）
        lp = getattr(self, "library_page", None)
        if lp is not None:
            try:
                if not lp.request_leave_detail():
                    ev.ignore()
                    return
            except Exception:
                traceback.print_exc()
        try:
            self.save_config_now()
        finally:
            super().closeEvent(ev)

    # ---- 关窗前的后台任务收集 / 收尾（v3.1.65） -------------------------- #
    def _busy_tasks(self):
        """返回还在跑的任务名列表（空列表＝没有活）。

        逐个入口问，任何一处取不到就当「没在跑」：关窗不该因为某个页面
        没加载出来而卡住用户。
        """
        out = []
        q = getattr(self, "pipeline_queue", None)
        if q is not None:
            try:
                if q.busy():
                    n = len([x for x in q.snapshot()
                             if x.get("state") == "pending"])
                    out.append(t("一键执行") + (t("（另有 %d 个项目在排队）") % n if n else ""))
            except Exception:
                pass
        fp = getattr(self, "filter_page", None)
        if fp is not None and bool(getattr(fp, "running", False)):
            out.append(t("筛选页的批量识别"))
        sp = getattr(self, "stack_page", None)
        if sp is not None and bool(getattr(sp, "_running", False)):
            out.append(t("堆栈页的叠加"))
        # 兜底：任何还是 QThread 子对象且在跑的（扫描 / 重新分组 / 封面 / 预览…）。
        # 上面三个入口已覆盖的线程不重复报——它们的 stop 由页面自己管。
        skip = set()
        for page in (fp, sp):
            if page is not None:
                skip.update(id(x) for x in page.findChildren(QThread))
        for th in self.findChildren(QThread):
            if id(th) in skip:
                continue
            try:
                if not th.isRunning():
                    continue
            except Exception:
                continue
            out.append(t("后台线程（%s）") % type(th).__name__.lstrip("_"))
        return out

    def _stop_busy_tasks(self):
        """请所有后台任务收尾，再等它们退出（总计最多 4 秒，超时不强杀）。"""
        try:
            q = getattr(self, "pipeline_queue", None)
            if q is not None:
                q.cancel_all()
        except Exception:
            traceback.print_exc()
        for attr, fn in (("filter_page", "request_stop"),
                         ("stack_page", "stop")):
            page = getattr(self, attr, None)
            f = getattr(page, fn, None) if page is not None else None
            if callable(f):
                try:
                    f()
                except Exception:
                    traceback.print_exc()
        # v3.1.192：设置里的星点解析是网络轮询，得先让它放下手上这张，再等线程退出
        sc = getattr(getattr(self, "settings_page", None), "skymap_solve_card", None)
        f = getattr(sc, "stop_worker", None) if sc is not None else None
        if callable(f):
            try:
                f()
            except Exception:
                traceback.print_exc()
        try:
            threads = [th for th in self.findChildren(QThread) if th.isRunning()]
        except Exception:
            threads = []
        if not threads:
            return
        # 4 秒是**总数**，不是每个线程各 4 秒 —— 否则点一下「退出」要等半天。
        left_ms = 4000
        for th in threads:
            if left_ms <= 0:
                break
            t0 = time.time()
            try:
                th.wait(left_ms)
            except Exception:
                traceback.print_exc()
            left_ms -= int((time.time() - t0) * 1000)
            try:
                QApplication.processEvents()   # 让「正在中止…」的提示重绘一次
            except Exception:
                pass

