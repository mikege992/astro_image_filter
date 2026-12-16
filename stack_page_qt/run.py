# -*- coding: utf-8 -*-
"""stack_page_qt.run —— 性能提示、启动停止、进度回调与成品预览。

（自原单文件 `stack_page_qt.py` 拆分而来；对外接口由包 `__init__` 再导出。）
"""
from i18n import t  # i18n
import json
import os
import re
import time
import traceback

from PIL import Image

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QFileDialog
from qt_ui_kit import ask as ask_box, err as err_box, warn as warn_box

import applog

from ._optional import ast
from .const import ALIGN_STRGY_ITEM, REF_ITEM_R
from .worker import _StackWorker


class _RunMixin:
    """性能提示 / 启动与停止 / 进度回调 / 成品预览（原 StackPageQt 的运行职责）。"""


    # ------------------------------------------------------------------ #
    # 参数与性能提示
    # ------------------------------------------------------------------ #
    def _perf_hint(self):
        """本机性能自动推荐值（v2.11.0 口径；v3.1.24 起内存预算按全局设置的比例算）。"""
        if ast is None:
            return ""
        try:
            cores = int(ast.physical_core_count())
            lg = int(ast.logical_core_count())
            mem = ast.available_memory_mb()
            frac = self._global_mem_frac()
            budget = int(ast.auto_mem_budget_mb(frac=frac))
        except Exception:
            return ""
        mem_txt = ("%.1f GB" % (mem / 1024.0)) if mem else t("未知")
        pct_txt = ("%.0f%%" % (frac * 100)) if frac else t("%.0f%%（默认）") % (
            ast.MEM_AUTO_FRAC * 100)
        txt = (t("自动推荐：均衡 %d 进程 ｜ 激进 %d 进程 ｜ 内存预算 ≈ %d MB（按全局设置的 "
               "%s；本机物理核 %d / 逻辑核 %d，当前可用内存 %s）")
               % (max(1, cores - 1), max(1, lg - 1), budget, pct_txt, cores, lg,
                  mem_txt))
        if self._astrgy_value() == "parallel":
            txt += t("　｜　对齐模式＝并行（对齐阶段可 %d 进程）") % max(1, cores - 1)
        else:
            txt += (t("　｜　对齐模式＝链式（对齐阶段串行，并行档位只作用于星点检测与"
                    "分带叠加）"))
        return txt

    def _astrgy_value(self):
        return ALIGN_STRGY_ITEM.get(self.astrgy_box.currentText(), "chain")

    # ------------------------------------------------------------------ #
    # 运行
    # ------------------------------------------------------------------ #
    def _fire_cover_hook(self):
        """v3.0.79：堆栈成功出片后，把成品所在目录交给主窗口（刷新项目封面）。

        与 `_fire_pipeline` 同一惯例：本页不知道主窗口存在，没注入 hook 就静默跳过。
        目录取自**引擎结果里的真实输出路径**——比读界面上的输入框准：用户可能留空，
        那时引擎会把成品写回源帧文件夹。
        """
        hook = getattr(self, "_cover_hook", None)
        if not callable(hook):
            return
        out_dir = ""
        for r in (self._results or []):
            if not isinstance(r, dict) or not r.get("ok"):
                continue
            p = (r.get("out_png") or r.get("out_fits")
                 or r.get("out_fits16") or "")
            if p:
                out_dir = os.path.dirname(str(p))
                break
        if not out_dir:
            return
        try:
            hook(out_dir)
        except Exception:
            traceback.print_exc()

    def _fire_pipeline(self, key, state):
        """v3.0.22：向主窗口上报执行事件（hook 由 MainWindow 注入）。

        与 astro_filter_gui_qt.FilterPageQt._worker_done_hook 同一惯例：
        getattr 判断、异常吞掉，主窗口缺席时静默跳过。

        v3.0.78：主窗口**不再注入** hook —— 手动执行不进「自动处理」浮层卡片
        （用户反馈手动消息混进去、把项目信息顶掉）。本方法自然空转，保留是为了
        以后若要接回一个真正的页面级上报口时不用再改调用点。
        """
        hook = getattr(self, "_pipeline_hook", None)
        if callable(hook):
            try:
                hook(key, state)
            except Exception:
                pass

    def start(self):
        if self._running:
            return
        if ast is None:
            self._warn(t("引擎缺失"), t("未找到 astro_stack.py，无法执行对齐堆栈。"))
            return
        files = self._gather_files()
        if not files:
            return
        p = self._build_params()
        if p is None:
            return

        self._running = True
        self._stop = False
        self._results = []
        self._stack_pil = None
        self._preview_mode = "stack"
        self.btn_back_stack.setEnabled(False)
        self.view.clear(t("堆栈进行中…完成后在此预览"))
        self.prev_hint.setText(t("堆栈进行中…完成后在此预览"))
        self._clear_log()
        # v3.1.22：把收帧时剔掉的「已堆栈成品」说清楚。此前它们会被当成素材交给
        # 引擎：PNG 成品撞上中文路径读不动，被报成「读取失败：…（OSError: 无法读取
        # 图像…）」—— 把「这是上一轮的成品」误说成「文件读坏了」（用户 2026-10-12
        # 截图反馈）；FITS 成品更糟，读得动、会**静默参与叠加**。
        _dropped = list(getattr(self, "_dropped_stacked", None) or [])
        # v3.0.70：开一份「运行流水」——出问题时把这份文件拿出来即可定位。
        # 落点＝本次输出目录（没设输出目录时退到过程目录 / 首帧所在文件夹）；
        # 格式、保留份数、超限处理一律在 applog 里，本页只给「放哪、算哪一类」。
        # v3.0.81：落点改「过程文件目录」（与其它过程文件同处）——栈页不认识项目，
        # 就用引擎配置里已注入的 process_dir；没有则按首个源帧文件夹的
        # process_files 兜底，再退到输出目录。
        _proc = str(p.get("process_dir") or "").strip()
        if not _proc and files:
            _proc = os.path.join(os.path.dirname(os.path.abspath(files[0])),
                                 "process_files")
        if ast is not None:
            # v3.1.23：把引擎版本注入日志出口 —— 流水头那行此前恒为「堆栈引擎：-」
            # （`applog.configure` 只在 GUI 启动时注入了程序版本）。注入只改这一个字段，
            # 读不到就维持原样。
            try:
                applog.configure(engine_version=getattr(ast, "__version__", ""))
            except Exception:
                pass
        _head = [t("帧数：%d") % len(files),
                 t("输出目录：%s") % (p.get("out_dir") or t("（源帧所在文件夹）"))]
        if _dropped:
            _head.append(t("剔除已堆栈：%d 个") % len(_dropped))
        self._runlog = applog.open_run(
            _proc or applog.run_dir_of(p.get("out_dir"),
                                       files[0] if files else ""),
            t("堆栈"), head=_head)
        if self._runlog:
            try:
                self._runlog.write(t("[堆栈参数] %s") % json.dumps(
                    p, ensure_ascii=False, sort_keys=True, default=str))
            except Exception:
                pass
        for _f in _dropped:        # v3.1.23：这行也进流水（流水在上一行才开好）
            self._log_line(t("剔除已堆栈：%s") % os.path.basename(_f))
        self.prog.setRange(0, max(1, len(files)))
        self.prog.setValue(0)
        self.ptext.setText(t("准备中…"))
        self._stk_reset()          # v3.1.21：清空上一轮的分带计时
        self._append_log(t("共 %d 帧，开始对齐堆栈（大画幅会按内存预算自动分带，带数与帧数无关）")
                         % len(files))
        self._append_log(t("输出位置：%s") % (p["out_dir"] or t("源帧所在文件夹（不新建子目录）")))
        self._append_log(t("过程文件位置：%s") % (
            p["process_dir"] or t("源帧所在文件夹\\process_files（默认）")))
        if p.get("clean_process"):
            self._append_log(t("过程文件：运行结束后自动清理（成品 FITS / PNG 保留）"))
        self.btn_run.setEnabled(False)
        self.btn_stop.setEnabled(True)
        self._status(t("堆栈中…"))
        self._save_config()

        # ★★ v3.1.87：分段策略已下线 → 「逐段全部输出」这条分支永远走不到，
        #   一律交给单次 run_stack（seg_all=False）。`_StackWorker` 的该开关保留，
        #   只是不再有界面能把它打开。
        seg_all = False
        self._worker = _StackWorker(files, p, seg_all, lambda: self._stop, self)
        self._worker.sig_log.connect(self._append_log)
        if self._runlog:           # 引擎的逐行日志同时进流水文件
            self._worker.sig_log.connect(self._runlog.write)
        self._worker.sig_step.connect(self._on_step_ui)
        self._worker.sig_error.connect(self._on_error)
        self._worker.sig_done.connect(self._on_done)
        self._fire_pipeline("align", "running")   # v3.0.22：状态条点亮对齐段
        self._worker.start()

    def stop(self):
        if self._running:
            self._stop = True
            self.ptext.setText(t("正在中止…（等当前帧处理完）"))

    def _on_step_ui(self, kind, i, total, text):
        names = {"load": t("星点检测"), "seg": t("分段"), "align": t("对齐"),
                 "stack": t("堆栈"), "out": t("输出")}
        nm = names.get(kind, str(kind))
        # v3.0.22：引擎阶段 → 状态条。星点检测/分段/对齐属「对齐」段，堆栈/输出属「叠加」段
        if kind in ("load", "seg", "align"):
            self._fire_pipeline("align", "running")
        elif kind in ("stack", "out"):
            self._fire_pipeline("stack", "running")
        if total:
            self.prog.setRange(0, max(1, int(total)))
            self.prog.setValue(int(i))
        if kind == "stack" and text:
            # v3.1.21：分带（第三步）补齐时间维度，并**逐带往日志写一行**（带文本进度条）
            self.ptext.setText(text + self._stk_band_tick(text))
            return
        if kind in ("load", "seg"):
            # v3.1.23：第一步（星点检测 / 分段）以前只走进度回调、不进日志
            tail = self._phase_tick(kind, i, total, text)
            if kind == "load":
                body = t("星点检测 %s/%s 帧") % (i, total)
                if text and not self._PHASE_PAR_RE.search(str(text)):
                    body += " ｜ %s" % text      # 并行提交那串 / 串行时显示当前文件名
            else:
                body = t("分段 %s/%s 对") % (i, total)
            self.ptext.setText(body + tail)
            return
        if kind == "out":
            # 第四步回调 = 分带循环已结束 → 补上最后一带的日志行并清空计时
            self._stk_flush()
        self._phase_flush()          # 离开第一步：给星点检测 / 分段补一行收尾
        self.ptext.setText("%s %d/%d %s" % (nm, i, total, text or ""))

    # ------------------------------------------------------------------ #
    # 分带（第三步）进度：一带一行 + 一行一个进度条（v3.1.21）
    # ------------------------------------------------------------------ #
    # 引擎把逐帧进度只交给**进度回调**（`_report()` 里只调 on_step，不调 _log），所以
    # 三步的日志里一带都不打，整个堆栈阶段静默 —— 用户 2026-10-12 截图反馈「进行到
    # 堆栈的时候 进度条和详细日志 对分带的进度显示不够详细」。此处按用户拍板的两条做：
    # ① 一带一行；② 每行里带一个文本进度条。全部在界面层完成，**引擎一行未改**
    # （也不动引擎版本号，避免星点缓存签名失效导致升级后首跑要重做星点检测）。
    # 口径来源：引擎下发的整句「参与叠加 N 帧 ｜ 内存分带 x/y ｜ 本带已完成 k/N 帧」——
    # 只从里面取带号与总带数，帧进度仍按引擎原文显示，不自己另算一套。
    _STK_BAND_RE = re.compile(r"内存分带\s*(\d+)\s*/\s*(\d+)")

    # ------------------------------------------------------------------ #
    # 第一步进度：星点检测 / 分段 每 10% 一行日志（v3.1.23）
    # ------------------------------------------------------------------ #
    # 用户 2026-10-12 截图反馈「这个阶段 日志没显示，看不出来引擎在干嘛」：那轮第一步
    # 耗时 145.1 s —— 星点检测 81 s、分段 62 s，日志里却只有「读取失败」与「段边界」
    # 两行。根因与 v3.1.21 的分带完全相同：引擎把这两段的进度只交给**进度回调**，
    # 日志回调一行都不给。仍按老规矩办 —— 界面层按回调自己算行（用户选定每 10% 一行），
    # 引擎只补了一个「分段进度口」（v1.26.0，见 astro_stack 修订记录）。
    _PHASE_PAR_RE = re.compile(r"并行检测\s*(\d+)\s*/\s*(\d+)")
    _PHASE_GRACE = 2.0        # 阶段起始这几秒内不落行（挡掉并行提交那一串假进度）

    def _phase_tick(self, kind, i, total, text):
        """第一步（星点检测 / 分段）：每 10% 往日志写一行；返回进度行后缀。

        两个坑：
        ① 并行跑时引擎会**先把每帧文件名飞速报一遍**（提交阶段），再逐个报真正的
           检测结果。提交那一串若照打，开头会瞬间刷出十来行假进度 —— 挡法＝阶段起始
           2 秒内不落行（提交串不到 1 秒就完了，真正的检测首档在 8 秒上下）。
        ② 提交串与收帧串**共用一个计数器**（都从 1 数起）→ 阶段键里带上「是不是并行
           收帧」；键一变，10% 档位就重新从 0 起算，不会被提交串提前吃光。
        """
        now = time.time()
        try:
            i, total = int(i or 0), int(total or 0)
        except Exception:
            return ""
        m = self._PHASE_PAR_RE.search(str(text or ""))
        if m:
            i, total = int(m.group(1)), int(m.group(2))   # 以引擎文案里的计数为准
        if total <= 0:
            return ""
        key = (kind, total, bool(m))
        if key != self._ld_key:
            if self._ld_key and self._ld_key[0] != kind:
                self._phase_flush(now)                   # 上一段收尾
            entering = (self._ld_key is None or self._ld_key[0] != kind)
            self._ld_key, self._ld_step, self._ld_t0 = key, 0, now
            if kind == "seg" and entering:
                self._log_line(t("分段开始：相邻帧配对 %d 对（判据：相邻可对齐 + 段内公共交集）")
                               % total)
        self._ld_last = (i, total)
        frac = max(0.0, min(1.0, float(i) / float(total)))
        step = min(10, int(frac * 10.0 + 1e-9))
        if step > self._ld_step and (now - self._ld_t0) >= self._PHASE_GRACE:
            self._ld_step = step
            self._phase_log(kind, i, total, frac, now)
        return " ｜ " + self._phase_tail(i, total, now)

    def _phase_tail(self, i, total, now):
        """进度行后缀：`已用 8s ｜ 预计剩余 1m16s`（剩余＝已用时间按已完比例外推）。"""
        used = max(0.0, now - (self._ld_t0 or now))
        tail = t("已用 %s") % self._fmt_dur(used)
        if i > 0 and used > 0 and total > i:
            tail += t(" ｜ 预计剩余 %s") % self._fmt_dur(used * (total - i) / float(i))
        return tail

    def _phase_log(self, kind, i, total, frac, now):
        """一行：`星点检测 57/571 帧 [██░░░░] 10% ｜ 6.8 帧/s ｜ 已用 8s ｜ 预计剩余 1m16s`。"""
        unit = t("帧") if kind == "load" else t("对")
        used = max(0.0, now - (self._ld_t0 or now))
        rate = (" ｜ %.1f %s/s" % (i / used, unit)) if (i > 0 and used > 0) else ""
        self._log_line("%s %d/%d %s [%s] %d%%%s ｜ %s"
                       % (t("星点检测") if kind == "load" else t("分段"),
                          i, total, unit, self._txt_bar(frac),
                          int(round(frac * 100)), rate, self._phase_tail(i, total, now)))

    def _phase_flush(self, now=None):
        """第一步收尾：补一行「星点检测完成 / 分段完成」（对数 + 耗时 + 均速）。

        触发点＝下一段的第一条回调（检测 → 分段、分段 → 第二步对齐）。少了这行，
        日志里只有 10%、20%…，看不出这一段什么时候收的工、各占多久。
        """
        key = getattr(self, "_ld_key", None)
        if not key:
            return
        self._ld_key, self._ld_step = None, 0
        kind, _total, _par = key
        if kind not in ("load", "seg"):
            return
        now = time.time() if now is None else now
        used = max(0.0, now - (self._ld_t0 or now))
        i, total = self._ld_last
        unit = t("帧") if kind == "load" else t("对")
        rate = (t(" ｜ 均速 %.1f %s/s") % (i / used, unit)) if (i > 0 and used > 0) else ""
        self._log_line(t("%s完成：%d/%d %s ｜ 耗时 %s%s")
                       % (t("星点检测") if kind == "load" else t("分段"),
                          i, total, unit, self._fmt_dur(used), rate))

    def _stk_reset(self):
        """进入新一轮运行：清空分带计时状态。"""
        self._stk_t0 = None            # 第三步首个回调的墙钟起点
        self._stk_band = 0             # 当前带号（1 起）
        self._stk_bands = 0            # 总带数
        self._stk_band_t0 = 0.0        # 当前带首个回调时间
        self._stk_durs = []            # 已完成各带的耗时（用于算平均、推剩余）
        # v3.1.23：第一步（星点检测 / 分段）的打点状态，一并在这里初始化
        self._ld_key = None            # (kind, total, 是否并行收帧)
        self._ld_t0 = 0.0              # 本阶段首个回调的墙钟
        self._ld_step = 0              # 已落过的 10% 档（0..10）
        self._ld_last = (0, 0)         # 最后一次 (i, total)

    @staticmethod
    def _fmt_dur(sec):
        """秒 → 人读时长（45s / 2m20s / 1h05m）。"""
        try:
            s = int(round(float(sec)))
        except Exception:
            return "-"
        if s < 0:
            return "-"
        if s < 60:
            return "%ds" % s
        m, s = divmod(s, 60)
        if m < 60:
            return ("%dm%02ds" % (m, s)) if s else ("%dm" % m)
        h, m = divmod(m, 60)
        return "%dh%02dm" % (h, m)

    @staticmethod
    def _txt_bar(frac, cells=20):
        """文本进度条：满格 █ + 空格 ░，固定 20 格（非等宽字体下也大致齐整）。"""
        try:
            f = max(0.0, min(1.0, float(frac)))
        except Exception:
            f = 0.0
        k = int(round(f * cells))
        return "█" * k + "░" * (cells - k)

    def _stk_band_tick(self, text):
        """第三步逐帧回调：更新分带计时；**带切换时写一行日志**；返回进度行后缀。

        解析不到带号（文案变了 / 引擎旧版）就返回空串，一切照旧、不写日志。
        """
        m = self._STK_BAND_RE.search(str(text or ""))
        if not m:
            return ""
        now = time.time()
        bi, bt = int(m.group(1)), int(m.group(2))
        if self._stk_t0 is None:
            # 第三步第一个回调：计时起点（不用整轮起点 —— 前两步可能已跑了几分钟）
            self._stk_t0 = now
            self._stk_band, self._stk_bands = bi, bt
            self._stk_band_t0 = now
        elif bi != self._stk_band:
            # 上一带收工 → 落一行日志（带号、本带耗时、堆栈已用、预计剩余）
            done = max(0, self._stk_band)
            dur = max(0.0, now - (self._stk_band_t0 or now))
            if dur > 0:
                self._stk_durs.append(dur)
            self._stk_band, self._stk_bands = bi, (bt or self._stk_bands)
            self._stk_band_t0 = now
            self._stk_log_band(done, self._stk_bands, dur, now)
        used = now - self._stk_t0
        eta = ""
        if self._stk_durs and self._stk_bands:
            avg = sum(self._stk_durs) / float(len(self._stk_durs))
            left = max(0, self._stk_bands - len(self._stk_durs))
            eta = t(" ｜ 预计剩余 %s") % self._fmt_dur(avg * left)
        return t(" ｜ 已用 %s%s") % (self._fmt_dur(used), eta)

    def _stk_log_band(self, done, bands, dur, now):
        """一带一行：`分带 27/40 [████░░░░] 68% ｜ 本带 6.2s ｜ 堆栈已用 2m20s ｜ 预计剩余 1m05s`。"""
        bands = int(bands or 0)
        done = int(done or 0)
        frac = (float(done) / float(bands)) if bands else 0.0
        tail = ""
        left = max(0, bands - done)
        if self._stk_durs and bands and left > 0:
            avg = sum(self._stk_durs) / float(len(self._stk_durs))
            tail = t(" ｜ 预计剩余 %s") % self._fmt_dur(avg * left)
        self._log_line(
            t("分带 %d/%d [%s] %d%% ｜ 本带 %.1fs ｜ 堆栈已用 %s%s")
            % (done, bands, self._txt_bar(frac), int(round(frac * 100)), dur,
               self._fmt_dur(now - (self._stk_t0 or now)), tail))

    def _stk_flush(self):
        """分带循环结束（第四步回调到来）：补上**最后一带**那一行，再清空计时状态。

        少了这一步，日志里会永远缺「分带 40/40」—— 逐带行的触发条件是「下一带开始」，
        而最后一带没有下一带。
        """
        if self._stk_t0 is None or not self._stk_band:
            return
        now = time.time()
        dur = max(0.0, now - (self._stk_band_t0 or now))
        if dur > 0:
            self._stk_durs.append(dur)
        self._stk_log_band(self._stk_band, self._stk_bands, dur, now)
        self._stk_reset()

    def _on_error(self, msg, tb):
        # v3.0.70：崩溃也要给流水一个结论（此前只有界面弹窗与内存日志）
        applog.finish(self._runlog, ok=False, msg=msg)
        self._runlog = None
        self._running = False
        self._append_log(t("堆栈失败：%s") % msg)
        self._append_log(tb)
        self.btn_run.setEnabled(True)
        self.btn_stop.setEnabled(False)
        self._status(t("堆栈失败"))
        self.ptext.setText(t("失败：%s") % msg)
        self._fire_pipeline("align", "error")   # v3.0.22：worker 级崩溃（sig_done 不再发）
        self._fire_pipeline("stack", "error")
        self._err(t("堆栈失败"), msg)

    def _on_done(self, results):
        self._running = False
        self._results = results or []
        # v3.0.70：收尾运行流水（引擎失败是「返回带 error 的 dict」，不是抛异常，
        # 所以这里按 ok / stopped 自己判，别指望异常信号）
        _okn = sum(1 for r in self._results if r and r.get("ok"))
        _stopd = any(r and r.get("stopped") for r in self._results)
        applog.finish(self._runlog, ok=bool(_okn) and not _stopd,
                      msg=t("成功 %d / 共 %d 段%s")
                          % (_okn, len(self._results),
                             t("（用户中止）") if _stopd else ""))
        self._runlog = None
        self.btn_run.setEnabled(True)
        self.btn_stop.setEnabled(False)
        # v3.0.22：状态条收尾——用户主动中止则回到待命，正常结束两段打勾
        if any(r and r.get("stopped") for r in self._results):
            self._fire_pipeline("align", "idle")
            self._fire_pipeline("stack", "idle")
        else:
            self._fire_pipeline("align", "done")
            self._fire_pipeline("stack", "done")
            # v3.0.79：成功出片后才通知主窗口刷新项目封面（中止 / 失败都不动）
            self._fire_cover_hook()

        ok = [r for r in self._results if r and r.get("ok")]
        stopped = any(r and r.get("stopped") for r in self._results)
        for r in self._results:
            if not r:
                continue
            if r.get("ok"):
                n_seg_r = int(r.get("n_seg", 1) or 1)
                seg_prefix = (t("第 %d/%d 段 ｜ ") % (r.get("seg_no", 1), n_seg_r)
                              if n_seg_r > 1 else "")
                self._append_log("✔ %s%s"
                                 % (seg_prefix,
                                    os.path.basename(r.get("out_fits") or r.get("out_png")
                                                     or r.get("out_reg") or "?")))
                shape = tuple(r.get("shape") or (0, 0))
                try:
                    _w, _h = int(shape[1]), int(shape[0])
                except Exception:
                    _w = _h = 0
                _n_used = int(r.get("used", 0) or 0)
                _n_drop = int(r.get("n_dropped", 0) or 0)
                _n_drop_a = int(r.get("n_drop_align", 0) or 0)
                _n_drop_r = int(r.get("n_drop_read", 0) or 0)
                _n_kept = int(r.get("n_drop_kept", 0) or 0)
                _n_bands = int(r.get("bands", 0) or 0)
                _n_lf = int(r.get("n_load_fail", 0) or 0)
                self._append_log(t("  参与叠加 %d 帧 ｜ 剔除 %d 帧 ｜ 分带 %s ｜ 画幅 %d×%d")
                                 % (_n_used, _n_drop,
                                    ("%d" % _n_bands) if _n_bands else "-", _w, _h))
                if _n_drop:
                    self._append_log(t("  剔除原因：对齐失败 %d 帧 ｜ 读取失败 %d 帧")
                                     % (_n_drop_a, _n_drop_r))
                elif _n_kept:
                    self._append_log(t("  对齐失败 %d 帧已按原位参与堆栈（未剔除）") % _n_kept)
                if _n_lf > _n_drop_r:
                    self._append_log(t("  另有 %d 帧读取失败但不属本段（未参与本次叠加）")
                                     % (_n_lf - _n_drop_r))
                if r.get("out_fits"):
                    self._append_log(t("  成品：%s") % r["out_fits"])
                n_lf = len(r.get("load_fail") or [])
                _as = str(r.get("align_strategy") or "chain")
                _aw = int(r.get("align_workers", 1) or 1)
                self._append_log(t("  对齐档位：%s")
                                 % ((t("并行（%d 进程）") % _aw) if _as == "parallel"
                                    else t("链式（串行）")))
                rmode = r.get("ref_mode") or ""
                rmode_txt = REF_ITEM_R.get(rmode, rmode)
                self._append_log(t("  参考帧 %s%s ｜ 耗时 %.1fs%s")
                                 % (r.get("ref", "?"),
                                    ("（%s）" % rmode_txt) if rmode_txt else "",
                                    r.get("elapsed", 0.0),
                                    t(" ｜ 读取失败 %d 帧（全批）") % n_lf if n_lf else ""))
            else:
                self._append_log(t("✘ 未出图：%s") % (r.get("error") or t("未知原因")))

        if not ok:
            self.ptext.setText(t("未生成堆栈成品"))
            self._status(t("堆栈未完成"))
            return

        if stopped:
            self._append_log(t("已中止：已完成 %d 段") % len(ok))

        first = ok[0]
        self._stack_src = first.get("preview_src")
        self._stack_src_note = ""
        if self._stack_src is not None:
            sc = int(first.get("preview_src_scale") or 1)
            self._stack_src_note = "%s%s" % (
                os.path.basename(first.get("out_fits") or t("成品")),
                t("（1/%d 降采样）") % sc if sc > 1 else "")
        self._preview_mode = "stack"
        self._sync_pv_state()
        if self._stack_src is not None:
            self._pv_refresh_now()
        img8 = first.get("preview8")
        if img8 is not None and self._stack_src is None:
            try:
                arr = img8
                if getattr(arr, "ndim", 2) == 2:
                    self._stack_pil = Image.fromarray(arr)
                else:
                    self._stack_pil = Image.fromarray(arr[:, :, :3])
                self.view.set_pil(self._stack_pil, reset_view=True)
                self.prev_hint.setText(
                    t("成品预览 ｜ %s") % os.path.basename(first.get("out_fits") or t("内存预览（未落盘）")))
                self.btn_back_stack.setEnabled(False)
            except Exception:
                traceback.print_exc()

        _tot_used = sum(int(r.get("used", 0) or 0) for r in ok)
        _tot_drop = sum(int(r.get("n_dropped", 0) or 0) for r in ok)
        self.ptext.setText(t("完成：%d 段成品 ｜ 参与叠加 %d 帧 ｜ 剔除 %d 帧 ｜ 总耗时 %.1fs")
                           % (len(ok), _tot_used, _tot_drop,
                              sum(r.get("elapsed", 0.0) for r in ok)))
        self._status(t("堆栈完成 %d 段") % len(ok))

    # ------------------------------------------------------------------ #
    # 成品预览滑块（v2.9.5 / v2.10.0 口径）
    # ------------------------------------------------------------------ #
    def _set_pv_defaults(self):
        d = ast.DEFAULTS if ast is not None else {}
        try:
            hi = float(d.get("png_hi_pct", 99.0))
        except Exception:
            hi = 99.0
        try:
            k = float(d.get("png_asinh", 13.0))
        except Exception:
            k = 13.0
        self._pv_sliders["ev"].setValue(0)
        self._pv_sliders["hi"].setValue(int(round(hi * 100)))
        self._pv_sliders["asinh"].setValue(int(round(k * 10)))
        for key in ("ev", "hi", "asinh"):
            self._sync_pv_label(key)

    def _pv_raw(self, key):
        return {"ev": self._pv_sliders["ev"].value() / 10.0,
                "hi": self._pv_sliders["hi"].value() / 100.0,
                "asinh": self._pv_sliders["asinh"].value() / 10.0}[key]

    def _sync_pv_label(self, key):
        lb, fmt = self._pv_val_lb[key]
        lb.setText(fmt(self._pv_sliders[key].value()))

    def _pv_values(self):
        """当前滑块值 → (gain, 白点%, asinh, EV, 黑点口径, σ 倍数)。"""
        ev = round(self._pv_raw("ev") / 0.1) * 0.1
        hi = round(self._pv_raw("hi") / 0.05) * 0.05
        k = round(self._pv_raw("asinh") / 0.5) * 0.5
        d = ast.DEFAULTS if ast is not None else {}
        lo_mode = str(d.get("png_lo_mode", "auto_sigma"))
        try:
            lo_sigma = float(d.get("png_lo_sigma", 2.8))
        except Exception:
            lo_sigma = 2.8
        return 2.0 ** ev, hi, k, ev, lo_mode, lo_sigma

    def _sync_pv_state(self):
        on = self._stack_src is not None
        for w in self._pv_sliders.values():
            w.setEnabled(on)
        self.btn_pv_auto.setEnabled(on)
        self.btn_pv_open.setEnabled(ast is not None)

    def _on_pv_slider(self, key):
        self._sync_pv_label(key)
        self._pv_schedule()

    def _pv_schedule(self):
        """拖动节流：60ms 内的连续回调只保留最后一次（拖动不打满 CPU）。"""
        if self._stack_src is None or ast is None:
            return
        job = self._pv_jobs.get("pv")
        if job is not None:
            try:
                job.stop()
            except Exception:
                pass
        t = QTimer(self)
        t.setSingleShot(True)
        t.timeout.connect(self._pv_refresh_now)
        self._pv_jobs["pv"] = t
        t.start(60)

    def _pv_refresh_now(self):
        job = self._pv_jobs.pop("pv", None)
        if job is not None:
            try:
                job.stop()
            except Exception:
                pass
        src = self._stack_src
        if src is None or ast is None:
            return
        gain, hi, k, ev, lo_mode, lo_sigma = self._pv_values()
        try:
            img8 = ast.stretch_to_8bit(src, 0.25, hi, k, neutralize=True, gain=gain,
                                       lo_mode=lo_mode, lo_sigma=lo_sigma)
            arr = img8
            pil = Image.fromarray(arr if getattr(arr, "ndim", 2) == 2
                                  else arr[:, :, :3])
        except Exception as exc:
            self._append_log(t("成品预览重拉伸失败：%s: %s") % (type(exc).__name__, exc))
            self._stack_src = None
            self._sync_pv_state()
            return
        self._stack_pil = pil
        if self._preview_mode == "stack":
            self.view.set_pil(pil, reset_view=False)
        self.prev_hint.setText(
            t("成品预览 ｜ %s ｜ 白点 %.2f%% ｜ 黑点 自动(中位-%.1fσ) ｜ 亮度 %+.1fEV ｜ asinh %.1f")
            % (self._stack_src_note or t("成品数据"), hi, lo_sigma, ev, k))
        if self._preview_mode == "stack":
            self.btn_back_stack.setEnabled(False)

    def _auto_pv_sliders(self):
        """「自动」：一键回到方案 D 默认口径（黑点自动 / 白点 99.0% / asinh 6 / 0EV）。"""
        self._set_pv_defaults()
        self._pv_schedule()

    def _open_fits_preview(self):
        """「打开 FITS」：选磁盘上任意成品 FITS，只读载入预览区现场拉伸显示。"""
        if ast is None:
            self._warn(t("打开 FITS"), t("astro_stack 引擎不可用，无法预览。"))
            return
        init = (self.out_dir_edit.text().strip() or self.src_dir_edit.text().strip() or "")
        path, _f = QFileDialog.getOpenFileName(
            self, t("打开成品 FITS 预览"), init,
            t("FITS 成品 (*.fits *.fit *.fts);;所有文件 (*.*)"))
        if not path:
            return
        try:
            hwc = ast.read_stack_hwc(path)
            src = ast.downsample_hwc(hwc, 1800)
            sc = int(max(1, round(float(max(hwc.shape[0], hwc.shape[1])) /
                                  float(max(src.shape[0], src.shape[1])))))
        except Exception as exc:
            self._append_log(t("打开 FITS 失败：%s: %s") % (type(exc).__name__, exc))
            self._err(t("打开 FITS"), t("读取失败：%s: %s") % (type(exc).__name__, exc))
            return
        self._stack_src = src
        self._stack_src_note = "%s%s" % (os.path.basename(path),
                                        t("（1/%d 降采样）") % sc if sc > 1 else "")
        self._preview_mode = "stack"
        self._sync_pv_state()
        self._pv_refresh_now()
        self._append_log(t("已载入成品预览：%s") % path)

    # ------------------------------------------------------------------ #
    # 日志 / 提示 / 状态
    # ------------------------------------------------------------------ #
    def _append_log(self, msg):
        # v3.1.19：运行日志每行前面加 [时:分:秒]。用户 2026-10-12 反馈「对齐堆栈页面的
        # 运行日志不够详细」—— 有时间戳才看得出哪一段卡了多久。流水文件（applog.RunLog）
        # 本就自带时间戳，所以只在这里加，避免同一行出现两个时间。
        try:
            self.log_txt.appendPlainText(
                "[%s] %s" % (time.strftime("%H:%M:%S"), str(msg)))
        except Exception:
            pass

    def _log_line(self, msg):
        """**界面自己产生**的一行：控件里带时间戳，同时补进运行流水（流水自带时间戳）。

        v3.1.23：此前界面自产的行（分带进度、剔除已堆栈、星点检测/分段进度）只进控件，
        流水文件里看不见 —— 而用户排障时读的是流水。引擎的行不归这里管：`sig_log` 已
        同时接到控件与 `RunLog.write`，两处各写各的、不会重复。
        """
        self._append_log(msg)
        rl = getattr(self, "_runlog", None)
        if rl is None:
            return
        try:
            rl.write(msg)
        except Exception:
            pass

    def _clear_log(self):
        try:
            self.log_txt.clear()
        except Exception:
            pass

    def _status(self, text):
        try:
            self.app.set_status(text)
        except Exception:
            pass

    def _parent_window(self):
        try:
            return self.window()
        except Exception:
            return None

    # v3.0.66：弹窗实现已收进 qt_ui_kit，这里只做转发（取父窗口统一走 _parent_window）
    def _ask(self, title, text):
        return ask_box(title, text, self._parent_window())

    def _warn(self, title, text):
        warn_box(title, text, self._parent_window())

    def _err(self, title, text):
        err_box(title, text, self._parent_window())
