# -*- coding: utf-8 -*-
"""astro_gui.filterpage.run —— `_RunMixin`：识别批处理的运行控制。

输入目录 / 单张图片的选择与浏览、引擎参数收集（全局该档 + 本页微调）、
开始 / 暂停 / 停止、worker 行回填（含运行流水与错误日志）、以及底部统计文本。

（自 `astro_gui/filterpage.py` 拆分而来；对外接口由包 `__init__` 统一再导出。）
"""
from i18n import t  # i18n
import json
import os
import statistics
import time
import traceback

import applog
import astro_image_filter as af
from PySide6.QtCore import Qt, QTimer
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
            self.status_lb.setText(t("输入：%s") % path)

    def input_path(self):
        """本次识别的「输入路径」。

        v3.1.86：由帧组素材清单驱动时，输入框是空的（文本会被当成真路径），
        这里返回那份文件的**公共父目录** —— 只用于日志落点（`process_files`）
        与状态栏显示，不参与取文件（取文件见 `collect_files`）。
        跨盘 / 跨根时 `os.path.commonpath` 会抛异常，退回第一个文件的目录。
        """
        if self.has_file_list():
            files = list(self._list_files or [])
            if not files:
                return ""
            try:
                return os.path.commonpath([os.path.dirname(f) for f in files])
            except (ValueError, OSError):
                return os.path.dirname(files[0])
        return self.input_edit.text().strip()

    def browse_input(self):
        # v3.1.86：手动挑目录 = 明确不要帧组清单了。但只在**真的选到东西**之后
        # 才退出清单模式 —— 用户点开对话框又取消，原来的 74 帧不能就这么没了。
        start = self.input_path() or ""
        path = QFileDialog.getExistingDirectory(self, t("选择亮场目录"), start)
        if not path:
            path, _f = QFileDialog.getOpenFileName(
                self, t("或选择单张图片"), start,
                t("天文图像 (*.fit *.fits *.fts *.tif *.tiff *.png *.jpg *.cr2 *.nef "
                "*.arw *.dng);;所有文件 (*.*)"))
        if path:
            self.clear_file_list()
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
                self._err(t("参数错误"), t("以下参数不是有效数字：\n") + "\n".join(bad))
                return None
            for key in ("min_stars", "min_star_area", "max_star_area",
                        "fwhm_top_n"):
                params[key] = int(params[key])
            for key, sw in self.judge_switches.items():
                params["enable_" + key] = bool(sw.isChecked())
            return params
        overlay, bad = self._collect_overlay()
        if bad:
            detail = "\n".join(
                "%s（%s）" % (self._specs[k][1] if k in self._specs else k, k)
                for k in bad)
            self._err(t("参数错误"), t("以下参数不是有效数字：\n") + detail)
            return None
        # v3.1.110：三档共用项先落全局再取参数 —— 用户改完直接点开始识别时，
        # 失焦事件未必先到，这里兜一次（已写过则不重复写）。
        self._commit_global_params()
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
        # v3.1.86：由帧组素材清单驱动时，**不扫目录**，直接用那份列表。
        # 扫描规则（忽略后期工作目录 / png-jpg / 尺寸不合）在这里不适用：这份
        # 清单就是项目「帧组」里登记的真实素材，来源已经过同一套口径筛过了。
        # 只保留「跳过已堆栈成品」开关 —— 它是用户显式勾的意愿，且判据与项目
        # 扫素材同一条（`_is_stacked_file`）。
        if self.has_file_list():
            files = [f for f in (self._list_files or []) if os.path.isfile(f)]
            missing = len(self._list_files or []) - len(files)
            self._skipped_stacked = []
            if self.skip_stack_sw.isChecked():
                kept = []
                for f in files:
                    if self._is_stacked_file(f):
                        self._skipped_stacked.append(f)
                    else:
                        kept.append(f)
                files = kept
            if self._test_limit > 0:
                files = files[:self._test_limit]
            if not files:
                if not quiet:
                    self._warn(t("提示"),
                               t("这一组的素材一个都读不到（可能被移动 / 清理过）。\n"
                               "缺失 %d 个文件。") % max(0, missing))
                return None
            if missing and not quiet:
                # 不弹窗打断（用户已经看到这一组了），记进这次运行的流水头
                self._list_missing = int(missing)
            return files
        inp = self.input_path()
        if not inp:
            if not quiet:
                self._warn(t("提示"), t("请先选择输入目录或文件"))
            return None
        if not os.path.exists(inp):
            if not quiet:
                self._err(t("错误"), t("输入路径不存在: %s") % inp)
            return None
        files = af.collect_files(inp, af.SUPPORTED_EXTS)
        # v3.1.76：与项目扫描同一套口径 —— 后期工作目录（stack / process /
        # aligned / process_files …）里的文件，以及 png/jpg/tiff 图片一律不收；
        # 收进来只会得到一堆「2 种尺寸」的假帧组。
        # ⚠️ 只在**选的是目录**时过滤：用户直接点名一个文件，那是明确意图，照收。
        # ⚠️ pm 是可选依赖（缺数据层时本页仍要能用），取不到就不过滤。
        if os.path.isdir(inp) and pm is not None:
            try:
                files = [f for f in files if not pm.is_ignored_source(f, inp)]
            except Exception:
                traceback.print_exc()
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
                self._warn(t("提示"), t("未找到支持的图像文件"))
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
        # v3.1.86：记下这一批**真正用的参数** —— 写回筛选缓存时算参数指纹要用它，
        # 不能等跑完再从界面现读（跑完再改参数格会把结论挂到错误的键上）。
        self._batch_params = params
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
        self._elapsed_hist = []      # v3.1.71：上一批的单帧耗时不能用来算这一批的节奏
        self._drain_started = False  # 开头重新攒存货
        self._next_due = 0.0         # 绝对排期时间轴也重置
        if getattr(self, "_row_timer", None) is not None:
            self._row_timer.stop()
        self._preview_plain = None
        self._preview_marked = None
        self._preview_path = None
        self._preview_info = ""
        self._clear_color_cache()
        self.view.clear(t("识别中…点击表格行查看该帧星点检测结果"))
        self.pv_info.setText("")
        self.progress.setRange(0, max(1, len(files)))
        self.progress.setValue(0)
        self._t0 = time.time()
        self.stat_lb.setText(t("进度 0/%d ｜ 已用 0.0s ｜ 单帧均 - ｜ 预计剩余 -") % len(files))

        sel = self.worker_box.currentText()
        if sel == t("自动"):
            self._workers = None
            self._reserved = 1          # GUI 预留 1 核
        else:
            self._workers = max(1, int(sel))
            self._reserved = 0
        mode_txt = (t("自动") if self._workers is None else
                    (t("%d 进程") % self._workers if self._workers > 1 else t("串行")))

        self.btn_run.setEnabled(False)
        self.btn_pause.setEnabled(True)
        self.btn_pause.setText(t("暂停识别"))
        self.btn_stop.setEnabled(True)
        self._fire_pipeline("filter", "running")   # v3.0.22：状态条点亮筛选段
        self.worker_box.setEnabled(False)
        self.btn_export.setEnabled(False)
        self.running = True
        self.paused = False
        self.stop_requested = False
        self.status_lb.setText(t("识别 %d 个文件...（处理模式：%s）") % (len(files), mode_txt))
        self._stat_timer.start()

        # v3.0.70：本次筛选的运行流水。本页的 worker 不发逐行日志（只回填表格行），
        # 所以这里记的是「参数 + 起止 + 结果」三段 —— 足够回答「当时怎么设的、
        # 跑完什么结果」，格式与留存一律交给 applog。
        try:
            # v3.0.81：落点改「输入目录\\process_files」（过程文件子目录，与项目
            # 口径一致），不再直接散在输入目录里；输入目录算不出来才退回老口径。
            _in = self.input_path()
            _proc = os.path.join(_in, "process_files") if _in else ""
            _head = [t("输入：%s") % self.input_path(),
                     t("文件数：%d") % len(files)]
            if self.has_file_list():
                # v3.1.86：这批是从项目「帧组 → 手动筛选」送过来的
                _head.append(t("素材来源：帧组 %s") % (self._list_label or t("（未命名）")))
                _miss = int(getattr(self, "_list_missing", 0) or 0)
                if _miss:
                    _head.append(t("不在盘上：%d 个（已跳过）") % _miss)
            _head += [t("预设档位：%s") % (pm.SCREEN_LEVELS.get(self._screen_level, "-")
                                    if pm is not None else t("（数据层不可用）")),
                     t("本页微调：%s") % json.dumps(overlay, ensure_ascii=False,
                                               sort_keys=True, default=str)]
            # v3.1.22：把「跳过已堆栈成品」这条开关实际剔掉了几个记进流水
            _sk = list(getattr(self, "_skipped_stacked", None) or [])
            if _sk:
                _head.append(t("剔除已堆栈：%d 个") % len(_sk))
            self._runlog = applog.open_run(
                _proc or applog.run_dir_of(_in), t("筛选"), head=_head)
            if self._runlog:
                self._runlog.write(t("[筛选参数] %s") % json.dumps(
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
        self.btn_pause.setText(t("继续识别") if self.paused else t("暂停识别"))
        if self.paused:
            self.status_lb.setText(t("已暂停：%d/%d") % (len(self.rows), len(self.files)))
        else:
            self.status_lb.setText(t("继续识别..."))

    def request_stop(self):
        if not self.running:
            return
        self.stop_requested = True
        self.btn_stop.setEnabled(False)
        self.btn_pause.setEnabled(False)
        self.status_lb.setText(t("正在停止..."))

    # ---- 行回填（主线程） ---- #
    # v3.1.70：结果**逐个放出**。引擎是「算完一张就送一张」，但并行时各进程耗时
    # 几乎相同（同尺寸同参数）→ 第 1 张到第 N 张其实在同一瞬间算完，界面一次要
    # 插 6~12 行、进度条一次跳 6~12 格，看着就像卡死。这里改成先入队、再由定时器
    # 一张一张放：**只是显示节奏变慢，行数 / 顺序 / 内容 / 总耗时都不变**。
    #
    # v3.1.71：节奏改成「跟随真实产出速度」，并预留开头那 0.5 秒的存货。
    # 平均产出一张要多久 = 单帧耗时中位数 ÷ 进程数（12 进程 2.61s → 218ms，
    # 6 进程 1.66s → 277ms），与实测总吞吐的倒数基本一致（4.93 / 3.65 帧每秒）。
    # 按这个间隔匀速放，队列里就始终留着一批货，放完正好接上下一批 —— 屏幕上
    # 一张接一张，中间不再出现「什么都还没来」的长空档。
    # 再叠一层反馈：队列比一批多就**加快**（只加快、不放慢，放慢会把间隔拉大）。
    _DRAIN_LEAD_MS = 500       # 开头先攒 0.5 秒再开始放（留一点存货）
    _DRAIN_TARGET_MS = 600     # 拿不到任何速率时的兜底：一批大约用多久放完
    _DRAIN_MIN_MS = 20         # 单张最快间隔（严重积压时兜底）
    _DRAIN_MAX_MS = 1200       # 单张最慢间隔
    _DRAIN_BULK = 80           # 队列积压到这个数就每次多放几张（免得越落越远）
    _ELAPSED_KEEP = 40         # 单帧耗时只留最近 N 个算中位数

    def on_row(self, idx, row, total):
        if getattr(self, "_row_timer", None) is None:
            self._row_q = []
            self._elapsed_hist = []
            self._row_timer = QTimer(self)
            # v3.1.71：CoarseTimer 精度 ±5%，203ms 的间隔会慢慢漂到 240ms，
            # 累积下来每批都放不完 → 队列越落越远。换成精确计时器。
            self._row_timer.setTimerType(Qt.PreciseTimer)
            self._row_timer.timeout.connect(self._drain_one)
        if total:
            self._row_total = int(total)
        try:
            el = float(row.get("elapsed") or 0.0)
        except (TypeError, ValueError):
            el = 0.0
        if el > 0:
            self._elapsed_hist.append(el)
            if len(self._elapsed_hist) > self._ELAPSED_KEEP:
                del self._elapsed_hist[:-self._ELAPSED_KEEP]
        self._row_q.append((int(idx), row))
        self._kick_drain()

    def _workers_in_use(self):
        """实际会开几个进程（「自动」档要按同一套口径推出来，否则节奏算错）。"""
        w = getattr(self, "_workers", None)
        if w:
            return max(1, int(w))
        try:
            return max(1, int(af.auto_worker_count(
                len(getattr(self, "files", None) or []),
                reserved_cores=getattr(self, "_reserved", 0) or 0)))
        except Exception:
            return 1

    def _drain_interval(self):
        """这一张该等多久再放（毫秒）。"""
        n = len(getattr(self, "_row_q", None) or []) or 1
        w = self._workers_in_use()
        hist = getattr(self, "_elapsed_hist", None) or []
        if hist:
            # 平均产出一张的间隔 = 单帧耗时 ÷ 进程数（12 进程 2.70s → 225ms，
            # 实测总吞吐 238ms，两者差 6%，走这个口径最稳）。
            base = statistics.median(hist) * 1000.0 / w
        else:
            base = self._DRAIN_TARGET_MS / float(n)
        # v3.1.71：积压多了只**加快**（clamp 1.0~1.5，温和）。
        #
        # 试过但**不要再用**的三条（都实测过，全都会让空档变多）：
        #   ① 按「上一批的真实间隔」定节奏 —— 引擎返回是「一簇 + 零星」，
        #      一批结果会在 0.2~0.7s 内陆续回来，量出来的速率能偏大 2.6 倍；
        #   ② 「队列少就放慢」—— 把 0.22s 拉成 0.4s，空档反而更明显；
        #   ③ 「只剩两张时拖长 1.8 倍」—— 开头就把节奏拖慢，后面一路积压。
        load = n / float(w)
        step = base / max(1.0, min(1.5, load))
        return int(max(self._DRAIN_MIN_MS, min(self._DRAIN_MAX_MS, step)))

    def _kick_drain(self):
        """队列有货就让它开始走；已经在走就不打断（打断会把间隔越拖越长）。"""
        if not self._row_q:
            return
        if self._row_timer.isActive():
            return
        self._next_due = 0.0            # 重新起排期，不继承上一段的时间轴
        if not getattr(self, "_drain_started", False):
            self._drain_started = True
            self._row_timer.start(self._DRAIN_LEAD_MS)      # 开头攒够 0.5 秒
        else:
            step = self._drain_interval()
            self._next_due = time.perf_counter() + step / 1000.0
            self._row_timer.start(step)

    def _drain_one(self):
        q = getattr(self, "_row_q", None) or []
        take = self._DRAIN_BULK if len(q) > self._DRAIN_BULK else 1
        while q and take > 0:
            idx, row = q.pop(0)
            self._apply_row(idx, row)
            take -= 1
        if not q:
            self._row_timer.stop()
            self._next_due = 0.0
            return
        # v3.1.71：按**绝对时刻表**排下一张 —— 某次 tick 迟到多少，下一张就提前
        # 多少补回来，间隔不会越漂越长（普通的「每次重启 N 毫秒」会累积漂移）。
        step = self._drain_interval()
        now = time.perf_counter()
        due = getattr(self, "_next_due", 0.0) or now
        due += step / 1000.0
        if due < now - 0.5:             # 落后太多就别追了，从现在重新起算
            due = now + step / 1000.0
        self._next_due = due
        self._row_timer.start(max(1, int(round((due - now) * 1000.0))))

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
        _tot = getattr(self, "_row_total", 0) or len(self.files)
        self.status_lb.setText(t("处理中 %d/%d | OK:%d BAD:%d 错误:%d")
                               % (idx, _tot, n_ok, n_bad, n_err))
        self.progress.setRange(0, max(1, _tot))
        self.progress.setValue(idx)

    def _on_batch_error(self, msg, tb):
        self._write_error_log_note(msg, tb)
        # v3.0.70：筛选崩了也要给流水一个结论（applog.finish 容忍重复收尾）
        applog.finish(self._runlog, ok=False, msg=msg)
        self._runlog = None

    def _write_error_log_note(self, msg, tb):
        # v3.0.70：转发给 applog（含已格式化好的 traceback 文本）
        applog.error(t("批量分析失败：%s\n%s") % (msg, tb))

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
                      msg=t("OK %d / BAD %d / 错误 %d，共 %d 个文件%s")
                          % (n_ok, n_bad, n_err, total or len(self.files),
                             t("（用户中止）") if stopped else ""))
        self._runlog = None
        self._fire_pipeline("filter", "done")   # v3.0.22：筛选段完成（中止也算收尾）
        self.running = False
        self.paused = False
        self.stop_requested = False
        self._stat_timer.stop()
        self.btn_run.setEnabled(True)
        self.btn_pause.setEnabled(False)
        self.btn_pause.setText(t("暂停识别"))
        self.btn_stop.setEnabled(False)
        self.worker_box.setEnabled(True)
        self.btn_export.setEnabled(bool(self.rows))
        if n_err and n_ok == 0 and not self.rows:
            self._err(t("识别失败"), t("批量分析发生异常，详见用户目录下 error.log"))
        if workers <= 0:
            mode = ""
        elif workers > 1:
            mode = t("（%d 进程）") % workers
        else:
            mode = t("（串行）")
        account = self._account_text()
        done = len(self.rows) if stopped else (total or len(self.files))
        if stopped:
            self.status_lb.setText(t("已停止%s：处理 %d | OK %d | BAD %d | 错误 %d%s")
                                   % (mode, done, n_ok, n_bad, n_err, account))
            self.stat_lb.setText(t("已停止 ｜ 已处理 %d 帧%s") % (len(self.rows), account))
        else:
            self.status_lb.setText(t("完成%s：共 %d | OK %d | BAD %d | 错误 %d%s")
                                   % (mode, done, n_ok, n_bad, n_err, account))
            self.stat_lb.setText(t("进度 %d/%d ｜ 已结束%s") % (len(self.rows),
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
        # v3.1.86：这批若来自「项目 → 帧组 → 手动筛选」，把结论合并写回项目。
        # 放在最后：上面已经把完成状态写进 status_lb，这里只往尾巴上追加一句，
        # 不会被覆盖。
        self._write_back_screen(stopped)

    def _write_back_screen(self, stopped):
        """把本批筛选结论合并写回项目缓存（v3.1.86，帧组「手动筛选」专用）。

        保护规则（用户 2026-10-23 定 B 案时确认）：
          · **只覆盖这批帧**（`pm.merge_screen_cache` 按键合并），项目里没参与
            本次筛选的组原样保留 —— 整份重写会把别的组几百上千帧结论全丢掉；
          · 参数指纹取**开始识别时那一份参数**（`_batch_params`），不从界面现读 ——
            跑完再改参数格不该影响这次写回的归属；
          · 用户中途停止也写：已经算出来的那些行结论是有效的，不写等于白跑。
        """
        if not self.has_file_list() or not isinstance(self._list_proj, dict):
            return
        if pm is None:
            return
        rows = [r for r in (self.rows or [])
                if isinstance(r, dict) and r.get("path")]
        if not rows:
            return
        params = getattr(self, "_batch_params", None) or {}
        # v3.1.201：**有人真的动过结论**（双击切 OK/BAD、删过帧）才记「已手动筛选」，
        # 只是进本页点了一遍开始、看了一遍不算（用户 2026-12-02 定）。必须在写回前
        # 取：本函数末尾会把 `_manual_dirty` 清掉。
        was_manual = bool(getattr(self, "_manual_dirty", False))
        try:
            key = pm.screen_params_key(params)
            # 先看盘上原来的参数指纹，用于下面判断「这次是不是换了参数」。
            # ⚠️ 正常路径下 `set_file_list()` 已把项目口径（档位 + 微调）搬上本页，
            #    两边指纹必然相同 → 走「按键合并、别的组原样保留」。
            #    只有用户跑之前手动改过参数格（或项目档位是历史脏值）才会不一致，
            #    此时 merge 按「参数变了」整份替换 —— 语义是对的（旧结论本就不可信），
            #    但别的组下次要重算，所以下面必须把这件事明确说出来。
            old = pm._read_screen_cache_raw(self._list_proj)
            old_key = str((old or {}).get("params_key") or "")
            path = pm.merge_screen_cache(self._list_proj, key, rows)
        except Exception:
            traceback.print_exc()
            return
        if not path:
            self.status_lb.setText(
                self.status_lb.text() + t(" ｜ ⚠ 写回项目失败（过程文件目录不可写）"))
            return
        # v3.1.201：记「这组的手动筛选时间」—— 帧组表显示「已手动筛选」，
        # 堆栈时抄进台账；之后这个时间变了，那组就会被判「有变化、该重堆」。
        if was_manual:
            try:
                pm.mark_manual_screened(self._list_proj,
                                        [r.get("path") for r in rows])
            except Exception:
                traceback.print_exc()
        if old_key and old_key != key:
            self.status_lb.setText(
                self.status_lb.text()
                + t(" ｜ ⚠ 本次参数与项目上次筛选不同：只写了这批 %d 帧，"
                  "其他组的旧结论已作废、下次执行会重算") % len(rows))
            # ★★ v3.1.125：这条分支**同样真的把结论写进了项目**（走整份替换），
            #    必须通知主窗口弹提示 + 刷新详情页。以前这里直接 return，用户切页后
            #    既看不到提示、详情页也没刷新（2026-10-26 实测正是这个：他先跑过一次
            #    一键执行把参数指纹写成别的值，之后手动筛选必然落到这条分支）。
            self._manual_dirty = False
            self._fire_written(rows)
            return
        n_ok = sum(1 for r in rows if r.get("verdict") == "OK")
        n_bad = sum(1 for r in rows if r.get("verdict") == "BAD")
        self._list_written = (len(rows), n_ok, n_bad)
        self.status_lb.setText(
            self.status_lb.text()
            + t(" ｜ 已写回项目 %d 帧（OK %d / BAD %d），别的组不受影响")
            % (len(rows), n_ok, n_bad))
        self._manual_dirty = False
        self._fire_written(rows)

    def flush_screen_to_project(self):
        """离开本页前，把**手动改动**写回项目（v3.1.156）。

        以前写回只发生在「识别跑完那一刻」—— 之后再双击改判定、删掉的帧都只停在
        内存里，用户返回项目详情页就丢了（用户 2026-10-31 问起这件事）。
        现在切页时补写一次：走 `_write_back_screen` 同一套逻辑（按键合并，
        项目里没参与本批的组原样保留）。

        Returns:
            bool: 是否真的写了（没改动 / 不是项目来的批次 → False）。
        """
        if not getattr(self, "_manual_dirty", False):
            return False
        if not self.has_file_list() or not isinstance(self._list_proj, dict):
            return False
        try:
            self._write_back_screen(False)
        except Exception:
            traceback.print_exc()
            return False
        return True

    def _fire_written(self, rows):
        """通知主窗口「这批结论已写回项目」—— 弹提示 + 让详情页刷新（v3.1.125）。

        单独抽出来，是因为写回**有三条分支都能成功**（按键合并 / 参数变了整份替换 /
        用户中途停止但已有结论），每条都要通知；以前只有最后一条调钩子。

        Args:
            rows: 本批写回的结论行（`dict` 列表，至少含 `verdict`）。
        """
        hook = getattr(self, "_screen_written_hook", None)
        if not callable(hook):
            return
        rows = [r for r in (rows or []) if isinstance(r, dict)]
        n_ok = sum(1 for r in rows if r.get("verdict") == "OK")
        n_bad = sum(1 for r in rows if r.get("verdict") == "BAD")
        try:
            hook(self._list_proj, len(rows), n_ok, n_bad)
        except TypeError:
            # 老钩子只收 (proj, n_frames)—— 别为了多两个参数把提示整个吞掉
            try:
                hook(self._list_proj, len(rows))
            except Exception:
                traceback.print_exc()
        except Exception:
            traceback.print_exc()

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
            return t("%d分%02ds") % (m, s)
        h, m = divmod(m, 60)
        return t("%d时%02d分") % (h, m)

    def _tick_stat(self):
        if not self.running or not self._t0:
            return
        i = len(self.rows)
        total = len(self.files)
        elapsed = time.time() - self._t0
        per = elapsed / i if i else 0.0
        eta = max(0.0, (total - i) * per)
        self.stat_lb.setText(t("进度 %d/%d ｜ 已用 %.1fs ｜ 单帧均 %.2fs ｜ 预计剩余 %s")
                             % (i, total, elapsed, per, self._fmt_dur(eta)))

    def _account_text(self):
        rows = self.rows
        done = len(rows)
        wall = (time.time() - self._t0) if self._t0 else 0.0
        cpu_sum = sum(float(r.get("elapsed") or 0.0) for r in rows)
        txt = t(" ｜ 总用时 %.1fs") % wall
        if done:
            txt += t(" ｜ 单帧均 %.2fs") % (wall / done)
        if done and cpu_sum > 0:
            txt += t(" ｜ 等效串行均 %.2fs") % (cpu_sum / done)
            if wall > 0 and cpu_sum / wall >= 1.05:
                txt += t(" ｜ 加速 %.1fx") % (cpu_sum / wall)
        return txt
