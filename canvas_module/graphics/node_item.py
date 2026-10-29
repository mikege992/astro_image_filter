# -*- coding: utf-8 -*-
"""节点图元 —— 画布上的一个"节点框"。

职责
----
一个节点框的全部外观与自身交互：
    标题栏（节点名 + 状态圆点 + 左上角折叠圆点）
    端口区（左列 = 输入，右列 = 输出，间距 24px，高度自适应）
    参数区（紧凑态显示参数控件）
    缩略图区（展开态才显示）
    执行按钮（展开态才显示）
    选中高亮 / 拖拽移动

**不做的事**：不画连线（阶段三）、不执行业务（`engine/`）、不读写文件
（`data/`）、不造参数控件（`widgets/param_widgets.py`，本阶段用占位控件）。

高度自适应算法（用户要求「多端口时沿边缘垂直排列、间距 24px、高度自适应」）
--------------------------------------------------------------------------
    PORT_ROW_H      = 24                      每个端口占一行
    ports_rows      = max(len(inputs), len(outputs))   两侧取多者（左右并列，不叠加）
    ports_h         = ports_rows * PORT_ROW_H
    params_h        = 参数区实际高度（本阶段固定，将来由控件表算出）
    thumb_h         = 展开时有图才占位（高度按图长宽比，默认 THUMB_H），紧凑态 0
    总高 = TITLE_H + ports_h + PAD + params_h + thumb_h + PAD
    （v0.9.34 起节点上不再有「执行」按钮，ACTION_* 两个常量已删除）

要点：**端口区左右并列**，所以是「取两侧的较大值」而不是「相加」——如果相加，
一个 2 进 1 出的节点会凭空高一截，端口之间出现大片空白。这是 ComfyUI 的实际做法。

为什么节点自己画而不是用 QGraphicsProxyWidget 嵌 QWidget
---------------------------------------------------------
ProxyWidget 会让「实时拖拽 + 缩放」变得极慢（每个 QWidget 都要走一遍 StyleSheet
解析），而画布里节点会有几十个。参数控件将来仍用真 QWidget（`param_widgets.py`），
但通过**懒创建 + 折叠时销毁**挂上去，避免常态成本。

与其它文件的关系
----------------
- 依赖 `graphics/port_item.py` 创建端口；
- 被 `ui/canvas_scene.py` 添加进场景（本阶段用硬编码 demo）；
- 阶段四：`engine/workflow_engine.py` 会读 `NodeItem.node_type` / `params()` 组装执行链。
"""

from PySide6.QtCore import QObject, QPointF, QRectF, Qt, Signal
import os
import re

from PySide6.QtGui import (QBrush, QColor, QFont, QFontMetricsF, QPainterPath,
                           QPen)
from PySide6.QtWidgets import QGraphicsItem

from .port_item import (PORT_EDGE_GAP, PORT_RADIUS, PORT_RING, SIDE_INPUT,
                        SIDE_OUTPUT, PortItem)

# --------------------------------------------------------------------------- #
# 上游"源素材名"的识别（v0.9.22）
# --------------------------------------------------------------------------- #
# 用途只有一个：给参数的灰色提示（`ParamSpec.placeholder` 里的 `{src}`）填上
# 上游素材的名字。**纯界面提示**——判错、判不出都不影响任何功能。
# 判据：值里出现路径分隔符，或以图像扩展名结尾 → 当成一个素材路径。
_SOURCE_EXTS = (".fit", ".fits", ".fts", ".tif", ".tiff",
                ".png", ".jpg", ".jpeg", ".bmp")


def _looks_like_source(value):
    """从参数值里挑出"像素材路径"的第一行（没有就返回空串）。"""
    lines = [ln.strip() for ln in str(value or "").splitlines() if ln.strip()]
    if not lines:
        return ""
    first = lines[0]
    if first.lower().endswith(_SOURCE_EXTS) or "/" in first or "\\" in first:
        return first
    return ""

# --------------------------------------------------------------------------- #
# 外观常量（本应用只有深色主题，写死色值，不做 isDarkTheme 分支）
# --------------------------------------------------------------------------- #
NODE_W = 220.0                 # 节点宽度（固定：宽度由参数控件决定会参差不齐）
TITLE_H = 32.0                 # 标题栏高度
PORT_ROW_H = 24.0              # 每个端口占一行（用户指定间距 24px）
PAD_X = 12.0                   # 节点内左右留白
PAD_Y = 8.0                    # 参数区上下留白
COLLAPSE_DOT_R = 5.0           # 折叠圆点半径（圆心见 `_collapse_dot_center()`）
# 状态灯（v0.9.7 起从"圆点"改成"竖长胶囊"——用户要求）
#
# 为什么改形状：原来是个 8×8 的实心圆，在 32px 高的标题栏里跟左侧的折叠圆点
# 在同一水平线上，两个圆容易让人以为右边那个也是可点的按钮。改成竖长条之后
# 形状语言明显不同（一个是圈、一个是条），不会再混。
#
# 位置（v0.9.9 用户要求）：**展开态**留在右上角；**收拢态**挪到输出端口的
# 左边 —— 收拢后节点只剩标题栏，右侧要同时放"灯 + 端口"，用户要的顺序是
#       [+圆点] 标题 ...... [▮状态灯] [○输出端口]
# 于是收拢态灯右缘 = 端口圆点左缘再让开 STATUS_PILL_CLEAR（见
# `_collapsed_pill_right()`），端口也回到最右贴边（`_collapsed_port_x()`）。
STATUS_PILL_W = 6.0            # 胶囊宽
STATUS_PILL_H = 18.0           # 胶囊高
STATUS_PILL_GAP = 6.0          # 展开态：胶囊右缘离节点右边缘的距离
STATUS_PILL_R = 3.0            # 胶囊倒角半径（= 宽的一半，也就是完整胶囊两端）
STATUS_PILL_CLEAR = 8.0        # 收拢态：胶囊右缘与输出端口圆点左缘之间的净距
CORNER_R = 8.0                 # 节点圆角
PORT_LABEL_GAP = 10.0          # 端口圆点 → 端口文字的距离
PORT_LABEL_W = 78.0            # 端口文字可用宽度（超出省略）
COLLAPSED_PORT_GAP = 4.0       # 折叠态下相邻端口圆点的净距（避免完全重叠）
# 折叠态宽度下限：折叠后节点宽度不再固定 NODE_W，改成"标题文字宽 + 标题高×2"
# （照 ComfyUI litegraph，见 `_collapsed_width()`）。极短的标题（一两个字）
# 会算得太窄，留个下限兜底，保证"折叠圆点 + 状态灯 + 输出端口"仍排得下。
COLLAPSED_MIN_W = 96.0

# 参数区 / 缩略图区（尺寸与 widgets/param_widgets.py 口径对齐）
THUMB_H = 140.0                # 展开态缩略图高度（**默认值**；可被 set_thumbnail 的 height 覆盖）
THUMB_GAP = 6.0
# ⚠️ v0.9.34：节点上的「执行」按钮已**删除**。原因有两条：
#   1. 它是个死按钮 —— `exec_requested` 信号从建出来那天起**没有任何接收方**，
#      点了什么都不发生（用户实测就是这个反应）；
#   2. 执行入口只有顶部控制条的「运行全流程」，节点上再摆一个重复按钮，
#      只会让人以为"点它能单独跑这一个节点"，实际做不到。
# 真要做节点级执行，得先让引擎支持"只跑某节点的上游子链"，那是一件独立的事。

# 宽度可变（v0.9.33）
#
# 绝大多数节点仍然固定 220 宽（用户 v0.9.4 口径：宽度由参数控件决定会参差不齐）。
# 唯一例外是「预览图像」这类**内容本身就是图**的节点——220 宽塞一张预览图，
# 星点形状都看不出来。所以给它们单独开一个"宽度可按节点声明、可拖拽调整"的口子：
#   `node_w`   该节点展开态宽度（None = 用 NODE_W）
#   `resizable` 右下角能不能拖（只有它拖出缩放）
# 端口、参数行、缩略图区、状态灯、边框全都跟着 `_node_width()` 走，
# 所以改宽度不需要各处特殊处理。
MIN_NODE_W = NODE_W            # 最窄就是常规节点宽（再窄参数行就挤了）
MAX_NODE_W = 900.0             # 最宽上限（再宽屏幕上摆不下第二列节点）
GRIP_SIZE = 14.0               # 右下角拖拽热区边长
PREVIEW_MAX_H = 640.0          # 预览图最高（竖构图按宽度算会很高，封顶）

# 「解析结果」只读行（v0.9.24）
#
# 有些节点跑完会从外部软件的日志里抠出关键数值贴出来（「星点解析」的
# 焦距 / 像素尺寸就是这样）。**它不是参数**：不可编辑、不进存盘、不传给 siril，
# 所以不走参数面板那套，而是由节点自己在 paint() 里画。
#
# ⚠️ **为什么是"标签 + 两行数值"而不是一行**（实测量过）：节点内宽 196px，
# 标签列 76px 之后只剩 114px；而 `焦距 162.78 mm ／ 像素 2.90 µm` 整串宽
# **164px** —— 一行必然被省略号截掉一半。按 `／` 拆成两行后，最宽的一行
# （`焦距 162.78 mm`）只有 81px，两个数字都能完整显示。
RESULT_LABEL = "解析结果"
RESULT_ROW_H = 24.0
RESULT_LINE_GAP = 4.0          # 多行数值之间的行距（与 coord 的 COORD_GAP 同口径）
RESULT_LABEL_GAP = 6.0         # 标签与数值之间的净距（与参数面板的 rl.spacing 同口径）
# 结果文字里的分隔符：按它拆成多行（**唯一出处**，节点侧拼串也用这个）
RESULT_SPLIT = "／"

# 「逐帧进度」清单（v0.9.51）
#
# 有些节点一进来就是**一整批帧**（背景提取、亮度匹配、保存图像都是 28 帧），
# 一帧要跑几秒到十几秒。以前只在整批跑完时往日志区喷一段文字，运行中界面
# 完全没动静 —— 用户原话「处理一个文件就显示一个文件，一行有一个进度条」。
# 所以这里在节点上直接摊开一份清单：一个文件一行，行内一条细进度条。
# 跑完**自动收成一行汇总**（用户口径：别让节点一直那么长）。
STEP_ROW_H = 15.0              # 每帧一行的高度
STEP_NAME_W = 50.0             # 左侧短名（g13 / #3）宽度
STEP_PCT_W = 30.0              # 右侧百分比宽度
STEP_BAR_H = 6.0               # 进度条高度（只占行高的一半，不抢视觉）
STEP_NAME_PT = 7.5             # 短名字号
STEP_PCT_PT = 7.0              # 百分比字号
STEP_BAR_BG = QColor("#232323")
STEP_BAR_BORDER = QColor("#3a3a3a")
STEP_TEXT = QColor("#c8c8c8")
# 状态 → 进度条填充色。`wait` 是"还没轮到"（只画空槽），`end` 是跑完的汇总行。
STEP_FILL = {
    "wait": QColor("#3d3d3d"),
    "run": QColor("#facc15"),      # 正在跑，与执行中的状态灯同色
    "ok": QColor("#4ade80"),
    "skip": QColor("#7a7a7a"),
    "fail": QColor("#f87171"),
    "end": QColor("#4ade80"),
}

# 配色
BG_NORMAL = QColor("#313131")      # 节点底
BG_SELECTED = QColor("#3a3a3a")    # 选中时略亮
TITLE_BG = QColor("#3d3d3d")       # 标题栏底
TITLE_BG_SEL = QColor("#46586b")   # 选中时标题栏偏蓝
BORDER_NORMAL = QColor("#4a4a4a")
BORDER_SELECTED = QColor("#4a9eff")   # 选中高亮边框（用户要求）
TEXT_COLOR = QColor("#e8e8e8")
TEXT_DIM = QColor("#a0a0a0")
TEXT_FAINT = QColor("#6a6a6a")     # 「当前模式用不到」的端口名（v0.9.32）
THUMB_BG = QColor("#252525")
THUMB_BORDER = QColor("#454545")
ACTION_TEXT = QColor("#ffffff")

STATUS_COLORS = {
    "idle": QColor("#7a7a7a"),      # 未执行
    "ready": QColor("#4ade80"),     # 可执行
    "running": QColor("#facc15"),   # 执行中
    "done": QColor("#4a9eff"),      # 已完成
    "error": QColor("#f87171"),     # 出错
}


class NodeItem(QGraphicsItem, QObject):
    """一个节点框。

    坐标约定：item 的局部原点 (0,0) 是节点**左上角**（含边框），
    `setPos()` 决定它在场景里的位置。

    对外信号（QGraphicsItem 本身不是 QObject，所以要**多继承 QObject**
    才能定义信号；两个基类的初始化都在 __init__ 里显式调用）：
        param_changed(NodeItem, str, object)  某个参数被用户改了
    """

    # 参数被用户改动： (节点, 参数名, 新值)
    param_changed = Signal(object, str, object)

    def __init__(self, title, node_type="", inputs=None, outputs=None,
                 param_labels=None, params=None, params_tight=False,
                 parent=None, port_modes=None, node_w=None, resizable=False):
        """
        Args:
            title: 标题栏显示的名字。
            node_type: 节点类型标识（执行时用来查注册表）。
            inputs: 输入端口描述列表，元素为 (name, dtype) 或
                (name, dtype, multi) 或 (name, dtype, multi, required)。
            outputs: 输出端口描述列表，格式同上（第 3 项对输出表示"可多连"）。
            param_labels: 只给名字的参数简写（界面自动造成 0~1 滑块）。
            params: 完整参数声明（`widgets.param_widgets.ParamSpec` 列表）。
                与 `param_labels` 二选一，`params` 优先。
            params_tight: True = 参数区紧贴标题，不吃端口行那份空白
                （v0.9.4；由 `NodeSpec.params_tight` 带过来，见其文档）。
            port_modes: 「哪种参数取哪个值时，哪几个输入口参与计算」
                （v0.9.32；由 `NodeSpec.port_modes` 带过来）。形如
                `{"模式": {"HaRGB": (0,1,2,3,4), "HOO": (3,4)}}`：
                没被列出的输入口会被画成灰点、端口名也变暗，但**照样能连**
                （先接线后切模式是正常操作）。传空 = 所有口始终有效。
            node_w: 展开态宽度（v0.9.33）。None = 用 `NODE_W`（220）。
                只有"内容本身是图"的节点（「预览图像」）才传更宽的值。
            resizable: 右下角能否拖拽改宽度（v0.9.33）。目前只给预览节点开。
        """
        # 两个基类都要初始化：QObject 必须先建（信号系统靠它），
        # QGraphicsItem.__init__ 接受 parent（可能是另一个 QGraphicsItem）。
        QObject.__init__(self)
        QGraphicsItem.__init__(self, parent)
        self.node_name = title
        self.node_type = node_type or title
        self._collapsed = False
        self._selected = False
        self._status = "idle"
        # 参数区是否紧贴标题（不吃端口行那份空白）。见 `_params_tight()`：
        # 只在"真有参数"且"两侧端口都不画文字"时才会真的生效。
        self._params_tight = bool(params_tight)
        # 模式 → 有效输入口（v0.9.32）。空 = 不做任何灰化，老节点行为不变。
        self._port_modes = {k: dict(v) for k, v in (port_modes or {}).items()}
        # 宽度可变（v0.9.33，见文件头 `MIN_NODE_W` 的说明）
        self._node_w = float(node_w) if node_w else NODE_W
        self._resizable = bool(resizable)
        self._resizing = False          # 正在拖右下角
        # 缩略图高度：0 = 用默认 THUMB_H；预览节点按图的长宽比给一个更大的值。
        self._thumb_h = 0.0
        # 预览节点的原始（已降采样、0~1）数组 —— 拖拉伸参数时靠它即时重画，
        # 不用重读文件、更不用重跑上游。其它节点这份永远是 None。
        self._preview_raw = None
        self._thumb_pixmap = None      # 缩略图（QPixmap，由 set_thumbnail 填入）
        self._param_values = {}        # 参数名 → 当前值（**脱离界面也存在**）
        # 「解析结果」只读行（v0.9.24）：空串 = 不显示这一行。由引擎在节点
        # 跑完后调 `set_result_text()` 填（例如「星点解析」的焦距/像素尺寸）。
        self._result_text = ""
        # 「逐帧进度」清单（v0.9.51）：元素是 `[短名, 0~1, 状态]`。
        # 空 = 这个节点这轮没有逐帧任务（普通节点永远空着，外观一点都不变）。
        self._steps = []

        # 参数声明：params 优先，否则把 param_labels 包装成 0~1 滑块
        if params:
            self._param_specs = list(params)
        else:
            from ..widgets.param_widgets import ParamSpec
            self._param_specs = [
                ParamSpec(lb, "slider", default=0.5, minimum=0.0, maximum=1.0,
                          decimals=2) for lb in (param_labels or [])]
        for s in self._param_specs:
            self._param_values[s.name] = s.default

        # 界面部件（**展开时才创建**，折叠时销毁 —— 见 _sync_widgets）
        self._param_panel = None       # ParamPanel（参数控件集）
        self._preview = None           # ImagePreview（缩略图控件）
        self._proxy = None             # QGraphicsProxyWidget（参数控件的代理）
        self._proxy2 = None            # QGraphicsProxyWidget（缩略图控件的代理）

        # 交互：可移动、可选中
        self.setFlags(QGraphicsItem.ItemIsMovable
                      | QGraphicsItem.ItemIsSelectable
                      | QGraphicsItem.ItemSendsGeometryChanges)
        self.setAcceptHoverEvents(True)
        self.setZValue(1.0)

        # 创建端口（左右各一列，纵向按 index 排）
        self.inputs = []
        self.outputs = []
        for i, spec in enumerate(inputs or []):
            self.inputs.append(self._make_port(spec, SIDE_INPUT, i))
        for i, spec in enumerate(outputs or []):
            self.outputs.append(self._make_port(spec, SIDE_OUTPUT, i))

        self._relayout()
        # 建完口就按**默认参数**灰化一次：合成节点的默认模式是 HaRGB（五口全用），
        # 但以后若把默认改成 HOO，节点一拖出来就该是 HOO 的样子。
        self._sync_port_modes()

    # ---------------- 端口构造 ---------------- #
    def _make_port(self, spec, side, index):
        """把 (name, dtype[, multi[, required[, show_label]]]) 归一成 PortItem。

        第 5 项 `show_label` 为 False 时端口**只画圆点、不画名字**
        （「加载 FITS」的输出用它）。写成 `"nolabel"` 这个字符串也认，
        因为元组里混着布尔与字符串容易看错，留个自解释的写法。
        """
        spec = tuple(spec)
        name = spec[0] if len(spec) > 0 else "端口"
        dtype = spec[1] if len(spec) > 1 else "generic"
        multi = bool(spec[2]) if len(spec) > 2 else (side == SIDE_OUTPUT)
        required = bool(spec[3]) if len(spec) > 3 else False
        show_label = True
        if len(spec) > 4:
            v = spec[4]
            show_label = False if v == "nolabel" else bool(v)
        return PortItem(self, name, dtype, side, index,
                        multi=multi, required=required,
                        show_label=show_label)

    # ---------------- 几何 / 尺寸自适应 ---------------- #
    def _title_font(self):
        """标题文字用的字体（绘制与"折叠态量标题宽度"共用，必须同一份）。"""
        f = QFont()
        f.setPointSizeF(9.5)
        f.setBold(True)
        return f

    def _collapsed_width(self):
        """折叠态节点宽度 —— 照 ComfyUI（litegraph）自适应。

        litegraph 折叠时的宽度是
            `min(原宽, measureText(标题).width + 标题高 × 2)`：
        左右各留出一个"标题高"的边（左边给折叠圆点、右边给端口），
        中间正好装下标题。所以折叠后节点**不再占满 220**，而是缩到内容宽。

        这里额外兜一个下限 `COLLAPSED_MIN_W`：标题只有一两个字时，
        光靠"文字宽 + 64"会把节点压得放不下"折叠点 + 状态灯 + 输出端口"。
        """
        fm = QFontMetricsF(self._title_font())
        tw = fm.horizontalAdvance(self.node_name or "")
        return min(NODE_W, max(tw + TITLE_H * 2.0, COLLAPSED_MIN_W))

    def _node_width(self):
        """当前节点宽度：折叠态自适应（见 `_collapsed_width`）；展开态取
        `self._node_w`（默认 `NODE_W`，只有预览类节点会更宽，v0.9.33）。"""
        if self._collapsed:
            return self._collapsed_width()
        return self._node_w

    def node_width(self):
        """展开态宽度（对外读取，存盘 / 自检用）。"""
        return self._node_w

    def set_node_width(self, w):
        """改节点宽度（拖右下角或外部设值）。会重排所有内嵌控件。

        夹在 `[MIN_NODE_W, MAX_NODE_W]` 之间：比常规节点还窄会把参数行挤烂，
        比 `MAX_NODE_W` 更宽则屏幕上摆不下第二个节点。
        宽度变了预览图也要按新宽度重算高度（`_render_preview`）。
        """
        try:
            w = float(w)
        except (TypeError, ValueError):
            return
        w = max(MIN_NODE_W, min(MAX_NODE_W, w))
        if abs(w - self._node_w) < 0.5:
            return
        self.prepareGeometryChange()
        self._node_w = w
        self._relayout()
        if self._preview_raw is not None:
            self._render_preview()

    def _ports_rows(self):
        """端口区占几行 = 两侧中较多的一侧（左右并列，不叠加）。"""
        return max(len(self.inputs), len(self.outputs))

    def _ports_height(self):
        return self._ports_rows() * PORT_ROW_H

    def _params_height(self):
        """参数区高度 = 各行高度之和 + 行间距 + 各行**之外**的额外高度。

        行高必须与 `widgets/param_widgets.py` 的口径一致（`row_height()`），
        否则节点框会与嵌进去的控件错位（控件是 QGraphicsProxyWidget 按
        我们算出的矩形摆的，算错就露馅）。`file` 是多行控件（按钮 + 摘要），
        所以不能再假设"每行都是 24"。

        `row_extra_height()` 是「另起一行的附加块」（目前只有 `file` 的
        首帧预览行）——它由 `ParamPanel` 单独摆在参数行下面，不在行高里，
        所以这里要单独加一笔。

        ⚠️ **这一笔要用"当前实际显隐"**（v0.9.5）：没选素材时预览行是收起的，
        那一段就不该算，否则空节点底下会空出一整行（用户报过）。
        面板已经建出来就问它（`ParamPanel.extra_height()`，句柄里查真状态）；
        还没建（构造期 / 折叠期）就按"收起"算 —— 此时 `file` 参数的值就是
        判断依据：空值 = 预览行不会显示。

        ⚠️ **v0.9.28：这一笔的高度不再是常量**。首帧预览图改为"宽顶满节点
        内容宽、高按素材比例放开"之后，预览行多高取决于素材宽高比 ——
        有面板时向它要（`extra_height()` 走句柄 `preview_height`），
        没面板时只能用兜底值（`FILE_PREV_FALLBACK_H`，建面板后自动纠正）。
        """
        from ..widgets.param_widgets import rows_height
        n = len(self._param_specs)
        if n == 0:
            return 0.0
        # 行区高度**只算当前显示的行**（v0.9.16）：参数可以按别的参数值隐藏
        # （「保存图像」的「品质」只在格式=JPG 时出现）。口径唯一出处是
        # `param_widgets.rows_height()`，面板建好就直接问它（它拿控件的真实状态）；
        # 还没建（构造期 / 折叠期）就按当前参数值推一遍 —— 两条路同一个函数。
        if self._param_panel is not None:
            h = float(self._param_panel.rows_height())
        else:
            h = float(rows_height(self._param_specs, self._param_values))
        return h + self._extra_params_height()

    def _extra_params_height(self):
        """"参数行之外"的附加块高度（显隐感知，`_params_height()` 专调）。"""
        if self._param_panel is not None:
            # 面板已建：直接问它（它拿的是控件的真实显隐状态）
            return float(self._param_panel.extra_height())
        return float(self._extra_height_from_values())

    def _extra_height_from_values(self):
        """面板还没建时，按**当前参数值**推一遍附加块高度。

        只有 `file` 有附加块，而它的显隐规则很确定：**路径列表非空就显示**。
        所以不用建控件也能算准 —— 构造节点、折叠节点时走这条路。

        ⚠️ 显隐能算准，但**行高算不准**（v0.9.28）：预览行高取决于素材
        宽高比，而这里只有参数值、没有图。所以 `row_extra_height()` 会
        用兜底值（`FILE_PREV_FALLBACK_H`）。实际影响有限 —— 走这条路的
        时机只有"节点还没进场景"（那时不绘制）或折叠态（主体高本来就 0），
        真正显示时面板一定已经建好、按图纠正过了。
        """
        from ..widgets.param_widgets import param_visible, row_extra_height
        h = 0.0
        for spec in self._param_specs:
            if not param_visible(spec, self._param_values):
                continue            # 藏起来的行不占高度（v0.9.16）
            if spec.ptype == "file":
                val = self._param_values.get(spec.name)
                shown = bool(str(val or "").strip())
                h += row_extra_height(spec, shown)
            else:
                h += row_extra_height(spec, True)
        return h

    def _thumb_body_h(self):
        """预览格**本身**的高度（不含它上方那段留白）。

        默认 `THUMB_H`（140）；`set_thumbnail()` 带 height 时用那个值 ——
        预览节点按图的长宽比算高度，竖构图会明显比 140 高（v0.9.33）。
        """
        return self._thumb_h if self._thumb_h > 0 else THUMB_H

    def _thumb_height(self):
        """缩略图区占的总高度（预览格 + 上方留白）；不占位时返回 0。

        三种情况：
        1. 折叠态 → 0（整块收进标题栏）；
        2. 有图 → 预览格高度 + 留白；
        3. 没有图但是**可缩放节点**（「预览图像」刚拖出来还没跑）→ 给一个
           占位框的高度，画布上画"运行后显示预览"，免得空得像个坏节点。
        """
        if self._collapsed:
            return 0.0
        if self._thumb_pixmap is not None:
            return self._thumb_body_h() + THUMB_GAP
        if self._resizable:
            return THUMB_H + THUMB_GAP
        return 0.0

    # ---------------- 「解析结果」只读行（v0.9.24）---------------- #
    def _result_shown(self):
        """这一行现在该不该显示（折叠态 / 没结果时都不显示）。"""
        return (not self._collapsed) and bool(self._result_text)

    def _result_lines(self):
        """结果文字拆成的若干行（按 `RESULT_SPLIT` 拆；空段丢掉）。"""
        if not self._result_text:
            return []
        return [p.strip() for p in str(self._result_text).split(RESULT_SPLIT)
                if p.strip()]

    def _result_height(self):
        """这块占多高（含它上方那段留白）；不显示时 0。"""
        n = len(self._result_lines())
        if self._collapsed or n == 0:
            return 0.0
        return (n * RESULT_ROW_H + (n - 1) * RESULT_LINE_GAP) + PAD_Y

    def set_result_text(self, text):
        """设置 / 清空「解析结果」只读块（传空串 = 收起这一块）。

        由引擎在节点跑完后调用（见 `engine.workflow_engine._after_run`），
        界面侧唯一入口在 `canvas_module/main.py` 的 `_on_node_result`。

        文字里的 `／` 会被拆成多行显示（见 `RESULT_SPLIT` 的说明）。

        为什么要 `prepareGeometryChange()` + `_relayout()`：这一块的显隐与
        行数都会**改变节点总高**（`body_height()` 里算它），不重排的话节点框
        不会变、新画出来的行会压到缩略图上。
        """
        text = str(text or "")
        if text == self._result_text:
            return
        self.prepareGeometryChange()
        self._result_text = text
        self._relayout()

    def result_text(self):
        """当前结果文字（空串 = 没有）。自检 / 调试用。"""
        return self._result_text

    # ---------------- 「逐帧进度」清单（v0.9.51）---------------- #
    def _steps_height(self):
        """这块占多高（含上方留白）；折叠态或没有清单时是 0。"""
        n = len(self._steps)
        if self._collapsed or n == 0:
            return 0.0
        return n * STEP_ROW_H + PAD_Y

    def steps(self):
        """当前逐帧清单（自检 / 调试用）。"""
        return [list(s) for s in self._steps]

    def clear_steps(self):
        """收起整份清单（节点被重新拖出来跑之前、或用户手动关闭时用）。"""
        if not self._steps:
            return
        self._steps = []
        self._relayout()

    def on_step(self, i, total, label="", frac=0.0, state="run"):
        """接一条逐帧进度：第 i 帧 / 共 total 帧，做到 frac（0~1）。

        由引擎在工作线程发信号、界面在主线程转进来（见
        `canvas_module/main.py` 的 `_on_node_step`）。

        为什么 i == 1 时把整份清单一次建出来：用户要看到"一共有多少个文件、
        现在轮到第几个"。只在轮到某帧时才加一行的话，永远看不出总量。

        `state` 取 wait / run / ok / skip / fail；`state == "end"` = 这一批
        跑完了 → 收成一行汇总（见 `_collapse_steps`）。
        """
        if state == "end":
            self._collapse_steps()
            return
        try:
            total = int(total or 0)
            idx = int(i) - 1
        except (TypeError, ValueError):
            return
        if total <= 0 or idx < 0 or idx >= total:
            return

        rebuild = (len(self._steps) != total)
        if rebuild:
            # 占位名用序号，真名字由第一条进度带过来（引擎只传文件名）
            self._steps = [["#%d" % (k + 1), 0.0, "wait"] for k in range(total)]
        row = self._steps[idx]
        if label:
            row[0] = self._short_step_name(str(label), idx)
        try:
            row[1] = max(0.0, min(1.0, float(frac)))
        except (TypeError, ValueError):
            row[1] = 0.0
        row[2] = str(state or "run")

        if rebuild:
            # 行数变了 → 节点总高跟着变，必须重排（否则框不变、清单画到框外）
            self._relayout()
        else:
            self.update()

    def _collapse_steps(self):
        """整批跑完 → 清单收成一行汇总（用户口径：跑完别占地方）。"""
        n = len(self._steps)
        if n <= 1:
            return
        ok = sum(1 for s in self._steps if s[2] == "ok")
        bad = sum(1 for s in self._steps if s[2] in ("fail", "skip"))
        if bad:
            text = "%d/%d 帧完成，%d 帧没成" % (ok, n, bad)
            frac, st = ok / float(n), "fail"
        else:
            text = "%d 帧已全部完成" % n
            frac, st = 1.0, "end"
        self._steps = [[text, frac, st]]
        self._relayout()

    @staticmethod
    def _short_step_name(label, idx):
        """把文件名压成 50px 内能读懂的短名。

        素材名长这样：`stack_g1_GATA_2067948245320365184_568f_LP_...fits`，
        整串放进 50px 只会剩一个省略号。规则按优先级：
            1. 名字里有 `_g<数字>_` → `g13`（本程序自己的分组编号，最认得出来）；
            2. 否则取文件名主干前 6 个字符；
            3. 都没有 → `#序号`。
        """
        text = str(label or "")
        m = re.search(r"_g(\d+)_", text, re.I)
        if m:
            return "g" + m.group(1)
        base = os.path.splitext(os.path.basename(text))[0]
        return base[:6] or ("#%d" % (idx + 1))

    def _action_height(self):
        """执行按钮区高度 —— **恒为 0**（v0.9.34 撤掉节点上的执行按钮）。

        保留这个方法而不是删掉：`body_height()` / `_section_y()` 都在调用它，
        恒返回 0 就是"这一段不存在"，改动面最小、也不会漏掉某处导致算高。
        """
        return 0.0

    def _port_labels_drawn(self):
        """两侧端口里，有没有哪一个是要画文字的。"""
        for p in list(self.inputs) + list(self.outputs):
            if getattr(p, "show_label", True):
                return True
        return False

    def _tight(self):
        """参数区是否**真的**紧贴标题（v0.9.4）。

        三个条件同时成立才算：
            1. 这个节点声明了 `params_tight`；
            2. 真的有参数（没参数就没有"参数区"，谈不上紧贴）；
            3. 两侧端口**都不画文字**（只要有一个画字，端口行那 24px 就是
               它的位置，参数区必须让开，否则参数会压着端口名字）。

        第 3 条是**安全阀**：`NodeSpec.params_tight` 是给「加载 FITS」这类
        "端口全不带字"的节点用的；万一以后有人在带文字的节点上误开了它，
        这里也不会把版面画坏（最多是"开了但没生效"）。
        判定结果只取决于节点自身，不额外缓存 —— 端口表是构造后不变的。
        """
        return (self._params_tight and self._params_height() > 0
                and not self._port_labels_drawn())

    def body_height(self):
        """标题栏以下的全部高度（端口 + 参数 + 缩略图 + 按钮 + 留白）。

        折叠态：端口/参数/缩略图/按钮全部收起，主体高度为 0，节点只剩标题栏。

        为什么这里要 `ports_h = 0`：`_tight()` 的节点参数区顶到了标题下沿，
        端口行**没有占纵向位置**。如果还照旧把 `_ports_height()` 加进去，
        节点框会比里面的控件高出 24px —— 框底和控件之间挂一条空白，
        而且 `boundingRect()` 也跟着虚高（选中框、拖拽命中都会偏）。
        """
        if self._collapsed:
            return 0.0
        h = 0.0 if self._tight() else self._ports_height()
        if h > 0:
            h += PAD_Y
        ph = self._params_height()
        if ph > 0:
            h += ph + PAD_Y
        h += self._result_height()
        h += self._steps_height()
        h += self._thumb_height()
        h += self._action_height()
        return h

    def total_height(self):
        """节点总高（标题栏 + 主体）。"""
        return TITLE_H + self.body_height()

    def boundingRect(self):
        # 折叠态宽度自适应（见 `_node_width()`）；展开态默认 NODE_W，
        # 只有预览类节点会用它自己的 `_node_w`（v0.9.33）。
        return QRectF(0.0, 0.0, self._node_width(), self.total_height())

    def shape(self):
        """命中区域：圆角矩形（比外接矩形贴合外观，连线不会误点到节点）。"""
        path = QPainterPath()
        path.addRoundedRect(self.boundingRect(), CORNER_R, CORNER_R)
        return path

    def _port_pos(self, port):
        """算某个端口圆心在本节点局部坐标里的位置。

        左进右出：输入贴左边缘、输出贴右边缘。

        展开态：纵向从标题栏下方开始，按 index × 24 依次往下。
        折叠态：节点只剩标题栏（高 32），端口必须**留在标题栏的中线上**——
        否则端口会浮在收起来的节点外面，连线也跟着连到"空气"里。
        （阶段二只画节点时看不出来，阶段四有了连线才暴露。）
        折叠态右侧还要**躲开右上角的状态灯**（v0.9.7）：横向位置由
        `_collapsed_port_x()` 统一算（与绘制共用同一份几何）。
        """
        if self._collapsed:
            # 折叠态：端口挤在标题栏中线上。多端口时左右错开一点，
            # 免得同侧好几个圆点完全重叠看不出数量（净距 4px，仍在 32px 内）。
            rows = max(1, self._ports_rows())
            span = min(COLLAPSED_PORT_GAP * (rows - 1), TITLE_H - 10.0)
            y0 = TITLE_H / 2.0 - span / 2.0
            y = y0 + port.index * COLLAPSED_PORT_GAP
            x = self._collapsed_port_x(port)
            return QPointF(x, y)
        y = TITLE_H + PORT_ROW_H / 2.0 + port.index * PORT_ROW_H
        if port.side == SIDE_INPUT:
            x = PORT_EDGE_GAP
        else:
            x = self._node_width() - PORT_EDGE_GAP
        return QPointF(x, y)

    def _relayout(self):
        """端口位置重算（折叠 / 端口变动后调用），并同步内嵌控件。"""
        self.prepareGeometryChange()
        for p in self.inputs + self.outputs:
            p.setPos(self._port_pos(p))
        self._sync_widgets()
        self.update()

    # ---------------- 内嵌控件（阶段五/六）---------------- #
    def _section_y(self):
        """算出主体各段的纵向起点（与 paint() 共用，必须口径一致）。

        返回 (params_top, result_top, steps_top, thumb_top, action_top)：
        某段高度为 0 时，其 top 为 None。

        参数区起点分两种（`_tight()` 决定，与 `body_height()` 同一口径）：
            普通节点：标题 + 端口行 24 + 留白 8  —— 端口行要给端口**名字**让位；
            紧贴节点：标题 + 0（`_tight()` 为真）—— 端口不带字，没必要等它。
        """
        y = TITLE_H
        if not self._tight():
            ports_h = self._ports_height()
            if ports_h > 0:
                y += ports_h + PAD_Y
        params_top = y if self._params_height() > 0 else None
        y += self._params_height()
        if params_top is not None:
            y += PAD_Y
        # 「解析结果」只读行夹在参数区与缩略图之间（v0.9.24）
        result_top = y if self._result_shown() else None
        if result_top is not None:
            y += self._result_height()
        # 「逐帧进度」清单夹在结果行与缩略图之间（v0.9.51）
        steps_top = y if self._steps_height() > 0 else None
        if steps_top is not None:
            y += self._steps_height()
        thumb_top = y if self._thumb_height() > 0 else None
        if thumb_top is not None:
            # ⚠️ 必须加 `_thumb_height()`（= 预览格实际高度 + 留白），
            # 不能写死 `THUMB_H` —— 预览节点按图片长宽比定高（竖构图远高于
            # 140），写死会让下面的「执行」按钮算到图**中间**去（v0.9.34 修）。
            y += self._thumb_height()
        action_top = y if self._action_height() > 0 else None
        return params_top, result_top, steps_top, thumb_top, action_top

    def _sync_widgets(self):
        """按当前状态创建 / 摆放 / 销毁内嵌控件。

        **创建时机**：只有"展开态 + 需要显示"时才建真控件；折叠时销毁。
        为什么这么做：QGraphicsProxyWidget 嵌真 QWidget 的开销主要在
        StyleSheet 解析与事件分发。画布上几十个节点若全部常驻真控件，
        拖动会明显掉帧。用户折叠起来的节点本来也看不见控件，销毁是对的。

        为什么不用"创建一次、靠 setVisible 开关"：隐藏的 proxy 仍然会参与
        布局与事件分发，且会持续持有 Qt 对象（内存）。本项目已有前车之鉴——
        隐藏件没有几何、量出来是假值。
        """
        if self.scene() is None:
            return          # 还没加进场景，没法造 proxy（proxy 要能拿到 scene）

        need_params = (not self._collapsed) and bool(self._param_specs)
        need_preview = (not self._collapsed) and (self._thumb_pixmap is not None)

        params_top, result_top, steps_top, thumb_top, action_top = self._section_y()

        # ---- 参数控件 ----
        if need_params and self._param_panel is None:
            self._create_param_panel()
        elif not need_params and self._param_panel is not None:
            self._destroy_widget("_param_panel", "_proxy")

        # ---- 缩略图 + 执行按钮 ----
        if need_preview and self._preview is None:
            self._create_preview()
        elif not need_preview and self._preview is not None:
            self._destroy_widget("_preview", "_proxy2")

        # ---- 摆位置 ----
        if self._proxy is not None and params_top is not None:
            self._proxy.setPos(PAD_X, params_top)
            self._proxy.resize(self._node_width() - PAD_X * 2,
                               self._params_height())
        if self._proxy2 is not None and thumb_top is not None:
            self._proxy2.setPos(PAD_X, thumb_top)
            self._proxy2.resize(self._node_width() - PAD_X * 2,
                                self._thumb_body_h())

    def _destroy_widget(self, widget_attr, proxy_attr):
        """销毁一个内嵌控件及其代理。"""
        proxy = getattr(self, proxy_attr, None)
        if proxy is not None:
            proxy.setWidget(None)       # 先解绑，避免 proxy 析构时连带删控件
            if proxy.scene() is not None:
                proxy.scene().removeItem(proxy)
            setattr(self, proxy_attr, None)
        w = getattr(self, widget_attr, None)
        if w is not None:
            w.setParent(None)
            w.deleteLater()
            setattr(self, widget_attr, None)

    def _create_param_panel(self):
        """造参数控件集并挂上代理。"""
        from PySide6.QtWidgets import QGraphicsProxyWidget
        from ..widgets.param_widgets import ParamPanel
        panel = ParamPanel(self._param_specs, dict(self._param_values))
        panel.value_changed.connect(self._on_param_changed)
        # 控件显隐变化（如预览行出现/收起）会改变参数区高度 → 节点要跟着长/缩
        panel.layout_changed.connect(self._on_panel_layout_changed)
        self._param_panel = panel
        proxy = QGraphicsProxyWidget(self)
        proxy.setWidget(panel)
        proxy.setZValue(1.5)        # 在节点底之上、端口之下
        self._proxy = proxy
        # 面板刚建好 → 把上游素材名填进灰色提示（v0.9.22）
        self._sync_param_hints()

    def _create_preview(self):
        """造缩略图控件并挂上代理。"""
        from PySide6.QtWidgets import QGraphicsProxyWidget
        from ..widgets.image_preview import ImagePreview
        pv = ImagePreview()
        pv.set_caption("已拉伸" if self._thumb_pixmap is not None else "")
        # 预览节点交上来的是**已经按参数拉过**的 8bit 图，再拉一次会把
        # 黑点/高光点二次搬移，看到的就不是滑杆上的那个口径了。
        pv.set_pixmap(self._thumb_pixmap,
                      auto_stretch=(self._preview_raw is None))
        self._preview = pv
        proxy = QGraphicsProxyWidget(self)
        proxy.setWidget(pv)
        proxy.setZValue(1.5)
        self._proxy2 = proxy

    def _on_param_changed(self, name, value):
        """参数被用户改动 → 存进节点对象（用户要求"保存到节点对象"）。

        界面只负责"告诉我值变了"，**值的合法性 / 存哪儿由节点决定**，
        这样将来存盘（workflow_serializer）只读 `self._param_values` 即可。
        """
        self._param_values[name] = value
        self.param_changed.emit(self, name, value)
        if name in self._port_modes:
            self._sync_port_modes()
        # 预览节点：任意参数变了就按新值重画（三个拉伸滑杆 / 将来加什么都覆盖）
        if self._preview_raw is not None:
            self._render_preview()

    def _sync_port_modes(self):
        """按"模式"类参数把当前用不到的输入口变灰（v0.9.32）。

        为什么要有这个：一个节点管三种合成模式，输入口数是三者的**最大值**
        （HOO 只要 2 个、RGB 只要 3 个、HaRGB 要 5 个）。口全部固定摆着，
        用户看不出"这个模式里哪几路根本没用"，就容易以为连上就算参与计算。
        灰化只是把这件事**摆到明面上**：圆点压暗、端口名变暗。

        注意两条边界：
        1. **不动端口表、不动连线**。端口序号是连线的锚点（引擎的边记的是
           "第几个输入口"），删/加口会让已连的线错位到别的口上。
        2. 灰化的口**仍然可连**。先接线后切模式是正常操作，禁止连接反而更烦人。
        """
        if not self._port_modes:
            return
        for pname, table in self._port_modes.items():
            used = table.get(self._param_values.get(pname))
            if used is None:
                continue                      # 参数值不在表里 → 保持现状
            keep = set(used)
            for p in self.inputs:
                p.inactive = p.index not in keep
            self.update()
            return                            # 目前只支持一个驱动参数

    def _on_panel_layout_changed(self):
        """参数区里的控件显隐变了 → 节点框重算高度并重新摆放。

        典型场景（v0.9.5）：「导入素材」的**首帧预览行**出现/收起。
        它占 138px，出现时节点要变高、收起时要变矮。不重算的话：
            收起后 → 节点底下空出一整行（用户报的现象）；
            出现后 → 预览被节点下边框裁掉一截。
        """
        self.prepareGeometryChange()
        self._sync_widgets()
        self.update()


    # ---------------- 折叠 ---------------- #
    def is_collapsed(self):
        return self._collapsed

    def set_collapsed(self, on):
        on = bool(on)
        if on == self._collapsed:
            return
        self.prepareGeometryChange()
        self._collapsed = on
        self._relayout()
        # 折叠会让端口位置变化（端口本身被"收进去"），挂在端口上的连线要跟上
        self._refresh_attached_connections()
        # 折叠态只显示"已连线"的端口，展开态全部恢复 —— 照 ComfyUI（litegraph）
        self.refresh_port_visibility()
        self.update()

    def refresh_port_visibility(self):
        """按当前折叠状态刷新每个端口的显隐。

        口径（照 ComfyUI litegraph 的折叠绘制）：
            展开态：所有端口都显示（跟以前一样）；
            折叠态：**只显示"挂在线上的"端口**，没连线的直接不画。

        为什么折叠时要藏：折叠后节点只剩一条标题栏、端口全挤在中线上，此时
        把没连线的端口也画出来，就是一堆看不出用途的空圆点。ComfyUI 折叠时
        只保留"这条边真的有线"的槽 —— 有线的还在、没线的不显示。

        ⚠️ 隐藏的端口收不到鼠标事件，所以**折叠态没法从空端口拉新线**，要加新
        连线得先展开。这与 ComfyUI 一致（它折叠时也不能拉线）。
        """
        sc = self.scene()
        for p in self.ports():
            if not self._collapsed:
                p.setVisible(True)
            else:
                linked = bool(sc is not None and sc.connections_of(p))
                p.setVisible(linked)

    def upstream_frame_names(self):
        """顺着输入口找出"上游喂过来的那一批帧"，返回**文件名列表**（v0.9.46）。

        用途：「亮度匹配」的「参考帧」下拉，要在**搭流程的时候**就能看到
        帧文件名，而不是等跑完一轮才知道有哪些帧。

        取法：沿每个输入口找上游节点 → 读它的参数值 → 逐行挑"像素材路径"的
        行（`导入素材` 那种参数就是把路径按换行拼起来的）。名字去重保序，
        同一个文件被两路接进来只出现一次。

        ⚠️ **只是界面提示**：运行时一律以 `ctx.extra["frames"]` 里的真实帧
        清单为准（`BrightnessMatchNode.pick_reference`）。上游不是加载类节点、
        链路更深、或者路径还没选的时候，这里可能拿到空的 —— 那也没关系，
        下拉先空着，跑起来节点会自己用第 1 帧并在日志里点名。
        这里**绝不抛异常**。
        """
        sc = self.scene()
        fn = getattr(sc, "connections_of", None)
        if not callable(fn):
            return []
        names = []
        seen = set()
        for port in self.inputs:
            for conn in fn(port) or ():
                src_item = conn.src_port.parentItem()
                if src_item is None or src_item is self:
                    continue
                params = getattr(src_item, "params", None)
                if not callable(params):
                    continue
                for value in (params() or {}).values():
                    for line in str(value or "").splitlines():
                        p = line.strip()
                        if not p:
                            continue
                        low = p.lower()
                        if not (low.endswith(_SOURCE_EXTS)
                                or "/" in p or "\\" in p):
                            continue
                        base = os.path.basename(p.replace("\\", "/"))
                        if base and base not in seen:
                            seen.add(base)
                            names.append(base)
        return names

    def upstream_source_name(self):
        """顺着"输入口连着的上游节点"找出**源素材名主干**（v0.9.22）。

        用途：给「保存文件名」这种参数的灰色提示填上真实素材名
        （用户口径：框里光一个 `out_` 太奇怪，要把素材名接在后面显示）。
        做法：沿每个输入口找上游节点 → 读它的参数值 → 挑第一个"像素材路径"的
        （见 `_looks_like_source`）→ 取文件名主干。找不到返回空串。

        ⚠️ **只是界面提示**：场景没挂、上游不是加载类节点、链路更深（加载→对齐
        →保存）时都可能取不到 —— 那也没关系，调用方会退化成「原素材名」四个字。
        这里**绝不抛异常**（`getattr` + 判空，缺了就返回空串）。
        """
        sc = self.scene()
        fn = getattr(sc, "connections_of", None)
        if not callable(fn):
            return ""
        for port in self.inputs:
            for conn in fn(port) or ():
                src_item = conn.src_port.parentItem()
                if src_item is None or src_item is self:
                    continue
                params = getattr(src_item, "params", None)
                if not callable(params):
                    continue
                for value in (params() or {}).values():
                    hit = _looks_like_source(value)
                    if hit:
                        return os.path.splitext(os.path.basename(hit))[0]
        return ""

    def _sync_param_hints(self):
        """把上游素材名填进参数提示（`{src}` 占位，v0.9.22）。

        面板不在（折叠态 / 还没建）时什么都不做 —— 下次建面板会再调一次。
        取不到上游源名 → 用「原素材名」四个字兜底，保证提示**永远不是半截**
        （`out_` 光秃秃看着奇怪，正是用户提出的问题）。
        """
        panel = self._param_panel
        if panel is None:
            return
        from ..widgets.param_widgets import LABEL_W, ROW_GAP
        # 输入框的实际可用宽度：节点内宽 - 标签列 - 行间距。
        # 为什么不靠控件自己的 `width()`：proxy 里的控件**显示前不派发
        # `resizeEvent`**（实测），那时算出来的是假宽度 → 该省略的没省略。
        avail = self._node_width() - PAD_X * 2 - LABEL_W - ROW_GAP
        src = self.upstream_source_name() or "原素材名"
        for spec in self._param_specs:
            ph = getattr(spec, "placeholder", "") or ""
            if "{src}" in ph:
                panel.set_hint(spec.name, ph.replace("{src}", src), avail)
        # 选项要按上游现填的下拉（v0.9.46）：连线一变就得重刷，所以挂在
        # 这里 —— 场景侧本来就在连线增删后调 `_sync_param_hints()`
        self._sync_frame_choices()

    def _sync_frame_choices(self):
        """按上游帧文件名填"动态下拉"的选项（v0.9.46）。

        由 `ParamSpec.choices_from == "frames"` 驱动，目前只有「亮度匹配」的
        「参考帧」用它。面板不在（折叠态 / 还没建）时什么都不做 —— 下次建
        面板会再调一次。

        值怎么保住：`ParamPanel.set_choices()` 会尽量保住当前选中项，所以
        用户选了第 3 帧、之后又给上游补了几张图，选择不会被重置成第一项。
        """
        panel = self._param_panel
        if panel is None:
            return
        names = self.upstream_frame_names()
        for spec in self._param_specs:
            if str(getattr(spec, "choices_from", "") or "") == "frames":
                panel.set_choices(spec.name, names)

    def toggle_collapsed(self):
        self.set_collapsed(not self._collapsed)

    def _collapse_dot_center(self):
        """折叠圆点的圆心（节点局部坐标）—— 绘制与命中区**共用这一处**。

        水平位置 = 标题栏高的一半（`TITLE_H * 0.5` = 16），照 ComfyUI（litegraph）
        的排法：它把标题小圆点画在 `title_height * 0.5`，而端口圆点画在节点
        **边缘上**（`getConnectionPos()` 折叠态取 `pos[0]` / `pos[0] + w`），
        两者因此天然隔开，不会挤在一起。

        ⚠️ v0.9.12 前这里是 `PAD_X * 0.5 + COLLAPSE_DOT_R`（= 11），离左边缘
        太近；而端口圆心那时又缩在边缘内 4px —— 两边一凑，收拢态下两个圆点
        横向叠了约 4px（圆心 4 与 11、半径都是 5）。v0.9.13 同时改这里与
        `PORT_EDGE_GAP`（4 → 0），合起来就是 ComfyUI 的排法。
        """
        c = TITLE_H * 0.5
        return QPointF(c, c)

    def _collapse_dot_rect(self):
        """折叠圆点的命中方框（放宽到 16px 见方，好点）。"""
        c = self._collapse_dot_center()
        return QRectF(c.x() - 8.0, c.y() - 8.0, 16.0, 16.0)

    # ---------------- 状态灯几何（绘制与端口避让共用，唯一出处）---------- #
    def _collapsed_pill_right(self):
        """收拢态下状态灯的右缘 x 坐标。

        收拢后节点只剩标题栏，右侧挤着"状态灯 + 输出端口"两样东西，
        用户（v0.9.9）要求把**状态灯放到输出端口的左边**，顺序变成：

            [+折叠圆点]  标题 ...... [▮状态灯] [○输出端口]

        所以状态灯右缘 = 输出端口圆点**左缘** 再让开 `STATUS_PILL_CLEAR`。
        端口左缘 = 端口圆心 - (半径 + 描边) —— 描边占位要算进去，不然灯会压到
        圆点外圈那圈描边上（`PORT_RADIUS + PORT_RING`）。
        """
        # 收拢态宽度自适应（`_collapsed_width()`）：灯跟着**新的右缘**一起左移。
        port_center = self._collapsed_width() - PORT_EDGE_GAP
        port_left = port_center - (PORT_RADIUS + PORT_RING)
        return port_left - STATUS_PILL_CLEAR

    def _status_pill_rect(self):
        """状态灯（竖长胶囊）的矩形（节点局部坐标）。

        绘制与"收拢态端口该躲到哪"都用它，保证两边口径一致——
        分两处各算一遍，改了宽度忘了同步就会又撞上。

        水平位置分两种：
            展开态：贴右边缘（右上角），与 v0.9.7 一样；
            收拢态：挪到输出端口左边（见 `_collapsed_pill_right()`，v0.9.9）。
        """
        if self._collapsed:
            right = self._collapsed_pill_right()
        else:
            right = self._node_width() - STATUS_PILL_GAP
        top = (TITLE_H - STATUS_PILL_H) / 2.0
        return QRectF(right - STATUS_PILL_W, top, STATUS_PILL_W, STATUS_PILL_H)

    def _paint_status_pill(self, painter):
        """画右上角的状态灯：竖长方形 + 倒圆角（v0.9.7 用户口径）。

        颜色唯一来自 `STATUS_COLORS[self._status]`；形状从旧的 `drawEllipse`
        换成 `drawRoundedRect`，半径取 `STATUS_PILL_R`（= 宽的一半，
        两端因此是完整的半圆，也就是一粒"胶囊"）。
        """
        r = self._status_pill_rect()
        painter.setPen(Qt.NoPen)
        painter.setBrush(QBrush(STATUS_COLORS[self._status]))
        painter.drawRoundedRect(r, STATUS_PILL_R, STATUS_PILL_R)

    def _collapsed_port_x(self, port):
        """收拢态下端口圆心该放在哪条竖线上。

        收拢后节点只剩标题栏（32px），输入口贴左、输出口贴右 —— 两侧都
        照旧贴边，**不再内缩**。

        v0.9.7 曾让输出口往里缩，是因为当时状态灯贴在**最右**、会跟端口撞
        （实测横向重叠 209~214）。v0.9.9 起状态灯挪到**输出端口左边**，
        端口回到最右贴边，两者不再抢位置。

        v0.9.13：`PORT_EDGE_GAP` 由 4 改成 0 —— 圆心**正好落在边缘线上**，
        圆的一半露在节点外（照 ComfyUI）。这同时解决了收拢态下：输入口圆点
        与左上角折叠圆点横向叠 4px 的问题（见 `_collapse_dot_center()`）。
        """
        if port.side == SIDE_INPUT:
            return PORT_EDGE_GAP
        # 折叠态宽度自适应（`_collapsed_width()`），输出端口贴着**新的右缘**。
        return self._collapsed_width() - PORT_EDGE_GAP

    # ---------------- 状态 ---------------- #
    def set_status(self, status):
        """设置状态灯（idle / ready / running / done / error）。"""
        if status not in STATUS_COLORS:
            status = "idle"
        if status == self._status:
            return
        self._status = status
        self.update()

    def status(self):
        return self._status

    def set_thumbnail(self, pixmap, height=None):
        """设置缩略图（传 QPixmap 或 None）。展开态才显示。

        有没有图会改变节点高度（缩略图 / 执行按钮两段的高度），
        所以这里必须走 `_relayout()`，不能只 `update()`。

        Args:
            height: 预览格高度（v0.9.33）。None / 0 = 用默认 `THUMB_H`。
                预览节点按图片长宽比和节点宽度算一个更高的值。
        """
        self.prepareGeometryChange()
        self._thumb_pixmap = pixmap
        self._thumb_h = float(height) if height else 0.0
        self._relayout()

    def thumbnail(self):
        return self._thumb_pixmap

    # ---------------- 预览节点的图（v0.9.33） ---------------- #
    def set_preview_data(self, arr):
        """接收上游产物**降采样后的原始数值**并画出来（只给「预览图像」用）。

        为什么不是直接收一张 8bit 图：拉伸参数是节点上的滑杆，改一下就该
        立刻看到效果。所以这里存的是 0~1 的 float 小数组（长边约 1000px），
        拉伸在**主线程**按当前参数现算（13 万像素，几十毫秒），既不重读文件
        也不重跑上游。
        """
        self._preview_raw = arr
        self._render_preview()

    def has_preview_data(self):
        return self._preview_raw is not None

    def _render_preview(self):
        """按节点上的三个拉伸参数把原始小数组画成预览图。

        黑白/彩色由数组维度决定（灰度 2 维、彩色 3 维），不需要用户选：
        `qimage_from_array` 会按维数给 QImage 不同的像素格式。
        高度按"节点内容宽度 × 图的长宽比"算，所以拖宽节点时图会跟着变大、
        高度自动跟上（封顶 `PREVIEW_MAX_H`，竖构图不至于长到屏幕外）。
        """
        arr = self._preview_raw
        if arr is None:
            return
        from PySide6.QtGui import QPixmap
        from ..widgets.image_preview import qimage_from_array, stretch_with

        u8 = stretch_with(arr,
                          self._param_values.get("黑点 σ"),
                          self._param_values.get("高光裁剪"),
                          self._param_values.get("拉伸强度"))
        h, w = u8.shape[0], u8.shape[1]
        content_w = max(60.0, self._node_width() - PAD_X * 2)
        body_h = min(PREVIEW_MAX_H, max(60.0, content_w * h / float(max(1, w))))
        pm = QPixmap.fromImage(qimage_from_array(u8))
        self.set_thumbnail(pm, height=body_h)
        # ⚠️ 关键一步（v0.9.34 修）：`set_thumbnail()` 只更新节点自己记的那张
        # pixmap 与高度，**不会**把新图塞回已经建好的 `ImagePreview` 控件 ——
        # 控件只在 `_create_preview()` 里设过一次图。于是"第一次能显示、之后
        # 拖滑杆数值变了图不变"。这里必须显式把新图交回控件。
        if self._preview is not None:
            self._preview.set_pixmap(pm, auto_stretch=False)

    def params(self):
        """当前参数值（参数名 → 值）。

        返回值直接来自 `self._param_values`（用户改控件时已同步写入），
        **不读界面**——界面可能根本不存在（折叠态控件已销毁）。
        阶段七的 workflow_serializer / engine 直接调这个即可。
        """
        return dict(self._param_values)

    def param_specs(self):
        """参数声明列表（`ParamSpec` 对象）。"""
        return list(self._param_specs)

    def set_param(self, name, value):
        """外部设置某个参数值（会同步到已存在的控件）。"""
        if name not in self._param_values:
            return
        self._param_values[name] = value
        if self._param_panel is not None:
            self._param_panel.set_value(name, value)
        self.param_changed.emit(self, name, value)
        if name in self._port_modes:
            self._sync_port_modes()
        # 外部设值（存盘回放 / 自检 / 脚本）也要重画预览，否则"数值变了图没变"
        if self._preview_raw is not None:
            self._render_preview()

    # ---------------- 选中 ---------------- #
    def set_selected(self, on):
        """外部设置选中（供场景多选 / 框选统一入口用）。"""
        on = bool(on)
        if on == self._selected:
            return
        self._selected = on
        self.setSelected(on)
        self.update()

    def is_selected(self):
        return self._selected

    def itemChange(self, change, value):
        """Qt 回调：选中 / 位置 / 所属场景变化时同步内部状态。"""
        if change == QGraphicsItem.ItemSelectedHasChanged:
            self._selected = bool(value)
            self.update()
        elif change == QGraphicsItem.ItemPositionChange and self.is_snap_enabled():
            # 网格吸附：拖动 / setPos 统一在**这里**改落点（唯一出处）。
            # 用 ItemPositionChange（改之前）而不是 ItemPositionHasChanged（改之后）——
            # 后者只能事后补一次 setPos，会闪一下；前者直接给 Qt 一个"已经吸好的值"。
            # Alt 按住时临时忽略吸附（各绘图软件的通用习惯）。
            from PySide6.QtWidgets import QApplication
            mods = QApplication.keyboardModifiers()
            if not (mods & Qt.AltModifier):
                sc = self.scene()
                step = getattr(sc, "snap_step", None)
                st = step() if callable(step) else 0.0
                if st and st > 0:
                    p = value
                    value = QPointF(round(p.x() / st) * st,
                                    round(p.y() / st) * st)
        elif change == QGraphicsItem.ItemPositionHasChanged:
            # 节点被拖动 → 挂在它端口上的连线必须重算路径。
            # 为什么在这里而不是在节点的 mouseMoveEvent 里：`ItemSendsGeometryChanges`
            # 标志保证任何方式的位置变化（拖拽 / setPos / 动画）都会走到这里，
            # 只挂钩子一处，不会漏。
            self._refresh_attached_connections()
        elif change == QGraphicsItem.ItemSceneHasChanged:
            # 构造节点时它还没进场景，`_sync_widgets()` 会因拿不到 scene 直接返回
            # （QGraphicsProxyWidget 必须挂在场景里）。所以进场景这一刻要**再同步一次**，
            # 否则"加进画布的展开节点"永远没有参数控件。
            self._sync_widgets()
            # 进场景后才知道挂在自己端口上的连线 → 补一次端口显隐（折叠态用）
            self.refresh_port_visibility()
        return super().itemChange(change, value)

    def is_snap_enabled(self):
        """当前是否启用网格吸附。

        **唯一出处是场景的 `snap_enabled` 属性**（由画布右键菜单的勾选切换，
        v0.9.0）。这里只读、不改——开关只有一处，免得两个地方各存一份状态。
        """
        sc = self.scene()
        return bool(getattr(sc, "snap_enabled", False))

    def _refresh_attached_connections(self):
        """重算挂在本人所有端口上的连线（连带处理折叠时的端口位移）。"""
        sc = self.scene()
        if sc is None:
            return
        refresh = getattr(sc, "refresh_connections", None)
        if callable(refresh):
            refresh()

    # ---------------- 鼠标 ---------------- #
    def mousePressEvent(self, event):
        # 点左上角圆点 → 折叠 / 展开（命中优先于拖拽）
        if (event.button() == Qt.LeftButton
                and self._collapse_dot_rect().contains(event.pos())):
            self.toggle_collapsed()
            event.accept()
            return
        # 点右下角把手 → 进入"改宽度"状态（不改节点位置）
        if (event.button() == Qt.LeftButton and self._resizable
                and not self._collapsed
                and self._grip_rect().contains(event.pos())):
            self._resizing = True
            self.setSelected(True)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        """拖右下角：按指针 x 算新宽度（左边缘固定，向右长）。"""
        if self._resizing:
            self.set_node_width(event.pos().x() + PAD_X)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self._resizing:
            self._resizing = False
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def hoverMoveEvent(self, event):
        """悬停提示：折叠圆点给手型，右下角把手给斜向缩放光标。"""
        if self._collapse_dot_rect().contains(event.pos()):
            self.setCursor(Qt.PointingHandCursor)
        elif (self._resizable and not self._collapsed
                and self._grip_rect().contains(event.pos())):
            self.setCursor(Qt.SizeFDiagCursor)
        else:
            self.unsetCursor()
        super().hoverMoveEvent(event)

    # ---------------- 绘制 ---------------- #
    def paint(self, painter, option, widget=None):
        painter.setRenderHint(painter.RenderHint.Antialiasing, True)
        painter.setRenderHint(painter.RenderHint.TextAntialiasing, True)

        total_h = self.total_height()
        # 折叠态宽度自适应（`_node_width()`）：整块底、标题栏、分隔线都跟着缩。
        node_w = self._node_width()
        full = QRectF(0.0, 0.0, node_w, total_h)

        # ---- 节点底 + 边框 ----
        border = BORDER_SELECTED if self._selected else BORDER_NORMAL
        pen = QPen(border)
        pen.setWidthF(2.0 if self._selected else 1.0)
        pen.setCosmetic(False)
        painter.setPen(pen)
        painter.setBrush(QBrush(BG_SELECTED if self._selected else BG_NORMAL))
        painter.drawRoundedRect(full, CORNER_R, CORNER_R)

        # ---- 标题栏（下沿与主体用淡线分开，靠剪切保证圆角）----
        painter.save()
        clip = QPainterPath()
        clip.addRoundedRect(full, CORNER_R, CORNER_R)
        painter.setClipPath(clip)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QBrush(TITLE_BG_SEL if self._selected else TITLE_BG))
        painter.drawRect(QRectF(0.0, 0.0, node_w, TITLE_H))
        # 标题栏与主体之间的分隔线
        painter.setPen(QPen(QColor("#2a2a2a"), 1.0))
        painter.drawLine(QPointF(0.0, TITLE_H), QPointF(node_w, TITLE_H))
        painter.restore()

        # ---- 折叠圆点（左上角；折叠时画实心，展开时空心）----
        dot_c = self._collapse_dot_center()
        dp = QPen(QColor("#d0d0d0"))
        dp.setWidthF(1.6)
        dp.setCosmetic(True)
        painter.setPen(dp)
        if self._collapsed:
            painter.setBrush(QBrush(QColor("#d0d0d0")))
        else:
            painter.setBrush(Qt.NoBrush)
        painter.drawEllipse(dot_c, COLLAPSE_DOT_R, COLLAPSE_DOT_R)
        # 展开态在圆点里画一条横线（"减号"），折叠态画加号（用它表达展开）
        painter.setPen(QPen(QColor("#313131" if self._collapsed else "#d0d0d0"), 1.4))
        painter.drawLine(QPointF(dot_c.x() - 2.4, dot_c.y()),
                         QPointF(dot_c.x() + 2.4, dot_c.y()))
        if self._collapsed:
            painter.drawLine(QPointF(dot_c.x(), dot_c.y() - 2.4),
                             QPointF(dot_c.x(), dot_c.y() + 2.4))

        # ---- 标题文字 ----
        # 字体走 `_title_font()`（与"折叠态量标题宽度"共用一份）——
        # 否则算出的宽度和实际画的字宽对不上，折叠态会把标题裁掉一截。
        painter.setFont(self._title_font())
        painter.setPen(QPen(TEXT_COLOR))
        # 标题文字起点 = 标题栏高（= 32），照 ComfyUI 的 `title_height` 口径。
        # 折叠圆点圆心在 16、半径 5（外加 1.6 描边）→ 右缘约 21.8，仍留约 10px。
        text_x = TITLE_H
        # 给右侧的状态灯让位（v0.9.7：按胶囊宽算；v0.9.9：收拢态灯更靠左，
        # 让位边界跟着灯的实际左缘走，否则标题会写到灯上）。
        text_right = self._status_pill_rect().left() - 6.0
        text_w = text_right - text_x
        painter.drawText(QRectF(text_x, 0.0, text_w, TITLE_H),
                         Qt.AlignLeft | Qt.AlignVCenter, self.node_name)

        # ---- 状态灯（右上角，竖长胶囊）----
        # 形状是"竖长方形 + 倒圆角"（用户口径 v0.9.7）；颜色仍唯一来自
        # `STATUS_COLORS`（引擎侧注释也指着这里，改色只改那张表）。
        self._paint_status_pill(painter)

        if self._collapsed:
            return

        # ---- 端口文字（圆点由 PortItem 自己画）----
        # `p.show_label` 为 False 的端口只画圆点（「加载 FITS」的输出用它）。
        pf = QFont()
        pf.setPointSizeF(8.0)
        painter.setFont(pf)
        for p in self.inputs:
            if not getattr(p, "show_label", True):
                continue
            pos = self._port_pos(p)
            painter.setPen(QPen(TEXT_FAINT if getattr(p, "inactive", False)
                                else TEXT_DIM))
            painter.drawText(QRectF(pos.x() + PORT_LABEL_GAP,
                                    pos.y() - PORT_ROW_H / 2.0,
                                    PORT_LABEL_W, PORT_ROW_H),
                             Qt.AlignLeft | Qt.AlignVCenter, p.name)
        for p in self.outputs:
            if not getattr(p, "show_label", True):
                continue
            pos = self._port_pos(p)
            painter.setPen(QPen(TEXT_DIM))
            painter.drawText(QRectF(pos.x() - PORT_LABEL_GAP - PORT_LABEL_W,
                                    pos.y() - PORT_ROW_H / 2.0,
                                    PORT_LABEL_W, PORT_ROW_H),
                             Qt.AlignRight | Qt.AlignVCenter, p.name)

        # ---- 主体各段 y 起点 ----
        params_top, result_top, steps_top, thumb_top, action_top = self._section_y()

        # ---- 「解析结果」只读块（v0.9.24）----
        #
        # 它不是参数（不可编辑、不进存盘、不传给 siril），所以不走参数面板，
        # 直接画：左边一个「解析结果」标签（宽度与参数标签列同口径），右边
        # 逐行数值。数值**超宽就省略号**（长数字串不能顶破节点框）。
        if result_top is not None:
            from ..widgets.param_widgets import LABEL_W
            lines = self._result_lines()
            painter.setFont(pf)
            top = result_top
            for i, line in enumerate(lines):
                row = QRectF(PAD_X, top, self._node_width() - PAD_X * 2,
                             RESULT_ROW_H)
                # 标签只画在**第一行**左边，后面几行的数值与它左对齐
                if i == 0:
                    painter.setPen(QPen(TEXT_DIM))
                    painter.drawText(QRectF(row.left(), row.top(), LABEL_W,
                                            row.height()),
                                     Qt.AlignLeft | Qt.AlignVCenter,
                                     RESULT_LABEL)
                vx = row.left() + LABEL_W + RESULT_LABEL_GAP
                vw = max(0.0, row.right() - vx)
                painter.setPen(QPen(TEXT_COLOR))
                painter.drawText(QRectF(vx, row.top(), vw, row.height()),
                                 Qt.AlignLeft | Qt.AlignVCenter,
                                 QFontMetricsF(pf).elidedText(
                                     line, Qt.ElideRight, vw))
                top += RESULT_ROW_H + RESULT_LINE_GAP

        # ---- 逐帧进度清单（v0.9.51）----
        # 一个文件一行：左边短名、中间细进度条、右边百分比。
        # 全部**纯绘制**，不建控件 —— 一帧要刷十几次，proxy 控件的定位与
        # 事件分发扛不住这种频率；纯绘制还天然跟着节点缩放走。
        if steps_top is not None:
            self._paint_steps(painter, steps_top, pf)

        # ---- 参数区 / 缩略图区 / 执行按钮 ----
        # 这三段现在由**真 QWidget**（QGraphicsProxyWidget）占据，这里只画底框，
        # 不再画任何"假控件"（否则会和真控件叠影）。
        # 缩略图区画一个深色圆角底：控件还没建出来（或图还没生成）时也有个感观，
        # 控件建出来后正好盖在它上面。
        if thumb_top is not None:
            th = QRectF(PAD_X, thumb_top, self._node_width() - PAD_X * 2,
                        self._thumb_body_h())
            painter.setPen(QPen(THUMB_BORDER, 1.0))
            painter.setBrush(QBrush(THUMB_BG))
            painter.drawRoundedRect(th, 4.0, 4.0)
            if self._thumb_pixmap is None:
                # 还没有图（刚拖出来 / 还没跑）→ 说清楚在等什么
                painter.setPen(QPen(TEXT_FAINT))
                painter.setFont(pf)
                painter.drawText(th, Qt.AlignCenter, "运行后显示预览")

        # 参数区 / 执行区只留一条提示线，具体内容由真控件画。
        if params_top is not None and self._param_panel is None:
            hint = QRectF(PAD_X, params_top, self._node_width() - PAD_X * 2,
                          self._params_height())
            painter.setPen(QPen(TEXT_DIM))
            painter.setFont(pf)
            painter.drawText(hint, Qt.AlignCenter, "（参数控件未就绪）")

        # ---- 右下角拖拽把手 ----
        # 只有声明了 resizable 的节点（「预览图像」）才画，别的节点右下角
        # 什么都不出现，免得用户以为所有节点都能拖宽。
        if self._resizable and not self._collapsed:
            self._paint_grip(painter)

    def _paint_steps(self, painter, top, base_font):
        """画逐帧进度清单（v0.9.51）。

        一行三段：短名（50px）/ 进度条（吃掉剩余宽度）/ 百分比（30px）。
        196px 内宽下三段都能放得下，文件名靠 `_short_step_name` 压成 `g13`。

        Args:
            top: 清单第一行的 y（来自 `_section_y()`）。
            base_font: 节点的 8pt 基础字体，按段再缩字号（不新建字族，
                免得和节点其它文字看起来不是一套）。
        """
        n = len(self._steps)
        if n == 0:
            return
        left = PAD_X
        w = self._node_width() - PAD_X * 2
        bar_x = left + STEP_NAME_W
        bar_w = max(24.0, w - STEP_NAME_W - STEP_PCT_W)
        name_w = STEP_NAME_W - 5.0          # 给短名与进度条之间留净距

        name_font = QFont(base_font)
        name_font.setPointSizeF(STEP_NAME_PT)
        pct_font = QFont(base_font)
        pct_font.setPointSizeF(STEP_PCT_PT)
        name_met = QFontMetricsF(name_font)

        for k in range(n):
            label, frac, state = self._steps[k]
            y = top + k * STEP_ROW_H
            waiting = (state == "wait")

            # ---- 汇总行（跑完收起后的唯一一行）----
            # 这一行不是"某一帧"，是一条结论（「28 帧全部完成」），所以让它
            # 吃满整宽、不画进度条和百分比 —— 塞进 50px 的短名位只会剩下
            # 「28 帧已…」，信息全丢（实测就是这么显示的第一版）。
            if n == 1 and state in ("end", "fail"):
                painter.setFont(name_font)
                painter.setPen(QPen(STEP_FILL["end"] if state == "end"
                                    else STEP_FILL["fail"]))
                painter.drawText(QRectF(left, y, w, STEP_ROW_H),
                                 Qt.AlignLeft | Qt.AlignVCenter,
                                 name_met.elidedText(str(label), Qt.ElideRight, w))
                continue

            # ---- 左：短名 ----
            painter.setFont(name_font)
            painter.setPen(QPen(TEXT_FAINT if waiting else STEP_TEXT))
            painter.drawText(QRectF(left, y, name_w, STEP_ROW_H),
                             Qt.AlignLeft | Qt.AlignVCenter,
                             name_met.elidedText(str(label), Qt.ElideRight,
                                                 name_w))

            # ---- 中：细进度条（空槽 + 填充）----
            by = y + (STEP_ROW_H - STEP_BAR_H) / 2.0
            bar = QRectF(bar_x, by, bar_w, STEP_BAR_H)
            painter.setPen(QPen(STEP_BAR_BORDER, 0.8))
            painter.setBrush(QBrush(STEP_BAR_BG))
            painter.drawRoundedRect(bar, 2.5, 2.5)

            fw = bar_w * max(0.0, min(1.0, float(frac)))
            if fw > 0.6 and not waiting:
                painter.setPen(Qt.NoPen)
                painter.setBrush(QBrush(STEP_FILL.get(state, STEP_FILL["run"])))
                # 圆角半径不能超过填充宽度的一半，否则短条会画成畸形
                painter.drawRoundedRect(QRectF(bar_x, by, fw, STEP_BAR_H),
                                        min(2.5, fw / 2.0), min(2.5, fw / 2.0))

            # ---- 右：百分比 ----
            painter.setFont(pct_font)
            painter.setPen(QPen(TEXT_FAINT if waiting else STEP_TEXT))
            txt = "—" if waiting else "%d%%" % int(round(frac * 100))
            painter.drawText(QRectF(bar.right() + 3.0, y,
                                    STEP_PCT_W - 3.0, STEP_ROW_H),
                             Qt.AlignRight | Qt.AlignVCenter, txt)

    def _grip_rect(self):
        """右下角拖拽热区的矩形（节点本地坐标）。"""
        return QRectF(self._node_width() - GRIP_SIZE + 4.0,
                      self.total_height() - GRIP_SIZE + 4.0,
                      GRIP_SIZE, GRIP_SIZE)

    def _paint_grip(self, painter):
        """画三条斜线当把手（∟ 形状的通用提示，不依赖字体）。"""
        painter.setRenderHint(painter.RenderHint.Antialiasing, False)
        # ⚠️ `QGraphicsItem` 上叫 `isUnderMouse()`，**没有** `underMouse()`
        # （那个是 QWidget 的）。v0.9.33 写错过：每画一次就抛一次
        # AttributeError，Qt 只是打进 stderr，画面照旧，所以肉眼看不出来。
        pen = QPen(TEXT_DIM if self.isUnderMouse() else TEXT_FAINT)
        pen.setWidthF(1.0)
        pen.setCosmetic(True)
        painter.setPen(pen)
        x1 = self._node_width() - PAD_X
        y1 = self.total_height() - PAD_X
        for i in range(3):
            off = i * 3.5
            painter.drawLine(QPointF(x1 - 9.0 + off, y1),
                             QPointF(x1, y1 - 9.0 + off))

    # ---------------- 供阶段三/四使用 ---------------- #
    def output_port(self, index=0):
        """取某个输出端口（阶段三连线的起点）。越界返回 None。"""
        if 0 <= index < len(self.outputs):
            return self.outputs[index]
        return None

    def input_port(self, index=0):
        """取某个输入端口（阶段三连线的终点）。越界返回 None。"""
        if 0 <= index < len(self.inputs):
            return self.inputs[index]
        return None

    def ports(self):
        """全部端口（先输入后输出）。"""
        return list(self.inputs) + list(self.outputs)
