# -*- coding: utf-8 -*-
"""pipeline_runner.py —— 项目自动处理后台执行器（v3.0.24）

职责：把「一键执行本项目」从页面驱动（自动填筛选页→跳页→串联堆栈页）改为
独立后台执行——直接调用识别引擎（astro_image_filter）与堆栈引擎（astro_stack），
不占用筛选/堆栈页的 worker，页面照常手工操作互不干扰。

结构：
    ProjectPipelineQueue   FIFO 队列（串行，一次只跑一个项目），主线程持有
    _ProjectWorker         单项目流水线工作线程：筛选 → 对齐 → 叠加输出

信号流（全部跨线程 Sig/Slot，UI 安全）：
    queue.sig_snapshot(list)        队列快照：[{"id","name","state"}...] 第 0 项为运行中
    queue.sig_stage(pid, stage, i, total)   stage ∈ filter/align/stack
    queue.sig_log(pid, line)
    queue.sig_project_done(pid, ok, msg)

v3.0.50：堆栈成功后额外把结果落盘（`pm.save_stack_result`，写进输出目录的
stack_result.json）——库首页信息行的「已堆栈 / 堆栈累计时间 / 有新素材」全靠它。
落盘失败不影响本次处理结果（包在 try 里）。
"""
import copy
import os
import traceback

from PySide6.QtCore import QObject, QThread, Signal

import project_model as pm

try:
    import astro_image_filter as af
except Exception:                                # pragma: no cover
    af = None
try:
    import astro_stack as ast
except Exception:                                # pragma: no cover
    ast = None


# --------------------------------------------------------------------------- #
# 项目配置 → 引擎参数
# --------------------------------------------------------------------------- #
def stack_params_for_project(proj):
    """由项目 dict 生成堆栈引擎参数（口径与 stack_page_qt._build_params 一致）。

    proj.process 存的是「值」（align/similarity 等），proj.output 存输出开关；
    canvas 例外——详情页存的是显示文本，需经 CANVAS_VALUES 反查。
    输出命名模板 name_tpl 引擎暂不支持，忽略（与页面行为一致）。
    """
    pr = proj.get("process") or {}
    out = proj.get("output") or {}
    p = ast.default_params()
    p["align_mode"] = pr.get("align") or "similarity"
    p["align_strategy"] = pr.get("align_strategy") or "chain"
    p["stack_mode"] = pr.get("stack") or "kappa"
    p["kappa"] = float(pm.norm_kappa(pr.get("kappa")))
    p["kappa_iters"] = int(float(pm.norm_kappa(pr.get("kappa_iters"))))
    p["ref_mode"] = pr.get("ref") or "best"
    p["ref_frame"] = (pr.get("ref_frame") or "").strip()

    seg = pr.get("seg") or pm.SEG_TEXTS[0]
    if seg == pm.SEG_TEXTS[3]:                    # 不分段：全部帧一起叠加
        p["segment_mode"] = "off"
        p["seg_index"] = 0
    elif seg == pm.SEG_TEXTS[2]:                  # 指定段号
        p["segment_mode"] = "largest"
        try:
            p["seg_index"] = max(1, int(pr.get("seg_no") or 1))
        except (TypeError, ValueError):
            p["seg_index"] = 1
    else:                                         # 只堆最大段 / 逐段全部输出
        p["segment_mode"] = "largest"
        p["seg_index"] = 0

    p["canvas_mode"] = {v: k for k, v in pm.CANVAS_VALUES.items()}.get(
        pr.get("canvas"), "min")
    try:
        p["min_cover"] = max(1, int(float(pr.get("min_cover") or 1)))
    except (TypeError, ValueError):
        p["min_cover"] = 1
    if p["segment_mode"] == "off":
        p["seg_min_frac"] = 0.0
    else:
        try:
            p["seg_min_frac"] = float(pr.get("seg_min_frac") or 0.80)
        except (TypeError, ValueError):
            p["seg_min_frac"] = 0.80

    od = (out.get("dir") or "").strip() or (pr.get("out_dir") or "").strip()
    p["out_dir"] = od
    p["save_fits"] = bool(out.get("save_fits", True))
    p["save_png"] = bool(out.get("save_png", True))
    p["save_report"] = bool(out.get("save_report", True))
    p["parallel_level"] = pr.get("parallel") or "balanced"
    p["parallel_workers"] = 0
    p["gpu_accel"] = pr.get("gpu") or "auto"
    p["sky_norm"] = bool(pr.get("sky_norm", True))
    p["mem_budget_mb"] = 0
    p["process_dir"] = (out.get("process_dir") or "").strip()
    p["clean_process"] = not bool(out.get("keep_process", True))
    if p["clean_process"]:
        p["save_report"] = False
    if not p["save_fits"] and not p["save_png"] and not p["save_report"]:
        p["save_fits"] = True          # 后台无人值守，兜底至少落 FITS
    return p


def is_seg_all(proj):
    """分段策略是否为「逐段全部输出」（对应引擎 run_stack_all_segments）。"""
    return ((proj.get("process") or {}).get("seg") or pm.SEG_TEXTS[0]) == pm.SEG_TEXTS[1]


# --------------------------------------------------------------------------- #
# 单项目流水线工作线程
# --------------------------------------------------------------------------- #
class _ProjectWorker(QThread):
    sig_stage = Signal(str, int, int)          # stage(filter/align/stack), i, total
    sig_log = Signal(str)
    sig_done = Signal(object)                  # dict：ok/stopped/n_ok/n_bad/results/msg
    sig_error = Signal(str, str)               # msg, traceback

    def __init__(self, proj, parent=None):
        super().__init__(parent)
        self._proj = proj
        self._stop = False

    def stop(self):
        self._stop = True

    def run(self):
        proj = self._proj
        raw = (proj.get("raw_dir") or "").strip()
        try:
            if af is None:
                raise RuntimeError("识别引擎 astro_image_filter 不可用")
            if ast is None:
                raise RuntimeError("堆栈引擎 astro_stack 不可用")

            # ① 筛选识别（输入＝帧组页「原始素材目录」最顶层地址，递归由引擎处理）
            self.sig_stage.emit("filter", 0, 0)
            files = af.collect_files(raw, af.SUPPORTED_EXTS)
            files = [f for f in files
                     if not os.path.basename(f).upper().startswith("STACK_")]
            if not files:
                raise RuntimeError("素材目录里没有可识别的图像文件")
            params = pm.filter_params_for_project(proj.get("process"))
            rows, n_ok, n_bad, _n_err, stopped, _used = af.analyze_batch(
                files, params, workers=None, use_parallel=True, reserved_cores=1,
                on_row=lambda i, r, t: self.sig_stage.emit("filter", int(i), int(t or 0)),
                should_stop=lambda: self._stop, should_pause=lambda: False)
            if stopped or self._stop:
                self.sig_done.emit({"ok": False, "stopped": True,
                                    "msg": "已在筛选阶段中止"})
                return
            ok_frames = sorted(r["path"] for r in (rows or [])
                               if isinstance(r, dict)
                               and r.get("verdict") == "OK" and r.get("path"))
            if not ok_frames:
                raise RuntimeError("筛选完成但没有 OK 帧可堆栈（OK 0 / BAD %d）" % n_bad)
            self.sig_log.emit("筛选完成：OK %d / BAD %d，开始对齐堆栈" % (n_ok, n_bad))

            # ② 对齐 → ③ 叠加输出（引擎 sig_step：load/align→对齐，stack/out→叠加）
            sp = stack_params_for_project(proj)

            def on_step(kind, i, total, text):
                stage = "align" if kind in ("load", "align") else "stack"
                self.sig_stage.emit(stage, int(i or 0), int(total or 0))

            if is_seg_all(proj):
                results = ast.run_stack_all_segments(
                    ok_frames, sp, on_step=on_step,
                    stop_flag=lambda: self._stop, log=self.sig_log.emit)
            else:
                results = [ast.run_stack(
                    ok_frames, sp, on_step=on_step,
                    stop_flag=lambda: self._stop, log=self.sig_log.emit)]
            if self._stop:
                self.sig_done.emit({"ok": False, "stopped": True,
                                    "msg": "已在堆栈阶段中止"})
                return
            # v3.0.50：堆栈结果落盘 —— 库首页信息行的「已堆栈 / 堆栈累计时间 /
            # 有新素材」全靠这份文件。落在输出目录，失败不影响本次处理结果。
            try:
                outs = []
                for r in (results or []):
                    if not isinstance(r, dict):
                        continue
                    for k in ("out_fits", "out_fits16", "out_png"):
                        v = r.get(k)
                        if v:
                            outs.append(str(v))
                            break
                pm.save_stack_result(proj, ok_frames, outs)
            except Exception:
                pass
            self.sig_done.emit({"ok": True, "stopped": False,
                                "n_ok": n_ok, "n_bad": n_bad,
                                "results": results,
                                "msg": "完成：OK %d / BAD %d" % (n_ok, n_bad)})
        except Exception as e:
            self.sig_error.emit("%s: %s" % (type(e).__name__, e),
                                traceback.format_exc())


# --------------------------------------------------------------------------- #
# FIFO 队列（主线程持有）
# --------------------------------------------------------------------------- #
class ProjectPipelineQueue(QObject):
    sig_snapshot = Signal(object)                       # [{"id","name","state"}...]
    sig_stage = Signal(str, str, int, int)              # pid, stage, i, total
    sig_log = Signal(str, str)                          # pid, line
    sig_project_done = Signal(str, bool, str)           # pid, ok, msg

    def __init__(self, parent=None):
        super().__init__(parent)
        self._pending = []        # proj 快照（排队中）
        self._current = None      # proj 快照（运行中）
        self._worker = None

    # ------------------------------------------------------------------ #
    def enqueue(self, proj):
        """项目快照入队（深拷贝，执行期间用户改配置不影响本次运行）。"""
        snap = copy.deepcopy(proj)
        self._pending.append(snap)
        self._emit_snapshot()
        self._kick()
        return self.position_of(snap.get("id"))

    def cancel(self, proj_id):
        """取消：排队中的直接移除；运行中的置停止标志（引擎在断点退出）。"""
        for i, p in enumerate(self._pending):
            if p.get("id") == proj_id:
                self._pending.pop(i)
                self._emit_snapshot()
                return "removed"
        if self._current and self._current.get("id") == proj_id \
                and self._worker is not None:
            self._worker.stop()
            return "stopping"
        return None

    def position_of(self, proj_id):
        """1=运行中，2+=排队第几位；不在队列返回 0。"""
        if self._current and self._current.get("id") == proj_id:
            return 1
        for i, p in enumerate(self._pending):
            if p.get("id") == proj_id:
                return i + 2
        return 0

    def snapshot(self):
        items = []
        if self._current is not None:
            items.append({"id": self._current.get("id"),
                          "name": self._current.get("name") or "未命名",
                          "state": "running"})
        for p in self._pending:
            items.append({"id": p.get("id"),
                          "name": p.get("name") or "未命名",
                          "state": "pending"})
        return items

    def busy(self):
        return self._worker is not None

    # ------------------------------------------------------------------ #
    def _kick(self):
        if self._worker is not None or not self._pending:
            return
        self._current = self._pending.pop(0)
        pid = self._current.get("id")
        w = _ProjectWorker(self._current, self)
        w.sig_stage.connect(
            lambda s, i, t, _pid=pid: self.sig_stage.emit(_pid, s, i, t))
        w.sig_log.connect(lambda line, _pid=pid: self.sig_log.emit(_pid, line))
        w.sig_done.connect(self._on_done)
        w.sig_error.connect(self._on_error)
        self._worker = w
        w.start()
        self._emit_snapshot()

    def _on_done(self, info):
        pid = (self._current or {}).get("id")
        ok = bool((info or {}).get("ok"))
        msg = (info or {}).get("msg") or ("完成" if ok else "已中止")
        self._finish(pid, ok, msg)

    def _on_error(self, msg, tb):
        pid = (self._current or {}).get("id")
        self._finish(pid, False, msg)

    def _finish(self, pid, ok, msg):
        w, self._worker = self._worker, None
        self._current = None
        if w is not None:
            w.wait(5000)              # sig_done/sig_error 均在 run() 末尾发出
            w.deleteLater()
        self.sig_project_done.emit(pid, ok, msg)
        self._emit_snapshot()
        self._kick()                  # 自动开始下一个排队项目

    def _emit_snapshot(self):
        self.sig_snapshot.emit(self.snapshot())
