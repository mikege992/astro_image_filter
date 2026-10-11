# -*- coding: utf-8 -*-
"""project_lib_qt.detail —— 项目详情页（ProjectDetailView）：帧组、筛选与堆栈配置。

（自原单文件 `project_lib_qt.py` 拆分而来；对外接口由包 `__init__` 统一再导出。）
"""
import copy
import json
import os
import subprocess
import sys
import time
import traceback

from PySide6.QtCore import QTimer, Qt, Signal
from PySide6.QtWidgets import (QAbstractItemView, QFileDialog, QGridLayout, QHBoxLayout,
                               QHeaderView, QLabel, QProgressBar, QSizePolicy, QTreeWidget,
                               QTreeWidgetItem, QVBoxLayout, QWidget)
from qfluentwidgets import (Action, BodyLabel, CaptionLabel, CardWidget, ComboBox,
                            DoubleSpinBox, InfoBar, InfoBarPosition, LineEdit, PushButton,
                            RoundMenu, SpinBox, StrongBodyLabel, SwitchButton)
from qt_ui_kit import (Edit, Lbl, PBtn, TTBtn, accent_text_color,
                       install_fluent_scrollbars, make_message_box, make_scroll_area)

import project_model as pm
import ui_metrics as M

from .style import (FORM_BTN_W_ADD, FORM_BTN_W_DEL, FORM_BTN_W_RESPLIT, FORM_BTN_W_SCAN,
                    FORM_COL_GAP, FORM_CTRL_H, FORM_ICON_W, FORM_LABEL_W, FORM_PATH_W,
                    FORM_ROW_GAP)
from .widgets import FormGrid, _BtnRow, _FoldBox, _ScanWorker, _icon

class ProjectDetailView(QWidget):
    """单个项目的详细配置（v3.0.30 结构重构：三卡合并入处理卡）。

    顶部项目头（返回 / 面包屑 / 项目名 / 状态 / 保存），下方所有配置平铺在一页：
    概览、器材全宽卡片（一行 3~5 个字段），校准 + 输出半宽并排，
    处理（40%）与帧组（60%，树限高内嵌）底部并排——常规最大化窗口不用滚轮看全。
    配置项按深空拍摄的实际流程组织：概览 → 器材 → 校准 → 输出 → 处理 + 帧组。
    """

    onSaved = Signal(object)   # 保存成功，回传 project dict
    onBack = Signal()          # 返回库浏览

    STATUS = ["进行中", "已完成", "搁置"]

    def __init__(self, lib=None):
        super().__init__()
        self.lib = lib
        self.proj = None
        self._w = {}
        self._baseline = None      # v3.0.26：未保存修改判断基线（界面值快照）
        # v3.0.57：新建项目首次扫描后自动定「使用暗平」的一次性开关——
        # 只由 load_project(auto_scan=True) 置位，_on_scan_done 里消费并清位；
        # 已建项目不置位，用户手工设过的值不会被改。
        self._auto_calib = False
        # v3.1.2：见 load_project —— 只在「新建项目首次扫描」时为 True
        self._auto_tol = False
        # v3.0.30：封面改由页头图标按钮管理，路径存这里（不再是一个输入框控件）
        self._cover_path = ""
        self._build_ui()
        # v3.0.22：ESC 返回项目库。WidgetWithChildrenShortcut 保证只在详情页
        # 可见且焦点落在本页内时触发，不影响筛选/堆栈页的同键行为。
        try:
            from PySide6.QtGui import QKeySequence, QShortcut
            sc = QShortcut(QKeySequence("Escape"), self)
            sc.setContext(Qt.WidgetWithChildrenShortcut)
            sc.activated.connect(self.onBack.emit)
        except Exception:
            pass

    # ---------------- 骨架 ---------------- #
    def _build_ui(self):
        """单页紧凑布局（v3.0.26 版式重排）。

        头部只留「返回 + 面包屑 + 项目名」（只读标题）——项目名输入框移到概览卡、
        状态显示与保存按钮从此行移除；正文三段：
        概览 | 器材 | 校准 三列并排 → 帧组整行 → 处理 | 输出 并排；
        底部操作栏 = 保存 + 一键执行本项目（保存在一键执行左侧）。
        QScrollArea 仅作小窗口兜底。
        """
        root = QVBoxLayout(self)
        # v3.0.29 8pt 栅格：页面留白 PAD_PAGE(16,8,16,8)；
        # 页头 / 正文 / 底栏同属「一个项目详情」，间距用 FRAME_GAP(8)——比卡距(16)紧。
        root.setContentsMargins(*M.PAD_PAGE)
        root.setSpacing(M.FRAME_GAP)

        # ---------------- 页头 ---------------- #
        head = QWidget(self)
        hl = QHBoxLayout(head)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.setSpacing(M.GAP_SM)
        b_back = TTBtn(_icon("LEFT_ARROW") or _icon("BACK"), parent=self)
        b_back.setToolTip("返回项目库（Esc）")
        b_back.clicked.connect(self.onBack.emit)
        hl.addWidget(b_back)
        # v3.0.22：面包屑「项目库 /」，点文字也可返回——详情属于库的上下文，
        # 返回语义永远指向库（不设顶级页）
        self.crumb_lib = Lbl(CaptionLabel, "项目库 /", self)
        self.crumb_lib.setCursor(Qt.PointingHandCursor)
        self.crumb_lib.setToolTip("返回项目库（Esc）")
        self.crumb_lib.installEventFilter(self)
        hl.addWidget(self.crumb_lib)

        # v3.0.30：项目名搬到页头并「大一号」（14 → 18px），只读显示。
        # 用原生 QLabel + QFont，而不是 Fluent 的 Label——Fluent Label 的字号由
        # 全局 QSS 的 font 简写锁定，setFont / setStyleSheet 都会被其覆盖。
        self.head_name = QLabel("未命名项目", self)
        f_head = self.head_name.font()
        f_head.setPixelSize(18)
        f_head.setBold(True)
        self.head_name.setFont(f_head)
        self.head_name.setStyleSheet("color:#e6e6e6;background:transparent;")
        hl.addWidget(self.head_name)

        # 拍摄设备名（次级色）：新建卡片里填的 gear.telescope，本页只显示不编辑
        self.head_gear = QLabel("", self)
        self.head_gear.setStyleSheet("color:#9a9a9a;background:transparent;")
        hl.addWidget(self.head_gear)

        # 封面：图标按钮，点一下直接开文件选择框（图片 / 单帧 FITS 都能当封面）
        self.b_cover = TTBtn(_icon("PHOTO"), parent=self)
        self.b_cover.setObjectName("btnCoverPick")     # 供自检定位
        self.b_cover.setFixedSize(FORM_ICON_W, FORM_CTRL_H)
        self.b_cover.clicked.connect(self._pick_cover)
        hl.addWidget(self.b_cover)

        hl.addStretch(1)
        # v3.0.27：帧数 / 积分 / 滤镜统计（只读摘要，超宽省略号，全文进 tooltip）
        self._w["stat"] = Lbl(CaptionLabel, "", self)
        hl.addWidget(self._w["stat"])
        root.addWidget(head)

        # ---------------- 正文：帧组整行 → 处理 | 输出 并排 ---------------- #
        body = QWidget(self)
        bv = QVBoxLayout(body)
        bv.setContentsMargins(0, 0, 0, 0)
        bv.setSpacing(M.SECTION_GAP)
        c_frames = self._card("帧组", self._page_sessions_card)
        c_frames.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        bv.addWidget(c_frames)
        bot = QHBoxLayout()
        bot.setContentsMargins(0, 0, 0, 0)
        bot.setSpacing(M.CARD_GAP)
        # v3.0.30：概览 / 器材 / 校准三张卡取消，字段按用途并入处理卡三段
        c_proc, c_out = (self._card("处理", self._page_process, pairs=2),
                         self._card("输出", self._page_output, pairs=2))
        for c in (c_proc, c_out):
            c.setMinimumWidth(300)
            # 水平方向忽略 sizeHint，宽度纯按 1:1 分（否则内容会把列撑出视口）
            c.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        bot.addWidget(c_proc, 1)
        bot.addWidget(c_out, 1)
        bv.addLayout(bot, 1)
        root.addWidget(self._scroll(body), 1)

        # 底部操作栏（v3.0.26）：保存 + 一键执行本项目（保存在左）
        foot = QWidget(self)
        fl2 = QHBoxLayout(foot)
        fl2.setContentsMargins(0, 0, 0, 0)
        fl2.setSpacing(8)
        fl2.addStretch(1)
        b_save = PBtn("保存", _icon("SAVE"), parent=self)
        b_save.setObjectName("btnSaveProject")          # v3.0.26：供自检/定位
        b_save.setFixedHeight(28)
        b_save.setToolTip("保存配置（离开详情页时会再问一次）")
        b_save.clicked.connect(self.save)
        fl2.addWidget(b_save)
        b_run = PBtn("一键执行本项目", _icon("PLAY"), primary=True, parent=self)
        b_run.setObjectName("btnRunProject")            # v3.0.16：供自检/定位
        b_run.setFixedHeight(28)
        b_run.setToolTip("保存配置后提交后台处理队列：筛选识别 → 对齐 → 堆栈，"
                         "不占用页面，可继续配置其他项目排队执行")
        b_run.clicked.connect(self._run_project)
        fl2.addWidget(b_run)
        self.b_save = b_save
        self.b_run = b_run
        root.addWidget(foot)

    def _run_project(self):
        """v3.0.16：保存当前编辑并把本项目提交主程序串联运行。

        先 collect_to_project 把界面值写回 self.proj（含 raw_dir / 帧组 / 筛选三档 /
        对齐堆栈参数 / 输出目录），再交给主窗口 run_project_from_library 串联
        筛选→对齐→堆栈。
        """
        if self.proj is None:
            return
        self.collect_to_project()
        app = None
        if self.lib is not None:
            app = getattr(self.lib, "app", None)
        if app is None:
            app = self.window()
        if app is None or not hasattr(app, "run_project_from_library"):
            try:
                InfoBar.error("无法执行", "未找到主窗口运行入口", duration=2200,
                              position=InfoBarPosition.TOP, parent=self)
            except Exception:
                pass
            return
        app.run_project_from_library(self.proj)

    def _goto(self, key):
        """旧接口保留（v3.0.24 单页布局后不再翻页）：滚动回顶部并刷新继承摘要。"""
        if key == "process":
            self._refresh_inherit_hint()

    def eventFilter(self, obj, ev):
        """v3.0.22：面包屑「项目库 /」点击 → 返回项目库。"""
        if obj is getattr(self, "crumb_lib", None):
            try:
                from PySide6.QtCore import QEvent
                if ev.type() == QEvent.MouseButtonRelease:
                    self.onBack.emit()
                    return True
            except Exception:
                pass
        return super().eventFilter(obj, ev)

    # ---------------- 表单小工具 ---------------- #
    def _edit(self, key, text="", placeholder=None):
        e = Edit(text or "", self, placeholder=placeholder)
        e.setFixedHeight(FORM_CTRL_H)     # v3.0.27：控件高度全页统一
        self._w[key] = e
        return e

    def _combo(self, key, items, current=None):
        c = ComboBox(self)
        c.addItems(list(items))
        c.setFixedHeight(FORM_CTRL_H)
        if current is not None:
            c.setCurrentText(str(current))
        self._w[key] = c
        return c

    def _spin(self, key, value=0, lo=0, hi=1000000):
        s = SpinBox(self)
        s.setRange(int(lo), int(hi))
        s.setValue(int(value or 0))
        s.setFixedHeight(FORM_CTRL_H)
        self._w[key] = s
        return s

    def _dspin(self, key, value=0.0, lo=-999.0, hi=99999.0, dec=1):
        s = DoubleSpinBox(self)
        s.setRange(float(lo), float(hi))
        s.setDecimals(int(dec))
        s.setValue(float(value or 0.0))
        s.setFixedHeight(FORM_CTRL_H)
        self._w[key] = s
        return s

    def _switch(self, key, checked=False):
        sw = SwitchButton(self)
        sw.setChecked(bool(checked))
        # v3.0.27：状态由药丸表达，标签在标签列，不再重复。
        # v3.0.32：onText / offText 是另外两个属性，只清 text 会在胶囊内留下
        # 「On」「Off」，40px 宽装不下被切字（详见 FormGrid._fit 注释）。
        sw.setText("")
        sw.setOnText("")
        sw.setOffText("")
        self._w[key] = sw
        return sw

    def _card(self, title, builder, pairs=1):
        """卡片容器：标题 + 表单栅格（v3.0.27）。

        pairs = 该卡每行放几组「标签 + 控件」（概览/器材/校准 = 1，处理/输出 = 2）。
        同一张卡的所有行共用一套列，标签右缘 / 控件左缘 / 控件右缘三类对齐由
        布局保证，不再依赖人工宽度常量。
        """
        card = CardWidget(self)
        v = QVBoxLayout(card)
        # v3.0.29 8pt 栅格：卡片内边距 PAD_CARD(12,8,12,8)——上下留白(8)大于
        # 行距(4)，卡片内容因此「贴边比行间松」，与卡片背景/圆角叠加成分组线索。
        v.setContentsMargins(*M.PAD_CARD)
        v.setSpacing(M.TITLE_GAP)
        t = Lbl(StrongBodyLabel, title, card)
        t.setStyleSheet("color:%s;" % accent_text_color())
        v.addWidget(t)
        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(FORM_COL_GAP)
        grid.setVerticalSpacing(FORM_ROW_GAP)
        v.addLayout(grid)
        builder(FormGrid(grid, card, pairs=pairs))
        # 行有余量的卡片（如校准只有 6 行）：表单留在顶部，余量补在卡尾，
        # 否则 QVBoxLayout 会把整块表单往下推，与旁边卡片第一行错位（v3.0.27）
        v.addStretch(1)
        return card

    def _btn(self, text, icon, width, primary=False, tip=None):
        """行内文字按钮：固定尺寸，绝不参与拉伸（旧版按钮被抻成条的根因）。"""
        b = PBtn(text, _icon(icon), primary=primary, parent=self)
        b.setFixedSize(int(width), FORM_CTRL_H)
        if tip:
            b.setToolTip(tip)
        return b

    def _ibtn(self, icon, tip, slot):
        """行内图标按钮（选目录 / 选文件）：与输入框同高、定宽。"""
        b = TTBtn(_icon(icon), parent=self)
        b.setObjectName("formIconBtn")      # v3.0.27：供自检定位
        b.setFixedSize(FORM_ICON_W, FORM_CTRL_H)
        b.setToolTip(tip)
        b.clicked.connect(slot)
        return b

    # ---- 筛选参数三档（v3.0.34） ---- #
    @staticmethod
    def _screen_level_key(text):
        """档位中文名 → 键（取不到回退适中，与数据层同一口径）。"""
        for k, v in pm.SCREEN_LEVELS.items():
            if v == text:
                return k
        return "balanced"

    def _screen_tip(self):
        """「筛选参数」下拉框 tooltip：说明 + 当前档位**关键阈值**一行摘要。

        v3.0.76：三档参数从 12 项扩到引擎全集（26 项），再逐项罗列会撑成一大片
        tooltip；这里只挑最能说明「这一档有多严」的四项，逐项调整指到全局设置页。
        """
        base = ("识别引擎坏帧剔除强度：严格只留最干净帧，"
                "粗略尽量多留帧、容忍瑕疵")
        try:
            lv = self._screen_level_key(self._w["screen"].currentText())
        except Exception:
            return base
        eff = pm.screen_params(lv)
        mark = "（已自定义）" if pm.screen_presets().get(lv) else ""

        def _v(key):
            v = eff.get(key)
            if v is None:
                return "不判"
            if v is True:
                return "开"
            if v is False:
                return "关"
            return v

        brief = "最少星点 %s，FWHM %s~%s，过曝占比 %s，天光 %s" % (
            _v("min_stars"), _v("fwhm_min"), _v("fwhm_max"),
            _v("max_sat_ratio"), _v("max_sky_bg"))
        return ("%s\n当前「%s」档%s：%s\n（共 %d 项参数，逐项调整见顶部"
                "「④ 全局设置」）"
                % (base, pm.SCREEN_LEVELS[lv], mark, brief,
                   len(pm.SCREEN_PARAM_SPECS)))

    def _set_elided(self, label, text, width=290):
        """单行小字：超宽用省略号，全文进 tooltip（省高度）。"""
        try:
            label.setText(label.fontMetrics().elidedText(str(text), Qt.ElideRight, width))
            label.setToolTip(str(text))
        except Exception:
            label.setText(str(text))

    def _tip(self, widget, text):
        if text:
            widget.setToolTip(text)

    def _dir_box(self, key, tip=None):
        """目录字段：输入框 + 定宽图标按钮，整体占满控件列。"""
        e = self._edit(key)
        if tip:
            e.setToolTip(tip)
        b = self._ibtn("FOLDER", "选择目录", lambda: self._pick_dir(e))
        return _BtnRow(self, e, [b])

    def _pick_dir(self, edit):
        d = QFileDialog.getExistingDirectory(self, "选择目录")
        if d:
            edit.setText(d)

    def _pick_cover(self):
        """封面图标按钮：选一张图（或单帧 FITS）作为项目封面（v3.0.30）。

        旧版封面是「输入框 + 文件夹图标」两件套占一整行，界面原始；现在收成页头
        设备名右侧的一个图标按钮，点一下直接开文件框。封面优先级仍是
        「自定义封面 → 输出目录最新成片 → 程序化星空占位」。
        """
        filt = ("图片 (*.png *.jpg *.jpeg *.tif *.tiff *.bmp *.webp);;"
                "FITS 单帧 (*.fits *.fit *.fts);;所有文件 (*.*)")
        f, _ = QFileDialog.getOpenFileName(self, "选择封面图", self._cover_path or "", filt)
        if f:
            self._cover_path = f
            self._refresh_cover_hint()

    def _msgbox(self, title, text, yes=None, cancel=None, hide_cancel=False):
        """本页统一的 MessageBox 构造入口（v3.0.67：不再裸写 MessageBox）。

        需自定义按钮文案 / 加第三按钮的弹窗走这里；一步封装够用的走
        qt_ui_kit 的 ask / warn / err / info 转发方法。
        """
        return make_message_box(title, text, self, yes=yes, cancel=cancel,
                                hide_cancel=hide_cancel)

    def _scroll(self, inner):
        # v3.0.67：改用全项目统一的滚动框入口（qt_ui_kit.make_scroll_area）——
        # 此前这里是 Qt 原生 QScrollArea，滚动条是系统粗条 + 上下箭头按钮，
        # 与筛选页 / 堆栈页的 Fluent 细条不一致（用户实测报「项目页滚动条样式
        # 和另外两页不一样」）。Fluent ScrollArea 自带主题适配，不再需要
        # make_scroll_theme_aware。
        sc = make_scroll_area(self, inner)
        return sc

    # ---------------- 各配置卡片 ---------------- #

    def _page_output(self, fg):
        """输出卡（底部右栏，v3.0.27 两列栅格）：输出目录 + 四个开关。"""
        # 输出目录留空时默认用帧组首个亮帧所在文件夹（引擎空 out_dir 即此行为）；
        # 过程目录留空时默认用**素材目录下的 process_files**（v3.0.81，见 pm.process_dir_of）
        # v3.0.96：「命名模板」下线 —— 它从未接入引擎（填了不生效），用户认定
        # 鸡肋。成品名改由引擎按固定规则拼：
        #   stack[_gN][_segK]_<主体>_<参与帧数>f_<滤镜>_<时间戳>
        # 数据字段 name_tpl 保留（老项目里的记录不丢），只是界面不再出现
        # （与 target.name / tags 等下线字段同一处理）。
        fg.row([("输出目录", self._dir_box(
            "out_dir", "留空＝帧组首个亮帧所在文件夹（自动取，可手填覆盖）"), 1)])
        kp = self._switch("keep_process", False)
        self._tip(kp, "保留对齐 / 叠加的中间文件（过程文件目录）")
        fg.row([("保存 FITS", self._switch("save_fits", True), 1),
                ("PNG", self._switch("save_png", True), 1)])
        # v3.0.71：标签由「报告」改为「对齐报告」—— 这个开关写的就是**对齐报告 /
        # 对齐数据**那份 CSV（同一份文件：每帧变换矩阵 + FWHM + 统计），叫「报告」
        # 一直被误认成「堆栈报告」（用户点名过）。
        rep = self._switch("save_report", True)
        self._tip(rep, "写对齐报告 / 对齐数据 CSV（每帧变换矩阵 + FWHM + 统计列）。"
                       "一键执行时这份数据同时供下次复用对齐矩阵，落在过程文件目录")
        fg.row([("对齐报告", rep, 1),
                ("过程文件", kp, 1)])
        fg.row([("过程目录", self._dir_box(
            "process_dir", "留空＝素材目录下的 process_files（自动，可手填覆盖）"), 1)])

    def _page_process(self, fg):
        """处理卡（v3.0.30 三段式）：分割线分成「堆栈参数 / 器材匹配 / 校准」。

        v3.0.30 结构重构：原「器材」「校准」两张独立卡取消，其中**真的会被堆栈
        引擎读到**的字段并入本卡——增益 / 传感器温度 / Binning / 已用滤镜（暗场
        匹配与滤镜分组的判据）+ 校准 9 项；其余仅作记录的器材字段（相机类型 /
        型号 / 传感器 / 像元 / 偏置 / 口径 / 焦距 / 焦比 / 赤道仪 / 导星）界面
        下线，但**数据层字段全部保留**，旧项目打开只是少显示、不丢值。
        三段共用一套两列栅格，跨段仍然是同一条对齐线。
        """
        screen = self._combo("screen", list(pm.SCREEN_LEVELS.values()),
                             pm.SCREEN_LEVELS["balanced"])
        # v3.0.34：tooltip 不再是死文案——随档位切换显示该档**当前生效**的阈值，
        # 改过自定义值时也能直接看出来，不必开弹框
        self._tip(screen, self._screen_tip())
        screen.currentIndexChanged.connect(
            lambda *_: screen.setToolTip(self._screen_tip()))
        astr = self._combo("align_strategy", list(pm.ALIGN_STRGY_VALUES.values()),
                           pm.ALIGN_STRGY_VALUES["chain"])
        self._tip(astr, "链式：结果稳定、与历史一致；并行：更快，大位移时风险略高")
        kap = self._edit("kappa", "3")
        self._tip(kap, "Kappa-Sigma 剔野倍数，通常 3（≈3σ）")
        # v1.21：非对称剔除阈值（留空＝与 Kappa 对称，即旧行为）
        klo = self._edit("kappa_low", placeholder="留空＝同 Kappa")
        self._tip(klo, "剔除低侧倍数：下侧放宽，保住无平场时边缘的暗弱信号")
        khi = self._edit("kappa_high", placeholder="留空＝同 Kappa")
        self._tip(khi, "剔除高侧倍数：上侧收紧，清掉热像素 / 坏点 / 卫星轨迹")
        mc = self._edit("min_cover", "1")
        self._tip(mc, "画幅=最大化时，一个像素至少被多少帧覆盖才保留"
                      "（1=保留全体帧并集）。整数，非百分比")
        sn = self._switch("sky_norm", True)
        self._tip(sn, "多夜次 / 混滤镜堆栈时消除亮度台阶，默认开启")
        # v1.21：归一化方式（引擎 sky_norm_mode）——加性保通量；乘性拉平混滤镜透过率差
        smode = self._combo("sky_norm_mode", ["加性平移", "乘性缩放"], "加性平移")
        self._tip(smode, "加性＝只平背景、保目标通量（默认）；乘性＝连混滤镜的透过率差"
                         "一起拉平，会改变目标绝对亮度、放大低信号噪声")
        sn.checkedChanged.connect(lambda on: smode.setEnabled(bool(on)))
        smode.setEnabled(bool(sn.isChecked()))
        # v1.21：稳健 σ（引擎 robust_sigma，默认关）——中位数起点 + 1.4826×MAD 估 σ，
        # 压制固定图案热像素；实测会把星翼当真离群裁掉、亮星测光暗约 3%，无热点时别开
        rsig = self._switch("robust_sigma", False)
        self._tip(rsig, "稳健 σ（清固定图案热像素）。实测会把星翼当真离群裁掉、亮星测光"
                        "暗约 3%，素材无孤立热点时保持关闭；关闭时输出与旧版逐位一致")
        fg.row([("筛选参数", screen, 1),
                ("叠加方式", self._combo("stack", list(pm.STACK_VALUES.values()),
                                         pm.STACK_VALUES["kappa"]), 1)])
        fg.row([("对齐模式", self._combo("align", list(pm.ALIGN_VALUES.values()),
                                         pm.ALIGN_VALUES["similarity"]), 1),
                ("对齐策略", astr, 1)])
        fg.row([("参考帧", self._combo("ref", list(pm.REF_VALUES.values()),
                                       pm.REF_VALUES["best"]), 1),
                ("手动参考帧", self._edit("ref_frame", placeholder="序号或文件名"), 1)])
        fg.row([("Kappa 倍数", kap, 1),
                ("Kappa 迭代", self._edit("kappa_iters", "3"), 1)])
        fg.row([("Kappa 低侧", klo, 1),
                ("Kappa 高侧", khi, 1)])
        # v3.0.51：「指定段号」策略与「段号」参数一并移除；单字段行由 FormGrid
        # 末字段自动横跨整卡宽度，无需补位。
        # v3.0.57：默认改为「不分段：全部帧一起叠加」（= SEG_TEXTS[-1]，
        # 列表末项；v3.0.51 起索引含义变过，不要再写死数字下标）
        fg.row([("分段策略", self._combo("seg", pm.SEG_TEXTS, pm.SEG_TEXTS[-1]), 1)])
        fg.row([("交集门限", self._combo("seg_min_frac",
                                         ["0.60", "0.70", "0.80", "0.90", "0.95"],
                                         "0.80"), 1),
                ("最小覆盖", mc, 1)])
        fg.row([("画幅", self._combo("canvas", list(pm.CANVAS_VALUES.values()),
                                     pm.CANVAS_VALUES["max"]), 1),
                ("并行档位", self._combo("parallel", list(pm.PAR_VALUES.values()),
                                         pm.PAR_VALUES["balanced"]), 1)])
        fg.row([("GPU", self._combo("gpu", list(pm.GPU_VALUES.values()),
                                    pm.GPU_VALUES["auto"]), 1),
                ("天光归一", sn, 1)])
        fg.row([("天光方式", smode, 1),
                ("稳健 σ", rsig, 1)])

        # ② 器材匹配：暗场匹配（温度 / 增益 / Binning）与滤镜分组的判据
        fg.section("器材匹配")
        gain = self._spin("gain", 100, 0, 100000)
        self._tip(gain, "增益：暗场按增益匹配时的判据")
        temp = self._dspin("sensor_temp", -10.0, -80.0, 60.0, 1)
        self._tip(temp, "传感器温度：暗场匹配的关键参数，建议与暗场库一致")
        fg.row([("增益", gain, 1), ("温度 ℃", temp, 1)])
        binning = self._combo("binning", ["1", "2", "3", "4"], "1")
        self._tip(binning, "Binning：与暗场匹配时需一致")
        f_edit = self._edit("filters", placeholder="逗号分隔，如 L, R, G, B")
        self._tip(f_edit, "已用滤镜，与帧组里的滤镜列名对应；处理按滤镜分组堆栈")
        b_add = self._btn("添加", "ADD", FORM_BTN_W_ADD,
                          tip="从常用滤镜里挑一个，追加到「已用滤镜」")
        b_add.clicked.connect(lambda: self._pop_filters(b_add))
        fg.row([("Binning", binning, 1),
                ("已用滤镜", _BtnRow(self, f_edit, [b_add]), 1)])

        # ③ 校准：9 项全留（有路径才走校准，空着就是「不校准」）
        # v3.0.57：整段**默认折叠**（用户「校准下面的参数全部折叠起来」）——日常
        # 只是偶尔才动暗场库 / 容差，铺开纯属噪音。点标题行展开 / 收起，收起时
        # 标题右侧给「暗平 开 / 关」摘要（自动判断的结果仍要看得见）。
        fold = _FoldBox(self, "校准", pairs=2)
        self.calib_fold = fold        # 自检用（折叠时几何不可测，量之前先展开）
        fg.full(fold)
        cfold = fold.form
        mode = self._combo("calib_mode", ["主校准库", "同批帧", "不校准"], "主校准库")
        self._tip(mode, "主校准库：用长期积累的暗场 / 平场库；同批帧：用本次拍摄的校准帧")
        # v3.0.57：默认**关**——新建项目首次扫描后由 _apply_auto_flat_dark() 按
        # 帧组决定（有暗场 / 暗平帧组才开，只有亮场保持关）。
        fd = self._switch("use_flat_dark", False)
        self._tip(fd, "平场本身的暗场，短曝光平场可不用；新建项目按帧组自动判断")
        fd.checkedChanged.connect(lambda on: fold.set_summary(
            "暗平 %s" % ("开" if on else "关")))
        fold.set_summary("暗平 %s" % ("开" if fd.isChecked() else "关"))
        cfold.row([("校准方式", mode, 1), ("使用暗平", fd, 1)])
        cfold.row([("暗场库", self._dir_box("dark_lib"), 1)])
        cfold.row([("偏置库", self._dir_box("bias_lib"), 1),
                   ("平场库", self._dir_box("flat_lib"), 1)])
        tt = self._dspin("match_temp_tol", 2.0, 0.0, 20.0, 1)
        self._tip(tt, "暗场与亮帧传感器温度差在此范围内才匹配")
        gt = self._spin("match_gain_tol", 0, 0, 1000)
        self._tip(gt, "增益容差")
        et = self._dspin("match_exp_tol", 0.0, 0.0, 600.0, 1)
        self._tip(et, "曝光容差 ±s")
        # v3.0.31：由「一行 3 格」改为「两行 2 格」。
        # v3.0.32：param 内部改为**直接铺进主栅格**，标签右缘 / 控件左缘与上面
        # 每一行完全重合（旧版把整行包在子栅格里，子标签列只有 44 宽，整行右移
        # 56px，肉眼就是「没和上面对齐」）。
        # v3.0.57：改铺进**折叠块内层的同构栅格**（同样的列数 / 列宽 / 列距、
        # 零内边距），展开后仍与外层各行同一条列线。
        cfold.param([("温度±℃", tt), ("增益", gt), ("曝光±s", et)], ncols=2)

    # ---------------- 帧组：目录扫描 + 分组树（v3.0.14 重构） ---------------- #
    def _page_sessions_card(self, fg):
        """帧组卡内容（v3.0.27）：目录行 + 分组树整行铺满，尾部接继承摘要。"""
        fg.full(self._page_sessions())
        # 已接入亮帧组（来自帧组卡目录级继承）的只读摘要——从处理卡移来，
        # 与「帧组」语义就近（v3.0.27）
        self._w["inherit_hint"] = Lbl(CaptionLabel, "尚未在「帧组」扫描到亮帧目录，"
                                                     "处理暂无可继承的帧。", self)
        self._w["inherit_hint"].setWordWrap(False)
        fg.caption(self._w["inherit_hint"])

    def _apply_tree_theme(self):
        """帧组列表背景 / 表头 / 文字强制深色（v3.0.21）。

        本应用只保留深色主题（apply_theme 恒定 Theme.DARK），此前用 isDarkTheme()
        分支取色，在控件构造早于主题生效的时序下会偶发走到浅色分支、露出刺眼白底；
        这里直接写死深色调，彻底杜绝白底黑字。hover / 选中用半透明高亮，只动
        QTreeWidget 的安全 QSS 片段，不触碰 Fluent 的项渲染。
        """
        bg = "#2b2b2b"
        item_txt = "#e6e6e6"
        head_bg = "#343434"
        head_txt = "#cfcfcf"
        HEAD_SEP = "#4e4e4e"   # v3.0.48：表头列间浅灰竖线（比底色亮一档，比文字暗）
        hover = "rgba(255,255,255,0.07)"
        sel = "rgba(96,205,255,0.22)"
        # id 选择器（#frameTree）优先级最高，不会被 qfluentwidgets 的全局样式覆盖；
        # 再单独给 viewport 兜底底色，避免清空/空白区域在个别 Qt 样式下露出白底。
        # 关键：必须给 ::item 显式设置 background-color。否则在 Windows 原生样式
        # （QWindowsVistaStyle）下，未选中/未悬停的逐行项背景由 QStyle 绘制为白色，
        # 即使 tree 本体已是深色，行内仍白底黑字（v3.0.21 修复）。
        self.tree.setStyleSheet(
            "QTreeWidget#frameTree{background-color:%s;border:none;"
            "border-radius:6px;color:%s;}"
            "QTreeWidget#frameTree::item{height:28px;color:%s;background-color:%s;}"
            "QTreeWidget#frameTree::item:hover{background-color:%s;}"
            "QTreeWidget#frameTree::item:selected{background-color:%s;color:%s;}"
            "QTreeWidget#frameTree QHeaderView::section{background-color:%s;"
            "border:none;border-bottom:1px solid %s;"
            "border-right:1px solid %s;padding:4px 8px;color:%s;"
            "font-weight:600;}"
            % (bg, item_txt, item_txt, bg, hover, sel, item_txt,
               head_bg, head_bg, HEAD_SEP, head_txt))
        try:
            self.tree.viewport().setStyleSheet("background-color:%s;" % bg)
        except Exception:
            pass

    # 帧组树：行高 28（与 QSS 里 ::item height 一致）、表头 32、上下描边约 4
    TREE_ROW_H = 28
    TREE_HEAD_H = 32
    TREE_PAD_H = 4

    def _tree_height_for(self, rows):
        """按「可见分组行数」折算帧组树高度（v3.0.58）。

        分组少时只占 3 行（保持紧凑，不白占纵向空间）；分组多时逐行长高，
        最多 8 行——再多由树自身滚动，整页不被撑高。
        """
        rows = max(3, min(int(rows), 8))
        return self.TREE_HEAD_H + self.TREE_ROW_H * rows + self.TREE_PAD_H

    def _page_sessions(self):
        box = QWidget(self)
        lay = QVBoxLayout(box)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(M.GAP_SM)   # 8：目录行 / 树 / 尾注 三个不同性质的东西
        # ① 目录行（v3.0.27）：标签沿用同一标签列规格，路径框定宽，
        #    三个动作按钮一律固定尺寸——不再被布局抻成长条
        dir_box = QWidget(self)
        dl = QHBoxLayout(dir_box)
        dl.setContentsMargins(0, 0, 0, 0)
        dl.setSpacing(M.LABEL_GAP)   # 12：与 FormGrid 的「标签↔控件」同一档
        lb_raw = Lbl(BodyLabel, "原始素材目录", self)
        lb_raw.setFixedSize(FORM_LABEL_W, FORM_CTRL_H)
        lb_raw.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        dl.addWidget(lb_raw)
        self.raw_dir_edit = LineEdit(self)
        self.raw_dir_edit.setPlaceholderText("选择放原始帧的文件夹（递归扫描）")
        self.raw_dir_edit.setFixedHeight(FORM_CTRL_H)
        b_browse = self._ibtn("FOLDER", "选择素材目录", self._pick_raw_dir)
        path_box = _BtnRow(self, self.raw_dir_edit, [b_browse])
        path_box.setMaximumWidth(FORM_PATH_W)      # 路径框定宽，不跟整行拉长
        dl.addWidget(path_box, 1)
        b_scan = self._btn("扫描", "SEARCH", FORM_BTN_W_SCAN,
                           tip="递归读 FITS 头并按拍摄信息分组")
        b_scan.clicked.connect(self._scan_clicked)
        dl.addWidget(b_scan)
        # v3.0.61：扫描进度条——「扫描」按钮右边就地显示进度，扫完自动隐藏。
        # 用户口径：此前是静默扫描，看不到动静；现在扫描时进度条出现并走字。
        self.scan_bar = QProgressBar(self)
        self.scan_bar.setObjectName("scanBar")
        self.scan_bar.setFixedHeight(6)             # 6 = 4+2，贴近控件高但不抢视觉
        self.scan_bar.setTextVisible(False)
        self.scan_bar.setRange(0, 0)                # 未知总数 → 循环滚动条
        self.scan_bar.setMinimumWidth(180)
        self.scan_bar.setMaximumWidth(280)
        self.scan_bar.setStyleSheet(                # 深色槽 + 品牌蓝进度（写死，见 v3.0.30 铁律）
            "QProgressBar#scanBar{background-color:#3a3a3a;border:none;"
            "border-radius:3px;}"
            "QProgressBar#scanBar::chunk{background-color:#60cdff;"
            "border-radius:3px;}")
        self.scan_bar.hide()
        dl.addWidget(self.scan_bar)
        self.scan_hint = Lbl(CaptionLabel, "", self)   # 「已读 N 帧」
        self.scan_hint.setObjectName("scanHint")
        self.scan_hint.hide()
        dl.addWidget(self.scan_hint)
        dl.addStretch(1)                           # 中间留白：删除动作推到行尾
        # v3.0.65：天区分组门槛——每项目可调（默认 50% = 半个视场）。
        # 用户口径：实际拍摄时移动范围不一定是 50%，可能只挪 30% 就该分开。
        # 放在「目录行」的中段留白里（帧组树正上方），与帧组语义就近；
        # 改完点右侧「重新分组」或直接点「扫描」都会按新门槛重算。
        lb_tol = Lbl(BodyLabel, "天区门槛", self)
        lb_tol.setFixedHeight(FORM_CTRL_H)
        lb_tol.setToolTip("偏移量超过「视场 × 该百分比」就算换了一片天区。\n"
                          "默认 50%（= 半个视场）。拍马赛克想分得更细就调大，\n"
                          "同一片天区被误拆成多张就调小。")
        dl.addWidget(lb_tol)
        self.tol_edit = LineEdit(self)
        self.tol_edit.setObjectName("pointingTolEdit")
        self.tol_edit.setFixedSize(56, FORM_CTRL_H)
        self.tol_edit.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.tol_edit.setToolTip("视场的百分比，1 ~ 100")
        dl.addWidget(self.tol_edit)
        lb_pct = Lbl(BodyLabel, "% 视场", self)
        lb_pct.setFixedHeight(FORM_CTRL_H)
        dl.addWidget(lb_pct)
        b_tol = self._btn("重新分组", "SYNC", FORM_BTN_W_RESPLIT,
                          tip="按新的天区门槛重新检测并分组（不重新读盘）")
        b_tol.setObjectName("btnResplitPointing")
        b_tol.clicked.connect(self._resplit_pointing)
        dl.addWidget(b_tol)
        dl.addStretch(1)                           # 后半段留白，删除动作仍靠行尾
        b_del = self._btn("移除分组", "DELETE", FORM_BTN_W_DEL,
                          tip="从项目清单移除选中分组（不删除硬盘上的原始文件）")
        b_del.clicked.connect(self._delete_selected)
        dl.addWidget(b_del)
        lay.addWidget(dir_box)
        # ② 分组树：一行 = 一个分组（v3.0.58 起不再展开逐帧明细）
        # v3.1.0：加「画幅」列，插在「滤镜」后 —— 与分组优先级
        # 「尺寸 → 滤镜 → 位移」同序，表格里一眼看得出哪片什么尺寸。
        cols = ["类型", "画幅", "滤镜", "曝光 s", "帧数", "增益", "温度 ℃",
                "拍摄日期", "目录 / 文件", "备注"]
        self.tree = QTreeWidget(self)
        self.tree.setObjectName("frameTree")   # v3.0.18：id 选择器提高优先级，杜绝被覆盖
        self.tree.setColumnCount(len(cols))
        self.tree.setHeaderLabels(cols)
        self.tree.setAlternatingRowColors(False)
        self.tree.setSelectionMode(QAbstractItemView.ExtendedSelection)
        # v3.0.59：右键某一行 → 「打开文件夹」（资源管理器定位到该分组所在目录）
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._tree_menu)
        # v3.0.58：树只列「分组」，不再展开逐帧明细——去掉展开小三角，去掉
        # 缩进，行高不再有子层错位（用户：「分组里的详细明细不需要再显示了」）。
        self.tree.setRootIsDecorated(False)
        self.tree.setIndentation(0)
        self.tree.setItemsExpandable(False)
        self.tree.setExpandsOnDoubleClick(False)
        # v3.0.24：单页紧凑布局——树限高内嵌，自身滚动，不撑高整页
        # v3.0.27：帧组卡独占整行，树约 4 行分组，超出自身滚动
        # v3.0.29：行高 26→28（半格）后树一并下调 8px，把 8pt 化新增的页内留白
        #          从帧组卡这里换回来，整页纵向溢出不额外恶化
        # v3.0.58：高度改为**随分组数自适应**——分组少（<=3）仍保持 3 行的紧凑
        #          高度；分组多则逐行长高，最多 8 行，再多由树自身滚动（不撑高
        #          整页）。此前是死高 120~132（只能露 3 行），多分组时看不全。
        self.tree.setMinimumHeight(self._tree_height_for(0))
        self.tree.setMaximumHeight(self._tree_height_for(8))
        self._apply_tree_theme()   # v3.0.21：帧组列表强制深色（去掉刺眼白底）
        # v3.0.68：帧组树也是 Qt 原生 QTreeWidget，竖直滚动条同样换成 Fluent 细条
        # （只换竖直，横向不动——9 列在窄窗口下真的需要横向滚动）。
        self.tree_sb = install_fluent_scrollbars(self.tree)
        # 兜底：qfluentwidgets 换主题时会重涂全局 QSS，连上回调确保树配色不被清掉
        try:
            from qfluentwidgets import qconfig
            qconfig.themeChanged.connect(lambda _t=None: self._apply_tree_theme())
        except Exception:
            pass
        # 列宽（v3.0.27）：数字列放宽到不截断（如 200.0 / 21.375），
        # 「目录 / 文件」吃掉剩余宽度——避免旧版 90px 把「亮帧 (Lig…」截成省略号
        try:
            hdr = self.tree.header()
            hdr.setSectionResizeMode(QHeaderView.Interactive)
            # v3.1.0：10 列 —— 类型 / **画幅** / 滤镜 / 曝光 / 帧数 / 增益 /
            # 温度 / 日期 / 目录(拉伸) / 备注
            for i, wd in enumerate((104, 96, 64, 78, 62, 68, 80, 100)):
                self.tree.setColumnWidth(i, wd)
            hdr.setSectionResizeMode(8, QHeaderView.Stretch)
            self.tree.setColumnWidth(9, 150)
        except Exception:
            pass
        lay.addWidget(self.tree, 1)
        # v3.0.30：删掉卡尾那条固定长说明（用户要求）——扫描规则属于「实现细节」，
        # 不该占着卡片的视觉重量；卡尾只留「继承摘要」这类**状态反馈**（见
        # _page_sessions_card 的 inherit_hint）。
        return box

    def _pick_raw_dir(self):
        d = QFileDialog.getExistingDirectory(self, "选择原始素材目录",
                                            self.raw_dir_edit.text())
        if d:
            self.raw_dir_edit.setText(d)

    def _scan_clicked(self):
        root = self.raw_dir_edit.text().strip()
        if not root or not os.path.isdir(root):
            try:
                InfoBar.warning("未选择目录", "请先选择原始素材目录",
                                duration=2000, position=InfoBarPosition.TOP,
                                parent=self)
            except Exception:
                pass
            return
        # v3.0.61：扫描期间显示进度条 + 「已读 N 帧」，扫完在 _on_scan_done 收起
        self._scan_begin()
        self._scan_worker = _ScanWorker(root)
        self._scan_worker.progress.connect(self._on_scan_progress)
        self._scan_worker.finished.connect(self._on_scan_done)
        self._scan_worker.start()

    def _scan_begin(self):
        """扫描开始：进度条 + 帧数提示就位（v3.0.61）。"""
        try:
            self.scan_bar.setRange(0, 0)           # 循环态（总数未知）
            self.scan_bar.show()
            self.scan_hint.setText("扫描中…")
            self.scan_hint.show()
        except Exception:
            pass

    def _scan_end(self):
        """扫描结束（成功或失败都要收）：隐藏进度条（v3.0.61）。"""
        try:
            self.scan_bar.hide()
            self.scan_hint.hide()
        except Exception:
            pass

    def _on_scan_progress(self, n, name):
        """扫描进度回调（v3.0.61）：只更新帧数提示，进度条走循环态。"""
        try:
            self.scan_hint.setText("已读 %d 帧" % int(n))
        except Exception:
            pass

    def _on_scan_done(self, sessions):
        """扫描完成 —— 按「素材有没有增减」分三种情况处理（v3.1.3 重写）。

        用户口径（2026-10-09）：
          · 扫描一律**从素材文件夹重新读 FITS 头**（`_ScanWorker` → `pm.scan_frames`），
            不看项目里原来的分组；
          · 拿新扫描的**原始素材清单**（筛掉成品 / 孤立尺寸中间文件之后的帧路径集合）
            与「上次扫描留下的清单」比对，**按完整路径严格比每一帧**（不能只比数量，
            也不能只比文件名）；
          · **没变化** → 分组**一律不动**；只有当门槛框的数值**被改过**时，
            才只重算第三层（位移），变了才变；提示「已重新扫描，无增减，分组不变」；
          · **增加 / 减少** → 按三级规则**完整重跑一遍**，位移门槛取**门槛框里的值**，
            并告诉用户增减了多少帧。
        """
        self._scan_end()
        if self.proj is None:
            self._fill_sessions(sessions)
            return

        # 上次扫描留下的清单（老项目没有这个字段 → 视为首次扫描）
        old_manifest = self.proj.get("scan_manifest") or []
        new_manifest = pm.scan_manifest(sessions)
        delta, added, removed = pm.manifest_delta(None, sessions, old_manifest)
        total = sum(s.get("count", 0) for s in sessions)
        cur_pct = self._tol_pct()
        tol_moved = pm.tol_changed(self.proj, cur_pct)

        # 「素材有增减」= 清单多了 / 少了帧（含同时有增有减）
        has_change = delta in ("add", "del", "mix")
        is_first = (delta == "first")

        # ① 素材没变化，且门槛也没改 → 分组一动不动，直接收工
        if not has_change and not is_first and not tol_moved:
            self._fill_sessions(self.proj.get("sessions") or [])
            self.proj["scan_manifest"] = new_manifest
            self._info("已重新扫描", "无增减，分组不变", 3000)
            self._refresh_stat()
            self._refresh_inherit_hint()
            return

        # ② 素材没变化，但用户改过门槛 → **只重算第三层（位移）**
        if not has_change and not is_first and tol_moved:
            self._fill_sessions(self.proj.get("sessions") or [])
            self.proj["scan_manifest"] = new_manifest
            self._resplit_by_tol(cur_pct, why="扫描：素材无增减，门槛值有改动")
            self._refresh_stat()
            self._refresh_inherit_hint()
            return

        # ③ 素材有增减（或首次扫描）→ 按三级规则完整重跑
        #    · 首次扫描：先按 C1 断崖法自适应给个门槛建议，**填入门槛框**
        #    · 有增减：门槛取**门槛框里的值**
        sug = None
        if is_first or self._auto_tol:
            all_f = [f for s in sessions for f in (s.get("frames") or [])
                     if isinstance(f, dict) and f.get("path")]
            try:
                sug = pm.suggest_pointing_tol(all_f)
            except Exception:
                sug = None
            if sug is not None:
                try:
                    self.tol_edit.setText("%g" % sug)
                except Exception:
                    pass
        self._auto_tol = False
        use_pct = sug if sug is not None else cur_pct

        self._fill_sessions(sessions)
        self.proj["sessions"] = sessions
        self.proj["scan_manifest"] = new_manifest
        self.proj["pointing_tol_pct"] = use_pct
        self.proj["group_tol_pct"] = use_pct
        # v3.0.57：新建项目首次扫描后按帧组自动定「使用暗平」（一次性）
        if self._auto_calib:
            self._auto_calib = False
            self._apply_auto_flat_dark()
        self._refresh_stat()
        self._refresh_inherit_hint()

        # 提示文案：说清楚是首次 / 增加了多少 / 减少了多少
        if is_first:
            msg = "识别 %d 个分组、共 %d 帧原始帧" % (len(sessions), total)
            if sug is not None:
                msg += "。位移门槛已按素材自动建议为视场 %g%%" % sug
        else:
            bits = []
            if added:
                bits.append("增加 %d 帧" % len(added))
            if removed:
                bits.append("减少 %d 帧" % len(removed))
            msg = ("素材%s（现共 %d 帧、%d 个分组）→ 已按"
                   "「尺寸 → 滤镜 → 位移」重新分组，门槛取门槛框里的 %g%%"
                   % ("，".join(bits) or "有变化", total, len(sessions), use_pct))
        self._success("扫描完成", msg, 4200 if sug is not None else 3500)

        # v3.0.61 / v3.1.2：扫完检查「按三级规则会分成几组」——有就弹窗问是否重组
        QTimer.singleShot(300, self._check_pointing_split)

    def _resplit_by_tol(self, pct, why=""):
        """★ 只按新门槛**重算第三层（位移）** → 分组变了才落盘（v3.1.3）。

        为什么只重算第三层：尺寸 / 滤镜这两层跟门槛值无关，重算结果必然一样；
        门槛只影响「同一 (尺寸, 滤镜) 桶内怎么按坐标聚簇」。效果上等价于重算
        三级分组，但省掉大量重复读数。

        返回 True 表示分组**真的变了**并已落盘。
        """
        sessions = (self.proj or {}).get("sessions") or []
        if not sessions:
            return False
        try:
            new = pm.split_sessions_by_pointing(sessions, tol_pct=pct)
        except Exception:
            return False
        changed = self._groups_differ(sessions, new)
        # 无论变没变，都把「本次用的门槛」记下来（下次判断「改没改」以它为准）
        self.proj["group_tol_pct"] = pct
        self.proj["pointing_tol_pct"] = pct
        if not changed:
            self._info("分组不变",
                       "%s：按视场 %g%% 重算，分组结果没有变化" % (why or "门槛", pct),
                       3000)
            return False
        self.proj["sessions"] = new
        self._fill_sessions(new)
        self._refresh_stat()
        self._refresh_inherit_hint()
        self._success("已重新分组（尺寸 → 滤镜 → 位移）",
                      "%d 个帧组 → %d 组（位移门槛：视场 %g%%)"
                      % (len(sessions), len(new), pct), 4000)
        return True

    @staticmethod
    def _groups_differ(a, b):
        """两组 sessions 的**分组结果**是否不同（只比「哪些帧在哪一组」）。"""
        def sig(sess):
            out = []
            for s in (sess or []):
                if not isinstance(s, dict):
                    continue
                fr = s.get("frames") or []
                keys = sorted(pm._frame_key((f or {}).get("path")
                                            if isinstance(f, dict) else f)
                              for f in fr)
                out.append(tuple(k for k in keys if k))
            out.sort()
            return out
        try:
            return sig(a) != sig(b)
        except Exception:
            return True

    def _info(self, title, content, ms=2500):
        """弹一条 InfoBar 提示（统一出口，失败静默）。"""
        try:
            InfoBar.info(title, content, duration=ms,
                         position=InfoBarPosition.TOP, parent=self)
        except Exception:
            pass

    def _success(self, title, content, ms=3000):
        try:
            InfoBar.success(title, content, duration=ms,
                            position=InfoBarPosition.TOP, parent=self)
        except Exception:
            pass

    def _frame_paths_of(self, proj):
        """取项目里所有帧的路径集合（用于判断「有没有新素材」）。"""
        out = set()
        for s in ((proj or {}).get("sessions") or []):
            if not isinstance(s, dict):
                continue
            for f in (s.get("frames") or []):
                p = (f or {}).get("path") if isinstance(f, dict) else f
                if p:
                    out.add(str(p))
        return out

    # ------------------------------------------------------------------ #
    # 指向分裂检测与拆分（v3.0.61）
    # ------------------------------------------------------------------ #
    def _split_report(self, sessions):
        """★ 跨组一次性检测「扫描结果会分成几组」（v3.1.2 重写）。

        ⚠️ 老版本是 `for s in sessions` **逐帧组各自检测**——只能看出「某个帧组
        里混了两个指向」，而「两个帧组分别用了不同画幅 / 不同滤镜」这种跨组问题
        完全看不见。现在改为：

          · 把所有帧组里的帧**汇总**，调 `pm.detect_pointing_split()` 一次，
            它内部走 `pm.group_frames()` 统一入口（尺寸 → 滤镜 → 位移 + 剔孤立
            尺寸），与表格「重新分组」、一键执行**同一口径**；
          · 返回 (report, 帧组数)，report 为 None 表示「就是 1 组、没问题」。

        视场由每帧头里的 FOCALLEN / XPIXSZ 现算（用户明确：不许写死视场），
        门槛百分比取项目设置（见 `_tol_pct`）。
        """
        tol = self._tol_pct()
        frames = []
        for s in (sessions or []):
            if not isinstance(s, dict):
                continue
            for f in (s.get("frames") or []):
                if isinstance(f, dict) and f.get("path"):
                    frames.append(f)
        if len(frames) < 2:
            return None, len(sessions or [])
        try:
            rep = pm.detect_pointing_split(frames, tol_pct=tol)
        except Exception:
            return None, len(sessions or [])
        if not rep.get("has_split"):
            return None, len(sessions or [])
        return rep, len(sessions or [])

    def _tol_pct(self):
        """当前项目的天区分组门槛（视场百分比）。控件没建好时读 proj。"""
        try:
            return pm.normalize_pointing_tol(self.tol_edit.text())
        except Exception:
            pass
        try:
            return pm.normalize_pointing_tol((self.proj or {}).get("pointing_tol_pct"))
        except Exception:
            return pm.DEFAULT_POINTING_TOL_PCT

    def _resplit_pointing(self):
        """「重新分组」按钮 —— **只做门槛改动判断**（v3.1.3 重写）。

        用户口径（2026-10-09）：
          · 比门槛框里的数值**有没有改过**（与「上次算分组时用的值」比）；
          · **改过** → 重算第三层（位移）分组，**变了才变**；
          · **没改** → 什么都不做，提示「门槛未改动，分组不变」。

        不重新读盘（素材增减该走「扫描」这条路）。
        """
        if self.proj is None:
            return
        sessions = self.proj.get("sessions") or []
        if not sessions:
            self._info("还没扫描", "请先点「扫描」读取帧组", 2000)
            return
        cur_pct = self._tol_pct()
        # 把框里的写法规格化（'50' → '50'，'50.0' → '50'），避免光标位置歧义
        try:
            self.tol_edit.setText("%g" % cur_pct)
        except Exception:
            pass
        if not pm.tol_changed(self.proj, cur_pct):
            self._info("门槛未改动",
                       "门槛框还是上次算分组用的视场 %g%%，分组保持不变" % cur_pct,
                       3000)
            return
        self._resplit_by_tol(cur_pct, why="门槛已从视场 %g%% 改为 %g%%"
                             % (pm.group_tol_pct_of(self.proj), cur_pct))

    def _check_pointing_split(self):
        """扫描结束后检查「按三级规则会分成几组」—— 不止 1 组就弹窗提醒（v3.1.2）。

        ⚠️ 老版本口径与表格 / 一键执行**对不上**：它只按坐标聚簇、且逐帧组各自
        检测，看不到尺寸 / 滤镜造成的分组；文案却写「按天区重组」，而按下去的
        动作走的是三级口径 —— 说的和做的不是一回事。v3.1.2 起统一：
        检测与动作都走 `pm.group_frames()`（三级唯一入口）。

        用户口径：
          · 判据 = 三级规则分组后不止 1 组（尺寸不同 / 滤镜不同 / 位移超门槛，
            任一即可），视场由帧头现算；
          · 扫描完只提醒，重组要用户手动点；
          · 重组只在项目内存里做，硬盘上的原始素材不动。
        """
        if self.proj is None:
            return
        sessions = self.proj.get("sessions") or []
        rep, n_sess = self._split_report(sessions)
        if not rep:
            return

        reason_txt = {
            "size": "画幅尺寸不同",
            "filter": "滤镜不同",
            "pointing": "拍摄指向（位移）超出门槛",
        }.get(rep.get("split_reason") or "", "素材属性不同")

        cl = rep.get("clusters") or []
        detail = "、".join(
            "第%d组 %d 帧%s" % (i, c.get("count", 0),
                             ("（%s）" % c.get("size_text"))
                             if c.get("size_text") else "")
            for i, c in enumerate(cl[:8], 1))
        if len(cl) > 8:
            detail += "、… 另有 %d 组" % (len(cl) - 8)

        src = "帧头" if rep.get("fov_source") == "header" else "默认"
        extra = ""
        if rep.get("n_dropped"):
            extra += "（另有 %d 帧按「孤立尺寸」排除，不参与分组）" % rep["n_dropped"]
        if rep.get("n_no_coord"):
            extra += "（另有 %d 帧无坐标）" % rep["n_no_coord"]

        msg = ("按「尺寸 → 滤镜 → 位移」三级规则分组，这次扫描的 %d 个帧组、"
               "共 %d 帧会分成 **%d 组**（主要因为%s）：\n\n· %s\n\n"
               "门槛：位移超过视场 %g%%（视场按%s算）%s\n\n"
               "要不要现在按这个口径重新分组？（同一组的帧合成一大组，"
               "硬盘上的原始素材不动）"
               % (n_sess, rep.get("n_total", 0), rep.get("n_clusters", 0),
                  reason_txt, detail, rep.get("tol_pct", 0), src, extra))
        box = self._msgbox("扫描结果会分成 %d 组" % rep.get("n_clusters", 0), msg,
                           yes="按此口径重组", cancel="暂不处理")
        # v3.0.63：这里原来有一句把 yesButton 的 clicked 信号整个 disconnect 掉的代码，
        # 它连 qfluentwidgets MessageBox 里 yesButton 默认的 accept() 也一并断掉了 ——
        # 点「按天区重组」按钮不会关闭对话框（exec 不返回，看着像没反应），
        # 点「暂不处理」/× 关闭时 exec 返回 0，于是两条路都不触发重组。
        # 现改为与「删除项目」一致：不做任何信号处理，直接靠 exec() 真假判断。
        # 第三个选项：硬盘上真正建子文件夹——挂在「暂不处理」的菜单上太绕，
        # 改用 InfoBar 在拆分后再给一次「去硬盘分」的入口（见 _split_in_project）。
        if box.exec():
            self._split_in_project()

    def _split_in_project(self):
        """方案①：不动硬盘，只在项目内存里**按天区重组成 N 大组**（v3.0.62）。

        v3.0.61 初版是「在每个帧组内部一分为二」，于是 15 个批次组被切成 29 个小组；
        用户实测后指出「不是只有 2 片（2 大组）吗」——本版改为**跨组重组**：
        把所有帧汇总后一次性按坐标聚簇，同一片天区合成一个大组（见
        `pm.split_sessions_by_pointing`）。硬盘上的原始素材一动不动。
        """
        if self.proj is None:
            return
        sessions = self.proj.get("sessions") or []
        pct = self._tol_pct()
        new = pm.split_sessions_by_pointing(sessions, tol_pct=pct)
        # v3.1.3：重组完把「本次用的门槛」记下来 —— 下次「重新分组」按钮据此判断
        # 用户有没有再改过门槛框。
        self.proj["group_tol_pct"] = pct
        self.proj["pointing_tol_pct"] = pct
        if not self._groups_differ(sessions, new):
            self._info("无需重组",
                       "按「尺寸 → 滤镜 → 位移」三级规则，分组结果没有变化", 2500)
            return
        self.proj["sessions"] = new
        self._fill_sessions(new)
        self._refresh_stat()
        self._refresh_inherit_hint()
        self._success(
            "已按三级口径重组",
            "%d 个帧组 → %d 组（尺寸 → 滤镜 → 位移；硬盘上的原始素材没有动）。\n"
            "一键执行会为每组各出一张成品。"
            % (len(sessions), len(new)), 5000)

    def _split_on_disk(self, session):
        """方案②：在硬盘上把该分组的帧按指向分到 pointing_1 / pointing_2 子文件夹。

        用户口径：移动位置会让已有堆栈记录对不上——「不用管记录对不对得上」，
        所以这里只提醒一次，确认后就移动（`os.replace`，同盘不复制）。
        """
        if self.proj is None or not isinstance(session, dict):
            return
        rep = pm.detect_pointing_split(session.get("frames") or [],
                                       tol_pct=self._tol_pct())
        if not rep.get("has_split"):
            try:
                InfoBar.info("无需拆分", "这个分组没有检测到多个指向",
                             duration=2000, position=InfoBarPosition.TOP,
                             parent=self)
            except Exception:
                pass
            return
        cl = rep.get("clusters") or []
        folder = session.get("dir") or ""
        box = self._msgbox(
            "按坐标拆分到文件夹",
            "将在这个分组所在目录下新建 pointing_1 / pointing_2 … 子文件夹，\n"
            "把 %d 片天区各自 %s 帧分进去（移动，不复制）：\n\n%s\n\n"
            "注意：移动后已有的堆栈记录会对不上，需要重新扫描。确定要做吗？"
            % (len(cl), "/".join(str(c.get("count", 0)) for c in cl),
               folder or "（未知目录）"),
            yes="开始移动", cancel="取消")
        if not box.exec():
            return
        sessions = self.proj.get("sessions") or []
        moved, new, err = pm.split_frames_into_folders(sessions)
        if err:
            try:
                InfoBar.error("拆分未完成", err, duration=4000,
                              position=InfoBarPosition.TOP, parent=self)
            except Exception:
                pass
        self.proj["sessions"] = new
        self._fill_sessions(new)
        self._refresh_stat()
        self._refresh_inherit_hint()
        if not err:
            try:
                InfoBar.success("已按坐标拆分到文件夹",
                                "移动了 %d 帧，分入 pointing_* 子文件夹" % moved,
                                duration=3500, position=InfoBarPosition.TOP,
                                parent=self)
            except Exception:
                pass

    def _apply_auto_flat_dark(self):
        """按帧组自动定「使用暗平」（v3.0.57；只对新建项目的首次扫描生效）。

        规则在数据层 `pm.auto_use_flat_dark()`：帧组里有 dark（暗场）或 flatdark
        （暗平）任一种 → 开；只有亮场 / 平场 / 偏置 → 关。

        同时写控件与 self.proj：这样「不保存就返回」与「立刻保存」两条路结果一致；
        不重设 `_baseline`——扫描本身已经让项目变脏，返回时的保存询问是预期的
        （与 v3.0.30 起扫描后的行为一致）。
        """
        if self.proj is None:
            return
        try:
            on = bool(pm.auto_use_flat_dark(self.proj))
        except Exception:
            return
        sw = self._w.get("use_flat_dark")
        if sw is not None:
            sw.setChecked(on)
        try:
            self.proj.setdefault("calib", {})["use_flat_dark"] = on
        except Exception:
            pass

    def _fill_sessions(self, sessions=None):
        """帧组树只用「分组」这一层（v3.0.58）。

        旧版每个分组下面还挂一层逐帧明细（文件名 / 单帧曝光等），展开才可见；
        明细信息量低、还把树撑得很难看，用户要求去掉——现在只列分组行。
        `_collect_sessions()` 仍从**数据源**取 frames，不依赖树上的子节点，
        所以去掉子层不影响保存到项目的帧数据。
        """
        if sessions is None:
            sessions = (self.proj or {}).get("sessions", [])
        self.tree.clear()
        for s in sessions:
            top = QTreeWidgetItem(self.tree)
            self._set_group_item(top, s)
        self._sync_tree_height()

    def _sync_tree_height(self):
        """按当前分组数调整帧组树高度（v3.0.58）。

        分组 <=3 → 3 行；4~8 → 跟着长；>8 → 封顶 8 行，树内滚动。
        """
        try:
            n = self.tree.topLevelItemCount()
            self.tree.setFixedHeight(self._tree_height_for(n))
        except Exception:
            traceback.print_exc()

    def _size_text_of(self, s):
        """一行（分组 / 单帧）的画幅文字 → `2160×3840` / `2 种尺寸` / `""`（v3.1.0）。

        取值优先级：
          ① 分组行已填好的 `size_text`（`split_sessions_by_pointing` 三级分组时写入）；
          ② 逐帧读 `NAXIS1/NAXIS2` 统计 —— 只有一种尺寸就显示它，多种显示
             `N 种尺寸`（这种行说明它是旧数据 / 未按三级重分组的组）；
          ③ 都读不到 → 空串。
        """
        txt = str((s or {}).get("size_text") or "").strip()
        if txt:
            return txt
        # 单帧 dict 可能自带 w/h；否则退回读头
        frames = (s or {}).get("frames")
        targets = frames if isinstance(frames, list) else [s]
        sizes = []
        for f in targets:
            if not isinstance(f, dict):
                continue
            w = int(f.get("naxis1") or f.get("width") or 0)
            h = int(f.get("naxis2") or f.get("height") or 0)
            if w <= 0 or h <= 0:
                p = f.get("path")
                if p:
                    try:
                        c = pm.read_fits_cards(p)
                        w = int(float((c.get("NAXIS1") or "0").split("/")[0]))
                        h = int(float((c.get("NAXIS2") or "0").split("/")[0]))
                    except (TypeError, ValueError):
                        w = h = 0
            if w > 0 and h > 0:
                k = "%d×%d" % (w, h)
                if k not in sizes:
                    sizes.append(k)
        if len(sizes) == 1:
            return sizes[0]
        if len(sizes) > 1:
            return "%d 种尺寸" % len(sizes)
        return ""

    def _set_group_item(self, item, s):
        item.setText(0, pm.FRAME_KINDS.get(s.get("kind"), s.get("kind") or "light"))
        # v3.1.0：第 1 列「画幅」= 三级分组的**第一级**。分组行直接取
        # `size_text`（split_sessions_by_pointing 填好）；老数据 / 未分组行
        # 没有这个字段 → 退回逐帧尺寸统计（同尺寸显示 `2160×3840`，
        # 多尺寸显示 `N 种尺寸`），保证任何行都不会空着。
        item.setText(1, self._size_text_of(s))
        item.setText(2, str(s.get("filter") or ""))
        item.setText(3, str(s.get("exposure") or 0))
        item.setText(4, str(s.get("count") or len(s.get("frames", []))))
        item.setText(5, str(s.get("gain") or 0))
        item.setText(6, str(s.get("temp") or 0))
        item.setText(7, str(s.get("date") or ""))
        # v3.0.59：目录列显示相对「原始素材目录」的短写法
        #（根目录本身 = `..\`，子文件夹 = `..\名字`），不再铺一长串绝对路径把
        #  后面的列全挤掉。完整路径仍存在 UserRole 里，右键「打开文件夹」用它。
        # v3.0.62：按天区重组的组跨多个文件夹时，`dir` 是「xx 等 N 个文件夹」
        #  概览串 —— 那种情况不做相对化（它不是真路径，rel_dir_display 也认不出）。
        dirv = s.get("dir") or ""
        if " 等 " in dirv:
            shown = dirv
        else:
            shown = self._dir_display(dirv)
        item.setText(8, shown)
        item.setText(9, str(s.get("note") or ""))
        item.setData(0, Qt.UserRole, dict(s))

    def _source_root(self):
        """当前「原始素材目录」（帧组卡目录框里的值）——目录列短写法的基准。"""
        try:
            return (self.raw_dir_edit.text() or "").strip()
        except Exception:
            return ""

    def _dir_display(self, folder):
        """分组目录 → 界面短写法（v3.0.59）。"""
        return pm.rel_dir_display(folder, self._source_root())

    def _set_frame_item(self, item, fr):
        item.setText(0, pm.FRAME_KINDS.get(fr.get("kind"), fr.get("kind") or "light"))
        item.setText(1, self._size_text_of(fr))
        item.setText(2, str(fr.get("filter") or ""))
        item.setText(3, str(fr.get("exposure") or 0))
        item.setText(4, "")
        item.setText(5, str(fr.get("gain") or 0))
        item.setText(6, str(fr.get("temp") or 0))
        item.setText(7, str(fr.get("date") or ""))
        item.setText(8, str(fr.get("name") or ""))
        item.setText(9, "")
        item.setData(0, Qt.UserRole, dict(fr))

    def _collect_sessions(self):
        """从帧组树回读分组清单（v3.0.58 改从数据源取 frames）。

        树自 v3.0.58 起只列分组、不再挂逐帧子节点，所以**不能**再从子节点收
        frames——否则每组都会被收成空帧、`count` 归零，项目里的帧数据就丢了。
        frames 与 count 一律沿用分组行 `Qt.UserRole` 里存的那份原始 dict
        （由 `_set_group_item` 写入，来自扫描结果 / 项目存档，始终是完整的）。
        """
        out = []
        for i in range(self.tree.topLevelItemCount()):
            top = self.tree.topLevelItem(i)
            s = dict(top.data(0, Qt.UserRole) or {})
            frames = s.get("frames") or []
            if not isinstance(frames, list):
                frames = []
            s["frames"] = frames
            s["count"] = len(frames) or int(s.get("count") or 0)
            out.append(s)
        return out

    def _delete_selected(self):
        """移除选中的分组（v3.0.58）。

        **只从项目的帧组清单里移除，不碰硬盘上的任何文件**（用户明确要求：
        「删除的是原始帧数据库包含的范围，不要删除硬盘文件」）。移除后重扫
        一次素材目录即可恢复。

        旧版这里是「删除选中」并**连带清理磁盘文件**，风险高且与用户预期不符，
        本轮一并改掉（树也只列分组，不再有可单独删除的单帧）。
        """
        items = self.tree.selectedItems()
        if not items:
            return
        removed = 0
        for it in items:
            # 树已无子层，选中项一律是顶层分组
            idx = self.tree.indexOfTopLevelItem(it)
            if idx >= 0:
                self.tree.takeTopLevelItem(idx)
                removed += 1
        self._sync_tree_height()
        if self.proj is not None:
            # 保留被移除分组的 frames 数据，供「按分组删除」后再扫回来
            self.proj["sessions"] = self._collect_sessions()
            self._refresh_stat()
            self._refresh_inherit_hint()
        if removed:
            try:
                InfoBar.success(
                    "已移除 %d 个分组" % removed,
                    "仅从项目清单移除，硬盘上的原始文件未改动；"
                    "需要恢复可重新点「扫描」。",
                    duration=3000, position=InfoBarPosition.TOP, parent=self)
            except Exception:
                pass

    def _refresh_stat(self):
        w = self._w
        if self.proj is None or w.get("stat") is None:
            return
        st = pm.project_stats(self.proj)
        # v3.0.27：统计在页头（概览卡省一行）——单行省略 + 全文 tooltip
        self._set_elided(w["stat"],
                         "亮帧 %d · 积分 %.2fh · %s · 创建 %s · 修改 %s"
                         % (st.get("light_frames", 0), st.get("light_hours", 0.0),
                            "/".join(st.get("filters", [])) or "—",
                            self.proj.get("created") or "—",
                            self.proj.get("modified") or "—"), 560)

    def _refresh_inherit_hint(self):
        """帧组卡「已接入亮帧组」摘要（目录级继承，v3.0.14；v3.0.27 由处理卡移来）。

        卡尾注只有一行高度：单行省略 + 全文进 tooltip，不撑高卡片。
        """
        lbl = self._w.get("inherit_hint")
        if lbl is None:
            return
        light_dirs = []
        for s in (self.proj or {}).get("sessions", []):
            if s.get("kind") == "light" and (s.get("dir") or "").strip():
                light_dirs.append(s["dir"].strip())
        dirs = sorted(set(light_dirs))
        if dirs:
            self._set_elided(lbl, "已接入 %d 个亮帧组目录（目录级继承，处理按此分组）：%s"
                                  % (len(dirs), "；".join(dirs)), 1100)
            lbl.setToolTip("已接入 %d 个亮帧组目录（目录级继承）：\n%s"
                           % (len(dirs), "\n".join(dirs)))
        else:
            lbl.setText("尚未在「帧组」扫描到亮帧目录，处理暂无可继承的帧。")
            lbl.setToolTip("")

    def _tree_menu(self, pos):
        """帧组树右键菜单（v3.0.59）。

        在某一行上右键 → 先把该行选中（只选它，避免和左键多选混在一起），
        再弹菜单。「打开文件夹」用资源管理器定位到**该分组自己的目录**
        （不是统一的根目录），选多行时取第一行那一组。
        """
        item = self.tree.itemAt(pos)
        if item is None:
            return
        self.tree.setCurrentItem(item)
        s = item.data(0, Qt.UserRole) or {}
        # v3.0.62：按天区重组后的组可能跨多个文件夹，`dir` 是「xx 等 N 个文件夹」
        # 这种概览串（不是真路径）；真实路径优先取 `open_dir`。
        folder = ""
        if isinstance(s, dict):
            folder = (s.get("open_dir") or s.get("dir") or "").strip()
        if not folder:
            # 目录列显示的是短写法，反查完整路径仍以数据里的 dir 为准
            return
        menu = RoundMenu(parent=self)
        menu.addAction(Action("打开文件夹",
                              triggered=lambda: self._open_folder(folder)))
        # v3.0.61：右键「按坐标拆分到文件夹」——只在真的会分成多组时给入口，
        # 免得单组的分组也看到一条点了没反应的菜单。
        # v3.1.2：判据改走三级统一口径（尺寸 → 滤镜 → 位移），文案按实际原因写。
        if isinstance(s, dict):
            try:
                rep = pm.detect_pointing_split(s.get("frames") or [],
                                               tol_pct=self._tol_pct())
            except Exception:
                rep = {}
            if rep.get("has_split"):
                _why = {"size": "尺寸不同", "filter": "滤镜不同",
                        "pointing": "位移超门槛"}.get(
                            rep.get("split_reason") or "", "")
                menu.addAction(Action(
                    "按坐标拆分到文件夹（%d 组%s）"
                    % (rep.get("n_clusters", 0),
                       "，" + _why if _why else ""),
                    triggered=lambda: self._split_on_disk(s)))
        try:
            menu.exec(self.tree.viewport().mapToGlobal(pos))
        except Exception:
            traceback.print_exc()

    def _open_folder(self, folder):
        """用系统文件管理器打开目录（v3.0.59）。目录不存在时给人话提示。"""
        folder = (folder or "").strip()
        if not folder:
            return
        if not os.path.isdir(folder):
            try:
                InfoBar.warning("目录不存在",
                                "这个分组的目录已经找不到了：\n%s" % folder,
                                duration=3000,
                                position=InfoBarPosition.TOP, parent=self)
            except Exception:
                pass
            return
        try:
            if sys.platform.startswith("win"):
                os.startfile(folder)          # noqa: S606 —— Windows 资源管理器
            elif sys.platform == "darwin":
                subprocess.Popen(["open", folder])
            else:
                subprocess.Popen(["xdg-open", folder])
        except Exception:
            traceback.print_exc()
            try:
                InfoBar.warning("打开失败", "无法打开目录：\n%s" % folder,
                                duration=3000,
                                position=InfoBarPosition.TOP, parent=self)
            except Exception:
                pass

    def _pop_filters(self, btn):
        """「添加」按钮：弹出常用滤镜菜单，点一项就追加到「已用滤镜」（v3.0.30）。

        v3.0.30 前是「下拉框 + 添加按钮」两个控件占一行；并入处理卡后一行要放
        Binning + 已用滤镜两组字段，空间不够，改成按钮直接弹菜单——少一个常驻
        控件，动作反而更短（点按钮 → 点滤镜名，两步）。
        """
        menu = RoundMenu(parent=self)
        for f in pm.FILTER_PRESETS:
            menu.addAction(Action(f, triggered=(
                lambda _checked=False, name=f: self._add_filter(name))))
        try:
            menu.exec(btn.mapToGlobal(btn.rect().bottomLeft()))
        except Exception:
            traceback.print_exc()

    def _add_filter(self, name=None):
        """把滤镜追加到「已用滤镜」输入框（去重，逗号分隔）。"""
        e = self._w.get("filters")
        name = (name or "").strip()
        if not name or e is None:
            return
        cur = [x.strip() for x in e.text().split(",") if x.strip()]
        if name not in cur:
            cur.append(name)
            e.setText(", ".join(cur))

    def _table_to_sessions(self):
        # v3.0.14：已由 _collect_sessions() 取代（读取分组树而非表格）。
        return self._collect_sessions()

    # ---------------- 载入 / 收集 / 保存 ---------------- #
    def load_project(self, proj, auto_scan=False):
        """把项目载入详情页。

        Args:
            auto_scan: True 时（新建项目首次进页）自动触发一次帧组扫描。
        """
        self.proj = proj
        self._auto_calib = bool(auto_scan)   # v3.0.57：新建项目才自动定「使用暗平」
        # v3.1.2：本次扫描要不要跑「位移门槛自适应」（用户第 5 条：只在新建项目
        # 首次扫描 / 有新素材进来时才跑；没有新素材时重新扫描不触发重新分组）
        self._auto_tol = bool(auto_scan)
        self._fill_from_project()
        self._fill_sessions()
        self._goto("overview")
        self._refresh_cover_hint()
        # v3.0.26：记录「刚载入」的界面值快照，作为未保存修改判断的基线
        self._baseline = self._snapshot()
        if auto_scan:
            self.auto_scan_once()

    def auto_scan_once(self):
        """进详情页后自动扫一次帧组目录（v3.0.30）。

        只在「素材目录已填且真实存在」且「当前还没有任何分组」时触发——
        已有分组的项目每次进页都重扫会白等一遍，需要时用户随时可点「扫描」。
        """
        try:
            root = self.raw_dir_edit.text().strip()
        except Exception:
            return
        if not root or not os.path.isdir(root):
            return
        if self.tree.topLevelItemCount() > 0:
            return
        self._scan_clicked()

    # ---------------- 未保存修改与离开确认（v3.0.26） ---------------- #
    def _snapshot(self):
        """把当前界面值 collect 到 proj 副本上并序列化，用于脏比较。

        写副本而非 self.proj，避免判断「有没有改」这件事本身改动数据；
        忽略 modified（collect 每次都会刷新它，会造成永远为脏的假象）。
        """
        if self.proj is None:
            return ""
        try:
            tmp = copy.deepcopy(self.proj)
            if self.collect_to_project(tmp) is None:
                return ""
            tmp.pop("modified", None)
            return json.dumps(tmp, sort_keys=True, ensure_ascii=False, default=str)
        except Exception:
            traceback.print_exc()
            return ""

    def is_dirty(self):
        """当前编辑是否与载入时不一致（有未保存修改）。"""
        if self.proj is None or self._baseline is None:
            return False
        return self._snapshot() != self._baseline

    def confirm_leave(self):
        """离开详情页前的询问（保存 / 不保存 / 取消）。

        Returns:
            bool: True = 可以离开（已保存或用户选择不保存）；False = 用户取消。
        """
        if not self.is_dirty():
            return True
        name = "未命名项目"
        try:
            name = self._w["name"].text().strip() or name
        except Exception:
            pass
        box = self._msgbox("未保存的修改", "「%s」的配置有改动，是否保存？" % name,
                           yes="保存", cancel="不保存")
        choice = {"v": None}
        # 第三态「取消」（继续留在详情页）：Esc / 点遮罩关闭也算取消
        try:
            b_cancel = PushButton("取消", box)
            box.buttonLayout.addWidget(b_cancel)

            def _on_cancel():
                choice["v"] = "cancel"
                box.reject()
            b_cancel.clicked.connect(_on_cancel)
        except Exception:
            traceback.print_exc()
        # 默认的「取消」按钮语义是 reject，这里改成显式「不保存」
        try:
            box.cancelButton.clicked.disconnect()
        except Exception:
            pass

        def _on_discard():
            choice["v"] = "discard"
            box.reject()
        box.cancelButton.clicked.connect(_on_discard)
        res = box.exec()
        if res and choice["v"] is None:
            choice["v"] = "save"
        if choice["v"] == "save":
            self.save()
            return True
        return choice["v"] == "discard"

    def _refresh_cover_hint(self):
        """刷新封面按钮的提示（自定义封面 / 自动封面 / 星空占位）。

        v3.0.30：封面在页头收成了一个图标按钮，没有地方写长提示文字，改成把
        来源写进 tooltip——鼠标停在按钮上就知道这张封面是从哪来的。
        """
        try:
            path, origin = pm.auto_cover(self.proj or {})
        except Exception:
            path, origin = "", ""
        # v3.0.49：已落盘的缩略图优先——界面上真正显示的就是这个文件
        try:
            _cf = (self.proj.get("cover_file") or "").strip()
        except Exception:
            _cf = ""
        if _cf and os.path.isfile(_cf):
            path = _cf
            origin = origin or (self.proj.get("cover_origin") or "默认封面")
        if path and origin:
            msg = "封面：%s（%s）\n点击更换" % (origin, os.path.basename(path))
        elif path:
            msg = "封面：自定义（%s）\n点击更换" % os.path.basename(path)
        else:
            msg = ("封面：未设置，用星空占位（输出目录有成品时会自动取）"
                   "\n点击选择封面图")
        try:
            self.b_cover.setToolTip(msg)
        except Exception:
            pass

    def _fill_from_project(self):
        p = pm.normalize_project(self.proj or {})
        self.proj = p
        g = p.get("gear", {}) or {}
        c = p.get("calib", {}) or {}
        o = p.get("output", {}) or {}
        pr = p.get("process", {}) or {}
        w = self._w
        # v3.0.30：项目名 / 拍摄设备名搬到页头，只读显示（改名入口不在本页）；
        # 天体信息与标签界面下线，数据层保留旧值、本页不再读写。
        self.head_name.setText(p.get("name") or "未命名项目")
        self.head_gear.setText(g.get("telescope") or "")
        self._cover_path = p.get("cover") or ""
        try:
            self.raw_dir_edit.setText(p.get("raw_dir") or "")   # v3.0.16：原始素材目录回填
        except Exception:
            pass
        try:   # v3.0.65：天区门槛回填（没存过 → 显示默认 50）
            self.tol_edit.setText("%g" % pm.normalize_pointing_tol(
                p.get("pointing_tol_pct")))
        except Exception:
            pass
        st = pm.project_stats(p)
        # v3.0.27：统计挪到页头（概览卡省一行）——单行省略，全文进 tooltip
        self._set_elided(w["stat"],
                         "亮帧 %d · 积分 %.2fh · %s · 创建 %s · 修改 %s"
                         % (st.get("light_frames", 0), st.get("light_hours", 0.0),
                            "/".join(st.get("filters", [])) or "—",
                            p.get("created") or "—", p.get("modified") or "—"),
                         560)
        # 器材：只回填「会被堆栈引擎读到」的 4 项（暗场匹配三判据 + 滤镜分组）。
        # 相机类型 / 型号 / 传感器 / 像元 / 偏置 / 口径 / 焦距 / 焦比 / 赤道仪 /
        # 导星界面已下线，数据层字段保留，改别的字段时不会覆盖它们。
        w["gain"].setValue(int(g.get("gain") or 0))
        w["sensor_temp"].setValue(float(g.get("sensor_temp") or 0))
        w["binning"].setCurrentText(str(g.get("binning") or 1))
        w["filters"].setText(", ".join(g.get("filters") or []))
        w["calib_mode"].setCurrentText({"library": "主校准库", "session": "同批帧",
                                        "off": "不校准"}.get(c.get("mode"), "主校准库"))
        w["dark_lib"].setText(c.get("dark_lib") or "")
        w["flat_lib"].setText(c.get("flat_lib") or "")
        w["bias_lib"].setText(c.get("bias_lib") or "")
        w["use_flat_dark"].setChecked(bool(c.get("use_flat_dark")))
        w["match_temp_tol"].setValue(float(c.get("match_temp_tol") or 0))
        w["match_gain_tol"].setValue(int(c.get("match_gain_tol") or 0))
        w["match_exp_tol"].setValue(float(c.get("match_exp_tol") or 0))
        w["out_dir"].setText(o.get("dir") or "")
        w["save_fits"].setChecked(bool(o.get("save_fits")))
        w["save_png"].setChecked(bool(o.get("save_png")))
        w["save_report"].setChecked(bool(o.get("save_report")))
        w["keep_process"].setChecked(bool(o.get("keep_process")))
        w["process_dir"].setText(o.get("process_dir") or "")
        w["screen"].setCurrentText(pm.SCREEN_LEVELS.get(pr.get("screen"),
                                                       pm.SCREEN_LEVELS["balanced"]))
        w["align"].setCurrentText(pm.ALIGN_VALUES.get(pr.get("align"),
                                                     pm.ALIGN_VALUES["similarity"]))
        w["align_strategy"].setCurrentText(
            pm.ALIGN_STRGY_VALUES.get(pr.get("align_strategy"),
                                      pm.ALIGN_STRGY_VALUES["chain"]))
        w["stack"].setCurrentText(pm.STACK_VALUES.get(pr.get("stack"),
                                                      pm.STACK_VALUES["kappa"]))
        w["ref"].setCurrentText(pm.REF_VALUES.get(pr.get("ref"),
                                                  pm.REF_VALUES["best"]))
        w["ref_frame"].setText(pr.get("ref_frame") or "")
        w["kappa"].setText(pm.norm_kappa(pr.get("kappa")))          # v3.0.23
        w["kappa_iters"].setText(pm.norm_kappa(pr.get("kappa_iters")))
        # v3.0.57：缺省兜底同步改为「不分段」（与新建默认一致）
        w["seg"].setCurrentText(pr.get("seg") or pm.SEG_TEXTS[-1])
        w["seg_min_frac"].setCurrentText(str(pr.get("seg_min_frac") or "0.80"))
        cv = pr.get("canvas")
        w["canvas"].setCurrentText(cv if cv in pm.CANVAS_VALUES.values()
                                   else pm.CANVAS_VALUES["min"])
        w["min_cover"].setText(str(pr.get("min_cover") or ""))
        w["parallel"].setCurrentText(pm.PAR_VALUES.get(pr.get("parallel"),
                                                       pm.PAR_VALUES["balanced"]))
        w["gpu"].setCurrentText(pm.GPU_VALUES.get(pr.get("gpu"),
                                                  pm.GPU_VALUES["auto"]))
        w["kappa_low"].setText(str(pr.get("kappa_low") or ""))
        w["kappa_high"].setText(str(pr.get("kappa_high") or ""))
        w["robust_sigma"].setChecked(bool(pr.get("robust_sigma")))
        w["sky_norm"].setChecked(bool(pr.get("sky_norm")))
        w["sky_norm_mode"].setCurrentText(
            "乘性缩放" if pr.get("sky_norm_mode") == "mul" else "加性平移")

    def collect_to_project(self, target=None):
        """把界面控件的值写回 project dict（不落盘）。

        Args:
            target: 可选的目标 dict；不给则写入 self.proj。v3.0.26 起支持写副本，
                供 _snapshot 做「有没有改过」的比较（不污染主数据）。
        """
        if self.proj is None:
            return None
        w = self._w
        p = self.proj if target is None else target
        p["raw_dir"] = self.raw_dir_edit.text().strip()   # v3.0.16：原始素材目录
        # v3.0.65：天区分组门槛（视场百分比，默认 50）——每项目各自记
        try:
            p["pointing_tol_pct"] = pm.normalize_pointing_tol(self.tol_edit.text())
        except Exception:
            pass
        # v3.0.30：name / target.* / tags / status 在本页已无编辑入口——一律保留
        # 原值不覆盖（改别的字段时不会把这些记录冲掉）；封面仍由本页页头按钮管理。
        p["cover"] = self._cover_path
        g = p.setdefault("gear", {})
        # 器材只写回会被引擎读到的 4 项；其余 11 项界面下线，保持原值。
        g["gain"] = int(w["gain"].value())
        g["sensor_temp"] = float(w["sensor_temp"].value())
        try:
            g["binning"] = int(w["binning"].currentText())
        except ValueError:
            g["binning"] = 1
        g["filters"] = [x.strip() for x in w["filters"].text().split(",") if x.strip()]
        c = p.setdefault("calib", {})
        c["mode"] = {"主校准库": "library", "同批帧": "session",
                     "不校准": "off"}.get(w["calib_mode"].currentText(), "library")
        c["dark_lib"] = w["dark_lib"].text().strip()
        c["flat_lib"] = w["flat_lib"].text().strip()
        c["bias_lib"] = w["bias_lib"].text().strip()
        c["use_flat_dark"] = bool(w["use_flat_dark"].isChecked())
        c["match_temp_tol"] = float(w["match_temp_tol"].value())
        c["match_gain_tol"] = int(w["match_gain_tol"].value())
        c["match_exp_tol"] = float(w["match_exp_tol"].value())
        o = p.setdefault("output", {})
        o["dir"] = w["out_dir"].text().strip()
        o["save_fits"] = bool(w["save_fits"].isChecked())
        o["save_png"] = bool(w["save_png"].isChecked())
        o["save_report"] = bool(w["save_report"].isChecked())
        o["keep_process"] = bool(w["keep_process"].isChecked())
        o["process_dir"] = w["process_dir"].text().strip()
        pr = p.setdefault("process", {})
        pr["screen"] = {v: k for k, v in pm.SCREEN_LEVELS.items()}.get(
            w["screen"].currentText(), "balanced")
        pr["align"] = {v: k for k, v in pm.ALIGN_VALUES.items()}.get(
            w["align"].currentText(), "similarity")
        pr["align_strategy"] = {v: k for k, v in pm.ALIGN_STRGY_VALUES.items()}.get(
            w["align_strategy"].currentText(), "chain")
        pr["stack"] = {v: k for k, v in pm.STACK_VALUES.items()}.get(
            w["stack"].currentText(), "kappa")
        pr["ref"] = {v: k for k, v in pm.REF_VALUES.items()}.get(
            w["ref"].currentText(), "best")
        pr["ref_frame"] = w["ref_frame"].text().strip()
        pr["kappa"] = pm.norm_kappa(w["kappa"].text())              # v3.0.23
        pr["kappa_iters"] = pm.norm_kappa(w["kappa_iters"].text())
        pr["seg"] = w["seg"].currentText()
        pr["seg_min_frac"] = w["seg_min_frac"].currentText()
        cv = w["canvas"].currentText()
        pr["canvas"] = cv if cv in pm.CANVAS_VALUES.values() else pm.CANVAS_VALUES["min"]
        pr["min_cover"] = w["min_cover"].text().strip()
        pr["parallel"] = {v: k for k, v in pm.PAR_VALUES.items()}.get(
            w["parallel"].currentText(), "balanced")
        pr["gpu"] = {v: k for k, v in pm.GPU_VALUES.items()}.get(
            w["gpu"].currentText(), "auto")
        pr["kappa_low"] = w["kappa_low"].text().strip()
        pr["kappa_high"] = w["kappa_high"].text().strip()
        pr["robust_sigma"] = bool(w["robust_sigma"].isChecked())
        pr["sky_norm"] = bool(w["sky_norm"].isChecked())
        pr["sky_norm_mode"] = ("mul" if w["sky_norm_mode"].currentText() == "乘性缩放"
                               else "add")
        p["sessions"] = self._table_to_sessions()
        p["modified"] = time.strftime("%Y-%m-%d %H:%M")
        pm.project_stats(p)
        return p

    def save(self):
        try:
            p = self.collect_to_project()
            if p is None:
                return
            ok = (self.lib._save() if self.lib is not None
                  else pm.save_library([p]))
            if ok:
                self._baseline = self._snapshot()   # v3.0.26：保存后不再是「有改动」
                self.onSaved.emit(p)
            else:
                self._msgbox("保存失败", "项目库写入失败，请检查配置目录权限。",
                             hide_cancel=True).exec()
        except Exception:
            traceback.print_exc()
