# -*- coding: utf-8 -*-
"""project_lib_qt.detail.build_sessions —— 帧组卡的表格/树、目录行与扫描态。

（v3.1.134 自 `build.py` 拆出；正文逐行搬运，逻辑未改。）

包含：树的深色配色（`_TreeBranchStyle` 的用法）、行高常量、高度自适应、
目录行重排、扫描时按钮态、以及判定档位的提示文案。
本文件的 `_SessionsMixin` 由 `page.ProjectDetailView` 组装。
"""
from i18n import t  # i18n
import traceback

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QAbstractItemView, QHBoxLayout, QHeaderView,
                               QProgressBar, QTreeWidget, QVBoxLayout, QWidget)

from qfluentwidgets import BodyLabel, CaptionLabel, LineEdit

from qt_ui_kit import Lbl, install_fluent_scrollbars

import project_model as pm
import ui_metrics as M

from ..style import (FORM_BTN_W_DEL, FORM_BTN_W_RESPLIT, FORM_BTN_W_SCAN,
                     FORM_CTRL_H, FORM_LABEL_W, FORM_PATH_MIN_W, FORM_PATH_W,
                     SCAN_BAR_W, TOL_HINT_W)
from ..widgets import _BtnRow
from .build import _FlowRow, _HintLink, _TreeBranchStyle


class _SessionsMixin:
    """帧组卡：目录行重排、树样式与高度、扫描态、判定档位提示。"""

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
        base = (t("识别引擎坏帧剔除强度：严格只留最干净帧，"
                "粗略尽量多留帧、容忍瑕疵"))
        try:
            lv = self._screen_level_key(self._w["screen"].currentText())
        except Exception:
            return base
        eff = pm.screen_params(lv)
        mark = t("（已自定义）") if pm.screen_presets().get(lv) else ""

        def _v(key):
            v = eff.get(key)
            if v is None:
                return t("不判")
            if v is True:
                return t("开")
            if v is False:
                return t("关")
            return v

        brief = t("最少星点 %s，FWHM %s~%s，过曝占比 %s，天光 %s") % (
            _v("min_stars"), _v("fwhm_min"), _v("fwhm_max"),
            _v("max_sat_ratio"), _v("max_sky_bg"))
        return (t("%s\n当前「%s」档%s：%s\n（共 %d 项参数，逐项调整见顶部"
                "「④ 全局设置」）")
                % (base, pm.SCREEN_LEVELS[lv], mark, brief,
                   len(pm.SCREEN_PARAM_SPECS)))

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
        """按「可见行数」折算帧组树高度（v3.0.58；v3.1.27 上限 12 → 6 行；
        **v3.1.52 6 → 5 行**）。

        行少时只占 3 行（保持紧凑，不白占纵向空间）；行多时逐行长高，
        **封顶 5 行**——再多由树自身滚动，整页不被撑高。
        v3.1.27：用户 2026-10-15 定案把上限从 12 行收到 6 行 —— 下栏改「左预览 |
        右三卡竖排」后纵向很紧，树满 12 行要占 372px，收成 6 行只需 204px（省
        168px）；代价是分组数多于 6 时要在树内滚动。
        v3.1.52：用户 2026-10-17 报「最大化出现滚动条、成品卡条被挤下去」——实测
        左列四卡 907px > 可视 840px。输出卡四个开关下线省 64 + 运行日志省 40 之后
        还差一点余量，这里再收一行（204 → 176），整页落在 811px，最大化不再滚。
        v3.1.9 起「行数」= 分组行 + 展开后的**文件夹子行**（见 `_sync_tree_height`），
        所以按可见行数折算，而不是数顶层分组。
        """
        rows = max(3, min(int(rows), 5))
        return self.TREE_HEAD_H + self.TREE_ROW_H * rows + self.TREE_PAD_H

    # 目录行换行阀值（v3.1.43 定性；v3.1.79 重新实测）
    #
    # v3.1.79 起扫描进度条另起一行（row3），目录行只剩
    # 「标签 + 路径框 + 扫描」+「门槛组 + 建议字 + 两个按钮」，需求宽重算：
    #   · 单行不含建议字 = 820（路径框取下限 152）
    #   · 单行含建议字   = 968（= 820 + 建议字 136 + 间距 4 + 余量）
    # 两个数都是量的 `layout.minimumSize()`，不是估的。
    _DIR_ROW_MIN = 820
    _DIR_ROW_HINT = 968

    def _dir_relayout(self):
        """目录行按可用宽自动换行 —— 宁可多一行，不压任何控件（v3.1.43）。

        三档（数值见类头注释，v3.1.79 实测）：

          · 宽 ≥ 968 —— 单行，含「建议区间」小字；
          · 820 ~ 968 —— 单行，建议小字不参与布局（它 136 宽，会把整行顶爆）；
          · < 820 —— 「天区门槛 + 输入 + % 视场 + 重新分组 + 移除分组」整组
            换到第 2 行，第 1 行只留「标签 + 路径框 + 扫描按钮」。

        ★ 扫描进度条与「已读 N 帧」**不在这一行**（v3.1.79 起在 row3）：它们
        一出现就占 204px，只能从路径框身上砍 —— 用户看到的就是「扫描时进度条
        把后面的内容往右推」。分出去之后，扫描前后这一行宽度完全一致。

        每次清空两个布局重加：反复切换时弹簧会累积，行距会越拉越怪。
        """
        if not hasattr(self, "_dir_row1"):
            return
        w = self._dir_rowbox.width()
        # 还没显示 / 还没布局时宽度是 QWidget 默认的 640 —— 会被误判成窄窗口，
        # 先按宽窗口摆，真尺寸到了 resizeEvent 再来一次（避免进页面闪一下两行）。
        if w <= 0 or not self._dir_rowbox.isVisible():
            w = 9999
        narrow = w < self._DIR_ROW_MIN
        show_hint = w >= self._DIR_ROW_HINT
        if (narrow == self._dir_narrow
                and show_hint == getattr(self, "_dir_show_hint", None)):
            return
        self._dir_narrow = narrow
        self._dir_show_hint = show_hint
        l1, l2 = self._dir_row1.layout(), self._dir_row2.layout()
        for lay in (l1, l2):
            while lay.count():
                lay.takeAt(0)            # 只摘布局项，控件本身不受影响
        head = [self._dir_lb_raw, self._dir_pathbox, self.scan_btn]
        tail = [self._dir_lb_tol, self.tol_edit, self._dir_lb_pct]
        if show_hint:
            tail.append(self.tol_hint)
        tail += [self._dir_b_tol, self._dir_b_del]
        # 第 1 行：**路径框吃弹簧**（原布局 `addWidget(path_box, 1)` 的口径），
        # 其余定宽控件按顺序排 —— 漏了这口 stretch，路径框只会缩到 160。
        l1.addWidget(self._dir_lb_raw)
        l1.addWidget(self._dir_pathbox, 1)
        for wdg in head[2:]:
            l1.addWidget(wdg)
        # v3.1.79：**行尾不再挂弹簧**。以前 `addStretch(1)` 和路径框的 stretch
        # 是 1:1，多出来的宽度对半分 —— 实测 1600 窗口下路径框只拿到 120，剩下
        # 全成了右边一段空白。现在只留路径框一个伸缩项，它会一直长到
        # `FORM_PATH_W`(460) 为止；到顶之后余下的宽度才会留在行尾（卡片实际
        # 宽度 ≤1076，够不到 460，所以平时看不到这段空白）。
        if narrow:
            for wdg in tail:
                l2.addWidget(wdg)
            l2.addStretch(1)
            self._dir_row2.show()
        else:
            for wdg in tail:
                l1.addWidget(wdg)
            self._dir_row2.hide()
        self._dir_row1.show()
        try:
            self._refresh_tol_hint()     # 小字的显隐随这一档走（见 scan.py 尾注）
        except Exception:
            traceback.print_exc()

    def _scan_ui(self, on):
        """扫描 / 重算分组的进度条 + 「已读 N 帧」显隐（v3.1.79）。

        两者现在住在 row3（目录行下面那一行），所以要**连行一起**显隐 ——
        只 show 进度条而不 show 行，用户什么都看不到。row3 平时不占高度，
        所以扫描开始/结束只多出一行 14px，路径框宽度全程不变。

        `on=True` 时只摆位置，文案仍由调用方写（"扫描中…" / "已读 N 帧"）。
        """
        try:
            self.scan_bar.setVisible(bool(on))
            self.scan_hint.setVisible(bool(on))
            r3 = getattr(self, "_dir_row3", None)
            if r3 is not None:
                r3.setVisible(bool(on))
        except Exception:
            traceback.print_exc()

    def _page_sessions(self):
        box = QWidget(self)
        lay = QVBoxLayout(box)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(M.GAP_SM)   # 8：目录行 / 树 / 尾注 三个不同性质的东西
        # ① 目录行（v3.0.27）：标签沿用同一标签列规格，路径框定宽，
        #    三个动作按钮一律固定尺寸——不再被布局抻成长条
        dir_box = _FlowRow(self)      # 宽度一变就自己重排（v3.1.43）
        dv = QVBoxLayout(dir_box)
        dv.setContentsMargins(0, 0, 0, 0)
        dv.setSpacing(M.GAP_SM)       # 8：两行之间的行距
        # 第 1 行：目录标签 + 路径框 + 扫描按钮（常驻这一行）
        row1 = QWidget(dir_box)
        dl = QHBoxLayout(row1)
        dl.setContentsMargins(0, 0, 0, 0)
        dl.setSpacing(M.LABEL_GAP)   # 12：与 FormGrid 的「标签↔控件」同一档
        # 第 2 行：天区门槛组 + 两个分组按钮（只有窄窗口才用，默认收起）
        row2 = QWidget(dir_box)
        dl2 = QHBoxLayout(row2)
        dl2.setContentsMargins(0, 0, 0, 0)
        dl2.setSpacing(M.LABEL_GAP)
        dv.addWidget(row1)
        dv.addWidget(row2)
        row2.hide()
        self._dir_rowbox, self._dir_row1, self._dir_row2 = dir_box, row1, row2
        lb_raw = Lbl(BodyLabel, t("素材目录"), self)
        lb_raw.setFixedSize(FORM_LABEL_W, FORM_CTRL_H)
        lb_raw.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        dl.addWidget(lb_raw)
        self.raw_dir_edit = LineEdit(self)
        self.raw_dir_edit.setPlaceholderText(t("选择放原始帧的文件夹（递归扫描）"))
        self.raw_dir_edit.setFixedHeight(FORM_CTRL_H)
        b_browse = self._ibtn("FOLDER", t("选择素材目录"), self._pick_raw_dir)
        path_box = _BtnRow(self, self.raw_dir_edit, [b_browse])
        path_box.setMaximumWidth(FORM_PATH_W)      # 路径框定宽，不跟整行拉长
        # v3.1.79：给路径框一个**下限**。它是整行唯一能伸缩的东西，以前谁变宽
        # 都来找它买单 —— 扫描进度条一出现就被压到 72，只看得见「_sub」。
        path_box.setMinimumWidth(FORM_PATH_MIN_W)
        dl.addWidget(path_box, 1)
        b_scan = self._btn(t("扫描"), "SEARCH", FORM_BTN_W_SCAN,
                           tip=t("递归读 FITS 头并按拍摄信息分组"))
        b_scan.clicked.connect(self._scan_clicked)
        # v3.1.42：素材有帧被移走时，这个按钮要变成「重新扫描」（见 tree._apply_miss）
        self.scan_btn = b_scan
        dl.addWidget(b_scan)
        # v3.0.61：扫描进度条——扫描时出现、扫完自动隐藏。
        # v3.1.79：**挪出目录行**，单独放一行（见下面的 row3）。用户：
        # 「扫描的时候，出现的进度条把后面的内容往右边推了」。放在目录行里时，
        # 它 + 「已读 N 帧」共占 204px，只能从路径框身上砍 —— 所以每次扫描路径框
        # 都缩一下、右边的门槛组跟着挪。单独一行后目录行宽度**扫描前后完全一致**。
        self.scan_bar = QProgressBar(self)
        self.scan_bar.setObjectName("scanBar")
        self.scan_bar.setFixedHeight(6)             # 6 = 4+2，贴近控件高但不抢视觉
        self.scan_bar.setTextVisible(False)
        self.scan_bar.setRange(0, 0)                # 未知总数 → 循环滚动条
        self.scan_bar.setFixedWidth(SCAN_BAR_W)     # 72：细条足够看出在动
        self.scan_bar.setStyleSheet(                # 深色槽 + 品牌蓝进度（写死，见 v3.0.30 铁律）
            "QProgressBar#scanBar{background-color:#3a3a3a;border:none;"
            "border-radius:3px;}"
            "QProgressBar#scanBar::chunk{background-color:#60cdff;"
            "border-radius:3px;}")
        self.scan_hint = Lbl(CaptionLabel, "", self)   # 「已读 N 帧」
        self.scan_hint.setObjectName("scanHint")
        # v3.1.79：压到 20px。这一行只在扫描那几秒出现，能用 20 就别用 28 ——
        # 多出来的高度在 1280×800 上会把详情页顶出 5px 滚动条（扫描时闪一下）。
        self.scan_hint.setFixedHeight(20)
        # row3：进度条 + 帧数提示（只在扫描 / 重算分组时出现，占一行 14px，
        # 平时不占任何高度，也不影响目录行的宽度）
        row3 = QWidget(dir_box)
        dl3 = QHBoxLayout(row3)
        dl3.setContentsMargins(0, 0, 0, 0)
        dl3.setSpacing(M.GAP_SM)
        dl3.addWidget(self.scan_bar)
        dl3.addWidget(self.scan_hint)
        dl3.addStretch(1)
        row3.setFixedHeight(20)     # 与 scan_hint 同高：这一行只为进度服务，不占高
        self._dir_row3 = row3
        self.scan_bar.hide()
        self.scan_hint.hide()
        row3.hide()
        dv.addWidget(row3)          # 追加在 row1 / row2 之后（Qt 按调用顺序排）
        # v3.1.43：弹簧交给 `_dir_relayout()` 统一摆（窄窗口换行时行数会变）
        # v3.0.65：天区分组门槛——每项目可调（默认 50% = 半个视场）。
        # 用户口径：实际拍摄时移动范围不一定是 50%，可能只挪 30% 就该分开。
        # 放在「目录行」的中段留白里（帧组树正上方），与帧组语义就近；
        # 改完点右侧「重新分组」或直接点「扫描」都会按新门槛重算。
        lb_tol = Lbl(BodyLabel, t("天区门槛"), self)
        lb_tol.setFixedHeight(FORM_CTRL_H)
        lb_tol.setToolTip(t("偏移量超过「视场 × 该百分比」就算换了一片天区。\n"
                          "默认 50%（= 半个视场）。拍马赛克想分得更细就调大，\n"
                          "同一片天区被误拆成多张就调小。"))
        dl.addWidget(lb_tol)
        self.tol_edit = LineEdit(self)
        self.tol_edit.setObjectName("pointingTolEdit")
        self.tol_edit.setFixedSize(56, FORM_CTRL_H)
        self.tol_edit.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.tol_edit.setToolTip(t("视场的百分比，1 ~ 100"))
        dl.addWidget(self.tol_edit)
        # v3.1.35：门槛值一变就重算那行建议小字（含「当前值在不在区间内」）。
        self.tol_edit.textChanged.connect(self._refresh_tol_hint)
        lb_pct = Lbl(BodyLabel, t("% 视场"), self)
        lb_pct.setFixedHeight(FORM_CTRL_H)
        dl.addWidget(lb_pct)
        # v3.1.35：「建议区间」小字 —— 常驻、点一下即填。
        # 为什么常驻：门槛的语义本来就是「落在哪个区间」，区间才是该常看的东西；
        # 而此前唯一的提示是首扫时那 4 秒气泡，错过就再也看不到。
        # 文案 / 颜色 / 可点性全部由 `_refresh_tol_hint()`（detail/scan.py）一处决定；
        # 宽度上限 TOL_HINT_W，超宽省略 + 全文进 tooltip —— **不许不限宽**（v3.1.33 的教训）。
        self.tol_hint = _HintLink(self)
        self.tol_hint.setObjectName("pointingTolHint")
        self.tol_hint.setFixedWidth(TOL_HINT_W)
        self.tol_hint.set_click(self._apply_tol_suggest)
        dl.addWidget(self.tol_hint)
        b_tol = self._btn(t("重新分组"), "SYNC", FORM_BTN_W_RESPLIT,
                          tip=t("按新的天区门槛重新检测并分组（不重新读盘）"))
        b_tol.setObjectName("btnResplitPointing")
        b_tol.clicked.connect(self._resplit_pointing)
        dl.addWidget(b_tol)
        b_del = self._btn(t("移除分组"), "DELETE", FORM_BTN_W_DEL,
                          tip=t("从项目清单移除选中分组（不删除硬盘上的原始文件）"))
        b_del.clicked.connect(self._delete_selected)
        dl.addWidget(b_del)
        # v3.1.43：窄窗口换行要挪的那一组控件（标签 / 输入框 / 「% 视场」/
        # 建议小字 / 两个按钮）—— 引用存好，`_dir_relayout()` 按宽度决定摆哪一行。
        self._dir_lb_raw, self._dir_pathbox = lb_raw, path_box
        self._dir_lb_tol, self._dir_lb_pct = lb_tol, lb_pct
        self._dir_b_tol, self._dir_b_del = b_tol, b_del
        self._dir_narrow = None            # None → 首次一定排一次
        self._dir_relayout()
        lay.addWidget(dir_box)
        # ② 分组树：一行 = 一个分组（v3.0.58 起不再展开逐帧明细）
        # v3.1.0：加「画幅」列，插在「滤镜」后 —— 与分组优先级
        # 「尺寸 → 滤镜 → 位移」同序，表格里一眼看得出哪片什么尺寸。
        cols = [t("类型"), t("画幅"), t("滤镜"), t("曝光 s"), t("帧数"), t("增益"), t("温度 ℃"),
                t("拍摄日期"), t("目录 / 文件"), t("备注")]
        self.tree = QTreeWidget(self)
        self.tree.setObjectName("frameTree")   # v3.0.18：id 选择器提高优先级，杜绝被覆盖
        # v3.1.48：展开箭头换成浅色小三角（原生深色位图在深底上几乎看不见）。
        # ⚠️ 必须留一份 Python 引用：setStyle 不接管所有权，被回收就段错误。
        self._tree_style = _TreeBranchStyle()
        self.tree.setStyle(self._tree_style)
        self.tree.setColumnCount(len(cols))
        self.tree.setHeaderLabels(cols)
        self.tree.setAlternatingRowColors(False)
        self.tree.setSelectionMode(QAbstractItemView.ExtendedSelection)
        # v3.0.59：右键某一行 → 「打开文件夹」（资源管理器定位到该分组所在目录）
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._tree_menu)
        # v3.0.58：树不再展开**逐帧明细**（信息量低、撑树）；v3.1.9 挂回一层
        # **文件夹子行**（一个子行 = 该片用到的一个文件夹 + 帧数），故重新允许
        # 展开：给展开小三角 + 16px 缩进（8pt 栅格），双击可开合。
        self.tree.setRootIsDecorated(True)
        self.tree.setIndentation(16)
        self.tree.setItemsExpandable(True)
        self.tree.setExpandsOnDoubleClick(True)
        # v3.0.24：单页紧凑布局——树限高内嵌，自身滚动，不撑高整页
        # v3.0.27：帧组卡独占整行，树约 4 行分组，超出自身滚动
        # v3.0.29：行高 26→28（半格）后树一并下调 8px，把 8pt 化新增的页内留白
        #          从帧组卡这里换回来，整页纵向溢出不额外恶化
        # v3.0.58：高度改为**随分组数自适应**——分组少（<=3）仍保持 3 行的紧凑
        #          高度；分组多则逐行长高，最多 8 行，再多由树自身滚动（不撑高
        #          整页）。此前是死高 120~132（只能露 3 行），多分组时看不全。
        # v3.1.9：多了一层文件夹子行 → 实际上限放到 12 行（见 _tree_height_for）。
        self.tree.setMinimumHeight(self._tree_height_for(0))
        self.tree.setMaximumHeight(self._tree_height_for(12))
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
        # v3.1.48：展开 / 收起某一行时重算树高（收拢是默认态，展开后仍按「可见行数」
        # 长高，最多 6 行，超出滚动）。
        self.tree.itemExpanded.connect(lambda *_: self._sync_tree_height())
        self.tree.itemCollapsed.connect(lambda *_: self._sync_tree_height())
        lay.addWidget(self.tree, 1)
        # v3.0.30：删掉卡尾那条固定长说明（用户要求）——扫描规则属于「实现细节」，
        # 不该占着卡片的视觉重量；卡尾只留「继承摘要」这类**状态反馈**（见
        # _page_sessions_card 的 inherit_hint）。
        return box
