# -*- coding: utf-8 -*-
"""背景提取 —— 多项式粗拟合大尺度天光梯度，RBF 修局部不均匀，一次扣干净。

为什么要把「多项式背景提取」和「RBF 背景提取」合成一个
------------------------------------------------------
原来那两个节点都是"翻译成 siril 命令"的壳子：

    polynomial_be.py   →  subsky 阶数            （可用，但阶数一高就扣星云）
    rbf_be.py          →  占位，不可用           （siril 1.4.4 不收 -rbf）

也就是说 **RBF 那半边在 siril 命令行上根本调不出来**：`subsky -rbf 1` 报
`Unknown parameter`，`subsky 1 -rbf` 也报。所以"合并"不是把两个界面的控件
拼在一起，而是**把这件事搬回本地自己算** —— 只有本地实现才能同时提供多项式
和 RBF，也才谈得上"优化算法"。

算法（两步串联 + 迭代剔除）
---------------------------
    · **多项式**：1~4 阶，负责整幅的大尺度倾斜与弧形（光害 + 渐晕）。
    · **RBF**：高斯核径向基，负责多项式啃不动的局部不均匀（月光晕、
      光害光斑、平场残留的块状起伏）。
    · 两者**串联**：先多项式定大局，再让 RBF 只修剩下的残差。不并联，是因为
      并联时两组基函数在低频上互相顶替，解不稳，还会把星云吃掉。
    · **迭代剔除**：星云、亮星团、堆栈边缘的无数据区，块中值会明显偏离背景。
      每轮按残差的稳健 σ（1.4826×MAD）把离群块踢掉再拟合 —— 这就是"星云保护"。

为什么必须用块中值而不是像素
----------------------------
星点比背景亮几十倍。直接对像素做最小二乘，斜率会被星点往低处拉 —— 亮度
匹配节点上实测过这个坑（误差 -2.3%~-17.9% → -0.09%~-0.77%）。这里把画面
切成 `采样密度²` 个块，每块只取中位数，星点在小块里占不到多数就自动出局。

为什么按通道各自提取
--------------------
光害与月光在不同通道上的强度不同（实测同一帧 R/G/B 的背景电平能差 400 ADU
以上）。合成一个亮度面去扣，扣完必然偏色。所以每通道各算一个背景面、各减
各的 —— 背景压平的同时，通道间原有的色比原样保留。

坐标与网格
----------
背景面在 `nb×nb` 的块网格上算，再双线性放大到原始像素尺寸。背景本身是平滑
的，放大不会引入可见误差，却省掉"在 600 万像素上逐个算核函数"的天价开销。

性能上的两个决定
----------------
1. **采样在降采样图上做**（长边约 900）。块中值对抽样不敏感，实测全分辨率
   与 1/5 降采样的天空电平差在 0.03% 以内，换来 4~16 倍速度。
2. **RBF 中心数封顶** `MAX_CENTERS`。解 RBF 是 O(n³)，1600 个中心要 1.4 GFLOP，
   600 个只要 0.07 GFLOP，而背景面本来就不需要那么密的中心。
"""

import os

from ...graphics.port_item import GENERIC
from ...widgets.param_widgets import ParamSpec
from ..base import BaseNode
from ..base_node import CAT_BG
from ..stretch.stretch_io import product_path
from .brightness_match import (
    _np, channel_views, frame_stats, read_fits, sky_level, write_fits,
)

# ---------------------------------------------------------------- #
# 算法常量
# ---------------------------------------------------------------- #
NB_MIN, NB_MAX, NB_DEFAULT = 12, 96, 40   # 每边采样块数
MAX_CENTERS = 600                         # RBF 中心上限（矩阵规模 O(n³)）
REJECT_K = 3.0                            # 剔除离群块的 MAD 倍数
ITER = 4                                  # 迭代轮数
MIN_BLOCK_PX = 6                          # 每块至少几个像素，否则中值不可信
DARK_FLOOR = 0.5                          # 比全图中值低一半 → 当作无数据边缘
LAM_MIN = 0.01                            # 平滑下限（★ 见 `fit_surface` 注释）
SAMPLE_SIDE = 900                         # 采样图长边（像素）
FLAT_N = 12                               # 平坦度验收的每边格数
FLAT_PCT = 20.0                           # 每格取低分位代表"这片天的背景"

MODE_POLY_RBF = "多项式 + RBF"
MODE_POLY = "只多项式"
MODE_RBF = "只 RBF"


# ---------------------------------------------------------------- #
# 采样
# ---------------------------------------------------------------- #
def grid_median(a, nb):
    """把 2D 图切成 nb×nb 块，返回每块中值；块内像素太少则记 NaN。"""
    np = _np()
    h, w = a.shape
    yi = np.linspace(0, h, nb + 1).astype(np.int64)
    xi = np.linspace(0, w, nb + 1).astype(np.int64)
    out = np.full((nb, nb), np.nan, np.float32)
    for i in range(nb):
        y0 = yi[i]
        y1 = max(yi[i] + 1, yi[i + 1])
        band = a[y0:y1]
        if band.size == 0:
            continue
        for j in range(nb):
            x0 = xi[j]
            x1 = max(xi[j] + 1, xi[j + 1])
            v = band[:, x0:x1].ravel()
            v = v[np.isfinite(v)]
            if v.size >= MIN_BLOCK_PX:
                out[i, j] = float(np.median(v))
    return out


def upsample(g, h, w):
    """把 nb×nb 的背景面双线性放大到 h×w（像素中心对齐）。"""
    np = _np()
    nb = int(g.shape[0])
    xs = (np.arange(w, dtype=np.float64) + 0.5) * nb / w - 0.5
    x0 = np.clip(np.floor(xs).astype(np.int64), 0, nb - 1)
    x1 = np.clip(x0 + 1, 0, nb - 1)
    fx = np.clip(xs - x0, 0.0, 1.0).astype(np.float32)
    rows = g[:, x0] * (1.0 - fx) + g[:, x1] * fx
    ys = (np.arange(h, dtype=np.float64) + 0.5) * nb / h - 0.5
    y0 = np.clip(np.floor(ys).astype(np.int64), 0, nb - 1)
    y1 = np.clip(y0 + 1, 0, nb - 1)
    fy = np.clip(ys - y0, 0.0, 1.0).astype(np.float32)[:, None]
    return (rows[y0] * (1.0 - fy) + rows[y1] * fy).astype(np.float32)


# ---------------------------------------------------------------- #
# 拟合
# ---------------------------------------------------------------- #
def poly_basis(u, v, deg):
    """二维多项式基（含常数项）。u、v 已归一化到 [-1, 1]。"""
    np = _np()
    cols = [np.ones_like(u), u, v]
    if deg >= 2:
        cols += [u * u, u * v, v * v]
    if deg >= 3:
        cols += [u * u * u, u * u * v, u * v * v, v * v * v]
    if deg >= 4:
        cols += [u ** 4, u ** 3 * v, u * u * v * v, u * v ** 3, v ** 4]
    return np.stack(cols, axis=-1)


def rbf_matrix(p, q, eps):
    """高斯核矩阵 `K[i,j] = exp(-|p_i - q_j|² / (2ε²))`。"""
    np = _np()
    d2 = ((p[:, None, :] - q[None, :, :]) ** 2).sum(axis=-1)
    return np.exp(-d2 / (2.0 * eps * eps))


def fit_surface(g, ok, deg, eps, lam, use_poly, use_rbf):
    """按 `ok` 掩码拟合背景面，返回 `(nb, nb)` 的预测网格（失败返回 None）。

    `eps` / `lam` 的单位是**块**：`eps` 是高斯核半径（几块），`lam` 是平滑
    惩罚（越大越接近纯多项式）。用块数而不是像素，是因为非方形画幅的横竖
    块尺寸能差一倍多，用像素会把核拉成椭圆。
    """
    np = _np()
    nb = int(g.shape[0])
    uu, vv = np.meshgrid(np.linspace(-1.0, 1.0, nb),
                         np.linspace(-1.0, 1.0, nb), indexing="xy")
    P = np.stack([uu.ravel(), vv.ravel()], axis=-1)
    y = g.ravel().astype(np.float64)
    m = ok.ravel() & np.isfinite(y)

    nterm = (deg + 1) * (deg + 2) // 2
    if int(m.sum()) < max(6, 2 * nterm):
        return None

    base = np.zeros(y.shape[0], dtype=np.float64)
    if use_poly:
        A = poly_basis(P[m, 0], P[m, 1], deg)
        coef = np.linalg.lstsq(A, y[m], rcond=None)[0]
        base = poly_basis(P[:, 0], P[:, 1], deg) @ coef

    if use_rbf:
        idx = np.flatnonzero(m)
        if idx.size > MAX_CENTERS:
            pick = np.linspace(0, idx.size - 1, MAX_CENTERS).astype(np.int64)
            idx = idx[pick]
        C = P[idx]
        K = rbf_matrix(C, C, float(eps))
        # 平滑惩罚按对角线均值缩放：改画幅大小 / 采样密度时手感不变。
        # ★★ 必须留下限 `LAM_MIN`。中心数一多，`eps` 又小时 K 接近单位阵，
        # 没有惩罚就是**精确插值**：面穿过每一个块值，把块间的噪声一起拟进去，
        # 减完反而在块尺度上造出新起伏。实测 g24：λ=0 时 8×8 跨度从 3.5%
        # 变成 46%~397%，画面直接被毁掉。
        lam_eff = max(float(LAM_MIN), float(lam))
        A = K + lam_eff * float(np.mean(np.diag(K))) * np.eye(C.shape[0])
        target = y[idx] - base[idx]
        try:
            w = np.linalg.solve(A, target)
        except np.linalg.LinAlgError:
            w = np.linalg.lstsq(A, target, rcond=None)[0]
        base = base + rbf_matrix(P, C, float(eps)) @ w

    return base.reshape(nb, nb).astype(np.float32)


def extract_surface(g, deg, eps, lam, use_poly, use_rbf, protect):
    """迭代剔除 + 拟合，返回背景面网格。`protect=False` 时剔除一次就停。"""
    np = _np()
    ok = np.isfinite(g)
    if int(ok.sum()) < 8:
        return None
    vals = g[ok]
    med = float(np.median(vals))
    # 堆栈边缘的零值 / 无数据区先干掉，否则多项式会被拽向 0
    if med > 0:
        ok &= g > DARK_FLOOR * med

    pred = None
    for _ in range(ITER):
        pred = fit_surface(g, ok, deg, eps, lam, use_poly, use_rbf)
        if pred is None:
            return None
        if not protect:
            break
        r = g - pred
        rr = r[ok]
        if rr.size < 8:
            break
        c = float(np.median(rr))
        s = 1.4826 * float(np.median(np.abs(rr - c)))
        if not np.isfinite(s) or s <= 0.0:
            break
        new_ok = ok & (np.abs(r - c) <= REJECT_K * s)
        # 剔除过头就停手：留不住 1/4，说明模型本身不对，不是块有问题
        if int(new_ok.sum()) < max(8, int(0.25 * ok.sum())):
            break
        if int(new_ok.sum()) == int(ok.sum()):
            break
        ok = new_ok

    return fit_surface(g, ok, deg, eps, lam, use_poly, use_rbf)


# ---------------------------------------------------------------- #
# 验收：独立于拟合网格的平坦度
# ---------------------------------------------------------------- #
def flatness(arr, n=FLAT_N, pct=FLAT_PCT, step=4):
    """背景平坦度 `(最低%, 最高%, 跨度%)`，口径与拟合过程无关。

    做法：把画面切成 n×n 大格，每格取 `pct` 低分位代表"这片天的背景"。大格
    尺度上星云占比小，低分位自然落在天空上，不需要先判"哪些块是星云"。这是
    **独立复核** —— 只看像素，不看拟合出来的那个面。
    """
    np = _np()
    a = np.asarray(arr, np.float32)[::step, ::step]
    h, w = a.shape
    if h < n or w < n:
        return None
    g = np.full((n, n), np.nan, np.float32)
    for i in range(n):
        for j in range(n):
            v = a[i * h // n:(i + 1) * h // n, j * w // n:(j + 1) * w // n]
            v = v.ravel()
            v = v[np.isfinite(v)]
            if v.size >= 16:
                g[i, j] = float(np.percentile(v, pct))
    if not np.isfinite(g).any():
        return None
    med = float(np.nanmedian(g))
    if med <= 0:
        return None
    lo = (float(np.nanmin(g)) / med - 1.0) * 100.0
    hi = (float(np.nanmax(g)) / med - 1.0) * 100.0
    return lo, hi, hi - lo


# ---------------------------------------------------------------- #
# 节点
# ---------------------------------------------------------------- #
class BackgroundExtractNode(BaseNode):

    node_type = "background/extract"
    title = "背景提取"
    category = CAT_BG

    inputs = [
        ("图像", GENERIC, False, True),
    ]
    outputs = [
        ("图像", GENERIC),
    ]

    params = [
        ParamSpec("拟合方式", "combo", default=MODE_POLY_RBF,
                  choices=[MODE_POLY_RBF, MODE_POLY, MODE_RBF]),
        ParamSpec("多项式阶数", "int", default=2, minimum=1, maximum=4),
        ParamSpec("采样密度", "int", default=NB_DEFAULT,
                  minimum=NB_MIN, maximum=NB_MAX),
        ParamSpec("核半径", "slider", default=5.0, minimum=1.0, maximum=20.0,
                  decimals=1),
        ParamSpec("平滑强度", "slider", default=0.02, minimum=LAM_MIN,
                  maximum=0.5, decimals=3),
        ParamSpec("星云保护", "check", default=True),
        ParamSpec("扣除方式", "combo", default="减法", choices=["减法", "除法"]),
    ]

    description = ("多项式与 RBF 两级拟合天光梯度并扣除（本地计算，不依赖 "
                   "siril，按通道各自提取）")

    # ---------------------------------------------------------------- #
    def frames_of(self, ctx):
        """本节点要处理的帧列表；写法与亮度匹配、保存图像一致。"""
        fs = ctx.extra.get("frames") if isinstance(ctx.extra, dict) else None
        if isinstance(fs, (list, tuple)) and fs:
            return [str(f) for f in fs if str(f).strip()]
        one = ctx.first_input()
        return [one] if one else []

    def mode(self, ctx):
        return str(ctx.p("拟合方式", MODE_POLY_RBF))

    def degree(self, ctx):
        try:
            d = int(round(float(ctx.p("多项式阶数", 2) or 2)))
        except (TypeError, ValueError):
            d = 2
        return max(1, min(4, d))

    def density(self, ctx):
        try:
            n = int(round(float(ctx.p("采样密度", NB_DEFAULT) or NB_DEFAULT)))
        except (TypeError, ValueError):
            n = NB_DEFAULT
        return max(NB_MIN, min(NB_MAX, n))

    def smoother(self, ctx):
        """`(核半径, 平滑强度)`，单位是块。"""
        try:
            eps = float(ctx.p("核半径", 5.0))
        except (TypeError, ValueError):
            eps = 5.0
        try:
            lam = float(ctx.p("平滑强度", 0.02))
        except (TypeError, ValueError):
            lam = 0.02
        return max(0.5, eps), max(0.0, lam)

    # ---------------------------------------------------------------- #
    def process(self, ctx):
        """逐帧、逐通道提取背景并扣除；返回处理过的帧清单。"""
        np = _np()
        logs = ctx.extra.setdefault("log", [])
        frames = self.frames_of(ctx)
        # 逐帧进度出口（v0.9.51）：引擎给的 ctx 有 `step()`；命令行 / 脚本里
        # 自己造的简化 ctx 可能没有，这时静默跳过（进度只是"看"，不能带崩处理）
        report = getattr(ctx, "step", None) or (lambda *a, **k: None)
        if not frames:
            ctx.extra["note"] = "上游没有帧，未处理"
            return None

        mode = self.mode(ctx)
        use_poly = mode in (MODE_POLY_RBF, MODE_POLY)
        use_rbf = mode in (MODE_POLY_RBF, MODE_RBF)
        if not use_poly and not use_rbf:
            use_poly = True
        deg = self.degree(ctx) if use_poly else 1
        nb = self.density(ctx)
        eps, lam = self.smoother(ctx)
        protect = bool(ctx.p("星云保护", True))
        divide = str(ctx.p("扣除方式", "减法")) == "除法"

        logs.append("拟合方式：%s　多项式 %d 阶　采样 %d×%d 块　核半径 %.1f 块　"
                    "平滑 %.3f　星云保护 %s"
                    % (mode, deg, nb, nb, eps, lam, "开" if protect else "关"))

        out_paths = []
        worst = -1.0
        worst_name = ""
        nf = len(frames)
        for fi, path in enumerate(frames, 1):
            name = os.path.basename(path)
            # 逐帧进度（v0.9.51）：整个循环里按"读文件 0→0.15、三个通道
            # 0.15→0.90、写回 0.90→1.0"往上走，节点上的进度条才是真的在动，
            # 而不是从 0 直接跳 100。
            report(fi, nf, name, 0.02, "run")
            arr, hdr, rest, err = read_fits(path)
            if arr is None:
                logs.append("%s：跳过（%s）" % (name, err))
                report(fi, nf, name, 1.0, "skip")
                continue
            report(fi, nf, name, 0.15)
            views, _ax = channel_views(arr)
            h, w = views[0].shape
            step = max(1, int(max(h, w) // SAMPLE_SIDE))

            new_views, flats = [], []
            band = 0.75 / max(1, len(views))
            for vi, view in enumerate(views):
                v32 = np.asarray(view, np.float32)
                small = v32[::step, ::step]
                g = grid_median(small, nb)
                surf_grid = extract_surface(g, deg, eps, lam,
                                            use_poly, use_rbf, protect)
                if surf_grid is None:
                    new_views.append(None)
                    flats.append(None)
                    continue
                surf = upsample(surf_grid, h, w)
                # ★ 电平基准必须和 `surf` 同口径 —— 就用块中值的中位数。
                # 不能用 `sky_level()`：它是"暗块（≤bg+0.5σ）的中位数"，在
                # 满幅亮结构的帧上（g27 整片银河）几乎没有块能过筛，剩下的
                # 少数灰块把基准拉到 1982，而实际中位是 2275 —— 扣完整帧被
                # 凭空压暗 13%，画面直接废掉（实测）。
                level = float(np.nanmedian(g))
                if not np.isfinite(level) or level <= 0:
                    bg, sig, _m = frame_stats(small)
                    level = float(bg)
                if divide:
                    out = v32 / np.maximum(surf, np.float32(1e-6)) * np.float32(level)
                else:
                    out = v32 - surf + np.float32(level)
                new_views.append(out)
                flats.append(flatness(out))
                report(fi, nf, name, 0.15 + band * (vi + 1))

            if all(v is None for v in new_views):
                logs.append("%s：拟合失败，跳过" % name)
                report(fi, nf, name, 1.0, "fail")
                del arr
                continue

            buf = np.asarray(arr).copy()
            buf_views, _ax2 = channel_views(buf)
            for i, nv in enumerate(new_views):
                if nv is None:
                    continue
                if np.issubdtype(buf.dtype, np.integer):
                    it = np.iinfo(buf.dtype)
                    nv = np.clip(np.rint(nv), it.min, it.max)
                buf_views[i][...] = nv.astype(buf.dtype)

            report(fi, nf, name, 0.95)
            # ★ 写**过程文件**，不再原地覆盖源图（v0.9.67）。
            # 原来这里直接 `write_fits(path, ...)` 把源帧改写掉：单帧串在流程中间
            # 时，下游拿到的是"被改过的源图"，而节点本身不产生产物 —— 引擎按
            # 产物判断就说这个节点没输出；更糟的是**源素材被静默改写**，重跑一次
            # 就再扣一次背景。其余节点（白平衡/去噪/锐化…）早就统一写
            # `n<序号>_<名字>.fit`，这里跟着改，行为与它们一致。
            dst = product_path(ctx, "background_extract")
            if nf > 1:
                dst = dst[:-4] + "_%03d.fit" % fi
            ok, werr = write_fits(dst, buf, hdr, rest)
            if not ok:
                logs.append("%s：写回失败（%s）" % (name, werr))
                report(fi, nf, name, 1.0, "fail")
                del arr, buf, new_views
                continue
            out_paths.append(dst)

            worst_now = max([f[2] for f in flats if f] or [-1.0])
            if worst_now > worst:
                worst = worst_now
                worst_name = name
            # 每帧的三通道跨度直接挂在进度行尾（v0.9.52）。以前这里还往
            # `logs` 里塞一行「已扣除…」，但进度行已经是一帧一行了，两套
            # 28 行并排只会互相淹掉 —— 一帧只留一行。
            report(fi, nf, name, 1.0, "ok",
                   note="跨度 " + " / ".join("%.2f%%" % f[2] if f else "—"
                                             for f in flats))
            del arr, buf, new_views

        if out_paths:
            logs.append("—— 背景平坦度复核：12×12 大格、每格 20 分位，"
                        "最差 %.2f%%（%s）；跨度 ≤1%% 算达标"
                        % (worst, worst_name or "—"))
        ctx.extra["output_path"] = out_paths[0] if out_paths else None
        if out_paths:
            try:
                ctx.set_outputs(out_paths)
            except Exception:                        # noqa: BLE001
                pass          # 脚本里自造的简化 ctx 没有这个方法，不影响处理
        ctx.extra["note"] = "背景提取：处理 %d 帧" % len(out_paths)
        return out_paths

    # ---------------------------------------------------------------- #
    def validate_params(self, params):
        try:
            d = int(round(float(params.get("多项式阶数", 2) or 2)))
        except (TypeError, ValueError):
            return "多项式阶数必须是整数"
        if not (1 <= d <= 4):
            return "多项式阶数只能是 1 ~ 4"
        try:
            n = int(round(float(params.get("采样密度", NB_DEFAULT))))
        except (TypeError, ValueError):
            return "采样密度必须是整数"
        if not (NB_MIN <= n <= NB_MAX):
            return "采样密度只能是 %d ~ %d" % (NB_MIN, NB_MAX)
        return None
