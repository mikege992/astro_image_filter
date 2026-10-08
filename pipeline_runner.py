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

v3.0.99：**`sig_project_done` 载荷补「耗时」，给完成提示用**。
背景：多个项目排队时，界面上只有左下角卡片一个「完成」状态位，每完成一个就被
下一个覆盖 —— 前几个的完成用户根本看不到。修法是每个项目完成弹一条 InfoBar
（多通道，天然逐条排队），而提示里要报「耗时」，故在本队列记入队 / 开跑两个时刻。
新增 `_t_enqueue` / `_t_start` 两个 dict（按 pid）；`_finish()` 算出秒数并入载荷 ——
**信号签名由 `(pid, ok, msg)` 改为 `(pid, ok, msg, extra)`**，`extra` 是 dict
（当前只有 `secs`）。旧槽只收三个参数会直接报错，故调用方两个槽一并同步改。

v3.0.72：**新增 `sig_group` 信号，把「第几片天区 / 共几片 / 本片多少帧」送到进度卡片**
（用户反馈：跑的 IC 4996 分成两个小任务，卡片上只显示项目名，看不出在跑哪一片）。
`_ProjectWorker` 在按坐标分组的循环里、每片开跑前发一发，队列原样转发给卡片。
不塞进既有的 `sig_stage`：stage 只有三档（筛选/对齐/叠加），而「第几片」是另一个
维度 —— 一片跑完三档、下一片又重新回到第一档，卡片光看 stage 分不清「换片重来」
还是「阶段回退出错」。本文件只加信号与一处 emit，显示逻辑全在卡片里。

v3.0.71：**一键执行收尾记「处理结果台账」+ 落「筛选报告」**（新增
`run_ledger.py`，同样只在本文件做薄调用，格式 / 落点 / 核实逻辑全在那个模块里）。
此前一键执行跑完**什么都不留**：筛选结论只在内存（关掉就没了）、堆栈结论只有
`stack_result.json` 那份累计快照 —— 它会被后来的运行合并、**可能记着早已不存在
的文件**，正是 IC 4996「界面显示已堆栈、文件夹里一个都没有」的成因之一。本版：
  · 收尾写 `筛选报告.csv`（含参数快照与 OK/BAD 计数头），此前只能手点「导出 CSV」；
  · 收尾追加一行 `run_ledger.jsonl`：本次成没成、出了哪些文件（**逐条核实真的在**）、
    不在的单独记 `missing`、对齐数据落在哪；
  · 筛选行在 `_run_one()` 里顺手累积到 `self._screen_rows`（多片天区也会汇总成一份
    报告），两条出口各自把结果存进 `self._done_results` 供收尾记账。

v3.0.70：**一键执行落一份「运行流水」**（新增 `applog.py` 承担全部日志策略）。
本文件只做三件薄事：开一份、把已有的 `sig_log` 挂上去、收尾写结论 ——
格式 / 落点规则 / 保留份数 / 超限处理**一行都不在这里**，全在 `applog` 里
（这样下一步拆本文件时，日志不构成额外的纠缠）。

v3.0.69：**修「堆栈失败被当成成功」**（用户报：IC 4996 跑完一键执行，界面显示
已堆栈，文件夹里却一个成品都没有）。根因是调用方只看「results 是不是空」，而
`astro_stack.run_stack()` / `run_stack_all_segments()` **出错时返回带 `error`
的结果 dict、并不抛异常** —— 失败也返回 1 个 dict，于是永远非空。本版：
  · 新增 `_split_results()` 按引擎写的 `ok` 分「成功项 / 失败项」（`stopped`
    即用户主动中止**不算失败**；结果结构不认识时返回空 → 保持老行为不误报）；
  · `_run_one()` 调完引擎就检查：全失败 → 返回 err（调用方据此跳过本组 /
    报错），部分失败 → 保留成功的那几张 + 每条失败原因写进日志；
  · 按组路径只把**真出了片**的结果并进总账（原来无脑 extend，失败项也算数）；
  · 结尾消息带上「N 片失败 / N 处未出片」，不再一律报「完成」。
配套（`astro_stack.py` v1.20.1）：失败原因**立刻进日志**（`run_stack` 的兜底
except、`_prepare` 的兜底 except 与「没有可堆栈的帧」），此前只塞进返回值，
而调用方不看返回值 → 界面上一个字都没有，只能靠猜。

v3.0.64：**一键执行改按「拍摄坐标」分天区**（不再按帧组切）。
用户用 C27 实测后指出「还是按分组堆栈」——属实，是 v3.0.62 的设计错误：
「帧组」是按「文件夹 + 日期 + 滤镜」切的**拍摄批次**，与「是不是同一片天区」
无关，拿它出图会把同一片天区切碎（C27：155 帧坐标只差 0.02°/0.09°、
远小于半个视场，却出了 4 张）。本版：
  · 新增 `collect_stackable_frames(proj)` 汇总全项目 light/color 帧（去重、
    跳 stack_ 成品；sessions 为空时退回扫 raw_dir）；
  · `stackable_groups()` 改为**按坐标聚簇**（`pm.cluster_by_pointing`，
    半视场由帧头现算）；只有 1 片 / 读不到坐标 / 帧数 < 2 → 返回空列表
    → 退回整目录单次堆栈（老项目行为一字不变）；
  · 日志「N 个帧组」→「N 片天区」；整目录路径加一句说明。

v3.0.62：**一键执行按帧组分别处理**（v3.0.64 已被按坐标取代，保留记录）。
此前 run() 无视 proj["sessions"]，只把 raw_dir 整目录素材混成一堆叠——于是
v3.0.61「在项目里拆分」拆完，一键照样把两片天区叠在一起（真实缺口）。本版：
  · 抽出 `_run_one()` 供两条路径共用；
  · 按组堆栈时 `out_prefix` 加 `_g<N>` 后缀 → 两张成品不互相覆盖；
  · 新增 `pm.merge_stack_result()` 让每组的结果并入 stack_result.json（并集，
    不被最后一组覆盖）。

v3.0.51：「指定段号」策略移除（`SEG_TEXTS` 少一项），「不分段」改用
`SEG_TEXTS[-1]` 判定，不再依赖硬编码索引 3；`seg_index` 在非不分段时一律 0。

v3.0.50：堆栈成功后额外把结果落盘（`pm.save_stack_result`，写进输出目录的
stack_result.json）——库首页信息行的「已堆栈 / 堆栈累计时间 / 有新素材」全靠它。
落盘失败不影响本次处理结果（包在 try 里）。
"""
import copy
import hashlib
import json
import os
import time
import traceback

from PySide6.QtCore import QObject, QThread, Signal

import applog
import project_model as pm
import run_ledger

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
    输出命名模板 name_tpl 已于 v3.0.96 下线（界面不再出现、引擎也不读）；成品名
    由引擎按固定规则拼（见 `astro_stack.product_base_name`）。
    """
    pr = proj.get("process") or {}
    out = proj.get("output") or {}
    p = ast.default_params()
    p["align_mode"] = pr.get("align") or "similarity"
    p["align_strategy"] = pr.get("align_strategy") or "chain"
    p["stack_mode"] = pr.get("stack") or "kappa"
    p["kappa"] = float(pm.norm_kappa(pr.get("kappa")))
    p["kappa_iters"] = int(float(pm.norm_kappa(pr.get("kappa_iters"))))
    # v1.21：非对称剔除阈值——项目里存字符串（空=不设）；转成 float 或 None（None=与 kappa 对称）
    for _k in ("kappa_low", "kappa_high"):
        _t = str(pr.get(_k) or "").strip()
        try:
            p[_k] = float(_t) if _t else None
        except (TypeError, ValueError):
            p[_k] = None
    p["robust_sigma"] = bool(pr.get("robust_sigma", False))   # v1.21：稳健 σ（默认关）
    p["ref_mode"] = pr.get("ref") or "best"
    p["ref_frame"] = (pr.get("ref_frame") or "").strip()

    # v3.0.57：缺省兜底同步改为「不分段」（与新建项目默认一致）
    seg = pr.get("seg") or pm.SEG_TEXTS[-1]
    if seg == pm.SEG_TEXTS[-1]:                   # 不分段：全部帧一起叠加（列表末项）
        p["segment_mode"] = "off"
        p["seg_index"] = 0
    else:                                         # 只堆最大段 / 逐段全部输出
        # v3.0.51：「指定段号」策略已移除，段号一律交给引擎自行决定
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
    # v3.0.96：成品名的主体部分——源帧文件名里取不到时用项目名兜底
    p["name_target"] = str(proj.get("name") or "").strip()
    p["save_fits"] = bool(out.get("save_fits", True))
    p["save_png"] = bool(out.get("save_png", True))
    p["save_report"] = bool(out.get("save_report", True))
    p["parallel_level"] = pr.get("parallel") or "balanced"
    p["parallel_workers"] = 0
    p["gpu_accel"] = pr.get("gpu") or "auto"
    p["sky_norm"] = bool(pr.get("sky_norm", True))
    p["sky_norm_mode"] = ("mul" if str(pr.get("sky_norm_mode") or "add") == "mul"
                          else "add")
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
    return ((proj.get("process") or {}).get("seg") or pm.SEG_TEXTS[-1]) == pm.SEG_TEXTS[1]


# --------------------------------------------------------------------------- #
# 按天区分别处理（v3.0.62 建，v3.0.64 改为按坐标聚簇）
# --------------------------------------------------------------------------- #
# 可堆栈的帧类型：亮场与彩色亮场（暗场 / 平场 / 偏置 / 暗平只作校准，不单独出图）
STACK_KINDS = ("light", "color")


def collect_stackable_frames(proj):
    """汇总项目里**所有**能堆栈的帧路径（去重、去已堆栈产物）。

    只认 `light` / `color` 类（校准帧不单独出图），并按扩展名粗筛；
    跳过 `stack_` 开头的文件（那是本工具出的成品，不是原始素材；大小写不敏感）。
    `sessions` 为空时退回扫 `raw_dir` 整个目录 —— 保证「没扫描过」的项目
    也能按坐标分组。
    """
    paths = []
    seen = set()

    def _add(p):
        p = str(p or "").strip()
        if not p or p in seen:
            return
        if os.path.basename(p).upper().startswith("STACK_"):
            return
        seen.add(p)
        paths.append(p)

    sess = proj.get("sessions") or []
    scanned = False
    for s in sess:
        if not isinstance(s, dict):
            continue
        if str(s.get("kind") or "light") not in STACK_KINDS:
            continue
        for f in (s.get("frames") or []):
            _add((f or {}).get("path") if isinstance(f, dict) else f)
            scanned = True

    if not scanned:
        # 没有帧组信息（老项目 / 还没扫描）→ 直接扫目录
        root = str(proj.get("raw_dir") or "").strip()
        if root and os.path.isdir(root):
            try:
                for s in pm.scan_frames(root):
                    if str(s.get("kind") or "light") not in STACK_KINDS:
                        continue
                    for f in (s.get("frames") or []):
                        _add((f or {}).get("path") if isinstance(f, dict) else f)
            except Exception:
                pass
    return sorted(paths)


def _frame_size_cards(path):
    """读一帧的像素画幅 → (宽, 高)；读不到返回 (0, 0)。

    只是把 NAXIS1 / NAXIS2 抠出来，不做视场换算。
    """
    try:
        cards = pm.read_fits_cards(path)
    except Exception:
        return 0, 0
    if not cards:
        return 0, 0

    def _n(key):
        try:
            return int(float((cards.get(key) or "0").split("/")[0]))
        except (TypeError, ValueError):
            return 0

    return _n("NAXIS1"), _n("NAXIS2")


def _frame_filter_cards(path):
    """读一帧的滤镜名 → 字符串（可能为空）。

    口径与项目里其它地方完全一致：先认 FILTER / FILT 头卡，
    认不出来再由文件名兜底（复用 `pm._detect_filter`）。
    """
    try:
        cards = pm.read_fits_cards(path)
    except Exception:
        return ""
    if not cards:
        return ""
    try:
        return pm._detect_filter(cards, os.path.basename(str(path)))
    except Exception:
        return ""


def stackable_groups(proj):
    """把项目里的帧**按画幅尺寸 → 滤镜 → 拍摄坐标**三层聚成 N 片 → 列表，
    元素为 `{"frames": [路径...], "label": "第N片", "note": "", "seq": N}`。

    分组优先级严格为 **尺寸 → 滤镜 → 位移**（v3.0.105）：
    前一级不同就直接落到不同组，不再比较后面几级。实现上是先用
    `(宽, 高, 滤镜)` 做键预分桶（键不同天然分桶，优先级自然成立），
    再在每个桶**内部**单独按坐标聚簇。

    为什么要加尺寸这一层：实测 NGC 7000 项目里混了 2160×3840 与
    1080×1920 两种画幅，叠加画布取并集后低覆盖边缘会被渲染成黑条；
    分批时纯尺寸的片一条黑线都没有，混尺寸的片黑线最多。

    用户口径（2026-10-05 实测 C27 后定死）：坐标这一层**只按坐标分，
    不按帧组分**。帧组是按「文件夹 + 日期 + 滤镜」切的**拍摄批次**，
    跟「是不是同一片天区」毫无关系。

    规则：
      · 汇总全项目 light / color 帧（见 `collect_stackable_frames`）；
      · 按 `(宽, 高, 滤镜)` 分桶；桶内按 `pm.cluster_by_pointing` 聚簇，
        半视场由该桶自己的帧头现算（读不到才退回默认）；
      · **只有 1 桶且只聚出 1 簇 / 读不到坐标 / 总帧数 < 2** → 返回空列表，
        调用方退回原来的整目录单次堆栈（老项目行为一字不变）。
    """
    paths = collect_stackable_frames(proj)
    if len(paths) < 2:
        return []

    ratio = pm.pointing_tol_of(proj)[0]

    # 逐帧取三样：画幅尺寸 / 滤镜 / 指向（含该帧自己的视场）
    rows = []        # (宽, 高, (滤镜, ra, dec, path, fx, fy))
    for p in paths:
        try:
            ra, dec, fx, fy = pm.frame_pointing(p)
        except Exception:
            continue
        if ra is None or dec is None:
            continue
        w, h = _frame_size_cards(p)
        filt = _frame_filter_cards(p)
        rows.append((w, h, (filt, ra, dec, p, fx, fy)))

    # v3.0.106：先剔掉外挂软件（Siril 等）逐帧裁出来的「孤立尺寸」中间文件
    # —— 它们与原始素材混叠会让画布取并集、边缘出黑条。次数上限走全局配置
    # `pm.isolated_size_max_n()`（默认 1，同尺寸只出现 1 次即视为加工产物）。
    # 此项只影响分组，不动 `paths`。
    rows = pm.filter_isolated_size(rows)

    buckets = {}     # key = (宽, 高, 滤镜) → [ (ra, dec, path), ... ]
    fovs = {}        # key → 该桶第一个能读到的 (fx, fy)
    for w, h, (filt, ra, dec, p, fx, fy) in rows:
        key = (w, h, filt)
        buckets.setdefault(key, []).append((ra, dec, p))
        if key not in fovs and fx and fy:
            fovs[key] = (fx, fy)

    pts_all = sum(len(v) for v in buckets.values())
    if pts_all < 2:
        return []

    # 每个桶独立聚簇（半视场用**该桶自己**的视场，与原来口一致）
    clusters = []
    point_of = {}
    for key, pts in buckets.items():
        fov = fovs.get(key)
        hx, hy = ((fov[0] * ratio, fov[1] * ratio) if fov
                  else (pm.DEFAULT_HALF_FOV_DEG, pm.DEFAULT_HALF_FOV_DEG))
        try:
            cs = pm.cluster_by_pointing(pts, hx, hy)
        except Exception:
            continue
        for c in cs:
            clusters.append(c)
        for ra, dec, p in pts:
            point_of[p] = (ra, dec)

    if not clusters:
        return []
    # 只有 1 片 → 整目录单次堆栈即可（老项目 / 单天区行为不变）
    if len(buckets) == 1 and len(clusters) < 2:
        return []

    clusters.sort(key=len, reverse=True)
    n_clusters = len(clusters)
    groups = []
    for i, paths_i in enumerate(clusters, 1):
        coords = [point_of[p] for p in paths_i if p in point_of]
        n = max(1, len(coords))
        ra_c = sum(c[0] for c in coords) / n
        dec_c = sum(c[1] for c in coords) / n
        groups.append({
            "frames": sorted(paths_i),
            "label": "第%d片" % i,
            "note": "第%d片 / 共%d片，%d 帧（RA %.3f DEC %.3f）"
                    % (i, n_clusters, len(paths_i), ra_c, dec_c),
            "dir": pan_core_dir(paths_i),
            "date": "",
            "seq": i,
            "n_groups": n_clusters,
            "n_sessions": len(proj.get("sessions") or []),
        })
    return groups


def pan_core_dir(paths):
    """取一组帧所在的主文件夹（给人看的概览，可能是「xx 等 N 个文件夹」）。"""
    dirs = []
    for p in paths:
        d = os.path.dirname(p)
        if d and d not in dirs:
            dirs.append(d)
    if not dirs:
        return ""
    if len(dirs) == 1:
        return dirs[0]
    return "%s 等 %d 个文件夹" % (dirs[0], len(dirs))
    if len(groups) < 2:
        return []
    total = len(sess)
    for i, g in enumerate(groups, 1):
        g["seq"] = i
        # 只有一个分组时用「整组」；多个时标「第N片」——与拆分 note 呼应
        g["label"] = "第%d片" % i if len(groups) > 1 else "整组"
        g["n_groups"] = len(groups)
        g["n_sessions"] = total
    return groups


# --------------------------------------------------------------------------- #
# 中间数据复用（v3.0.60）
# --------------------------------------------------------------------------- #
def _params_key(params):
    """把筛选参数折成一个短字符串（当缓存的「参数指纹」）。"""
    try:
        blob = json.dumps(params or {}, sort_keys=True, ensure_ascii=False,
                          default=str)
    except (TypeError, ValueError):
        blob = repr(params)
    return hashlib.sha1(blob.encode("utf-8", "replace")).hexdigest()[:16]


def _screen_with_cache(proj, files, params, worker):
    """① 筛选识别——带缓存复用，返回 (rows, n_ok, n_bad, stopped)。

    复用规则（方案二）：
      · 一帧一条记录：路径 + 文件大小 + 修改时间 + 本次筛选结论；
      · 老帧三项指纹都没变 **且** 筛选参数没变 → 直接吃缓存，不读图；
      · 新帧 / 改动过的帧 → 照常识别；
      · 参数指纹变了 → 整份作废，全部重算（否则会拿错结论）。
    """
    key = _params_key(params)
    cache = pm.load_screen_cache(proj)
    cached = {}
    if cache and str(cache.get("params_key") or "") == key:
        cached = cache.get("frames") or {}
    if not isinstance(cached, dict):
        cached = {}

    hits, todo = {}, []
    for f in files:
        rec = cached.get(pm._frame_key(f))
        if not rec:
            todo.append(f)
            continue
        sig = pm._stat_sig(f)
        if sig is None or sig[0] != rec.get("size") or sig[1] != rec.get("mtime"):
            todo.append(f)                 # 被改过 / 读不到 → 重算
            continue
        row = rec.get("row")
        if not isinstance(row, dict) or not row.get("path"):
            todo.append(f)
            continue
        row = dict(row)                    # 浅拷一层，别把缓存里的 dict 拿出去了
        row["path"] = f
        hits[pm._frame_key(f)] = row

    n_total = len(files)
    n_hit = len(hits)
    if n_hit:
        worker.sig_log.emit("筛选复用：%d 帧直接吃上次结论（指纹未变），"
                            "需重算 %d 帧" % (n_hit, len(todo)))

    new_rows = []
    if todo:
        new_rows, _n_ok, _n_bad, _n_err, stopped, _used = af.analyze_batch(
            todo, params, workers=None, use_parallel=True, reserved_cores=1,
            on_row=lambda i, r, t: worker.sig_stage.emit(
                "filter", int(i), int(t or 0)),
            should_stop=lambda: worker._stop, should_pause=lambda: False)
        if stopped or worker._stop:
            return [], 0, 0, True
    else:
        worker.sig_stage.emit("filter", n_total, n_total)

    # 汇总：按 files 原顺序拼（缓存命中 + 新算），保证口径与「全量重扫」一致
    by_key = dict(hits)
    for r in (new_rows or []):
        if isinstance(r, dict) and r.get("path"):
            by_key[pm._frame_key(r["path"])] = r
    rows = []
    for f in files:
        r = by_key.get(pm._frame_key(f))
        if r is not None:
            rows.append(r)
    n_ok = sum(1 for r in rows if r.get("verdict") == "OK")
    n_bad = sum(1 for r in rows if r.get("verdict") == "BAD")

    # 全量落盘（含命中行）：这样下次再跑，本次新算的那批也变成「老帧」
    try:
        pm.save_screen_cache(proj, key, rows)
    except Exception:
        traceback.print_exc()
    return rows, n_ok, n_bad, False


def _build_reg_hint(proj, ok_frames, want_reg_out):
    """决定本次堆栈要不要复用上次的对齐数据（v3.0.60）。

    返回 `sp` 的补丁 dict：
      · `reg_out`：本次把对齐数据写到哪（用户没指定时也给个默认落点，
        这样「第一次跑」就能留下可复用的数据）；
      · `reg_in` ：本次从哪份旧数据复用。

    **复用条件**：本次要堆的 OK 帧与上次堆过的那批**完全一致**（路径集合相同）。
    理由在引擎侧：`reg_in` 非空时会走「跳过逐帧星点检测」那条路，旧矩阵按文件名
    取用、**任何不在 CSV 里的帧会被直接判成对齐失败**——也就是说引擎当前不支持
    「吃旧矩阵 + 顺手把新帧算出来」。所以帧集合一变就整份重算，宁可慢、不出错。
    完全一致时复用最省：跳过读盘与逐帧检测，只重做 warp / 画幅 / 堆叠。
    """
    hint = {}
    if not want_reg_out:
        return hint
    reg_out = want_reg_out
    try:
        old = pm.load_stack_result(proj)
    except Exception:
        old = {}
    prev_reg = str(old.get("reg_csv") or "").strip()
    prev_frames = [str(p) for p in (old.get("frames") or []) if p]
    if not prev_reg or not prev_frames or not os.path.isfile(prev_reg):
        return {"reg_out": reg_out}
    prev_keys = {pm._frame_key(p) for p in prev_frames}
    now_keys = {pm._frame_key(p) for p in ok_frames}
    if now_keys != prev_keys:
        return {"reg_out": reg_out}        # 帧集合变了 → 不复用（引擎不支持增量）
    return {"reg_out": reg_out, "reg_in": prev_reg}


def default_reg_out(proj):
    """一键执行默认的对齐数据落点：过程文件目录下的 reg_data.csv。

    选它是因为 `pm.save_stack_result` 已经把 `reg_csv` 记成同一个路径，
    下次重跑时 `_build_reg_hint` 能直接对上。
    """
    d = ((proj.get("output") or {}).get("process_dir") or "").strip()
    if not d:
        d = (proj.get("process_dir") or "").strip()
    if not d:
        d = pm.process_dir_of(proj)      # v3.0.81：唯一出口
    return os.path.join(d, "reg_data.csv") if d else ""


# --------------------------------------------------------------------------- #
# 单项目流水线工作线程
# --------------------------------------------------------------------------- #
class _ProjectWorker(QThread):
    sig_stage = Signal(str, int, int)          # stage(filter/align/stack), i, total
    sig_log = Signal(str)
    sig_done = Signal(object)                  # dict：ok/stopped/n_ok/n_bad/results/msg
    sig_error = Signal(str, str)               # msg, traceback
    # v3.0.72：进入新的一片天区时单独发一发 {"seq","total","frames"}。
    # 为什么不能塞进 sig_stage：stage 只有三档（筛/对齐/叠加），而「第几片」是
    # 另一维度 —— 一片跑完三档、下一片又重新回到第一档，卡片光看 stage 分不清
    # 是「换片重来」还是「阶段回退出错」（用户反馈：跑的 4996 分两个小任务，
    # 卡片上只显示项目名，看不出在跑哪一片）。
    sig_group = Signal(object)

    def __init__(self, proj, parent=None):
        super().__init__(parent)
        self._proj = proj
        self._stop = False
        self._runlog = None        # v3.0.70：本次运行的流水文件（applog.RunLog）
        self._failed = False       # 供收尾判定 ok（_stop 为真也算失败/中止）
        self._last_msg = ""
        self._screen_rows = []     # v3.0.71：本次全部筛选结论（多片天区汇总）
        self._done_results = []    # v3.0.71：本次真出了片的结果（供台账记账）

    def stop(self):
        self._stop = True

    def _run_one(self, proj, files, params, sp_base, reg_hint_proj,
                 out_prefix=""):
        """跑「一批帧」的完整流水线：筛选 → 对齐 → 叠加。

        v3.0.62：从 run() 抽出来，供「整目录单次堆栈」与「按帧组分别堆栈」共用。
        返回 (ok_frames, results, n_ok, n_bad, stopped, err)；
        err 非空表示这批失败（调用方决定是中止还是继续下一组）。
        """
        # ① 筛选识别
        self.sig_stage.emit("filter", 0, 0)
        rows, n_ok, n_bad, stopped = _screen_with_cache(proj, files, params, self)
        # v3.0.71：筛选结论累积到实例上 —— 收尾要写一份涵盖**全部天区**的报告，
        # 而 _run_one 是按片调用的，返回值里再塞 rows 会动到两条调用方的签名。
        if rows:
            self._screen_rows.extend(rows)
        if stopped or self._stop:
            return [], [], n_ok, n_bad, True, ""
        ok_frames = sorted(r["path"] for r in (rows or [])
                           if isinstance(r, dict)
                           and r.get("verdict") == "OK" and r.get("path"))
        if not ok_frames:
            return [], [], n_ok, n_bad, False, \
                "筛选完成但没有 OK 帧可堆栈（OK 0 / BAD %d）" % n_bad

        # ② 对齐 → ③ 叠加输出
        sp = dict(sp_base)
        if out_prefix:
            sp["out_prefix"] = out_prefix      # 按组堆栈时成品名带分组标记
        try:
            hint = _build_reg_hint(reg_hint_proj, ok_frames, default_reg_out(proj))
            sp.update(hint)
            if hint.get("reg_in"):
                self.sig_log.emit("复用上次的对齐数据：%s"
                                  % os.path.basename(hint["reg_in"]))
        except Exception:
            traceback.print_exc()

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

        # v3.0.69：引擎失败是「返回带 error 的 dict」而不是抛异常，必须自己看返回值。
        # 此前这里直接 return，调用方只判 `if err:`（err 只在筛选 0 OK 帧时非空）
        # → 堆栈失败被当成成功，界面报「完成」但磁盘没有成品。
        ok_res, bad_res = _split_results(results)
        for r in bad_res[:8]:
            self.sig_log.emit("✗ 堆栈失败：%s" % (r.get("error") or "引擎未给出原因"))
        if len(bad_res) > 8:
            self.sig_log.emit("✗ 另有 %d 处堆栈失败（原因同上）" % (len(bad_res) - 8))
        if bad_res and not ok_res:
            return ok_frames, results, n_ok, n_bad, False, \
                "堆栈失败（%d 处，全部没有产出）：%s" % (
                    len(bad_res), bad_res[0].get("error") or "引擎未给出原因")
        return ok_frames, results, n_ok, n_bad, False, ""

    def run(self):
        proj = self._proj
        raw = (proj.get("raw_dir") or "").strip()
        # v3.0.70：开一份「运行流水」。落点＝本次成品目录；「叫什么名字 / 保留
        # 几份 / 一行长什么样」全在 applog 里，这里只递「放哪、算哪一类、头几行」。
        # v3.0.81：落点改「过程文件目录」——日志与其它过程文件同处，不再散在
        # 成品目录（＝素材目录）根。过程目录算不出来才退回老口径。
        _logdir = pm.process_dir_of(proj) or applog.run_dir_of(
            (proj.get("output") or {}).get("dir"), raw)
        self._runlog = applog.open_run(
            _logdir,
            "一键执行",
            head=["项目：%s（%s）" % (proj.get("name") or "-",
                                     proj.get("id") or "-"),
                  "素材目录：%s" % (raw or "-")])
        if self._runlog:
            # 已有的日志信号直接挂到文件上 —— 之后所有 sig_log 自动进流水，
            # 不必在几十个 emit 点上逐个改（改动面最小的接法）。
            self.sig_log.connect(self._runlog.write)
        try:
            if af is None:
                raise RuntimeError("识别引擎 astro_image_filter 不可用")
            if ast is None:
                raise RuntimeError("堆栈引擎 astro_stack 不可用")

            params = pm.filter_params_for_project(proj.get("process"))
            sp_base = stack_params_for_project(proj)
            groups = stackable_groups(proj)
            if self._runlog:
                # 参数快照：出问题时第一个要问的就是「当时是怎么设的」
                for tag, d in (("筛选参数", params), ("堆栈参数", sp_base)):
                    try:
                        s = json.dumps(d, ensure_ascii=False, sort_keys=True,
                                       default=str)
                    except Exception:
                        s = "<无法序列化>"
                    self._runlog.write("[%s] %s" % (tag, s[:4000]))

            # v3.0.64：**按拍摄坐标**把全项目帧聚成 N 片天区 → 每片各出一张成品。
            # 用户口径（C27 实测后定死）：只按坐标分，不按帧组 —— 帧组是按
            # 「文件夹 + 日期 + 滤镜」切的拍摄批次，照它出图会把同一片天区
            # 切碎（C27：155 帧只差 0.02°/0.09°，却出了 4 张）。
            # 只有 1 片 / 读不到坐标时 groups 为空 → 保持原整目录单次堆栈。
            if groups:
                self.sig_log.emit("检测到 %d 片天区，分别处理（各出一张成品）"
                                  % len(groups))
                all_results, all_ok = [], []
                total_ok = total_bad = 0
                group_fail = []          # v3.0.69：失败的天区记下来，结尾一并说清楚
                for g in groups:
                    if self._stop:
                        break
                    frames = [f for f in g["frames"] if os.path.isfile(f)]
                    if not frames:
                        self.sig_log.emit("%s：素材文件已不存在，跳过"
                                          % g["label"])
                        continue
                    self.sig_log.emit("— %s：%d 帧，开始筛选对齐 —"
                                      % (g["label"], len(frames)))
                    # v3.0.72：告诉进度卡片「现在是第几片 / 共几片 / 本片多少帧」
                    self.sig_group.emit({"seq": int(g.get("seq") or 0),
                                         "total": len(groups),
                                         "frames": len(frames)})
                    # 成品名前缀带分组标记（第1片 → stack_g1_...，避免两张图互相覆盖）
                    prefix = "%s_g%d" % (sp_base.get("out_prefix") or "stack",
                                         g["seq"])
                    ok_f, results, n_ok, n_bad, stopped, err = self._run_one(
                        proj, frames, params, sp_base, proj, out_prefix=prefix)
                    total_ok += n_ok
                    total_bad += n_bad
                    if stopped or self._stop:
                        self.sig_done.emit({"ok": False, "stopped": True,
                                            "msg": "已在 %s 阶段中止"
                                                   % g["label"]})
                        return
                    if err:
                        self.sig_log.emit("%s 失败：%s（继续下一组）"
                                          % (g["label"], err))
                        group_fail.append(g["label"])
                        continue
                    self.sig_log.emit("%s 完成：OK %d / BAD %d"
                                      % (g["label"], n_ok, n_bad))
                    # v3.0.69：只把**真出了片**的结果并进总账（原来无脑 extend，
                    # 失败项也算数 → 后面 `if not all_results` 永远不成立）。
                    ok_only, bad_only = _split_results(results)
                    if bad_only:
                        self.sig_log.emit("%s 有 %d 处未出片（成品照常给出）"
                                          % (g["label"], len(bad_only)))
                    all_ok.extend(ok_f)
                    all_results.extend(ok_only or results)
                    # 每组堆完各记一次，但用 merge —— 库首页的「已堆栈 / 累计
                    # 时长」要反映**全部组**，不能被最后一组覆盖掉（v3.0.62）
                    try:
                        outs, reg_csv = _collect_outs(ok_only or results)
                        extra = {"reg_csv": reg_csv} if reg_csv else None
                        pm.merge_stack_result(proj, ok_f, outs, extra)
                    except Exception:
                        pass

                if not all_results:
                    detail = ("；".join(group_fail[:4]) if group_fail
                              else "请检查素材与筛选阈值")
                    raise RuntimeError("所有天区都没有产出：%s" % detail)
                msg = ("完成：%d 片天区，OK %d / BAD %d"
                       % (len(groups), total_ok, total_bad))
                if group_fail:
                    msg += "；%d 片失败（%s）" % (len(group_fail),
                                                 "、".join(group_fail[:3]))
                self._last_msg = msg
                self._done_results = list(all_results)   # v3.0.71：供收尾记账
                self.sig_done.emit({"ok": True, "stopped": False,
                                    "n_ok": total_ok, "n_bad": total_bad,
                                    "results": all_results,
                                    "groups": len(groups),
                                    "failed_groups": group_fail,
                                    "msg": msg})
                return

            # ---- 以下为「整目录单次堆栈」路径（只有 1 片天区 / 未扫描时走这里）----
            self.sig_log.emit("整片天区一起堆栈（未检测到多个拍摄指向）")
            self.sig_stage.emit("filter", 0, 0)
            files = af.collect_files(raw, af.SUPPORTED_EXTS)
            files = [f for f in files
                     if not os.path.basename(f).upper().startswith("STACK_")]
            if not files:
                raise RuntimeError("素材目录里没有可识别的图像文件")
            ok_frames, results, n_ok, n_bad, stopped, err = self._run_one(
                proj, files, params, sp_base, proj)
            if stopped or self._stop:
                self.sig_done.emit({"ok": False, "stopped": True,
                                    "msg": "已在筛选阶段中止"})
                return
            if err:
                raise RuntimeError(err)
            self.sig_log.emit("筛选完成：OK %d / BAD %d，开始对齐堆栈" % (n_ok, n_bad))
            if self._stop:
                self.sig_done.emit({"ok": False, "stopped": True,
                                    "msg": "已在堆栈阶段中止"})
                return
            # v3.0.50：堆栈结果落盘 —— 库首页信息行的「已堆栈 / 堆栈累计时间 /
            # 有新素材」全靠这份文件。落在输出目录，失败不影响本次处理结果。
            # v3.0.69：只记**真出了片**的那些（失败项没有输出路径，显式分开更清楚）
            ok_only, bad_only = _split_results(results)
            try:
                outs, reg_csv = _collect_outs(ok_only or results)
                extra = {"reg_csv": reg_csv} if reg_csv else None
                pm.save_stack_result(proj, ok_frames, outs, extra)
            except Exception:
                pass
            msg = "完成：OK %d / BAD %d" % (n_ok, n_bad)
            if bad_only:
                msg += "；%d 处未出片（详见上方日志）" % len(bad_only)
            self._last_msg = msg
            self._done_results = list(ok_only or results)   # v3.0.71：供收尾记账
            self.sig_done.emit({"ok": True, "stopped": False,
                                "n_ok": n_ok, "n_bad": n_bad,
                                "results": results,
                                "failed_parts": len(bad_only),
                                "msg": msg})
        except Exception as e:
            self._failed = True
            self._last_msg = "%s: %s" % (type(e).__name__, e)
            self.sig_error.emit(self._last_msg, traceback.format_exc())
        finally:
            # v3.0.70：收尾 —— 不管成功、失败还是用户中止，流水文件都要有一个
            # 明确结论（「跑完了没留下任何痕迹」正是上次 IC 4996 最难受的地方）。
            ok = not (self._failed or self._stop)
            applog.finish(self._runlog, ok=ok, msg=self._last_msg)
            # v3.0.71：处理结果台账 + 筛选报告。两件事全在 run_ledger 里做，
            # 这里只递料（筛选行 / 结果 / 成败 / 消息）——格式、落点、文件是否
            # 真在的核实逻辑一行都不在本文件。记账失败不影响「图已经出了」，
            # 故整段吞异常，只留个 traceback。
            try:
                run_ledger.finish_run(
                    proj, "一键执行", rows=self._screen_rows,
                    results=self._done_results, ok=ok, msg=self._last_msg,
                    proc_dir=pm.process_dir_of(proj))   # v3.0.81：与其它过程文件同处
            except Exception:
                traceback.print_exc()


def _collect_outs(results):
    """从引擎结果里收「成品路径」与「对齐数据 CSV 路径」（v3.0.62 抽出复用）。

    返回 (outs, reg_csv)：outs 每份成品只取第一个存在的输出（FITS16 > FITS >
    PNG 的优先级由引擎结果键顺序决定，这里按 out_fits / out_fits16 / out_png 取
    第一个非空），reg_csv 是首个对齐报告路径。
    """
    outs, reg_csv = [], ""
    for r in (results or []):
        if not isinstance(r, dict):
            continue
        if not reg_csv and r.get("out_reg"):
            reg_csv = str(r["out_reg"])
        for k in ("out_fits", "out_fits16", "out_png"):
            v = r.get(k)
            if v:
                outs.append(str(v))
                break
    return outs, reg_csv


def _split_results(results):
    """把引擎结果分成 (成功项, 失败项)。

    v3.0.69：**这是「失败当成功」那个坑的堵口。** `astro_stack.run_stack()` /
    `run_stack_all_segments()` 出错时**返回带 `error` 的结果 dict、并不抛异常**
    （见 `astro_stack.py` 的 `except Exception: res["error"] = ...; return res`），
    而调用方此前只看「results 是不是空」——失败也返回 1 个 dict，于是永远非空，
    失败被当成成功：界面报「完成」、`stack_result.json` 照写，磁盘上却没有成品。

    判定规则：
      · `stopped=True`（用户主动中止）**不算失败**，两边都不进；
      · 只要结果结构不认识（有元素缺 `ok` 键），就返回空 → **保持老行为**，
        不因为结构变化误报失败；
      · 成功 / 失败以引擎自己写的 `ok` 为准，不信推测。
    """
    items = [r for r in (results or []) if isinstance(r, dict)]
    if not items or not all("ok" in r for r in items):
        return [], []
    oks = [r for r in items if r.get("ok") and not r.get("stopped")]
    bads = [r for r in items if not r.get("ok") and not r.get("stopped")]
    return oks, bads


# --------------------------------------------------------------------------- #
# FIFO 队列（主线程持有）
# --------------------------------------------------------------------------- #
class ProjectPipelineQueue(QObject):
    sig_snapshot = Signal(object)                       # [{"id","name","state"}...]
    sig_stage = Signal(str, str, int, int)              # pid, stage, i, total
    sig_log = Signal(str, str)                          # pid, line
    sig_group = Signal(str, object)                     # pid, {"seq","total","frames"}
    # v3.0.99：末位加 extra（dict，当前含 secs=本次耗时秒）；完成提示要用
    sig_project_done = Signal(str, bool, str, object)   # pid, ok, msg, extra

    def __init__(self, parent=None):
        super().__init__(parent)
        self._pending = []        # proj 快照（排队中）
        self._current = None      # proj 快照（运行中）
        self._worker = None
        # v3.0.99：完成提示要报「耗时」——记入队与开跑两个时刻（按 pid）
        self._t_enqueue = {}
        self._t_start = {}

    # ------------------------------------------------------------------ #
    def enqueue(self, proj):
        """项目快照入队（深拷贝，执行期间用户改配置不影响本次运行）。"""
        snap = copy.deepcopy(proj)
        self._pending.append(snap)
        # v3.0.99：记入队时刻（耗时从入队算起，含排队等待）
        if snap.get("id"):
            self._t_enqueue[str(snap.get("id"))] = time.time()
        self._emit_snapshot()
        self._kick()
        return self.position_of(snap.get("id"))

    def cancel(self, proj_id):
        """取消：排队中的直接移除；运行中的置停止标志（引擎在断点退出）。"""
        for i, p in enumerate(self._pending):
            if p.get("id") == proj_id:
                self._pending.pop(i)
                # v3.0.99：取消的排队项不会再有完成提示，清掉记的时刻
                self._t_enqueue.pop(str(proj_id), None)
                self._t_start.pop(str(proj_id), None)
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
        # v3.0.99：记开跑时刻（参考用；对外报的耗时以入队时刻为准）
        if pid:
            self._t_start[str(pid)] = time.time()
        w = _ProjectWorker(self._current, self)
        w.sig_stage.connect(
            lambda s, i, t, _pid=pid: self.sig_stage.emit(_pid, s, i, t))
        w.sig_log.connect(lambda line, _pid=pid: self.sig_log.emit(_pid, line))
        w.sig_group.connect(lambda info, _pid=pid: self.sig_group.emit(_pid, info))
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
            w.wait(5000)              # sig_done/sig_error 均在 run() 末尾取（已发出）
            w.deleteLater()
        # v3.0.99：算本项目耗时（秒）。落在入队时刻上，含排队等待 —— 用户
        # 关心的是「这批活儿从交出去到出结果等了多久」，不只是纯跑的时间。
        # 键缺失（老路径 / 手工触发）时给 None，提示里就不报耗时。
        _k = str(pid) if pid else ""
        _t0 = self._t_enqueue.pop(_k, None)
        self._t_start.pop(_k, None)
        secs = (time.time() - _t0) if _t0 else None
        self.sig_project_done.emit(pid, ok, msg, {"secs": secs})
        self._emit_snapshot()
        self._kick()                  # 自动开始下一个排队项目

    def _emit_snapshot(self):
        self.sig_snapshot.emit(self.snapshot())
