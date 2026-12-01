# -*- coding: utf-8 -*-
"""提取 Ha / OIII —— 从一张彩色相机（OSC）的图里分出 Hα 与 OIII 两路信号。

一句话原理
----------
彩色相机每个像素前面只有一片滤色片，2×2 一个循环 = R、G、G、B：

    Hα 656.3 nm 落在红色滤色片里  →  R 位置测到的就是 Hα（含 NII 654.8/658.3，
                                        物理上与 Hα 分不开）
    OIII 500.7 nm 落在绿蓝之间    →  G 与 B 都有响应，只能靠两者组合去估

所以分离的本质是「按 2×2 的格子拆颜色」，不是滤镜变换。

算法出处
--------
`src/algos/extraction.c` 里 Siril 1.4 的 `extractHa` / `extractHaOIII`
（对应命令 `seqextract_Ha` / `seqextract_HaOIII`，也就是 Siril 自带的
`OSC_Extract_Ha.ssf` / `OSC_Extract_HaOIII.ssf` 两个脚本里那条命令）。
这里是**按源码逐步重写的 numpy 版本**，不调 siril、不生成脚本：

    ① Ha = R 光站原值，尺寸减半（1/4 面积采样）；
    ② OIII 铺满全尺寸：G 光站原样照抄；B 光站先按「中位数 + MAD」拉齐到 G
       （`scale = MAD_G / MAD_B`、`offset = scale×中位B − 中位G`），
       否则 B 的增益差会在图上留下格子纹；
    ③ R 位置上没有 OIII 测量值 → 用周围 8 个点做反距离加权插值
       （上/下/左/右权重 √2，四个斜角权重 1，等价于按 1/距离加权）；
    ④ Ha 用 Lanczos4 放大回原尺寸（Siril 的 `-upscale`）；
    ⑤ OIII 的亮度/离散度对齐到 Ha —— Siril 脚本末尾那条 PixelMath
       （`$r_00002$*mad(...)/mad(...) - ...`）做的就是这件事。

两种输入，自动识别
------------------
1. **CFA 原始帧**（2 维 + BAYERPAT）：走上面 ①~⑤ 的原生路径。
   分辨率最好，因为 R 光站是真实测量值，没有插值污染。
2. **已堆叠的彩色成品**（3 通道）：R 通道当 Ha、G/B 组合当 OIII。
   这条路上 R 通道里 3/4 是去马赛克时猜出来的，所以分辨率已经定死，
   无法追回。界面上会照实报用的是哪条路。

⚠️ 一个物理限制（不是算法问题）：宽带滤镜（IRCUT / LP）下 OIII 通道里
混着大量连续谱（星光、反射星云），分离只能做到"近似"。真正干净的分离
需要双窄带滤镜。所以给了「连续谱扣除」滑杆——调大就压掉更多与 G 同步
变化的部分，突出气体。

为什么不调 siril
----------------
`siril-cli` 的 `seqextract_HaOIII` 是**序列命令**（要吃一整个目录的帧），
画布这里是"一张图进、两张图出"，用法对不上；而且这步是纯算术，
本地算比起进程快得多（3840×2160 实测约 0.6 秒）。

多产物怎么给下游
----------------
本节点有两个输出口（Ha / OIII）。引擎从 v0.9.29 起按**连线来自第几个口**
决定下游拿哪张（见 `engine/workflow_engine.py` 的 `Graph.upstream_edges`）。
"""

import os

import numpy as np

from ...graphics.port_item import GENERIC, MONO_FITS
from ...widgets.param_widgets import ParamSpec
from ..base import BaseNode
from ..base_node import CAT_CHANNEL

# 2×2 循环的读取次序：下标 0=左上 1=右上 2=左下 3=右下
BAYER_PATTERNS = ("GRBG", "RGGB", "BGGR", "GBRG")

_SQRT2 = float(np.sqrt(2.0))


# --------------------------------------------------------------------------- #
# 纯算术（不碰 Qt、不碰磁盘，单独可测）
# --------------------------------------------------------------------------- #
def mad_median(arr):
    """返回 `(MAD, 中位数)`。MAD = 绝对偏差的中位数，比标准差抗孤立坏点。"""
    x = np.asarray(arr, np.float32).ravel()
    x = x[np.isfinite(x)]
    if x.size == 0:
        return 0.0, 0.0
    med = float(np.median(x))
    return float(np.median(np.abs(x - med))), med


def zero_mean_scaled(src, ref):
    """把 src 缩放到 ref 的离散度，并去掉自己的背景电平（零均值）。

    连续谱扣除要的是"与 ref 同步变化的那部分"，所以背景电平必须去掉——
    否则减去一个正数会把整张图压暗，用户看到的是"变黑"而不是"对比变强"。
    """
    md_s, mn_s = mad_median(src)
    md_r, _ = mad_median(ref)
    src = np.asarray(src, np.float32)
    if md_s <= 0:
        return src - np.float32(np.median(src))
    return (src - mn_s) * (md_r / md_s)


def match_level(src, ref):
    """把 src 的中位数与离散度对齐到 ref（Siril 末尾那条 PixelMath 的等价）。"""
    md_s, mn_s = mad_median(src)
    md_r, mn_r = mad_median(ref)
    src = np.asarray(src, np.float32)
    if md_s <= 0:
        return src
    return (src - mn_s) * (md_r / md_s) + mn_r


def phase_map(pattern):
    """把 `"GRBG"` 拆成每个通道占哪几个相位 → `{"R": [(0,1)], "G": [...], ...}`。"""
    ph = {}
    for i, ch in enumerate(pattern):
        r, c = divmod(i, 2)
        ph.setdefault(ch, []).append((r, c))
    return ph


def cfa_extract(cfa, pattern, upscale="Lanczos", continuum=0.0):
    """CFA 原始帧 → `(Ha, OIII)`。失败返回 `(None, None)`。

    Args:
        cfa: 2 维原始帧（未去马赛克）。奇数边会被裁掉 1 像素（Siril 同口径）。
        pattern: `"GRBG"` / `"RGGB"` / `"BGGR"` / `"GBRG"`。
        upscale: `"Lanczos"` / `"双线性"` / `"不放大"`。
        continuum: 连续谱扣除强度 0~1；0 = 不扣。

    Returns:
        `(ha, oiii, 说明)`；`ha` 与原图同尺寸（若上采样），`oiii` 恒为原尺寸。
    """
    cfa = np.asarray(cfa, np.float32)
    if cfa.ndim != 2:
        return None, None, "不是二维原始帧"

    H, W = cfa.shape
    H -= H & 1                       # 奇数边先裁 1 像素（2×2 才切得整齐）
    W -= W & 1
    if H < 4 or W < 4:
        return None, None, "图像太小（不足 4×4）"
    cfa = cfa[:H, :W]

    ph = phase_map(pattern)
    if "R" not in ph or "B" not in ph or not ph.get("G"):
        return None, None, "Bayer 排列不完整：%s" % pattern
    r0, c0 = ph["R"][0]
    br, bc = ph["B"][0]
    gs = ph["G"]

    # ---- ① Ha = R 光站 ----
    ha = np.ascontiguousarray(cfa[r0::2, c0::2])

    # ---- ② OIII 铺满全尺寸 ----
    oiii = np.empty((H, W), np.float32)
    for gr, gc in gs:
        oiii[gr::2, gc::2] = cfa[gr::2, gc::2]

    bvals = cfa[br::2, bc::2]
    gvals = np.concatenate([cfa[gr::2, gc::2].ravel() for gr, gc in gs])
    mad_g, med_g = mad_median(gvals)
    mad_b, med_b = mad_median(bvals)
    scale = (mad_g / mad_b) if mad_b > 0 else 1.0
    offset = scale * med_b - med_g
    oiii[br::2, bc::2] = scale * bvals - offset

    # ---- ③ R 位置插值（反距离加权：轴向 √2、斜角 1）----
    hh, ww = H // 2, W // 2
    padded = np.pad(oiii, 1, mode="edge")
    acc = np.zeros((hh, ww), np.float32)
    wsum = np.zeros((hh, ww), np.float32)
    for dr, dc, wgt in ((-1, 0, _SQRT2), (1, 0, _SQRT2),
                        (0, -1, _SQRT2), (0, 1, _SQRT2),
                        (-1, -1, 1.0), (-1, 1, 1.0),
                        (1, -1, 1.0), (1, 1, 1.0)):
        band = padded[1 + r0 + dr::2, 1 + c0 + dc::2][:hh, :ww]
        ok_r = np.ones(hh, bool)
        ok_c = np.ones(ww, bool)
        if dr == -1 and r0 == 0:
            ok_r[0] = False
        if dr == 1 and r0 == 1:
            ok_r[-1] = False
        if dc == -1 and c0 == 0:
            ok_c[0] = False
        if dc == 1 and c0 == 1:
            ok_c[-1] = False
        mask = ok_r[:, None] & ok_c[None, :]
        acc += np.where(mask, band, np.float32(0.0)) * np.float32(wgt)
        wsum += mask.astype(np.float32) * np.float32(wgt)
    oiii[r0::2, c0::2] = acc / np.maximum(wsum, np.float32(1e-6))

    # ---- 连续谱扣除（可选）：扣掉与 G 同步变化的部分，背景电平不动 ----
    if continuum > 0 and len(gs) >= 2:
        g_sub = 0.5 * (cfa[gs[0][0]::2, gs[0][1]::2]
                       + cfa[gs[1][0]::2, gs[1][1]::2])
        ha = ha - np.float32(continuum) * zero_mean_scaled(g_sub, ha)

    # ---- ④ Ha 放大回原尺寸 ----
    ha = upsample(ha, upscale)

    how = "CFA %s（R 光站 %d×%d → 上采样 %d×%d）" % (
        pattern, hh, ww, ha.shape[1], ha.shape[0])
    return ha, oiii, how


def rgb_extract(rgb, continuum=0.0):
    """已去马赛克的彩色图 → `(Ha, OIII)`。失败返回 `(None, None, 说明)`。"""
    rgb = np.asarray(rgb, np.float32)
    chans = rgb_split(rgb)
    if chans is None:
        return None, None, "既不是二维原始帧，也不是三通道彩色图"
    R, G, B = [np.asarray(x, np.float32) for x in chans]

    # B 拉到 G 的尺度：宽带滤镜下 B 的增益常与 G 不同，不拉齐会让 OIII 偏蓝
    md_g, mn_g = mad_median(G)
    md_b, mn_b = mad_median(B)
    if md_b > 0:
        bn = (B - mn_b) * (md_g / md_b) + mn_g
    else:
        bn = B

    ha = R
    if continuum > 0:
        ha = R - np.float32(continuum) * zero_mean_scaled(G, R)
    oiii = 0.5 * (G + bn)
    return ha, oiii, "彩色成品（R 当 Ha，G/B 组合当 OIII）"


def rgb_split(arr):
    """把 3 通道数组拆成 `(R, G, B)`，兼容 `CHW` 与 `HWC` 两种排布。"""
    if arr.ndim != 3:
        return None
    s = arr.shape
    if s[0] in (3, 4) and s[0] < s[1] and s[0] < s[2]:
        return arr[0], arr[1], arr[2]          # FITS 常见的 (C, H, W)
    if s[-1] in (3, 4):
        return arr[..., 0], arr[..., 1], arr[..., 2]
    return None


def upsample(arr, mode="Lanczos"):
    """2 倍放大。`不放大` 直接原样返回（省时间，也保留 1/2 分辨率的原始采样）。"""
    if mode == "不放大":
        return np.asarray(arr, np.float32)
    arr = np.asarray(arr, np.float32)
    try:
        import cv2
    except ImportError:                     # 没装 OpenCV 也要能跑：最近邻兜底
        return np.repeat(np.repeat(arr, 2, axis=0), 2, axis=1)
    interp = cv2.INTER_LANCZOS4 if mode == "Lanczos" else cv2.INTER_LINEAR
    return cv2.resize(arr, (arr.shape[1] * 2, arr.shape[0] * 2),
                      interpolation=interp)


# --------------------------------------------------------------------------- #
# 读写
# --------------------------------------------------------------------------- #
def read_image(path):
    """读第一份 2 维以上的数据 → `(数组, 表头)`；读不到给 `(None, {})`。"""
    try:
        from astropy.io import fits
    except ImportError:
        return None, {}
    try:
        with fits.open(str(path), memmap=False) as hdul:
            for hdu in hdul:
                data = getattr(hdu, "data", None)
                if data is not None and getattr(data, "ndim", 0) >= 2:
                    return np.asarray(data, np.float32), hdu.header
    except Exception:                                    # noqa: BLE001
        return None, {}
    return None, {}


def to_u16(arr):
    """转 16 位整数。源是 0~1 浮点口径（siril 32bit）时先乘 65535。"""
    arr = np.asarray(arr, np.float32)
    if arr.size == 0:
        return np.zeros((1, 1), np.uint16)
    finite = arr[np.isfinite(arr)]
    peak = float(finite.max()) if finite.size else 0.0
    # 判"是不是 0~1 口径"**不能只看峰值上限**：亮度匹配会把 OIII 缩放到 Ha 的
    # 离散度，峰值可能到 1.8（仍是 0~1 口径，只是超了 1）。v0.9.74 之前判据是
    # `peak <= 1.5`，超了就不乘 65535 —— 0.023 的像素直接截成 0，整张 OIII
    # 变成全零空白，而 Ha 一路正常，界面上一声不响（用户看到的是"只有红色"）。
    # 16 位天文图的峰值总在几万，用"峰值 > 100 才算 16 位"就够分辨。
    if peak <= 100.0:
        arr = arr * np.float32(65535.0)
    return np.clip(arr, 0.0, 65535.0).astype(np.uint16)


def write_fits(path, arr, filt):
    """写单通道 16 位 FITS。

    为什么是 16 位：和 Siril 提取出来的东西同口径（它也是单通道 FITS），
    下游（本项目引擎 / 堆栈页 / 任何看图软件）都直接认。
    """
    from astropy.io import fits
    hdr = fits.Header()
    hdr["FILTER"] = (filt, "Ha / OIII extracted from OSC")
    hdr["HISTORY"] = "canvas_module extract_ha_oiii"
    fits.PrimaryHDU(to_u16(arr), header=hdr).writeto(str(path), overwrite=True)


def pattern_of(header, choice):
    """定这次用哪种 Bayer 排列：用户强制 > FITS 头 BAYERPAT > 空（判不出来）。"""
    val = str(choice or "自动").strip().upper()
    if val in BAYER_PATTERNS:
        return val
    try:
        bp = str(header.get("BAYERPAT", "") or "").strip().upper()
    except Exception:                                    # noqa: BLE001
        bp = ""
    return bp if bp in BAYER_PATTERNS else ""


# --------------------------------------------------------------------------- #
# 节点
# --------------------------------------------------------------------------- #
class ExtractHaOIIINode(BaseNode):
    """一张彩色图 → Ha、OIII 两张单通道图。"""

    node_type = "channel/extract_ha_oiii"
    title = "提取 Ha / OIII"
    category = CAT_CHANNEL

    # 输入口是"通用"而不是"彩色 FITS"：同一张图可能是 CFA 原始帧（2 维），
    # 也可能是已堆叠的彩色成品（3 通道），两条路本节点都能吃。
    inputs = [
        ("图像", GENERIC, False, True),
    ]
    outputs = [
        ("Ha", MONO_FITS),
        ("OIII", MONO_FITS),
    ]

    params = [
        ParamSpec("Bayer 排列", "combo", default="自动",
                  choices=("自动",) + BAYER_PATTERNS),
        ParamSpec("Ha 上采样", "combo", default="Lanczos",
                  choices=("Lanczos", "双线性", "不放大")),
        ParamSpec("连续谱扣除", "slider", default=0.0, minimum=0.0,
                  maximum=1.0, step=0.01, decimals=2),
        ParamSpec("亮度匹配", "check", default=True),
    ]

    description = ("从彩色相机图分出 Hα 与 OIII 两路：CFA 原始帧按 Siril "
                   "extractHaOIII 的算法拆光站，彩色成品按 R / G+B 近似分离")

    params_tight = True

    # ---------------------------------------------------------------- #
    def process(self, ctx):
        """本地算完直接写两张 FITS（不调 siril）。"""
        src = ctx.first_input()
        if not src or not os.path.exists(src):
            ctx.extra["note"] = "没有输入素材"
            return None

        data, header = read_image(src)
        if data is None:
            ctx.extra["note"] = "读不到图像数据（不是 FITS，或缺 astropy）"
            return None

        continuum = float(ctx.p("连续谱扣除", 0.0) or 0.0)
        continuum = max(0.0, min(1.0, continuum))
        upscale = str(ctx.p("Ha 上采样", "Lanczos") or "Lanczos")

        if data.ndim == 2:
            pattern = pattern_of(header, ctx.p("Bayer 排列", "自动"))
            if not pattern:
                ctx.extra["note"] = ("这是单通道图，且判不出 Bayer 排列 —— "
                                     "请在参数里手动选一个")
                return None
            ha, oiii, how = cfa_extract(data, pattern, upscale, continuum)
        else:
            ha, oiii, how = rgb_extract(data, continuum)

        if ha is None or oiii is None:
            ctx.extra["note"] = how
            return None

        if bool(ctx.p("亮度匹配", True)):
            oiii = match_level(oiii, ha)

        folder = os.path.dirname(ctx.output) or ctx.work_dir
        os.makedirs(folder, exist_ok=True)
        stem = "n%02d_ha_oiii" % int(ctx.index)
        ha_path = os.path.join(folder, stem + "_Ha.fit")
        oiii_path = os.path.join(folder, stem + "_OIII.fit")

        try:
            write_fits(ha_path, ha, "Ha")
            write_fits(oiii_path, oiii, "OIII")
        except Exception as e:                           # noqa: BLE001
            ctx.extra["note"] = "写 FITS 失败：%s" % e
            return None

        ctx.set_outputs([ha_path, oiii_path])
        ctx.extra["note"] = "%s · Ha %d×%d / OIII %d×%d" % (
            how, ha.shape[1], ha.shape[0], oiii.shape[1], oiii.shape[0])
        return ha_path

    # ---------------------------------------------------------------- #
    def validate(self):
        """参数自检（连续谱扣除是滑块，本身有范围钳制；这里只防存盘脏值）。"""
        for p in self.params:
            if p.name == "连续谱扣除":
                try:
                    v = float(p.default)
                except (TypeError, ValueError):
                    return "连续谱扣除必须是数字"
                if v < 0 or v > 1:
                    return "连续谱扣除只能在 0~1 之间"
        return None
