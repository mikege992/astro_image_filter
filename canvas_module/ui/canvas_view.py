# -*- coding: utf-8 -*-
"""无限画布 —— 视口层（滚轮缩放 / 右键平移 / 快捷键）。

职责（只做一件事）
------------------
把「人的操作」翻译成「视图变换」：缩放、平移、适应、重置。
**不画背景**（那是 `canvas_scene.py`），**不做业务**（节点、连线都不在这）。

操作约定（本阶段）
------------------
    滚轮           以鼠标位置为中心缩放
    Ctrl + 滚轮    同样缩放（笔记本触控板友好）
    右键拖拽        平移画布
    右键点一下      空白处 → 画布菜单（插入节点块 / 自动布局 / 吸附到网格）
                    节点上 → 节点菜单（复制 / 删除 / 单独运行一次 / 运行到此）
    中键拖拽        平移画布（很多绘图软件的习惯，顺手加上）
    空格 + 左键拖拽 平移画布（ComfyUI / 各类白板的习惯）
    F              适应视图（把全部内容装进窗口；内容为空时回到原点 100%）
    0 / Home       重置视图（100% 缩放 + 原点居中）
    + / -          以窗口中心步进缩放

为什么缩放要「以光标为中心」
----------------------------
若按窗口中心缩放，用户想放大的那块会被推出视野，必须再拖回来——这是最常被
吐槽的交互缺陷。做法是：先算出光标下的**场景坐标**，缩放后再把它**挪回**同一
个屏幕位置，数学上就是「把该点当作不动点」。见 `_zoom_at()`。

为什么平移用右键而不是左键
--------------------------
左键要留给后续的「框选 / 拖拽节点 / 拉连线」。右键平移是 ComfyUI、Blender、
UE 蓝图的共同选择，用户迁移成本最低。

与其它文件的关系
----------------
- 自己创建 `CanvasScene` 并 `setScene()`；
- `main_window.py` 把它放进窗口中心；
- 缩放变化时调 `scene.set_zoom()`，让网格换档。
"""


from PySide6.QtCore import QPoint, QPointF, Qt, Signal
from PySide6.QtGui import QAction, QPainter
from PySide6.QtWidgets import QGraphicsView, QMenu

from .canvas_scene import CanvasScene
from .theme import style_menu
from ..graphics.port_item import SIDE_INPUT, SIDE_OUTPUT

# 缩放上下限（再小网格会失效，再大像素会糊）
ZOOM_MIN = 0.05
ZOOM_MAX = 8.0
# 单次滚轮的缩放比（乘除同一个数，保证放大缩小可逆）
ZOOM_STEP = 1.15
# 步进缩放的档位（+ / -）
ZOOM_KEY_STEP = 1.25


class CanvasView(QGraphicsView):
    """节点画布视口。"""

    # 节点右键菜单里两个「跑一次」的动作（v0.9.35）。
    # 为什么走信号而不是直接调控制器：视口只管操作和几何，**不认识执行引擎**
    # （引擎要建图、要读盘、要起线程）。页面接住这两个信号再决定怎么跑，
    # 顺带能把「上一轮还没结束」这类判断留在页面里。
    run_node_requested = Signal(object)       # 单独运行这个节点
    run_to_node_requested = Signal(object)    # 运行到这个节点为止

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setScene(CanvasScene(self))

        # 交互开关：本阶段左键暂不做事（留给后续框选），右键拖拽平移自己实现，
        # 因此关掉 Qt 默认的橡皮筋与拖拽模式。
        self.setDragMode(QGraphicsView.NoDrag)
        self.setRubberBandSelectionMode(Qt.IntersectsItemShape)
        self.setTransformationAnchor(QGraphicsView.NoAnchor)
        self.setResizeAnchor(QGraphicsView.NoAnchor)
        # 渲染质量：开抗锯齿（网格线与将来的连线都更顺）
        self.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        # 滚动条常关（无限画布靠拖拽导航，滚动条会干扰视觉）
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setFrameShape(QGraphicsView.NoFrame)
        self.setViewportUpdateMode(QGraphicsView.FullViewportUpdate)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)

        self._zoom = 1.0
        # 平移状态
        self._panning = False
        self._pan_start = QPoint()
        # v0.9.0：右键"点一下"与"拖拽平移"的区分（松手时判断）
        self._press_pos = QPoint()       # 本次按下的位置
        self._press_dragged = False      # 按下后有没有真的拖过
        # v0.9.35：右键那一刻的场景坐标 —— 「插入节点块」就放在这里
        self._menu_scene_pos = QPointF()
        # 空格键按住时，左键也当平移（白板习惯）
        self._space_down = False

        # 拉线状态（阶段四）：从某个输出端口起手，拖一条橡皮筋到输入端口
        self._link_src = None        # 起手的 PortItem（必须来自输出侧）
        self._link_preview = None    # 跟手的那根虚线（QGraphicsPathItem）

        self._zoom = 1.0
        self.reset_view()

    # ---------------- 视图状态 ---------------- #
    def zoom(self):
        """当前缩放倍数。"""
        return self._zoom

    def _apply_zoom(self, target, anchor=None, keep_center=False):
        """把缩放设到 target。

        Args:
            target: 目标缩放倍数（会被夹到 ZOOM_MIN~ZOOM_MAX）。
            anchor: 缩放不动的那个点（视口坐标 QPoint）。None 表示用窗口中心。
            keep_center: 为 True 时以窗口中心为不动点（用于重置 / 快捷键）。
        """
        target = max(ZOOM_MIN, min(ZOOM_MAX, float(target)))
        if abs(target - self._zoom) < 1e-9:
            return
        factor = target / self._zoom

        if anchor is None:
            anchor = QPoint(self.viewport().width() // 2,
                            self.viewport().height() // 2)

        # 记录锚点当前的场景坐标
        scene_pos = self.mapToScene(anchor)

        self.scale(factor, factor)
        self._zoom = target

        # 把锚点挪回原来的屏幕位置（不动点原理）：
        # 缩放后该场景点跑到了 new_view_pos，与目标 anchor 的差就是需要补齐的
        # 视口位移。translate_scene_by 的语义是「内容要移动多少」，因此传 delta
        # 本身（把跑到 new 的点拽回 anchor），不需要取反。
        new_view_pos = self.mapFromScene(scene_pos)
        delta = anchor - new_view_pos
        if delta.x() or delta.y():
            self.translate_scene_by(delta)

        self.scene().set_zoom(self._zoom)

    def translate_scene_by(self, delta_view_px):
        """按视口像素位移平移场景（delta 是「要把内容移动多少」）。

        用修改滚动条的方式实现，等价于拖拽画布——比手工改 transform 更稳，
        因为 Qt 会同步维护 sceneRect 与视口映射关系。
        """
        h = self.horizontalScrollBar()
        v = self.verticalScrollBar()
        h.setValue(h.value() - delta_view_px.x())
        v.setValue(v.value() - delta_view_px.y())

    # ---------------- 缩放 ---------------- #
    def wheelEvent(self, event):
        """滚轮缩放：以光标为中心。"""
        delta = event.angleDelta().y()
        if delta == 0:
            delta = event.pixelDelta().y()
        if delta == 0:
            event.accept()
            return
        factor = ZOOM_STEP if delta > 0 else (1.0 / ZOOM_STEP)
        self._apply_zoom(self._zoom * factor, anchor=event.position().toPoint())
        event.accept()

    def zoom_in(self):
        self._apply_zoom(self._zoom * ZOOM_KEY_STEP)

    def zoom_out(self):
        self._apply_zoom(self._zoom / ZOOM_KEY_STEP)

    # ---------------- 平移 ---------------- #
    def mousePressEvent(self, event):
        # 1) 右键 / 中键 / 空格+左键 → 平移（优先级最高，任何地方都能平移）
        if (event.button() == Qt.RightButton
                or event.button() == Qt.MiddleButton
                or (event.button() == Qt.LeftButton and self._space_down)):
            self._panning = True
            self._pan_start = event.position().toPoint()
            # v0.9.0：右键还要兼任"空白处菜单"。这里先记下**按下点**与"按下后有没有
            # 真的拖过"，松手时若没超过阈值就当"点了一下"，弹菜单而不是平移。
            self._press_pos = self._pan_start
            self._press_dragged = False
            self.viewport().setCursor(Qt.ClosedHandCursor)
            event.accept()
            return

        # 2) 左键落在输出端口上 → 起手拉线（阶段四）
        #    只在**输出侧**起手：线必须"从输出流到输入"，方向唯一，用户不用想。
        if event.button() == Qt.LeftButton:
            scene_pos = self.mapToScene(event.position().toPoint())
            port = self.scene().port_at(scene_pos)
            if port is not None and port.side == SIDE_OUTPUT:
                self._begin_link(port, event.position().toPoint())
                event.accept()
                return
            # 落在输入端口上：不拉线（避免用户反向拉出不成立的连接），
            # 但也别让它穿透成"拖动节点"——直接吃掉更符合直觉。
            if port is not None and port.side == SIDE_INPUT:
                event.accept()
                return

        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        # 拉线中：更新橡皮筋
        if self._link_src is not None:
            self._update_link(event.position().toPoint())
            event.accept()
            return
        if self._panning:
            now = event.position().toPoint()
            delta = now - self._pan_start
            self._pan_start = now
            # 超出阈值就认定是"拖拽平移"，不是"点一下"（阈值取 4px，与工具箱拖拽同口径）
            if (abs(now.x() - self._press_pos.x()) > 4
                    or abs(now.y() - self._press_pos.y()) > 4):
                self._press_dragged = True
            self.translate_scene_by(delta)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        # 拉线收尾
        if self._link_src is not None:
            self._finish_link(event.position().toPoint())
            event.accept()
            return
        if self._panning and event.button() in (Qt.RightButton, Qt.MiddleButton,
                                                Qt.LeftButton):
            self._panning = False
            self.viewport().setCursor(Qt.ArrowCursor)
            # 右键点了一下（没拖动）→ 弹菜单；拖动过就是平移，不弹。
            # v0.9.35：菜单分两种——点在节点上是**节点菜单**，点在空白处是
            # 画布菜单。判据顺序不能反：先问"有没有点到节点"，再问"是不是空白"。
            # （端口、连线这两种"非空白但也不是节点"的位置，两个菜单都不弹，
            #  免得用户在连线上右键弹出一个跟他想的完全无关的菜单。）
            if event.button() == Qt.RightButton and not self._press_dragged:
                vp = event.position().toPoint()
                gpos = event.globalPosition().toPoint()
                self._menu_scene_pos = self.mapToScene(vp)
                node = self._node_at(vp)
                if node is not None:
                    self._show_node_menu(node, gpos)
                elif self._is_blank_at(vp):
                    self._show_canvas_menu(gpos)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    # ---------------- 画布右键菜单（v0.9.0）---------------- #
    def _is_blank_at(self, view_pos):
        """这个位置是不是"空白处"——即没点到节点、端口、连线。

        判据用 `scene.items()` 里有没有这几类物件，而不是"有没有 item"：
        网格是画在 `drawBackground` 里的、不是 item，所以空白处确实没有 item。
        """
        sc = self.scene()
        if sc is None:
            return True
        from ..graphics.connection_item import ConnectionItem
        from ..graphics.node_item import NodeItem
        from ..graphics.port_item import PortItem
        scene_pos = self.mapToScene(view_pos)
        for it in sc.items(scene_pos):
            if isinstance(it, (NodeItem, PortItem, ConnectionItem)):
                return False
        return True

    def _node_at(self, view_pos):
        """取这个位置命中的节点（点到节点里的控件也算，取它的父节点）。

        为什么不直接用 `itemAt()`：节点里嵌着 `QGraphicsProxyWidget`（参数
        控件、预览图），`itemAt` 命中的是那个代理项，不是节点本身。所以拿到
        之后要**顺着 parentItem 往上爬**，爬到第一个 NodeItem 为止。
        """
        sc = self.scene()
        if sc is None:
            return None
        from ..graphics.node_item import NodeItem
        from ..graphics.port_item import PortItem
        for it in sc.items(self.mapToScene(view_pos)):
            if isinstance(it, PortItem):
                continue                 # 端口上的右键留给将来做"拆线"菜单
            n = it
            while n is not None and not isinstance(n, NodeItem):
                n = n.parentItem()
            if n is not None:
                return n
        return None

    def _show_canvas_menu(self, global_pos):
        """空白处右键菜单：插入节点块 / 自动布局 / 吸附到网格（v0.9.35）。"""
        sc = self.scene()
        if sc is None:
            return
        menu = QMenu(self)
        menu.setObjectName("canvasMenu")

        # 1) 插入节点块 —— 二级菜单按分类列出（用户口径）
        insert = menu.addMenu("插入节点块")
        self._fill_insert_menu(insert)

        # 2) 自动布局
        act_lay = QAction("自动布局", menu)
        act_lay.setToolTip("按连线顺序把节点排成从左到右的列，对齐网格、拉开间距")
        act_lay.triggered.connect(lambda *_: self._auto_layout())
        menu.addAction(act_lay)

        menu.addSeparator()

        # 3) 吸附到网格（老功能，带勾）
        act = QAction("吸附到网格", menu)
        act.setCheckable(True)
        act.setChecked(bool(getattr(sc, "snap_enabled", False)))
        act.toggled.connect(lambda on: self._set_snap(on))
        menu.addAction(act)

        # 配色统一走 theme（整棵菜单树造完之后再上色 —— 二级菜单也要一起）
        style_menu(menu)
        menu.exec(global_pos)

    def _fill_insert_menu(self, menu):
        """往「插入节点块」二级菜单里按分类铺节点（数据来自注册表）。"""
        from ..nodes import node_registry as reg
        groups = reg.categories(include_placeholder=False)
        if not groups:
            empty = menu.addAction("（还没有可用节点）")
            empty.setEnabled(False)
            return
        pos = QPointF(self._menu_scene_pos)
        for cat, specs in groups:
            sub = menu.addMenu(cat)
            for spec in specs:
                act = sub.addAction(spec.title)
                if spec.description:
                    act.setToolTip(spec.description)
                # 用闭包默认参数把 spec / pos 绑死；菜单是**点完就删**的，
                # 不用管生命周期，但 lambda 里直接引用循环变量会全是最后一个。
                act.triggered.connect(
                    lambda *_, s=spec, p=pos: self._spawn_at(s, p))

    def _spawn_at(self, spec, scene_pos):
        """在指定场景坐标放一个节点（插入菜单的落地动作）。"""
        sc = self.scene()
        if sc is None or spec is None:
            return None
        node = sc.spawn_node(spec, scene_pos, select=True)
        self.setFocus()
        return node

    def _auto_layout(self):
        """右键「自动布局」：重排全部节点并刷新连线。返回移动了几个。"""
        sc = self.scene()
        if sc is None:
            return 0
        moved = sc.auto_layout()
        sc.refresh_connections()
        return moved

    # ---------------- 节点右键菜单（v0.9.35）---------------- #
    def _show_node_menu(self, node, global_pos):
        """节点右键菜单：复制 / 删除 / 单独运行一次 / 运行到此节点块。

        右键的对象**顺手选中**：菜单里点完"删除"，用户得能看见删的是哪个。
        """
        sc = self.scene()
        if sc is None or node is None:
            return
        sc.clearSelection()
        node.set_selected(True)

        menu = QMenu(self)
        menu.setObjectName("nodeMenu")
        # 顶部一行标题（不可点）——一屏好几个同款节点时，这一行能确认"我点的是谁"。
        # ⚠️ **不能用 `menu.addSection()`**：Qt 里 addSection 造出来的是一个
        # `setSeparator(True)` 的 action，被 `QMenu::separator` 的样式（1px 细线）
        # 接管后**文字整行消失**（v0.9.36 实测）。用一个禁用项代替，走
        # `::item:disabled` 的暗色，效果正是"标题"。
        title = menu.addAction(node.node_name)
        title.setEnabled(False)

        act_copy = menu.addAction("复制此节点块")
        act_del = menu.addAction("删除此节点块")
        menu.addSeparator()
        act_run = menu.addAction("单独运行一次")
        act_run.setToolTip("只跑这一个节点，输入取上游上次跑出来的文件")
        act_to = menu.addAction("运行到此节点块")
        act_to.setToolTip("把它和它全部上游依次跑一遍，到它为止")

        style_menu(menu)          # 配色统一走 theme（v0.9.36）
        chosen = menu.exec(global_pos)
        if chosen is None:
            return
        if chosen is act_copy:
            sc.duplicate_node(node)
        elif chosen is act_del:
            self._delete_node(node)
        elif chosen is act_run:
            self.run_node_requested.emit(node)
        elif chosen is act_to:
            self.run_to_node_requested.emit(node)

    def _delete_node(self, node):
        """删掉一个节点（连带它的连线），并刷新剩余连线。返回删掉的线数。"""
        sc = self.scene()
        if sc is None or node is None:
            return 0
        n_conn = sc.remove_node(node)
        sc.refresh_connections()
        return n_conn

    def _set_snap(self, on):
        """切换网格吸附。**唯一写入口**（场景属性），节点那边只读。

        打开时顺手把画布上**已有节点**吸一遍：Qt 对"设成同一个坐标"的 `setPos`
        会短路、不触发位置变更钩子，所以光改开关的话，已经摆好的节点不会自己归位，
        用户会以为"勾了没用"。这里主动对齐一次。
        """
        sc = self.scene()
        if sc is None:
            return
        was = bool(getattr(sc, "snap_enabled", False))
        sc.snap_enabled = bool(on)
        if on and not was:
            self._snap_all_nodes()

    def _snap_all_nodes(self):
        """把画布上所有节点对齐到最近格线（打开开关时调一次）。"""
        sc = self.scene()
        if sc is None:
            return
        from ..graphics.node_item import NodeItem
        st = sc.snap_step()
        if not st or st <= 0:
            return
        for it in sc.items():
            if not isinstance(it, NodeItem):
                continue
            p = it.pos()
            tx = round(p.x() / st) * st
            ty = round(p.y() / st) * st
            if abs(tx - p.x()) > 1e-9 or abs(ty - p.y()) > 1e-9:
                it.setPos(QPointF(tx, ty))

    def is_snap_enabled(self):
        """当前吸附开关状态（供外部 / 验证脚本查询）。"""
        sc = self.scene()
        return bool(getattr(sc, "snap_enabled", False))

    # ---------------- 拉线（阶段四）---------------- #
    def _begin_link(self, src_port, view_pos):
        """从输出端口起手：建一根跟手的虚线。"""
        self._link_src = src_port
        scene_pos = self.mapToScene(view_pos)

        from PySide6.QtGui import QPen
        from PySide6.QtWidgets import QGraphicsPathItem
        from ..graphics.connection_item import (LINE_PREVIEW, LINE_W_PREVIEW,
                                                bezier_path)
        path = bezier_path(src_port.center_scene_pos(), scene_pos)
        item = QGraphicsPathItem(path)
        pen = QPen(LINE_PREVIEW)
        pen.setWidthF(LINE_W_PREVIEW)
        pen.setStyle(Qt.DashLine)
        pen.setCosmetic(True)
        item.setPen(pen)
        item.setZValue(3.0)          # 画在最上层，跟手期间不能被节点盖住
        self.scene().addItem(item)
        self._link_preview = item
        self.viewport().setCursor(Qt.CrossCursor)

    def _update_link(self, view_pos):
        """橡皮筋跟随鼠标；经过可接的输入端口时把它点亮。"""
        if self._link_preview is None or self._link_src is None:
            return
        scene_pos = self.mapToScene(view_pos)
        target = self.scene().port_at(scene_pos)
        snap = target if (target is not None
                          and target.side == SIDE_INPUT) else None
        if snap is not None:
            scene_pos = snap.center_scene_pos()   # 吸附到端口圆心

        from ..graphics.connection_item import bezier_path
        self._link_preview.setPath(
            bezier_path(self._link_src.center_scene_pos(), scene_pos))

        # 用端口自带的悬停光晕做"这里可以接"的反馈
        for p in (self._link_src, snap):
            if p is not None:
                p.set_hover(True)
        # 上一次点亮的端口要熄掉：先把所有端口清一遍（端口数量不多，成本可忽略）
        for it in self.scene().items():
            if it is not self._link_src and it is not snap and hasattr(it, "set_hover"):
                it.set_hover(False)

    def _finish_link(self, view_pos):
        """松手：落到合法输入端口上就连一根线，否则静默丢弃（用户选择）。"""
        src = self._link_src
        # 先清理橡皮筋
        if self._link_preview is not None:
            self.scene().removeItem(self._link_preview)
            self._link_preview = None
        self._link_src = None
        for it in self.scene().items():
            if hasattr(it, "set_hover"):
                it.set_hover(False)
        self.viewport().setCursor(Qt.ArrowCursor)

        if src is None:
            return
        scene_pos = self.mapToScene(view_pos)
        dst = self.scene().port_at(scene_pos)
        if dst is None or dst.side != SIDE_INPUT:
            return                      # 静默丢弃：没落在输入端口上
        conn = self.scene().add_connection(src, dst)
        if conn is not None:
            conn.set_selected(True)

    # ---------------- 快捷键 ---------------- #
    def keyPressEvent(self, event):
        key = event.key()
        if key == Qt.Key_F:
            self.fit_view()
            event.accept()
            return
        if key in (Qt.Key_0, Qt.Key_Home):
            self.reset_view()
            event.accept()
            return
        if key in (Qt.Key_Plus, Qt.Key_Equal):
            self.zoom_in()
            event.accept()
            return
        if key in (Qt.Key_Minus, Qt.Key_Underscore):
            self.zoom_out()
            event.accept()
            return
        if key == Qt.Key_Space and not event.isAutoRepeat():
            self._space_down = True
            self.viewport().setCursor(Qt.OpenHandCursor)
            event.accept()
            return
        # Delete / Backspace → 删除选中的节点与连线（阶段四）
        if key in (Qt.Key_Delete, Qt.Key_Backspace):
            n_nodes, n_conns = self.scene().delete_selected()
            if n_nodes or n_conns:
                self.scene().refresh_connections()
            event.accept()
            return
        # Esc → 取消正在拉的线
        if key == Qt.Key_Escape and self._link_src is not None:
            if self._link_preview is not None:
                self.scene().removeItem(self._link_preview)
                self._link_preview = None
            self._link_src = None
            self.viewport().setCursor(Qt.ArrowCursor)
            event.accept()
            return
        super().keyPressEvent(event)

    def keyReleaseEvent(self, event):
        if event.key() == Qt.Key_Space and not event.isAutoRepeat():
            self._space_down = False
            if not self._panning:
                self.viewport().setCursor(Qt.ArrowCursor)
            event.accept()
            return
        super().keyReleaseEvent(event)

    # ---------------- 视图命令 ---------------- #
    def reset_view(self):
        """重置视图：100% 缩放 + 原点居中。"""
        self.resetTransform()
        self._zoom = 1.0
        self.scene().set_zoom(1.0)
        self.centerOn(0.0, 0.0)

    def fit_view(self):
        """适应视图：把全部内容装进窗口；内容为空则回到原点。"""
        items_rect = self.scene().itemsBoundingRect()
        if (items_rect.isNull() or items_rect.isEmpty()
                or items_rect.width() <= 0 or items_rect.height() <= 0):
            self.reset_view()
            return
        # 留 6% 边距，不然内容会贴着窗口边
        self.fitInView(items_rect, Qt.KeepAspectRatio)
        # fitInView 直接改了 transform，这里回读真实缩放
        self._zoom = max(ZOOM_MIN, min(ZOOM_MAX, self.transform().m11()))
        self.scene().set_zoom(self._zoom)

    def center_on_origin(self):
        """把原点放到窗口中心（不改变缩放）。"""
        self.centerOn(0.0, 0.0)

    # ---------------- 演示内容（阶段二）---------------- #
    def add_demo_nodes(self):
        """在画布上摆几个示例节点（阶段二肉眼验证用）。

        阶段三「工具箱拖入」已可用，本方法保留给验证脚本 / 空场景兜底，
        正常使用不再自动调用（见 `main.py` 的注释）。
        """
        nodes = self.scene().add_demo_nodes()
        # 摆完节点后适应视图，保证一打开就能看见全部
        self.fit_view()
        return nodes

    # ---------------- 拖放落地（阶段三）---------------- #
    def handle_spec_drop(self, spec, global_pos):
        """接住工具箱拖来的规格，在松手处生成节点。

        坐标换算三步（**顺序不能反**）：
            global_pos      全局屏幕坐标（工具箱在拖完时给的就是它）
            viewport pos    先减窗口偏移——必须用 viewport()，
                            用 view 自身坐标会差出边框/滚动条的偏移
            scene pos       再走 mapToScene，得到节点**左上角**该落的场景坐标

        为什么落点是"左上角"而不是"中心"：用户回答过——直觉最强，
        拖到哪左上角就在哪（与 ComfyUI 一致）。
        """
        if spec is None:
            return None
        vp = self.viewport().mapFromGlobal(global_pos)
        scene_pos = self.mapToScene(vp)
        node = self.scene().spawn_node(spec, scene_pos, select=True)
        self.setFocus()
        return node

    # ---------------- 首次显示时自动居中 ---------------- #
    def showEvent(self, event):
        super().showEvent(event)
        # 只在第一次显示时居中，之后不再打扰用户的视角
        if not getattr(self, "_shown_once", False):
            self._shown_once = True
            self.center_on_origin()
