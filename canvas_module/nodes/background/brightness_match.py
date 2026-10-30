# -*- coding: utf-8 -*-
"""亮度匹配 —— 一次把整批帧的背景与星云亮度对齐到同一基准。

修订记录
--------
| 日期 | 版本 | 改了什么 / 为什么 |
|---|---|---|
| 2026-10-28 | v0.9.47 | 找重叠改成按坐标定位 + 接力传播 |
| 2026-10-29 | v0.9.48 | **改成"全部帧一次联立"**：接力会把误差顺着链子累乘，一次劣质配对就把下游压黑（g5/g17 差 612%）。同轮把重叠判据换成 `struct_corr`（去趋势后的结构相关），删掉 WCS 接力。 |
| 2026-10-29 | v0.9.48 | **电平改成逐块钉 + 平坦度门控**：只靠重叠区时，28 帧里 5 帧集体高出参考帧 32%~42%（重叠只盖住一角，电平全靠外推）。补上"参考帧补偿面钉 0"后降到 1.04%，再补逐块钉后降到 **0.38%（最差一帧）**。 |
| 2026-10-30 | v0.9.55 | **定位改回按真实坐标**（v0.9.48 删"接力"时把坐标定位一起删了，误伤）。素材有星点解析结果时，直接用 WCS 把两帧对上，**含旋转与尺度差**；不再靠相位相关猜平移。依据：纯平移实测只能到 0.10~0.48，按坐标重采样能到 0.82~1.00 —— 帧间旋转虽只有 0.1~0.6°，但在 1700 像素的长边上能错开十几像素。没坐标的帧跳过并点名；重叠区宽或高不足 100 像素的不算接缝（两个角只碰一下的实测最小 36×76，那个尺度上算出来的亮度关系会把整片带歪）。 |
| 2026-10-30 | v0.9.56 | **接缝带加权 + 块改段**：v0.9.55 只保证"重叠区平均下来对"，实测成品图里 58 条接缝的台阶中位 0.66%、最差 3.26%（g21↔g24），全贴在画幅边缘 —— 曲面的约束摊在重叠区内部，到边缘只剩外推。补一组"贴边块"方程后先降到 0.45%；但 5×5 块中值对浅帧（39~77 张）太吵，逐块摊等于把接缝交给噪声，改成沿边每 32 块取段中值（噪声 /√N）后降到 **中位 0.35%、最差 1.27%**。同轮允许有重叠的帧不再逐块钉平（只钉整帧平均电平）—— 逐块钉平会和"跟邻居对齐"打架。 |

要解决的问题
------------
同一批素材来自不同晚上、不同视场、不同滤镜，背景（月光、光污染）和星云
亮度都会不一致。直接拼在一起或叠加，接缝处会有明显的亮度跳变。

三条不能违背的事实（2026-10-28/29 在 J 盘蝴蝶星云 28 帧上实测得到）
------------------------------------------------------------------
1. **"整体亮度拉平"是错的目标**。视场不同时星云占画面的比例不同，把全图
   均值拉齐就等于按占比放大星云 —— 背景的数对了，画面反而更花。跨视场
   站得住的只有两个量：**背景电平** 和 **重叠区逐点对应**。
2. **星点必须先从拟合里剔掉**。星点比背景亮几十倍，一起参与最小二乘会把
   斜率往低处拉。把画面切成 5×5 的块、每块只取中位数（`block_median`），
   星点在小块里占不到多数就自动出局。实测：同一批帧对，改动前后误差
   **-2.3%~-17.9% → -0.09%~-0.77%**，这是精度的分水岭。
3. **位移必须到亚像素**。整数位移会系统性压低斜率（"回归稀释"）。
   粗探（降采样相位相关）→ 在原尺寸上用信号点做相关系数网格搜索 →
   抛物线拟合求亚像素。采样点做相关而不是重做 FFT：便宜一个数量级。

为什么改成"全部帧一次联立"
--------------------------
上一版是接力：参考帧 → 挑与已对齐帧重叠最多的 → 一层层传下去。问题是
**误差顺着链子累乘**，一次劣质配对就能把下游压成黑的（实测 g5/g17 差 612%）。

这一版把整批帧的重叠关系写成**一个超定方程组**，一次最小二乘解出所有帧的
变换。任何一条边质量差，只会让那条边自己的贡献变小，不会污染别人。

    y' = G·y + B(u, v)                     u、v 是归一化到 [-1, 1] 的画面坐标
    G                                    增益（曝光、滤镜透光率）
    B(u, v) = c0 + c1u + c2v + c3u² + c4uv + c5v²     亮度补偿面

补偿面的必要性：常数校正之后残余差异**有清晰的空间结构**（8×8 分格可见
成片色块，-1.9%~+3.2%），不是随机噪声。二次面能把 g1/g4 的残差标准差从
0.35% 压到 0.14%。**不用三次面**：三次在重叠区之外会外推失控（实测背景区
-266%）。

两组方程：一帧自己的天空 + 两帧的重叠区
--------------------------------------
只靠重叠区会出大错：重叠往往只是画面一角（实测 5%~30%），整帧的**电平**和
**斜率**全靠模型外推。实测有一帧背景从 1037 被推到 558（差 47%），而重叠区
残差还是 0.00% —— 模型自洽，画面全废。所以每帧还要交代自己那片天空：

    甲  天空块：   G·y_sky + B(p_sky) = level       （修完必须等于参考电平）
    乙  重叠块：   G_i·y_i + B_i(p) = G_j·y_j + B_j(p)

甲组给了绝对电平，乙组给了帧间一致。两组一起解，20 条重叠、28 帧一次收敛。

**甲组钉到什么程度，看这一帧的暗天空本身平不平**（暗块中值的 10~90 分位
跨度占中值的百分比，`SKY_FLAT_PCT`）：

- **平**（真实素材实测 0.37%~2.34%）：**逐块**钉（最多 240 个天空块）。既然
  这一帧的天空实测就是平的，修完也该是平的。这一步同时掐死了"电平对了、
  但补偿面自己长出 100~250 ADU 斜坡"的病根。
- **不平**（有大面积真实结构，合成素材 19.9%~31.2%）：只出一条方程钉**整帧
  平均电平**，不压形状 —— 逐块拉平会把真实的大尺度结构（银河背景光、大面积
  星云）当成渐晕抹掉，那件事实测能压坏 11%~31%。
- **有重叠但天空不平**：不钉，电平交给重叠区 —— 真实结构只能由重叠区说了算。

2026-10-29 那轮修的三个坑，都在这两组方程里：

1. **参考帧的补偿面必须钉成 0**。参考帧的像素一个都不写，只钉增益的话，拟合
   会把"参考帧自己抬高 400 ADU"当成既成事实，跟它相连的帧全被搬到
   `参考电平 + 400` 上 —— 实测那一片整体偏 41%。
2. **甲组不能再只给无重叠的帧**。只给它们的话，有重叠的帧电平靠外推，五帧凑
   成一个"彼此都对、集体高出 20%~35%"的假共识。
3. **连通块整体归位**（丙段）只在"块里一帧都没被甲钉住"时才做，免得跟甲打架。


增益为什么必须带先验
--------------------
甲组里天空块几乎都等于 bg，`G·bg` 与常数项 `c0` 只差一个系数；乙组里星云
又是位置的光滑函数，能被曲面斜坡顶替。于是"整帧乘 0.30 再用几百 ADU 的
曲面补回来"和"什么都不乘"在残差上几乎等价（实测都 0.00%），可前者写出来
的帧星云被压掉三倍。这个方向数据定不了 → 只能由先验定：同一台机、同一
晚上、同样的单张曝光，传递效率本来就该是 1（`GAIN_PRIOR_SIGMA`）。

★ 所以说清口径：先验的权重远大于数据，**这一版的"增益"实际上不会偏离 1**
（28 帧实测全部落在 1.000±0.001）。这是**有意**的 —— 这批素材单张曝光都是
60 秒、同一套设备，帧与帧之间背景差到 2 倍是**夜天光变亮**（月光/薄云/
气辉），那是**加法**，不是整帧乘一个系数：实测每帧自己的天空都是平的
（±2.3% 以内），只有加法能解释。想真的求增益，得先把先验放开。

锚定为什么必须"代入法"
----------------------
把锚定帧那个方程写成"大权重"（1e9）压不住几万条数据项，实测会全部解成
G=1。正确做法是**把那一行清零、对角置 1、右端置 1**，直接消掉这个自由度。

怎么判断两帧真的拍到了同一片天
------------------------------
主判据是 `struct_corr`：块网格扣掉 9×9 局部均值之后的相关。块中值本身带着
渐晕/月光梯度，两片毫不相干的天光靠两条平滑渐变就能凑出 0.5 —— 先扣掉
大尺度成分，剩下的只有星云和星点群：真重叠实测 0.60~0.95，假配对 ≤0.45。
（每一对都出过对比图人工核对。）

不同滤镜的帧怎么处理（用户 2026-10-29 口径）
--------------------------------------------
**同一片天在 LP 和 IRCUT 里的真实亮度差可达 20 倍**，这不是标定误差而是
物理事实（两种滤镜透过的是不同的光谱）。强行拉平会把其中一边的颜色和暗部
压坏。所以：

- **同滤镜的边**：完整模型，增益 + 补偿面，目标 1%；
- **跨滤镜的边**：只约束背景（只取两边都接近背景的块），星云保持原样，
  日志里点名。真正会叠在一起的是同滤镜的帧，那部分仍然严格。

完全找不到重叠的帧
------------------
物理上无从计算 —— 没有共同的天区就没有可比的东西。只按参数
「无重叠时」把背景电平对齐，星云不动，日志逐个点名说明"无法校验"，
不假装达标。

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

# 块中值的块边长（像素）。5 是实测出来的：3 压不住星点（星点常有 2~4 像素），
# 9 会把小块星云结构也一起抹平。
BLOCK_K = 5
# 算「每帧自己的天空」时把图降到这个边长以内（所有帧用**同一个**步长，
# 否则块坐标换算的尺度不一致）。
COARSE_TARGET = 640
# 有真实坐标时，重叠区两条边都得够长才算一条接缝。实测这批素材里两块
# 成品常常只是"两个角轻轻碰一下"（最小 36×76 像素）—— 那个尺度上的块中值
# 几乎全是噪声，靠它求出来的亮度关系会把整片带歪。
# 60 像素 = 12 个块宽，够做一次去趋势相关。这个值正好卡在两者之间：真正
# 把整片串起来的三条接缝厚度是 95 / 110 / 135 像素，最薄的冗余边是 65 像素
# （都留得住）；而只碰一角的 36×76 被挡住。
MIN_OVERLAP_PX = 60
# 每一帧"电平方程"的权重。这一条只钉整帧平均电平，给得比重叠区重一点，
# 让"平天空"的帧真正落到参考电平上（重叠区常常只盖住一小角，管不住整帧）。
SKY_W = 10.0
# 只在这一帧的暗天空**本身是平的**时候才钉电平。判据＝暗块中值的 10~90 分位
# 跨度占中值的百分比。真实素材（同晚同曝光，夜天光差、渐晕已由叠加消除）
# 实测 0.37%~2.34%；有大尺度真实结构（大面积星云/银河）的合成素材
# 19.9%~31.2%。两边隔着一个数量级，6% 卡在正中间。
SKY_FLAT_PCT = 6.0
# 平天空的帧逐块钉电平时，最多取多少个天空块（均匀取样）。240 个已经能把
# 二次面定死，再多只是白算。
SKY_BLK_MAX = 240
# 主门槛：**去趋势后的结构相关**。真重叠实测 0.60~0.95，凑出来的假配对
# 一律 ≤0.40（g13↔g27 = 0.40、g1↔g20 = 0.01，逐对出图核对过）。
EDGE_MIN_STRUCT = 0.50
# 精化时最多取多少个信号点做相关。25000 个点已经能把峰定到 0.1 像素。
NCC_SAMPLES = 20000
# 块图相关的门槛。修完 corr_of 之后它只用来写日志/复核（对整体亮度差
# 敏感，真重叠也只有 0.73），门槛设 0 表示不拿它剔人。
EDGE_MIN_BLK = 0.0
# 跨滤镜的边只用这个倍数标准差以内的块（背景区）。
DARK_SIGMA = 1.5
# 补偿面的项数：常数、u、v、u²、uv、v²。
SURFACE_TERMS = 6
# 补偿面的弱正则：只加在非常数项的对角线上，用来防止"某帧只有一条边、
# 重叠只占一角"时远角系数跑飞。相对矩阵平均对角线的比例，实测 1e-4
# 在有数据的区域几乎不影响解，但能消掉精确的奇异性。
RIDGE_REL = 1e-4
# 增益先验的标准差。同一台机、同一晚上、同样的单张曝光，帧与帧之间的
# 传递效率本应几乎一样，相差的那点通常只是被月光抬起来的背景 —— 所以先验
# 取 `G ≈ 1`、标准差 10%。**这条先验是必须的**：整块天空都平滑时增益根本
# 不可辨识（增益和曲面斜坡可以互相顶替，解出 0.30 一样能把重叠区残差压到
# 0.00%），没有先验就会写出星云被压掉三倍的帧。
GAIN_PRIOR_SIGMA = 0.10
# 增益的合理区间。超出说明这批帧不是"同一片天的两次曝光"，与其硬算一个
# 离谱的倍数，宁可让这帧退回背景对齐并点名。
GAIN_MIN = 0.05
GAIN_MAX = 20.0
# 接缝带（v0.9.56）：|u| 或 |v| 超过这个值的块算"贴边"。重叠区里所有块是
# 等权摊平的，摊的结果是"平均对、边缘差"——实测成品图上 58 条接缝的台阶
# 中位 0.66%、最差 3.26%（g21-g24），最差的几条全贴在画幅边上。原因是曲面的
# 约束摊在重叠区内部，到边缘只剩外推。贴边的块再单独列一遍、权重放大，
# 把误差压到接缝上：接缝以内变成缓坡（肉眼看不出来），接缝两侧必须相等。
BORDER_FRAC = 0.90
BORDER_W = 4.0
BORDER_MIN_BLK = 15
# 沿边把贴边的块每 BORDER_RUN 个合成一段，用段中值建一条方程（量测噪声
# 降到 1/√N）。段太短（<BORDER_MIN_RUN 块）就不要 —— 段中值自己也吵。
BORDER_RUN = 32
BORDER_MIN_RUN = 8
# 估背景时剔除几倍标准差以外的像素（星点、星云芯）。
BG_SIGMA = 3.0
# 统计背景时最多用多少像素。中位数对样本量极不敏感。
STATS_MAX_PX = 500000
# 全尺寸二维图的缓存上限（帧）。一张 3600×1700 的 float32 是 24MB，
# 缓存只为了"同一帧连着用两次"，没必要囤。
LUM_CACHE = 3


def _np():
    """延迟导入 numpy（没装 numpy 的机器上本模块也要能 import）。"""
    import numpy as np
    return np


# --------------------------------------------------------------------------- #
# 基础读图与原语（不碰 Qt、不碰 ctx，便于单独验证）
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


def _block_stack(a, k=BLOCK_K):
    """把二维图切成 `(行块, 列块, k×k)` 的堆，边缘不足一块的裁掉。"""
    np = _np()
    x = np.asarray(a, dtype=np.float32)
    h, w = x.shape
    h2, w2 = (h // k) * k, (w // k) * k
    if h2 < k or w2 < k:
        return None
    b = x[:h2, :w2].reshape(h2 // k, k, w2 // k, k).transpose(0, 2, 1, 3)
    return b.reshape(h2 // k, w2 // k, k * k)


def block_median(a, k=BLOCK_K):
    """块中值图 —— 本模块精度的分水岭。

    星点在 5×5 的块里占不到多数像素，取中位数就被压掉了，留下的只有背景
    和星云。**不要换成块均值**：均值会被星点整个拉高，等于没做。
    """
    np = _np()
    st = _block_stack(a, k)
    if st is None:
        return None
    return np.median(st, axis=2).astype(np.float32)


def block_all(a, k=BLOCK_K):
    """块内是否全为真（用于判定"这块完全落在对方画幅内"）。"""
    np = _np()
    st = _block_stack(a.astype(np.float32), k)
    if st is None:
        return None
    return np.min(st, axis=2) > 0.5


# --------------------------------------------------------------------------- #
# 按真实坐标定位
# --------------------------------------------------------------------------- #










def frame_wcs(hdr):
    """从头里取这一帧的天球坐标；**没有解算就返回 None**。

    两种判定都认：`PLTSOLVD` 为真，或 `CTYPE1` 带 `RA---`（siril 解算完就是
    后者）。返回的是 `WCS.celestial`，所以带畸变（SIP）的头也能正常换算 ——
    这正是它比自己手写 TAN 投影更可靠的地方：批量成品头里的畸变项、投影
    类型、单位都不必再自己维护一套。
    """
    try:
        from astropy.wcs import WCS
    except ImportError:
        return None
    try:
        if not (bool(hdr.get("PLTSOLVD", False))
                or "RA---" in str(hdr.get("CTYPE1", "") or "").upper()):
            return None
        w = WCS(hdr, naxis=2)
        if not w.has_celestial:
            return None
        return w.celestial
    except Exception:                               # noqa: BLE001
        return None


def wcs_overlap(wa, wb, shape_a, shape_b, step=32):
    """按真实坐标求两帧的重叠区，返回 `(box, xmap, ymap)` 或 None。

    返回的 `box` 是**在 `wa` 那帧的像素坐标里**的矩形 `(y0, y1, x0, x1)`；
    `xmap/ymap` 是这个矩形里每个像素对应到**对方画幅**的浮点坐标。

    为什么不能退化成"只求一个平移量"：帧与帧之间除了平移还有旋转（实测
    0.1~0.6°）和尺度差（实测 3.676 vs 3.991 ″/px，差 8.6%）。平移在薄边上
    影响小，但在 1700 像素的长边上能错开十几到几十像素，块中值相关会从
    0.9 掉到 0.2 以下 —— 真重叠就这样被判成假的。保留逐像素映射才能既管
    薄边、也管大重叠。
    """
    np = _np()
    ha, w_a = int(shape_a[0]), int(shape_a[1])
    hb, w_b = int(shape_b[0]), int(shape_b[1])

    # 先用稀疏网格找出"落在对方画幅里"的范围，避免对整幅图做一次投影
    ys = np.arange(0, ha, step, dtype=np.float64)
    xs = np.arange(0, w_a, step, dtype=np.float64)
    gy, gx = np.meshgrid(ys, xs, indexing="ij")
    try:
        ra, dec = wa.pixel_to_world_values(gx, gy)
        bx, by = wb.world_to_pixel_values(ra, dec)
    except Exception:                               # noqa: BLE001
        return None
    inside = (np.isfinite(bx) & np.isfinite(by)
              & (bx >= 0.0) & (bx <= w_b - 1.0)
              & (by >= 0.0) & (by <= hb - 1.0))
    if int(inside.sum()) < 4:
        return None

    k = BLOCK_K
    y0 = (int(gy[inside].min()) // k) * k
    y1 = min(ha, ((int(gy[inside].max()) // k) + 1) * k)
    x0 = (int(gx[inside].min()) // k) * k
    x1 = min(w_a, ((int(gx[inside].max()) // k) + 1) * k)
    if (y1 - y0) < MIN_OVERLAP_PX or (x1 - x0) < MIN_OVERLAP_PX:
        return None

    yy, xx = np.mgrid[y0:y1, x0:x1]
    try:
        ra, dec = wa.pixel_to_world_values(xx.astype(np.float64),
                                           yy.astype(np.float64))
        bx, by = wb.world_to_pixel_values(ra, dec)
    except Exception:                               # noqa: BLE001
        return None
    if not np.isfinite(bx).any() or not np.isfinite(by).any():
        return None
    return (y0, y1, x0, x1), bx.astype(np.float32), by.astype(np.float32)


def warp_by_map(src, xmap, ymap):
    """按逐像素坐标图采样 `src`，返回 `(采样值, 有效掩码)`。

    `xmap/ymap` 是目标网格上每个像素在 `src` 里的浮点坐标，可以带旋转和
    尺度差 —— 这正是它比"只给一个平移量"强的地方。

    越界像素的值填 0、掩码为 False —— 掩码会被 `block_all()` 变成"整块是否
    都在对方画幅内"，所以填 0 不会污染块中值。
    """
    np = _np()
    a = np.asarray(src, dtype=np.float32)
    ha, w_a = a.shape
    ok = (np.isfinite(xmap) & np.isfinite(ymap)
          & (xmap >= 0.0) & (xmap <= w_a - 1.0)
          & (ymap >= 0.0) & (ymap <= ha - 1.0))
    xs = np.where(ok, xmap, 0.0).astype(np.float64)
    ys = np.where(ok, ymap, 0.0).astype(np.float64)
    x0 = np.floor(xs).astype(np.int64)
    y0 = np.floor(ys).astype(np.int64)
    fx = (xs - x0).astype(np.float32)
    fy = (ys - y0).astype(np.float32)
    x0c = np.clip(x0, 0, w_a - 2)
    y0c = np.clip(y0, 0, ha - 2)
    x1c = x0c + 1
    y1c = y0c + 1
    out = (a[y0c, x0c] * ((1 - fy) * (1 - fx))
           + a[y0c, x1c] * ((1 - fy) * fx)
           + a[y1c, x0c] * (fy * (1 - fx))
           + a[y1c, x1c] * (fy * fx))
    return out.astype(np.float32), ok




def phi_of(p):
    """二次面基函数。`p` 是 `(n, 2)` 的归一化坐标 `(u, v)`，返回 `(n, 6)`。

    项序固定为 `[1, u, v, u², uv, v²]`，与 `SURFACE_TERMS` 对齐。
    不用三次：三次在重叠区之外会外推失控（实测背景区 -266%）。
    """
    np = _np()
    u = np.asarray(p[:, 0], dtype=np.float64)
    v = np.asarray(p[:, 1], dtype=np.float64)
    return np.stack([np.ones_like(u), u, v, u * u, u * v, v * v], axis=1)


def sky_level(plane, bg, sig):
    """一帧的**天空电平**：块中值里那些暗块（≤ 背景 + 0.5σ）的中位数。

    这是全程序里"背景多高"的唯一口径 —— 求解时拿它当目标电平，日志和验收
    也拿它对比。用它而不用整帧中位数，是因为整帧中位数会被星云抬高：同一片
    天，星云占比大的那帧中位数能比星云少的高出百分之几，一比较就假超标。
    """
    np = _np()
    ma = block_median(np.asarray(plane, np.float32))
    if ma is None:
        return None
    v = ma[np.isfinite(ma)]
    v = v[v <= float(bg) + 0.5 * float(sig)]
    return float(np.median(v)) if v.size > 64 else None


def struct_corr(ma, mb, k=9):
    """块网格上扣掉 k×k 局部均值再求相关 —— 只看结构像不像。

    为什么必须先扣掉大尺度成分：块中值本身还带着渐晕/月光梯度，两片毫不
    相干的天光靠两条平滑渐变就能凑出 0.5 的相关系数（实测假配对
    g13↔g27 = 0.40、g1↔g20 = 0.01 之外，还有 0.5 档的）。扣掉之后剩下的
    只有星云结构和星点群：真重叠实测 0.60~0.95，假配对一个都不超过 0.45。
    （逐对出对比图人工核对过。）

    ★ 必须用**局部**高通而不是"拟合一个二次面再减掉"：重叠区常常只是帧边
    一条窄带，窄带上的 u、v 高度共线，二次面能把真结构一起吸收掉，真重叠
    反而算成 0.33（g11↔g9 就这么被误杀）。

    Args:
        ma / mb: 二维块中值网格（可含 NaN）。
        k: 高通窗口（块数）。9 块 = 45 像素，刚好压住渐晕又保住星云边缘。

    ★ 窗口会按块网格的短边自动收窄（至少 3 块、最多 k）：两片成品常常只在
    帧边压住一条 80~144 像素厚的窄带，5 像素一块，短边只有 16~28 块；一旦
    比 k 还窄，`hp()` 会整片退化成 NaN，真重叠被算成 0.00 直接丢掉。

    Returns:
        相关系数；样本不足或方差为 0 时返回 0.0。
    """
    np = _np()
    ma = np.asarray(ma, np.float64)
    mb = np.asarray(mb, np.float64)
    both = np.isfinite(ma) & np.isfinite(mb)
    if int(both.sum()) < 200:
        return 0.0

    k = int(min(k, max(3, min(ma.shape) // 2)))

    def hp(m):
        if m.shape[0] < k or m.shape[1] < k:
            return m - m
        a = np.where(np.isfinite(m), m, 0.0)
        w = np.isfinite(m).astype(np.float64)
        sw = np.lib.stride_tricks.sliding_window_view
        cnt = sw(w, (k, k)).sum(axis=(-1, -2))
        sm = sw(a, (k, k)).sum(axis=(-1, -2)) / np.maximum(cnt, 1.0)
        pad = k // 2
        out = np.full(m.shape, np.nan, np.float64)
        out[pad:pad + sm.shape[0], pad:pad + sm.shape[1]] = (
            m[pad:pad + sm.shape[0], pad:pad + sm.shape[1]] - sm)
        return out

    ha, hb = hp(ma), hp(mb)
    ok = both & np.isfinite(ha) & np.isfinite(hb)
    if int(ok.sum()) < 200 or float(np.std(ha[ok])) < 1e-9 \
            or float(np.std(hb[ok])) < 1e-9:
        return 0.0
    return float(np.corrcoef(ha[ok], hb[ok])[0, 1])


def _components(n, pairs):
    """并查集求连通分量，返回分量（每项是下标列表）。"""
    parent = list(range(n))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for a, b in pairs:
        ra, rb = find(int(a)), find(int(b))
        if ra != rb:
            parent[rb] = ra
    out = {}
    for i in range(n):
        out.setdefault(find(i), []).append(i)
    return list(out.values())


def solve_all(nf, edges, anchor, g_prior=None, bg=None, sig=None, shapes=None,
              skys=None, fixed=None):
    """一次联立解出**全部**增益与补偿面。返回 `(gains, coefs)`。

    模型（每帧）：

        y' = G·y + B(u, v),   B = c0 + c1·u + c2·v + c3·u² + c4·uv + c5·v²

    有两组方程，缺一不可：

    **甲、每一帧自己那片天空**（`skys`，全帧暗块）

        G_f·y_b + Φ(p_b)·C_f = level                      ← 背景电平的绝对锚

        天空修完就该是平的、而且各帧一样高。这一组把"整帧抬多少、往哪个
        方向歪"直接钉死 —— 只靠重叠区的话，重叠常常只占画面一角，整帧的
        电平和斜率是由模型外推出来的，实测能偏出 47%（1037 → 558）。

    **乙、重叠区**（相邻两帧拍的是同一片天，修完必须一样）

        G_i·y + Φ_i·C_i = G_j·y + Φ_j·C_j

    **增益为什么必须有先验**：甲组里天空块的像素值几乎都等于 bg，`G·bg`
    与常数项 `c0` 只差一个系数，两者可以互相顶替；乙组里星云又是位置的光滑
    函数，也能被曲面的斜坡顶替。于是"整帧乘 0.30、再用几百 ADU 的曲面补
    回来"和"什么都不乘"在重叠区残差上几乎等价（实测都压到 0.00%），可前者
    写出来的帧星云被压掉三倍。这个方向数据定不了，只能由先验定 ——
    同一台机、同一晚上、同样的单张曝光，传递效率本来就该是 1。

    Args:
        nf: 帧数。
        edges: 边清单，每项要 `i`/`j`/`med_i`/`med_j`/`pi`/`pj`/`same`。
        anchor: 参考帧下标（`bg[anchor]` 就是目标电平 `level`）。
        g_prior: 增益先验（长度 nf），`None` = 全部按 1。
        bg / sig: 长度 nf 的背景与噪声，跨滤镜边用来挑暗块。
        shapes: 长度 nf 的 `(高, 宽)`，目前只用来判断帧是否可读。
        skys: 长度 nf，每项 `{"pos": (n,2), "val": (n,)}`（全帧暗块的归一化
            坐标与块中值）或 `None`。`None` 时退化成只用重叠区（旧行为）。
        fixed: `{帧下标: 增益}`，这些帧的增益不参与拟合（无重叠帧用它）。

    Returns:
        `(gains, coefs)`：`gains` 长度 nf，`coefs` 形状 `(nf, SURFACE_TERMS)`。
    """
    np = _np()
    nc = SURFACE_TERMS
    nv = nf + nf * nc
    ata = np.zeros((nv, nv), np.float64)
    atb = np.zeros(nv, np.float64)
    if g_prior is None:
        g_prior = [1.0] * nf
    if bg is None:
        bg = [0.0] * nf
    if sig is None:
        sig = [1.0] * nf
    if fixed is None:
        fixed = {}
    level = float(bg[anchor])
    if skys and skys[anchor]:
        _v = np.asarray(skys[anchor]["val"], np.float64)
        if _v.size > 64:
            level = float(np.median(_v))      # 参考帧的天空电平（同口径）
    # 噪声参考值：各组方程的权重按"这一帧有多吵"折算（σ 越大话越少）。
    # 一个 σ=35 的月亮夜帧和一个 σ=4 的暗夜帧，块中值精度差 8 倍，等权
    # 就等于把噪声大的那帧当权威 —— 实测 g21（天空 2251、σ=35）跟谁对都
    # 差 1.2%~1.4%，就是它。
    sbar = float(np.median([float(x) for x in sig if float(x) > 1e-9] or [1.0]))

    def noise_mult(a, b):
        v = 0.5 * (float(a) ** 2 + float(b) ** 2)
        return sbar / max(1e-6, float(np.sqrt(v)))

    # 增益列的尺度：让增益列与曲面项（≤1）同量级
    pool = [np.asarray(e["med_i"], np.float64) for e in edges]
    if not pool:
        pool = [np.asarray([level], np.float64)]
    s = float(np.median(np.abs(np.concatenate(pool))))
    if not np.isfinite(s) or s <= 1e-9:
        s = 1.0

    def add_rows(ix, d, k, mult=1.0):
        """把一个方程块的 `d`（k 行）按区域等权加进正规方程。"""
        w = mult / np.sqrt(float(max(1, k)))
        ata[np.ix_(ix, ix)] += (d.T @ d) * (w * w)

    # ---- 甲、每一帧自己那片天空：把**电平**钉到参考帧 ----
    # ★ 这一组**每帧都要有**，不只是无重叠的帧。原因：重叠区常常只占画面一小角
    # （实测 5%~30%），一帧的电平只能靠补偿面从那一角"外推"出来，而外推的方向
    # 数据管不着 —— 实测同一片平天空，解出来的补偿面从上到下就自己斜了 100~250
    # ADU（g18 1346→1466、g21 1168→1408），五帧凑成一个"彼此都对、集体高出
    # 参考帧 20%~35%"的假共识。
    #
    # ★★ 钉法分两种，看**这一帧的暗天空本身平不平**（暗块中值的 10~90 分位
    # 跨度占中值的百分比）：
    #   · 平（真实素材 0.37%~2.34%）：逐块钉，把天空块（最多 240 个，均匀取样）
    #     都钉到 `level`。既然这一帧的天空实测就是平的，那它修完也该是平的 ——
    #     这条同时掐死了上面那个"长斜坡"的病根。
    #   · 不平（有大面积真实结构，合成素材 19.9%~31.2%）：只出一条方程钉**整帧
    #     平均电平**（暗块中值 + 暗块位置的φ均值），**不压形状** —— 逐块拉平会
    #     把真实的大尺度结构（银河背景光、大面积星云）当成渐晕抹掉，那件事实测
    #     能压坏 11%~31%。
    #   · 有重叠但天空不平：不钉，电平交给重叠区（真实结构只能由重叠区说了算）。
    # ★ 权重：`mlt` 摊到各行的平方和恒等于 `mlt²`，所以改成 m 行不改变这一帧
    #   在联立里的分量，只是把"一条电平"换成"一条电平 + 一个形状"。
    conn = set()
    for e in edges:
        conn.add(e["i"])
        conn.add(e["j"])
    pinned = set()
    if skys:
        for f in range(nf):
            sk = skys[f]
            if not sk:
                continue
            pos = np.asarray(sk["pos"], np.float64)
            val = np.asarray(sk["val"], np.float64)
            k = int(val.size)
            if k < 20:
                continue
            med = float(np.median(val))
            if abs(med) < 1e-9:
                continue
            flat = ((float(np.percentile(val, 90))
                     - float(np.percentile(val, 10))) / med * 100.0)
            if flat > SKY_FLAT_PCT and f in conn:
                continue
            mlt = SKY_W * (sbar / max(1e-6, float(sig[f])))
            if flat <= SKY_FLAT_PCT and f not in conn:
                m = min(k, SKY_BLK_MAX)
                sel = np.linspace(0, k - 1, m).astype(np.int64)
                d = np.zeros((m, 1 + nc), np.float64)
                d[:, 0] = val[sel] / s
                d[:, 1:] = phi_of(pos[sel])
            else:
                m = 1
                d = np.zeros((1, 1 + nc), np.float64)
                d[0, 0] = med / s
                d[0, 1:] = phi_of(pos).mean(axis=0)
            ix = np.concatenate([[f],
                                 np.arange(nf + f * nc, nf + (f + 1) * nc)])
            w = mlt / np.sqrt(float(max(1, m)))
            ata[np.ix_(ix, ix)] += (d.T @ d) * (w * w)
            atb[ix] += (d.T @ np.full(m, level, np.float64)) * (w * w)
            pinned.add(f)

    # ---- 乙、重叠区 ---- #
    for e in edges:
        i, j = e["i"], e["j"]
        va = np.asarray(e["med_i"], np.float64)
        vb = np.asarray(e["med_j"], np.float64)
        n = va.size
        if n < 20:
            continue
        m = np.ones(n, dtype=bool)
        if not e["same"]:
            # 跨滤镜：只用两边都接近背景的块。星云区是真实的物理差异，
            # 强行拉平会毁掉画面；只对齐背景是这件事唯一站得住的尺度。
            m = ((va <= float(bg[i]) + DARK_SIGMA * float(sig[i]))
                 & (vb <= float(bg[j]) + DARK_SIGMA * float(sig[j])))
            if int(m.sum()) < 20:
                continue
        k = int(m.sum())
        d = np.zeros((k, 2 + 2 * nc), np.float64)
        d[:, 0] = va[m] / s
        d[:, 1] = -vb[m] / s
        d[:, 2:2 + nc] = phi_of(np.asarray(e["pi"], np.float64)[m])
        d[:, 2 + nc:] = -phi_of(np.asarray(e["pj"], np.float64)[m])
        ix = np.concatenate([[i, j],
                             np.arange(nf + i * nc, nf + (i + 1) * nc),
                             np.arange(nf + j * nc, nf + (j + 1) * nc)])
        add_rows(ix, d, k, noise_mult(sig[i], sig[j]))

    # ---- 丙、接缝带：眼睛真正看的地方 ---- #
    # 逐块建方程不行：块是 5×5 的中值，浅帧（39~77 张、月亮夜）单块误差
    # 0.5%~1%，逐块摊平等于把接缝交给噪声 —— 实测接缝台阶中位只从 0.55%
    # 降到 0.45%。改成沿边取 32 块一段、用段中值建方程，噪声降到 1/5.7，
    # 沿边方向的分辨率还留着（曲面能跟着边跑）。
    for e in edges:
        i, j = e["i"], e["j"]
        va = np.asarray(e["med_i"], np.float64)
        vb = np.asarray(e["med_j"], np.float64)
        n = va.size
        if n < BORDER_MIN_BLK:
            continue
        m = np.ones(n, dtype=bool)
        if not e["same"]:
            m = ((va <= float(bg[i]) + DARK_SIGMA * float(sig[i]))
                 & (vb <= float(bg[j]) + DARK_SIGMA * float(sig[j])))
        pi = np.asarray(e["pi"], np.float64)
        pj = np.asarray(e["pj"], np.float64)
        # 每条块归到"离它最近的那条画幅边"（i 的左右上下、j 的左右上下）
        ext = np.stack([np.abs(pi[:, 0]), np.abs(pi[:, 1]),
                        np.abs(pj[:, 0]), np.abs(pj[:, 1])], axis=1)
        which = np.argmax(ext, axis=1)
        far = ext[np.arange(n), which] > BORDER_FRAC
        ix = np.concatenate([[i, j],
                             np.arange(nf + i * nc, nf + (i + 1) * nc),
                             np.arange(nf + j * nc, nf + (j + 1) * nc)])
        w0 = noise_mult(sig[i], sig[j]) * BORDER_W
        for side in range(4):
            sel = m & far & (which == side)
            if int(sel.sum()) < BORDER_MIN_BLK:
                continue
            along = (pi[:, 1] if side == 0 else pi[:, 0]) if side < 2 \
                else (pj[:, 1] if side == 2 else pj[:, 0])
            idx = np.nonzero(sel)[0][np.argsort(along[sel])]
            rows = []
            for st in range(0, idx.size, BORDER_RUN):
                ch = idx[st:st + BORDER_RUN]
                if ch.size < BORDER_MIN_RUN:
                    continue
                drow = np.zeros(2 + 2 * nc, np.float64)
                drow[0] = np.median(va[ch]) / s
                drow[1] = -np.median(vb[ch]) / s
                drow[2:2 + nc] = phi_of(np.median(pi[ch], axis=0)[None, :])[0]
                drow[2 + nc:] = -phi_of(np.median(pj[ch], axis=0)[None, :])[0]
                rows.append(drow)
            if not rows:
                continue
            add_rows(ix, np.asarray(rows), len(rows), w0 * np.sqrt(BORDER_RUN))

    # 弱正则：曲面项都给一点点，消掉"重叠只占一角"时的精确奇异
    diag = np.diag(ata).copy()
    lam = RIDGE_REL * max(1e-12, float(np.mean(diag)))
    for f in range(nf):
        for t in range(nc):
            ata[nf + f * nc + t, nf + f * nc + t] += lam

    # 增益先验：`G ≈ g_prior`、标准差 GAIN_PRIOR_SIGMA。权重按该帧增益列
    # 自身的"信息量"折算，所以先验强度只和 σ 有关、和数据条数无关。
    sg2 = float(GAIN_PRIOR_SIGMA) ** 2
    for f in range(nf):
        gp = float(g_prior[f])
        if not np.isfinite(gp) or gp <= 0.0:
            gp = 1.0
        gp = min(GAIN_MAX, max(GAIN_MIN, gp))
        lam_g = (float(ata[f, f]) / sg2) if sg2 > 0 and ata[f, f] > 0 else 0.0
        ata[f, f] += lam_g
        atb[f] += lam_g * s * gp

    # 锚定：参考帧 G=1（代入法）；指定了 fixed 的帧也照此钉住
    pin = {anchor: 1.0}
    for f, gv in fixed.items():
        if f != anchor and 0 <= int(f) < nf:
            pin[int(f)] = float(gv)
    for f, gv in pin.items():
        ata[f, :] = 0.0
        ata[f, f] = 1.0
        atb[f] = s * gv

    # ★ 参考帧的像素**一个都不改**，所以它的补偿面必须恒等于 0 —— 只钉增益不够。
    # 以前只钉了增益，拟合就把"参考帧自己抬高 400 ADU"当成既成事实，跟它相连
    # 的帧于是全被搬到 `参考帧电平 + 400` 上；可写盘时参考帧一个像素没动，
    # 那一片就整体偏 40%（实测 g18 +42%、g21 +40%、g24 +32%、g3 +41%、g7 +37%）。
    # 钉住之后那一整块会被正确地拉回参考电平。
    for t in range(nc):
        r = nf + anchor * nc + t
        ata[r, :] = 0.0
        ata[r, r] = 1.0
        atb[r] = 0.0

    try:
        sol = np.linalg.lstsq(ata, atb, rcond=1e-9)[0]
    except Exception:                                # noqa: BLE001
        return [1.0] * nf, np.zeros((nf, SURFACE_TERMS), np.float64)
    sol = np.where(np.isfinite(sol), sol, 0.0)
    gains = [float(sol[f]) / s for f in range(nf)]
    coefs = sol[nf:].reshape(nf, nc).copy()

    # ---- 丙、不含参考帧的连通块：整块平移回参考电平 ---- #
    # ★ 必须补这一步。块内的方程全是"两帧之间的差"，整块一起抬高 100 ADU，
    # 所有边的残差一点不变 —— 这个自由度数据管不着，最小二乘就把整块扔到了
    # 某个任意电平上（实测有整块偏 41%）。补法是给整块所有帧的**常数项**
    # 加同一个 δ：块内差一分不变（残差不变），电平立刻对上。
    # 含参考帧的那块、以及块里已经有帧被甲钉住的那块，都不用动。
    if skys:
        for comp in _components(nf, [(e["i"], e["j"]) for e in edges]):
            if anchor in comp or any(f in pinned for f in comp):
                continue
            devs = []
            for f in comp:
                sk = skys[f]
                if not sk:
                    continue
                val = np.asarray(sk["val"], np.float64)
                if val.size < 20:
                    continue
                pos = np.asarray(sk["pos"], np.float64)
                lv = (gains[f] * float(np.median(val))
                      + float(phi_of(pos).mean(axis=0) @ coefs[f]))
                devs.append(level - lv)
            if not devs:
                continue
            delta = float(np.median(devs))
            for f in comp:
                coefs[f, 0] += delta
    return gains, coefs


# --------------------------------------------------------------------------- #
# 应用与验收
# --------------------------------------------------------------------------- #
def surface_of(coef, shape):
    """把二次面系数展开成 `(h, w)` 的加性图（float32）。"""
    np = _np()
    h, w = int(shape[0]), int(shape[1])
    u = (np.arange(w, dtype=np.float32) * np.float32(2.0 / max(1, w - 1))
         - np.float32(1.0))
    v = (np.arange(h, dtype=np.float32) * np.float32(2.0 / max(1, h - 1))
         - np.float32(1.0))
    c = np.asarray(coef, dtype=np.float32)
    out = np.empty((h, w), np.float32)
    out[...] = c[0]
    out += (c[1] * u)[None, :]
    out += (c[2] * v)[:, None]
    out += (c[3] * u * u)[None, :]
    out += (c[4] * v)[:, None] * u[None, :]
    out += (c[5] * v * v)[:, None]
    return out


def apply_model(arr, g_by_cfg, c_by_cfg, frame):
    """按 `y' = G·y + B(u,v)` 变换像素，位深跟随原数组（就地口径）。

    Args:
        arr: 原始数组（2D 或 3D）。
        g_by_cfg / c_by_cfg: **按通道配置**给的系数表。每一项是一个
            长度 = 帧数的列表/数组。只有 1 项时所有通道共用（合并算一次）；
            3 项时各通道各用一套（分通道各自）。
        frame: 当前帧在帧清单里的下标。

    Returns:
        `(新数组, 被夹掉的像素数)`。整数图四舍五入并夹回 dtype 范围，
        夹掉的像素数用来在日志里告诉用户"有多少亮星被削平了"。
    """
    np = _np()
    src = np.asarray(arr)
    views, _ax = channel_views(src)
    out = np.empty(src.shape, dtype=src.dtype)
    out_views, _ = channel_views(out)

    is_int = np.issubdtype(src.dtype, np.integer)
    if is_int:
        info = np.iinfo(src.dtype)
        lo, hi = float(info.min), float(info.max)
    else:
        lo = hi = 0.0

    clipped = 0
    for i, view in enumerate(views):
        cfg = i if i < len(g_by_cfg) else len(g_by_cfg) - 1
        g = float(np.asarray(g_by_cfg[cfg])[frame])
        c = np.asarray(c_by_cfg[cfg])[frame]
        f = np.asarray(view, dtype=np.float32) * np.float32(g) + surface_of(c, view.shape)
        if is_int:
            clipped += int(np.count_nonzero((f < lo) | (f > hi)))
            f = np.clip(f, lo, hi)
            out_views[i][...] = np.rint(f).astype(src.dtype)
        else:
            out_views[i][...] = f.astype(src.dtype)
    return out, clipped


def edge_residual(e, gains, coefs):
    """一条边修完之后还剩多少差：`(星云区 %, 背景区 %)`。

    口径（与 1% 验收标准一致）：把两边都变换到同一基准（同一个 `level`），
    比**中位数**。星云区取较亮那头的 30%，背景区取较暗那头的 30% —— 用
    中位数而不是均值，是为了不被零星饱和像素带偏。

    ⚠️ 变换式必须和 `apply_model` 一模一样：`y' = G·y + 面`。
    """
    np = _np()
    i, j = e["i"], e["j"]
    va = np.asarray(e["med_i"], dtype=np.float64)
    vb = np.asarray(e["med_j"], dtype=np.float64)
    ti = gains[i] * va + phi_of(np.asarray(e["pi"], dtype=np.float64)) @ coefs[i]
    tj = gains[j] * vb + phi_of(np.asarray(e["pj"], dtype=np.float64)) @ coefs[j]
    if ti.size < 30:
        return None
    hi = ti >= np.percentile(ti, 70.0)
    lo = ti <= np.percentile(ti, 30.0)
    if int(hi.sum()) < 10 or int(lo.sum()) < 10:
        return None
    e_sig = float(np.median(tj[hi]) / max(1e-9, np.median(ti[hi])) - 1.0)
    e_bg = float(np.median(tj[lo]) / max(1e-9, np.median(ti[lo])) - 1.0)
    return e_sig * 100.0, e_bg * 100.0


# --------------------------------------------------------------------------- #
# 读写 FITS
# --------------------------------------------------------------------------- #
def read_meta(path):
    """只读 FITS 头，拿尺寸和滤镜名（**不读像素**）。"""
    try:
        from astropy.io import fits
    except ImportError:
        return None, "本机没有 astropy"
    try:
        with fits.open(path, memmap=False) as hdul:
            hdr = hdul[0].header.copy()
    except Exception as e:                          # noqa: BLE001
        return None, "读 FITS 头失败：%s" % e
    n1 = int(hdr.get("NAXIS1") or 0)
    n2 = int(hdr.get("NAXIS2") or 0)
    if n1 <= 0 or n2 <= 0:
        return None, "头里没有图像尺寸"
    return (hdr, (n2, n1)), ""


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

    description = ("一次把整批帧的背景与星云亮度对齐到参考帧：自动找全部重叠、"
                   "全局联立求每帧的增益与亮度补偿面。就地覆盖原素材")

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
        每通道单独跑一遍联立，顺带把色偏也拉平。默认合并 —— 颜色是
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

    # ---------------------------------------------------------------- #
    # 主流程
    # ---------------------------------------------------------------- #
    def process(self, ctx):
        """一次处理全部帧：找遍所有重叠 → 全局联立 → 逐帧写回。

        流程分五段，每段都能在日志里看到结果：

        1. **读一遍每帧**：拿尺寸、滤镜名、背景/噪声，留一张降采样小图
           （所有帧用同一个步长，否则相位相关的尺度不一致）；
        2. **两两找重叠**：378 次粗探（降采样相位相关）→ 过筛的才读全尺寸
           精化到亚像素 → 重采样到公共块网格 → 算块图相关，低于门槛的丢掉；
        3. **第一步联立**：只用同滤镜的边，解出每帧的增益；
        4. **第二步联立**：增益固定，解每帧的二次补偿面；
        5. **逐帧写回 + 验收**：算完再用同一条边复核残余，把每帧的
           星云差 / 背景差写进日志 —— 用户要能自己看到达没达标。

        没有 `to_siril_command()` = 不需要外部软件，引擎走本地分支。每帧过程
        写进 `ctx.extra["log"]`，引擎会逐行推到节点日志。
        """
        np = _np()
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
        nf = len(frames)
        name_of = [os.path.basename(str(p)) for p in frames]
        # 逐帧进度（v0.9.51）：本节点的算法是**全局联立**，不是顺序逐帧，
        # 所以一行的进度含义是"这一帧整体做到哪了"——
        #   读进内存 0.40 → 写回落地 1.00。
        # 中间那段（找重叠 / 块中值 / 联立）是全体一起算的，不属于任何一帧，
        # 交给**阶段行**（`report(0, 0, …)`）报 —— 以前这段完全静默，28 帧在
        # 40% 一停就是一分多钟，看起来像卡死（用户报「进度报40%卡住了」）。
        report = getattr(ctx, "step", None) or (lambda *a, **k: None)
        per_ch = self.per_channel(ctx)
        scale_sig = self.scale_signal(ctx)

        # ---------------- 1) 每帧基础信息 -------------------------------- #
        shapes, flts, small, meta_err = [], [], [], {}
        wcs_tab = [None] * nf
        for i, p in enumerate(frames):
            report(i + 1, nf, name_of[i], 0.05, "run")
            arr, hdr, _rest, err = read_fits(p)
            if arr is None:
                meta_err[i] = err
                shapes.append(None)
                flts.append("")
                small.append(None)
                report(i + 1, nf, name_of[i], 1.0, "skip")
                continue
            lum = lum_of(arr)
            shapes.append((int(lum.shape[0]), int(lum.shape[1])))
            flts.append(str(hdr.get("FILTER", "")).strip().upper())
            wcs_tab[i] = frame_wcs(hdr)
            small.append(lum.astype(np.float32))
            del arr, lum
            report(i + 1, nf, name_of[i], 0.40)

        ok_idx = [i for i in range(nf) if shapes[i] is not None]
        if len(ok_idx) < 2:
            ctx.extra["note"] = "能读的帧不足 2 帧"
            logs.append("能读的帧不足 2 帧，未处理")
            ctx.extra["output_path"] = frames[0]
            return frames[0]

        # 有没有星点解析出来的真实坐标，决定这一帧能不能参与匹配：没有坐标
        # 就只能靠猜位移，猜到的东西没法验证真假（实测两条毫不相干的天光
        # 也能凑出 0.5 的相关），所以宁可不碰、点名让用户先去解算。
        no_wcs = [i for i in ok_idx if wcs_tab[i] is None]
        wcs_idx = [i for i in ok_idx if wcs_tab[i] is not None]
        if no_wcs:
            logs.append("跳过 %d 帧（头里没有星点解析坐标，判断不了与邻帧是否重叠，"
                        "请先做星点解析）：%s"
                        % (len(no_wcs),
                           "、".join(name_of[i] for i in no_wcs[:8])
                           + ("…" if len(no_wcs) > 8 else "")))
        if len(wcs_idx) < 2:
            ctx.extra["note"] = "有坐标的帧不足 2 帧"
            logs.append("有星点解析坐标的帧不足 2 帧，未处理")
            ctx.extra["output_path"] = frames[0]
            return frames[0]

        # 统一降采样步长：所有帧必须落在同一个像素尺度上
        gstep = 1
        for i in ok_idx:
            gstep = max(gstep, int(max(shapes[i]) // COARSE_TARGET))
        gstep = max(1, gstep)
        for i in ok_idx:
            small[i] = small[i][::gstep, ::gstep]
        logs.append("共 %d 帧；每帧两两比对 %d 对（降采样 1/%d 找重叠）"
                    % (nf, nf * (nf - 1) // 2, gstep))
        logs.append("参考帧：第 %d 帧 %s（原样保留，一个字节都不动）"
                    % (ri + 1, name_of[ri]))

        # ---------------- 2) 两两找重叠 -------------------------------- #
        # 全尺寸二维图的缓存。key = (帧下标, 通道)，通道 None = 亮度。
        # 只在真正用得上时读盘（粗筛通过才读），命中靠"同一帧连着用"。
        cache = {}
        order = []

        def get_plane(i, chan=None):
            key = (i, chan)
            if key in cache:
                return cache[key]
            arr, _h, _r, _e = read_fits(frames[i])
            if arr is None:
                return None
            if chan is None:
                v = lum_of(arr)
            else:
                views, _ax = channel_views(arr)
                v = np.asarray(views[chan] if chan < len(views) else lum_of(arr),
                               dtype=np.float32)
            del arr
            cache[key] = v
            order.append(key)
            while len(order) > LUM_CACHE:
                old = order.pop(0)
                cache.pop(old, None)
            return v

        def lum_provider(i):
            return get_plane(i, None)

        def chan_provider(c):
            return lambda i: get_plane(i, c)

        stats_bg = [0.0] * nf
        stats_sig = [1.0] * nf
        for i in ok_idx:
            # 小图上的统计与全尺寸等价（中位数对抽样不敏感），省一次读盘
            bg, sig, _m = frame_stats(small[i])
            stats_bg[i], stats_sig[i] = bg, sig

        geoms = []
        n_ok = max(1, len(wcs_idx))
        for pos, ai in enumerate(wcs_idx):
            # 阶段行：按坐标两两求重叠区。只做投影换算，不读像素，所以很快。
            report(0, 0, "找重叠 %d/%d" % (pos + 1, n_ok),
                   0.45 + 0.10 * (float(pos) / float(n_ok)), "run")
            for bi in wcs_idx:
                if bi <= ai:
                    continue
                got = wcs_overlap(wcs_tab[ai], wcs_tab[bi],
                                  shapes[ai], shapes[bi])
                if got is None:
                    continue
                box, xmap, ymap = got
                geoms.append(dict(i=ai, j=bi, box=box, xmap=xmap, ymap=ymap))
        logs.append("按坐标找到 %d 对重叠（重叠区两条边都不短于 %d 像素）"
                    % (len(geoms), MIN_OVERLAP_PX))

        # ---------------- 3) 块中值 → 算每条边的质量 --------------------- #
        def blocks_for(i, j, geo, provider):
            """把第 j 帧按真实坐标重采样到第 i 帧的块网格上，返回块中值与坐标。

            `geo` 是 `wcs_overlap()` 的产物：`box` 在 i 的画幅里，`xmap/ymap`
            给出这个矩形里每个像素在 j 的画幅里的浮点位置（带旋转与尺度差）。
            """
            y0, y1, x0, x1 = geo["box"]
            ia = provider(i)
            ib = provider(j)
            if ia is None or ib is None:
                return None
            sa = ia[y0:y1, x0:x1]
            sb, sok = warp_by_map(ib, geo["xmap"], geo["ymap"])
            ma = block_median(sa)
            mb = block_median(sb)
            mv = block_all(sok)
            if ma is None or mb is None or mv is None:
                return None
            hh = min(ma.shape[0], mb.shape[0], mv.shape[0])
            ww = min(ma.shape[1], mb.shape[1], mv.shape[1])
            ma, mb, mv = ma[:hh, :ww], mb[:hh, :ww], mv[:hh, :ww]
            good = mv & np.isfinite(ma) & np.isfinite(mb)
            if int(good.sum()) < 30:
                return None
            ry, rx = np.mgrid[0:hh, 0:ww]
            cy = (y0 + ry * BLOCK_K + (BLOCK_K - 1) * 0.5).astype(np.float64)
            cx = (x0 + rx * BLOCK_K + (BLOCK_K - 1) * 0.5).astype(np.float64)
            pi = np.stack(
                [2.0 * cx / max(1.0, shapes[i][1] - 1.0) - 1.0,
                 2.0 * cy / max(1.0, shapes[i][0] - 1.0) - 1.0], axis=-1)
            # pj 必须走映射图，不能用"pi 减一个常数"：有旋转/尺度差时，块
            # 中心在对方画幅里的位置不是等距平移，用减常数算出来的坐标会把
            # 天空面模型的节点对错位置。
            xm, ym = geo["xmap"], geo["ymap"]
            oy = np.clip(ry * BLOCK_K + (BLOCK_K - 1) // 2, 0, ym.shape[0] - 1)
            ox = np.clip(rx * BLOCK_K + (BLOCK_K - 1) // 2, 0, xm.shape[1] - 1)
            pjx = np.asarray(xm[oy, ox], np.float64)
            pjy = np.asarray(ym[oy, ox], np.float64)
            pj = np.stack(
                [2.0 * pjx / max(1.0, shapes[j][1] - 1.0) - 1.0,
                 2.0 * pjy / max(1.0, shapes[j][0] - 1.0) - 1.0], axis=-1)
            st = struct_corr(np.where(good, ma, np.nan),
                             np.where(good, mb, np.nan))
            return dict(med_i=ma[good], med_j=mb[good],
                        pi=pi[good], pj=pj[good], struct=st)

        def corr_of(ma, mb):
            """块图相关系数：只看结构像不像，不管整体亮度差。

            ⚠️ 裁剪门槛必须**两边各按各的分布**定。以前用一个共同阈值
            `percentile(min(ma,mb), 99.5)` 去卡：两帧背景差几百 ADU 时，
            暗的那帧把门槛定低，亮的那帧几乎一个块都留不下 —— 实测
            g23↔g26 是真重叠（星点相关 0.95），块图相关却算成 0.000，
            边被直接丢掉。只有背景电平本来就接近的帧才碰巧成立。
            """
            va = np.asarray(ma, np.float64)
            vb = np.asarray(mb, np.float64)
            keep = ((va <= float(np.percentile(va, 99.5)))
                    & (vb <= float(np.percentile(vb, 99.5))))
            va, vb = va[keep], vb[keep]
            if va.size < 50 or float(np.std(va)) < 1e-9 or float(np.std(vb)) < 1e-9:
                return 0.0
            return float(np.corrcoef(va, vb)[0, 1])

        edges = []
        dropped = []
        n_geo = max(1, len(geoms))
        for gi, g in enumerate(geoms):
            # 阶段行：每条候选边都要读两帧全尺寸图算块中值，0.60 → 0.70
            report(0, 0, "算重叠质量 %d/%d" % (gi + 1, n_geo),
                   0.60 + 0.10 * (float(gi) / float(n_geo)), "run")
            got = blocks_for(g["i"], g["j"], g, lum_provider)
            if got is None:
                dropped.append((g["i"], g["j"], "有效块太少"))
                continue
            c = corr_of(got["med_i"], got["med_j"])
            st = got["struct"]
            if st < EDGE_MIN_STRUCT:
                dropped.append((g["i"], g["j"],
                                "结构相关只有 %.2f" % st))
                continue
            got.update(i=g["i"], j=g["j"], geo=g, corr=c, struct=st,
                       same=(flts[g["i"]] == flts[g["j"]]))
            edges.append(got)
        if dropped:
            logs.append("丢掉 %d 对可疑重叠：%s"
                        % (len(dropped), "；".join(
                            "%s↔%s（%s）" % (name_of[a][:14], name_of[b][:14],
                                            why)
                            for a, b, why in dropped[:10])
                           + ("…" if len(dropped) > 10 else "")))
        if not edges:
            logs.append("没有找到任何可靠的重叠区，只能按背景电平对齐")

        n_same = sum(1 for e in edges if e["same"])
        logs.append("可靠重叠 %d 条（同滤镜 %d 条，跨滤镜 %d 条），"
                    "结构相关最低 %.2f"
                    % (len(edges), n_same, len(edges) - n_same,
                       min([e.get("struct", 0.0) for e in edges] or [0.0])))

        # ---------------- 4) 按通道联立 ---------------------------------- #
        # 几何（位移、重叠框）已经在第 2 段算好，这里只重算"块中值"这一层
        # 辐射量 —— 换一套二维图（亮度 / 某个通道）就能再解一遍。
        def reload_edges(provider, bg, sig):
            sub = []
            for e in edges:
                got = blocks_for(e["i"], e["j"], e["geo"], provider)
                if got is None:
                    continue
                got.update(i=e["i"], j=e["j"], same=e["same"], corr=e["corr"])
                sub.append(got)
            return sub

        def build_skys(small_provider, bg, sig):
            """每帧"自己那片天空"：全帧暗块的归一化坐标与块中值。

            ★ 这是整件事的绝对锚。只用重叠区的话，重叠往往只占画面一角，
            整帧的电平和斜率全靠模型外推 —— 实测 g13 的背景从 1037 被推到
            558（差 47%），重叠区残差却还是 0.00%。加上这一组之后，每帧
            的天空都被要求"修成平的、等于参考电平"，电平不再靠猜。
            """
            out = []
            for i in range(nf):
                v = small_provider(i) if shapes[i] is not None else None
                if v is None:
                    out.append(None)
                    continue
                ma = block_median(np.asarray(v, np.float32))
                if ma is None or ma.size < 64:
                    out.append(None)
                    continue
                hh, ww = ma.shape
                ry, rx = np.mgrid[0:hh, 0:ww]
                cy = (ry * BLOCK_K + (BLOCK_K - 1) * 0.5) * float(gstep)
                cx = (rx * BLOCK_K + (BLOCK_K - 1) * 0.5) * float(gstep)
                pos = np.stack(
                    [2.0 * cx / max(1.0, shapes[i][1] - 1.0) - 1.0,
                     2.0 * cy / max(1.0, shapes[i][0] - 1.0) - 1.0],
                    axis=-1)[np.isfinite(ma)]
                val = ma[np.isfinite(ma)].astype(np.float64)
                # 只取天空：亮于 背景 + 0.5σ 的块是星云/星点
                keep = val <= float(bg[i]) + 0.5 * float(sig[i])
                pos, val = pos[keep], val[keep]
                if val.size < 64:
                    out.append(None)
                    continue
                if val.size > 20000:            # 抽样封顶，够拟合二次面
                    st = int(np.ceil(val.size / 20000.0))
                    pos, val = pos[::st], val[::st]
                out.append({"pos": pos, "val": val})
            return out

        def solve_for(provider, bg, sig, small_provider, frac=0.82):
            """在给定的一套二维图上解一套系数。返回 (gains, coefs, 边清单)。

            `frac` = 这一趟开跑前先报给阶段行的进度（分通道时要跑三趟）。
            """
            report(0, 0, "配对重叠区", frac, "run")
            sub = reload_edges(provider, bg, sig)
            report(0, 0, "拟合天空面", min(0.99, frac + 0.03), "run")
            skys = build_skys(small_provider, bg, sig)
            # 没有重叠的帧：增益由"无重叠时"那个参数定死，不参与拟合，
            # 补偿面仍然按它自己的天空拟合出来（把倾斜也一起修掉）
            fix = {}
            for i in range(nf):
                if shapes[i] is None or i == ri or i in linked:
                    continue
                b = float(bg[i])
                if scale_sig and b > 1e-6:
                    g = float(bg[ri]) / b
                    fix[i] = g if GAIN_MIN <= g <= GAIN_MAX else 1.0
                else:
                    fix[i] = 1.0
            if not sub and not any(skys):
                return ([1.0] * nf,
                        np.zeros((nf, SURFACE_TERMS), np.float64), [])
            # 增益先验固定取 1：同一台机、同一晚上、同样的单张曝光，
            # 传递效率本来就该是 1。粗估器（solve_gains）在平滑天空上会
            # 给出 0.25~0.6 这种没依据的数，拿它当先验等于把错误坐实。
            # 这一段是整轮最慢的：几百个未知数一次联立，中途没法切细，
            # 只能在进去之前把进度推到 0.86 让界面知道"还在算"
            report(0, 0, "联立求解（%d 条边 / %d 帧）" % (len(sub), nf),
                   min(0.99, frac + 0.06), "run")
            g, c = solve_all(nf, sub, ri, [1.0] * nf, bg, sig, shapes, skys,
                             fix)
            for i in range(nf):
                if not (GAIN_MIN <= g[i] <= GAIN_MAX):
                    logs.append("  第 %d 帧解出的增益 %.3f 超出合理区间，"
                                "改用 1.0 只对齐背景" % (i + 1, g[i]))
                    g[i] = 1.0
            return g, c, sub

        # 谁参与了重叠（写日志用）
        linked = set()
        for e in edges:
            linked.add(e["i"])
            linked.add(e["j"])
        linked.add(ri)

        if not per_ch:
            # 合并算一次：三通道共用一套系数（白平衡原样保留）
            g1, c1, used_edges = solve_for(lum_provider, stats_bg, stats_sig,
                                           lambda i: small[i], frac=0.72)
            gains_all, coefs_all = [g1], [c1]
        else:
            # 分通道各自：每通道单独一趟（几何复用，不重找重叠）
            gains_all, coefs_all, used_edges = [], [], []
            chan_bg, chan_sig = [], []
            for c in range(3):
                prov = chan_provider(c)
                bgs, sigs = [], []
                for i in range(nf):
                    plane = prov(i) if shapes[i] is not None else None
                    if plane is None:
                        bgs.append(stats_bg[i])
                        sigs.append(stats_sig[i])
                    else:
                        b, s, _m = frame_stats(plane)
                        bgs.append(b)
                        sigs.append(s)
                chan_bg.append(bgs)
                chan_sig.append(sigs)
                def small_chan(ii, _c=c):
                    pl = get_plane(ii, _c)
                    return None if pl is None else pl[::gstep, ::gstep]

                g, cc, se = solve_for(prov, bgs, sigs, small_chan,
                                      frac=0.72 + 0.05 * c)
                gains_all.append(g)
                coefs_all.append(cc)
                if not used_edges:
                    used_edges = se
                cache.clear()
                order.clear()
            logs.append("分通道各自求解：R/G/B 各一套系数")

        # ---------------- 5) 无重叠的帧（系数已在第 4 段一并解出） -------- #
        if any(i not in linked and shapes[i] is not None for i in range(nf)):
            logs.append("有 %d 帧找不到任何重叠，只按背景电平对齐（星云不动）"
                        % sum(1 for i in range(nf)
                              if i not in linked and shapes[i] is not None))

        # ---------------- 6) 逐帧写回 ----------------------------------- #
        report(0, 0, "逐帧写回 0/%d" % nf, 0.90, "run")
        done, skipped, clipped_all = 0, [], 0
        bg_checks = []          # (帧下标, 与参考帧天空电平的偏差 %)
        # 背景电平一律按 sky_level 口径（暗块中值中位数），和求解、验收同一把尺
        level_bg = sky_level(small[ri], stats_bg[ri], stats_sig[ri])
        if level_bg is None:
            level_bg = float(stats_bg[ri])
        for i in range(nf):
            # 阶段行跟着走（帧行自己也会逐帧跳到 100%，两处一起看进度）
            report(0, 0, "逐帧写回 %d/%d" % (i, nf),
                   0.90 + 0.10 * (float(i) / float(max(1, nf))), "run")
            if i == ri:
                report(i + 1, nf, name_of[i], 1.0, "ok")     # 参考帧本身不动
                continue
            if shapes[i] is None:
                skipped.append("%s（%s）" % (name_of[i], meta_err.get(i, "读不了")))
                report(i + 1, nf, name_of[i], 1.0, "skip")
                continue
            report(i + 1, nf, name_of[i], 0.70, "run")
            arr, hdr, rest, err = read_fits(frames[i])
            if arr is None:
                skipped.append("%s（%s）" % (name_of[i], err))
                report(i + 1, nf, name_of[i], 1.0, "skip")
                continue
            _bl = lum_of(arr)[::gstep, ::gstep]
            before_bg = sky_level(_bl, stats_bg[i], stats_sig[i])
            if before_bg is None:
                before_bg = float(stats_bg[i])
            del _bl
            new_arr, clipped = apply_model(arr, gains_all, coefs_all, i)
            ok, werr = write_fits(frames[i], new_arr, hdr, rest)
            if not ok:
                skipped.append("%s（%s）" % (name_of[i], werr))
                report(i + 1, nf, name_of[i], 1.0, "fail")
                continue
            done += 1
            report(i + 1, nf, name_of[i], 1.0, "ok")
            clipped_all += clipped
            _al = lum_of(new_arr)[::gstep, ::gstep]
            _ab, _as, _am = frame_stats(_al)
            after_bg = sky_level(_al, _ab, _as)
            if after_bg is None:
                after_bg = _ab
            del _al
            g_show = float(np.asarray(gains_all[0])[i])
            how = "有重叠，全局联立" if i in linked else "没有重叠，只对齐背景"
            extra = ""
            if clipped:
                extra = "  夹掉 %.2f%%" % (100.0 * clipped / max(1, arr.size))
            dev = 100.0 * (after_bg / max(1e-9, level_bg) - 1.0)
            bg_checks.append((i, dev))
            logs.append("第 %d 帧 %s   天空 %.1f → %.1f（偏差 %+.2f%%）   "
                        "增益 %.3f   %s%s"
                        % (i + 1, name_of[i], before_bg, after_bg, dev,
                           g_show, how, extra))
            del arr, new_arr
            cache.clear()
            order.clear()

        # ---------------- 7) 验收：用同一条边复核 ------------------------ #
        if bg_checks:
            worst_i, worst_dev = max(bg_checks, key=lambda t: abs(t[1]))
            logs.append("—— 背景电平复核：%d 帧的天空都对齐到参考帧 %.1f，最大偏差 "
                        "%.2f%%（%s）%s"
                        % (len(bg_checks), level_bg, abs(worst_dev),
                           name_of[worst_i],
                           "达标" if abs(worst_dev) <= 1.0 else "超了"))
        if used_edges:
            logs.append("—— 逐条重叠复核（差 ≤1% 算达标）——")
            n_ok = n_bad = 0
            worst = 0.0
            for e in used_edges:
                got = edge_residual(e, gains_all[0], coefs_all[0])
                if got is None:
                    continue
                e_sig, e_bg = got
                # 跨滤镜的星云亮度本来就不该一样（LP 挡了红光以外的东西），
                # 只有背景区能要求一致
                if e["same"]:
                    ok = abs(e_sig) <= 1.0 and abs(e_bg) <= 1.0
                else:
                    ok = abs(e_bg) <= 1.0
                if ok:
                    n_ok += 1
                else:
                    n_bad += 1
                worst = max(worst, abs(e_sig) if e["same"] else abs(e_bg))
                tag = "同滤镜" if e["same"] else "跨滤镜(只对背景)"
                logs.append("  %s ↔ %s  %s  星云 %+.2f%%  背景 %+.2f%%  "
                            "结构相关 %.2f  %s"
                            % (name_of[e["i"]], name_of[e["j"]], tag,
                               e_sig, e_bg, e.get("struct", 0.0),
                               "达标" if ok else "超了"))
            logs.append("复核结果：达标 %d 条，超出 %d 条，最大偏差 %.2f%%"
                        % (n_ok, n_bad, worst))

        # ---------------- 收尾 ------------------------------------------ #
        unlinked = [i for i in range(nf) if i not in linked and shapes[i] is not None]
        if unlinked:
            logs.append("下列 %d 帧和任何一帧都没有共同天区，只对齐了背景电平，"
                        "星云亮度无法校验：%s"
                        % (len(unlinked),
                           "、".join(name_of[i] for i in unlinked[:8])
                           + ("…" if len(unlinked) > 8 else "")))

        if done == 0:
            ctx.extra["output_path"] = frames[0]
            ctx.extra["note"] = "没有可处理的帧（%d 帧被跳过）" % len(skipped)
            if skipped:
                logs.append("被跳过：%s" % "；".join(skipped[:5]))
            return frames[0]

        note = "%d 帧已对齐到参考帧（参考帧原样保留），%d 条重叠" % (done, len(edges))
        if unlinked:
            note += "；%d 帧无重叠只对背景" % len(unlinked)
        if skipped:
            note += "；%d 帧跳过" % len(skipped)
            logs.append("被跳过：%s" % "；".join(skipped[:5]))
        if clipped_all:
            logs.append("合计被位深上限夹掉 %d 个像素（占比 %.3f%%）"
                        % (clipped_all, 100.0 * clipped_all /
                           max(1, sum(shapes[i][0] * shapes[i][1]
                                      for i in range(nf) if shapes[i]))))
        ctx.extra["note"] = note
        ctx.extra["output_path"] = frames[0]
        return frames[0]
