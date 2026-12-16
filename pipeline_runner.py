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

v3.1.8：**一键执行不再自己算一遍分组，改为复用帧组表格那条链路**。
背景（用户实测）：帧组表格显示 6 片天区，一键却报 8 片 —— 表格与一键各拼了
一份「尺寸 / 滤镜 / 坐标」去喂 `pm.group_frames()`，而且拼得不一样（表格那条
payload 首项是路径，鉴权式判据认定「这一侧没有滤镜信息」→ 第二级「滤镜」分桶被
静默跳过）。同一次三级分组被算出两个结果，且「改了一边忘另一边」必复发。
改法：`stackable_groups()` 只负责调 `pm.split_sessions_by_pointing()`
（表格用的同一个函数、同一份 `proj["sessions"]`、同一个门槛），把结果转成
原有的 `groups` 结构返回 —— 全项目只剩**一条**分组链路。删除
`collect_stackable_frames()` / `_frame_size_cards()` / `_frame_filter_cards()`
（它们就是那份重复的「拼数据」代码），新增 `_sessions_of()` 只做「帧组从哪来」。
调用方 `run()` 一字未改，返回值结构一字未改。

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
from i18n import t  # i18n
import copy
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
    p["align_strategy"] = pr.get("align_strategy") or "parallel"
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

    # ★★ v3.1.87：分段策略与段内交集门限**已下线**（用户 2026-10-23 决定）。
    #   素材在上一版已按漂移拆成互不重叠的片天区（每片单独出图），组内跨度被
    #   「短边视场 × 门槛%」卡住；引擎再切一道段只会把同一片天区的帧悄悄丢一部分
    #   （「只堆最大段」会整段扔掉）。所以这里不再读项目里的 seg / seg_min_frac，
    #   一律告诉引擎「不分段、门限归零」。
    #   ⚠️ 引擎（冻结）的 DEFAULTS 是 `segment_mode="largest"`，**必须显式传 off**，
    #     漏传就等于悄悄回到「只堆最大段」。
    p["segment_mode"] = "off"
    p["seg_index"] = 0
    p["seg_min_frac"] = 0.0

    p["canvas_mode"] = {v: k for k, v in pm.CANVAS_VALUES.items()}.get(
        pr.get("canvas"), "min")
    try:
        p["min_cover"] = max(1, int(float(pr.get("min_cover") or 1)))
    except (TypeError, ValueError):
        p["min_cover"] = 1
    # v3.1.210：自动跳过离群帧的门槛（%，0=关闭）。进 `p` 是为了让它进堆栈指纹 ——
    # 用户改了门槛，这一组应该被判「有变化」重跑。
    try:
        p["auto_drop_pct"] = max(0.0, float(pr.get("auto_drop_pct") or 20))
    except (TypeError, ValueError):
        p["auto_drop_pct"] = 20.0

    od = (out.get("dir") or "").strip() or (pr.get("out_dir") or "").strip()
    p["out_dir"] = od
    # v3.0.96：成品名的主体部分——源帧文件名里取不到时用项目名兜底
    p["name_target"] = str(proj.get("name") or "").strip()
    p["save_fits"] = bool(out.get("save_fits", True))
    p["save_png"] = bool(out.get("save_png", True))
    p["save_report"] = bool(out.get("save_report", True))
    # v3.1.11：并行档位 / GPU 改为**全局设置**（settings.json 的 perf 段，所有项目共用）
    # —— 这两项与「哪颗星、哪几帧」无关，只跟本机算力有关；详情页已撤掉入口，
    #    唯一读取口见 project_model.screen.perf_settings()。项目 process 段里的旧值
    #    不再读取（数据保留不删，只是不再作为来源）。
    # v3.1.24：新增内存预算档位（同一出口的第 3 项）→ 换算成引擎的自动比例；
    #    mem_budget_mb 仍传 0（自动），由引擎在开跑时实时探测可用内存再乘比例。
    _perf_parallel, _perf_workers, _perf_mem, _perf_gpu = pm.perf_settings()
    p["parallel_level"] = _perf_parallel
    p["parallel_workers"] = _perf_workers
    p["gpu_accel"] = _perf_gpu
    # v3.1.59：堆栈对齐参数同为**全局设置**（settings.json 的 stack 段，所有项目共用）
    # —— 旋转上限 / 星点数上限 / 残差场局部修正 / 对齐质量筛选 / 迭代精修。
    # 唯一读取口见 project_model.screen.align_settings()；项目 process 段不存这几项。
    _align = pm.align_settings()
    p["max_rot_deg"] = _align["max_rot_deg"]
    p["max_stars"] = _align["max_stars"]
    p["local_warp"] = _align["local_warp"]
    p["quality_filter"] = _align["quality_filter"]
    p["refine"] = _align["refine"]
    # v3.1.66：去马赛克质量 / 对齐重采样插值（星点发胖的真凶，见引擎 v1.31.5）
    p["demosaic_quality"] = _align["demosaic_quality"]
    p["warp_interp"] = _align["warp_interp"]
    # v3.1.26：天光处理档位（唯一出处 pm.SKY_NORM_LEVELS）→ 引擎的两个开关。
    # 界面侧是一个 5 档下拉，这里拆成 (sky_norm, sky_flat) 两个独立开关喂引擎：
    #   off / group / flat / both 四档直接映射；auto 档先给**回退档**（只做组 · 加性
    #   平移 —— 即 v3.1.25 前的默认行为），一键执行时会由 _apply_sky_auto() 在筛选
    #   跑完、堆栈开跑之前按筛选结论覆盖它。
    _lvl = str(pr.get("sky_norm_level") or "").strip().lower()
    if _lvl not in pm.SKY_NORM_LEVELS:
        # 兜底：老项目 / 非法值 → 由老 sky_norm 反推（与 model.normalize 同口径）
        _lvl = "off" if pr.get("sky_norm") is False else "auto"
    try:
        p["sky_flat_order"] = 1 if int(pr.get("sky_flat_order") or 1) < 2 else 2
    except (TypeError, ValueError):
        p["sky_flat_order"] = 1
    if _lvl == "auto":
        p["sky_norm"], p["sky_norm_mode"], p["sky_flat"] = True, "add", False
    else:
        p["sky_norm"] = _lvl in ("group", "both")
        p["sky_flat"] = _lvl in ("flat", "both")
        p["sky_norm_mode"] = ("mul" if str(pr.get("sky_norm_mode") or "add") == "mul"
                              else "add")
    p["mem_budget_mb"] = 0
    p["mem_auto_frac"] = pm.mem_frac_of(_perf_mem)
    p["process_dir"] = (out.get("process_dir") or "").strip()
    p["clean_process"] = not bool(out.get("keep_process", True))
    if p["clean_process"]:
        p["save_report"] = False
    if not p["save_fits"] and not p["save_png"] and not p["save_report"]:
        p["save_fits"] = True          # 后台无人值守，兜底至少落 FITS
    return p


def _apply_sky_auto(proj, rows, sp, log=None):
    """v3.1.26：天光「全自动」档 —— 按筛选刚算出的结论决定组归一化 / 帧内减曲面。

    只在项目档位为 `auto` 时动作（其余档位是用户明选的，一律不动）。一键执行时筛选
    刚跑完、结论就在 rows 里 —— 不需要新增存档，也不重读任何图。

    两个判断（用户 2026-10-14 逐条对齐）：
      ① 组归一化（**无损** —— 只给整帧加常量，不动星云形状，可多做）：
         有任一帧因「水位」（整幅偏亮）判 BAD 就开。
      ② 帧内减曲面（**有损** —— 会动星云的大尺度亮度，卡严）：
         「坡度」超标的帧数**多于**「方向性」超标的帧数才开。坡度超标 = 背景不平；
         方向性超标 = 那不平是平面解释不了的**驳杂斑块** → 减曲面修不了（还有削星云
         的风险），开了白开。只有「不平但规整」的那类才值得减。
    判定结果与理由写进日志 —— 用户要能看见它为什么这么选。
    """
    if str((proj.get("process") or {}).get("sky_norm_level") or "") != "auto":
        return sp
    live = [r for r in (rows or []) if isinstance(r, dict)]
    if not live:
        if log:
            log(t("天光归一化：档位=全自动，但本次没有筛选结论 → 按「只做组归一化 · "
                "加性平移」执行（同不启用该档时的行为）"))
        return sp
    n_water = n_grad = n_lin = 0
    for r in live:
        txt = str(r.get("issues") or "")
        if t("(水位)") in txt:
            n_water += 1
        if t("(坡度)") in txt:
            n_grad += 1
        if t("(方向性)") in txt:
            n_lin += 1
    use_group = n_water > 0
    use_flat = (n_grad > 0) and (n_grad > n_lin)
    sp["sky_norm"] = bool(use_group)
    if use_group:
        sp["sky_norm_mode"] = "add"        # 全自动只用无损的加性档
    sp["sky_flat"] = bool(use_flat)
    if log:
        log(t("天光归一化（全自动）：组归一化 %s ｜ 帧内减曲面 %s ｜ 依据（本批 %d 帧）："
            "水位超标 %d 帧、坡度超标 %d 帧、方向性超标 %d 帧")
            % (t("开") if use_group else t("关"),
               (t("开（%d 阶）") % int(sp.get("sky_flat_order") or 1)) if use_flat else t("关"),
               len(live), n_water, n_grad, n_lin))
        if use_flat:
            log(t("  └ 坡度超标多于方向性超标 → 这批的脏是「规整倾斜」，减曲面修得掉，故开帧内"))
        elif n_grad > 0:
            log(t("  └ 方向性超标不比坡度少 → 这批的脏属「杂乱斑块」，减曲面修不了，故不开帧内"))
    return sp


def is_seg_all(proj):
    """分段策略是否为「逐段全部输出」（对应引擎 run_stack_all_segments）。

    ★★ v3.1.87：分段策略已下线，**恒返回 False** —— 这条「逐段分别出图」的分支
    永远走不到了（一键执行一律走单次 `run_stack`，按片天区各出一张）。
    保留函数本体只为不让 `_selftest_3022_pipeline` 等既有引用报错；
    真删的话调用点也要一起清，收益为零。
    """
    return False


# --------------------------------------------------------------------------- #
# 按天区分别处理（v3.0.62 建，v3.0.64 改为按坐标聚簇）
# --------------------------------------------------------------------------- #
# 可堆栈的帧类型：亮场与彩色亮场（暗场 / 平场 / 偏置 / 暗平只作校准，不单独出图）
STACK_KINDS = ("light", "color")


def _sessions_of(proj):
    """取项目里「可参与天区分组」的帧组列表。

    有帧组信息（扫描过）→ 直接用 `proj["sessions"]`；
    没有（老项目 / 从没扫描）→ 现扫素材目录拿一份，语义与有帧组时一致。

    ⚠️ v3.1.8 起，这里返回的东西**只喂给 `pm.split_sessions_by_pointing()`**
    （帧组表格用的同一个函数），不再自己拼 `(尺寸, 滤镜, 坐标)` 去喂
    `pm.group_frames()` —— 那正是「两条链路各拼一份数据、结果对不上」的根源。
    """
    sess = [s for s in (proj.get("sessions") or []) if isinstance(s, dict)]
    if sess:
        return sess
    root = str(proj.get("raw_dir") or "").strip()
    if not root or not os.path.isdir(root):
        return []
    try:
        return [s for s in (pm.scan_frames(root) or []) if isinstance(s, dict)]
    except Exception:
        return []


def stackable_groups(proj):
    """把项目里的帧按「画幅尺寸 → 滤镜 → 拍摄坐标」三层聚成 N 片 → 列表，
    元素为 `{"frames": [路径...], "label": "第N片", "note": "", "seq": N}`。

    ★ v3.1.8：**不再自己算分组**，改为直接复用帧组表格那条链路
    （`pm.split_sessions_by_pointing()`）—— 同一个函数、同一份输入
    （`proj["sessions"]`）、同一个门槛。于是「表格里显示的分片」与「一键执行
    的分片」必然是同一个数，全项目只剩**一条**分组链路，改一处即可，不会再
    出现「改了一边忘了另一边」。

    为什么必须改（v3.1.8 修的真实 bug）：此前这里自己读盘拼
    `(尺寸, 滤镜, 坐标)` 喂 `pm.group_frames()`，而表格那条链路拼的是
    `(尺寸, 路径, 坐标, 视场)`——payload 首项是路径，`pm._payload_filter()`
    见到就判「这一侧没有滤镜信息」并返回 `""`，于是第二级「滤镜」分桶被
    **静默跳过**。同一次「尺寸 → 滤镜 → 位移」被算出两个结果：实测
    NGC 1499 马赛克（4033 帧、门槛 10%）表格 7 组 / 一键 8 片，差的那片正是
    RA≈60.75 处 LP 750 帧与 IRCUT 192 帧被粘成 942 帧一组。

    用户口径（2026-10-05 实测 C27 后定死）：坐标这一层**只按坐标分，
    不按帧组分**——帧组是按「文件夹 + 日期 + 滤镜」切的**拍摄批次**。重组后的
    `sessions` 已经是「按天区」的，所以直接用它；没扫描过的项目由
    `_sessions_of()` 现扫一份，语义相同。

    返回空列表 = 「只有 1 片天区 / 没有可分组素材」→ 调用方退回整目录单次堆栈
    （老项目行为一字不变）。
    """
    sess = _sessions_of(proj)
    if not sess:
        return []
    # ★ v3.1.81：外来堆栈成品（别人交来的整文件成品）**不进一键执行** —— 它已经
    # 是堆好的图，再跑一遍只会把同一张图原样再输出一份。帧组表里照常显示
    # （v3.1.81 起扫描会把它收成一组），只是不参与堆栈。
    # ⚠️ 只剩外来成品的项目 → 这里返回空 → 调用方退回「整目录单次堆栈」——那条
    # 路的收帧口径（堆栈页自己的扩展名 + 按文件名剔成品）本来就不含这些文件里的
    # 绝大多数（.fz 不收、Stacked_/stack_ 命名被剔），行为可接受。
    sess = [s for s in sess if not s.get("foreign_stack")]
    if not sess:
        return []
    # ★ v3.1.60：用户手动合并 / 拆分过帧组（详情页漂移图上的两个按钮）→ 照
    # `sessions` 现在的划分出图，**绝不再按坐标重算**。此前这里无条件重算，
    # 于是「表格里刚改完，一键执行又按旧坐标聚了一圈」，手动划分被静默丢掉。
    if proj.get("sessions_manual"):
        return _groups_of_sessions(proj, sess, manual=True)
    return _groups_from_sessions(proj, sess)


def _groups_from_sessions(proj, sess):
    """★ 唯一分组链路（自动）：调帧组表格用的 `pm.split_sessions_by_pointing()`，
    把结果转成一键执行要的 `groups` 结构。手动划分过的项目不走这里。
    """
    try:
        new = pm.split_sessions_by_pointing(
            sess, tol_pct=pm.group_tol_pct_of(proj))
    except Exception:
        return []
    return _groups_of_sessions(proj, new)


def _groups_of_sessions(proj, sess, manual=False):
    """把「已经定下来的帧组列表」转成一键执行要的 `groups` 结构。

    只收 `light` / `color` 的组（校准帧不单独出图），跳过被剔出来的「未分组」
    组（id 以 `_nc` 结尾，见 `pm.split_sessions_by_pointing` 步骤 5）；成品
    文件（`stack_` 开头）一律不收。

    manual=True（v3.1.60，用户手动合并 / 拆分过）：
      · **不按帧数重排**，保持帧组表里的先后 —— 成品编号 `_g1/_g2` 与表顺序
        一一对应，用户数得清；
      · 不再有「只有 1 片就退回整目录单次」的早退：用户把 5 组并成 1 组，
        要的就是「只叠这一组」，退回整目录会把别的帧也卷进来。

    v3.1.176（方案甲）：**两种模式都不再按帧数重排**。帧组表本身已经按天区位置
    拍好（`pm.sky_order_index`），出图编号 `_g<N>` 与表顺序、与漂移图组号同一个
    序 —— 以前这里再按帧数排一次，补几帧就会把编号整体冲乱，硬盘上旧成品的名字
    也对不上号（用户 2026-11-18 反馈）。

    返回字段与改造前完全一致（frames / label / note / dir / date / seq /
    n_groups / n_sessions），调用方 `_ProjectWorker.run()` 一字未改。
    """
    picked = []
    for s in (sess or []):
        if not isinstance(s, dict):
            continue
        if str(s.get("kind") or "light") not in STACK_KINDS:
            continue
        if str(s.get("id") or "").endswith("_nc"):
            continue
        frames = []
        for f in (s.get("frames") or []):
            p = str((f or {}).get("path") if isinstance(f, dict) else f or "")
            if p and not os.path.basename(p).upper().startswith("STACK_"):
                frames.append(p)
        if not frames:
            continue
        picked.append((s, sorted(frames)))

    if not picked:
        return []
    # 只有 1 片（且不是手动划分）→ 整目录单次堆栈即可（老项目 / 单天区行为不变）
    if not manual and len(picked) < 2:
        return []
    # v3.1.176：不再 `picked.sort(key=lambda t: -len(t[1]))` —— 表序即天区位置序
    n = len(picked)
    groups = []
    for i, (s, frames) in enumerate(picked, 1):
        tag = pm.group_size_text(s.get("size_key"))
        # 手动重组出来的组没有 ra/dec（`_session_from_frames` 会丢掉旧质心，
        # 免得拿旧位置误导下游）→ 有才写，没有就只报画幅。
        try:
            ra_c, dec_c = float(s.get("ra")), float(s.get("dec"))
        except (TypeError, ValueError):
            ra_c = dec_c = None
        bits = []
        if tag:
            bits.append(tag)
        if ra_c is not None and dec_c is not None:
            bits.append("RA %.3f DEC %.3f" % (ra_c, dec_c))
        note = (t("第%d片 / 共%d片，%d 帧（%s）")
                % (i, n, len(frames), "；".join(bits)) if bits else
                t("第%d片 / 共%d片，%d 帧") % (i, n, len(frames)))
        groups.append({
            "frames": frames,
            "label": t("第%d片") % i,
            "note": note,
            "dir": pan_core_dir(frames),
            "date": "",
            "seq": i,
            "n_groups": n,
            "n_sessions": len(sess),
        })
    return groups


# --------------------------------------------------------------------------- #
# 运行计划：这一组要不要跑（v3.1.74）
# --------------------------------------------------------------------------- #
# 三种运行模式（详情页两个入口 + 队列）：
#   · RUN_MODE_ALL     —— 全部重做（「一键执行本项目」按钮，老行为一字不变）
#   · RUN_MODE_CHANGED —— 只做有变化的（「只做有变化的」按钮）
#   · RUN_MODE_ONLY    —— 只做指定的几组（帧组表右键「执行这一组」）
RUN_MODE_ALL = "all"
RUN_MODE_CHANGED = "changed"
RUN_MODE_ONLY = "only"


def _group_state(rec, screened_at="", legacy=False, frames=None):
    """这一组现在走到哪一步 → `"ok"` / `"failed"` / `"manual"` / `"none"`（v3.1.201）。

    帧组表备注列只显示**当前那一步**（用户 2026-12-02 定），所以这里是唯一的
    优先级出口，界面不再自己判：

      · **帧集合变了**（多一帧 / 少一帧 / 换了几帧）→ `none`（显示「未堆栈」）。
        用户 2026-12-02 定：只要素材变了，旧成品就不是这组现在的样子，不能再报
        「已堆栈」。判据用**集合**而不是数字 —— 删 3 帧又补 3 帧，数字一样但素材
        换了，跟「要不要重堆」同一个口径，否则会出现「说已堆栈却让你重跑」；
      · 台账最后一次是失败 → `failed`（哪怕更早成功过：用户现在关心的是"这组坏了"）；
      · 有成品且文件还在（老项目的反推记录也算）→ `ok`；
      · 以上都没有、但手动筛过 → `manual`；
      · 其余 → `none`（显示「未堆栈」）。

    ⚠️ 与 `group_changed()` 共用同一份台账 / 同一个"成品还在不在"口径 —— 两处
       各判一套的话，会出现「备注说已堆栈、按钮说该重做」这种自相矛盾的画面。
    ⚠️ 老项目的**反推记录**（`legacy`）不参与帧集合比较：那种记录的 `frames` 只是
       与项目级台账的交集，天然与当前组不完全一致，一比就会把跑过的项目全标成
       「未堆栈」。
    """
    if rec:
        if frames is not None and not legacy and not rec.get("_legacy"):
            cur = {pm._frame_key(p) for p in frames if p}
            old = {pm._frame_key(p) for p in (rec.get("frames") or []) if p}
            if cur and old and cur != old:
                return "none"
        if str(rec.get("last") or "") == "failed":
            return "failed"
        outs = [p for p in (rec.get("outs") or []) if p]
        if legacy or rec.get("_legacy") \
                or (outs and any(os.path.isfile(p) for p in outs)):
            return "ok"
    return "manual" if str(screened_at or "") else "none"


def plan_groups(proj, mode=RUN_MODE_ALL, only=None):
    """算出「每组跑不跑、为什么」—— 界面着色与后台跳过共用这一份判断。

    返回 dict：
      · `groups` ／ `plan`：plan 与 groups 等长，每项
        `{"group", "rec", "changed", "why"}`（rec 是台账记录副本，带 `_key`）；
      · `params` / `sp_base` / `filter_key` / `stack_key` / `runs`：后面直接复用，
        免得同一套参数在「判断」和「执行」两处各算一遍、算出两个指纹。

    为什么判断与执行必须是同一个函数：界面把某组标成淡红（有新素材），用户按下
    「只做有变化的」，后台必须正好跑那几组 —— 两处各写一套判据迟早对不上，
    用户就会看到「标红了却没跑」或者「没标红却跑了」。

    ⚠️ 没有分组（单片天区 / 未扫描）→ 返回空 plan，调用方走「整目录单次堆栈」，
       那条路不分组、也就没有「只做变化的」可言（行为与改造前一致）。
    """
    groups = stackable_groups(proj)
    # ★★ v3.1.122：**参数在「有没有分组」之前就算出来**（下面 `if not groups`
    #    要用真实值返回）。以前这里直接 `return {... "params": None ...}`，
    #    而 `run()` 的「整目录单次堆栈」分支（单片天区 / 未扫描）照样把这份
    #    None 递给 `_run_one()` → 识别引擎 `p["xxx"]` 当场炸成
    #    `TypeError: 'NoneType' object is not subscriptable`，**每一帧**都被记成
    #    ERROR 写进 `screen_cache.json`，于是下次一键执行读到「OK 0 / BAD 0」，
    #    永远起不来（用户 2026-10-26 NGC 5907 实测，145 帧全部中招）。
    #    多片天区的项目走的是另一条分支，所以这个坑长期没被发现。
    params = pm.filter_params_for_project(proj.get("process"))
    sp_base = stack_params_for_project(proj)
    fkey = _params_key(params)
    # ★ v3.1.75：把「画幅口径」版本混进堆栈指纹，只对**最大化**生效。
    #   引擎 v1.31.8 起 `max` 真的把画布扩到全体帧并集，同一组帧重跑会得到更大的
    #   画幅 —— 但项目参数一个字没变，不混版本戳的话升级后点「只做有变化的」会得到
    #   「已是最新」，用户永远看不到新画幅（2026-10-22 反馈正是这个链条）。
    #   min / cog 的像素输出逐位未变，不混戳、不假报「有变化」。
    # ★ v3.1.88：重心口径也重写了（交集内接 → 并集内大、居中、无黑边），
    #   同一组帧重跑画幅会大很多，不混戳同样会「已是最新」看不到新画幅。
    #   用**独立**的 `_cog_algo`，不与 CANVAS_ALGO 共用 —— 那个戳一动，所有
    #   最大化项目（含 7898 帧那个）都会被判「有变化」整体重算。
    # ★ v3.1.91：**显示参数不进堆栈指纹**。png_* 只影响最后一步「拉伸成 PNG / 预览」，
    #   FITS 里的像素一个都不变；混进指纹的话，改一次 asinh / 黑点就会让每一组都判
    #   「有变化」，点「只做有变化的」等于把整片重算一遍（几十分钟纯白跑）。
    #   老成品要换新显示效果，直接拿已写出的 FITS 重渲 PNG 就行，不必重算堆栈。
    _show_keys = ("png_asinh", "png_lo_mode", "png_lo_sigma", "png_lo_pct",
                  "png_hi_pct", "png_neutralize", "png_gain")
    _sp_key = {k: v for k, v in sp_base.items() if k not in _show_keys}
    _cm = str(sp_base.get("canvas_mode") or "")
    if _cm == "max":
        _sp_key = {**_sp_key, "_canvas_algo": pm.CANVAS_ALGO}
    elif _cm == "cog":
        _sp_key = {**_sp_key, "_cog_algo": pm.COG_ALGO}
    elif _cm == "min":
        # ★ v3.1.89：最小化也从「交集外接」改成「交集之内、四角干净的最大矩形」，
        #   画幅会小一圈。同样独立一个戳，三档互不牵连。
        _sp_key = {**_sp_key, "_min_algo": pm.MIN_ALGO}
    skey = _params_key(_sp_key)
    # ★★ v3.1.122：没有分组（单片天区 / 未扫描）→ 仍然把**真实参数**带出去，
    #    调用方走「整目录单次堆栈」时直接用它们筛选 + 堆栈。
    if not groups:
        return {"groups": [], "plan": [], "params": params, "sp_base": sp_base,
                "filter_key": fkey, "stack_key": skey,
                "runs": {"version": 1, "groups": {}}}
    runs = pm.load_group_runs(proj)
    recs = pm.match_entries(runs, groups)
    # ★ v3.1.74：老项目兜底 —— 升级前（没有按组台账）跑过的项目，用**项目级**台账
    # `stack_result["frames"]` 反推「每组哪些帧已经跑过」。没有这一步，每一组都会被
    # 判成「没有运行记录」→ 整片标红、第一次点「只做有变化的」等于全量重跑一遍。
    # 反推之后：跑过的帧算「已有」，之后再加的帧照样能被认出来（正是用户要的）。
    try:
        _old = pm.load_stack_result(proj) or {}
    except Exception:
        _old = {}
    done_keys = {pm._frame_key(p) for p in (_old.get("frames") or []) if p}
    plan = []
    for g, rec in zip(groups, recs):
        legacy = False
        if rec is None and done_keys:
            hit = [p for p in (g.get("frames") or [])
                   if pm._frame_key(p) in done_keys]
            if hit:
                # 参数指纹按当前值填：老记录的参数已经查不到了，硬比只会得出
                # 「参数改了」→ 又变成全量重跑。宁可认为「参数没变」。
                rec = {"frames": hit, "filter_key": fkey, "stack_key": skey,
                       "outs": [], "_key": "", "_legacy": True}
                legacy = True
        _screened = pm.manual_screened_at(proj, g)
        changed, why = pm.group_changed(rec, g.get("frames") or [], fkey, skey,
                                        check_outs=not legacy,
                                        screened_at=_screened)
        plan.append({"group": g, "rec": rec, "changed": bool(changed),
                     "why": why, "legacy": legacy,
                     "state": _group_state(rec, _screened, legacy=legacy,
                                           frames=g.get("frames") or [])})
    return {"groups": groups, "plan": plan, "params": params, "sp_base": sp_base,
            "filter_key": fkey, "stack_key": skey, "runs": runs}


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
    return t("%s 等 %d 个文件夹") % (dirs[0], len(dirs))


# --------------------------------------------------------------------------- #
# 中间数据复用（v3.0.60）
# --------------------------------------------------------------------------- #
def _params_key(params):
    """把筛选参数折成一个短字符串（当缓存的「参数指纹」）。

    v3.1.86：实现搬到数据层 `pm.screen_params_key()` —— 手动筛选页写回缓存时
    也要算这个键，两处必须是**同一个算法**，否则写回的结论会被这里判成「参数
    变了」而整份作废。这里保留函数名做转发（调用点不动）。
    """
    return pm.screen_params_key(params)


def _screen_with_cache(proj, files, params, worker):
    """① 筛选识别——带缓存复用，返回 (rows, n_ok, n_bad, stopped)。

    复用规则（方案二）：
      · 一帧一条记录：路径 + 文件大小 + 修改时间 + 本次筛选结论；
      · 老帧三项指纹都没变 **且** 筛选参数没变 → 直接吃缓存，不读图；
      · 新帧 / 改动过的帧 → 照常识别；
      · 参数指纹变了 → 整份作废，全部重算（否则会拿错结论）。
    """
    key = _params_key(params)
    # ★ v3.1.122：参数必须是 dict —— 万一再出现「上层没给参数」，就在**这里**炸掉，
    #   而不是让每一帧各自抛异常、把 ERROR 一行行写进缓存（那会把正确的筛选结论
    #   整份覆盖掉，下次直接「OK 0 / BAD 0」，用户完全查不到原因）。
    if not isinstance(params, dict):
        raise RuntimeError(t("筛选参数缺失（%r）：运行计划没有把参数传下来")
                           % (params,))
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
        worker.sig_log.emit(t("筛选复用：%d 帧直接吃上次结论（指纹未变），"
                            "需重算 %d 帧") % (n_hit, len(todo)))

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


def _ensure_align(proj, files, sp, log=None):
    """这批帧有没有可复用的对齐表；没有就**先算一遍**（只对齐、不出图）。

    v3.1.212：用户 2026-12-07「运行没堆栈过的项目也不能用吗？第一次对齐之后不就
    有数据了吗」—— 所以不再要求「以前跑过」，而是没数据就当场算一份。

    Args:
        proj: 项目 dict（找对齐表的落点）。
        files: 本次要堆的帧（已按筛选过滤）。
        sp: 堆栈参数（会复制一份改造成「只对齐」，不动原字典）。
        log: 日志回调。

    Returns:
        str：可用对齐表的路径；算不出来 → `""`（调用方退回「不剔帧、正常堆」）。
    """
    path = default_reg_out(proj)
    if not path:
        return ""
    book = (pm.read_align_offsets(pm.process_dir_of(proj)) or {}).get("frames") or {}
    # 判据＝**本次要堆的每一帧在对齐表里都有记录**（子集关系），不看百分比。
    # 用户 2026-12-08：「素材库或筛选条件一变，参与堆栈的帧就变了，这种情况本来
    # 就要重算对齐；能用才复用」。少一帧都不行 —— 引擎吃 reg_in 时，CSV 里没有的
    # 帧会被直接判对齐失败（见 `_build_reg_hint`）；而剔掉几帧留下**子集**是安全的。
    hit = sum(1 for p in files if os.path.basename(p) in book)
    if files and hit == len(files):
        return path if os.path.isfile(path) else ""
    p2 = dict(sp)
    p2.update({"compute_only": True, "reg_out": path, "reg_in": "",
               "save_png": False, "save_fits": False, "save_fits16": False,
               "save_report": False})
    if callable(log):
        log(t("先算一遍对齐数据（只对齐、不出图），用来找出偏移过大的帧…"))
    try:
        res = ast.run_stack(files, p2, log=log)
    except Exception:
        traceback.print_exc()
        return ""
    if not isinstance(res, dict) or res.get("error"):
        return ""
    return path if os.path.isfile(path) else ""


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
    # ★ v3.1.136：**一片天区真出了图**时发一次（载荷＝该组的 seq）。
    #   界面据此刷新漂移图的成品贴图 —— 用户 2026-10-26 要求「跑完一个天区就自动
    #   刷新一次」。不能复用 `sig_group`（它在**进入**一片时发，图还没出）,
    #   也不能等 `sig_done`（那是整个项目跑完，多片天区要等到最后）。
    sig_group_done = Signal(int)

    def __init__(self, proj, parent=None, mode=RUN_MODE_ALL, only=None):
        super().__init__(parent)
        self._proj = proj
        self._mode = mode if mode in (RUN_MODE_ALL, RUN_MODE_CHANGED,
                                      RUN_MODE_ONLY) else RUN_MODE_ALL
        # RUN_MODE_ONLY 时的组号集合（`groups` 里的 seq，从 1 起）；None=不限
        self._only = set(int(x) for x in (only or []) if str(x).isdigit()) \
            if only else None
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
                t("筛选完成但没有 OK 帧可堆栈（OK 0 / BAD %d）") % n_bad

        # ② 对齐 → ③ 叠加输出
        sp = dict(sp_base)
        if out_prefix:
            sp["out_prefix"] = out_prefix      # 按组堆栈时成品名带分组标记
        # v3.1.26：天光「全自动」档 —— 筛选刚跑完、结论就在 rows 里，此时据它定档
        # （非 auto 档位是用户明选的，本函数直接返回、不动 sp）
        _apply_sky_auto(proj, rows, sp, log=self.sig_log.emit)
        try:
            hint = _build_reg_hint(reg_hint_proj, ok_frames, default_reg_out(proj))
            sp.update(hint)
            if hint.get("reg_in"):
                self.sig_log.emit(t("复用上次的对齐数据：%s")
                                  % os.path.basename(hint["reg_in"]))
        except Exception:
            traceback.print_exc()

        # v3.1.212：**只在「最小化」档**做自动跳过 —— 用户口径「只在最小画幅的
        # 时候使用」。最大化是并集（剔帧只会让画幅变小、还少曝光）；重心不要求
        # 四角全满。没有对齐数据就当场算一份（只对齐、不出图），不再要求「以前
        # 堆过」—— 一键执行本来就要判有没有对齐结果，这里顺着它走。
        try:
            if (str(sp.get("canvas_mode")) == "min"
                    and float(sp.get("auto_drop_pct") or 0) > 0):
                _reg = _ensure_align(proj, ok_frames, sp, log=self.sig_log.emit)
                # ⚠️ 拿不到可用对齐表就**不剔**：否则会拿一份过期的表判断，
                #    剔掉的可能不是真离群帧。宁可不剔，也不能剔错。
                _keep, _drop = ([], []) if not _reg else pm.pick_outlier_frames(
                    proj, ok_frames, pct=sp.get("auto_drop_pct", 20.0))
                if _drop:
                    ok_frames = _keep
                    if _reg:
                        sp["reg_in"] = _reg
                        # ★ 不写回对齐表：保留**全量**记录。否则下次只剩剔后那批，
                        #   再判离群就看不到那几帧了（越剔越窄的死循环）。
                        sp["reg_out"] = ""
                    _mx = max(max(abs(d[1]), abs(d[2])) for d in _drop)
                    self.sig_log.emit(
                        t("自动跳过 %d 帧偏移过大的素材（最大 %.0f px）—— 最小化画幅"
                        "不再被它们压窄；门槛在处理卡「自动跳过门槛」里改，0 = 关闭")
                        % (len(_drop), _mx))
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
            self.sig_log.emit(t("✗ 堆栈失败：%s") % (r.get("error") or t("引擎未给出原因")))
        if len(bad_res) > 8:
            self.sig_log.emit(t("✗ 另有 %d 处堆栈失败（原因同上）") % (len(bad_res) - 8))
        if bad_res and not ok_res:
            return ok_frames, results, n_ok, n_bad, False, \
                t("堆栈失败（%d 处，全部没有产出）：%s") % (
                    len(bad_res), bad_res[0].get("error") or t("引擎未给出原因"))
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
            t("一键执行"),
            head=[t("项目：%s（%s）") % (proj.get("name") or "-",
                                     proj.get("id") or "-"),
                  t("素材目录：%s") % (raw or "-")])
        if self._runlog:
            # 已有的日志信号直接挂到文件上 —— 之后所有 sig_log 自动进流水，
            # 不必在几十个 emit 点上逐个改（改动面最小的接法）。
            self.sig_log.connect(self._runlog.write)
        try:
            if af is None:
                raise RuntimeError(t("识别引擎 astro_image_filter 不可用"))
            if ast is None:
                raise RuntimeError(t("堆栈引擎 astro_stack 不可用"))

            # v3.1.74：走「运行计划」——判断与执行共用 `plan_groups()` 这一份结果，
            # 界面把哪组标红（有新素材），这里就正好跑哪组。
            _pack = plan_groups(proj, self._mode, self._only)
            params = _pack["params"]
            sp_base = _pack["sp_base"]
            groups = _pack["groups"]
            _plan = _pack["plan"]
            _runs = _pack["runs"]
            _fkey, _skey = _pack["filter_key"], _pack["stack_key"]
            if self._runlog:
                # 参数快照：出问题时第一个要问的就是「当时是怎么设的」
                for tag, d in ((t("筛选参数"), params), (t("堆栈参数"), sp_base)):
                    try:
                        s = json.dumps(d, ensure_ascii=False, sort_keys=True,
                                       default=str)
                    except Exception:
                        s = t("<无法序列化>")
                    self._runlog.write("[%s] %s" % (tag, s[:4000]))

            # v3.0.64：**按拍摄坐标**把全项目帧聚成 N 片天区 → 每片各出一张成品。
            # 用户口径（C27 实测后定死）：只按坐标分，不按帧组 —— 帧组是按
            # 「文件夹 + 日期 + 滤镜」切的拍摄批次，照它出图会把同一片天区
            # 切碎（C27：155 帧只差 0.02°/0.09°，却出了 4 张）。
            # 只有 1 片 / 读不到坐标时 groups 为空 → 保持原整目录单次堆栈。
            if groups:
                # ★ v3.1.74：先算出「本次要跑哪几组」——三种模式共用一套判断，
                # 界面表里标红的正是 `changed=True` 的那几组（见 `plan_groups`）。
                if self._mode == RUN_MODE_CHANGED:
                    todo = [it for it in _plan if it["changed"]]
                    skipped = [it for it in _plan if not it["changed"]]
                elif self._mode == RUN_MODE_ONLY and self._only:
                    todo = [it for it in _plan
                            if int(it["group"].get("seq") or 0) in self._only]
                    skipped = []
                else:
                    todo, skipped = list(_plan), []
                if skipped:
                    self.sig_log.emit(t("已是最新、本次跳过 %d 组：%s")
                                      % (len(skipped), "、".join(
                                          "%s（%s）" % (it["group"]["label"], it["why"])
                                          for it in skipped[:8])))
                if not todo:
                    msg = t("没有需要重做的天区：%d 组都已是最新") % len(_plan)
                    self._last_msg = msg
                    self.sig_log.emit(msg)
                    self.sig_done.emit({"ok": True, "stopped": False,
                                        "n_ok": 0, "n_bad": 0, "results": [],
                                        "groups": 0, "failed_groups": [],
                                        "skipped": len(skipped), "msg": msg})
                    return
                if self._mode != RUN_MODE_ALL:
                    if self._mode == RUN_MODE_ONLY:
                        self.sig_log.emit(t("本次只处理选中的 %d 组（共 %d 组）")
                                          % (len(todo), len(_plan)))
                    else:
                        self.sig_log.emit(t("本次只处理有变化的 %d 组（共 %d 组，"
                                          "跳过 %d 组）")
                                          % (len(todo), len(_plan), len(skipped)))
                else:
                    self.sig_log.emit(t("检测到 %d 片天区，分别处理（各出一张成品）")
                                      % len(groups))
                all_results, all_ok = [], []
                total_ok = total_bad = 0
                group_fail = []          # v3.0.69：失败的天区记下来，结尾一并说清楚
                for it in todo:
                    g = it["group"]
                    rec = it["rec"]
                    if self._stop:
                        break
                    frames = [f for f in g["frames"] if os.path.isfile(f)]
                    if not frames:
                        self.sig_log.emit(t("%s：素材文件已不存在，跳过")
                                          % g["label"])
                        continue
                    self.sig_log.emit(t("— %s：%d 帧，开始筛选对齐 —")
                                      % (g["label"], len(frames)))
                    # v3.0.72：告诉进度卡片「现在是第几片 / 共几片 / 本片多少帧」
                    # （v3.1.74：只跑部分组时 seq 仍是全局组号、total 仍是总组数，
                    #  卡片上「第 3 片 / 共 5 片」不会因为跳过而变成「第 3 片 / 共 1 片」）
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
                                            "msg": t("已在 %s 阶段中止")
                                                   % g["label"]})
                        return
                    if err:
                        self.sig_log.emit(t("%s 失败：%s（继续下一组）")
                                          % (g["label"], err))
                        group_fail.append(g["label"])
                        # v3.1.201：一帧都没出 → 记「这组最后一次是失败的」，
                        # 帧组表备注显示「堆栈失败」。**保留**上次成功的成品记录，
                        # 图还在、用户随时能打开；下次成功会被 `update_entry` 覆盖。
                        try:
                            _fk2 = (rec or {}).get("_key") or pm.new_key(_runs)
                            pm.mark_group_failed(_runs, _fk2,
                                                 g.get("frames") or [],
                                                 _fkey, _skey, err,
                                                 ts=time.strftime("%Y-%m-%d %H:%M"))
                            pm.save_group_runs(proj, _runs)
                        except Exception:
                            traceback.print_exc()
                        continue
                    self.sig_log.emit(t("%s 完成：OK %d / BAD %d")
                                      % (g["label"], n_ok, n_bad))
                    # v3.0.69：只把**真出了片**的结果并进总账（原来无脑 extend，
                    # 失败项也算数 → 后面 `if not all_results` 永远不成立）。
                    ok_only, bad_only = _split_results(results)
                    if bad_only:
                        self.sig_log.emit(t("%s 有 %d 处未出片（成品照常给出）")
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
                        outs, reg_csv = [], ""
                        traceback.print_exc()
                    # ★ v3.1.74：按组记一笔台账 + 把上一版成品挪进「旧成品」。
                    # 顺序是「先跑完再挪」——跑失败时旧成品原地不动，用户不会
                    # 突然发现图没了；台账也只在这组真的出过图后才更新。
                    try:
                        if outs:
                            moved = pm.archive_old_outputs(proj, rec, keep=outs)
                            if moved:
                                self.sig_log.emit(
                                    t("%s：上一版成品已移到「旧成品」（%d 个）")
                                    % (g["label"], len(moved)))
                        _key = (rec or {}).get("_key") or pm.new_key(_runs)
                        pm.update_entry(_runs, _key, g.get("frames") or [],
                                        _fkey, _skey, outs, reg_csv,
                                        ts=time.strftime("%Y-%m-%d %H:%M"),
                                        screened_at=pm.manual_screened_at(proj, g))
                        pm.save_group_runs(proj, _runs)
                    except Exception:
                        traceback.print_exc()
                    # ★ v3.1.136：这一片真出了图 → 立刻让界面刷新漂移图的成品贴图
                    #   （用户 2026-10-26：「跑完一个天区，就自动刷新一次」）
                    if outs:
                        try:
                            self.sig_group_done.emit(int(g.get("seq") or 0))
                        except Exception:
                            traceback.print_exc()

                if not all_results:
                    detail = ("；".join(group_fail[:4]) if group_fail
                              else t("请检查素材与筛选阈值"))
                    raise RuntimeError(t("所有天区都没有产出：%s") % detail)
                msg = (t("完成：%d 片天区，OK %d / BAD %d")
                       % (len(todo), total_ok, total_bad))
                # v3.1.74：只有「只做有变化的」才有「其余组已是最新」这层意思；
                # 「执行选中的组」没跑的组只是没选中，说成「已是最新」是撒谎。
                if self._mode == RUN_MODE_CHANGED and len(todo) != len(groups):
                    msg += t("（另 %d 组已是最新，未重做）") % (len(groups) - len(todo))
                if group_fail:
                    msg += t("；%d 片失败（%s）") % (len(group_fail),
                                                 "、".join(group_fail[:3]))
                self._last_msg = msg
                self._done_results = list(all_results)   # v3.0.71：供收尾记账
                self.sig_done.emit({"ok": True, "stopped": False,
                                    "n_ok": total_ok, "n_bad": total_bad,
                                    "results": all_results,
                                    "groups": len(todo),
                                    "failed_groups": group_fail,
                                    "msg": msg})
                return

            # ---- 以下为「整目录单次堆栈」路径（只有 1 片天区 / 未扫描时走这里）----
            self.sig_log.emit(t("整片天区一起堆栈（未检测到多个拍摄指向）"))
            self.sig_stage.emit("filter", 0, 0)
            files = af.collect_files(raw, af.SUPPORTED_EXTS)
            files = [f for f in files
                     if not os.path.basename(f).upper().startswith("STACK_")]
            if not files:
                raise RuntimeError(t("素材目录里没有可识别的图像文件"))
            ok_frames, results, n_ok, n_bad, stopped, err = self._run_one(
                proj, files, params, sp_base, proj)
            if stopped or self._stop:
                self.sig_done.emit({"ok": False, "stopped": True,
                                    "msg": t("已在筛选阶段中止")})
                return
            if err:
                raise RuntimeError(err)
            self.sig_log.emit(t("筛选完成：OK %d / BAD %d，开始对齐堆栈") % (n_ok, n_bad))
            if self._stop:
                self.sig_done.emit({"ok": False, "stopped": True,
                                    "msg": t("已在堆栈阶段中止")})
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
            msg = t("完成：OK %d / BAD %d") % (n_ok, n_bad)
            if bad_only:
                msg += t("；%d 处未出片（详见上方日志）") % len(bad_only)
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
                    proj, t("一键执行"), rows=self._screen_rows,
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
    # ★ v3.1.136：某一片天区出完图（pid, seq）—— 详情页据此刷新漂移图贴图
    sig_group_done = Signal(str, int)
    # v3.0.99：末位加 extra（dict，当前含 secs=本次耗时秒）；完成提示要用
    sig_project_done = Signal(str, bool, str, object)   # pid, ok, msg, extra

    def __init__(self, parent=None):
        super().__init__(parent)
        self._pending = []        # proj 快照（排队中）
        self._current = None      # proj 快照（运行中）
        self._worker = None
        # v3.0.99：记入队与开跑两个时刻（按 pid）
        self._t_enqueue = {}
        self._t_start = {}
        # ★ v3.1.126：按项目留最近 400 行日志 —— 详情页离开再回来时要把它们补回卡片
        #    （详情页只消费「新发出」的信号，历史一条都不留）。
        self._log_hist = {}

    # ------------------------------------------------------------------ #
    def enqueue(self, proj, mode=RUN_MODE_ALL, only=None):
        """项目快照入队（深拷贝，执行期间用户改配置不影响本次运行）。

        Args:
            mode: 运行模式（见 `RUN_MODE_*`）。
            only: `RUN_MODE_ONLY` 时要跑的组号集合（`groups` 的 seq）。
        """
        snap = copy.deepcopy(proj)
        # v3.1.74：模式跟着这一项排队 —— 同一项目可以「先排一个只做变化的、
        # 再排一个全部重做」，两个模式不能互相覆盖，所以存在快照上、开跑时摘掉。
        if mode and mode != RUN_MODE_ALL:
            snap["_run_mode"] = str(mode)
        if only:
            snap["_run_only"] = list(only)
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
                          "name": self._current.get("name") or t("未命名"),
                          "state": "running"})
        for p in self._pending:
            items.append({"id": p.get("id"),
                          "name": p.get("name") or t("未命名"),
                          "state": "pending"})
        return items

    def busy(self):
        return self._worker is not None

    def cancel_all(self):
        """清空排队项 + 让运行中那个收尾（v3.1.65，关窗用）。

        与 `cancel(pid)` 的区别：这里不认项目 id，一次全停。引擎在每个断点查
        停止标志，所以它在当前帧处理完后退出；调用方（主窗口 closeEvent）
        随后 `wait()` 等它落地，避免线程还在跑而父对象先析构（qFatal）。
        """
        self._pending = []
        self._t_enqueue.clear()
        self._t_start.clear()
        if self._worker is not None:
            self._worker.stop()
        self._emit_snapshot()

    # ------------------------------------------------------------------ #
    def _kick(self):
        if self._worker is not None or not self._pending:
            return
        self._current = self._pending.pop(0)
        pid = self._current.get("id")
        # v3.1.74：把排队时带上的运行模式摘出来交给 worker —— 留在 proj 里会跟着
        # 快照流进每一步（引擎参数、台账），没必要。
        _mode = self._current.pop("_run_mode", RUN_MODE_ALL)
        _only = self._current.pop("_run_only", None)
        # v3.0.99：记开跑时刻（参考用；对外报的耗时以入队时刻为准）
        if pid:
            self._t_start[str(pid)] = time.time()
        w = _ProjectWorker(self._current, self, mode=_mode, only=_only)
        # v3.1.126：新一轮开跑 → 该项目的日志历史从头开始（别拿上一次的串场）
        self._log_hist.pop(str(pid or ""), None)
        w.sig_stage.connect(
            lambda s, i, t, _pid=pid: self.sig_stage.emit(_pid, s, i, t))
        w.sig_log.connect(lambda line, _pid=pid: self._on_log(_pid, line))
        w.sig_group.connect(lambda info, _pid=pid: self.sig_group.emit(_pid, info))
        # v3.1.136：某片出完图 → 带上 pid 转发（详情页只认自己那个项目）
        w.sig_group_done.connect(
            lambda seq, _pid=pid: self.sig_group_done.emit(_pid, int(seq or 0)))
        w.sig_done.connect(self._on_done)
        w.sig_error.connect(self._on_error)
        self._worker = w
        w.start()
        self._emit_snapshot()

    def _on_log(self, pid, line):
        """转发一条运行日志 + 按项目留一份历史（v3.1.126）。

        ★ 为什么要留：详情页的运行进度卡只消费**新发出的**信号 —— 用户离开详情页
        再回来，卡片上一条日志都不剩（2026-10-26 实测：「退出详情页之后再回当前处理
        的项目的详情页里，运行日志卡片里的信息就不显示了」）。队列这边留一份，页面
        回来时用 `log_history()` 补上即可。
        上限与卡片自己的 `setMaximumBlockCount(400)` 对齐，跑长任务也只占这点内存。
        """
        pid = str(pid or "")
        try:
            hist = self._log_hist.get(pid)
            if hist is None:
                hist = self._log_hist[pid] = []
            hist.append(str(line))
            if len(hist) > 400:
                del hist[:len(hist) - 400]
        except Exception:
            traceback.print_exc()
        self.sig_log.emit(pid, line)

    def log_history(self, pid):
        """取某个项目本次运行的日志历史（最近 400 行，v3.1.126）。

        Args:
            pid: 项目 id。

        Returns:
            日志行列表（`str`）；没有记录返回空列表。
        """
        try:
            return list(self._log_hist.get(str(pid or ""), []))
        except Exception:
            return []

    def _on_done(self, info):
        pid = (self._current or {}).get("id")
        ok = bool((info or {}).get("ok"))
        msg = (info or {}).get("msg") or (t("完成") if ok else t("已中止"))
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
