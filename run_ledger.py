# -*- coding: utf-8 -*-
"""处理结果台账与人工报告导出（v3.0.71）

为什么单独一个模块
------------------
`project_model.py`（2321 行 / 75 个平铺函数）与 `pipeline_runner.py` 都已偏大，
按既定的结构调整方向：**新增职责一律另开模块**，大文件里只留几行薄调用。

本模块管两件事（都是「给人看 / 供事后回溯」的产物，与 `applog.py` 的运行流水互补）：

  ① **运行台账** `run_ledger.jsonl` —— 跟着**过程文件目录**走，每次运行**追加一行**。
     记的是**结果**：这次跑了什么、成了没有、出了哪些文件、对齐数据落在哪。
     与 `stack_result.json` 的分工（别再混淆）：
       · `stack_result.json` 是**累计快照**，会被后来的运行合并、**可能记着早已
         不存在的文件**（IC 4996 事故：界面显示「已堆栈」、文件夹里一个都没有）；
       · 本台账是**逐次追加的历史**，且写入前**逐条核实文件真的在**，不存在的
         单独记进 `missing`，绝不冒充成功。

  ② **筛选报告** `筛选报告.csv` —— 把本次筛选的每帧结论导成表格。
     以前只能手点界面上的「导出 CSV」，一键执行跑完什么都不留。

只用标准库（不 import Qt、不 import 项目内其它模块），因此界面 / 数据层 / 引擎
都能安全调用，也不会绕成循环依赖。**所有公开函数一律不抛异常** —— 记账失败绝不
能影响正常出图。

工程约定
--------
· 落点一律在**过程文件目录**（`pm.process_dir_of()` ＝项目设的 `output.process_dir`，
  没设则 `<素材目录>\\process_files`；v3.0.81 起不再散在素材目录根），与
  `stack_result.json` / 对齐数据同处，用户在同一个地方就能找到这堆过程产物。
· 写文件先落 `.tmp` 再 `os.replace`，或纯追加（jsonl），不留半个坏文件。
· 文件名是固定名（覆盖式快照）或追加式流水，**不做任何通配删除**。
"""

from __future__ import annotations

import csv
import json
import os
import time

LEDGER_NAME = "run_ledger.jsonl"        # 运行台账（追加式，一行一条）
SCREEN_REPORT_NAME = "筛选报告.csv"      # 筛选报告（覆盖式，反映最近一次）

# 筛选报告列（与界面「导出 CSV」保持同一套列，口径不许漂）
SCREEN_COLUMNS = ("文件", "完整路径", "判定", "星点数", "平均FWHM", "中位FWHM",
                  "拉线数", "过曝%", "卫星", "飞机", "天光", "耗时s", "原因")


# --------------------------------------------------------------------------- #
# 落点
# --------------------------------------------------------------------------- #
def output_root(proj):
    """项目输出目录（成品 / 台账 / 报告都落这里）；没配就依次回退。

    顺序与 `pm.stack_result_path` 保持一致，避免「台账在一个目录、堆栈记录在
    另一个目录」这种分裂 —— 只要输出目录配了，两者必然同处。
    """
    o = proj or {}
    for d in (((o.get("output") or {}).get("dir")),
              o.get("out_dir"),
              o.get("process_dir"),
              o.get("raw_dir")):
        d = str(d or "").strip()
        if d:
            return d
    return ""


PROCESS_SUBDIR = "process_files"      # 与 pm.PROCESS_SUBDIR / 引擎同名同义


def process_root(proj):
    """过程文件目录（台账 / 报告与其它过程文件同处）。

    ⚠️ 口径**必须与 `pm.process_dir_of()` 一致**：项目 `output.process_dir` 优先，
    没设则 `<素材目录>\\process_files`（素材目录 = `raw_dir`，缺则首个帧组目录）。
    本模块按约定不 import 项目内其它模块（界面 / 数据层 / 引擎都要能安全调用），
    所以这里是**等价实现** —— 改一边记得改另一边。调用方（pipeline_runner）通常
    会把 `pm.process_dir_of()` 的结果通过 `proc_dir=` 传进来，那时本函数只是兜底。
    """
    o = proj if isinstance(proj, dict) else {}
    d = str((o.get("output") or {}).get("process_dir") or "").strip()
    if d:
        return d
    base = str(o.get("raw_dir") or "").strip()
    if not base:
        for s in (o.get("sessions") or []):
            if not isinstance(s, dict):
                continue
            frames = s.get("frames") or []
            if frames and isinstance(frames[0], dict) and frames[0].get("path"):
                base = os.path.dirname(str(frames[0]["path"]))
                break
            if s.get("dir"):
                base = str(s["dir"])
                break
    return os.path.join(base, PROCESS_SUBDIR) if base else ""


def ledger_path(proj, root=None):
    """台账文件路径 = {过程文件目录}/run_ledger.jsonl；算不出目录返回 ""。

    `root` 是调用方算好的过程目录（首选，避免两份口径打架）；不给则用
    `process_root(proj)` 兜底。
    """
    d = str(root or "").strip() or process_root(proj)
    return os.path.join(d, LEDGER_NAME) if d else ""


def screen_report_path(proj, root=None):
    """筛选报告路径 = {过程文件目录}/筛选报告.csv；算不出目录返回 ""。"""
    d = str(root or "").strip() or process_root(proj)
    return os.path.join(d, SCREEN_REPORT_NAME) if d else ""


# --------------------------------------------------------------------------- #
# ① 筛选报告
# --------------------------------------------------------------------------- #
def _fmt_row(r, i):
    """把一条筛选结果行摊平成报告的一行（缺字段一律给占位，不抛异常）。"""
    trail_on = r.get("trail_on", True)

    def _f(v, d=0.0):
        try:
            return float(v)
        except (TypeError, ValueError):
            return d

    return [
        os.path.basename(str(r.get("path") or "")) or ("帧%d" % (i + 1)),
        str(r.get("path") or ""),
        str(r.get("verdict") or ""),
        r.get("n_stars", 0),
        "%.3f" % _f(r.get("mean_fwhm")),
        "%.3f" % _f(r.get("median_fwhm")),
        r.get("n_elongated", 0),
        "%.4f" % (_f(r.get("sat_ratio")) * 100),
        (("是" if r.get("satellite") else "否") if trail_on else "-"),
        (("是" if r.get("airplane") else "否") if trail_on else "-"),
        "%.4f" % _f(r.get("sky_bg")),
        "%.2f" % _f(r.get("elapsed")),
        str(r.get("issues") or ""),
    ]


def write_screen_report(rows, path, title="", params=None, when=None):
    """把筛选结论写成给人看的 CSV（含参数快照与 OK/BAD 计数头）。返回路径。

    前几行 `#` 开头是注释（与 `astro_stack.write_reg_csv` 的 `# meta=` 同一风格），
    Excel / 记事本都能直接打开；编码用 `utf-8-sig`，Excel 双击不乱码。
    """
    rows = [r for r in (rows or []) if isinstance(r, dict)]
    if not rows or not path:
        return ""
    try:
        d = os.path.dirname(path)
        if d:
            os.makedirs(d, exist_ok=True)
        ts = when or time.strftime("%Y-%m-%d %H:%M:%S")
        n_ok = sum(1 for r in rows if r.get("verdict") == "OK")
        n_bad = sum(1 for r in rows if r.get("verdict") == "BAD")
        with open(path, "w", newline="", encoding="utf-8-sig") as f:
            f.write("# 筛选报告%s\n" % (("：" + title) if title else ""))
            f.write("# 生成时间：%s ｜ 共 %d 帧（OK %d / BAD %d）\n"
                    % (ts, len(rows), n_ok, n_bad))
            if params:
                try:
                    f.write("# 筛选参数：%s\n" % json.dumps(
                        params, ensure_ascii=False, sort_keys=True, default=str))
                except (TypeError, ValueError):
                    pass
            w = csv.writer(f)
            w.writerow(SCREEN_COLUMNS)
            for i, r in enumerate(rows):
                w.writerow(_fmt_row(r, i))
    except (OSError, TypeError, ValueError):
        return ""
    return path


# --------------------------------------------------------------------------- #
# ② 运行台账
# --------------------------------------------------------------------------- #
def append_run(proj, entry, root=None):
    """把一条运行记录**追加**到台账（jsonl，一行一条）。返回台账路径或 ""。

    追加式而非覆盖式：覆盖式快照会被后来的运行改写，正是 `stack_result.json`
    骗人的根源；追加式每次留下一条，谁也改不了谁。
    """
    path = ledger_path(proj, root)
    if not path or not isinstance(entry, dict):
        return ""
    try:
        d = os.path.dirname(path)
        if d:
            os.makedirs(d, exist_ok=True)
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False,
                               default=str) + "\n")
    except (OSError, TypeError, ValueError):
        return ""
    return path


def read_runs(proj, limit=0):
    """读回台账（新→旧）。`limit>0` 只取最近 N 条。读不动就返回 []。"""
    path = ledger_path(proj)
    if not path or not os.path.isfile(path):
        return []
    out = []
    try:
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    rec = json.loads(line)
                except ValueError:
                    continue           # 坏行跳过，不因为一行烂掉整份台账
                if isinstance(rec, dict):
                    out.append(rec)
    except OSError:
        return []
    out.reverse()
    return out[:limit] if limit and limit > 0 else out


def _collect_outputs(results):
    """从引擎结果里分拣出「真实存在」与「记录有但不在」的成品路径。

    v3.0.71：**这就是「伪造已堆栈」的堵口。** 引擎结果里 `out_fits` 之类是
    「本该写到哪」，写盘中途失败时路径照样在，光看路径会以为成功了。这里逐条
    `os.path.isfile` 核实，不在的进 `missing` 单独记，绝不混进 `outputs`。
    """
    outs, missing, reg = [], [], ""
    for r in (results or []):
        if not isinstance(r, dict) or not r.get("ok"):
            continue
        v = str(r.get("out_reg") or "")
        if v and not reg:
            reg = v
        for k in ("out_fits", "out_fits16", "out_png"):
            v = str(r.get(k) or "")
            if not v:
                continue
            (outs if os.path.isfile(v) else missing).append(v)
            break
    return outs, missing, reg


def finish_run(proj, kind, rows=None, results=None, ok=False, msg="",
               reg_csv="", extra=None, when=None, proc_dir=""):
    """一次运行的收尾记账：写筛选报告 + 追加台账。返回 (报告路径, 台账路径)。

    `kind` 是运行类型（「一键执行」/「筛选」/「堆栈」），会写进报告标题与台账。
    `extra` 是额外要记进台账的字段（如分组数 / 失败组），调用方按需给。
    """
    ts = when or time.strftime("%Y-%m-%d %H:%M:%S")
    root = str(proc_dir or "").strip()
    outs, missing, reg = _collect_outputs(results)
    if not reg:
        reg = str(reg_csv or "")

    rep = write_screen_report(rows, screen_report_path(proj, root),
                              title=kind, when=ts)

    n_rows = len([r for r in (rows or []) if isinstance(r, dict)])
    entry = {
        "ts": ts,
        "kind": str(kind or ""),
        "ok": bool(ok),
        "msg": str(msg or ""),
        "screen_frames": n_rows,
        "outputs": outs,
        "missing": missing,
        "reg_csv": reg,
    }
    if isinstance(extra, dict):
        entry.update(extra)
    led = append_run(proj, entry, root=root)
    return rep, led
