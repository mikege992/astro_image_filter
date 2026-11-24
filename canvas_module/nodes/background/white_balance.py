# -*- coding: utf-8 -*-
"""白平衡 —— 按天光电平把三个通道拉平，消掉整幅图的偏色。

为什么这步不能省
----------------
彩色深空图里，**三个通道的"空"不是同一个亮度**。天光（光害、月光、气辉）
本身有色温，相机滤镜的透射率三通道也不同，叠加完三通道背景电平常常差
20~30%。而这个差异在拉伸时会被**成倍放大**：

    每通道按自己的动态范围独立拉伸 → 电平最低的那个通道被压得最狠
    → 星系/星云自身的颜色被连同背景一起压掉
    → 外盘发橄榄绿、星点发黄，怎么调饱和度都救不回来

M31 实测：三通道背景 R 0.0520 / G 0.0483 / B 0.0625（差 29%）。
不中和直接拉伸，外盘 B/R 只有 0.57（橄榄绿）；中和后 0.77，才是正常的偏蓝。

所以顺序是死的：**白平衡必须在拉伸之前，而且拉伸要三通道关联（linked）**。
反过来说，拉伸之后再白平衡没用 —— 那时三个通道已经被各自的曲线扭过，
同一个增益不再等于同一个亮度。

为什么用"块中值的中位数"而不是全图中位
--------------------------------------
全图中位会被主体骗：M31 占满画面，中心亮核把全图中位往上抬，三个通道
被抬高的幅度又不一样（核的颜色不同），算出来的"背景"其实是"星云+背景"。
把图切成 40×40 块、每块先取中值、再取这些块中值的中位数，星云只污染它
所在的那几块，中位数仍然是天空。

增益怎么限幅
------------
窄带图（Ha/OIII）常常只有一个通道有信号，另两个接近 0，增益会算到 10 以上，
乘上去整幅图炸掉。所以增益钳在 0.5~2.0 之间 —— 正常彩色图实测最大 1.12，
这个区间足够；超出说明数据本身不适合做白平衡，钳住比炸掉好。

数据口径
--------
按 0~1 读，产物写 32 位浮点 FITS（0~1）。**在线性数据上做**（拉伸前）。
单通道输入原样透传（没有可平衡的东西）。
强度为 0 时输出与原图**逐像素严格相等**（自检里查这条）。
"""

import os

import numpy as np

from ...graphics.port_item import GENERIC
from ...widgets.param_widgets import ParamSpec
from ..base import BaseNode
from ..base_node import CAT_BG
from ..stretch.stretch_io import (product_path, read_normalized,
                                  split_channels, write_f32)
from .background_extract import grid_median

# 采样块数。40×40 在 2160×3840 上约每块 54×96 像素，星云污染不到多数。
NB_DEFAULT = 40
NB_MIN, NB_MAX = 8, 80

# 增益限幅。正常彩色图实测 0.87~1.12；2.0 已经是很极端的偏色。
GAIN_LO, GAIN_HI = 0.5, 2.0


# --------------------------------------------------------------------------- #
# 算法
# --------------------------------------------------------------------------- #
def channel_levels(chans, nb=NB_DEFAULT):
    """每个通道的天光电平：块中值 → 中位数。返回 (3,) float64。"""
    lv = []
    for c in chans:
        g = grid_median(np.asarray(c, np.float32), nb)
        lv.append(float(np.nanmedian(g)))
    return np.asarray(lv, np.float64)


def balance_gains(levels, strength=1.0):
    """各通道增益 = 平均电平 / 本通道电平，再按强度做几何插值。

    几何插值（`g ** strength`）而不是线性混合：增益是**乘性**的，
    strength=0 时应该严格等于 1（不改变任何像素），线性插值做不到这一点。
    """
    lv = np.asarray(levels, np.float64)
    if lv.size != 3 or not np.all(np.isfinite(lv)) or float(lv.min()) <= 0:
        return None
    gain = float(np.mean(lv)) / lv
    gain = np.clip(gain, GAIN_LO, GAIN_HI)
    return gain ** float(np.clip(strength, 0.0, 1.0))


def apply_balance(rgb, gains):
    """逐通道乘增益。rgb 为 (3,H,W)。"""
    a = np.asarray(rgb, np.float32)
    if a.shape[0] != 3:
        raise ValueError("白平衡要三通道，收到 %d 通道" % a.shape[0])
    return np.clip(a * np.asarray(gains, np.float32)[:, None, None], 0.0, 1.0)


def balance_color(chans, strength=1.0, nb=NB_DEFAULT):
    """三通道图一步到位。返回 (成品, 电平, 增益)。"""
    if len(chans) != 3:
        raise ValueError("白平衡要三通道")
    lv = channel_levels(chans, nb)
    gain = balance_gains(lv, strength)
    if gain is None:
        raise ValueError("通道电平无效（有通道全黑）")
    return apply_balance(np.stack(chans, axis=0), gain), lv, gain


# --------------------------------------------------------------------------- #
# 节点
# --------------------------------------------------------------------------- #
class WhiteBalanceNode(BaseNode):
    """白平衡：一张彩色图进，一张拉平色偏的图出。"""

    node_type = "background/white_balance"
    title = "白平衡"
    category = CAT_BG

    inputs = [
        ("素材", GENERIC, False, True),
    ]
    outputs = [
        ("成品", GENERIC),
    ]

    params = [
        ParamSpec("强度", "slider", default=1.0, minimum=0.0, maximum=1.0,
                  decimals=2),
        ParamSpec("采样密度", "int", default=NB_DEFAULT,
                  minimum=NB_MIN, maximum=NB_MAX),
    ]

    description = ("按天光电平把三通道拉平，消掉整幅图发绿发紫。必须放在"
                   "拉伸之前；拉伸本身要选「三通道关联」")
    needs_siril = False

    # ---------------------------------------------------------------- #
    def process(self, ctx):
        src = ctx.first_input()
        if not src or not os.path.exists(src):
            ctx.extra["note"] = "没有输入素材"
            return None

        arr, _header, how = read_normalized(src)
        if arr is None:
            ctx.extra["note"] = how
            return None

        strength = float(ctx.p("强度", 1.0) or 0.0)
        try:
            nb = int(round(float(ctx.p("采样密度", NB_DEFAULT) or NB_DEFAULT)))
        except (TypeError, ValueError):
            nb = NB_DEFAULT
        nb = max(NB_MIN, min(NB_MAX, nb))

        ctx.step(1, 2, "量天光电平", 0.15)
        chans = split_channels(arr)
        if chans is None:
            ctx.step(2, 2, "写成品", 0.8)
            path = product_path(ctx, "white_balance")
            ok, err = write_f32(path, np.asarray(arr, np.float32),
                                "white_balance passthrough single-channel")
            if not ok:
                ctx.extra["note"] = err
                return None
            ctx.set_outputs([path])
            ctx.extra["note"] = "%s · 单通道，原样透传" % how
            return path

        try:
            out, lv, gain = balance_color(chans, strength, nb)
        except ValueError as e:
            ctx.extra["note"] = str(e)
            return None

        ctx.step(2, 2, "写成品", 0.8)
        path = product_path(ctx, "white_balance")
        ok, err = write_f32(
            path, out, "white_balance strength=%g nb=%d gain=%.4f/%.4f/%.4f"
            % (strength, nb, gain[0], gain[1], gain[2]))
        if not ok:
            ctx.extra["note"] = err
            return None

        ctx.set_outputs([path])
        ctx.extra["note"] = (
            "%s · 强度 %g · 电平 R%.4f G%.4f B%.4f · 增益 R×%.3f G×%.3f B×%.3f"
            % (how, strength, lv[0], lv[1], lv[2], gain[0], gain[1], gain[2]))
        return path

    # ---------------------------------------------------------------- #
    def validate(self):
        defaults = self.default_params()
        for spec in self.params:
            if spec.ptype not in ("slider", "int", "float"):
                continue
            val = defaults.get(spec.name, spec.default)
            try:
                val = float(val)
            except (TypeError, ValueError):
                return "%s 应该是数字，现在是 %r" % (spec.name, val)
            if not (spec.minimum <= val <= spec.maximum):
                return "%s 默认值 %.3g 超出 %.3g~%.3g" % (
                    spec.name, val, spec.minimum, spec.maximum)
        return None
