# -*- coding: utf-8 -*-
"""节点图元 —— 连线（贝塞尔曲线）。

职责（只做一件事）
------------------
描述「两个端口之间的一根线」：它从哪个输出端口连到哪个输入端口、怎么把这条线
画成一条好看的贝塞尔曲线、被选中时怎么高亮。
**不处理鼠标交互**（拉线、命中、删除都由 `ui/canvas_view.py` 统一调度）——
这是阶段一就定下的分工：场景只画不管输入，视口只管输入不画。

为什么必须"跟着端口走"而不是存一份坐标快照
--------------------------------------------
节点一被拖走，端口就跟着移动。如果连线存的是死坐标，节点一动线就断在半空。
正确做法：连线只记**两个端口对象**，每次绘制时实时向端口要 `center_scene_pos()`。
这样节点、连线三者永远一致，不需要任何"节点移动 → 通知所有连线更新"的广播逻辑
（那种广播是 bug 温床：漏发一次线就永久错位）。

为什么用三次贝塞尔而不是直线/折线
----------------------------------
直线在节点密集时会与其他节点/文字交叠，看不出"哪根接哪根"；折线（曼哈顿走线）
在画布里会横七竖八，而端口是左右分布的，折线优势发挥不出来。三次贝塞尔
（横向两个控制点）是所有节点编辑器的共同选择：曲线只朝左右张开，视觉上
自然形成"从左往右流"的方向感。

控制点水平偏移为什么取「dx 的一部分 + 最小值」
------------------------------------------------
偏移量太小，曲线在端口附近会急转弯（像被拽断）；太大，短距离连线会绕成一团。
用 `max(|dx| * 0.5, 40)`：近距离时保底 40px 保证出口平滑，远距离时按距离
等比例张开，两端都好看。

与其它文件的关系
----------------
- 创建时需要两端 `PortItem`（来自 `graphics/port_item.py`）；
- 由 `ui/canvas_view.py` 创建（拉线松手时）并管理删除；
- 端口颜色取自 `port_item.color_for()`，与端口圆点保持同一套语义色。
"""

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QPainterPath, QPainterPathStroker, QPen
from PySide6.QtWidgets import QGraphicsItem, QGraphicsPathItem

from .port_item import SIDE_INPUT, color_for

# 线宽（屏幕像素，cosmetic 保证缩放时不变粗）
LINE_W = 2.0
LINE_W_SELECTED = 3.0
# 正在拉但还没接上的"橡皮筋"线：虚线
LINE_W_PREVIEW = 2.0

# 配色
LINE_DIM = QColor("#6a6a6a")          # 默认线色（不用端口色，避免满屏花花绿绿）
LINE_SELECTED = QColor("#4a9eff")     # 选中高亮（与节点选中边框同色）
LINE_PREVIEW = QColor("#9a9a9a")      # 拉线过程中的虚线
LINE_INVALID = QColor("#f87171")      # 非法连接的提示色

# 贝塞尔控制点的水平偏移
CTRL_RATIO = 0.5                      # 按两端水平距离取一半
CTRL_MIN = 40.0                       # 保底偏移，保证端口出口是平滑的

# 命中判定的容差（点击离曲线多近算点中）
HIT_TOLERANCE = 8.0


def bezier_path(p1, p2, ctrl1=None, ctrl2=None):
    """生成两点之间的三次贝塞尔路径。

    控制点默认按「横向张开」规则算：从 p1 水平向右伸、从 p2 水平向左伸，
    这样线在端口处是水平的，不会出现生硬的折角。
    """
    if ctrl1 is None or ctrl2 is None:
        dx = abs(p2.x() - p1.x())
        off = max(dx * CTRL_RATIO, CTRL_MIN)
        c1 = QPointF(p1.x() + off, p1.y())
        c2 = QPointF(p2.x() - off, p2.y())
    else:
        c1, c2 = ctrl1, ctrl2
    path = QPainterPath(p1)
    path.cubicTo(c1, c2, p2)
    return path


def anchor_offset(port, dist=None):
    """算某个端口"往外伸"的方向向量长度（输出向右、输入向左）。

    用于给连线两端各留一小段直线，避免曲线一上来就贴着端口圆点打转。
    """
    if dist is None:
        dist = CTRL_MIN * 0.5
    if port.side == SIDE_INPUT:
        return QPointF(-dist, 0.0)
    return QPointF(dist, 0.0)


class ConnectionItem(QGraphicsPathItem):
    """一根连线。

    坐标约定：本 item 的 `pos()` 恒为 (0,0)——路径点直接是**场景坐标**。
    这样做的好处是两端端口移动时只需 `refresh()` 重算路径，不用管自身位移。
    """

    def __init__(self, src_port, dst_port, parent=None):
        """
        Args:
            src_port: 起点端口（必须是输出侧）。
            dst_port: 终点端口（必须是输入侧）。
        """
        super().__init__(parent)
        self.src_port = src_port
        self.dst_port = dst_port
        self._selected = False
        self._valid = True

        # 连线需要被点中 → 必须可选中；同时不能被拖动（拖动它没有意义）
        self.setFlag(QGraphicsItem.ItemIsSelectable, True)
        self.setAcceptedMouseButtons(Qt.LeftButton)
        # zValue 取 0：**画在节点下面**。节点面板才是不透明的，连线穿到节点背后
        # 看起来才自然（线"进入"节点）；若画在上面会横穿节点文字，非常脏。
        self.setZValue(0.0)
        self.refresh()

    # ---------------- 几何刷新 ---------------- #
    def endpoints(self):
        """实时取两端端口圆心（场景坐标）。

        **每次调用都向端口现取**，因此节点移动后无需任何通知机制，重绘即正确。
        """
        p1 = self.src_port.center_scene_pos() if self.src_port is not None else None
        p2 = self.dst_port.center_scene_pos() if self.dst_port is not None else None
        return p1, p2

    def refresh(self):
        """重算路径（节点移动 / 端口变化后调用）。"""
        p1, p2 = self.endpoints()
        if p1 is None or p2 is None:
            self.setPath(QPainterPath())
            return
        # 两端各推出一小段，曲线从"圆点外侧"起笔
        a1 = p1 + anchor_offset(self.src_port)
        a2 = p2 + anchor_offset(self.dst_port)
        self.setPath(bezier_path(a1, a2))

    def set_valid(self, on):
        """设置合法性（非法时画红）。当前规则下基本恒为 True，保留接口。"""
        on = bool(on)
        if on == self._valid:
            return
        self._valid = on
        self.update()

    def is_valid(self):
        return self._valid

    # ---------------- 选中 ---------------- #
    def set_selected(self, on):
        on = bool(on)
        if on == self._selected:
            return
        self._selected = on
        self.setSelected(on)
        self.update()

    def is_selected(self):
        return self._selected

    def itemChange(self, change, value):
        if change == QGraphicsItem.ItemSelectedHasChanged:
            self._selected = bool(value)
            self.update()
        return super().itemChange(change, value)

    # ---------------- 命中 ---------------- #
    def shape(self):
        """命中区域 = 路径加粗后的描边。

        直接用 `path()` 当命中区太细（2px 的线几乎点不中），用 `QPainterPathStroker`
        把路径"吹胖"到 HIT_TOLERANCE 宽度，点击容差就舒服了。
        """
        stroker = QPainterPathStroker()
        stroker.setWidth(HIT_TOLERANCE * 2.0)
        return stroker.createStroke(self.path())

    def boundingRect(self):
        """必须比 path 本身大一圈，否则加粗高亮的边会被裁掉。"""
        return self.path().boundingRect().adjusted(
            -HIT_TOLERANCE, -HIT_TOLERANCE, HIT_TOLERANCE, HIT_TOLERANCE)

    # ---------------- 绘制 ---------------- #
    def paint(self, painter, option, widget=None):
        painter.setRenderHint(painter.RenderHint.Antialiasing, True)
        path = self.path()
        if path.isEmpty():
            return

        # 线色：优先用起点端口的数据类型色（能让用户一眼看出流的是什么数据），
        # 但把它压暗——满屏饱和度高的线会盖过节点本身。
        base = LINE_DIM
        if self.src_port is not None:
            c = QColor(color_for(self.src_port.dtype))
            # 混入灰色，压暗到 50% 左右
            c.setRed(int(c.red() * 0.55 + 60 * 0.45))
            c.setGreen(int(c.green() * 0.55 + 60 * 0.45))
            c.setBlue(int(c.blue() * 0.55 + 60 * 0.45))
            base = c

        if not self._valid:
            base = LINE_INVALID

        color = LINE_SELECTED if self._selected else base
        pen = QPen(color)
        pen.setWidthF(LINE_W_SELECTED if self._selected else LINE_W)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        pen.setCosmetic(True)          # 缩放时线宽保持屏幕像素，不会变粗
        painter.setPen(pen)
        painter.setBrush(Qt.NoBrush)
        painter.drawPath(path)

        # 选中时在两端各画一个小实心点，明确"这根线接的是这两个端口"
        if self._selected:
            painter.setPen(Qt.NoPen)
            painter.setBrush(QBrush(LINE_SELECTED))
            p1, p2 = self.endpoints()
            for p in (p1, p2):
                if p is not None:
                    painter.drawEllipse(p, 3.0, 3.0)


def rule_check(src_port, dst_port):
    """判断这两个端口能不能连（当前规则：只禁止自连）。

    用户 2026-10-04 定：**输入端口可以接多根**，因此这里不做"输入端已占用"
    的排他检查；输出→输入的方向约束由拉线的发起侧保证（只能从输出起手）。
    返回 (是否允许, 原因说明)，原因用于调试输出。

    数量限制（一个输入最多接 N 根）将来若需要，在这里加即可——**只有这一个
    判定的出处**，不要在别处再写一套。
    """
    if src_port is None or dst_port is None:
        return False, "端口不存在"
    if src_port is dst_port:
        return False, "不能连到自己"
    if src_port.parentItem() is dst_port.parentItem():
        return False, "不能连到同一个节点"
    if src_port.side == dst_port.side:
        return False, "必须从输出连到输入"
    return True, ""
