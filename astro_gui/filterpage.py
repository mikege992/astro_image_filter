# -*- coding: utf-8 -*-
"""astro_gui.filterpage —— 识别 / 筛选页（FilterPageQt）。

（自原单文件 `astro_filter_gui_qt.py` 拆分而来；对外接口由包 `__init__` 再导出。）
"""
import csv
import json
import os
import sys
import time
import traceback

import astro_image_filter as af
from PySide6.QtCore import QTimer, Qt
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QFileDialog,
                               QHBoxLayout, QHeaderView, QMenu, QSplitter,
                               QTableWidgetItem, QVBoxLayout, QWidget)
from qfluentwidgets import (BodyLabel, CaptionLabel, CardWidget, CheckBox, ComboBox,
                            FluentIcon, InfoBar, InfoBarPosition, ProgressBar,
                            StrongBodyLabel, SwitchButton, TableWidget, isDarkTheme)
from qt_ui_kit import (Edit, Lbl, PBtn, accent_text_color, apply_splitter_style,
                       ask as ask_box, err as err_box, fmt_param_text,
                       info as info_box, install_wheel_relay,
                       make_scroll_area, make_scroll_theme_aware, warn as warn_box)

import applog
import ui_metrics as M

from ._optional import pm
from .config import _write_error_log
from .preview import PreviewWorker, PvView
from .styles import (BAD_ROW_TX, HEADERS, INT_PARAM_KEYS, PARAM_GROUPS, TABLE_COLS,
                     VerdictDelegate, WORKER_VALUES, ZEBRA_EVEN, ZEBRA_ODD,
                     _preset_key_of, col_widths, verdict_tint)
from .trash import TRASH_NAME, is_readonly, path_key, send_to_trash, trash_target_ok
from .workers import BatchWorker


class FilterPageQt(QWidget):
    """① 筛选识别页（Qt / Fluent 版，v3.0.0）。"""

    def __init__(self, app, parent=None):
        super().__init__(parent)
        self.app = app
        self.rows = []
        self.files = []
        self.running = False
        self.paused = False
        self.stop_requested = False
        self._workers = None
        self._reserved = 1
        self._t0 = None
        self._worker = None
        self._pv_worker = None
        self._runlog = None          # v3.0.70：本次筛选的运行流水（见 applog）
        self._preview_path = None
        self._preview_plain = None
        self._preview_marked = None
        self._preview_info = ""
        # v3.0.8：彩色预览（同一帧缓存黑白 / 彩色两份，切换不重读盘）
        self._preview_plain_c = None
        self._preview_marked_c = None
        self._preview_has_color = False
        self._color_mode = False     # False=黑白（默认，与历史行为一致）
        self._sort_col = None
        self._sort_rev = False
        self._test_limit = 0        # 自检用：>0 时只取前 N 个文件（正常使用恒为 0）
        self._param_groups = PARAM_GROUPS
        self.params_vars = {}
        self.judge_switches = {}
        self._group_rows = {}
        self._accent_labels = []    # v3.0.1：随主题取色的强调色标题
        # v3.0.77：识别页直接调用全局三档参数 —— 页面上的值 = 该档全局值 + 本页微调。
        self._screen_level = "balanced"   # 首次打开默认「适中」，之后记住上次选的
        self._screen_overlay = {}         # 只放「与该档全局值不同」的项（含 enable_*）
        self._row_by_key = {}             # 参数表键名 → (行控件, 标签)，画微调标记用
        self._specs = (dict((s[0], s) for s in pm.SCREEN_PARAM_SPECS)
                       if pm is not None else {})
        self._filling = False             # 回填期间置位：别让 textChanged 白刷标记
        self._build()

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
        thead.addWidget(Lbl(StrongBodyLabel, "识别结果（单击行预览 / 双击改判定）"))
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
        self.table.setItemDelegateForColumn(1, VerdictDelegate(self.table))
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
        tv.addWidget(self.table, 1)
        split.addWidget(table_card)

        # ================= 右栏：单帧预览 ================= #
        pv_card = CardWidget()
        pvv = QVBoxLayout(pv_card)
        pvv.setContentsMargins(*M.PAD_CARD)
        pvv.setSpacing(M.GAP_SM)
        ph = QHBoxLayout()
        ph.addWidget(Lbl(StrongBodyLabel, "单帧预览"))
        ph.addStretch(1)
        self.btn_zoom_out = PBtn("－ 缩小")
        self.btn_zoom_out.clicked.connect(lambda: self.zoom_preview(0.8))
        self.btn_zoom_in = PBtn("＋ 放大")
        self.btn_zoom_in.clicked.connect(lambda: self.zoom_preview(1.25))
        self.btn_fit = PBtn("适应窗口")
        self.btn_fit.clicked.connect(self.fit_preview)
        # v3.0.8：彩色 / 黑白显示切换（按钮文案＝当前模式，无彩色信息时置灰）
        ph.addWidget(Lbl(CaptionLabel, "色彩"), 0)
        self.btn_color = PBtn("黑白")
        self.btn_color.setEnabled(False)
        self.btn_color.clicked.connect(self.toggle_color_mode)
        ph.addWidget(self.btn_color, 0)
        self.marks_sw = SwitchButton()
        self.marks_sw.setOnText("显示标记")
        self.marks_sw.setOffText("显示标记")
        self.marks_sw.setChecked(True)
        self.marks_sw.checkedChanged.connect(lambda _b: self.toggle_marks())
        self.zoom_lb = Lbl(CaptionLabel, "100%")
        self.zoom_lb.setMinimumWidth(48)
        self.zoom_lb.setAlignment(Qt.AlignCenter)
        for w in (self.btn_zoom_out, self.btn_zoom_in, self.btn_fit, self.marks_sw,
                  self.zoom_lb):
            ph.addWidget(w, 0)
        pvv.addLayout(ph)
        self.view = PvView()
        self.view.setMinimumHeight(220)
        self.view.clear("点击左侧表格行，查看该帧星点检测结果")
        pvv.addWidget(self.view, 1)
        self.pv_info = Lbl(CaptionLabel, "")
        self.pv_info.setWordWrap(True)
        pvv.addWidget(self.pv_info)
        split.addWidget(pv_card)
        split.setSizes([420, 560, 620])

        self._splitter = split
        apply_splitter_style(self._splitter)   # v3.0.1：分栏手柄配色随主题
        self._relay = install_wheel_relay(self.scroll)

        # 运行中刷新统计条
        self._stat_timer = QTimer(self)
        self._stat_timer.setInterval(500)
        self._stat_timer.timeout.connect(self._tick_stat)

        self._sync_marks_state()

    # ---- 主题相关刷新（v3.0.1） ---- #
    def refresh_theme_colors(self):
        """主题切换后刷新页面内「随主题取色」的样式（强调色标题 / 分栏手柄 / 预览）。"""
        css = "color:%s;" % accent_text_color()
        for lb in getattr(self, "_accent_labels", []):
            try:
                lb.setStyleSheet(css)
            except Exception:
                pass
        apply_splitter_style(getattr(self, "_splitter", None))
        try:
            self.view.update()
        except Exception:
            pass

    def _card(self, parent, title):
        """参数卡容器：PAD_CARD 内边距 + ROW_GAP 行距。
        v3.0.29：行距取 ROW_GAP(4)，与行高 28 合起来节距 32 = 8×4；
        参数行数量最多（识别参数 30+ 行），节距对齐栅格的效果在这里最明显。
        """
        card = CardWidget()
        v = QVBoxLayout(card)
        v.setContentsMargins(*M.PAD_CARD)
        v.setSpacing(M.ROW_GAP)
        v.addWidget(Lbl(StrongBodyLabel, title))
        parent.addWidget(card)
        return v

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
        row2.addWidget(self.worker_box, 0)
        row2.addStretch(1)
        v.addLayout(row2)

        self.skip_stack_sw = SwitchButton()
        self.skip_stack_sw.setOnText("跳过堆栈成品（stack_ 前缀）")
        self.skip_stack_sw.setOffText("跳过堆栈成品（stack_ 前缀）")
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
                lbl.setMinimumWidth(150)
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
                    self._row_by_key[_preset_key_of(judge)] = (fr, lbl)
                if spec.get("pkey"):
                    self._row_by_key[spec["pkey"]] = (fr, lbl)
            if grp_name == "曝光与拉线":
                note = Lbl(CaptionLabel, "拉线形状比：1=正圆，>1 即拉线，数值越大要求拉线越明显")
                note.setWordWrap(True)
                v.addWidget(note)
        self._reload_from_level()
        self._apply_fold()
        self._sync_marks_state()

    # ---- v3.0.77：预设档位 + 微调 ---- #
    def _build_level_head(self, v):
        """识别参数卡顶部：「预设档位」下拉 + 微调摘要 + 还原 + 「一并存回全局」勾选。

        页面上的值 = 「该档全局值」+ 本页微调（三层里的后两层，合成见
        project_model.screen_params_merged）。选档即整片回填；手改过的行标签前带
        • 标记，点「还原为本档」清掉全部微调。改动**默认只作用于本次识别**，
        不碰全局；只有勾了下面那个复选框才会在开始识别时写回该档。
        """
        if pm is None:              # 数据层缺失：退回老行为（页面自己一套值）
            return
        row = QHBoxLayout()
        row.addWidget(Lbl(BodyLabel, "预设档位"))
        self.level_box = ComboBox()
        self.level_box.addItems([pm.SCREEN_LEVELS[k] for k in pm.SCREEN_LEVELS])
        self.level_box.setMinimumWidth(96)
        self.level_box.currentIndexChanged.connect(lambda _i: self._on_level_changed())
        row.addWidget(self.level_box, 0)
        self.btn_restore = PBtn("还原为本档")
        self.btn_restore.setToolTip("清掉本页的全部微调，参数回到该档的全局值")
        self.btn_restore.clicked.connect(self._restore_level)
        row.addWidget(self.btn_restore, 0)
        self.level_note = Lbl(CaptionLabel, "")
        row.addWidget(self.level_note, 1)
        v.addLayout(row)

        self.wb_sw = CheckBox("开始识别时，把本次微调一并保存到全局该档")
        self.wb_sw.setToolTip(
            "默认不勾：微调只作用于本次识别，全局参数与「一键执行」都不受影响。\n"
            "勾选后，开始识别时会把带 • 的项写进全局设置里对应的那一档 ——\n"
            "⚠️ 所有选用该档的项目（含一键执行）都会跟着变。")
        self.wb_sw.setChecked(False)
        self.wb_sw.setEnabled(False)
        v.addWidget(self.wb_sw)
        self._sync_level_widgets()

    def _sync_level_widgets(self):
        """下拉框的位置同步到当前档位（blockSignals，避免触发 _on_level_changed）。"""
        box = getattr(self, "level_box", None)
        if box is None or pm is None:
            return
        keys = list(pm.SCREEN_LEVELS)
        idx = keys.index(self._screen_level) if self._screen_level in keys else 0
        if box.currentIndex() != idx:
            box.blockSignals(True)
            box.setCurrentIndex(idx)
            box.blockSignals(False)

    def _level_key_now(self):
        """下拉框当前文本 → 档位键名。"""
        box = getattr(self, "level_box", None)
        if box is None or pm is None:
            return self._screen_level
        txt = box.currentText()
        for k, name in pm.SCREEN_LEVELS.items():
            if name == txt:
                return k
        return "balanced"

    def _on_level_changed(self):
        """换档：以该档全局值整片回填，并**清空微调**（微调是相对某一档的偏移）。"""
        if pm is None:
            return
        new = self._level_key_now()
        if new == self._screen_level:
            return
        n = len(self._collect_overlay()[0])
        if n and not self._ask(
                "切换预设档位",
                "本页有 %d 项微调，切换档位会清空它们（那些格子会被新档的全局值\n"
                "覆盖）。是否继续？" % n):
            self._sync_level_widgets()          # 用户取消：下拉弹回原档
            return
        self._screen_level = new
        self._screen_overlay = {}
        self._reload_from_level()
        self._save_config()
        self.status_lb.setText("已切到「%s」档" % pm.SCREEN_LEVELS[new])

    def _reload_from_level(self):
        """用「当前档全局值 + 已有微调」整片回填界面。

        回填后立刻把微调重新叠上去——否则切档或重载回来微调就丢了。
        """
        if pm is None:
            return
        merged = pm.screen_params_merged(self._screen_level, self._screen_overlay)
        self._filling = True              # 回填期间别让 textChanged 触发标记刷新
        try:
            for key, w in self.params_vars.items():
                spec = self._specs.get(key)
                w.setText(fmt_param_text(merged.get(key),
                                        spec[2] if spec else "float"))
            for judge, sw in self.judge_switches.items():
                sw.setChecked(bool(merged.get(_preset_key_of(judge), True)))
        finally:
            self._filling = False
        self._sync_level_widgets()
        self._apply_fold()
        self._refresh_overlay_marks()

    def _on_param_edited(self):
        """数值格被改动：刷新微调标记与摘要（回填过程中跳过，免得白刷二十多行）。"""
        if self._filling or pm is None:
            return
        self._refresh_overlay_marks()

    def _on_judge_toggled(self):
        """判据开关被拨动：先按开关折叠参数行，再刷新微调标记。"""
        self._apply_fold()
        self._on_param_edited()

    def _collect_overlay(self):
        """界面值与「该档全局值」逐项比对，返回 (微调字典, 非法的键列表)。

        既是取本次运行参数的入口（get_params 用），也是「哪些行算微调」的判定。
        留空：只有参数表登记过允许留空的项（FWHM 上限 / 拉线占比上限）留空 = None
        （＝不判），其余项留空或非法一律进 bad。
        """
        base = pm.screen_params(self._screen_level)
        overlay = {}
        bad = []
        for key, w in self.params_vars.items():
            txt = w.text().strip()
            if not txt and key in pm.SCREEN_BLANK_KEYS:
                val = None
            else:
                try:
                    val = float(txt)
                except ValueError:
                    bad.append(key)
                    continue
            if base.get(key) != val:            # 50 == 50.0，不会误判成微调
                overlay[key] = val
        for judge, sw in self.judge_switches.items():
            key = _preset_key_of(judge)
            if key not in pm.SCREEN_PARAM_KEYS:
                continue
            val = bool(sw.isChecked())
            if bool(base.get(key)) != val:
                overlay[key] = val
        return overlay, bad

    def _overlay_ui_keys(self):
        """界面上当前算「微调」的键集合（不看合法性，纯标记用）。"""
        base = pm.screen_params(self._screen_level)
        keys = set()
        for key, w in self.params_vars.items():
            txt = w.text().strip()
            try:
                val = None if (not txt and key in pm.SCREEN_BLANK_KEYS) else float(txt)
            except ValueError:
                continue
            if base.get(key) != val:
                keys.add(key)
        for judge, sw in self.judge_switches.items():
            key = _preset_key_of(judge)
            if key in pm.SCREEN_PARAM_KEYS and bool(base.get(key)) != bool(sw.isChecked()):
                keys.add(key)
        return keys

    def _refresh_overlay_marks(self):
        """给微调过的行加 • 标记 + 悬停说明，并刷新顶部摘要与勾选框可用性。"""
        if pm is None:
            return
        base = pm.screen_params(self._screen_level)
        tweaked = self._overlay_ui_keys()
        for key, (_fr, lbl) in self._row_by_key.items():
            txt = lbl.text().lstrip("• ").strip()
            if key in tweaked:
                lbl.setText("• " + txt)
                spec = self._specs.get(key)
                lbl.setToolTip("已微调：本档全局值为 %s"
                               % (fmt_param_text(base.get(key),
                                                 spec[2] if spec else "float") or "不判"))
            else:
                lbl.setText(txt)
                lbl.setToolTip("")
        n = len(tweaked)
        name = pm.SCREEN_LEVELS.get(self._screen_level, self._screen_level)
        self.level_note.setText("已微调 %d 项（只影响本次识别）" % n if n
                                else "与「%s」档一致" % name)
        wb = getattr(self, "wb_sw", None)
        if wb is not None:
            wb.setEnabled(n > 0 and not self.running)

    def _restore_level(self):
        """还原为本档：清掉全部微调，参数回到该档的全局值。"""
        if pm is None:
            return
        name = pm.SCREEN_LEVELS.get(self._screen_level, self._screen_level)
        n = len(self._overlay_ui_keys())
        if not n:
            self.status_lb.setText("本页与「%s」档一致，无需还原" % name)
            return
        if not self._ask("还原为本档",
                         "将把 %d 项微调清除，全部参数回到「%s」档的全局值，\n"
                         "是否继续？" % (n, name)):
            return
        self._screen_overlay = {}
        self._reload_from_level()
        self._save_config()
        self.status_lb.setText("已还原为「%s」档" % name)

    def _maybe_write_back_overlay(self, overlay):
        """勾了「一并保存到全局」才把微调写回该档；返回 True 表示确实写回了。

        默认不勾：微调只作用于本次运行，全局参数与「一键执行」都不受影响。
        写回成功后就地清空微调并重刷界面（那些项现在与全局值一致，• 标记随之消失）。
        """
        wb = getattr(self, "wb_sw", None)
        if pm is None or not overlay or wb is None or not wb.isChecked():
            return False
        ok, msg = pm.merge_screen_overlay_into_preset(self._screen_level, overlay)
        cls = InfoBar.success if ok else InfoBar.warning
        try:
            cls("已写入全局参数" if ok else "未写入全局参数", msg,
                duration=4200, position=InfoBarPosition.TOP, parent=self)
        except Exception:
            pass
        if ok:
            self._screen_overlay = {}
            self._reload_from_level()
        return ok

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

    def _sync_marks_state(self):
        """标记开关联动：控件尚未构建时安全跳过"""
        sw = getattr(self, "marks_sw", None)
        if sw is None:
            return
        on = bool(sw.isChecked())
        for name in ("btn_zoom_out", "btn_zoom_in", "btn_fit"):
            w = getattr(self, name, None)
            if w is not None:
                w.setEnabled(True)
        if getattr(self, "_pv_source", None) is not None:
            self.pv_info.setText("星点标记：%s" % ("开" if on else "关"))

    # ------------------------------------------------------------------ #
    # 交互：输入 / 浏览
    # ------------------------------------------------------------------ #
    def on_input_changed(self):
        path = self.input_edit.text().strip()
        if path and os.path.exists(path):
            self.status_lb.setText("输入：%s" % path)

    def input_path(self):
        return self.input_edit.text().strip()

    def browse_input(self):
        start = self.input_path() or ""
        path = QFileDialog.getExistingDirectory(self, "选择亮场目录", start)
        if not path:
            path, _f = QFileDialog.getOpenFileName(
                self, "或选择单张图片", start,
                "天文图像 (*.fit *.fits *.fts *.tif *.tiff *.png *.jpg *.cr2 *.nef "
                "*.arw *.dng);;所有文件 (*.*)")
        if path:
            self.input_edit.setText(path)

    # ------------------------------------------------------------------ #
    # 参数读取
    # ------------------------------------------------------------------ #
    def get_params(self):
        """取本次识别的引擎参数：**全局该档 + 本页微调**，交给数据层合成。

        v3.0.77：本页不再自己拼参数字典 —— 合成链与「一键执行」是同一条
        （project_model.filter_params_for_screen），所以「手动页按某一档跑」与
        「一键执行同一档」口径必然一致。非法数字仍旧弹窗并返回 None（Tk 版口径）。
        留空：只有参数表登记允许留空的项（FWHM 上限 / 拉线占比上限）留空＝不判。
        """
        if pm is None:              # 数据层缺失：退回老行为（只送界面上那几项）
            params = {}
            bad = []
            for key, w in self.params_vars.items():
                try:
                    params[key] = float(w.text().strip())
                except ValueError:
                    bad.append(key)
            if bad:
                self._err("参数错误", "以下参数不是有效数字：\n" + "\n".join(bad))
                return None
            for key in ("min_stars", "min_star_area", "max_star_area"):
                params[key] = int(params[key])
            for key, sw in self.judge_switches.items():
                params["enable_" + key] = bool(sw.isChecked())
            return params
        overlay, bad = self._collect_overlay()
        if bad:
            detail = "\n".join(
                "%s（%s）" % (self._specs[k][1] if k in self._specs else k, k)
                for k in bad)
            self._err("参数错误", "以下参数不是有效数字：\n" + detail)
            return None
        return pm.filter_params_for_screen(self._screen_level, overlay)

    def collect_files(self, quiet=False):
        inp = self.input_path()
        if not inp:
            if not quiet:
                self._warn("提示", "请先选择输入目录或文件")
            return None
        if not os.path.exists(inp):
            if not quiet:
                self._err("错误", "输入路径不存在: %s" % inp)
            return None
        files = af.collect_files(inp, af.SUPPORTED_EXTS)
        if self.skip_stack_sw.isChecked():
            files = [f for f in files
                     if not os.path.basename(f).upper().startswith("STACK_")]
        if self._test_limit > 0:          # 自检用（正常使用恒为 0）
            files = files[:self._test_limit]
        if not files:
            if not quiet:
                self._warn("提示", "未找到支持的图像文件")
            return None
        return files

    # ------------------------------------------------------------------ #
    # 开始 / 暂停 / 停止识别
    # ------------------------------------------------------------------ #
    def start_batch(self):
        if self.running:
            return
        params = self.get_params()
        if params is None:
            return
        files = self.collect_files()
        if files is None:
            return

        self.files = files
        self.rows = []
        # v3.0.77：本页的值 = 全局该档 + 微调。只有勾了「一并保存到全局」才把微调
        # 写回该档；默认不写回 —— 识别页里的临时实验不该悄悄改变一键执行的结果
        # （一键执行按项目选的档位取值，与这里无关）。
        overlay, _unused = (self._collect_overlay() if pm is not None else ({}, []))
        self._maybe_write_back_overlay(overlay)
        self._save_config()             # 开始识别即落盘，防止异常退出丢失参数
        self.table.setRowCount(0)
        self._preview_plain = None
        self._preview_marked = None
        self._preview_path = None
        self._preview_info = ""
        self._clear_color_cache()
        self.view.clear("识别中…点击表格行查看该帧星点检测结果")
        self.pv_info.setText("")
        self.progress.setRange(0, max(1, len(files)))
        self.progress.setValue(0)
        self._t0 = time.time()
        self.stat_lb.setText("进度 0/%d ｜ 已用 0.0s ｜ 单帧均 - ｜ 预计剩余 -" % len(files))

        sel = self.worker_box.currentText()
        if sel == "自动":
            self._workers = None
            self._reserved = 1          # GUI 预留 1 核
        else:
            self._workers = max(1, int(sel))
            self._reserved = 0
        mode_txt = ("自动" if self._workers is None else
                    ("%d 进程" % self._workers if self._workers > 1 else "串行"))

        self.btn_run.setEnabled(False)
        self.btn_pause.setEnabled(True)
        self.btn_pause.setText("暂停识别")
        self.btn_stop.setEnabled(True)
        self._fire_pipeline("filter", "running")   # v3.0.22：状态条点亮筛选段
        self.worker_box.setEnabled(False)
        self.btn_export.setEnabled(False)
        self.running = True
        self.paused = False
        self.stop_requested = False
        self.status_lb.setText("识别 %d 个文件...（处理模式：%s）" % (len(files), mode_txt))
        self._stat_timer.start()

        # v3.0.70：本次筛选的运行流水。本页的 worker 不发逐行日志（只回填表格行），
        # 所以这里记的是「参数 + 起止 + 结果」三段 —— 足够回答「当时怎么设的、
        # 跑完什么结果」，格式与留存一律交给 applog。
        try:
            # v3.0.81：落点改「输入目录\\process_files」（过程文件子目录，与项目
            # 口径一致），不再直接散在输入目录里；输入目录算不出来才退回老口径。
            _in = self.input_path()
            _proc = os.path.join(_in, "process_files") if _in else ""
            self._runlog = applog.open_run(
                _proc or applog.run_dir_of(_in), "筛选",
                head=["输入：%s" % self.input_path(),
                      "文件数：%d" % len(files),
                      "预设档位：%s" % (pm.SCREEN_LEVELS.get(self._screen_level, "-")
                                     if pm is not None else "（数据层不可用）"),
                      "本页微调：%s" % json.dumps(overlay, ensure_ascii=False,
                                                sort_keys=True, default=str)])
            if self._runlog:
                self._runlog.write("[筛选参数] %s" % json.dumps(
                    params, ensure_ascii=False, sort_keys=True, default=str))
        except Exception:
            self._runlog = None

        self._worker = BatchWorker(files, params, self._workers, self._reserved,
                                   lambda: self.stop_requested, lambda: self.paused, self)
        self._worker.sig_row.connect(self.on_row)
        self._worker.sig_done.connect(self._on_batch_done)
        self._worker.sig_error.connect(self._on_batch_error)
        self._worker.start()

    def toggle_pause(self):
        if not self.running:
            return
        self.paused = not self.paused
        self.btn_pause.setText("继续识别" if self.paused else "暂停识别")
        if self.paused:
            self.status_lb.setText("已暂停：%d/%d" % (len(self.rows), len(self.files)))
        else:
            self.status_lb.setText("继续识别...")

    def request_stop(self):
        if not self.running:
            return
        self.stop_requested = True
        self.btn_stop.setEnabled(False)
        self.btn_pause.setEnabled(False)
        self.status_lb.setText("正在停止...")

    # ---- 行回填（主线程） ---- #
    def on_row(self, idx, row, total):
        self.rows.append(row)
        self._append_table_row(row)
        n_ok = sum(1 for r in self.rows if r.get("verdict") == "OK")
        n_bad = sum(1 for r in self.rows if r.get("verdict") == "BAD")
        n_err = sum(1 for r in self.rows if r.get("verdict") == "ERROR")
        t = total or len(self.files)
        self.status_lb.setText("处理中 %d/%d | OK:%d BAD:%d 错误:%d"
                               % (idx, t, n_ok, n_bad, n_err))
        self.progress.setRange(0, max(1, t))
        self.progress.setValue(idx)

    def _on_batch_error(self, msg, tb):
        self._write_error_log_note(msg, tb)
        # v3.0.70：筛选崩了也要给流水一个结论（applog.finish 容忍重复收尾）
        applog.finish(self._runlog, ok=False, msg=msg)
        self._runlog = None

    def _write_error_log_note(self, msg, tb):
        # v3.0.70：转发给 applog（含已格式化好的 traceback 文本）
        applog.error("批量分析失败：%s\n%s" % (msg, tb))

    def _fire_pipeline(self, key, state):
        """v3.0.22：向主窗口状态条上报执行事件（hook 由 MainWindow 注入）。

        与 _worker_done_hook 同一惯例：页面不知道主窗口存在，getattr 判断，
        主窗口缺席（离屏自检直接构造页面）时静默跳过。
        """
        hook = getattr(self, "_pipeline_hook", None)
        if callable(hook):
            try:
                hook(key, state)
            except Exception:
                pass

    def _on_batch_done(self, n_ok, n_bad, n_err, total, stopped, workers):
        # v3.0.70：收尾运行流水（applog 容忍重复收尾：worker 崩溃时 error 先到，
        # 这里再调一次是空操作）
        applog.finish(self._runlog, ok=not stopped,
                      msg="OK %d / BAD %d / 错误 %d，共 %d 个文件%s"
                          % (n_ok, n_bad, n_err, total or len(self.files),
                             "（用户中止）" if stopped else ""))
        self._runlog = None
        self._fire_pipeline("filter", "done")   # v3.0.22：筛选段完成（中止也算收尾）
        self.running = False
        self.paused = False
        self.stop_requested = False
        self._stat_timer.stop()
        self.btn_run.setEnabled(True)
        self.btn_pause.setEnabled(False)
        self.btn_pause.setText("暂停识别")
        self.btn_stop.setEnabled(False)
        self.worker_box.setEnabled(True)
        self.btn_export.setEnabled(bool(self.rows))
        if n_err and n_ok == 0 and not self.rows:
            self._err("识别失败", "批量分析发生异常，详见用户目录下 error.log")
        if workers <= 0:
            mode = ""
        elif workers > 1:
            mode = "（%d 进程）" % workers
        else:
            mode = "（串行）"
        account = self._account_text()
        done = len(self.rows) if stopped else (total or len(self.files))
        if stopped:
            self.status_lb.setText("已停止%s：处理 %d | OK %d | BAD %d | 错误 %d%s"
                                   % (mode, done, n_ok, n_bad, n_err, account))
            self.stat_lb.setText("已停止 ｜ 已处理 %d 帧%s" % (len(self.rows), account))
        else:
            self.status_lb.setText("完成%s：共 %d | OK %d | BAD %d | 错误 %d%s"
                                   % (mode, done, n_ok, n_bad, n_err, account))
            self.stat_lb.setText("进度 %d/%d ｜ 已结束%s" % (len(self.rows),
                                                            len(self.rows), account))
        self.progress.setValue(len(self.rows))
        hook = getattr(self, "_worker_done_hook", None)
        if callable(hook):
            try:
                hook(n_ok, n_bad, n_err, total, stopped, workers)
            except Exception:
                traceback.print_exc()
        # v3.0.7：识别结果一变就同步刷新②页「可用帧」与帧列表——
        # 这样即便用户此刻正停在②页（识别在后台跑），数字也会跟着更新。
        sp = getattr(getattr(self, "app", None), "stack_page", None)
        if sp is not None:
            fn = getattr(sp, "refresh_source_info", None)
            if callable(fn):
                try:
                    fn()
                except Exception:
                    pass

    # ------------------------------------------------------------------ #
    # 统计
    # ------------------------------------------------------------------ #
    @staticmethod
    def _fmt_dur(sec):
        sec = max(0.0, float(sec))
        if sec < 60:
            return "%.0fs" % sec
        m, s = divmod(int(round(sec)), 60)
        if m < 60:
            return "%d分%02ds" % (m, s)
        h, m = divmod(m, 60)
        return "%d时%02d分" % (h, m)

    def _tick_stat(self):
        if not self.running or not self._t0:
            return
        i = len(self.rows)
        total = len(self.files)
        elapsed = time.time() - self._t0
        per = elapsed / i if i else 0.0
        eta = max(0.0, (total - i) * per)
        self.stat_lb.setText("进度 %d/%d ｜ 已用 %.1fs ｜ 单帧均 %.2fs ｜ 预计剩余 %s"
                             % (i, total, elapsed, per, self._fmt_dur(eta)))

    def _account_text(self):
        rows = self.rows
        done = len(rows)
        wall = (time.time() - self._t0) if self._t0 else 0.0
        cpu_sum = sum(float(r.get("elapsed") or 0.0) for r in rows)
        txt = " ｜ 总用时 %.1fs" % wall
        if done:
            txt += " ｜ 单帧均 %.2fs" % (wall / done)
        if done and cpu_sum > 0:
            txt += " ｜ 等效串行均 %.2fs" % (cpu_sum / done)
            if wall > 0 and cpu_sum / wall >= 1.05:
                txt += " ｜ 加速 %.1fx" % (cpu_sum / wall)
        return txt

    # ------------------------------------------------------------------ #
    # 表格
    # ------------------------------------------------------------------ #
    def _row_values(self, row):
        trail_on = row.get("trail_on", True)
        sat_txt = ("是" if row.get("satellite") else "否") if trail_on else "-"
        plane_txt = ("是" if row.get("airplane") else "否") if trail_on else "-"
        return (os.path.basename(row.get("path", "")), row.get("verdict", ""),
                row.get("n_stars", 0), row.get("mean_fwhm", 0.0),
                row.get("n_elongated", 0), "%.4f" % (float(row.get("sat_ratio", 0.0)) * 100),
                sat_txt, plane_txt, "%.4f" % float(row.get("sky_bg", 0.0)),
                row.get("issues", ""))

    @staticmethod
    def _tint(kind):
        """判定 → (徽章底色, 文字色, 描边色)。v3.0.9 起统一走 verdict_tint。

        旧口径是「判定格整格铺底」，底色沿用 Tk 版深蓝色板，与 Fluent 深灰界面
        不同系，且 BAD / OK 的突出程度几乎一样（对比度 1.13 vs 1.14）。现在只有
        BAD 会拿到实心底色，OK / ERROR 只描边。
        """
        return verdict_tint(kind)

    def _zebra(self, idx):
        """斑马纹。v3.0.9：改为中性深灰，去掉旧 Tk 版的深蓝调（#13233c）。"""
        dark = isDarkTheme()
        pair = ZEBRA_ODD if idx % 2 == 0 else ZEBRA_EVEN
        return QColor(pair[0] if dark else pair[1])

    def _append_table_row(self, row):
        idx = self.table.rowCount()
        self.table.insertRow(idx)
        self._fill_row(idx, row)

    def _fill_row(self, idx, row):
        verdict = str(row.get("verdict") or "").strip().upper()
        zebra = self._zebra(idx)
        is_bad = verdict == "BAD"
        for c, txt in enumerate(self._row_values(row)):
            it = self.table.item(idx, c)
            if it is None:
                it = QTableWidgetItem()
                self.table.setItem(idx, c, it)
            it.setText(str(txt))
            it.setTextAlignment(Qt.AlignCenter if c not in (0, 9)
                                else (Qt.AlignLeft | Qt.AlignVCenter))
            # v3.0.9：所有列统一中性行底；判定格的徽章交给 VerdictDelegate 绘制，
            # 这里不再给判定格铺底色，避免与徽章叠色
            it.setBackground(zebra)
            # BAD 行的文件名同步转淡红，横向扫视时能一眼定位废帧；
            # 其余行清空自定义前景色，回退到主题默认文字色（防止复用 item 时残留）
            if is_bad and c == 0:
                it.setForeground(QBrush(QColor(BAD_ROW_TX)))
            else:
                it.setForeground(QBrush())
        self._mark_ref_row()

    def refresh_table(self):
        self.table.setRowCount(0)
        for idx, row in enumerate(self.rows):
            self._append_table_row(row)

    def _on_header_clicked(self, col_idx):
        if col_idx < 0 or col_idx >= len(TABLE_COLS):
            return
        col = TABLE_COLS[col_idx]
        if self._sort_col == col:
            self._sort_rev = not self._sort_rev
        else:
            self._sort_col = col
            self._sort_rev = False
        self.rows.sort(key=self._sort_key(col), reverse=self._sort_rev)
        for i, c in enumerate(TABLE_COLS):
            suffix = ""
            if c == self._sort_col:
                suffix = " ▼" if self._sort_rev else " ▲"
            self.table.horizontalHeaderItem(i).setText(HEADERS[c] + suffix)
        self.refresh_table()

    def _sort_key(self, col):
        if col == "file":
            return lambda r: os.path.basename(r.get("path", "")).lower()
        if col == "verdict":
            order = {"OK": 0, "BAD": 1, "ERROR": 2}
            return lambda r: order.get(r.get("verdict"), 9)
        if col == "n_stars":
            return lambda r: r.get("n_stars", 0)
        if col == "fwhm":
            return lambda r: r.get("mean_fwhm", 0.0)
        if col == "elong":
            return lambda r: r.get("n_elongated", 0)
        if col == "sat":
            return lambda r: float(r.get("sat_ratio", 0.0)) * 100
        if col == "satellite":
            return lambda r: 0 if r.get("satellite") else 1
        if col == "airplane":
            return lambda r: 0 if r.get("airplane") else 1
        if col == "sky":
            return lambda r: float(r.get("sky_bg", 0.0))
        return lambda r: str(r.get("issues", ""))

    def _mark_ref_row(self):
        pass

    # ------------------------------------------------------------------ #
    # 双击改判定
    # ------------------------------------------------------------------ #
    def on_double_click(self):
        rows = self.table.selectionModel().selectedRows()
        if not rows:
            return
        idx = rows[0].row()
        if idx >= len(self.rows):
            return
        row = self.rows[idx]
        if row.get("verdict") == "ERROR":
            self._warn("无法修改", "该帧分析失败（ERROR），无法手动标记 OK/BAD。")
            return
        old = row.get("verdict")
        row["verdict"] = "BAD" if old == "OK" else "OK"
        self._fill_row(idx, row)
        n_ok = sum(1 for r in self.rows if r.get("verdict") == "OK")
        n_bad = sum(1 for r in self.rows if r.get("verdict") == "BAD")
        n_err = sum(1 for r in self.rows if r.get("verdict") == "ERROR")
        self.status_lb.setText("OK:%d BAD:%d 错误:%d 共 %d（双击行可手动切换）"
                               % (n_ok, n_bad, n_err, len(self.rows)))
        if self._preview_path and path_key(self._preview_path) == path_key(row.get("path", "")):
            self._preview_info = self._preview_info.replace(
                "判定=" + old, "判定=" + row["verdict"], 1)
            self.pv_info.setText(self._preview_info)

    # ------------------------------------------------------------------ #
    # 删除（跨平台：回收站 / 废纸篓）
    # ------------------------------------------------------------------ #
    def _show_table_menu(self, pos):
        rows = self.table.selectionModel().selectedRows()
        if not rows:
            return
        self._menu.exec(self.table.viewport().mapToGlobal(pos))

    def delete_selected_images(self):
        rows = self.table.selectionModel().selectedRows()
        if not rows:
            return
        idxs = sorted({r.row() for r in rows}, reverse=True)
        sel_rows = [self.rows[i] for i in idxs if 0 <= i < len(self.rows)]
        paths = [r.get("path") for r in sel_rows if r.get("path")]
        if not paths:
            return
        names = "\n".join(os.path.basename(p) for p in paths[:5])
        if len(paths) > 5:
            names += "\n... 等共 %d 张" % len(paths)

        readonly = [p for p in paths if is_readonly(p)]
        norecycle = []
        for p in paths:
            ok_pos, why_pos = trash_target_ok(p)
            if not ok_pos:
                norecycle.append((p, why_pos))
        tip = ""
        if readonly:
            tip += ("\n\n注意：其中 %d 张为只读文件（本工具不会自动修改文件属性，"
                    "若失败请先去除只读）。" % len(readonly))

        if not self._ask("删除确认",
                         "确定删除选中的 %d 张图片并移入%s？\n%s%s"
                         % (len(paths), TRASH_NAME, names, tip)):
            return

        if norecycle:
            detail = "\n".join("- %s（%s）" % (os.path.basename(p), why)
                               for p, why in norecycle[:8])
            if len(norecycle) > 8:
                detail += "\n... 等共 %d 张" % len(norecycle)
            if not self._ask("该位置没有%s，将永久删除" % TRASH_NAME,
                             "以下 %d 张位于没有%s的位置，删除后无法还原（永久删除）：\n%s\n\n"
                             "仍要继续吗？" % (len(norecycle), TRASH_NAME, detail)):
                return

        QApplication.setOverrideCursor(Qt.WaitCursor)
        self.status_lb.setText("正在删除 %d 张图片…" % len(paths))
        QApplication.processEvents()
        removed_keys = set()
        failed = []
        missing = []
        try:
            for p in paths:
                try:
                    if not os.path.lexists(p):
                        missing.append(p)
                        removed_keys.add(path_key(p))
                        continue
                    ok_one, why = send_to_trash(p)
                except Exception as e:
                    _write_error_log("删除失败", sys.exc_info())
                    ok_one, why = False, "未知异常：%s" % e
                if ok_one:
                    removed_keys.add(path_key(p))
                else:
                    failed.append((p, why))
        finally:
            QApplication.restoreOverrideCursor()

        sel_keys = {path_key(p) for p in paths}
        keep = []
        for r in self.rows:
            k = path_key(r.get("path", ""))
            if k in sel_keys and (k in removed_keys or not os.path.lexists(r.get("path", ""))):
                continue
            keep.append(r)
        self.rows = keep
        self.refresh_table()
        self.btn_export.setEnabled(bool(self.rows))

        if self._preview_path is not None and path_key(self._preview_path) in removed_keys:
            self._preview_plain = None
            self._preview_marked = None
            self._preview_path = None
            self._preview_info = ""
            self._clear_color_cache()
            self.view.clear("已删除该帧，请点击其它行预览")
            self.pv_info.setText("")

        n_done = len(removed_keys)
        self.status_lb.setText("已删除 %d 张（移入%s），剩余 %d 张"
                               % (n_done, TRASH_NAME, len(self.rows)))

        if failed:
            detail = "\n".join("- %s：%s" % (os.path.basename(p), why)
                               for p, why in failed[:10])
            if len(failed) > 10:
                detail += "\n... 其余 %d 张：%s" % (len(failed) - 10, failed[10][1])
            extra = ""
            if missing:
                extra = "\n另有 %d 张在删除前已不在磁盘上，已按删除处理。" % len(missing)
            head = (("已移入%s %d 张，%d 张失败：" % (TRASH_NAME, n_done, len(failed))
                     if n_done else "%d 张全部删除失败：" % len(failed)))
            if n_done:
                self._warn("部分删除失败", head + "\n" + detail + extra)
            else:
                self._err("删除失败", head + "\n" + detail + extra)
        elif missing:
            self._warn("删除完成", "已删除 %d 张；另有 %d 张在删除前已不在磁盘上。"
                        % (n_done, len(missing)))

    # ------------------------------------------------------------------ #
    # 导出 CSV
    # ------------------------------------------------------------------ #
    def export_csv(self):
        if not self.rows:
            self._warn("导出 CSV", "当前没有可导出的识别结果。")
            return
        default = os.path.join(
            os.path.dirname(self.input_path()) if os.path.isfile(self.input_path())
            else (self.input_path() or os.path.expanduser("~")),
            "AstroImageFilter_识别结果.csv")
        path, _f = QFileDialog.getSaveFileName(self, "导出识别结果 CSV", default,
                                               "CSV 文件 (*.csv)")
        if not path:
            return
        if not path.lower().endswith(".csv"):
            path += ".csv"
        try:
            with open(path, "w", newline="", encoding="utf-8-sig") as f:
                w = csv.writer(f)
                w.writerow(["文件", "完整路径", "判定", "星点数", "平均FWHM",
                            "中位FWHM", "拉线数", "过曝%", "卫星", "飞机", "天光",
                            "耗时s", "原因"])
                for r in self.rows:
                    trail_on = r.get("trail_on", True)
                    w.writerow([
                        os.path.basename(r.get("path", "")), r.get("path", ""),
                        r.get("verdict", ""), r.get("n_stars", 0),
                        "%.3f" % float(r.get("mean_fwhm", 0.0)),
                        "%.3f" % float(r.get("median_fwhm", 0.0)),
                        r.get("n_elongated", 0),
                        "%.4f" % (float(r.get("sat_ratio", 0.0)) * 100),
                        (("是" if r.get("satellite") else "否") if trail_on else "-"),
                        (("是" if r.get("airplane") else "否") if trail_on else "-"),
                        "%.4f" % float(r.get("sky_bg", 0.0)),
                        "%.2f" % float(r.get("elapsed") or 0.0),
                        r.get("issues", "")])
            self.status_lb.setText("已导出 %d 行到 %s" % (len(self.rows), path))
            self._info("导出完成", "已导出 %d 行识别结果：\n%s" % (len(self.rows), path))
        except Exception as e:
            _write_error_log("导出 CSV 失败", sys.exc_info())
            self._err("导出失败", "写入失败：%s: %s" % (type(e).__name__, e))

    # ------------------------------------------------------------------ #
    # 预览
    # ------------------------------------------------------------------ #
    def on_select(self):
        sel = self.table.selectionModel().selectedRows()
        if not sel:
            return
        idx = sel[0].row()
        if idx >= len(self.rows):
            return
        row = self.rows[idx]
        if not row.get("path"):
            return
        try:
            params = self.get_params()
        except Exception:
            params = None
        self.pv_info.setText("正在渲染 %s …" % os.path.basename(row.get("path", "")))
        self._pv_worker = PreviewWorker(row, params, self.marks_sw.isChecked(), self)
        self._pv_worker.sig_ok.connect(self._on_preview_ok)
        self._pv_worker.sig_fail.connect(self._on_preview_fail)
        self._pv_worker.start()

    def _on_preview_ok(self, plain_mono, marked_mono, plain_color, marked_color,
                       info, path, _note):
        self._preview_plain = plain_mono
        self._preview_marked = marked_mono
        # v3.0.8：彩色份（本帧无彩色信息时为 None，届时按钮自动退回黑白）
        self._preview_plain_c = plain_color
        self._preview_marked_c = marked_color
        self._preview_has_color = plain_color is not None
        self._preview_path = path
        self._preview_info = info
        self.pv_info.setText(info)
        self._sync_color_btn()
        if self._color_mode and not self._preview_has_color:
            self._color_mode = False        # 该帧无彩色，退回黑白并同步按钮文案
        self._render_preview_now(reset=True)

    def _on_preview_fail(self, msg, path):
        self.pv_info.setText(msg)
        self.view.clear("%s\n%s" % (os.path.basename(path or ""), msg))

    def _render_preview_now(self, reset=False):
        pil = self._cur_preview()
        if pil is None:
            return
        if reset:
            self.view.clear()
        self.view.set_pil(pil, reset_view=reset)
        # v3.0.75：`zoom` 是 PvView 的**只读属性**（@property），此前多写了一对
        # 括号当成方法调用 → `'float' object is not callable`，预览一渲染就抛异常。
        self.zoom_lb.setText("%d%%" % int(round(self.view.zoom * 100)))

    def _cur_preview(self):
        """按「标记开关 + 彩色/黑白」取当前应显示的 PIL。"""
        marked = self.marks_sw.isChecked()
        if self._color_mode and getattr(self, "_preview_has_color", False):
            return (self._preview_marked_c if marked else self._preview_plain_c)
        return (self._preview_marked if marked else self._preview_plain)

    def _clear_color_cache(self):
        """v3.0.8：丢弃彩色预览缓存并把按钮复位（换帧 / 清空预览时调用）。"""
        self._preview_plain_c = None
        self._preview_marked_c = None
        self._preview_has_color = False
        self._color_mode = False
        btn = getattr(self, "btn_color", None)
        if btn is not None:
            self._sync_color_btn()

    def _sync_color_btn(self):
        """彩色按钮：本帧有彩色才可用，文案显示当前显示模式。"""
        has = bool(getattr(self, "_preview_has_color", False))
        self.btn_color.setEnabled(has)
        self.btn_color.setText("彩色" if self._color_mode else "黑白")
        self.btn_color.setToolTip(
            "单帧预览的显示方式：点击在彩色 / 黑白之间切换\n"
            + ("当前：%s" % ("彩色" if self._color_mode else "黑白"))
            + ("" if has else "\n（本帧无彩色信息，仅黑白可用）"))

    def toggle_color_mode(self):
        """v3.0.8：单帧预览在彩色 / 黑白之间切换（同一帧已缓存两份，切换不重读盘）。"""
        if not getattr(self, "_preview_has_color", False):
            self.status_lb.setText("本帧无彩色信息，只能按黑白显示")
            return
        self._color_mode = not self._color_mode
        self._sync_color_btn()
        if self._cur_preview() is None:
            return
        self.view.clear()
        self._render_preview_now(reset=True)
        self.status_lb.setText("预览色彩：%s" % ("彩色" if self._color_mode else "黑白"))

    def toggle_marks(self):
        if self._preview_plain is None:
            return
        self._render_preview_now(reset=False)
        self.status_lb.setText("预览标记：%s" % ("显示" if self.marks_sw.isChecked() else "隐藏"))

    def zoom_preview(self, ratio):
        if not self.view.has_image():
            return
        self.view.zoom_by(ratio)
        # v3.0.75：`zoom` 是 PvView 的**只读属性**（@property），此前多写了一对
        # 括号当成方法调用 → `'float' object is not callable`，预览一渲染就抛异常。
        self.zoom_lb.setText("%d%%" % int(round(self.view.zoom * 100)))

    def fit_preview(self):
        if not self.view.has_image():
            return
        self.view.fit()
        self.zoom_lb.setText("100%")

    # ------------------------------------------------------------------ #
    # 配置：读 / 写 / 恢复默认
    # ------------------------------------------------------------------ #
    def _legacy_overlay(self, cfg):
        """旧配置（只有全量 params / judges）→ 微调字典。

        旧版识别页的出厂默认就是 pm.base_filter_params()，所以只有**与基准不同**
        的项才算「用户改过」；否则会把一整份默认值当成微调，页面上二十多行全带 •。
        """
        base = pm.base_filter_params() if pm is not None else {}
        ov = {}
        saved = cfg.get("params")
        if isinstance(saved, dict):
            for key, val in saved.items():
                if key not in pm.SCREEN_PARAM_KEYS:
                    continue
                try:
                    fv = float(val)
                except (TypeError, ValueError):
                    continue
                if key in INT_PARAM_KEYS:
                    fv = int(fv)
                if base.get(key) != fv:
                    ov[key] = fv
        saved_judges = cfg.get("judges")
        if isinstance(saved_judges, dict):
            for judge, val in saved_judges.items():
                key = _preset_key_of(judge)
                if key not in pm.SCREEN_PARAM_KEYS:
                    continue
                eng = pm.SCREEN_ALIAS.get(key, key)
                if bool(base.get(eng)) != bool(val):
                    ov[key] = bool(val)
        return ov

    def apply_config(self, cfg):
        """启动时回填；缺失 / 损坏 / 非法项一律保持内置默认值。

        v3.0.77：认两组键 —— 新的 `screen_level` / `screen_overlay`（档位 + 微调），
        以及旧版的 `params` / `judges`（一份全量参数）。旧键会**迁移**成微调：只有
        与出厂基准不同的项才算用户改过的，免得把一整份默认值当成微调。
        """
        if not isinstance(cfg, dict):
            return
        if pm is not None:
            lv = cfg.get("screen_level")
            self._screen_level = lv if lv in pm.SCREEN_LEVELS else "balanced"
            ov = cfg.get("screen_overlay")
            self._screen_overlay = (
                dict((k, v) for k, v in ov.items() if k in pm.SCREEN_PARAM_KEYS)
                if isinstance(ov, dict) else self._legacy_overlay(cfg))
            self._reload_from_level()
        else:
            saved_params = cfg.get("params")
            if isinstance(saved_params, dict):
                for key, w in self.params_vars.items():
                    if key not in saved_params:
                        continue
                    try:
                        w.setText(str(float(saved_params[key])))
                    except (TypeError, ValueError):
                        pass
            saved_judges = cfg.get("judges")
            if isinstance(saved_judges, dict):
                for key, sw in self.judge_switches.items():
                    if key in saved_judges:
                        try:
                            sw.setChecked(bool(saved_judges[key]))
                        except Exception:
                            pass
            self._apply_fold()

        saved_input = cfg.get("input_dir")
        if isinstance(saved_input, str) and saved_input.strip():
            self.input_edit.setText(saved_input)

        saved_workers = cfg.get("workers")
        if isinstance(saved_workers, str) and saved_workers in WORKER_VALUES:
            self.worker_box.setCurrentText(saved_workers)

        v = cfg.get("skip_stack")
        if isinstance(v, bool):
            self.skip_stack_sw.setChecked(v)

        saved_cols = cfg.get("columns")
        if isinstance(saved_cols, dict):
            for i, c in enumerate(TABLE_COLS):
                try:
                    width = int(saved_cols.get(c))
                except (TypeError, ValueError):
                    continue
                if 40 <= width <= 3000:
                    self.table.setColumnWidth(i, width)

    def collect_config(self):
        """落盘本页配置。

        v3.0.77：不再存「一份全量参数」，改存「选了哪一档 + 相对该档的微调」——
        这样用户在全局设置里改完某档，本页**没微调过的项会自动跟上**；此前是把
        一份全量快照锁死，改完全局这边也纹丝不动（用户问的「相互覆盖 / 割裂」
        就是这个）。
        """
        cfg = {
            "screen_level": self._screen_level,
            "screen_overlay": {},
            "input_dir": self.input_path(),
            "workers": self.worker_box.currentText(),
            "skip_stack": bool(self.skip_stack_sw.isChecked()),
            "geometry": self.app.geometry_str(),
            "columns": {c: int(self.table.columnWidth(i))
                        for i, c in enumerate(TABLE_COLS)},
        }
        if pm is not None:
            cfg["screen_overlay"] = self._collect_overlay()[0] or {}
        else:                                # 数据层缺失：退回存全量（老格式）
            params = {}
            for key, w in self.params_vars.items():
                try:
                    params[key] = float(w.text().strip())
                except ValueError:
                    continue                 # 非法输入不写盘，保留上次有效值
            cfg["params"] = params
            cfg["judges"] = {k: bool(sw.isChecked())
                             for k, sw in self.judge_switches.items()}
        try:
            sizes = self._splitter.sizes()
            if sizes and sizes[0] > 100:
                cfg["sash"] = int(sizes[0])
        except Exception:
            pass
        return cfg

    def _save_config(self):
        self.app.save_config_now()

    # ------------------------------------------------------------------ #
    # 提示框（v3.0.66：实现已收进 qt_ui_kit，这里只做转发，取父窗口统一走 _win）
    # ------------------------------------------------------------------ #
    def _win(self):
        try:
            return self.window()
        except Exception:
            return None

    def _ask(self, title, text):
        return ask_box(title, text, self._win())

    def _warn(self, title, text):
        warn_box(title, text, self._win())

    def _err(self, title, text):
        err_box(title, text, self._win())

    def _info(self, title, text):
        info_box(title, text, self._win())
