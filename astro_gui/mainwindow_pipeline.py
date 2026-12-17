# -*- coding: utf-8 -*-
"""astro_gui.mainwindow_pipeline —— 主窗口里「一键执行 / 手动执行」那一路的回调与提示。

（v3.1.134 自 `mainwindow.py` 拆出；正文逐行搬运，逻辑未改。）

包含：流水线项目的名字/输出目录推断、到「资源管理器」打开产物、逐条 InfoBar 提示、
批次汇总计数、项目完成回调，以及「从项目库直接跑」与「手动筛选」的入口。
这些方法的共同点是**都跟执行结果打交道**，与窗口布局、主题、几何互不相干，
所以独立成 mixin，由 `MainWindow` 组装。
"""
from i18n import t  # i18n
import os
import subprocess
import sys
import traceback

from qfluentwidgets import FluentIcon, InfoBar, InfoBarPosition

from qt_ui_kit import TTBtn


class _PipelineHostMixin:
    """执行结果回调：改名/开目录/提示/汇总/直达筛选与堆栈。"""

    def _on_input_changed(self):
        # v3.0.7：①页目录变化 → 同步给②页「指定目录」+ 刷新②页可用帧统计。
        # 原先只在②页「帧来源＝指定目录且输入框为空」时才同步，而默认档位是
        # 「识别结果 OK 帧」，于是目录永远带不过去；是否覆盖由 sync_from_filter()
        # 内部判断（用户手工挑过目录就不动）。
        path = self.filter_page.input_path()
        if self.stack_page is not None:
            try:
                self.stack_page.sync_from_filter(path)
                self.stack_page.refresh_source_info()
            except Exception:
                pass

    # ------------------------------------------------------------------ #
    # v3.0.79 自动封面更新（一键执行 / 手动堆栈成功后）
    # ------------------------------------------------------------------ #
    # ------------------------------------------------------------------ #
    # v3.0.99 完成提示（逐条 InfoBar + 批次汇总）
    # ------------------------------------------------------------------ #
    def _batch_reset_toast_tally(self):
        """开新一批前的统计复位：本批成功 / 中止（含失败）各几个、已通知几个。"""
        self._toast_batch_total = 0
        self._toast_batch_ok = 0
        self._toast_batch_bad = 0
        self._toast_batch_active = True    # 本批是否还在进行（最后一项未完成时不清零）

    def _pipeline_name_of(self, pid):
        """按 pid 从队列快照里取项目名；快照里没有（刚跑完就出队）时退回缓存。"""
        try:
            for _x in self.pipeline_queue.snapshot():
                if _x.get("id") == pid:
                    return _x.get("name") or ""
        except Exception:
            pass
        return (getattr(self, "_toast_name_cache", None) or {}).get(str(pid), "")

    def _pipeline_outdir_of(self, pid):
        """按 pid 取该项目的**输出目录**（给完成提示里的「打开输出目录」按钮用）。

        优先现查项目库（用户可能在排队期间改了输出目录），查不到再退回提交时
        缓存的（v3.1.4，同 `_toast_name_cache` 的理由：完成瞬间项目已出队）。
        取不到 / 空 → 返回 ""，提示条就不显示那个图标。
        """
        want = str(pid or "")
        if want:
            try:
                lst = getattr(self.library_page, "projects", None) or []
                for p in lst:
                    if str((p or {}).get("id") or "") == want:
                        d = str((((p or {}).get("output") or {})
                                 .get("dir")) or "").strip()
                        if d:
                            return d
            except Exception:
                pass
        return (getattr(self, "_toast_outdir_cache", None) or {}).get(want, "")

    def _open_path_in_explorer(self, folder):
        """用系统文件管理器打开目录（v3.1.4）。目录不存在时给人话提示。"""
        folder = (folder or "").strip()
        if not folder:
            return
        if not os.path.isdir(folder):
            try:
                InfoBar.warning(t("目录不存在"),
                                t("输出目录找不到了（可能还没生成或已被移动）：\n%s")
                                % folder, duration=3200,
                                position=InfoBarPosition.TOP, parent=self)
            except Exception:
                pass
            return
        try:
            if sys.platform.startswith("win"):
                os.startfile(folder)          # noqa: S606 —— Windows 资源管理器
            elif sys.platform == "darwin":
                subprocess.Popen(["open", folder])
            else:
                subprocess.Popen(["xdg-open", folder])
        except Exception:
            try:
                InfoBar.warning(t("打开失败"), t("无法打开目录：\n%s") % folder,
                                duration=3200, position=InfoBarPosition.TOP,
                                parent=self)
            except Exception:
                pass

    def _toast_add_open_dir_btn(self, bar, pid):
        """往完成提示条右侧塞一个「打开输出目录」文件夹图标（v3.1.4）。

        实现依据：qfw 1.11.3 的 `InfoBar` 内部有一个**空的 `widgetLayout`**
        （横向模式下位于正文右边、关闭按钮左边），且自带公开方法
        `addWidget(widget)` —— 正好是留给自定义控件的槽位。所以这里把 `InfoBar`
        工厂方法的返回值接住，再 `addWidget` 一个文件夹图标即可，外观与原生一致。

        取不到输出目录 → 不塞按钮（免得点了个空）。
        """
        out_dir = self._pipeline_outdir_of(pid)
        if not out_dir:
            return
        try:
            btn = TTBtn(FluentIcon.FOLDER, bar)
            btn.setToolTip(t("打开输出目录\n%s") % out_dir)
            try:
                btn.setToolTipDuration(4000)
            except Exception:
                pass
            btn.clicked.connect(
                lambda _=False, d=out_dir: self._open_path_in_explorer(d))
            bar.addWidget(btn)
        except Exception:
            pass

    def _on_pipeline_done_toast(self, pid, ok, msg, extra=None):
        """队列里一个项目结束 → 弹一条 InfoBar；本批全部跑完再补一条汇总。

        与卡片摘要行的分工：**卡片报「当前在跑什么」（状态位，会被覆盖），
        本槽报「谁完成了」（事件流，逐条不丢）**。此前只有前者，多个项目排队时
        前几个的完成根本看不到（用户反馈）。
        """
        if not hasattr(self, "_toast_batch_active"):
            self._batch_reset_toast_tally()

        # 名字：先用快照，快照里已出队就靠缓存（完成瞬间 _finish 已 _emit_snapshot，
        # 所以这里多半取不到，缓存由 ② 的 enqueue 侧在提交时就写好）
        name = self._pipeline_name_of(pid) or t("未命名项目")

        # 耗时（队列 v3.0.99 起给；缺失就不报）
        secs = None
        try:
            secs = (extra or {}).get("secs")
        except Exception:
            secs = None
        dur = ""
        if isinstance(secs, (int, float)) and secs >= 0:
            _m = int(round(secs / 60.0))
            dur = (t("　耗时 %d 分") % _m) if _m >= 1 else (t("　耗时 %d 秒") % int(round(secs)))

        # 三态：成功 / 已中止 / 失败。stopped 与 ok=False 都走 warning 档，
        # 但文案区分开 —— 「中止」是用户主动停的，「失败」是有错。
        _low = str(msg or "")
        stopped = (t("中止") in _low) or (t("停止") in _low)
        if ok:
            title = t("✓ %s 已完成") % name
            body = (_low or t("处理完成")) + dur
            cls, pos = InfoBar.success, InfoBarPosition.TOP
        elif stopped:
            title = t("■ %s 已中止") % name
            body = (_low or t("已中止")) + dur
            cls, pos = InfoBar.warning, InfoBarPosition.TOP
        else:
            title = t("✗ %s 失败") % name
            body = (_low or t("处理失败")) + dur
            cls, pos = InfoBar.error, InfoBarPosition.TOP

        try:
            _bar = cls(title, body, duration=6000, position=pos, parent=self)
            # v3.1.4：项目名右边加一个「打开输出目录」文件夹图标（只有**完成**才给；
            # 中止 / 失败时输出目录多半不完整，不给入口，免得误导）。
            if ok and _bar is not None:
                self._toast_add_open_dir_btn(_bar, pid)
        except Exception:
            pass

        # 批次统计
        self._toast_batch_total += 1
        if ok:
            self._toast_batch_ok += 1
        else:
            self._toast_batch_bad += 1

        # 本批最后一项：队列已空 → 补一条汇总，然后复位统计。
        # 判据用「队列里还有没有活」而不是计数，因为同一批可能被中途加塞。
        try:
            still_busy = bool(self.pipeline_queue.busy())
        except Exception:
            still_busy = False
        n_pend = 0
        try:
            n_pend = len([x for x in self.pipeline_queue.snapshot()
                          if x.get("state") == "pending"])
        except Exception:
            n_pend = 0
        if not still_busy and n_pend == 0 and self._toast_batch_total > 0:
            # 只在「本批不止一个」时才汇总，单项目完成不必再重复报一次
            if self._toast_batch_total > 1:
                _body = t("本批 %d 个项目已完成") % self._toast_batch_total
                if self._toast_batch_bad:
                    _body += t("（%d 成功 / %d 中止或失败）") % (
                        self._toast_batch_ok, self._toast_batch_bad)
                try:
                    InfoBar.info(t("本批处理结束"), _body, duration=5200,
                                 position=InfoBarPosition.TOP, parent=self)
                except Exception:
                    pass
            self._toast_batch_active = False

    def _on_pipeline_project_done(self, pid, ok, msg, extra=None):
        """一键执行队列里某个项目结束（`sig_project_done`）→ 成功才更新封面。

        **判定与执行都不在本文件**：`library_page.refresh_auto_cover_for_project`
        内部走 `pm.auto_cover_plan()`（保留自定义封面 / 跳过 / 更新三选一）。
        """
        if not ok:
            return
        fn = getattr(self.library_page, "refresh_auto_cover_for_project", None)
        if not callable(fn):
            return
        try:
            fn(pid)
        except Exception:
            traceback.print_exc()

    def _on_manual_stack_done(self, out_dir):
        """栈页手动堆栈成功出片 → 按**输出目录**反查项目并更新封面。

        栈页是独立页面、不知道"当前项目"是谁，所以只能按成品落点反查
        （`refresh_auto_cover_for_out_dir`）。找不到匹配项目就什么都不做。
        """
        if not out_dir:
            return
        fn = getattr(self.library_page, "refresh_auto_cover_for_out_dir", None)
        if not callable(fn):
            return
        try:
            fn(out_dir)
        except Exception:
            traceback.print_exc()

    def run_project_from_library(self, proj, mode=None, only=None):
        """v3.0.24：一键执行本项目 → 后台队列执行（不跳页、不占页面 worker）。

        v3.0.16～v3.0.23 是「页面驱动」：把参数写进筛选/堆栈页、跳页、串联
        两个页面的 worker。v3.0.24 起改为独立后台执行器（pipeline_runner）：
        直接调识别/堆栈引擎，FIFO 串行队列，用户可连续提交多个项目排队处理，
        期间照常使用各页面。进度统一由左下角 PipelineCard 呈现。

        筛选输入目录只认帧组页「原始素材目录」（raw_dir，用户输入的最顶层
        地址；子文件夹递归由引擎处理，GUI 不做目录推断）。

        Args（v3.1.74 新增）:
            mode: `"all"`（默认，全部重做）/ `"changed"`（只做有变化的）/
                `"only"`（只做 `only` 里那几个组号）。
            only: mode="only" 时要跑的组号集合（帧组表所在组的 `seq`）。
        """
        if not isinstance(proj, dict):
            return
        raw = (proj.get("raw_dir") or "").strip()
        if not raw or not os.path.isdir(raw):
            try:
                InfoBar.error(t("缺少素材目录"),
                              t("请先在项目『帧组』区设置素材目录（最顶层文件夹）"),
                              duration=3000, position=InfoBarPosition.TOP,
                              parent=self)
            except Exception:
                pass
            return
        name = proj.get("name") or t("未命名")
        # v3.0.99：本批统计复位 + 缓存项目名 —— 完成瞬间该项目已出队，
        # 快照里取不到名字，只能提交时就记下来。队列每次真的跑空即视作新一批。
        if not getattr(self, "_toast_batch_active", False):
            self._batch_reset_toast_tally()
        if not hasattr(self, "_toast_name_cache"):
            self._toast_name_cache = {}
        if proj.get("id"):
            self._toast_name_cache[str(proj.get("id"))] = name
            # v3.1.4：同理由，把**输出目录**也提前缓存 —— 完成提示里那个
            # 「打开输出目录」图标按钮要用它。取不到就存空串，界面按「不显示图标」处理。
            try:
                _od = str(((proj.get("output") or {}).get("dir")) or "").strip()
            except Exception:
                _od = ""
            if not hasattr(self, "_toast_outdir_cache"):
                self._toast_outdir_cache = {}
            self._toast_outdir_cache[str(proj.get("id"))] = _od
        pos = self.pipeline_queue.enqueue(proj, mode=(mode or "all"), only=only)
        self.pipeline_card.reset_progress()
        self.pipeline_card.show_card()
        _mode_txt = {"changed": t("只做有变化的天区"),
                     "only": t("只做选中的天区")}.get(str(mode or "all"), t("全部天区"))
        try:
            if pos <= 1:
                InfoBar.info(t("开始执行"),
                             t("「%s」已开始自动处理（%s）：筛选识别 → 对齐 → 堆栈")
                             % (name, _mode_txt),
                             duration=2600, position=InfoBarPosition.TOP, parent=self)
            else:
                InfoBar.info(t("已加入队列"),
                             t("「%s」排队第 %d 位，前一个项目完成后自动开始")
                             % (name, pos - 1),
                             duration=2600, position=InfoBarPosition.TOP, parent=self)
        except Exception:
            pass

    def open_manual_screen(self, files, label="", proj=None, groups=None):
        """帧组右键「手动筛选」的统一入口（v3.1.86）。

        把一组的素材清单交给「② 筛选识别」页并切过去。**不自动开始识别** ——
        由用户在那一页确认档位、看总帧数之后再点「开始」（2026-10-23 定的 B 案）。

        Args:
            files: 帧文件完整路径列表。
            label: 摘要文案（「项目名 · 第5片 · 74 帧」），显示在筛选页占位与状态栏。
            proj : 归属项目 dict；筛选页跑完后据此把结论合并写回。
            groups: 归属组号（只用于提示）。

        Returns:
            收下的文件数；筛选页缺席 / 正在跑 / 切页被「是否保存」取消 → 0。

        ⚠️ 先切页、再填素材：`_switch_page()` 里会问「详情页有改动是否保存」，
        用户点了取消就不该把素材灌进去（否则他被留在详情页，素材却已经换了）。
        """
        fp = getattr(self, "filter_page", None)
        if fp is None:
            return 0
        # ★ v3.1.123：记下「这趟手动筛选是从哪个项目进来的」—— 筛完点顶部「项目库」
        #   要直接落回**该项目的详情页**，而不是库里的项目清单（用户 2026-10-26 要求）。
        try:
            self._manual_return_pid = str((proj or {}).get("id") or "")
        except Exception:
            self._manual_return_pid = ""
        try:
            self.nav_seg.setCurrentItem("filter")
        except Exception:
            pass
        self._switch_page("filter")
        try:
            if self.stackedWidget.currentWidget() is not fp:
                return 0                 # 切页被取消（用户选了「取消」）
        except Exception:
            traceback.print_exc()
        try:
            return fp.set_file_list(files, label, proj=proj, groups=groups)
        except Exception:
            traceback.print_exc()
            return 0

    def _on_manual_screen_written(self, proj, n_frames, n_ok=0, n_bad=0):
        """手动筛选写回项目后：让详情页重算「哪几组有变化」并刷新摘要（v3.1.86）。

        筛选页只认「路径集合变了」，不会自己动 `proj`；但结论变了 → 帧组表里的
        「待处理 / 已处理」标记、项目摘要的可用帧数都可能要变，所以在这里补一手。
        `proj` 用 `is` 比对：详情页开着的是同一个 dict 对象才刷（别的项目不碰）。

        ★ v3.1.123：**顺带弹一个看得见的提示**。用户 2026-10-26 原话：
        「手动筛选页面完成筛选之后也返回项目详情页，没有任何提示和交互」——
        以前只在筛选页底部状态栏追加一句，切页之后就看不到了。
        """
        # v3.1.123：先把提示弹出来（主窗口级，切页后仍然在）；数值取钩子带过来的
        # OK / BAD，老钩子只给总数时退化成不提细分。
        try:
            _tail = ("（OK %d / BAD %d）" % (int(n_ok), int(n_bad))
                     if (n_ok or n_bad) else "")
            InfoBar.success(
                t("已写回项目筛选结果"),
                t("手动筛选的 %d 帧%s已存进项目；点顶部「项目库」即可回到这个项目继续执行")
                % (int(n_frames or 0), _tail),
                duration=6000, position=InfoBarPosition.TOP, parent=self)
        except Exception:
            traceback.print_exc()
        lp = getattr(self, "library_page", None)
        dt = getattr(lp, "detail", None) if lp is not None else None
        if dt is None or getattr(dt, "proj", None) is not proj:
            return
        fn = getattr(dt, "_refresh_after_run", None)
        if callable(fn):
            try:
                fn()
            except Exception:
                traceback.print_exc()
