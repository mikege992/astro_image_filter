# -*- coding: utf-8 -*-
"""预览图像 —— 把上游产物读进来、自动拉伸、直接显示在节点上。

它解决什么问题
--------------
画布上其它节点的缩略图区一直是空的（只有演示模式会填图），跑完一条链
根本看不到结果长什么样，得去文件夹里找成品、再用别的软件打开。
这个节点就是"摆在画布上的看图窗口"。

与其它文件的关系
----------------
- 节点实现在本文件；**拉伸与显示不在这里**：
  本节点只把上游文件读成数组、抽稀到长边 `PREVIEW_LONG_SIDE`，
  塞进 `ctx.extra["preview"]`，由引擎用 `node_preview` 信号交回界面，
  界面（`graphics/node_item.py::_render_preview`）按三个滑杆现算 8bit 图。
  为什么这么分：滑杆一动就要立刻能看到变化，而重读一次 3840×2160 的 FITS
  要几百毫秒、重跑上游更慢；把"抽稀后的小数组"留在界面手里，
  调参时只做一次拉伸（十几万像素，几十毫秒）。
- 拉伸算法复用 `widgets/image_preview.py::stretch_with`（同一份引擎口径
  `astro_stack.stretch_to_8bit`，参数取成品 PNG 那一组），黑白/彩色由数组维数
  自动判断，不需要选。

黑白还是彩色
------------
不用用户选：读出来的数组是 2 维就是黑白，3 维（≥3 通道）就是彩色。
灰度图强行按彩色显示只会多出三条相同的通道，没有任何好处。

直通输出
--------
右边留一个输出口，把上游路径原样传下去 —— 这样"接上看一眼 → 接着往下保存"
不用从上游再拉一条线。
"""

import math
import os

import numpy as np

from ...graphics.port_item import GENERIC
from ...widgets.image_preview import stack_png_params
from ...widgets.param_widgets import ParamSpec
from ..base import BaseNode
from ..base_node import CAT_IO

# 抽稀目标：长边像素数。
#
# 为什么是 900 而不是原图尺寸：预览格最宽 900（`node_item.MAX_NODE_W`），
# 900 长边刚好够 1:1 显示；再大只是白占内存、拖滑杆时白算。
# 为什么不是 400：节点拖宽到 900 时 400 的图会被放大得发糊，看不清星点。
PREVIEW_LONG_SIDE = 900

# 三个拉伸参数的默认值 —— **与堆栈成品 PNG 完全同一口径**（v0.9.50）。
#
# 唯一真出处是 `astro_stack.DEFAULTS` 的 `png_*`，经
# `widgets/image_preview.stack_png_params()` 取（引擎取不到时它自己有兜底）。
# 不再在这里抄一遍数字：抄一遍就是两个出处，主程序调参之后这边不会跟着动。
_D = stack_png_params()
DEF_SIGMA, DEF_HI, DEF_GAMMA = _D["lo_sigma"], _D["hi_pct"], _D["asinh"]


def downsample_long(arr, long_side=PREVIEW_LONG_SIDE):
    """等间隔抽稀，让长边不超过 `long_side`（只为提速，不做抗锯齿）。

    用抽稀（`[::k, ::k]`）而不是面积平均：预览的用途是"看结构对不对"，
    平均会把细小的星点抹平，反而更看不清。星点发胖/丢失这种问题要靠
    1:1 看原图，不是靠预览。
    """
    a = np.asarray(arr)
    if a.ndim < 2 or a.size == 0:
        return a
    h, w = a.shape[0], a.shape[1]
    long_side = max(64, int(long_side))
    k = int(math.ceil(max(h, w) / float(long_side)))
    if k < 2:
        return a
    return np.ascontiguousarray(a[::k, ::k])


class PreviewImageNode(BaseNode):
    """预览上游产物的节点（一进一出，输出是原样直通）。"""

    node_type = "io/preview_image"
    title = "预览图像"
    category = CAT_IO

    # 什么类型都收：既可能是单通道（提取节点出的 Ha/OIII），
    # 也可能是彩色（合成节点出的 RGB）。标成单一类型会误导，
    # 而端口类型只影响圆点颜色、并不拦连线 —— 那就别摆一个会误导人的颜色。
    inputs = [("图像", GENERIC, False, True)]
    outputs = [("图像", GENERIC)]

    params = [
        # 三个滑杆就是 `astro_stack.stretch_to_8bit(hwc, lo_pct, hi_pct, asinh_k,
        # lo_mode, lo_sigma)` 里的三个数，口径与**成品 PNG** 一致（v0.9.50）：
        #   「黑点 σ」 → lo_sigma（黑点＝背景中位 − σ×稳健σ，再受 10% 信号跨度封顶）
        #   「高光裁剪」→ hi_pct
        #   「拉伸强度」→ asinh 强度
        # ★ 上限必须盖住成品的 asinh 13：原来封在 8，换口径后默认值会被滑块夹回 8。
        ParamSpec("黑点 σ", "slider", default=DEF_SIGMA, minimum=0.0,
                  maximum=6.0, step=0.1, decimals=2),
        ParamSpec("高光裁剪", "slider", default=DEF_HI, minimum=90.0,
                  maximum=100.0, step=0.1, decimals=2),
        ParamSpec("拉伸强度", "slider", default=DEF_GAMMA, minimum=0.3,
                  maximum=30.0, step=0.1, decimals=2),
    ]

    # 内容本身是图 → 常规 220 宽看不清，默认 420、右下角可拖到 900
    node_w = 420.0
    resizable = True

    description = ("把上游产物读进来、自动拉伸后直接显示在节点上；"
                   "单通道显示黑白、三通道显示彩色，拉伸参数可调")

    # ---------------------------------------------------------------- #
    def process(self, ctx):
        """读上游 → 抽稀 → 交给界面显示；本身不改动像素，原样直通。"""
        src = ctx.input_at(0) or ctx.first_input()
        if not src:
            ctx.extra["note"] = "还没接上游产物，没有可预览的图"
            return None
        if not os.path.isfile(src):
            ctx.extra["note"] = "上游产物不存在：%s" % os.path.basename(src)
            return None

        # 复用画布自己的读图口径（`thumbnail_cache.read_source_array`）：
        # FITS 走 astropy、其它交给 Qt，读不到返回 None —— 不在这里另写一份。
        from ...data.thumbnail_cache import read_source_array
        arr = read_source_array(src)
        if arr is None:
            ctx.extra["note"] = "读不到图像数据（不是图像 / 缺 astropy / 文件损坏）"
            return None

        small = downsample_long(arr, PREVIEW_LONG_SIDE)
        if small.ndim < 2 or small.shape[0] < 2 or small.shape[1] < 2:
            ctx.extra["note"] = "图像太小，没法预览（%s）" % (arr.shape,)
            return None

        # 交给界面的就是这份"原始数值的小数组"——拉伸在界面按滑杆现算
        ctx.extra["preview"] = small

        # 直通：下游拿到的仍是上游那个文件，本节点不产生新文件
        ctx.extra["no_output_file"] = True
        ctx.extra["output_path"] = src
        ctx.set_outputs([src])

        h, w = int(arr.shape[0]), int(arr.shape[1])
        color = (small.ndim == 3 and small.shape[2] >= 3)
        info = "%d×%d · %s · 抽稀到 %d×%d" % (
            w, h, "彩色" if color else "黑白", int(small.shape[1]),
            int(small.shape[0]))
        if max(h, w) <= PREVIEW_LONG_SIDE:
            info = "%d×%d · %s · 原始尺寸" % (w, h, "彩色" if color else "黑白")
        ctx.extra["note"] = info
        # 也留一份到 `result`：界面上的"解析结果"只读行会显示它，
        # 用户不用展开日志就能知道这张图多大、是黑白还是彩色。
        ctx.extra["result"] = info
        return src
