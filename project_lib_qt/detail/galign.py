"""project_lib_qt.detail.galign —— 按**画面内容**校准各片成品之间的相对位置。

★★ **v3.1.102 起已停用（界面不再调用，`groupmap_products()` 默认不应用）**。

停用原因（实测打脸，记清楚别再启用）：
  · 高度重叠的马赛克片（NGC 7000：19 片挤在 2.8°×3.3° 内）星场本身高度相似，两两匹配
    会**串到隔壁面板**，给出 1.4°~1.7° 的假位移；「重合星点多（100~280 颗）」也挡不住，
    因为这些片本来就真的重叠。
  · 把假位移套上去，反而把本来对得上的图拼乱：NGC 6960 校准后同一段面纱弧线出现在
    两个位置，而按帧头坐标只有一条（覆盖式叠加下目视对比过）。
  · 同时用 ±0.5° 小窗复测强边，头坐标的实测误差只有 **0.003°~0.26°**（3~250 px）——
    帧头本来就够准，不需要「校准」。
  · 结论：成品摆在哪，用帧头真值（§8.33/§8.34）+ 组框跟随即可；别再拿星点匹配去挪。

保留本文件是为了留档与可能的离线研究，**不要重新接回 `_groupmap_wire_products()`**。

## 为什么需要它（用户 2026-10-24 实测）

漂移图铺成品时，位置一直取成品头里的 `RA/DEC`（＝参考帧的指向）。这批 NGC 7000 的
22 片实测：头坐标与画面真实位置差 **0.05°~1.7°**（视场 2.24°×3.99°，1.7° 接近半个
画幅）。于是同一团暗星云在几个位置重复出现，怎么摆都拼不齐 —— 不是画框的错，是数据
源本身不准（相机写进文件头的指向 ≠ 实际拍到的画面中心）。

## 做法：马赛克拼接的第 ②③ 步（用户 2026-10-24 指定）

② **从画面反算位置**：每片提星点 → 与基准片的星点做「位移投票」求平移 → 用匹配上的
   星点对做二维刚体拟合（可选旋转）。不用星表、不连外网。
③ **投影到同一平面**：把结果换算成「以项目中心为原点的度坐标」，交给漂移图摆放；
   尺寸仍取成品头的真值（那是准的）。

④ 融合、⑤ 裁边**不做** —— 这里只解决「每片摆在哪」，不合成大图。

## 可靠性

三重门槛，任何一关不过就返回 `None`，调用方退回头坐标（宁可用粗的，不能摆错）：
  · 投票峰值 ≥ `MIN_VOTES`；
  · 平移后同位置星点数 ≥ `MIN_MATCH`；
  · 匹配残差中位数 ≤ `MAX_RMS`（度）。

跨设备（1080×1920 的 S30 与 2160×3840 的 S30 Pro）混拍也支持：星点一律先换算到**度**，
尺度差异在匹配前就消掉了；搜索窗按先验（头坐标差）圈定，不会匹配到天区外的假峰。
"""

from i18n import t  # i18n
import hashlib
import json
import math
import os

import numpy as np
from PySide6.QtGui import QImage, QImageReader

from project_model import config_dir

# —— 匹配参数（改动请同步 `ALGO` 版本号，缓存靠它失效）——
ALGO = "galign 2026-10-24.v6"
READ_SIDE = 1200          # 读图长边（星点匹配用不着全分辨率）
MIN_VOTES = 5             # 投票峰值下限（票＝同一平移量下的星点对数）
MIN_MATCH = 12            # 平移后重合的星点数下限（重叠小的马赛克片共同星本来就少）
STRONG_MATCH = 60         # 重合这么多就不必再看分布
SPREAD_X = 0.50           # 重合点在基准画面里的横向铺展下限（占画面宽比例）
SPREAD_Y = 0.45           # 纵向铺展下限
SPREAD_QUADS = 3          # 至少覆盖几个象限（假峰通常只有 1 个）
BIN_PX = 1.5              # 投票格边长（星点图像素）——星点提取误差约 1 px
MATCH_TOL_PX = 2.5        # 判「重合」的距离（星点图像素）
MAX_RMS_PX = 1.6          # 重合星点的残差中位数上限（星点图像素）
SEARCH_RADIUS = 1.8       # 在先验位置周围搜索的半径（度）——实测最大偏差 1.7°
MAX_RESID = 0.20          # 平差后某片的边残差中位数上限（度）≈ 190 px，超了就不用它
# ★★ v3.1.102：只采纳「强证据 + 位移显著」的匹配。
#    NGC 7000 实测：头坐标本来就准（强边测出来只差 0.02°~0.26°），而弱边会串到隔壁
#    面板、给出 1.4°/1.7° 的假位移 —— 照单全收反而把好好的马赛克拼坏（截图对比过：
#    「头坐标 + 覆盖」连续，「校准 + 覆盖」中间出现一块错位暗框）。
#    NGC 6960 反过来：位移 0.3°~1.7° 且重合 150~290 颗，是**真偏差**，必须修。
#    两个条件一起用能把两者分开：NGC7000 一条都过不了（位移太小），NGC6960 过 6 条。
MIN_SHIFT = 0.35          # 位移小于这个就认为「头坐标已经够准」，不动（度）≈ 340 px
STRONG_MATCH2 = 100       # 参与定位的重合星点下限
CLOSURE_TOL = 0.04        # 闭环自检容差（度）≈ 38 px —— 超过就算这条边与整体矛盾
STAR_SIGMA = 7.0          # 保留给旧接口（阈值现在走高通 + 逐级降档）
MAX_STARS = 900           # 每片最多提多少颗星（弱片要够多才能与别人对上）
MATCH_STARS = 600         # 两两匹配时最多用多少颗（全对全的代价是平方级）


def _read_gray(path, max_side=READ_SIDE):
    """读位图 → 灰度 float32（长边缩到 max_side）。

    用 `QImageReader.setScaledSize()` 让 Qt **解码阶段就缩** —— 成品 PNG 动辄
    2000×3800，整张读进来再缩既慢又占内存。读不出来返回 None。
    """
    try:
        rd = QImageReader(str(path))
        rd.setAutoTransform(True)
        size = rd.size()
        if not size.isValid() or size.width() <= 0 or size.height() <= 0:
            return None
        w, h = size.width(), size.height()
        k = max(w, h) / float(max_side)
        if k > 1.0:
            w, h = max(1, int(w / k)), max(1, int(h / k))
            rd.setScaledSize(size.__class__(w, h))
        img = rd.read()
    except Exception:
        return None
    if img is None or img.isNull():
        return None
    img = img.convertToFormat(QImage.Format_Grayscale8)
    w, h = img.width(), img.height()
    stride = img.bytesPerLine()
    buf = np.frombuffer(img.constBits(), np.uint8, count=stride * h)
    return buf.reshape(h, stride)[:, :w].astype(np.float32)


def _blur(a, r=3):
    """可分离盒式均值（边界用 np.roll 环绕，边缘几像素本来就要丢弃）。"""
    k = 2 * r + 1
    h = np.zeros_like(a)
    for d in range(-r, r + 1):
        h += np.roll(a, d, 1)
    h /= k
    v = np.zeros_like(h)
    for d in range(-r, r + 1):
        v += np.roll(h, d, 0)
    return v / k


def extract_stars(gray, max_pts=MAX_STARS):
    """灰度图 → 星点 (N,3)：x, y（像素）, 强度。按强度降序取前 max_pts 颗。

    ⚠️ 不能用「整幅中位数 + N×MAD」当阈值：成品 PNG 已经过 asinh 拉伸，星云占了
    一大片灰阶，MAD 被拉到 30~50，阈值冲到 300 以上，星点一个都检不出来（实测
    19 片里 15 片是 0 颗）。改成**先高通**（减掉局部的盒式均值），星点变成孤立的
    正峰、星云被压平，再按 MAD 定阈值；星点仍不够就把阈值一档一档降下来。
    """
    if gray is None or gray.size == 0:
        return np.zeros((0, 3), np.float32)
    hp = gray - _blur(gray, 3)
    med = float(np.median(hp))
    mad = float(np.median(np.abs(hp - med))) * 1.4826 + 1e-6
    mx = hp
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            if dx or dy:
                mx = np.maximum(mx, np.roll(np.roll(hp, dy, 0), dx, 1))
    local = hp >= mx
    b = 8
    local[:b] = local[-b:] = False
    local[:, :b] = local[:, -b:] = False
    peaks = None
    for sig in (6.0, 4.0, 3.0):
        cand = local & (hp > med + sig * mad)
        peaks = cand
        if int(cand.sum()) >= 120:
            break
    if peaks is None or not peaks.any():
        return np.zeros((0, 3), np.float32)
    ys, xs = np.nonzero(peaks)
    val = hp[ys, xs]
    order = np.argsort(val)[::-1][:max_pts]
    return np.stack([xs[order], ys[order], val[order]], 1).astype(np.float32)


def _to_deg(stars, w_px, h_px, s_deg):
    """像素坐标 → 「以画面中心为原点」的度坐标（y 向上为正）。"""
    if len(stars) == 0:
        return np.zeros((0, 2), np.float32)
    x = (stars[:, 0] - w_px / 2.0) * s_deg
    y = -(stars[:, 1] - h_px / 2.0) * s_deg
    return np.stack([x, y], 1).astype(np.float32)


def _vote_shift(pa, pb, prior, radius=SEARCH_RADIUS, bin_deg=0.0015):
    """位移投票：找 `pa ≈ pb + d` 里票数最多的 d（先验 prior 附近搜索）。

    Returns:
        (shift, votes, pairs)：shift 是 (2,) 的度；votes 是峰值票数；
        pairs 是落在峰值格里的点对（用于后续刚体拟合）。
    """
    if len(pa) < 3 or len(pb) < 3:
        return None, 0, None
    d = pa[:, None, :] - pb[None, :, :]              # (Na, Nb, 2)
    rel = d - np.asarray(prior, np.float32)
    mask = (np.abs(rel[..., 0]) <= radius) & (np.abs(rel[..., 1]) <= radius)
    if not mask.any():
        return None, 0, None
    qx = np.round(rel[..., 0] / bin_deg).astype(np.int64)
    qy = np.round(rel[..., 1] / bin_deg).astype(np.int64)
    key = (qy + 4096) * 8192 + (qx + 4096)
    kv = key[mask]
    vals, counts = np.unique(kv, return_counts=True)
    best = int(np.argmax(counts))
    k = int(vals[best])
    qx0, qy0 = (k % 8192) - 4096, (k // 8192) - 4096
    sel = mask & (qx == qx0) & (qy == qy0)
    if not sel.any():
        return None, 0, None
    dx = float(rel[..., 0][sel].mean())
    dy = float(rel[..., 1][sel].mean())
    shift = np.asarray(prior, np.float32) + np.array([dx, dy], np.float32)
    ii, jj = np.nonzero(sel)
    pairs = (pa[ii], pb[jj])
    return shift, int(counts[best]), pairs


def _verify(pa, pb, shift, tol):
    """把 pb 平移 shift 后，统计重合星点数、残差中位数、以及这些点的**分布**。

    Returns:
        (n, rms, spread_x, spread_y, quads)：
        `spread_*` 是重合点在基准画面里的包围盒边长（度），`quads` 是被覆盖的象限数。
        为什么要分布：重叠区小的马赛克片，共同星本来就少（十几颗），票数天然低；
        而**假峰只会在一小块角落凑上**（实测 NGC 7000 的假峰包围盒只有画面的
        42%×21%、集中在一个象限，真峰则是 60%×80% 铺开三四个象限）。
    """
    pb2 = pb + shift.astype(np.float32)
    d = np.linalg.norm(pa[:, None, :] - pb2[None, :, :], axis=2)
    j = d.argmin(1)
    dm = d[np.arange(len(pa)), j]
    ok = dm < tol
    n = int(ok.sum())
    rms = float(np.median(dm[ok])) if n else 9.9
    sx = sy = 0.0
    quads = 0
    if n >= 3:
        pts = pa[ok]
        sx = float(pts[:, 0].max() - pts[:, 0].min())
        sy = float(pts[:, 1].max() - pts[:, 1].min())
        quads = len({(0 if q[0] < 0 else 1, 0 if q[1] < 0 else 1) for q in pts})
    return n, rms, sx, sy, quads


def _fit_rot(pa, pb, shift, tol):
    """用匹配上的点对估旋转角（度，逆时针为正）。样本不足或拟合差就返回 0。"""
    pb2 = pb + shift.astype(np.float32)
    d = np.linalg.norm(pa[:, None, :] - pb2[None, :, :], axis=2)
    j = d.argmin(1)
    ok = d[np.arange(len(pa)), j] < tol
    if int(ok.sum()) < 6:
        return 0.0
    A = pa[ok]
    B = pb2[j[ok]]
    Ac = A - A.mean(0)
    Bc = B - B.mean(0)
    # 二维刚体：atan2(Σ(x_a*y_b - y_a*x_b), Σ(x_a*x_b + y_a*y_b))
    sin_t = float(np.sum(Ac[:, 0] * Bc[:, 1] - Ac[:, 1] * Bc[:, 0]))
    cos_t = float(np.sum(Ac[:, 0] * Bc[:, 0] + Ac[:, 1] * Bc[:, 1]))
    ang = math.degrees(math.atan2(sin_t, cos_t))
    return ang if abs(ang) < 5.0 else 0.0


def align_one(ref, item, stars_cap=MATCH_STARS):
    """把一片对到另一片上（**不过滤**，结果里带 `ok` 让调用方自己决定用不用）。

    Args:
        ref: 基准片 dict，含 `stars`(N,2 度)、`x`/`y`（头坐标，度）、`s_eff`（星点图的度/像素）。
        item: 待对齐片，同上。
        stars_cap: 投票时每片最多用多少颗（按亮度取前 N）——900 颗全对全太慢。

    Returns:
        dict(dx, dy, votes, match, rms_px, rot, ok) 或 None（连星点都不够）。
        dx/dy 是**相对头坐标**的修正量（度）：`x_real = x + dx`。
    """
    pa = ref.get("stars")
    pb = item.get("stars")
    if pa is None or pb is None or len(pa) < 3 or len(pb) < 3:
        return None
    pa = pa[:stars_cap]
    pb = pb[:stars_cap]
    # 阈值一律按「星点图的像素」定：全幅片和半幅片的度/像素不同，混拍时必须各算各的
    px = max(float(ref.get("s_eff") or 0), float(item.get("s_eff") or 0)) or 0.003
    prior = (float(item["x"] - ref["x"]), float(item["y"] - ref["y"]))
    shift, votes, _pairs = _vote_shift(pa, pb, prior, bin_deg=BIN_PX * px)
    if shift is None:
        return None
    n, rms, sx, sy, quads = _verify(pa, pb, shift, tol=MATCH_TOL_PX * px)
    rms_px = float(rms / px) if n else 9.9
    rot = _fit_rot(pa, pb, shift, tol=MAX_RMS_PX * 3.0 * px)
    # 判据：重合够多 + 残差够小 + **重合点铺得开**（不是在一个角落偶然凑上的）
    spread_ok = (n >= 3
                 and sx >= SPREAD_X * float(ref.get("w") or 1.0)
                 and sy >= SPREAD_Y * float(ref.get("h") or 1.0)
                 and quads >= SPREAD_QUADS)
    strong = n >= STRONG_MATCH          # 重合特别多时不看分布（自然够开）
    ok = bool(votes >= MIN_VOTES and n >= MIN_MATCH and rms_px <= MAX_RMS_PX
              and (spread_ok or strong))
    return {"dx": float(shift[0] - prior[0]), "dy": float(shift[1] - prior[1]),
            "votes": votes, "match": n, "rms_px": rms_px, "rot": rot,
            "spread": (sx, sy, quads), "ok": ok}


def prepare(path, x, y, w, h, s_deg=None):
    """读一张成品图 → 匹配用的记录（星点已换算成度、带上头坐标）。

    `w`/`h` 是成品画布的**角度**边长（度，来自成品头）。`s_deg` 缺省时按
    「角度宽 ÷ 位图原始宽」反推 —— 半幅片（1080×1920）与整幅片（2160×3840）
    的尺度差 6.7%，混拍项目里必须逐片各算，不能共用一个值。
    """
    gray = _read_gray(path)
    if gray is None:
        return None
    hh, ww = gray.shape
    try:
        orig = QImageReader(str(path)).size()
        ow = float(orig.width())
    except Exception:
        ow = 0.0
    if not s_deg:
        s_deg = float(w) / ow if ow > 0 else 0.0
    if not s_deg or s_deg <= 0:
        return None
    # ⚠️ 星点是在**缩放后**的图上提的，`s_deg` 是原图每像素的度，必须按缩放比放大
    #    （READ_SIDE=1200 时缩了 2.9 倍；不换过来星点坐标整体缩 2.9 倍，一对都对不上）
    s_eff = float(s_deg) * (ow / float(ww)) if ow > 0 else float(s_deg)
    stars = _to_deg(extract_stars(gray, max_pts=MAX_STARS), ww, hh, s_eff)
    if len(stars) < 3:
        return None
    return {"x": float(x), "y": float(y), "w": float(w), "h": float(h),
            "s": float(s_deg), "s_eff": float(s_eff), "stars": stars}


def _mst_edges(nodes, edges):
    """最大生成树（Kruskal）：边按票数降序，并查集去环。

    Args:
        nodes: 参与匹配的组号列表。
        edges: [(votes, i, j, rec)]，i/j 是 nodes 下标。

    Returns:
        [(i, j, rec)]，len ≤ len(nodes)-1，构成森林（星点全失败的那些片会掉队）。
    """
    parent = {k: k for k in nodes}

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    out = []
    for _v, _m, i, j, rec in sorted(edges, key=lambda e: (-e[0], -e[1])):
        ri, rj = find(i), find(j)
        if ri == rj:
            continue
        parent[ri] = rj
        out.append((i, j, rec))
    return out


def _solve_lsq(nodes, edges, root_local, iters=3):
    """全局最小二乘平差：求每片的「真实位置 − 头坐标」。

    每条边给两个方程（x / y 各一）：
        dx_j − dx_i = 这一对测出来的相对修正（`align_one` 返回的 dx）
    把根的修正钉成 0（不然整体可以任意平移，方程无穷多解），再解超定方程组。
    迭代时按残差做 Huber 重加权 —— 串片的坏边残差大，权重自动被压下去。

    Args:
        nodes: 组号列表。
        edges: [(votes, match, i, j, rec)]，i/j 是 nodes 下标。
        root_local: 锚点片在 nodes 里的下标。
        iters: 重加权轮数。

    Returns:
        (u, core)：u 长度 2n（前 n 个是 dx，后 n 个是 dy）；core 是每条边的残差。
    """
    n = len(nodes)
    m = len(edges)
    if m == 0:
        return np.zeros(2 * n, np.float32), np.zeros(0, np.float32)
    A = np.zeros((2 * m + 2, 2 * n), np.float32)
    b = np.zeros(2 * m + 2, np.float32)
    for e, (_v, _mt, i, j, rec) in enumerate(edges):
        A[2 * e, i] = -1.0
        A[2 * e, j] = 1.0
        b[2 * e] = float(rec["dx"])
        A[2 * e + 1, n + i] = -1.0
        A[2 * e + 1, n + j] = 1.0
        b[2 * e + 1] = float(rec["dy"])
    anchor = 1e4
    A[2 * m, root_local] = anchor
    A[2 * m + 1, n + root_local] = anchor
    w = np.ones(2 * m + 2, np.float32)
    u = np.zeros(2 * n, np.float32)
    core = np.zeros(2 * m, np.float32)
    for _ in range(max(1, iters)):
        sw = np.sqrt(w)
        u, *_ = np.linalg.lstsq(A * sw[:, None], b * sw, rcond=None)
        r = A @ u - b
        core = r[:2 * m]
        sigma = 1.4826 * float(np.median(np.abs(core - np.median(core)))) + 1e-6
        lim = 2.0 * sigma
        w = np.ones_like(w)
        for k in range(2 * m):
            if abs(core[k]) > lim:
                w[k] = lim / abs(core[k])      # Huber：残差越大权重越低
    return u.astype(np.float32), core.astype(np.float32)


def align_all(records, order, on_step=None):
    """所有片两两匹配，再取「票数最大的生成树」把它们串成一个整体。

    为什么不是「全部对第 1 片」：基准片（帧数最多、最亮）与弱片（星云占满画面、
    星点只有四五百颗）能匹配上的星点太少，10 片里会掉 5 片。改成两两之后，弱片
    可以挂在**与自己最像的邻居**上（同滤镜、同夜、同尺寸），票数明显更高。

    Args:
        records: {gi: prepare() 的结果}
        order: 参与匹配的组号顺序（长的先当根：帧多、星点多）。
        on_step: 每算完一对调一次 (已完成, 总数)，用于进度。

    Returns:
        {gi: {dx, dy, rot, votes, match, rms_px, hops}}：`dx/dy` 是相对头坐标的
        修正量（度），`hops` 是隔着几条边推过来的（越大越不可靠）。根不在里面。
    """
    nodes = [g for g in order if records.get(g)]
    if len(nodes) < 2:
        return {}
    idx = {g: k for k, g in enumerate(nodes)}
    total = len(nodes) * (len(nodes) - 1) // 2
    done = 0
    edges = []
    for a in range(len(nodes)):
        for b in range(a + 1, len(nodes)):
            i, j = nodes[a], nodes[b]
            try:
                r = align_one(records[i], records[j])
            except Exception:
                r = None
            done += 1
            if on_step is not None and (done % 8 == 0 or done == total):
                try:
                    on_step(done, total)
                except Exception:
                    pass
            if r and r.get("ok") and int(r["match"]) >= STRONG_MATCH2:
                # 位移太小 = 头坐标已经够准，别动它（见 MIN_SHIFT 那段说明）
                if (abs(float(r["dx"])) ** 2 + abs(float(r["dy"])) ** 2) ** 0.5 >= MIN_SHIFT:
                    edges.append((int(r["votes"]), int(r["match"]), idx[i], idx[j], r))
    if not edges:
        return {}

    # 根：星点最多的那一片（最亮、最容易当锚）
    # ★★ v3.1.102：改用**全局最小二乘平差**（Huber 重加权），替掉「生成树 + BFS 传播」。
    #    为什么换：NGC 7000 那 19 片挤在 2.8°×3.3° 内、星场高度相似，一条错误边
    #    （匹配串到隔壁面板）就会把整条链带歪 —— 实测 g2 被挪了 1.4°/1.7°，直接窜到
    #    别的面板上，界面上看就是「拼错」。平差让所有边一起解，单条坏边被稀释，
    #    再用 Huber 迭代把残差大的边权重压下去；解完还能逐片看残差，残差大的片不用。
    root = max(nodes, key=lambda g: len(records[g].get("stars", ())))
    n_nodes = len(nodes)
    u, core = _solve_lsq(nodes, edges, idx[root])
    pos = {idx[g]: (float(u[idx[g]]), float(u[n_nodes + idx[g]])) for g in nodes}
    # 每片参与的边各自的残差 —— 用于判断这一片的定位可不可信
    resid = {}
    for e, (_v, _m, i, j, _rec) in enumerate(edges):
        r = max(abs(float(core[2 * e])), abs(float(core[2 * e + 1])))
        for k in (i, j):
            resid.setdefault(nodes[k], []).append(r)

    out = {}
    for gi in nodes:
        k = idx[gi]
        if k not in pos or gi == root:
            continue
        rs = resid.get(gi) or []
        med = float(np.median(rs)) if rs else 9.9
        if med > MAX_RESID:
            continue        # 这一片自己的几条边互相矛盾 → 定位不可信，退回头坐标
        out[int(gi)] = {"dx": float(pos[k][0]), "dy": float(pos[k][1]),
                        "hops": 1, "resid": med}
    # 每条边自己的置信度挂回去（该片若直接参与过某条边，取票数最大的那条）
    best = {}
    for votes, match, i, j, rec in edges:
        for k in (i, j):
            gi = nodes[k]
            if gi not in best or votes > best[gi][0]:
                best[gi] = (votes, match, rec.get("rms_px", 9.9), rec.get("rot", 0.0))
    for gi, rec in out.items():
        v = best.get(gi)
        if v:
            rec["votes"], rec["match"], rec["rms_px"], rec["rot"] = v
        else:
            rec.setdefault("rms_px", 9.9)
            rec.setdefault("rot", 0.0)
    return out


# --------------------------------------------------------------------------- #
# 结果缓存：算一次约 10 秒（19 片），不能每次进页面都重算
# --------------------------------------------------------------------------- #
def _cache_dir():
    d = os.path.join(config_dir(), "galign")
    try:
        os.makedirs(d, exist_ok=True)
    except OSError:
        pass
    return d


def fingerprint(items):
    """成品清单的指纹：算法版本 + 每片的路径/修改时间/角度尺寸。

    任何一片重新堆过（PNG 变了）或分组变了，指纹就变 → 缓存自动失效。
    """
    h = hashlib.sha1()
    h.update(ALGO.encode("utf-8"))
    for it in sorted(items, key=lambda x: int(x["gi"])):
        try:
            mtime = os.stat(it["path"]).st_mtime
        except OSError:
            mtime = 0.0
        h.update(("%d|%.3f|%.6f|%.6f|%s" % (
            int(it["gi"]), mtime, float(it["w"]), float(it["h"]),
            os.path.basename(it["path"]))).encode("utf-8"))
    return h.hexdigest()


def cache_load(proj_id, items):
    """读缓存；指纹不符 / 版本不符 / 文件坏了都返回 None（当作没算过）。"""
    if not proj_id:
        return None
    p = os.path.join(_cache_dir(), str(proj_id) + ".json")
    try:
        with open(p, "r", encoding="utf-8") as f:
            blob = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(blob, dict) or blob.get("algo") != ALGO:
        return None
    if blob.get("fp") != fingerprint(items):
        return None
    res = blob.get("items")
    return res if isinstance(res, dict) else None


def cache_save(proj_id, items, res):
    """写入缓存（先写临时文件再替换，断电不会留半截 JSON）。"""
    if not proj_id or not res:
        return
    p = os.path.join(_cache_dir(), str(proj_id) + ".json")
    tmp = p + ".tmp"
    payload = {"algo": ALGO, "fp": fingerprint(items), "items": res}
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False)
        os.replace(tmp, p)
    except OSError:
        try:
            os.remove(tmp)
        except OSError:
            pass


def adjust(proj_id, items):
    """取「每片相对头坐标的修正量」→ {gi: (dx, dy)}；没有缓存就返回 {}。"""
    res = cache_load(proj_id, items)
    out = {}
    if not res:
        return out
    for k, v in res.items():
        try:
            out[int(k)] = (float(v["dx"]), float(v["dy"]))
        except (KeyError, TypeError, ValueError):
            continue
    return out


def compute(items, on_step=None):
    """后台算一遍：读图 → 提星点 → 两两匹配 → 生成树。

    Args:
        items: [{gi, path, x, y, w, h}]，x/y/w/h 来自成品头（度）。
        on_step: (已完成, 总数)，两个阶段都会报（读图阶段按片报）。

    Returns:
        {gi: {dx, dy, hops, votes, match, rms_px, rot}}，可直接交给 cache_save。
    """
    recs = {}
    total = max(1, len(items))
    for n, it in enumerate(items):
        try:
            rec = prepare(it["path"], it["x"], it["y"], it["w"], it["h"])
        except Exception:
            rec = None
        if rec:
            recs[int(it["gi"])] = rec
        if on_step is not None:
            try:
                on_step(n + 1, total, t("读图"))
            except Exception:
                pass
    if len(recs) < 2:
        return {}
    order = sorted(recs, key=lambda g: -len(recs[g].get("stars", ())))

    def _cb(done, total):
        if on_step is not None:
            on_step(done, total, t("匹配"))

    return align_all(recs, order, on_step=_cb)
