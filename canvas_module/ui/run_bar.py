# -*- coding: utf-8 -*-
"""执行控制条 —— 画布底部那个「运行全流程 / 停止 + 进度 + 日志」的横条。

职责（只做一件事）
------------------
把引擎的状态变成**人看得懂的东西**：一个运行按钮、一条进度、一行摘要、
一个可展开的日志。**它不做执行、不建图、不碰进程**——那些都在 `engine/`。

为什么放在底部而不是顶部
------------------------
ComfyUI / Blender 这类节点工具的惯例：底部横条离画布最近、不遮挡节点标题，
而且拖完节点后视线本来就在下方，按运行不用跑回顶部。

为什么要有一块日志区
--------------------
出问题时用户第一句话一定是"为什么没跑出来"。把 siril 的输出**原样**贴在
界面里，比任何"执行失败"的弹窗都有用——错误行就在眼前，用户还能复制出来。
默认收起，不干扰正常使用。

与其它文件的关系
----------------
- 自己持有 `engine.WorkflowEngine`（由 `CanvasPage` 建好传进来）；
- 通过 `status_monitor` 的信号驱动节点颜色（真正的着色在 `CanvasPage`）；
- 只依赖 `ui_metrics` 的间距常量，不自己发明数值。
"""


from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont, QTextCursor
from PySide6.QtWidgets import (QHBoxLayout, QLabel, QPlainTextEdit,
                               QProgressBar, QPushButton, QVBoxLayout, QWidget)

# 8pt 栅格（与 ui_metrics 同口径；这里不 import 是为了能独立运行本模块）
GAP_XS = 4
GAP_SM = 8
GAP_MD = 12
CTRL_H = 28

# 配色（深色，与画布一致）
BG = "#2a2a2a"
BORDER = "#3a3a3a"
TEXT = "#e6e6e6"
DIM = "#9a9a9a"
ACCENT = "#4a9eff"
RUN_BG = "#3a6ea5"
RUN_BG_HOVER = "#4581bd"
RUN_BG_DISABLED = "#3a3a3a"
STOP_BG = "#8a3a3a"
STOP_BG_HOVER = "#a04545"
OK = "#4ade80"
ERR = "#f87171"

QSS = """
QWidget#runBar { background: %(bg)s; border-top: 1px solid %(bd)s; }
QLabel#runText { color: %(text)s; }
QLabel#runDim { color: %(dim)s; }
QProgressBar#runProg {
    background: #232323; border: 1px solid %(bd)s; border-radius: 4px;
    height: 8px; text-align: center; color: transparent;
}
QProgressBar#runProg::chunk { background: %(ac)s; border-radius: 3px; }
QPlainTextEdit#runLog {
    background: #1c1c1c; color: #c8c8c8; border: 1px solid %(bd)s;
    border-radius: 4px; padding: 4px;
}
""" % {"bg": BG, "bd": BORDER, "text": TEXT, "dim": DIM, "ac": ACCENT}


def _short_name(name, keep=34):
    """文件名太长就"头 + 尾"拼接，中间用 … 省略。

    素材名动辄七八十个字符（`stack_g13_GATA_2067…_568f_LP_20261027_204548.fits`），
    整串铺满一行会把后面的进度条和百分比顶到屏幕外。保留头部（分组编号在
    这里）和尾部（滤镜 + 时间戳在这里），中间省掉 —— 两头是对人有用的部分。
    """
    text = str(name or "")
    if len(text) <= keep:
        return text
    head = max(6, keep // 2)
    tail = max(6, keep - head - 1)
    return text[:head] + "…" + text[-tail:]


class RunBar(QWidget):
    """底部执行控制条。

    对外信号：
        run_requested()     点了「运行全流程」
        stop_requested()    点了「停止」
        full_run_requested() 运行按钮**右键**菜单里点了「全部重跑」（v0.9.73）
    """

    run_requested = Signal()
    stop_requested = Signal()
    full_run_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("runBar")
        self.setStyleSheet(QSS)

        root = QVBoxLayout(self)
        root.setContentsMargins(GAP_MD, GAP_SM, GAP_MD, GAP_SM)
        root.setSpacing(GAP_SM)

        # ---- 第一行：按钮 + 进度 + 摘要 ----
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(GAP_SM)

        self.btn_run = QPushButton("运行全流程")
        self.btn_run.setObjectName("runBtn")
        self.btn_run.setFixedHeight(CTRL_H)
        self.btn_run.setMinimumWidth(110)
        self.btn_run.setCursor(Qt.PointingHandCursor)
        # 默认只补"参数变过的那一段"（v0.9.73）。这个行为跟"全跑"不一样，
        # 不写清楚用户会以为按钮坏了 —— 所以提示直接写进 tooltip。
        self.btn_run.setToolTip(
            "只重跑参数变过的节点和它下游；前面没改的直接用上次结果\n"
            "右键：全部重跑（忽略上一次的结果）")
        self.btn_run.setContextMenuPolicy(Qt.CustomContextMenu)
        self.btn_run.customContextMenuRequested.connect(self._show_run_menu)
        self.btn_run.setStyleSheet(
            "QPushButton { background:%s; color:#ffffff; border:none;"
            " border-radius:4px; font-weight:bold; padding:0 14px; }"
            "QPushButton:hover { background:%s; }"
            "QPushButton:disabled { background:%s; color:#7a7a7a; }"
            % (RUN_BG, RUN_BG_HOVER, RUN_BG_DISABLED))

        self.btn_stop = QPushButton("停止")
        self.btn_stop.setObjectName("stopBtn")
        self.btn_stop.setFixedHeight(CTRL_H)
        self.btn_stop.setMinimumWidth(72)
        self.btn_stop.setCursor(Qt.PointingHandCursor)
        self.btn_stop.setEnabled(False)
        self.btn_stop.setStyleSheet(
            "QPushButton { background:%s; color:#ffffff; border:none;"
            " border-radius:4px; font-weight:bold; padding:0 14px; }"
            "QPushButton:hover { background:%s; }"
            "QPushButton:disabled { background:%s; color:#7a7a7a; }"
            % (STOP_BG, STOP_BG_HOVER, RUN_BG_DISABLED))

        self.prog = QProgressBar()
        self.prog.setObjectName("runProg")
        self.prog.setRange(0, 100)
        self.prog.setValue(0)
        self.prog.setTextVisible(False)
        self.prog.setFixedHeight(8)

        self.lb_summary = QLabel("就绪")
        self.lb_summary.setObjectName("runText")

        self.btn_log = QPushButton("展开日志")
        self.btn_log.setFixedHeight(CTRL_H)
        self.btn_log.setCursor(Qt.PointingHandCursor)
        self.btn_log.setCheckable(True)
        self.btn_log.setStyleSheet(
            "QPushButton { background:transparent; color:%s; border:1px solid %s;"
            " border-radius:4px; padding:0 10px; }"
            "QPushButton:checked { color:%s; border-color:%s; }"
            % (DIM, BORDER, ACCENT, ACCENT))

        row.addWidget(self.btn_run, 0)
        row.addWidget(self.btn_stop, 0)
        row.addWidget(self.prog, 1)
        row.addWidget(self.lb_summary, 0)
        row.addWidget(self.btn_log, 0)
        root.addLayout(row)

        # ---- 第二行：日志（默认收起）----
        self.log = QPlainTextEdit()
        self.log.setObjectName("runLog")
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(4000)     # 日志太长会吃内存，限行
        self.log.setFixedHeight(140)
        self.log.setVisible(False)
        f = QFont("Consolas")
        f.setPointSizeF(8.5)
        self.log.setFont(f)
        root.addWidget(self.log)

        # 逐帧进度行当前停在哪个 (帧号, 总帧数) 上；None = 还没开始。
        # v0.9.54 起变成**每个 key 各自记块号**：亮度匹配的流程是"先把 28 帧
        # 全部读进来（各停在 40%），再解方程，最后逐帧写回"——写回时它要回头
        # 改**前面已经写过的那行**，只会改最后一行的写法会把日志串成一行。
        self._step_blocks = {}
        self._step_key = None

        self.btn_run.clicked.connect(self.run_requested)
        self.btn_stop.clicked.connect(self.stop_requested)
        self.btn_log.toggled.connect(self._toggle_log)

    # ---------------- 对外 ---------------- #
    def append_log(self, key_or_text, text=None):
        """往日志区追加一行。

        同时兼容两种调用：
            append_log("一行文本")        —— 界面自己记一条
            append_log(key, "一行文本")   —— 接引擎的 `node_log(key, text)` 信号
        为什么后者要用两个参数：引擎的信号带 key（将来要按节点过滤日志），
        直接连到本方法时 Qt 会把两个参数都传进来。这里只显示文本部分。
        """
        msg = key_or_text if text is None else text
        self.log.appendPlainText(str(msg))

    def clear_log(self):
        self.log.clear()
        self._step_key = None
        self._step_blocks.clear()

    # ---------------- 逐帧进度行（v0.9.52）---------------- #
    def step_line(self, idx, total, name, frac, state, note=""):
        """在日志里写 / 改写一行逐帧进度。

        一帧内部节点要报七八次进度（读文件、每个通道、写回），如果每次都追加
        一行，28 帧会把日志撑成两百多行，真正有用的「已完成 / 最差多少」反而
        翻不着。所以同一帧只在**同一行**里跳百分比：
            新的一帧开始 → 追加一行
            同一帧的进度 → 改写最后一行
            这一帧结束（ok / fail / skip）→ 定格成结果行
            state == "end"（整批跑完）→ 只清状态，让人工日志接着往下写

        Args:
            idx: 第几帧（1 开始）。
            total: 共几帧。
            name: 文件名（太长会头部保留、中间省略）。
            frac: 0~1。
            state: run / ok / fail / skip / end。
            note: 定格时挂在行尾的一句话（背景提取用它报三个通道的跨度），
                留空则成功行只写「完成」。
        """
        if state == "end":
            self._step_key = None
            return
        try:
            idx, total = int(idx), int(total)
        except (TypeError, ValueError):
            return
        # idx <= 0 = 阶段行（v0.9.54）：整批共用的一行，不属于任何一帧。
        # 亮度匹配把 28 帧读完要一分多钟解方程，那段时间没有"第几帧"可报 ——
        # 以前就停在 40% 一动不动（用户报「进度报40%卡住了」正是这里）。
        stage = idx <= 0
        if not stage and total <= 0:
            return

        # 要在这里看进度，日志就不能是收起的 —— 用户不会一边跑一边去点展开
        if not self.log.isVisible():
            self.btn_log.setChecked(True)

        key = (0, 0) if stage else (idx, total)
        text = self._step_text(idx, total, name, frac, state, note)
        blk = self._step_blocks.get(key)
        if blk is None:
            # 新的一行：先记下它将是第几块，再追加
            self._step_blocks[key] = self.log.document().blockCount() - 1
            self.log.appendPlainText(text)
        else:
            self._rewrite_line(blk, text)
        self._step_key = key
        self._scroll_to_block(blk)

    def _scroll_to_block(self, block_no):
        """把视图对到正在改写的那一行（可能是前面某帧的行，不滚就看不见在动）。"""
        doc = self.log.document()
        if block_no is None or block_no >= doc.blockCount() - 1:
            sb = self.log.verticalScrollBar()
            sb.setValue(sb.maximum())
            return
        block = doc.findBlockByNumber(block_no)
        if not block.isValid():
            return
        cur = QTextCursor(doc)
        cur.setPosition(block.position())
        self.log.setTextCursor(cur)
        self.log.centerCursor()

    def _rewrite_line(self, block_no, text):
        """改写指定那一行（v0.9.54）。

        定位用 `findBlockByNumber()` + `setPosition()`，**不用
        `QTextCursor(block)`** —— 那个重载在这里拿到的是无效光标，
        `insertText()` 会把整篇日志替换掉（v0.9.52 踩过：28 帧跑完只剩一行）。
        块号越界（被 4000 行上限截掉了开头）时退回改最后一行。
        """
        doc = self.log.document()
        block = doc.findBlockByNumber(int(block_no))
        cur = QTextCursor(doc)
        if block.isValid():
            cur.setPosition(block.position())
            cur.movePosition(QTextCursor.EndOfBlock, QTextCursor.KeepAnchor)
        else:
            cur.movePosition(QTextCursor.End)
            cur.movePosition(QTextCursor.StartOfBlock, QTextCursor.KeepAnchor)
        cur.removeSelectedText()
        cur.insertText(str(text))

    def _step_text(self, idx, total, name, frac, state, note=""):
        """拼一行：`[ 3/28] g3.fits  ████████░░  80%  完成`。

        `idx <= 0` 时拼的是阶段行：`[  总  ] 联立求解  ██████░░░░  65%`。
        """
        frac = max(0.0, min(1.0, float(frac)))
        head = ("[  总  ]" if idx <= 0
                else "[%*d/%d]" % (len(str(total)), idx, total))
        short = _short_name(name, 46)
        if state == "skip":
            return "  %s %s  跳过（读不了）" % (head, short)
        filled = int(round(frac * 10))
        bar = "█" * filled + "░" * (10 - filled)
        line = "  %s %s  %s %3d%%" % (head, short, bar, int(round(frac * 100)))
        if state == "fail":
            return line + "  失败"
        if state == "ok":
            # 有附注就不写「完成」—— 100% 已经说明完成了，把位置让给结论
            return line + ("  " + str(note) if note else "  完成")
        return line

    def set_summary(self, text, kind="normal"):
        """设置摘要文字；kind 取 normal / ok / err（决定颜色）。"""
        color = {"ok": OK, "err": ERR}.get(kind, TEXT)
        self.lb_summary.setText(str(text))
        self.lb_summary.setStyleSheet("color:%s;" % color)

    def set_progress(self, done, total):
        """更新进度条（done / total）。"""
        if total <= 0:
            self.prog.setValue(0)
            return
        self.prog.setValue(int(round(done * 100.0 / total)))

    def set_running(self, running):
        """切换运行 / 停止两种界面态。"""
        self.btn_run.setEnabled(not running)
        self.btn_stop.setEnabled(bool(running))
        self.btn_run.setText("运行中…" if running else "运行全流程")

    def _toggle_log(self, on):
        self.log.setVisible(bool(on))
        self.btn_log.setText("收起日志" if on else "展开日志")
        # 展开时把日志滚到最新，用户不用自己往下拖
        if on:
            self.log.verticalScrollBar().setValue(
                self.log.verticalScrollBar().maximum())

    def _build_run_menu(self):
        """造运行按钮的右键菜单（**不弹出**，方便自检直接验）。

        为什么要有它：默认已经改成"只补变过的那一段"，但有些情况必须整跑 ——
        手工删过过程文件、改过节点算法、或者就是怀疑上次结果不对。留一个明说
        的入口，比让用户自己去找"改一个参数骗过缓存"强。
        """
        from PySide6.QtWidgets import QMenu

        menu = QMenu(self)
        act = menu.addAction("全部重跑（忽略上一次的结果）")
        act.triggered.connect(lambda *_: self.full_run_requested.emit())
        # 配色统一走 theme（所有 QMenu 都必须过这一道，见 ui/theme.py 顶部说明）
        try:
            from .theme import style_menu
        except Exception:                       # noqa: BLE001  单独运行本模块时
            style_menu = None
        if style_menu is not None:
            style_menu(menu)
        return menu

    def _show_run_menu(self, pos):
        """右键落点处弹出运行菜单（v0.9.73）。"""
        self._build_run_menu().exec(self.btn_run.mapToGlobal(pos))
