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
- 对外只有一个信号 `spec_dropped`，画布那边接住并生成节点。
"""

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import QColor, QCursor, QFont
from PySide6.QtWidgets import (QAbstractItemView, QFrame, QHBoxLayout, QLabel,
                               QLineEdit, QTreeWidget, QTreeWidgetItem,
                               QVBoxLayout, QWidget)

from ..nodes import node_registry as reg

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

# 拖动判定阈值：移动超过这么多像素才算"在拖"，否则算"点击"
DRAG_THRESHOLD = 4

# 面板宽度（8pt 栅格）
PANEL_W = 240

# 自定义数据角色：把一个 NodeSpec 挂在树项上（供拖动时取回）
ROLE_SPEC = Qt.UserRole + 1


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


class ToolboxPanel(QWidget):
    """左侧工具箱：搜索框 + 分类树 + 底部计数。

    对外信号：
        spec_dropped(object, QPoint)  —— 拖动结束，参数为 (NodeSpec, 全局坐标)
    """

    spec_dropped = Signal(object, QPoint)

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
        self.tree = QTreeWidget(self)
        self.tree.setObjectName("nodeToolboxTree")
        self.tree.setHeaderHidden(True)
        self.tree.setRootIsDecorated(True)          # 显示展开三角
        self.tree.setIndentation(14)                # 缩进（8pt 栅格的近似档）
        self.tree.setUniformRowHeights(True)
        self.tree.setAnimated(False)                # 与主程序"切页无动画"口径一致
        self.tree.setSelectionMode(QAbstractItemView.SingleSelection)
        self.tree.setDragEnabled(False)             # 用自研拖拽，关掉 Qt 的
        self.tree.setMouseTracking(True)
        # 写死深色：项目铁律——原生控件用 #objectName 选择器，不用 isDarkTheme 分支
        self.tree.setStyleSheet(
            "QTreeWidget#nodeToolboxTree { background:%s; color:%s;"
            " border:none; outline:none; }"
            "QTreeWidget#nodeToolboxTree::item { height:26px; padding-left:2px; }"
            "QTreeWidget#nodeToolboxTree::item:hover { background:%s; }"
            "QTreeWidget#nodeToolboxTree::item:selected { background:%s; }"
            "QTreeWidget#nodeToolboxTree::branch { background:transparent; }"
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
