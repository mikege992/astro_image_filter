# -*- coding: utf-8 -*-
"""project_lib_qt.detail.build —— 详情页的界面搭建（页面骨架与各配置卡片）。

包含 `_build_ui`（页头 / 正文 / 底栏）、处理卡与输出卡的字段铺设、
以及帧组卡的表格与树（含树的深色配色、行高常量、高度自适应）。

（自 `project_lib_qt/detail.py` 拆分而来；对外接口由包 `__init__` 统一再导出。）
"""
import os
import traceback

from PySide6.QtCore import QEvent, QPoint, QPointF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPolygonF
from PySide6.QtWidgets import (QAbstractItemView, QHBoxLayout, QHeaderView, QLabel,
                               QPlainTextEdit, QProgressBar, QProxyStyle, QSizePolicy,
                               QSplitter, QStackedWidget, QStyle,
                               QTreeWidget, QVBoxLayout, QWidget)
from qfluentwidgets import (Action, BodyLabel, CaptionLabel, CardWidget, LineEdit,
                            RoundMenu)
from qt_ui_kit import Lbl, PBtn, TTBtn, install_fluent_scrollbars

import project_model as pm
import ui_metrics as M

from .groupmap import GroupMapView   # v3.1.37：预览卡内的天区门槛漂移图

# v3.1.27：详情页左栏的成品预览**复用堆栈页同一套控件**（用户要求「不要重复实现」）。
# stack_page_qt 不反向依赖 project_lib_qt，且主窗口启动时本就导入它 → 无循环、
# 无额外启动代价。真缺包时（PvView is None）退化为一行文字提示，不让整页挂掉。
try:
    from stack_page_qt.pvview import PvView
except Exception:                       # pragma: no cover - 仅包缺失时走
    PvView = None

from ..style import (FORM_BTN_W_ADD, FORM_BTN_W_DEL, FORM_BTN_W_RESPLIT,
                     FORM_BTN_W_RUN_CHANGED, FORM_BTN_W_SCAN,
                     FORM_BTN_W_SUMMARY_DETAIL, FORM_CTRL_H,
                     FORM_ICON_W, FORM_LABEL_W, FORM_PATH_MIN_W,
                     FORM_PATH_W, HINT_COLOR, SCAN_BAR_W, TOL_HINT_W,
                     WARN_COLOR)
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
                h.setToolTip("拖动调整左右两列宽度；双击恢复 2:1")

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

        # v3.1.10：项目名可改 —— 名字右边一个小铅笔按钮（用户：「新建项目之后，
        # 项目名好像没有入口修改」；v3.0.30 改版把名称输入框撤了之后就没入口了）。
        # 尺寸与封面按钮同一规格；改名动作在 _rename_project（loadsave.py）。
        self.b_rename = TTBtn(_icon("EDIT"), parent=self)
        self.b_rename.setObjectName("btnRenameProject")   # 供自检定位
        self.b_rename.setToolTip("修改项目名称")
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
        c_frames = self._card("帧组", self._page_sessions_card)
        # v3.0.30：概览 / 器材 / 校准三张卡取消，字段按用途并入处理卡三段
        c_proc = self._card("处理", self._page_process, pairs=2)
        c_out = self._card("输出", self._page_output, pairs=2)
        c_run = self._card("运行进度", self._page_run, fill=True)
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
        b_save = PBtn("保存", _icon("SAVE"), parent=self)
        b_save.setObjectName("btnSaveProject")          # v3.0.26：供自检/定位
        b_save.setFixedHeight(28)
        b_save.setToolTip("保存配置（离开详情页时会再问一次）")
        b_save.clicked.connect(self.save)
        fl2.addWidget(b_save)
        # v3.1.74：只做有变化的天区（马赛克项目常见：5 组里只有 2 组进了新素材）。
        # 判断与「帧组表标红」「右键执行这一组」同一个函数（`plan_groups`），
        # 所以按下它跑的正好是表里标红的那几组。
        b_run_changed = PBtn("只做有变化的", _icon("SYNC") or _icon("UPDATE"),
                             parent=self)
        b_run_changed.setObjectName("btnRunChanged")    # v3.1.74：供自检/定位
        b_run_changed.setFixedHeight(28)
        b_run_changed.setMinimumWidth(FORM_BTN_W_RUN_CHANGED)   # 六字不被裁（见 style）
        b_run_changed.setToolTip("只重做有新素材 / 参数改了的天区，其余跳过\n"
                                 "（帧组表里标成淡红的那些就是会跑的天区）")
        b_run_changed.clicked.connect(lambda: self._run_project(mode="changed"))
        fl2.addWidget(b_run_changed)
        b_run = PBtn("一键执行本项目", _icon("PLAY"), primary=True, parent=self)
        b_run.setObjectName("btnRunProject")            # v3.0.16：供自检/定位
        b_run.setFixedHeight(28)
        b_run.setToolTip("保存配置后提交后台处理队列：筛选识别 → 对齐 → 堆栈，"
                         "不占用页面，可继续配置其他项目排队执行")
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
    # ---------------- 预览卡（v3.1.27；v3.1.38 改成三个头切换） ---------------- #

    def _preview_card(self):
        """预览卡（v3.1.27 引入；v3.1.37 并入漂移图；**v3.1.38 改「一张卡三个头」**）。

        用户 2026-10-16 定案：「原始帧预览、漂移图预览、成品图预览 三张卡片叠在
        一起，在上部设置卡片头切换」。所以本卡**没有文字标题** —— 顶上那排卡片头
        就是标题行，结构只有两段：

          ① 卡片头：三个胶囊按钮（当前视图用主色），由 `_rebuild_pv_heads()` 重建；
             ⚠️ 卡片头定宽（`preview.PV_HEAD_W`），别改成跟文字自适应 —— v3.1.33
             就是「横排 + 不限宽」把整页顶宽的。
          ② QStackedWidget 三页，顺序与 `_FramePreviewMixin.PV_HEADS` **一一对应**：
               raw     = 原始帧画布 + 一行文件名说明（跟着帧组表选中走）
               map     = 天区门槛漂移图（v3.1.37；切过来吃满整块，不再定高 200）
               product = 成品画布 + 成品切换卡条

        进页面默认停在 `product`（与 v3.1.37 看到的完全一样，不改变老习惯）。
        三页的数据分别由 `detail/preview.py`（原始帧）与 `detail/groupmap.py`
        （漂移图）两个 mixin 备好。
        """
        card = CardWidget(self)
        card.setObjectName("cardPreview")     # 本卡没有文字标题，自检靠这个认它
        v = QVBoxLayout(card)
        v.setContentsMargins(*M.PAD_CARD)
        v.setSpacing(M.TITLE_GAP)

        # ---- ① 卡片头（三个视图的切换按钮） ---- #
        head_host = QWidget(card)
        hh = QHBoxLayout(head_host)
        hh.setContentsMargins(0, 0, 0, 0)
        hh.setSpacing(M.GAP_SM)
        self._pv_head_bar = hh                # 布局对象：_rebuild_pv_heads 往里塞按钮
        self._pv_head_host = head_host
        self._pv_head = "product"             # 默认视图（见 docstring）
        v.addWidget(head_host)

        # ---- ② 三页叠放 ---- #
        stack = QStackedWidget(card)
        stack.setObjectName("previewStack")   # 供自检定位
        self._pv_stack = stack

        # 页 0：原始帧预览 —— 画布吃满 + 一行「文件名 · 该行共 N 帧」
        pg_raw = QWidget(stack)
        l0 = QVBoxLayout(pg_raw)
        l0.setContentsMargins(0, 0, 0, 0)
        l0.setSpacing(M.TITLE_GAP)
        if PvView is None:                    # pragma: no cover - 仅包缺失时走
            self.pv_raw = None
            l0.addWidget(Lbl(CaptionLabel, "预览控件不可用（堆栈页模块未加载）",
                             pg_raw), 1)
        else:
            self.pv_raw = PvView(pg_raw)
            self.pv_raw.setMinimumHeight(PREVIEW_MIN_H)
            self.pv_raw.clear("在左边「帧组」表里点一行，这里显示那一组的原始帧")
            l0.addWidget(self.pv_raw, 1)
        self.lb_raw = Lbl(CaptionLabel, "", pg_raw)
        self.lb_raw.setObjectName("rawFrameCaption")
        l0.addWidget(self.lb_raw)
        stack.addWidget(pg_raw)

        # 页 1：漂移图预览 —— 图自己吃满（GroupMapView 竖直 Expanding）
        pg_map = QWidget(stack)
        l1 = QVBoxLayout(pg_map)
        l1.setContentsMargins(0, 0, 0, 0)
        l1.setSpacing(0)
        self.gmap = GroupMapView(pg_map)
        l1.addWidget(self.gmap, 1)
        stack.addWidget(pg_map)

        # 页 2：成品图预览 —— 画布吃满 + 卡条（只有一个成品时整条隐藏）
        pg_pv = QWidget(stack)
        l2 = QVBoxLayout(pg_pv)
        l2.setContentsMargins(0, 0, 0, 0)
        l2.setSpacing(M.TITLE_GAP)
        if PvView is None:                    # pragma: no cover - 仅包缺失时走
            self.pv = None
            l2.addWidget(Lbl(CaptionLabel, "预览控件不可用（堆栈页模块未加载）",
                             pg_pv), 1)
        else:
            self.pv = PvView(pg_pv)
            self.pv.setMinimumHeight(PREVIEW_MIN_H)
            l2.addWidget(self.pv, 1)
        bar_host = _PvBarHost(pg_pv, self)
        bar = QHBoxLayout(bar_host)
        bar.setContentsMargins(0, 0, 0, 0)
        bar.setSpacing(M.GAP_SM)
        bar.addStretch(1)
        self._pv_bar = bar
        self._pv_bar_host = bar_host
        self._pv_items = []          # [(完整路径, 短标签), ...]，最新的在前
        self._pv_index = -1
        self._pv_fit = 0             # 上次布局时「这一行能摆几个」（v3.1.51）
        l2.addWidget(bar_host)
        stack.addWidget(pg_pv)

        v.addWidget(stack, 1)
        self._rebuild_pv_heads()      # 先画一次卡片头（否则要等第一次点击才出现）
        # ⚠️ **必须把栈同步到默认视图**：QStackedWidget 刚建好停在 index 0（原始帧页），
        # 而卡片头默认高亮的是 product —— 漏了这一步就会出现「头说成品、下面显示
        # 原始帧」的错位（v3.1.38 自测抓到）。索引从 PV_HEADS 推，别写死数字。
        stack.setCurrentIndex([k for k, _t in self.PV_HEADS].index(self._pv_head))
        # 卡片头(28) + 画布下限(288) + 页内说明行/卡条(48) —— 窗口矮时也不至于只剩一条缝
        card.setMinimumHeight(PREVIEW_MIN_H + FORM_CTRL_H + 2 * M.GAP_XL)

        # 原始帧预览跟着帧组表的选中行走（v3.1.38）。树在左列**先**建好，故这里能接。
        if hasattr(self, "tree"):
            self.tree.currentItemChanged.connect(self._raw_on_current)
        return card

    def _scan_products(self):
        """列出输出目录里的堆栈成品位图（最新的在前）→ [(路径, 短标签), ...]。

        与封面自动更新同一口径：只认引擎命名规则（`is_stack_product_file`）且
        扩展名是可看的位图，不含 FITS。目录未设 / 不存在 / 没有成品 → `[]`。
        """
        out = []
        try:
            d = pm.stack_product_dir(self.proj)
            if not d or not os.path.isdir(d):
                return out
            for fn in os.listdir(d):
                if os.path.splitext(fn)[1].lower() not in pm.COVER_BITMAP_EXTS:
                    continue
                if not pm.is_stack_product_file(fn):
                    continue
                fp = os.path.join(d, fn)
                if not os.path.isfile(fp):
                    continue
                try:
                    mt = os.path.getmtime(fp)
                except OSError:
                    mt = 0.0
                out.append((mt, fp, os.path.splitext(fn)[0]))
        except Exception:
            traceback.print_exc()
            return []
        out.sort(key=lambda t: -t[0])
        return [(fp, label) for _mt, fp, label in out]

    def refresh_preview(self, reset_view=True):
        """按输出目录的成品刷新预览框与切换卡条（载入项目后调用）。

        默认显示**最新**那张成品；一张都没有时预览框显示提示文案，不报错。
        """
        if not hasattr(self, "_pv_bar"):
            return
        self._pv_items = self._scan_products()
        self.show_preview(0 if self._pv_items else -1, reset_view=reset_view)

    def show_preview(self, index, reset_view=True):
        """切到第 `index` 张成品（-1 = 没有成品），并重建下方卡条的高亮。"""
        items = getattr(self, "_pv_items", [])
        if not items:
            self._pv_index = -1
            if getattr(self, "pv", None) is not None:
                self.pv.clear("还没有成品。跑一次「一键执行本项目」，"
                              "成品会出现在这里（滚轮缩放 / 拖拽平移）。")
            self._rebuild_preview_bar()
            return
        index = max(0, min(int(index), len(items) - 1))
        self._pv_index = index
        path = items[index][0]
        if getattr(self, "pv", None) is not None:
            try:
                from PIL import Image
                with Image.open(path) as im:
                    pil = im.convert("RGB")
                self.pv.set_pil(pil, reset_view=reset_view)
            except Exception as exc:
                traceback.print_exc()
                self.pv.clear("成品读取失败：%s" % exc)
                try:                                    # 失败也要看得见原因
                    self._info("成品预览", "读取失败：%s" % exc)
                except Exception:
                    pass
        self._rebuild_preview_bar()

    # ---------------- 成品切换卡条（v3.1.51 重做排布） ---------------- #

    def _pv_fit_of(self, width):
        """这一行能摆几个按钮（按容器实际宽度算，至少 1 个）。

        一个按钮占 `PV_BTN_W`，相邻再吃 `GAP_SM`：n 个按钮需要
        `n*PV_BTN_W + (n-1)*GAP_SM` ≤ width。宽度还没定（0）时先按 1 算，
        等第一次 resize 再重排。
        """
        gap = M.GAP_SM
        if width <= 0:                 # 还没上屏：先按上限摆，第一次 resize 会重排
            return PV_MAX_BTNS
        return max(1, (int(width) + gap) // (PV_BTN_W + gap))

    def _pv_bar_resized(self, width):
        """卡条容器宽度变了：能摆的个数变了才重建（拖动分隔条 / 缩放窗口都会来）。

        `_pv_busy` 是防重入闸 —— 重建过程里加 / 删按钮本身会让容器改尺寸，
        再回调到这里就无限递归了（和 v3.1.47 分隔器 `_busy` 同一个坑）。
        """
        if getattr(self, "_pv_busy", False):
            return
        n = self._pv_fit_of(width)
        if n != getattr(self, "_pv_fit", 0):
            self._rebuild_preview_bar()

    def _rebuild_preview_bar(self):
        """重建成品切换卡条；只有一张成品时整条隐藏（不留空行）。

        v3.1.51（用户 2026-10-17：「成品预览下面的按钮怎么弄成这样了」）：
        以前**成品有几张就摆几个**，9 张时 784px 硬塞进 589px 的卡里，Qt 不换行
        也不滚动，而是把按钮压得互相重叠 14px（后一个盖住前一个的字、最右一个
        跑出卡片）。现在改成：

        * 这一行最多 `PV_MAX_BTNS`（6）个，且不超过**放得下的个数**；
        * 放不下的收进「更多 N」按钮，点开是下拉菜单（当前选中的那条标「当前」）；
        * 选中的成品若被收起来了，「更多」按钮本身变主色 —— 一眼知道正在看的那张
          不在按钮里，而是藏在菜单里。
        """
        if getattr(self, "_pv_bar", None) is None:
            return
        self._pv_busy = True
        try:
            self._pv_rebuild_impl()
        finally:
            self._pv_busy = False

    def _pv_rebuild_impl(self):
        """真正的重建（外面 `_rebuild_preview_bar` 只管防重入闸）。"""
        bar = self._pv_bar
        while bar.count():                    # 先清空（takeAt 会递减 count）
            it = bar.takeAt(0)
            w = it.widget()
            if w is not None:
                w.deleteLater()
        self._pv_more_btn = None
        items = getattr(self, "_pv_items", [])
        if len(items) < 2:
            self._pv_fit = self._pv_fit_of(self._pv_bar_host.width())
            self._pv_bar_host.setVisible(False)
            return
        self._pv_bar_host.setVisible(True)

        fit = self._pv_fit_of(self._pv_bar_host.width())
        self._pv_fit = fit
        # 「最多 6 张成品」+ 一个「更多」= 上限 7 个按钮，但**不能超过放得下的个数**
        # （卡片 589px 时只放得下 6 个 → 5 张 + 更多）。
        room = min(fit, PV_MAX_BTNS + 1)
        show_n = len(items) if len(items) <= room else max(1, room - 1)
        self._pv_show_n = show_n
        cur = getattr(self, "_pv_index", 0)

        for i, (path, label) in enumerate(items[:show_n]):
            # v3.1.33：定宽 + 短名（见模块顶部 PV_BTN_W / _pv_short_label）——
            # 按钮宽度不再随成品名字长度变化，卡条总宽因此可预测。
            b = PBtn(_pv_short_label(label), None, primary=(i == cur),
                     parent=self._pv_bar_host)
            b.setFixedSize(PV_BTN_W, FORM_CTRL_H)
            b.setToolTip(path)
            b.clicked.connect(lambda _c=False, k=i: self.show_preview(k))
            bar.addWidget(b)

        if show_n < len(items):
            rest = len(items) - show_n
            more = PBtn("更多 %d" % rest, None, primary=(cur >= show_n),
                        parent=self._pv_bar_host)
            more.setFixedSize(PV_BTN_W, FORM_CTRL_H)
            more.setToolTip("还有 %d 张成品没摆下，点这里选" % rest)
            more.clicked.connect(self._pv_more_menu)
            bar.addWidget(more)
            self._pv_more_btn = more
        bar.addStretch(1)

    def _pv_more_menu(self):
        """「更多 N」下拉：列出被收起的成品，当前那张标「（当前）」。"""
        btn = getattr(self, "_pv_more_btn", None)
        items = getattr(self, "_pv_items", [])
        start = int(getattr(self, "_pv_show_n", 0))
        if btn is None or start >= len(items):
            return
        cur = getattr(self, "_pv_index", -1)
        menu = RoundMenu(parent=btn)
        for i in range(start, len(items)):
            path, label = items[i]
            txt = _pv_short_label(label)
            if i == cur:
                txt += "（当前）"
            menu.addAction(Action(txt, triggered=(
                lambda _c=False, k=i: self.show_preview(k))))
        menu.exec(btn.mapToGlobal(QPoint(0, btn.height() + 4)))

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
        fg.row([("输出目录", self._dir_box(
            "out_dir", "留空＝帧组首个亮帧所在文件夹（自动取，可手填覆盖）"), 1)])
        fg.row([("过程目录", self._dir_box(
            "process_dir", "留空＝素材目录下的 process_files（自动，可手填覆盖）"), 1)])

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
        # v3.1.26：天光处理**合并成一个 5 档下拉**（用户 2026-10-14 对齐）—— 原来是一个
        # 开关 + 一个两档下拉，但「组归一化」（各帧亮度拉齐，无损）与「帧内减曲面」
        # （压平帧内坡度，有损）其实是两件独立的事，摆成一个开关容易被当成一件事。
        # 现在：关闭 / 只做组归一化 / 只做帧内减曲面 / 两者都做 / 全自动（默认）。
        # 下面两个细节下拉只在**用到的那一档**才出现（未启用就不显示那一行）。
        slv = self._combo("sky_norm_level", list(pm.SKY_NORM_LEVELS.values()),
                          pm.SKY_NORM_LEVELS["auto"])
        self._tip(slv, "天光处理：关闭 / 只做组归一化（各帧亮度拉齐，无损）/ 只做帧内减"
                       "曲面（压平帧内坡度，有损：会动星云的大尺度亮度）/ 两者都做"
                       "（先帧内、再拉整组）/ 全自动（一键执行时按筛选结论决定；没跑"
                       "筛选时＝只做组归一化·加性平移，与旧版默认一致）")
        # v1.21：归一化方式（引擎 sky_norm_mode）——加性保通量；乘性拉平混滤镜透过率差
        smode = self._combo("sky_norm_mode", list(pm.SKY_MODE_VALUES.values()),
                            pm.SKY_MODE_VALUES["add"])
        self._tip(smode, "组归一化方式：加性＝只平背景、保目标通量（默认）；乘性＝连混滤镜"
                         "的透过率差一起拉平，会改变目标绝对亮度、放大低信号噪声")
        # v1.29.0 引擎侧新增：帧内减曲面的阶数（1=倾斜平面，对应筛选里「方向性」小的
        # 那种规整倾斜；2=平面+弯曲，能修拱形/碗形背景，更易贴到星云尺度）
        sord = self._combo("sky_flat_order", list(pm.SKY_ORDER_VALUES.values()),
                           pm.SKY_ORDER_VALUES[1])
        self._tip(sord, "帧内曲面阶数：一阶=倾斜平面（推荐，正好修「方向性」小的规整"
                        "倾斜）；二阶=平面+弯曲（修得更彻底，更容易贴到星云尺度）")
        # v1.21：稳健 σ（引擎 robust_sigma，默认关）——中位数起点 + 1.4826×MAD 估 σ，
        # 压制固定图案热像素；实测会把星翼当真离群裁掉、亮星测光暗约 3%，无热点时别开
        rsig = self._switch("robust_sigma", False)
        self._tip(rsig, "稳健 σ（清固定图案热像素）。实测会把星翼当真离群裁掉、亮星测光"
                        "暗约 3%，素材无孤立热点时保持关闭；关闭时输出与旧版逐位一致")
        # ---- 常显区：只留日常最常改的项（用户 2026-10-15 定案；v3.1.52 排两列） ---- #
        # v3.1.52：用户 2026-10-17 贴图报「布局调整」——此前 5 行里只有第一行是两列，
        # 画幅 / 天光处理 / 归一化方式 / 帧内阶数 各占一整行、右半全空。现在两两并排：
        #   ① 筛选参数 | 叠加方式
        #   ② 画幅     | 天光处理
        #   ③ 归一化方式 | 帧内阶数   ← 这两项都是「天光处理」的细节，同一行更贴语义
        # 常显区 5 行 → 3 行，处理卡 259 → 约 195px（高度预算见 `_build_ui` 注释）。
        fg.row([("筛选参数", screen, 1),
                ("叠加方式", self._combo("stack", list(pm.STACK_VALUES.values()),
                                         pm.STACK_VALUES["kappa"]), 1)])
        # v3.1.11：「并行档位 / GPU」撤出本卡 —— 它们是**全局设置**（所有项目共用），
        # 入口统一到「全局设置 → 性能」（唯一出口 project_model.screen.perf_settings）。
        fg.row([("画幅", self._combo("canvas", list(pm.CANVAS_VALUES.values()),
                                     pm.CANVAS_VALUES["max"]), 1),
                ("天光处理", slv, 1)])
        # 第三行两格按天光档位**逐格**显隐（不是整行）：group 只留左格、flat 只留
        # 右格、both 两格都留、off/auto 两格都藏 → 全藏时行高自动收起。
        _r_sky2 = fg.r
        fg.row([("归一化方式", smode, 1), ("帧内阶数", sord, 1)])

        # ---- 折叠区①：高级参数（对齐 / Kappa / 分段 / 稳健 σ） ---- #
        # v3.1.27：这三段从常显挪进折叠区。为什么：下栏改「左预览 | 右三卡竖排」后
        # 处理卡 478px 太高（实测下栏多出约 350px 要滚），而这些项多数项目定一次就
        # 不再动。**控件一个没删**（`self._w` 键名不变），只是默认收起。
        adv = _FoldBox(self, "高级参数", pairs=2)
        self.adv_fold = adv               # 自检用（折叠时几何不可测，量之前先展开）
        fg.full(adv)
        af = adv.form
        af.row([("对齐模式", self._combo("align", list(pm.ALIGN_VALUES.values()),
                                         pm.ALIGN_VALUES["similarity"]), 1),
                ("对齐策略", astr, 1)])
        af.row([("参考帧", self._combo("ref", list(pm.REF_VALUES.values()),
                                       pm.REF_VALUES["best"]), 1),
                ("手动参考帧", self._edit("ref_frame", placeholder="序号或文件名"), 1)])
        af.row([("Kappa 倍数", kap, 1),
                ("Kappa 迭代", self._edit("kappa_iters", "3"), 1)])
        af.row([("Kappa 低侧", klo, 1),
                ("Kappa 高侧", khi, 1)])
        # v3.0.51：「指定段号」策略与「段号」参数一并移除；单字段行由 FormGrid
        # 末字段自动横跨整卡宽度，无需补位。
        # v3.0.57：默认改为「不分段：全部帧一起叠加」（= SEG_TEXTS[-1]，
        # 列表末项；v3.0.51 起索引含义变过，不要再写死数字下标）
        af.row([("分段策略", self._combo("seg", pm.SEG_TEXTS, pm.SEG_TEXTS[-1]), 1)])
        af.row([("交集门限", self._combo("seg_min_frac",
                                         ["0.60", "0.70", "0.80", "0.90", "0.95"],
                                         "0.80"), 1),
                ("最小覆盖", mc, 1)])
        af.row([("稳健 σ", rsig, 1)])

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
        af.section("器材匹配")
        gain = self._spin("gain", 100, 0, 100000)
        self._tip(gain, "增益：暗场按增益匹配时的判据")
        temp = self._dspin("sensor_temp", -10.0, -80.0, 60.0, 1)
        self._tip(temp, "传感器温度：暗场匹配的关键参数，建议与暗场库一致")
        af.row([("增益", gain, 1), ("温度 ℃", temp, 1)])
        binning = self._combo("binning", ["1", "2", "3", "4"], "1")
        self._tip(binning, "Binning：与暗场匹配时需一致")
        f_edit = self._edit("filters", placeholder="逗号分隔，如 L, R, G, B")
        self._tip(f_edit, "已用滤镜，与帧组里的滤镜列名对应；处理按滤镜分组堆栈")
        b_add = self._btn("添加", "ADD", FORM_BTN_W_ADD,
                          tip="从常用滤镜里挑一个，追加到「已用滤镜」")
        b_add.clicked.connect(lambda: self._pop_filters(b_add))
        af.row([("Binning", binning, 1),
                ("已用滤镜", _BtnRow(self, f_edit, [b_add]), 1)])
        adv.set_summary("对齐 · Kappa · 分段 · 器材")

        # ---- 折叠区②：校准（v3.0.57 起默认折叠） ---- #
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
        b_stop = PBtn("停止", _icon("CANCEL"), parent=top)
        b_stop.setObjectName("btnRunStop")              # 供自检定位
        b_stop.setFixedSize(76, M.CTRL_H)               # 76 = 「添加」按钮同宽
        b_stop.setToolTip("停止本项目这次运行：还在排队就直接抽掉，"
                          "已经在跑就到断点处退出")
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
        self._w["summary_head"] = CaptionLabel("尚未扫描到亮帧，素材与堆栈累计暂无数据。", self)
        self._w["summary_head"].setWordWrap(False)
        row.addWidget(self._w["summary_head"], 1)
        # ⚠️ `PBtn(text, icon, primary, parent)` —— 第三个位置参数是 primary，
        # 传 box 会把 QWidget 当成 True 塞进去，parent 必须用关键字。
        b_detail = PBtn("详细", _icon("INFO"), parent=box)
        b_detail.setObjectName("btnSummaryDetail")
        b_detail.setFixedWidth(FORM_BTN_W_SUMMARY_DETAIL)
        b_detail.setToolTip("按天区看素材与堆栈时长、按拍摄者看帧数")
        b_detail.clicked.connect(lambda: self._open_summary_detail())
        self._w["btn_summary_detail"] = b_detail
        row.addWidget(b_detail, 0)
        vbox.addLayout(row)
        # 第二行：全部拍摄者（一个不省）或缺帧告警 —— 宽度不够自动换行
        self._w["inherit_hint"] = CaptionLabel("", self)
        self._w["inherit_hint"].setWordWrap(True)
        vbox.addWidget(self._w["inherit_hint"])
        fg.full(box)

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
        lb_raw = Lbl(BodyLabel, "素材目录", self)
        lb_raw.setFixedSize(FORM_LABEL_W, FORM_CTRL_H)
        lb_raw.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        dl.addWidget(lb_raw)
        self.raw_dir_edit = LineEdit(self)
        self.raw_dir_edit.setPlaceholderText("选择放原始帧的文件夹（递归扫描）")
        self.raw_dir_edit.setFixedHeight(FORM_CTRL_H)
        b_browse = self._ibtn("FOLDER", "选择素材目录", self._pick_raw_dir)
        path_box = _BtnRow(self, self.raw_dir_edit, [b_browse])
        path_box.setMaximumWidth(FORM_PATH_W)      # 路径框定宽，不跟整行拉长
        # v3.1.79：给路径框一个**下限**。它是整行唯一能伸缩的东西，以前谁变宽
        # 都来找它买单 —— 扫描进度条一出现就被压到 72，只看得见「_sub」。
        path_box.setMinimumWidth(FORM_PATH_MIN_W)
        dl.addWidget(path_box, 1)
        b_scan = self._btn("扫描", "SEARCH", FORM_BTN_W_SCAN,
                           tip="递归读 FITS 头并按拍摄信息分组")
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
        # v3.1.35：门槛值一变就重算那行建议小字（含「当前值在不在区间内」）。
        self.tol_edit.textChanged.connect(self._refresh_tol_hint)
        lb_pct = Lbl(BodyLabel, "% 视场", self)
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
        b_tol = self._btn("重新分组", "SYNC", FORM_BTN_W_RESPLIT,
                          tip="按新的天区门槛重新检测并分组（不重新读盘）")
        b_tol.setObjectName("btnResplitPointing")
        b_tol.clicked.connect(self._resplit_pointing)
        dl.addWidget(b_tol)
        b_del = self._btn("移除分组", "DELETE", FORM_BTN_W_DEL,
                          tip="从项目清单移除选中分组（不删除硬盘上的原始文件）")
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
        cols = ["类型", "画幅", "滤镜", "曝光 s", "帧数", "增益", "温度 ℃",
                "拍摄日期", "目录 / 文件", "备注"]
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
