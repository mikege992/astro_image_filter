# -*- coding: utf-8 -*-
"""星点回贴 —— 把单独拉伸过的星点层贴回无星图。

为什么要有这一步
----------------
「星点分离」把图拆成两张之后，两张各自按最合适的方式拉伸：

    * 无星图 —— 狠拉暗部，星云/星系的结构才出来；
    * 星点图 —— 轻拉，星点才不炸、颜色才不糊。

拉完必须合回去，否则拿到的还是两张半成品。**但"合回去"不等于"加回去"**：
两张图已经不在同一个非线性域里了，直接相加会把星点压得死板、把背景抬灰。

三种混合方式（都是图像合成里的标准公式）
----------------------------------------
记底图为 `b`、星点层为 `s`（都已归一 0~1）：

    加法      out = b + s
              物理上就是光子叠加，最"正确"；代价是**在已经拉伸过的数据上**
              极易过曝：星点中心一片死白，星点边缘出现硬台阶，而且亮星的
              色相被裁掉。只有线性域数据才推荐这么干。

    滤色      out = b + s − b·s
              这是 W3C《Compositing and Blending Level 1》里 `screen` 的定义
              （等价于 `1 − (1−b)(1−s)`）。可以理解成"在 1 处饱和的加法"：
              b 越亮，s 加上去的有效量越小 —— 亮星中心不会堆到死白，
              暗处的星点又能完整加上。**深空合成星点层的默认选择。**

    最大值    out = max(b, s)
              同一份 W3C 文档里的 `lighten`。底图**一个像素都不动**，星点层
              只负责"补上没有的东西"。适合星点层已经单独调得很好、只想放回去
              的场合；代价是星点边缘没有过渡，两张图亮度不匹配时能看出接缝。

★ 默认用滤色。实测（M31 线性数据，两张都按"底图狠拉 / 星点轻拉"拉过）：
顶到 1.0 死白的像素 加法 **0.014%**、滤色 **0.000%**、最大值 **0.000%**。
差距在线性域里看不出来（那点星点加起来到不了 1），一旦底图被拉亮就显形。

为什么要有"星点去底"这个旋钮
----------------------------
**对本程序「星点分离」出的星点层，它其实不动东西**：那张图是 `原图 − 无星图`
逐像素减出来的，星点外面严格是 0（实测中位 0.000e+00、MADσ 0.000e+00，
被扣掉的电平 3e-12）。

它真正防的是**外来的星点层**：外部软件（StarNet / SXT 之类）出的星点图、
或者单独拍的一条星点通道，背景往往不是 0，而是一层浅浅的灰（背景偏置）。
这层灰原样贴回去，等于给整幅图加了个常数 —— 背景被抬高、发灰发脏，而且
底图刚降过噪，这层灰在狠拉之后**比原来更显眼**。

所以先扣掉一层底：**门槛 = 中位 + k×MADσ**（k 默认 3），低于门槛的归零。

★ 注意 `k=0` 不等于"不扣"：门槛退化成**中位本身**，那层平的灰底照样被切掉，
只是中位以上的噪声和星点翼全部保留。也就是说这个旋钮调的是"在灰底之上再多
切几个 σ 的噪声"，不是"扣不扣灰底"。这么定是因为平的灰底从来没有用
（它对任何一张图都是常数），而噪声该切多少是本机数据自己说了算。

数据口径
--------
两个输入都按 0~1 读，产物写 32 位浮点 FITS（0~1）。彩色图逐通道独立处理
—— 星点去底必须逐通道做，三通道不能减同一个数（会偏色）。
单通道输入也行（产物保持 2 维）；一边彩色一边单通道时，单通道那侧自动铺到三通道。
"""

import os

import numpy as np

from ...graphics.port_item import GENERIC
from ...widgets.param_widgets import ParamSpec
from ..base import BaseNode
from ..base_node import CAT_STAR
from ..enhance.wavelet_sharpen import mad_sigma
from ..stretch.stretch_io import product_path, read_normalized, write_f32

# 混合方式（显示文案即参数值）。顺序决定下拉里的排列。
BLEND_MODES = ("滤色", "加法", "最大值")


# --------------------------------------------------------------------------- #
# 纯函数核心（便于单测：不碰磁盘、不碰 Qt）
# --------------------------------------------------------------------------- #
def as_stack(arr):
    """统一成 `(C, H, W)` 的 float32；单通道是 C=1。

    认 `(C,H,W)` 与 `(H,W,C)` 两种排布（与 `stretch_io.split_channels` 同一判据）：
    最后两维都比"疑似通道数"大才当通道维。这里**不限定 3 通道** —— 回贴只是
    逐通道的混合运算，几通道都成立，2 通道或 4 通道也照做。
    """
    a = np.asarray(arr, dtype=np.float32)
    if a.ndim == 2:
        return a[None, ...]
    if a.ndim != 3:
        raise ValueError("只认 2 维或 3 维图像，收到 %d 维" % a.ndim)
    if a.shape[-1] in (3, 4) and a.shape[-1] < a.shape[0] and a.shape[-1] < a.shape[1]:
        return np.moveaxis(a, -1, 0)                    # (H, W, C)
    return a                                            # (C, H, W)


def star_floor(plane, k_sigma=3.0):
    """星点层的"噪声底"电平 = 中位 + k×MADσ。

    用中位而不是均值：星点本身会把均值抬起来（星点图里绝大多数像素是 0~微小
    正噪声，少数像素是亮的，分布极偏），均值会被拉高到把暗星也一起切掉。
    MADσ 则是抗离群的标准做法，一颗亮星都不会影响它。
    """
    p = np.asarray(plane, dtype=np.float32)
    med = float(np.median(p))
    return med + max(float(k_sigma), 0.0) * max(float(mad_sigma(p)), 1e-12)


def clean_stars(plane, k_sigma=3.0, strength=1.0):
    """扣掉噪声底（负值归零）再乘强度。"""
    p = np.asarray(plane, dtype=np.float32)
    out = np.maximum(p - np.float32(star_floor(p, k_sigma)), 0.0)
    return out * np.float32(max(float(strength), 0.0))


def blend_plane(base, stars, mode="滤色"):
    """单通道混合。见模块文档里的三公式。"""
    b = np.asarray(base, dtype=np.float32)
    s = np.asarray(stars, dtype=np.float32)
    if mode == "加法":
        return b + s
    if mode == "最大值":
        return np.maximum(b, s)
    return b + s - b * s                     # 滤色 / screen


def reblend(base, stars, mode="滤色", strength=1.0, k_sigma=3.0):
    """核心：返回 `(合成图, 星点层实际贡献的像素占比)`。

    Args:
        base: 底图（无星图），`(C,H,W)` 或 `(H,W)`。
        stars: 星点层，形状与 `base` 一致，或单通道（自动铺到 C 通道）。
        mode: `BLEND_MODES` 里的一种。
        strength: 星点强度倍数。
        k_sigma: 星点去底的门槛（σ 倍数）。
    """
    b = as_stack(base)
    s = as_stack(stars)
    if b.shape[1:] != s.shape[1:]:
        raise ValueError("底图 %s 与星点层 %s 画幅不一致"
                         % (b.shape[1:], s.shape[1:]))
    if s.shape[0] == 1 and b.shape[0] > 1:
        s = np.repeat(s, b.shape[0], axis=0)
    elif b.shape[0] == 1 and s.shape[0] > 1:
        b = np.repeat(b, s.shape[0], axis=0)
    elif b.shape[0] != s.shape[0]:
        raise ValueError("底图 %d 通道、星点层 %d 通道，对不上"
                         % (b.shape[0], s.shape[0]))

    out = np.empty_like(b)
    touched = 0
    for c in range(b.shape[0]):
        cl = clean_stars(s[c], k_sigma, strength)
        out[c] = blend_plane(b[c], cl, mode)
        touched += int(np.count_nonzero(cl > 1e-4))
    cover = float(touched) / float(max(1, b.shape[1] * b.shape[2] * b.shape[0]))
    out = np.clip(out, 0.0, 1.0)
    # 输入是 2 维就还回 2 维：单通道图不该因为走了一趟混合就多出一个长度 1 的轴
    # （下游读 3 维会当成「三个一模一样的通道」的彩色图）。
    if np.ndim(base) == 2 and out.shape[0] == 1:
        return out[0], cover
    return out, cover


class StarReblendNode(BaseNode):
    """星点回贴：第 1 口底图 + 第 2 口星点层 → 一张合成图。"""

    node_type = "star/reblend"
    title = "星点回贴"
    category = CAT_STAR

    inputs = [
        ("底图（无星）", GENERIC, False, True),
        ("星点层", GENERIC, False, True),
    ]
    outputs = [
        ("合成图", GENERIC),
    ]

    params = [
        ParamSpec("混合方式", "combo", default="滤色", choices=list(BLEND_MODES)),
        ParamSpec("星点强度", "slider", default=1.0, minimum=0.0, maximum=3.0,
                  decimals=2, suffix=" ×"),
        ParamSpec("星点去底", "slider", default=3.0, minimum=0.0, maximum=10.0,
                  decimals=1, suffix=" σ"),
    ]

    description = ("把星点层贴回无星图。第 1 口接无星图、第 2 口接星点层。"
                   "「滤色」不会过曝，是推荐值；星点太淡加大「星点强度」，"
                   "贴回去背景发脏加大「星点去底」")
    needs_siril = False

    # ---------------------------------------------------------------- #
    def process(self, ctx):
        p_base = ctx.input_at(0)
        p_star = ctx.input_at(1)
        if not p_base or not os.path.exists(p_base):
            ctx.extra["note"] = "第 1 口（底图）没接图"
            return None
        if not p_star or not os.path.exists(p_star):
            ctx.extra["note"] = "第 2 口（星点层）没接图"
            return None

        arr_b, _hb, how_b = read_normalized(p_base)
        if arr_b is None:
            ctx.extra["note"] = "底图：%s" % how_b
            return None
        arr_s, _hs, how_s = read_normalized(p_star)
        if arr_s is None:
            ctx.extra["note"] = "星点层：%s" % how_s
            return None

        mode = str(ctx.p("混合方式", "滤色") or "滤色")
        if mode not in BLEND_MODES:
            mode = "滤色"
        strength = float(ctx.p("星点强度", 1.0) or 0.0)
        k_sigma = float(ctx.p("星点去底", 3.0) or 0.0)

        ctx.step(1, 2, "混合", 0.35)
        try:
            merged, cover = reblend(arr_b, arr_s, mode, strength, k_sigma)
        except ValueError as e:
            ctx.extra["note"] = str(e)
            return None

        ctx.step(2, 2, "写成品", 0.8)
        path = product_path(ctx, "reblend")
        ok, err = write_f32(path, merged,
                            "star_reblend mode=%s k=%.2f floor=%g sigma"
                            % ("screen" if mode == "滤色" else
                               ("add" if mode == "加法" else "max"),
                               strength, k_sigma))
        if not ok:
            ctx.extra["note"] = err
            return None

        ctx.set_outputs([path])
        ctx.extra["note"] = ("%s · %s 强度 %.2f · 去底 %gσ · 星点覆盖 %.2f%% · "
                             "%d×%d" % (mode, how_b, strength, k_sigma,
                                        100.0 * cover,
                                        merged.shape[-1], merged.shape[-2]))
        return path

    # ---------------------------------------------------------------- #
    def validate(self):
        """参数自检：默认值落在范围内；混合方式必须是认得的那个。"""
        defaults = self.default_params()
        for spec in self.params:
            if spec.ptype == "combo":
                val = defaults.get(spec.name, spec.default)
                if val not in BLEND_MODES:
                    return "混合方式 %r 不认识，只能是 %s" % (
                        val, " / ".join(BLEND_MODES))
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
