# -*- coding: utf-8 -*-
"""AstroImageFilter · 「全局设置」页（v3.0.76 新建 / v3.0.82 改版）

为什么有这一页
--------------
「筛选参数三档预设」原先长在「① 项目库 → 项目详情 → 处理卡」的齿轮里，但那份配置
**本来就不分项目**——它落在 `config_dir()/screen_presets.json`，所有项目共用一套。
入口挂在某个项目里，语义与位置对不上（用户：「我想把这个入口调整为全局」）。
v3.0.76 起搬到顶部导航的「④ 全局设置」，项目详情里只留「选哪一档」的下拉框
（选档是按项目定的，不能一起搬走）。

v3.0.82 改版（用户：「全局设置未来还会扩展更多内容……请一并设计其整体结构、
分类方式、扩展机制与后续新增配置项的接入规范」）：
  1. **入口位置**：从顶部导航的第 ④ 项摘出来，单独放到导航条**最右端**
     （在 `astro_filter_gui_qt._setup_top_navigation` 里单列一段 `nav_set`）——
     设置不是工作流水线的一步，与①②③并列会让导航的语义变模糊。
  2. **页面形态**：由「一条竖着滚的卡片流」改为**左侧分类栏 + 右侧内容区**
     （`ListWidget` + `QStackedWidget`）。以后分类加到十几个也不会乱。
  3. **扩展机制**：整页结构由本文件顶部的 `SETTINGS_SECTIONS` 一份清单驱动 ——
     加一个分类 = 清单里加一行 + 给一个内容部件，左栏与右栏都会自动长出来。

本页内容
--------
· 「筛选与判据」：三档参数卡（`ScreenPresetCard`，严格 / 适中 / 粗略并排，
  **引擎全部判据参数** —— 20 项数值 + 7 个判据开关，逐档可改，保存后立即生效）。
· 其余分类（文件与路径 / 处理默认值 / 无限画布 / 界面与显示 / 高级与诊断）目前是
  占位卡，写清楚将来放什么，后续版本逐项接入。

组织方式
--------
参数名、分组、顺序、类型、是否允许留空、取值区间**全部取自 project_model**
（`SCREEN_PARAM_GROUPS` / `SCREEN_PARAM_SPECS` / `SCREEN_PARAM_RANGES`）——界面
不另抄一份表。以后往数据层加一行参数，本页自动多一行，不必改这里。

刻意**不**做的事
----------------
不再「关掉某个判据就把它的参数隐藏起来」：用户的要求是「把所有的参数都罗列出来」，
藏起来正好相反。开关只表示该判据是否参与好坏判定，值照常可改可看（关掉时留着，
重新打开即用）。

新增分类 / 新增配置项的接入规范
-------------------------------
1. **加分类**：在 `SETTINGS_SECTIONS` 加一行 `(key, 标题, 一句话说明, 内容工厂)`。
   内容工厂是 `callable(parent) -> QWidget`，返回该类的内容部件（滚动由本页统一包）。
2. **加配置项**：先看它属于哪个分类。
   · 属于「筛选与判据」这种已由数据层驱动的分类 → 只改 `project_model` 的参数表，
     本页零改动（渲染是照表遍历的）；
   · 属于新分类 → 在该类的内容部件里，按 `ui_metrics` 的间距常量与 `qt_ui_kit` 的
     部件来写，别自己造尺寸、别直接 `setStyleSheet` qfluentwidgets 控件。
3. **取值走唯一读取口**（不许各处自己去读配置文件）；落盘位置由所属分类声明 ——
   新项统一进 `config_dir()/settings.json`，老的三档留在 `screen_presets.json`。

修订记录：
  v3.0.76 首次加入：新增 GlobalSettingsPage + ScreenPresetCard（自 project_lib_qt
          的 ScreenPresetDialog 迁出并扩到引擎全集）。
  v3.0.77 参数表 +1：补上「FWHM 上限 · 启用」开关（26 → 27 项，20 数值 + 7 判据
          开关），与识别页的开关一一对应；本页是按数据层的参数表遍历渲染的，
          所以只改数据层就自动多出这一行。数值格式化改调 qt_ui_kit.fmt_param_text，
          与识别页共用一套（两页显示必须一致）。
  v3.0.82 改版：入口从导航第④项移到顶部条最右端；本页改「左侧分类 + 右侧内容」，
          分类清单 `SETTINGS_SECTIONS` 驱动，五个新分类先占位。
          `GlobalSettingsPage.preset_card` 属性保留（`_selftest_3034_presets.py`
          直接取它）。
"""

from PySide6.QtCore import Qt, QSize
from PySide6.QtGui import QIntValidator, QDoubleValidator
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QGridLayout,
                               QLabel, QStackedWidget, QListWidgetItem)

from qfluentwidgets import (CardWidget, StrongBodyLabel, BodyLabel, CaptionLabel,
                            LineEdit, SwitchButton, ListWidget)

import project_model as pm
from qt_ui_kit import (PBtn, Lbl, accent_text_color, fmt_param_text,
                       make_scroll_area, install_wheel_relay)
import ui_metrics as M

# 与 project_lib_qt 的表单提示色保持一致（次级文字 / 校验错误）
_HINT = "#9a9a9a"
_ERR = "#ff7b72"


class ScreenPresetCard(CardWidget):
    """筛选参数三档预设卡：引擎全部判据参数 × 严格 / 适中 / 粗略。

    左起一列参数名，右起三列对应三档；判据开关单独成组，用胶囊开关表示。
    校验口径与数据层完全一致（同一张 SCREEN_PARAM_SPECS / SCREEN_PARAM_RANGES）。
    """

    LABEL_W = 200           # 参数名列宽（最长名「轨迹最短长度(对角比)」约 150px）
    VALUE_COL_MIN_W = 150   # 单档值列最小宽（放得下 0.0005 / 1000000）
    CARD_MAX_W = 820        # 卡片最大宽：再宽输入框就拉得过长，不好看也不好点

    _SPEC_BY_KEY = dict((s[0], s) for s in pm.SCREEN_PARAM_SPECS)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._levels = list(pm.SCREEN_LEVELS.keys())   # strict / balanced / coarse
        self._cells = {}      # (key, level) -> LineEdit
        self._switches = {}   # (key, level) -> SwitchButton
        self._group_labels = []   # 组标题（主题切换要重上强调色）
        self.setMaximumWidth(self.CARD_MAX_W)
        self._build()
        self.reload()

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
        v.setContentsMargins(*M.PAD_CARD)
        v.setSpacing(M.ROW_GAP)
        v.addWidget(Lbl(StrongBodyLabel, "筛选参数 · 三档预设", self))

        cap = Lbl(CaptionLabel,
                  "识别引擎的全部坏帧剔除判据，按「严格 / 适中 / 粗略」三档分别取值。"
                  "项目详情里选哪一档、这里定每档的具体阈值；改完点「保存」立即生效"
                  "（重新扫描 / 一键执行时按所选档位取值），所有项目共用这一套。"
                  "「FWHM 上限」「拉线占比上限」留空＝不判该条。", self)
        cap.setWordWrap(True)
        cap.setStyleSheet("color:%s;" % _HINT)
        v.addWidget(cap)

        grid = QGridLayout()
        grid.setContentsMargins(0, M.TITLE_GAP, 0, 0)
        grid.setHorizontalSpacing(M.LABEL_GAP)
        grid.setVerticalSpacing(M.ROW_GAP)
        grid.setColumnMinimumWidth(0, self.LABEL_W)
        for i in range(len(self._levels)):
            grid.setColumnMinimumWidth(i + 1, self.VALUE_COL_MIN_W)
            grid.setColumnStretch(i + 1, 1)
        v.addLayout(grid)

        span = len(self._levels) + 1     # 参数名 + 三档

        # 列头：三档档位名（居中）
        for i, lv in enumerate(self._levels):
            lb = Lbl(StrongBodyLabel, pm.SCREEN_LEVELS[lv], self)
            lb.setObjectName("presetLevelHead")
            lb.setAlignment(Qt.AlignCenter)
            lb.setFixedHeight(M.GAP_XL)
            grid.addWidget(lb, 0, i + 1)

        r = 1
        for gi, (grp, keys) in enumerate(pm.SCREEN_PARAM_GROUPS):
            # 组标题：横跨整行；非首组上方留 8px 呼吸位（组与组之间属「并列内容」）
            gh = QLabel(grp, self)
            gh.setStyleSheet("color:%s;font-weight:600;background:transparent;"
                             % accent_text_color())
            self._group_labels.append(gh)
            box = QWidget(self)
            bl = QVBoxLayout(box)
            bl.setContentsMargins(0, 0 if gi == 0 else M.GAP_SM, 0, 0)
            bl.setSpacing(0)
            bl.addWidget(gh)
            grid.addWidget(box, r, 0, 1, span)
            r += 1

            for key in keys:
                _key, name, kind, allow_blank = self._SPEC_BY_KEY[key]
                lb = Lbl(BodyLabel, name, self)
                lb.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
                lb.setFixedSize(self.LABEL_W, M.CTRL_H)
                grid.addWidget(lb, r, 0)

                if kind == "bool":
                    for i, lv in enumerate(self._levels):
                        grid.addWidget(self._mk_switch(key, lv), r, i + 1)
                else:
                    for i, lv in enumerate(self._levels):
                        grid.addWidget(self._mk_cell(key, lv, kind, allow_blank),
                                       r, i + 1)
                r += 1

        # 提示行：原生 QLabel + QSS（Fluent 的 Label 颜色会被全局样式表夺走）
        self.lb_err = QLabel("", self)
        self.lb_err.setObjectName("presetErr")
        self.lb_err.setFixedHeight(M.GAP_XL)   # 常驻占位，出错时卡片高度不跳
        self.lb_err.setWordWrap(True)
        self.lb_err.setStyleSheet("color:%s;background:transparent;" % _ERR)
        v.addWidget(self.lb_err)

        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(M.GAP_SM)
        b_reset = PBtn("恢复默认", parent=self)
        b_reset.setObjectName("btnPresetReset")
        b_reset.setFixedHeight(M.CTRL_H)
        b_reset.setToolTip("把三档全部填回内置默认值（还需点「保存」才写入）")
        b_reset.clicked.connect(self._restore)
        self.b_save = PBtn("保存", primary=True, parent=self)
        self.b_save.setObjectName("btnPresetSave")
        self.b_save.setFixedHeight(M.CTRL_H)
        self.b_save.setToolTip("校验通过后写入配置，所有项目共用")
        self.b_save.clicked.connect(self._save)
        row.addWidget(b_reset)
        row.addStretch(1)
        row.addWidget(self.b_save)
        v.addLayout(row)

    def _mk_switch(self, key, lv):
        """判据开关格：与上下行的输入框同列宽，开关居中。

        三处文本都要清空——qfluentwidgets 的 SwitchButton 默认带 On/Off 文案，
        不清空会在胶囊里右端裁字（v3.0.32 起的老规矩）。
        """
        sw = SwitchButton(self)
        sw.setText("")
        sw.setOnText("")
        sw.setOffText("")
        sw.setFixedSize(M.SW_W, M.GAP_XL)
        sw.setToolTip("「%s」档是否启用该项判据" % pm.SCREEN_LEVELS[lv])
        self._switches[(key, lv)] = sw
        box = QWidget(self)
        box.setFixedHeight(M.CTRL_H)
        h = QHBoxLayout(box)
        h.setContentsMargins(0, 0, 0, 0)
        h.addStretch(1)
        h.addWidget(sw)
        h.addStretch(1)
        return box

    def _mk_cell(self, key, lv, kind, allow_blank):
        """数值格：右对齐输入框。

        校验器只拦「形状」（负号、字母），语义范围留给保存时统一报错——免得用户
        想输 0.85 时被中途吞掉按键。
        """
        e = LineEdit(self)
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
            e.setPlaceholderText("留空＝不判")
        self._cells[(key, lv)] = e
        return e

    # ---------------- 取值 / 回填 ---------------- #
    def refresh_theme_colors(self):
        """主题切换后重上组标题的强调色（与其它页同一入口，由 MainWindow 调用）。"""
        color = accent_text_color()
        for lb in self._group_labels:
            lb.setStyleSheet("color:%s;font-weight:600;background:transparent;"
                             % color)

    def reload(self):
        """从配置目录重新读一份生效值填进格子（切页 / 保存后调用）。"""
        self._fill(pm.screen_presets_effective())

    def _fill(self, data):
        """把一份 {level: {key: value}} 写进所有格子（None → 空文本）。"""
        for (key, lv), e in self._cells.items():
            kind = self._SPEC_BY_KEY[key][2]
            val = (data.get(lv) or {}).get(key)
            e.setText("" if val is None else self._fmt(val, kind))
        for (key, lv), sw in self._switches.items():
            sw.setChecked(bool((data.get(lv) or {}).get(key, True)))

    def _restore(self):
        """恢复默认：只改格子里的值，不落盘（仍需点保存）。"""
        self._fill(pm.SCREEN_PRESETS_DEFAULT)
        self._say("已填回内置默认值，点「保存」后生效", ok=True)

    def _say(self, text, ok=False):
        self.lb_err.setStyleSheet("color:%s;background:transparent;"
                                  % (_HINT if ok else _ERR))
        self.lb_err.setText(text)

    # ---------------- 校验 / 保存 ---------------- #
    def _collect(self):
        """读出并校验全部格子。返回 (data, "") 或 (None, 错误文案)。"""
        out = {}
        for lv in self._levels:
            name_lv = pm.SCREEN_LEVELS[lv]
            one = {}
            for key, name, kind, allow_blank in pm.SCREEN_PARAM_SPECS:
                if kind == "bool":
                    one[key] = bool(self._switches[(key, lv)].isChecked())
                    continue
                txt = self._cells[(key, lv)].text().strip()
                if not txt:
                    if allow_blank:
                        one[key] = None
                        continue
                    return None, "「%s」档的「%s」不能留空" % (name_lv, name)
                if kind == "int":
                    try:
                        one[key] = int(txt)
                    except ValueError:
                        return None, "「%s」档的「%s」必须是整数，当前填的是 %s" \
                            % (name_lv, name, txt)
                else:
                    try:
                        one[key] = float(txt)
                    except ValueError:
                        return None, "「%s」档的「%s」必须是数字，当前填的是 %s" \
                            % (name_lv, name, txt)
                lo, hi = pm.SCREEN_PARAM_RANGES[key]
                if not (lo <= one[key] <= hi):
                    return None, "「%s」档的「%s」超出范围：应在 %s ~ %s 之间" \
                        % (name_lv, name, self._fmt(lo, kind), self._fmt(hi, kind))
            # 交叉校验：FWHM 下限不能超过上限（上限留空＝不判上限，跳过）
            if one.get("fwhm_max") is not None \
                    and one["fwhm_min"] > one["fwhm_max"]:
                return None, "「%s」档的 FWHM 下限 %s 不能大于上限 %s" \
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
            self._say("写入配置失败——配置目录不可写？")
            return
        self.reload()          # 按「只存差异」的规则回读一遍，界面与磁盘对齐
        self._say("已保存，所有项目共用（重新扫描 / 一键执行时生效）", ok=True)


class _Placeholder(CardWidget):
    """分类下暂时没有可改项时的占位卡：写清楚「将来放什么」。

    留白比空白页好——用户点进一个还没做的分类，至少知道自己没点错地方。
    接入真实内容时，把 `SETTINGS_SECTIONS` 里那一类的工厂换掉即可。
    """

    def __init__(self, title, note, bullets, parent=None):
        super().__init__(parent)
        self.setMaximumWidth(ScreenPresetCard.CARD_MAX_W)
        v = QVBoxLayout(self)
        v.setContentsMargins(*M.PAD_CARD)
        v.setSpacing(M.ROW_GAP)
        v.addWidget(Lbl(StrongBodyLabel, title, self))

        cap = Lbl(CaptionLabel, note, self)
        cap.setWordWrap(True)
        cap.setStyleSheet("color:%s;" % _HINT)
        v.addWidget(cap)

        for b in bullets:
            lb = Lbl(BodyLabel, "· " + b, self)
            lb.setStyleSheet("color:%s;" % _HINT)
            v.addWidget(lb)

        tail = Lbl(CaptionLabel, "以上各项将在后续版本里逐项接入。", self)
        tail.setStyleSheet("color:%s;" % _HINT)
        v.addWidget(tail)


# ---------------------------------------------------------------------- #
# 设置分类清单 —— 本页结构的唯一出处
#
# 每行 = (key, 标题, 一句话说明, 内容工厂)；内容工厂是 callable(parent) -> QWidget。
# 左侧分类栏与右侧内容页都是照这份清单生成的：**加分类只改这里 + 给个部件**。
# ---------------------------------------------------------------------- #
def _placeholder(title, note, bullets):
    """内容工厂：生成一个「该类暂无设置项」的占位部件。"""
    def build(parent):
        return _Placeholder(title, note, bullets, parent)
    return build


SETTINGS_SECTIONS = (
    ("screen", "筛选与判据", "坏帧判据阈值与三档预设",
     lambda parent: ScreenPresetCard(parent)),
    ("paths", "文件与路径", "外部程序与星图 / 星表位置",
     _placeholder("文件与路径", "这里集中放各类外部文件的位置，供对齐、解析与后期调用。",
                  ("Siril 命令行（siril-cli）路径",
                   "GraXpert 可执行文件路径",
                   "本地星图 / 星表数据路径",
                   "默认素材目录 / 输出目录 / 过程文件目录"))),
    ("process", "处理默认值", "新建项目与一键执行的默认取值",
     _placeholder("处理默认值", "新建项目、一键执行时如果没有特别指定，就用这里的值。",
                  ("默认筛选档位（严格 / 适中 / 粗略）",
                   "默认画幅策略、默认分段策略",
                   "默认堆栈参数（对齐方式、叠加算法等）"))),
    ("canvas", "无限画布", "画布用到的外部程序与资源路径",
     _placeholder("无限画布", "无限画布调用到的外部程序与资源位置都记在这里。",
                  ("画布相关第三方程序路径",
                   "素材库 / 资源库所在位置",
                   "画布缓存目录"))),
    ("ui", "界面与显示", "外观与显示相关",
     _placeholder("界面与显示", "外观相关的开关与尺寸。目前产品只保留深色配色。",
                  ("启动页与窗口恢复方式",
                   "封面缩略图尺寸与质量"))),
    ("adv", "高级与诊断", "日志、缓存与配置的维护入口",
     _placeholder("高级与诊断", "出问题时要看、要清、要备份的东西都在这一类。",
                  ("日志目录（运行流水 / 错误日志）",
                   "缓存占用与一键清理",
                   "配置备份与恢复、恢复出厂设置"))),
)


class GlobalSettingsPage(QWidget):
    """全局设置页：与具体项目无关的设置集中在这里（左侧分类 + 右侧内容）。

    分类与内容全部由本文件顶部的 `SETTINGS_SECTIONS` 决定 —— 加一个分类只需在
    那份清单里加一行、给一个内容部件，左栏与右栏都会自动长出来。
    """

    def __init__(self, parent=None):
        super().__init__(parent)

        outer = QHBoxLayout(self)
        outer.setContentsMargins(*M.PAD_PAGE)
        outer.setSpacing(M.GAP_LG)

        # ---------------- 左：分类栏 ---------------- #
        left = QWidget(self)
        left.setFixedWidth(M.SETTINGS_NAV_W)
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        lv.setSpacing(M.GAP_SM)
        lv.addWidget(Lbl(StrongBodyLabel, "全局设置", left))
        sub = Lbl(CaptionLabel, "所有项目共用", left)
        sub.setStyleSheet("color:%s;" % _HINT)
        lv.addWidget(sub)

        # 用 qfluentwidgets 的 ListWidget：它**自带** Fluent 细滚动条，所以不归
        # qt_ui_kit.install_fluent_scrollbars 管（那条约定针对**原生** QListWidget）。
        self.nav = ListWidget(left)
        self.nav.setObjectName("settingsNav")
        lv.addWidget(self.nav, 1)

        # ---------------- 右：内容区 ---------------- #
        self.stack = QStackedWidget(self)

        outer.addWidget(left, 0)
        outer.addWidget(self.stack, 1)

        self._bodies = {}
        for key, title, note, build in SETTINGS_SECTIONS:
            body = build(self)

            item = QListWidgetItem(title)
            item.setSizeHint(QSize(0, M.ROW_PITCH))
            item.setToolTip(note)
            self.nav.addItem(item)

            # 每一类各自滚动（滚动框走唯一入口 make_scroll_area + 滚轮转发）
            scroll = make_scroll_area(self, body)
            install_wheel_relay(scroll)
            self.stack.addWidget(scroll)

            self._bodies[key] = body

        # `_selftest_3034_presets.py` 直接取这个属性名，别改。
        self.preset_card = self._bodies.get("screen")

        self.nav.currentRowChanged.connect(self._on_nav)
        self.nav.setCurrentRow(0)

    def _on_nav(self, row):
        if 0 <= row < self.stack.count():
            self.stack.setCurrentIndex(row)

    def showEvent(self, event):
        """每次显示时按磁盘上的生效值重填一遍（别处可能刚改过）。"""
        super().showEvent(event)
        self.reload()

    def reload(self):
        """把各分类内容按磁盘上的生效值重填一遍。"""
        for body in self._bodies.values():
            fn = getattr(body, "reload", None)
            if callable(fn):
                try:
                    fn()
                except Exception:
                    pass

    def refresh_theme_colors(self):
        """主题切换后刷新页内自绘颜色（与其它页同一入口，由 MainWindow 调用）。"""
        for body in self._bodies.values():
            fn = getattr(body, "refresh_theme_colors", None)
            if callable(fn):
                try:
                    fn()
                except Exception:
                    pass
