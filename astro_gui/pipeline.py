# -*- coding: utf-8 -*-
"""astro_gui.pipeline —— 流水线卡片（PipelineCard）。

（自原单文件 `astro_filter_gui_qt.py` 拆分而来；对外接口由包 `__init__` 再导出。）
"""
from i18n import t  # i18n
from PySide6.QtCore import QPoint, QPointF, QRectF, QTimer, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPen
from PySide6.QtWidgets import (QGraphicsDropShadowEffect, QHBoxLayout, QVBoxLayout,
                               QWidget)
from qfluentwidgets import (BodyLabel, CaptionLabel, FluentIcon, ProgressBar,
                            StrongBodyLabel, ToolTipFilter, ToolTipPosition)
from qt_ui_kit import Lbl, TTBtn

import time
import traceback

import ui_metrics as M


class PipelineCard(QWidget):
    """自动处理进度浮层卡片：项目队列 + 三节点状态 + 手动执行状态（v3.0.24）。

    背景：v3.0.16～v3.0.22 的一键执行是「页面驱动」——自动填筛选页、跳页、
    完成后静默填堆栈页再跳页。v3.0.24 改为独立后台执行器（pipeline_runner），
    页面不再被占用，进度由本卡片集中呈现：
      · 运行中项目：名称 + ●筛选识别 ●对齐 ●叠加输出 三节点 + 进度条 + 最近消息
      · 排队列表：后续项目 + 各自的「取消」按钮；运行中的项目可「停止」
    v3.0.78 起**不再**呈现手动执行状态 —— 此前手动筛选 / 手动堆栈的一行状态也混进
    这张卡，既把「正在处理 / 已完成」的项目信息顶掉，又与卡片自身的自动进度互相
    干扰。手动执行的状态留在筛选 / 堆栈页各自的状态栏上。

    定位：作为 MainWindow 的子控件绝对定位在左下角，随窗口 resize 重排
    （见 MainWindow.resizeEvent）。配色遵循 v3.0.21 教训：写死深色，不碰
    qfluentwidgets 托管控件的 setStyleSheet；节点圆点用自绘 NodeStrip。

    v3.0.72（用户反馈两条）：

    ① **位置可以拖了**。原来位置写死左下角、`reposition()` 每次把它拽回去，
       挡住内容时只能关掉。现在按住卡片空白处（标题行 / 摘要行都算空白处，已让
       这两处的标签鼠标穿透）即可拖动；拖过之后记住位置（`_user_pos`），窗口
       resize 时按新位置重算并**夹在窗口内**，不会被拖丢。拖动过程中
       `reposition()` 主动让路（否则布局回调会把卡片拽回去）。位置只在本次会话
       有效，不写配置（用户没要求落盘）。

    ② **显示「第几片天区 / 共几片 / 本片多少帧」**。一键执行会把素材按拍摄坐标
       聚成 N 片、**串行**各跑一遍筛选→对齐→叠加；此前卡片只显示项目名，看不出
       在跑哪一片、这片多大（用户：「跑的 4996 里是分两个小任务的，只显示了项目
       名称」）。片号来自 `_ProjectWorker` 新加的 `sig_group` 信号（筛/对齐/堆栈
       之外单发一发）。同时修掉一个连带毛病：第 2 片开始会回到「筛选识别」，而
       三个圆点还留着第 1 片的完成状态 —— 现在检测到**阶段回退**就先把圆点清空
       重来，不再自相矛盾。

    v3.0.78（用户截图反馈三条：手动消息混入 / 项目信息被顶掉 / 停止按钮太大）：
       ① 手动执行不再进本卡（连同 manual_event / manual_lb 一并撤除）；
       ② 摘要行在队列跑空后改报「已完成：×××」，与主体里的结果数字配合；
       ③ 停止按钮改 28×28 图标、收进标题行右侧，空闲即整颗隐藏、不再占位。

    v3.1.18（配合引擎 v1.24.0「堆栈进度改真帧数」）：
       堆栈段的 `i / total` 换了口径 —— 引擎原来报的是「带」（16 级跳变），现改为
       「帧次」（帧数 × 带数，逐帧推进）。本卡的进度条跟着变平滑；文案不能再标
       「条带」（帧次说成条带就是错的），改报**百分比**：`叠加输出 37%`。
       筛选 / 对齐两段的「帧」单位不变，`STAGE_UNIT` 相应去掉 stack 条目。
       ⚠️ 若后续再有别处显示堆栈段的 N/M，先想清它拿到的 i/total 是哪一版口径
       （引擎 ≥ v1.24.0 才是帧次），别照着旧注释又标一次「条带」。
    """

    NODES = [("filter", t("筛选识别")), ("align", t("对齐")), ("stack", t("叠加输出"))]
    # v3.0.74：进度文案的单位。同一个「N/M」位置，前两段数的是**帧**，第三段数的
    # 却是**内存分带** —— 叠加时输出画幅按内存预算横切成若干条、一条条合成，条数
    # 只取决于内存（引擎 astro_stack：total_bands = ceil(画幅高 / 带高)），与参与
    # 帧数完全无关。此前裸显示「叠加输出 9/31」，用户看不懂（「没单位也看不懂代表
    # 了什么」）。此处把单位显式标出，避免重演「堆栈 12/240 被误读成只有 240 帧」
    # （引擎 v1.15.1 注释有记，当时补的是堆栈页文案，进度卡片没跟上）。
    # v3.1.18：**只剩筛选 / 对齐两段用得上** —— 引擎 v1.24.0 把堆栈段的 i / total
    # 从「带」换成「帧次」（分子分母都是 帧数 × 带数），本卡该段改报百分比，
    # 此处不再留「条带」条目，免得后人照着它又把帧次标成条带。
    STAGE_UNIT = {"filter": t("帧"), "align": t("帧")}
    CARD_W = 320          # 卡片宽（8pt：40 格）；内容宽 = 320 - 2×12 = 296
    MARGIN = M.FLOAT_MARGIN  # 24：距窗口左/下边（留出投影的 8px 余量）
    RADIUS = 10            # 圆角半径
    # 浮层表面：必须比它可能压住的任何东西都亮一档，否则会「看起来没填色」——
    # 实测应用里页面底 #202020、Fluent 卡片 #2b2b2b，旧卡片也用 #2b2b2b，
    # 与身后的卡片同色（只差 11 级灰度），用户反馈「没有背景颜色填充」。
    # 这里按深色界面浮层惯例抬升两级：#333333 表面 + #5a5a5a 描边 + 投影。
    BG = QColor("#333333")
    BORDER = QColor("#5a5a5a")

    class NodeStrip(QWidget):
        """三节点状态条（自绘，深色写死）。"""

        def __init__(self, parent=None):
            super().__init__(parent)
            self._state = {k: "idle" for k, _t in PipelineCard.NODES}
            self.setFixedHeight(M.GAP_XL)   # 24：8pt 3 格
            self._c = {
                "idle":    (QColor("#6b6b6b"), QColor("#9a9a9a")),
                "running": (QColor("#60cdff"), QColor("#ffffff")),
                "done":    (QColor("#3fb26f"), QColor("#d5d5d5")),
                "error":   (QColor("#e24b4a"), QColor("#ffcccc")),
            }

        def set_state(self, key, state):
            if key in self._state:
                self._state[key] = state
                self.update()

        def reset(self):
            for k in self._state:
                self._state[k] = "idle"
            self.update()

        def paintEvent(self, _ev):
            p = QPainter(self)
            p.setRenderHint(QPainter.Antialiasing)
            f = QFont(self.font())
            f.setPointSizeF(9.0)
            p.setFont(f)
            x, cy = M.GAP_XS, self.height() // 2
            for i, (key, txt) in enumerate(PipelineCard.NODES):
                st = self._state[key]
                dot_c, txt_c = self._c.get(st, self._c["idle"])
                p.setPen(Qt.NoPen)
                p.setBrush(dot_c)
                p.drawEllipse(QPointF(x + M.GAP_SM, cy), M.GAP_XS, M.GAP_XS)
                if st == "running":
                    pen = QPen(QColor(96, 205, 255, 90))
                    pen.setWidthF(1.4)
                    p.setPen(pen)
                    p.setBrush(Qt.NoBrush)
                    p.drawEllipse(QPointF(x + M.GAP_SM, cy), 7, 7)
                x += M.GAP_MD
                p.setPen(txt_c)
                w = QFontMetricsF(f).horizontalAdvance(txt)
                p.drawText(QRectF(x, 0, w + 2, self.height()),
                           Qt.AlignVCenter | Qt.AlignLeft, txt)
                x += w + M.GAP_SM
                if i < len(PipelineCard.NODES) - 1:
                    pen = QPen(QColor("#3fb26f") if st == "done"
                               else QColor("#4a4a4a"))
                    pen.setWidthF(1.2)
                    p.setPen(pen)
                    p.drawLine(QPointF(x, cy), QPointF(x + M.GAP_LG, cy))
                    p.drawLine(QPointF(x + M.GAP_MD, cy - 3),
                               QPointF(x + M.GAP_LG, cy))
                    p.drawLine(QPointF(x + M.GAP_MD, cy + 3),
                               QPointF(x + M.GAP_LG, cy))
                    x += M.GAP_XL
            p.end()

    def __init__(self, win):
        super().__init__(win)
        self._win = win
        self._snap = []                 # 队列快照 [{"id","name","state"}...]
        self._pending_rows = []
        self._collapsed = False
        # v3.0.78：手动执行不再进本卡（用户：「会显示手动执行的消息，不需要显示」）。
        # 这两个字段改记「最近一个自动项目」的名字与结果，供摘要行在队列跑空后继续
        # 显示「已完成：×××」，而不是被手动消息顶掉或退回「暂无任务」。
        self._done_name = ""
        self._done_ok = None
        self._group = {}                # v3.0.72：当前片天区 {"seq","total","frames"}
        self._run_pid = None            # v3.0.72：当前运行的 pid（换项目要清片号）
        self._stage_idx = -1            # v3.0.72：上一阶段序号（用于检测「阶段回退」）
        # v3.0.72：拖动状态。`_user_pos` 为 None 时仍锚在左下角（默认行为）。
        self._user_pos = None
        self._drag_from = None
        self._drag_orig = None
        self.setCursor(Qt.OpenHandCursor)
        self.setFixedWidth(self.CARD_W)
        self.setObjectName("pipelineCard")

        root = QVBoxLayout(self)
        root.setContentsMargins(*M.FLOAT_PAD)
        root.setSpacing(M.GAP_SM)   # 8：标题行 / 摘要行 / 主体 三层

        # 头部：标题 + 收起 + 关闭
        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 0, 0)
        # v3.0.72：标题鼠标穿透 —— 让按住标题行也能拖动卡片（QLabel 默认吃鼠标
        # 事件，不透传的话「自动处理」那一片就成了拖不动的死区）。
        title_lb = Lbl(StrongBodyLabel, t("自动处理"), self)
        title_lb.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        head.addWidget(title_lb)
        head.addStretch(1)
        # v3.0.78：停止按钮从主体底部那颗宽扁的 PushButton 改成与收起/关闭同规格的
        # 28×28 图标按钮，收进标题行右侧（用户：「停止当前项目的按钮太大了，位置也有
        # 点不合理」）。只在有运行中的自动项目时出现，空闲时整颗隐藏、不占位。
        self.btn_stop = TTBtn(FluentIcon.CANCEL.icon(), parent=self)
        self.btn_stop.setToolTip(t("停止当前项目（当前断点处退出）"))
        self.btn_stop.installEventFilter(
            ToolTipFilter(self.btn_stop, 300, ToolTipPosition.TOP))
        self.btn_stop.clicked.connect(self._stop_running)
        self.btn_stop.hide()
        head.addWidget(self.btn_stop)
        # v3.1.82：满速按钮 —— 一键切到最激进档（进程吃满 CPU、内存预算拉满），
        # 下一单开始生效；再点一次还原（v3.1.82 起）。非 toggle 态靠 `_rocket_on` 反查，
        # 启动即按当前性能档判断：已是 aggressive 就默认点亮，避免和「性能」设置页打架。
        self.btn_rocket = TTBtn(FluentIcon.SPEED_HIGH.icon(), parent=self)
        self.btn_rocket.setToolTip(
            t("满速模式：一键把性能拉到最激进（进程吃满 CPU、内存预算拉满）；"
            "下一单开始生效，再点一次还原"))
        self.btn_rocket.installEventFilter(
            ToolTipFilter(self.btn_rocket, 300, ToolTipPosition.TOP))
        self.btn_rocket.clicked.connect(self._toggle_rocket)
        head.addWidget(self.btn_rocket)
        self._rocket_saved = None
        self.btn_fold = TTBtn(FluentIcon.UP.icon(), parent=self)
        self.btn_fold.setToolTip(t("收起 / 展开"))
        # v3.0.45：native setToolTip 在深色主题下弹系统浅色黄框，配色不对
        # （用户反馈）。换 qfluentwidgets 的 ToolTipFilter——跟随主题的深色气泡。
        self.btn_fold.installEventFilter(
            ToolTipFilter(self.btn_fold, 300, ToolTipPosition.TOP))
        self.btn_fold.clicked.connect(self._toggle_fold)
        self.btn_close = TTBtn(FluentIcon.CLOSE.icon(), parent=self)
        self.btn_close.setToolTip(t("隐藏（后台任务继续运行）"))
        self.btn_close.installEventFilter(
            ToolTipFilter(self.btn_close, 300, ToolTipPosition.TOP))
        self.btn_close.clicked.connect(self.hide)
        head.addWidget(self.btn_fold)
        head.addWidget(self.btn_close)
        root.addLayout(head)

        # 摘要行（收起时唯一可见的内容）
        self.summary_lb = Lbl(BodyLabel, t("暂无任务"), self)
        self.summary_lb.setStyleSheet("color:#9a9a9a;")
        self.summary_lb.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        root.addWidget(self.summary_lb)

        # 主体（可折叠）
        self.body = QWidget(self)
        bl = QVBoxLayout(self.body)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(M.ROW_GAP)   # 4：节点条 / 进度条 / 消息 / 按钮，同一信息块
        # v3.0.45：删除「项目：×××」行——与摘要行「正在处理：×××」完全重复
        # （用户：「第二行 项目：*** 多余了」），运行/空闲状态由摘要行承担
        # v3.0.72：补一行「片天区」信息 —— 一键执行按拍摄坐标分 N 片**串行**跑，
        # 光有项目名看不出在跑哪一片、这片多大（用户反馈）。无分组时整行隐藏。
        self.group_lb = Lbl(CaptionLabel, "", self.body)
        self.group_lb.setStyleSheet("color:#cfcfcf;")
        self.group_lb.hide()
        bl.addWidget(self.group_lb)
        self.nodes = self.NodeStrip(self.body)
        bl.addWidget(self.nodes)
        self.prog = ProgressBar(self.body)
        self.prog.setRange(0, 100)
        self.prog.setValue(0)
        bl.addWidget(self.prog)
        self.msg_lb = Lbl(CaptionLabel, "", self.body)
        self.msg_lb.setStyleSheet("color:#9a9a9a;")
        self.msg_lb.setWordWrap(True)
        # v3.0.28：固定文本宽 = 卡片宽 - 左右内边距，折行高度与布局时序解耦
        self.msg_lb.setFixedWidth(self.CARD_W - 2 * M.FLOAT_PAD[0])
        bl.addWidget(self.msg_lb)
        # v3.1.82：最近一条引擎日志（实时滚动）——大 mosaic 在「天光估计 / 背景压平」
        # 阶段会好几分钟不刷进度条，用户看不见动静就以为卡死（实际在算）。给一行引擎
        # 原文，随时能确认它在干活；只有当前运行项目的日志才显示（队列里别的项目的
        # 日志不打扰）。
        self.log_lb = Lbl(CaptionLabel, "", self.body)
        self.log_lb.setStyleSheet("color:#8a8a8a;")
        self.log_lb.setWordWrap(True)
        self.log_lb.setFixedWidth(self.CARD_W - 2 * M.FLOAT_PAD[0])
        bl.addWidget(self.log_lb)
        # v3.1.82：运行心跳 —— 显示已运行时长；超过 2 分钟没进度刷新时明确提示
        # 「正在计算，非卡死」，直接治「以为卡死误点停止」那个病根。
        self.idle_lb = Lbl(CaptionLabel, "", self.body)
        self.idle_lb.setStyleSheet("color:#8a8a8a;")
        self.idle_lb.setFixedWidth(self.CARD_W - 2 * M.FLOAT_PAD[0])
        bl.addWidget(self.idle_lb)
        self._last_active = 0
        self._run_start = 0
        self._tick = QTimer(self)
        self._tick.setInterval(1000)
        self._tick.timeout.connect(self._on_tick)
        self._tick.start()
        # v3.1.82：满速按钮初始态——已是最激进档就点亮（与「性能」设置页一致，
        # 不另存开关状态，避免两边打架）
        try:
            from project_model import screen as _pms
            self._rocket_on = (_pms.perf_settings()[0] == "aggressive")
        except Exception:
            self._rocket_on = False
        self._apply_rocket_style()
        # 排队列表
        self.pend_box = QWidget(self.body)
        self.pend_lay = QVBoxLayout(self.pend_box)
        self.pend_lay.setContentsMargins(0, M.GAP_XS, 0, 0)
        self.pend_lay.setSpacing(M.ROW_GAP)   # 4：排队行之间
        bl.addWidget(self.pend_box)
        root.addWidget(self.body)

        # 卡片底板（v3.0.28 改为 paintEvent 自绘）
        #
        # 原实现只有一行 setStyleSheet("QWidget#pipelineCard { background-color… }")。
        # 对 QWidget 的**子类**来说，样式表里的 background 不保证被涂抹——Qt 需要该
        # 控件带 WA_StyledBackground，且 Fluent 全局 QSS 在主题变化时会整体重涂，
        # 一旦规则被顶掉，卡片就变成「文字浮在页面上、没有底色」（用户反馈的现象）。
        # 这里按 v3.0.21 的老规矩办：写死深色、自己画，不依赖任何样式表分支。
        self.setObjectName("pipelineCard")      # 保留：供自检 / 定位用
        self.setAttribute(Qt.WA_StyledBackground, True)   # 兜底，防外部再挂样式表
        # 浮层质感：深色投影把卡片从页面内容里「托」起来（不占布局，纯视觉）
        try:
            sh = QGraphicsDropShadowEffect(self)
            sh.setBlurRadius(24)
            sh.setOffset(0, 5)
            sh.setColor(QColor(0, 0, 0, 180))
            self.setGraphicsEffect(sh)
        except Exception:
            pass
        self.hide()

    # ---------------- 底板绘制 ---------------- #
    def paintEvent(self, _ev):
        """自绘圆角深色底板 + 1px 描边（控件子树不动，避免污染 Fluent 控件样式）。"""
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.setPen(QPen(self.BORDER, 1))
        p.setBrush(self.BG)
        p.drawRoundedRect(r, self.RADIUS, self.RADIUS)
        p.end()

    # ---------------- 定位 / 显隐 ---------------- #
    def reposition(self):
        """左下角定位 + 按内容重算高度。

        v3.0.28：光调 adjustSize() 不够。on_snapshot() 刚往排队列表里插完行、
        _refresh_summary() 刚换过会折行的文案，此时 Qt 还没跑布局，缓存的
        sizeHint 是上一帧的（实测：喂完快照 height=182，而真实需求 210）——
        底板比内容矮一截，真机（中文字体更长、摘要行会折成两行）会把
        「停止当前项目 / 排队」那几行切掉。这里先 activate() 并入新行，
        另由 show_card() 在事件循环跑完一轮后补一次定位收口。
        """
        w = self._win
        if w is None:
            return
        lay = self.layout()
        if lay is not None:
            lay.activate()
        self.adjustSize()
        if self._drag_from is not None:
            # v3.0.72：正在拖动 → 让路。拖动途中布局仍会回调到这里，若不跳过就会
            # 一边跟手一边被拽回锚点（卡片抖成筛子）。
            self.raise_()
            return
        if self._user_pos is None:
            # 默认：左下角（原行为一字不变）
            self.move(self.MARGIN,
                      max(self.MARGIN, w.height() - self.height() - self.MARGIN))
        else:
            # v3.0.72：用户拖过 → 按新位置来，并夹在窗口内（窗口缩小也不丢）
            self.move(self._clamp(self._user_pos))
        self.raise_()

    def _clamp(self, pos):
        """把位置夹进 owner 窗口可视区（留 0 边距：拖到贴边也允许）。"""
        w = self._win
        if w is None:
            return pos
        x = max(0, min(int(pos.x()), max(0, w.width() - self.width())))
        y = max(0, min(int(pos.y()), max(0, w.height() - self.height())))
        return QPoint(x, y)

    # ---------------- 拖动（v3.0.72） ---------------- #
    # 只有卡片自身的空白处会收到这些事件：标题 / 摘要行已设鼠标穿透，按钮、进度条、
    # 节点条等交互控件照常响应自己的点击，不会被拖动抢走。
    def mousePressEvent(self, ev):
        if ev.button() == Qt.LeftButton:
            self._drag_from = ev.globalPosition().toPoint()
            self._drag_orig = self.pos()
            self.setCursor(Qt.ClosedHandCursor)
            self.raise_()
            ev.accept()
            return
        super().mousePressEvent(ev)

    def mouseMoveEvent(self, ev):
        if self._drag_from is not None and (ev.buttons() & Qt.LeftButton):
            delta = ev.globalPosition().toPoint() - self._drag_from
            self.move(self._drag_orig + delta)
            ev.accept()
            return
        super().mouseMoveEvent(ev)

    def mouseReleaseEvent(self, ev):
        if self._drag_from is not None:
            self._drag_from = None
            self._drag_orig = None
            self.setCursor(Qt.OpenHandCursor)
            # 先记下用户放下的位置，再让 reposition() 按**最新高度**夹进窗口 ——
            # 这里若自己夹一次，重排时高度略有出入就会看到卡片「跳」一下
            # （自检第 8 项正是这么发现的）。夹完把最终位置回写，语义仍是
            # 「用户放下的位置」，下次打开还照它摆。
            self._user_pos = QPoint(self.pos())
            self.reposition()
            self._user_pos = QPoint(self.pos())
            ev.accept()
            return
        super().mouseReleaseEvent(ev)

    def _settle(self):
        """事件循环跑完一轮后补一次定位（布局 sizeHint 此时才稳定）。"""
        try:
            if self.isVisible():
                self.reposition()
        except RuntimeError:
            pass          # 窗口已析构（延迟触发晚于销毁）

    def show_card(self):
        self.show()
        self.reposition()
        # v3.0.28：布局要等一轮事件循环才给得出稳定 sizeHint，补一次定位收口
        QTimer.singleShot(0, self._settle)

    def _toggle_fold(self):
        self._collapsed = not self._collapsed
        self.body.setVisible(not self._collapsed)
        self.reposition()
        QTimer.singleShot(0, self._settle)

    # ---------------- 满速按钮（v3.1.82） ---------------- #
    def _apply_rocket_style(self):
        """按 `_rocket_on` 给满速按钮上色：开启时橙色高亮，关闭时常规。"""
        try:
            self.btn_rocket.setStyleSheet(
                "QToolButton{color:#ff9f43;}" if self._rocket_on else "")
        except Exception:
            pass

    def _toggle_rocket(self):
        """满速开关：开启=性能切到最激进（进程吃满 CPU、内存预算拉满）；
        关闭=还原开启前的档位。改的是全局「性能」设置，下一单开始生效（当前正在跑的
        任务不会中途变档——perf 在每单启动时读取一次）。"""
        try:
            from project_model import screen as _pms
            if not self._rocket_on:
                par, wk, mem, gpu = _pms.perf_settings()
                self._rocket_saved = {"parallel": par, "workers": wk,
                                      "mem_pct": mem, "gpu": gpu}
                # 内存预算拉满到表内上限 90%（再高有 OOM 风险，引擎按本机内存动态算），
                # 进程数交给 aggressive（逻辑核-1）自动吃满。
                _pms.set_perf_settings(parallel="aggressive", workers=0,
                                       mem_pct="90", gpu=gpu)
                self._rocket_on = True
                self.btn_rocket.setToolTip(
                    t("满速模式：已开启（进程吃满 CPU、内存预算拉满）；"
                    "下一单开始生效，再点一次还原"))
            else:
                s = self._rocket_saved or {}
                _pms.set_perf_settings(
                    parallel=s.get("parallel", "balanced") or "balanced",
                    workers=s.get("workers", 0),
                    mem_pct=s.get("mem_pct", "auto") or "auto",
                    gpu=s.get("gpu", "auto") or "auto")
                self._rocket_on = False
                self.btn_rocket.setToolTip(
                    t("满速模式：一键把性能拉到最激进（进程吃满 CPU、内存预算拉满）；"
                    "下一单开始生效，再点一次还原"))
            self._apply_rocket_style()
        except Exception:
            traceback.print_exc()

    # ---------------- 实时引擎日志 / 心跳（v3.1.82） ---------------- #
    def on_log(self, pid, line):
        """队列转发的引擎日志（pipeline_runner.sig_log）。只在当前运行项目的日志时显示。"""
        if not (self._snap and self._snap[0].get("state") == "running"
                and self._run_pid == pid):
            return
        txt = str(line or "").strip()
        if not txt:
            return
        # 引擎某些行带 \r 回车（覆盖式进度），只取最后一段可见内容
        txt = txt.replace("\r", "\n").splitlines()[-1].strip()
        self.log_lb.setText(txt[-90:])
        self._last_active = time.time()
        if self.isVisible():
            QTimer.singleShot(0, self._settle)

    def _on_tick(self):
        """每秒心跳：显示已运行时长；超过 2 分钟没进度/日志刷新时，明确提示非卡死。"""
        if not (self._snap and self._snap[0].get("state") == "running"):
            return
        now = time.time()
        el = int(now - (self._run_start or now))
        hh, mm, ss = el // 3600, (el % 3600) // 60, el % 60
        _el = ("%d:%02d:%02d" % (hh, mm, ss)) if hh else ("%02d:%02d" % (mm, ss))
        idle = int(now - (self._last_active or now))
        if idle >= 120:
            # 长时间无进度刷新：大 mosaic 在「天光估计 / 背景压平」阶段确实要算好几分钟，
            # 这会儿进度条不动，但引擎在算——点明，别让用户误以为卡死去点停止。
            self.idle_lb.setText(t("已运行 %s ｜ 正在计算大量数据（非卡死）") % _el)
        else:
            self.idle_lb.setText(t("已运行 %s") % _el)

    # ---------------- 队列事件 ---------------- #
    def on_snapshot(self, items):
        items = list(items or [])
        # v3.0.72：换项目 → 清掉上一片的片号 / 阶段进度，别让新项目顶着旧片号跑
        pid = items[0].get("id") if items else None
        if pid != self._run_pid:
            self._run_pid = pid
            self._group = {}
            self._stage_idx = -1
            self._refresh_group()
            # v3.1.65：换到**另一个**项目时，上一项目的圆点 / 进度条 / 消息会留着
            # —— 新项目一进来就顶着「对齐 ✓ 叠加 ✓」和满格进度条，看着像已经跑完了。
            # 只在真有新项目（pid 非空）时清；队列跑空（pid=None）不能清，结果得留给
            # 摘要行（`_done_name` / `msg_lb`）继续显示。
            if pid:
                self.nodes.reset()
                self.prog.setValue(0)
                self.msg_lb.setText("")
                # v3.1.82：新项目开跑 → 重置运行时钟与心跳
                self._run_start = time.time()
                self._last_active = time.time()
                self.idle_lb.setText(t("已运行 00:00"))
            else:
                # 队列跑空：心跳行清空（结果由摘要行接住）
                self.idle_lb.setText("")
        self._snap = items
        running = next((x for x in self._snap if x.get("state") == "running"), None)
        pend = [x for x in self._snap if x.get("state") == "pending"]
        # v3.0.78：停止按钮只在真有条目在跑时出现（此前是「一直显示、空闲时置灰」，
        # 一颗用不上的灰按钮占着卡片位置）。
        self.btn_stop.setVisible(bool(running))
        if running:
            self._done_name = ""        # 有活干：清掉上一轮的「已完成：×××」
        # 重建排队行
        while self.pend_lay.count():
            it = self.pend_lay.takeAt(0)
            w = it.widget()
            if w is not None:
                w.deleteLater()
        for x in pend:
            row = QWidget(self.pend_box)
            rl = QHBoxLayout(row)
            rl.setContentsMargins(0, 0, 0, 0)
            rl.setSpacing(M.INLINE_GAP)   # 4：标签与「取消」按钮是同一行的紧邻元素
            lb = Lbl(CaptionLabel, t("排队：%s") % x.get("name"), row)
            lb.setStyleSheet("color:#cfcfcf;")
            rl.addWidget(lb, 1)
            b = TTBtn(FluentIcon.CLOSE.icon(), parent=row)
            b.setToolTip(t("取消排队"))
            b.installEventFilter(ToolTipFilter(b, 300, ToolTipPosition.TOP))
            pid = x.get("id")
            b.clicked.connect(lambda _c=False, _p=pid: self._cancel(_p))
            rl.addWidget(b, 0)
            self.pend_lay.addWidget(row)
        self.pend_box.setVisible(bool(pend))
        self._refresh_summary()
        if self._snap:
            self.show_card()
        else:
            self.reposition()

    def on_stage(self, pid, stage, i, total):
        if not self._snap or self._snap[0].get("id") != pid:
            return
        order = [k for k, _t in self.NODES]
        if stage in order:
            idx = order.index(stage)
            # v3.0.72：阶段「回退」= 换了一片天区（或换了一个项目）重新从头跑。
            # 此时上一片遗留的 done 圆点必须清掉，否则会出现「第 2 片正在筛选」
            # 却显示「对齐 / 叠加已完成」这种自相矛盾的画面。进度条一并归零。
            if idx <= self._stage_idx:
                self.nodes.reset()
                self.prog.setValue(0)
            self._stage_idx = idx
            for k in order[:idx]:
                self.nodes.set_state(k, "done")
            self.nodes.set_state(stage, "running")
        if total:
            self.prog.setRange(0, max(1, int(total)))
            self.prog.setValue(min(int(i), int(total)))
            # v3.0.74：带单位（帧 / 帧 / 条带），否则「9/31」无从判读
            # v3.1.18：堆栈段的 i / total 随引擎 v1.24.0 换成「帧次」口径（分子分母
            # 都是 帧数 × 带数），再标「条带」就是错的 —— 改报百分比：无单位歧义，
            # 且分子分母同口径，进度条随之逐帧平滑推进。
            if stage == "stack":
                self.msg_lb.setText("%s %d%%" % (
                    dict(self.NODES).get(stage, stage),
                    int(round(int(i) * 100.0 / max(1, int(total))))))
            else:
                self.msg_lb.setText("%s %d/%d %s" % (
                    dict(self.NODES).get(stage, stage), int(i), int(total),
                    self.STAGE_UNIT.get(stage, "")))
        self._refresh_summary()
        self._last_active = time.time()   # v3.1.82：进度在动 → 心跳不报「计算」
        if self.isVisible():
            QTimer.singleShot(0, self._settle)   # v3.0.28：文案换行后底板跟着长

    def on_group(self, pid, info):
        """一键执行进入新的一片天区（`_ProjectWorker.sig_group`，v3.0.72）。

        `info` = {"seq": 第几片, "total": 共几片, "frames": 本片帧数}。
        只更新片号与帧数（阶段圆点由 `on_stage` 的「阶段回退」检测负责清空）。
        """
        if self._snap and self._snap[0].get("id") != pid:
            return
        self._group = dict(info or {})
        self._refresh_group()
        self._refresh_summary()
        if self.isVisible():
            QTimer.singleShot(0, self._settle)

    def on_project_done(self, pid, ok, msg, extra=None):
        # v3.0.99：末位 extra（dict，含 secs 耗时）只为对齐队列新签名，本卡不用它
        # v3.0.78：记下完成的项目名 —— 队列随即跑空（snapshot 变空），摘要行得靠它
        # 继续报「已完成：×××」，否则用户只看到一条结果数字、看不到是哪个项目。
        for _x in self._snap:
            if _x.get("id") == pid:
                self._done_name = _x.get("name") or ""
                break
        self._done_ok = bool(ok)
        if ok:
            for k, _t in self.NODES:
                self.nodes.set_state(k, "done")
        else:
            # 失败/中止：把失败时正在跑的那个节点标 error。
            # v3.1.65：原来这里是 `for k, _t in self.NODES: pass` 的残留，`cur` 恒等于
            # 第一个节点 —— 不管在哪一步失败，红点永远挂在「筛选识别」上，看着像是
            # 筛选出的问题。改成按 `_stage_idx`（由 on_stage 维护）定位。
            k = self._stage_idx
            cur = self.NODES[k][0] if 0 <= k < len(self.NODES) else self.NODES[0][0]
            self.nodes.set_state(cur, "error")
        self.prog.setValue(self.prog.maximum())
        self.msg_lb.setText(str(msg or ""))
        self.btn_stop.setVisible(False)
        self._refresh_summary()
        self.show_card()

    # ---------------- 内部 ---------------- #
    def _refresh_summary(self):
        if self._snap:
            run = self._snap[0]
            txt = t("正在处理：%s") % run.get("name")
            # v3.0.72：带上「第几片 / 共几片」。一键执行按拍摄坐标分 N 片串行跑，
            # 收起卡片时只剩这一行 —— 片号必须在这里，否则看不出在跑哪一片。
            g = self._group or {}
            if g and int(g.get("total") or 1) > 1:
                txt += t(" ｜ 第 %d/%d 片天区") % (int(g.get("seq") or 1),
                                               int(g.get("total") or 1))
            n = len(self._snap) - 1
            if n > 0:
                txt += t("（另 %d 个排队）") % n
        elif self._done_name:
            # v3.0.78：队列跑空后接住「最近一个项目」——收起卡片时也看得出是谁完成了
            txt = "%s：%s" % (t("已完成") if self._done_ok else t("已中止"),
                             self._done_name)
        else:
            txt = self.msg_lb.text() or t("暂无任务")
        self.summary_lb.setText(txt)

    def _refresh_group(self):
        """刷新主体里那行「本片 N 帧素材」；没有分组信息时整行隐藏。"""
        g = self._group or {}
        if g and g.get("total"):
            self.group_lb.setText(t("本片 %d 帧素材") % int(g.get("frames") or 0))
            self.group_lb.show()
        else:
            self.group_lb.setText("")
            self.group_lb.hide()

    def reset_progress(self):
        """清空阶段圆点 / 进度条 / 片号 / 消息（开始新任务时由主窗口调用）。

        v3.0.72：原来这三行散在 MainWindow._run_pipeline 里；补上片号与阶段序号
        的复位后，改成一句话收在此处，免得以后再加状态时又漏清一处。
        """
        self.nodes.reset()
        self.prog.setValue(0)
        self.msg_lb.setText("")
        self._group = {}
        self._stage_idx = -1
        self._done_name = ""
        self._done_ok = None
        self._refresh_group()
        self._refresh_summary()

    def _cancel(self, pid):
        q = getattr(self._win, "pipeline_queue", None)
        if q is not None:
            q.cancel(pid)

    def _stop_running(self):
        if self._snap:
            self._cancel(self._snap[0].get("id"))
            self.btn_stop.setVisible(False)
            self.msg_lb.setText(t("正在停止…（当前断点处退出）"))
