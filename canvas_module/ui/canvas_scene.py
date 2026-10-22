# -*- coding: utf-8 -*-
"""无限画布 —— 场景层（ComfyUI 风格的底）。

职责（只做一件事）
------------------
把「背景」画出来：细网格 / 粗网格 / 坐标轴，并声明场景的可视范围足够大。
**不处理任何鼠标、键盘、缩放、平移**——那是 `canvas_view.py` 的事。

另有几个"改变场景内容"的出口（都不碰输入事件）：
    spawn_node(spec, scene_pos)   按规格在指定位置生成节点（阶段三拖放落地）
    node_count()                  数一数画布上有几个节点
    duplicate_node(node)          原地复制一个节点（v0.9.35，右键菜单用）
    auto_layout()                 按连线逻辑重排全部节点（v0.9.35，右键菜单用）

为什么网格画在 `drawBackground()` 而不是 `drawForeground()`
------------------------------------------------------------
`drawBackground` 先于所有 item 绘制，网格天然处在最底层；用
`drawForeground` 会盖在节点上面。这是 Qt 的既定顺序，不该用 zValue 去绕。

为什么网格间距要随缩放「换档」
------------------------------
固定像素间距的网格在放大后会稀疏得看不见、缩小后会密成一片灰。
这里用「基础格 → 逐级 ×5」的换档（8 / 40 / 200 / 1000 …），并且**始终按
当前缩放挑选出落在 8~80 屏幕像素之间的那一档**，于是无论缩放多少倍，
屏幕上的网格看起来都一样密。这是所有绘图软件通用做法。

与其它文件的关系
----------------
- 由 `canvas_view.py` 创建并 `setScene()`；
- 由 `canvas_view.py` 调用 `set_zoom()`（告诉它当前缩放，用于换档）；
- 由 `canvas_view.py` 调用 `spawn_node()`（工具箱拖放落地）；
- 可选调用 `set_scene_rect()` 调整场景范围（默认 40000×40000）。
"""

from PySide6.QtCore import QPointF as PointF
from PySide6.QtCore import QRectF
from PySide6.QtGui import QColor, QPen
from PySide6.QtWidgets import QGraphicsScene

from ..graphics.connection_item import ConnectionItem, rule_check
from ..graphics.node_item import NodeItem
from ..graphics.port_item import PortItem

# 场景范围：±20000，够铺开几十个节点；再大只是数字，不影响性能
SCENE_HALF_W = 20000.0
SCENE_HALF_H = 20000.0

# 网格换档基数与倍率（8 → 40 → 200 → 1000 …，每档 ×5）
GRID_BASE = 8.0
GRID_RATIO = 5.0
# 屏幕上网格间距的舒适区间（像素）：低于下限就换粗档，高于上限就换细档
GRID_MIN_PX = 8.0
GRID_MAX_PX = 80.0

# 自动布局的间距（v0.9.35，场景单位）。
# 列间距要留够一根贝塞尔连线舒展开的余地：太小线挤成一团，太大一屏看不下三列。
# 行间距按"两个节点之间还看得见格线"取值，比列间距小——数据是横着流的，
# 纵向只是同列内部的排队。
LAYOUT_H_GAP = 110.0
LAYOUT_V_GAP = 56.0

# 复制节点时的落点偏移（v0.9.35）：先往右让出一个节点身位，再往下挪。
# 让出身位是为了"一眼看出这是两个节点"，下挪是为了"多按几次复制不会叠成一摞"。
DUPLICATE_GAP_X = 40.0
DUPLICATE_STEP_Y = 40.0
# 找空位最多试几次（画布挤满时就认了，硬摆下去也比不响应强）
DUPLICATE_TRIES = 80

# 配色（本应用只保留深色主题，写死即可，不做 isDarkTheme 分支）
BG_COLOR = QColor("#1e1e1e")          # 画布底
GRID_FINE_COLOR = QColor("#2a2a2a")   # 细网格
GRID_BOLD_COLOR = QColor("#383838")   # 粗网格（每 10 细格一条）
AXIS_X_COLOR = QColor("#4a3a3a")      # X 轴（原点横线）
AXIS_Y_COLOR = QColor("#3a4a3a")      # Y 轴（原点竖线）


class CanvasScene(QGraphicsScene):
    """节点画布场景：负责背景网格与坐标轴。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setBackgroundBrush(BG_COLOR)
        # 显式给范围，避免 Qt 默认的 0,0 原点在左上（我们要的是原点居中）
        self.setSceneRect(-SCENE_HALF_W, -SCENE_HALF_H,
                          SCENE_HALF_W * 2, SCENE_HALF_H * 2)
        self._zoom = 1.0
        # 网格吸附开关（v0.9.0）。**唯一出处**：节点拖动时 `NodeItem.itemChange`
        # 会回来读它（见 `NodeItem.is_snap_enabled()`），别在别处再存一份。
        # 由画布右键菜单的勾选项切换，默认关。
        self.snap_enabled = False

    # ---------------- 网格吸附（v0.9.0）---------------- #
    def snap_step(self):
        """吸附步长 = 当前换档后的**细格**间距（场景单位）。

        为什么用细格而不是固定的 `GRID_BASE`：网格间距随缩放换档（8 / 40 / 200
        …），用当前档位的话，无论缩放多少倍，节点总是吸到**眼前看得见的那条格线**
        上，最符合直觉。缩得越小格越粗，吸附也越粗——这是所有绘图软件的做法。

        注意：本方法只报**步长**，开不开由 `snap_enabled` 决定；两者分开是为了
        让"关掉吸附"时仍然可以问到格距（比如将来做"对齐提示线"要用）。
        """
        return self._grid_step()

    # ---------------- 对外 ---------------- #
    def set_zoom(self, zoom):
        """由 view 告知当前缩放倍数。

        网格换档依赖它：Qt 已在 applyTransform 后调用 drawBackground 前刷新，
        所以这里只需要在值变化时更新自身并请求重绘。
        """
        zoom = float(zoom) if zoom else 1.0
        if abs(zoom - self._zoom) < 1e-9:
            return
        self._zoom = zoom
        self.update()

    def set_scene_rect(self, rect):
        """可选：调整场景范围（传 QRectF）。"""
        if isinstance(rect, QRectF) and rect.isValid():
            self.setSceneRect(rect)

    # ---------------- 节点（阶段二：硬编码 demo）---------------- #
    def spawn_node(self, spec, scene_pos, select=True):
        """按规格在场景位置生成一个节点（阶段三：拖放的落地动作）。

        Args:
            spec: `nodes/base_node.py` 的 NodeSpec。
            scene_pos: 节点**左上角**要落在哪个场景坐标（QPointF）。
            select: 是否顺手选中它（拖进来的一般就是用户想操作的那个）。

        Returns:
            新建的 NodeItem。

        为什么先清空选中：拖进来一个新节点时，用户的心智是"我要弄这个"，
        上一个还高亮着会混淆焦点。这与 ComfyUI 一致。
        """
        if select:
            self.clearSelection()
        n = NodeItem(
            title=spec.title,
            node_type=spec.node_type,
            inputs=list(spec.inputs),
            outputs=list(spec.outputs),
            params=list(spec.param_specs()),
            # 参数区是否紧贴标题 —— 由规格声明（v0.9.4，见 NodeSpec.params_tight）
            params_tight=bool(getattr(spec, "params_tight", False)),
            # 「哪种模式用哪几个输入口」—— 只用来把用不到的口画灰（v0.9.32）
            port_modes=getattr(spec, "port_modes", None),
            # 宽度可变（v0.9.33）：只对「预览图像」这类节点生效
            node_w=(getattr(spec, "node_w", 0.0) or None),
            resizable=bool(getattr(spec, "resizable", False)))
        n.setPos(PointF(scene_pos))
        n.setToolTip(spec.description or spec.title)
        self.addItem(n)
        if select:
            n.set_selected(True)
        return n

    def node_count(self):
        """当前画布上的节点数（供状态栏 / 验证脚本用）。"""
        return len([it for it in self.items() if isinstance(it, NodeItem)])

    def connection_count(self):
        """当前画布上的连线数。"""
        return len([it for it in self.items() if isinstance(it, ConnectionItem)])

    # ---------------- 连线（阶段四）---------------- #
    def port_at(self, scene_pos):
        """取场景坐标处的端口（用于"从这个端口起手拉线"）。

        用 `items()` + `isinstance` 而不是 `itemAt()`：`itemAt` 返回最上层
        item，端口虽然 zValue 高，但**节点面板的 shape() 是整块圆角矩形**，
        在重叠处可能先命中节点。逐个筛端口更稳。
        注意 items 的排序是**从上到下**，因此遍历顺序天然优先命中上层端口。
        """
        for it in self.items(scene_pos):
            if isinstance(it, PortItem):
                return it
        return None

    def connection_at(self, scene_pos):
        """取场景坐标处的连线（用于点选删除）。"""
        for it in self.items(scene_pos):
            if isinstance(it, ConnectionItem):
                return it
        return None

    def add_connection(self, src_port, dst_port):
        """建立一根连线。返回 ConnectionItem；参数非法时返回 None。

        合法性判定**只走 `connection_item.rule_check()` 这一个出处**。
        """
        ok, _why = rule_check(src_port, dst_port)
        if not ok:
            return None
        conn = ConnectionItem(src_port, dst_port)
        self.addItem(conn)
        # 新连线让"折叠态下本来隐藏的端口"变成"已连线" → 该端口要立刻显出来。
        self._refresh_ports_visibility(src_port, dst_port)
        return conn

    def refresh_connections(self):
        """让全部连线重算路径（节点移动 / 删除后调用）。

        虽然 `ConnectionItem.refresh()` 是现取端口坐标的，但 Qt 只在 item
        被标记为"脏"时才重绘。节点移动时 Qt 知道节点脏了，**不一定知道连线
        也脏了**（连线的 boundingRect 没变），所以这里显式 refresh 一遍。
        """
        for it in self.items():
            if isinstance(it, ConnectionItem):
                it.refresh()

    def connections_of(self, port):
        """取挂在某个端口上的全部连线（删除端口/节点时用来清理）。"""
        return [it for it in self.items()
                if isinstance(it, ConnectionItem)
                and (it.src_port is port or it.dst_port is port)]

    def _refresh_ports_visibility(self, *ports):
        """连线增删后，让涉及的节点重算端口显隐。

        折叠态下"没连线的端口"是藏起来的（见
        `NodeItem.refresh_port_visibility`），所以一旦有线接上 / 拆掉，
        两端节点要立刻重算一次，否则会出现"线还在、点却没了"（或反过来）。
        """
        nodes = set()
        for p in ports:
            nd = p.parentItem() if p is not None else None
            if nd is not None:
                nodes.add(nd)
        for nd in nodes:
            fn = getattr(nd, "refresh_port_visibility", None)
            if callable(fn):
                fn()
            # 连线一变，"上游素材名"也跟着变 → 参数的灰色提示要重刷（v0.9.22）
            fn2 = getattr(nd, "_sync_param_hints", None)
            if callable(fn2):
                fn2()

    def remove_node(self, node):
        """删掉一个节点，并连带删掉挂在它所有端口上的连线。

        为什么必须连带删线：连线持有端口引用，节点被移除后端口跟着销毁，
        连线再去 `center_scene_pos()` 就会拿到空指针坐标（线飘到原点）。
        """
        if node is None:
            return 0
        doomed = set()
        for port in node.ports():
            doomed.update(self.connections_of(port))
        # 线被删掉后，**对面那个节点**的端口显隐要重算（v0.9.35）：
        # 折叠态下"没连线的端口"是藏起来的，不算这一下会出现
        # "线没了、端口还亮着"，或者反过来"端口该出来却没出来"。
        peers = []
        for conn in doomed:
            for p in (conn.src_port, conn.dst_port):
                if p is not None and p.parentItem() is not node:
                    peers.append(p)
        for conn in doomed:
            self.removeItem(conn)
        self.removeItem(node)
        if peers:
            self._refresh_ports_visibility(*peers)
        return len(doomed)

    # ---------------- 复制 / 自动布局（v0.9.35）---------------- #
    def duplicate_node(self, node, scene_pos=None):
        """复制一个节点：外观、参数一模一样，落在原节点右侧的空位上。

        **不复制连线**：输入端口只收一根线（`rule_check`），两个节点抢同一路
        输入时这根线算谁的说不清。让用户自己连一根更清楚，也不会出现
        "改一个动两个"的错觉。

        重建优先走**注册表**（`node_type` → 规格 → 按规格生成），这样端口表、
        宽度、`port_modes` 全都与"刚从工具箱拖出来"完全一致；注册表里查不到
        （演示节点 / 已下线的老类型）时退回"照抄节点自己身上的端口表"——
        查不到不等于该什么都不做。

        Args:
            node: 要复制的 NodeItem。
            scene_pos: 新节点的左上角落点；None = 自动在右侧找空位。

        Returns:
            新节点；参数非法时返回 None。
        """
        if node is None:
            return None
        w = node.node_width()
        h = node.total_height()
        pos = PointF(scene_pos) if scene_pos is not None else self._free_slot(
            node.pos(), w, h)

        copy = self._rebuild_like(node, pos)
        if copy is None:
            return None
        # 参数值照抄（`set_param` 对不认识的键直接忽略，所以老节点也不会炸）
        for name, val in (node.params() or {}).items():
            try:
                copy.set_param(name, val)
            except Exception:                       # noqa: BLE001
                pass
        # 用户拖宽过的预览节点也要保住宽度
        if abs(w - copy.node_width()) > 0.5:
            copy.set_node_width(w)
        self.clearSelection()
        copy.set_selected(True)
        return copy

    def _rebuild_like(self, node, pos):
        """按 `node` 造一个同款新节点（只造外观，不搬参数）。"""
        from ..nodes import node_registry as reg
        spec = reg.spec_for(getattr(node, "node_type", ""))
        if spec is not None:
            return self.spawn_node(spec, pos, select=False)
        # 注册表里没有 → 照抄现有端口表重建（演示节点走这条路）
        inputs = [(p.name, p.dtype, p.multi, p.required, p.show_label)
                  for p in node.inputs]
        outputs = [(p.name, p.dtype, p.multi, p.required, p.show_label)
                   for p in node.outputs]
        n = NodeItem(title=node.node_name,
                     node_type=getattr(node, "node_type", ""),
                     inputs=inputs, outputs=outputs,
                     params=node.param_specs(),
                     params_tight=bool(node._params_tight),
                     port_modes=dict(getattr(node, "_port_modes", {}) or {}),
                     node_w=node.node_width(),
                     resizable=bool(getattr(node, "_resizable", False)))
        n.setPos(pos)
        self.addItem(n)
        return n

    def _node_rect(self, node):
        """节点在场景坐标里实际占的矩形（含端口圆点探出的那一点）。"""
        return node.boundingRect().translated(node.pos())

    def _occupied(self, rect, ignore=None):
        """这个矩形有没有压住已有节点（留 8px 余量，贴着边也算压住）。"""
        for it in self.items():
            if not isinstance(it, NodeItem) or it is ignore:
                continue
            if self._node_rect(it).adjusted(-8.0, -8.0, 8.0, 8.0).intersects(rect):
                return True
        return False

    def _free_slot(self, anchor, width, height):
        """从 `anchor` 右边起找一个不压住任何节点的落点（找不到就往下摞）。"""
        x = anchor.x() + width + DUPLICATE_GAP_X
        y = anchor.y()
        for _ in range(DUPLICATE_TRIES):
            if not self._occupied(QRectF(x, y, width, height)):
                return PointF(x, y)
            y += DUPLICATE_STEP_Y
        return PointF(x, y)

    def auto_layout(self, to_grid=True):
        """按连线逻辑重排全部节点（v0.9.35，画布右键「自动布局」）。

        规则（用户口径：对齐网格、按顺序、大小、逻辑位置、合适的间距）：

        1. **逻辑位置**：按连线算"第几列"——没有上游的排第 0 列，其余排在
           "所有上游里最靠右那一列 + 1"。于是上游永远在左、下游永远在右，
           不用读节点名字就能看出数据往哪流。
        2. **顺序**：同一列内按**现在的上下位置**排。用户手工摆过的相对次序
           尽量保住，连按两次自动布局结果一样（不会自己跳来跳去）。
        3. **大小**：列宽取该列最宽的节点；行距按每个节点**自己的实际高度**
           累加——「预览图像」比常规节点高出一大截，用固定行高会把它压住。
        4. **网格**：落点吸到当前档位的格线上（与「吸附到网格」同一口径）。
        5. **不跑偏**：整块摆完之后平移回原来的中心，画布不会突然跳走。

        有环的图排不出列（`CycleError`），这时退回"按现有位置从左到右、
        从上到下排成单列"——排不出逻辑顺序也要能整理，总比点了没反应强。

        Returns:
            被移动过的节点数。
        """
        nodes = [it for it in self.items() if isinstance(it, NodeItem)]
        if not nodes:
            return 0

        cols = self._layout_columns(nodes)
        if not cols:
            return 0

        # ---- 尺寸：列宽 / 列高 / 每列内的纵向起点（居中对齐） ----
        col_w = {}
        col_h = {}
        for d, ns in cols.items():
            col_w[d] = max(n.node_width() for n in ns)
            col_h[d] = (sum(n.total_height() for n in ns)
                        + LAYOUT_V_GAP * (len(ns) - 1))
        max_h = max(col_h.values()) or 0.0

        # 吸附步长。**每个节点的落点单独吸**，不是只把整块平移一下：
        # 节点宽 220、列间距 110，算出来的 x 是 330 这种"格子中间"的数，
        # 只对齐块原点的话，第二列往后一个都落不到格线上（用户一眼就能看出来）。
        st = self.snap_step() if to_grid else 0.0
        if not st or st <= 0:
            st = 0.0

        target = {}
        x = 0.0
        for d in sorted(cols):
            y = (max_h - col_h[d]) / 2.0
            for n in cols[d]:
                px, py = x, y
                if st:
                    px = round(px / st) * st
                    py = round(py / st) * st
                target[id(n)] = PointF(px, py)
                y += n.total_height() + LAYOUT_V_GAP
            x += col_w[d] + LAYOUT_H_GAP
        total_w = max(0.0, x - LAYOUT_H_GAP)

        # ---- 整体平移回原来的中心（画布别跳走）----
        # 平移量也吸到格线上，否则"每个节点都对齐了、整块却整体偏 3px"。
        old = QRectF()
        for n in nodes:
            r = self._node_rect(n)
            old = r if old.isNull() else old.united(r)
        dx = old.center().x() - total_w / 2.0
        dy = old.center().y() - max_h / 2.0
        if st:
            dx = round(dx / st) * st
            dy = round(dy / st) * st

        moved = 0
        for n in nodes:
            p = target.get(id(n))
            if p is None:
                continue
            dst = PointF(p.x() + dx, p.y() + dy)
            if (abs(dst.x() - n.pos().x()) > 0.5
                    or abs(dst.y() - n.pos().y()) > 0.5):
                n.setPos(dst)
                moved += 1
        if moved:
            self.refresh_connections()
        return moved

    def _layout_columns(self, nodes):
        """算出自动布局的"第几列 → 节点列表"（按连线拓扑）。"""
        from ..engine.workflow_engine import Graph, WorkflowError
        try:
            graph = Graph.from_scene(self)
        except WorkflowError:
            graph = None

        if graph is not None and len(graph) == len(nodes):
            depth = {}
            for k in graph.nodes:               # 拓扑序保证上游先算好
                ups = graph.upstreams(k)
                depth[k] = 0 if not ups else 1 + max(depth[u] for u in ups)
            cols = {}
            for k in graph.nodes:
                cols.setdefault(depth[k], []).append(graph.node_of[k])
        else:
            # 有环 / 建图失败：退回单列，按现有的左上→右下顺序排
            cols = {0: list(nodes)}

        for d in cols:
            cols[d].sort(key=lambda n: (round(n.pos().y(), 1),
                                        round(n.pos().x(), 1)))
        return cols

    def delete_selected(self):
        """删除当前选中的全部对象（节点删节点+其连线；连线删连线）。

        Returns:
            (删掉的节点数, 删掉的连线数)
        """
        sel = list(self.selectedItems())
        nodes = [it for it in sel if isinstance(it, NodeItem)]
        conns = [it for it in sel if isinstance(it, ConnectionItem)]

        # 先删节点（它会连带删掉挂在身上的线），再删"光选中的线"
        n_conn = 0
        for nd in nodes:
            n_conn += self.remove_node(nd)
        removed_ids = set(id(c) for c in conns)
        touched = []
        for c in conns:
            if id(c) not in removed_ids:
                continue
            # 可能已被 remove_node 连带删掉，用 scene() 判存活
            if c.scene() is self:
                touched.extend([c.src_port, c.dst_port])
                self.removeItem(c)
                n_conn += 1
        # 删线后，"只连着这根线"的端口在折叠态下要重新藏起来
        self._refresh_ports_visibility(*touched)
        return len(nodes), n_conn

    def add_demo_nodes(self):
        """在画布上摆几个示例节点，供阶段二肉眼验证。

        阶段三之后本方法会被 `nodes/node_registry.py` 的「工具箱 → 拖入画布」
        取代，届时删除即可。现在保留是为了让本阶段可独立运行、可见即所得。
        """
        from ..graphics.port_item import (COLOR_FITS, GENERIC, MONO_FITS,
                                          STAR_MASK)
        specs = [
            # 一进一出：最常见的「胶水」节点
            dict(title="载入图像", node_type="io/load_image",
                 inputs=[("文件", GENERIC, False, True)],
                 outputs=[("彩色图像", COLOR_FITS)],
                 param_labels=["曝光补偿"]),
            # 多进单出：验证「高度取两侧较大值」（3 进 1 出 不应叠加高度）
            dict(title="通道合成", node_type="channel/combine",
                 inputs=[("R", MONO_FITS, False, True),
                         ("G", MONO_FITS, False, True),
                         ("B", MONO_FITS, False, True)],
                 outputs=[("彩色图像", COLOR_FITS)],
                 param_labels=["权重", "偏置"]),
            # 单进多出：验证右侧多端口
            dict(title="拉伸", node_type="stretch/autostretch",
                 inputs=[("图像", COLOR_FITS, False, True)],
                 outputs=[("图像", COLOR_FITS), ("星点蒙版", STAR_MASK)],
                 param_labels=["目标背景", "阴影裁剪", "高光裁剪"]),
        ]
        positions = [PointF(-320.0, -150.0), PointF(0.0, -220.0),
                     PointF(340.0, -120.0)]
        nodes = []
        for spec, pos in zip(specs, positions):
            n = NodeItem(**spec)
            n.setPos(pos)
            self.addItem(n)
            nodes.append(n)
            # 顺带给它挂一张缩略图，方便肉眼验证阶段六（参数下方显示预览）
            self._attach_demo_thumbnail(n, seed=len(nodes))
        # 一个默认折叠的，验证折叠态（只有标题栏）
        collapsed = NodeItem(
            title="导出图像", node_type="io/export_image",
            inputs=[("图像", COLOR_FITS, False, True)],
            outputs=[],
            param_labels=["格式", "质量"])
        collapsed.setPos(PointF(60.0, 150.0))
        collapsed.set_collapsed(True)
        self.addItem(collapsed)
        nodes.append(collapsed)
        return nodes

    def _attach_demo_thumbnail(self, node, seed=0):
        """给 demo 节点造一张占位缩略图（阶段六肉眼验证用）。

        正常流程不在这里：真图应由 `data/thumbnail_cache.get_thumbnail()`
        按"源图 + 参数"生成后调 `node.set_thumbnail()`。此处只是让
        **本阶段不依赖任何真实 FITS 文件**也能看到预览效果。
        """
        try:
            from PySide6.QtGui import QPixmap
            from ..data import thumbnail_cache as tc
            img = tc.make_placeholder(tc.THUMB_W, tc.THUMB_H, seed=seed,
                                      label=node.node_name)
            node.set_thumbnail(QPixmap.fromImage(img))
        except Exception:
            pass        # 造不出图不该让 demo 构造失败

    # ---------------- 内部：网格换档 ---------------- #
    def _grid_step(self):
        """挑选「屏幕上看起来最舒服」的那一档网格间距（场景单位）。"""
        step = GRID_BASE
        px = step * self._zoom
        # 太密 → 往粗档走
        while px < GRID_MIN_PX:
            step *= GRID_RATIO
            px = step * self._zoom
        # 太疏 → 往细档退（但不小于基数）
        while px > GRID_MAX_PX and step > GRID_BASE:
            step /= GRID_RATIO
            px = step * self._zoom
        return step

    # ---------------- 绘制 ---------------- #
    def drawBackground(self, painter, rect):
        """画底 + 网格 + 坐标轴。

        rect 是当前需要重绘的场景矩形（Qt 已按可视区算好），
        因此只画看得见的部分——网格再多也不会拖慢滚动。
        """
        super().drawBackground(painter, rect)

        step = self._grid_step()
        bold_every = 10                      # 每 10 条细线画一条粗线
        bold_step = step * bold_every

        left = rect.left()
        top = rect.top()
        right = rect.right()
        bottom = rect.bottom()

        # 对齐到格线：把起点往外扩一格，保证贴边也有线
        x0 = step * int(left / step) - step
        y0 = step * int(top / step) - step

        # ---- 细网格 ----
        fine_pen = QPen(GRID_FINE_COLOR)
        fine_pen.setWidthF(0)
        fine_pen.setCosmetic(True)           # 缩放时线宽保持 1 屏幕像素
        painter.setPen(fine_pen)

        bx0 = bold_step * int(left / bold_step) - bold_step
        by0 = bold_step * int(top / bold_step) - bold_step

        # 细线用 QLineF 批量收集，一次绘制（比逐条 drawLine 快得多）
        from PySide6.QtCore import QLineF
        fine_lines = []
        x = x0
        while x < right + step:
            # 跳过粗线位置（粗细各画一道没有意义，还会加重颜色）
            if abs((x - bx0) / bold_step - round((x - bx0) / bold_step)) > 1e-6:
                fine_lines.append(QLineF(x, top, x, bottom))
            x += step
        y = y0
        while y < bottom + step:
            if abs((y - by0) / bold_step - round((y - by0) / bold_step)) > 1e-6:
                fine_lines.append(QLineF(left, y, right, y))
            y += step
        if fine_lines:
            painter.drawLines(fine_lines)

        # ---- 粗网格 ----
        bold_pen = QPen(GRID_BOLD_COLOR)
        bold_pen.setWidthF(0)
        bold_pen.setCosmetic(True)
        painter.setPen(bold_pen)

        bold_lines = []
        x = bx0
        while x < right + bold_step:
            bold_lines.append(QLineF(x, top, x, bottom))
            x += bold_step
        y = by0
        while y < bottom + bold_step:
            bold_lines.append(QLineF(left, y, right, y))
            y += bold_step
        if bold_lines:
            painter.drawLines(bold_lines)

        # ---- 坐标轴（原点两条线，让用户知道 0,0 在哪）----
        axis_pen_x = QPen(AXIS_X_COLOR)
        axis_pen_x.setWidthF(0)
        axis_pen_x.setCosmetic(True)
        painter.setPen(axis_pen_x)
        if top <= 0 <= bottom:
            painter.drawLine(QLineF(left, 0.0, right, 0.0))

        axis_pen_y = QPen(AXIS_Y_COLOR)
        axis_pen_y.setWidthF(0)
        axis_pen_y.setCosmetic(True)
        painter.setPen(axis_pen_y)
        if left <= 0 <= right:
            painter.drawLine(QLineF(0.0, top, 0.0, bottom))
