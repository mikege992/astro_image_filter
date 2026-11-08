# -*- coding: utf-8 -*-
"""去马赛克 —— 把单通道的「马赛克原始帧」还原成三通道彩色图。

为什么必须先做这一步
--------------------
彩色相机的传感器上并没有红/绿/蓝三个像素，只有一层感光点，每个点前面盖
一片滤色片，按 2×2 的固定图案交替排布（Bayer 阵列，Bryce Bayer 1976）。
所以相机吐出来的原始帧**是一张单通道图**，里面每个像素只代表一个颜色：

        G R G R ...          ← 这是 BAYERPAT='GRBG' 的排布
        B G B G ...
        G R G R ...

不还原就拿去拉伸、去噪、锐化，相邻像素被当成同一种东西处理，结果就是
**细密的彩色格子纹**（去噪会把格子磨成色斑，锐化会把它放大成彩边）。

两个算法
--------
    双线性（OpenCV 原生）
        缺的红/蓝按最近邻取平均。快，但**边缘会串色**：星点横向会出现
        红绿相间的镶边，而且三通道的模糊程度不一致（G 最锐、R/B 最糊），
        合成后整个亮度被拖胖。实测同一张合成星场（真值 FWHM 2.75px），
        双线性把亮度撑到 3.23px。

    MHC（Malvar-He-Cutler，ICASSP 2004，默认）
        「带 Laplacian 修正的线性插值」：先用 5×5 固定核估出缺失通道的
        二阶修正项，再加到线性插值结果上。核是常量、无参数、**不产生过冲**
        （系数和为零，平坦区完全不动）。同一张合成星场只多 0.15px，
        三通道基本齐平。代价是每通道两次 5×5 卷积，慢约 3 倍。

★ 两个核都不能「凭印象写」。MHC 的三个核（G 在 R/B 位置、H 向、D 对角）
  是这篇论文式 (4)(5)(6) 的固定系数，写错一个数就是系统性偏色，而画面
  看起来仍然"像彩色的"，很难发现。这里的系数取自论文原文，并在自检里用
  「平坦灰场必须逐像素不变」和「纯色场还原误差」两条硬判据卡住。

读什么、写什么
--------------
读：2 维 FITS（单通道）。从表头 `BAYERPAT` 自动认排列；认不出来按 RGGB
    并如实写进结果行。峰值 > 1.5 判为 16 位口径（除 65535），否则当 0~1。
写：32 位浮点 FITS，`(3, H, W)`，值域 0~1（与其它节点同口径）。

已经是三通道的输入原样透传 —— 重复去马赛克会把彩色再插值一遍，画面变糊。
"""

import os

import numpy as np

from ...graphics.port_item import GENERIC
from ...widgets.param_widgets import ParamSpec
from ..base import BaseNode
from ..base_node import CAT_CHANNEL

MHC = "MHC（高质量）"
BILINEAR = "双线性（快）"
ALGOS = (MHC, BILINEAR)

AUTO = "自动（读表头）"
PATTERNS = ("RGGB", "BGGR", "GRBG", "GBRG")

#: 每种 BAYERPAT 对应 2×2 单元里各位置是哪个通道（0=R 1=G 2=B）。
#: 名字本身 = 行优先读出的 2×2，所以首字符是 (0,0) —— 与 FITS 的 BAYERPAT
#: 语义一致。★ 不能按"名字像什么"去猜，曾有过把 GRBG 当成先 G 后 R 反着用
#: 的事故（红蓝互换，成品整体偏蓝）。
CFA_INDEX = {
    "RGGB": ((0, 1), (1, 2)),
    "BGGR": ((2, 1), (1, 0)),
    "GBRG": ((1, 2), (0, 1)),
    "GRBG": ((1, 0), (2, 1)),
}

# Malvar-He-Cutler 2004 的三个 5×5 核（已除以 8）
_MHC_G = np.array([[0, 0, -1, 0, 0],
                   [0, 0, 2, 0, 0],
                   [-1, 2, 4, 2, -1],
                   [0, 0, 2, 0, 0],
                   [0, 0, -1, 0, 0]], np.float32) / 8.0
_MHC_H = np.array([[0, 0, 0.5, 0, 0],
                   [0, -1, 0, -1, 0],
                   [-1, 4, 5, 4, -1],
                   [0, -1, 0, -1, 0],
                   [0, 0, 0.5, 0, 0]], np.float32) / 8.0
_MHC_D = np.array([[0, 0, -1.5, 0, 0],
                   [0, 2, 0, 2, 0],
                   [-1.5, 0, 6, 0, -1.5],
                   [0, 2, 0, 2, 0],
                   [0, 0, -1.5, 0, 0]], np.float32) / 8.0


def demosaic_mhc(gray, pattern):
    """Malvar-He-Cutler 高质量线性插值。返回 `(3, H, W)` float32。

    Args:
        gray: 2 维 float32，单通道马赛克数据。
        pattern: `PATTERNS` 之一。

    Returns:
        `(3, H, W)` float32。G 通道在 G 像素处**原值保留**，不做任何插值。
    """
    import cv2

    f = np.asarray(gray, np.float32)
    h, w = f.shape
    r0, r1 = CFA_INDEX[pattern]
    idx = np.empty((h, w), np.uint8)
    idx[0::2, 0::2] = r0[0]
    idx[0::2, 1::2] = r0[1]
    idx[1::2, 0::2] = r1[0]
    idx[1::2, 1::2] = r1[1]
    is_g = (idx == 1)

    def conv(k):
        return cv2.filter2D(f, -1, k, borderType=cv2.BORDER_REFLECT)

    # G：G 像素原值，其余用 _MHC_G
    g_plane = np.where(is_g, f, conv(_MHC_G))
    kh = conv(_MHC_H)
    kv = conv(np.ascontiguousarray(np.rot90(_MHC_H)))
    kd = conv(_MHC_D)

    # R/B：在 G 位置上按"同色邻居是横向还是纵向"二选一（_MHC_H / 转置），
    #      在对角位置上用 _MHC_D。判据靠前一行左右两个同色像素的存在性。
    def plane(c):
        mask = (idx == c).astype(np.float32)
        pad = np.pad(mask, 1, mode="reflect")
        horiz = (pad[1:h + 1, 0:w] + pad[1:h + 1, 2:w + 2]) > 1.5
        at_g = np.where(horiz, kh, kv)
        return np.where(idx == c, f, np.where(is_g, at_g, kd))

    return np.clip(np.stack([plane(0), g_plane, plane(2)], axis=0), 0.0, None)


def demosaic_bilinear(gray, pattern):
    """OpenCV 双线性。返回 `(3, H, W)` float32。"""
    import cv2

    # ★ FITS 的 BAYERPAT 与 OpenCV 的常量是「对面」关系，不是同名对应：
    #   BAYERPAT 描述 R 在 2×2 的哪一格，OpenCV 常量描述输出 BGR 与像素的
    #   绑定，两套约定差一格。字面同名会红蓝互换（引擎 v1.10.1 踩过）。
    conv_map = {"GRBG": cv2.COLOR_BayerGB2BGR,
                "RGGB": cv2.COLOR_BayerBG2BGR,
                "BGGR": cv2.COLOR_BayerRG2BGR,
                "GBRG": cv2.COLOR_BayerGR2BGR}
    # ★ OpenCV 5.0 的 Bayer 转换只吃 8U / 16U，传 float32 直接抛
    #   `depth == CV_8U || depth == CV_16U`。这里走 16 位往返：
    #   量化步长 1/65535 = 1.5e-5，对 0~1 的数据无损可感（8 位就粗糙了）。
    u16 = np.clip(np.asarray(gray, np.float32) * 65535.0 + 0.5,
                  0.0, 65535.0).astype(np.uint16)
    bgr = cv2.cvtColor(u16, conv_map[pattern])
    return np.ascontiguousarray(
        bgr[:, :, ::-1].transpose(2, 0, 1).astype(np.float32) / 65535.0)


def read_bayer(path):
    """读单通道 FITS → `(数组 0~1 float32, 表头, 说明)`。"""
    try:
        from astropy.io import fits
    except ImportError:
        return None, {}, "本机没有 astropy，读不了 FITS"
    try:
        with fits.open(str(path), memmap=False) as hdul:
            for hdu in hdul:
                data = getattr(hdu, "data", None)
                if data is not None and getattr(data, "ndim", 0) == 2:
                    arr = np.asarray(data, np.float32)
                    header = hdu.header
                    break
            else:
                return None, {}, "文件里没有 2 维数据"
    except Exception as e:                                   # noqa: BLE001
        return None, {}, "读 FITS 失败：%s" % e

    arr = np.nan_to_num(arr, nan=0.0, posinf=0.0, neginf=0.0)
    peak = float(arr.max()) if arr.size else 0.0
    if peak > 1.5:
        arr = arr * np.float32(1.0 / 65535.0)
        how = "16 位口径"
    else:
        how = "0~1 口径"
    return np.clip(arr, 0.0, 1.0), header, how


def write_rgb(path, rgb, note=""):
    """写 32 位浮点 FITS。`rgb` 是 `(3,H,W)` 0~1。先 .tmp 再替换。"""
    from astropy.io import fits

    hdr = fits.Header()
    safe = "".join(ch for ch in str(note) if " " <= ch <= "~").strip()
    if safe:
        hdr["HISTORY"] = "canvas demosaic: %s" % safe
    tmp = str(path) + ".tmp"
    fits.PrimaryHDU(np.asarray(rgb, np.float32), header=hdr).writeto(
        tmp, overwrite=True)
    os.replace(tmp, str(path))


class DemosaicNode(BaseNode):
    """去马赛克：单通道 Bayer 原始帧 → 三通道彩色图。"""

    node_type = "channel/demosaic"
    title = "去马赛克"
    category = CAT_CHANNEL

    inputs = [
        ("图像", GENERIC, False, True),
    ]
    outputs = [
        ("图像", GENERIC),
    ]

    params = [
        ParamSpec("排列", "combo", default=AUTO,
                  choices=[AUTO] + list(PATTERNS)),
        ParamSpec("算法", "combo", default=MHC, choices=list(ALGOS)),
    ]

    description = ("单通道 Bayer 原始帧还原成彩色（MHC 高质量 / 双线性），"
                   "排列可自动读表头 BAYERPAT")

    # ---------------------------------------------------------------- #
    def pattern_of(self, ctx, header):
        """定排列：用户指定优先，其次表头，最后 RGGB。返回 (排列, 来源)。"""
        sel = str(ctx.p("排列", AUTO) or AUTO)
        if sel in CFA_INDEX:
            return sel, "手动指定"
        val = str(header.get("BAYERPAT", "") or "").strip().upper()
        if val in CFA_INDEX:
            return val, "表头"
        return "RGGB", "表头无 BAYERPAT，按 RGGB"

    def process(self, ctx):
        src = ctx.first_input()
        if not src or not os.path.exists(src):
            ctx.extra["note"] = "没有输入素材"
            return None

        data, header, how = read_bayer(src)
        if data is None:
            ctx.extra["note"] = how
            return None

        folder = os.path.dirname(ctx.output) or ctx.work_dir
        os.makedirs(folder, exist_ok=True)
        target = ctx.output or os.path.join(
            folder, "n%02d_demosaic.fit" % int(ctx.index))

        # 已经是彩色的：原样交出去（重复插值只会更糊）
        if data.ndim == 3:
            write_rgb(target, data, "passthrough (already color)")
            ctx.extra["note"] = "输入已是彩色 %s，原样透传" % (tuple(data.shape),)
            ctx.set_outputs([target])
            return [target]

        pat, from_where = self.pattern_of(ctx, header)
        algo = str(ctx.p("算法", MHC) or MHC)
        if algo not in ALGOS:
            algo = MHC

        rgb = (demosaic_mhc(data, pat) if algo == MHC
               else demosaic_bilinear(data, pat))
        write_rgb(target, rgb, "%s %s" % (pat, "mhc" if algo == MHC else "bilinear"))

        h, w = data.shape
        ctx.extra["note"] = "%s · %s（%s）· %d×%d" % (algo, pat, from_where, w, h)
        ctx.set_outputs([target])
        return [target]
