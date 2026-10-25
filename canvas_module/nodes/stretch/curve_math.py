# -*- coding: utf-8 -*-
"""曲线插值数学 —— 线性 / 自然三次样条 / Akima，逐行移植 Siril。

出处：Siril master `src/filters/curve_transform.c`（VeraLux 曲线引擎，
2025 年从 `VeraLux_Curves.py` 移植进 Siril 核心）。这里连它的两个
"脾气"一起搬：

    1. **Akima 少于 3 个锚点就退化成三次样条**（C 源码注释原话：
       "a cubic spline through 2 points is exactly that straight line"）；
    2. **LUT 恒为 65536 项**、`x = i / 65535`、输出夹到 [0, 1]
       （`generate_lut()`，与 WORD LUT 同口径）。节点用 LUT 查表，
       不逐像素代入——3840×2160×3 也就 25M 次查表，几毫秒。

锚点排布约定（与 Siril GUI 一致）
--------------------------------
    `(x, y)` 两个分量都在 [0, 1]；x 必须递增（GUI 保证，存盘脏值在
    `sanitize_anchors()` 里修）。曲线**不过端点就平推**：x 超出首末
    锚点范围时取首末锚点的 y（`linear_interpolate()` 的口径）。

三个算法的分工（给用户在节点里看的）
----------------------------------
    线性      折线，锚点之间不弯曲——最可预测，不会过冲；
    三次样条  自然样条（二阶导在两端为 0），过锚点、弯得圆，但
              锚点挤在一起时会过冲（冲出的峰会被 LUT 夹掉）；
    Akima     按局部斜率自适应加权，过冲比自然样条小，是
              VeraLux 的默认推荐。
"""

import numpy as np

LUT_SIZE = 65536          # 与 Siril `curve_transform.c` 的 LUT_SIZE 一致

# 算法名（节点下拉与存盘都用这三个字符串，只增不改）
ALGO_LINEAR = "linear"
ALGO_CUBIC = "cubic"
ALGO_AKIMA = "akima"
ALGOS = (ALGO_LINEAR, ALGO_CUBIC, ALGO_AKIMA)


# --------------------------------------------------------------------------- #
# 锚点整理
# --------------------------------------------------------------------------- #
def sanitize_anchors(anchors):
    """把任意来路的锚点列表修成「x 递增、至少 2 个、分量在 [0,1]」。

    同 x 的重复锚点**保留最后一个**（后编辑的赢）。修不出来返回
    恒等线 `[(0,0), (1,1)]`——曲线工具拿到坏数据时"什么都不做"
    比"算出一片乱码"好。
    """
    pts = []
    for a in (anchors or []):
        try:
            x, y = float(a[0]), float(a[1])
        except (TypeError, ValueError, IndexError):
            continue
        if not (np.isfinite(x) and np.isfinite(y)):
            continue
        pts.append((min(1.0, max(0.0, x)), min(1.0, max(0.0, y))))
    pts.sort(key=lambda p: p[0])
    out = []
    for p in pts:                       # 同 x 去重（后者赢）
        if out and abs(out[-1][0] - p[0]) < 1e-12:
            out[-1] = p
        else:
            out.append(p)
    if len(out) < 2:
        return [(0.0, 0.0), (1.0, 1.0)]
    return out


# --------------------------------------------------------------------------- #
# 拟合（纯标量，与 C 一一对应；供单测逐条比对）
# --------------------------------------------------------------------------- #
def _fit_linear(anchors):
    xs = [p[0] for p in anchors]
    ys = [p[1] for p in anchors]
    slopes = []
    for i in range(len(anchors) - 1):
        dx = xs[i + 1] - xs[i]
        slopes.append((ys[i + 1] - ys[i]) / dx if dx != 0 else 0.0)
    return {"algo": ALGO_LINEAR, "x": xs, "y": ys, "slopes": slopes}


def _fit_cubic(anchors):
    """自然三次样条（Burden & Faires 算法 3.4，Siril `cubic_spline_fit`）。"""
    n = len(anchors)
    xs = [p[0] for p in anchors]
    ys = [p[1] for p in anchors]
    h = [0.0] * n
    alpha = [0.0] * n
    l = [0.0] * n
    mu = [0.0] * n
    z = [0.0] * n
    b = [0.0] * n
    c = [0.0] * n
    d = [0.0] * n

    l[0] = 1.0
    mu[0] = 0.0
    z[0] = 0.0
    for i in range(n - 1):
        h[i] = xs[i + 1] - xs[i]
    for i in range(1, n - 1):
        alpha[i] = (3.0 / h[i]) * (ys[i + 1] - ys[i]) \
            - (3.0 / h[i - 1]) * (ys[i] - ys[i - 1])
    for i in range(1, n - 1):
        l[i] = 2.0 * (xs[i + 1] - xs[i - 1]) - h[i - 1] * mu[i - 1]
        mu[i] = h[i] / l[i]
        z[i] = (alpha[i] - h[i - 1] * z[i - 1]) / l[i]
    l[n - 1] = 1.0
    z[n - 1] = 0.0
    c[n - 1] = 0.0
    for j in range(n - 2, -1, -1):
        c[j] = z[j] - mu[j] * c[j + 1]
        b[j] = (ys[j + 1] - ys[j]) / h[j] - h[j] * (c[j + 1] + 2.0 * c[j]) / 3.0
        d[j] = (c[j + 1] - c[j]) / (3.0 * h[j])
    return {"algo": ALGO_CUBIC, "x": xs, "y": ys, "b": b, "c": c, "d": d}


def _fit_akima(anchors):
    """Akima 样条（Siril `akima_spline_fit`）。少于 3 点退化为三次样条。"""
    n = len(anchors)
    if n < 3:
        return _fit_cubic(anchors)
    xs = [p[0] for p in anchors]
    ys = [p[1] for p in anchors]
    m = [0.0] * (n + 4)
    for i in range(n - 1):
        m[i + 2] = (ys[i + 1] - ys[i]) / (xs[i + 1] - xs[i])
    m[1] = 2.0 * m[2] - m[3]
    m[0] = 2.0 * m[1] - m[2]
    m[n + 1] = 2.0 * m[n] - m[n - 1]
    m[n + 2] = 2.0 * m[n + 1] - m[n]
    t = [0.0] * n
    for i in range(n):
        w1 = abs(m[i + 3] - m[i + 2])
        w2 = abs(m[i + 1] - m[i])
        if w1 + w2 == 0.0:
            t[i] = 0.5 * (m[i + 1] + m[i + 2])
        else:
            t[i] = (w1 * m[i + 1] + w2 * m[i + 2]) / (w1 + w2)
    b = [0.0] * n
    c = [0.0] * n
    d = [0.0] * n
    for i in range(n - 1):
        dx = xs[i + 1] - xs[i]
        if dx == 0:
            dx = 1e-6
        b[i] = t[i]
        c[i] = (3.0 * m[i + 2] - 2.0 * t[i] - t[i + 1]) / dx
        d[i] = (t[i] + t[i + 1] - 2.0 * m[i + 2]) / (dx * dx)
    return {"algo": ALGO_AKIMA, "x": xs, "y": ys, "b": b, "c": c, "d": d}


def fit_curve(anchors, algo=ALGO_CUBIC):
    """锚点 + 算法 → 拟合结果（纯数据 dict，可单独传给求值函数）。"""
    anchors = sanitize_anchors(anchors)
    if algo == ALGO_LINEAR:
        return _fit_linear(anchors)
    if algo == ALGO_AKIMA:
        return _fit_akima(anchors)
    return _fit_cubic(anchors)


# --------------------------------------------------------------------------- #
# 求值（标量版，与 C 的 interpolate 一一对应）
# --------------------------------------------------------------------------- #
def _segment(xs, x):
    """x 落在第几段（0 ~ len-2）。调用前已保证 x 在 [xs[0], xs[-1]] 内。"""
    i = 0
    while i < len(xs) - 2 and x > xs[i + 1]:
        i += 1
    return i


def eval_curve(x, fit):
    """标量求值（x 已假定在 [0,1]；超出锚点范围时平推端点值）。"""
    xs, ys = fit["x"], fit["y"]
    if x > xs[-1]:
        return ys[-1]
    if x < xs[0]:
        return ys[0]
    i = _segment(xs, x)
    diff = x - xs[i]
    if fit["algo"] == ALGO_LINEAR:
        return ys[i] + fit["slopes"][i] * diff
    return (ys[i] + fit["b"][i] * diff
            + fit["c"][i] * diff * diff + fit["d"][i] * diff ** 3)


# --------------------------------------------------------------------------- #
# LUT（numpy 向量化，节点实际走这条）
# --------------------------------------------------------------------------- #
def build_lut(anchors, algo=ALGO_CUBIC, size=LUT_SIZE):
    """拟合 → 65536 项 float32 LUT（`y = f(i/65535)`，夹到 [0,1]）。

    与 Siril `generate_lut()` 同口径：线性/样条在 LUT 采样点上向量化
    求值，不在逐像素循环里调 Python 函数。
    """
    fit = fit_curve(anchors, algo)
    xs = np.asarray(fit["x"], dtype=np.float64)
    ys = np.asarray(fit["y"], dtype=np.float64)
    n = len(xs)
    grid = np.arange(size, dtype=np.float64) / float(size - 1)
    # 段号：grid 落在 [xs[i], xs[i+1]]；超出右端平推、左端平推
    seg = np.searchsorted(xs, grid, side="right") - 1
    seg = np.clip(seg, 0, n - 2)
    diff = grid - xs[seg]
    if fit["algo"] == ALGO_LINEAR:
        slopes = np.asarray(fit["slopes"], dtype=np.float64)
        y = ys[seg] + slopes[seg] * diff
    else:
        b = np.asarray(fit["b"], dtype=np.float64)
        c = np.asarray(fit["c"], dtype=np.float64)
        d = np.asarray(fit["d"], dtype=np.float64)
        y = ys[seg] + b[seg] * diff + c[seg] * diff * diff + d[seg] * diff ** 3
    # 超出锚点范围的部分平推首末值（searchsorted 已把它们归到首/末段，
    # 但首段左侧与末段右侧要直接取端点 y，不能按段内多项式外推）
    y = np.where(grid < xs[0], ys[0], y)
    y = np.where(grid > xs[-1], ys[-1], y)
    return np.clip(y, 0.0, 1.0).astype(np.float32)


def apply_lut(arr, lut):
    """用 LUT 查表变换一个 [0,1] 的 float32 数组（四舍五入到最近采样点）。"""
    a = np.clip(np.asarray(arr, dtype=np.float32), 0.0, 1.0)
    idx = np.rint(a * np.float32(len(lut) - 1)).astype(np.intp)
    np.clip(idx, 0, len(lut) - 1, out=idx)
    return lut[idx]
