# -*- coding: utf-8 -*-
"""无限画布 —— 左侧工具箱（分类树 + 搜索 + 拖拽出货）。

职责（只做一件事）
------------------
把「有哪些节点」摆成一棵可折叠的分类树，支持搜索过滤，并把用户**拖出去**
的动作变成一次 `spec_dropped(NodeSpec, QPoint)` 信号。具体"节点生成在哪、
长什么样"由 `ui/canvas_view.py` / `ui/canvas_scene.py` 决定，本文件不碰它们。

为什么用 QTreeWidget 而不是 qfluentwidgets 的树控件
---------------------------------------------------
qfluentwidgets 没有现成的多级树控件，硬拼 `NavigationTreeWidget` 会被它自己的
QSS 绑住（见 AGENTS.md 铁律：不许对 Fluent 控件 setStyleSheet）。`QTreeWidget`
是原生控件，可以安全地用 `#objectName` 选择器写死深色配色——这是项目里
`frameTree` / `tileList` 已经用过的既有做法，保持一致。

展开 / 收拢三角为什么要自己画
-----------------------------
`_ToolboxTree` 重写了 `drawBranches()` 来画一个**白色**三角。两个原因：
给 QSS 的 `::branch` 写属性会让 Qt 改用"样式表模式"渲染三角，而该模式必须
配 `image:` 才画得出来，只写 `background` 会把三角画成空白（v0.9.27 用户报的
"图标看不见"）；退回系统默认三角虽然能显示，但颜色由 QStyle 决定、QSS 改不了，
在深色底上依然偏暗。自己画则颜色、大小完全可控，且不新增图片资源、不引入
qfluentwidgets / 主程序图标工具（本模块刻意不依赖它们）。

为什么要自己实现拖拽而不是用 Qt 的 Drag & Drop
-----------------------------------------------
Qt 自带的 QDrag 走系统拖放协议，跨窗口才划算；这里"工具箱 → 画布"是同一个
窗口内的两个控件，用系统拖放会弹出一个半透明的系统级跟随图标（Windows 上
还带小箭头），既慢又丑。改用**手动跟随**：按下时记录起点，移动超过 4px 就
进入拖动态，用一个浮在最上层的 QLabel 跟着鼠标跑，松手时把 `mapToGlobal`
的落点换算给画布。ComfyUI 就是这么干的。

与其它文件的关系
----------------
- 数据来自 `nodes/node_registry.py`（本文件不硬编码任何节点名）；
- 被 `ui/canvas_view.py` 创建（它负责把工具箱和画布拼在一起）；
- 对外信号 `spec_dropped`（拖节点出货）与三个模板信号（v0.9.39，
  见 `template_*` 定义处），画布那边接住并落地。
"""

from PySide6.QtCore import QPoint, QPointF, QRect, Qt, Signal
from PySide6.QtGui import QColor, QCursor, QFont, QPainter, QPolygonF
from PySide6.QtWidgets import (QAbstractItemView, QHBoxLayout, QLabel,
                               QLineEdit, QListWidget, QListWidgetItem, QMenu,
                               QPushButton, QTreeWidget, QTreeWidgetItem,
                               QVBoxLayout, QWidget)

from ..data import workflow_serializer as ws
from ..nodes import node_registry as reg
from ..ui.theme import (ACCENT, BUTTON, DISABLED, MENU_HOVER, MENU_PRESSED,
                        PARAM_DIM, PARAM_EDIT_BG, PARAM_EDIT_BORDER,
                        PARAM_TEXT, TEXT, style_menu)
from ..widgets import template_dialog as tdlg

# --------------------------------------------------------------------------- #
# 配色（本应用只保留深色主题，写死；不做 isDarkTheme 分支）
# --------------------------------------------------------------------------- #
PANEL_BG = "#252525"          # 工具箱整块底
TREE_BG = "#252525"
TREE_TEXT = "#e6e6e6"
TREE_DIM = "#7a7a7a"          # 占位节点（不可拖）的文字
TREE_HOVER = "rgba(255, 255, 255, 0.07)"
TREE_SEL = "rgba(96, 205, 255, 0.22)"
BRANCH_LINE = "#3a3a3a"
BRANCH_ARROW = "#ffffff"      # 展开/收拢三角（纯白，深色底上最醒目）

# 拖动判定阈值：移动超过这么多像素才算"在拖"，否则算"点击"
DRAG_THRESHOLD = 4

# 面板宽度（8pt 栅格）
PANEL_W = 240

# 自定义数据角色：把一个 NodeSpec 挂在树项上（供拖动时取回）
ROLE_SPEC = Qt.UserRole + 1
# 自定义数据角色：把一个模板的摘要信息（dict）挂在列表项上（v0.9.39）
ROLE_TPL = Qt.UserRole + 2

# 模板列表的固定高度（4 行 × 28 + 上下各 1px 边框）。
# **给死高度而不是让布局去分**：面板总高就那么多，模板区多吃一行、
# 分类树就少一行——用户主要看的是树。模板超过 4 个时列表自己出滚动条。
TEMPLATE_LIST_H = 4 * 28 + 2


class _DragGhost(QLabel):
    """拖动时跟着鼠标跑的小标签（"虚影"）。

    用 `Qt.ToolTip` 窗口标志：不抢焦点、不进任务栏、自动浮在所有窗口之上，
    这正是拖动提示需要的行为。不要用 `Qt.Popup`——它会吃掉鼠标事件，
    导致拖动中收不到 `mouseMoveEvent`。
    """

    def __init__(self):
        super().__init__(None, Qt.ToolTip)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setStyleSheet(
            "QLabel { background:%s; color:%s; border:1px solid #4a9eff;"
            " border-radius:4px; padding:4px 8px; }" % (PANEL_BG, TREE_TEXT))

    def follow(self, global_pos):
        """把虚影挪到鼠标右下角一点的位置（不挡住光标本身）。"""
        self.move(global_pos + QPoint(12, 10))


class _ToolboxTree(QTreeWidget):
    """分类树本体：自己画**白色**展开/收拢三角。

    为什么不用 QSS 的 `::branch`（v0.9.27 的修复要点）
      - 只要给 `::branch` 写了任何属性，Qt 就改为"样式表模式"渲染三角，
        而该模式**必须显式给出图片**（`image:`）才画得出来。旧版本写的是
        `::branch { background:transparent; }` —— 只有背景色、没有图片，
        于是三角被画成空白，表现为"展开/收拢图标看不见"。
      - 退回系统默认三角虽然能显示，但颜色由 QStyle 决定（本机偏暗），
        QSS 又改不了它，在 #252525 的深色底上对比依然很弱。
    所以这里直接重写 `drawBranches()`：用 QPainter 画一个纯白三角。颜色、
    大小完全可控，不新增图片资源，也不引入 qfluentwidgets / 主程序图标工具
    （本模块刻意不依赖它们，见 `widgets/param_widgets.py` 的说明）。
    """

    ARROW_COLOR = BRANCH_ARROW
    ARROW_SIZE = 9.0            # 三角外接尺寸（px），行高 26 下留白适中

    def drawBranches(self, painter, rect, index):
        """只画"有子项的行"的三角；其余行不画（保持叶子行干净）。"""
        item = self.itemFromIndex(index)
        if item is None or item.childCount() == 0:
            return

        # `rect` 是这一行的"分支带"：从 x=0 起，宽度 = 缩进 ×(层级+1)。
        # 最右一格（宽度正好一个缩进）就是本层级三角该待的位置，逐层递推成立。
        box = QRect(rect.right() - self.indentation() + 1, rect.top(),
                    self.indentation(), rect.height())
        cx, cy = box.center().x(), box.center().y()
        s = self.ARROW_SIZE / 2.0
        if self.isExpanded(index):                  # 展开 → ▼
            tri = (QPointF(cx - s, cy - s * 0.6),
                   QPointF(cx + s, cy - s * 0.6),
                   QPointF(cx, cy + s * 0.8))
        else:                                       # 收拢 → ▶
            tri = (QPointF(cx - s * 0.6, cy - s),
                   QPointF(cx - s * 0.6, cy + s),
                   QPointF(cx + s * 0.8, cy))

        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(self.ARROW_COLOR))
        painter.drawPolygon(QPolygonF(list(tri)))
        painter.restore()


class ToolboxPanel(QWidget):
    """左侧工具箱：搜索框 + 分类树 + 底部计数。

    对外信号：
        spec_dropped(object, QPoint)  —— 拖动结束，参数为 (NodeSpec, 全局坐标)
        template_save_requested(str, str)  —— 用户要存模板 (名字, 备注)（v0.9.39）
        template_apply_requested(dict)     —— 用户要套用某个模板（v0.9.39）
        notice(str, str)                   —— 有话要告诉用户 (文字, 种类)（v0.9.39）
    """

    spec_dropped = Signal(object, QPoint)
    template_save_requested = Signal(str, str)
    template_apply_requested = Signal(object)
    notice = Signal(str, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("toolboxPanel")
        self.setFixedWidth(PANEL_W)
        # 面板自身铺底：原先只给子控件（树 / 搜索框）上色，面板自己的空白区
        # 会透出宿主窗口的浅色（深色主题下是白的）→ 出现白边（v0.9.0 用户报的）。
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet("QWidget#toolboxPanel { background: %s; }" % PANEL_BG)
        self._build_ui()
        self.reload()
        self.refresh_templates()

    # ---------------- 界面搭建 ---------------- #
    def _build_ui(self):
        lay = QVBoxLayout(self)
        # 8pt 栅格：面板内边距 PAD_CARD(12, 8)，与 ui_metrics 同口径
        lay.setContentsMargins(12, 8, 12, 8)
        lay.setSpacing(8)

        # ---- 标题 ----
        title = QLabel("节点工具箱", self)
        tf = QFont()
        tf.setPointSizeF(10.0)
        tf.setBold(True)
        title.setFont(tf)
        title.setStyleSheet("color:%s;" % TREE_TEXT)
        lay.addWidget(title)

        # ---- 流程模板区（v0.9.39）----
        # 放在最上面：这是"复用"的入口，比"从零搭"更常用——搭好一次的流程
        # 应该一打开就能点着用，而不是要滚到面板最底下找。
        self._build_template_section(lay)

        # ---- 「节点」小节标题 ----
        # 模板区在它上面，没有这个小标题的话，搜索框+树会看着像属于模板区。
        sec = QLabel("节点", self)
        sf = QFont()
        sf.setPointSizeF(9.0)
        sf.setBold(True)
        sec.setFont(sf)
        sec.setStyleSheet("color:%s;" % PARAM_DIM)
        lay.addWidget(sec)

        # ---- 搜索框 ----
        self.search_edit = QLineEdit(self)
        self.search_edit.setPlaceholderText("搜索节点…")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.setFixedHeight(28)          # 8pt 栅格 CTRL_H
        self.search_edit.setStyleSheet(
            "QLineEdit { background:#2f2f2f; color:%s; border:1px solid #3f3f3f;"
            " border-radius:4px; padding:0 8px; }"
            "QLineEdit:focus { border:1px solid #4a9eff; }" % TREE_TEXT)
        self.search_edit.textChanged.connect(self._on_search_changed)
        lay.addWidget(self.search_edit)

        # ---- 分类树 ----
        # 用自绘三角的 _ToolboxTree（见其类说明），其余行为与原生 QTreeWidget 一样。
        self.tree = _ToolboxTree(self)
        self.tree.setObjectName("nodeToolboxTree")
        self.tree.setHeaderHidden(True)
        self.tree.setRootIsDecorated(True)          # 显示展开三角
        self.tree.setIndentation(14)                # 缩进（8pt 栅格的近似档）
        self.tree.setUniformRowHeights(True)
        self.tree.setAnimated(False)                # 与主程序"切页无动画"口径一致
        self.tree.setSelectionMode(QAbstractItemView.SingleSelection)
        self.tree.setDragEnabled(False)             # 用自研拖拽，关掉 Qt 的
        self.tree.setMouseTracking(True)
        # 写死深色：项目铁律——原生控件用 #objectName 选择器，不用 isDarkTheme 分支。
        # ⚠️ 这里**故意不写** `::branch`（展开三角）样式：一旦给 `::branch` 写属性，
        #    Qt 就改用"样式表模式"画三角，而该模式必须配 `image:` 才画得出来，
        #    只写 background 会把三角画成空白（v0.9.27 用户报的"图标看不见"）。
        #    三角改由 _ToolboxTree.drawBranches() 自绘成白色。
        self.tree.setStyleSheet(
            "QTreeWidget#nodeToolboxTree { background:%s; color:%s;"
            " border:none; outline:none; }"
            "QTreeWidget#nodeToolboxTree::item { height:26px; padding-left:2px; }"
            "QTreeWidget#nodeToolboxTree::item:hover { background:%s; }"
            "QTreeWidget#nodeToolboxTree::item:selected { background:%s; }"
            % (TREE_BG, TREE_TEXT, TREE_HOVER, TREE_SEL))
        self.tree.viewport().setStyleSheet("background:%s;" % TREE_BG)
        lay.addWidget(self.tree, 1)

        # ---- 底部计数 ----
        self.count_label = QLabel("", self)
        self.count_label.setStyleSheet("color:%s;" % TREE_DIM)
        cf = QFont()
        cf.setPointSizeF(8.0)
        self.count_label.setFont(cf)
        lay.addWidget(self.count_label)

        # 拖动状态
        self._press_item = None
        self._press_pos = None
        self._dragging = False
        self._ghost = None

        self.tree.installEventFilter(self)
        self.tree.viewport().installEventFilter(self)

    # ---------------- 流程模板区（v0.9.39）---------------- #
    def _build_template_section(self, lay):
        """在面板顶部搭出「流程模板」区：标题 + 列表 + 存为模板按钮 + 提示。

        分工：本文件只做「弹框、列表、发信号」；**读画布、存盘、套用**
        都由 `main.py::CanvasPage` 接住信号后做——工具箱从头到尾不知道
        画布的存在（与 `spec_dropped` 同一纪律，两边才能各自单独测）。
        """
        box = QWidget(self)
        box_lay = QVBoxLayout(box)
        box_lay.setContentsMargins(0, 0, 0, 0)
        box_lay.setSpacing(6)

        # 标题行：左边「流程模板」，右边个数
        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 0, 0)
        head.setSpacing(6)
        lb = QLabel("流程模板", box)
        hf = QFont()
        hf.setPointSizeF(9.0)
        hf.setBold(True)
        lb.setFont(hf)
        lb.setStyleSheet("color:%s;" % PARAM_TEXT)
        head.addWidget(lb, 0)
        head.addStretch(1)
        self.tpl_count = QLabel("", box)
        self.tpl_count.setStyleSheet("color:%s;" % PARAM_DIM)
        head.addWidget(self.tpl_count, 0)
        box_lay.addLayout(head, 0)

        # 模板列表
        self.tpl_list = QListWidget(box)
        self.tpl_list.setObjectName("canvasTemplateList")
        self.tpl_list.setFixedHeight(TEMPLATE_LIST_H)
        self.tpl_list.setSelectionMode(QAbstractItemView.SingleSelection)
        self.tpl_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.tpl_list.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.tpl_list.setFrameShape(QListWidget.NoFrame)
        self.tpl_list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tpl_list.customContextMenuRequested.connect(
            self._show_template_menu)
        self.tpl_list.itemDoubleClicked.connect(self._on_template_activate)
        # 配色走 `ui/theme.py`（UI 铁律：色值不许各文件写一份）
        self.tpl_list.setStyleSheet(
            "QListWidget#canvasTemplateList { background:%s; color:%s;"
            " border:1px solid %s; border-radius:4px; outline:none; }"
            "QListWidget#canvasTemplateList::item { height:28px;"
            " padding-left:6px; }"
            "QListWidget#canvasTemplateList::item:hover { background:%s; }"
            "QListWidget#canvasTemplateList::item:selected { background:%s; }"
            % (PARAM_EDIT_BG, TEXT, PARAM_EDIT_BORDER, MENU_HOVER,
               MENU_PRESSED))
        box_lay.addWidget(self.tpl_list, 1)

        # 「存为模板」
        self.btn_save_tpl = QPushButton("存为模板", box)
        self.btn_save_tpl.setObjectName("saveTemplateBtn")
        self.btn_save_tpl.setFixedHeight(28)
        self.btn_save_tpl.setCursor(Qt.PointingHandCursor)
        self.btn_save_tpl.setToolTip("把画布上现在这一套（节点+连线+参数）存下来，"
                                     "下次直接套用")
        self.btn_save_tpl.setStyleSheet(
            "QPushButton#saveTemplateBtn { background:%s; color:%s;"
            " border:1px solid %s; border-radius:4px; }"
            "QPushButton#saveTemplateBtn:hover { background:#383838;"
            " border:1px solid %s; }"
            "QPushButton#saveTemplateBtn:disabled { color:%s; }"
            % (BUTTON, TEXT, PARAM_EDIT_BORDER, ACCENT, DISABLED))
        self.btn_save_tpl.clicked.connect(self._on_save_template)
        box_lay.addWidget(self.btn_save_tpl, 0)

        # 用法提示（两行，字小一档）
        hint = QLabel("双击列表里的模板即可套用；右键可重命名 / 删除", box)
        hint.setWordWrap(True)
        hint.setStyleSheet("color:%s;" % PARAM_DIM)
        hf2 = QFont()
        hf2.setPointSizeF(8.0)
        hint.setFont(hf2)
        box_lay.addWidget(hint, 0)

        lay.addWidget(box, 0)

    def refresh_templates(self):
        """重建模板列表（建 / 删 / 改名之后调；页面存成功后也会调）。"""
        self.tpl_list.clear()
        rows = ws.list_templates()
        for info in rows:
            it = QListWidgetItem(info.get("name") or "(未命名)", self.tpl_list)
            # 提示里放「列表里放不下的东西」：备注、规模、存的时间
            tip = []
            if info.get("note"):
                tip.append(info["note"])
            tip.append("%d 个节点 · %d 根连线" % (info.get("nodes", 0),
                                                 info.get("edges", 0)))
            if info.get("saved_at"):
                tip.append("保存于 %s" % info["saved_at"])
            it.setToolTip("\n".join(tip))
            it.setData(ROLE_TPL, info)
            self.tpl_list.addItem(it)
        n = len(rows)
        self.tpl_count.setText("%d 个" % n if n else "空")

    def _selected_template(self):
        """当前选中的模板摘要；没选中返回 None。"""
        it = self.tpl_list.currentItem()
        if it is None:
            return None
        info = it.data(ROLE_TPL)
        return info if isinstance(info, dict) else None

    def _on_template_activate(self, item=None):
        """双击 / 菜单「套用」→ 读出模板数据，交给页面铺到画布上。"""
        if item is None:
            item = self.tpl_list.currentItem()
        if item is None:
            return
        info = item.data(ROLE_TPL)
        if not isinstance(info, dict):
            return
        data = ws.load_template(info.get("path"))
        if data is None:
            self.notice.emit("读不到这个模板：%s" % (info.get("name") or "?"),
                             "err")
            return
        self.template_apply_requested.emit(data)

    def _on_save_template(self):
        """「存为模板」→ 起名框 → 发信号（画布那边的读取由页面做）。"""
        name, note = tdlg.ask_name(
            self, title="存为流程模板",
            hint="把画布上现在这一套存下来；下次从上面的列表里双击就能套用")
        if not name:
            return
        self.template_save_requested.emit(name, note)

    def _show_template_menu(self, pos):
        """模板列表右键：套用 / 重命名 / 删除。"""
        item = self.tpl_list.itemAt(pos)
        if item is None:
            return
        self.tpl_list.setCurrentItem(item)
        info = item.data(ROLE_TPL)
        if not isinstance(info, dict):
            return
        nm = info.get("name") or "?"

        menu = QMenu(self)
        menu.setObjectName("templateMenu")
        act_apply = menu.addAction("套用这个模板")
        act_rename = menu.addAction("重命名…")
        menu.addSeparator()
        act_del = menu.addAction("删除")
        style_menu(menu)
        chosen = menu.exec(self.tpl_list.mapToGlobal(pos))
        if chosen is None:
            return
        if chosen is act_apply:
            self._on_template_activate(item)
        elif chosen is act_rename:
            self._rename_template(info)
        elif chosen is act_del:
            self._delete_template(info, nm)

    def _rename_template(self, info):
        """重命名：只改文件与 json 里的 name，内容一字不动。"""
        old = info.get("name") or ""
        name, _note = tdlg.ask_name(self, title="重命名模板", name=old,
                                    with_note=False,
                                    hint="只改名字，流程内容不变")
        if not name or name == old:
            return
        newpath, err = ws.rename_template(info.get("path"), name)
        if err:
            self.notice.emit(err, "err")
            return
        self.refresh_templates()
        self.notice.emit("已改名：%s" % name, "ok")

    def _delete_template(self, info, nm):
        """删除模板（删的只是存好的那份 json，画布不受影响）。"""
        if not tdlg.ask_confirm(
                self, title="删除模板",
                text="删除模板「%s」？\n只是删掉这份存好的流程，"
                     "画布上现在的节点不受影响。" % nm):
            return
        ok, err = ws.delete_template(info.get("path"))
        if not ok:
            self.notice.emit(err, "err")
            return
        self.refresh_templates()
        self.notice.emit("已删除模板：%s" % nm, "ok")

    # ---------------- 内容填充 ---------------- #
    def reload(self, keyword=""):
        """按关键字重建分类树。

        重建是"整棵树重挂"而不是"逐项隐藏"——节点总数在几十的量级，
        重建成本可以忽略，而逻辑简单得多（不用维护隐藏后父项是否该消失）。
        """
        self.tree.clear()
        kw = (keyword or "").strip()

        for cat, rows in reg.categories():
            if kw:
                rows = [s for s in rows if s.matches(kw)]
                if not rows:
                    continue

            parent = QTreeWidgetItem(self.tree)
            parent.setText(0, cat)
            pf = QFont()
            pf.setPointSizeF(9.0)
            pf.setBold(True)
            parent.setFont(0, pf)
            # 分类项本身不可拖、不挂 spec
            parent.setFlags(Qt.ItemIsEnabled)

            for spec in rows:
                child = QTreeWidgetItem(parent)
                child.setText(0, spec.title)
                child.setData(0, ROLE_SPEC, spec)
                child.setToolTip(0, spec.description or spec.title)
                if spec.placeholder:
                    # 占位节点：标灰、不可拖（不给 ItemIsDragEnabled 之外的权限即可）
                    child.setForeground(0, QColor(TREE_DIM))
                    child.setFlags(Qt.ItemIsEnabled)
                    child.setToolTip(0, "该节点将在后续阶段实现")
                else:
                    child.setForeground(0, QColor(TREE_TEXT))
                    child.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)

            parent.setExpanded(True if kw else (cat == reg.CATEGORIES[0]))

        total, usable = reg.count()
        if kw:
            hit = len(reg.search(kw))
            self.count_label.setText("匹配 %d 项 / 共 %d 项" % (hit, total))
        else:
            self.count_label.setText("共 %d 个节点（%d 个可用）" % (total, usable))

    def _on_search_changed(self, text):
        self.reload(text)

    # ---------------- 拖动（自研，不用 Qt DnD）---------------- #
    def _spec_at(self, pos_in_tree_viewport):
        """取树项上挂的规格；分类项 / 空白处返回 None。"""
        item = self.tree.itemAt(pos_in_tree_viewport)
        if item is None:
            return None
        return item.data(0, ROLE_SPEC)

    def _is_placeholder_at(self, pos_tree):
        """当前位置是不是占位节点（占位不可拖）。"""
        spec = self._spec_at(pos_tree)
        return bool(spec is not None and spec.placeholder)

    def _item_rect(self, item):
        """取树项在 viewport 里的矩形；不可见（所在分类收起、滚出视野）返回空。

        `QTreeWidget.visualItemRect()` 对**收起分类下的子项**会返回
        QRect(0,0,0,0)，把这个"空矩形"的中心换算成全局坐标会落到树顶部，
        恰好命中分类标题——于是"点占位节点"会变成"折叠分类"。凡是拿
        visualItemRect 结果做坐标运算的地方，都必须先过这道判空。
        """
        r = self.tree.visualItemRect(item)
        if r.isNull() or r.width() <= 0 or r.height() <= 0:
            return None
        return r

    def eventFilter(self, obj, event):
        """贴在树的 viewport 上拦截鼠标，实现"按住拖出"。"""
        if obj is not self.tree.viewport():
            return super().eventFilter(obj, event)

        et = event.type()

        if et == event.Type.MouseButtonPress:
            if event.button() == Qt.LeftButton:
                spec = self._spec_at(event.position().toPoint())
                if spec is not None and not spec.placeholder:
                    self._press_item = spec
                    self._press_pos = event.position().toPoint()
                    self._dragging = False
                else:
                    self._press_item = None
                    self._press_pos = None
            return False        # 不吞事件，让树照常处理选中/展开

        if et == event.Type.MouseMove:
            if self._press_item is None or self._press_pos is None:
                return False
            moved = (event.position().toPoint() - self._press_pos)
            if not self._dragging:
                if abs(moved.x()) + abs(moved.y()) < DRAG_THRESHOLD:
                    return False
                self._begin_drag()
            if self._ghost is not None:
                self._ghost.follow(QCursor.pos())
            return True         # 拖动中吞掉移动事件，避免树跟着选

        if et in (event.Type.MouseButtonRelease,):
            if self._press_item is not None and self._dragging:
                spec = self._press_item
                self._end_drag()
                # 落点用**松手事件的全局坐标**，不能用 QCursor.pos()：
                # 光标位置在自动化测试 / 快速拖动时可能与事件位置不一致，
                # 会导致节点落到别处。事件坐标才是"用户真正松手的地方"。
                self.spec_dropped.emit(spec, event.globalPosition().toPoint())
                return True
            self._end_drag()
            return False

        return super().eventFilter(obj, event)

    def _begin_drag(self):
        self._dragging = True
        self._ghost = _DragGhost()
        self._ghost.setText(self._press_item.title)
        self._ghost.adjustSize()
        self._ghost.follow(QCursor.pos())
        self._ghost.show()
        self.tree.viewport().setCursor(Qt.ClosedHandCursor)

    def _end_drag(self):
        self._press_item = None
        self._press_pos = None
        self._dragging = False
        if self._ghost is not None:
            self._ghost.hide()
            self._ghost.deleteLater()
            self._ghost = None
        self.tree.viewport().unsetCursor()
