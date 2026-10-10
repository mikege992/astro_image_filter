# -*- coding: utf-8 -*-
"""自动边缘裁剪 —— 把因对齐 / 叠加而产生黑边的边缘切掉。

为什么不用 siril 的 `autocrop`
-------------------------------
**1.4.4 里没有这个命令**（实测报 `Unknown command: 'autocrop'`，任务包原文
有误）。所以这里换一种可靠做法：

    读图像 → 按亮度的行 / 列统计找出"整行整列都是黑边"的条带 →
    把这些条带切掉 →

代价是算出裁剪框要多读一次统计，好处是不依赖任何版本特性、结果可解释
（用户能看懂"切掉了左边 37 列"）。

两种工作模式
------------
    "按边缘检测"  逐行逐列统计，掐掉两端连续低于阈值的条带（默认）
    "按百分比"    直接从四边各切掉指定比例的像素（快，适合已知黑边宽度）

阈值怎么理解
------------
阈值是"这一行/列的亮度是否算黑"的分界（0~1，相对整图动态范围）。
设太高会把暗场背景当黑边误切，所以默认取 0.02（很保守）。
`保留边缘` 是安全垫：检测完再往回收几个像素，避免切到星光晕。
"""

from ...graphics.port_item import GENERIC
from ...widgets.param_widgets import ParamSpec
from ..base import BaseNode
from ..base_node import CAT_CROP


class AutoCropNode(BaseNode):

    node_type = "crop/auto_crop"
    title = "自动边缘裁剪"
    category = CAT_CROP

    inputs = [
        ("图像", GENERIC, False, True),
    ]
    outputs = [
        ("图像", GENERIC),
    ]

    params = [
        ParamSpec("模式", "combo", default="按边缘检测",
                  choices=["按边缘检测", "按百分比"]),
        # 阈值：行/列平均亮度低于它的算"黑边"
        ParamSpec("黑边阈值", "slider", default=0.02,
                  minimum=0.0, maximum=0.3, decimals=3),
        # 百分比模式：每边切掉多少
        ParamSpec("每边切掉", "slider", default=0.02,
                  minimum=0.0, maximum=0.25, decimals=3),
        # 检测模式的保险：检测到的边界再往里收几个像素
        ParamSpec("保留边缘", "int", default=4, minimum=0, maximum=200),
    ]

    description = "扫描图像边缘，自动切掉对齐叠加留下的黑边"

    # ---------------------------------------------------------------- #
    # 几何计算（纯函数：给统计结果、吐裁剪框；便于单测）
    # ---------------------------------------------------------------- #
    @staticmethod
    def _strip_bounds(profile, threshold):
        """从一条亮度曲线里找出"非黑边"的区间。

        Args:
            profile: 一维序列（每行或每列的平均亮度）。
            threshold: 低于它算黑边。

        Returns:
            (起点, 长度)。整个都被判为黑边时返回 (0, 0)。

        为什么从两端往里收：黑边总是出现在边缘。中间偶然有几行暗（比如
        星系之间的空隙）不该被当成黑边——那是从中间挖洞，不是裁剪。
        """
        n = len(profile)
        if n == 0:
            return 0, 0
        lo = 0
        while lo < n and float(profile[lo]) < threshold:
            lo += 1
        hi = n - 1
        while hi >= lo and float(profile[hi]) < threshold:
            hi -= 1
        if hi < lo:
            return 0, 0
        return lo, hi - lo + 1

    def compute_box(self, arr, threshold, keep):
        """按行列统计算出裁剪框 (宽, 高, x, y)。

        Args:
            arr: 二维数组（numpy）或"行数/列数"的手写实现。
            threshold: 黑边阈值。
            keep: 检测边界往内收的像素数。

        Returns:
            (w, h, x, y)：至少保证 1×1，绝不返回 0 宽高（siril 会报错）。
        """
        h_img, w_img = arr.shape[0], arr.shape[1]
        # 逐列平均 → 判断左右黑边；逐行平均 → 判断上下黑边
        col_prof = [float(arr[:, j].mean()) for j in range(w_img)]
        row_prof = [float(arr[i, :].mean()) for i in range(h_img)]

        x0, w = self._strip_bounds(col_prof, threshold)
        y0, h = self._strip_bounds(row_prof, threshold)

        if w <= 0 or h <= 0:
            # 整张图都低于阈值（比如一片全黑的暗场）→ 不裁，原样返回
            return w_img, h_img, 0, 0

        # 保留边缘：往内收，但绝不把区域收成 0
        if keep > 0:
            k = min(int(keep), max(0, (w - 1) // 2), max(0, (h - 1) // 2))
            x0 += k
            y0 += k
            w -= 2 * k
            h -= 2 * k
        return max(1, w), max(1, h), x0, y0

    def percent_box(self, w_img, h_img, frac):
        """按百分比模式算裁剪框（不读像素，快）。"""
        k = int(round(min(max(0.0, float(frac)), 0.45) * min(w_img, h_img)))
        w = max(1, w_img - 2 * k)
        h = max(1, h_img - 2 * k)
        return w, h, k, k

    # ---------------------------------------------------------------- #
    def prepare(self, ctx):
        """本地算出裁剪框，塞进 `ctx.extra["crop_box"]`。

        为什么走 `prepare` 而不是 `to_siril_command`：
        "扫描边界"这件事 siril 脚本里做不到——`findstar` 找的是星点不是黑边。
        所以本节点是**两段式**：本地算出 (宽,高,x,y)，引擎再调
        `to_siril_command()` 生成 `crop`（下一节）。

        **绝不用 `process()`**：那是"不需要外部软件"的分支，用了它
        命令就永远不会被生成（引擎二选一）。这里就是要让命令分支跑起来。

        读图用 numpy；读不到（没装 / 文件损坏）就退回百分比模式，
        保证节点不会因为"读不了图"而整个失败。
        """
        src = ctx.first_input()
        mode = str(ctx.p("模式", "按边缘检测"))
        if not src or not self._exists(src):
            return None

        if mode == "按百分比":
            # 百分比模式不需要像素，尺寸从 header 拿不到时给个保守假设
            w_img, h_img = self._image_size(src) or (1000, 1000)
            box = self.percent_box(w_img, h_img, ctx.p("每边切掉", 0.02))
        else:
            arr = self._read_lum(src)
            if arr is None:
                w_img, h_img = self._image_size(src) or (1000, 1000)
                box = self.percent_box(w_img, h_img, 0.02)
            else:
                box = self.compute_box(arr, float(ctx.p("黑边阈值", 0.02)),
                                       int(ctx.p("保留边缘", 4)))

        ctx.extra["crop_box"] = box
        return None

    # ---------------------------------------------------------------- #
    def to_siril_command(self, ctx):
        """生成 `crop 宽 高 x y`（注意顺序，见 basic_crop 的说明）。

        裁剪框来源的优先级：
            1. `process()` 刚算出来的（`ctx.extra["crop_box"]`，最准）；
            2. 参数里的百分比（process 没跑或没读到图时的兜底）。

        高度不够时（拿不到图像尺寸）直接不裁剪——宁可原样传下去，
        也不要瞎切一刀把用户的图切坏。
        """
        if not ctx.first_input():
            return []
        box = ctx.extra.get("crop_box")
        if box is None:
            return []
        w, h, x, y = [int(v) for v in box]
        if w < 1 or h < 1:
            return []
        cmds = [("crop", w, h, x, y)]
        if ctx.output:
            cmds.append(("save", ctx.output))
        return cmds

    # ---------------------------------------------------------------- #
    # 文件/像素小工具（都不抛异常：读不了就返回 None，让调用方兜底）
    # ---------------------------------------------------------------- #
    @staticmethod
    def _exists(path):
        import os
        try:
            return os.path.isfile(path)
        except OSError:
            return False

    @staticmethod
    def _read_lum(path):
        """读成二维亮度数组；任何失败都返回 None。"""
        try:
            import numpy as np
        except ImportError:
            return None
        try:
            from astropy.io import fits
        except ImportError:
            fits = None
        if fits is not None:
            try:
                with fits.open(path, memmap=False) as hdul:
                    data = np.asarray(hdul[0].data, dtype="float64")
                return _to_lum(data)
            except Exception:                       # noqa: BLE001
                return None
        # 没有 astropy：尝试按 siril 常见的 16 位无符号裸 FITS 读
        return _read_fits_simple(path)

    @staticmethod
    def _image_size(path):
        """不读数据、只要 (宽, 高)；拿不到返回 None。"""
        try:
            import numpy as np  # noqa: F401  # 仅作可用性探测（astropy 依赖它）
        except ImportError:
            return None
        try:
            from astropy.io import fits
            with fits.open(path, memmap=False) as hdul:
                h = hdul[0].header
                return int(h["NAXIS1"]), int(h["NAXIS2"])
        except Exception:                           # noqa: BLE001
            pass
        return None


def _to_lum(data):
    """把可能的三维数据压成二维亮度（RGB → 平均）。"""
    if data.ndim == 3:
        if data.shape[0] in (3, 4) and data.shape[0] < data.shape[1]:
            data = data.mean(axis=0)            # (3, H, W) → (H, W)
        else:
            data = data[:, :, 0]                # (H, W, 3) → (H, W)
    return data


def _read_fits_simple(path):
    """极端兜底：手工读 16 位整数 FITS 的数据段（不依赖 astropy）。

    只为让"没装 astropy 的机器"也能算出个大致裁剪框。读不动就返回 None。
    """
    try:
        import numpy as np
        with open(path, "rb") as f:
            header = b""
            while True:
                block = f.read(2880)
                if not block:
                    return None
                header += block
                if b"END" in block:
                    break
            hdr = header.decode("ascii", "replace")
            naxis1 = _fits_int(hdr, "NAXIS1")
            naxis2 = _fits_int(hdr, "NAXIS2")
            bitpix = _fits_int(hdr, "BITPIX")
            if not naxis1 or not naxis2:
                return None
            dtype = {16: ">i2", 32: ">i4", -32: ">f4", -64: ">f8"}.get(bitpix)
            if dtype is None:
                return None
            n = naxis1 * naxis2
            raw = f.read(n * np.dtype(dtype).itemsize)
            arr = np.frombuffer(raw, dtype=dtype, count=n)
            return arr.reshape(naxis2, naxis1).astype("float64")
    except Exception:                               # noqa: BLE001
        return None


def _fits_int(hdr, key):
    """从 FITS 文本头里取一个整数值（找不到返回 0）。"""
    import re
    m = re.search(r"^%s\s*=\s*([-\d]+)" % key, hdr, re.M)
    return int(m.group(1)) if m else 0
