# -*- coding: utf-8 -*-
"""合成彩色 —— 把 R / G / B / Ha / OIII 五路单通道图拼回一张彩色图。

一个节点，两种配色
------------------
三张 R/G/B 灌进红绿蓝就是彩色图了，但 Ha（656 nm）和 OIII（501 nm）不是
"第四、第五种颜色"——波长上 Ha 比 R 更红、OIII 夹在绿蓝之间，只能**叠**进
已有通道。业内就此分成两条路，本节点用一个「模式」下拉切换：

    HaRGB（宽带打底）
        红 = R + k1·Ha
        绿 = G + k2·OIII
        蓝 = B + k2·OIII
        R/G/B 提供真实的星点与星系颜色，窄带只往上叠气体结构。
        颜色是真的，代价是窄带对比被宽带背景稀释。

    HOO（双窄带）
        红 = Ha
        绿 = OIII
        蓝 = OIII × 蓝端系数
        R/G/B 完全不参与。气体轮廓最突出，但整片是**伪彩**：
        Ha 呈红、OIII 呈青蓝，星点会偏青白。

    纯 RGB
        R→红、G→绿、B→蓝，Ha/OIII 不参与。用来先看三通道本身对不对。

为什么不能直接把五张加在一起
----------------------------
1. **亮度基准不同**：Ha 常比 OIII 亮好几倍，R/G/B 之间也常有通道增益差。
   直接相加 → 整片偏红，而且背景被抬亮（用户看到的不是"结构更清楚"，
   而是"整张发灰"）。
2. **尺寸可能差几个像素**：Ha/OIII 若走过「提取 Ha/OIII」的上采样，
   画幅可能与 R/G/B 差 1~2 像素。直接相加会直接报形状错误。

所以本节点做两件事：先**居中裁到公共画幅**，再按「零均值 + 离散度对齐」
把窄带叠上去——背景电平一点都不动，只叠结构。这一步复用了
`extract_ha_oiii.zero_mean_scaled()` / `match_level()`，与提取节点同一套口径。

输入怎么接
----------
五个口都接受 **2 维单通道**（Siril split 出来的 / 提取节点出的）或
**3 维彩色**（此时按端口取：R 口拿第 0 通道、G 口第 1、B 口第 2，
Ha/OIII 口取亮度）。必要的一组缺了会直接报清楚缺哪个，不会凑合出一张怪图：

    HaRGB / 纯 RGB  → 必须接 R、G、B
    HOO             → 必须接 Ha、OIII

输出
----
一张 16 位 FITS 彩色成品，轴序按标准 RGB 立方体（NAXIS1=宽、NAXIS2=高、
NAXIS3=3）——与主引擎 `astro_stack.py` 写成品同一口径，通用看图软件、
本项目的预览/堆栈页都能直接认。**不做拉伸**：数值仍是线性域，下游要拉伸
交给拉伸节点（线性数据先转 8bit 就再也拉不回来了）。
"""

import os

import numpy as np

from ...graphics.port_item import COLOR_FITS, GENERIC
from ...widgets.param_widgets import ParamSpec
from ..base import BaseNode
from ..base_node import CAT_CHANNEL
from .extract_ha_oiii import (mad_median, match_level, read_image, rgb_split,
                              zero_mean_scaled)

# 模式名（纯 ASCII 键，存盘稳定；界面上直接显示这几个词）
MODE_HARG_B = "HaRGB"
MODE_HOO = "HOO"
MODE_RGB = "RGB"
# v0.9.75：Ha 也分一份进绿通道 → 星云出暖金色而不是纯红。
# ★ 模式键必须是 **ASCII**：它会被写进 FITS 头注释（`composite: Bicolor`），
#   astropy 遇到中文直接抛 "header must be printable ASCII"——写成"双色"时
#   整条链从这里断掉，下游五个节点全报"没有输入素材"。
MODE_BICOLOR = "Bicolor"
MODES = (MODE_HARG_B, MODE_HOO, MODE_RGB, MODE_BICOLOR)

# 五路在端口表里的位置 —— 全模块只认这个顺序，绝不写魔法数字
PORT_R, PORT_G, PORT_B, PORT_HA, PORT_OIII = 0, 1, 2, 3, 4

# 端口号 → 界面叫法（报"某口接了但没用"时用，别在代码里再抄一遍字面量）
PORT_NAMES = {PORT_R: "R", PORT_G: "G", PORT_B: "B",
              PORT_HA: "Ha", PORT_OIII: "OIII"}

# 每个模式**实际参与计算**的输入口（v0.9.32）。
# 三个模式要的口数不同（2 / 3 / 5），端口只能按最大值摆五个，所以必须声明
# "这一模式用哪几个"——界面靠它把其余口画灰，`process()` 靠它报"接了但没用"。
USED_PORTS = {
    MODE_HARG_B: (PORT_R, PORT_G, PORT_B, PORT_HA, PORT_OIII),
    MODE_HOO: (PORT_HA, PORT_OIII),
    MODE_RGB: (PORT_R, PORT_G, PORT_B),
    MODE_BICOLOR: (PORT_HA, PORT_OIII),
}

U16_MAX = 65535.0


# --------------------------------------------------------------------------- #
# 纯算术（不碰 Qt、不碰磁盘，单独可测）
# --------------------------------------------------------------------------- #
def normalize_scale(arr):
    """把一路数据统一到 16 位口径（0~65535）。

    为什么要判：提取节点写的是 16 位整数 FITS，而 Siril 的 32bit 工作模式
    写出的是 0~1 浮点。两种混在一起相加，0~1 那一路会被 16 位那一路彻底淹没。
    判据用 99.9% 分位而不是最大值——一个宇宙线坏点能把 max 顶到天上。
    """
    a = np.asarray(arr, np.float32)
    if a.size == 0:
        return a
    fin = a[np.isfinite(a)]
    if fin.size == 0:
        return a
    peak = float(np.percentile(fin, 99.9))
    if peak <= 1.5:
        a = a * np.float32(U16_MAX)
    return a


def pick_channel(arr, port):
    """把一路输入压成 2 维。3 维彩色按端口语义取，取不出返回 None。

    R/G/B 口直接拿对应通道；Ha/OIII 口拿亮度（Rec.709 权重）——
    彩色图里没有独立的 Ha/OIII 信号，这里只是"能算出个数"，
    真要分离请先用「提取 Ha / OIII」节点。节点提示里会照实说这件事。
    """
    a = np.asarray(arr, np.float32)
    if a.ndim == 2:
        return a
    if a.ndim != 3:
        return None
    chans = rgb_split(a)
    if chans is None:
        return None
    if port in (PORT_R, PORT_G, PORT_B):
        return np.asarray(chans[port], np.float32)
    r, g, b = [np.asarray(c, np.float32) for c in chans]
    return (0.2126 * r + 0.7152 * g + 0.0722 * b).astype(np.float32)


def narrow_corr(narrow, broadband):
    """窄带路与对应宽带通道的相关系数（抽样算，返回 0~1 或 None）。

    用途只有一个：**判断这批素材到底是不是真窄带**。
    宽带滤镜（LP / IRCUT）下，从彩色图抽出的 Ha 就是 R、OIII 就是 G+B，
    相关系数会到 0.9 以上 —— 这时候把它们叠回彩色，等于把同一个通道
    加两遍（画面发青绿），并不是算法错了。
    """
    a = np.asarray(narrow, np.float32).ravel()[::7]
    b = np.asarray(broadband, np.float32).ravel()[::7]
    n = min(a.size, b.size)
    if n < 64:
        return None
    a, b = a[:n], b[:n]
    if a.std() <= 0 or b.std() <= 0:
        return None
    return float(np.corrcoef(a, b)[0, 1])


def crop_common(arrays):
    """居中裁到公共画幅。返回 `(新列表, 是否裁过)`。

    为什么居中而不是缩放：缩放会重新采样、把星点糊掉；而几路之间差的
    通常就是上采样留下的 1~2 像素。裁掉比糊掉好。
    """
    hs = [int(a.shape[0]) for a in arrays]
    ws = [int(a.shape[1]) for a in arrays]
    h, w = min(hs), min(ws)
    if all(x == h for x in hs) and all(x == w for x in ws):
        return arrays, False
    out = []
    for a in arrays:
        y0 = (a.shape[0] - h) // 2
        x0 = (a.shape[1] - w) // 2
        out.append(np.ascontiguousarray(a[y0:y0 + h, x0:x0 + w]))
    return out, True


def compose_ha_rgb(red, green, blue, ha, oiii, k_ha, k_o3, balance=True):
    """HaRGB：R/G/B 打底，Ha 加红、OIII 加绿蓝。任一路可为 `None`。"""
    if balance:
        # R / B 的中位数与离散度对齐到 G：三通道背景落在同一水平，不偏色。
        red = match_level(red, green)
        blue = match_level(blue, green)

    r = np.asarray(red, np.float32)
    g = np.asarray(green, np.float32)
    b = np.asarray(blue, np.float32)

    # 窄带**零均值**叠上去：减掉自己的背景电平，只保留结构。
    # 若在这里用 match_level（会把中位数平移过来），背景会被抬亮一大截。
    if ha is not None and k_ha > 0:
        r = r + np.float32(k_ha) * zero_mean(ha, r)
    if oiii is not None and k_o3 > 0:
        o3 = np.float32(k_o3) * zero_mean(oiii, g)
        g = g + o3
        b = b + o3
    return r, g, b


def compose_bicolor(ha, oiii, w_green=0.65, k_blue=1.25, k_green=1.0):
    """双色：红=Ha，绿=w×Ha+(1-w)×OIII，蓝=k_blue×OIII。

    与 HOO 的差别就一处：**Ha 也分一份进绿**。
    HOO 是红=Ha、绿蓝都取 OIII，星云出来是"红 + 淡青"；把 Ha 掺进绿以后，
    红和绿同时高、蓝被压 → 暖金色，这正是窄带作品里那种"金 + 青"的双色调。

    为什么不在这里做亮度匹配：HOO 的绿蓝是「中位 + 偏移」，天生和红同电平；
    这里三路是**直接加权**，各自的背景电平差异本身就是要保留的色彩信息
    （Ha 背景偏高、OIII 偏低 → 背景自然偏暖）。抹平了反而变回中性灰。

    Args:
        ha: 拉伸后的 Ha（0~1 或 16 位口径）。
        oiii: 拉伸后的 OIII，同一口径。
        w_green: Ha 进绿的比例，0 = 纯 HOO，1 = 全金。
        k_blue: 蓝通道对 OIII 的倍率，>1 出青。
        k_green: 绿通道整体倍率（<1 压绿 → 红显出来偏暖金，>1 偏黄绿）。
    """
    r = np.asarray(ha, np.float32)
    o = np.asarray(oiii, np.float32)
    w = float(w_green)
    g = np.float32(k_green) * (w * r + (1.0 - w) * o)
    b = np.float32(k_blue) * o
    return r, g, b


def compose_hoo(ha, oiii, k_o3, k_blue, balance=True):
    """HOO：红=Ha，绿=OIII，蓝=OIII×蓝端系数。三通道共用 Ha 的背景电平。"""
    r = np.asarray(ha, np.float32)
    o3 = np.asarray(oiii, np.float32)
    _md_r, med_r = mad_median(r)

    # 把 OIII 的离散度对齐到 Ha（只缩放、不平移），否则弱 OIII 会看不出结构；
    # 背景统一用 Ha 的中位数 → 三通道背景同电平 = 中性灰，不偏青也不偏红。
    if balance:
        body = zero_mean(o3, r)
    else:
        _md_o3, med_o3 = mad_median(o3)
        body = o3 - np.float32(med_o3)
    g = np.float32(med_r) + np.float32(k_o3) * body
    b = np.float32(med_r) + np.float32(k_o3 * k_blue) * body
    return r, g, b


def zero_mean(src, ref):
    """`src` 减自身中位数、缩放到 `ref` 的离散度（MAD）。背景电平不动。

    与 `extract_ha_oiii.zero_mean_scaled()` 同口径，这里重新包一层是为了
    在 MAD 为 0（全平场 / 空图）时返回零，而不是除出 NaN。
    """
    md_s, _ = mad_median(src)
    if md_s <= 0:
        return np.zeros_like(np.asarray(src, np.float32))
    return zero_mean_scaled(src, ref)


def fit_u16(r, g, b):
    """三通道一起缩放到 16 位上限内（**按比例**，不各自截断）。

    各自截断会把高光压成纯色块、破坏色相；按最大通道整体缩，
    颜色关系保持不变，最亮处也不会爆成一片白。
    """
    chans = [np.nan_to_num(np.asarray(a, np.float32)) for a in (r, g, b)]
    peak = float(max(float(c.max()) if c.size else 0.0 for c in chans))
    scale = 1.0
    if peak > U16_MAX:
        scale = U16_MAX / peak
    out = [np.clip(c * np.float32(scale), 0.0, U16_MAX).astype(np.uint16)
           for c in chans]
    return out, scale


def write_color_fits(path, r, g, b, mode):
    """写 16 位彩色 FITS，轴序 (3, H, W) = NAXIS1 宽 / NAXIS2 高 / NAXIS3 通道。

    ⚠️ 头卡只许**可打印 ASCII**：astropy 遇到中文会直接抛
    `FITS header values must contain standard printable ASCII characters`。
    所以模式键一律用 `HaRGB / HOO / RGB`，中文说明走 `ctx.extra["note"]`。
    """
    from astropy.io import fits

    chans, _scale = fit_u16(r, g, b)
    cube = np.stack(chans, axis=0)                 # (3, H, W)
    hdr = fits.Header()
    hdr["FILTER"] = ("RGB", "composite: %s" % mode)
    hdr["COMPOSE"] = (mode, "canvas_module compose_color")
    hdr["HISTORY"] = "canvas_module compose_color (%s)" % mode
    fits.PrimaryHDU(cube, header=hdr).writeto(str(path), overwrite=True)
    return cube.shape


# --------------------------------------------------------------------------- #
# 节点
# --------------------------------------------------------------------------- #
class ComposeColorNode(BaseNode):
    """R / G / B / Ha / OIII 五路 → 一张彩色图。"""

    node_type = "channel/compose_color"
    title = "合成彩色"
    category = CAT_CHANNEL

    # 五个输入口都标 GENERIC（灰）：它们既可能是提取节点出的单通道 FITS，
    # 也可能是彩色成品（按端口取通道）。标成 MONO_FITS 会让彩色源的线
    # 看起来"类型不匹配"，而端口类型目前只影响圆点颜色、不拦连线 ——
    # 既然如此就别摆一个会误导人的颜色。
    inputs = [
        ("R", GENERIC, False, False),
        ("G", GENERIC, False, False),
        ("B", GENERIC, False, False),
        ("Ha", GENERIC, False, False),
        ("OIII", GENERIC, False, False),
    ]
    outputs = [
        ("彩色", COLOR_FITS),
    ]

    params = [
        ParamSpec("模式", "combo", default=MODE_HARG_B, choices=MODES),
        # 默认 0.5 而不是 1.0：提取出来的 Ha 本质上就是 R 光站、OIII 约等于 G，
        # 权重 1.0 等于把红/绿两个通道**翻倍**（整片发青绿），0.5 才是"加强"。
        ParamSpec("Ha 强度", "slider", default=0.5, minimum=0.0,
                  maximum=3.0, step=0.05, decimals=2,
                  show_when=("模式", (MODE_HARG_B,))),
        ParamSpec("OIII 强度", "slider", default=0.5, minimum=0.0,
                  maximum=3.0, step=0.05, decimals=2,
                  show_when=("模式", (MODE_HARG_B, MODE_HOO))),
        ParamSpec("蓝端系数", "slider", default=0.9, minimum=0.0,
                  maximum=1.5, step=0.05, decimals=2,
                  show_when=("模式", (MODE_HOO, MODE_BICOLOR))),
        ParamSpec("Ha 进绿", "slider", default=0.65, minimum=0.0,
                  maximum=1.0, step=0.05, decimals=2,
                  show_when=("模式", (MODE_BICOLOR,))),
        ParamSpec("绿端系数", "slider", default=1.0, minimum=0.2,
                  maximum=1.4, step=0.05, decimals=2,
                  show_when=("模式", (MODE_BICOLOR,))),
        ParamSpec("亮度匹配", "check", default=True),
    ]

    description = ("把 R/G/B/Ha/OIII 合成一张彩色图：HaRGB 保真实星色、"
                   "HOO 突出气体结构、双色把 Ha 掺进绿出暖金、纯 RGB 只看三通道")

    # 三个模式用到的口不同 → 把不用的画灰（口数不能变，见 NodeSpec.port_modes）
    port_modes = {"模式": USED_PORTS}

    # ---------------------------------------------------------------- #
    def _load(self, ctx, port, label):
        """读一个输入口。返回 `(2d 数组, 提示串)`；没接线返回 `(None, "")`。"""
        path = ctx.input_at(port)
        if not path:
            return None, ""
        if not os.path.exists(path):
            return None, "%s 的上游文件不存在" % label
        data, _hdr = read_image(path)
        if data is None:
            return None, "%s 读不到图像数据（不是 FITS，或缺 astropy）" % label
        chan = pick_channel(data, port)
        if chan is None:
            return None, "%s 的通道布局认不出来：%s" % (label, data.shape)
        return normalize_scale(chan), ""

    def process(self, ctx):
        mode = str(ctx.p("模式", MODE_HARG_B) or MODE_HARG_B)
        if mode not in MODES:
            mode = MODE_HARG_B
        k_ha = float(ctx.p("Ha 强度", 0.5) or 0.0)
        k_o3 = float(ctx.p("OIII 强度", 0.5) or 0.0)
        k_blue = float(ctx.p("蓝端系数", 0.9))
        w_green = float(ctx.p("Ha 进绿", 0.65))
        k_green = float(ctx.p("绿端系数", 1.0))
        balance = bool(ctx.p("亮度匹配", True))

        got = {}
        notes = []
        # 当前模式下"接了线却不参与"的口 —— 必须明说（v0.9.32）。
        # 空口不可怕，静默忽略才可怕：用户在 HOO 模式下把 R 接上，
        # 不说一句就当作没连，出来的图会让他以为是算法有问题。
        unused = [PORT_NAMES[pt] for pt in PORT_NAMES
                  if pt not in USED_PORTS[mode] and ctx.port_inputs.get(pt)]
        unused_tip = ""
        if unused:
            unused_tip = "（%s 口接了线，但 %s 模式不用它，未参与计算）" % (
                "、".join(unused), mode)
        for port, label in ((PORT_R, "R"), (PORT_G, "G"), (PORT_B, "B"),
                            (PORT_HA, "Ha"), (PORT_OIII, "OIII")):
            arr, why = self._load(ctx, port, label)
            got[port] = arr
            if why:
                notes.append(why)

        missing = [lb for pt, lb in ((PORT_R, "R"), (PORT_G, "G"), (PORT_B, "B"))
                   if got[pt] is None]
        if mode in (MODE_HARG_B, MODE_RGB) and missing:
            ctx.extra["note"] = ("%s 模式需要 R、G、B 三路都接上，缺 %s"
                                 % (mode, "、".join(missing))) + unused_tip
            return None
        if mode in (MODE_HOO, MODE_BICOLOR) and (
                got[PORT_HA] is None or got[PORT_OIII] is None):
            lack = "Ha" if got[PORT_HA] is None else ""
            lack += "、OIII" if got[PORT_OIII] is None else ""
            ctx.extra["note"] = ("%s 模式需要 Ha 和 OIII 两路，缺 %s"
                                 % (mode, lack.strip("、"))) + unused_tip
            return None

        # ---- 用到哪几路，就只让哪几路参与裁画幅 ----
        if mode in (MODE_HOO, MODE_BICOLOR):
            used = [got[PORT_HA], got[PORT_OIII]]
            keys = [PORT_HA, PORT_OIII]
        else:
            used = [got[PORT_R], got[PORT_G], got[PORT_B]]
            keys = [PORT_R, PORT_G, PORT_B]
        cropped = False
        if mode == MODE_HARG_B:
            for pt in (PORT_HA, PORT_OIII):
                if got[pt] is not None:
                    used.append(got[pt])
                    keys.append(pt)
        used, cropped = crop_common(used)
        got.update(dict(zip(keys, used)))

        # ---- 合成 ----
        if mode == MODE_BICOLOR:
            r, g, b = compose_bicolor(got[PORT_HA], got[PORT_OIII],
                                      w_green, k_blue, k_green)
            how = ("双色（红=Ha、绿=(Ha×%.2f+OIII×%.2f)×%.2f、蓝=OIII×%.2f）"
                   % (w_green, 1.0 - w_green, k_green, k_blue))
        elif mode == MODE_HOO:
            r, g, b = compose_hoo(got[PORT_HA], got[PORT_OIII], k_o3, k_blue,
                                  balance)
            how = "HOO（红=Ha、绿=OIII、蓝=OIII×%.2f）" % k_blue
        elif mode == MODE_RGB:
            r, g, b = compose_ha_rgb(got[PORT_R], got[PORT_G], got[PORT_B],
                                     None, None, 0.0, 0.0, balance)
            how = "纯 RGB 直映射"
        else:
            ha = got[PORT_HA]
            o3 = got[PORT_OIII]
            if ha is None:
                notes.append("Ha 没接，红通道只用了 R")
            if o3 is None:
                notes.append("OIII 没接，绿蓝通道只用了 G/B")
            r, g, b = compose_ha_rgb(got[PORT_R], got[PORT_G], got[PORT_B],
                                     ha, o3, k_ha, k_o3, balance)
            how = "HaRGB（Ha×%.2f 进红、OIII×%.2f 进绿蓝）" % (k_ha, k_o3)
            # 自动诊断：宽带素材的窄带路与对应通道高度相关，叠上去只会
            # 把整片推成青绿。把数值报出来，用户一看就知道该调哪个滑杆。
            for arr, ref, label, key in ((ha, got[PORT_R], "Ha", "R"),
                                         (o3, got[PORT_G], "OIII", "G")):
                if arr is None:
                    continue
                c = narrow_corr(arr, ref)
                if c is not None and c > 0.90:
                    notes.append("%s 与 %s 相关 %.2f，是宽带素材（里面主要是"
                                 "连续谱不是窄带），偏色就把「%s 强度」调小"
                                 % (label, key, c, label))

        folder = os.path.dirname(ctx.output) or ctx.work_dir
        os.makedirs(folder, exist_ok=True)
        target = ctx.output
        if not target:
            target = os.path.join(folder, "n%02d_compose.fit" % int(ctx.index))
        try:
            shape = write_color_fits(target, r, g, b, mode)
        except Exception as e:                           # noqa: BLE001
            ctx.extra["note"] = "写彩色 FITS 失败：%s" % e
            return None

        if cropped:
            notes.append("几路画幅不一致，已居中裁到 %d×%d" % (
                got[keys[0]].shape[1], got[keys[0]].shape[0]))
        detail = "%s · %d×%d" % (how, shape[2], shape[1])
        if unused:
            # 并进同一个括号，别在结果行尾巴上挂第二个括号
            notes.append("%s 口接了线但 %s 模式不用，未参与" % (
                "、".join(unused), mode))
        if notes:
            detail += "（%s）" % "；".join(notes)
        ctx.extra["note"] = detail

        # 单产物：`set_outputs` 也调一下，下游按端口 0 取图时口径统一
        ctx.set_outputs([target])
        return target

    # ---------------------------------------------------------------- #
    def validate(self):
        """参数自检：强度类不许是负数或 NaN（存盘脏值不该让引擎崩）。"""
        for name in ("Ha 强度", "OIII 强度", "蓝端系数"):
            for p in self.params:
                if p.name != name:
                    continue
                try:
                    v = float(p.default)
                except (TypeError, ValueError):
                    return "%s 必须是数字" % name
                if v != v or v < 0:
                    return "%s 不能是负数" % name
        return None
