# -*- coding: utf-8 -*-
"""project_lib_qt.detail.build —— 详情页的界面搭建（页面骨架与各配置卡片）。

包含 `_build_ui`（页头 / 正文 / 底栏）、处理卡与输出卡的字段铺设、
以及帧组卡的表格与树（含树的深色配色、行高常量、高度自适应）。

（自 `project_lib_qt/detail.py` 拆分而来；对外接口由包 `__init__` 统一再导出。）
"""
from i18n import t  # i18n
import traceback

from PySide6.QtCore import QEvent, QPointF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPolygonF
from PySide6.QtWidgets import (QHBoxLayout, QLabel, QPlainTextEdit, QProgressBar,
                               QProxyStyle, QSizePolicy, QSplitter, QStyle,
                               QVBoxLayout, QWidget)
from qfluentwidgets import BodyLabel, CaptionLabel
from qt_ui_kit import Lbl, PBtn, TTBtn, install_fluent_scrollbars

import project_model as pm
import ui_metrics as M

# v3.1.27：详情页左栏的成品预览**复用堆栈页同一套控件**（用户要求「不要重复实现」）。
# stack_page_qt 不反向依赖 project_lib_qt，且主窗口启动时本就导入它 → 无循环、
# 无额外启动代价。真缺包时（PvView is None）退化为一行文字提示，不让整页挂掉。
try:
    from stack_page_qt.pvview import PvView
except Exception:                       # pragma: no cover - 仅包缺失时走
    PvView = None

from ..style import (FORM_BTN_W_ADD, FORM_BTN_W_RUN_CHANGED,
                     FORM_BTN_W_SUMMARY_DETAIL, FORM_CTRL_H, FORM_ICON_W,
                     HINT_COLOR, TOL_HINT_W, WARN_COLOR)
from ..widgets import _BtnRow, _FoldBox, _icon

# 预览框最小高度（8pt 栅格）：左栏不能比右栏两卡矮太多，否则预览只剩一条缝
PREVIEW_MIN_H = 288

# v3.1.33：成品切换按钮**定宽**（8pt 栅格，10×8）。此前按钮宽度跟着名字走
# （名字截到 21 字 → 实测约 178px），成品一多整排就能撑到 1600px 以上，把
# 「成品预览」卡的最小宽度顶过窗口宽度 → 整页横向溢出、右栏三卡被推出视口
# （用户 2026-10-16 报「详情页变成只有帧组 + 成品预览」）。定宽 + 短名之后，
# 9 个成品只占约 780px，卡片最小宽不再随成品数量失控。
PV_BTN_W = 80
# v3.1.51：一行**最多**摆 6 个成品按钮，第 7 张起收进「更多」下拉菜单。
# 用户 2026-10-17 报「成品预览下面的按钮怎么弄成这样了」—— 实测 9 张成品时
# 9×80 + 8×8 = 784px 塞进 589px 的卡里，QHBoxLayout 在空间不足时**不会换行、
# 也不会滚动**，而是把按钮位置压得比宽度还紧（实测重叠 14px）→ 后一个盖住前一个
# 的左半边、最右一个直接超出卡片边缘。现在按**容器实际宽度**算出这一行能摆几个
# （上限 6），摆不下的进「更多」，布局不再出现「放不下还硬塞」。
PV_MAX_BTNS = 6

# ---- 左右两列比例（v3.1.47：从写死改成可拖） ---------------------------------- #
# 用户 2026-10-17：「我想看下左边 2 右边 1 比例，能不能这个比例不要写死，让用户
# 可以自行调节」。做法＝两列之间一条可拖的分隔条（把手宽 = CARD_GAP，视觉缝隙
# 与以前一样），拖完把**左列占比**记进 `settings.json` 的 ui 段（键 `detail_split`），
# 下次进来还是这个比例；双击把手恢复默认。
SPLIT_KEY = "detail_split"
SPLIT_DEFAULT = 2.0 / 3.0      # 左列占比 → 左 2 : 右 1
SPLIT_MIN = 0.30               # 再窄左列的帧组卡就该换行了，先挡住（0.30 时 1920 下左约 550）
SPLIT_MAX = 0.80               # 右列留 20%：再窄预览就看不清


class _TreeBranchStyle(QProxyStyle):
    """帧组树的展开箭头：改成**浅色小三角**（v3.1.48）。

    Windows 原生样式（QWindowsVistaStyle）画展开箭头用的是一张**深色位图**，
    深色底上几乎看不见（用户 2026-10-17：「最前面那个箭头是黑色的，看都看不
    出来」）。QSS 改不了它的颜色（只能整张换图，还得额外维护图标文件），所以
    这里只接管 `PE_IndicatorBranch` 这一种绘制，其余原封不动转交原样式 ——
    表头、行背景、选中态、滚动条都不受影响。

    ⚠️ 构造时**不传 base style**：`QProxyStyle(QStyle*)` 会接管传进去那个对象的
    所有权，而 `widget.style()` 返回的是应用级样式（归 QApplication 所有）——
    传进去等于准备双重释放。无参构造走 `QApplication::style()`，不接管。
    """

    ARROW = "#d2d2d2"        # 常态（比表头字 #cfcfcf 略亮，深底上够醒目）
    ARROW_HOT = "#ffffff"    # 悬停 / 选中行

    def drawPrimitive(self, element, option, painter, widget=None):
        try:
            if (element == QStyle.PE_IndicatorBranch
                    and (option.state & QStyle.State_Children)):
                self._paint_arrow(option, painter)
                return
        except Exception:
            traceback.print_exc()
        super().drawPrimitive(element, option, painter, widget)

    def _paint_arrow(self, option, painter):
        r = option.rect
        cx, cy = r.center().x(), r.center().y()
        hot = bool(option.state & (QStyle.State_MouseOver | QStyle.State_Selected))
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(self.ARROW_HOT if hot else self.ARROW))
        if option.state & QStyle.State_Open:
            # 展开：朝下的三角
            tri = QPolygonF([QPointF(cx - 4.0, cy - 2.6), QPointF(cx + 4.0, cy - 2.6),
                             QPointF(cx, cy + 3.4)])
        else:
            # 收起：朝右的三角
            tri = QPolygonF([QPointF(cx - 1.8, cy - 4.2), QPointF(cx + 4.0, cy),
                             QPointF(cx - 1.8, cy + 4.2)])
        painter.drawPolygon(tri)
        painter.restore()


class _ColSplitter(QSplitter):
    """详情页左右两列的分隔器（v3.1.47）。

    把手宽度取 `CARD_GAP` —— 两列之间看起来还是原来那条 16px 的缝，只是现在
    能拖动。拖动结束由页面那边延时落盘（一次拖动会连发几十个 splitterMoved）。

    ⚠️ **不要重写 `createHandle()` 返回 Python 子类**：PySide6 里 Qt 接管这个
    新建把手的所有权，Python 包装对象随即被回收 → 下一次 `addWidget` 直接
    段错误（实测 access violation）。双击复位改用事件过滤器挂在把手上。
    """

    def __init__(self, owner):
        super().__init__(Qt.Horizontal, owner)
        self._owner = owner
        self._busy = False                     # setSizes 会同步再发 resizeEvent → 挡住重入
        self.setChildrenCollapsible(False)     # 不许把一边拖没
        self.setHandleWidth(M.CARD_GAP)
        self.splitterMoved.connect(self._on_moved)

    def attach_handles(self):
        """给两根把手挂事件过滤器（双击复位）——必须在 addWidget 之后调。"""
        for i in (1, 2):
            h = self.handle(i)
            if h is not None:
                h.installEventFilter(self)
                h.setToolTip(t("拖动调整左右两列宽度；双击恢复 2:1"))

    def eventFilter(self, obj, ev):
        if ev.type() == QEvent.MouseButtonDblClick:
            self.owner_reset()
            return True
        return super().eventFilter(obj, ev)

    def resizeEvent(self, ev):
        # 窗口宽度一变就按**记住的比例**重铺：QSplitter 默认把新增宽度按
        # stretchFactor 分（左右 2:1），用户拖成 0.5 之后一放大窗口比例就跑偏。
        # ⚠️ setSizes 在 resizeEvent 里会**同步**触发下一次 resizeEvent → 没有
        # `_busy` 这道闸会无限递归（实测直接段错误）。
        super().resizeEvent(ev)
        if self._busy or self.width() <= 0:
            return
        self._busy = True
        try:
            self._owner._cols_follow()
        except Exception:
            traceback.print_exc()
        finally:
            self._busy = False

    def _on_moved(self, _pos, _index):
        try:
            self._owner._cols_moved()
        except Exception:
            traceback.print_exc()

    def owner_reset(self):
        try:
            self._owner._cols_reset()
        except Exception:
            traceback.print_exc()



class _FlowRow(QWidget):
    """一换宽度就通知详情页重排「目录行」（v3.1.43）。

    目录行有 11 个控件、单行最小宽 753px。窗口一窄，Qt 只会把里面每个控件
    往下压 —— 用户 2026-10-17 截图里路径框、天区门槛、「重新扫描」全被挤扁。
    这个类只做一件事：把 resize 转给 `_dir_relayout()`，规则留在那一处。
    """

    def __init__(self, owner):
        super().__init__(owner)
        self._owner = owner

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        try:
            self._owner._dir_relayout()
        except Exception:
            traceback.print_exc()


class _PvBarHost(QWidget):
    """成品切换卡条的容器（v3.1.51）。

    只做一件事：宽度一变就把「这一行能摆几个按钮」重算一遍（规则在
    `_rebuild_preview_bar` 里）。卡片被左右拖分隔条改变宽度时也能跟上。
    """

    def __init__(self, parent, owner):
        super().__init__(parent)
        self._owner = owner
        # 卡条高度固定、宽度不参与「撑开卡片」的计算（§v3.1.33 的教训：
        # 卡里横排控件的最小宽会反向把整张卡片顶宽 → 整页横向溢出）。
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.setMinimumWidth(0)

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        try:
            self._owner._pv_bar_resized(self.width())
        except Exception:
            traceback.print_exc()


class _HintLink(QLabel):
    """门槛建议小字（v3.1.35）：常驻、可点、可换色。

    用的是**原生 QLabel + QSS**，不是 Fluent 的 `CaptionLabel` —— Fluent 的标签
    会被全局样式表夺走颜色，`setStyleSheet` 里写 `color:` 不生效。这个坑
    `newproject.py` 的校验提示已经踩过一次（那里的注释就是这么写的），照它办。

    点一下 = 把建议值填进门槛框（**只填数字，不自动重新分组**）。
    """

    def __init__(self, parent=None):
        super().__init__("", parent)
        self._on_click = None
        self.setFixedHeight(FORM_CTRL_H)
        self.apply("")                      # 空文本 → 隐藏，不留空壳

    def apply(self, text, warn=False, clickable=False, tip=""):
        """显示一行小字。`text` 为空 → 整条隐藏（隐藏的控件不占布局空间）。

        文本超宽一律省略（宽度上限见 `TOL_HINT_W`）—— 整行宽度因此**有界**，
        不会像 v3.1.33 的成品按钮那样把卡片最小宽顶大。
        """
        full = str(text or "")
        shown = ""
        if full:
            shown = self.fontMetrics().elidedText(
                full, Qt.ElideRight, max(40, self.width() - 4))
        self.setText(shown)
        self.setToolTip(tip or "")
        self.setStyleSheet("color:%s;background:transparent;"
                           % (WARN_COLOR if warn else HINT_COLOR))
        self.setCursor(Qt.PointingHandCursor if clickable else Qt.ArrowCursor)
        self.setVisible(bool(full))

    def set_click(self, fn):
        """设置点击回调（None = 不可点）。"""
        self._on_click = fn

    def mouseReleaseEvent(self, e):
        if (self._on_click is not None and e.button() == Qt.LeftButton
                and self.rect().contains(e.position().toPoint())):
            try:
                self._on_click()
            except Exception:
                traceback.print_exc()
            return
        super().mouseReleaseEvent(e)


def _pv_short_label(label):
    """成品标签 → 卡条按钮上的短名。

    `stack_g9_1499-6_188f_IRCUT_20261016_004603` → `g9_188`（片号 + 参与帧数）；
    有分段时连上 `segK`。完整名字仍在按钮 tooltip（成品路径）里，短名只负责
    「一眼认出是哪一个」。解析不出片号 / 段号时退回旧的 21 字截断。
    """
    gnum = seg = nf = None
    for p in str(label).split("_"):
        if gnum is None and p[:1] == "g" and p[1:].isdigit():
            gnum = p
        elif seg is None and p[:3] == "seg" and p[3:].isdigit():
            seg = p
        elif nf is None and p[-1:] == "f" and p[:-1].isdigit():
            nf = p[:-1]
    if gnum or seg:
        return "_".join(x for x in (gnum, seg, nf) if x)
    s = str(label)
    return s if len(s) <= 22 else s[:20] + "\u2026"


class _BuildMixin:
    """界面搭建：页头 / 正文 / 底栏 + 处理卡、输出卡、帧组卡。"""

    # ---------------- 骨架 ---------------- #
    def _build_ui(self):
        """单页紧凑布局（v3.0.26 版式重排；v3.1.27 / v3.1.28 续改；v3.1.36 两列）。

        头部只留「返回 + 面包屑 + 项目名」（只读标题）——项目名输入框移到概览卡、
        状态显示与保存按钮从此行移除；正文**左右两列**（v3.1.36 起，v3.1.38 调卡片
        归属）——**左列**「帧组 → 处理 → 输出 → 运行进度」，**右列**只有**预览卡**
        （三个头切换原始帧 / 漂移图 / 成品图，吃满整列）；底部操作栏 = 保存 +
        一键执行本项目（保存在一键执行左侧）。QScrollArea 仅作小窗口兜底。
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
        b_back.setToolTip(t("返回项目库（Esc）"))
        b_back.clicked.connect(self.onBack.emit)
        hl.addWidget(b_back)
        # v3.0.22：面包屑「项目库 /」，点文字也可返回——详情属于库的上下文，
        # 返回语义永远指向库（不设顶级页）
        self.crumb_lib = Lbl(CaptionLabel, t("项目库 /"), self)
        self.crumb_lib.setCursor(Qt.PointingHandCursor)
        self.crumb_lib.setToolTip(t("返回项目库（Esc）"))
        self.crumb_lib.installEventFilter(self)
        hl.addWidget(self.crumb_lib)

        # v3.0.30：项目名搬到页头并「大一号」（14 → 18px），只读显示。
        # 用原生 QLabel + QFont，而不是 Fluent 的 Label——Fluent Label 的字号由
        # 全局 QSS 的 font 简写锁定，setFont / setStyleSheet 都会被其覆盖。
        self.head_name = QLabel(t("未命名项目"), self)
        f_head = self.head_name.font()
        f_head.setPixelSize(18)
        f_head.setBold(True)
        self.head_name.setFont(f_head)
        self.head_name.setStyleSheet("color:#e6e6e6;background:transparent;")
        hl.addWidget(self.head_name)

        # v3.1.10：项目名可改 —— 名字右边一个小铅笔按钮（用户：「新建项目之后，
        # 项目名好像没有入口修改」；v3.0.30 改版把名称输入框撤了之后就没入口了）。
        # 尺寸与封面按钮同一规格；改名动作在 _rename_project（loadsave.py）。
        self.b_rename = TTBtn(_icon("EDIT"), parent=self)
        self.b_rename.setObjectName("btnRenameProject")   # 供自检定位
        self.b_rename.setToolTip(t("修改项目名称"))
        self.b_rename.setFixedSize(FORM_ICON_W, FORM_CTRL_H)
        self.b_rename.clicked.connect(self._rename_project)
        hl.addWidget(self.b_rename)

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

        # ---------------- 正文：左右两列（v3.1.36；v3.1.38 调卡片归属） ---------------- #
        # 用户 2026-10-16 定版式：**右列只剩一张预览卡**（吃满整列高度），**左列**
        # = 帧组（上）→ 处理 → 输出 → 运行进度（最下）。此前右列是「预览 → 输出」，
        # 用户 2026-10-16 改口「输出栏放到左边，放在运行进度卡片上面」。
        # 为什么预览独占一列：它内部改成「三个头切换」（原始帧 / 漂移图 / 成品图，
        # 见 `_preview_card`），三个视图都要吃满整块才看得舒服 —— 再往下塞一张
        # 输出卡，预览就矮了。
        body = QWidget(self)
        bl = QHBoxLayout(body)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(M.CARD_GAP)

        # 左列：帧组 → 处理 → 输出 → 运行进度
        left = QVBoxLayout()
        left.setContentsMargins(0, 0, 0, 0)
        left.setSpacing(M.SECTION_GAP)
        c_frames = self._card(t("帧组"), self._page_sessions_card)
        # v3.0.30：概览 / 器材 / 校准三张卡取消，字段按用途并入处理卡三段
        c_proc = self._card(t("处理"), self._page_process, pairs=2)
        c_out = self._card(t("输出"), self._page_output, pairs=2)
        c_run = self._card(t("运行进度"), self._page_run, fill=True)
        for c in (c_frames, c_proc, c_out, c_run):
            c.setMinimumWidth(300)
            # 水平方向忽略 sizeHint —— 宽度纯按左右两列分（否则卡内容会反过来把
            # 列撑出视口，v3.1.33 的教训）。帧组卡尤其需要：里面那行目录控件
            # （路径框 460 + 扫描 + 门槛组 + 两个 108 按钮）总宽超过半屏。
            c.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        # v3.1.54：「运行进度」卡改成**吃满左列余高**（用户：「运行进度卡片的高度是不是
        # 可以放一点了」→ 选「自动吃满剩余」）。左列不再用 addStretch 补底部空白，
        # 而是把余量给它 → 日志区随窗口变高（1920×1080 最大化约 8 行，小窗口缩到 3 行）。
        c_run.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Expanding)
        left.addWidget(c_frames)
        left.addWidget(c_proc)
        left.addWidget(c_out)
        left.addWidget(c_run, 1)      # 余量给运行进度卡（原来是 left.addStretch(1)）

        # 右列：预览卡独占（唯一可吃余高的卡，三个视图都靠它撑满）
        right = QVBoxLayout()
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(M.SECTION_GAP)
        c_prev = self._preview_card()
        c_prev.setMinimumWidth(300)
        c_prev.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        right.addWidget(c_prev, 1)

        # 列宽比例：默认左 2 : 右 1，**可拖**（v3.1.47）。此前 1:1 → 5:2 都写死在
        # 这两行 addLayout 的 stretch 里；用户要求「不要写死，让用户可以自行调节」。
        # 现在两列各包一层 QWidget 塞进 QSplitter，默认值/范围见文件头 SPLIT_*。
        left_w = QWidget(body)
        left_w.setLayout(left)
        right_w = QWidget(body)
        right_w.setLayout(right)
        sp = _ColSplitter(self)
        sp.setObjectName("detailColSplitter")     # 供自检定位
        sp.addWidget(left_w)
        sp.addWidget(right_w)
        sp.attach_handles()                       # 双击复位：把手在 addWidget 之后才存在
        sp.setStretchFactor(0, 2)                 # 窗口变宽时按 2:1 分余量
        sp.setStretchFactor(1, 1)
        self.split_cols = sp
        self._cols_left_w, self._cols_right_w = left_w, right_w
        bl.addWidget(sp)
        root.addWidget(self._scroll(body), 1)

        # 底部操作栏（v3.0.26）：保存 + 一键执行本项目（保存在左）
        foot = QWidget(self)
        fl2 = QHBoxLayout(foot)
        fl2.setContentsMargins(0, 0, 0, 0)
        fl2.setSpacing(8)
        fl2.addStretch(1)
        b_save = PBtn(t("保存"), _icon("SAVE"), parent=self)
        b_save.setObjectName("btnSaveProject")          # v3.0.26：供自检/定位
        b_save.setFixedHeight(28)
        b_save.setToolTip(t("保存配置（离开详情页时会再问一次）"))
        b_save.clicked.connect(self.save)
        fl2.addWidget(b_save)
        # v3.1.74：只做有变化的天区（马赛克项目常见：5 组里只有 2 组进了新素材）。
        # 判断与「帧组表标红」「右键执行这一组」同一个函数（`plan_groups`），
        # 所以按下它跑的正好是表里标红的那几组。
        b_run_changed = PBtn(t("只做有变化的"), _icon("SYNC") or _icon("UPDATE"),
                             parent=self)
        b_run_changed.setObjectName("btnRunChanged")    # v3.1.74：供自检/定位
        b_run_changed.setFixedHeight(28)
        b_run_changed.setMinimumWidth(FORM_BTN_W_RUN_CHANGED)   # 六字不被裁（见 style）
        b_run_changed.setToolTip(t("只重做有新素材 / 参数改了的天区，其余跳过\n"
                                 "（帧组表里标成淡红的那些就是会跑的天区）"))
        b_run_changed.clicked.connect(lambda: self._run_project(mode="changed"))
        fl2.addWidget(b_run_changed)
        b_run = PBtn(t("一键执行本项目"), _icon("PLAY"), primary=True, parent=self)
        b_run.setObjectName("btnRunProject")            # v3.0.16：供自检/定位
        b_run.setFixedHeight(28)
        b_run.setToolTip(t("保存配置后提交后台处理队列：筛选识别 → 对齐 → 堆栈，"
                         "不占用页面，可继续配置其他项目排队执行"))
        # v3.1.74：必须用 lambda —— 直接连 `_run_project` 的话，Qt 会把
        # clicked 的 bool 当作第一个位置参数塞进 mode，变成 mode=False。
        b_run.clicked.connect(lambda: self._run_project())
        fl2.addWidget(b_run)
        self.b_save = b_save
        self.b_run_changed = b_run_changed
        self.b_run = b_run
        root.addWidget(foot)

    # ---- 左右两列比例（v3.1.47：可拖、记住、双击复位） -------------------- #
    def _cols_ratio(self):
        """当前左列占比（取不到按默认 2:1）。"""
        sp = getattr(self, "split_cols", None)
        try:
            sizes = sp.sizes()
        except Exception:
            return SPLIT_DEFAULT
        tot = sum(sizes)
        return (sizes[0] / tot) if tot else SPLIT_DEFAULT

    def _cols_apply(self, ratio):
        """按比例铺一次两列（限幅到 SPLIT_MIN~SPLIT_MAX）。"""
        sp = getattr(self, "split_cols", None)
        if sp is None:
            return
        try:
            r = max(SPLIT_MIN, min(SPLIT_MAX, float(ratio)))
        except (TypeError, ValueError):
            r = SPLIT_DEFAULT
        tot = sum(sp.sizes()) or sp.width()
        if tot <= 0:
            return
        w = int(round(tot * r))
        sp.setSizes([w, max(0, tot - w)])

    def _cols_saved_ratio(self):
        """读记住的比例；没记过 / 读坏 → 默认 2:1。"""
        try:
            v = pm.get_ui_state(SPLIT_KEY, None)
            if v is None:
                return SPLIT_DEFAULT
            return max(SPLIT_MIN, min(SPLIT_MAX, float(v)))
        except (TypeError, ValueError):
            return SPLIT_DEFAULT
        except Exception:
            return SPLIT_DEFAULT

    def _cols_init(self):
        """进页面时按记住的比例铺两列（宽度还没定就先等这一轮事件循环）。"""
        sp = getattr(self, "split_cols", None)
        if sp is None:
            return
        if getattr(self, "_cols_mem", None) is None:
            self._cols_mem = self._cols_saved_ratio()
        if sum(sp.sizes()) <= 0:
            # 还没布局过 → 等这一轮事件循环；最多重试 20 次（页面没显示时别死循环）
            if getattr(self, "_cols_tries", 0) < 20:
                self._cols_tries = getattr(self, "_cols_tries", 0) + 1
                QTimer.singleShot(0, self._cols_init)
            return
        self._cols_apply(self._cols_mem)

    def _cols_follow(self):
        """宽度变了：按记住的比例重铺（偏差 <2px 就不动，免得来回抖）。"""
        sp = getattr(self, "split_cols", None)
        if sp is None or sp.width() <= 0:
            return
        if getattr(self, "_cols_mem", None) is None:
            self._cols_mem = self._cols_saved_ratio()
        tot = sum(sp.sizes())
        if tot <= 0:
            return
        if abs(self._cols_mem - self._cols_ratio()) * tot < 2:
            return
        self._cols_apply(self._cols_mem)

    def _cols_moved(self):
        """拖动中：先更新内存比例，再延后 400ms 落盘（拖动会连发几十个信号）。"""
        self._cols_mem = self._cols_ratio()
        t = getattr(self, "_cols_timer", None)
        if t is None:
            t = QTimer(self)
            t.setSingleShot(True)
            t.timeout.connect(self._cols_save)
            self._cols_timer = t
        t.start(400)

    def _cols_save(self):
        try:
            pm.set_ui_state(SPLIT_KEY, round(self._cols_ratio(), 4))
        except Exception:
            traceback.print_exc()

    def _cols_reset(self):
        """双击分隔条 → 回默认 2:1，并把这个默认记下来。"""
        self._cols_mem = SPLIT_DEFAULT
        self._cols_apply(SPLIT_DEFAULT)
        self._cols_save()


    # ---------------- 各配置卡片 ---------------- #

    def _page_output(self, fg):
        """输出卡（v3.1.38 起在**左列**、运行进度卡上方）：只有两个路径。

        v3.1.52（用户 2026-10-17）：「输出卡片里只保留输出目录；保存 FITS / PNG /
        对齐报告 / 过程文件 四个开关全部下线，默认打开」。原因是左列四卡合计
        907px > 最大化的可视高 840px，整页竖着滚 103px，成品切换卡条被顶到视口外
        （用户报「预览卡片太高、卡条被挤下去」）—— 而实测撑高的正是这四行开关。
        ⚠️ **四个字段一个没删**：`output.save_fits / save_png / save_report /
        keep_process` 仍照写（恒 True，见 `loadsave.py::_collect_all` 输出段），
        引擎与一键执行链路完全不变，老项目里存过 False 的保存一次就会被抬成 True。

        输出目录留空时默认用帧组首个亮帧所在文件夹（引擎空 out_dir 即此行为）；
        过程目录留空时默认用**素材目录下的 process_files**（v3.0.81，见
        pm.process_dir_of）。
        v3.0.96：「命名模板」下线 —— 它从未接入引擎（填了不生效），用户认定
        鸡肋。成品名改由引擎按固定规则拼：
          stack[_gN][_segK]_<主体>_<参与帧数>f_<滤镜>_<时间戳>
        数据字段 name_tpl 保留（老项目里的记录不丢），只是界面不再出现
        （与 target.name / tags 等下线字段同一处理）。
        """
        fg.row([(t("输出目录"), self._dir_box(
            "out_dir", t("留空＝帧组首个亮帧所在文件夹（自动取，可手填覆盖）")), 1)])
        fg.row([(t("过程目录"), self._dir_box(
            "process_dir", t("留空＝素材目录下的 process_files（自动，可手填覆盖）")), 1)])

    def _page_process(self, fg):
        """处理卡（v3.1.27 拆两段）：**常显区 + 「高级参数」折叠区**。

        常显区**三行两列**（v3.1.52 排齐）：筛选参数｜叠加方式 / 画幅｜天光处理 /
        归一化方式｜帧内阶数（后两项按天光档位逐格显隐）；对齐 / Kappa / 分段 /
        稳健 σ / 器材匹配全部挪进「高级参数」折叠区，校准段仍单独折叠。**用户
        2026-10-15 定案**：下栏改「左预览 | 右三卡竖排」后处理卡 478px 太高（实测
        下栏要多出约 350px 才装得下），而这些项多数项目定一次就不再动。
        ⚠️ **控件一个没删**，`self._w` 的键名一个没改 → 回填 / 收集 / 既有护栏
        全不受影响；折叠区内的控件几何不可测（`setVisible(False)` 后布局不分配），
        要量它们须先 `self.adv_fold.set_collapsed(False)`。

        v3.0.30 结构重构（沿革）：原「器材」「校准」两张独立卡取消，其中**真的会被
        堆栈引擎读到**的字段并入本卡——增益 / 传感器温度 / Binning / 已用滤镜（暗场
        匹配与滤镜分组的判据）+ 校准 9 项；其余仅作记录的器材字段（相机类型 /
        型号 / 传感器 / 像元 / 偏置 / 口径 / 焦距 / 焦比 / 赤道仪 / 导星）界面
        下线，但**数据层字段全部保留**，旧项目打开只是少显示、不丢值。
        各段共用一套两列栅格（`_FoldBox` 内层也是同构栅格），跨段仍是同一条对齐线。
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
        self._tip(astr, t("链式：结果稳定、与历史一致；并行：更快，大位移时风险略高"))
        kap = self._edit("kappa", "3")
        self._tip(kap, t("Kappa-Sigma 剔野倍数，通常 3（≈3σ）"))
        # v1.21：非对称剔除阈值（留空＝与 Kappa 对称，即旧行为）
        klo = self._edit("kappa_low", placeholder=t("留空＝同 Kappa"))
        self._tip(klo, t("剔除低侧倍数：下侧放宽，保住无平场时边缘的暗弱信号"))
        khi = self._edit("kappa_high", placeholder=t("留空＝同 Kappa"))
        self._tip(khi, t("剔除高侧倍数：上侧收紧，清掉热像素 / 坏点 / 卫星轨迹"))
        mc = self._edit("min_cover", "1")
        self._tip(mc, t("画幅=最大化时，一个像素至少被多少帧覆盖才保留"
                      "（1=保留全体帧并集）。整数，非百分比"))
        # v3.1.210：一键执行时自动跳过偏移过大的帧（用户 2026-12-07：不能因为
        # 漂移过大导致画幅太小）。判据是「跳过它画幅能大多少」，不是「偏了多少像素」。
        adp = self._edit("auto_drop_pct", "20")
        # v3.1.219：标签从「自动跳过」改成「剔除门槛」——用户指出旧标签只说「自动」，
        # 没说跳过什么、也没说这是个门槛值。提示首句补明「只影响本次、素材不删」，
        # 免得「剔除」被误解成删文件。
        self._tip(adp, t("剔除偏移过大的帧：剔掉它画幅面积能多出这么多百分比才剔"
                       "（默认 20；填 0 关闭）。只影响本次堆栈，素材不删、分组不动，"
                       "按上次对齐数据判断"))
        # v3.1.26：天光处理**合并成一个 5 档下拉**（用户 2026-10-14 对齐）—— 原来是一个
        # 开关 + 一个两档下拉，但「组归一化」（各帧亮度拉齐，无损）与「帧内减曲面」
        # （压平帧内坡度，有损）其实是两件独立的事，摆成一个开关容易被当成一件事。
        # 现在：关闭 / 只做组归一化 / 只做帧内减曲面 / 两者都做 / 全自动（默认）。
        # 下面两个细节下拉只在**用到的那一档**才出现（未启用就不显示那一行）。
        slv = self._combo("sky_norm_level", list(pm.SKY_NORM_LEVELS.values()),
                          pm.SKY_NORM_LEVELS["auto"])
        self._tip(slv, t("天光处理：关闭 / 只做组归一化（各帧亮度拉齐，无损）/ 只做帧内减"
                       "曲面（压平帧内坡度，有损：会动星云的大尺度亮度）/ 两者都做"
                       "（先帧内、再拉整组）/ 全自动（一键执行时按筛选结论决定；没跑"
                       "筛选时＝只做组归一化·加性平移，与旧版默认一致）"))
        # v1.21：归一化方式（引擎 sky_norm_mode）——加性保通量；乘性拉平混滤镜透过率差
        smode = self._combo("sky_norm_mode", list(pm.SKY_MODE_VALUES.values()),
                            pm.SKY_MODE_VALUES["add"])
        self._tip(smode, t("组归一化方式：加性＝只平背景、保目标通量（默认）；乘性＝连混滤镜"
                         "的透过率差一起拉平，会改变目标绝对亮度、放大低信号噪声"))
        # v1.29.0 引擎侧新增：帧内减曲面的阶数（1=倾斜平面，对应筛选里「方向性」小的
        # 那种规整倾斜；2=平面+弯曲，能修拱形/碗形背景，更易贴到星云尺度）
        sord = self._combo("sky_flat_order", list(pm.SKY_ORDER_VALUES.values()),
                           pm.SKY_ORDER_VALUES[1])
        self._tip(sord, t("帧内曲面阶数：一阶=倾斜平面（推荐，正好修「方向性」小的规整"
                        "倾斜）；二阶=平面+弯曲（修得更彻底，更容易贴到星云尺度）"))
        # v1.21：稳健 σ（引擎 robust_sigma，默认关）——中位数起点 + 1.4826×MAD 估 σ，
        # 压制固定图案热像素；实测会把星翼当真离群裁掉、亮星测光暗约 3%，无热点时别开
        rsig = self._switch("robust_sigma", False)
        self._tip(rsig, t("稳健 σ（清固定图案热像素）。实测会把星翼当真离群裁掉、亮星测光"
                        "暗约 3%，素材无孤立热点时保持关闭；关闭时输出与旧版逐位一致"))
        # ---- 常显区：只留日常最常改的项（用户 2026-10-15 定案；v3.1.52 排两列） ---- #
        # v3.1.52：用户 2026-10-17 贴图报「布局调整」——此前 5 行里只有第一行是两列，
        # 画幅 / 天光处理 / 归一化方式 / 帧内阶数 各占一整行、右半全空。现在两两并排：
        #   ① 筛选参数 | 叠加方式
        #   ② 画幅     | 天光处理
        #   ③ 归一化方式 | 帧内阶数   ← 这两项都是「天光处理」的细节，同一行更贴语义
        # 常显区 5 行 → 3 行，处理卡 259 → 约 195px（高度预算见 `_build_ui` 注释）。
        fg.row([(t("筛选参数"), screen, 1),
                (t("叠加方式"), self._combo("stack", list(pm.STACK_VALUES.values()),
                                         pm.STACK_VALUES["kappa"]), 1)])
        # v3.1.11：「并行档位 / GPU」撤出本卡 —— 它们是**全局设置**（所有项目共用），
        # 入口统一到「全局设置 → 性能」（唯一出口 project_model.screen.perf_settings）。
        fg.row([(t("画幅"), self._combo("canvas", list(pm.CANVAS_VALUES.values()),
                                     pm.CANVAS_VALUES["max"]), 1),
                (t("天光处理"), slv, 1)])
        # 第三行两格按天光档位**逐格**显隐（不是整行）：group 只留左格、flat 只留
        # 右格、both 两格都留、off/auto 两格都藏 → 全藏时行高自动收起。
        _r_sky2 = fg.r
        fg.row([(t("归一化方式"), smode, 1), (t("帧内阶数"), sord, 1)])

        # ---- 折叠区①：高级参数（对齐 / Kappa / 分段 / 稳健 σ） ---- #
        # v3.1.27：这三段从常显挪进折叠区。为什么：下栏改「左预览 | 右三卡竖排」后
        # 处理卡 478px 太高（实测下栏多出约 350px 要滚），而这些项多数项目定一次就
        # 不再动。**控件一个没删**（`self._w` 键名不变），只是默认收起。
        adv = _FoldBox(self, t("高级参数"), pairs=2)
        self.adv_fold = adv               # 自检用（折叠时几何不可测，量之前先展开）
        fg.full(adv)
        af = adv.form
        af.row([(t("对齐模式"), self._combo("align", list(pm.ALIGN_VALUES.values()),
                                         pm.ALIGN_VALUES["similarity"]), 1),
                (t("对齐策略"), astr, 1)])
        af.row([(t("参考帧"), self._combo("ref", list(pm.REF_VALUES.values()),
                                       pm.REF_VALUES["best"]), 1),
                (t("手动参考帧"), self._edit("ref_frame", placeholder=t("序号或文件名")), 1)])
        af.row([(t("Kappa 倍数"), kap, 1),
                (t("Kappa 迭代"), self._edit("kappa_iters", "3"), 1)])
        af.row([(t("Kappa 低侧"), klo, 1),
                (t("Kappa 高侧"), khi, 1)])
        # ★★ v3.1.87：「分段策略」与「交集门限」两个控件**已下线**（用户 2026-10-23
        #   决定：素材已按漂移拆成互不重叠的片天区，再分段只会悄悄丢帧）。
        #   原来这行是「交集门限 + 最小覆盖」两格并排，删掉门限后「最小覆盖」单独
        #   一行 —— 它跟分段毫无关系，是**画幅「最大化」的覆盖帧数门槛**，别一起删。
        # v3.1.216：v3.1.210 加「自动跳过门槛」时漏了这一步 —— `_edit()` 只建控件、
        # 不负责布局，没 `af.row(...)` 收编的控件会停在窗口左上角（用户截图报的）。
        af.row([(t("最小覆盖"), mc, 1), (t("剔除门槛"), adp, 1)])
        af.row([(t("稳健 σ"), rsig, 1)])

        def _sync_sky_rows(*_a):
            """v3.1.26：按天光档位显隐两个细节（未启用的不显示、也不留空行）。

            v3.1.52：这两项并到**同一行的两格**了 → 从「整行显隐」改成**逐格显隐**
            （`FormGrid.set_cell_visible`）：group 只留「归一化方式」、flat 只留
            「帧内阶数」、both 两格都留、off/auto 两格都藏（行高自动收起）。
            整行级开关会把另一格也带走，这里必须用格级。
            """
            key = {v: k for k, v in pm.SKY_NORM_LEVELS.items()}.get(
                slv.currentText(), "auto")
            fg.set_cell_visible(_r_sky2, 0, key in ("group", "both"))
            fg.set_cell_visible(_r_sky2, 1, key in ("flat", "both"))
        slv.currentIndexChanged.connect(_sync_sky_rows)
        self._sync_sky_rows = _sync_sky_rows    # loadsave 回填后要再同步一次
        _sync_sky_rows()

        # ---- 折叠区①续：器材匹配（暗场匹配与滤镜分组的判据） ---- #
        af.section(t("器材匹配"))
        gain = self._spin("gain", 100, 0, 100000)
        self._tip(gain, t("增益：暗场按增益匹配时的判据"))
        temp = self._dspin("sensor_temp", -10.0, -80.0, 60.0, 1)
        self._tip(temp, t("传感器温度：暗场匹配的关键参数，建议与暗场库一致"))
        af.row([(t("增益"), gain, 1), (t("温度 ℃"), temp, 1)])
        binning = self._combo("binning", ["1", "2", "3", "4"], "1")
        self._tip(binning, t("Binning：与暗场匹配时需一致"))
        f_edit = self._edit("filters", placeholder=t("逗号分隔，如 L, R, G, B"))
        self._tip(f_edit, t("已用滤镜，与帧组里的滤镜列名对应；处理按滤镜分组堆栈"))
        b_add = self._btn(t("添加"), "ADD", FORM_BTN_W_ADD,
                          tip=t("从常用滤镜里挑一个，追加到「已用滤镜」"))
        b_add.clicked.connect(lambda: self._pop_filters(b_add))
        af.row([("Binning", binning, 1),
                (t("已用滤镜"), _BtnRow(self, f_edit, [b_add]), 1)])
        adv.set_summary(t("对齐 · Kappa · 分段 · 器材"))

        # ---- 折叠区②：校准（v3.0.57 起默认折叠） ---- #
        # v3.0.57：整段**默认折叠**（用户「校准下面的参数全部折叠起来」）——日常
        # 只是偶尔才动暗场库 / 容差，铺开纯属噪音。点标题行展开 / 收起，收起时
        # 标题右侧给「暗平 开 / 关」摘要（自动判断的结果仍要看得见）。
        fold = _FoldBox(self, t("校准"), pairs=2)
        self.calib_fold = fold        # 自检用（折叠时几何不可测，量之前先展开）
        fg.full(fold)
        cfold = fold.form
        mode = self._combo("calib_mode", [t("主校准库"), t("同批帧"), t("不校准")], t("主校准库"))
        self._tip(mode, t("主校准库：用长期积累的暗场 / 平场库；同批帧：用本次拍摄的校准帧"))
        # v3.0.57：默认**关**——新建项目首次扫描后由 _apply_auto_flat_dark() 按
        # 帧组决定（有暗场 / 暗平帧组才开，只有亮场保持关）。
        fd = self._switch("use_flat_dark", False)
        self._tip(fd, t("平场本身的暗场，短曝光平场可不用；新建项目按帧组自动判断"))
        fd.checkedChanged.connect(lambda on: fold.set_summary(
            t("暗平 %s") % (t("开") if on else t("关"))))
        fold.set_summary(t("暗平 %s") % (t("开") if fd.isChecked() else t("关")))
        cfold.row([(t("校准方式"), mode, 1), (t("使用暗平"), fd, 1)])
        cfold.row([(t("暗场库"), self._dir_box("dark_lib"), 1)])
        cfold.row([(t("偏置库"), self._dir_box("bias_lib"), 1),
                   (t("平场库"), self._dir_box("flat_lib"), 1)])
        tt = self._dspin("match_temp_tol", 2.0, 0.0, 20.0, 1)
        self._tip(tt, t("暗场与亮帧传感器温度差在此范围内才匹配"))
        gt = self._spin("match_gain_tol", 0, 0, 1000)
        self._tip(gt, t("增益容差"))
        et = self._dspin("match_exp_tol", 0.0, 0.0, 600.0, 1)
        self._tip(et, t("曝光容差 ±s"))
        # v3.0.31：由「一行 3 格」改为「两行 2 格」。
        # v3.0.32：param 内部改为**直接铺进主栅格**，标签右缘 / 控件左缘与上面
        # 每一行完全重合（旧版把整行包在子栅格里，子标签列只有 44 宽，整行右移
        # 56px，肉眼就是「没和上面对齐」）。
        # v3.0.57：改铺进**折叠块内层的同构栅格**（同样的列数 / 列宽 / 列距、
        # 零内边距），展开后仍与外层各行同一条列线。
        cfold.param([(t("温度±℃"), tt), (t("增益"), gt), (t("曝光±s"), et)], ncols=2)

    # ---------------- 运行进度卡（v3.1.28） ---------------- #
    def _page_run(self, fg):
        """运行进度卡内容（v3.1.28）：状态字 + 总进度条 + 消息框 + 停止按钮。

        用户 2026-10-15 逐条定案：这块放在下栏右栏第三张卡（原定「分步执行」的
        位置，后改口「先不做分步，只做进度+日志」）；形态 =「一行字 + 一条总进度
        条 + 消息框」；消息只显示**本项目本次**运行；卡上带「停止」；跑完自动刷新
        左栏成品预览。

        ⚠️ 本卡**不自己跑流水线** —— 它只是主窗口 `pipeline_queue` 的第二个观察者
        （第一个是左下角那张浮动进度卡）。真正跑活的是后台队列；本卡只消费它发出来
        的信号（`sig_snapshot / sig_stage / sig_log / sig_group / sig_project_done`），
        槽函数全在 `page.py::_DetailBase` 里。两张卡并存不是重复：浮动卡管**全局
        队列**（哪个项目在跑 / 谁在排队），本卡管**当前这个项目**跑到哪了。
        """
        box = QWidget(self)
        lay = QVBoxLayout(box)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(M.GAP_SM)

        # ① 状态字（左）+ 停止按钮（右）
        top = QWidget(box)
        tl = QHBoxLayout(top)
        tl.setContentsMargins(0, 0, 0, 0)
        tl.setSpacing(M.GAP_SM)
        self.run_state = Lbl(BodyLabel, self.RUN_IDLE_TEXT, top)
        self.run_state.setObjectName("runStateLabel")   # 供自检定位
        tl.addWidget(self.run_state, 1)
        b_stop = PBtn(t("停止"), _icon("CANCEL"), parent=top)
        b_stop.setObjectName("btnRunStop")              # 供自检定位
        b_stop.setFixedSize(76, M.CTRL_H)               # 76 = 「添加」按钮同宽
        b_stop.setToolTip(t("停止本项目这次运行：还在排队就直接抽掉，"
                          "已经在跑就到断点处退出"))
        b_stop.clicked.connect(self._stop_run)
        b_stop.hide()                                   # 没在跑就不占位（与浮动卡同一做法）
        tl.addWidget(b_stop, 0)
        self.b_stop_run = b_stop
        lay.addWidget(top)

        # ② 总进度条（三阶段合成一个百分比）。深色槽 + 品牌蓝，配色写死 ——
        #    与帧组区那条「扫描」进度条同一套（见 _page_sessions 的 scanBar）。
        bar = QProgressBar(box)
        bar.setObjectName("runBar")
        bar.setFixedHeight(6)                           # 6 = 4+2，贴近控件高但不抢视觉
        bar.setTextVisible(False)                       # 具体数字由上面的状态字报
        bar.setRange(0, 100)
        bar.setValue(0)
        bar.setStyleSheet(                              # 深色槽 + 品牌蓝（写死，见 v3.0.30 铁律）
            "QProgressBar#runBar{background-color:#3a3a3a;border:none;"
            "border-radius:3px;}"
            "QProgressBar#runBar::chunk{background-color:#60cdff;"
            "border-radius:3px;}")
        lay.addWidget(bar)
        self.run_bar = bar

        # ③ 消息框：只读、不换行（日志行本来就短）、最多留 400 行（够回看本次运行）。
        log = QPlainTextEdit(box)
        log.setObjectName("runLogView")
        log.setReadOnly(True)
        # v3.1.54：定高改**最小高** —— 用户「运行进度卡片的高度是不是可以放一点了」，
        # 选了「自动吃满剩余」：本卡（`_card(..., fill=True)`）吃满左列余高，日志框
        # 跟着长（1920×1080 最大化下约 8 行），窗口变小时缩到 RUN_LOG_H 为止（约 3 行），
        # 再小就由整页滚动兜底 —— 页面高度依旧不会被日志框无限制顶高。
        log.setMinimumHeight(self.RUN_LOG_H)
        log.setMaximumBlockCount(400)                   # 超出自动丢最老的，不会无限占内存
        log.setLineWrapMode(QPlainTextEdit.NoWrap)
        log.setStyleSheet(                              # QPlainTextEdit 是 Qt 原生控件，可直接设样式
            "QPlainTextEdit#runLogView{background-color:#2b2b2b;color:#d6d6d6;"
            "border:none;border-radius:4px;padding:4px;"
            "font-family:Consolas,'Microsoft YaHei Mono',monospace;"
            "font-size:12px;}")
        try:
            install_fluent_scrollbars(log)
        except Exception:
            traceback.print_exc()
        lay.addWidget(log, 1)                           # 余高给日志框（v3.1.54）
        self.run_log = log

        fg.full(box)
        # 让 box 所在这一行吸收卡片的剩余高度（否则高度全落在栅格之外的空处）
        fg.set_row_stretch(fg.r - 1, 1)

    # ---------------- 帧组：目录扫描 + 分组树（v3.0.14 重构） ---------------- #
    def _page_sessions_card(self, fg):
        """帧组卡内容（v3.0.27 / v3.1.77）：目录行 + 分组树整行铺满，尾部接项目摘要。"""
        fg.full(self._page_sessions())
        # v3.1.77：卡尾换成**项目信息摘要**（用户：「我想这个位置提供用户一段项目信息
        # 摘要：素材累计…堆栈累计…拍摄者」）；v3.1.78 再拆成两行 —— 用户「『等 8 人』
        # 不行，要所有的拍摄者」，一行放不下 12~14 个人名，第二行允许自动换行。
        # ⚠️ 用 `full()` 而不是 `caption()`：caption 会把行高压到 18px，28px 的按钮放不进。
        box = QWidget(self)
        vbox = QVBoxLayout(box)
        vbox.setContentsMargins(0, 0, 0, 0)
        vbox.setSpacing(M.GAP_XS)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(M.GAP_SM)
        self._w["summary_head"] = CaptionLabel(t("尚未扫描到亮帧，素材与堆栈累计暂无数据。"), self)
        self._w["summary_head"].setWordWrap(False)
        row.addWidget(self._w["summary_head"], 1)
        # ⚠️ `PBtn(text, icon, primary, parent)` —— 第三个位置参数是 primary，
        # 传 box 会把 QWidget 当成 True 塞进去，parent 必须用关键字。
        b_detail = PBtn(t("详细"), _icon("INFO"), parent=box)
        b_detail.setObjectName("btnSummaryDetail")
        # v3.1.218：常量 72 是按「两字约 13px」估的，实测 qfw 要 78 —— 改用
        # sizeHint 兜底，免得换字体 / 缩放后把字裁掉。
        try:
            _dw = int(b_detail.sizeHint().width())
        except Exception:
            _dw = 0
        b_detail.setFixedWidth(max(FORM_BTN_W_SUMMARY_DETAIL, _dw))
        b_detail.setToolTip(t("按天区看素材与堆栈时长、按拍摄者看帧数"))
        b_detail.clicked.connect(lambda: self._open_summary_detail())
        self._w["btn_summary_detail"] = b_detail
        row.addWidget(b_detail, 0)
        vbox.addLayout(row)
        # 第二行：全部拍摄者（一个不省）或缺帧告警 —— 宽度不够自动换行
        self._w["inherit_hint"] = CaptionLabel("", self)
        self._w["inherit_hint"].setWordWrap(True)
        vbox.addWidget(self._w["inherit_hint"])
        fg.full(box)

