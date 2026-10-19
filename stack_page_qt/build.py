# -*- coding: utf-8 -*-
"""stack_page_qt.build —— 界面骨架、通用小构件与参数控件的构建。

（自原单文件 `stack_page_qt.py` 拆分而来；对外接口由包 `__init__` 再导出。）
"""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QGridLayout, QHBoxLayout, QHeaderView, QSplitter,
    QVBoxLayout, QWidget,
)
from qfluentwidgets import (
    BodyLabel, CaptionLabel, CardWidget, ComboBox, EditableComboBox, FluentIcon,
    PlainTextEdit, ProgressBar, Slider, StrongBodyLabel, SwitchButton,
    TableWidget, ToolTipFilter, ToolTipPosition,
)
from qt_ui_kit import (
    Edit, Lbl, PBtn, apply_splitter_style, install_wheel_relay, make_scroll_area,
    make_scroll_theme_aware,
)

import ui_metrics as M

from ._optional import ast, pm
from .const import (
    ALIGN_ITEM, ALIGN_ITEM_R, ALIGN_STRGY_ITEM_R, CANVAS_ITEM, CANVAS_ITEM_R,
    GPU_ITEM, GPU_ITEM_R, PAR_ITEM, PAR_ITEM_R, REF_ITEM, REF_ITEM_R, SEG_OFF,
    SEG_VALUES, SKY_LEVEL_ITEM, SKY_LEVEL_ITEM_R, SKY_MODE_ITEM, SKY_MODE_ITEM_R,
    SKY_ORDER_ITEM, SKY_ORDER_ITEM_R, SRC_OK, SRC_VALUES, STACK_ITEM,
    STACK_ITEM_R, TIP_ALIGN_STRGY, TIP_PARALLEL, TIP_ROBUST_SIGMA, TIP_SKY_NORM,
)
from .layout import (
    CLEAN_SW_TEXT, CTRL_GAP, FITS_SW_TEXT, OUT_SW_TEXT, PNG_SW_TEXT, REP_SW_TEXT,
)
from .pvview import PvView
from .utils import _add_to_splitter


class _BuildMixin:
    """界面骨架 / 通用小构件 / 参数控件构建（原 StackPageQt 的构建职责）。"""

    # ------------------------------------------------------------------ #
    # 界面骨架
    # ------------------------------------------------------------------ #
    def _build(self):
        root = QVBoxLayout(self)
        # v3.0.29 8pt 栅格：PAD_PAGE(16,8,16,8) + FRAME_GAP(8)
        root.setContentsMargins(*M.PAD_PAGE)
        root.setSpacing(M.FRAME_GAP)

        head = QHBoxLayout()
        head.addWidget(Lbl(StrongBodyLabel, "② 对齐堆栈（成品直接落在源帧文件夹，不新建子目录）"))
        head.addStretch(1)
        root.addLayout(head)

        split = QSplitter(Qt.Horizontal)
        root.addWidget(split, 1)
        self._splitter = split

        # ---- 左栏：参数区（可滚动）+ 运行区（钉底） ---- #
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        lv.setSpacing(M.SECTION_GAP)

        # v3.0.5：左栏最小宽度按字体推算——分栏手柄拖到最窄也放得下「标签 + 控件」，
        # 保证任何控件都不会越出左栏；宽于此值时控件随左栏自适应收缩。
        left.setMinimumWidth(self._left_min_width())

        self.scroll = make_scroll_area()          # v3.0.67：统一滚动框入口
        self.scroll.setWidgetResizable(True)
        holder = QWidget()
        hv = QVBoxLayout(holder)
        # 右留 16：给 Fluent 滚动条留位
        hv.setContentsMargins(M.GAP_XS, M.GAP_XS, M.GAP_LG, M.GAP_XS)
        hv.setSpacing(M.CARD_GAP)   # 16：参数卡之间 = 卡片间距
        self.scroll.setWidget(holder)
        make_scroll_theme_aware(self.scroll)   # v3.0.1：参数区底色随主题
        lv.addWidget(self.scroll, 1)

        self._build_group1(hv)
        self._build_group2(hv)
        self._build_group3(hv)
        self._build_group4(hv)
        hv.addStretch(1)

        runbar = CardWidget()
        rv = QVBoxLayout(runbar)
        rv.setContentsMargins(*M.PAD_CARD)
        rv.setSpacing(M.GAP_SM)
        self.btn_run = PBtn("开始对齐堆栈", FluentIcon.PLAY, primary=True)
        self.btn_run.clicked.connect(self.start)
        self.btn_stop = PBtn("中止", FluentIcon.CANCEL)
        self.btn_stop.clicked.connect(self.stop)
        self.btn_stop.setEnabled(False)
        rv.addWidget(self.btn_run)
        rv.addWidget(self.btn_stop)
        self.prog = ProgressBar()
        self.prog.setRange(0, 1)
        self.prog.setValue(0)
        rv.addWidget(self.prog)
        self.ptext = Lbl(CaptionLabel, "就绪")
        self.ptext.setWordWrap(True)
        rv.addWidget(self.ptext)
        lv.addWidget(runbar, 0)

        split.addWidget(left)

        # ---- 右栏（v3.0.2）：上下分栏 -> 右上再左右分栏 -> 右下日志 ---- #
        right = QWidget()
        rvv = QVBoxLayout(right)
        rvv.setContentsMargins(0, 0, 0, 0)
        rvv.setSpacing(M.SECTION_GAP)

        self._right_split = QSplitter(Qt.Vertical)   # 上（预览/帧列表） | 下（日志）
        rvv.addWidget(self._right_split, 1)

        top = QWidget()
        tv = QHBoxLayout(top)
        tv.setContentsMargins(0, 0, 0, 0)
        tv.setSpacing(M.CARD_GAP)
        self._top_split = QSplitter(Qt.Horizontal)   # 左（成品预览，占比大） | 右（帧列表）
        tv.addWidget(self._top_split, 1)
        self._build_preview(self._top_split)
        self._build_frame_list(self._top_split)
        self._top_split.setSizes([900, 380])
        apply_splitter_style(self._top_split)

        logcard = CardWidget()
        lc = QVBoxLayout(logcard)
        lc.setContentsMargins(12, 8, 12, 8)
        lc.setSpacing(4)
        lc.addWidget(Lbl(StrongBodyLabel, "运行日志"))
        self.log_txt = PlainTextEdit()
        self.log_txt.setReadOnly(True)
        self.log_txt.setMaximumBlockCount(3000)
        self.log_txt.setMinimumHeight(96)
        # v3.0.2：日志改为右栏下分区后，取消原来的 150px 高度上限，
        # 否则拖动上下分栏时日志框无法长高；高度由分栏与最小高度共同约束。
        lc.addWidget(self.log_txt)

        self._right_split.addWidget(top)
        self._right_split.addWidget(logcard)
        self._right_split.setSizes([560, 160])
        self._right_split.setStretchFactor(0, 1)
        self._right_split.setStretchFactor(1, 0)
        apply_splitter_style(self._right_split)

        split.addWidget(right)
        # v3.0.4：整体收窄左栏——初始比例由 [430, 860] 调整为 [360, 930]，并补设
        # 拉伸因子（左 0 / 右 1），窗口变大时新增宽度全部给右栏；比例驱动、不硬编码
        # 像素卡死，分栏手柄照旧可拖动。
        split.setSizes([360, 930])
        split.setStretchFactor(0, 0)
        split.setStretchFactor(1, 1)
        apply_splitter_style(split)   # v3.0.1：分栏手柄配色随主题

        self._relay = install_wheel_relay(self.scroll)

        # v3.0.5：宽度策略先按当前左栏宽度应用一次；分栏拖动（splitterMoved）与窗口
        # 缩放（resizeEvent / showEvent）时重新推算，控件宽度始终不超出左栏可用宽度。
        self._apply_width_policy()
        st = getattr(split, "splitterMoved", None)
        if st is not None:
            st.connect(lambda *_: self._apply_width_policy())

        # 状态联动初值
        self._sync_src_state()
        self._sync_seg_state()
        self._sync_ref_state()
        self._sync_canvas_state()
        self._sync_out_state()
        self._sync_proc_state()
        self._sync_pv_state()

    # ---- 通用小构件 ---- #
    @staticmethod
    def _card(title):
        card = CardWidget()
        v = QVBoxLayout(card)
        v.setContentsMargins(*M.PAD_CARD)
        v.setSpacing(M.ROW_GAP)   # 4：参数行节距 28+4 = 32 = 8×4
        v.addWidget(Lbl(StrongBodyLabel, title))
        return card, v

    def _fit(self, widget, texts=None, chars=None, ratio=0.9, label=None, reserve=()):
        """登记定宽控件（下拉框 / 短输入框）：按内容定宽，不拉满整栏、不顶到最右。"""
        return self._width.fit(widget, texts=texts, chars=chars, ratio=ratio,
                               label=label, reserve=reserve)

    def _flex(self, widget, chars=16, ratio=0.8, label=None, reserve=()):
        """登记伸缩控件（路径输入框）：同行剩余空间内自适应并封顶。"""
        return self._width.flex(widget, chars=chars, ratio=ratio,
                                label=label, reserve=reserve)

    def _bind_tip(self, widget, texts=None):
        """v3.0.5：文字放不下时悬停看全——下拉按当前项刷新，输入框跟随文本。"""
        if texts:
            widget.setToolTip(str(texts[0]))
            widget.currentTextChanged.connect(lambda t: widget.setToolTip(str(t)))
        else:
            widget.setToolTip(widget.text() or "")
            widget.textChanged.connect(lambda *_: widget.setToolTip(widget.text() or ""))
        return widget

    def _logical_cores(self):
        """逻辑核数（自定义进程数的上限）；引擎不可用时给 1。"""
        if ast is None:
            return 1
        try:
            return max(1, int(ast.logical_core_count()))
        except Exception:
            return 1

    def _default_par_workers(self):
        """自定义档的默认填值：物理核-1（= 均衡档口径）；取不到退逻辑核-1。"""
        if ast is not None:
            try:
                return max(1, int(ast.physical_core_count()) - 1)
            except Exception:
                pass
        return max(1, self._logical_cores() - 1)

    def _sync_par_workers(self):
        """并行档位选「自定义」时才允许改进程数，其它档位置灰（填的值保留不丢）。"""
        custom = PAR_ITEM.get(self.par_box.currentText()) == "custom"
        self.par_workers_edit.setEnabled(custom)

    def _par_workers_value(self):
        """自定义档 → 填的进程数（夹到 1..逻辑核）；其它档一律 0（＝按档位自动）。"""
        if PAR_ITEM.get(self.par_box.currentText()) != "custom":
            return 0
        try:
            n = int(float(self.par_workers_edit.text()))
        except (TypeError, ValueError):
            return 0
        return max(1, min(self._logical_cores(), n)) if n > 0 else 0

    def _global_mem_frac(self):
        """内存预算档位来自「全局设置 → 性能」（本页没有自己的控件）→ 引擎比例。

        取不到数据层 / 配置坏了都回 None（＝引擎默认，v3.1.30 起 90%），绝不因此拦住开跑。
        """
        if pm is None:
            return None
        try:
            return pm.mem_frac_of(pm.perf_settings()[2])
        except Exception:
            return None

    def _lbl(self, text):
        """参数行标签：统一「左对齐固定宽」（宽度由宽度策略按字体推算）。"""
        lb = Lbl(BodyLabel, text)
        self._width.label(lb)
        return lb

    def _note(self, text):
        lb = Lbl(CaptionLabel, text)
        lb.setWordWrap(True)
        lb.setMinimumWidth(0)   # v3.0.5：长文案折行收缩，不撑宽左栏
        return lb

    def _sw_fit(self, sw):
        """v3.0.5：开关（含指示器）宽度不超过左栏可用宽度，长文案悬停看全。"""
        self._width.flex(sw, chars=26, ratio=1.0)
        return sw

    def _hint(self, text):
        """行内补充说明：宽度不足时折行，绝不越界。"""
        lb = Lbl(CaptionLabel, text)
        lb.setWordWrap(True)
        lb.setMinimumWidth(0)
        return lb

    # ------------------------------------------------------------------ #
    # ① 帧来源
    # ------------------------------------------------------------------ #
    def _build_group1(self, parent):
        card, v = self._card("① 帧来源")

        # v3.0.5：下拉框不再用 setMinimumWidth(240) 撑宽（原会超出左栏可用宽度、
        # 选中文字被截断）——改按最长选项文字定宽、行尾留白；左栏变窄时随栏收缩，
        # 完整文字悬停可见。
        row0 = QHBoxLayout()
        row0.setContentsMargins(0, 0, 0, 0)
        row0.setSpacing(CTRL_GAP)
        self.src_box = ComboBox()
        self.src_box.addItems(SRC_VALUES)
        self.src_box.setCurrentText(SRC_OK)
        self.src_box.currentTextChanged.connect(lambda _t: self._sync_src_state())
        self._bind_tip(self.src_box, SRC_VALUES)
        row0.addWidget(self._fit(self.src_box, texts=SRC_VALUES, ratio=0.8), 0)
        row0.addStretch(1)
        v.addLayout(row0)

        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(CTRL_GAP)
        self.src_dir_edit = Edit()
        self.src_dir_edit.setPlaceholderText("指定帧目录路径")
        self.src_dir_edit.textChanged.connect(lambda _t: self._sync_src_state())
        self._bind_tip(self.src_dir_edit)
        self.btn_src_dir = PBtn("浏览")
        self.btn_src_dir.clicked.connect(self._pick_src_dir)
        # v3.0.4：输入框不拉满整个左栏、「浏览」紧贴其后、行尾留白；
        # v3.0.5：上限改由宽度策略按字体 + 左栏可用宽度推算，左栏变窄时同步收缩。
        row.addWidget(self._flex(self.src_dir_edit, chars=26, ratio=0.8,
                                 reserve=[self.btn_src_dir]), 1)
        row.addWidget(self.btn_src_dir, 0)
        # v3.0.5：行尾显式留白——输入框到上限后的剩余空间不会被均摊到行首。
        row.addStretch(1)
        v.addLayout(row)

        self.src_info = Lbl(CaptionLabel, "可用帧：0")
        v.addWidget(self.src_info)
        btn_refresh = PBtn("刷新帧统计")
        btn_refresh.clicked.connect(self._refresh_src_info)
        v.addWidget(btn_refresh, 0, Qt.AlignLeft)
        parent.addWidget(card)

    # ------------------------------------------------------------------ #
    # ② 对齐与堆栈
    # ------------------------------------------------------------------ #
    def _build_group2(self, parent):
        card, v = self._card("② 对齐与堆栈")

        # v3.0.5：参数行统一为「标签左对齐固定宽 + 控件紧随其后 + 行尾留白」，
        # 不再用 QGridLayout 的拉伸列把控件顶到整行最右；控件按内容定宽、随左栏收缩。
        def _row(label_text, widget, **kw):
            r = QHBoxLayout()
            r.setContentsMargins(0, 0, 0, 0)
            r.setSpacing(CTRL_GAP)
            lb = self._lbl(label_text)
            r.addWidget(lb, 0)
            r.addWidget(self._fit(widget, label=lb, **kw), 0)
            r.addStretch(1)          # 行尾留白：控件不再被顶到最右
            r._label = lb            # v3.1.26：行标签挂到布局对象上，供整行显隐用
            v.addLayout(r)
            return r

        self.align_box = ComboBox()
        self.align_box.addItems(list(ALIGN_ITEM.keys()))
        self.align_box.setCurrentText(ALIGN_ITEM_R["similarity"])
        self._bind_tip(self.align_box, list(ALIGN_ITEM.keys()))
        _row("对齐模式", self.align_box, texts=list(ALIGN_ITEM.keys()), ratio=0.85)

        self.stack_box = ComboBox()
        self.stack_box.addItems(list(STACK_ITEM.keys()))
        self.stack_box.setCurrentText(STACK_ITEM_R["kappa"])
        self._bind_tip(self.stack_box, list(STACK_ITEM.keys()))
        _row("堆栈模式", self.stack_box, texts=list(STACK_ITEM.keys()), ratio=0.85)

        self.kappa_edit = Edit("3")
        _row("Kappa 倍数", self.kappa_edit, chars=8, ratio=0.5)

        self.kiter_edit = Edit("2")
        _row("迭代轮数", self.kiter_edit, chars=8, ratio=0.5)

        # v1.21：非对称剔除阈值（留空＝与 Kappa 对称，即旧行为）
        self.klo_edit = Edit("")
        self.klo_edit.setPlaceholderText("留空＝同 Kappa")
        _row("Kappa 低侧", self.klo_edit, chars=8, ratio=0.5)

        self.khi_edit = Edit("")
        self.khi_edit.setPlaceholderText("留空＝同 Kappa")
        _row("Kappa 高侧", self.khi_edit, chars=8, ratio=0.5)

        # v1.21：稳健 σ（引擎 robust_sigma，默认关）——中位数起点 + 1.4826×MAD 估 σ，
        # 压制固定图案热像素；实测会把星翼当真离群裁掉、亮星测光暗约 3%，无热点时别开
        self.robust_sw = SwitchButton()
        self.robust_sw.setOnText("稳健 σ（清热像素）")
        self.robust_sw.setOffText("稳健 σ（清热像素）")
        self.robust_sw.setChecked(False)
        self.robust_sw.setToolTip(TIP_ROBUST_SIGMA)
        self.robust_tip = ToolTipFilter(self.robust_sw, 350, ToolTipPosition.TOP)
        self._sw_fit(self.robust_sw)
        v.addWidget(self.robust_sw)
        parent.addWidget(card)

    # ------------------------------------------------------------------ #
    # ③ 叠加策略（分段 / 画幅 / 对齐档位 / 性能）
    # ------------------------------------------------------------------ #
    def _build_group3(self, parent):
        card, v = self._card("③ 叠加策略（分段 / 画幅）")

        # v3.0.5：逐行排查越界——删除全部 setMinimumWidth(180~300) 硬下限（左栏被拖窄
        # 时它们会顶破左栏、遮挡内容）；控件宽度一律由宽度策略按字体与左栏可用宽度推算。
        def _row(label_text, widget, **kw):
            r = QHBoxLayout()
            r.setContentsMargins(0, 0, 0, 0)
            r.setSpacing(CTRL_GAP)
            lb = self._lbl(label_text)
            r.addWidget(lb, 0)
            r.addWidget(self._fit(widget, label=lb, **kw), 0)
            r.addStretch(1)          # 行尾留白：控件不再被顶到最右
            r._label = lb            # v3.1.26：行标签挂到布局对象上，供整行显隐用
            v.addLayout(r)
            return r

        self.seg_box = ComboBox()
        self.seg_box.addItems(SEG_VALUES)
        # v3.0.57：默认改为「不分段：全部帧一起叠加」（与项目详情页新建项目一致）
        self.seg_box.setCurrentText(SEG_OFF)
        self.seg_box.currentTextChanged.connect(lambda _t: self._sync_seg_state())
        self._bind_tip(self.seg_box, SEG_VALUES)
        _row("分段方式", self.seg_box, texts=SEG_VALUES, ratio=0.85)

        self.ref_box = ComboBox()
        self.ref_box.addItems(list(REF_ITEM.keys()))
        self.ref_box.setCurrentText(REF_ITEM_R["best"])
        self.ref_box.currentTextChanged.connect(lambda _t: self._sync_ref_state())
        self._bind_tip(self.ref_box, list(REF_ITEM.keys()))
        _row("参考帧", self.ref_box, texts=list(REF_ITEM.keys()), ratio=0.8)

        # v3.0.5：原「参考帧 + 指定参考帧输入框」同行总宽超出左栏，拆为两行
        self.ref_frame_edit = Edit()
        self.ref_frame_edit.setPlaceholderText("整批序号 / 文件名片段")
        self.ref_frame_edit.textChanged.connect(lambda _t: self._sync_ref_state())
        self._bind_tip(self.ref_frame_edit)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(CTRL_GAP)
        lb = self._lbl("指定参考帧")
        row.addWidget(lb, 0)
        row.addWidget(self._flex(self.ref_frame_edit, chars=14, ratio=0.8, label=lb), 1)
        # v3.0.5：输入框到上限后剩余空间不再被均摊到行首（否则标签被挤离左对齐线），
        # 行尾显式留白。
        row.addStretch(1)
        v.addLayout(row)

        # v3.0.51：左栏「段号」输入框随「指定段号」策略一并移除

        # v3.0.5：原「段号 + 段内交集门限 + ×原图」一行控件总宽超出左栏，拆为两行
        self.segminf_box = EditableComboBox()
        # v3.0.98：默认值 0.5 -> 0.80，与项目默认 / 引擎 DEFAULTS / CLI 统一；
        # 预设里补进 0.8（原先没有，用户改过再切回来对不上默认值）
        self.segminf_box.addItems(["0", "0.35", "0.5", "0.7", "0.8", "0.9"])
        self.segminf_box.setCurrentText("0.8")
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(CTRL_GAP)
        lb = self._lbl("段内交集门限")
        hint = self._hint("×原图")
        row.addWidget(lb, 0)
        row.addWidget(self._fit(self.segminf_box, chars=6, ratio=0.6, label=lb,
                                reserve=[hint]), 0)
        row.addWidget(hint, 0)
        row.addStretch(1)
        v.addLayout(row)

        self.canvas_box = ComboBox()
        self.canvas_box.addItems([CANVAS_ITEM_R["min"], CANVAS_ITEM_R["cog"],
                                  CANVAS_ITEM_R["max"]])
        self.canvas_box.setCurrentText(CANVAS_ITEM_R["min"])
        self.canvas_box.currentTextChanged.connect(lambda _t: self._sync_canvas_state())
        self._bind_tip(self.canvas_box, [CANVAS_ITEM_R["min"], CANVAS_ITEM_R["cog"],
                                         CANVAS_ITEM_R["max"]])
        _row("画幅", self.canvas_box,
             texts=[CANVAS_ITEM_R["min"], CANVAS_ITEM_R["cog"],
                    CANVAS_ITEM_R["max"]], ratio=0.85)

        self.mincover_edit = Edit("1")
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(CTRL_GAP)
        lb = self._lbl("最低覆盖帧数")
        hint = self._hint("（仅最大化时用）")
        row.addWidget(lb, 0)
        row.addWidget(self._fit(self.mincover_edit, chars=6, ratio=0.5, label=lb,
                                reserve=[hint]), 0)
        row.addWidget(hint, 0)
        row.addStretch(1)
        v.addLayout(row)

        # 对齐档位（v2.12.0）：链式（默认）/ 并行；悬停弹出风险提示
        self.astrgy_box = ComboBox()
        self.astrgy_box.addItems([ALIGN_STRGY_ITEM_R["chain"],
                                  ALIGN_STRGY_ITEM_R["parallel"]])
        self.astrgy_box.setCurrentText(ALIGN_STRGY_ITEM_R["parallel"])
        self.astrgy_box.currentTextChanged.connect(lambda _t: self._on_astrgy_changed())
        self.astrgy_box.setToolTip(TIP_ALIGN_STRGY)
        self.astrgy_tip = ToolTipFilter(self.astrgy_box, 350, ToolTipPosition.TOP)
        _row("对齐模式", self.astrgy_box,
             texts=[ALIGN_STRGY_ITEM_R["chain"], ALIGN_STRGY_ITEM_R["parallel"]],
             ratio=0.85)

        # 性能自适应（v2.11.0）：并行档位 + GPU 旁路
        # v3.1.24：并行档位多一档「自定义」—— 下面配一个进程数输入（引擎 parallel_workers，
        # 一直支持、此前界面把它写死成 0＝按档位自动）。
        self.par_box = ComboBox()
        self.par_box.addItems([PAR_ITEM_R["eco"], PAR_ITEM_R["balanced"],
                               PAR_ITEM_R["aggressive"], PAR_ITEM_R["custom"]])
        self.par_box.setCurrentText(PAR_ITEM_R["balanced"])
        self.par_box.setToolTip(TIP_PARALLEL)
        self.par_tip = ToolTipFilter(self.par_box, 350, ToolTipPosition.TOP)
        self.par_box.currentTextChanged.connect(lambda _t: self._sync_par_workers())
        _row("并行档位", self.par_box, chars=14, ratio=0.85)

        self.par_workers_edit = Edit(str(self._default_par_workers()))
        self.par_workers_edit.setToolTip(
            "只在「并行档位 = 自定义」时可改：星点检测 / 对齐 / 分带叠加各起多少个进程。\n"
            "建议不超过逻辑核数；留一两个核给系统更稳。")
        _row("进程数", self.par_workers_edit, chars=8, ratio=0.5)
        self._sync_par_workers()

        # v3.0.5：原「并行档位 + GPU + 下拉」同行总宽超出左栏，拆为两行
        # v3.1.20：「强制」档下线（实测零收益），下拉只剩 自动 / 关闭
        self.gpu_box = ComboBox()
        self.gpu_box.addItems([GPU_ITEM_R["auto"], GPU_ITEM_R["off"]])
        self.gpu_box.setCurrentText(GPU_ITEM_R["auto"])
        self._bind_tip(self.gpu_box, [GPU_ITEM_R["auto"], GPU_ITEM_R["off"]])
        _row("GPU 旁路", self.gpu_box,
             texts=[GPU_ITEM_R["auto"], GPU_ITEM_R["off"]],
             ratio=0.85)

        # v3.1.26：天光处理**合并成一个 5 档下拉**（与项目详情页「处理」卡同一口径）
        # —— 原来是一个开关 + 一个两档下拉；现在关 / 只做组 / 只做帧内 / 两者都做 / 全自动。
        # 本页默认也从「关」改成「全自动」：本页可以脱离项目直接收帧堆栈，拿不到筛选
        # 结论，此时「全自动」等同「只做组归一化 · 加性平移」（= 旧版详情页的默认行为）。
        self.sky_level_box = ComboBox()
        self.sky_level_box.addItems(list(SKY_LEVEL_ITEM.keys()))
        self.sky_level_box.setCurrentText(SKY_LEVEL_ITEM_R["auto"])
        self.sky_level_box.setToolTip(TIP_SKY_NORM)
        self.sky_level_tip = ToolTipFilter(self.sky_level_box, 350, ToolTipPosition.TOP)
        _row("天光处理", self.sky_level_box, texts=list(SKY_LEVEL_ITEM.keys()), ratio=0.95)

        # v1.21：归一化方式（引擎 sky_norm_mode）—— 只在「带组」的档出现
        self.sky_mode_box = ComboBox()
        self.sky_mode_box.addItems(list(SKY_MODE_ITEM.keys()))
        self.sky_mode_box.setCurrentText(SKY_MODE_ITEM_R["add"])
        self._sky_mode_row = _row("归一化方式", self.sky_mode_box,
                                  texts=list(SKY_MODE_ITEM.keys()), ratio=0.85)

        # v1.29.0：帧内减曲面阶数（引擎 sky_flat_order）—— 只在「带帧内」的档出现
        self.sky_ord_box = ComboBox()
        self.sky_ord_box.addItems(list(SKY_ORDER_ITEM.keys()))
        self.sky_ord_box.setCurrentText(SKY_ORDER_ITEM_R[1])
        self._bind_tip(self.sky_ord_box, list(SKY_ORDER_ITEM.keys()))
        self._sky_ord_row = _row("帧内阶数", self.sky_ord_box,
                                 texts=list(SKY_ORDER_ITEM.keys()), ratio=0.85)

        def _sync_sky_rows(*_a):
            """v3.1.26：按档位显隐两个细节行（未启用的档不显示、也不留空位）。"""
            key = SKY_LEVEL_ITEM.get(self.sky_level_box.currentText(), "auto")
            for _rl, _wb, _on in (
                    (self._sky_mode_row, self.sky_mode_box, key in ("group", "both")),
                    (self._sky_ord_row, self.sky_ord_box, key in ("flat", "both"))):
                try:
                    _rl._label.setVisible(bool(_on))
                except Exception:
                    pass
                _wb.setVisible(bool(_on))
        self.sky_level_box.currentIndexChanged.connect(_sync_sky_rows)
        self._sync_sky_rows = _sync_sky_rows
        _sync_sky_rows()

        self.perf_lb = self._note("")
        v.addWidget(self.perf_lb)
        self.perf_lb.setText(self._perf_hint() or
                             "本机性能探测不可用，将按档位默认值执行（均衡=物理核-1）")
        v.addWidget(self._note(
            "门限 0＝关闭该约束；不分段＝全部帧一起叠加\n"
            "参考帧「覆盖优先」按帧数最多的段挑；「手动指定」填整批序号或文件名"))
        parent.addWidget(card)

    # ------------------------------------------------------------------ #
    # ④ 输出
    # ------------------------------------------------------------------ #
    def _build_group4(self, parent):
        card, v = self._card("④ 输出")
        # v3.0.5：开关文案精简到左栏放得下（细节仍由卡片下方说明文字承载），
        # 开关宽度一律不超过左栏可用宽度。
        self.out_custom_sw = SwitchButton()
        self.out_custom_sw.setOnText(OUT_SW_TEXT)
        self.out_custom_sw.setOffText(OUT_SW_TEXT)
        self.out_custom_sw.setToolTip("自定义输出目录（默认：源帧所在文件夹）")
        self.out_custom_sw.checkedChanged.connect(lambda _b: self._sync_out_state())
        self._sw_fit(self.out_custom_sw)
        v.addWidget(self.out_custom_sw)

        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(CTRL_GAP)
        self.out_dir_edit = Edit()
        self.out_dir_edit.setPlaceholderText("成品输出目录")
        self._bind_tip(self.out_dir_edit)
        self.btn_out_dir = PBtn("浏览")
        self.btn_out_dir.clicked.connect(self._pick_out_dir)
        row.addWidget(self._flex(self.out_dir_edit, chars=26, ratio=0.8,
                                 reserve=[self.btn_out_dir]), 1)
        row.addWidget(self.btn_out_dir, 0)
        # v3.0.5：行尾显式留白——输入框到上限后的剩余空间不会被均摊到行首。
        row.addStretch(1)
        v.addLayout(row)

        self.save_fits_sw = SwitchButton()
        self.save_fits_sw.setOnText(FITS_SW_TEXT)
        self.save_fits_sw.setOffText(FITS_SW_TEXT)
        self.save_fits_sw.setToolTip("堆栈成品 FITS（32 位，另附 16 位整数版）")
        self.save_fits_sw.setChecked(True)
        self._sw_fit(self.save_fits_sw)
        v.addWidget(self.save_fits_sw)

        self.save_png_sw = SwitchButton()
        self.save_png_sw.setOnText(PNG_SW_TEXT)
        self.save_png_sw.setOffText(PNG_SW_TEXT)
        self.save_png_sw.setToolTip("PNG 预览（默认不写盘，界面内可直接看）")
        self._sw_fit(self.save_png_sw)
        v.addWidget(self.save_png_sw)

        self.save_rep_sw = SwitchButton()
        self.save_rep_sw.setOnText(REP_SW_TEXT)
        self.save_rep_sw.setOffText(REP_SW_TEXT)
        self.save_rep_sw.setToolTip("对齐报告 CSV（默认不写盘，落在过程文件目录）")
        self._sw_fit(self.save_rep_sw)
        v.addWidget(self.save_rep_sw)

        row2 = QHBoxLayout()
        row2.setContentsMargins(0, 0, 0, 0)
        row2.setSpacing(CTRL_GAP)
        lb = self._lbl("过程文件目录")
        self.proc_dir_edit = Edit()
        self.proc_dir_edit.setPlaceholderText("留空＝源帧文件夹\\process_files")
        self._bind_tip(self.proc_dir_edit)
        self.btn_proc_dir = PBtn("浏览")
        self.btn_proc_dir.clicked.connect(self._pick_proc_dir)
        self.btn_proc_reset = PBtn("默认")
        self.btn_proc_reset.clicked.connect(self._reset_proc_dir)
        row2.addWidget(lb, 0)
        row2.addWidget(self._flex(self.proc_dir_edit, chars=18, ratio=0.7, label=lb,
                                  reserve=[self.btn_proc_dir,
                                           self.btn_proc_reset]), 1)
        row2.addWidget(self.btn_proc_dir, 0)
        row2.addWidget(self.btn_proc_reset, 0)
        # v3.0.5：行尾显式留白——输入框到上限后的剩余空间不会被均摊到行首，
        # 保证「过程文件目录」标签与其它行左对齐线一致。
        row2.addStretch(1)
        v.addLayout(row2)

        self.clean_proc_sw = SwitchButton()
        self.clean_proc_sw.setOnText(CLEAN_SW_TEXT)
        self.clean_proc_sw.setOffText(CLEAN_SW_TEXT)
        self.clean_proc_sw.setToolTip("运行结束后清理过程文件（星点缓存 / 对齐数据 / 对齐报告）")
        self.clean_proc_sw.checkedChanged.connect(lambda _b: self._sync_proc_state())
        self._sw_fit(self.clean_proc_sw)
        v.addWidget(self.clean_proc_sw)

        v.addWidget(self._note(
            "留空＝源帧文件夹\\process_files；清理只删本次生成的过程文件，"
            "成品 FITS / PNG 不受影响"))
        parent.addWidget(card)

    # ------------------------------------------------------------------ #
    # 右栏：成品预览
    # ------------------------------------------------------------------ #
    def _build_preview(self, parent):
        card = CardWidget()
        v = QVBoxLayout(card)
        v.setContentsMargins(*M.PAD_CARD)
        v.setSpacing(M.GAP_SM)

        head = QHBoxLayout()
        head.addWidget(Lbl(StrongBodyLabel, "成品预览"))
        self.prev_hint = Lbl(CaptionLabel, "堆栈完成后在此预览（滚轮缩放 / 拖拽平移）")
        self.prev_hint.setWordWrap(True)
        head.addWidget(self.prev_hint, 1)
        self.btn_back_stack = PBtn("回成品")
        self.btn_back_stack.clicked.connect(self._show_stack_preview)
        self.btn_back_stack.setEnabled(False)
        head.addWidget(self.btn_back_stack, 0)
        v.addLayout(head)

        self.view = PvView()
        self.view.setMinimumHeight(240)
        v.addWidget(self.view, 1)

        specs = (("ev", "亮度", -30, 40, lambda v: "%+.1f EV" % (v / 10.0)),
                 ("hi", "白点", 9500, 9999, lambda v: "%.2f%%" % (v / 100.0)),
                 ("asinh", "asinh", 0, 300, lambda v: "%.1f" % (v / 10.0)))
        self._pv_specs = specs
        g = QGridLayout()
        g.setHorizontalSpacing(8)
        g.setVerticalSpacing(4)
        g.setColumnStretch(1, 1)
        for r, (key, text, lo, hi, fmt) in enumerate(specs):
            lb = Lbl(BodyLabel, text)
            lb.setMinimumWidth(52)
            g.addWidget(lb, r, 0)
            s = Slider()
            s.setOrientation(Qt.Horizontal)
            s.setRange(lo, hi)
            s.valueChanged.connect(lambda _v, k=key: self._on_pv_slider(k))
            g.addWidget(s, r, 1)
            vlb = Lbl(CaptionLabel, fmt(lo))
            vlb.setMinimumWidth(70)
            vlb.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            g.addWidget(vlb, r, 2)
            self._pv_sliders[key] = s
            self._pv_val_lb[key] = (vlb, fmt)
        v.addLayout(g)

        bar = QHBoxLayout()
        self.btn_pv_auto = PBtn("自动")
        self.btn_pv_auto.clicked.connect(self._auto_pv_sliders)
        self.btn_pv_open = PBtn("打开 FITS")
        self.btn_pv_open.clicked.connect(self._open_fits_preview)
        bar.addWidget(self.btn_pv_auto, 0)
        bar.addWidget(self.btn_pv_open, 0)
        bar.addStretch(1)
        v.addLayout(bar)
        v.addWidget(self._note(
            "滑块只改屏幕预览（对成品 FITS 现场重拉伸），不写 PNG、不改成品；"
            "黑点自动＝各通道中位-2.8σ（含边缘暗区）"))

        # 默认滑块值 = 方案 D 口径
        self._set_pv_defaults()
        _add_to_splitter(parent, card, 3)   # v3.0.2：预览侧占比更大

    # ------------------------------------------------------------------ #
    # 右栏：帧列表
    # ------------------------------------------------------------------ #
    def _build_frame_list(self, parent):
        card = CardWidget()
        v = QVBoxLayout(card)
        v.setContentsMargins(*M.PAD_CARD)
        v.setSpacing(M.GAP_SM)
        v.addWidget(Lbl(StrongBodyLabel, "帧列表（单击预览 / 双击设参考帧）"))

        self.frame_list = TableWidget()
        self.frame_list.setColumnCount(5)
        self.frame_list.setHorizontalHeaderLabels(["#", "文件名", "星点数", "FWHM", "判定"])
        self.frame_list.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.frame_list.setSelectionMode(QAbstractItemView.SingleSelection)
        self.frame_list.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.frame_list.verticalHeader().setVisible(False)
        hh = self.frame_list.horizontalHeader()
        # v3.0.4：文件名列维持 Stretch 自适应（窄了由 Qt 省略号兜底、悬停可见全名），
        # 初始宽度略收一点，把空间让给「星点数 / FWHM / 判定」等窄列，避免相邻列被挤。
        for i, (wdt, mode) in enumerate([(44, QHeaderView.Fixed),
                                         (200, QHeaderView.Stretch),
                                         (74, QHeaderView.Fixed),
                                         (74, QHeaderView.Fixed),
                                         (58, QHeaderView.Fixed)]):
            hh.setSectionResizeMode(i, mode)
            self.frame_list.setColumnWidth(i, wdt)
        self.frame_list.itemSelectionChanged.connect(self._on_list_select)
        self.frame_list.cellDoubleClicked.connect(lambda _r, _c: self._on_list_double())
        self.frame_list.setContextMenuPolicy(Qt.CustomContextMenu)
        v.addWidget(self.frame_list, 1)

        self.list_info = Lbl(CaptionLabel, "")
        self.list_info.setWordWrap(True)
        v.addWidget(self.list_info)
        _add_to_splitter(parent, card, 1)   # v3.0.2：帧列表侧占比较小

    def _build_params(self):
        if ast is None:
            self._warn("引擎缺失", "未找到 astro_stack.py，无法执行对齐堆栈。")
            return None
        p = ast.default_params()
        p["align_mode"] = ALIGN_ITEM.get(self.align_box.currentText(), "similarity")
        p["align_strategy"] = self._astrgy_value()
        p["stack_mode"] = STACK_ITEM.get(self.stack_box.currentText(), "kappa")
        try:
            p["kappa"] = float(self.kappa_edit.text())
            p["kappa_iters"] = int(float(self.kiter_edit.text()))
        except ValueError:
            self._warn("参数错误", "Kappa 倍数 / 迭代轮数必须是数字。")
            return None
        # v1.21：非对称剔除阈值（留空＝None＝与 Kappa 对称）与天光归一化方式
        for _k, _e in (("kappa_low", self.klo_edit), ("kappa_high", self.khi_edit)):
            _t = _e.text().strip()
            if _t:
                try:
                    p[_k] = float(_t)
                except ValueError:
                    self._warn("参数错误", "Kappa 低侧 / 高侧必须是数字，或留空（留空＝与 Kappa 对称）。")
                    return None
            else:
                p[_k] = None
        p["robust_sigma"] = bool(self.robust_sw.isChecked())   # v1.21：稳健 σ（默认关）
        p["sky_norm_mode"] = SKY_MODE_ITEM.get(self.sky_mode_box.currentText(), "add")
        # v3.1.26：帧内减曲面阶数（引擎 sky_flat_order）—— 只在「带帧内」的档才有意义
        p["sky_flat_order"] = int(SKY_ORDER_ITEM.get(
            self.sky_ord_box.currentText(), 1) or 1)

        p["ref_mode"] = REF_ITEM.get(self.ref_box.currentText(), "best")
        p["ref_frame"] = self.ref_frame_edit.text().strip()
        if p["ref_mode"] == "manual" and not p["ref_frame"]:
            self._warn("参数错误", "参考帧选了「手动指定」，请填整批序号（如 37）或文件名片段。")
            return None

        seg = self.seg_box.currentText()
        if seg == SEG_OFF:
            p["segment_mode"] = "off"
            p["seg_index"] = 0
        else:
            # v3.0.51：只剩「只堆最大段 / 逐段全部输出」，段号一律由引擎自行决定
            p["seg_index"] = 0
            p["segment_mode"] = "largest"

        p["canvas_mode"] = CANVAS_ITEM.get(self.canvas_box.currentText(), "min")
        try:
            p["min_cover"] = max(1, int(float(self.mincover_edit.text())))
        except ValueError:
            self.mincover_edit.setText("1")
            p["min_cover"] = 1
        if seg == SEG_OFF:
            p["seg_min_frac"] = 0.0
        else:
            try:
                frac = float(self.segminf_box.currentText())
                if not (0.0 <= frac <= 0.95):
                    raise ValueError
                p["seg_min_frac"] = frac
            except ValueError:
                self._warn("参数错误", "段内交集门限需填 0~0.95 之间的数字（0 = 关闭该约束）。")
                return None

        if self.out_custom_sw.isChecked():
            d = self.out_dir_edit.text().strip()
            if not d:
                self._warn("输出目录为空", "勾了自定义输出目录但没填路径。")
                return None
            p["out_dir"] = d
        else:
            p["out_dir"] = ""

        p["save_fits"] = bool(self.save_fits_sw.isChecked())
        p["save_png"] = bool(self.save_png_sw.isChecked())
        p["save_report"] = bool(self.save_rep_sw.isChecked())
        p["parallel_level"] = PAR_ITEM.get(self.par_box.currentText(), "balanced")
        p["parallel_workers"] = self._par_workers_value()
        p["gpu_accel"] = GPU_ITEM.get(self.gpu_box.currentText(), "auto")
        # v3.1.59：堆栈对齐参数属全局设置（settings.json 的 stack 段，所有项目共用）
        # —— 旋转上限 / 星点数上限 / 残差场局部修正 / 对齐质量筛选 / 迭代精修。
        # 唯一读取口见 project_model.screen.align_settings()；本页不自己解析配置。
        _align = pm.align_settings()
        p["max_rot_deg"] = _align["max_rot_deg"]
        p["max_stars"] = _align["max_stars"]
        p["local_warp"] = _align["local_warp"]
        p["quality_filter"] = _align["quality_filter"]
        p["refine"] = _align["refine"]
        # v3.1.66：去马赛克质量 / 对齐重采样插值（星点发胖的真凶，见引擎 v1.31.5）
        p["demosaic_quality"] = _align["demosaic_quality"]
        p["warp_interp"] = _align["warp_interp"]
        # v3.1.26：天光档位（5 档）→ 引擎的两个开关。本页可以脱离项目直接收帧堆栈、
        # 拿不到筛选结论，故 auto 一律按回退档「只做组归一化 · 加性平移」执行
        # （= v3.1.25 前项目详情页的默认行为）。
        _sky_lv = SKY_LEVEL_ITEM.get(self.sky_level_box.currentText(), "auto")
        if _sky_lv == "auto":
            p["sky_norm"], p["sky_flat"] = True, False
            p["sky_norm_mode"] = "add"
        else:
            p["sky_norm"] = _sky_lv in ("group", "both")
            p["sky_flat"] = _sky_lv in ("flat", "both")
        # v3.1.24：内存预算档位属全局设置（本页只管并行档位 / GPU）；这里只取比例，
        # 预算 MB 仍交给引擎在开跑时按当前可用内存实时算。
        p["mem_budget_mb"] = 0
        p["mem_auto_frac"] = self._global_mem_frac()
        p["process_dir"] = self.proc_dir_edit.text().strip()
        p["clean_process"] = bool(self.clean_proc_sw.isChecked())
        if p["clean_process"]:
            p["save_report"] = False
        if not p["save_fits"] and not p["save_png"] and not p["save_report"]:
            if not self._ask("不写任何文件",
                             "三个输出都未勾选，堆栈结果将只显示在界面里、不落盘。\n是否继续？"):
                return None
        p.update(getattr(self, "_extra_params", None) or {})   # 自检用：追加/覆盖引擎参数
        return p
