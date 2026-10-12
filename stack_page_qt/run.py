# -*- coding: utf-8 -*-
"""stack_page_qt.run —— 性能提示、启动停止、进度回调与成品预览。

（自原单文件 `stack_page_qt.py` 拆分而来；对外接口由包 `__init__` 再导出。）
"""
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
from .const import ALIGN_STRGY_ITEM, REF_ITEM_R, SEG_ALL
from .worker import _StackWorker


class _RunMixin:
    """性能提示 / 启动与停止 / 进度回调 / 成品预览（原 StackPageQt 的运行职责）。"""


    # ------------------------------------------------------------------ #
    # 参数与性能提示
    # ------------------------------------------------------------------ #
    def _perf_hint(self):
        """本机性能自动推荐值（v2.11.0 口径）：只读探测，失败返回空串。"""
        if ast is None:
            return ""
        try:
            cores = int(ast.physical_core_count())
            lg = int(ast.logical_core_count())
            mem = ast.available_memory_mb()
            budget = int(ast.auto_mem_budget_mb())
        except Exception:
            return ""
        mem_txt = ("%.1f GB" % (mem / 1024.0)) if mem else "未知"
        txt = ("自动推荐：均衡 %d 进程 ｜ 激进 %d 进程 ｜ 内存预算自动 ≈ %d MB（本机物理核 "
               "%d / 逻辑核 %d，当前可用内存 %s）"
               % (max(1, cores - 1), max(1, lg - 1), budget, cores, lg, mem_txt))
        if self._astrgy_value() == "parallel":
            txt += "　｜　对齐模式＝并行（对齐阶段可 %d 进程）" % max(1, cores - 1)
        else:
            txt += ("　｜　对齐模式＝链式（对齐阶段串行，并行档位只作用于星点检测与"
                    "分带叠加）")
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
            self._warn("引擎缺失", "未找到 astro_stack.py，无法执行对齐堆栈。")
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
        self.view.clear("堆栈进行中…完成后在此预览")
        self.prev_hint.setText("堆栈进行中…完成后在此预览")
        self._clear_log()
        # v3.1.22：把收帧时剔掉的「已堆栈成品」说清楚。此前它们会被当成素材交给
        # 引擎：PNG 成品撞上中文路径读不动，被报成「读取失败：…（OSError: 无法读取
        # 图像…）」—— 把「这是上一轮的成品」误说成「文件读坏了」（用户 2026-10-12
        # 截图反馈）；FITS 成品更糟，读得动、会**静默参与叠加**。
        _dropped = list(getattr(self, "_dropped_stacked", None) or [])
        for _f in _dropped:
            self._append_log("剔除已堆栈：%s" % os.path.basename(_f))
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
        _head = ["帧数：%d" % len(files),
                 "输出目录：%s" % (p.get("out_dir") or "（源帧所在文件夹）")]
        if _dropped:
            _head.append("剔除已堆栈：%d 个" % len(_dropped))
        self._runlog = applog.open_run(
            _proc or applog.run_dir_of(p.get("out_dir"),
                                       files[0] if files else ""),
            "堆栈", head=_head)
        if self._runlog:
            try:
                self._runlog.write("[堆栈参数] %s" % json.dumps(
                    p, ensure_ascii=False, sort_keys=True, default=str))
            except Exception:
                pass
        self.prog.setRange(0, max(1, len(files)))
        self.prog.setValue(0)
        self.ptext.setText("准备中…")
        self._stk_reset()          # v3.1.21：清空上一轮的分带计时
        self._append_log("共 %d 帧，开始对齐堆栈（大画幅会按内存预算自动分带，带数与帧数无关）"
                         % len(files))
        self._append_log("输出位置：%s" % (p["out_dir"] or "源帧所在文件夹（不新建子目录）"))
        self._append_log("过程文件位置：%s" % (
            p["process_dir"] or "源帧所在文件夹\\process_files（默认）"))
        if p.get("clean_process"):
            self._append_log("过程文件：运行结束后自动清理（成品 FITS / PNG 保留）")
        self.btn_run.setEnabled(False)
        self.btn_stop.setEnabled(True)
        self._status("堆栈中…")
        self._save_config()

        seg_all = (self.seg_box.currentText() == SEG_ALL)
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
            self.ptext.setText("正在中止…（等当前帧处理完）")

    def _on_step_ui(self, kind, i, total, text):
        names = {"load": "加载", "align": "对齐", "stack": "堆栈", "out": "输出"}
        nm = names.get(kind, str(kind))
        # v3.0.22：引擎阶段 → 状态条。加载/对齐属「对齐」段，堆栈/输出属「叠加」段
        if kind in ("load", "align"):
            self._fire_pipeline("align", "running")
        elif kind in ("stack", "out"):
            self._fire_pipeline("stack", "running")
        if total:
            self.prog.setRange(0, max(1, int(total)))
            self.prog.setValue(int(i))
        if kind == "stack" and text:
            # v3.1.21：分带（第三步）补齐时间维度，并**逐带往日志写一行**（带文本进度条）
            self.ptext.setText(text + self._stk_band_tick(text))
        else:
            if kind == "out":
                # 第四步回调 = 分带循环已结束 → 补上最后一带的日志行并清空计时
                self._stk_flush()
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

    def _stk_reset(self):
        """进入新一轮运行：清空分带计时状态。"""
        self._stk_t0 = None            # 第三步首个回调的墙钟起点
        self._stk_band = 0             # 当前带号（1 起）
        self._stk_bands = 0            # 总带数
        self._stk_band_t0 = 0.0        # 当前带首个回调时间
        self._stk_durs = []            # 已完成各带的耗时（用于算平均、推剩余）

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
            eta = " ｜ 预计剩余 %s" % self._fmt_dur(avg * left)
        return " ｜ 已用 %s%s" % (self._fmt_dur(used), eta)

    def _stk_log_band(self, done, bands, dur, now):
        """一带一行：`分带 27/40 [████░░░░] 68% ｜ 本带 6.2s ｜ 堆栈已用 2m20s ｜ 预计剩余 1m05s`。"""
        bands = int(bands or 0)
        done = int(done or 0)
        frac = (float(done) / float(bands)) if bands else 0.0
        tail = ""
        left = max(0, bands - done)
        if self._stk_durs and bands and left > 0:
            avg = sum(self._stk_durs) / float(len(self._stk_durs))
            tail = " ｜ 预计剩余 %s" % self._fmt_dur(avg * left)
        self._append_log(
            "分带 %d/%d [%s] %d%% ｜ 本带 %.1fs ｜ 堆栈已用 %s%s"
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
        self._append_log("堆栈失败：%s" % msg)
        self._append_log(tb)
        self.btn_run.setEnabled(True)
        self.btn_stop.setEnabled(False)
        self._status("堆栈失败")
        self.ptext.setText("失败：%s" % msg)
        self._fire_pipeline("align", "error")   # v3.0.22：worker 级崩溃（sig_done 不再发）
        self._fire_pipeline("stack", "error")
        self._err("堆栈失败", msg)

    def _on_done(self, results):
        self._running = False
        self._results = results or []
        # v3.0.70：收尾运行流水（引擎失败是「返回带 error 的 dict」，不是抛异常，
        # 所以这里按 ok / stopped 自己判，别指望异常信号）
        _okn = sum(1 for r in self._results if r and r.get("ok"))
        _stopd = any(r and r.get("stopped") for r in self._results)
        applog.finish(self._runlog, ok=bool(_okn) and not _stopd,
                      msg="成功 %d / 共 %d 段%s"
                          % (_okn, len(self._results),
                             "（用户中止）" if _stopd else ""))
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
                seg_prefix = ("第 %d/%d 段 ｜ " % (r.get("seg_no", 1), n_seg_r)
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
                self._append_log("  参与叠加 %d 帧 ｜ 剔除 %d 帧 ｜ 分带 %s ｜ 画幅 %d×%d"
                                 % (_n_used, _n_drop,
                                    ("%d" % _n_bands) if _n_bands else "-", _w, _h))
                if _n_drop:
                    self._append_log("  剔除原因：对齐失败 %d 帧 ｜ 读取失败 %d 帧"
                                     % (_n_drop_a, _n_drop_r))
                elif _n_kept:
                    self._append_log("  对齐失败 %d 帧已按原位参与堆栈（未剔除）" % _n_kept)
                if _n_lf > _n_drop_r:
                    self._append_log("  另有 %d 帧读取失败但不属本段（未参与本次叠加）"
                                     % (_n_lf - _n_drop_r))
                if r.get("out_fits"):
                    self._append_log("  成品：%s" % r["out_fits"])
                n_lf = len(r.get("load_fail") or [])
                _as = str(r.get("align_strategy") or "chain")
                _aw = int(r.get("align_workers", 1) or 1)
                self._append_log("  对齐档位：%s"
                                 % (("并行（%d 进程）" % _aw) if _as == "parallel"
                                    else "链式（串行）"))
                rmode = r.get("ref_mode") or ""
                rmode_txt = REF_ITEM_R.get(rmode, rmode)
                self._append_log("  参考帧 %s%s ｜ 耗时 %.1fs%s"
                                 % (r.get("ref", "?"),
                                    ("（%s）" % rmode_txt) if rmode_txt else "",
                                    r.get("elapsed", 0.0),
                                    " ｜ 读取失败 %d 帧（全批）" % n_lf if n_lf else ""))
            else:
                self._append_log("✘ 未出图：%s" % (r.get("error") or "未知原因"))

        if not ok:
            self.ptext.setText("未生成堆栈成品")
            self._status("堆栈未完成")
            return

        if stopped:
            self._append_log("已中止：已完成 %d 段" % len(ok))

        first = ok[0]
        self._stack_src = first.get("preview_src")
        self._stack_src_note = ""
        if self._stack_src is not None:
            sc = int(first.get("preview_src_scale") or 1)
            self._stack_src_note = "%s%s" % (
                os.path.basename(first.get("out_fits") or "成品"),
                "（1/%d 降采样）" % sc if sc > 1 else "")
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
                    "成品预览 ｜ %s" % os.path.basename(first.get("out_fits") or "内存预览（未落盘）"))
                self.btn_back_stack.setEnabled(False)
            except Exception:
                traceback.print_exc()

        _tot_used = sum(int(r.get("used", 0) or 0) for r in ok)
        _tot_drop = sum(int(r.get("n_dropped", 0) or 0) for r in ok)
        self.ptext.setText("完成：%d 段成品 ｜ 参与叠加 %d 帧 ｜ 剔除 %d 帧 ｜ 总耗时 %.1fs"
                           % (len(ok), _tot_used, _tot_drop,
                              sum(r.get("elapsed", 0.0) for r in ok)))
        self._status("堆栈完成 %d 段" % len(ok))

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
            k = float(d.get("png_asinh", 10.0))
        except Exception:
            k = 10.0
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
            self._append_log("成品预览重拉伸失败：%s: %s" % (type(exc).__name__, exc))
            self._stack_src = None
            self._sync_pv_state()
            return
        self._stack_pil = pil
        if self._preview_mode == "stack":
            self.view.set_pil(pil, reset_view=False)
        self.prev_hint.setText(
            "成品预览 ｜ %s ｜ 白点 %.2f%% ｜ 黑点 自动(中位-%.1fσ) ｜ 亮度 %+.1fEV ｜ asinh %.1f"
            % (self._stack_src_note or "成品数据", hi, lo_sigma, ev, k))
        if self._preview_mode == "stack":
            self.btn_back_stack.setEnabled(False)

    def _auto_pv_sliders(self):
        """「自动」：一键回到方案 D 默认口径（黑点自动 / 白点 99.0% / asinh 10 / 0EV）。"""
        self._set_pv_defaults()
        self._pv_schedule()

    def _open_fits_preview(self):
        """「打开 FITS」：选磁盘上任意成品 FITS，只读载入预览区现场拉伸显示。"""
        if ast is None:
            self._warn("打开 FITS", "astro_stack 引擎不可用，无法预览。")
            return
        init = (self.out_dir_edit.text().strip() or self.src_dir_edit.text().strip() or "")
        path, _f = QFileDialog.getOpenFileName(
            self, "打开成品 FITS 预览", init,
            "FITS 成品 (*.fits *.fit *.fts);;所有文件 (*.*)")
        if not path:
            return
        try:
            hwc = ast.read_stack_hwc(path)
            src = ast.downsample_hwc(hwc, 1800)
            sc = int(max(1, round(float(max(hwc.shape[0], hwc.shape[1])) /
                                  float(max(src.shape[0], src.shape[1])))))
        except Exception as exc:
            self._append_log("打开 FITS 失败：%s: %s" % (type(exc).__name__, exc))
            self._err("打开 FITS", "读取失败：%s: %s" % (type(exc).__name__, exc))
            return
        self._stack_src = src
        self._stack_src_note = "%s%s" % (os.path.basename(path),
                                        "（1/%d 降采样）" % sc if sc > 1 else "")
        self._preview_mode = "stack"
        self._sync_pv_state()
        self._pv_refresh_now()
        self._append_log("已载入成品预览：%s" % path)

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
