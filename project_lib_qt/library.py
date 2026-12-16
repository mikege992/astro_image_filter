# -*- coding: utf-8 -*-
"""project_lib_qt.library —— 项目库页（ProjectLibraryPage）：封面流/平铺切换与新建入口。

（自原单文件 `project_lib_qt.py` 拆分而来；对外接口由包 `__init__` 统一再导出。）
"""
from i18n import t  # i18n
import os
import time
import traceback

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QCursor, QIcon
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QListWidget, QListWidgetItem,
                               QStackedWidget, QVBoxLayout, QWidget)
from qfluentwidgets import (Action, BodyLabel, CaptionLabel, CardWidget, ComboBox,
                            FluentIcon, InfoBar, InfoBarPosition, RoundMenu)
from qt_ui_kit import Edit, Lbl, PBtn, install_fluent_scrollbars, make_message_box

import catalog as cat
import project_model as pm
import ui_metrics as M

from .cover import (_COVER_CACHE, _COVER_FILE_SINKS, _COVER_VIEWS, COVER_SRC_H,
                    COVER_SRC_W, _cover_cache_key, _cover_note, cover_file_forget,
                    cover_file_request, cover_pixmap_cached, cover_placeholder,
                    cover_prefetch, cover_request)
from .coverflow import CoverFlowView
from .detail import ProjectDetailView
from .newproject import NewProjectDialog
from .style import COVER_H, COVER_W
from .widgets import TileItemDelegate, ask_name

class ProjectLibraryPage(QWidget):
    """① 项目库页。外部通过 app 访问主窗口（筛选页 / 堆栈页）。"""

    def __init__(self, app=None):
        super().__init__()
        self.app = app
        self.projects = pm.load_library()
        self._sort_key = "modified"
        self._filter_text = ""
        self._detail_index = -1
        self._detail_pid = ""          # v3.0.52：进详情页时记项目 id，返回按 id 恢复焦点
        self._tiles_syncing = False    # v3.0.52：平铺 ↔ 封面流互相同步时的回环守卫
        self._build_ui()
        # v3.1.231：注册到封面更新广播 —— 后台生成完一张会直接回调
        # `_on_cover_built()` 换平铺格子的 icon（以前只有封面流在集合里，
        # 平铺完全靠 280ms 轮询兜底，轮询一中断就永久灰块）。
        try:
            _COVER_VIEWS.add(self)
        except Exception:
            traceback.print_exc()
        self.refresh()

    def _msgbox(self, title, text, yes=None, cancel=None, hide_cancel=False):
        """本页统一的 MessageBox 构造入口（v3.0.67：不再裸写 MessageBox）。"""
        return make_message_box(title, text, self, yes=yes, cancel=cancel,
                                hide_cancel=hide_cancel)

    # ---------------- 界面 ---------------- #
    def _build_ui(self):
        root = QVBoxLayout(self)
        # v3.0.29 8pt 栅格：页面留白 = PAD_PAGE(16,8,16,8)——左右 2 格、上下 1 格
        root.setContentsMargins(*M.PAD_PAGE)
        root.setSpacing(M.FRAME_GAP)   # 8：页面框架级（页头 / 正文 / 底栏）

        # 工具条
        bar = QWidget(self)
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(M.TOOL_GAP)
        self.search_edit = Edit(parent=self, placeholder=t("搜索项目名 / 天体 / 标签"))
        self.search_edit.setFixedWidth(220)
        self.search_edit.textChanged.connect(self._on_search)
        bl.addWidget(self.search_edit)

        self.sort_box = ComboBox(self)
        self.sort_box.addItems([t("最近修改"), t("最近创建"), t("名称"), t("总积分")])
        self.sort_box.setFixedWidth(120)
        self.sort_box.currentIndexChanged.connect(self._on_sort)
        bl.addWidget(self.sort_box)

        bl.addStretch(1)
        # v3.0.15：封面流 / 平铺 视图切换
        self.btn_view_flow = PBtn(t("封面流"), FluentIcon.PHOTO, parent=self)
        self.btn_view_tile = PBtn(t("平铺"), FluentIcon.VIEW, parent=self)
        self.btn_view_flow.setFixedHeight(M.CTRL_H)
        self.btn_view_tile.setFixedHeight(M.CTRL_H)
        self.btn_view_flow.clicked.connect(lambda: self._set_view("flow"))
        self.btn_view_tile.clicked.connect(lambda: self._set_view("tiles"))
        bl.addWidget(self.btn_view_flow)
        bl.addWidget(self.btn_view_tile)
        self.btn_new = PBtn(t("新建项目"), FluentIcon.ADD, primary=True, parent=self)
        self.btn_new.clicked.connect(self.new_project)
        self.btn_dup = PBtn(t("复制"), FluentIcon.COPY, parent=self)
        self.btn_dup.clicked.connect(self.duplicate_project)
        self.btn_del = PBtn(t("删除"), FluentIcon.DELETE, parent=self)
        self.btn_del.clicked.connect(self.delete_project)
        # v3.0.26：删除「配置详情」按钮（用户要求）——打开详情仍可双击封面 / 平铺项
        for b in (self.btn_new, self.btn_dup, self.btn_del):
            bl.addWidget(b)
        self.bar = bar          # v3.0.26：进详情页时整条工具条隐藏
        root.addWidget(bar)

        # 浏览 / 详情 两层
        self.stack = QStackedWidget(self)
        try:
            self.stack.setAnimationEnabled(False)   # v3.0.10：全窗口统一无切页动画
        except Exception:
            pass

        browse = QWidget(self)
        bl2 = QVBoxLayout(browse)
        bl2.setContentsMargins(0, 0, 0, 0)
        bl2.setSpacing(M.SECTION_GAP)
        # v3.0.15：封面流 与 平铺 两种预览，用 view_stack 切换
        self.view_stack = QStackedWidget(self)
        try:
            self.view_stack.setAnimationEnabled(False)
        except Exception:
            pass
        self.flow = CoverFlowView(self)
        self.flow.currentChanged.connect(self._on_current_changed)
        self.flow.itemActivated.connect(self.open_detail)
        # v3.1.195：封面右下角圆钮 → 在星图里看这个项目
        self.flow.skyRequested.connect(self._open_sky_index)
        # v3.1.10：封面流里右键某张卡 → 项目菜单（重命名 / 复制 / 删除）
        self.flow.contextRequested.connect(self._flow_menu)
        self.view_stack.addWidget(self.flow)
        # 平铺视图：网格缩略图
        self.tiles = QListWidget(self)
        self.tiles.setObjectName("tileList")   # v3.0.15：用 #id 选择器提高 QSS 优先级
        self.tiles.setViewMode(QListWidget.IconMode)
        self.tiles.setResizeMode(QListWidget.Adjust)
        self.tiles.setSpacing(M.CARD_GAP)   # 16：平铺项之间 = 卡片间距，同级
        self.tiles.setMovement(QListWidget.Static)
        self.tiles.setIconSize(QSize(M.TILE_COVER_W, M.TILE_COVER_H))
        self.tiles.itemActivated.connect(self._on_tile_activated)
        # v3.1.10：平铺视图右键 → 同一个项目菜单（封面流那侧走 contextRequested）
        self.tiles.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tiles.customContextMenuRequested.connect(self._tiles_menu)
        # v3.0.52：平铺选中 → 同步给封面流。旧版只有双击（itemActivated）才带索引，
        # 单击选中根本没同步，于是「删除」删的是封面流当前项，不是点中的那个。
        self.tiles.currentItemChanged.connect(self._on_tile_current_changed)
        # v3.0.85：选中高亮的唯一出口 —— 不再是「铺一层填充」，
        # 而是「在外圈描一圈边」，封面与文字一个像素都不被盖住。
        _tile_dlg = TileItemDelegate(self.tiles)
        # v3.1.195：平铺卡片封面右下角的星图圆钮（悬停才出现）
        _tile_dlg.skyRequested.connect(self._open_sky_index)
        self.tiles.setItemDelegate(_tile_dlg)
        self.tiles.setMouseTracking(True)     # 圆钮要跟 hover 一起出现
        self.view_stack.addWidget(self.tiles)
        self._apply_tiles_theme()   # v3.0.15：平铺底色与 GUI 主题统一（去掉白底）
        # v3.0.68：平铺是 Qt 原生 QListWidget，自带系统粗滚动条（与另两页的
        # Fluent 细条不一样，用户实测指出）。换成 Fluent 滚动条——统一入口。
        self.tiles_sb = install_fluent_scrollbars(self.tiles)
        bl2.addWidget(self.view_stack, 1)

        self.info_lb = Lbl(BodyLabel, "", self)
        self.info_lb.setWordWrap(True)
        bl2.addWidget(self.info_lb)

        acts = QWidget(self)
        al = QHBoxLayout(acts)
        al.setContentsMargins(0, 0, 0, 0)
        al.setSpacing(M.TOOL_GAP)
        self.btn_to_filter = PBtn(t("在筛选页打开"), FluentIcon.SEARCH, parent=self)
        self.btn_to_filter.clicked.connect(self.open_in_filter_page)
        self.btn_to_stack = PBtn(t("在堆栈页打开"), FluentIcon.PHOTO, parent=self)
        self.btn_to_stack.clicked.connect(self.open_in_stack_page)
        al.addWidget(self.btn_to_filter)
        al.addWidget(self.btn_to_stack)
        al.addStretch(1)
        hint = Lbl(CaptionLabel, t("滚轮 / ← → 翻页；点左侧空白向左、点右侧空白向右（循环）；"
                   "点封面选中，再点一次或双击打开详情"), self)
        al.addWidget(hint)
        bl2.addWidget(acts)

        # v3.0.15：库首页底部「系统 GPU 检测」入口
        gpu_card = CardWidget(self)
        gl = QHBoxLayout(gpu_card)
        gl.setContentsMargins(*M.PAD_PANEL)
        gl.setSpacing(M.GAP_SM)
        self.gpu_lb = Lbl(CaptionLabel, t("系统 GPU 状态：点击「检测」查看"), self)
        gl.addWidget(self.gpu_lb, 1)
        self.btn_gpu_detect = PBtn(t("检测"), FluentIcon.SEARCH, parent=self)
        self.btn_gpu_detect.setFixedWidth(72)
        self.btn_gpu_detect.setFixedHeight(M.CTRL_H)
        self.btn_gpu_detect.clicked.connect(self._detect_gpu)
        gl.addWidget(self.btn_gpu_detect)
        bl2.addWidget(gpu_card)
        # v3.0.50：整条隐藏（用户要求）——卡片本身与探测入口都保留，
        # 恢复时只需删掉下面这行、把 _detect_gpu(silent=True) 放回。
        # 隐藏期间不探测：省一次 OpenCV CUDA/OpenCL 枚举，库首页启动更快。
        self.gpu_card = gpu_card
        gpu_card.hide()
        self.stack.addWidget(browse)

        self.detail = ProjectDetailView(self)
        self.detail.onSaved.connect(self._on_detail_saved)
        self.detail.onBack.connect(self._on_detail_back)
        self.stack.addWidget(self.detail)
        # v3.0.49：封面缩略图生成完的回写出口（后台线程 → 项目记录 → 落盘）
        _COVER_FILE_SINKS.append(self._on_cover_file_ready)

        root.addWidget(self.stack, 1)

    # ---------------- 数据 ---------------- #
    def _cur_index(self):
        return self.flow.current_index()

    def _selected_index(self):
        """当前视图里用户**真正选中**的项目索引（v3.0.52 统一出口）。

        平铺视图以 tiles 当前行为准，封面流以 flow 当前项为准——两边由
        `_on_tile_current_changed` / `_build_tiles` 双向同步，所以任意时刻都一致。
        旧版所有入口一律读 `flow.current_project()`，平铺模式下点选项目不会同步
        过去，于是「删除 / 复制 / 在筛选页打开 / 在堆栈页打开」全都作用在封面流
        当前项上（多半是第一个项目），跟用户点中的那个不是同一个。
        """
        if self.view_stack.currentIndex() == 1:      # 1 = 平铺视图
            row = self.tiles.currentRow()
            if row >= 0:
                return row
        return self.flow.current_index()

    def _selected_project(self):
        """当前选中的项目；库页所有「对当前项目」的操作都走这里。"""
        items = self.flow.projects()
        i = self._selected_index()
        return items[i] if 0 <= i < len(items) else None

    def _visible_projects(self):
        q = (self._filter_text or "").strip().lower()
        items = self.projects
        if q:
            def hit(p):
                tg = p.get("target", {}) or {}
                blob = " ".join([str(p.get("name") or ""), str(tg.get("name") or ""),
                                 str(tg.get("constellation") or ""),
                                 " ".join(p.get("tags") or [])]).lower()
                return q in blob
            items = [p for p in items if hit(p)]
        return pm.sort_projects(items, self._sort_key)

    def showEvent(self, ev):
        """切回项目库：库文件若在别的页面被改过，就重读一次（v3.1.228）。

        用户 2026-12-11：详情页里设完自定义封面 / 保存项目后切回项目库，那一格
        还是灰块 —— 页面内存里是**改之前**的 cover 路径，封面缓存按旧键命中了
        「改之前那张占位图」，于是永远看不出更新。库文件 mtime 变了就 refresh；
        `pm.load_library()` 自身有 mtime 缓存，重读成本只有一次 deepcopy。
        """
        super().showEvent(ev)
        try:
            _m = os.path.getmtime(pm.library_path())
        except OSError:
            _m = 0.0
        if _m and abs(_m - float(getattr(self, "_lib_mtime", 0.0))) > 1e-6:
            try:
                self.refresh(keep_index=True)
            except Exception:
                traceback.print_exc()

    def refresh(self, keep_index=True, focus_pid=None):
        # v3.0.12：重新读盘。原实现只重排内存 self.projects，磁盘上有变化
        #（手工编辑 projects.json / 多入口写入）时界面永远不刷新。
        # 库页所有操作都即时 _save()，内存无未落盘状态，重读安全。
        #
        # v3.0.52：focus_pid 指定「焦点必须落在这个 id 的项目上」。默认排序是
        # modified 降序，详情页里一保存项目就排到列表最前，只按索引恢复必然错位。
        # v3.1.228：记下库文件 mtime，供 `showEvent` 判断「切回来时要不要重读」。
        try:
            self._lib_mtime = os.path.getmtime(pm.library_path())
        except OSError:
            self._lib_mtime = 0.0
        self.projects = pm.load_library()
        items = self._visible_projects()
        idx = self._cur_index() if keep_index else 0
        if focus_pid:
            for _i, _p in enumerate(items):
                if _p.get("id") == focus_pid:
                    idx = _i
                    break
        for p in self.projects:
            pm.project_stats(p)
        # v3.0.80：封面摘要要带「堆栈累计时间」——绘制时不能读盘，先一次性预取
        self._reload_stack_hours(self.projects)
        self.flow.set_projects(items)
        n = len(self.flow.projects())
        if n:
            idx = min(idx, n - 1)
            self.flow.set_current_index(idx, animate=False)
            # v3.1.164：不等切到平铺，打开项目库就把焦点附近的封面排进后台队列。
            # 读的是已落盘的小封面图（十几 KB），用户还没切过去基本就备好了。
            cover_prefetch(items, idx, wrap=False)
        self._update_info()
        # v3.0.31：平铺视图不可见时不重建（切到平铺时 _set_view 会补建）。
        # 旧版无论当前在看哪种视图都建一遍全量瓷砖，等于白做一份封面。
        if self.view_stack.currentIndex() == 1:
            self._build_tiles(focus_index=idx)
        self._set_view("flow" if self.view_stack.currentIndex() == 0 else "tiles",
                       silent=True)
        self.btn_to_filter.setEnabled(n > 0)
        self.btn_to_stack.setEnabled(n > 0)
        # v3.0.54：旧封面（v3.0.53 及更早落盘的 240×320）尺寸不足 → 后台重建一次。
        # 只在库页**首次** refresh 时扫一遍（打开详情页 / 保存后另有触发点），
        # 否则每次返回库页都要把所有项目重查一遍尺寸。
        if not getattr(self, "_cover_size_checked", False):
            self._cover_size_checked = True
            for _p in items:
                try:
                    if not pm.cover_file_valid(_p):
                        cover_file_request(_p)
                except Exception:
                    pass

    def _save(self):
        return pm.save_library(self.projects)

    # 封面摘要的「堆栈累计时间」（v3.0.80） ---------------------------- #
    @staticmethod
    def _stack_hours_of(proj):
        """该项目堆栈累计时间（小时）——**与详情页摘要同一个出口** `pm.project_summary`

        ★ v3.1.243（用户 2026-12-16）：以前这里直接读 `stack_result.json` 的
        `stack_seconds`，和详情页（去副本 / 多天区按片汇总 / 记录优先）口径不同：
        M42 详情显示 15h02m、库页卡片却是 23h08m。现在统一走 `project_summary()`。
        没堆栈 / 读坏一律 0.0。
        """
        try:
            # v3.1.243：走轻量出口 `pm.stack_totals`（同口径，但不算按片表 / 贡献者
            # —— 全库 35 个项目走 `project_summary` 要 4 秒，走这个只要零点几秒）
            st = pm.stack_totals(proj) or {}
            return float(st.get("seconds") or 0.0) / 3600.0
        except Exception:
            return 0.0

    def _reload_stack_hours(self, items):
        """预取封面摘要要用的「堆栈累计时间」表（v3.0.80）。

        封面流那行是**绘制时现画**的，绘制里不能读盘 → 刷新 / 封面重建时算好放
        内存（`self._stack_hours`），封面流通过 `set_stack_hours()` 收下。平铺视图
        直接从 `self._stack_hours` 取 —— 两处**同一份数**，不会一个有一处没有。
        """
        m = {}
        for p in (items or []):
            pid = (p or {}).get("id")
            if pid:
                m[pid] = self._stack_hours_of(p)
        self._stack_hours = m
        try:
            self.flow.set_stack_hours(m)
        except Exception:
            pass

    @staticmethod
    def _sky_type(p):
        """天体分类自动判断（v3.0.50）：项目名称 → 目标名 → 星表反查，都落空才用手填值。

        旧版显示的是新建时手填的 target.type，用户基本不会填，于是常年挂个「—」。
        星表（catalog）里 M/NGC/IC 及常见别名都带类型，按名字反查即可；查不到再退回
        手填类型，最后兜底「未分类」。
        """
        tg = p.get("target", {}) or {}
        for q in ((p.get("name") or ""), (tg.get("name") or "")):
            q = (q or "").strip()
            if not q:
                continue
            try:
                info = cat.lookup_object(q)
            except Exception:
                info = None
            if info and info.get("type"):
                return info["type"]
        return (tg.get("type") or "").strip() or t("未分类")

    def _update_info(self):
        p = self._selected_project()
        if p is None:
            self.info_lb.setText(t("共 %d 个项目") % len(self.projects))
            return
        st = pm.project_stats(p)
        gear = p.get("gear", {}) or {}
        # v3.0.50：堆栈结果（有无 / 累计时间 / 新素材）出自输出目录的 stack_result.json，
        # 带 mtime 缓存，滚轮翻页不会反复读盘。
        res = pm.load_stack_result(p)
        # v3.0.71：「已堆栈」不再只看记录在不在 —— stack_result.json 是**累计快照**，
        # 可能记着一堆早已不存在的成品（IC 4996：界面显示已堆栈、文件夹里一个都没有）。
        # 这里按「记录里的成品是否还有真在的」判；东西没了就如实说，不再替它圆场。
        alive, _miss = pm.live_stack_outputs(p, res)
        if not res:
            st_state = t("未堆栈")
        elif alive or not (res.get("outputs") or []):
            st_state = t("已堆栈")        # 老记录没有 outputs 字段 → 按老口径，不误报
        else:
            st_state = t("成品已不在")
        bits = [
            # v3.0.50：开头用项目名称 + 自动识别的天体分类（旧版是「目标：M42（发射星云）」）
            "%s（%s）" % ((p.get("name") or "").strip() or "—", self._sky_type(p)),
            # v3.0.50：状态 = 是否已堆栈（旧版是手填的「进行中」，跟处理进度无关）
            st_state,
            # v3.0.50：「总积分」改名为「素材累计时间」，并并列「堆栈累计时间」
            t("素材累计时间 %.2f h") % (st.get("light_hours", 0.0)),
            # v3.1.243：与详情页同一出口（以前直接读 stack_seconds，含已删副本）
            t("堆栈累计时间 %.2f h") % self._stack_hours_of(p),
            t("滤镜：%s") % (" / ".join(st.get("filters", [])) or "—"),
            # v3.0.30：器材参数界面下线后，信息条改显示「拍摄设备名称」（新建时填写）
            t("器材：%s") % (gear.get("telescope") or gear.get("camera_model") or "—"),
            t("修改：%s") % (p.get("modified") or "—"),
        ]
        # v3.0.50：帧组里出现了上次堆栈之后的新素材 → 末尾追加提示
        newf = pm.new_material_frames(p, res)
        if newf:
            bits.append(t("有新素材 %d 帧") % len(newf))
        self.info_lb.setText("　｜　".join(bits))

    # ---------------- 视图：封面流 / 平铺（v3.0.15） ---------------- #
    def _set_view(self, mode, silent=False):
        """切换封面流 / 平铺预览。"""
        if mode == "tiles":
            self.view_stack.setCurrentIndex(1)
            self.btn_view_tile.setEnabled(False)
            self.btn_view_flow.setEnabled(True)
        else:
            self.view_stack.setCurrentIndex(0)
            self.btn_view_flow.setEnabled(False)
            self.btn_view_tile.setEnabled(True)
        if not silent:
            self._build_tiles()

    def _build_tiles(self, focus_index=None):
        """用可见项目列表重建平铺网格（封面缩略 + 名称 + 目标 + 帧数）。

        v3.0.52：重建后**恢复选中行**（缺省取当前选中索引）。旧版 clear() 之后
        不恢复，返回详情页 / 删除项目后平铺视图的焦点一律掉回第一个。
        """
        if focus_index is None:
            focus_index = self.flow.current_index()
        _was_sync = getattr(self, "_tiles_syncing", False)
        self.tiles.clear()
        items = self._visible_projects()
        # v3.1.65：平铺视图改成**只用缓存 + 后台补**。原来每格都调 cover_pixmap()，
        # 那是同步读盘 + 解码，几十个项目一起切到平铺会把界面冻住；现在改成
        # 缓存命中就用、没命中先画占位并请后台线程去生成，生成好再逐个补图标。
        self._tiles_wait = []
        # v3.1.164：近焦点的先入队。_cover_pick() 算得出距离时会自己重排；
        # 算不出时退化成先到先得，这句就决定了「先补眼前这批」。
        cover_prefetch(items, focus_index, wrap=False)
        for idx, p in enumerate(items):
            # 与封面流用同一份固定比例（COVER_W×COVER_H = 3:4）源图，
            # 平铺仅按同比例缩放显示，保证两面封面比例/清晰度一致
            pix = cover_pixmap_cached(p, COVER_SRC_W, COVER_SRC_H)
            if pix is not None and not pix.isNull():
                pix = pix.scaled(COVER_W, COVER_H, Qt.IgnoreAspectRatio,
                                 Qt.SmoothTransformation)
            else:
                cover_request(p)                     # 只是入队，立即返回
                self._tiles_wait.append((idx, p))
                pix = cover_placeholder(COVER_W, COVER_H)
            tg = p.get("target", {}) or {}
            name = p.get("name") or t("未命名")
            sub = tg.get("name") or ""
            # v3.0.80：与封面流同一出口（`_cover_note`）——堆栈过的项目多一项
            # 「堆栈 x.xh」；平铺格子窄，不带滤镜
            meta = _cover_note(
                p, getattr(self, "_stack_hours", {}).get(p.get("id") or ""), False)
            it = QListWidgetItem(QIcon(pix), "%s\n%s\n%s" % (name, sub, meta))
            it.setData(Qt.UserRole, idx)
            self.tiles.addItem(it)
        if self._tiles_wait:
            self._tiles_poll_start()
        # v3.0.52：clear() 会把选中清空，这里按 focus_index 补回去
        if self.tiles.count():
            self._tiles_syncing = True
            try:
                self.tiles.setCurrentRow(min(max(0, focus_index), self.tiles.count() - 1))
            finally:
                self._tiles_syncing = _was_sync

    def _on_cover_built(self, key, pix):
        """后台封面生成完 → 直接换掉对应平铺格子的 icon（v3.1.231）。

        Args:
            key: 封面缓存键（`cover._cover_cache_key()` 的返回值）。
            pix: 生成好的 QPixmap；生成为空（读不了）时是 None，直接忽略。

        ⚠️ 为什么不能只 `update()`：平铺的封面是 `QListWidgetItem` 的 icon，
        delegate 只负责把它画出来。`update()` 让 delegate 重绘，但它读的仍是旧
        占位 icon —— 必须换 icon 才会变。旧实现只靠 `_tiles_poll` 每 280ms 补，
        轮询一旦中断/抛错就永久灰块（用户 2026-12-12 截图）。
        """
        if pix is None or pix.isNull() or self.tiles.count() == 0:
            return
        try:
            items = self._visible_projects()
            n = min(self.tiles.count(), len(items))
            _icon = None
            for i in range(n):
                if _cover_cache_key(items[i], COVER_SRC_W, COVER_SRC_H) != key:
                    continue
                it = self.tiles.item(i)
                if it is None:
                    return
                if _icon is None:
                    _icon = QIcon(pix.scaled(COVER_W, COVER_H,
                                             Qt.IgnoreAspectRatio,
                                             Qt.SmoothTransformation))
                it.setIcon(_icon)
                self._tiles_wait = [(ix, pp) for (ix, pp) in
                                    (getattr(self, "_tiles_wait", None) or [])
                                    if ix != i]
                return
        except Exception:
            traceback.print_exc()

    def _tiles_poll_start(self):
        """起一个定时器，等后台把封面生成完再逐个补图标（v3.1.65）。

        不直接用 `_on_cover_ready` 的回调，是因为那个出口是**共用**的（封面流也
        在听），在这里塞回调会牵连另一个视图；轮询几十毫秒一次、只看缓存，代价
        比同步读盘小两个数量级。
        """
        t = getattr(self, "_tiles_timer", None)
        if t is None:
            t = QTimer(self)
            t.setInterval(280)
            t.timeout.connect(self._tiles_poll)
            self._tiles_timer = t
        t.start()

    def _tiles_poll(self):
        """把已经生成好的封面补到平铺格子上；全部补齐后自动停。"""
        wait = list(getattr(self, "_tiles_wait", None) or [])
        if not wait:
            t = getattr(self, "_tiles_timer", None)
            if t is not None:
                t.stop()
            return
        left = []
        for idx, p in wait:
            pix = cover_pixmap_cached(p, COVER_SRC_W, COVER_SRC_H)
            if pix is None or pix.isNull():
                # v3.1.163：项目数超过 _COVER_CACHE_MAX 时，先生成的封面会被
                # 逐条挤出去。补一次请求——被淘汰的 key 已从 _COVER_QUEUED 摘掉，
                # 能重新排队；还在队列里的不会重复入队。少了这句，这几格会
                # 永远停在占位块，_tiles_wait 不空、280ms 定时器也不停。
                cover_request(p)
                left.append((idx, p))
                continue
            # 平铺格的 item 顺序 = 加入顺序，`idx` 就是当时的下标
            it = self.tiles.item(idx)
            if it is None:
                continue
            it.setIcon(QIcon(pix.scaled(COVER_W, COVER_H, Qt.IgnoreAspectRatio,
                                        Qt.SmoothTransformation)))
        self._tiles_wait = left
        if not left:
            t = getattr(self, "_tiles_timer", None)
            if t is not None:
                t.stop()

    def _on_tile_current_changed(self, cur, _prev):
        """平铺选中变化 → 同步给封面流（v3.0.52）。

        同步后两个视图共享同一个「当前项目」，`_selected_project()` 在任意视图
        下都返回用户点中的那个；封面流当前项变化又会带动信息条刷新。
        """
        if getattr(self, "_tiles_syncing", False) or cur is None:
            return
        idx = cur.data(Qt.UserRole)
        if not isinstance(idx, int):
            return
        self._tiles_syncing = True
        try:
            self.flow.set_current_index(idx, animate=False)
        finally:
            self._tiles_syncing = False

    def _on_tile_activated(self, item):
        idx = item.data(Qt.UserRole)
        if isinstance(idx, int) and 0 <= idx < len(self.flow.projects()):
            self.open_detail(idx)

    # ---------------- 系统 GPU 检测（v3.0.15） ---------------- #
    def _detect_gpu(self, silent=False):
        """探测本机 GPU 加速能力（CUDA / OpenCL），并说明 CUDA 支持的现状。

        v3.1.20 起文案如实写明：**CUDA 加速待开发** —— 两个引擎当前都只用 CPU
        （堆栈引擎里的 GPU 旁路只探测、不计算，见 CHANGELOG v3.1.20）。所以
        「CUDA 设备 0 个」不再被写成"回退 CPU"，免得让人以为换张卡就能用。
        """
        try:
            import astro_stack as astack
            info = astack.probe_gpu()
            cuda_n = info.get("cuda_devices", 0)
            cuda_name = info.get("cuda_name") or ""
            ocl = t("支持") if info.get("opencl") else t("不支持")
            if cuda_n > 0:
                msg = t("CUDA 设备 %d 个（%s）；OpenCL %s。") % (cuda_n, cuda_name, ocl)
            else:
                msg = (t("CUDA 设备 0 个（pip 的 opencv-python 为 CPU 版，与显卡型号无关）；"
                       "OpenCL %s。") % ocl)
            self.gpu_lb.setText(t("系统 GPU 状态：%s") % msg)
        except Exception as exc:
            if not silent:
                try:
                    InfoBar.warning(t("检测失败"), t("GPU 探测异常：%s") % exc, duration=2400,
                                    position=InfoBarPosition.TOP, parent=self)
                except Exception:
                    pass
            self.gpu_lb.setText(t("系统 GPU 状态：探测失败（%s）") % type(exc).__name__)

    # ---------------- 动作 ---------------- #
    def _on_search(self, _t=None):
        self._filter_text = self.search_edit.text()
        self.refresh(keep_index=False)

    def _on_sort(self, i):
        self._sort_key = ["modified", "created", "name", "integration"][max(0, min(3, i))]
        self.refresh(keep_index=False)

    def _on_current_changed(self, _i):
        self._update_info()

    def _find_index(self, proj):
        for i, p in enumerate(self.projects):
            if p is proj or p.get("id") == proj.get("id"):
                return i
        return -1

    def new_project(self):
        """新建项目（v3.0.30）：先弹悬浮卡片问三件核心信息，再入库并进详情页。

        旧版直接造一个「新建项目 N」的空项目就跳进详情页，用户还得自己找地方
        改名、填素材目录；现在名称 / 拍摄设备名称 / 素材存放位置在卡片里一次问清，
        创建后进详情页并**自动扫描一次**素材目录（不必再点「扫描」）。
        """
        dlg = NewProjectDialog(self.window())
        if dlg.exec() != QDialog.Accepted or not dlg.data:
            return
        d = dlg.data
        # 有搜索过滤时新项目可能不在可见列表里，先清掉过滤再定位（否则会打开错的项目）
        try:
            if self.search_edit.text():
                self.search_edit.blockSignals(True)
                self.search_edit.setText("")
                self.search_edit.blockSignals(False)
                self._filter_text = ""
        except Exception:
            pass
        p = pm.default_project(d["name"])
        p["gear"]["telescope"] = d["telescope"]    # 拍摄设备名称（本页只读显示）
        p["raw_dir"] = d["raw_dir"]                # 素材存放位置 → 帧组卡自动扫描
        # v3.0.47：输出目录默认取**原始素材目录**——用户要的是“成品就放在素材
        # 目录里”，不是留空让引擎按帧组首个亮帧目录兜底。只在新建时写一次；
        # 之后界面上改了或清空了都以界面为准，不再自动回填。
        # v3.0.81：过程目录改为**素材目录下的 process_files 子目录**（不是素材
        # 目录本身）——引擎的规矩是「填了就直接用该目录、不再套子目录」，填素材
        # 目录会让星点缓存 / 对齐数据 / 运行日志 / 台账全散在素材目录根。
        _raw = (d.get("raw_dir") or "").strip()
        if _raw:
            o = p.setdefault("output", {})
            o["dir"] = _raw
            o["process_dir"] = os.path.join(_raw, pm.PROCESS_SUBDIR)
        self.projects.append(p)
        self._save()
        self.refresh(keep_index=False)
        # v3.0.49：封面缩略图后台生成——新建完立刻进详情页，不等封面
        cover_file_request(p)
        # v3.0.31：按 id 在「排序 + 过滤后」的可见列表里定位刚建的项目。
        # 旧版取列表末位（len-1），而默认按修改时间**降序**排列 → 末位恰恰是
        # 最旧的项目，于是点「创建」后打开的是别人的项目，三要素自然「看不见」。
        k, new_id = 0, p.get("id")
        for i, q in enumerate(self.flow.projects()):
            if q.get("id") == new_id:
                k = i
                break
        self.flow.set_current_index(k, animate=False)
        self.open_detail(k, auto_scan=True)

    # ---------------- 右键菜单与重命名（v3.1.10） ---------------- #
    def _tiles_menu(self, pos):
        """平铺视图右键 → 项目菜单（先定位到被右击的那一格）。"""
        it = self.tiles.itemAt(pos)
        if it is None:
            return
        idx = it.data(Qt.UserRole)
        if isinstance(idx, int):
            self.tiles.setCurrentRow(idx)   # 让 _selected_project() 指向它
            self._project_menu(self.tiles.viewport().mapToGlobal(pos))

    def _flow_menu(self, index):
        """封面流右键 → 项目菜单（控件已把该卡切到中间并选中）。"""
        if index >= 0:
            self._project_menu(QCursor.pos())

    def _project_menu(self, gpos):
        """项目操作菜单（v3.1.10）。

        菜单项操作的都是「当前选中的项目」（`_selected_project()`），两个视图
        的选中由 `_on_tile_current_changed` / coverflow 信号保持同步，所以从
        哪个视图右键都作用在同一张卡上。
        """
        p = self._selected_project()
        if p is None:
            return
        menu = RoundMenu(parent=self)
        menu.addAction(Action(t("重命名"), triggered=self.rename_project))
        menu.addAction(Action(t("复制项目"), triggered=self.duplicate_project))
        menu.addAction(Action(t("删除项目"), triggered=self.delete_project))
        try:
            menu.exec(gpos)
        except Exception:
            traceback.print_exc()

    def rename_project(self):
        """重命名当前选中的项目（v3.1.10）。

        用户诉求（2026-10-11）：「新建项目之后，项目名称好像没有入口修改」——
        v3.0.30 改版把项目名输入框撤了，此后全程序没有改名入口。本方法是
        项目库侧的入口（详情页页头另有一个铅笔按钮，两处弹同一个框）。

        **只改库内记录，不动磁盘上的任何文件夹**；名字会用于封面缩略图文件名、
        一键执行的日志与报告抬头等，故改完立刻落库并刷新（与复制 / 删除同一风格）。
        """
        p = self._selected_project()
        if p is None:
            return
        cur = (p.get("name") or "").strip()
        new = ask_name(self, cur, title=t("修改项目名称"))
        if not new or new == cur:
            return
        p["name"] = new
        p["modified"] = time.strftime("%Y-%m-%d %H:%M")
        self._save()
        # 按 id 定位焦点：默认按 modified 降序，改完名字的项目会排到最前
        self.refresh(keep_index=True, focus_pid=p.get("id"))

    def duplicate_project(self):
        src = self._selected_project()
        if src is None:
            return
        import copy
        dst = copy.deepcopy(src)
        dst["id"] = pm.new_id()
        dst["name"] = (src.get("name") or t("项目")) + t(" 副本")
        dst["created"] = dst["modified"] = time.strftime("%Y-%m-%d %H:%M")
        for s in dst.get("sessions", []):
            s["id"] = "s" + pm.new_id()[1:]
        self.projects.append(dst)
        self._save()
        self.refresh(keep_index=False)

    def delete_project(self):
        # v3.0.52：改取「当前视图里选中的项目」。旧版读 flow.current_project()，
        # 平铺模式下点选项目不会同步给封面流，删掉的永远是封面流当前项。
        p = self._selected_project()
        if p is None:
            return
        box = self._msgbox(t("删除项目"), t("确定删除「%s」？\n（只删除库内记录，磁盘上的照片不受影响）")
                          % (p.get("name") or t("未命名")),
                          yes=t("删除"), cancel=t("取消"))
        if not box.exec():
            return
        i = self._find_index(p)
        if i >= 0:
            self.projects.pop(i)
            self._save()
            # v3.0.31：keep_index=True → 光标停在被删位置原来的序号上（即后一个
            # 项目）；旧版 False 会把选中重置到 0，删完直接跳回第一个项目。
            self.refresh(keep_index=True)

    def open_detail(self, index, auto_scan=False):
        """打开项目详情。

        Args:
            auto_scan: True 时详情页载入后自动扫一次帧组（新建项目首次进页用）。
        """
        items = self.flow.projects()
        if not (0 <= index < len(items)):
            return
        proj = items[index]
        # v3.0.81：旧项目的过程目录修正 —— v3.0.47 曾把 output.process_dir 写成
        # 素材目录本身（过程文件因此散在素材目录根）。只改能确定是旧自动值的，
        # 用户手填的其它目录不碰；改了才落库（幂等，第二次进来就不会再改）。
        try:
            if pm.migrate_process_dir(proj)[0]:
                self._save()
        except Exception:
            traceback.print_exc()
        self._detail_index = self._find_index(proj)
        # v3.0.52：记住进的是哪个项目（按 id），返回时用它把焦点定位回去
        self._detail_pid = proj.get("id") or ""
        self.detail.load_project(proj, auto_scan=auto_scan)
        # v3.0.49：旧项目（还没有或丢了封面文件）进详情页时后台补一张
        if not pm.cover_file_valid(proj):
            cover_file_request(proj)
        self._enter_detail()

    # ---------------- 详情 / 浏览 切换（v3.0.26） ---------------- #
    def _enter_detail(self):
        """进详情页：切栈 + 隐藏库页工具条（搜索/排序/视图切换/增删那一行）。"""
        self.stack.setCurrentIndex(1)
        try:
            self.bar.hide()
        except Exception:
            pass

    def _leave_detail(self):
        """回浏览页：恢复工具条并刷新列表。

        v3.0.52：把焦点恢复到**进详情页时那个项目**（按 id 定位）。旧版按索引
        恢复，而默认排序是 modified 降序——详情页里只要保存过，项目就排到列表
        最前，索引指向的已经不是刚进去的那个项目了。
        """
        self.stack.setCurrentIndex(0)
        try:
            self.bar.show()
        except Exception:
            pass
        try:
            self.refresh(focus_pid=getattr(self, "_detail_pid", "") or None)
        except Exception:
            pass

    def in_detail(self):
        """当前是否停在项目详情页。"""
        try:
            return self.stack.currentIndex() == 1
        except Exception:
            return False

    def request_leave_detail(self, keep=False):
        """离开详情页前的统一出口（返回按钮 / 切页 / 关窗都走这里）。

        Args:
            keep: True 表示「只是把页面切走，别把详情页卸下来」。用于从详情页跳到
                ② 筛选识别页做手动筛选 —— 那边跑完点「项目库」要直接落回这个项目的
                详情页，详情页一旦被 `_leave_detail()` 退回清单就再也接不回去了
                （v3.1.149 修）。仍会照常询问「是否保存」，只是不收页面。

        Returns:
            bool: True 表示可以离开（无改动、已保存或用户选择不保存）；
                  False 表示用户取消，调用方应中止切换。
        """
        if not self.in_detail():
            return True
        try:
            if not self.detail.confirm_leave():
                return False
        except Exception:
            traceback.print_exc()
            return True
        if keep:
            return True
        self._leave_detail()
        return True

    def _on_detail_back(self):
        """详情页返回信号（含未保存询问）。

        v3.0.31：request_leave_detail() 内部已经调用 _leave_detail()，这里再调一次
        会让 refresh() 连跑两遍——这是「返回项目库会卡」的直接原因，故去掉重复调用。
        """
        self.request_leave_detail()

    def _on_detail_saved(self, _proj=None):
        self._maybe_rebuild_cover(_proj)
        for p in self.projects:
            pm.project_stats(p)
        self._save()
        # v3.0.31：保存发生在详情页内，此刻库页被详情页盖住、不可见，刷新延后到
        # _leave_detail() 统一做一次，避免「保存刷一遍 + 返回又刷一遍」。
        # 异常分支：若保存不在详情页内发生（理论上不会），则立即刷新。
        if not self.in_detail():
            self.refresh()
        try:
            InfoBar.success(t("已保存"), t("项目配置已写入项目库"), duration=1800,
                            position=InfoBarPosition.TOP, parent=self)
        except Exception:
            pass

    # ---------------- v3.0.79：自动封面更新（一键执行 / 手动堆栈成功后） ---------------- #
    def refresh_auto_cover(self, proj, src=""):
        """按 `pm.auto_cover_plan` 决定是否把封面换成最新堆栈预览图（v3.0.79）。

        判定全在数据层，这里只负责「照做」——重建封面缩略图走既有的后台队列
        （`cover_file_forget` → `cover_file_request`），生成完由
        `_on_cover_file_ready` 回写项目记录并让界面重画。

        Args:
            proj: 项目 dict —— 必须是 self.projects 里的**真对象**，回写才生效。
            src: 触发来源，仅用于排查（"一键执行" / "手动堆栈"）。

        Returns:
            (done, reason)：done=True 表示已排队重建封面。
        """
        if not isinstance(proj, dict):
            return False, t("项目对象无效")
        try:
            action, _path, reason = pm.auto_cover_plan(proj)
        except Exception:
            traceback.print_exc()
            return False, t("封面判定异常")
        if action != pm.COVER_ACTION_UPDATE:
            return False, reason
        try:
            cover_file_forget(proj)      # 允许再排队一次（否则同一项目只会生成一次）
            cover_file_request(proj)
        except Exception:
            traceback.print_exc()
            return False, t("封面重建排队失败")
        return True, reason

    def _find_project(self, pid=None, out_dir=""):
        """按项目 id 或输出目录找项目真对象（v3.0.79，两个入口的公共查找口）。"""
        if pid:
            for p in self.projects:
                if (p.get("id") or "") == pid:
                    return p
            return None
        if out_dir:
            try:
                tgt = os.path.normcase(os.path.abspath(out_dir))
            except Exception:
                return None
            for p in self.projects:
                d = ((p.get("output") or {}).get("dir") or "").strip()
                if not d:
                    continue
                try:
                    if os.path.normcase(os.path.abspath(d)) == tgt:
                        return p
                except Exception:
                    continue
        return None

    def refresh_auto_cover_for_project(self, pid):
        """一键执行成功后调用：按项目 id 更新封面（v3.0.79）。"""
        return self.refresh_auto_cover(self._find_project(pid=pid), t("一键执行"))

    def refresh_auto_cover_for_out_dir(self, out_dir, src=t("手动堆栈")):
        """手动堆栈成功后调用：栈页不认识项目，按**输出目录**反查（v3.0.79）。"""
        return self.refresh_auto_cover(self._find_project(out_dir=out_dir), src)

    def _maybe_rebuild_cover(self, proj):
        """详情页保存后按需重建封面（v3.0.49）。

        两条：① 有自定义封面 → **每次都重新生成**（用户明确要求）；
        ② 没有 cover_file 或文件已不在 → 补一张。都走后台，保存动作不等它。
        """
        if not isinstance(proj, dict):
            return
        if not ((proj.get("cover") or "").strip() or not pm.cover_file_valid(proj)):
            return
        try:
            cover_file_forget(proj)        # 换了图 / 重新补，允许再排队一次
            cover_file_request(proj)
        except Exception:
            traceback.print_exc()

    def _on_cover_file_ready(self, pid, path, origin, err):
        """封面文件生成完（后台线程）：写回项目记录 → 落盘 → 让封面流重画。"""
        hit = None
        for p in self.projects:
            if (p.get("id") or "") == pid:
                hit = p
                break
        if hit is None:
            return
        # v3.0.49：先记下详情页此刻**本来**是不是脏的。后台补封面写回的三个字段
        # 不是用户改的——不记住就会把「刚打开、什么都没动」的详情页判成有未保存
        # 修改，用户一按返回就被白问一句「是否保存」（自检 _selftest_3026 里更是
        # 直接卡在模态框上）。
        try:
            _d = self.detail
            _dp = (_d.proj or {}) if _d is not None else {}
            _same = bool(self.in_detail()) and _d is not None \
                and (_dp.get("id") or "") == pid
            _was_dirty = bool(_same and _d.is_dirty())
        except Exception:
            _same, _was_dirty = False, False
        hit["cover_file"] = path or ""
        hit["cover_origin"] = origin or ""
        hit["cover_error"] = err or ""
        try:
            self._save()
        except Exception:
            traceback.print_exc()
        # 缓存键含 cover_file，键变了旧缓存自然不命中；这里主动清掉同项目的
        # 旧键，让界面立刻换成新缩略图（不清也不会错，只是多占一点缓存）
        for _k in [k for k in _COVER_CACHE if k and k[0] == pid]:
            _COVER_CACHE.pop(_k, None)
        for v in list(_COVER_VIEWS):
            try:
                v.update()
            except Exception:
                pass
        try:
            self.flow.update()
        except Exception:
            pass
        try:
            if self.in_detail() and self.detail is not None:
                dp = self.detail.proj or {}
                if (dp.get("id") or "") == pid:
                    self.detail._refresh_cover_hint()
        except Exception:
            pass
        # v3.0.80：顺手刷新该项目的「堆栈累计时间」——一键执行刚写完
        # stack_result.json，停在库页也能立刻看到摘要多出「堆栈 x.xh」一项。
        try:
            hours = dict(getattr(self, "_stack_hours", {}) or {})
            hours[pid] = self._stack_hours_of(hit)
            self._stack_hours = hours
            self.flow.set_stack_hours(hours)
        except Exception:
            traceback.print_exc()
        if self.view_stack.currentIndex() == 1:
            try:
                self._build_tiles()
            except Exception:
                traceback.print_exc()
        if _same and not _was_dirty:
            # 本来干净 → 把「补了封面」这件事排除在未保存修改之外
            try:
                _d._baseline = _d._snapshot()
            except Exception:
                pass

    # ---------------- 与其它页联动 ---------------- #
    def _light_dir(self, proj):
        """亮帧目录：优先处理页 src_dir，其次第一个亮帧组的目录。"""
        d = (proj.get("process", {}) or {}).get("src_dir") or ""
        if d.strip():
            return d.strip()
        for s in proj.get("sessions", []):
            if s.get("kind") == "light" and (s.get("dir") or "").strip():
                return s["dir"].strip()
        return ""

    def open_in_filter_page(self):
        proj = self._selected_project()
        app = self.app
        if proj is None or app is None:
            return
        d = self._light_dir(proj)
        try:
            page = getattr(app, "filter_page", None)
            if page is not None:
                if d:
                    page.input_edit.setText(d)
                app._switch_page("filter")
        except Exception:
            traceback.print_exc()

    def open_in_stack_page(self):
        proj = self._selected_project()
        app = self.app
        if proj is None or app is None:
            return
        cfg = dict(proj.get("process") or {})
        d = self._light_dir(proj)
        if d:
            cfg["src_mode"] = t("指定目录")
            cfg["src_dir"] = d
        out = (proj.get("output", {}) or {}).get("dir") or ""
        if out:
            cfg["out_custom"] = True
            cfg["out_dir"] = out
        # v3.0.81：过程文件目录也一并带过去 —— 与一键执行**同一口径**（唯一出口
        # `pm.process_dir_of`）。不带的话栈页会按「源帧文件夹\process_files」另算
        # 一个，同一个项目在两处跑出两个过程目录。
        _proc = pm.process_dir_of(proj)
        if _proc:
            cfg["process_dir"] = _proc
        try:
            page = getattr(app, "stack_page", None)
            if page is not None:
                fn = getattr(page, "apply_config", None)
                if callable(fn):
                    fn(cfg)
                else:
                    page.src_dir_edit.setText(d)
                app._switch_page("stack")
        except Exception:
            traceback.print_exc()

    # ------------------------------------------------- 在星图里看（v3.1.195）
    def _open_sky_index(self, idx):
        """封面右下角圆钮 / 封面流圆钮 → 索引。两种视图共用这一条路。

        索引与 `set_projects` 下的顺序一致（平铺存在 UserRole、封面流是列表下标）。
        """
        items = self.flow.projects() or []
        if not (0 <= idx < len(items)):
            return
        self.open_in_skymap(items[idx])

    def open_in_skymap(self, proj=None):
        """切到 ④ 星图，并把视野收到这个项目的贴图上。

        没有位置的就不去 —— 星图那边不会猜位置，跳过去只会是一片空白，
        反而不如留在原地（圆钮本身也只在有位置时才有意义，见 _sky_ready）。
        """
        proj = proj if isinstance(proj, dict) else self._selected_project()
        app = self.app
        if proj is None or app is None:
            return
        page = getattr(app, "skymap_page", None)
        if page is None:
            return
        try:
            app._switch_page("skymap")
            fn = getattr(page, "focus_project", None)
            if callable(fn):
                fn(proj)
        except Exception:
            traceback.print_exc()

    def refresh_theme_colors(self):
        """供主窗口主题刷新回调（本项目只保留深色，保留接口以兼容调用）。"""
        try:
            self.flow.update()
            self._apply_tiles_theme()  # v3.0.15：主题切换时同步平铺底色
            self._apply_tree_theme()   # v3.0.15：主题切换时同步帧组列表配色
        except Exception:
            pass

    def _apply_tiles_theme(self):
        """平铺网格底色 / 文字强制深色（v3.0.21）。

        原生 QListWidget 在 IconMode 下默认白底黑字，与 Fluent 深色主题冲突；
        用 #tileList id 选择器（优先级高于 qfluentwidgets 类型选择器）明确底色与
        文字色，hover / 选中用半透明高亮，不破坏 Fluent 的渲染。应用只保留深色，
        故写死深色调（不再依赖 isDarkTheme 的构造时序分支）。
        """
        bg = "#2b2b2b"
        hover = "rgba(255,255,255,0.07)"
        # v3.0.90：卡片底（常态那一块）与选中提亮都由 `TileItemDelegate` 自绘 ——
        # 它们画在原生内容**之下**，所以这里必须把格子底色放空，否则样式表底色会
        # 盖掉那两块底。
        # ⚠️ **刻意不写 color**：文字色由自绘器的调色板给（常态 TILE_TEXT，选中不变）。
        # ⚠️ 悬停那条一字未动（用户 v3.0.85 口径）。悬停 + 选中并存时 = 7% 白叠在
        # 10% 白的底板上，仍读得清「这格被选中、鼠标正停在上面」。
        # v3.0.88：圆角统一成一个值（`M.TILE_CARD_RADIUS`）—— 悬停底色与
        # `TileItemDelegate` 自绘的选中底板必须同半径，否则又回到「圆角混用」。
        # ⚠️ 撤掉 `padding`：内边距现在由委托的 `sizeHint` 自己算（`M.TILE_PAD`），
        #    样式表再留一份会与自绘位置打架。
        self.tiles.setStyleSheet(
            "#tileList{background-color:%s;border:none;border-radius:%dpx;}"
            "#tileList::item{background-color:transparent;border-radius:%dpx;}"
            "#tileList::item:hover{background-color:%s;}"
            "#tileList::item:selected{background-color:transparent;}"
            % (bg, M.TILE_CARD_RADIUS, M.TILE_CARD_RADIUS, hover))
