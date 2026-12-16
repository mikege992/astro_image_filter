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
· 「界面与显示」（v3.1.185）：星图贴图的边缘柔化宽度（`SkymapCard`）。
· 其余分类（文件与路径 / 高级与诊断）目前是占位卡，写清楚将来放什么，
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

from i18n import t  # i18n
from PySide6.QtCore import Qt, QSize
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QStackedWidget,
                               QListWidgetItem, QAbstractButton, QComboBox, QLineEdit)

from qfluentwidgets import (CardWidget, StrongBodyLabel, BodyLabel, CaptionLabel,
                            ListWidget)

from qt_ui_kit import Lbl, make_scroll_area, install_wheel_relay
import ui_metrics as M

# 卡片本体已按主题拆到 `settings_cards/`（v3.1.133）；这里把它们的名字全部再导出，
# `settings_page_qt.AlignCard` / `settings_page_qt.ScreenPresetCard` 等老写法照旧可用。
from settings_cards.lang import LanguageCard
from settings_cards import (_ClickRow, ScreenSection, ScreenJudgeCard,       # noqa: F401
                            ScreenPresetCard, IsolatedSizeCard, AlignCard,
                            PerfCard, DataDirCard, SkymapCard, SkymapSolveCard,
                            _HINT, _ERR, _DIM, UI_KEY_COLLAPSED)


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

        tail = Lbl(CaptionLabel, t("以上各项将在后续版本里逐项接入。"), self)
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


def _skymap_section(parent):
    """内容工厂：「星图」一页装两张卡 —— 上「贴图外观」、下「定位方式」。

    v3.1.193：这两张卡原先分在两处（外观在「界面与显示」、解析在「星图」），
    同一个主题拆两页，用户点进来先看到的是上一页的贴图卡，容易以为没生效。
    现合并为一页；两张卡都以 `parent` 为父，宽度各自限在 `CARD_MAX_W`，
    由外层滚动区的顶对齐宿主负责置顶（与其它分类同一套版式）。
    """
    host = QWidget(parent)
    v = QVBoxLayout(host)
    v.setContentsMargins(0, 0, 0, 0)
    v.setSpacing(M.SECTION_GAP)
    look = SkymapCard(host)          # 边缘柔化 + 观测地点
    solve = SkymapSolveCard(host)    # 解析服务地址 + API key + 批量解析
    v.addWidget(look, 0, Qt.AlignTop)
    v.addWidget(solve, 0, Qt.AlignTop)
    v.addStretch(1)
    host.appearance = look           # 主窗口取它拿 featherSaved / siteSaved
    host.solve = solve               # 退出时取它收后台线程
    # 设置页每次显示都会调各分区的 reload()；这张 host 原先没有，
    # 于是换过封面后重进设置页，解析摘要还停在旧数字。转给解析卡自己重算。
    host.reload = solve.reload
    return host


SETTINGS_SECTIONS = (
    ("lang", t("界面语言"), t("中文 / English（重启程序后生效）"),
     lambda parent: LanguageCard(parent)),
    ("screen", t("筛选与判据"), t("坏帧判据阈值与三档预设"),
     lambda parent: ScreenPresetCard(parent)),
    ("group", t("素材与分组"), t("筛选素材时如何分组、如何排掉非原始文件"),
     lambda parent: IsolatedSizeCard(parent)),
    ("data", t("项目数据与备份"), t("项目信息存在哪、怎么备份、换电脑怎么搬"),
     lambda parent: DataDirCard(parent)),
    ("paths", t("文件与路径"), t("外部程序与星图 / 星表位置"),
     _placeholder(t("文件与路径"), t("这里集中放各类外部文件的位置，供对齐、解析与后期调用。"),
                  (t("Siril 命令行（siril-cli）路径"),
                   t("GraXpert 可执行文件路径"),
                   t("本地星图 / 星表数据路径"),
                   t("默认素材目录 / 输出目录 / 过程文件目录")))),
    ("process", t("处理默认值"), t("堆栈对齐参数（所有项目共用）"),
     lambda parent: AlignCard(parent)),
    ("perf", t("性能"), t("并行进程数、内存预算；GPU 加速待开发（所有项目共用）"),
     lambda parent: PerfCard(parent)),
    ("canvas", t("无限画布"), t("开发中 · 暂未开放（上线后在这里配置）"),
     _placeholder(t("无限画布（开发中，暂未开放）"),
                  t("这个功能还在开发，当前版本用不了，也没有入口。上线之后，"
                  "画布用到的外部程序与资源位置会在这里配置。"),
                  (t("画布相关第三方程序路径"),
                   t("素材库 / 资源库所在位置"),
                   t("画布缓存目录")))),
    # v3.1.192：星图分页——贴图定位方式与在线星点解析服务
    # v3.1.193：同页合并「贴图外观」（柔化宽度 + 观测地点），不再单列「界面与显示」
    ("skymap", t("星图"), t("贴图外观与定位；定位可用在线星点解析"),
     _skymap_section),
    ("adv", t("高级与诊断"), t("日志、缓存与配置的维护入口"),
     _placeholder(t("高级与诊断"), t("出问题时要看、要清、要备份的东西都在这一类。"),
                  (t("日志目录（运行流水 / 错误日志）"),
                   t("缓存占用与一键清理"),
                   t("配置备份与恢复、恢复出厂设置")))),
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
        lv.addWidget(Lbl(StrongBodyLabel, t("全局设置"), left))
        sub = Lbl(CaptionLabel, t("所有项目共用"), left)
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
        # 星图：贴图外观卡（v3.1.185）+ 在线解析卡（v3.1.192），v3.1.193 起同页。
        _sec = self._bodies.get("skymap")
        self.skymap_card = getattr(_sec, "appearance", None)
        self.skymap_solve_card = getattr(_sec, "solve", None)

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
                if str(b.text() or "").strip() == t("保存"):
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
