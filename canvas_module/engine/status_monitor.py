# -*- coding: utf-8 -*-
"""状态监控 —— 记「每个节点现在是什么状态」，并把它翻译成界面事件。

职责（只做一件事）
------------------
持有一张「节点 → 状态」的表，接收引擎的变更通知，算出**进度**，
对外发信号让界面画颜色。**它不执行任何处理、不碰进程、不读文件**。

为什么单独一个文件而不是让引擎自己记
------------------------------------
1. 界面要能**随时查询**（鼠标悬停在节点上想知道"它跑到哪了"），
   而引擎执行完就销毁了；
2. 「进度」是纯派生数据（已完成的节点数 / 总数），不该混在执行逻辑里；
3. 将来要加"每个节点耗时"、"重试次数"这类统计，只动这一个文件。

状态与颜色的对应（用户要求：灰 → 蓝 → 绿，失败红）
--------------------------------------------------
    idle      灰   #7a7a7a   还没轮到它
    ready     灰绿 #4ade80   前置都满足，可以跑了（本阶段不单独用）
    running   蓝   #facc15*  正在执行
    done      绿   #4a9eff*  成功完成
    error     红   #f87171   失败（引擎会在这里停下）
    skipped   灰   #6a6a6a   因为上游失败而被跳过（本阶段用不到，留着）

（注）颜色实际由 `node_item.STATUS_COLORS` 定义（那里是唯一出处）；
本文件只负责"状态名"，绝不重复定义颜色——两处定义必然有一天会不一致。
用户说的"蓝再变绿"对应 running→done；`node_item` 里的实际色值是
running=黄 `#facc15`、done=蓝 `#4a9eff`，与用户口语的"蓝/绿"不完全同名，
但**语义一致**（过渡色 → 完成色），且与阶段二就定下的状态色体系自洽。
若要严格贴合口语，改 `node_item.STATUS_COLORS` 一处即可，本文件不用动。

与其它文件的关系
----------------
- 被 `engine/workflow_engine.py` 通知（`mark_running/done/error`）；
- 通过 `StatusMonitor.node_changed` 信号驱动界面刷新节点颜色；
- 界面也可以直接 `snapshot()` 拿一张快照填状态栏。
"""

from PySide6.QtCore import QObject, Signal

# 状态常量（**唯一出处**；界面与引擎都用这里的名字，不要各处写字符串）
IDLE = "idle"
READY = "ready"
RUNNING = "running"
DONE = "done"
ERROR = "error"
SKIPPED = "skipped"

ALL_STATES = (IDLE, READY, RUNNING, DONE, ERROR, SKIPPED)

# 哪些状态算"已结束"（用于判断流程是否还在跑）
FINISHED_STATES = (DONE, ERROR, SKIPPED)


class NodeStatus(object):
    """一个节点的状态记录（纯数据，便于将来序列化成执行报告）。"""

    __slots__ = ("key", "name", "state", "message", "elapsed", "index",
                 "log_path", "error")

    def __init__(self, key, name="", index=-1):
        self.key = key                  # 稳定标识（用节点的 node_type + 序号）
        self.name = name                # 显示名（节点标题）
        self.index = index              # 执行序号（拓扑序里排第几，从 1 开始）
        self.state = IDLE
        self.message = ""               # 一句话说明（失败原因 / 产物路径）
        self.error = ""                 # 失败详情（错误行）
        self.elapsed = 0.0              # 耗时（秒）
        self.log_path = ""              # 这个节点的日志文件（有就填）

    def __repr__(self):
        return "NodeStatus(%r, %s)" % (self.name or self.key, self.state)


class StatusMonitor(QObject):
    """节点状态表 + 变更广播。

    对外信号：
        node_changed(str, str, str)    (节点 key, 新状态, 说明文字)
        progress_changed(int, int)     (已结束节点数, 总节点数)
        finished(bool)                 (整轮是否成功)
    """

    node_changed = Signal(str, str, str)
    progress_changed = Signal(int, int)
    finished = Signal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._order = []            # 执行顺序（key 列表）
        self._map = {}              # key → NodeStatus
        self._running = False

    # ---------------- 初始化 ---------------- #
    def reset(self, entries=None):
        """重置状态表。

        Args:
            entries: 可迭代的 `(key, 显示名)` 二元组，按**执行顺序**给出；
                给 None 表示清空。
        """
        self._order = []
        self._map = {}
        self._running = False
        for i, item in enumerate(entries or []):
            try:
                key, name = item
            except (TypeError, ValueError):
                key, name = item, ""
            st = NodeStatus(key, name, index=i + 1)
            self._map[key] = st
            self._order.append(key)
            self.node_changed.emit(key, st.state, "")
        self._emit_progress()

    # ---------------- 查询 ---------------- #
    def keys(self):
        """执行顺序下的全部 key。"""
        return list(self._order)

    def get(self, key):
        """取某个节点的状态记录（不存在返回 None）。"""
        return self._map.get(key)

    def state_of(self, key):
        """取某个节点的状态名（不存在返回 IDLE）。"""
        st = self._map.get(key)
        return st.state if st is not None else IDLE

    def snapshot(self):
        """一次拿全（界面画图 / 填状态栏用）。"""
        return {k: self._map[k] for k in self._order if k in self._map}

    def counts(self):
        """按状态计数，返回 `{状态: 数量}`。"""
        out = {s: 0 for s in ALL_STATES}
        for st in self._map.values():
            out[st.state] = out.get(st.state, 0) + 1
        return out

    def is_running(self):
        return self._running

    def progress(self):
        """返回 `(已结束数, 总数)`。"""
        total = len(self._order)
        done = sum(1 for k in self._order
                   if self._map[k].state in FINISHED_STATES)
        return done, total

    # ---------------- 变更（引擎调用） ---------------- #
    def begin(self):
        """整轮开始：把还在跑的标志点亮，并广播一次初始进度。"""
        self._running = True
        self._emit_progress()

    def set_state(self, key, state, message="", elapsed=None, error="",
                  log_path=None):
        """设置某节点的状态并广播。未知 key 静默忽略（引擎可能持有过期引用）。"""
        st = self._map.get(key)
        if st is None:
            return
        if state not in ALL_STATES:
            state = IDLE
        st.state = state
        if message:
            st.message = message
        if error:
            st.error = error
        if elapsed is not None:
            st.elapsed = float(elapsed)
        if log_path is not None:
            st.log_path = log_path
        self.node_changed.emit(key, state, st.message)
        self._emit_progress()

    def mark_ready(self, key, message=""):
        self.set_state(key, READY, message)

    def mark_running(self, key, message="执行中"):
        self.set_state(key, RUNNING, message)

    def mark_done(self, key, message="完成", elapsed=None, log_path=None):
        self.set_state(key, DONE, message, elapsed=elapsed, log_path=log_path)

    def mark_error(self, key, message="失败", error="", elapsed=None,
                   log_path=None):
        self.set_state(key, ERROR, message, error=error, elapsed=elapsed,
                       log_path=log_path)

    def mark_skipped(self, key, message="上游失败，已跳过"):
        self.set_state(key, SKIPPED, message)

    def skip_remaining(self, from_key=None, message="上游失败，已跳过"):
        """把还没跑完的节点全部标成"跳过"（失败停止时用）。

        为什么要标而不是留着灰：用户看到一片灰会以为"还没开始"，
        标成跳过后一眼就知道"这次不会跑它们了"。`from_key` 之后的（含）
        才标——它之前的都已经有结论了。
        """
        started = from_key is None
        for k in self._order:
            if not started:
                if k == from_key:
                    started = True
                else:
                    continue
            st = self._map.get(k)
            if st is not None and st.state not in FINISHED_STATES:
                self.mark_skipped(k, message)

    def end(self, ok=True):
        """整轮结束：熄灭运行标志，广播最终结果。"""
        self._running = False
        self._emit_progress()
        self.finished.emit(bool(ok))

    # ---------------- 内部 ---------------- #
    def _emit_progress(self):
        done, total = self.progress()
        self.progress_changed.emit(done, total)

    # ---------------- 报告 ---------------- #
    def summary_text(self):
        """一句话总结（状态栏 / 弹窗用），例如
        「完成 3 / 4，失败 1」。"""
        c = self.counts()
        total = len(self._order)
        if c.get(ERROR):
            return "完成 %d / %d，失败 %d" % (
                c.get(DONE, 0), total, c[ERROR])
        if self._running:
            return "执行中 %d / %d" % (self.progress()[0], total)
        return "完成 %d / %d" % (c.get(DONE, 0), total)
