# -*- coding: utf-8 -*-
"""astro_gui.filterpage.run —— `_RunMixin`：识别批处理的运行控制。

输入目录 / 单张图片的选择与浏览、引擎参数收集（全局该档 + 本页微调）、
开始 / 暂停 / 停止、worker 行回填（含运行流水与错误日志）、以及底部统计文本。

（自 `astro_gui/filterpage.py` 拆分而来；对外接口由包 `__init__` 统一再导出。）
"""
import json
import os
import time
import traceback

import applog
import astro_image_filter as af
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QFileDialog

from .._optional import pm
from ..workers import BatchWorker


class _RunMixin:
    """运行：输入选择 / 参数收集 / 开始暂停停止 / 行回填 / 统计。"""

    # ------------------------------------------------------------------ #
    # 交互：输入 / 浏览
    # ------------------------------------------------------------------ #
    def on_input_changed(self):
        path = self.input_edit.text().strip()
        if path and os.path.exists(path):
            self.status_lb.setText("输入：%s" % path)

    def input_path(self):
        return self.input_edit.text().strip()

    def browse_input(self):
        start = self.input_path() or ""
        path = QFileDialog.getExistingDirectory(self, "选择亮场目录", start)
        if not path:
            path, _f = QFileDialog.getOpenFileName(
                self, "或选择单张图片", start,
                "天文图像 (*.fit *.fits *.fts *.tif *.tiff *.png *.jpg *.cr2 *.nef "
                "*.arw *.dng);;所有文件 (*.*)")
        if path:
            self.input_edit.setText(path)

    # ------------------------------------------------------------------ #
    # 参数读取
    # ------------------------------------------------------------------ #
    def get_params(self):
        """取本次识别的引擎参数：**全局该档 + 本页微调**，交给数据层合成。

        v3.0.77：本页不再自己拼参数字典 —— 合成链与「一键执行」是同一条
        （project_model.filter_params_for_screen），所以「手动页按某一档跑」与
        「一键执行同一档」口径必然一致。非法数字仍旧弹窗并返回 None（Tk 版口径）。
        留空：只有参数表登记允许留空的项（FWHM 上限 / 拉线占比上限）留空＝不判。
        """
        if pm is None:              # 数据层缺失：退回老行为（只送界面上那几项）
            params = {}
            bad = []
            for key, w in self.params_vars.items():
                try:
                    params[key] = float(w.text().strip())
                except ValueError:
                    bad.append(key)
            if bad:
                self._err("参数错误", "以下参数不是有效数字：\n" + "\n".join(bad))
                return None
            for key in ("min_stars", "min_star_area", "max_star_area"):
                params[key] = int(params[key])
            for key, sw in self.judge_switches.items():
                params["enable_" + key] = bool(sw.isChecked())
            return params
        overlay, bad = self._collect_overlay()
        if bad:
            detail = "\n".join(
                "%s（%s）" % (self._specs[k][1] if k in self._specs else k, k)
                for k in bad)
            self._err("参数错误", "以下参数不是有效数字：\n" + detail)
            return None
        return pm.filter_params_for_screen(self._screen_level, overlay)

    @staticmethod
    def _is_stacked_file(path):
        """「已堆栈成品」判据 —— 数据层唯一口径（v3.1.22）。

        `pm.is_stacked_file`：名字含 stack / master / integrated / final /
        autostack / drizzle 任一即算，与项目扫素材（帧组）同一条。数据层不可用时
        退回旧的「STACK_ 前缀」判断（宁可按老行为过滤，也不能把成品放进来）。
        """
        try:
            if pm is not None:
                return bool(pm.is_stacked_file(path))
        except Exception:
            pass
        return os.path.basename(str(path or "")).upper().startswith("STACK_")

    def collect_files(self, quiet=False):
        inp = self.input_path()
        if not inp:
            if not quiet:
                self._warn("提示", "请先选择输入目录或文件")
            return None
        if not os.path.exists(inp):
            if not quiet:
                self._err("错误", "输入路径不存在: %s" % inp)
            return None
        files = af.collect_files(inp, af.SUPPORTED_EXTS)
        self._skipped_stacked = []
        if self.skip_stack_sw.isChecked():
            # v3.1.22：判据换掉「只看 STACK_ 前缀」——那样 `Light_NGC1499_stack.tif`、
            # `master_dark.fit`、以及改了自定义前缀的成品都挡不住（用户 2026-10-12）。
            kept = []
            for f in files:
                if self._is_stacked_file(f):
                    self._skipped_stacked.append(f)
                else:
                    kept.append(f)
            files = kept
        if self._test_limit > 0:          # 自检用（正常使用恒为 0）
            files = files[:self._test_limit]
        if not files:
            if not quiet:
                self._warn("提示", "未找到支持的图像文件")
            return None
        return files

    # ------------------------------------------------------------------ #
    # 开始 / 暂停 / 停止识别
    # ------------------------------------------------------------------ #
    def start_batch(self):
        if self.running:
            return
        params = self.get_params()
        if params is None:
            return
        files = self.collect_files()
        if files is None:
            return

        self.files = files
        self.rows = []
        # v3.0.77：本页的值 = 全局该档 + 微调。只有勾了「一并保存到全局」才把微调
        # 写回该档；默认不写回 —— 识别页里的临时实验不该悄悄改变一键执行的结果
        # （一键执行按项目选的档位取值，与这里无关）。
        overlay, _unused = (self._collect_overlay() if pm is not None else ({}, []))
        self._maybe_write_back_overlay(overlay)
        self._save_config()             # 开始识别即落盘，防止异常退出丢失参数
        self.table.setRowCount(0)
        # v3.1.70：清空上一批可能没放完的显示队列（正常收尾时已排空，这里是兜底）
        self._row_q = []
        self._row_total = 0
        if getattr(self, "_row_timer", None) is not None:
            self._row_timer.stop()
        self._preview_plain = None
        self._preview_marked = None
        self._preview_path = None
        self._preview_info = ""
        self._clear_color_cache()
        self.view.clear("识别中…点击表格行查看该帧星点检测结果")
        self.pv_info.setText("")
        self.progress.setRange(0, max(1, len(files)))
        self.progress.setValue(0)
        self._t0 = time.time()
        self.stat_lb.setText("进度 0/%d ｜ 已用 0.0s ｜ 单帧均 - ｜ 预计剩余 -" % len(files))

        sel = self.worker_box.currentText()
        if sel == "自动":
            self._workers = None
            self._reserved = 1          # GUI 预留 1 核
        else:
            self._workers = max(1, int(sel))
            self._reserved = 0
        mode_txt = ("自动" if self._workers is None else
                    ("%d 进程" % self._workers if self._workers > 1 else "串行"))

        self.btn_run.setEnabled(False)
        self.btn_pause.setEnabled(True)
        self.btn_pause.setText("暂停识别")
        self.btn_stop.setEnabled(True)
        self._fire_pipeline("filter", "running")   # v3.0.22：状态条点亮筛选段
        self.worker_box.setEnabled(False)
        self.btn_export.setEnabled(False)
        self.running = True
        self.paused = False
        self.stop_requested = False
        self.status_lb.setText("识别 %d 个文件...（处理模式：%s）" % (len(files), mode_txt))
        self._stat_timer.start()

        # v3.0.70：本次筛选的运行流水。本页的 worker 不发逐行日志（只回填表格行），
        # 所以这里记的是「参数 + 起止 + 结果」三段 —— 足够回答「当时怎么设的、
        # 跑完什么结果」，格式与留存一律交给 applog。
        try:
            # v3.0.81：落点改「输入目录\\process_files」（过程文件子目录，与项目
            # 口径一致），不再直接散在输入目录里；输入目录算不出来才退回老口径。
            _in = self.input_path()
            _proc = os.path.join(_in, "process_files") if _in else ""
            _head = ["输入：%s" % self.input_path(),
                     "文件数：%d" % len(files),
                     "预设档位：%s" % (pm.SCREEN_LEVELS.get(self._screen_level, "-")
                                    if pm is not None else "（数据层不可用）"),
                     "本页微调：%s" % json.dumps(overlay, ensure_ascii=False,
                                               sort_keys=True, default=str)]
            # v3.1.22：把「跳过已堆栈成品」这条开关实际剔掉了几个记进流水
            _sk = list(getattr(self, "_skipped_stacked", None) or [])
            if _sk:
                _head.append("剔除已堆栈：%d 个" % len(_sk))
            self._runlog = applog.open_run(
                _proc or applog.run_dir_of(_in), "筛选", head=_head)
            if self._runlog:
                self._runlog.write("[筛选参数] %s" % json.dumps(
                    params, ensure_ascii=False, sort_keys=True, default=str))
        except Exception:
            self._runlog = None

        self._worker = BatchWorker(files, params, self._workers, self._reserved,
                                   lambda: self.stop_requested, lambda: self.paused, self)
        self._worker.sig_row.connect(self.on_row)
        self._worker.sig_done.connect(self._on_batch_done)
        self._worker.sig_error.connect(self._on_batch_error)
        self._worker.start()

    def toggle_pause(self):
        if not self.running:
            return
        self.paused = not self.paused
        self.btn_pause.setText("继续识别" if self.paused else "暂停识别")
        if self.paused:
            self.status_lb.setText("已暂停：%d/%d" % (len(self.rows), len(self.files)))
        else:
            self.status_lb.setText("继续识别...")

    def request_stop(self):
        if not self.running:
            return
        self.stop_requested = True
        self.btn_stop.setEnabled(False)
        self.btn_pause.setEnabled(False)
        self.status_lb.setText("正在停止...")

    # ---- 行回填（主线程） ---- #
    # v3.1.70：结果**逐个放出**。引擎是「算完一张就送一张」，但并行时各进程耗时
    # 几乎相同（同尺寸同参数）→ 第 1 张到第 N 张其实在同一瞬间算完，界面一次要
    # 插 6~12 行、进度条一次跳 6~12 格，看着就像卡死。这里改成先入队、再由定时器
    # 一张一张放：**只是显示节奏变慢，行数 / 顺序 / 内容 / 总耗时都不变**。
    # 队列长度决定节奏（约 0.6 秒放完一批）：1 张 60ms、12 张 50ms、24 张 25ms。
    _DRAIN_TARGET_MS = 600      # 一批（当前队列）大约用多久放完
    _DRAIN_MIN_MS = 12          # 单张最快间隔（积压时兜底）
    _DRAIN_MAX_MS = 60          # 单张最慢间隔（只有一两张时慢慢放）
    _DRAIN_BULK = 40            # 队列超过这个数就被追上来了，每次多放几张

    def on_row(self, idx, row, total):
        if getattr(self, "_row_timer", None) is None:
            self._row_q = []
            self._row_timer = QTimer(self)
            self._row_timer.timeout.connect(self._drain_one)
        if total:
            self._row_total = int(total)
        self._row_q.append((int(idx), row))
        self._kick_drain()

    def _drain_interval(self):
        n = len(self._row_q) or 1
        step = self._DRAIN_TARGET_MS / float(n)
        return max(self._DRAIN_MIN_MS, min(self._DRAIN_MAX_MS, int(step)))

    def _kick_drain(self):
        """按当前队列长度重设节奏；已经在走就只改间隔，不重启。"""
        if not self._row_q:
            return
        self._row_timer.start(self._drain_interval())

    def _drain_one(self):
        q = getattr(self, "_row_q", None) or []
        take = self._DRAIN_BULK if len(q) > self._DRAIN_BULK else 1
        while q and take > 0:
            idx, row = q.pop(0)
            self._apply_row(idx, row)
            take -= 1
        if not q:
            self._row_timer.stop()
        else:
            self._row_timer.start(self._drain_interval())

    def _flush_rows(self):
        """停止 / 完成时把队列里剩下的立刻放完 —— 保证 rows 与导出 CSV 不缺行。"""
        timer = getattr(self, "_row_timer", None)
        if timer is not None:
            timer.stop()
        q = getattr(self, "_row_q", None) or []
        self._row_q = []
        for idx, row in q:
            self._apply_row(idx, row)

    def _apply_row(self, idx, row):
        self.rows.append(row)
        self._append_table_row(row)
        n_ok = sum(1 for r in self.rows if r.get("verdict") == "OK")
        n_bad = sum(1 for r in self.rows if r.get("verdict") == "BAD")
        n_err = sum(1 for r in self.rows if r.get("verdict") == "ERROR")
        t = getattr(self, "_row_total", 0) or len(self.files)
        self.status_lb.setText("处理中 %d/%d | OK:%d BAD:%d 错误:%d"
                               % (idx, t, n_ok, n_bad, n_err))
        self.progress.setRange(0, max(1, t))
        self.progress.setValue(idx)

    def _on_batch_error(self, msg, tb):
        self._write_error_log_note(msg, tb)
        # v3.0.70：筛选崩了也要给流水一个结论（applog.finish 容忍重复收尾）
        applog.finish(self._runlog, ok=False, msg=msg)
        self._runlog = None

    def _write_error_log_note(self, msg, tb):
        # v3.0.70：转发给 applog（含已格式化好的 traceback 文本）
        applog.error("批量分析失败：%s\n%s" % (msg, tb))

    def _fire_pipeline(self, key, state):
        """v3.0.22：向主窗口状态条上报执行事件（hook 由 MainWindow 注入）。

        与 _worker_done_hook 同一惯例：页面不知道主窗口存在，getattr 判断，
        主窗口缺席（离屏自检直接构造页面）时静默跳过。
        """
        hook = getattr(self, "_pipeline_hook", None)
        if callable(hook):
            try:
                hook(key, state)
            except Exception:
                pass

    def _on_batch_done(self, n_ok, n_bad, n_err, total, stopped, workers):
        # v3.1.70：先把「排队待显示」的行全部落表。否则下面按 len(self.rows) 出的
        # 完成数、进度条终值、导出 CSV 都会少最后一批（最后一批还压在队列里没放）。
        self._flush_rows()
        # v3.1.25：引擎的「背景光害」三判据门槛 = 本批全体帧中位数 × 倍数，只能在
        # 全部跑完后回判（`analyze_batch` 收尾已就地更新每行 verdict/issues）。表格
        # 是边跑边填的（on_row 流式），所以这里必须重刷一遍，否则显示的还是逐帧老结论。
        try:
            self.refresh_table()
        except Exception:
            traceback.print_exc()
        # v3.0.70：收尾运行流水（applog 容忍重复收尾：worker 崩溃时 error 先到，
        # 这里再调一次是空操作）
        applog.finish(self._runlog, ok=not stopped,
                      msg="OK %d / BAD %d / 错误 %d，共 %d 个文件%s"
                          % (n_ok, n_bad, n_err, total or len(self.files),
                             "（用户中止）" if stopped else ""))
        self._runlog = None
        self._fire_pipeline("filter", "done")   # v3.0.22：筛选段完成（中止也算收尾）
        self.running = False
        self.paused = False
        self.stop_requested = False
        self._stat_timer.stop()
        self.btn_run.setEnabled(True)
        self.btn_pause.setEnabled(False)
        self.btn_pause.setText("暂停识别")
        self.btn_stop.setEnabled(False)
        self.worker_box.setEnabled(True)
        self.btn_export.setEnabled(bool(self.rows))
        if n_err and n_ok == 0 and not self.rows:
            self._err("识别失败", "批量分析发生异常，详见用户目录下 error.log")
        if workers <= 0:
            mode = ""
        elif workers > 1:
            mode = "（%d 进程）" % workers
        else:
            mode = "（串行）"
        account = self._account_text()
        done = len(self.rows) if stopped else (total or len(self.files))
        if stopped:
            self.status_lb.setText("已停止%s：处理 %d | OK %d | BAD %d | 错误 %d%s"
                                   % (mode, done, n_ok, n_bad, n_err, account))
            self.stat_lb.setText("已停止 ｜ 已处理 %d 帧%s" % (len(self.rows), account))
        else:
            self.status_lb.setText("完成%s：共 %d | OK %d | BAD %d | 错误 %d%s"
                                   % (mode, done, n_ok, n_bad, n_err, account))
            self.stat_lb.setText("进度 %d/%d ｜ 已结束%s" % (len(self.rows),
                                                            len(self.rows), account))
        self.progress.setValue(len(self.rows))
        hook = getattr(self, "_worker_done_hook", None)
        if callable(hook):
            try:
                hook(n_ok, n_bad, n_err, total, stopped, workers)
            except Exception:
                traceback.print_exc()
        # v3.0.7：识别结果一变就同步刷新②页「可用帧」与帧列表——
        # 这样即便用户此刻正停在②页（识别在后台跑），数字也会跟着更新。
        sp = getattr(getattr(self, "app", None), "stack_page", None)
        if sp is not None:
            fn = getattr(sp, "refresh_source_info", None)
            if callable(fn):
                try:
                    fn()
                except Exception:
                    pass

    # ------------------------------------------------------------------ #
    # 统计
    # ------------------------------------------------------------------ #
    @staticmethod
    def _fmt_dur(sec):
        sec = max(0.0, float(sec))
        if sec < 60:
            return "%.0fs" % sec
        m, s = divmod(int(round(sec)), 60)
        if m < 60:
            return "%d分%02ds" % (m, s)
        h, m = divmod(m, 60)
        return "%d时%02d分" % (h, m)

    def _tick_stat(self):
        if not self.running or not self._t0:
            return
        i = len(self.rows)
        total = len(self.files)
        elapsed = time.time() - self._t0
        per = elapsed / i if i else 0.0
        eta = max(0.0, (total - i) * per)
        self.stat_lb.setText("进度 %d/%d ｜ 已用 %.1fs ｜ 单帧均 %.2fs ｜ 预计剩余 %s"
                             % (i, total, elapsed, per, self._fmt_dur(eta)))

    def _account_text(self):
        rows = self.rows
        done = len(rows)
        wall = (time.time() - self._t0) if self._t0 else 0.0
        cpu_sum = sum(float(r.get("elapsed") or 0.0) for r in rows)
        txt = " ｜ 总用时 %.1fs" % wall
        if done:
            txt += " ｜ 单帧均 %.2fs" % (wall / done)
        if done and cpu_sum > 0:
            txt += " ｜ 等效串行均 %.2fs" % (cpu_sum / done)
            if wall > 0 and cpu_sum / wall >= 1.05:
                txt += " ｜ 加速 %.1fx" % (cpu_sum / wall)
        return txt
