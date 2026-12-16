# -*- coding: utf-8 -*-
"""project_lib_qt.detail.page —— 详情页骨架与组装。

`_DetailBase` 承载三样东西：
  ① 对外信号（onSaved / onBack）、状态常量 STATUS 与 `__init__`；
  ② 页面级通用动作（一键执行、跳页、ESC 事件过滤）；
  ③ 表单小工具（`_edit`/`_combo`/`_card` 等控件工厂）与轻提示（`_info`/`_success`）。

`ProjectDetailView` 由四个职责 mixin + 本基类组装而成，方法集合与拆分前一致。
各 mixin 的职责见其所在模块的 docstring。

（自 `project_lib_qt/detail.py` 拆分而来；对外接口由包 `__init__` 统一再导出。）
"""
from i18n import t  # i18n
import traceback

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import QFileDialog, QGridLayout, QVBoxLayout, QWidget
from qfluentwidgets import (CardWidget, ComboBox, DoubleSpinBox, InfoBar,
                            InfoBarPosition, SpinBox, StrongBodyLabel, SwitchButton)
from qt_ui_kit import (Edit, Lbl, PBtn, TTBtn, accent_text_color,
                       make_message_box, make_scroll_area)

import ui_metrics as M

from ..style import FORM_COL_GAP, FORM_CTRL_H, FORM_ICON_W, FORM_ROW_GAP
from ..widgets import FormGrid, _BtnRow, _icon
from .build import _BuildMixin
from .build_preview import _PreviewMixin
from .build_sessions import _SessionsMixin
from .groupmap import _GroupMapMixin
from .loadsave import _LoadSaveMixin
from .preview import _FramePreviewMixin
from .scan import _ScanMixin
from .tree import _TreeMixin


class _DetailBase(QWidget):
    """骨架基类：信号 / 状态 / `__init__` / 通用动作 / 表单小工具。"""

    onSaved = Signal(object)   # 保存成功，回传 project dict
    onBack = Signal()          # 返回库浏览

    STATUS = [t("进行中"), t("已完成"), t("搁置")]

    # ---- 运行进度卡（v3.1.28）--------------------------------------------- #
    # 后台队列的三个阶段（与 `pipeline_runner._ProjectWorker.sig_stage` 的 stage
    # 取值一一对应）。顺序即先后，用于识别「阶段回退 = 换了一片天区重新跑」。
    RUN_ORDER = ("filter", "align", "stack")
    RUN_STAGE_TEXT = {"filter": t("筛选识别"), "align": t("对齐"), "stack": t("叠加输出")}
    RUN_IDLE_TEXT = t("空闲")   # v3.1.221：状态只报状态，操作指引交给空态与按钮提示
    # 总进度条口径：三阶段**等权**（各占 1/3），段内按「第几帧 / 共几帧」插值。
    # 为什么等权而不是按帧数加权：三个阶段各自的 total 口径不同（筛选 / 对齐是
    # 「帧」，堆栈是「帧次」= 帧数 × 内存分带数，见 astro_gui/pipeline.py 的
    # v3.1.18 注释），拿它们算加权必然错。等权至少「三段各推进一次」的观感是对的，
    # 且不依赖任何总量假设。代价：耗时最长的堆栈段与最快的筛选段占同样宽度。
    RUN_PHASE = {"filter": 0.0, "align": 100.0 / 3.0, "stack": 200.0 / 3.0}
    RUN_SPAN = 100.0 / 3.0
    RUN_LOG_H = 64         # 消息框**最小**高 = 8 × 8（约 3 行小字）—— 8pt 栅格。
    # v3.1.38：112 → 104。左列改成「帧组 → 处理 → 输出 → 运行进度」**四张卡**之后，
    # 1920×1040 最大化下整列比正文高出 7px → 右缘挂一条极细滚动条；让日志框退 8px
    # 正好抵消（四卡总高 879 < 视口 880）。代价只是少露半行日志。
    # v3.1.52：104 → 64（用户 2026-10-17「最大化出现滚动条、成品卡条被挤下去」）。
    # 该版把输出卡的四个开关下线（省 64）+ 帧组树封顶 6 → 5 行（省 28），日志框再
    # 退 40，左列四卡合计 907 → 811 < 可视 840，最大化整页不再滚动、卡条常驻可见。
    # v3.1.54：语义由「定高」改「**最小**高」—— 运行进度卡改为吃满左列余高
    # （`_card(..., fill=True)` + `FormGrid.set_row_stretch`），日志框跟着长
    # （1920×1080 最大化约 8 行），窗口变小时缩到这个 64px 为止，再小由整页滚动兜底。
    # 所以现在它守的是**下限**而不是上限，页面高度仍不会被日志框无限顶高。

    def __init__(self, lib=None):
        super().__init__()
        self.lib = lib
        self.proj = None
        self._w = {}
        self._baseline = None      # v3.0.26：未保存修改判断基线（界面值快照）
        # v3.0.57：新建项目首次扫描后自动定「使用暗平」的一次性开关——
        # 只由 load_project(auto_scan=True) 置位，_on_scan_done 里消费并清位；
        # 已建项目不置位，用户手工设过的值不会被改。
        self._auto_calib = False
        # v3.1.2：见 load_project —— 只在「新建项目首次扫描」时为 True
        self._auto_tol = False
        # v3.0.30：封面改由页头图标按钮管理，路径存这里（不再是一个输入框控件）
        self._cover_path = ""
        # v3.1.28：运行进度卡的状态。本卡只**观察**后台队列，自己不跑流水线；
        # 下面这几个字段全部由 `pipeline_queue` 的信号驱动。
        self._run_bound = False        # 队列信号是否已绑定（惰性：主窗口队列建得比本页晚）
        self._run_stage = ""           # 当前阶段 key（filter / align / stack）
        self._run_group = {}           # 当前片号信息 {"seq","total","frames"}
        self._run_last_running = None  # 上次快照里「正在运行」的项目 id（识别换项目/换片重跑）
        self._run_done_text = ""       # 本项目上一次跑完的结论文案（给状态字用）
        self._build_ui()
        # v3.0.22：ESC 返回项目库。WidgetWithChildrenShortcut 保证只在详情页
        # 可见且焦点落在本页内时触发，不影响筛选/堆栈页的同键行为。
        try:
            from PySide6.QtGui import QKeySequence, QShortcut
            sc = QShortcut(QKeySequence("Escape"), self)
            sc.setContext(Qt.WidgetWithChildrenShortcut)
            sc.activated.connect(self.onBack.emit)
            # v3.1.225：三个高频键，沿用同一隔离口径（只在详情页有焦点时触发）。
            # 直接调按钮对应的方法，保证「按键」和「点按钮」行为完全一致。
            for _key, _slot in (("Ctrl+S", self.save),
                                ("Ctrl+Return", self._run_project),
                                ("F5", self._scan_clicked)):
                _sc = QShortcut(QKeySequence(_key), self)
                _sc.setContext(Qt.WidgetWithChildrenShortcut)
                _sc.activated.connect(_slot)
        except Exception:
            pass


    def _run_project(self, mode="all", only=None):
        """v3.0.16：保存当前编辑并把本项目提交主程序串联运行。

        先 collect_to_project 把界面值写回 self.proj（含 raw_dir / 帧组 / 筛选三档 /
        对齐堆栈参数 / 输出目录），再交给主窗口 run_project_from_library 串联
        筛选→对齐→堆栈。

        Args（v3.1.74 新增）:
            mode: `"all"` 全部重做（默认）/ `"changed"` 只做有变化的天区 /
                `"only"` 只做 `only` 里那几个组号。
            only: 组号集合（`stackable_groups` 的 seq，从 1 起）。
        """
        if self.proj is None:
            return
        self.collect_to_project()
        app = None
        if self.lib is not None:
            app = getattr(self.lib, "app", None)
        if app is None:
            app = self.window()
        if app is None or not hasattr(app, "run_project_from_library"):
            try:
                InfoBar.error(t("无法执行"), t("未找到主窗口运行入口"), duration=2200,
                              position=InfoBarPosition.TOP, parent=self)
            except Exception:
                pass
            return
        # v3.1.28：跑之前先把「运行进度」卡清零并开始观察队列 —— 提交后队列立刻
        # 发快照，本卡才接得住（信号是惰性绑定的，见 _ensure_run_bound）。
        try:
            self._ensure_run_bound()
            self._reset_run_view()
        except Exception:
            traceback.print_exc()
        app.run_project_from_library(self.proj, mode=mode, only=only)

    # ---------------- 运行进度卡（v3.1.28） ---------------- #
    #
    # 设计前提（看一眼就能明白为什么这么绕）：
    #   · 主窗口的 `pipeline_queue` 建在 ProjectLibraryPage **之后**（见
    #     astro_gui/mainwindow.py 的构造顺序）→ 详情页构造时它还不存在，所以
    #     信号只能**惰性绑定**：每次显示本页 / 载入项目 / 点一键执行时都试一次。
    #   · 队列可能同时在跑**别的**项目，故所有槽第一件事就是按项目 id 过滤。
    #   · 本卡与左下角的浮动进度卡并存但职责不同：浮动卡看全局队列（谁在跑、谁
    #     在排队），本卡看「我这个项目跑到哪了」，消息也只留本项目本次的。
    def _run_app(self):
        """主窗口（与 `_run_project` 同一套取法，保持一条路径）。"""
        app = getattr(self.lib, "app", None) if self.lib is not None else None
        return app if app is not None else self.window()

    def _run_queue(self):
        """主窗口的后台处理队列；不可用时返回 None（离屏自检里就没有）。"""
        app = self._run_app()
        return getattr(app, "pipeline_queue", None) if app is not None else None

    def _run_pid(self):
        """当前详情页展示的项目 id（字符串；没有项目时为空串）。"""
        return str((self.proj or {}).get("id") or "")

    def _ensure_run_bound(self):
        """惰性绑定后台队列信号。绑上了返回 True；队列还不存在返回 False（下次再试）。"""
        if self._run_bound:
            return True
        q = self._run_queue()
        if q is None:
            return False
        try:
            q.sig_snapshot.connect(self._on_run_snapshot)
            q.sig_stage.connect(self._on_run_stage)
            q.sig_log.connect(self._on_run_log)
            q.sig_group.connect(self._on_run_group)
            # ★ v3.1.136：一片天区出完图 → 刷新漂移图的成品贴图（用户 2026-10-26 要求）
            try:
                q.sig_group_done.connect(self._on_group_done)
            except AttributeError:
                pass                # 老队列没有这个信号：只是不自动刷新，不影响其它
            q.sig_project_done.connect(self._on_run_done)
        except Exception:
            traceback.print_exc()
            return False
        self._run_bound = True
        return True

    def showEvent(self, ev):
        """每次显示详情页时补绑队列信号，并按队列现状校正状态字（v3.1.28）。

        补绑是必须的：本页可能在主窗口队列建好之前就被构造过。校正也是必须的：
        用户离开本页期间别的项目可能在跑，回来时状态字不能还停在旧结论上。
        """
        super().showEvent(ev)
        try:
            if self._ensure_run_bound():
                self._sync_run_state()
                self._refill_run_log()
        except Exception:
            traceback.print_exc()
        # v3.1.47：每次进页面按记住的比例铺一遍两列（之前设置过 / 拖过才不是默认）
        try:
            self._cols_init()
        except Exception:
            traceback.print_exc()

    # ---- 队列信号槽 ---- #
    def _refill_run_log(self):
        """回到详情页时把本项目**已有的**运行日志补回卡片（v3.1.126）。

        ★ 用户 2026-10-26：离开详情页再回来，运行进度卡里的日志行全没了 —— 卡片只认
        队列**新发**的信号，历史一条都不留。队列那边现在按项目存了最近 400 行
        （`ProjectPipelineQueue.log_history`），这里补一次。
        """
        q = self._run_queue()
        fn = getattr(q, "log_history", None)
        if not callable(fn):
            return
        try:
            if self.run_log.blockCount() > 2:
                return          # 本页一直开着、日志还在 → 别重复塞一遍
            pid = self._run_pid()
            if not pid:
                return
            lines = fn(pid) or []
            if not lines:
                return
            self.run_log.setPlainText("\n".join(lines))
            sb = self.run_log.verticalScrollBar()
            sb.setValue(sb.maximum())
        except Exception:
            traceback.print_exc()

    def _on_run_snapshot(self, items):
        """队列快照变了：判断本项目是在跑、在排队、还是没它的事。"""
        items = list(items or [])
        running = next((x for x in items if x.get("state") == "running"), None)
        rid = str(running.get("id") or "") if running else ""
        if rid != self._run_last_running:
            # 「正在跑的项目换人了」。⚠️ 只在 **rid 非空**（＝真有项目开跑）时归零：
            # 队列跑空时也会发一次空快照，而它紧跟在 sig_project_done **之后**
            # （见 pipeline_runner.ProjectPipelineQueue._finish）—— 那时若无脑归零，
            # 刚被 _on_run_done 补满的进度条会被立刻打回 0，成功也看着像没跑完。
            if rid:
                self._run_stage = ""
                self._run_group = {}
                self._set_run_bar(0)
            self._run_last_running = rid
        self._sync_run_state()

    def _on_run_stage(self, pid, stage, i, total):
        """阶段进度：更新状态字与总进度条（本项目才认）。"""
        if str(pid or "") != self._run_pid():
            return
        stage = str(stage or "")
        if stage not in self.RUN_ORDER:
            return
        # 阶段回退（叠加输出 → 筛选识别）= 一键执行换了下一片天区重新从头跑，
        # 进度条归零重来；否则进度条会接着上一片的尾巴往前走（与浮动卡同一判据）。
        if (self._run_stage in self.RUN_ORDER
                and self.RUN_ORDER.index(stage) <= self.RUN_ORDER.index(self._run_stage)):
            self._set_run_bar(0)
        self._run_stage = stage
        i, total = int(i or 0), int(total or 0)
        label = self.RUN_STAGE_TEXT.get(stage, stage)
        if total > 0:
            ratio = min(1.0, max(0.0, float(i) / float(total)))
            if stage == "stack":
                # 堆栈段的 i/total 是「帧次」（帧数 × 内存分带数，引擎 v1.24.0 起），
                # 标「帧」或「条带」都是错的 → 一律报百分比（同浮动卡 v3.1.18 的处理）。
                text = t("%s中 %d%%") % (label, int(round(ratio * 100)))
            else:
                text = t("%s中 %d/%d 帧") % (label, i, total)
        else:
            # total 还没报上来（如筛选刚开跑那一发 (0, 0)）：只报阶段名。
            ratio = 0.0
            text = t("%s中…") % label
        g = self._run_group or {}
        if int(g.get("total") or 0) > 1:
            # 多片天区：带上片号，否则看不出「现在跑的是哪一片」
            text += t("（第 %d/%d 片天区）") % (int(g.get("seq") or 0), int(g["total"]))
        self._set_run_text(text)
        self._set_run_bar(self.RUN_PHASE.get(stage, 0.0) + self.RUN_SPAN * ratio)
        self._set_stop_visible(True)

    def _on_run_group(self, pid, info):
        """进入新的一片天区：记下片号（状态字由 _on_run_stage 带出来）。"""
        if str(pid or "") != self._run_pid():
            return
        self._run_group = dict(info or {})

    def _on_run_log(self, pid, line):
        """一行运行消息：只收本项目的，追加到消息框并滚到底。"""
        if str(pid or "") != self._run_pid():
            return
        txt = str(line or "").rstrip()
        if not txt:
            return
        try:
            self.run_log.appendPlainText(txt)
            sb = self.run_log.verticalScrollBar()
            sb.setValue(sb.maximum())
        except Exception:
            traceback.print_exc()

    def _on_group_done(self, pid, seq):
        """一片天区出完图 → 立刻刷新漂移图的成品贴图（v3.1.136）。

        用户 2026-10-26：「跑完一个天区，就自动刷新一次」。多片天区走这条；
        单片天区没有「一片」的概念，由 `_on_run_done()` 收尾时补一次。
        """
        if str(pid or "") != self._run_pid():
            return
        # v3.1.179：这一片真出了图 → 撤掉它的「本轮新增 N 帧」标记
        #   （`sig_group_done` 只在 `outs` 非空时才发，所以失败不会走到这里）
        try:
            fn_clr = getattr(self, "_clear_scan_added", None)
            if callable(fn_clr):
                fn_clr(seq)
        except Exception:
            traceback.print_exc()
        fn = getattr(self, "refresh_groupmap_products", None)
        if not callable(fn):
            return
        try:
            fn(quiet=True)
        except Exception:
            traceback.print_exc()

    def _on_run_done(self, pid, ok, msg, extra=None):
        """本项目跑完（成功 / 失败 / 中止都走这里）。"""
        if str(pid or "") != self._run_pid():
            return
        msg = str(msg or (t("完成") if ok else t("已中止")))
        self._run_done_text = msg if ok else (t("未完成 —— ") + msg)
        self._run_group = {}
        self._run_stage = ""
        self._set_run_text(self._run_done_text)
        if ok:
            self._set_run_bar(100)      # 成功才补满；失败/中止就停在断点处（不假装跑完）
        self._set_stop_visible(False)
        try:
            self.run_log.appendPlainText(("✓ " if ok else "✗ ") + self._run_done_text)
        except Exception:
            pass
        # 跑完自动刷新左栏成品预览 —— 新出的图立刻出现在切换卡条里，不必手动翻页
        try:
            self.refresh_preview()
        except Exception:
            traceback.print_exc()
        # ★ v3.1.136：漂移图的成品贴图也刷一次 —— 多片天区在每片出完时就刷过了，
        #   这里兜住**单片天区**（它走「整目录单次」路径，没有 sig_group_done）。
        fn = getattr(self, "refresh_groupmap_products", None)
        if callable(fn):
            try:
                fn(quiet=True)
            except Exception:
                traceback.print_exc()
        # v3.1.74：刚跑完的这几组已经不是「有新素材」了 → 重算标记、把红底清掉。
        # 延后 600ms 让完成提示先出来；千帧项目这一步要几百毫秒（要重新聚一次组）。
        QTimer.singleShot(600, self._refresh_after_run)

    def _refresh_after_run(self):
        """跑完重算「哪几组有变化」、重刷行底色、刷新项目摘要（v3.1.74 / v3.1.77）。"""
        if self.proj is None:
            return
        try:
            self._refresh_group_flags((self.proj or {}).get("sessions") or [])
            self._paint_group_flags()
            # v3.1.77：刚出了新成品 → 摘要里的「堆栈累计」要跟着变。
            # `_summary_data()` 的缓存键含输出目录 mtime，新文件落地后自动失效。
            self._refresh_inherit_hint()
        except Exception:
            traceback.print_exc()

    def _stop_run(self):
        """卡上的「停止」：取消本项目这次运行（排队中直接抽掉，在跑到断点退出）。"""
        pid, q = self._run_pid(), self._run_queue()
        if not pid or q is None:
            return
        try:
            res = q.cancel(pid)
        except Exception:
            res = None
        if res == "removed":
            self._run_done_text = ""
            self._set_run_text(t("已取消排队"))
            self._set_run_bar(0)
            self._set_stop_visible(False)
        elif res == "stopping":
            self._set_run_text(t("正在停止…（当前断点处退出）"))
            try:
                self.b_stop_run.setEnabled(False)   # 防连点；跑完/取消时统一复位
            except Exception:
                pass

    # ---- 小工具 ---- #
    def _sync_run_state(self):
        """按队列现状刷新状态字与停止按钮（**不动消息框**）。"""
        pid = self._run_pid()
        q = self._run_queue()
        items = []
        if q is not None:
            try:
                items = list(q.snapshot() or [])
            except Exception:
                items = []
        running = next((x for x in items if x.get("state") == "running"), None)
        pos = 0
        if q is not None and pid:
            try:
                pos = int(q.position_of(pid) or 0)
            except Exception:
                pos = 0
        if running is not None and str(running.get("id") or "") == pid:
            # 「正在跑哪一阶段」只能等下一个 sig_stage 才知道；此处先给个不骗人的说法。
            _s = self.RUN_STAGE_TEXT.get(self._run_stage, "") if self._run_stage else ""
            self._set_run_text((t("%s中…") % _s) if _s else t("运行中…"))
            self._set_stop_visible(True)
        elif pos >= 2:
            self._set_run_text(t("排队中，第 %d 位") % (pos - 1))
            self._set_stop_visible(True)
        elif self._run_done_text:
            self._set_run_text(self._run_done_text)
            self._set_stop_visible(False)
        else:
            self._set_run_text(self.RUN_IDLE_TEXT)
            self._set_stop_visible(False)

    def _reset_run_view(self):
        """载入项目 / 提交运行前调用：清空消息框并把状态对齐到队列现状。"""
        self._run_stage = ""
        self._run_group = {}
        self._run_done_text = ""
        try:
            self.run_log.clear()
        except Exception:
            pass
        self._set_run_bar(0)
        self._sync_run_state()

    def _set_run_text(self, text):
        try:
            self.run_state.setText(str(text))
        except Exception:
            pass

    def _set_run_bar(self, value):
        """总进度条取值（0 ~ 100，越界自动夹住）。

        用 round 而不是截断：状态字里堆栈段报的就是四舍五入口径的百分比，
        两处取整方式不一致时会出现「字说 39% 条子停在 38」。
        """
        try:
            self.run_bar.setValue(int(round(max(0.0, min(100.0, float(value))))))
        except Exception:
            pass

    def _set_stop_visible(self, visible):
        try:
            self.b_stop_run.setEnabled(True)     # 「正在停止…」时置灰过，这里统一复位
            self.b_stop_run.setVisible(bool(visible))
        except Exception:
            pass

    def _goto(self, key):
        """旧接口保留（v3.0.24 单页布局后不再翻页）：滚动回顶部并刷新继承摘要。"""
        if key == "process":
            self._refresh_inherit_hint()

    def eventFilter(self, obj, ev):
        """v3.0.22：面包屑「项目库 /」点击 → 返回项目库。"""
        if obj is getattr(self, "crumb_lib", None):
            try:
                from PySide6.QtCore import QEvent
                if ev.type() == QEvent.MouseButtonRelease:
                    self.onBack.emit()
                    return True
            except Exception:
                pass
        return super().eventFilter(obj, ev)

    # ---------------- 表单小工具 ---------------- #
    def _edit(self, key, text="", placeholder=None):
        e = Edit(text or "", self, placeholder=placeholder)
        e.setFixedHeight(FORM_CTRL_H)     # v3.0.27：控件高度全页统一
        self._w[key] = e
        return e

    def _combo(self, key, items, current=None):
        c = ComboBox(self)
        c.addItems(list(items))
        c.setFixedHeight(FORM_CTRL_H)
        if current is not None:
            c.setCurrentText(str(current))
        self._w[key] = c
        return c

    def _spin(self, key, value=0, lo=0, hi=1000000):
        s = SpinBox(self)
        s.setRange(int(lo), int(hi))
        s.setValue(int(value or 0))
        s.setFixedHeight(FORM_CTRL_H)
        self._w[key] = s
        return s

    def _dspin(self, key, value=0.0, lo=-999.0, hi=99999.0, dec=1):
        s = DoubleSpinBox(self)
        s.setRange(float(lo), float(hi))
        s.setDecimals(int(dec))
        s.setValue(float(value or 0.0))
        s.setFixedHeight(FORM_CTRL_H)
        self._w[key] = s
        return s

    def _switch(self, key, checked=False):
        sw = SwitchButton(self)
        sw.setChecked(bool(checked))
        # v3.0.27：状态由药丸表达，标签在标签列，不再重复。
        # v3.0.32：onText / offText 是另外两个属性，只清 text 会在胶囊内留下
        # 「On」「Off」，40px 宽装不下被切字（详见 FormGrid._fit 注释）。
        sw.setText("")
        sw.setOnText("")
        sw.setOffText("")
        self._w[key] = sw
        return sw

    def _card(self, title, builder, pairs=1, fill=False):
        """卡片容器：标题 + 表单栅格（v3.0.27）。

        fill（v3.1.54）：True = 卡片吃满父布局分给它的高度、栅格一并拉伸
        （运行进度卡用：日志区要「窗口多大就显示多少行」）。默认 False 保持原
        行为 —— 余量补在卡尾、表单贴顶。

        pairs = 该卡每行放几组「标签 + 控件」（概览/器材/校准 = 1，处理/输出 = 2）。
        同一张卡的所有行共用一套列，标签右缘 / 控件左缘 / 控件右缘三类对齐由
        布局保证，不再依赖人工宽度常量。
        """
        card = CardWidget(self)
        v = QVBoxLayout(card)
        # v3.0.29 8pt 栅格：卡片内边距 PAD_CARD(12,8,12,8)——上下留白(8)大于
        # 行距(4)，卡片内容因此「贴边比行间松」，与卡片背景/圆角叠加成分组线索。
        v.setContentsMargins(*M.PAD_CARD)
        v.setSpacing(M.TITLE_GAP)
        t = Lbl(StrongBodyLabel, title, card)
        t.setStyleSheet("color:%s;" % accent_text_color())
        v.addWidget(t)
        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(FORM_COL_GAP)
        grid.setVerticalSpacing(FORM_ROW_GAP)
        v.addLayout(grid, 1 if fill else 0)
        builder(FormGrid(grid, card, pairs=pairs))
        if not fill:
            # 行有余量的卡片（如校准只有 6 行）：表单留在顶部，余量补在卡尾，
            # 否则 QVBoxLayout 会把整块表单往下推，与旁边卡片第一行错位（v3.0.27）
            v.addStretch(1)
        return card

    def _btn(self, text, icon, width, primary=False, tip=None):
        """行内文字按钮：固定尺寸，绝不参与拉伸（旧版按钮被抻成条的根因）。

        v3.1.218：宽度给一个「按控件自己的 sizeHint」的下限 —— 各调用点传的常量是
        照**最初那两个字**估的，一旦按钮在运行时改名（「扫描」→「重新扫描」）或换
        字体 / 缩放，就裁字。只放宽不缩窄：原来够宽的按钮尺寸一个像素都不变。
        """
        b = PBtn(text, _icon(icon), primary=primary, parent=self)
        try:
            _want = int(b.sizeHint().width())
        except Exception:
            _want = 0
        b.setFixedSize(max(int(width), _want), FORM_CTRL_H)
        if tip:
            b.setToolTip(tip)
        return b

    def _ibtn(self, icon, tip, slot):
        """行内图标按钮（选目录 / 选文件）：与输入框同高、定宽。"""
        b = TTBtn(_icon(icon), parent=self)
        b.setObjectName("formIconBtn")      # v3.0.27：供自检定位
        b.setFixedSize(FORM_ICON_W, FORM_CTRL_H)
        b.setToolTip(tip)
        b.clicked.connect(slot)
        return b


    def _set_elided(self, label, text, width=290):
        """单行小字：超宽用省略号，全文进 tooltip（省高度）。"""
        try:
            label.setText(label.fontMetrics().elidedText(str(text), Qt.ElideRight, width))
            label.setToolTip(str(text))
        except Exception:
            label.setText(str(text))

    def _tip(self, widget, text):
        if text:
            widget.setToolTip(text)

    def _dir_box(self, key, tip=None):
        """目录字段：输入框 + 定宽图标按钮，整体占满控件列。"""
        e = self._edit(key)
        if tip:
            e.setToolTip(tip)
        b = self._ibtn("FOLDER", t("选择目录"), lambda: self._pick_dir(e))
        return _BtnRow(self, e, [b])

    def _pick_dir(self, edit):
        d = QFileDialog.getExistingDirectory(self, t("选择目录"))
        if d:
            edit.setText(d)

    def _pick_cover(self):
        """封面图标按钮：选一张图（或单帧 FITS）作为项目封面（v3.0.30）。

        旧版封面是「输入框 + 文件夹图标」两件套占一整行，界面原始；现在收成页头
        设备名右侧的一个图标按钮，点一下直接开文件框。封面优先级仍是
        「自定义封面 → 输出目录最新成片 → 程序化星空占位」。
        """
        filt = (t("图片 (*.png *.jpg *.jpeg *.tif *.tiff *.bmp *.webp);;"
                "FITS 单帧 (*.fits *.fit *.fts);;所有文件 (*.*)"))
        f, _ = QFileDialog.getOpenFileName(self, t("选择封面图"), self._cover_path or "", filt)
        if f:
            self._cover_path = f
            self._refresh_cover_hint()

    def _msgbox(self, title, text, yes=None, cancel=None, hide_cancel=False):
        """本页统一的 MessageBox 构造入口（v3.0.67：不再裸写 MessageBox）。

        需自定义按钮文案 / 加第三按钮的弹窗走这里；一步封装够用的走
        qt_ui_kit 的 ask / warn / err / info 转发方法。
        """
        return make_message_box(title, text, self, yes=yes, cancel=cancel,
                                hide_cancel=hide_cancel)

    def _scroll(self, inner):
        # v3.0.67：改用全项目统一的滚动框入口（qt_ui_kit.make_scroll_area）——
        # 此前这里是 Qt 原生 QScrollArea，滚动条是系统粗条 + 上下箭头按钮，
        # 与筛选页 / 堆栈页的 Fluent 细条不一致（用户实测报「项目页滚动条样式
        # 和另外两页不一样」）。Fluent ScrollArea 自带主题适配，不再需要
        # make_scroll_theme_aware。
        sc = make_scroll_area(self, inner)
        return sc


    def _info(self, title, content, ms=2500):
        """弹一条 InfoBar 提示（统一出口，失败静默）。"""
        try:
            InfoBar.info(title, content, duration=ms,
                         position=InfoBarPosition.TOP, parent=self)
        except Exception:
            pass

    def _success(self, title, content, ms=3000):
        try:
            InfoBar.success(title, content, duration=ms,
                            position=InfoBarPosition.TOP, parent=self)
        except Exception:
            pass


class ProjectDetailView(_BuildMixin, _PreviewMixin, _SessionsMixin, _ScanMixin,
                        _TreeMixin, _LoadSaveMixin, _GroupMapMixin,
                        _FramePreviewMixin, _DetailBase):
    """单个项目的详细配置（v3.0.30 结构重构；v3.1.27 下栏分栏；**v3.1.36 左右两列**；
    **v3.1.38 预览卡改三个头切换 + 输出卡移入左列**）。

    页头保留「返回 / 面包屑 / 项目名 / 改名 / 器材 / 封面 / 统计」，正文**左右两列**：

      · **左列** = 「帧组」（目录行 + 分组树，树高封顶 6 行）→「处理」→「输出」
        →「运行进度」；
      · **右列** = 「预览」一张卡，顶部三个卡片头切换 **原始帧预览 / 漂移图预览 /
        成品图预览**，三个视图都吃满整张卡。

    处理卡自身拆成「常显四项 + 高级参数折叠区」（详见 `build._page_process`）。
    底栏 = 保存 + 一键执行本项目。

    方法按职责分散在六个 mixin（各自模块 docstring 已注明），本类只负责组装；
    对调用方而言 `ProjectDetailView` 的方法集合与拆分前完全一致。
    """
