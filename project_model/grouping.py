# -*- coding: utf-8 -*-
"""project_model.grouping —— 尺寸剔除、坐标位移分组、三级分组与拆分。

（自原单文件 `project_model.py` 拆分而来；对外接口由包 `__init__` 统一再导出。）
"""
import math
import os
import re

from .frames import read_fits_cards
from .paths import SETTINGS_ISOLATED_SIZE_MAX_N, load_settings, save_settings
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

    返回值是**视场的比例**（0.5 = 半个视场）——直接喂给 `cluster_by_pointing`
    的 hx / hy 即可（那里本来就是「半视场」语义）。
    """
    pct = normalize_pointing_tol((proj or {}).get("pointing_tol_pct")
                                 if isinstance(proj, dict) else None)
    r = pct / 100.0
    return r, r


# --------------------------------------------------------------------------- #
# 素材增减比对 / 门槛改动判断（v3.1.3）——「扫描」与「重新分组」两个按钮的判据
# --------------------------------------------------------------------------- #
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


def _fov_from_cards(cards, w=0, h=0):
    """由帧头光学参数算视场 → (fx_deg, fy_deg)；算不出返回 (0.0, 0.0)。

    需要 FOCALLEN（mm）+ XPIXSZ（μm）+ 画幅像素数。缺任一项就算不出来。
    """
    try:
        foc = float((cards.get("FOCALLEN") or "0").split("/")[0])
        px = float((cards.get("XPIXSZ") or cards.get("PIXSIZE") or "0")
                   .split("/")[0])
    except (TypeError, ValueError, AttributeError):
        return 0.0, 0.0
    if foc <= 0 or px <= 0 or w <= 0 or h <= 0:
        return 0.0, 0.0
    scale = 206.264806 * px / foc           # arcsec / px
    return w * scale / 3600.0, h * scale / 3600.0


def frame_pointing(path):
    """读一帧的指向 → (ra_deg, dec_deg, fov_x, fov_y)；读不到返回 (None, None, 0, 0)。

    RA/DEC 是帧头的**图像中心坐标**（实测 ZWO Seestar 会给）。部分设备的
    RA/DEC 只有赤经赤纬、没有画幅信息，此时视场返回 0（交给调用方兜底）。
    """
    try:
        cards = read_fits_cards(path)
    except Exception:
        return None, None, 0.0, 0.0
    if not cards:
        return None, None, 0.0, 0.0

    def _v(*keys):
        for k in keys:
            s = (cards.get(k) or "").split("/")[0].strip().strip("'\"")
            if s:
                try:
                    return float(s)
                except ValueError:
                    continue
        return None

    ra = _v("RA", "OBJCTRA", "CRVAL1")
    dec = _v("DEC", "OBJCTDEC", "CRVAL2")
    if ra is None or dec is None:
        return None, None, 0.0, 0.0
    try:
        w = int(float((cards.get("NAXIS1") or "0").split("/")[0]))
        h = int(float((cards.get("NAXIS2") or "0").split("/")[0]))
    except (TypeError, ValueError):
        w = h = 0
    fx, fy = _fov_from_cards(cards, w, h)
    return ra, dec, fx, fy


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


def cluster_by_pointing(points, half_fov_x, half_fov_y):
    """按指向把帧聚簇（v3.0.61 引入；**v3.1.34 判据换成「完整链接」**）。

    points: [(ra, dec, path), ...]
    判据：与**簇内所有成员**的 X 与 Y 方向偏移**都** < 对应半视场 → 才能归入该簇。
    等价说法（本实现用的就是它）：**簇内坐标跨度 < hx / hy**。两个方向都要满足
    （**与**关系）——任一方向超出半视场就说明视角移动超过半个画幅，属于不同指向。
    用户口径：「X 方向或 Y 方向只要有一个方向位移超过一半视场」即为马赛克移动
    （阈值由帧头光学参数现算，见 detect_pointing_split）。

    ⚠️ **v3.1.34 之前是「与簇内任一成员够近即归入」的单链（连接式）聚簇**：顺着一串
    慢慢漂移的帧，能把**头尾指向差 1° 以上**的两片串进同一簇。NGC 1499 马赛克项目
    实测：两片相邻面板被并进同一片，成品 PNG 白茫茫、FITS 里出现**边界笔直**的大块
    背景不均（正是「两套覆盖叠在一起」）。当时门槛已收到默认值的 1/3.5（14% vs 50%）
    仍然串 —— 所以**不是门槛太松，是判据天生有缺陷**。换成完整链接后，同一批 6109 帧
    的分组与「按面板切」的真值一致（见 `PROJECT_MAP.md` §8.1 / 当日日志）。

    实现用「簇内跨度」而不是逐成员比一遍：跨度 < h 与「所有两两偏移都 < h」等价
    （赤经按 cos δ 折算，两者只差 δ 的二阶项，量级 1e-5 相对误差），复杂度从
    O(n × Σ组内成员) 降到 O(n × 组数)。

    返回 [[path, ...], ...]，按簇内帧数降序。
    """
    hx = max(0.02, float(half_fov_x or DEFAULT_HALF_FOV_DEG))
    hy = max(0.02, float(half_fov_y or DEFAULT_HALF_FOV_DEG))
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
            # 加进去之后这一簇的跨度（X 方向折算成弧长，口径同 _ang_offsets_deg）
            span_x = (u_hi - u_lo) * math.cos(math.radians((d_lo + d_hi) / 2.0))
            if span_x < hx and (d_hi - d_lo) < hy:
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
    tol_pct: 位移门槛（视场的百分比，默认 50 = 半视场）。
    返回：
        {"has_split": bool,          # 是否检测到多组
         "n_clusters": int,
         "n_total": int,             # 能参与分组的帧数
         "n_no_coord": int,          # 读不到坐标的帧数
         "n_dropped": int,           # 被「孤立尺寸」剔掉的帧数
         "n_buckets": int,           # 前两级（尺寸/滤镜）不同的桶数
         "half_fov_x": float, "half_fov_y": float,   # 实际用的门槛（度）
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
        ra, dec, cfx, cfy = frame_pointing(p)
        if ra is None:
            no_coord.append(f)
            continue
        if cfx > 0 and fx <= 0:         # 拿第一帧能算出视场的作基准（仅供显示）
            fx, fy = cfx, cfy
        bk = _size_filter_key(p, f.get("filter"))
        rows.append((bk[0], bk[1], (bk[2], ra, dec, p, cfx, cfy)))

    src = "header" if fx > 0 else "default"
    hx, hy = ((fx * (tol_pct / 100.0), fy * (tol_pct / 100.0)) if fx > 0
              else (DEFAULT_HALF_FOV_DEG, DEFAULT_HALF_FOV_DEG))
    if not rows:
        return {"has_split": False, "n_clusters": 0, "n_total": 0,
                "n_no_coord": len(no_coord), "n_dropped": 0, "n_buckets": 0,
                "half_fov_x": hx, "half_fov_y": hy,
                "tol_pct": tol_pct, "fov_source": src, "clusters": [],
                "split_reason": "", "max_offset_px": 0}

    gres = group_frames(rows, tol_pct=tol_pct)
    groups = gres.get("groups") or []
    n_buckets = gres.get("n_buckets", 0)
    n_dropped = len(gres.get("dropped") or [])
    no_coord_n = len(no_coord) + len(gres.get("no_coord") or [])

    # 最大方向偏移（以「视场宽度」为 100% 的百分比，给人看的粗量）
    max_pct = 0
    all_pts = []
    for g in groups:
        for payload in g["points"]:
            # payload = (滤镜, ra, dec, path, fx, fy)
            if isinstance(payload, (tuple, list)) and len(payload) >= 3:
                all_pts.append((payload[1], payload[2]))
    if fx > 0 and len(all_pts) > 1:
        span = 0.0
        for i in range(len(all_pts)):
            for j in range(i + 1, len(all_pts)):
                dx, dy = _ang_offsets_deg(all_pts[i][0], all_pts[i][1],
                                          all_pts[j][0], all_pts[j][1])
                span = max(span, dx, dy)
        if span > 0:
            max_pct = int(round(span / fx * 100))

    clusters = []
    for g in groups:
        paths_g = [x[3] for x in g["points"]]
        key = g.get("key")
        clusters.append({"count": len(paths_g), "paths": paths_g,
                         "ra": g.get("ra", 0.0), "dec": g.get("dec", 0.0),
                         "key": key,
                         "size_text": group_size_text(key)})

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
            "half_fov_x": hx, "half_fov_y": hy, "tol_pct": tol_pct,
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
    return {"size": "尺寸", "filter": "滤镜", "pointing": "位移"}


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

    `groups` 按帧数降序。**只有 1 桶且只有 1 簇**时也照常返回（是否「原样不动」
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
    groups.sort(key=lambda g: -len(g["points"]))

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
        try:
            return frame_pointing(p)
        except Exception:
            return None, None, 0.0, 0.0
    if isinstance(payload, (tuple, list)):
        # 两种形状都从「第一个字符串」开始区分：
        #   表格侧：(path, ra, dec, fx, fy) —— 首项是**路径**（带分隔符/后缀）
        #   一键执行侧：(滤镜, ra, dec, path, fx, fy) —— 首项是**滤镜名**（短、无路径符）
        if len(payload) >= 2 and isinstance(payload[0], str):
            head = payload[0]
            is_path = (os.path.sep in head or "/" in head
                       or head.lower().endswith((".fit", ".fits", ".fts",
                                                 ".tif", ".tiff", ".png",
                                                 ".jpg", ".raw")))
            if is_path:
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
        head = payload[0]
        if (os.path.sep in head or "/" in head
                or head.lower().endswith((".fit", ".fits", ".fts", ".tif",
                                          ".tiff", ".png", ".jpg", ".jpeg",
                                          ".raw"))):
            return head
        if len(payload) >= 4 and isinstance(payload[3], str):
            return payload[3]
    return ""


def suggest_pointing_tol(frames, min_pct=None, max_pct=None):
    """★ 按全部帧的位移分布**自动给一个门槛建议**（v3.1.2，C1「找最大断崖」法）。

    为什么：新建项目第一次扫描时用户根本不知道该填多少。与其让他猜，不如把
    全部帧的位移分布算出来，看它在哪个位置「断得最厉害」——那通常正是
    「同一片天区」与「另一片天区」之间的分界。

    算法（C1）：
      1. 逐帧读指向，先按统一入口 `group_frames()` 的**前两级**（尺寸 → 滤镜）
         分桶（同一桶内的帧才比位移，不同尺寸/滤镜的本来就会分开）；
      2. 每个桶内取「离该桶第一帧最远」的那帧的距离当**跨度**，把所有桶的跨度
         收成一个数列；
      3. 若跨度 ≤ 1 个（只有一片）→ 返回 None（**没必要给建议**，保持默认）；
      4. 把跨度升序排，找**相邻两跨度之间比值最大**的那个缝（断崖）；
         门槛建议 = 断崖下方那个跨度 **× 1.05**（留 5% 余量，别卡在分界线上），
         再折算成「视场百分比」；
      5. 夹到 `POINTING_TOL_MIN ~ POINTING_TOL_MAX`，并且**不小于
         默认值的一半**（避免噪声把小位移放大成极端小门槛）。

    frames: 帧 dict 列表。
    返回：建议的百分比 float，或 None（数据不足 / 只有一片 → 不给建议）。
    """
    rows = []
    for f in (frames or []):
        if not isinstance(f, dict):
            f = {"path": f}
        p = f.get("path")
        if not p:
            continue
        ra, dec, fx, fy = frame_pointing(p)
        if ra is None or dec is None or fx <= 0:
            continue
        bk = _size_filter_key(p, f.get("filter"))
        rows.append((bk[0], bk[1], (bk[2], ra, dec, p, fx, fy)))

    if len(rows) < 4:
        return None

    # 只按前两级分桶（位移这一级留着由建议值决定）
    buckets = {}
    for w, h, payload in rows:
        key = group_key_of(w, h, payload[0])
        buckets.setdefault(key, []).append(payload)

    # 每桶的「最大跨度（占视场宽度的百分比）」——同一桶内才比，避免跨尺寸乱比
    spans = []
    for key, pts in buckets.items():
        if len(pts) < 2:
            continue
        fov = next((p[4] for p in pts if p[4] > 0), 0.0)
        if fov <= 0:
            continue
        anchor = pts[0]
        far = 0.0
        for p in pts[1:]:
            dx, dy = _ang_offsets_deg(anchor[1], anchor[2], p[1], p[2])
            far = max(far, dx, dy)
        if far > 0:
            spans.append(far / fov * 100.0)

    if len(spans) < 2:
        return None

    spans.sort()
    # C1：找相邻比值最大的那道缝（断崖）
    best_gap_ratio = 0.0
    best_low = 0.0
    for i in range(len(spans) - 1):
        lo, hi = spans[i], spans[i + 1]
        if lo <= 0:
            continue
        ratio = hi / lo
        if ratio > best_gap_ratio:
            best_gap_ratio = ratio
            best_low = lo
    # 断崖不明显（相邻跨度都差不多，说明是连续漂移而非换片）→ 不给建议
    if best_gap_ratio < 1.6:
        return None

    pct = best_low * 1.05
    lo_lim = max(POINTING_TOL_MIN,
                 (min_pct if min_pct is not None
                  else DEFAULT_POINTING_TOL_PCT / 2.0))
    hi_lim = (max_pct if max_pct is not None else POINTING_TOL_MAX)
    pct = max(lo_lim, min(hi_lim, pct))
    return round(pct, 1)


def split_sessions_by_pointing(sessions, keep_together=None, tol_pct=None):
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
    for s in sess_list:
        if s.get("id") in keep or len(s.get("frames") or []) < 1:
            n_skip += 1
            continue
        for f in (s.get("frames") or []):
            if not isinstance(f, dict) or not f.get("path"):
                continue
            p = f["path"]
            k = _frame_key(p)
            ra, dec, cfx, cfy = frame_pointing(p)
            if ra is None or dec is None:
                n_no_coord += 1
                continue
            pts.append((ra, dec, p))
            frame_by_key[k] = dict(f)
            owner[k] = s
            bucket_of[k] = _size_filter_key(p, f.get("filter"))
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

    clusters.sort(key=len, reverse=True)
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
        t = dict(base)
        t["id"] = "%s_pt%d" % (base.get("id") or "s", i)
        # v3.1.8：质心另存字段 —— 一键执行侧直接读它写日志，不必再读一遍盘
        t["ra"] = ra_c
        t["dec"] = dec_c
        t["frames"] = fr
        t["count"] = len(fr)
        t["gain"] = fr[0].get("gain", base.get("gain"))
        t["temp"] = fr[0].get("temp", base.get("temp"))
        # v3.1.0：本片的画幅与滤镜（三级分组键）——表格据此新增「画幅」列，
        # 备注里也带一段，用户一眼看得出「这一片是什么尺寸 / 什么滤镜」。
        # v3.1.2：改从统一入口上取（`bucket_of` 是分桶键表，语义相同）。
        sk = bucket_of.get(_frame_key(fr[0]["path"]))
        t["size_key"] = sk
        size_txt = ("%d×%d" % (sk[0], sk[1])) if (sk and sk[0] and sk[1]) else ""
        filt_txt = (sk[2] if sk else "") or str(fr[0].get("filter") or "")
        t["size_text"] = size_txt
        # 滤镜 / 曝光：三级分组后**同组内必然一致**，取自簇内第一帧（比 base 准——
        # base 是「哪片先来算哪片」，可能与本片实际滤镜不符）。
        t["filter"] = filt_txt or base.get("filter")
        if fr and fr[0].get("exposure") is not None:
            t["exposure"] = fr[0].get("exposure")
        # 日期不再单值：给出跨度（首尾）
        dates = sorted({str(x.get("date") or "") for x in fr if x.get("date")})
        t["date"] = ("%s~%s" % (dates[0], dates[-1])
                     if len(dates) > 1 else (dates[0] if dates
                                             else base.get("date")))
        if len(dirs) == 1:
            t["dir"] = dirs[0]
        elif len(dirs) > 1:
            t["dir"] = "%s 等 %d 个文件夹" % (dirs[0], len(dirs))
        else:
            t["dir"] = base.get("dir") or ""
        # v3.0.62：跨文件夹的组，`dir` 是给人看的概览串（不是真路径）；
        # 另存 `open_dir` = 第一个真实文件夹，供右键「打开文件夹」用。
        t["open_dir"] = dirs[0] if dirs else (base.get("dir") or "")
        # v3.1.0：备注按「尺寸 → 滤镜」把分组规律写清楚（原来是 RA/DEC 为主）
        _tag = " / ".join([x for x in (size_txt, filt_txt) if x])
        # v3.1.14：只有一片天区时谈不上「第几片」——直接说清楚是单天区，
        # 免得表格备注里出现「第1片 / 共1片」这种别扭串。
        _single = (n_clusters < 2 and len(buckets) <= 1)
        if _single:
            t["note"] = (("单天区，%d 帧（%s；RA %.3f DEC %.3f）"
                          % (len(fr), _tag, ra_c, dec_c)) if _tag
                         else ("单天区，%d 帧（RA %.3f DEC %.3f）"
                               % (len(fr), ra_c, dec_c)))
        elif _tag:
            t["note"] = ("第%d片 / 共%d片，%d 帧（%s；RA %.3f DEC %.3f）"
                         % (i, n_clusters, len(fr), _tag, ra_c, dec_c))
        else:
            t["note"] = ("第%d片 / 共%d片，%d 帧（RA %.3f DEC %.3f）"
                         % (i, n_clusters, len(fr), ra_c, dec_c))
        out.append(t)

    # 5) 没有坐标的帧、被当「孤立加工产物」剔掉的帧、以及 keep 的组
    #    → 作为「未分组」附回，别丢帧（v3.1.0 起删除项也走这里）
    in_any = {_frame_key(p) for cl in clusters for p in cl}
    stray = []
    for s in sess_list:
        if s.get("id") in keep:
            stray.append(s)
            continue
        st = [dict(f) for f in (s.get("frames") or [])
              if isinstance(f, dict) and f.get("path")
              and _frame_key(f["path"]) not in in_any]
        if st:
            t = dict(s)
            t["id"] = "%s_nc" % (s.get("id") or "s")
            t["frames"] = st
            t["count"] = len(st)
            # v3.1.0：也让表格的「画幅」列有值（这组里可能有多种尺寸）
            szs = []
            for f in st:
                bk = _size_filter_key(f.get("path") or "", f.get("filter"))
                if bk[0] and bk[1]:
                    k = "%d×%d" % (bk[0], bk[1])
                    if k not in szs:
                        szs.append(k)
            t["size_text"] = (szs[0] if len(szs) == 1
                              else ("%d 种尺寸" % len(szs) if szs else ""))
            # 分别说清楚「为什么没进分组」：读不到坐标，还是被判为加工产物
            n_nc = sum(1 for f in st
                       if frame_pointing(f.get("path"))[0] is None)
            if n_nc == len(st):
                t["note"] = "无坐标，未能参与按天区分组"
            elif n_nc:
                t["note"] = ("%d 帧无坐标 + %d 帧按「孤立尺寸」排除，未参与分组"
                             % (n_nc, len(st) - n_nc))
            else:
                t["note"] = ("%d 帧按「孤立尺寸」排除（疑似外部软件的中间文件），"
                             "未参与分组" % len(st))
            stray.append(t)
    return out + stray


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
# 注意：只有**真跑过 `split_sessions_by_pointing` 并落盘**的地方才写它；
# 扫描出来的「原始批次」不算（那是没归并过的中间态）。
# --------------------------------------------------------------------------- #
GROUP_ALGO = "2026-10-16.v1"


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
                err = "建目录失败：%s" % exc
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
                    err = "移动失败：%s（%s）" % (src, exc)
                    newfr.append(f)
            if newfr:
                t = dict(s)
                t["id"] = "%s_p%d" % (s.get("id") or "s", i)
                t["frames"] = sorted(newfr, key=lambda x: x.get("path") or "")
                t["count"] = len(t["frames"])
                t["dir"] = sub
                t["note"] = "已按指向分入 pointing_%d" % i
                out.append(t)
            if err:
                break
        if log and not err:
            log("已按指向拆分 %d 组，移动 %d 帧" % (len(groups), moved))
    return moved, out, err
