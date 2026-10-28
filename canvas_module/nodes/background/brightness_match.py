# -*- coding: utf-8 -*-
"""亮度匹配 —— 把多帧的背景电平和信号强度对齐到指定参考帧。

要解决的问题
------------
同一批素材来自不同晚上、不同视场，背景（月光、光污染）和星云亮度都会
不一致。直接拼在一起或叠加，接缝处会有明显的亮度跳变。

为什么"整体亮度"不能当目标值（本节点最关键的取舍）
--------------------------------------------------
用户最初的说法是「整体亮度、背景亮度都调成和参考帧一样」。但**视场不同**
时这两个要求会互相打架：

    参考帧里星云占画面 20%，另一帧只拍到星云边缘、占 5%。把后者的
    全图平均值拉到跟参考帧一样，就等于把那 5% 的星云拉到四倍亮 ——
    背景的数字对了，画面反而更花。

原因是"全图均值"由**星云占比**和**曝光**共同决定，视场一变占比就变，
这个数就不再是"亮度基准"。真正跨视场也站得住的量只有两个：

    背景电平    天空处处一样（同一片天、同一晚），跨视场也是同一个数
    重叠区像素  两帧拍到同一块天时逐像素一一对应，能算出真实换算关系

所以本节点只认这两个。**整体均值只写进日志给人对照，不参与计算。**

三条处理路径（逐帧自动判断，不用用户选）
----------------------------------------
1. **两帧都有解算过坐标（WCS）** → 直接用天球坐标算出"本帧的哪一块天落在
   参考帧的哪一块"上，在重叠处逐像素回归，得 `参考 = a × 本帧 + b`。
   ★ 这是唯一**不受尺寸、比例尺、旋转影响**的定位方式，马赛克各片正是
   这种情况（每片叠的帧数不同 → 裁出来的尺寸都不一样）。
   背景、星云、星点全部按真实换算对齐。
2. **没有坐标头** → 退回相位相关找平移（要求两帧同尺寸）。
3. **都找不到重叠** → 只对齐背景：`b` 让背景齐平；`a` 按参数取 `参考背景 ÷
   本帧背景`（连信号一起按曝光/透明度比例缩放）或 1（只平移）。

⚠️ 第 3 条只是兜底，**不能保证星云一致**。2026-10-28 用蝴蝶星云 28 帧马赛
克各片实测：只按背景比例缩放时，同一块星云在两片上的亮度差是 -5% ~ -71%，
而且会让原本接近的两片差得更远（-13% → -30%）。原因是"背景比例≈透光率
比例"这条推断不成立 —— 背景差异来自光害/月光，信号差异来自滤镜与曝光，
两者不同源。所以只要是能定位的帧，就一定要走第 1 条。

找重叠为什么先试坐标、再试相位相关
----------------------------------
有 WCS 时，定位是**确定性的**：`pixel_to_world` → `world_to_pixel`，
尺寸不同、比例尺不同、旋转都能对上，马赛克各片正是如此。相位相关只能
处理"同尺寸 + 纯平移"，星点匹配又要检测星点、建描述子、跑 RANSAC，
几十行还得调参。

没有 WCS 时才用相位相关：十行就够，而且它先把幅度归一化了 —— 对两帧的
整体亮度差天然免疫，正好是我们要的性质。

⚠️ 相位相关只认纯平移。焦距不同（广域 vs 特写）或转过角度的两帧会找不到
峰，那时退回路径 3，日志里说明。不做假动作。

写盘口径
--------
**就地覆盖原素材**（用户 2026-10-28 口径，与「测光法色彩校准」一致）：
目录里文件数不变，改的只是像素值。参考帧本身**一个字节都不动**。

- 先写同目录的 `.bmtmp` 再 `os.replace()` 顶替，中途失败不会留下半张坏图；
- 位深跟随原文件：整数图四舍五入并夹回 dtype 范围，被夹掉的像素数写进日志；
- 图像头原样带走（WCS、REFFRAME 都在里面），`BITPIX` / `NAXIS*` /
  `BZERO` / `BSCALE` 清掉交给 astropy 按新数据重算 —— 留着旧的会跟新
  位深打架（「保存图像」那边已经摸过这个坑）。
"""

import os

from ...graphics.port_item import GENERIC
from ...widgets.param_widgets import ParamSpec
from ..base import BaseNode
from ..base_node import CAT_BG

# 找重叠前把图降到这个边长以内。1080×1920 原尺寸做 FFT 也不算慢，但降下来
# 能快一个数量级；位移精度降到 1/4 像素完全够（重叠区有几十万像素）。
SEARCH_MAX = 512
# 重叠面积低于整幅图的这个比例就当"没有重叠"。几千像素也拟合得出直线，
# 但那么小的交集多半是误判出来的，宁可走背景对齐这条稳的路。
MIN_OVERLAP = 0.05
# 主峰相对次峰的倍数门槛。理想峰是 1.0，真匹配时次峰通常只有 0.1~0.3。
PEAK_RATIO = 2.5
# 认了位移之后再用真实重叠区验一次相关系数（防止峰找错方向）。
MIN_CORR = 0.25
# 接力时**配对**的硬门槛，比对参考帧单次配对严得多。
# 理由：链式对齐的误差会**累乘**。一次 6% 重叠、相关 0.77 的劣质配对能算出
# 0.131 的增益，下一环再乘 0.050，两环下来累计 0.0065 —— 图直接被压成黑的。
# 2026-10-28 在蝴蝶星云 28 帧上实测过这个后果（g5/g17 同一天区跑完差 612%）。
# 宁愿这一帧走背景对齐（至少背景齐），也不能让整条链子跑飞。
RELAY_MIN_OVERLAP = 0.15
RELAY_MIN_CORR = 0.90
# 同一天区相邻两片，亮度差 2.5 倍已经算极端；超出说明这对素材不是"同一片天
# 的两次曝光"，而是不同滤镜/不同目标的跨类配对，不适合做线性换算。
RELAY_GAIN = (0.40, 2.50)
# 重叠区做回归时每隔几个像素取一个点。150 万像素的重叠隔 4 个取一个
# 还有十万点，够稳且快。
FIT_SAMPLE = 4
# 估背景时剔除几倍标准差以外的像素（星点、星云芯）。3σ 与「自动边缘裁剪」
# 保持一致。
BG_SIGMA = 3.0
# 回归迭代几轮。第一轮被星点拉偏，剔一次离群点后再拟合就稳了，三轮以上收益极小。
FIT_ROUNDS = 3
# 增益的合理区间。超出说明背景统计不可信（比如整幅近乎全黑），与其硬算出
# 一个离谱的倍数，不如跳过这一帧并点名。
GAIN_MIN = 0.05
GAIN_MAX = 20.0
# 统计背景时最多用多少像素。中位数对样本量极不敏感，等距抽样到 50 万点
# 与全量的差在 0.1% 以内，但快四倍 —— 分通道时一帧要算三次，省下来可观。
STATS_MAX_PX = 500000
# 按坐标找重叠时在参考帧上采多少个点。8 万个点拟合一条直线绰绰有余
# （最小二乘的斜率精度 ~ 1/sqrt(n)），再多只是慢。
WCS_SAMPLE_TARGET = 80000
# 按坐标找到的重叠点少于这个数就当没有重叠：太少说明两片其实不挨着，
# 或者坐标头不准，拟合出来的直线不可信。
WCS_MIN_POINTS = 500
# 判"两帧挨不挨着"用的粗探点数。只回答有没有重叠、大概多少，
# 不需要精度 —— 两两都要探一遍，28 帧就是 378 次，点多了白费。
PROBE_POINTS = 3000


def _np():
    """延迟导入 numpy（没装 numpy 的机器上本模块也要能 import）。"""
    import numpy as np
    return np


# --------------------------------------------------------------------------- #
# 纯计算（不碰 Qt、不碰 ctx，便于单独验证）
# --------------------------------------------------------------------------- #
def channel_axis(arr):
    """三维数据里哪一维是通道轴（长度 3 或 4）；二维返回 -1。

    两种排布都认：`(C, H, W)`（siril 存的）与 `(H, W, C)`（相机软件常见的）。
    判据是"哪一维长度是 3 或 4"，不写死第 0 维 —— 后者在 `(H, W, 3)` 上
    会把高度当通道数。
    """
    if getattr(arr, "ndim", 0) != 3:
        return -1
    for ax in (0, 2):
        if arr.shape[ax] in (3, 4):
            return ax
    return -1


def channel_views(arr):
    """把数据拆成"每通道一个二维视图"（视图，不复制）。

    返回 `(视图列表, 通道轴)`；二维数据返回 `([arr], -1)`。
    用切片而不是 `np.take`：后者会复制，一张 6M 像素的彩色图白占 70MB。
    """
    ax = channel_axis(arr)
    if ax < 0:
        return [arr], -1
    if ax == 0:
        return [arr[i] for i in range(arr.shape[0])], 0
    return [arr[:, :, i] for i in range(arr.shape[2])], 2


def lum_of(arr):
    """压成二维亮度图（彩色取通道平均）。

    只用于"找重叠"和"打日志"，**不用于写盘** —— 写盘永远按原通道数逐个
    通道处理，否则彩色图会被压成灰的。
    """
    np = _np()
    views, ax = channel_views(arr)
    if ax < 0:
        return np.asarray(arr, dtype=np.float32)
    return np.mean([np.asarray(v, dtype=np.float32) for v in views], axis=0)


def frame_stats(arr2d):
    """估一张二维图的 `(背景电平, 噪声, 全图均值)`。

    背景 = **3σ 剔除后的中位数**：先算中位数与 `1.4826×MAD`（稳健噪声，
    不被少数亮像素带偏），丢掉离中位数超过 3σ 的像素（星点、星云芯），
    剩下的再取中位数。直接取全图中位数会被大片亮星云整体抬高，那是
    "画面有多亮"而不是"天空有多亮"。

    噪声算不出来（整幅同值）时退回标准差，再不行给个极小值防后面除零。
    """
    np = _np()
    a = np.asarray(arr2d, dtype=np.float32)
    if a.size == 0:
        return 0.0, 0.0, 0.0
    mean = float(np.mean(a, dtype=np.float64))
    # 大图先等距抽样：中位数对样本量不敏感，抽样能省三倍时间
    step = max(1, int(np.sqrt(float(a.size) / float(STATS_MAX_PX))))
    if step > 1:
        a = a[::step, ::step]
    med = float(np.median(a))
    mad = float(np.median(np.abs(a - med)))
    sigma = 1.4826 * mad
    if not np.isfinite(sigma) or sigma <= 0.0:
        sigma = float(np.std(a))
    if not np.isfinite(sigma) or sigma <= 0.0:
        sigma = 1e-6
    keep = np.abs(a - med) <= BG_SIGMA * sigma
    bg = float(np.median(a[keep])) if bool(keep.any()) else med
    return bg, sigma, mean


def _downsample(arr2d, limit=SEARCH_MAX):
    """等距抽样降采样。返回 `(小图, 步长)`；步长为 1 时返回原数组。

    不插值：相位相关只关心"整体平移多少"，插值的平滑反而让峰变宽。
    步长要一起返回 —— 位移得乘回原尺寸，两处各算一遍必然有一次忘改。
    """
    h, w = arr2d.shape
    step = max(1, int(max(h, w) // int(limit)))
    if step <= 1:
        return arr2d, 1
    return arr2d[::step, ::step], step


def estimate_shift(ref2d, cur2d):
    """相位相关估 `cur` 相对 `ref` 的整体平移。

    Returns:
        `(sx, sy, score)` 或 None。sx/sy 的含义：

            cur(x, y) ≈ ref(x - sx, y - sy)

        即"本帧是把参考帧向右下挪了 (sx, sy)"。尺寸不同 / 图太小 /
        峰不明显时返回 None。

    用 fftshift 的理由：不做的话负位移会绕到数组末尾，要自己写取模换算，
    多一处容易错的地方。
    """
    np = _np()
    a = np.asarray(ref2d, dtype=np.float32)
    b = np.asarray(cur2d, dtype=np.float32)
    if a.shape != b.shape:
        return None
    h, w = a.shape
    if h < 16 or w < 16:
        return None

    # 汉宁窗压掉边缘不连续：重叠以外的部分内容完全不同，不压的话那圈硬边
    # 会在相关图上造出一堆假峰。
    win = np.outer(np.hanning(h), np.hanning(w)).astype(np.float32)
    aa = (a - np.float32(a.mean())) * win
    bb = (b - np.float32(b.mean())) * win

    fa = np.fft.rfft2(aa)
    fb = np.fft.rfft2(bb)
    cross = fa * np.conj(fb)
    mag = np.abs(cross)
    mag[mag < 1e-12] = 1e-12
    corr = np.fft.irfft2(cross / mag, s=(h, w))
    corr = np.fft.fftshift(corr)

    cy, cx = h // 2, w // 2
    idx = int(np.argmax(corr))
    py, px = divmod(idx, w)
    # ⚠️ 符号在这里翻一次（v0.9.46 实测校准，不是笔误）：
    # 相位相关 `irfft2(F_ref · conj(F_cur))` 的峰落在**负位移**上，
    # 直接拿 px-cx 会得到与"cur 是 ref 平移了多少"相反的符号。
    # 反了之后重叠区两边内容对不上、相关系数趋近 0，节点会**永远走背景对齐**
    # 那条兜底路 —— 表面看"这批素材本来就没重叠"，是最难查的一类假象。
    # `_dev/_check_canvas_brightness.py` 第 3 节用已知平移的合成星场钉死这一条。
    sx = cx - px
    sy = cy - py

    peak = float(corr[py, px])
    # 次峰要把主峰附近挖掉再找，否则永远找到主峰旁边那个数
    tmp = corr.copy()
    tmp[max(0, py - 3):min(h, py + 4),
        max(0, px - 3):min(w, px + 4)] = -np.inf
    rest = float(np.max(tmp)) if tmp.size else 0.0
    second = max(rest, 1e-9)
    score = peak / second

    if score < PEAK_RATIO:
        return None
    return int(sx), int(sy), float(score)


def overlap_slices(ref_shape, sx, sy):
    """按位移算出两边的重叠切片。

    Returns:
        `(ref_y, ref_x, cur_y, cur_x, 占比)` 或 None（一点都不重叠时）。

    口径与 `estimate_shift()` 一致：`cur(x,y) ≈ ref(x-sx, y-sy)`，所以 ref
    取 `[x0, x1)` 时，cur 的对应位置要整体右移 sx。
    """
    h, w = int(ref_shape[0]), int(ref_shape[1])
    x0 = max(0, -sx)
    x1 = min(w, w - sx)
    y0 = max(0, -sy)
    y1 = min(h, h - sy)
    if x1 <= x0 or y1 <= y0:
        return None
    frac = float((x1 - x0) * (y1 - y0)) / float(w * h)
    return (slice(y0, y1), slice(x0, x1),
            slice(y0 + sy, y1 + sy), slice(x0 + sx, x1 + sx), frac)


def wcs_of(header):
    """从 FITS 头建二维天球坐标；没有可用坐标时返回 None。

    两处讲究：

    1. **必须 `naxis=2`**。彩色立方体（`(3, H, W)`）的头里 `NAXIS=3`，
       直接 `WCS(header)` 会让 wcslib 报「SIP 畸变只支持二维，但检测到三维」
       然后抛异常 —— 整条坐标定位就静默失效了。
    2. 用 `has_celestial` 判有没有真正可用的天球坐标。有些帧的头里只有
       一堆 `CTYPE` 占位值或没解算，`WCS()` 能建出来但换算出的坐标是假的；
       这种宁可当"没有坐标"，退回相位相关，也不要用假坐标去配重叠。
    """
    if header is None:
        return None
    try:
        from astropy.wcs import WCS
    except ImportError:
        return None
    try:
        w = WCS(header, naxis=2)
        if not bool(w.has_celestial):
            return None
    except Exception:                                # noqa: BLE001
        return None
    return w


def sample_overlap(ref_shape, ref_wcs, cur_shape, cur_wcs,
                   target=WCS_SAMPLE_TARGET, min_points=None):
    """按天球坐标在参考帧上网格采点，映射到本帧，取"两边都拍到"的那些点。

    Returns:
        `(参考y, 参考x, 本帧y, 本帧x, 重叠占比)` 或 None。

        占比的口径是"**参考帧**的采样点里有多少比例落在本帧画幅内"，
        不是两帧面积之比 —— 后者在尺寸悬殊时会给出一个看着很大、实际
        没几个点的数。

    为什么在参考帧上采样、再去本帧找位置（而不是反过来）：这样"分母"
    固定是参考帧，占比可以和其他帧横向比较；而且参考帧的形状在所有帧的
    处理里都一样，步长算一次就够。

    为什么允许比例尺和旋转不同：这正是它比相位相关强的地方。马赛克
    拼接各片的尺寸、朝向都可能不同，只有坐标能把它们对上。
    """
    np = _np()
    h, w = int(ref_shape[0]), int(ref_shape[1])
    h2, w2 = int(cur_shape[0]), int(cur_shape[1])
    if h < 8 or w < 8 or h2 < 8 or w2 < 8:
        return None

    # 步长按"目标点数"反推，但不小于 2 —— 相邻像素几乎完全相关，
    # 采密了只是把同一条信息数很多遍。
    step = max(2, int(np.sqrt(float(h) * float(w) / float(max(1, target)))))
    yy, xx = np.mgrid[0:h:step, 0:w:step]
    xx = xx.ravel().astype(np.float64)
    yy = yy.ravel().astype(np.float64)
    if xx.size == 0:
        return None

    try:
        sky = ref_wcs.pixel_to_world(xx, yy)
        x2, y2 = cur_wcs.world_to_pixel(sky)
    except Exception:                                # noqa: BLE001
        return None
    x2 = np.asarray(x2, dtype=np.float64)
    y2 = np.asarray(y2, dtype=np.float64)
    ok = np.isfinite(x2) & np.isfinite(y2)
    ok &= (x2 >= 0.0) & (x2 < float(w2) - 1.0)
    ok &= (y2 >= 0.0) & (y2 < float(h2) - 1.0)
    n = int(ok.sum())
    need = WCS_MIN_POINTS if min_points is None else int(min_points)
    if n < need:
        return None
    frac = float(n) / float(xx.size)
    return (yy[ok].astype(np.int64), xx[ok].astype(np.int64),
            np.rint(y2[ok]).astype(np.int64), np.rint(x2[ok]).astype(np.int64),
            frac)


def probe_frac(shape_a, wcs_a, shape_b, wcs_b, target=PROBE_POINTS):
    """两帧之间重叠了多少（只算占比，粗探）。没有坐标时返回 -1。

    ⚠️ 下限要按**粗探的点数**缩放，不能沿用回归那条 500 点的门槛：
    3000 点探到 5% 的重叠只有 150 点，用 500 点当门槛会把真重叠的帧
    全部判成"不挨着" —— 2026-10-28 就这么把 3 帧该接力的漏掉了。
    """
    if wcs_a is None or wcs_b is None:
        return -1.0
    need = max(20, int(target) // 100)
    got = sample_overlap(shape_a, wcs_a, shape_b, wcs_b, target=target,
                         min_points=need)
    return 0.0 if got is None else float(got[4])


def fit_linear(cur_vals, ref_vals):
    """稳健拟合 `参考 = a × 本帧 + b`。返回 `(a, b, 点数, 相关系数)`。

    迭代 `FIT_ROUNDS` 轮：每轮拟合后按残差的 3×MAD 剔一遍离群点。星点在各帧
    里可能已经饱和或裁剪过，它们会把斜率往低处拉；剔掉之后剩下的绝大部分是
    背景和星云，斜率才是曝光/透明度的真实比例。

    点数不足或算不出有限值时返回 `(None, None, 0, 0.0)`：这里不抛异常，也
    不猜一个默认值 —— 猜出来的斜率会静默改掉用户的图。
    """
    np = _np()
    x = np.asarray(cur_vals, dtype=np.float64).ravel()
    y = np.asarray(ref_vals, dtype=np.float64).ravel()
    ok = np.isfinite(x) & np.isfinite(y)
    x = x[ok]
    y = y[ok]
    if x.size < 64:
        return None, None, int(x.size), 0.0

    keep = np.ones(x.size, dtype=bool)
    a = b = None
    for _ in range(FIT_ROUNDS):
        xx = x[keep]
        yy = y[keep]
        if xx.size < 64:
            break
        if float(np.ptp(xx)) <= 0.0:       # 所有值都一样，斜率无从谈起
            return None, None, int(xx.size), 0.0
        a, b = np.polyfit(xx, yy, 1)
        a = float(a)
        b = float(b)
        if not (np.isfinite(a) and np.isfinite(b)):
            return None, None, int(xx.size), 0.0
        resid = y - (a * x + b)
        med = float(np.median(resid))
        mad = float(np.median(np.abs(resid - med)))
        sigma = 1.4826 * mad
        if not np.isfinite(sigma) or sigma <= 0.0:
            break
        new_keep = np.abs(resid - med) <= BG_SIGMA * sigma
        if bool(np.array_equal(new_keep, keep)):
            break
        keep = new_keep

    if a is None:
        return None, None, int(keep.sum()), 0.0
    xx = x[keep]
    yy = y[keep]
    corr = 0.0
    if xx.size > 2:
        sxx = float(np.std(xx))
        syy = float(np.std(yy))
        if sxx > 0.0 and syy > 0.0:
            corr = float(np.corrcoef(xx, yy)[0, 1])
    return a, b, int(xx.size), corr


def apply_linear(arr, a, b, channels=None):
    """按 `y = a×x + b` 变换像素，位深跟随原数组。

    Args:
        arr: 原始数组（2D 或 3D）。
        a, b: 默认系数。
        channels: `None` = 所有通道共用 a/b；给 `{通道序号: (a, b)}` 时按通道
            各用各的。

    Returns:
        `(新数组, 被夹掉的像素数)`。整数图四舍五入并夹回 dtype 范围，夹掉的
        像素数用来在日志里告诉用户"有多少亮星被削平了"。
    """
    np = _np()
    src_arr = np.asarray(arr)
    views, _ax = channel_views(src_arr)
    out = np.empty(src_arr.shape, dtype=src_arr.dtype)
    out_views, _ = channel_views(out)

    is_int = np.issubdtype(src_arr.dtype, np.integer)
    if is_int:
        info = np.iinfo(src_arr.dtype)
        lo, hi = float(info.min), float(info.max)
    else:
        lo = hi = 0.0

    clipped = 0
    for i, src in enumerate(views):
        ca, cb = (a, b) if channels is None else channels.get(i, (a, b))
        f = np.asarray(src, dtype=np.float32) * np.float32(ca) + np.float32(cb)
        if is_int:
            clipped += int(np.count_nonzero((f < lo) | (f > hi)))
            f = np.clip(f, lo, hi)
            out_views[i][...] = np.rint(f).astype(src_arr.dtype)
        else:
            out_views[i][...] = f.astype(src_arr.dtype)
    return out, clipped


def read_meta(path):
    """只读 FITS 头，拿天球坐标和图像尺寸（**不读像素**）。

    Returns:
        `(wcs, (行, 列), 错误串)`；成功时错误串为空，wcs 可能为 None（没解算）。

    为什么单独有这一个：接力对齐要先知道"谁跟谁挨着"，这只需要坐标，
    不需要 30MB 的像素。28 帧两两比一遍是 378 次，一次都读像素就白等了。
    """
    try:
        from astropy.io import fits
    except ImportError:
        return None, None, "本机没有 astropy"
    try:
        with fits.open(path, memmap=False) as hdul:
            hdr = hdul[0].header.copy()
    except Exception as e:                          # noqa: BLE001
        return None, None, "读 FITS 头失败：%s" % e
    n1 = int(hdr.get("NAXIS1") or 0)
    n2 = int(hdr.get("NAXIS2") or 0)
    if n1 <= 0 or n2 <= 0:
        return None, None, "头里没有图像尺寸"
    return wcs_of(hdr), (n2, n1), ""


def read_fits(path):
    """读第一 HDU。返回 `(数组, 头, 其余 HDU, 错误串)`；成功时错误串为空。"""
    np = _np()
    try:
        from astropy.io import fits
    except ImportError:
        return None, None, None, "本机没有 astropy，读不了 FITS"
    try:
        with fits.open(path, memmap=False) as hdul:
            data = hdul[0].data
            if data is None:
                return None, None, None, "文件里没有图像数据"
            arr = np.asarray(data)
            header = hdul[0].header.copy()
            rest = [h.copy() for h in hdul[1:]]
    except Exception as e:                          # noqa: BLE001
        return None, None, None, "读 FITS 失败：%s" % e
    return arr, header, rest, ""


def write_fits(path, data, header, rest):
    """把数据写回 `path`（就地覆盖，原子替换）。返回 `(成功?, 错误串)`。

    先写同目录临时文件再 `os.replace()`：`writeto(overwrite=True)` 是
    "先截断再写"，写一半崩掉原图就没了；`os.replace` 在同一分区上是原子的，
    最坏情况是原图完好无损。
    """
    np = _np()
    try:
        from astropy.io import fits
    except ImportError:
        return False, "本机没有 astropy，写不了 FITS"

    hdr = header.copy() if header is not None else fits.Header()
    for k in ("BITPIX", "NAXIS", "NAXIS1", "NAXIS2", "NAXIS3", "NAXIS4",
              "BZERO", "BSCALE", "DATAMIN", "DATAMAX"):
        hdr.pop(k, None)

    tmp = path + ".bmtmp"
    try:
        hdu = fits.PrimaryHDU(data=np.asarray(data), header=hdr)
        fits.HDUList([hdu] + list(rest or [])).writeto(tmp, overwrite=True)
        os.replace(tmp, path)
    except Exception as e:                          # noqa: BLE001
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except OSError:
            pass
        return False, "写 FITS 失败：%s" % e
    return True, ""


# --------------------------------------------------------------------------- #
# 节点
# --------------------------------------------------------------------------- #
class BrightnessMatchNode(BaseNode):

    node_type = "background/brightness_match"
    title = "亮度匹配"
    category = CAT_BG

    inputs = [
        ("图像", GENERIC, False, True),
    ]
    outputs = [
        ("图像", GENERIC),
    ]

    params = [
        # `choices` 留空 + `choices_from="frames"`：选项由界面按"上游接进来的
        # 帧文件名"现填（见 `graphics/node_item.py::_sync_frame_choices`）。
        # 留空还有第二个作用：`ParamSpec.clamp()` 只在校验 `choices` 非空时
        # 才把值打回默认，空元组正好让"文件名"这种动态值原样通过。
        ParamSpec("参考帧", "combo", default="", choices=(),
                  choices_from="frames"),
        ParamSpec("彩色处理", "combo", default="合并算一次",
                  choices=["合并算一次", "分通道各自"]),
        ParamSpec("无重叠时", "combo", default="按比例缩放",
                  choices=["按比例缩放", "只对齐背景"]),
    ]

    description = ("把多帧的背景与信号亮度对齐到参考帧：能自动找重叠区做"
                   "逐像素换算，找不到就按背景比例缩放。就地覆盖原素材")

    # 全程本地算（读像素、拟合、写回都不经 siril）
    needs_siril = False

    # ---------------------------------------------------------------- #
    # 读数
    # ---------------------------------------------------------------- #
    def frames_of(self, ctx):
        """本节点要处理的帧列表。

        多帧清单由上游「加载 FITS」塞进 `ctx.extra["frames"]`（跨节点由引擎
        白名单带过来）；拿不到就退回单帧。写法与「测光法色彩校准」「保存图像」
        一致 —— 多帧在节点之间怎么传递只有一个来源。
        """
        fs = ctx.extra.get("frames") if isinstance(ctx.extra, dict) else None
        if isinstance(fs, (list, tuple)) and fs:
            return [str(f) for f in fs if str(f).strip()]
        one = ctx.first_input()
        return [one] if one else []

    def per_channel(self, ctx):
        """是否分通道各算各的。

        「合并算一次」= 三通道共用一组系数，白平衡原样保留；「分通道各自」=
        每通道单独算背景和增益，顺带把色偏也拉平。默认合并 —— 颜色是
        「测光法色彩校准」的职责，两个节点别互相踩。
        """
        return str(ctx.p("彩色处理", "合并算一次")) == "分通道各自"

    def scale_signal(self, ctx):
        """无重叠时，信号要不要跟着背景比例缩放。"""
        return str(ctx.p("无重叠时", "按比例缩放")) != "只对齐背景"

    # ---------------------------------------------------------------- #
    # 参考帧定位
    # ---------------------------------------------------------------- #
    @staticmethod
    def pick_reference(frames, want):
        """按参数值在帧清单里找参考帧下标；找不到返回 -1。

        三种写法都认：完整路径、带扩展名的文件名、不带扩展名的主干。用户从
        下拉选出来的是文件名，但项目文件是文本可改的，手写全路径或漏了扩展名
        也该能用。
        """
        want = str(want or "").strip()
        if not want:
            return 0
        norm = os.path.normcase(os.path.abspath(want))
        for i, f in enumerate(frames):
            if os.path.normcase(os.path.abspath(str(f))) == norm:
                return i
        base = os.path.normcase(os.path.basename(want))
        for i, f in enumerate(frames):
            if os.path.normcase(os.path.basename(str(f))) == base:
                return i
        stem = os.path.normcase(os.path.splitext(base)[0])
        for i, f in enumerate(frames):
            if os.path.normcase(os.path.splitext(
                    os.path.basename(str(f)))[0]) == stem:
                return i
        return -1

    @staticmethod
    def _bg_gain(cur_bg, ref_bg, scale):
        """只有背景可依时的一对系数（背景对齐 + 可选缩放）。

        `b` 由"背景必须对齐"直接解出来，所以背景一定齐平；`a` 是信号倍数。

        `a = ref_bg / cur_bg` 的依据：背景光和星云光来自同一片天、同一层
        大气，月光或薄云会**同比例**削弱它们。拿背景的比值当整幅图的缩放比，
        是推断而不是硬凑。用户也可以选「只对齐背景」把 a 固定成 1。
        """
        a = 1.0
        if scale:
            if float(cur_bg) > 1e-6:
                cand = float(ref_bg) / float(cur_bg)
                if GAIN_MIN <= cand <= GAIN_MAX:
                    a = cand
        b = float(ref_bg) - a * float(cur_bg)
        return a, b

    # ---------------------------------------------------------------- #
    # 主流程
    # ---------------------------------------------------------------- #
    def process(self, ctx):
        """从参考帧出发，**一层层接力**把亮度对齐（就地覆盖）。

        为什么不是"每帧各自对参考帧"：参考帧只能约束**跟它直接拍到一起**的
        那几帧。一整片马赛克里，中间那些片跟参考帧根本不相邻，硬对只能退回
        背景对齐 —— 2026-10-28 用蝴蝶星云 28 帧实测，兜底那条路让同一块星云
        的亮度差到 -30%~-71%，还会把本来接近的两片弄得更远（-13% → -30%）。

        接力的做法：先对齐与参考帧直接重叠的帧，再拿这些**已经对齐好的**帧
        当参考去对齐下一圈，一层层传下去。这样整片马赛克都串在同一个亮度
        基准上，而不只是参考帧旁边那几片。

        每轮都挑"与已对齐帧重叠最多"的那一帧先做 —— 重叠越多拟合越稳，
        误差也不会顺着链条一级级放大。

        没有 `to_siril_command()` = 不需要外部软件，引擎走本地分支。每帧过程
        写进 `ctx.extra["log"]`，引擎会逐行推到节点日志。
        """
        logs = ctx.extra.setdefault("log", [])

        frames = self.frames_of(ctx)
        if not frames:
            ctx.extra["note"] = "上游没有帧，未处理"
            return None
        if len(frames) < 2:
            ctx.extra["output_path"] = frames[0]
            ctx.extra["note"] = "只有 1 帧，无需匹配"
            logs.append("只有 1 帧，无需匹配")
            return frames[0]

        want = str(ctx.p("参考帧", "") or "").strip()
        ri = self.pick_reference(frames, want)
        if ri < 0:
            logs.append("没找到指定的参考帧 %r，改用第 1 帧" % want)
            ri = 0
        ref_path = frames[ri]
        num_of = {p: i + 1 for i, p in enumerate(frames)}

        ref_arr, ref_hdr, ref_rest, err = read_fits(ref_path)
        if ref_arr is None:
            ctx.extra["note"] = "参考帧读不了：%s" % err
            logs.append("参考帧读不了：%s" % err)
            ctx.extra["output_path"] = frames[0]
            return frames[0]

        ref_views, _rax = channel_views(ref_arr)
        ref_wcs = wcs_of(ref_hdr)
        ref_per_ch = self.per_channel(ctx) and len(ref_views) > 1
        ref_bgs = [frame_stats(v)[0] for v in ref_views]
        ref_lum = lum_of(ref_arr)
        ref_bg, _ref_sig, ref_mean = frame_stats(ref_lum)
        ref_small, ref_step = _downsample(ref_lum)      # 相位相关用（边长 ≤512）

        logs.append("参考帧：第 %d 帧 %s   背景 %.1f   整体 %.1f"
                    % (ri + 1, os.path.basename(ref_path), ref_bg, ref_mean))
        if ref_wcs is None:
            logs.append("           参考帧头里没有可用的天球坐标，只能按尺寸找重叠")
        if ref_per_ch:
            logs.append("           分通道背景：%s"
                        % " / ".join("%.1f" % v for v in ref_bgs))

        # ---------------- 坐标缓存（只存坐标，不存像素）------------------------#
        # ★ 回归必须**重读父帧的像素**，不能拿降采样小图凑：小图索引只能精确到
        #   4 个原像素，取整误差 ±2 像素，星点会大片配错 —— 2026-10-28 实测这样
        #   会把 a 从 0.409 带偏到 0.302、相关性从 0.95 掉到 0.81。代价是每帧
        #   多读一次盘（约 0.4 秒），换来的是与"直接对参考帧"完全一致的精度。
        aligned = [ref_path]
        pending = [p for p in frames if p != ref_path]
        scale = self.scale_signal(ctx)
        done = 0
        relay_n = 0
        skipped = []
        probes = {}
        meta_cache = {}

        def meta_of(path):
            if path not in meta_cache:
                meta_cache[path] = read_meta(path)
            return meta_cache[path]

        def probe(cur_path):
            """这一帧与各个已对齐帧的最大重叠比例（同一对只算一次）。"""
            cw, cshape, _e = meta_of(cur_path)
            if cw is None or not cshape:
                return 0.0, None
            best_f, best_p = 0.0, None
            for ap in aligned:
                key = (cur_path, ap)
                if key not in probes:
                    aw, ashape, _ae = meta_of(ap)
                    probes[key] = probe_frac(cshape, cw, ashape, aw)
                fr = probes[key]
                if fr > best_f:
                    best_f, best_p = fr, ap
            return best_f, best_p

        # 坐标对得上但拟合不出来（点太少 / 相关太低）的帧记在这里，别反复试
        bad = set()

        while pending:
            pick = None
            for cp in pending:
                if cp in bad:
                    continue
                fr, ap = probe(cp)
                if ap is not None and fr >= RELAY_MIN_OVERLAP:
                    if pick is None or fr > pick[0]:
                        pick = (fr, cp, ap)
            if pick is None:
                break
            frac, cp, ap = pick
            name = os.path.basename(str(cp))
            arr, hdr, rest, cerr = read_fits(cp)
            if arr is None:
                skipped.append("%s（%s）" % (name, cerr))
                pending.remove(cp)
                continue
            views, _cax = channel_views(arr)
            if len(views) != len(ref_views):
                skipped.append("%s（通道数 %d 与参考帧 %d 不同）"
                               % (name, len(views), len(ref_views)))
                pending.remove(cp)
                continue

            lum = lum_of(arr)
            cur_bg, _sig, cur_mean = frame_stats(lum)
            cur_wcs = wcs_of(hdr)
            # 父帧的像素（可能已经在它自己那轮被改写）= 本帧应该对齐到的目标
            parr, _ph, _pr, perr = read_fits(ap)
            if parr is None:
                bad.add(cp)
                continue
            p_lum = lum_of(parr)
            p_views, _pax = channel_views(parr)
            got = self._fit_on_wcs(p_lum, p_views, meta_of(ap)[0], lum, views,
                                   cur_wcs, ref_per_ch)
            if got is None:
                bad.add(cp)
                continue
            channels, a_show, b_show, corr, ofrac = got
            if corr < RELAY_MIN_CORR or not (RELAY_GAIN[0] <= a_show
                                             <= RELAY_GAIN[1]):
                # 劣质配对：宁可退回背景对齐，也不让它继续往下传
                bad.add(cp)
                continue

            new_arr, clipped = apply_linear(arr, a_show, b_show, channels)
            ok, werr = write_fits(cp, new_arr, hdr, rest)
            if not ok:
                skipped.append("%s（%s）" % (name, werr))
                pending.remove(cp)
                continue

            _b2, _s2, mean2 = frame_stats(lum_of(new_arr))
            aligned.append(cp)
            pending.remove(cp)
            done += 1
            if ap != ref_path:
                relay_n += 1

            extra = ""
            if clipped:
                extra = "  夹掉 %.2f%%" % (100.0 * clipped / max(1, arr.size))
            how = ("对齐参考帧" if ap == ref_path
                   else "接力自第 %d 帧" % num_of.get(ap, 0))
            logs.append("第 %d 帧 %s   背景 %.1f → %.1f   整体 %.1f → %.1f   "
                        "增益 %.3f   %s · 坐标定位回归 (重叠 %.0f%%, 相关 %.2f)%s"
                        % (num_of.get(cp, 0), name, cur_bg, _b2,
                           cur_mean, mean2, a_show, how, ofrac * 100.0,
                           corr, extra))

        # ---------------- 兜底：连不上任何已对齐帧的，退回背景对齐 ------------ #
        for cp in list(pending):
            name = os.path.basename(str(cp))
            arr, hdr, rest, cerr = read_fits(cp)
            if arr is None:
                skipped.append("%s（%s）" % (name, cerr))
                continue
            views, _cax = channel_views(arr)
            if len(views) != len(ref_views):
                skipped.append("%s（通道数 %d 与参考帧 %d 不同）"
                               % (name, len(views), len(ref_views)))
                continue
            lum = lum_of(arr)
            cur_bg, _sig, cur_mean = frame_stats(lum)
            cur_bgs = [frame_stats(v)[0] for v in views]
            same_size = tuple(arr.shape) == tuple(ref_arr.shape)
            pair = self._solve_pair(
                ref_lum, ref_small, ref_step, same_size, lum,
                ref_views, views, ref_bgs, cur_bgs, ref_per_ch, scale,
                name, logs, None, None)
            if pair is None:
                skipped.append("%s（无法计算系数）" % name)
                continue
            channels, a_show, b_show, how = pair
            new_arr, clipped = apply_linear(arr, a_show, b_show, channels)
            ok, werr = write_fits(cp, new_arr, hdr, rest)
            if not ok:
                skipped.append("%s（%s）" % (name, werr))
                continue
            done += 1
            _b2, _s2, mean2 = frame_stats(lum_of(new_arr))
            extra = ""
            if clipped:
                extra = "  夹掉 %.2f%%" % (100.0 * clipped / max(1, arr.size))
            logs.append("第 %d 帧 %s   背景 %.1f → %.1f   整体 %.1f → %.1f   "
                        "增益 %.3f   %s（没有可靠的重叠区）%s"
                        % (num_of.get(cp, 0), name, cur_bg, ref_bg,
                           cur_mean, mean2, a_show, how, extra))

        if done == 0:
            ctx.extra["output_path"] = ref_path
            ctx.extra["note"] = "没有可匹配的帧（%d 帧被跳过）" % len(skipped)
            if skipped:
                logs.append("被跳过：%s" % "；".join(skipped[:5]))
            return ref_path

        note = "%d 帧已匹配到参考帧（其中 %d 帧是接力传过来的），参考帧原样保留" \
            % (done, relay_n)
        if skipped:
            note += "；%d 帧跳过" % len(skipped)
            logs.append("被跳过：%s" % "；".join(skipped[:5]))
        ctx.extra["note"] = note
        ctx.extra["output_path"] = frames[0]
        return frames[0]

    # ---------------------------------------------------------------- #
    def _solve_pair(self, ref_lum, ref_small, ref_step, same_size, cur_lum,
                    ref_views, cur_views, ref_bgs, cur_bgs, ref_per_ch,
                    scale, name, logs, ref_wcs=None, cur_wcs=None):
        """给一帧求 `(逐通道系数, 展示用 a, 展示用 b, 方式说明)`。

        方式说明原样进日志：用户得能一眼看出这帧走的是"坐标定位回归"、
        "重叠区回归"还是"背景对齐" —— 三条路的可信度差一个数量级，不该
        让用户去猜。
        """
        # ---- 1) 先试坐标定位。尺寸、比例尺、旋转都不限，马赛克各片走这条 ----
        if ref_wcs is not None and cur_wcs is not None:
            got = self._fit_on_wcs(ref_lum, ref_views, ref_wcs,
                                   cur_lum, cur_views, cur_wcs, ref_per_ch)
            if got is not None:
                channels, a_mid, b_mid, corr, frac = got
                if corr >= MIN_CORR:
                    return (channels, a_mid, b_mid,
                            "坐标定位回归 (重叠 %.0f%%, 相关 %.2f)"
                            % (frac * 100.0, corr))
                logs.append("  %s：按坐标只找到 %.0f%% 的重叠、相关性 %.2f，"
                            "按无重叠处理" % (name, frac * 100.0, corr))

        # ---- 2) 没有坐标时用相位相关找纯平移（要求同尺寸）----
        if same_size:
            cur_small, _cstep = _downsample(cur_lum)
            shift = estimate_shift(ref_small, cur_small)
            if shift is not None:
                sx, sy, score = shift
                # 降采样图上的位移乘回原尺寸。亮度匹配对 1~2 像素的错位
                # 完全不敏感（重叠区几十万像素），不必再做亚像素精化。
                sx *= ref_step
                sy *= ref_step
                cut = overlap_slices(ref_lum.shape, sx, sy)
                if cut is not None:
                    ry, rx, cy_, cx_, frac = cut
                    if frac >= MIN_OVERLAP:
                        got = self._fit_on_overlap(
                            ref_lum, cur_lum, ry, rx, cy_, cx_,
                            ref_views, cur_views, ref_per_ch)
                        if got is not None:
                            channels, a_mid, b_mid, corr = got
                            if corr >= MIN_CORR:
                                return (channels, a_mid, b_mid,
                                        "重叠区回归 (重叠 %.0f%%, 相关 %.2f, "
                                        "峰 %.1f)" % (frac * 100.0, corr, score))
                            logs.append("  %s：找到重叠但相关性只有 %.2f，"
                                        "按无重叠处理" % (name, corr))

        # ---- 3) 退回背景对齐 ----
        if ref_per_ch:
            channels = {}
            for k in range(len(cur_views)):
                channels[k] = self._bg_gain(cur_bgs[k], ref_bgs[k], scale)
            a_show, b_show = channels[0]
            return (channels, a_show, b_show,
                    "分通道按背景对齐 (增益 %s)"
                    % " / ".join("%.3f" % v[0] for v in channels.values()))

        a, b = self._bg_gain(cur_bgs[0], ref_bgs[0], scale)
        how = "背景对齐 + 按比例缩放" if scale else "只对齐背景"
        return (None, a, b, how)

    def _fit_on_wcs(self, ref_lum, ref_views, ref_wcs,
                    cur_lum, cur_views, cur_wcs, ref_per_ch):
        """按天球坐标取重叠点做回归。返回 `(逐通道系数, a, b, 相关, 重叠占比)`。

        取点用**最近邻取整**而不是插值：亮度匹配对 1 像素的错位完全不敏感
        （重叠区动辄十万点，±1 像素对拟合的斜率影响在小数点后第四位），
        而插值会把星点抹圆、把小尺度的结构差抹掉，反而让"看起来相关"变好。
        """
        np = _np()
        got = sample_overlap(ref_lum.shape, ref_wcs, cur_lum.shape, cur_wcs)
        if got is None:
            return None
        ry, rx, cy_, cx_, frac = got
        if frac < MIN_OVERLAP:
            return None

        rv = np.asarray(ref_lum[ry, rx], dtype=np.float32)
        cv = np.asarray(cur_lum[cy_, cx_], dtype=np.float32)
        a, b, n, corr = fit_linear(cv, rv)
        if a is None or n < WCS_MIN_POINTS:
            return None

        if ref_per_ch:
            channels = {}
            for k in range(len(cur_views)):
                rk = np.asarray(ref_views[k][ry, rx], dtype=np.float32)
                ck = np.asarray(cur_views[k][cy_, cx_], dtype=np.float32)
                ka, kb, _kn, _kc = fit_linear(ck, rk)
                channels[k] = (ka, kb) if ka is not None else (a, b)
            return channels, a, b, corr, frac
        return None, a, b, corr, frac

    def _fit_on_overlap(self, ref_lum, cur_lum, ry, rx, cy_, cx_,
                        ref_views, cur_views, ref_per_ch):
        """在重叠区做回归。返回 `(逐通道系数, a, b, 相关系数)` 或 None。"""
        np = _np()
        step = (slice(None, None, FIT_SAMPLE), slice(None, None, FIT_SAMPLE))
        rv = np.asarray(ref_lum[ry, rx], dtype=np.float32)[step].ravel()
        cv = np.asarray(cur_lum[cy_, cx_], dtype=np.float32)[step].ravel()
        a, b, n, corr = fit_linear(cv, rv)
        if a is None or n < 256:
            return None

        if ref_per_ch:
            channels = {}
            for k in range(len(cur_views)):
                rk = np.asarray(ref_views[k][ry, rx],
                                dtype=np.float32)[step].ravel()
                ck = np.asarray(cur_views[k][cy_, cx_],
                                dtype=np.float32)[step].ravel()
                ka, kb, _kn, _kc = fit_linear(ck, rk)
                channels[k] = (ka, kb) if ka is not None else (a, b)
            return channels, a, b, corr
        return None, a, b, corr
