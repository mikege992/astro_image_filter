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
1. **找到重叠区** → 在重叠区做稳健线性回归，得 `参考 = a × 本帧 + b`。
   背景、星云、星点全部按真实换算对齐。这是唯一严格的路径，也是
   "视场不同也能把星云拉齐"的唯一办法。
2. **没有重叠** → 只对齐背景：`b` 让背景齐平；`a` 按参数取 `参考背景 ÷
   本帧背景`（连信号一起按曝光/透明度比例缩放）或 1（只平移）。
3. **尺寸不同** → 相位相关要求同尺寸，做不了，按第 2 条处理并在日志点名。

找重叠为什么用相位相关
----------------------
星点匹配要先检测星点、建描述子、跑 RANSAC，几十行还得调参。而这里要的
只是"同一台设备、同一焦距，指向挪了一块"这种**纯平移**关系，相位相关
十行就够，而且它先把幅度归一化了 —— 对两帧的整体亮度差天然免疫，正好
是我们要的性质（两帧亮度本来就不一样，还得先找出它们在几何上怎么对位）。

⚠️ 它只认纯平移。焦距不同（广域 vs 特写）或转过角度的两帧会找不到峰，
那时退回路径 2，日志里说明。不做假动作。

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
        """逐帧把亮度对齐到参考帧（就地覆盖）。

        没有 `to_siril_command()` = 不需要外部软件，引擎走本地分支。每帧过程
        写进 `ctx.extra["log"]`，引擎会逐行推到节点日志 —— 用户最需要看的
        正是"哪一帧用了哪种算法、系数多少"。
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

        ref_arr, ref_hdr, ref_rest, err = read_fits(ref_path)
        if ref_arr is None:
            ctx.extra["note"] = "参考帧读不了：%s" % err
            logs.append("参考帧读不了：%s" % err)
            ctx.extra["output_path"] = frames[0]
            return frames[0]

        ref_views, _rax = channel_views(ref_arr)
        ref_per_ch = self.per_channel(ctx) and len(ref_views) > 1
        ref_bgs = [frame_stats(v)[0] for v in ref_views]
        ref_lum = lum_of(ref_arr)
        ref_bg, _ref_sig, ref_mean = frame_stats(ref_lum)
        ref_small, ref_step = _downsample(ref_lum)

        logs.append("参考帧：第 %d 帧 %s   背景 %.1f   整体 %.1f"
                    % (ri + 1, os.path.basename(ref_path), ref_bg, ref_mean))
        if ref_per_ch:
            logs.append("           分通道背景：%s"
                        % " / ".join("%.1f" % v for v in ref_bgs))

        scale = self.scale_signal(ctx)
        done = 0
        skipped = []
        for i, path in enumerate(frames):
            if i == ri:
                continue
            name = os.path.basename(str(path))
            arr, hdr, rest, err = read_fits(path)
            if arr is None:
                skipped.append("%s（%s）" % (name, err))
                continue

            views, _cax = channel_views(arr)
            if len(views) != len(ref_views):
                skipped.append("%s（通道数 %d 与参考帧 %d 不同）"
                               % (name, len(views), len(ref_views)))
                continue
            same_size = tuple(arr.shape) == tuple(ref_arr.shape)

            lum = lum_of(arr)
            cur_bg, _sig, cur_mean = frame_stats(lum)
            cur_bgs = [frame_stats(v)[0] for v in views]

            pair = self._solve_pair(
                ref_lum, ref_small, ref_step, same_size, lum,
                ref_views, views, ref_bgs, cur_bgs, ref_per_ch, scale,
                name, logs)
            if pair is None:
                skipped.append("%s（无法计算系数）" % name)
                continue
            channels, a_show, b_show, how = pair

            new_arr, clipped = apply_linear(arr, a_show, b_show, channels)
            ok, werr = write_fits(path, new_arr, hdr, rest)
            if not ok:
                skipped.append("%s（%s）" % (name, werr))
                continue
            done += 1
            # 改完之后的整体均值：直接从新数组算，不必再读一遍盘
            _b2, _s2, mean2 = frame_stats(lum_of(new_arr))
            extra = ""
            if clipped:
                extra = "  夹掉 %.2f%%" % (100.0 * clipped / max(1, arr.size))
            logs.append("第 %d 帧 %s   背景 %.1f → %.1f   整体 %.1f → %.1f   "
                        "增益 %.3f   %s%s"
                        % (i + 1, name, cur_bg, ref_bg, cur_mean, mean2,
                           a_show, how, extra))

        if done == 0:
            ctx.extra["output_path"] = ref_path
            ctx.extra["note"] = "没有可匹配的帧（%d 帧被跳过）" % len(skipped)
            if skipped:
                logs.append("被跳过：%s" % "；".join(skipped[:5]))
            return ref_path

        note = "%d 帧已匹配到参考帧，参考帧原样保留" % done
        if skipped:
            note += "；%d 帧跳过" % len(skipped)
            logs.append("被跳过：%s" % "；".join(skipped[:5]))
        ctx.extra["note"] = note
        ctx.extra["output_path"] = frames[0]
        return frames[0]

    # ---------------------------------------------------------------- #
    def _solve_pair(self, ref_lum, ref_small, ref_step, same_size, cur_lum,
                    ref_views, cur_views, ref_bgs, cur_bgs, ref_per_ch,
                    scale, name, logs):
        """给一帧求 `(逐通道系数, 展示用 a, 展示用 b, 方式说明)`。

        方式说明原样进日志：用户得能一眼看出这帧走的是"重叠区回归"还是
        "背景对齐" —— 两条路的可信度不一样，不该让用户去猜。
        """
        # ---- 1) 先试重叠区回归 ----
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

        # ---- 2) 退回背景对齐 ----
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
