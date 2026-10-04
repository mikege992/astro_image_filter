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

import os

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont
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


class RunBar(QWidget):
    """底部执行控制条。

    对外信号：
        run_requested()     点了「运行全流程」
        stop_requested()    点了「停止」
    """

    run_requested = Signal()
    stop_requested = Signal()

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
