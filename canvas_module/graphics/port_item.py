# -*- coding: utf-8 -*-
"""节点图元 —— 端口（连线锚点）。

职责（只做一件事）
------------------
描述「一个端口」：它是什么数据类型、显示什么颜色、挂在哪个节点的哪条边上、
圆心在节点本地坐标系里的哪个位置。**不负责画连线**（阶段三的
`connection_item.py`），**不处理鼠标交互**（拖拽拉线由 view/scene 负责）。

为什么端口是 QGraphicsItem 而不是节点自己画
--------------------------------------------
1. 连线需要「挂到端口上」——阶段三要能 `port.scenePos()` 直接拿到坐标，
   并用 `port.data(...)` 反查它属于哪个节点、哪个数据槽；
2. 端口要有自己的悬停/命中测试（拉线时鼠标要能精确吸到圆点上）；
3. 节点折叠时端口位置会变，独立 item 只需 `setPos()`，不必让节点重算绘制。

为什么颜色按数据类型固定、不随主题变
------------------------------------
颜色在这里**是语义**（蓝=彩色、绿=单通道…），相当于有线电视的线序，一旦随主题
变化，用户的视觉记忆就废了。本应用只保留深色主题，因此写死一组在深色底上
对比度足够的色值即可。

与其它文件的关系
----------------
- `node_item.py` 创建并持有本类实例（`NodeItem.inputs` / `.outputs`）；
- `node_item.py` 负责把它们 `setPos()` 到正确位置（本类只算「圆心离边缘多远」）；
- 阶段三：`connection_item.py` 用 `PortItem.center_scene_pos()` 取锚点。
"""

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QPen
from PySide6.QtWidgets import QGraphicsItem

# --------------------------------------------------------------------------- #
# 数据类型 → 颜色（用户指定，语义固定，不随主题变化）
# --------------------------------------------------------------------------- #
COLOR_FITS = "color_fits"      # 彩色 FITS（RGB / OSC 去马赛克后）
MONO_FITS = "mono_fits"        # 单通道 FITS（黑白相机 / 已抽通道）
STAR_MASK = "star_mask"        # 星点蒙版
GENERIC = "generic"            # 通用（路径、数值等）

TYPE_COLORS = {
    COLOR_FITS: QColor("#4a9eff"),   # 蓝
    MONO_FITS: QColor("#4ade80"),    # 绿
    STAR_MASK: QColor("#facc15"),    # 黄
    GENERIC: QColor("#9a9a9a"),      # 灰
}

TYPE_LABELS = {
    COLOR_FITS: "彩色 FITS",
    MONO_FITS: "单通道 FITS",
    STAR_MASK: "星点蒙版",
    GENERIC: "通用",
}

# 端口圆的几何：半径 5、外圈 2px 描边（描边让圆点在浅色节点上也能看清边缘）
PORT_RADIUS = 5.0
PORT_RING = 2.0
# 端口圆心离节点左/右边缘的距离。
# = 0：圆心**正好落在边缘线上**，圆的一半露在节点外面 —— 照 ComfyUI（litegraph）
#   的排法：`getConnectionPos()` 折叠态输入取 `pos[0]`、输出取 `pos[0] + w`，
#   圆心就在边缘上，圆点占 `[-R, +R]`。
# ⚠️ v0.9.12 前这里是 `PORT_RADIUS - 1`（= 4，圆心往节点**里**缩 4px）。本意是
#   "更贴边"，实际把圆点往内多推了 4px，收拢态下跟左上角的折叠圆点
#   （圆心 11、半径 5）横向叠了 4px。v0.9.13 改回 0（同时折叠圆点移到 16）。
PORT_EDGE_GAP = 0.0

# 输入 / 输出侧
SIDE_INPUT = "input"
SIDE_OUTPUT = "output"


def color_for(dtype):
    """取数据类型对应的颜色（未知类型一律按通用灰处理，不抛异常）。"""
    return TYPE_COLORS.get(dtype, TYPE_COLORS[GENERIC])


def label_for(dtype):
    """取数据类型的中文说明（用于 tooltip）。"""
    return TYPE_LABELS.get(dtype, TYPE_LABELS[GENERIC])


class PortItem(QGraphicsItem):
    """一个端口圆点。

    坐标约定：本 item 的 `pos()` 由 `NodeItem` 设置为**节点本地坐标系**下的
    端口圆心位置。因此端口自身的绘制以 (0,0) 为圆心，命中区域也是以 (0,0)
    为中心的正方形。
    """

    def __init__(self, parent, name, dtype, side, index,
                 multi=False, required=False, show_label=True):
        """
        Args:
            parent: 所属节点（QGraphicsItem），端口会随节点一起移动。
            name: 端口名（如 "RGB 图像" / "星点蒙版"）。
            dtype: 数据类型，取 COLOR_FITS / MONO_FITS / STAR_MASK / GENERIC。
            side: SIDE_INPUT 或 SIDE_OUTPUT。
            index: 该侧的第几个端口（从 0 开始，决定纵向排布顺序）。
            multi: 是否允许多条连线接入（输出端口天然可多连，输入端口看语义）。
            required: 输入端口是否必须有输入才能执行（阶段四执行会用到）。
            show_label: 节点是否在端口圆点旁画端口名。默认 True；
                False 时**只留圆点**——「加载 FITS」这类"出口只有一个、
                名字显而易见"的节点用它，避免文字挤占节点宽度。
                注意：只影响画不画字，**端口本身、命中区域、连线都照旧**。
        """
        super().__init__(parent)
        self.node_name = getattr(parent, "node_name", "")
        self.name = name
        self.dtype = dtype
        self.side = side
        self.index = int(index)
        self.multi = bool(multi)
        self.required = bool(required)
        self.show_label = bool(show_label)

        self._radius = PORT_RADIUS
        self._hover = False
        # 「当前用不到」标记（v0.9.32）：由 `NodeItem._sync_port_modes()` 按
        # 模式参数置位。**只影响观感**——圆点照样可连、命中区域不变，
        # 因为用户可以先接线再切模式，端口不能因为"当前没用"就拒绝连接。
        self.inactive = False
        # 端口自己不做鼠标事件（拉线由场景统一处理，避免两套命中逻辑打架），
        # 但需要能被射线命中，所以保留 shape()。
        self.setAcceptHoverEvents(False)
        self.setZValue(2.0)          # 画在节点面板之上，避免被参数区盖住

    # ---------------- 几何 ---------------- #
    def boundingRect(self):
        """以 (0,0) 为圆心、含描边的外接方框（含悬停时的放大余量）。"""
        r = self._radius + PORT_RING + (2.0 if self._hover else 0.0)
        return QRectF(-r, -r, r * 2, r * 2)

    def shape(self):
        """命中区域：半径放大到 8，拉线时更容易吸中（舒适性 > 像素精确）。"""
        from PySide6.QtGui import QPainterPath
        path = QPainterPath()
        hit_r = self._radius + 3.0
        path.addEllipse(QPointF(0.0, 0.0), hit_r, hit_r)
        return path

    def center_scene_pos(self):
        """端口圆心在**场景坐标**下的位置——阶段三连线要用它当锚点。"""
        return self.mapToScene(QPointF(0.0, 0.0))

    # ---------------- 绘制 ---------------- #
    def paint(self, painter, option, widget=None):
        painter.setRenderHint(painter.RenderHint.Antialiasing, True)
        c = color_for(self.dtype)

        # 底色：圆内填淡化后的类型色（深色底上不刺眼），边线用纯色
        fill = QColor(c)
        if self.inactive:
            # 用不到的口：类型色抽掉饱和、压暗（不是隐藏）——用户能看出
            # "这一模式里它不参与"，但它仍在原位、仍可接线。
            fill = QColor("#5c5c5c")
            fill.setAlpha(150 if self._hover else 105)
        else:
            fill.setAlpha(210 if self._hover else 255)
        pen = QPen(QColor("#2a2a2a" if self.inactive else "#1e1e1e"))
        pen.setWidthF(PORT_RING)
        pen.setCosmetic(True)

        r = self._radius + (1.5 if self._hover else 0.0)
        painter.setPen(pen)
        painter.setBrush(QBrush(fill))
        painter.drawEllipse(QPointF(0.0, 0.0), r, r)

        # 悬停时外面再套一圈半透明光晕，给"可以拉线"的反馈
        if self._hover:
            glow = QColor("#8a8a8a" if self.inactive else c)
            glow.setAlpha(70)
            gp = QPen(glow)
            gp.setWidthF(3.0)
            gp.setCosmetic(True)
            painter.setPen(gp)
            painter.setBrush(Qt.NoBrush)
            painter.drawEllipse(QPointF(0.0, 0.0), r + 3.0, r + 3.0)

    # ---------------- 悬停（由场景/节点转发）---------------- #
    def set_hover(self, on):
        """外部（拖拽拉线时）设置悬停态。"""
        on = bool(on)
        if on == self._hover:
            return
        self.prepareGeometryChange()
        self._hover = on
        self.update()

    def is_hover(self):
        return self._hover

    def tooltip_text(self):
        """悬停提示文本。"""
        kind = "输入" if self.side == SIDE_INPUT else "输出"
        extra = "（可多连）" if (self.multi and self.side == SIDE_OUTPUT) else ""
        req = "（必需）" if (self.required and self.side == SIDE_INPUT) else ""
        return "%s · %s%s%s" % (self.name, label_for(self.dtype), extra, req)
