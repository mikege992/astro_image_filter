# -*- coding: utf-8 -*-
"""astro_gui.filterpage.build —— `_BuildMixin`：筛选识别页的界面搭建。

负责 `_build()` 主布局（左栏参数区+运行区 / 中部结果表 / 右栏预览），以及
任务设置卡、识别参数卡、图例卡三张卡片的控件构建，和判据开关的折叠
（`_apply_fold`）。

（自 `astro_gui/filterpage.py` 拆分而来；对外接口由包 `__init__` 统一再导出。）
"""
import astro_image_filter as af
from PySide6.QtCore import QTimer, Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (QAbstractItemView, QHBoxLayout, QHeaderView,
                               QMenu, QSplitter, QVBoxLayout, QWidget)
from qfluentwidgets import (BodyLabel, CaptionLabel, CardWidget, ComboBox,
                            FluentIcon, ProgressBar, StrongBodyLabel,
                            SwitchButton, TableWidget)
from qt_ui_kit import (Edit, Lbl, PBtn, accent_text_color, apply_splitter_style,
                       install_wheel_relay, make_scroll_area,
                       make_scroll_theme_aware)

import ui_metrics as M

from .._optional import pm
from ..preview import PvView
from ..styles import (HEADERS, TABLE_COLS, VerdictDelegate, WORKER_VALUES,
                      _preset_key_of, col_widths)
from ..trash import TRASH_NAME


class _BuildMixin:
    """界面搭建：主布局 + 任务设置卡 / 识别参数卡 / 图例卡 + 判据折叠。"""

    # ------------------------------------------------------------------ #
    # 布局
    # ------------------------------------------------------------------ #
    def _build(self):
        root = QVBoxLayout(self)
        # v3.0.29 8pt 栅格：PAD_PAGE(16,8,16,8) + FRAME_GAP(8)
        root.setContentsMargins(*M.PAD_PAGE)
        root.setSpacing(M.FRAME_GAP)

        split = QSplitter(Qt.Horizontal)
        root.addWidget(split, 1)

        # ================= 左栏：参数区（滚动）+ 运行区（钉底） ================= #
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        lv.setSpacing(M.SECTION_GAP)

        self.scroll = make_scroll_area()          # v3.0.67：统一滚动框入口
        self.scroll.setWidgetResizable(True)
        holder = QWidget()
        hv = QVBoxLayout(holder)
        # 右留 16：给 Fluent 滚动条留位（原 8 会把卡片压到条底下）
        hv.setContentsMargins(M.GAP_XS, M.GAP_XS, M.GAP_LG, M.GAP_XS)
        hv.setSpacing(M.CARD_GAP)   # 16：参数卡之间 = 卡片间距，同级
        self.scroll.setWidget(holder)
        make_scroll_theme_aware(self.scroll)   # v3.0.1：参数区底色随主题
        lv.addWidget(self.scroll, 1)

        self._build_task_card(hv)
        self._build_params_card(hv)
        self._build_legend_card(hv)
        hv.addStretch(1)

        runbar = CardWidget()
        rv = QVBoxLayout(runbar)
        rv.setContentsMargins(*M.PAD_CARD)
        rv.setSpacing(M.GAP_SM)   # 8：三个按钮 + 进度条 + 状态行，平级并列
        self.btn_run = PBtn("开始识别", FluentIcon.PLAY, primary=True)
        self.btn_run.clicked.connect(self.start_batch)
        self.btn_pause = PBtn("暂停识别", FluentIcon.PAUSE)
        self.btn_pause.clicked.connect(self.toggle_pause)
        self.btn_pause.setEnabled(False)
        self.btn_stop = PBtn("停止识别", FluentIcon.CANCEL)
        self.btn_stop.clicked.connect(self.request_stop)
        self.btn_stop.setEnabled(False)
        rv.addWidget(self.btn_run)
        rv.addWidget(self.btn_pause)
        rv.addWidget(self.btn_stop)
        # ★ v3.1.125：从「项目 → 帧组 → 手动筛选」跳过来的才有这一颗 —— 筛完直接
        #   回那个项目的详情页（不必再去点顶部导航猜）。由 `set_file_list()` 控制显隐。
        self.btn_back_proj = PBtn("返回项目详情", FluentIcon.RETURN)
        self.btn_back_proj.setVisible(False)
        self.btn_back_proj.setToolTip("回到这个项目详情页（结论已经写回项目）")
        self.btn_back_proj.clicked.connect(self._back_to_project)
        rv.addWidget(self.btn_back_proj)
        self.progress = ProgressBar()
        self.progress.setRange(0, 1)
        self.progress.setValue(0)
        rv.addWidget(self.progress)
        self.status_lb = Lbl(CaptionLabel, "就绪")
        self.status_lb.setWordWrap(True)
        rv.addWidget(self.status_lb)
        lv.addWidget(runbar, 0)

        split.addWidget(left)

        # ================= 中部：结果表格 ================= #
        table_card = CardWidget()
        tv = QVBoxLayout(table_card)
        tv.setContentsMargins(*M.PAD_CARD)
        tv.setSpacing(M.GAP_SM)
        thead = QHBoxLayout()
        # v3.1.25：标题缩短为「识别结果」。原来那串「（单击行预览 / 双击改判定）」把
        # 中栏的最小宽度撑到 546px，三栏最小宽度之和（1301）于是超过小窗口宽度
        # （1254），三栏被迫一起压到最小、表格只剩 522px。提示改挂悬停，信息不丢。
        _res_title = Lbl(StrongBodyLabel, "识别结果")
        _res_title.setToolTip("单击行预览该帧 / 双击行切换 OK↔BAD")
        thead.addWidget(_res_title)
        thead.addStretch(1)
        self.btn_export = PBtn("导出 CSV", FluentIcon.SAVE)
        self.btn_export.clicked.connect(self.export_csv)
        self.btn_export.setEnabled(False)
        thead.addWidget(self.btn_export, 0)
        self.btn_delete = PBtn("删除选中", FluentIcon.DELETE)
        self.btn_delete.clicked.connect(self.delete_selected_images)
        thead.addWidget(self.btn_delete, 0)
        tv.addLayout(thead)

        self.stat_lb = Lbl(CaptionLabel, "进度 0/0 ｜ 已用 0.0s ｜ 单帧均 - ｜ 预计剩余 -")
        tv.addWidget(self.stat_lb)

        self.table = TableWidget()
        self.table.setColumnCount(len(TABLE_COLS))
        self.table.setHorizontalHeaderLabels([HEADERS[c] for c in TABLE_COLS])
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.setWordWrap(False)
        # v3.0.9：判定列改用徽章绘制（BAD 实心红块，OK / ERROR 描边）
        # v3.1.25：列号按列名取 —— 中间插列也不会指错列
        self.table.setItemDelegateForColumn(TABLE_COLS.index("verdict"),
                                            VerdictDelegate(self.table))
        hh = self.table.horizontalHeader()
        wds = col_widths()
        for i, c in enumerate(TABLE_COLS):
            if c == "issues":
                hh.setSectionResizeMode(i, QHeaderView.Stretch)
            else:
                hh.setSectionResizeMode(i, QHeaderView.Interactive)
                self.table.setColumnWidth(i, wds[c])
            self.table.horizontalHeaderItem(i).setText(HEADERS[c])
        hh.sectionClicked.connect(self._on_header_clicked)
        self.table.itemSelectionChanged.connect(self.on_select)
        self.table.cellDoubleClicked.connect(lambda _r, _c: self.on_double_click())
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._show_table_menu)
        self._menu = QMenu(self)
        act_del = self._menu.addAction("删除选中的图片（移入%s）" % TRASH_NAME)
        act_del.triggered.connect(self.delete_selected_images)
        # v3.1.65：图例里一直写着「右键 / Delete 删除选中图片」，但键盘那条从来没
        # 接上（全仓没有 Key_Delete 处理）。这里补上：只在**表格有焦点**时生效
        # （WidgetWithChildrenShortcut），不会把参数输入框里的回删抢走。
        for _ks in (QKeySequence(Qt.Key_Delete), QKeySequence(Qt.Key_Backspace)):
            _sc = QShortcut(_ks, self.table)
            _sc.setContext(Qt.WidgetWithChildrenShortcut)
            _sc.activated.connect(self.delete_selected_images)
        tv.addWidget(self.table, 1)
        split.addWidget(table_card)

        # ================= 右栏：单帧预览 ================= #
        pv_card = CardWidget()
        pvv = QVBoxLayout(pv_card)
        pvv.setContentsMargins(*M.PAD_CARD)
        pvv.setSpacing(M.GAP_SM)
        # v3.1.25：预览操作区由「一行六控件」拆成三行。原来全挤一行，把右栏最小宽度
        # 撑到 620px（三栏里最大的一块），小窗口下三栏一起被压扁、表格看不到右边几列。
        # 拆行后右栏最小宽度降到约 380px，功能一个不少。
        ph = QHBoxLayout()
        ph.addWidget(Lbl(StrongBodyLabel, "单帧预览"))
        ph.addStretch(1)
        self.zoom_lb = Lbl(CaptionLabel, "100%")
        self.zoom_lb.setMinimumWidth(48)
        self.zoom_lb.setAlignment(Qt.AlignCenter)
        ph.addWidget(self.zoom_lb, 0)
        pvv.addLayout(ph)

        ph2 = QHBoxLayout()          # 第二行：缩放三键
        self.btn_zoom_out = PBtn("－ 缩小")
        self.btn_zoom_out.clicked.connect(lambda: self.zoom_preview(0.8))
        self.btn_zoom_in = PBtn("＋ 放大")
        self.btn_zoom_in.clicked.connect(lambda: self.zoom_preview(1.25))
        self.btn_fit = PBtn("适应窗口")
        self.btn_fit.clicked.connect(self.fit_preview)
        for w in (self.btn_zoom_out, self.btn_zoom_in, self.btn_fit):
            ph2.addWidget(w, 0)
        ph2.addStretch(1)
        pvv.addLayout(ph2)

        ph3 = QHBoxLayout()          # 第三行：色彩 + 显示标记
        ph3.addWidget(Lbl(CaptionLabel, "色彩"), 0)
        self.btn_color = PBtn("黑白")
        self.btn_color.setEnabled(False)
        self.btn_color.clicked.connect(self.toggle_color_mode)
        ph3.addWidget(self.btn_color, 0)
        self.marks_sw = SwitchButton()
        self.marks_sw.setOnText("显示标记")
        self.marks_sw.setOffText("显示标记")
        self.marks_sw.setChecked(True)
        self.marks_sw.checkedChanged.connect(lambda _b: self.toggle_marks())
        ph3.addWidget(self.marks_sw, 0)
        ph3.addStretch(1)
        pvv.addLayout(ph3)
        self.view = PvView()
        self.view.setMinimumHeight(220)
        self.view.clear("点击左侧表格行，查看该帧星点检测结果")
        pvv.addWidget(self.view, 1)
        self.pv_info = Lbl(CaptionLabel, "")
        self.pv_info.setWordWrap(True)
        pvv.addWidget(self.pv_info)
        split.addWidget(pv_card)

        # v3.1.25：三栏最小宽度与初值。此前实测三栏最小宽度 135 / 546 / 620，合计
        # 1301px —— 比小窗口（1254）还大，三栏被迫全部压到最小，表格只剩 522px
        # （13 列约需 1300px），右边几列必然看不到。中栏缩短标题、右栏按钮拆行后，
        # 中 / 右的最小值自然降下来；左栏反而要提上去（135px 连它自己 150px 的
        # 参数标签都放不下，标签被裁）。
        left.setMinimumWidth(300)
        table_card.setMinimumWidth(420)
        pv_card.setMinimumWidth(380)
        # 初值让**中栏（表格）占大头** —— 它是唯一真正需要横向空间的栏，左 / 右栏按
        # 各自内容的最小宽度保底即可。窗口再拉大时，多出来的宽度也归中栏（stretch 1）。
        split.setStretchFactor(1, 1)
        split.setSizes([300, 900, 380])

        self._splitter = split
        apply_splitter_style(self._splitter)   # v3.0.1：分栏手柄配色随主题
        self._relay = install_wheel_relay(self.scroll)

        # 运行中刷新统计条
        self._stat_timer = QTimer(self)
        self._stat_timer.setInterval(500)
        self._stat_timer.timeout.connect(self._tick_stat)

        self._sync_marks_state()
        self._sync_column_visibility()   # v3.1.25：未启用的判据 → 隐藏对应列

    # ---- 任务设置 ---- #
    def _build_task_card(self, parent):
        v = self._card(parent, "任务设置")
        v.addWidget(Lbl(BodyLabel, "输入目录 / 文件"))
        row = QHBoxLayout()
        self.input_edit = Edit()
        self.input_edit.setPlaceholderText("选择亮场目录，或单张图片")
        self.input_edit.textChanged.connect(lambda _t: self.on_input_changed())
        row.addWidget(self.input_edit, 1)
        self.btn_browse = PBtn("浏览")
        self.btn_browse.clicked.connect(self.browse_input)
        row.addWidget(self.btn_browse, 0)
        v.addLayout(row)

        row2 = QHBoxLayout()
        row2.addWidget(Lbl(BodyLabel, "并行进程"))
        self.worker_box = ComboBox()
        self.worker_box.addItems(list(WORKER_VALUES))
        self.worker_box.setCurrentText("自动")
        self.worker_box.setMinimumWidth(110)
        # v3.1.167：上限不再写死 12，理由与口径写在 tooltip 里（自动＝逻辑核-1，
        # 再按可用内存与帧数收敛）；手动档可选 1..本机逻辑核数。
        self.worker_box.setToolTip(
            "自动：按本机逻辑核数 -1 开进程（24 线程→23 个），"
            "再按可用内存（每进程约 512MB）和要识别的文件数收敛。\n"
            "手动：可选 1 到本机逻辑核数。")
        row2.addWidget(self.worker_box, 0)
        row2.addStretch(1)
        v.addLayout(row2)

        self.skip_stack_sw = SwitchButton()
        # v3.1.22：判据由「只看 stack_ 前缀」放宽到数据层的「已堆栈成品」
        # （名字含 stack / master / integrated / final / autostack / drizzle），
        # 与项目扫素材（帧组）同一条，文案跟着改。
        self.skip_stack_sw.setOnText("跳过已堆栈成品（名字含 stack / master 等）")
        self.skip_stack_sw.setOffText("跳过已堆栈成品（名字含 stack / master 等）")
        self.skip_stack_sw.setChecked(True)
        v.addWidget(self.skip_stack_sw)

        # v3.0.77：「恢复默认参数」按钮搬到识别参数卡顶部、与「预设档位」下拉放在
        # 一起（还原的对象就是那一档的全局值），不再单独挂在任务设置里。

    # ---- 识别参数 ---- #
    def _build_params_card(self, parent):
        v = self._card(parent, "识别参数（开关可启停判据）")
        self._build_level_head(v)
        for grp_name, spec_rows in self._param_groups:
            glb = Lbl(StrongBodyLabel, grp_name)
            glb.setStyleSheet("color:%s;" % accent_text_color())
            self._accent_labels.append(glb)
            v.addWidget(glb)
            self._group_rows[grp_name] = []
            for spec in spec_rows:
                judge = spec.get("judge")
                is_switch_row = bool(spec.get("switch"))
                fr = QWidget()
                fl = QHBoxLayout(fr)
                # 垂直 0：行距完全由外层 v.setSpacing(ROW_GAP=4) 给出，
                # 否则「margin 2 + spacing 6」两处相加，节奏就算不清了
                fl.setContentsMargins(M.GAP_XS, 0, M.GAP_XS, 0)
                fl.setSpacing(M.INLINE_GAP)
                sw = None
                if is_switch_row:
                    sw = SwitchButton()
                    sw.setChecked(True)
                    sw.checkedChanged.connect(lambda _b: self._on_judge_toggled())
                    self.judge_switches[judge] = sw
                    fl.addWidget(sw, 0)
                else:
                    fl.addSpacing(M.GAP_3X + M.GAP_LG if judge else M.GAP_SM)
                lbl = Lbl(BodyLabel, spec["label"])
                # v3.1.65：150 → 116。左侧参数栏最小宽 300、减去卡片内边距和竖向
                # 滚动条后净可用只有约 268px；判据行要占 40（开关 / 等效空格）+ 4 +
                # 标签 + 4 + 输入框 96 + 边距 8 = 148 + 标签宽 —— 标签 150 就超了 30px，
                # 窗口一窄（1143）输入框被压成半截。116 是「148 + 116 = 264 ≤ 268」算
                # 出来的，同时保证判据行 / 普通行的标签列仍然对齐（两者左边都预留 40）。
                lbl.setMinimumWidth(116)
                # v3.1.65：`tip` 可选 —— 标签为了不挤输入框收短后，被砍掉的解释挂悬停
                if spec.get("tip"):
                    lbl.setToolTip(spec["tip"])
                fl.addWidget(lbl, 0)
                ent = None
                if spec.get("pkey"):
                    pk = spec["pkey"]
                    blank_ok = pm is not None and pk in pm.SCREEN_BLANK_KEYS
                    # v3.0.77：初值留空、由 _reload_from_level() 按档位回填；数据层
                    # 缺失（pm=None）时退回出厂默认，保持老行为。
                    var = Edit("" if pm is not None else str(spec["default"]))
                    var.setMaximumWidth(96)
                    if blank_ok:
                        var.setPlaceholderText("留空＝不判")
                    var.textChanged.connect(lambda _t: self._on_param_edited())
                    # v3.1.110：三档共用项（灵敏度 / 背景分位 / 面积上下限）
                    # 改完即写全局 —— 它们不参与「本次微调」，也不会被切档位冲掉。
                    if pm is not None and pk in getattr(pm, "SCREEN_GLOBAL_KEYS", ()):
                        var.editingFinished.connect(self._commit_global_params)
                        lbl.setToolTip(
                            "三档共用（不分档位）：改这里对所有档位、所有项目生效，"
                            "不是本次识别的微调")
                    fl.addWidget(var, 0)
                    self.params_vars[pk] = var
                    ent = var
                fl.addStretch(1)
                fr._judge_key = judge
                fr._switch_row = is_switch_row
                fr._entry_widget = ent
                fr._label_widget = lbl
                fr._switch = sw
                v.addWidget(fr)
                self._group_rows[grp_name].append(fr)
                if judge:                       # 参数表键名（elong/trail 不带前缀）
                    # v3.1.65：一个判据往往占好几行（trail 有 8 行），原来每行都
                    # 覆盖同一个键 → 最后「轨迹最大断裂」那行拿到了键，而微调标记
                    # 画的是「判据是否偏离档位」，于是 • 永远落在最后一行上。
                    # 现在只让该判据的**开关行**占这个键（没有开关行时才退回首个）。
                    _jk = _preset_key_of(judge)
                    if is_switch_row or _jk not in self._row_by_key:
                        self._row_by_key[_jk] = (fr, lbl)
                if spec.get("pkey"):
                    self._row_by_key[spec["pkey"]] = (fr, lbl)
            if grp_name == "曝光与拉线":
                note = Lbl(CaptionLabel, "拉线形状比：1=正圆，>1 即拉线，数值越大要求拉线越明显")
                note.setWordWrap(True)
                v.addWidget(note)
        self._reload_from_level()
        self._apply_fold()
        self._sync_marks_state()

    # ---- 图例 ---- #
    def _build_legend_card(self, parent):
        v = self._card(parent, "图例")
        p0 = {}
        try:
            p0 = af.default_params() or {}
        except Exception:
            p0 = {}
        er = p0.get("elongated_ratio", 2.2)
        ser = p0.get("small_elongated_ratio", 1.6)
        lb = Lbl(CaptionLabel, 
            "● 绿圈 = 正常星点（形状比接近 1 = 正圆）\n"
            "● 红圈 = 拉线星点（小星点面积 6-9 形状比 ≥%.1f；\n"
            "        大星点面积 ≥10 形状比 ≥%.1f；非双星粘连）\n"
            "形状比 = 长轴/短轴：1=正圆，>1 拉长，越大拉线越明显\n"
            "自动判定 OK/BAD：任一启用中的判据异常即判 BAD\n"
            "滑块开关 = 启停对应判据（关闭即折叠参数且不参与判定）\n"
            "双击表格行可手动切换 OK/BAD；右键 / Delete 删除选中图片（移入%s）"
            % (ser, er, TRASH_NAME))
        lb.setWordWrap(True)
        v.addWidget(lb)

    # ------------------------------------------------------------------ #
    # 判据开关折叠
    # ------------------------------------------------------------------ #
    def _apply_fold(self):
        for _grp, rows in self._group_rows.items():
            for fr in rows:
                judge = getattr(fr, "_judge_key", None)
                is_switch_row = getattr(fr, "_switch_row", False)
                on = True
                if judge:
                    sw = self.judge_switches.get(judge)
                    on = bool(sw.isChecked()) if sw is not None else True
                if judge and not is_switch_row and not on:
                    fr.setVisible(False)
                    continue
                fr.setVisible(True)
                ent = getattr(fr, "_entry_widget", None)
                if ent is not None:
                    ent.setVisible(bool(on))
                lbl = getattr(fr, "_label_widget", None)
                if lbl is not None and is_switch_row:
                    lbl.setEnabled(bool(on))
        # v3.1.25：判据开关一变，结果表里对应的列跟着收起 / 展开（所见即所得）
        self._sync_column_visibility()
