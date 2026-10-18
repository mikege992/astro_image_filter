# -*- coding: utf-8 -*-
"""project_model.stackresult —— 堆栈结果落盘/合并、成品判据、帧曝光与时光数据。

（自原单文件 `project_model.py` 拆分而来；对外接口由包 `__init__` 统一再导出。）
"""
import json
import os
import time

from .frames import (_detect_filter, _num, cached_size, read_fits_cards,
                     remember_size, size_from_cards)
from .paths import process_dir_of

STACK_RESULT_NAME = "stack_result.json"
STACK_RESULT_VERSION = 1
_STACK_RESULT_CACHE = {}      # 路径(规范化) -> (mtime, data)


def stack_result_path(proj):
    """堆栈结果信息文件路径 = {过程文件目录}/stack_result.json（v3.0.81 前在输出目录）。

    与其它过程文件（台账 / 报告 / 对齐数据）同处，素材目录里不再散落杂项；
    无过程目录返回 ""。
    """
    d = process_dir_of(proj)
    return os.path.join(d, STACK_RESULT_NAME) if d else ""


def _frame_key(p):
    """帧路径规范化键（大小写/分隔符无关），用于集合比对。"""
    try:
        return os.path.normcase(os.path.abspath(str(p)))
    except Exception:
        return os.path.normcase(str(p))


def frame_exposure_map(proj):
    """{帧路径键: 曝光秒}——来自帧组已扫描的逐帧清单（零 IO）。"""
    m = {}
    for s in (proj or {}).get("sessions", []) or []:
        if not isinstance(s, dict):
            continue
        for f in s.get("frames") or []:
            if not isinstance(f, dict) or not f.get("path"):
                continue
            try:
                m[_frame_key(f["path"])] = float(f.get("exposure") or 0.0)
            except (TypeError, ValueError):
                pass
    return m


def stack_integration_seconds(frames, proj=None):
    """参与堆栈的帧的曝光总和（秒）——信息行的「堆栈累计时间」。

    优先查帧组已扫描的 exposure（零 IO）；查不到才读该帧头 EXPTIME 兜底
    （只读头块，百帧也就几十毫秒，且调用方本就在后台线程）。
    """
    emap = frame_exposure_map(proj) if proj else {}
    total = 0.0
    for p in frames or []:
        k = _frame_key(p)
        if k in emap:
            total += emap[k]
            continue
        try:
            total += _num(read_fits_cards(p), "EXPTIME", "EXPOSURE", "EXP_TIME")
        except Exception:
            pass
    return round(total, 3)


def save_stack_result(proj, frames, outputs=None, extra=None):
    """一键处理成功后写入堆栈结果；返回写入路径，失败返回 ""。

    先写 .tmp 再 os.replace：写到一半崩溃也不会留下半个坏 JSON。
    """
    path = stack_result_path(proj)
    if not path:
        return ""
    frames = [str(f) for f in (frames or []) if f]
    data = {
        "version": STACK_RESULT_VERSION,
        "project_id": str((proj or {}).get("id") or ""),
        "finished": time.strftime("%Y-%m-%d %H:%M:%S"),
        "frame_count": len(frames),
        "stack_seconds": stack_integration_seconds(frames, proj),
        "frames": frames,
        "outputs": [str(o) for o in (outputs or []) if o],
    }
    if isinstance(extra, dict):
        data.update(extra)
    try:
        d = os.path.dirname(path)
        if d:
            os.makedirs(d, exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
    except (OSError, TypeError, ValueError):
        return ""
    _STACK_RESULT_CACHE.pop(os.path.normcase(path), None)
    return path


def merge_stack_result(proj, frames, outputs=None, extra=None):
    """把本次的堆栈结果**并入**已有的堆栈结果文件（v3.0.62）。

    用于「按帧组分别堆栈」：每组堆完各调一次，帧清单取并集、输出取并集，
    这样库首页的「已堆栈 / 堆栈累计时间」反映的是**全部组**，而不是最后一组。

    ⚠️ **时长是累加的**（v3.1.46）。v3.0.62 ～ v3.1.45 一直是「拿合并后的全部帧
    重算一遍」，而重算时素材一旦被搬走 / 删掉，那些帧的曝光查不到就按 0 计 ——
    于是累计时间**越堆越少**（NGC 1499 马赛克：素材 143.7h，显示成 86.3h，记录里
    有 3658 帧的路径早已不存在）。现在只把**本次新增**的帧算出来，加在旧值上，
    历史累计不再受素材变动影响；同一批帧重复并入不会重复计时。

    首组（没有旧文件 / 旧文件没写时长）时等价于 `save_stack_result`。失败返回 ""。
    """
    path = stack_result_path(proj)
    if not path:
        return ""
    old, old_frames, old_outs = {}, [], []
    try:
        if os.path.isfile(path):
            with open(path, "r", encoding="utf-8") as f:
                got = json.load(f)
            if isinstance(got, dict):
                old = got
                old_frames = [str(x) for x in (got.get("frames") or []) if x]
                old_outs = [str(x) for x in (got.get("outputs") or []) if x]
    except (OSError, TypeError, ValueError):
        old, old_frames, old_outs = {}, [], []
    # 并集（保持出现顺序）：老帧在前，本次新帧追加
    merged_frames = list(old_frames)
    seen = {os.path.normcase(p) for p in merged_frames}
    new_only = []
    for f in (frames or []):
        f = str(f)
        if f and os.path.normcase(f) not in seen:
            merged_frames.append(f)
            seen.add(os.path.normcase(f))
            new_only.append(f)
    merged_outs = list(old_outs)
    for o in (outputs or []):
        o = str(o)
        if o and o not in merged_outs:
            merged_outs.append(o)
    # 旧记录里没按时长（更老的写法）→ 交给 save_stack_result 全量重算
    if "stack_seconds" in old:
        try:
            base = float(old.get("stack_seconds") or 0.0)
        except (TypeError, ValueError):
            base = 0.0
        extra = dict(extra or {})
        extra["stack_seconds"] = round(base + stack_integration_seconds(new_only, proj), 3)
    return save_stack_result(proj, merged_frames, merged_outs, extra or None)


# v3.1.61：这个函数每调一次就要开一次文件（读 NAXIS1/2）。它是「按坐标重新
# 分组」前两级的必经之路，7898 帧的项目因此多花几十秒（用户实测：点「重新分组」
# 后程序卡住）。加一层进程内记忆后，同一路径只读一次头。
_SIZE_KEY_CACHE = {}
_SIZE_KEY_CACHE_MAX = 60000


def _size_filter_key(path, filter_hint=""):
    """取一帧的「尺寸 + 滤镜」分组键 → `(宽, 高, 滤镜)`。

    ⚠️ **只做「一层半」的粗键**：它只覆盖三级规则里的前两级（尺寸、滤镜），
    第三级「位移」需要坐标，由 `group_frames()` 负责往下切。

    尺寸读 `NAXIS1/NAXIS2`；滤镜优先用**调用方已经判好的**（帧 dict 里的
    `filter` 字段，来自扫描），没给才现读头卡。读不到尺寸返回 0 —— 那种帧
    会自己落进一个 `(0,0,滤镜)` 桶，不影响其它帧的分组。

    别处不必直接调用它，用 `group_key_of()` / `group_key_of_frame()` /
    `group_frames()` —— 后两个会优先用帧记录里存下的画幅，压根不读盘。
    """
    ck = (os.path.normcase(os.path.abspath(str(path or ""))),
          str(filter_hint or "").strip())
    hit = _SIZE_KEY_CACHE.get(ck)
    if hit is not None:
        return hit
    w = h = 0
    cards = None
    wh = cached_size(path)               # v3.1.61：别人已经读过就直接用
    if wh is not None:
        w, h = wh
    else:
        try:
            cards = read_fits_cards(path)
            w, h = size_from_cards(cards)
        except Exception:
            w, h = 0, 0
        remember_size(path, w, h)
    filt = str(filter_hint or "").strip()
    if not filt:
        try:
            if cards is None:
                cards = read_fits_cards(path)
            filt = _detect_filter(cards, os.path.basename(path))
        except Exception:
            filt = ""
    out = (w, h, filt)
    if len(_SIZE_KEY_CACHE) >= _SIZE_KEY_CACHE_MAX:
        _SIZE_KEY_CACHE.clear()
    _SIZE_KEY_CACHE[ck] = out
    return out


def clear_size_key_cache():
    """清空画幅记忆（重扫素材 / 换了素材目录时调）。"""
    _SIZE_KEY_CACHE.clear()
def load_stack_result(proj):
    """读堆栈结果（带 mtime 缓存，翻页时不重复读盘）；无 / 损坏返回 {}。"""
    path = stack_result_path(proj)
    if not path or not os.path.isfile(path):
        return {}
    key = os.path.normcase(path)
    try:
        mt = os.path.getmtime(path)
    except OSError:
        return {}
    hit = _STACK_RESULT_CACHE.get(key)
    if hit and hit[0] == mt:
        return hit[1]
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    _STACK_RESULT_CACHE[key] = (mt, data)
    return data


def live_stack_outputs(proj, result=None):
    """堆栈记录里的成品中**当前真实存在**的那些 → (存活路径列表, 缺失数)。

    v3.0.71：修「界面显示已堆栈、文件夹里一个成品都没有」。`stack_result.json`
    是**累计快照** —— `merge_stack_result` 取并集，后来的运行不会清掉旧路径；
    用户一旦把成品挪走 / 删掉（或成品当时压根没写成功），记录里那些路径就成了
    幽灵，界面照样报「已堆栈」（IC 4996 事故）。这里逐条核实文件是否真的在，
    由调用方（库首页信息行）据此显示，**不再让记录单方面说了算**。

    不去改 `load_stack_result()` 的返回值：那里被复用逻辑（`_build_reg_hint` /
    `new_material_frames`）与既有自检**按原样**依赖，过滤输出会连带改语义。

    记录里**没有 outputs 字段**（老版本写的）时返回 ([], 0)，由调用方按老口径
    显示 —— 不能因为老记录没这个字段就一律报「未堆栈」。
    """
    res = result if result is not None else load_stack_result(proj)
    outs = [str(x) for x in ((res or {}).get("outputs") or []) if x]
    if not outs:
        return [], 0
    alive, miss = [], 0
    for o in outs:
        try:
            if os.path.isfile(o):
                alive.append(o)
            else:
                miss += 1
        except OSError:
            miss += 1
    return alive, miss


def new_material_frames(proj, result=None):
    """当前帧组里「上次堆栈之后新加入」的亮帧路径列表（用于「有新素材」提示）。

    判据：帧组扫描清单里有、但上次堆栈结果里没有的亮帧。
    没堆栈过（无结果文件）或帧组没扫过（无逐帧清单）时返回 []——无从对比就不提示，
    避免新项目一进来就挂个莫名的红点。
    """
    res = result if result is not None else load_stack_result(proj)
    done = {_frame_key(p) for p in (res.get("frames") or [])}
    if not done:
        return []
    out = []
    for s in (proj or {}).get("sessions", []) or []:
        if not isinstance(s, dict) or s.get("kind") != "light":
            continue
        for f in s.get("frames") or []:
            if not isinstance(f, dict) or not f.get("path"):
                continue
            if _frame_key(f["path"]) not in done:
                out.append(str(f["path"]))
    return out
