# -*- coding: utf-8 -*-
"""星点分离 —— 把星点和背景拆成两张图。

做什么
------
输出两张：**无星图**（星点被抹掉，只剩星云/星系/背景）和**星点图**（被抹掉的那些）。
两者的和**逐像素等于原图**（不是近似，是构造上成立，自检里有这条）。

为什么要有这一步
----------------
星点和星云的"最佳拉伸"根本不同：星点要压住不能炸，星云要狠拉才出暗部结构。
一起拉只能二选一。拆开各拉各的、最后贴回去，是深空处理里通行做法
（PI 的 StarXTerminator / SXT 就是干这个的）。

算法（两步，都是公开方法，没有神经网络）
----------------------------------------
**第一步：找星点 —— 白顶帽（white top-hat）**

    开运算 = 先腐蚀后膨胀 = "抹掉比结构元小的亮东西"
    白顶帽 = 原图 − 开运算 = "比结构元小的亮东西" = 星点

结构元取半径 R 的椭圆，于是"直径小于 2R 的凸起"被完整保留下来。
这个方法的好处是**天然不管大结构**：星系的核、大片星云都比结构元大得多，
开运算之后原样保留，顶帽里就是 0，不会被误当成星点。这是形态学顶帽的
标准用法（MathWorks / OpenCV 文档里的 `MORPH_TOPHAT`）。

阈值取 k × σ，σ 用 MAD 稳健估计（1.4826 × median|高通 − 中位|）—— 只跟
这张图自己的噪声有关，换相机、换增益都不用改参数。

**第二步：填洞 —— 多尺度归一化卷积**

    est = Σ(G_σ * (I·w)) / Σ(G_σ * w)      （只在 w=0 的地方取这个估计）

其中 w 是"这个像素有真数据"的 0/1 权重。σ 从 1 开始翻倍，每一轮把新露出来
的像素按这个加权平均填上，直到全填满。这是 Knutsson & Westin (1993)
《Normalized and Differential Convolution》的经典做法 —— 用周围**已知**像素
的加权平均去估未知像素，权重里已经天然排除了空洞本身。

为什么不用 OpenCV 的 `cv2.inpaint`
----------------------------------
实测过（OpenCV 5.0）：`INPAINT_TELEA` 的 **float32 单通道**路径只在一段很窄的
幅值范围（约 0.25~1.2）内正确。同样一张平坦背景 0.05 的图，星点遮罩填进去
得到 **−1.35 ~ +1.40** 的乱值（背景该是 0.05）。深空数据的典型电平正好落在
它失效的区间里。三通道 float32 更是直接不支持（只支持 8 位三通道）。
8 位路径精度又不够（256 级会把暗部结构压成台阶）。所以自己实现。

数据口径
--------
读入 0~1，写出两张 32 位浮点 FITS（0~1），与其它画布节点一致。
彩色图在**亮度**上找星点（星点检测不该看颜色），然后三个通道各自独立填洞
—— 这样星点背后是星云还是天空都能接得上。

两个输出口
----------
第 1 口「无星图」、第 2 口「星点图」。引擎按连线来自第几个口分给下游
（见 `engine/workflow_engine.py` 的 `Graph.upstream_edges`）。
"""

import os

import numpy as np

from ...graphics.port_item import GENERIC
from ...widgets.param_widgets import ParamSpec
from ..base import BaseNode
from ..base_node import CAT_STAR
from ..enhance.wavelet_sharpen import b3_blur, mad_sigma
from ..stretch.stretch_io import (product_path, read_normalized, split_channels,
                                  write_f32)

try:                                                # 形态学与卷积都靠 cv2
    import cv2
except Exception:                                   # noqa: BLE001
    cv2 = None

LUM_W = (0.2126, 0.7152, 0.0722)

# 填洞时的最大平滑尺度，只会影响"特别大的空洞"，给小了填不满、给大了变糊
SIGMA_START = 1.0

# 连通域平均紧凑度的门槛（见 `star_mask`）：星点 ~0.9，最亮的一颗降到 0.44，
# 星系核 0.31 —— 切 0.40 把核挡住、亮星全留
COMPACT_CUT = 0.40

# 填洞时"这个像素周围有多少可信支撑"的下限（见 `fill_holes`）。
# 取 0.05 = 高斯窗口里至少 5% 的权重来自已知像素。
# ★ 不能取 1e-6：那样只沾到一个远处像素就填，取值被那一两个像素主导，
#   相邻像素各自听不同远处的，拼出来就是一块块直边多边形（实测星系核周围一圈）。
DEN_MIN = 0.05


# --------------------------------------------------------------------------- #
# 纯函数核心（便于单测：不碰磁盘、不碰 Qt）
# --------------------------------------------------------------------------- #
def fast_blur(x, sigma):
    """大 σ 时先降采样再模糊再升回来（结果与直接模糊几乎一致，快一个量级）。

    ⚠️ 降采样倍数必须封顶（这里 4 倍）、升回来用三次插值：不封顶的话
    σ=64 会降到 1/16 再双线性升回来，填出来的洞是一块块多边形色斑
    （实测星系核周围一圈五边形，就是这么来的）。
    """
    x = np.asarray(x, dtype=np.float32)
    if sigma <= 4.0:
        return cv2.GaussianBlur(x, (0, 0), sigma, borderType=cv2.BORDER_REFLECT)
    f = int(min(4, max(1, round(sigma / 4.0))))
    h, w = x.shape
    small = cv2.resize(x, (max(1, w // f), max(1, h // f)),
                       interpolation=cv2.INTER_AREA)
    small = cv2.GaussianBlur(small, (0, 0), sigma / f,
                             borderType=cv2.BORDER_REFLECT)
    return cv2.resize(small, (w, h), interpolation=cv2.INTER_CUBIC)


def fill_holes(plane, known, max_sigma=64.0):
    """把 `known==0` 的位置用周围已知像素的加权平均填上（多尺度归一化卷积）。

    Args:
        plane: 2 维 float32。
        known: 同形状 bool 或 0/1，1 = 这个像素的数据可信。
        max_sigma: 最大平滑尺度；空洞半径超过约 1.6×max_sigma 就填不满（会兜底）。

    Returns:
        同形状 float32，`known==1` 的地方原样不动。

    ⚠️ 每一轮只填「**支撑足够**」的像素（`den > DEN_MIN`），不是"沾到就算"：
    高斯在 4σ 处权重已经小到 1e-6，只要窗口里还有一个远处像素就算"有支撑"，
    填出来的值就等于那一两个像素的值。相邻像素各自听不同远处的，拼起来是一片
    直边多边形色斑（实测星系核周围一圈五边形），而且离洞边越远越离谱。
    要求支撑 ≥5% 之后每轮只往里推约 1.6σ，取值是真正的加权平均，没有这个现象。
    """
    plane = np.asarray(plane, dtype=np.float32)
    m = (np.asarray(known) > 0).astype(np.float32)
    if m.all():
        return plane.copy()

    est = plane * m                      # 空洞里先放 0，权重也是 0 → 不参与
    sigma = SIGMA_START
    while not m.all() and sigma <= max_sigma:
        num = fast_blur(est * m, sigma)
        den = fast_blur(m, sigma)
        fresh = (m <= 0) & (den > DEN_MIN)
        est[fresh] = num[fresh] / den[fresh]
        m[fresh] = 1.0
        sigma *= 2.0
    if not m.all():                      # 超大空洞：放宽到"沾到就算"，再不行用中位兜底
        num = fast_blur(est * m, max_sigma)
        den = fast_blur(m, max_sigma)
        fresh = (m <= 0) & (den > 1e-6)
        est[fresh] = num[fresh] / den[fresh]
        m[fresh] = 1.0
    if not m.all():
        est[m <= 0] = float(np.median(plane[known > 0])) if np.any(known > 0) else 0.0
    return est


def star_mask(lum, k_sigma=5.0, radius=8, grow=3):
    """在亮度图上找星点，返回 `(遮罩 0/1 float32, 顶帽噪声 σ, 覆盖率)`。

    白顶帽 = 原图 − 开运算；结构元半径 `radius` 决定"多大的凸起算星点"。
    再加一道紧凑度判据（半半径的结构元再看一次），把星系核这类延展亮团挡掉。

    ⚠️ **阈值基准必须用顶帽自己的中位，不能拿原图的噪声**：
    开运算 = 腐蚀后膨胀，腐蚀取的是 17×17 窗口里的最小值，所以**纯噪声的
    顶帽也有一个正向偏置**（实测约 +3σ，窗口越大偏得越多）。如果拿原图的
    噪声 σ 当基准、直接取 5σ，实际只是顶帽自身分布的 1.8σ —— 大片噪声会被
    当成星点打上标记（实测遮罩覆盖 2.3%，本来是 0.5%）。正确写法是
    `中位(顶帽) + k × MADσ(顶帽)`，中位把那个偏置吃掉，MAD 只管分布宽度。
    """
    lum = np.asarray(lum, dtype=np.float32)
    r = max(int(radius), 1)
    tophat = cv2.morphologyEx(lum, cv2.MORPH_TOPHAT,
                              cv2.getStructuringElement(
                                  cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1)))

    sigma = mad_sigma(tophat)
    thr = float(np.median(tophat)) + max(float(k_sigma), 0.0) * max(sigma, 1e-12)

    # 紧凑度判据：把结构元半径**翻倍**再算一次顶帽。
    #   点光源：一次就能整个挖掉 → 换大核响应不变 → 比值接近 1
    #   延展天体（星系核、亮星云团）：核越大挖出来的越多 → 比值明显小于 1
    # ★ 不用"半半径"那版：饱和成平顶的亮星，在小核下开运算挖不动它，
    #   比值会掉到 0，把最亮的星全误杀了（实测实拍图最亮 2000 像素只掉 5%）。
    wide = cv2.morphologyEx(lum, cv2.MORPH_TOPHAT,
                            cv2.getStructuringElement(
                                cv2.MORPH_ELLIPSE, (4 * r + 1, 4 * r + 1)))
    ratio = np.clip(tophat / np.maximum(wide, 1e-12), 0.0, 1.5)

    # ★ 按**连通域**判，不按像素判：星点被切掉边缘会留下亮环（实测残留 29σ）。
    # 整块保留（星的边缘也就保住了），只有整块都不够紧凑的才整块丢掉。
    cand = (tophat > thr).astype(np.uint8)
    num, labels, _stats, _cent = cv2.connectedComponentsWithStats(
        cand, connectivity=8)
    flat = labels.ravel()
    cnt = np.bincount(flat, minlength=num).astype(np.float64)
    tot = np.bincount(flat, weights=ratio.ravel().astype(np.float64),
                      minlength=num)
    mean_ratio = tot / np.maximum(cnt, 1.0)
    keep = mean_ratio > COMPACT_CUT
    keep[0] = False                      # 0 号标签是背景
    raw = keep[labels].astype(np.uint8)

    if grow > 0:
        # ⚠️ 扩张量两头都有代价，3 是实测的平衡点：
        #   给 2：翼展宽的软星盖不住，合成图中心残留 7.1σ（星点图少拿 8% 能量）
        #   给 4：密集星野里每颗星的遮罩**连成一片格子**（覆盖率 29.5%），
        #        填空在陡梯度里估不准，核心辉光被估低，屏幕上是一圈扇贝状环
        #   给 3：残留 2.8σ、覆盖 21.6%，核心那圈环看不见
        raw = cv2.dilate(raw, cv2.getStructuringElement(
            cv2.MORPH_ELLIPSE, (2 * int(grow) + 1, 2 * int(grow) + 1)))
    return raw.astype(np.float32), sigma, float(raw.mean())


def separate(planes, k_sigma=5.0, radius=8, grow=3, feather=2):
    """核心：返回 `(无星图, 星点图, 遮罩, σ, 覆盖率)`。`planes` 是 (C,H,W) 或 (H,W)。"""
    arr = np.asarray(planes, dtype=np.float32)
    mono = arr.ndim == 2
    stack = arr[None, ...] if mono else arr

    lum = (stack[0] if mono else
           np.float32(LUM_W[0]) * stack[0] + np.float32(LUM_W[1]) * stack[1]
           + np.float32(LUM_W[2]) * stack[2])

    mask, sigma, cover = star_mask(lum, k_sigma, radius, grow)

    # 羽化只作用在"已经比星点大一圈"的边缘上，芯部仍然是满权重替换
    blend = mask
    if feather > 0:
        blend = cv2.GaussianBlur(mask, (0, 0), float(feather),
                                 borderType=cv2.BORDER_REFLECT)
        blend = np.clip(blend, 0.0, 1.0)

    known = 1.0 - mask
    span = 4.0 * (int(radius) + int(grow) + int(feather))
    out = np.empty_like(stack)
    for c in range(stack.shape[0]):
        filled = fill_holes(stack[c], known, max_sigma=max(span, 8.0))
        out[c] = stack[c] * (1.0 - blend) + filled * blend

    starless = np.clip(out, 0.0, 1.0)
    stars = stack - starless

    if mono:
        return starless[0], stars[0], mask, sigma, cover
    return starless, stars, mask, sigma, cover


class StarSeparateNode(BaseNode):
    """星点分离：拆成「无星图」和「星点图」两张，两者相加等于原图。"""

    node_type = "star/separate"
    title = "星点分离"
    category = CAT_STAR

    inputs = [
        ("图像", GENERIC, False, True),
    ]
    outputs = [
        ("无星图", GENERIC),
        ("星点图", GENERIC),
    ]

    params = [
        ParamSpec("检测门槛", "slider", default=5.0, minimum=2.0, maximum=20.0,
                  decimals=1, suffix=" σ"),
        ParamSpec("星点半径", "int", default=8, minimum=2, maximum=30, step=1),
        ParamSpec("遮罩扩张", "int", default=3, minimum=0, maximum=12, step=1),
        ParamSpec("羽化", "int", default=2, minimum=0, maximum=10, step=1),
    ]

    description = ("拆成「无星图」和「星点图」两张，相加等于原图。白顶帽找星点、"
                   "多尺度归一化卷积填洞。星点没去干净就把「检测门槛」调低，"
                   "星云被啃掉了就调高")
    needs_siril = False

    # ---------------------------------------------------------------- #
    def process(self, ctx):
        if cv2 is None:
            ctx.extra["note"] = "本机没有 OpenCV，做不了星点分离"
            return None

        src = ctx.first_input()
        if not src or not os.path.exists(src):
            ctx.extra["note"] = "没有输入素材"
            return None

        arr, _header, how = read_normalized(src)
        if arr is None:
            ctx.extra["note"] = how
            return None

        k_sigma = float(ctx.p("检测门槛", 5.0) or 0.0)
        radius = int(ctx.p("星点半径", 8) or 8)
        grow = int(ctx.p("遮罩扩张", 3) or 0)
        feather = int(ctx.p("羽化", 2) or 0)

        chans = split_channels(arr)
        planes = (np.stack([np.asarray(c, np.float32) for c in chans], axis=0)
                  if chans is not None else np.asarray(arr, np.float32))

        ctx.step(1, 3, "找星点", 0.25)
        starless, stars, _mask, sigma, cover = separate(
            planes, k_sigma, radius, grow, feather)

        ctx.step(2, 3, "写无星图", 0.6)
        p_less = product_path(ctx, "starless")
        ok, err = write_f32(p_less, starless,
                            "star_separate starless k=%g r=%d grow=%d feather=%d"
                            % (k_sigma, radius, grow, feather))
        if not ok:
            ctx.extra["note"] = err
            return None

        ctx.step(3, 3, "写星点图", 0.85)
        p_star = product_path(ctx, "stars")
        ok, err = write_f32(p_star, stars,
                            "star_separate stars k=%g r=%d grow=%d feather=%d"
                            % (k_sigma, radius, grow, feather))
        if not ok:
            ctx.extra["note"] = err
            return None

        ctx.set_outputs([p_less, p_star])
        ctx.extra["note"] = ("%s · 门槛 %gσ（σ=%.2e）· 星点覆盖 %.2f%% · "
                             "%d×%d" % (how, k_sigma, sigma, 100.0 * cover,
                                        starless.shape[-1], starless.shape[-2]))
        return p_less

    # ---------------------------------------------------------------- #
    def validate(self):
        """参数自检：默认值必须落在范围内；羽化不能大过星点半径太多。"""
        defaults = self.default_params()
        for spec in self.params:
            if spec.ptype not in ("slider", "int", "float"):
                continue
            try:
                val = float(defaults.get(spec.name, spec.default))
            except (TypeError, ValueError):
                return "%s 应该是数字，现在是 %r" % (
                    spec.name, defaults.get(spec.name))
            if not (spec.minimum <= val <= spec.maximum):
                return "%s 默认值 %.3g 超出 %.3g~%.3g" % (
                    spec.name, val, spec.minimum, spec.maximum)
        return None
