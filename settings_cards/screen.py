# -*- coding: utf-8 -*-
"""settings_cards.screen —— 筛选判定区：分区头条 + 判据卡 + 三档预设卡。

（v3.1.133 自 `settings_page_qt.py` 拆出；正文逐行搬运，逻辑未改。）

`ScreenSection`（分区头条）、`ScreenJudgeCard`（一个判据一张卡）、
`ScreenPresetCard`（三档数值预设）三者互相引用，故放同一文件。
"""
from i18n import t  # i18n
from PySide6.QtCore import Qt
from PySide6.QtGui import QIntValidator, QDoubleValidator
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QGridLayout,
                               QLabel)

from qfluentwidgets import (CardWidget, StrongBodyLabel, BodyLabel, CaptionLabel,
                            LineEdit, SwitchButton, FluentIcon)

import project_model as pm
from qt_ui_kit import (PBtn, TTBtn, Lbl, accent_text_color, fmt_param_text,
                       make_scroll_area, install_wheel_relay, err)
import ui_metrics as M

from ._common import _DIM, _ERR, _HINT, UI_KEY_COLLAPSED

# ScreenPresetCard 也依赖 ScreenJudgeCard / ScreenSection（同一文件内），无需额外 import

class _ClickRow(QWidget):
    """整行可点的容器（分区头条用）。

    行里的 QLabel 一律设 `WA_TransparentForMouseEvents`，点标签时事件才会冒泡到
    这一层；右侧箭头是个真按钮，`clicked` 连到同一个回调 —— 整行和箭头都能收展。
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.on_click = None

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and callable(self.on_click):
            self.on_click()
        super().mouseReleaseEvent(event)


class ScreenSection(QWidget):
    """一个**分区**：可点收展的区头条 + 卡体。

    收起时只把**卡体**隐藏，区头（含「N 项」）始终留着 —— 不然收起来就再也打不开。
    用 `setVisible` 而不是给卡内控件 `hide()`：格子自己的隐藏标志不变，所以
    `_selftest_3034_presets.py` 那条「所有格子一律可见」的判据在任何折叠态下都成立。
    """

    def __init__(self, key, title, note, parent=None):
        super().__init__(parent)
        self.key = key
        self._collapsed = False
        self._on_toggle = None

        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(M.GAP_MD)      # 区头 ↔ 本区首卡：12（比卡间 8 紧一点点，成组）

        # ---------------- 区头条 ---------------- #
        self.head = _ClickRow(self)
        self.head.setMaximumWidth(ScreenPresetCard.CARD_MAX_W)
        self.head.setFixedHeight(M.SETTINGS_GROUP_HEAD_H)
        self.head.setCursor(Qt.PointingHandCursor)
        self.head.setToolTip(t("点这一行展开 / 收起「%s」") % title)
        self.head.on_click = self.toggle

        h = QHBoxLayout(self.head)
        h.setContentsMargins(M.PAD_CARD[0], 0, M.PAD_CARD[2], 0)
        h.setSpacing(M.GAP_SM)

        self.lb_title = Lbl(StrongBodyLabel, title, self.head)
        self.lb_note = Lbl(CaptionLabel, note, self.head)
        self.lb_count = Lbl(CaptionLabel, "", self.head)
        for lb in (self.lb_title, self.lb_note, self.lb_count):
            lb.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.lb_note.setStyleSheet("color:%s;" % _HINT)
        self.lb_count.setStyleSheet("color:%s;" % _DIM)

        self.btn_fold = TTBtn(FluentIcon.CHEVRON_DOWN_MED, self.head)
        self.btn_fold.setToolTip(t("展开 / 收起本区"))
        self.btn_fold.clicked.connect(self.toggle)

        h.addWidget(self.lb_title)
        h.addWidget(self.lb_note)
        h.addStretch(1)
        h.addWidget(self.lb_count)
        h.addWidget(self.btn_fold)

        # ---------------- 卡体 ---------------- #
        self.body = QWidget(self)
        self.body_layout = QVBoxLayout(self.body)
        self.body_layout.setContentsMargins(0, 0, 0, 0)
        self.body_layout.setSpacing(M.GAP_SM)      # 卡之间：8

        v.addWidget(self.head)
        v.addWidget(self.body)

    def set_count(self, n):
        self.lb_count.setText(t("%d 项") % n)

    def is_collapsed(self):
        return self._collapsed

    def toggle(self):
        self.set_collapsed(not self._collapsed)

    def set_collapsed(self, on, notify=True):
        self._collapsed = bool(on)
        self.body.setVisible(not self._collapsed)
        self.btn_fold.setIcon(FluentIcon.CHEVRON_RIGHT_MED if self._collapsed
                              else FluentIcon.CHEVRON_DOWN_MED)
        if notify and callable(self._on_toggle):
            self._on_toggle()


class ScreenJudgeCard(CardWidget):
    """**一个判据一张卡**：卡头是判据名 + 状态摘要，卡体是「开关行 → 它控制的参数行」。

    卡内三档并排（严格 / 适中 / 粗略），列头统一画在页面顶部（`ScreenPresetCard`
    里），因此卡内不再重复档位名。开关行与参数行的**标签列宽一致**（`LABEL_W`），
    档位列也一致，所以上下严格对齐。

    该类只负责「画」，取值 / 校验 / 保存都归外层的 `ScreenPresetCard`（它持有
    全局的 `_cells` / `_switches` 字典）——一处存储，避免两张表。

    不隐藏、不收拢：判据关掉时它管的参数只是 `setEnabled(False)`（变灰不可改），
    格子始终看得见、值始终保留。
    """

    def __init__(self, title, note, parent=None):
        super().__init__(parent)
        self.setMaximumWidth(ScreenPresetCard.CARD_MAX_W)
        v = QVBoxLayout(self)
        v.setContentsMargins(*M.PAD_CARD)
        v.setSpacing(M.ROW_GAP)

        # 卡头：判据名在左、状态摘要在右（都在同一行上，卡片本身也有层级）
        head = QWidget(self)
        h = QHBoxLayout(head)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(M.GAP_SM)
        self.head_label = Lbl(StrongBodyLabel, title, head)
        self.sum_label = Lbl(CaptionLabel, "", head)
        self.sum_label.setStyleSheet("color:%s;" % _HINT)
        h.addWidget(self.head_label)
        h.addStretch(1)
        h.addWidget(self.sum_label)
        v.addWidget(head)

        # 说明：只有部分卡片需要（例如「星点检测基础」要交代为什么它不变灰）
        self.note_label = None
        if note:
            lb = Lbl(CaptionLabel, note, self)
            lb.setWordWrap(True)
            lb.setStyleSheet("color:%s;" % _HINT)
            v.addWidget(lb)
            self.note_label = lb

        self.grid = QGridLayout()
        self.grid.setContentsMargins(0, M.TITLE_GAP, 0, 0)
        self.grid.setHorizontalSpacing(M.LABEL_GAP)
        self.grid.setVerticalSpacing(M.ROW_GAP)
        self.grid.setColumnMinimumWidth(0, ScreenPresetCard.LABEL_W)
        for i in range(len(ScreenPresetCard.LEVELS)):
            self.grid.setColumnMinimumWidth(i + 1,
                                            ScreenPresetCard.VALUE_COL_MIN_W)
            self.grid.setColumnStretch(i + 1, 1)
        v.addLayout(self.grid)

        self.row = 0          # 下一个空行的行号（add_switch_row / add_param_row 递增）

    def take_row(self):
        """占一行，返回它的行号。"""
        r = self.row
        self.row += 1
        return r


class ScreenPresetCard(QWidget):
    """「筛选与判据」分类的内容部件：三区（七个卡）+ 固定列头 + 整页保存条。

    与具体项目无关（配置落在 `config_dir()/screen_presets.json`，所有项目共用一套）。

    自带滚动（`self_managed_scroll = True`）：卡片流滚动、**档位列头与保存条固定在
    滚动区之外**（滚卡片时它们不动），所以 `GlobalSettingsPage` 不再在外面套第二层
    滚动框。
    """

    # 外层 GlobalSettingsPage 见这个标记就不再套滚动框（避免双层滚动）
    self_managed_scroll = True

    LEVELS = tuple(pm.SCREEN_LEVELS.keys())        # ("strict", "balanced", "coarse")
    LABEL_W = 200           # 参数名列宽（最长名「轨迹最短长度(对角比)」约 150px）
    VALUE_COL_MIN_W = 150   # 单档值列最小宽（放得下 0.0005 / 1000000）
    CARD_MAX_W = 820        # 卡片最大宽：再宽输入框就拉得过长，不好看也不好点

    _SPEC_BY_KEY = dict((s[0], s) for s in pm.SCREEN_PARAM_SPECS)
    _JUDGE_BY_KEY = dict((c, (t, sws)) for c, t, sws in pm.SCREEN_JUDGE_CARDS)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._levels = list(self.LEVELS)
        self._cells = {}       # (key, level) -> LineEdit
        self._switches = {}    # (key, level) -> SwitchButton
        self._owns = []        # (开关键, 参数键)：某档开关关掉 → 该档这一格变灰
        self._heads = []       # 卡头标签（主题切换要重上强调色）
        self._summaries = []   # (卡头摘要标签, (该卡的开关键…))
        self._sections = []    # ScreenSection
        self._filling = False  # 回填期间别让开关信号触发整片重刷
        self._build()
        self.reload()
        self.refresh_theme_colors()

    # ---------------- 数值格式化 ---------------- #
    @staticmethod
    def _fmt(value, kind):
        """把值转成输入框里的文本；实现收在 qt_ui_kit，与识别页共用同一套。

        6.0 → "6.0"（不是 "6"，看得出是浮点项）/ 0.9 → "0.9" / 0.0005 → "0.0005"。
        """
        return fmt_param_text(value, kind)

    # ---------------- 界面 ---------------- #
    def _build(self):
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(M.GAP_MD)

        cap = Lbl(CaptionLabel,
                  t("坏帧剔除判据的三档阈值，所有项目共用。项目详情里选哪一档，这里就定"
                  "每档的具体值，改完点最下方「保存」。开关关掉 → 它管的参数变灰不可改"
                  "（值保留）；「FWHM 上限」「拉线占比上限」留空＝不判该条。"),
                  self)
        cap.setWordWrap(True)
        cap.setStyleSheet("color:%s;" % _HINT)
        # v3.1.16：右侧给卡片右上角那个悬浮「×」让位。
        # 这一行是**唯一**贴在卡片最顶端、又铺满整宽的文字（其余分类页都有 PAD_PAGE
        # 内边距，最低也在 y=99）：实测它的右边界到 943，而 × 占 (920,10)-(948,38)，
        # 于是文字右端正好钻到 × 底下，看着像被吃掉一块。避让宽 = 按钮宽 + 右边距 +
        # 一点间隙（与 mainwindow._SettingsOverlay 里 b_close 的落位口径一致）。
        cap_row = QWidget(self)
        cr = QHBoxLayout(cap_row)
        cr.setContentsMargins(0, 0, 0, 0)
        cr.setSpacing(0)
        cr.addWidget(cap, 1)
        cr.addSpacing(M.ICON_BTN + M.GAP_MD + M.GAP_SM)
        v.addWidget(cap_row)

        # 档位列头：放在滚动区**外面**，卡片滚它不滚。
        # 也就是说滚到第十屏也知道哪一列是严格 / 适中 / 粗略 —— 以前它跟着滚走，
        # 往下翻两屏就只能靠记住了。
        v.addWidget(self._mk_head_row(self))

        # ---- 滚动区内容：三个分区 ---- #
        inner = QWidget(self)
        iv = QVBoxLayout(inner)
        iv.setContentsMargins(*M.PAD_PAGE)
        iv.setSpacing(M.SETTINGS_GROUP_GAP)     # 分区之间：32（×卡间 8 的四倍）

        collapsed = self._load_collapsed()
        for skey, title, note, card_keys in pm.SCREEN_JUDGE_SECTIONS:
            sec = ScreenSection(skey, title, note, inner)
            sec._on_toggle = self._save_collapsed
            for ckey in card_keys:
                sec.body_layout.addWidget(self._mk_card(sec.body, ckey))
            sec.set_count(len(card_keys))
            # 默认全展开；只有用户自己收起过的分区才进收起态（不通知，别回写一遍）
            sec.set_collapsed(skey in collapsed, notify=False)
            self._sections.append(sec)
            iv.addWidget(sec)
        iv.addStretch(1)

        sc = make_scroll_area(self, inner)      # 唯一入口（Fluent 细条 + 主题适配）
        install_wheel_relay(sc)
        v.addWidget(sc, 1)

        # ---- 保存条：固定在滚动区下方，不随卡片流滚走 ---- #
        v.addWidget(self._mk_save_bar())

    def _mk_head_row(self, parent):
        """档位列头（严格 / 适中 / 粗略），与下面每张卡的列严格对齐。

        两层结构是为了**宽度算法与滚动区内容完全一致**：外层用 `PAD_PAGE` 左右
        内边距、内层限宽 `CARD_MAX_W` 且左右各留 `PAD_CARD` —— 这样列头的内容区
        与卡片内的网格同宽同起点，窄窗口下也跟着一起缩，不会各算一套。

        只在这里出现一次——卡内不再重复档位名，否则 7 张卡会顶着一堆重复标签。
        """
        wrap = QWidget(parent)
        wv = QVBoxLayout(wrap)
        wv.setContentsMargins(*M.PAD_PAGE)
        wv.setSpacing(0)

        box = QWidget(wrap)
        box.setMaximumWidth(self.CARD_MAX_W)
        g = QGridLayout(box)
        g.setContentsMargins(M.PAD_CARD[0], 0, M.PAD_CARD[2], 0)
        g.setHorizontalSpacing(M.LABEL_GAP)
        g.setColumnMinimumWidth(0, self.LABEL_W)
        for i in range(len(self._levels)):
            g.setColumnMinimumWidth(i + 1, self.VALUE_COL_MIN_W)
            g.setColumnStretch(i + 1, 1)
        self._head_labels = []
        for i, lv in enumerate(self._levels):
            lb = Lbl(StrongBodyLabel, pm.SCREEN_LEVELS[lv], box)
            lb.setObjectName("presetLevelHead")
            lb.setAlignment(Qt.AlignCenter)
            lb.setFixedHeight(M.GAP_XL)
            g.addWidget(lb, 0, i + 1)
            self._head_labels.append(lb)
        wv.addWidget(box)       # QVBoxLayout 里限宽 → 左对齐（不是居中）
        return wrap

    def _mk_card(self, parent, ckey):
        """按卡片键建一张卡。卡片键的稳定定义在 `project_model.SCREEN_JUDGE_CARDS`。"""
        if ckey == pm.SCREEN_BASE_CARD[0]:
            _k, title, keys = pm.SCREEN_BASE_CARD
            card = ScreenJudgeCard(
                title,
                t("这些是检测阈值（数出多少颗星、背景取到哪一档、多重算重影），"
                "不受判据开关控制，始终可改。"
                "它们**不分档位**：三档共用一个值，改一次全档生效。"),
                parent)
            self._heads.append(card.head_label)
            card.sum_label.setText(t("三档共用"))
            card.sum_label.setStyleSheet("color:%s;" % _DIM)
            for key in keys:
                self._add_param_row(card, key)
            return card

        title, switch_pairs = self._JUDGE_BY_KEY[ckey]
        card = ScreenJudgeCard(title, "", parent)
        self._heads.append(card.head_label)
        for sw_key, owned in switch_pairs:
            self._add_switch_row(card, sw_key)
            for pkey in owned:
                self._add_param_row(card, pkey)
                self._owns.append((sw_key, pkey))
        self._summaries.append(
            (card.sum_label, tuple(sw for sw, _owns in switch_pairs)))
        return card

    def _add_switch_row(self, card, key):
        """开关行：标签 + 三档开关（居中于各自的值列）。"""
        _k, name, _kind, _blank = self._SPEC_BY_KEY[key]
        lb = Lbl(BodyLabel, name, card)
        lb.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        lb.setFixedSize(self.LABEL_W, M.CTRL_H)
        card.grid.addWidget(lb, card.take_row(), 0)

        r = card.row - 1
        for i, lv in enumerate(self._levels):
            card.grid.addWidget(self._mk_switch(card, key, lv), r, i + 1)

    def _add_param_row(self, card, key):
        """数值行：标签 + 三档输入框。

        v3.1.110：**三档共用**的检测基础项（`pm.SCREEN_GLOBAL_KEYS`）只画**一个**
        输入框，横跨原来三列的位置——用户口径「只留一个位置设置值」。它不是
        「三份同值」，而是数据里真的只有一份（配置文件的 `global` 段），所以填哪
        都不会出现「改了严格档、适中档没变」这种困惑。
        """
        _k, name, kind, allow_blank = self._SPEC_BY_KEY[key]
        lv_list = self._lv_list_of(key)
        if len(lv_list) < len(self._levels):
            name = name + t("（共用）")
        lb = Lbl(BodyLabel, name, card)
        lb.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        lb.setFixedSize(self.LABEL_W, M.CTRL_H)
        if len(lv_list) < len(self._levels):
            lb.setToolTip(t("这一项不分档位：三档用同一个值，改一次即对全部生效"))
        card.grid.addWidget(lb, card.take_row(), 0)

        r = card.row - 1
        if len(lv_list) < len(self._levels):
            card.grid.addWidget(self._mk_cell(card, key, lv_list[0], kind,
                                              allow_blank),
                                r, 1, 1, len(self._levels))
            return
        for i, lv in enumerate(lv_list):
            card.grid.addWidget(self._mk_cell(card, key, lv, kind, allow_blank),
                                r, i + 1)

    def _lv_list_of(self, key):
        """某个参数键在界面上的「列」：全局键只有一列（global 段）。"""
        if pm is not None and key in getattr(pm, "SCREEN_GLOBAL_KEYS", ()):
            return [pm.SCREEN_GLOBAL_SECTION]
        return self._levels

    def _mk_switch(self, parent, key, lv):
        """判据开关格：与上下行的输入框同列宽，开关居中。

        三处文本都要清空——qfluentwidgets 的 SwitchButton 默认带 On/Off 文案，
        不清空会在胶囊里右端裁字（v3.0.32 起的老规矩）。
        """
        sw = SwitchButton(parent)
        sw.setText("")
        sw.setOnText("")
        sw.setOffText("")
        sw.setFixedSize(M.SW_W, M.GAP_XL)
        sw.setToolTip(t("「%s」档是否启用该项判据；关掉后它管的参数变灰、不再剔帧"
                      "（值仍保留）") % pm.SCREEN_LEVELS[lv])
        sw.checkedChanged.connect(lambda _b: self._sync_enabled())
        self._switches[(key, lv)] = sw
        box = QWidget(parent)
        box.setFixedHeight(M.CTRL_H)
        h = QHBoxLayout(box)
        h.setContentsMargins(0, 0, 0, 0)
        h.addStretch(1)
        h.addWidget(sw)
        h.addStretch(1)
        return box

    def _mk_cell(self, parent, key, lv, kind, allow_blank):
        """数值格：右对齐输入框。

        校验器只拦「形状」（负号、字母），语义范围留给保存时统一报错——免得用户
        想输 0.85 时被中途吞掉按键。
        """
        e = LineEdit(parent)
        e.setObjectName("presetCell")
        e.setFixedHeight(M.CTRL_H)
        e.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        if kind == "int":
            e.setValidator(QIntValidator(0, 1000000, e))
        else:
            dv = QDoubleValidator(0.0, 100.0, 6, e)
            dv.setNotation(QDoubleValidator.StandardNotation)
            e.setValidator(dv)
        if allow_blank:
            # 「留空」的提示放在输入框内：正对着需要留空的那一格
            e.setPlaceholderText(t("留空＝不判"))
        self._cells[(key, lv)] = e
        return e

    def _mk_save_bar(self):
        """整页唯一的保存条：提示行 + 「恢复默认 / 保存」。"""
        bar = QWidget(self)
        v = QVBoxLayout(bar)
        v.setContentsMargins(*M.PAD_PAGE)
        v.setSpacing(M.ROW_GAP)

        # 提示行：原生 QLabel + QSS（Fluent 的 Label 颜色会被全局样式表夺走）；
        # 常驻占位，出错时卡片高度不跳
        self.lb_err = QLabel("", bar)
        self.lb_err.setObjectName("presetErr")
        self.lb_err.setFixedHeight(M.GAP_XL)
        self.lb_err.setWordWrap(True)
        self.lb_err.setStyleSheet("color:%s;background:transparent;" % _ERR)
        v.addWidget(self.lb_err)

        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(M.GAP_SM)
        b_reset = PBtn(t("恢复默认"), parent=bar)
        b_reset.setObjectName("btnPresetReset")
        b_reset.setFixedHeight(M.CTRL_H)
        b_reset.setToolTip(t("把三档全部填回内置默认值（还需点「保存」才写入）"))
        b_reset.clicked.connect(self._restore)
        self.b_save = PBtn(t("保存"), primary=True, parent=bar)
        self.b_save.setObjectName("btnPresetSave")
        self.b_save.setFixedHeight(M.CTRL_H)
        self.b_save.setToolTip(t("校验通过后写入配置，所有项目共用"))
        self.b_save.clicked.connect(self._save)
        row.addWidget(b_reset)
        row.addStretch(1)
        row.addWidget(self.b_save)
        v.addLayout(row)
        return bar

    # ---------------- 开关 → 参数变灰 + 卡头摘要 ---------------- #
    def _sync_enabled(self):
        """按各档开关状态，把「关掉的判据」对应的参数格变灰不可改，并刷新卡头摘要。

        用 `setEnabled` 而不是隐藏：用户要求「把所有的参数都罗列出来」，所以格子
        永远看得见、值永远保留，只是关掉的那条判据不再剔帧、调了也不影响判定。
        qfluentwidgets 自带禁用态（文字转灰、底线转淡），所以这里**不许**再写样式。
        """
        if self._filling:
            return
        for sw_key, pkey in self._owns:
            for lv in self._levels:
                sw = self._switches.get((sw_key, lv))
                cell = self._cells.get((pkey, lv))
                if sw is None or cell is None:
                    continue
                cell.setEnabled(bool(sw.isChecked()))
        self._refresh_summaries()

    def _refresh_summaries(self):
        """卡头右侧状态摘要：这条判据在哪些档开着（不展开也一眼看得出）。"""
        names = [pm.SCREEN_LEVELS[lv] for lv in self._levels]
        for lb, sw_keys in self._summaries:
            on = []
            for i, lv in enumerate(self._levels):
                if any(self._switches[(k, lv)].isChecked() for k in sw_keys):
                    on.append(names[i])
            if not on:
                lb.setText(t("三档都关"))
                lb.setStyleSheet("color:%s;" % _DIM)
            elif len(on) == len(names):
                lb.setText(t("三档都开"))
                lb.setStyleSheet("color:%s;" % _HINT)
            else:
                lb.setText(" · ".join(on))
                lb.setStyleSheet("color:%s;" % _HINT)

    # ---------------- 分区折叠状态（落 settings.json） ---------------- #
    @staticmethod
    def _load_collapsed():
        val = pm.get_ui_state(UI_KEY_COLLAPSED, None)
        if isinstance(val, (list, tuple)):
            return set(k for k in val if isinstance(k, str))
        return set()

    def _save_collapsed(self):
        """用户收起 / 展开后记一笔。全展开（＝没收起任何区）时删掉这个键。"""
        keys = [s.key for s in self._sections if s.is_collapsed()]
        pm.set_ui_state(UI_KEY_COLLAPSED, keys or None)

    # ---------------- 主题 ---------------- #
    def refresh_theme_colors(self):
        """主题切换后重上卡片标题与分区名的强调色（由 MainWindow 统一调用）。"""
        color = accent_text_color()
        qss = "color:%s;font-weight:600;background:transparent;" % color
        for lb in self._heads:
            lb.setStyleSheet(qss)
        # 分区名是页面里最大的一级：同色但字号再大一号，配合 32 的分区留白拉开层次
        sec_qss = "color:%s;font-weight:600;font-size:16px;background:transparent;" \
            % color
        for sec in self._sections:
            sec.lb_title.setStyleSheet(sec_qss)

    # ---------------- 取值 / 回填 ---------------- #
    def reload(self):
        """从配置目录重新读一份生效值填进格子（切页 / 保存后调用）。

        v3.1.110：三档共用项（global 段）一并带上——`screen_presets_effective()`
        只给三档，全局段要单独取。
        """
        data = dict(pm.screen_presets_effective())
        data[pm.SCREEN_GLOBAL_SECTION] = pm.screen_globals()
        self._fill(data)

    def _fill(self, data):
        """把一份 {level: {key: value}} 写进所有格子（None → 空文本）。

        回填期间置 `_filling`：`setChecked` 会触发开关信号，别让 21 个开关各刷一遍。
        """
        self._filling = True
        try:
            for (key, lv), e in self._cells.items():
                kind = self._SPEC_BY_KEY[key][2]
                val = (data.get(lv) or {}).get(key)
                e.setText("" if val is None else self._fmt(val, kind))
            for (key, lv), sw in self._switches.items():
                sw.setChecked(bool((data.get(lv) or {}).get(key, True)))
        finally:
            self._filling = False
        self._sync_enabled()

    def _restore(self):
        """恢复默认：只改格子里的值，不落盘（仍需点保存）。"""
        data = dict(pm.SCREEN_PRESETS_DEFAULT)
        data[pm.SCREEN_GLOBAL_SECTION] = dict(pm.SCREEN_GLOBAL_DEFAULTS)
        self._fill(data)
        self._say(t("已填回内置默认值，点「保存」后生效"), ok=True)

    def _say(self, text, ok=False):
        self.lb_err.setStyleSheet("color:%s;background:transparent;"
                                  % (_HINT if ok else _ERR))
        self.lb_err.setText(text)

    # ---------------- 校验 / 保存 ---------------- #
    def _collect(self):
        """读出并校验全部格子。返回 (data, "") 或 (None, 错误文案)。

        变灰的格子照样读——值一直是有效的，关掉判据不等于清空取值。
        """
        out = {}
        for lv in list(self._levels) + [pm.SCREEN_GLOBAL_SECTION]:
            name_lv = (pm.SCREEN_LEVELS[lv] if lv in pm.SCREEN_LEVELS
                       else t("三档共用"))
            one = {}
            for key, name, kind, allow_blank in pm.SCREEN_PARAM_SPECS:
                if lv not in self._lv_list_of(key):
                    continue
                if kind == "bool":
                    one[key] = bool(self._switches[(key, lv)].isChecked())
                    continue
                txt = self._cells[(key, lv)].text().strip()
                if not txt:
                    if allow_blank:
                        one[key] = None
                        continue
                    return None, t("「%s」档的「%s」不能留空") % (name_lv, name)
                if kind == "int":
                    try:
                        one[key] = int(txt)
                    except ValueError:
                        return None, t("「%s」档的「%s」必须是整数，当前填的是 %s") \
                            % (name_lv, name, txt)
                else:
                    try:
                        one[key] = float(txt)
                    except ValueError:
                        return None, t("「%s」档的「%s」必须是数字，当前填的是 %s") \
                            % (name_lv, name, txt)
                lo, hi = pm.SCREEN_PARAM_RANGES[key]
                if not (lo <= one[key] <= hi):
                    return None, t("「%s」档的「%s」超出范围：应在 %s ~ %s 之间") \
                        % (name_lv, name, self._fmt(lo, kind), self._fmt(hi, kind))
            # 交叉校验：FWHM 下限不能超过上限（上限留空＝不判上限，跳过）
            if one.get("fwhm_max") is not None \
                    and one["fwhm_min"] > one["fwhm_max"]:
                return None, t("「%s」档的 FWHM 下限 %s 不能大于上限 %s") \
                    % (name_lv, self._fmt(one["fwhm_min"], "float"),
                       self._fmt(one["fwhm_max"], "float"))
            out[lv] = one
        return out, ""

    def _save(self):
        data, err = self._collect()
        if data is None:
            self._say(err)
            return
        if not pm.save_screen_presets(data):
            self._say(t("写入配置失败——配置目录不可写？"))
            return
        self.reload()          # 按「只存差异」的规则回读一遍，界面与磁盘对齐
        self._say(t("已保存，所有项目共用（重新扫描 / 一键执行时生效）"), ok=True)
