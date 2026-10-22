# -*- coding: utf-8 -*-
"""尺寸调整与对齐 —— 改分辨率、按画幅对齐。

siril 命令（**1.4.4 实测**）
-----------------------------
    resample 0.5            ← 按**比例**缩放，0.5 = 缩到一半（16×16 → 8×8）
    resample 200 200        ← ❌ 实测报 `invalid arguments`：**不能直接给目标尺寸**

实测结论：1.4.4 的 `resample` 只接受一个"比例"参数。所以要「缩到指定像素」
必须先知道原图尺寸、算成比例，这是本节点做的主要工作。

对齐为什么用 `crop` 而不是 `resample`
-------------------------------------
"对齐"在后期里的常见含义是：把两张尺寸不同的图对齐到同一画幅。
siril 里做这件事最稳的方式是**按共同的小画幅裁剪**（`crop x y 宽 高`），
而不是把小的拉伸成大的（会引入插值假像，天文图上尤其明显）。
所以本节点提供两种意图：

    缩放到比例       → resample 因子
    对齐到统一画幅   → crop 到给定宽高（居中）

两种都在同一节点里，用「模式」参数切换——因为它们都属于"改尺寸"，
分成两个节点会让工具箱变长而收益很小。
"""

import os

from ...graphics.port_item import GENERIC
from ...widgets.param_widgets import ParamSpec
from ..base import BaseNode
from ..base_node import CAT_CROP
from .auto_crop import AutoCropNode, _to_lum        # 复用读图小工具


class ResizeAlignNode(BaseNode):

    node_type = "crop/resize_align"
    title = "尺寸调整与对齐"
    category = CAT_CROP

    inputs = [
        ("图像", GENERIC, False, True),
    ]
    outputs = [
        ("图像", GENERIC),
    ]

    params = [
        ParamSpec("模式", "combo", default="缩放到比例",
                  choices=["缩放到比例", "缩放到像素", "对齐到画幅"]),
        ParamSpec("比例", "slider", default=1.0, minimum=0.05, maximum=4.0,
                  decimals=2),
        ParamSpec("目标宽度", "int", default=1920, minimum=1, maximum=100000),
        ParamSpec("目标高度", "int", default=1080, minimum=1, maximum=100000),
        ParamSpec("居中裁剪", "check", default=True),
    ]

    description = "按比例 / 像素缩放图像，或把图像居中裁剪对齐到统一画幅"

    # ---------------------------------------------------------------- #
    @staticmethod
    def ratio_for_target(src_w, src_h, dst_w, dst_h):
        """把"目标像素"换算成 siril 能吃的比例。

        用**两轴里更小的那个比例**：保证缩放后两轴都不超过目标尺寸
        （等比缩放不能同时满足两个精确值，多出来的部分由后续裁剪处理）。
        原尺寸拿不到时返回 None —— 宁可不动，也不要猜一个比例把图缩放坏。
        """
        if not src_w or not src_h or not dst_w or not dst_h:
            return None
        return min(float(dst_w) / float(src_w), float(dst_h) / float(src_h))

    def plan(self, ctx):
        """算出这一步要做的操作。

        Returns:
            ("resample", 比例)  或  ("crop", (宽, 高, x, y))  或  None（什么都不做）
        """
        mode = str(ctx.p("模式", "缩放到比例"))
        size = self._image_size(ctx.first_input())

        if mode == "缩放到比例":
            r = float(ctx.p("比例", 1.0) or 1.0)
            r = max(0.01, min(10.0, r))
            return None if abs(r - 1.0) < 1e-6 else ("resample", r)

        dst_w = max(1, int(round(float(ctx.p("目标宽度", 1920) or 1920))))
        dst_h = max(1, int(round(float(ctx.p("目标高度", 1080) or 1080))))

        if mode == "缩放到像素":
            # 没有原尺寸就不动（siril 只吃比例，猜不了）
            if not size:
                return None
            st, sw = size
            # 目标已经等于原尺寸 → 不用动
            if (st, sw) == (dst_w, dst_h):
                return None
            r = self.ratio_for_target(st, sw, dst_w, dst_h)
            if r is None:
                return None
            # 比例恰好是 1（目标比原图大，等比不能放大）→ 交给裁剪对齐
            if abs(r - 1.0) < 1e-6:
                return self._align_box(size, dst_w, dst_h, ctx)
            return ("resample", r)

        # 对齐到画幅
        if not size:
            return None
        return self._align_box(size, dst_w, dst_h, ctx)

    @staticmethod
    def _align_box(size, dst_w, dst_h, ctx):
        """算"居中裁剪到目标画幅"的矩形；目标比原图大则原样不动。"""
        src_w, src_h = size[0], size[1]
        if dst_w > src_w or dst_h > src_h:
            return None                     # 不能凭空放大
        if dst_w == src_w and dst_h == src_h:
            return None
        center = bool(ctx.p("居中裁剪", True))
        x = max(0, (src_w - dst_w) // 2) if center else 0
        y = max(0, (src_h - dst_h) // 2) if center else 0
        return ("crop", (dst_w, dst_h, x, y))

    # ---------------------------------------------------------------- #
    def prepare(self, ctx):
        """把计划存进 `ctx.extra`，供 `to_siril_command()` 使用。

        走 `prepare` 而不是 `process`：本节点主要产物是**命令**
        （`resample` / `crop`），本地这一趟只是"先把尺寸读出来算个比例"。
        用 `process` 会让引擎以为这个节点不需要 siril，命令就不生成了。
        """
        plan = self.plan(ctx)
        if plan is not None:
            ctx.extra["resize_plan"] = plan
        return None

    def to_siril_command(self, ctx):
        if not ctx.first_input():
            return []
        plan = ctx.extra.get("resize_plan") or self.plan(ctx)
        if plan is None:
            return []
        kind, arg = plan
        if kind == "resample":
            cmds = [("resample", round(float(arg), 6))]
        else:
            w, h, x, y = arg
            # ⚠️ 顺序是 **x y 宽 高**（1.4.4 实测，见 basic_crop 文首记录）
            cmds = [("crop", int(x), int(y), int(w), int(h))]
        if ctx.output:
            cmds.append(("save", ctx.output))
        return cmds

    # ---------------------------------------------------------------- #
    @staticmethod
    def _image_size(path):
        """取 (宽, 高)。优先 astropy，退到手写 FITS 头解析。"""
        if not path or not os.path.isfile(path):
            return None
        try:
            from astropy.io import fits
            with fits.open(path, memmap=False) as hdul:
                h = hdul[0].header
                return int(h["NAXIS1"]), int(h["NAXIS2"])
        except Exception:                           # noqa: BLE001
            pass
        from .auto_crop import _fits_int, _read_fits_simple
        try:
            with open(path, "rb") as f:
                head = f.read(2880 * 4)
            txt = head.decode("ascii", "replace")
            w = _fits_int(txt, "NAXIS1")
            h = _fits_int(txt, "NAXIS2")
            if w and h:
                return w, h
        except OSError:
            pass
        arr = _read_fits_simple(path)
        if arr is not None and getattr(arr, "ndim", 0) == 2:
            return int(arr.shape[1]), int(arr.shape[0])
        return None


# 保持 AutoCropNode 的导入在 lint 眼里是"用了的"（复用其小工具）
_ = (AutoCropNode, _to_lum)
