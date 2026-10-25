# -*- coding: utf-8 -*-
"""AstroImageFilter · 「全局设置」页
（v3.0.76 新建 / v3.0.82 改版 / v3.0.83 判据卡片 / v3.0.84 分区 + 层次）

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

v3.0.83（用户：「将每个判据开关与其所控制的相关参数合并到同一张卡片内展示……
开关关闭时，其所对应的……相关参数就变灰不可更改」）：
  1. **一个判据一张卡**（`ScreenJudgeCard`）——卡片怎么分、哪个开关管哪些参数，
     全部取自 `project_model.SCREEN_JUDGE_CARDS`。卡内是「判据名 → 开关行 →
     它控制的参数行」，三档并排。
  2. **关掉的判据：参数变灰不可改**（不隐藏）——格子永远看得见、值永远保留，
     只是 `setEnabled(False)`：qfluentwidgets 自带禁用态会把文字转灰、底线转淡，
     不需要、也不许自己写样式。
  3. **保存条整页一个**，固定在滚动区下方。

v3.0.84 改版（用户：「全局设置界面展开后，不要将全部内容平铺铺满整个页面，
避免显得缺乏设计感和层次感……采用分区、折叠、分组或渐进式展示等方式控制信息密度，
突出重点选项，留出合理的留白与视觉层级」）：
  1. **分区**：六张判据卡 + 检测基础卡按「看什么」归到**三区**
     （星点形态 / 画面整体 / 检测基础），分区表取自 `project_model.SCREEN_JUDGE_SECTIONS`。
     区头条 = 区名（强调色、大一号）+ 一句话说明 + 右侧「N 项」。原来 7 张同构卡片
     从顶排到底，没有「块」的概念，所以看着像一张数据表而不是分层的信息。
  2. **留白节奏（三级，全部走 `ui_metrics`）**：页边距 `PAD_PAGE` 16 /
     **区之间 `SETTINGS_GROUP_GAP` 32** / 卡之间 `GAP_SM` 8 / 卡内行间 `ROW_GAP` 4。
     32 > 8 > 4 三级落差，分组一眼看得出来 —— 之前整页只有一种间距。
  3. **分区可折叠**（用户主动点，**不是**开关驱动）：点区头任意位置收起本区，收起后
     只留区头那一行（仍显示「N 项」）。**默认全展开**（不违背「把所有的参数都罗列
     出来」）；用户收起过哪些区记在 `settings.json`，下次进来保持。
     ⚠️ 与 v3.0.83 否掉的「开关关掉就把参数收起来」是两回事：那个不做，参数永远看得见。
  4. **档位列头移出滚动区**：卡片滚它不滚，滚到第十屏也知道哪一列是严格 / 适中 / 粗略。
  5. **卡头状态摘要**：每张判据卡卡头右侧显示这条判据在哪些档开着（「三档都开」/
     「严格 · 适中」/「三档都关」），不展开也一眼看得出状态。
  6. 页头那一大段说明拆进各区的一句话里，页头只留两行。

本页内容
--------
· 「筛选与判据」：三区（星点形态 4 卡 / 画面整体 2 卡 / 检测基础 1 卡）。
· 「项目数据与备份」（v3.1.66）：项目信息保存在哪、打开文件夹、搬家、备份/恢复、
  换电脑后批量替换素材路径前缀。
· 其余分类（文件与路径 / 界面与显示 / 高级与诊断）目前是占位卡，写清楚将来放什么，
  后续版本逐项接入。
· 「无限画布」同样是占位卡，但对应功能**尚未上线**（v3.1.66 起正文写明「开发中、
  暂未开放」）：`canvas_module/` 与主界面零引用，既无入口也不打包进分发版。
  上线接内容时把该分类的工厂换掉，并把副标题里的「开发中」去掉。

组织方式
--------
判据怎么分卡、哪个开关管哪些参数取自 `project_model.SCREEN_JUDGE_CARDS` /
`SCREEN_BASE_CARD`；卡怎么分区取自 `SCREEN_JUDGE_SECTIONS`；参数名、类型、是否
允许留空取自 `SCREEN_PARAM_SPECS`，取值区间取自 `SCREEN_PARAM_RANGES` ——
**界面不另抄一份表**。以后往数据层加一行参数 / 一张卡 / 一个区，本页自动长出来
（`project_model` 里的 assert 会先把关：漏挂到卡上或漏归到区里，导入时直接报错）。

新增分类 / 新增配置项的接入规范
-------------------------------
1. **加分类**：在 `SETTINGS_SECTIONS` 加一行 `(key, 标题, 一句话说明, 内容工厂)`。
   内容工厂是 `callable(parent) -> QWidget`。滚动默认由本页统一包（唯一入口
   `qt_ui_kit.make_scroll_area`）；部件自带滚动时声明 `self_managed_scroll = True`，
   本页就不再套一层。
2. **加配置项**：先看它属于哪个分类。
   · 属于「筛选与判据」这种已由数据层驱动的分类 → 只改 `project_model` 的参数表与
     判据卡片表，本页零改动（渲染是照表遍历的）；
   · 属于新分类 → 在该类的内容部件里，按 `ui_metrics` 的间距常量与 `qt_ui_kit` 的
     部件来写，别自己造尺寸、别直接 `setStyleSheet` qfluentwidgets 控件
     （**要「变灰不可改」一律走 `setEnabled(False)`**，不要自定义灰样式）。
3. **取值走唯一读取口**：普通全局配置项走 `project_model.load_settings()` /
   `get_ui_state()`，界面偏好走 `set_ui_state()` —— 别处不许自己 open 配置文件。
   落盘位置由所属分类声明：新项统一进 `config_dir()/settings.json`，
   老的三档留在 `screen_presets.json`。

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
  v3.0.83 改版：一个判据一张卡，开关与它管的参数同卡相邻；判据关掉时参数**变灰
          不可改**（不隐藏、不清值）；保存条整页一个并固定在滚动区下方。
          `preset_card._cells` / `._switches` / `LABEL_W` 与 `presetLevelHead`
          列头等既有接口一律保留（老护栏 `_selftest_3034_presets.py` 直接取它们）。
  v3.0.84 改版：三区 + 三级留白节奏 + 分区可折叠（默认全展开、记住用户收起的）+
          档位列头移出滚动区（不随卡片滚走）+ 卡头状态摘要。折叠态落
          `settings.json`（`pm.get_ui_state` / `set_ui_state`，本页是这条链路的
          第一个使用方）。`_cells` / `_switches` / `LABEL_W` / `presetLevelCard`
          等接口与列头的 objectName 全部保留。
  v3.1.57 布局修正（用户 2026-10-18：「设置卡片里红框里每个界面里，文字或者输入框的
          布局，现在的间距都太大了，以后这种布局问题要自检」）：7 个单卡分类的 body
          原来直接交给 `setWidgetResizable` 的滚动区，**切到该页时**被拉到视口满高
          （716px），卡内 QVBoxLayout 把多出的 580 多像素平摊给每个子项（实测标题
          220、说明 220、输入行 220）。间距常量本身没错，被撑开的是控件自己。
          ① `GlobalSettingsPage` 给每页套一层顶对齐宿主（尾部 addStretch 吸收余高），
             这是「塞进滚动区」的唯一出口，以后新加分类自动受益；
          ② `IsolatedSizeCard` / `PerfCard` / `_Placeholder` 按「段间分级」重排：
             标题↔说明 4、说明↔首行 8、行间 4、末行↔按钮 12（用户选的档位）。
          ⚠️ 自检量几何**必须先切到该分类**：未显示的页量到的是 sizeHint（150），
          看着正常其实是假绿（见 `_selftest_3029_grid.py` 的 C3 组）。
  v3.1.66 新增分类「项目数据与备份」：`DataDirCard` 三张卡——保存位置（显示真实
          路径 / 打开文件夹 / 搬家 / 改回默认）、备份与恢复、素材位置变了（旧前缀
          → 新前缀，先预览再执行）。全部动作走 `project_model.datadir`，本页不碰
          文件复制。⚠️ 卡里的按钮与路径框都打了 `no_dirty` 属性：它们不是「设置
          项」，否则点「打开文件夹」就会触发关卡片时的「有改动没保存」提示。
          ⚠️ 显示路径必须取 `pm.config_dir()`，不能取 `data_dir_state()` 的路径——
          环境变量隔离运行时两者不同（自检、绿色启动）。
"""

import os

from PySide6.QtCore import Qt, QSize, QUrl
from PySide6.QtGui import QIntValidator, QDoubleValidator, QDesktopServices
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QGridLayout,
                               QLabel, QStackedWidget, QListWidgetItem,
                               QAbstractButton, QComboBox, QLineEdit,
                               QFileDialog)

from qfluentwidgets import (CardWidget, StrongBodyLabel, BodyLabel, CaptionLabel,
                            LineEdit, SwitchButton, ListWidget, FluentIcon,
                            ComboBox, SpinBox)

import project_model as pm
from qt_ui_kit import (PBtn, TTBtn, Lbl, accent_text_color, fmt_param_text,
                       make_scroll_area, install_wheel_relay, ask, err, info, warn)
import ui_metrics as M

# v3.1.24：「性能」卡的「内存预算」提示要显示本机当前可用内存 → 按档位算出的预计
# 预算，得知道预留量与默认比例，故只读借用引擎的探测口。引擎缺失不致命（提示留白、
# 档位照常可存），故照 stack_page_qt 的惯例 try/except 兜住。
try:
    import astro_stack as ast
except Exception:
    ast = None

# 与 project_lib_qt 的表单提示色保持一致（次级文字 / 校验错误）
_HINT = "#9a9a9a"
_ERR = "#ff7b72"
_DIM = "#6f6f6f"        # 比 _HINT 更淡：「这条判据三档都关着」这类「没在用」的说明

# 记住「哪些分区被用户收起了」的键（落 settings.json 的 ui 段）
UI_KEY_COLLAPSED = "judge_collapsed_sections"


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
        self.head.setToolTip("点这一行展开 / 收起「%s」" % title)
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
        self.btn_fold.setToolTip("展开 / 收起本区")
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
        self.lb_count.setText("%d 项" % n)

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
                  "坏帧剔除判据的三档阈值，所有项目共用。项目详情里选哪一档，这里就定"
                  "每档的具体值，改完点最下方「保存」。开关关掉 → 它管的参数变灰不可改"
                  "（值保留）；「FWHM 上限」「拉线占比上限」留空＝不判该条。",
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
                "这些是决定「怎么算」的检测阈值（数出多少颗星、背景取到哪一档），"
                "不决定「判不判」，所以不受判据开关控制，始终可改。"
                "v3.1.110 起这四项**不分档位**：三档共用一个值，改一次全档生效。",
                parent)
            self._heads.append(card.head_label)
            card.sum_label.setText("三档共用")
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
            name = name + "（共用）"
        lb = Lbl(BodyLabel, name, card)
        lb.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        lb.setFixedSize(self.LABEL_W, M.CTRL_H)
        if len(lv_list) < len(self._levels):
            lb.setToolTip("这一项不分档位：三档用同一个值，改一次即对全部生效")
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
        sw.setToolTip("「%s」档是否启用该项判据；关掉后它管的参数变灰、不再剔帧"
                      "（值仍保留）" % pm.SCREEN_LEVELS[lv])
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
            e.setPlaceholderText("留空＝不判")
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
        b_reset = PBtn("恢复默认", parent=bar)
        b_reset.setObjectName("btnPresetReset")
        b_reset.setFixedHeight(M.CTRL_H)
        b_reset.setToolTip("把三档全部填回内置默认值（还需点「保存」才写入）")
        b_reset.clicked.connect(self._restore)
        self.b_save = PBtn("保存", primary=True, parent=bar)
        self.b_save.setObjectName("btnPresetSave")
        self.b_save.setFixedHeight(M.CTRL_H)
        self.b_save.setToolTip("校验通过后写入配置，所有项目共用")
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
                lb.setText("三档都关")
                lb.setStyleSheet("color:%s;" % _DIM)
            elif len(on) == len(names):
                lb.setText("三档都开")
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
        self._say("已填回内置默认值，点「保存」后生效", ok=True)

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
                       else "三档共用")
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


class IsolatedSizeCard(CardWidget):
    """「素材与分组」分类的内容：**孤立尺寸剔除**（v3.0.106）。

    一条数值项：同尺寸出现次数上限。原始素材总是成批的（同尺寸几十上百帧），
    而外挂软件（Siril 等）逐帧裁出来的中间文件同尺寸只出现 1 次 —— 出现次数
    ≤ 上限即视为加工产物，分组前剔掉，免得混叠时画布取并集、成品边缘出黑条。

    默认值 1（同尺寸只出现 1 次就剔），可选 1~3。读取 / 写入都走
    `project_model` 的唯一出口，本页不自己解析配置。
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMaximumWidth(ScreenPresetCard.CARD_MAX_W)
        self._w_label = 132
        v = QVBoxLayout(self)
        v.setContentsMargins(*M.PAD_CARD)
        v.setSpacing(M.ROW_GAP)      # 段内行距 4；段与段之间靠 addSpacing 再补（见下）
        v.addWidget(Lbl(StrongBodyLabel, "孤立尺寸剔除", self))

        note = Lbl(CaptionLabel,
                   "外挂软件（Siril / PixInsight 等）逐帧裁出来的中间文件，画幅尺寸"
                   "往往独一份；与原始素材混在一起叠加会让画布取并集、成品边缘出现"
                   "黑条。这里按「画幅尺寸出现次数」把它们挡在分组之外。", self)
        note.setWordWrap(True)
        note.setStyleSheet("color:%s;" % _HINT)
        v.addWidget(note)

        # 段间分级（v3.1.57）：说明 → 首个输入行 8（= 行距 4 + 额外 4）
        v.addSpacing(M.GAP_XS)

        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(M.GAP_SM)
        lb = Lbl(BodyLabel, "同尺寸出现次数上限", self)
        lb.setFixedWidth(self._w_label)
        row.addWidget(lb)
        self.edit = LineEdit(self)
        self.edit.setFixedWidth(90)
        self.edit.setFixedHeight(M.CTRL_H)
        self.edit.setValidator(QIntValidator(int(pm.ISOLATED_SIZE_MAX_N_MIN),
                                             int(pm.ISOLATED_SIZE_MAX_N_MAX), self))
        self.edit.setToolTip("出现次数 ≤ 此值的画幅，视为加工产物剔除。"
                             "默认 %d，可选 %d~%d"
                             % (pm.DEFAULT_ISOLATED_SIZE_MAX_N,
                                pm.ISOLATED_SIZE_MAX_N_MIN,
                                pm.ISOLATED_SIZE_MAX_N_MAX))
        row.addWidget(self.edit)
        hint = Lbl(CaptionLabel,
                   "默认 %d；可选 %d~%d（数值越大剔得越狠）"
                   % (pm.DEFAULT_ISOLATED_SIZE_MAX_N,
                      pm.ISOLATED_SIZE_MAX_N_MIN, pm.ISOLATED_SIZE_MAX_N_MAX), self)
        hint.setStyleSheet("color:%s;" % _HINT)
        row.addWidget(hint)
        row.addStretch(1)
        v.addLayout(row)

        # 段间分级（v3.1.57）：配置区 → 操作区（按钮行）12（= 行距 4 + 额外 8）
        v.addSpacing(M.GAP_SM)

        bar = QHBoxLayout()
        bar.setContentsMargins(0, 0, 0, 0)
        bar.setSpacing(M.GAP_SM)
        self.lb_err = Lbl(CaptionLabel, "", self)
        self.b_reset = PBtn("恢复默认", parent=self)
        self.b_reset.setFixedHeight(M.CTRL_H)
        self.b_reset.clicked.connect(self._restore)
        self.b_save = PBtn("保存", primary=True, parent=self)
        self.b_save.setFixedHeight(M.CTRL_H)
        self.b_save.clicked.connect(self._save)
        bar.addWidget(self.lb_err)
        bar.addStretch(1)
        bar.addWidget(self.b_reset)
        bar.addWidget(self.b_save)
        v.addLayout(bar)

        self.reload()

    def reload(self):
        self.edit.setText(str(pm.isolated_size_max_n()))

    def _restore(self):
        self.edit.setText(str(pm.DEFAULT_ISOLATED_SIZE_MAX_N))
        self._say("已填回默认值，点「保存」后生效", ok=True)

    def _say(self, text, ok=False):
        self.lb_err.setStyleSheet("color:%s;background:transparent;"
                                  % (_HINT if ok else _ERR))
        self.lb_err.setText(text)

    def _save(self):
        txt = self.edit.text().strip()
        try:
            n = int(txt)
        except ValueError:
            self._say("请填整数（%d~%d）"
                      % (pm.ISOLATED_SIZE_MAX_N_MIN,
                         pm.ISOLATED_SIZE_MAX_N_MAX))
            return
        if not (pm.ISOLATED_SIZE_MAX_N_MIN <= n <= pm.ISOLATED_SIZE_MAX_N_MAX):
            self._say("超出范围：应在 %d ~ %d 之间"
                      % (pm.ISOLATED_SIZE_MAX_N_MIN,
                         pm.ISOLATED_SIZE_MAX_N_MAX))
            return
        if not pm.set_isolated_size_max_n(n):
            self._say("写入配置失败——配置目录不可写？")
            return
        self.reload()
        self._say("已保存，所有项目共用（重新分组时生效）", ok=True)


class AlignCard(CardWidget):
    """「处理默认值」分类的内容：**堆栈对齐参数**（v3.1.59）。

    五项全局共用（所有项目）：旋转上限 / 星点数上限 / 残差场局部修正 /
    对齐质量筛选 / 迭代精修。读取 / 写入都走 `project_model.screen` 的唯一出口
    （`pm.align_settings()` / `pm.set_align_settings()`），本页不自己解析配置。

    背景（LBN 576 实测）：旧默认「旋转上限 8°」对跨夜长焦距场旋不够（超限帧回退
    纯平移＝没校旋转）；「星点数 150」偏少、亮星分布不均时拟合有偏；全局相似
    变换校不掉「场旋在天区不同位置偏移不同」的位置相关残差（星点被抹开）。
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMaximumWidth(ScreenPresetCard.CARD_MAX_W)
        self._w_label = 132
        v = QVBoxLayout(self)
        v.setContentsMargins(*M.PAD_CARD)
        v.setSpacing(M.ROW_GAP)
        v.addWidget(Lbl(StrongBodyLabel, "堆栈对齐参数", self))

        note = Lbl(CaptionLabel,
                   "对齐阶段怎么把每一帧对准参考帧。与具体项目无关，所有项目共用；"
                   "一键执行与堆栈页都按这里的设置运行。", self)
        note.setWordWrap(True)
        note.setStyleSheet("color:%s;" % _HINT)
        v.addWidget(note)

        # 段间分级（v3.1.57）：说明 → 首个输入行 8（= 行距 4 + 额外 4）
        v.addSpacing(M.GAP_XS)

        # ---- 旋转上限（小数，LineEdit + QDoubleValidator，同 IsolatedSizeCard 模式）----
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(M.GAP_SM)
        lb = Lbl(BodyLabel, "旋转上限", self)
        lb.setFixedWidth(self._w_label)
        row.addWidget(lb)
        self.rot_edit = LineEdit(self)
        self.rot_edit.setFixedWidth(90)
        self.rot_edit.setFixedHeight(M.CTRL_H)
        _dv = QDoubleValidator(pm.ALIGN_MAX_ROT_MIN, pm.ALIGN_MAX_ROT_MAX, 1, self)
        _dv.setNotation(QDoubleValidator.StandardNotation)
        self.rot_edit.setValidator(_dv)
        self.rot_edit.setToolTip("单帧旋转超过这个角度就判「旋转异常」、回退纯平移。"
                                 "跨夜长焦距场旋大，默认 %g°；给到 %g° 以内容许更大的场旋。"
                                 % (pm.ALIGN_DEFAULTS["max_rot_deg"],
                                    pm.ALIGN_MAX_ROT_MAX))
        row.addWidget(self.rot_edit)
        hint = Lbl(CaptionLabel,
                   "默认 %g°；可选 %g~%g°（越大越能校住大场旋，过大会把误匹配也当旋转接受）"
                   % (pm.ALIGN_DEFAULTS["max_rot_deg"],
                      pm.ALIGN_MAX_ROT_MIN, pm.ALIGN_MAX_ROT_MAX), self)
        hint.setStyleSheet("color:%s;" % _HINT)
        row.addWidget(hint)
        row.addStretch(1)
        v.addLayout(row)

        # ---- 星点数上限（整数 SpinBox）----
        self.lb_stars, self.stars_spin = self._spin_row(
            v, "星点数上限",
            "每帧最多取多少颗最亮的星参与对齐。默认 %d；给得越多、星点在图上分布越均匀，"
            "拟合出的变换在边缘也越准（亮星集中在一侧时小值会有偏）。"
            % pm.ALIGN_DEFAULTS["max_stars"])
        self.stars_spin.setRange(int(pm.ALIGN_MAX_STARS_MIN),
                                 int(pm.ALIGN_MAX_STARS_MAX))
        hint2 = Lbl(CaptionLabel,
                    "默认 %d；可选 %d~%d（越多越准也越慢）"
                    % (pm.ALIGN_DEFAULTS["max_stars"],
                       pm.ALIGN_MAX_STARS_MIN, pm.ALIGN_MAX_STARS_MAX), self)
        hint2.setStyleSheet("color:%s;" % _HINT)
        hint2.setContentsMargins(self._w_label + M.GAP_SM, 0, 0, 0)
        v.addWidget(hint2)

        # ---- 三个开关 ----
        self.sw_local = self._switch_row(
            v, "残差场局部修正",
            "全局变换拟合后，用内点星的残差建一张位移图，对每一帧做局部微调。"
            "治「场旋在天区不同位置偏移不同」——星点不再被抹开（LBN 576 实测星点"
            "胖 18%% 的主因）。默认开。")
        self.sw_quality = self._switch_row(
            v, "对齐质量筛选",
            "堆栈前按对齐残差挑帧：残差明显大于中位水平的帧不进堆栈，"
            "避免个别脏帧把星点拖花。默认开。")
        self.sw_refine = self._switch_row(
            v, "迭代精修",
            "第一次拟合后再用内点星迭代一轮。引擎内部本就有精修，这一轮增益很小、"
            "每帧多花几毫秒；默认关，需要时再开。")

        # ---- 成像质量两项（v3.1.66）：星点发胖的两个真凶 ----
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(M.GAP_SM)
        lb = Lbl(BodyLabel, "重采样插值", self)
        lb.setFixedWidth(self._w_label)
        row.addWidget(lb)
        self.warp_box = ComboBox(self)
        self.warp_box.setFixedWidth(160)
        self.warp_box.addItem("Lanczos4（锐，默认）", userData="lanczos4")
        self.warp_box.addItem("双线性（快，偏糊）", userData="linear")
        self.warp_box.setToolTip(
            "对齐时每帧都要重采样一次。双线性只要帧带一点旋转，就固定把星点加宽 "
            "0.19~0.21px（与角度无关，是插值核本身的损失）；Lanczos4 只加 0.00~0.03px。"
            "代价是慢约 5 倍（每帧多几十毫秒）。")
        row.addWidget(self.warp_box)
        hint_w = Lbl(CaptionLabel, "默认 Lanczos4；嫌慢可换回双线性", self)
        hint_w.setStyleSheet("color:%s;" % _HINT)
        row.addWidget(hint_w)
        row.addStretch(1)
        v.addLayout(row)

        self.sw_debayer = self._switch_row(
            v, "高质量去马赛克",
            "单通道拜耳原始帧转彩色时的插值算法。关闭＝OpenCV 双线性：亮度星点被撑宽约 "
            "0.48px，而且 R/B 通道比 G 还胖（LBN 576 实测 R 3.66 / G 3.18 / B 3.52）。"
            "开启＝Malvar-He-Cutler 5x5 核：亮度只多 0.14px、三通道齐平。"
            "默认开；代价是每帧多约 0.3 秒。")
        hint_d = Lbl(CaptionLabel,
                     "默认开（关掉更快，但星点会明显变胖）", self)
        hint_d.setStyleSheet("color:%s;" % _HINT)
        hint_d.setContentsMargins(self._w_label + M.GAP_SM, 0, 0, 0)
        v.addWidget(hint_d)

        # 段间分级（v3.1.57）：配置区 → 操作区（按钮行）12（= 行距 4 + 额外 8）
        v.addSpacing(M.GAP_SM)

        bar = QHBoxLayout()
        bar.setContentsMargins(0, 0, 0, 0)
        bar.setSpacing(M.GAP_SM)
        self.lb_err = Lbl(CaptionLabel, "", self)
        self.b_reset = PBtn("恢复默认", parent=self)
        self.b_reset.setFixedHeight(M.CTRL_H)
        self.b_reset.clicked.connect(self._restore)
        self.b_save = PBtn("保存", primary=True, parent=self)
        self.b_save.setFixedHeight(M.CTRL_H)
        self.b_save.clicked.connect(self._save)
        bar.addWidget(self.lb_err)
        bar.addStretch(1)
        bar.addWidget(self.b_reset)
        bar.addWidget(self.b_save)
        v.addLayout(bar)

        self.reload()

    def _spin_row(self, parent_layout, label, tip):
        """整数输入行。返回 `(label, SpinBox)`。"""
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(M.GAP_SM)
        lb = Lbl(BodyLabel, label, self)
        lb.setFixedWidth(self._w_label)
        row.addWidget(lb)
        sp = SpinBox(self)
        sp.setFixedWidth(110)
        sp.setFixedHeight(M.CTRL_H)
        sp.setToolTip(tip)
        row.addWidget(sp)
        row.addStretch(1)
        parent_layout.addLayout(row)
        return lb, sp

    def _switch_row(self, parent_layout, label, tip):
        """开关行：标签 + SwitchButton（三处文本清空，同 ScreenPresetCard 老规矩）。"""
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(M.GAP_SM)
        lb = Lbl(BodyLabel, label, self)
        lb.setFixedWidth(self._w_label)
        row.addWidget(lb)
        sw = SwitchButton(self)
        sw.setText("")
        sw.setOnText("")
        sw.setOffText("")
        sw.setFixedSize(M.SW_W, M.GAP_XL)
        sw.setToolTip(tip)
        row.addWidget(sw)
        row.addStretch(1)
        parent_layout.addLayout(row)
        return sw

    def reload(self):
        a = pm.align_settings()
        self.rot_edit.setText(("%g" % a["max_rot_deg"]))
        self.stars_spin.setValue(int(a["max_stars"]))
        self.sw_local.setChecked(bool(a["local_warp"]))
        self.sw_quality.setChecked(bool(a["quality_filter"]))
        self.sw_refine.setChecked(bool(a["refine"]))
        self.sw_debayer.setChecked(bool(a["demosaic_quality"]))
        self.warp_box.setCurrentIndex(0 if a["warp_interp"] == "lanczos4" else 1)

    def _restore(self):
        self.rot_edit.setText("%g" % pm.ALIGN_DEFAULTS["max_rot_deg"])
        self.stars_spin.setValue(int(pm.ALIGN_DEFAULTS["max_stars"]))
        self.sw_local.setChecked(bool(pm.ALIGN_DEFAULTS["local_warp"]))
        self.sw_quality.setChecked(bool(pm.ALIGN_DEFAULTS["quality_filter"]))
        self.sw_refine.setChecked(bool(pm.ALIGN_DEFAULTS["refine"]))
        self.sw_debayer.setChecked(bool(pm.ALIGN_DEFAULTS["demosaic_quality"]))
        self.warp_box.setCurrentIndex(
            0 if pm.ALIGN_DEFAULTS["warp_interp"] == "lanczos4" else 1)
        self._say("已填回默认值，点「保存」后生效", ok=True)

    def _say(self, text, ok=False):
        self.lb_err.setStyleSheet("color:%s;background:transparent;"
                                  % (_HINT if ok else _ERR))
        self.lb_err.setText(text)

    def _save(self):
        txt = self.rot_edit.text().strip()
        try:
            rot = float(txt)
        except ValueError:
            self._say("旋转上限请填数字（%g~%g）"
                      % (pm.ALIGN_MAX_ROT_MIN, pm.ALIGN_MAX_ROT_MAX))
            return
        if not (pm.ALIGN_MAX_ROT_MIN <= rot <= pm.ALIGN_MAX_ROT_MAX):
            self._say("旋转上限超出范围：应在 %g ~ %g 之间"
                      % (pm.ALIGN_MAX_ROT_MIN, pm.ALIGN_MAX_ROT_MAX))
            return
        if not pm.set_align_settings(
                max_rot_deg=rot,
                max_stars=int(self.stars_spin.value()),
                local_warp=bool(self.sw_local.isChecked()),
                quality_filter=bool(self.sw_quality.isChecked()),
                refine=bool(self.sw_refine.isChecked()),
                demosaic_quality=bool(self.sw_debayer.isChecked()),
                warp_interp=str(self.warp_box.currentData() or "lanczos4")):
            self._say("写入配置失败——配置目录不可写？")
            return
        self.reload()
        self._say("已保存，所有项目共用（下次堆栈生效）", ok=True)


class PerfCard(CardWidget):
    """「性能」分类的内容：**并行档位 / 内存预算 / GPU 加速**（v3.1.11，v3.1.24 扩）。

    这几项原先长在「项目详情 → 处理」卡里（按项目存），但它们跟「哪颗星、哪几帧」
    毫无关系，只跟本机算力有关 —— 于是每建一个项目都要重设一遍，③堆栈页还有一份
    同名控件，同一件事三处存在。v3.1.11 起统一到这里：**所有项目共用**，一键执行
    也只读这一份（`project_model.screen.perf_settings()` 是唯一出口，本页不自己
    解析配置文件）。

    v3.1.24：新增「内存预算」档位（引擎口径「可用物理内存 − 预留 2048MB」再乘百分比，
    每次开跑时实时探测；v3.1.30 起默认 90%，上限按本机物理内存动态算、不再写死）与
    并行档位的「自定义进程数」第 4 档。
    内存预算直接影响叠加时分几条带跑 —— 带数少一半，堆栈那一段耗时差不多也少一半。
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMaximumWidth(ScreenPresetCard.CARD_MAX_W)
        self._w_label = 132
        v = QVBoxLayout(self)
        v.setContentsMargins(*M.PAD_CARD)
        v.setSpacing(M.ROW_GAP)
        v.addWidget(Lbl(StrongBodyLabel, "性能", self))

        note = Lbl(CaptionLabel,
                   "堆栈时的并行档位、内存预算与 GPU 加速。这几项与具体项目无关，"
                   "所有项目共用；一键执行按这里的设置运行。", self)
        note.setWordWrap(True)
        note.setStyleSheet("color:%s;" % _HINT)
        v.addWidget(note)

        # 段间分级（v3.1.57）：说明 → 首个设置行 8（= 行距 4 + 额外 4）
        v.addSpacing(M.GAP_XS)

        self.par_box = self._row(v, "并行档位", list(pm.PAR_VALUES.values()),
                                 "每帧的读图与对齐解算怎么并行："
                                 "省电＝单进程；均衡＝物理核-1（推荐）；"
                                 "激进＝逻辑核-1（最快，占满 CPU）；"
                                 "自定义＝用下面一行填的进程数")[1]
        # v3.1.24：第 4 档「自定义」——进程数自己填。引擎的 parallel_workers 一直支持，
        # 只是界面此前把它写死成 0（＝按档位自动）。只在选中该档时显示这一行。
        self.lb_workers, self.worker_spin = self._spin_row(
            v, "进程数", "并行档位选「自定义」时生效：星点检测 / 对齐 / 分带叠加各起"
                         "多少个进程。留一两个核给系统更稳；超过逻辑核数没有意义。")
        self.par_box.currentTextChanged.connect(lambda _t: self._sync_workers_row())

        self.mem_box = self._row(v, "内存预算", list(pm.MEM_PCT_VALUES.values()),
                                 "叠加时分几条带跑，由「当前可用物理内存 − 预留 2GB」"
                                 "乘这个百分比决定。带数越少速度越快，代价是运行时占用"
                                 "的内存更多（每次开始堆栈时重新探测，不写死数值）。")[1]
        self.mem_box.currentTextChanged.connect(lambda _t: self._sync_mem_note())
        self.lb_mem_note = Lbl(CaptionLabel, "", self)
        self.lb_mem_note.setWordWrap(True)
        self.lb_mem_note.setStyleSheet("color:%s;" % _HINT)
        self.lb_mem_note.setContentsMargins(self._w_label + M.GAP_SM, 0, 0, 0)
        v.addWidget(self.lb_mem_note)

        self.gpu_box = self._row(v, "GPU 加速", list(pm.GPU_VALUES.values()),
                                 "CUDA 加速尚未开发：本程序当前没有一处计算跑在 GPU 上"
                                 "（与显卡型号无关），「自动」与「关闭」眼下效果相同；"
                                 "待到 CUDA 支持落地，选「自动」即会启用。")[1]

        # 段间分级（v3.1.57）：配置区 → 操作区（按钮行）12（= 行距 4 + 额外 8）
        v.addSpacing(M.GAP_SM)

        bar = QHBoxLayout()
        bar.setContentsMargins(0, 0, 0, 0)
        bar.setSpacing(M.GAP_SM)
        self.lb_err = Lbl(CaptionLabel, "", self)
        self.b_reset = PBtn("恢复默认", parent=self)
        self.b_reset.setFixedHeight(M.CTRL_H)
        self.b_reset.clicked.connect(self._restore)
        self.b_save = PBtn("保存", primary=True, parent=self)
        self.b_save.setFixedHeight(M.CTRL_H)
        self.b_save.clicked.connect(self._save)
        bar.addWidget(self.lb_err)
        bar.addStretch(1)
        bar.addWidget(self.b_reset)
        bar.addWidget(self.b_save)
        v.addLayout(bar)

        self.reload()

    def _row(self, parent_layout, label, values, tip):
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(M.GAP_SM)
        lb = Lbl(BodyLabel, label, self)
        lb.setFixedWidth(self._w_label)
        row.addWidget(lb)
        box = ComboBox(self)
        box.addItems(list(values))
        box.setFixedWidth(220)
        box.setFixedHeight(M.CTRL_H)
        box.setToolTip(tip)
        row.addWidget(box)
        row.addStretch(1)
        parent_layout.addLayout(row)
        return lb, box

    def _spin_row(self, parent_layout, label, tip):
        """整数输入行（1..逻辑核）。返回 `(label, SpinBox)` 供联动显隐。"""
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(M.GAP_SM)
        lb = Lbl(BodyLabel, label, self)
        lb.setFixedWidth(self._w_label)
        row.addWidget(lb)
        sp = SpinBox(self)
        sp.setFixedWidth(220)
        sp.setFixedHeight(M.CTRL_H)
        sp.setToolTip(tip)
        row.addWidget(sp)
        row.addStretch(1)
        parent_layout.addLayout(row)
        return lb, sp

    # ------------------------------------------------------------------ #
    # 联动与提示
    # ------------------------------------------------------------------ #
    def _par_value(self):
        return {v: k for k, v in pm.PAR_VALUES.items()}.get(
            self.par_box.currentText(), pm.DEFAULT_PERF_PARALLEL)

    def _logical_cores(self):
        """逻辑核数（作为自定义进程数的上限）；引擎不可用时给 1。"""
        if ast is None:
            return 1
        try:
            return max(1, int(ast.logical_core_count()))
        except Exception:
            return 1

    def _default_workers(self):
        """「自定义」档的默认填值：物理核-1（= 均衡档的口径）。"""
        if ast is None:
            return max(1, self._logical_cores() - 1)
        try:
            return max(1, int(ast.physical_core_count()) - 1)
        except Exception:
            return max(1, self._logical_cores() - 1)

    def _sync_workers_row(self):
        """只有选中「自定义」档才显示进程数那一行；顺带把上限对到逻辑核数。"""
        lg = self._logical_cores()
        self.worker_spin.setRange(1, max(1, lg))
        custom = self._par_value() == "custom"
        self.lb_workers.setVisible(custom)
        self.worker_spin.setVisible(custom)

    def _sync_mem_note(self):
        """内存预算那一行下面：本机当前可用内存 → 该档位下的预计预算（只读探测）。"""
        pct = {v: k for k, v in pm.MEM_PCT_VALUES.items()}.get(
            self.mem_box.currentText(), pm.DEFAULT_PERF_MEM)
        frac = pm.mem_frac_of(pct)
        if ast is None:
            self.lb_mem_note.setText("")
            return
        try:
            avail = ast.available_memory_mb()
            budget = ast.auto_mem_budget_mb(avail_mb=avail, frac=frac)
        except Exception:
            self.lb_mem_note.setText("")
            return
        if not avail:
            self.lb_mem_note.setText("本机可用内存探测失败 —— 运行时自动回退保守值")
            return
        pct_txt = ("%.0f%%" % (frac * 100)) if frac else (
            "%.0f%%" % (ast.MEM_AUTO_FRAC * 100))
        tail = ""
        try:
            _ceil = int(ast.mem_ceiling_mb())      # v1.31.0：上限按本机物理内存动态算
        except Exception:
            _ceil = budget
        if budget >= _ceil:
            tail = "（已到本机上限）"
        self.lb_mem_note.setText(
            "本机当前可用 %.1f GB，预留 %.1f GB 给系统 → 本次预算约 %.1f GB（取 %s）%s"
            % (avail / 1024.0, ast.MEM_RESERVE_MB / 1024.0, budget / 1024.0,
               pct_txt, tail))

    def reload(self):
        par, workers, mem, gpu = pm.perf_settings()
        self.par_box.setCurrentText(pm.PAR_VALUES[par])
        self.mem_box.setCurrentText(pm.MEM_PCT_VALUES[mem])
        self.gpu_box.setCurrentText(pm.GPU_VALUES[gpu])
        self.worker_spin.setValue(workers if workers > 0 else self._default_workers())
        self._sync_workers_row()
        self._sync_mem_note()

    def _restore(self):
        self.par_box.setCurrentText(pm.PAR_VALUES[pm.DEFAULT_PERF_PARALLEL])
        self.mem_box.setCurrentText(pm.MEM_PCT_VALUES[pm.DEFAULT_PERF_MEM])
        self.gpu_box.setCurrentText(pm.GPU_VALUES[pm.DEFAULT_PERF_GPU])
        self.worker_spin.setValue(self._default_workers())
        self._sync_workers_row()
        self._sync_mem_note()
        self._say("已填回默认值，点「保存」后生效", ok=True)

    def _say(self, text, ok=False):
        self.lb_err.setStyleSheet("color:%s;background:transparent;"
                                  % (_HINT if ok else _ERR))
        self.lb_err.setText(text)

    def _save(self):
        par = self._par_value()
        workers = int(self.worker_spin.value()) if par == "custom" else 0
        mem = {v: k for k, v in pm.MEM_PCT_VALUES.items()}.get(
            self.mem_box.currentText(), pm.DEFAULT_PERF_MEM)
        gpu = {v: k for k, v in pm.GPU_VALUES.items()}.get(
            self.gpu_box.currentText(), pm.DEFAULT_PERF_GPU)
        if not pm.set_perf_settings(par, workers, mem, gpu):
            self._say("写入配置失败——配置目录不可写？")
            return
        self.reload()
        self._say("已保存，所有项目共用（下次运行生效）", ok=True)


class DataDirCard(QWidget):
    """「项目数据与备份」分类的内容（v3.1.66）。

    用户：「把拍摄项目保存信息的位置留下入口，方便用户寻找或者另外找个地方保存，
    如果用户重装电脑也不会丢失项目信息……换一台电脑，项目信息保存的文件夹直接
    拷贝出去能直接读取了」。

    三张卡对应三件事：
      ① **保存在哪**：显示真实路径、「打开文件夹」、搬到别处、改回默认；
      ② **备份与恢复**：整份复制到 U 盘 / 网盘，或从备份覆盖回来；
      ③ **素材位置变了**：换电脑后盘符/目录变了，把旧前缀一次换成新的。

    数据层面的动作全部在 `project_model.datadir`（搬家/备份/恢复都不碰 Qt）；
    本类只负责选目录、问一句、把结果说清楚。
    """

    _W_LABEL = 64

    def __init__(self, parent=None):
        super().__init__(parent)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(M.CARD_GAP)
        v.addWidget(self._build_location())
        v.addWidget(self._build_backup())
        v.addWidget(self._build_relocate())
        self.reload()

    # ---------------- 建卡的小工具 ---------------- #
    def _card(self, title, note):
        card = CardWidget(self)
        card.setMaximumWidth(ScreenPresetCard.CARD_MAX_W)
        v = QVBoxLayout(card)
        v.setContentsMargins(*M.PAD_CARD)
        v.setSpacing(M.ROW_GAP)
        v.addWidget(Lbl(StrongBodyLabel, title, card))
        cap = Lbl(CaptionLabel, note, card)
        cap.setWordWrap(True)
        cap.setStyleSheet("color:%s;" % _HINT)
        v.addWidget(cap)
        v.addSpacing(M.GAP_XS)
        return card, v

    def _btn(self, text, slot, parent, primary=False):
        b = PBtn(text, primary=primary, parent=parent)
        b.setFixedHeight(M.CTRL_H)
        # 这些按钮不是「设置项」：别让未保存改动提示把它们算进去（v3.1.66）
        b.setProperty("no_dirty", True)
        b.clicked.connect(slot)
        return b

    def _row(self, parent, label):
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(M.GAP_SM)
        if label:
            lb = Lbl(BodyLabel, label, parent)
            lb.setFixedWidth(self._W_LABEL)
            row.addWidget(lb)
        return row

    def _edit(self, parent, read_only=False):
        e = LineEdit(parent)
        e.setFixedHeight(M.CTRL_H)
        e.setReadOnly(read_only)
        e.setProperty("no_dirty", True)
        e.setMinimumWidth(220)
        return e

    def _say(self, lb, text, ok=True):
        lb.setStyleSheet("color:%s;background:transparent;"
                         % (_HINT if ok else _ERR))
        lb.setText(text)

    # ---------------- ① 保存在哪 ---------------- #
    def _build_location(self):
        card, v = self._card(
            "项目信息保存在哪",
            "所有拍摄项目、封面缩略图和全局设置都在这一个文件夹里。"
            "把它放到别的盘（或放进网盘同步目录），重装系统时就不会跟着 C 盘一起没了；"
            "换电脑时把整个文件夹复制过去，再在这里指过去即可。")
        row = self._row(card, "当前位置")
        self.path_edit = self._edit(card, read_only=True)
        self.path_edit.setToolTip("这个文件夹里有 projects.json（项目库）、"
                                  "project_covers（封面）与各项设置")
        row.addWidget(self.path_edit, 1)
        row.addWidget(self._btn("打开文件夹", self._open_dir, card))
        v.addLayout(row)

        self.lb_loc = Lbl(CaptionLabel, "", card)
        self.lb_loc.setWordWrap(True)
        self.lb_loc.setContentsMargins(self._W_LABEL + M.GAP_SM, 0, 0, 0)
        v.addWidget(self.lb_loc)

        bar = QHBoxLayout()
        bar.setContentsMargins(0, 0, 0, 0)
        bar.setSpacing(M.GAP_SM)
        self.b_move = self._btn("更改位置…", self._move, card, primary=True)
        self.b_default = self._btn("改回默认位置", self._to_default, card)
        bar.addWidget(self.b_move)
        bar.addWidget(self.b_default)
        bar.addStretch(1)
        v.addLayout(bar)

        tip = Lbl(CaptionLabel,
                  "搬家是复制：旧位置的文件不会删掉，确认新位置正常后可以自己清理。",
                  card)
        tip.setWordWrap(True)
        tip.setStyleSheet("color:%s;" % _HINT)
        v.addWidget(tip)
        return card

    # ---------------- ② 备份与恢复 ---------------- #
    def _build_backup(self):
        card, v = self._card(
            "备份与恢复",
            "备份只复制项目库、封面和设置（不含素材原图），几十 MB，拷进 U 盘或网盘即可。"
            "恢复会覆盖当前数据，覆盖前会自动把现有数据另存一份。")
        row = self._row(card, "操作")
        row.addWidget(self._btn("备份到…", self._backup, card))
        row.addWidget(self._btn("从备份恢复…", self._restore, card))
        row.addStretch(1)
        v.addLayout(row)

        self.lb_bk = Lbl(CaptionLabel, "", card)
        self.lb_bk.setWordWrap(True)
        self.lb_bk.setContentsMargins(self._W_LABEL + M.GAP_SM, 0, 0, 0)
        v.addWidget(self.lb_bk)
        return card

    # ---------------- ③ 素材位置变了 ---------------- #
    def _build_relocate(self):
        card, v = self._card(
            "素材位置变了？",
            "项目库里记的是素材的绝对路径，换电脑或素材搬家后这些路径会失效。"
            "把旧位置换成新位置，一次改完所有项目，不用逐个重新扫描。"
            "只改记录，不移动任何文件。")
        row = self._row(card, "旧位置")
        self.ed_old = self._edit(card)
        self.ed_old.setToolTip("项目里现在记录的那个位置，例如 K:\\seestar")
        row.addWidget(self.ed_old, 1)
        row.addWidget(self._btn("选择…", lambda: self._pick(self.ed_old), card))
        v.addLayout(row)

        row2 = self._row(card, "新位置")
        self.ed_new = self._edit(card)
        self.ed_new.setToolTip("素材现在实际在的位置，例如 D:\\星空\\seestar")
        row2.addWidget(self.ed_new, 1)
        row2.addWidget(self._btn("选择…", lambda: self._pick(self.ed_new), card))
        v.addLayout(row2)

        bar = QHBoxLayout()
        bar.setContentsMargins(0, 0, 0, 0)
        bar.setSpacing(M.GAP_SM)
        bar.addWidget(self._btn("自动填旧位置", self._autofill, card))
        bar.addWidget(self._btn("预览影响", self._preview_clicked, card))
        bar.addWidget(self._btn("执行替换", self._apply, card, primary=True))
        bar.addStretch(1)
        v.addLayout(bar)

        self.lb_mv = Lbl(CaptionLabel, "", card)
        self.lb_mv.setWordWrap(True)
        self.lb_mv.setContentsMargins(self._W_LABEL + M.GAP_SM, 0, 0, 0)
        v.addWidget(self.lb_mv)
        return card

    # ---------------- 数据刷新 ---------------- #
    def reload(self):
        # ⚠️ 显示的必须是**程序真正在用的目录**（`config_dir()`），不能拿
        # `data_dir_state()` 的路径当显示值 —— 环境变量隔离运行时（自检、
        # 绿色启动）两者不同，显示默认位置会误导人。
        st, _p = pm.data_dir_state()
        cur = pm.config_dir()
        self.path_edit.setText(cur)
        self.path_edit.setCursorPosition(0)
        try:
            n, size = pm.dir_usage()
            usage = "共 %d 个文件，%s" % (n, pm.fmt_size(size))
        except Exception:
            usage = ""

        if os.environ.get("ASTRO_FILTER_CONFIG_DIR"):
            # 环境变量优先级最高：这时「搬到别处 / 改回默认」都不会生效
            self.b_move.setEnabled(False)
            self.b_default.setEnabled(False)
            self._say(self.lb_loc,
                      "临时指定位置（环境变量 ASTRO_FILTER_CONFIG_DIR）· %s" % usage,
                      ok=True)
            return
        self.b_move.setEnabled(True)
        self.b_default.setEnabled(st != "default")
        if st == "missing":
            self._say(self.lb_loc,
                      "⚠ 你设定的位置现在打不开（%s）——移动硬盘没插，或文件夹被删/改名。"
                      "程序暂时用默认位置：%s。插回那块盘之前，对项目的改动会写进"
                      "默认位置、与盘里那份分开，建议先插回硬盘再操作。"
                      % (pm.custom_data_dir(), cur), ok=False)
        elif st == "custom":
            self._say(self.lb_loc, "自定义位置 · %s" % usage, ok=True)
        else:
            self._say(self.lb_loc, "默认位置 · %s" % usage, ok=True)

    # ---------------- ① 的动作 ---------------- #
    def _open_dir(self):
        d = pm.config_dir()
        try:
            os.makedirs(d, exist_ok=True)
        except OSError:
            pass
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(d)):
            err("打不开文件夹", "系统没能打开这个文件夹：\n%s" % d, self)

    def _pick(self, edit):
        start = edit.text().strip() or os.path.dirname(pm.config_dir())
        d = QFileDialog.getExistingDirectory(self, "选择文件夹", start)
        if d:
            edit.setText(os.path.normpath(d))

    def _blocked_by_tasks(self):
        """有后台任务在跑就不让复制 / 覆盖数据目录。

        搬家与恢复都是「读一份、写一份」：一键执行 / 批量识别 / 叠加正在写项目库
        时复制，拿到的可能是上一秒的状态；覆盖类操作更会把对方刚写的改动冲掉。
        向主窗口要一份正在跑的任务清单（`MainWindow._busy_tasks()`，v3.1.65 加的口）。
        """
        w = self.window()
        fn = getattr(w, "_busy_tasks", None)
        if not callable(fn):
            return False
        try:
            tasks = fn()
        except Exception:
            return False
        if not tasks:
            return False
        warn("还有任务在跑",
             "请等这些任务结束再操作，否则可能复制到一半的数据：\n\n· "
             + "\n· ".join(str(t) for t in tasks), self)
        return True

    def _move(self):
        start = os.path.dirname(pm.config_dir())
        d = QFileDialog.getExistingDirectory(
            self, "选择新的数据目录（建议用一个空文件夹）", start)
        if not d:
            return
        d = os.path.normpath(d)
        if self._blocked_by_tasks():
            return
        if os.path.isfile(os.path.join(d, "projects.json")):
            if not ask("目标文件夹里已经有项目库",
                       "「%s」里已经有 projects.json，继续会被当前数据覆盖。\n\n"
                       "确定继续吗？" % d, self):
                return
        if not ask("确认搬家",
                   "把整个数据目录搬到这里？\n\n从：%s\n到：%s\n\n"
                   "· 旧位置的文件不会删除\n"
                   "· 搬完需要重启程序才完全生效"
                   % (pm.config_dir(), d), self):
            return
        ok, msg = pm.migrate_data_dir(d)
        if ok:
            info("已搬家", msg + "\n\n请关闭程序再重新打开。", self)
        else:
            err("没有搬成", msg, self)
        self.reload()

    def _to_default(self):
        st, _p = pm.data_dir_state()
        d = pm.default_config_dir()
        if st == "missing":
            if not ask("自定义目录现在连不上",
                       "改回默认位置后，程序会使用默认位置里那份数据"
                       "（可能是搬走之前的旧库）。\n\n还有一个办法：把移动硬盘插回来，"
                       "或者用「更改位置…」重新指到数据实际所在的文件夹。\n\n"
                       "确定要改回默认位置吗？", self):
                return
            ok, msg = pm.set_data_dir("")
            (info("已改回默认位置", msg + "\n\n请重启程序。", self) if ok
             else err("没有改成", msg, self))
            self.reload()
            return
        if pm.config_dir() == d:
            return
        if self._blocked_by_tasks():
            return
        if not ask("改回默认位置",
                   "把当前数据搬回默认位置？\n\n%s\n\n旧位置的文件不会删除。" % d, self):
            return
        ok, msg = pm.migrate_data_dir(d)
        if ok:
            info("已改回默认位置", msg + "\n\n请关闭程序再重新打开。", self)
        else:
            err("没有改成", msg, self)
        self.reload()

    # ---------------- ② 的动作 ---------------- #
    def _backup(self):
        d = QFileDialog.getExistingDirectory(
            self, "备份到哪个文件夹", os.path.expanduser("~"))
        if not d:
            return
        d = os.path.normpath(d)
        if self._blocked_by_tasks():
            return
        if os.path.isfile(os.path.join(d, "projects.json")):
            if not ask("这个文件夹里已经有备份",
                       "继续会覆盖里面的同名文件（原有内容不保留）。\n\n确定继续吗？",
                       self):
                return
        ok, msg = pm.backup_to(d)
        if ok:
            self._say(self.lb_bk, msg.split("\n")[0], ok=True)
            info("备份完成", msg, self)
        else:
            self._say(self.lb_bk, msg, ok=False)
            err("没有备份成", msg, self)
        self.reload()

    def _restore(self):
        d = QFileDialog.getExistingDirectory(
            self, "选择备份文件夹（里面有 projects.json）", os.path.expanduser("~"))
        if not d:
            return
        d = os.path.normpath(d)
        if self._blocked_by_tasks():
            return
        if not ask("确认恢复",
                   "用这个备份覆盖当前数据？\n\n备份：%s\n当前：%s\n\n"
                   "现有数据会先自动另存一份到当前目录下的 backup_<时间>。"
                   % (d, pm.config_dir()), self):
            return
        ok, msg = pm.restore_from(d)
        if ok:
            self._say(self.lb_bk, "已从备份恢复，请重启程序", ok=True)
            info("恢复完成", msg, self)
        else:
            self._say(self.lb_bk, msg, ok=False)
            err("没有恢复成", msg, self)
        self.reload()

    # ---------------- ③ 的动作 ---------------- #
    def _autofill(self):
        r = pm.suggest_old_root()
        if r:
            self.ed_old.setText(os.path.normpath(r))
            self._say(self.lb_mv, "已填：%s（不对可以直接改）" % r, ok=True)
        else:
            self._say(self.lb_mv,
                      "从项目里猜不出旧位置（可能各项目原本就不在同一个目录），"
                      "请手动选一个。", ok=False)

    def _roots(self):
        return self.ed_old.text().strip(), self.ed_new.text().strip()

    def _preview_clicked(self):
        self._preview()

    def _preview(self):
        old, new = self._roots()
        if not old or not new:
            self._say(self.lb_mv, "旧位置、新位置都要填。", ok=False)
            return 0
        n_proj, n_path, m = pm.rewrite_prefix(old, new, apply=False)
        if m:
            self._say(self.lb_mv, m, ok=False)
            return 0
        if not n_path:
            self._say(self.lb_mv,
                      "没有哪个项目用到这个旧位置，检查一下路径对不对。", ok=False)
            return 0
        self._say(self.lb_mv, "将影响 %d 个项目、%d 条路径。" % (n_proj, n_path),
                  ok=True)
        return n_path

    def _apply(self):
        old, new = self._roots()
        if not self._preview():
            return
        if not ask("确认替换路径",
                   "把这些路径的开头\n\n%s\n\n换成\n\n%s\n\n"
                   "只改项目库里的记录，不移动、不删除任何文件。" % (old, new), self):
            return
        n_proj, n_path, m = pm.rewrite_prefix(old, new, apply=True)
        if m:
            self._say(self.lb_mv, m, ok=False)
            err("没有替换成", m, self)
            return
        self._say(self.lb_mv, "已改 %d 个项目、%d 条路径。" % (n_proj, n_path), ok=True)
        info("已替换",
             "已改 %d 个项目、%d 条路径。\n\n重新打开项目（或重启程序）即可看到生效。"
             % (n_proj, n_path), self)
        self.reload()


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

        # 段间分级（v3.1.57）：说明 → 清单 8（= 行距 4 + 额外 4）
        v.addSpacing(M.GAP_XS)

        for b in bullets:
            lb = Lbl(BodyLabel, "· " + b, self)
            lb.setStyleSheet("color:%s;" % _HINT)
            v.addWidget(lb)

        # 段间分级（v3.1.57）：清单 → 结尾说明 8（= 行距 4 + 额外 4）
        v.addSpacing(M.GAP_XS)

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
    ("group", "素材与分组", "筛选素材时如何分组、如何排掉非原始文件",
     lambda parent: IsolatedSizeCard(parent)),
    ("data", "项目数据与备份", "项目信息存在哪、怎么备份、换电脑怎么搬",
     lambda parent: DataDirCard(parent)),
    ("paths", "文件与路径", "外部程序与星图 / 星表位置",
     _placeholder("文件与路径", "这里集中放各类外部文件的位置，供对齐、解析与后期调用。",
                  ("Siril 命令行（siril-cli）路径",
                   "GraXpert 可执行文件路径",
                   "本地星图 / 星表数据路径",
                   "默认素材目录 / 输出目录 / 过程文件目录"))),
    ("process", "处理默认值", "堆栈对齐参数（所有项目共用）",
     lambda parent: AlignCard(parent)),
    ("perf", "性能", "并行进程数、内存预算；GPU 加速待开发（所有项目共用）",
     lambda parent: PerfCard(parent)),
    ("canvas", "无限画布", "开发中 · 暂未开放（上线后在这里配置）",
     _placeholder("无限画布（开发中，暂未开放）",
                  "这个功能还在开发，当前版本用不了，也没有入口。上线之后，"
                  "画布用到的外部程序与资源位置会在这里配置。",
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

            if getattr(body, "self_managed_scroll", False):
                # 部件自带滚动（如「筛选与判据」：卡片流滚动、列头与保存条在滚动区外）。
                # 再套一层会出现双层滚动条，也够不着那些固定不动的条。
                self.stack.addWidget(body)
            else:
                # 每一类各自滚动（滚动框走唯一入口 make_scroll_area + 滚轮转发）
                #
                # ★ v3.1.57：卡片**按内容高度贴顶**，别交给滚动区拉满。
                #   以前直接把 body 塞进 setWidgetResizable 的滚动区 → body 被拉到
                #   视口满高，卡内 QVBoxLayout 把这 580 多像素的多余高度**平摊给每个
                #   子项**（实测标题 220px、说明 220px、输入行 220px），看着就是
                #   「间距巨大」。间距常量本身没错，被撑开的是控件自己。
                #   修法：套一层顶对齐宿主，多余高度全留给尾部 stretch。
                #   ⚠️ 别改成给每个 Card 内部加 addStretch —— 只在「卡被塞进会拉伸
                #   它的容器」时才是问题，收在这里一处即可，新加的分类自动受益。
                host = QWidget(self)
                hv = QVBoxLayout(host)
                hv.setContentsMargins(0, 0, 0, 0)
                hv.setSpacing(0)
                hv.addWidget(body, 0, Qt.AlignTop)
                hv.addStretch(1)
                scroll = make_scroll_area(self, host)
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

    # ---------------- 未保存改动（v3.1.65） ---------------- #
    # 用户 2026-10 反馈：在设置里改了几格，顺手点卡片外面（遮罩）就关掉了，
    # 改动一声不响地没了。这里记一个「用户动过」的标记，由主窗口在关卡片时问一句。
    #
    # ★ 只挂**用户操作才会发**的信号：`textEdited`（setText 不发）、
    #   `activated`（程序改 index 不发）。这样 `reload()` / 档位联动回填之类的
    #   程序改动不会被误判成「有改动」，也就不会瞎弹框。
    def _hook_dirty_watch(self):
        if getattr(self, "_dirty_hooked", False):
            return
        self._dirty_hooked = True
        self._dirty = False
        save_ids = set()
        for b in self.findChildren(QAbstractButton):
            try:
                if str(b.text() or "").strip() == "保存":
                    save_ids.add(id(b))
                    b.clicked.connect(self._mark_clean)
            except Exception:
                pass
        for w in self.findChildren(QLineEdit):
            if w.property("no_dirty"):      # v3.1.66：数据目录卡里那几个「不是设置」的框
                continue
            try:
                w.textEdited.connect(self._mark_dirty)
            except Exception:
                pass
        for w in self.findChildren(QComboBox):
            try:
                w.activated.connect(lambda *_a: self._mark_dirty())
            except Exception:
                pass
        for b in self.findChildren(QAbstractButton):
            if id(b) in save_ids:
                continue
            if b.property("no_dirty"):      # v3.1.66：数据目录卡的按钮不是「设置」
                continue
            try:
                if b.isCheckable():
                    b.toggled.connect(lambda *_a: self._mark_dirty())
                else:
                    b.clicked.connect(lambda *_a: self._mark_dirty())
            except Exception:
                pass

    def _mark_dirty(self, *_a):
        self._dirty = True

    def _mark_clean(self, *_a):
        self._dirty = False

    def is_dirty(self):
        """是否还有改过但没点「保存」的设置（主窗口关卡片时问一句用）。"""
        self._hook_dirty_watch()
        return bool(getattr(self, "_dirty", False))

    def mark_clean(self):
        self._dirty = False

    def showEvent(self, event):
        """每次显示时按磁盘上的生效值重填一遍（别处可能刚改过）。"""
        super().showEvent(event)
        self._hook_dirty_watch()
        self.reload()
        # reload() 是回填、不算用户改动（它发的是 setText / setChecked）
        self._dirty = False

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
