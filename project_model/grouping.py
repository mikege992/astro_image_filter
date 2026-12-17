# -*- coding: utf-8 -*-
"""project_model.grouping —— 尺寸剔除、坐标位移分组、三级分组与拆分。

（自原单文件 `project_model.py` 拆分而来；对外接口由包 `__init__` 统一再导出。）
"""
from i18n import t  # i18n
import csv
import json
import math
import os
import re
import shutil
import time

from .frames import (pointing_from_cards, read_fits_cards,
                     remember_size, size_from_cards)
from .paths import (SETTINGS_ISOLATED_SIZE_MAX_N, load_settings,
                    process_dir_of, save_settings)
from .stackresult import _frame_key, _size_filter_key

DEFAULT_HALF_FOV_DEG = 1.0        # 取不到 FOCALLEN/XPIXSZ 时的半视场兜底（度）

# --------------------------------------------------------------------------- #
# 孤立尺寸剔除（v3.0.106）：把「加工过的中间产物」挡在分组之外
# --------------------------------------------------------------------------- #
# 为什么要这条：叠加时如果混进 Siril / PixInsight 等外部软件留下的中间文件，
# 画布会取并集、边缘覆盖不足 → 成品边上出现黑条。
#
# 实测（J:/seestar/NGC7000  MOSCI）：Siril 对每帧做「旋转对齐 → 裁外接矩形」，
# 于是产出 6 个 `r_L_0000N.fit`，尺寸各异且**离原始尺寸可远可近**——
#   2277×3904 / 2161×3839（旋转后外接矩形变大）
#   1207×2103 / 1183×2090 / 1216×2108 / 1172×2083（裁掉黑边后变小）
# 所以「尺寸≈主尺寸」这种几何判据不成立（能差 5%~12%）。
#
# 可靠判据是**出现次数**：原始素材总是成批的（同尺寸几十上百帧），
# 而加工产物是逐帧单出的 —— 同尺寸在整批里只出现 1 次。
DEFAULT_ISOLATED_SIZE_MAX_N = 1       # 默认 1：同尺寸出现 ≤1 次即视为孤立
ISOLATED_SIZE_MAX_N_MIN = 1           # 可选范围下限
ISOLATED_SIZE_MAX_N_MAX = 3           # 可选范围上限


def normalize_isolated_size_max_n(v):
    """把用户填的「孤立尺寸出现次数上限」夹到合法区间 → int。

    非法 / 空 / ≤0 → 返回默认 1。全局唯一出口，别处不许自己解析。
    """
    try:
        n = int(float(str(v).strip()))
    except (TypeError, ValueError):
        return DEFAULT_ISOLATED_SIZE_MAX_N
    if n <= 0:
        return DEFAULT_ISOLATED_SIZE_MAX_N
    return max(ISOLATED_SIZE_MAX_N_MIN, min(ISOLATED_SIZE_MAX_N_MAX, n))


def isolated_size_max_n():
    """取全局「孤立尺寸出现次数上限」→ int（默认 1）。

    落 `config_dir()/settings.json` 的 `stack` 段（键 `isolated_size_max_n`），
    未设置 / 读坏一律回默认 —— 这是该配置项**唯一**的读取入口。
    """
    st = load_settings().get("stack")
    raw = st.get(SETTINGS_ISOLATED_SIZE_MAX_N) if isinstance(st, dict) else None
    return normalize_isolated_size_max_n(raw)


def set_isolated_size_max_n(value):
    """写全局「孤立尺寸出现次数上限」。value 传 None 表示删掉该项、回默认。"""
    data = load_settings()
    st = data.get("stack")
    if not isinstance(st, dict):
        st = {}
    if value is None:
        st.pop(SETTINGS_ISOLATED_SIZE_MAX_N, None)
    else:
        st[SETTINGS_ISOLATED_SIZE_MAX_N] = normalize_isolated_size_max_n(value)
    if st:
        data["stack"] = st
    else:
        data.pop("stack", None)
    return save_settings(data)


def filter_isolated_size(items, max_n=None):
    """从 `[(宽, 高, 任意载荷), ...]` 里剔掉「孤立的加工产物」→ 新列表。

    参数：
        items : 可迭代，每项是 `(宽, 高, payload)`；宽/高为 0 的项原样保留
                （读不到尺寸就不敢乱删）。
        max_n : 允许的「同尺寸出现次数」上限；None → 取全局配置
                （`isolated_size_max_n()`，默认 1）。

    规则：某个画幅尺寸在整批里出现次数 **≤ max_n** → 视为孤立（逐帧单出的
    加工产物），整档剔掉；出现次数 ≥ max_n+1 的（真正成批的原始素材）全留。
    用户口径：单帧真素材不额外保护。

    返回：保留下来的 `(宽, 高, payload)` 列表。
    """
    rows = list(items)
    if max_n is None:
        max_n = isolated_size_max_n()
    lim = normalize_isolated_size_max_n(max_n)

    counts = {}
    for w, h, _ in rows:
        if w > 0 and h > 0:
            counts[(w, h)] = counts.get((w, h), 0) + 1

    return [(w, h, payload) for w, h, payload in rows
            if w <= 0 or h <= 0 or counts[(w, h)] > lim]


# 天区分组门槛（v3.0.65）：偏移量超过「视场 × 该百分比」就算换了片天区。
# 默认 50% = 取半视场（v3.0.61 起的口径，保持兼容）；可按项目在详情页调整。
# 用户场景：实际拍摄时移动范围不一定是半视场，可能只挪 30% 就该分开，
# 也可能是马赛克重叠、挪 70% 才算换片 —— 所以做成每项目可调的参数。
DEFAULT_POINTING_TOL_PCT = 50.0
POINTING_TOL_MIN = 1.0     # v3.0.95：5 → 1（用户口径「范围改为 1~100%」）
POINTING_TOL_MAX = 100.0

# 门槛建议的「扫门槛」参数（v3.1.35，算法见 `suggest_pointing_tol_range`）
SUGGEST_STEP_PCT = 0.5       # 扫描步长（%）：够分辨「8~11%」这种量级的稳定段
SUGGEST_STEP_BIG_PCT = 1.0   # 帧数超过 SUGGEST_BIG_N 时放宽到 1.0，把耗时压在几秒内
SUGGEST_BIG_N = 8000         # 6109 帧实测 20ms/档 → 199 档约 4s
SUGGEST_MIN_SPAN_PCT = 1.0   # 只认宽度 ≥ 它的稳定段 —— 更窄的是噪声，不是「一段都行」
# v3.1.35：组内公共覆盖下限 —— 「一组里所有帧共同覆盖的面积 / 单帧面积」不能低于它。
# 低了就说明这一组里塞进了两片天区（成品会出现边界笔直的大块背景不均）。实测
# 1499 马赛克：8~11% 档 90%、25% 档 72%、62% 档只剩 22%。取 0.40 是「还能用」的
# 底线，再低不如拆开堆。**别拿它当精度指标**，它只负责挡掉明显粘住的档位。
SUGGEST_COV_MIN_INSIDE = 0.40
# v3.1.72：「拆成两层」的**绝对**上限 —— 两片之间共同覆盖 ≥ 它的，一律判为
# 「同一个位置被一刀切成上下两层」，这一段不合格。为什么单靠「组间最多 < 组内
# 最少」不够：IC 1396 那 4 帧（RA 记成整数 324.0，其余 46 帧记 324.18333）与主片
# 重叠 95.6%、片内最松 97.0%，只差 1.45pp 就放行了 → 建议 2.5~4%（3 片），把同一片
# 天区拆成两张几乎完全重合的成品。0.92 的来源（全库 22 个项目实测，片间最密处）：
#   · 真·马赛克相邻面板：NGC 6960 72.7%、蝴蝶星云 81.5%、NGC 1499 88.6%、
#     IC 1318B 89.1% —— 都在这条线以下，照旧分开；
#   · 假·拆成两层：IC 1396 95.6%、SH2-103 94.7% —— 都在线以上，挡掉。
#   0.92 距上下两组各留 3.4 / 3.6pp，比 0.90（离 1499 只剩 1.4pp）稳。
# ⚠️ 旧条件「cov_out < cov_in」在 1499 上只差 0.5pp（88.6 vs 89.1）就通过 ——
# 它几乎没有防线作用，别指望它单独挡拆碎。
SUGGEST_COV_MAX_OUT = 0.92
# v3.1.73：建议算法的**版本戳** —— 改了 `suggest_pointing_tol_range` 的挑选规则就
# **必须 +1**（同 `GROUP_ALGO` 的道理）。界面用它判断项目里存着的建议值是不是老算法
# 算的：是 → 后台悄悄重算一次，用户重扫 / 重开就能看到新建议。
# 为什么要有它：建议值是落盘的、只在首扫或素材有增减时才算，否则用户会遇到
# 「算法改了、素材没变 → 重扫一次建议还是老数字」（2026-10-22 用户实测报的情况）。
# 2026-10-23.v1：聚簇判据由「X / Y 各判一次」改为「中心点直线距离 < 短边×门槛%」
# （`cluster_by_pointing`），建议区间随之变化 —— 老建议值一律重算。
SUGGEST_ALGO = "2026-10-23.v1"


def normalize_pointing_tol(v):
    """把用户填的天区门槛百分比夹到合法区间 → float。

    非法 / 空 → 返回默认 50.0（视为「取半视场」，与旧行为一致）。
    """
    try:
        f = float(str(v).strip().rstrip("%"))
    except (TypeError, ValueError):
        return DEFAULT_POINTING_TOL_PCT
    if f <= 0:
        return DEFAULT_POINTING_TOL_PCT
    return max(POINTING_TOL_MIN, min(POINTING_TOL_MAX, f))


def pointing_tol_of(proj):
    """取某个项目的天区门槛 → (half_x_ratio, half_y_ratio)。

    返回值是**视场的比例**（0.5 = 短边视场的一半）——直接喂给 `cluster_by_pointing`
    的 hx / hy 即可；v3.1.83 起那里只取 `min(hx, hy)` 当半径（短边 × 门槛%）。
    """
    pct = normalize_pointing_tol((proj or {}).get("pointing_tol_pct")
                                 if isinstance(proj, dict) else None)
    r = pct / 100.0
    return r, r


# --------------------------------------------------------------------------- #
# 素材增减比对 / 门槛改动判断（v3.1.3）——「扫描」与「重新分组」两个按钮的判据
# --------------------------------------------------------------------------- #
def session_key(s):
    """分组的**身份键**（v3.1.179）—— 用来把「本轮扫描新增了几帧」挂到组上。

    为什么不能用下标：`renumber_sessions()` 会按天区位置重排组号，手动合并 / 拆分
    也会改下标 —— 用下标存「组3 新增 120 帧」，重排之后就挂到别的组头上了。

    用「目录 + 日期 + 类型」：这三样在重排序里不变；一旦用户合并 / 拆分，
    键就对不上，旧标记自然失效（这也正是我们要的语义）。

    Args:
        s: 一个分组 dict（`proj["sessions"]` 的元素）。

    Returns:
        str：稳定可比较的键；非 dict 时返回空串。
    """
    if not isinstance(s, dict):
        return ""
    return "|".join((str(s.get("dir") or ""), str(s.get("date") or ""),
                     str(s.get("kind") or "")))


def manual_screened_at(proj, s):
    """这一组**上次手动筛选的时间**（v3.1.201）→ 字符串；没有就 `""`。

    为什么记时间而不是布尔：堆栈时要把它抄进台账（`screened_at`），之后拿"项目里
    现在的时间"和台账里的比 —— 不同就说明**这组又被手动筛过、但还没重堆**，
    该判成「有变化」。布尔做不到这一点（改两次都是 True，看不出新的那次）。

    键仍用 `session_key`（目录|日期|类型）：合并 / 拆分之后键对不上，旧标记自动
    失效 —— 语义正确，那确实是一个没手动筛过的新组。
    """
    if not isinstance(proj, dict):
        return ""
    book = proj.get("manual_screened") or {}
    if not isinstance(book, dict):
        return ""
    return str(book.get(session_key(s)) or "")


def mark_manual_screened(proj, paths, when=""):
    """把「这一组被手动筛过」记进项目（v3.1.201）→ 记下的组键；找不到组 → `""`。

    用户口径（2026-12-02）：**只有人真的改过结论才算**（双击切 OK/BAD、删帧），
    只是进筛选页点了一遍开始不算 —— 所以调用方（筛选页）只在脏标记为真时调它。

    组的定位按**帧集合覆盖最多**的那一组算：筛选页手里只有一批路径，组号会因
    `renumber_sessions()` 重排而不可靠。一组手动筛选本来就只装一组素材，覆盖率
    最高的就是它。

    Args:
        proj : 归属项目 dict（原地改 `proj["manual_screened"]`）。
        paths: 这批参与筛选的帧路径。
        when : 时间串（空 → 取当前时间）。只用于和台账里的值比对。

    Returns:
        str：`session_key(group)`；没有命中任何组 / 项目不是 dict → `""`。
    """
    if not isinstance(proj, dict):
        return ""
    keys = {_frame_key(p) for p in (paths or []) if p}
    if not keys:
        return ""
    best, best_hit = None, 0
    for s in (proj.get("sessions") or []):
        if not isinstance(s, dict):
            continue
        fk = {_frame_key(f.get("path") if isinstance(f, dict) else f)
              for f in (s.get("frames") or [])}
        hit = len(keys & fk)
        if hit > best_hit:
            best, best_hit = s, hit
    if best is None:
        return ""
    k = session_key(best)
    if not k:
        return ""
    book = proj.get("manual_screened")
    if not isinstance(book, dict):
        book = {}
        proj["manual_screened"] = book
    book[k] = str(when or time.strftime("%Y-%m-%d %H:%M:%S"))
    return k


def read_align_offsets(proc_dir):
    """读「上次对齐结果」里的每帧真实位移（v3.1.208 起，v3.1.210 挪到数据层）。

    为什么要它：帧头 RA/DEC 对 Seestar 这类设备是**计划指向**——同一批素材几十帧
    的坐标几乎一模一样（SH2-273 实测：帧头横向跨度 40px，实际偏移 737px）。
    对齐结果（`reg_data.csv`）里的 `dx/dy` 才是逐帧真实位移，漂移图与自动剔除
    都以它为准。

    Args:
        proc_dir: 过程文件目录（`process_dir_of(proj)`）。

    Returns:
        dict | None：`{"ref": 参考帧文件名, "W": 宽, "H": 高,
        "frames": {文件名: (dx, dy)}}`；文件不在 / 读不出 → None。
    """
    path = os.path.join(proc_dir, "reg_data.csv") if proc_dir else ""
    if not path or not os.path.isfile(path):
        return None
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            lines = f.readlines()
    except OSError:
        return None
    if len(lines) < 2:
        return None
    meta = {}
    head = lines[0].strip()
    if head.startswith("#") and "=" in head:
        try:
            meta = json.loads(head.split("=", 1)[1].strip()) or {}
        except (ValueError, TypeError):
            meta = {}
    if not isinstance(meta, dict):
        meta = {}
    frames = {}
    try:
        for row in csv.DictReader(lines[1:]):
            if str(row.get(t("状态")) or "").strip().upper() != "OK":
                continue
            name = os.path.basename(str(row.get(t("文件")) or "").strip())
            if not name:
                continue
            try:
                frames[name] = (float(row.get("dx") or 0.0),
                                float(row.get("dy") or 0.0))
            except (TypeError, ValueError):
                continue
    except Exception:
        return None
    if not frames:
        return None
    try:
        W = int(float(meta.get("W") or 0))
        H = int(float(meta.get("H") or 0))
    except (TypeError, ValueError):
        W = H = 0
    return {"ref": os.path.basename(str(meta.get("ref") or "")),
            "W": W, "H": H, "frames": frames}


def pick_outlier_frames(proj, frames, pct=20.0, max_frac=0.05, min_frames=20):
    """挑出「跳过它画幅能明显变大」的帧（v3.1.210）→ `(保留列表, 被跳过的[(路径,dx,dy)])`。

    用户 2026-12-07：「一键自动堆栈的时候，不能因为漂移过大导致画幅太小」。
    最小化画幅要求**每一帧都覆盖**，所以一帧偏 370px 就能把宽度砍掉三分之一。
    判据不按「偏了多少像素」——不同焦距差太远；按**边际收益**：跳过这一帧后，
    交集外接矩形面积能多出 `pct`% 才跳，否则停。

    SH2-273 实测（792 帧）：跳第 1 帧 +18%、第 3 帧 +35%、第 4 帧只 +0.2%
    → 默认门槛 20% 会跳前 3 帧、停在第 4 帧。正常项目两端只差几十像素，增益
    <1% → 一帧都不跳，行为与以前逐像素相同。

    ⚠️ 只用于「本次堆栈跳过」：原始帧不删、分组不动、台账里记的仍是全量帧
       （下次判「有没有变化」不受影响）。没有对齐数据的项目直接原样返回。

    Args:
        proj: 项目 dict（用来找过程目录）。
        frames: 本次准备堆的帧路径列表（已按筛选结果过滤过）。
        pct: 增益门槛（百分比，默认 20；0 或负 → 关闭）。
        max_frac: 最多跳过总帧数的这个比例（默认 5%），防止把项目剔空。
        min_frames: 帧数少于这个值不做判断（样本太少，「极端」没有意义）。

    Returns:
        tuple：`(keep, dropped)`；`keep` 顺序与入参一致，`dropped` 里的项是
        `(路径, dx, dy)`，供日志说明跳过的是哪几帧、偏了多少。
    """
    paths = [str(p) for p in (frames or []) if p]
    n = len(paths)
    try:
        pct = float(pct)
    except (TypeError, ValueError):
        pct = 20.0
    if pct <= 0 or n < min_frames:
        return paths, []
    amap = read_align_offsets(process_dir_of(proj))
    if not amap:
        return paths, []
    W, H = int(amap.get("W") or 0), int(amap.get("H") or 0)
    if W <= 0 or H <= 0:
        return paths, []
    book = amap.get("frames") or {}
    pts = []
    for p in paths:
        d = book.get(os.path.basename(p))
        if d is not None:
            pts.append((p, float(d[0]), float(d[1])))
    if len(pts) < min_frames:
        return paths, []
    xs = [q[1] for q in pts]
    ys = [q[2] for q in pts]
    cx = sum(xs) / len(xs)
    cy = sum(ys) / len(ys)

    def _area(ss, tt):
        return max(1, W - (max(ss) - min(ss))) * max(1, H - (max(tt) - min(tt)))

    cur = _area(xs, ys)
    # 先找「离群候选」：到中心的距离超过中位数的 5 倍，且超过短边视场的 2%。
    # ⚠️ 不能逐帧试剔除：SH2-273 那两帧是 -371 和 -370，几乎重合，剔掉其中一个
    #    另一帧还顶着边界，单帧收益只有 0.1% → 逐帧判据会在第 2 帧就停住，只跳到
    #    1 帧。必须**整簇**一起算收益。
    ds = [math.hypot(q[1] - cx, q[2] - cy) for q in pts]
    med = sorted(ds)[len(ds) // 2]
    thr = max(med * 5.0, min(W, H) * 0.02)
    cand = [i for i, d in enumerate(ds) if d > thr]
    if not cand:
        return paths, []
    limit = max(1, int(n * max_frac))
    if len(cand) > limit:
        cand = sorted(cand, key=lambda i: -ds[i])[:limit]
    drop_idx = set(cand)
    rest = [q for i, q in enumerate(pts) if i not in drop_idx]
    if len(rest) < max(4, int(n * 0.5)):
        return paths, []
    a2 = _area([q[1] for q in rest], [q[2] for q in rest])
    if a2 < cur * (1.0 + pct / 100.0):
        return paths, []           # 剔了也不够划算：宁可不剔，别毁掉正常项目
    dropped = [pts[i] for i in cand]
    drop_set = {q[0] for q in dropped}
    return [p for p in paths if p not in drop_set], dropped


def scan_manifest(sessions):
    """从扫描结果里取「原始素材清单」→ 排序后的帧路径列表。

    ⚠️ 用户口径（2026-10-09）：**要按完整路径严格比对每一帧**，
    不能只比数量（A 删 5 帧 B 加 5 帧，数量一样但其实换了素材），
    也不能只比文件名（不同子文件夹里的同名文件是两帧）。

    入参是 `scan_frames()` 的产物（已经筛掉了成品与孤立尺寸中间文件），
    所以这里存下来的清单天然就是「筛完之后」的。
    """
    out = set()
    for s in (sessions or []):
        if not isinstance(s, dict):
            continue
        for f in (s.get("frames") or []):
            p = (f or {}).get("path") if isinstance(f, dict) else f
            if p:
                out.add(_frame_key(p))
    return sorted(out)


def compare_manifest(old, new):
    """比对新旧素材清单 → `(delta, added, removed)`（v3.1.3）。

    `delta` = `"same"` / `"add"` / `"del"` / `"mix"`（同时有增有减）；
    `added` / `removed` 是**路径键列表**，供界面报「增减了多少帧」。
    用 `_frame_key`（normcase + abspath）比对，大小写与分隔符差异不算变化。
    """
    o = set(old or [])
    n = set(new or [])
    added = sorted(n - o)
    removed = sorted(o - n)
    if not added and not removed:
        return "same", [], []
    if added and removed:
        return "mix", added, removed
    return ("add", added, []) if added else ("del", [], removed)


def manifest_delta(sessions_old, sessions_new, old_manifest=None):
    """便捷出口：拿「上次清单」和「新扫描结果」比一下（v3.1.3）。

    `old_manifest` 为 None / 空 → 视为**首次扫描**（返回 `("first", 全部, [])`）。
    """
    old = list(old_manifest or [])
    new = scan_manifest(sessions_new)
    if not old:
        return "first", new, []
    return compare_manifest(old, new)


def group_tol_pct_of(proj):
    """取「上次算分组时实际用的门槛值」→ float（v3.1.4）。

    没记过（老项目 / 首次）→ 回 `pointing_tol_pct`，再兜默认值 —— 这样首次
    不会误判成「用户改过门槛」。
    """
    if not isinstance(proj, dict):
        return DEFAULT_POINTING_TOL_PCT
    raw = proj.get("group_tol_pct")
    if raw in (None, "", 0, 0.0):
        return normalize_pointing_tol(proj.get("pointing_tol_pct"))
    return normalize_pointing_tol(raw)


def tol_changed(proj, cur_pct):
    """当前门槛框的值与「上次算分组用的值」不同 → True（v3.1.4）。

    用户口径（2026-10-09）：只有这个数值**有改动**才会有新的划分方式。
    容差 1e-6，避免 `50` 与 `50.0` 这种表示差异被当成改动。
    """
    try:
        a = normalize_pointing_tol(cur_pct)
        b = group_tol_pct_of(proj)
        return abs(a - b) > 1e-6
    except Exception:
        return False


# --------------------------------------------------------------------------- #
# 坐标记忆（v3.1.61）
#
# 用户 2026-10-18：「如果原帧数量很多，按下重新分组按钮之后，程序会卡住」。
# 实测（NGC 1499 马赛克，7898 帧，J: 盘）：
#   · 逐帧重读帧头 ≈ 78 秒 —— 全部发生在界面线程上，整段卡死；
#   · 坐标已经在手时聚簇只要 0.04 秒。
# 所以「慢」跟算法无关，纯粹是把每一帧的头**又读了一遍**。两道闸：
#   ① 扫描时顺手把坐标存进帧记录（`frames.scan_frames`），之后不再读盘；
#   ② 这里再挂一层进程内记忆 —— 老项目 / 漂移图读过的帧都不会重复读。
# 记忆只按路径做键、**不查 mtime**：素材是只读原始帧，同一路径内容不会变；
# 真要重读（换素材、重扫）时由 `clear_pointing_cache()` 一把清掉。
# --------------------------------------------------------------------------- #
_PT_CACHE = {}                 # 规范化路径 → (ra, dec, fov_x, fov_y)
_PT_CACHE_MAX = 60000


def _pt_key(path):
    try:
        return os.path.normcase(os.path.abspath(str(path)))
    except Exception:
        return str(path)


def cache_pointing(path, ra, dec, fx=0.0, fy=0.0):
    """把**已经读到手的**坐标登记进记忆（漂移图 / 扫描读完顺手登记）。

    只登记读成功的；坐标为空一律忽略（读不到的不占位，下次该重读还重读）。
    """
    if not path or ra is None or dec is None:
        return
    try:
        v = (float(ra), float(dec), float(fx or 0.0), float(fy or 0.0))
    except (TypeError, ValueError):
        return
    if len(_PT_CACHE) >= _PT_CACHE_MAX:
        _PT_CACHE.clear()
    _PT_CACHE[_pt_key(path)] = v


def clear_pointing_cache():
    """清空坐标记忆（重扫素材 / 换了素材目录时调）。"""
    _PT_CACHE.clear()


def frame_pointing(path):
    """读一帧的指向 → (ra_deg, dec_deg, fov_x, fov_y)；读不到返回 (None, None, 0, 0)。

    RA/DEC 是帧头的**图像中心坐标**（实测 ZWO Seestar 会给）。部分设备的
    RA/DEC 只有赤经赤纬、没有画幅信息，此时视场返回 0（交给调用方兜底）。

    v3.1.61：命中进程内记忆就直接返回，不碰硬盘（见上面那段说明）。
    """
    k = _pt_key(path)
    hit = _PT_CACHE.get(k)
    if hit is not None:
        return hit
    try:
        cards = read_fits_cards(path)
    except Exception:
        return None, None, 0.0, 0.0
    out = pointing_from_cards(cards)
    # v3.1.61：顺手把画幅也登记下来 —— 同一次读盘喂饱「坐标」与「分组前两级」，
    # 别再各自开一遍文件（老项目第一次重算时这两件事是连着发生的）。
    try:
        remember_size(path, *size_from_cards(cards))
    except Exception:
        pass
    if out[0] is not None:
        cache_pointing(path, out[0], out[1], out[2], out[3])
    return out


def pointing_of_frame(f):
    """帧 dict → (ra, dec, fov_x, fov_y)：**优先用扫描时存下的坐标**，缺了才读盘。

    v3.1.61：所有「按坐标分组」的入口都改走这里，于是「重新分组」不再
    逐帧开文件（用户实测卡死的那 78 秒就花在这上面）。
    也接受「只是一个路径字符串」的老调用形式。
    """
    if isinstance(f, dict):
        ra, dec = f.get("ra"), f.get("dec")
        if ra is not None and dec is not None:
            try:
                return (float(ra), float(dec),
                        float(f.get("fov_x") or 0.0),
                        float(f.get("fov_y") or 0.0))
            except (TypeError, ValueError):
                pass
        p = f.get("path")
    else:
        p = f
    if not p:
        return None, None, 0.0, 0.0
    try:
        return frame_pointing(p)
    except Exception:
        return None, None, 0.0, 0.0


def _ang_sep_deg(ra1, dec1, ra2, dec2):
    """两天球坐标的角距离（度）——用球面余弦定律，避免小角度下平面的误判。"""
    r1, d1, r2, d2 = map(math.radians, (ra1, dec1, ra2, dec2))
    c = (math.sin(d1) * math.sin(d2)
         + math.cos(d1) * math.cos(d2) * math.cos(r1 - r2))
    return math.degrees(math.acos(max(-1.0, min(1.0, c))))


def _ang_offsets_deg(ra1, dec1, ra2, dec2):
    """两坐标的相对偏移 (dRA·cosδ, dDEC)（度）——近似画幅的 X / Y 分量。

    用户口径「X 或 Y 任一方向超过半视场」需要一个方向分解的位移量。
    在赤道坐标系里，赤经方向的实际弧长要乘 cosδ。
    """
    dra = _ang_sep_signed(ra1, ra2) * math.cos(math.radians((dec1 + dec2) / 2.0))
    return abs(dra), abs(dec1 - dec2)


def _ang_sep_signed(ra1, ra2):
    """赤经差（度），折算到 [-180, 180]，避免 359.9 与 0.1 之间被算成 359.8。"""
    d = (ra1 - ra2 + 180.0) % 360.0 - 180.0
    return d


def cluster_by_pointing(points, half_fov_x, half_fov_y=None):
    """按指向把帧聚簇（v3.0.61 引入；v3.1.34 改完整链接；**v3.1.83 改圆形判据**）。

    points: [(ra, dec, path), ...]
    判据（v3.1.83）：**组内任意两帧的中心直线距离 < 半径**。
      半径 ＝ `min(half_fov_x, half_fov_y)` ＝ **短边视场 × 门槛%**
      （传进来的两个参数本来就是「视场 × 门槛%」，故取小的那个当半径）。
      距离按 (ΔRA·cosδ, ΔDec) 算 —— 与详情页漂移图同一口径。

    ⚠️ 为什么不再「X / Y 各判一次」（v3.1.82 及以前）：
      帧是长方形（Seestar S30 Pro 实测 2160×3840 → 视场 2.24°×3.99°），按像素宽高
      分别取半视场，50% 门槛等于「横向 1.12°、纵向 1.99°」——**同样的实际移动量，
      纵向被放宽了 1.78 倍**。NGC 7000 马赛克实测（log_20261023_065559）：g1 里有帧
      纵向位移 1.45°（< 1.99° 被判同组），把相邻马赛克面板并进一片，画布撑到
      2782×5441 px、边界呈台阶、背景灰亮。用户口径（2026-10-23）：「由于原始帧的
      长宽比，漂移百分比对纵横两个方向的移动判断不合理，应该改成中心点的直线移动
      距离」。取**短边**做半径，保证任何方向都不会把两张几乎不相交的帧判成一片。

    ⚠️ 完整链接的语义保留（v3.1.34 的理由仍然成立）：**v3.1.34 之前**是「与簇内任一
    成员够近即归入」的单链聚簇，顺着一串慢慢漂移的帧能把头尾差 1° 以上的两片串进
    同一簇（NGC 1499 实测成品白茫茫、边界笔直的大块背景不均）。本函数用「簇内
    包围盒对角线」近似「组内最大中心距」（≥ 真实最大距，偏保守），跨度只增不减，
    所以不会出现「慢漂移串成一长串」。

    实现复杂度 O(n × 组数)：跨度 < r 与「所有两两距离都 < r」在轴向上等价，赤经按
    cosδ 折算，两者只差 δ 的二阶项（相对误差 1e-5 量级）。

    返回 [[path, ...], ...]，按簇内帧数降序。
    """
    hx = max(0.02, float(half_fov_x or DEFAULT_HALF_FOV_DEG))
    hy = max(0.02, float(half_fov_y or hx))
    r_thr = min(hx, hy)        # ★ v3.1.83：单一半径 ＝ 短边视场 × 门槛%
    clusters = []       # 每簇: {"ra0": 参考赤经, "paths": [...],
                        #        "u_lo"/"u_hi": 相对 ra0 的赤经偏移范围,
                        #        "d_lo"/"d_hi": 赤纬范围}
    for ra, dec, path in points:
        if ra is None or dec is None:
            continue
        placed = False
        for c in clusters:
            u = _ang_sep_signed(ra, c["ra0"])
            u_lo = min(c["u_lo"], u)
            u_hi = max(c["u_hi"], u)
            d_lo = min(c["d_lo"], dec)
            d_hi = max(c["d_hi"], dec)
            # 加进去之后这一簇的「中心点最大跨度」（X 折算成弧长，Y 直接是度）
            span_x = (u_hi - u_lo) * math.cos(math.radians((d_lo + d_hi) / 2.0))
            span_y = d_hi - d_lo
            if math.hypot(span_x, span_y) < r_thr:
                c["paths"].append(path)
                c["u_lo"], c["u_hi"] = u_lo, u_hi
                c["d_lo"], c["d_hi"] = d_lo, d_hi
                placed = True
                break
        if not placed:
            # 跨度只增不减 → 被拒过一次的簇不必再看第二次，首配（first-fit）即稳定
            clusters.append({"ra0": ra, "paths": [path],
                             "u_lo": 0.0, "u_hi": 0.0,
                             "d_lo": dec, "d_hi": dec})
    clusters.sort(key=lambda c: -len(c["paths"]))
    return [c["paths"] for c in clusters]


def _cluster_drift(payloads, fx0=0.0, fy0=0.0):
    """一簇帧的 X / Y 漂移跨度、与「组内覆盖率」（v3.1.49）。

    口径与 `cluster_by_pointing` 完全一致（不然表格里的数会和分组判据对不上）：
    以簇内**第一帧**为基准取带符号赤经差（×cosδ 折成弧长）与赤纬差，
    跨度 = max − min。

    返回 dict：
      · span_x / span_y：X / Y 方向跨度（度）；
      · **span_r（v3.1.83）**：中心点最大跨度 ＝ √(span_x²+span_y²)，
        **这一片真正拿尺量的就是它**（判据见 `cluster_by_pointing`）；
      · fov_x / fov_y  ：该组的视场（度），取组内第一帧能算出的值，算不出用传入基准；
      · **fov_short（v3.1.83）**：min(fov_x, fov_y) —— 门槛按短边取；
      · drift_x_pct / drift_y_pct：跨度占视场宽 / 高的百分比（视场未知 → None）；
      · **drift_r_pct（v3.1.83）**：span_r 占**短边视场**的百分比 —— 它跟
        `pointing_tol_pct` 直接可比（小于门槛 = 同组），x/y 两列只作方向参考；
      · cover：组内所有帧**共同覆盖的面积 / 单帧面积**
        =（1−跨度x/视场宽）×（1−跨度y/视场高），夹到 0~1。
        它就是「按这个门槛分组后，这一片堆出来最保守能用的画幅」——
        1 表示组内帧完全重合，越小说明这组里帧散得越开（跨片时会算出负数，
        夹成 0，说明这一组里塞了不止一片天区）。
    """
    pts = []
    fx = fy = 0.0
    for p in (payloads or []):
        if not isinstance(p, (tuple, list)) or len(p) < 3:
            continue
        ra, dec = p[1], p[2]
        if ra is None or dec is None:
            continue
        try:
            pts.append((float(ra), float(dec)))
        except (TypeError, ValueError):
            continue
        if len(p) >= 6 and fx <= 0:
            try:
                fx, fy = float(p[4] or 0), float(p[5] or 0)
            except (TypeError, ValueError):
                fx = fy = 0.0
    out = {"span_x": 0.0, "span_y": 0.0, "span_r": 0.0,
           "fov_x": fx or fx0, "fov_y": fy or fy0,
           "fov_short": min(fx or fx0, fy or fy0),
           "drift_x_pct": None, "drift_y_pct": None, "drift_r_pct": None,
           "cover": None}
    if not pts:
        return out
    ra0 = pts[0][0]
    us = [_ang_sep_signed(ra, ra0) for ra, _d in pts]
    ds = [d for _r, d in pts]
    dec_mid = (min(ds) + max(ds)) / 2.0
    span_x = (max(us) - min(us)) * math.cos(math.radians(dec_mid))
    span_y = max(ds) - min(ds)
    out["span_x"], out["span_y"] = span_x, span_y
    out["span_r"] = math.hypot(span_x, span_y)
    fx, fy = out["fov_x"] or 0.0, out["fov_y"] or 0.0
    if fx > 0 and fy > 0:
        out["drift_x_pct"] = span_x / fx * 100.0
        out["drift_y_pct"] = span_y / fy * 100.0
        out["drift_r_pct"] = out["span_r"] / min(fx, fy) * 100.0
        cov = (1.0 - span_x / fx) * (1.0 - span_y / fy)
        out["cover"] = max(0.0, min(1.0, cov))
    return out


def detect_pointing_split(frames, tol_pct=None):
    """检测一批帧里是否混了多个分组 → 报告 dict（v3.0.61，v3.1.2 改跨组统一口径）。

    ⚠️ **v3.1.2 起的重大口径变更**：老版本只按坐标聚簇（不看尺寸/滤镜），
    而且调用方是**逐帧组各自检测**——于是「两个帧组分别用了不同画幅 / 不同滤镜」
    这种跨组问题完全看不见。现在改为：

      · 一次把**传进来的所有帧**汇总，调 `group_frames()` 统一入口
        （尺寸 → 滤镜 → 位移三级 + 剔孤立尺寸），与表格 / 一键执行同一口径；
      · `has_split` = 「三级分组后不止 1 组」**且**「不存在只有单组的退化情况」，
        即：桶数 ≥ 2，或桶数 = 1 但聚出 ≥ 2 簇；
      · `clusters` 里现在也带 `key`（分组键），文案可以说明「是因为尺寸不同 /
        滤镜不同 / 位置不同」分开的。

    frames: 帧 dict 列表（需含 path；用 session["frames"] 直接传即可）。
    tol_pct: 位移门槛（**短边视场**的百分比，默认 50 = 短边的一半；v3.1.83 起）。
    返回：
        {"has_split": bool,          # 是否检测到多组
         "n_clusters": int,
         "n_total": int,             # 能参与分组的帧数
         "n_no_coord": int,          # 读不到坐标的帧数
         "n_dropped": int,           # 被「孤立尺寸」剔掉的帧数
         "n_buckets": int,           # 前两级（尺寸/滤镜）不同的桶数
         "half_fov_x": float, "half_fov_y": float,   # 视场 × 门槛%（两轴，仅供显示）
         "radius_deg": float,        # ★ 真正用的半径 ＝ min(两者)（度）
         "tol_pct": float,
         "fov_source": "header"|"default",
         "split_reason": "size"|"filter"|"pointing"|"",  # 主要是哪一级分开的
         "clusters": [{"count":int, "ra":float, "dec":float, "paths":[...],
                       "key":(宽,高,滤镜), "size_text": "2160×3840 / LP"}],
         "max_offset_px": int}       # 最大方向偏移折算成视场百分比（给人看）
    """
    tol_pct = normalize_pointing_tol(tol_pct)
    rows = []
    no_coord = []
    fx = fy = 0.0
    for f in (frames or []):
        if not isinstance(f, dict):
            f = {"path": f}
        p = f.get("path")
        if not p:
            continue
        ra, dec, cfx, cfy = pointing_of_frame(f)
        if ra is None:
            no_coord.append(f)
            continue
        if cfx > 0 and fx <= 0:         # 拿第一帧能算出视场的作基准（仅供显示）
            fx, fy = cfx, cfy
        bk = group_key_of_frame(f)
        rows.append((bk[0], bk[1], (bk[2], ra, dec, p, cfx, cfy)))

    src = "header" if fx > 0 else "default"
    hx, hy = ((fx * (tol_pct / 100.0), fy * (tol_pct / 100.0)) if fx > 0
              else (DEFAULT_HALF_FOV_DEG, DEFAULT_HALF_FOV_DEG))
    r_deg = min(hx, hy)          # ★ v3.1.83：真正起作用的半径（短边 × 门槛%）
    if not rows:
        return {"has_split": False, "n_clusters": 0, "n_total": 0,
                "n_no_coord": len(no_coord), "n_dropped": 0, "n_buckets": 0,
                "half_fov_x": hx, "half_fov_y": hy, "radius_deg": r_deg,
                "tol_pct": tol_pct, "fov_source": src, "clusters": [],
                "split_reason": "", "max_offset_px": 0}

    gres = group_frames(rows, tol_pct=tol_pct)
    groups = gres.get("groups") or []
    n_buckets = gres.get("n_buckets", 0)
    n_dropped = len(gres.get("dropped") or [])
    no_coord_n = len(no_coord) + len(gres.get("no_coord") or [])

    # 最大方向偏移（以「视场宽度」为 100% 的百分比）—— v3.1.65 起**不再现算**：
    # 原来这里是「所有帧两两算一遍球面距离」求最大值，8000 帧＝约 3200 万次
    # `_ang_sep_signed`，实测白烧 18 秒，而这个字段**没有任何读取方**（只有归档的
    # 验证脚本看过它）。字段保留 0，需要时再按组内包围盒算，别回到两两比较。
    max_pct = 0

    clusters = []
    for g in groups:
        paths_g = [x[3] for x in g["points"]]
        key = g.get("key")
        # v3.1.49：每组给「漂移跨度 / 占视场百分比 / 组内覆盖率」—— 扫描结果弹窗
        # 要用表格说明「按这个门槛分下来，每一片散开多少、成品还能保住多大画幅」。
        drift = _cluster_drift(g.get("points") or [], fx, fy)
        clusters.append({"count": len(paths_g), "paths": paths_g,
                         "ra": g.get("ra", 0.0), "dec": g.get("dec", 0.0),
                         "key": key,
                         "size_text": group_size_text(key),
                         "span_x": drift["span_x"], "span_y": drift["span_y"],
                         "span_r": drift["span_r"],
                         "fov_x": drift["fov_x"], "fov_y": drift["fov_y"],
                         "fov_short": drift["fov_short"],
                         "drift_x_pct": drift["drift_x_pct"],
                         "drift_y_pct": drift["drift_y_pct"],
                         "drift_r_pct": drift["drift_r_pct"],
                         "cover": drift["cover"]})

    # 判定「分开的原因」：桶数 > 1 说明前两级（尺寸/滤镜）就不同了
    reason = ""
    if n_buckets > 1:
        sizes = {(k[0], k[1]) for k in
                 (g.get("key") for g in groups) if k}
        filts = {k[2] for k in (g.get("key") for g in groups) if k}
        if len(sizes) > 1:
            reason = "size"
        elif len(filts) > 1:
            reason = "filter"
        else:
            reason = "size"
    elif len(groups) > 1:
        reason = "pointing"

    has_split = (n_buckets > 1) or (len(groups) > 1)
    return {"has_split": has_split, "n_clusters": len(groups),
            "n_total": len(rows), "n_no_coord": no_coord_n,
            "n_dropped": n_dropped, "n_buckets": n_buckets,
            "half_fov_x": hx, "half_fov_y": hy, "radius_deg": r_deg,
            "tol_pct": tol_pct,
            "fov_source": src, "clusters": clusters,
            "split_reason": reason, "max_offset_px": max_pct}


def rel_dir_display(folder, root):
    """把素材文件夹路径折成相对「原始素材目录」的短写法（v3.0.59）。

    用户口径：根目录下显示 `..\\`，子文件夹显示 `..\\子文件夹`，孙目录接着往下
    写（`..\\张工\\light`）。**反斜杠**是用户指定的分隔符。
    不在根目录底下（或根目录为空 / 两者不匹配）时，原样返回完整路径，不做截断。
    """
    folder = (folder or "").strip()
    root = (root or "").strip()
    if not folder:
        return ""
    if not root:
        return folder
    try:
        a = os.path.normcase(os.path.normpath(folder))
        b = os.path.normcase(os.path.normpath(root))
    except Exception:
        return folder
    if a == b:
        return "..\\"
    # 必须真在根目录下面，且是路径整段匹配（不是 a\b 这种名字前缀撞车）
    prefix = b if b.endswith(os.sep) else b + os.sep
    if not a.startswith(prefix):
        return folder
    tail = folder[len(os.path.normpath(root).rstrip("\\/")):]
    tail = tail.lstrip("\\/")
    if not tail:
        return "..\\"
    # 统一成反斜杠（用户指定），并去掉尾部分隔符
    return "..\\" + tail.replace("/", "\\").rstrip("\\")
GROUP_LEVELS = ("size", "filter", "pointing")   # 三级规则的**唯一**层级清单

# 无坐标帧的兜底位移键（它们进不了聚簇，归入「未分组」）
_NO_POINTING_KEY = None


def group_level_names():
    """三级规则的中文名（给人看的/写备注用）→ `["尺寸", "滤镜", "位移"]`。"""
    return {"size": t("尺寸"), "filter": t("滤镜"), "pointing": t("位移")}


def group_key_of(width, height, filter_name):
    """把「尺寸 + 滤镜」合成前两级的统一分组键 → `(宽, 高, 滤镜)`。

    **这是三级规则第 1、2 级的唯一出口**。任何地方要算「这两帧前两级同不同组」，
    都必须调这里，不许自己拼元组。
    """
    try:
        w = int(width or 0)
    except (TypeError, ValueError):
        w = 0
    try:
        h = int(height or 0)
    except (TypeError, ValueError):
        h = 0
    if w < 0:
        w = 0
    if h < 0:
        h = 0
    return (w, h, str(filter_name or "").strip())


def group_key_of_frame(frame):
    """取一帧 dict 的前两级分组键 → `(宽, 高, 滤镜)`（读盘兜底）。

    **优先零 IO**：帧 dict 里已带 `naxis1`/`naxis2`（或 `width`/`height`）和
    `filter` 就直接用（扫描时已经读过一次头）；缺尺寸才现读 FITS 头。
    接受裸路径字符串（此时必然读盘）。
    """
    if not isinstance(frame, dict):
        return _size_filter_key(str(frame or ""), "")
    w = frame.get("naxis1")
    if w is None:
        w = frame.get("width")
    h = frame.get("naxis2")
    if h is None:
        h = frame.get("height")
    filt = frame.get("filter")
    if w is None or h is None or filt is None:
        # 缺项 → 现读一次头（读到的尺寸/滤镜以头卡为准，filter 仍优先用帧里的）
        bk = _size_filter_key(frame.get("path") or "", filt)
        if w is None:
            w = bk[0]
        if h is None:
            h = bk[1]
        if filt is None:
            filt = bk[2]
    return group_key_of(w, h, filt)


def group_size_text(key):
    """把分组键的前两级写成给人看的短串 → `"2160×3840 / LP"`（可能空）。"""
    if not key:
        return ""
    w, h, filt = (list(key) + [0, 0, ""])[:3]
    size = ("%d×%d" % (w, h)) if (w and h) else ""
    return " / ".join([x for x in (size, filt) if x])


def sky_order_index(points, fov_hint=0.0):
    """按**天区位置**给一批片排出先后 → 下标列表（v3.1.176，编号的唯一出口）。

    用户 2026-11-19 定下的口径：**从北往南分行，同一行内从东往西**。
    也就是 g1 在最北那行的最东边，往下往西依次排。

    为什么不用原来的「帧数从多到少」：那只是个临时名次。补几帧、筛掉几帧都会让
    名次整体错位，于是**每片都会换号**——硬盘上已出好的成品名集体对不上、拼接
    偏移对不上、用户记在心里的「R3C4 就是 g39」也失效（用户 2026-11-18 反馈）。
    位置是这一片唯一不会随素材增减而变的东西，所以拿它当号。

    Args:
        points: 可迭代，每项前两位是 `(ra, dec)`（度）；其余字段随便带。
        fov_hint: 一片的大致视场（度），用来判断「换没换行」。取短边。
            不传 / 拿不到时按 0.5° 兜底。

    Returns:
        下标列表，长度与 `points` 相同。没坐标（None / NaN / 取不出数）的排在
        最后，并保持它们原来的相对次序。

    行的判定：按赤纬从北往南排好后，与**本行第一个点**的赤纬差超过半个短边
    视场就另起一行。拼图里相邻两行至少差一整片视场（实测巴纳德环 58 片：
    行距 1.75°、半片 1.12°），所以不会串行；单片、稀疏场同样适用。
    """
    pts = list(points)
    good, bad = [], []
    for i, p in enumerate(pts):
        try:
            ra = float(p[0])
            dec = float(p[1])
        except (TypeError, ValueError, IndexError, KeyError):
            bad.append(i)
            continue
        if ra != ra or dec != dec:          # NaN
            bad.append(i)
            continue
        good.append((i, ra, dec))
    if not good:
        return list(range(len(pts)))
    try:
        tol = float(fov_hint) * 0.5
    except (TypeError, ValueError):
        tol = 0.0
    if not (tol > 0):
        tol = 0.5
    # 赤纬从北往南；同纬度用赤经（东→西）与原下标兜底，保证每次都排成一样
    good.sort(key=lambda t: (-t[2], -t[1], t[0]))
    rows, cur, top = [], [], None
    for it in good:
        if top is None or (top - it[2]) <= tol:
            cur.append(it)
            if top is None:
                top = it[2]
        else:
            rows.append(cur)
            cur, top = [it], it[2]
    if cur:
        rows.append(cur)
    out = []
    for r in rows:
        r.sort(key=lambda t: (-t[1], t[0]))     # 行内从东往西
        out.extend(t[0] for t in r)
    out.extend(bad)
    return out


def group_frames(rows, tol_pct=None, max_n=None):
    """★ 三级分组的**唯一总入口**（v3.1.2）。

    输入 `rows`：可迭代，每项 `(宽, 高, payload)`——
      · 宽 / 高：像素画幅（0 表示读不到）；
      · payload：任意对象，调用方自己认得（表格传帧 dict，一键执行传坐标元组）。
    需要按坐标聚簇时，payload 里必须能让 `_payload_pointing()` 取到 `(ra, dec)`；
    取不到坐标的项不会被丢掉，会单独归入「无坐标」一档（见返回值的 `no_coord`）。

    参数：
      · tol_pct：位移门槛（视场百分比，None → 50 = 半视场）。
      · max_n  ：孤立尺寸出现次数上限（None → 全局配置 `isolated_size_max_n()`）。

    返回 dict：
      {"groups": [ {"key": (宽,高,滤镜), "points": [payload, ...],
                    "ra": 质心RA, "dec": 质心DEC} , ... ],
       "no_coord":  [payload, ...],        # 有尺寸但读不到坐标 → 进不了聚簇
       "dropped":   [payload, ...],        # 被「孤立尺寸」剔掉的
       "size_text": {键: "2160×3840 / LP"},  # 给人看的短串
       "n_buckets": int,                    # 前两级不同的桶数
       "tol_pct": float}

    `groups` 按**天区位置**排序（v3.1.176：从北往南分行、行内从东往西，见
    `sky_order_index`）—— 以前是按帧数降序，补一帧就让整片改号。**只有 1 桶且
    只有 1 簇**时也照常返回（是否「原样不动」
    由调用方按自己的语义决定：表格要保持原 sessions，一键执行要退回整目录）。
    """
    rows = [(w, h, payload) for w, h, payload in rows]
    # 前置剔除：孤立的加工产物不参与分组
    kept = filter_isolated_size(rows, max_n)
    kept_keys = {id(p) for _w, _h, p in kept}
    dropped = [p for _w, _h, p in rows if id(p) not in kept_keys]

    ratio = normalize_pointing_tol(tol_pct) / 100.0

    buckets = {}          # key → [(ra, dec, payload)]
    no_coord = []         # 有尺寸、没坐标
    fovs = {}             # key → (fx, fy)
    for w, h, payload in kept:
        filt = _payload_filter(payload)
        key = group_key_of(w, h, filt)
        ra, dec, fx, fy = _payload_pointing(payload)
        if ra is None or dec is None:
            no_coord.append(payload)
            continue
        buckets.setdefault(key, []).append((ra, dec, payload))
        if key not in fovs and fx and fy:
            fovs[key] = (fx, fy)

    groups = []
    for key, pts in buckets.items():
        # ★ v3.1.8：聚簇是「挨个连接」的（`cluster_by_pointing` 按传入顺序
        # 逐个放置），**结果依赖帧的先后顺序** —— 实测同一批 4033 帧只把顺序
        # 打乱，帧数分布就从 942/689/682/602/599/331/188 变成
        # 1002/942/682/602/599/188/18（组数一样、成员全变）。于是「表格显示的
        # 分组」与「重新算一次」会对不上（用户实测：表格 6 片、按同一门槛重算
        # 7 片）。这里先按固定的 `(RA, DEC, 路径)` 排好，保证同一批素材无论从
        # 哪条链路进来、算几次，结果都一样。
        pts.sort(key=lambda t: (t[0], t[1], _payload_path(t[2])))
        cfx, cfy = fovs.get(key, (0.0, 0.0))
        hx, hy = ((cfx * ratio, cfy * ratio) if cfx > 0
                  else (DEFAULT_HALF_FOV_DEG * ratio,
                        DEFAULT_HALF_FOV_DEG * ratio))
        try:
            clusters = cluster_by_pointing(pts, hx, hy)
        except Exception:
            clusters = [p[2] for p in pts] and [[p[2] for p in pts]] or []
        by_payload = {}
        for ra, dec, payload in pts:
            by_payload[id(payload)] = (ra, dec)
        for cl in clusters:
            ras = [by_payload[id(p)][0] for p in cl if id(p) in by_payload]
            decs = [by_payload[id(p)][1] for p in cl if id(p) in by_payload]
            groups.append({
                "key": key,
                "points": list(cl),
                "ra": (sum(ras) / len(ras)) if ras else 0.0,
                "dec": (sum(decs) / len(decs)) if decs else 0.0,
            })
    # v3.1.176：按天区位置出号（用户 2026-11-19 定的方案甲）。以前按帧数降序，
    # 补 / 删几帧就会让每片的名次整体错位，硬盘上已出好的成品名集体对不上。
    # 视场提示取**所有桶里最小的短边**：宁可把行切细一点，也不要把两行并成一行。
    _hint = 0.0
    for _g in groups:
        _fx, _fy = fovs.get(_g.get("key"), (0.0, 0.0))
        for _v in (_fx, _fy):
            if _v and _v > 0 and (_hint == 0.0 or _v < _hint):
                _hint = _v
    _ord = sky_order_index([(g.get("ra"), g.get("dec")) for g in groups], _hint)
    groups = [groups[_i] for _i in _ord]

    size_text = {}
    for key in buckets:
        size_text[key] = group_size_text(key)
    return {"groups": groups, "no_coord": no_coord, "dropped": dropped,
            "size_text": size_text, "n_buckets": len(buckets),
            "tol_pct": normalize_pointing_tol(tol_pct)}


def _payload_filter(payload):
    """从任意 payload 里抠出滤镜名（拿不到就返回 ""）—— `group_frames` 内部用。

    认三种形状：
      · dict（帧 dict）→ `payload["filter"]`；
      · 含字符串的元组（一键执行侧 `(滤镜, ra, dec, path, fx, fy)`）→ 第一个串；
      · `(path, ra, dec)` 这种（表格侧）→ 没有滤镜信息，返回 ""。
    """
    if isinstance(payload, dict):
        return str(payload.get("filter") or "").strip()
    if isinstance(payload, (tuple, list)):
        # 一键执行侧：(滤镜, ra, dec, path, fx, fy) —— 首项是滤镜名
        # 表格侧：(path, ra, dec) —— 首项是路径，不能当滤镜
        if len(payload) >= 4:
            first = payload[0]
            if isinstance(first, str) and os.path.sep not in first \
                    and not first.lower().endswith((".fit", ".fits", ".fts")):
                return first.strip()
    return ""


def _payload_pointing(payload):
    """从任意 payload 里抠出 `(ra, dec, fov_x, fov_y)` —— `group_frames` 内部用。

    认三种形状（两种调用方各自传的东西）：
      · dict（帧 dict，含 path）→ 现读头卡 `frame_pointing(path)`；
      · `(滤镜, ra, dec, path, fx, fy)`（一键执行侧）→ 直接取；
      · `(path, ra, dec)`（表格侧）→ 直接取 ra/dec，视场现读一次。
    拿不到坐标 → `(None, None, 0, 0)`（进「无坐标」档，不丢）。
    """
    if isinstance(payload, dict):
        p = payload.get("path")
        if not p:
            return None, None, 0.0, 0.0
        # v3.1.61：扫描时已经把坐标存进帧记录了 → 直接用，**不读盘**。
        # 老项目（没存过坐标）落到下面那行，读一次后进进程内记忆。
        ra, dec = payload.get("ra"), payload.get("dec")
        if ra is not None and dec is not None:
            try:
                return (float(ra), float(dec),
                        float(payload.get("fov_x") or 0.0),
                        float(payload.get("fov_y") or 0.0))
            except (TypeError, ValueError):
                pass
        try:
            return frame_pointing(p)
        except Exception:
            return None, None, 0.0, 0.0
    if isinstance(payload, (tuple, list)):
        # 两种形状要分清（判错了会把滤镜名当路径 / 把路径当滤镜）：
        #   表格侧：(path, ra, dec, fx, fy) —— 首项是**路径**
        #   一键执行侧：(滤镜, ra, dec, path, fx, fy) —— 第 4 项才是路径
        # v3.1.65：**先看第 4 项**。原来只看首项有没有「/」，而滤镜名本身就可能
        # 带斜杠（实测 `UV/IR Cut`）→ 被误判成路径，后续坐标全错位。
        if len(payload) >= 6 and isinstance(payload[3], str) \
                and _looks_like_path(payload[3]):
            return (payload[1], payload[2],
                    payload[4] or 0.0, payload[5] or 0.0)
        if len(payload) >= 2 and isinstance(payload[0], str):
            if _looks_like_path(payload[0]):
                return (payload[1], payload[2],
                        payload[3] if len(payload) >= 4 else 0.0,
                        payload[4] if len(payload) >= 5 else 0.0)
            # (滤镜, ra, dec, path, fx, fy)
            if len(payload) >= 6:
                return (payload[1], payload[2],
                        payload[4] or 0.0, payload[5] or 0.0)
        # 兜底：前两个数字当 ra/dec
        nums = [x for x in payload if isinstance(x, (int, float))]
        if len(nums) >= 2:
            return (nums[0], nums[1],
                    float(nums[2]) if len(nums) >= 3 else 0.0,
                    float(nums[3]) if len(nums) >= 4 else 0.0)
    return None, None, 0.0, 0.0


_IMG_EXTS = (".fit", ".fits", ".fts", ".tif", ".tiff", ".png",
             ".jpg", ".jpeg", ".raw")


def _looks_like_path(s):
    """像不像一个帧文件路径（**别拿「有没有 /」当判据**）。

    v3.1.65：滤镜名本身就可能带斜杠（实测 `UV/IR Cut`），用「含 /」判路径会把它
    当路径，坐标随之错位。判据改成「绝对路径 / 含 Windows 分隔符 / 是图片后缀」。
    """
    s = str(s or "")
    if not s:
        return False
    return (os.path.isabs(s) or (os.path.sep in s)
            or s.lower().endswith(_IMG_EXTS))


def _payload_path(payload):
    """从任意 payload 里抠出帧路径 → str（拿不到返回 ""）。

    **只给内部稳定排序用**：`group_frames` 聚簇前要按 `(RA, DEC, 路径)` 把帧
    排成固定顺序，否则同一批素材换个先后顺序会算出不同的簇（v3.1.8）。

    认的形状与 `_payload_pointing` 一致：
      · dict（帧 dict）→ `payload["path"]`；
      · `(path, ra, dec, fx, fy)`（表格侧）→ 首项就是路径；
      · `(滤镜, ra, dec, path, fx, fy)`（一键执行侧）→ 路径在第 4 项。
    路径与否的判据（含分隔符 / 像文件后缀）与 `_payload_pointing` 完全同口径，
    免得两处判法不一致又生分歧。
    """
    if isinstance(payload, dict):
        return str(payload.get("path") or "")
    if isinstance(payload, (tuple, list)) and payload \
            and isinstance(payload[0], str):
        if _looks_like_path(payload[0]):
            return payload[0]
        if len(payload) >= 4 and isinstance(payload[3], str):
            return payload[3]
    return ""


def _pointing_buckets(frames):
    """帧列表 → 分桶坐标：[(桶键, [(ra, dec, path), ...], 视场宽, 视场高), ...]。

    分桶口径与 `group_frames()` 的**前两级**（尺寸 → 滤镜）一致；取不到坐标 /
    视场的帧直接丢掉，取不到视场的**整桶**丢掉。两个 `suggest_*` 共用。
    """
    rows = []
    for f in (frames or []):
        if not isinstance(f, dict):
            f = {"path": f}
        p = f.get("path")
        if not p:
            continue
        ra, dec, fx, fy = pointing_of_frame(f)
        if ra is None or dec is None or fx <= 0:
            continue
        bk = group_key_of_frame(f)
        rows.append((bk[0], bk[1], (bk[2], ra, dec, p, fx, fy)))

    if len(rows) < 4:
        return []

    buckets = {}
    for w, h, pay in rows:
        key = group_key_of(w, h, pay[0])
        buckets.setdefault(key, []).append(pay)

    out = []
    for key, pts in buckets.items():
        fx = next((p[4] for p in pts if p[4] > 0), 0.0)
        fy = next((p[5] for p in pts if p[5] > 0), 0.0)
        if fx <= 0 or fy <= 0:
            continue
        out.append((key, [(p[1], p[2], p[3]) for p in pts], fx, fy))
    return out


def _bucket_uv(buckets):
    """预计算「每帧中心 → 以**各自桶内首帧**为锚的 (u, v) 偏移（度）」→ {path: (u,v)}。

    为什么预计算：偏移只跟帧头坐标有关、与门槛**无关**，而门槛要扫近 200 档 ——
    每档重算 6000 帧的三角函数是纯浪费（`_ang_offsets_deg` 是纯 Python）。
    同一个桶内 fx/fy 相同，于是「一组帧的公共覆盖」可以只看跨度：
    `(1 - 跨度_u / fx) × (1 - 跨度_v / fy)`（＝该组里**最差帧对**重叠的下界）。
    """
    uv = {}
    for _key, pts, _fx, _fy in buckets:
        if not pts:
            continue
        anchor = pts[0]
        for ra, dec, path in pts:
            uv[path] = _ang_offsets_deg(ra, dec, anchor[0], anchor[1])
    return uv


def _sweep_point(buckets, tol_pct, order, uv):
    """一个门槛档位 → (签名, 每桶片数, 组内最少公共覆盖, 组间最多公共覆盖)。

    签名 = 按**固定帧序**排开的「每帧属于第几个簇」元组。为什么不用「每桶片数」
    代替：片数相同、成员不同的两种分组必须判为**不同** —— 整句话就是「这一段里
    分组结果不变」，比错了就成假话（实测 NGC 7000 在 50.1% 与 52.7% 两档片数
    一样但成员不同）。

    ★ 两个覆盖率（v3.1.35，只用于**选段**，不改变分组本身）：
      · **组内最少** ＝ 每个组里所有帧共同覆盖的面积 / 单帧面积，取最小的那个组。
        它偏低就是「这一组里塞了两片天区」的证据（成品会出现边界笔直的大块背景
        不均）—— 实测 1499 在 8~11% 是 90%、25% 是 72%、62% 只剩 22%。
      · **组间最多** ＝ 两个**不同组**并起来后的公共覆盖，取最大的那一对。
        它一旦**大于**「组内最少」，就说明「切开的位置比片内任何一对都还密」＝
        **同一片被拆碎了**。
      ⚠️ 为什么拆碎不能只靠一条绝对线判：马赛克相邻面板本来就互相重叠（实测
      1499 到 88.7%、6960 到 87.1%），与「拆碎对」（85~91%）区间重合，分不开；
      只有**比较**「片间最密处 vs 片内最松处」才分得开。

    order: {path: 全局下标}；uv: 见 `_bucket_uv`。
    """
    sig = [0] * len(order)
    counts = []
    base = 0
    cov_in = 1.0
    cov_out = 0.0
    for _key, pts, fx, fy in buckets:
        clusters = cluster_by_pointing(pts, fx * tol_pct / 100.0,
                                       fy * tol_pct / 100.0)
        counts.append(len(clusters))
        for ci, cl in enumerate(clusters):
            for path in cl:
                sig[order[path]] = base + ci
        base += len(clusters)

        boxes = []
        for cl in clusters:
            us = [uv[p][0] for p in cl]
            vs = [uv[p][1] for p in cl]
            boxes.append((min(us), max(us), min(vs), max(vs)))
            c = (max(0.0, 1.0 - (max(us) - min(us)) / fx)
                 * max(0.0, 1.0 - (max(vs) - min(vs)) / fy))
            if c < cov_in:
                cov_in = c
        for i in range(len(boxes)):
            a = boxes[i]
            for j in range(i + 1, len(boxes)):
                b = boxes[j]
                su = max(a[1], b[1]) - min(a[0], b[0])
                sv = max(a[3], b[3]) - min(a[2], b[2])
                c = (max(0.0, 1.0 - su / fx) * max(0.0, 1.0 - sv / fy))
                if c > cov_out:
                    cov_out = c
    return tuple(sig), counts, cov_in, cov_out


def suggest_pointing_tol_range(frames, min_pct=None, max_pct=None):
    """★ 门槛建议的**真区间**（v3.1.35）—— 「这一段里任取一值，分组结果相同」。

    怎么做：把门槛从 1% 扫到 100%（步长见 `SUGGEST_STEP_PCT`），每一档都把全部帧
    （先按尺寸 → 滤镜分桶）重聚一次簇，记下「每帧属于哪个簇」的签名；**签名完全
    相同的连续档位**就是一段结果不变的区间。再取其中**片数最多**的一段当建议 ——
    片数最多 ＝ 在不乱拆的前提下该分开的都分开了。并列时取更宽的一段，再取更靠上的。
    再在这些段里筛出**既没粘住、也没拆碎**的（v3.1.35，实测依据见 `_sweep_point`）：
      · **没粘住** ＝ 组内最少公共覆盖 ≥ `SUGGEST_COV_MIN_INSIDE`；
      · **没拆碎** ＝ 组间最多公共覆盖 **<** 组内最少公共覆盖
        **且 < `SUGGEST_COV_MAX_OUT`（0.92，v3.1.72 加）**。
    ⚠️ 「没拆碎」曾经只有「比较」这一条，是因为马赛克相邻面板本来就重叠到 88.6%
    （1499）/ 87.1%（6960），与「拆碎对」的 85~91% 区间重合 —— 但 v3.1.72 拿到
    IC 1396 这个反例：4 帧与主片重叠 95.6%、只差 1.45pp 就被判合格，建议把同一片
    天区拆成两张几乎完全重合的成品（用户口径：「这个项目 2 片合理」）。所以补一条
    绝对上限 0.92：真马赛克最高 89.1%（IC 1318B），假拆碎最低 94.7%（SH2-103），
    中间有 5.6pp 的空档可用。
    这三条合起来在 1499 上正好选出 **8~11%（14 片，LP 10 ＝按面板切的真值）**；
    旧口径「只看片数最多」会选中 6.5~7.5%（15 片，其中一对组互相重合 90.1%，
    比片内最松的 89.7% 还密 → 拆碎）。找不到合格段（如 NGC 7000）→ 返回 None，
    界面就不显示建议（诚实结果，不硬凑一个数）。

    为什么不再用 v3.1.2~v3.1.34 的「C1 找最大断崖」（本版已删）：
      · 实测它给出的「缝」**不是**结果不变的区间 —— NGC 7000 上 50.1 / 52.7 / 100
        三档分组互不相同（前两档片数相同、成员不同），界面上说「区间内任取一值
        结果相同」就是假话；
      · 它按「桶」的最大跨度找缝，而马赛克项目通常只有 1~2 个桶 → 直接给不出
        （1499 马赛克 2 个桶、比值 1.56 < 1.6 → None），恰恰是**最需要建议**的场景。

    成本：一档一次聚簇 + 一次重叠核算，都随帧数线性。6109 帧实测 199 档约 **5.8s**
    （1414 帧 1.4s、280 帧 0.3s）。只在「首次扫描 / 素材有增减重扫」时跑一次，
    **显示路径绝不现算**（用落盘值）。
    ⚠️ 只夹到 `POINTING_TOL_MIN ~ POINTING_TOL_MAX`，**不套旧版那个「不小于默认值
    一半（25）」的地板** —— 那个地板会把真区间（如 8~11%）硬抬到 25，把分组打乱。

    返回 `{"lo", "hi", "mid", "clusters", "split", "cov_in", "cov_out"}`（`mid` 取
    区间中点，离两头最远最稳；`clusters` ＝ 这一段分出的总片数，`split` ＝ 有几个桶
    被拆开了；`cov_in` / `cov_out` ＝ 这一段的组内最少 / 组间最多公共覆盖，0~1，
    只用于把「为什么选中这一段」显示给用户）；
    数据不足 / 只有一片天区 / 找不到合格段（粘住或拆碎）→ None。
    """
    buckets = _pointing_buckets(frames)
    if not buckets:
        return None
    n_pts = sum(len(pts) for _k, pts, _fx, _fy in buckets)
    step = (SUGGEST_STEP_PCT if n_pts <= SUGGEST_BIG_N
            else SUGGEST_STEP_BIG_PCT)

    lo_g = max(POINTING_TOL_MIN, float(min_pct or POINTING_TOL_MIN))
    hi_g = min(POINTING_TOL_MAX, float(max_pct or POINTING_TOL_MAX))
    grid = []
    t = lo_g
    while t <= hi_g + 1e-9:
        grid.append(round(t, 3))
        t += step
    if len(grid) < 3:
        return None

    order = {}
    for _key, pts, _fx, _fy in buckets:
        for _ra, _dec, path in pts:
            order.setdefault(path, len(order))

    prev_sig = None
    runs = []
    uv = _bucket_uv(buckets)
    for g in grid:
        sig, counts, cov_in, cov_out = _sweep_point(buckets, g, order, uv)
        if runs and sig == prev_sig:
            runs[-1]["hi"] = g
        else:
            runs.append({"lo": g, "hi": g})
        runs[-1]["counts"] = counts
        runs[-1]["cov_in"] = cov_in
        runs[-1]["cov_out"] = cov_out
        prev_sig = sig

    # 只认同时满足五条的段：
    #   ① 宽度 ≥ SUGGEST_MIN_SPAN_PCT —— 滤掉噪声级别的窄段；
    #   ② 至少有一个桶真的被拆开 —— 滤掉「本来就只有一片天区」的项目（那种项目
    #      门槛调多少结果都一样，给建议等于误导）；
    #   ③ 组内最少公共覆盖 ≥ SUGGEST_COV_MIN_INSIDE —— 挡「粘住」；
    #   ④ 组间最多 < 组内最少 —— 挡「拆碎」（切开的位置比片内任何一对都还密）；
    #   ⑤ 组间最多 < SUGGEST_COV_MAX_OUT —— 挡「同一片被切成上下两层」（v3.1.72）。
    #      ④ 是相对判据、只差零点几 pp 也能通过，⑤ 才是真正的闸门（实测见常量注释）。
    cands = [r for r in runs
             if r["hi"] - r["lo"] + 1e-9 >= SUGGEST_MIN_SPAN_PCT
             and any(c > 1 for c in r["counts"])
             and r["cov_in"] >= SUGGEST_COV_MIN_INSIDE
             and r["cov_out"] < r["cov_in"]
             and r["cov_out"] < SUGGEST_COV_MAX_OUT]
    if not cands:
        return None
    best = max(cands, key=lambda r: (sum(r["counts"]),        # 片数最多
                                     r["hi"] - r["lo"],       # 再取更宽的
                                     r["lo"]))                # 再取更靠上的
    lo, hi = round(best["lo"], 1), round(best["hi"], 1)
    mid = round((lo + hi) / 2.0, 1)
    return {"lo": lo, "hi": hi, "mid": min(hi, max(lo, mid)),
            "clusters": sum(best["counts"]),
            "split": sum(1 for c in best["counts"] if c > 1),
            "cov_in": round(best["cov_in"], 4),
            "cov_out": round(best["cov_out"], 4)}


def suggest_pointing_tol(frames, min_pct=None, max_pct=None):
    """门槛建议的**单点值** ＝ `suggest_pointing_tol_range` 的区间中点。

    返回建议百分比 float，或 None（条件同区间版）。
    ★ v3.1.35：算法已由「C1 找最大断崖」换成「扫门槛找结果不变的段」（见上），
    本函数只留给脚本 / 旧调用方；**界面用区间版**。
    """
    rng = suggest_pointing_tol_range(frames, min_pct, max_pct)
    return None if rng is None else rng["mid"]


def suggest_stale(proj):
    """项目里存着的门槛建议值是不是**老算法**算的（v3.1.73）→ True/False。

    判据只看独立的版本字段 `pointing_tol_suggest_algo`：
      · 缺失 / 空串 / 与 `SUGGEST_ALGO` 不等 → 过期（该重算）；
      · 相等 → 不过期（**包括「算过但算不出建议」的项目** —— 那种项目下次扫描不该
        再白算 5.8 秒，所以版本字段与「有没有建议」必须分开存）。

    ⚠️ 别拿 `pointing_tol_suggest` 本身当判据：算不出建议时它是 None，而 None 既
    表示「没算过」也表示「算过但没有」—— 分不开就会每次扫描都重算一遍。
    """
    v = (proj or {}).get("pointing_tol_suggest_algo")
    return str(v or "") != SUGGEST_ALGO


def normalize_pointing_suggest(v):
    """建议区间 dict → 规范化副本；认不出来 → None。

    为什么需要它：这个值要落进 `projects.json`，会被手改、被老版本读、被写坏。
    只认「lo / hi / mid 三个都是正的普通数字」的 dict；缺键 / 字符串 / NaN /
    inf / 零或负数 一律当「**没有建议**」—— 界面按「没有建议」处理（不显示
    小字），而不是在读它的时候崩。
    """
    if not isinstance(v, dict):
        return None
    out = {}
    for k in ("lo", "hi", "mid"):
        try:
            x = float(v.get(k))
        except (TypeError, ValueError):
            return None
        if x != x or x in (float("inf"), float("-inf")) or x <= 0:
            return None
        out[k] = x
    if out["hi"] < out["lo"]:
        out["lo"], out["hi"] = out["hi"], out["lo"]
    out["mid"] = max(out["lo"], min(out["hi"], out["mid"]))
    try:
        out["ratio"] = round(float(v.get("ratio")), 2)
    except (TypeError, ValueError):
        pass
    # v3.1.35：扫门槛版还会带「这一段分几片 / 有几个桶被拆开」——只用于 tooltip，
    # 缺了不影响显示，写坏也不影响（读的时候 .get 不到就不提）。
    for k in ("clusters", "split"):
        try:
            out[k] = int(v.get(k))
        except (TypeError, ValueError):
            pass
    # v3.1.35：组内最少 / 组间最多公共覆盖（0~1），同样只用于把「为什么选中这一段」
    # 讲给用户听。越界 / 非数字一律丢掉 —— 显示端按「没有这个数」处理。
    for k in ("cov_in", "cov_out"):
        try:
            x = float(v.get(k))
        except (TypeError, ValueError):
            continue
        if x == x and 0.0 <= x <= 1.0:
            out[k] = round(x, 4)
    return out


def format_pointing_tol_range(sug):
    """建议区间 → 显示文本（含 `%`，不含「建议」二字）。没有建议 → 空串。

    上下界四舍五入后一样时退化成单点（`≈5%`）—— 免得显示成「5~5%」。
    """
    d = normalize_pointing_suggest(sug)
    if not d:
        return ""
    if abs(d["hi"] - d["lo"]) < 0.05:
        return "≈%g%%" % d["mid"]
    return "%g~%g%%" % (d["lo"], d["hi"])


def split_sessions_by_pointing(sessions, keep_together=None, tol_pct=None,
                               on_progress=None):
    """按天区把整批帧重组成 N 大组（**不动硬盘**，只在项目内存里重组）→ 新 sessions。

    v3.0.61 初版：只在**每个原始帧组内部**按坐标一分为二 —— 于是 15 个「按文件夹
    和日期切出来的批次组」被切成 29 个小组（第1片 14 个 + 第2片 14 个 + 单指向 1 个）。
    用户实测后指出：「不是只有 2 片（2 大组）吗」——**这是初版的短板**：拆完没有把
    同一片天区的帧再合回去。

    v3.0.62 改为**跨组重组**（用户口径：按天区合并）：
      · 把所有帧组里**所有**帧汇总到一起，一次性做全量坐标聚簇；
      · 每片天区**合成一个大组**（不再按文件夹 / 日期拆分）；
      · 于是 IC 4996 的 15 组 548 帧 → **2 大组**（RA≈305.5 一片、RA≈303.5 一片），
        一键执行就出 2 张图，正是用户要的。

    v3.1.0 起升级为**三级分组**（与 `pipeline_runner.stackable_groups` 口径一致）：
    优先级严格为 **尺寸 → 滤镜 → 位移**，前一级不同即直接分到不同组，不再比较
    后续维度。做法 = 先按 `(宽, 高, 滤镜)` 预分桶（键不同天然分桶），再在**每个桶
    内部**独立做坐标聚簇。**为什么**：实测项目里混了 `2160×3840` 与 `1080×1920`
    两种画幅，混在一张图里叠加会让画布取并集、成品边缘出现黑条；先把尺寸拆开，
    同尺寸才在一起叠。

    聚簇时以**帧数最多**的那帧为锚点逐簇连接，避免「先来的小组」把两片连起来。
    单指向的项目（所有帧本来就在一片）聚成 1 簇且只有 1 桶 → 返回原 sessions 不动。
    子组的 `dir` 字段只用于显示（给出该片涉及的文件夹概览），硬盘路径不动。

    tol_pct（v3.0.65）：天区分组门槛（视场的百分比，默认 50 = 半视场）。
    on_progress（v3.1.61）：可选回调 `(已处理帧数, 总帧数)`，每 100 帧一次 ——
        界面据此显示进度（老项目第一次仍要逐帧读头，得让用户看见还在动）。
    """
    keep = set(keep_together or [])
    sess_list = [s for s in (sessions or []) if isinstance(s, dict)]

    # 1) 汇总所有可参与聚簇的帧（带坐标的），保留「帧 → 所属原始组」的映射
    #    同时取画幅尺寸 + 滤镜 → 三级分组的预分桶键（v3.1.0）
    pts = []                  # [(ra, dec, path)]
    frame_by_key = {}
    owner = {}
    bucket_of = {}            # path → (宽, 高, 滤镜)
    fov_of = {}               # path → (fx, fy)；v3.1.8 起在这里顺手留下
    n_no_coord = 0
    n_skip = 0
    n_done = 0
    n_total = sum(len((s.get("frames") or [])) for s in sess_list
                  if s.get("id") not in keep)
    for s in sess_list:
        # v3.1.81：外来堆栈成品（别人交来的整文件成品）**不参与聚簇** —— 它自己
        # 就是一「片」，混进坐标聚簇会被并进别的组，count 语义（一个文件=几百帧）
        # 也全乱了。与 keep 的组同待遇：原样附回。
        if s.get("id") in keep or s.get("foreign_stack") \
                or len(s.get("frames") or []) < 1:
            n_skip += 1
            continue
        for f in (s.get("frames") or []):
            if not isinstance(f, dict) or not f.get("path"):
                continue
            p = f["path"]
            k = _frame_key(p)
            # v3.1.61：优先用扫描时存下的坐标（不读盘）；老项目才现读一次
            ra, dec, cfx, cfy = pointing_of_frame(f)
            # v3.1.61：给界面报进度 —— 老项目第一次仍要读盘，这时必须让用户
            # 看得见「还在动」（读完就进记忆，第二次点就秒出）。
            n_done += 1
            if on_progress is not None and (n_done % 100 == 0):
                try:
                    on_progress(n_done, n_total)
                except Exception:
                    pass
            if ra is None or dec is None:
                n_no_coord += 1
                continue
            pts.append((ra, dec, p))
            frame_by_key[k] = dict(f)
            owner[k] = s
            bucket_of[k] = group_key_of_frame(f)
            fov_of[k] = (cfx, cfy)      # v3.1.8：省掉后面那次整批重读盘

    if not pts:
        return list(sess_list)

    # 2) 门槛在统一入口内部处理（tol_pct 默认 50 → 半个视场）
    #    v3.1.2：原来这里要先扫一遍找基准视场，现在由 `group_frames()` 按**每个
    #    桶自己的视场**现算（比全局一个基准更准），那段循环已删。

    # 3) 三级分组：**调统一入口 `group_frames()`**（v3.1.2）
    #
    # 这里不再自己分桶 —— 规则只写在 `group_frames` 一处（见该函数文档），
    # 表格、一键执行、扫描后提示全都走它，口径不可能再有差。
    # 被剔的帧不丢：走 `no_coord` / `dropped` 两档，最后作为「未分组」附回（步骤 5）。
    # payload 用**滤镜 + 路径 + 坐标 + 视场**：`group_frames` 原样回传 payload
    # 对象，用路径做键比 `id()` 稳（元组在传递中被重建会失配）。
    # ⚠️ 视场必须一起带过去 —— 否则 `group_frames` 会退化成默认 1° 半视场兜底，
    # 与一键执行侧（那边带了自己的 fx/fy）算出不同的组数。
    # ⚠️ **滤镜也必须一起带过去**（v3.1.8 修）—— 否则 `_payload_filter()` 会
    # 认定「这一侧没有滤镜信息」，第二级分桶被静默跳过：表格只按「尺寸 → 位移」
    # 两级分，同位置的 LP 与 IRCUT 会被粘成一组，与一键执行的真三级对不上。
    # payload 形状与一键执行侧**一字不差**：(滤镜, ra, dec, path, fx, fy)。
    rows = []
    for ra, dec, p in pts:
        bk = bucket_of.get(_frame_key(p)) or (0, 0, "")
        fx, fy = fov_of.get(_frame_key(p), (0.0, 0.0))
        rows.append((bk[0], bk[1], (bk[2], ra, dec, p, fx, fy)))

    gres = group_frames(rows, tol_pct=tol_pct)

    buckets = set()
    clusters = []
    for g in gres.get("groups") or []:
        # payload = (滤镜, ra, dec, path, fx, fy) —— 路径在第 4 项
        paths_g = [x[3] for x in g["points"]
                   if isinstance(x, (tuple, list)) and len(x) >= 4]
        if paths_g:
            clusters.append(paths_g)
            buckets.add(g["key"])

    if not clusters:
        return list(sess_list)
    # ★ v3.1.14：**单天区不再原样返回**。原口径是「1 桶 1 簇 → 把 sessions 原样
    # 交回去」（初衷：老项目行为不变），但它带来一个真 bug —— 同一片天区被按
    # 「文件夹 + 日期」切成 N 个拍摄批次的项目（实测 hudie2-1：117 帧跨 3 天，
    # RA 只差 0.033°，而门槛是 1.35°），表格里始终显示 3 行、一键执行还按 3 个
    # 批次出 3 张图，与「同一片天区应该叠成 1 张」直接矛盾。
    # 现在只有「本来就只有 1 个批次」才跳过重建（没有可合并的对象，也就没必要
    # 换 id / 重写备注）。判断依据是**批次**，不是簇数。
    if len(buckets) <= 1 and len(clusters) < 2 and len(sess_list) <= 1:
        return list(sess_list)

    # v3.1.176：按天区位置排序（方案甲）—— 以前按帧数降序，补一帧就可能让整片
    # 改号。这里的顺序直接决定 `_pt<N>` 与表格里的行序，必须与 `group_frames`
    # 同一个口径，所以调同一个出口 `sky_order_index()`。
    _pt_of = {_frame_key(p): (ra, dec) for ra, dec, p in pts}
    _cents = []
    for _paths in clusters:
        _vs = [_pt_of[_frame_key(x)] for x in _paths if _frame_key(x) in _pt_of]
        _cents.append((sum(v[0] for v in _vs) / len(_vs) if _vs else None,
                       sum(v[1] for v in _vs) / len(_vs) if _vs else None))
    _hint = 0.0
    for _fx, _fy in fov_of.values():
        for _v in (_fx, _fy):
            if _v and _v > 0 and (_hint == 0.0 or _v < _hint):
                _hint = _v
    clusters = [clusters[_i] for _i in sky_order_index(_cents, _hint)]
    n_clusters = len(clusters)


    # 4) 每片天区合成一个大组（继承第一帧所属组的类型 / 滤镜 / 曝光等）
    out = []
    for i, paths in enumerate(clusters, 1):
        fr = [frame_by_key[_frame_key(p)] for p in paths
              if _frame_key(p) in frame_by_key]
        if not fr:
            continue
        fr.sort(key=lambda x: x.get("path") or "")
        base = owner.get(_frame_key(fr[0]["path"])) or (sess_list[0] if sess_list
                                                        else {})
        # 该片涉及的文件夹（去重），给用户看「这一片来自哪里」
        dirs = []
        for x in fr:
            d = os.path.dirname(x.get("path") or "")
            if d and d not in dirs:
                dirs.append(d)
        # 质心（RA / DEC 平均值）
        cluster_keys = {_frame_key(x["path"]) for x in fr}
        ci = [p for p in pts if _frame_key(p[2]) in cluster_keys]
        ra_c = sum(p[0] for p in ci) / len(ci) if ci else 0.0
        dec_c = sum(p[1] for p in ci) / len(ci) if ci else 0.0
        _ns = dict(base)
        _ns["id"] = "%s_pt%d" % (base.get("id") or "s", i)
        # v3.1.8：质心另存字段 —— 一键执行侧直接读它写日志，不必再读一遍盘
        _ns["ra"] = ra_c
        _ns["dec"] = dec_c
        _ns["frames"] = fr
        _ns["count"] = len(fr)
        _ns["gain"] = fr[0].get("gain", base.get("gain"))
        _ns["temp"] = fr[0].get("temp", base.get("temp"))
        # v3.1.0：本片的画幅与滤镜（三级分组键）——表格据此新增「画幅」列，
        # 备注里也带一段，用户一眼看得出「这一片是什么尺寸 / 什么滤镜」。
        # v3.1.2：改从统一入口上取（`bucket_of` 是分桶键表，语义相同）。
        sk = bucket_of.get(_frame_key(fr[0]["path"]))
        _ns["size_key"] = sk
        size_txt = ("%d×%d" % (sk[0], sk[1])) if (sk and sk[0] and sk[1]) else ""
        filt_txt = (sk[2] if sk else "") or str(fr[0].get("filter") or "")
        _ns["size_text"] = size_txt
        # 滤镜 / 曝光：三级分组后**同组内必然一致**，取自簇内第一帧（比 base 准——
        # base 是「哪片先来算哪片」，可能与本片实际滤镜不符）。
        _ns["filter"] = filt_txt or base.get("filter")
        if fr and fr[0].get("exposure") is not None:
            _ns["exposure"] = fr[0].get("exposure")
        # 日期不再单值：给出跨度（首尾）
        dates = sorted({str(x.get("date") or "") for x in fr if x.get("date")})
        _ns["date"] = ("%s~%s" % (dates[0], dates[-1])
                     if len(dates) > 1 else (dates[0] if dates
                                             else base.get("date")))
        if len(dirs) == 1:
            _ns["dir"] = dirs[0]
        elif len(dirs) > 1:
            _ns["dir"] = t("%s 等 %d 个文件夹") % (dirs[0], len(dirs))
        else:
            _ns["dir"] = base.get("dir") or ""
        # v3.0.62：跨文件夹的组，`dir` 是给人看的概览串（不是真路径）；
        # 另存 `open_dir` = 第一个真实文件夹，供右键「打开文件夹」用。
        _ns["open_dir"] = dirs[0] if dirs else (base.get("dir") or "")
        # v3.1.200：备注只留「第几片 / 共几片」。原来这里是「第3片 / 共11片，120 帧
        # （2160×3840 / LP；RA 05.123 DEC -34.567）」，备注列被撑满，用户 2026-12-02
        # 要求把这些字撤掉 —— 画幅 / 滤镜本来就是独立列、帧数在「帧数」列、坐标看
        # 漂移图，都在，备注列只放位置编号（外加界面追加的「是否堆栈过」）。
        # v3.1.14：只有一片天区时不硬凑「第1片 / 共1片」，直接说「单天区」。
        _single = (n_clusters < 2 and len(buckets) <= 1)
        _ns["note"] = t("单天区") if _single else (t("第%d片 / 共%d片") % (i, n_clusters))
        out.append(_ns)

    # 5) 没有坐标的帧、被当「孤立加工产物」剔掉的帧、以及 keep 的组
    #    → 作为「未分组」附回，别丢帧（v3.1.0 起删除项也走这里）
    in_any = {_frame_key(p) for cl in clusters for p in cl}
    stray = []
    for s in sess_list:
        if s.get("id") in keep or s.get("foreign_stack"):
            stray.append(s)
            continue
        st = [dict(f) for f in (s.get("frames") or [])
              if isinstance(f, dict) and f.get("path")
              and _frame_key(f["path"]) not in in_any]
        if st:
            _ns2 = dict(s)
            _ns2["id"] = "%s_nc" % (s.get("id") or "s")
            _ns2["frames"] = st
            _ns2["count"] = len(st)
            # v3.1.0：也让表格的「画幅」列有值（这组里可能有多种尺寸）
            szs = []
            for f in st:
                bk = group_key_of_frame(f)
                if bk[0] and bk[1]:
                    k = "%d×%d" % (bk[0], bk[1])
                    if k not in szs:
                        szs.append(k)
            _ns2["size_text"] = (szs[0] if len(szs) == 1
                              else (t("%d 种尺寸") % len(szs) if szs else ""))
            # 分别说清楚「为什么没进分组」：读不到坐标，还是被判为加工产物
            n_nc = sum(1 for f in st
                       if pointing_of_frame(f)[0] is None)
            if n_nc == len(st):
                _ns2["note"] = t("无坐标，未能参与按天区分组")
            elif n_nc:
                _ns2["note"] = (t("%d 帧无坐标 + %d 帧按「孤立尺寸」排除，未参与分组")
                             % (n_nc, len(st) - n_nc))
            else:
                _ns2["note"] = (t("%d 帧按「孤立尺寸」排除（疑似外部软件的中间文件），"
                             "未参与分组") % len(st))
            stray.append(_ns2)
    return out + stray


# --------------------------------------------------------------------------- #
# 手动合并 / 拆分（v3.1.58，用户 2026-10-18 定）
#
# 背景：分组是程序按「尺寸 → 滤镜 → 位移」自动算的，但真实拍摄里同一片天区
# 可能「上半夜拍 A 构图、下半夜挪了半个画幅」，或者反过来 —— 自动分组给出的
# 片数不一定合用户心意。用户口径：「这个功能是给用户更自由的对原始帧组进行
# 划分」。于是给两把刀：**合并**（多组 → 一组）、**拆分**（一组 → N 组）。
#
# 三条口径都是用户当场定的：
#   ① 拆分依据 = **按坐标聚簇**（不是按日期、不是平均分帧数）；
#   ② 重扫即覆盖 —— 手动结果只落在 `proj["sessions"]`，点「扫描 / 重新分组」
#      会按坐标重算全部，界面在操作后必须提示这一句；
#   ③ 合并时**画幅或滤镜不一致就直接拒绝**（界面据此把「合并」按钮置灰）。
#      理由与三级分组同源：混画幅叠出来画布取并集、成品边缘出黑边。
# --------------------------------------------------------------------------- #
def _session_from_frames(base, frames, suffix=""):
    """按帧清单重算一个分组的派生字段（拆分 / 合并共用）。

    只重算「跟着帧走」的四项：`count`、`date`（首尾区间）、`dir` / `open_dir`
    （单目录写真路径，跨目录写成「A 等 N 个文件夹」概览串）、`note`（清空，由
    调用方按语义重新写）。画幅 / 滤镜 / 曝光 / 增益 / 温度**沿用 base** —— 合并
    时 base 已是帧数最多的那组，拆分时 base 就是原组，两者都天然一致。

    `id` 加后缀避免与原来那一组撞号；`ra` / `dec`（质心）**丢掉**：既然成员变了，
    留着旧质心只会误导下游，宁可不给。
    """
    _ns = dict(base)
    _ns["id"] = "%s%s" % (base.get("id") or "s", suffix)
    _ns["frames"] = frames
    _ns["count"] = len(frames)
    _ns.pop("ra", None)
    _ns.pop("dec", None)
    dates = sorted({str(f.get("date") or "") for f in frames if f.get("date")})
    if dates:
        _ns["date"] = (dates[0] if len(dates) == 1
                     else "%s~%s" % (dates[0], dates[-1]))
    dirs = []
    for f in frames:
        d = os.path.dirname(str(f.get("path") or ""))
        if d and d not in dirs:
            dirs.append(d)
    if len(dirs) == 1:
        _ns["dir"] = dirs[0]
    elif len(dirs) > 1:
        _ns["dir"] = t("%s 等 %d 个文件夹") % (dirs[0], len(dirs))
    else:
        _ns["dir"] = ""
    _ns["open_dir"] = dirs[0] if dirs else ""
    _ns["note"] = ""
    return _ns


_EDIT_RE = re.compile(r"^(手动合并 \d+ 组|手动拆分[^，]*)")


def _is_stray_row(s):
    """这一行是不是「没参与分组」的杂项（无坐标 / 孤立尺寸）—— 编号时跳过。"""
    if not isinstance(s, dict):
        return True
    if s.get("stray"):
        return True
    n = str(s.get("note") or "")
    return n.startswith(t("无坐标")) or (t("未参与分组") in n)


def renumber_sessions(sess):
    """按**当前行序**重写每组的备注（v3.1.63）→ 同一个列表（原地改）。

    为什么需要：备注以前是「分组那一刻」写死的一句话 —— 自动分组写
    「第7片 / 共11片」，手动合并写「手动合并 2 组，共 709 帧」，手动拆分写
    「手动拆分：第3组 / 共3组」。而漂移图的组号是**按当前行序现算**的，于是合并 /
    拆分之后两边必然对不上（用户 2026-10-18 实测：备注还写着「共 11 片」，图上
    是「组4」）。现在统一走这一个出口：

      · 编号 = 帧组表从上到下的顺序，与漂移图组号**同一个序、同一个叫法**；
      · 只剩一组 → 仍写「单天区」，不硬凑「第1片 / 共1片」（v3.1.14 的口径）；
      · **只写编号**（v3.1.200）：画幅×滤镜、RA/DEC、帧数、合并来历一律不进备注，
        那几项各有自己的列 / 图，备注列留给「第几片 + 是否堆栈过」；
      · 「未参与分组」的杂项行不参与编号，保留它自己的说明。

    Args:
        sess: `proj["sessions"]`（list[dict]），允许混入非 dict。

    Returns:
        同一个 list（成员对象被原地改写；非 dict 原样留在原位）。
    """
    if not sess:
        return sess
    rows = [s for s in sess if isinstance(s, dict)]
    # v3.1.234：外来堆栈成品**不占片号**（用户 2026-12-13「不留成品组」）——
    # 它不是一个天区片，混进「第 N 片 / 共 M 片」会让真实片号整体错位。
    groups = [s for s in rows
              if not _is_stray_row(s) and not s.get("foreign_stack")]
    for s in rows:
        if s.get("foreign_stack"):
            s["note"] = ""
    total = len(groups)
    for k, s in enumerate(groups, 1):
        # v3.1.63：老项目没有 `edit` 字段，但旧备注开头就写着来历（「手动合并 2 组」
        # /「手动拆分：…」）—— 先把这段搬到 `edit`，再重写备注，否则用户升级后
        # 第一次打开项目，来历就凭空消失了。
        if not s.get("edit"):
            _old = str(s.get("note") or "")
            _m = _EDIT_RE.match(_old)
            if _m:
                s["edit"] = _m.group(1)
        # v3.1.200：备注**只留编号**（用户 2026-12-02：「备注的文字太多了，像素大小
        # 的去掉、LP IR 去掉、帧数也不需要，只第几片共几片」）。画幅 / 滤镜是独立列、
        # 帧数在「帧数」列、坐标看漂移图，都不丢；「是否堆栈过」由界面追加在这句后面。
        if total < 2:
            s["note"] = t("单天区")
        else:
            s["note"] = t("第%d片 / 共%d片") % (k, total)
    return sess


def _size_text_of_session(s):
    """分组画幅短串（`size_text`；老数据没有就用 `size_key` 现拼）—— 合并校验用。"""
    v = str(s.get("size_text") or "").strip()
    if v:
        return v
    sk = s.get("size_key")
    if isinstance(sk, (tuple, list)) and len(sk) >= 2 and sk[0] and sk[1]:
        try:
            return "%d×%d" % (int(sk[0]), int(sk[1]))
        except (TypeError, ValueError):
            return ""
    return ""


def merge_sessions(sessions, indices):
    """把选中的几个分组**并成一组**（v3.1.58）→ `(新 sessions, 错误串)`。

    错误串非空 = 不能合并，**文案直接给用户看**（界面把它挂到按钮的悬停提示）。
    位置＝被选组里最靠前的那个（不改变其余组的先后）；属性取帧数最多的那组；
    同一帧若被算进两个组，只保留一份。硬盘上的原始文件一个都不动。
    """
    sess = [s for s in (sessions or []) if isinstance(s, dict)]
    try:
        idx = sorted({int(i) for i in (indices or [])})
    except (TypeError, ValueError):
        idx = []
    idx = [i for i in idx if 0 <= i < len(sess)]
    if len(idx) < 2:
        return list(sess), t("至少要选 2 个分组才能合并")

    picked = [sess[i] for i in idx]
    # 画幅 / 滤镜一致性：优先零 IO 取（session 里存的），老项目没存就**读每组第一帧**
    # 的 FITS 头（`group_key_of_frame` 本来就是这个兜底口径，见其文档）。
    keys = []
    for s in picked:
        fr = s.get("frames") or []
        try:
            keys.append(group_key_of_frame(fr[0]) if fr else (0, 0, ""))
        except Exception:
            keys.append((0, 0, ""))
    sizes = sorted({"%d×%d" % (k[0], k[1]) for k in keys if k[0] and k[1]})
    filts = sorted({(str(k[2] or "") or str(s.get("filter") or "")).strip()
                    for k, s in zip(keys, picked)})
    if len(sizes) > 1:
        return list(sess), (t("画幅不同（%s）—— 混在一起叠，画布会取并集、"
                            "成品边缘出现黑边，请分别叠。") % " / ".join(sizes))
    if len(filts) > 1:
        return list(sess), (t("滤镜不同（%s）—— 混在一起叠会把两种滤镜的帧"
                            "混着平均，请分别叠。")
                            % " / ".join(f or t("未标注") for f in filts))

    base = max(picked, key=lambda s: len(s.get("frames") or []))
    frames, seen = [], set()
    for s in picked:
        for f in (s.get("frames") or []):
            fr = dict(f) if isinstance(f, dict) else {"path": str(f)}
            k = _frame_key(fr.get("path") or "")
            if k and k in seen:
                continue              # 同一帧被算进两组时只留一份
            if k:
                seen.add(k)
            frames.append(fr)
    frames.sort(key=lambda x: str(x.get("path") or ""))
    merged = _session_from_frames(base, frames, suffix="_mg")
    # v3.1.63：来历写进 `edit`，备注统一由 `renumber_sessions()` 生成 ——
    # 编号必须跟在帧组表里的位置走，否则合并后「第几片」和漂移图对不上。
    merged["edit"] = t("手动合并 %d 组") % len(picked)

    out = []
    for i, s in enumerate(sess):
        if i == idx[0]:
            out.append(merged)
        elif i in idx:
            continue
        else:
            out.append(s)
    return renumber_sessions(out), ""


def split_session_into(session, n_groups, tol_pct=None):
    """把一个分组**按坐标切成 n_groups 组**（v3.1.58）→ `(新分组列表, 错误串)`。

    口径（用户选定「按坐标聚簇」）：先用当前门槛聚出**自然簇**（与「重新分组」
    同一条 `cluster_by_pointing`、同样的完整链接判据），再按数量调整 ——
    · 自然簇比 N 多 → 反复把**质心最近**的两簇并掉；
    · 自然簇比 N 少 → 反复把**跨度最大**的簇沿主轴按中位数二分。
    这样尽量尊重天区之间的自然间隙，只在数量对不上时才人为切；与「按帧数平均
    分」的区别是：同片天区的帧不会被硬切到两组去。

    读不到坐标的帧**不丢**：全部并进第 1 组。返回的顺序按各簇质心 RA 升序。
    """
    if not isinstance(session, dict):
        return [], t("没有选中分组")
    try:
        n = int(n_groups)
    except (TypeError, ValueError):
        return [], t("组数不对")
    frames = [dict(f) if isinstance(f, dict) else {"path": str(f)}
              for f in (session.get("frames") or [])]
    if n < 2:
        return [], t("至少要拆成 2 组")
    if len(frames) < n:
        return [], t("这个分组只有 %d 帧，拆不出 %d 组") % (len(frames), n)

    pts, no_coord, fov = [], [], (0.0, 0.0)
    for f in frames:
        p = f.get("path")
        try:
            ra, dec, fx, fy = pointing_of_frame(f) if p else (None, None, 0, 0)
        except Exception:
            ra, dec, fx, fy = None, None, 0, 0
        if ra is None or dec is None:
            no_coord.append(f)
            continue
        pts.append((ra, dec, p))
        if fx and fy and fov[0] <= 0:
            fov = (float(fx), float(fy))
    if len(pts) < n:
        return [], t("能读到坐标的只有 %d 帧，拆不出 %d 组") % (len(pts), n)

    pts.sort(key=lambda t: (t[0], t[1], t[2]))
    ratio = normalize_pointing_tol(tol_pct) / 100.0
    hx, hy = ((fov[0] * ratio, fov[1] * ratio) if fov[0] > 0
              else (DEFAULT_HALF_FOV_DEG * ratio, DEFAULT_HALF_FOV_DEG * ratio))
    try:
        clusters = [list(c) for c in cluster_by_pointing(pts, hx, hy) if c]
    except Exception:
        clusters = []
    if not clusters:
        clusters = [[p for _ra, _de, p in pts]]

    xy = dict((p, (ra, dec)) for ra, dec, p in pts)
    fx0 = fov[0] if fov[0] > 0 else DEFAULT_HALF_FOV_DEG * 2.0
    fy0 = fov[1] if fov[1] > 0 else DEFAULT_HALF_FOV_DEG * 2.0

    def _stats(cl):
        ras = [xy[p][0] for p in cl if p in xy]
        decs = [xy[p][1] for p in cl if p in xy]
        return (sum(ras) / len(ras) if ras else 0.0,
                sum(decs) / len(decs) if decs else 0.0,
                (max(ras) - min(ras)) if ras else 0.0,
                (max(decs) - min(decs)) if decs else 0.0)

    # 碎片保护：自然簇里偶尔会有「1~2 帧」的离群小簇（一帧坐标偏了 / 一张试拍）。
    # 若留着它去凑数量，用户会看到「1 帧 + 106 帧」这种没用的拆分 —— **实测
    # NGC 7000 的 107 帧拆 2 组就是这样**。先把远小于平均值的小簇并进最近的簇，
    # 再谈「多了合并 / 少了二分」。
    if len(clusters) > 1:
        min_keep = max(2, int(len(pts) / float(n * 4)))
        changed = True
        while changed and len(clusters) > 1:
            changed = False
            small = [i for i, c in enumerate(clusters) if len(c) < min_keep]
            if not small:
                break
            i = min(small, key=lambda k: len(clusters[k]))
            ci = _stats(clusters[i])
            best, j = None, None
            for k, c in enumerate(clusters):
                if k == i:
                    continue
                ck = _stats(c)
                d = (((ci[0] - ck[0]) / fx0) ** 2
                     + ((ci[1] - ck[1]) / fy0) ** 2)
                if best is None or d < best:
                    best, j = d, k
            if j is None:
                break
            # v3.1.65：**先合并再 pop**。原来写的是 `clusters[j] = clusters[j]
            # + clusters.pop(i)` —— Python 先算右边：pop(i) 之后列表长度 -1，
            # 若 j > i，下标 j 已经越界 → IndexError，被外面的 `except` 吞掉，
            # 表现为「点了拆分没反应」。按「先加后删」写，两种相对顺序都对。
            clusters[j] = clusters[j] + clusters[i]
            clusters.pop(i)
            changed = True

    # 多了 → 合并质心最近的两簇（距离按视场归一，免得高纬 RA 被放大）
    while len(clusters) > n:
        best, pair = None, None
        for i in range(len(clusters)):
            ci = _stats(clusters[i])
            for j in range(i + 1, len(clusters)):
                cj = _stats(clusters[j])
                d = (((ci[0] - cj[0]) / fx0) ** 2
                     + ((ci[1] - cj[1]) / fy0) ** 2)
                if best is None or d < best:
                    best, pair = d, (i, j)
        if pair is None:
            break
        i, j = pair
        clusters[i] = clusters[i] + clusters.pop(j)

    # 少了 → 二分跨度最大的那一簇（成员至少 2 个）
    while len(clusters) < n:
        k, best_span = None, -1.0
        for i, cl in enumerate(clusters):
            if len(cl) < 2:
                continue
            _cx, _cy, sx, sy = _stats(cl)
            span = max(sx / fx0, sy / fy0)
            if span > best_span:
                k, best_span = i, span
        if k is None:
            break
        cl = clusters[k]
        _cx, _cy, sx, sy = _stats(cl)
        axis = 0 if (sx / fx0) >= (sy / fy0) else 1
        cl = sorted(cl, key=lambda p: xy.get(p, (0.0, 0.0))[axis])
        mid = len(cl) // 2
        clusters[k] = cl[:mid]
        clusters.insert(k + 1, cl[mid:])

    clusters = [c for c in clusters if c]
    if len(clusters) < 2:
        return [], (t("这个分组的帧都挤在同一片天区，按坐标拆不开"
                    "（门槛内没有自然间隙）——可以调大「天区门槛」后重试。"))

    clusters.sort(key=lambda cl: _stats(cl)[0])
    frame_of = {}
    for f in frames:
        frame_of.setdefault(f.get("path"), f)

    out = []
    for k, cl in enumerate(clusters):
        fr = [frame_of[p] for p in cl if p in frame_of]
        if k == 0:
            fr.extend(no_coord)       # 读不到坐标的帧不丢，并进第 1 组
        if not fr:
            continue
        _ns = _session_from_frames(session, fr, suffix="_sp%d" % (k + 1))
        # v3.1.63：拆完由 `renumber_sessions()` 统一编号（备注里的「第几片」
        # 必须等于它在帧组表里的位置，漂移图也是按这个位置报「第N片」）。
        _ns["edit"] = t("手动拆分（拆成 %d 组）") % len(clusters)
        out.append(_ns)
    if len(out) < 2:
        return [], t("拆分失败：分出来的帧不足以组成两组")
    return renumber_sessions(out), ""


_PT_ID_RE = re.compile(r"_pt\d+$")

# --------------------------------------------------------------------------- #
# 分组算法版本（v3.1.14）
#
# 只要「分组规则」或「分桶/聚簇实现」有任何改动，就把这里 +1。项目里记着
# 「上次算分组用的是哪版算法」(`proj["group_algo"]`)：
#   · 记的版本 ≠ 当前版本 → 用户下次点「扫描」或「重新分组」时补算一次；
#   · 一致 → 照旧一个字节都不读盘。
# 为什么需要它：分组结果只在点按钮时才落盘，而算法会升级 —— 老项目里存着
# 旧算法算出来的组（实测 NGC 1499 存着旧版 6 片，其中一组把 LP 750 帧与
# IRCUT 192 帧粘在一起，新版该是 7 片；hudie2-1 存着 3 个拍摄批次，新版该是
# 1 片），没这个版本号就永远等不到校正。
# 2026-10-16.v1：`cluster_by_pointing` 由单链（与任一成员够近即归入）改为完整
# 链接（组内跨度 < 半视场）。NGC 1499 马赛克 tol=14% 时，旧算法把跨度 1.52° 的
# 2351 帧并成一片（成品两套覆盖叠在一起），新算法按面板正确切开。老项目一律
# 需要重算一次 → 所以必须换号，不能沿用旧值。
# 2026-10-23.v1：判据由「X 与 Y 各判 < 对应半视场」改为「组内中心点最大距离 <
# **短边**视场 × 门槛%」。原因：帧是长方形（Seestar 2160×3840 → 2.24°×3.99°），
# 旧判据在 50% 时横向只允许 1.12°、纵向却允许 1.99°（松 1.78 倍），NGC 7000
# 马赛克因此把相邻面板（纵向差 1.45°）并进一片，成品画布 2782×5441、边界台阶、
# 背景灰亮。老项目同样要重算 → 换号。
# 注意：只有**真跑过 `split_sessions_by_pointing` 并落盘**的地方才写它；
# 扫描出来的「原始批次」不算（那是没归并过的中间态）。
# --------------------------------------------------------------------------- #
GROUP_ALGO = "2026-12-14.v4"   # v3.1.236：+1 —— 收帧去重（`X(1).fit` 与 `X.fit` 只收一份）
                            #   （`coord_fix`），修正量与门槛同量级时必须重算分组


def needs_regroup(proj):
    """这个项目要不要用当前算法补算一次分组（v3.1.14）。

    判据只有一条：项目里记的 `group_algo` 与 `GROUP_ALGO` 是否一致。
    没扫描过（没有 sessions）→ 不用算；老项目没记过 → 要算一次。
    """
    proj = proj or {}
    sess = [s for s in (proj.get("sessions") or []) if isinstance(s, dict)]
    if not sess:
        return False
    return str(proj.get("group_algo") or "") != GROUP_ALGO


def is_pointing_regrouped(sessions):
    """sessions 是否已经是「按天区重组」的产物（组 id 形如 `<原id>_pt<N>`）。

    ⚠️ 这是**弱判据**，只用来做粗看（例如日志/排查），判断「要不要补算」请用
    `needs_regroup(proj)` —— 它比 id 后缀可靠：旧算法算出来的结果 id 同样是
    `_pt` 结尾（实测 NGC 1499 就是），拿 id 判会漏掉该校正的项目。
    """
    sess = [s for s in (sessions or []) if isinstance(s, dict)]
    if not sess:
        return True
    for s in sess:
        sid = str(s.get("id") or "")
        if _PT_ID_RE.search(sid) or sid.endswith("_nc"):
            continue
        return False
    return True


def split_frames_into_folders(sessions, log=None):
    """把多指向的帧组**在硬盘上**分到不同子文件夹（v3.0.61）。

    用户口径：把不同目标的帧放进不同文件夹。做法是在该组所在目录下建
    `pointing_1` / `pointing_2` …，把帧 `os.replace` 进去（同盘移动，不复制）。
    **调用方必须已经让用户确认过** —— 移动位置会让已有的堆栈记录对不上，
    用户明确说「不用管记录对不对得上」。

    返回 (移动数, 新 sessions, 错误信息)。任何一步失败都停下并回报。
    """
    moved = 0
    err = ""
    out = []
    for s in (sessions or []):
        if not isinstance(s, dict) or len(s.get("frames") or []) < 2:
            out.append(s)
            continue
        rep = detect_pointing_split(s.get("frames") or [])
        if not rep.get("has_split"):
            out.append(s)
            continue
        base_dir = s.get("dir") or ""
        # 拆分标记（`...#2`）不是真目录，取第一个帧的实际目录更稳
        if not base_dir or "#" in base_dir:
            for f in (s.get("frames") or []):
                d = os.path.dirname((f or {}).get("path") or "")
                if d:
                    base_dir = d
                    break
        if not base_dir or not os.path.isdir(base_dir):
            out.append(s)
            continue
        by_path = {}
        for f in (s.get("frames") or []):
            if isinstance(f, dict) and f.get("path"):
                by_path[_frame_key(f["path"])] = f
        groups = []
        for i, cl in enumerate(rep.get("clusters") or [], 1):
            fr = [dict(by_path[k]) for k in
                  (_frame_key(p) for p in (cl.get("paths") or [])) if k in by_path]
            if fr:
                groups.append((i, fr))
        if len(groups) < 2:
            out.append(s)
            continue
        for i, fr in groups:
            sub = os.path.join(base_dir, "pointing_%d" % i)
            try:
                os.makedirs(sub, exist_ok=True)
            except OSError as exc:
                err = t("建目录失败：%s") % exc
                out.append(s)
                break
            newfr = []
            for f in fr:
                src = f.get("path")
                dst = os.path.join(sub, os.path.basename(src))
                try:
                    if os.path.abspath(src) != os.path.abspath(dst):
                        os.replace(src, dst)
                        moved += 1
                    nf = dict(f)
                    nf["path"] = dst
                    newfr.append(nf)
                except OSError as exc:
                    err = t("移动失败：%s（%s）") % (src, exc)
                    newfr.append(f)
            if newfr:
                _ns = dict(s)
                _ns["id"] = "%s_p%d" % (s.get("id") or "s", i)
                _ns["frames"] = sorted(newfr, key=lambda x: x.get("path") or "")
                _ns["count"] = len(_ns["frames"])
                _ns["dir"] = sub
                _ns["note"] = t("已按指向分入 pointing_%d") % i
                out.append(_ns)
            if err:
                break
        if log and not err:
            log(t("已按指向拆分 %d 组，移动 %d 帧") % (len(groups), moved))
    return moved, out, err


def move_sessions_into_folders(sessions, log=None):
    """把每个分组的帧移进它**所在目录**下的 `g<N>` 子文件夹（v3.1.138）。

    用户方案（2026-10-27）：`1 葛\\lights\\xxx.fit` → `1 葛\\lights\\g1\\xxx.fit`。
    落在 `lights` 下面而不是素材根下面，所以「拍摄者＝相对素材根的第一级目录」
    （`stackresult._photographer_of`）不受影响；帧类型 light/dark 只看文件名与
    FITS 头（`frames._detect_kind`），也不受影响。

    ⚠️ 这是**移动**，不可撤销 —— 调用方必须让用户确认过。
    ⚠️ 中途失败时**已移动的帧照样算数**：返回的 `new_sessions` 里它们的路径已经
    更新，调用方必须用它覆盖 `proj["sessions"]`，否则项目里会留下指向旧路径的死记录。

    Args:
        sessions: `proj["sessions"]`。
        log: 可选回调（`str -> None`）。

    Returns:
        `(moved, new_sessions, rows, err)`；`rows` 是清单
        `[(天区标签, 原路径, 新路径)]`，供调用方落一份 CSV 追溯。
    """
    moved = 0
    rows = []
    out = []
    err = ""
    ss = list(sessions or [])
    for gi, s in enumerate(ss, 1):
        if not isinstance(s, dict):
            out.append(s)
            continue
        tag = "g%d" % gi
        newfr = []
        for f in (s.get("frames") or []):
            if not isinstance(f, dict):
                continue
            src = str(f.get("path") or "")
            nf = dict(f)
            if not src or not os.path.isfile(src):
                newfr.append(nf)          # 已不在盘上：原样留着，不制造假路径
                continue
            base_dir = os.path.dirname(src)
            # ★★ v3.1.141：基准目录要**逐层退掉已经存在的 g<N>**。
            #   ① 重新分组后组号会变（原来躺在 g1 的帧现在属于第 2 组），旧代码把目标
            #      算成 `g1\g2` → 又套一层。用户 2026-10-27 在 NGC 5907 实测：
            #      项目里出现了 `g1/g2`、`g1/g3`、`g2/g1` 三层。
            #   ② 已经套过的那几层也靠这个循环退回素材目录 —— 再点一次整理就能自动归位。
            _up = base_dir
            while _up:
                _leaf = os.path.basename(_up.rstrip("\\/"))
                if not re.match(r"^g\d+$", _leaf, re.I):
                    break
                _parent = os.path.dirname(_up.rstrip("\\/"))
                if not _parent or _parent == _up:
                    break
                _up = _parent
            base_dir = _up or base_dir
            sub = os.path.join(base_dir, tag)
            # 幂等：目标就是现在这一层 → 不动（也不能再套）
            if os.path.normcase(os.path.dirname(src)) == os.path.normcase(sub):
                newfr.append(nf)
                continue
            try:
                os.makedirs(sub, exist_ok=True)
            except OSError as exc:
                err = t("建目录失败：%s（%s）") % (sub, exc)
                break
            dst = os.path.join(sub, os.path.basename(src))
            if os.path.exists(dst):
                # 同目录里已有同名文件（不同日期目录撞名）→ 加序号，绝不覆盖
                stem, ext = os.path.splitext(os.path.basename(src))
                k = 2
                while os.path.exists(dst):
                    dst = os.path.join(sub, "%s_%d%s" % (stem, k, ext))
                    k += 1
            try:
                try:
                    os.replace(src, dst)      # 同盘：原子移动，不复制
                except OSError:
                    shutil.move(src, dst)     # 跨盘兜底（复制 + 删源）
            except Exception as exc:
                err = t("移动失败：%s（%s）") % (src, exc)
                break
            moved += 1
            nf["path"] = dst
            newfr.append(nf)
            rows.append((tag, src, dst))
        _ns = dict(s)
        _ns["frames"] = newfr
        _ns["count"] = len(newfr)
        # ★★ v3.1.142：`dir` / `open_dir` 必须**跟着重算** —— 它们原来是扫描时算的，
        #   整理到 g<N> 之后就不对了：表里「目录」那列会一直显示整理前的旧目录
        #   （用户 2026-10-27 实测：硬盘已经是 g1/g2/g3 平级，表里却显示 g2/g1/g1）。
        _dirs = []
        for _f in newfr:
            _d = os.path.dirname(str(_f.get("path") or ""))
            if _d and _d not in _dirs:
                _dirs.append(_d)
        if len(_dirs) == 1:
            _ns["dir"] = _dirs[0]
        elif len(_dirs) > 1:
            _ns["dir"] = t("%s 等 %d 个文件夹") % (_dirs[0], len(_dirs))
        else:
            _ns["dir"] = ""
        _ns["open_dir"] = _dirs[0] if _dirs else ""
        if not err:
            _ns["note"] = t("已整理到 %s 子文件夹") % tag
        out.append(_ns)
        if err:
            out.extend(ss[gi:])           # 剩下的组原样接上（别再动）
            break
    if log:
        log(t("按天区整理：移动 %d 帧") % moved + (t("（中断：%s）") % err if err else ""))
    return moved, out, rows, err
