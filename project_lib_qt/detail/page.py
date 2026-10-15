# -*- coding: utf-8 -*-
"""project_lib_qt.detail.page —— 详情页骨架与组装。

`_DetailBase` 承载三样东西：
  ① 对外信号（onSaved / onBack）、状态常量 STATUS 与 `__init__`；
  ② 页面级通用动作（一键执行、跳页、ESC 事件过滤）；
  ③ 表单小工具（`_edit`/`_combo`/`_card` 等控件工厂）与轻提示（`_info`/`_success`）。

`ProjectDetailView` 由四个职责 mixin + 本基类组装而成，方法集合与拆分前一致。
各 mixin 的职责见其所在模块的 docstring。

（自 `project_lib_qt/detail.py` 拆分而来；对外接口由包 `__init__` 统一再导出。）
"""
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFileDialog, QGridLayout, QVBoxLayout, QWidget
from qfluentwidgets import (CardWidget, ComboBox, DoubleSpinBox, InfoBar,
                            InfoBarPosition, SpinBox, StrongBodyLabel, SwitchButton)
from qt_ui_kit import (Edit, Lbl, PBtn, TTBtn, accent_text_color,
                       make_message_box, make_scroll_area)

import ui_metrics as M

from ..style import FORM_COL_GAP, FORM_CTRL_H, FORM_ICON_W, FORM_ROW_GAP
from ..widgets import FormGrid, _BtnRow, _icon
from .build import _BuildMixin
from .loadsave import _LoadSaveMixin
from .scan import _ScanMixin
from .tree import _TreeMixin


class _DetailBase(QWidget):
    """骨架基类：信号 / 状态 / `__init__` / 通用动作 / 表单小工具。"""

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


class ProjectDetailView(_BuildMixin, _ScanMixin, _TreeMixin, _LoadSaveMixin,
                        _DetailBase):
    """单个项目的详细配置（v3.0.30 结构重构；v3.1.27 下栏改左右分栏）。

    页头保留「返回 / 面包屑 / 项目名 / 改名 / 器材 / 封面 / 统计」，正文两段：

      · **上栏 = 帧组整行**（目录行 + 分组树，树高封顶 6 行，v3.1.27）；
      · **下栏 = 左「成品预览 + 成品切换卡条」｜右「处理 / 输出」两卡竖排**
        （v3.1.27 改版；原先是「处理 | 输出」并排，处理卡字段数是输出卡的 5 倍
        却强制等高，输出卡下方空一大片）。分步执行卡与进度后续接在输出卡下方。

    处理卡自身拆成「常显四项 + 高级参数折叠区」（详见 `build._page_process`）。
    底栏 = 保存 + 一键执行本项目。

    方法按职责分散在四个 mixin（各自模块 docstring 已注明），本类只负责组装；
    对调用方而言 `ProjectDetailView` 的方法集合与拆分前完全一致。
    """
