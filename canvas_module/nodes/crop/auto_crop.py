# -*- coding: utf-8 -*-
"""自动边缘裁剪 —— 把对齐 / 叠加 / 马赛克拼接留下的边缘黑边切掉。

为什么不用 siril 的 `autocrop`
-------------------------------
**1.4.4 里没有这个命令**（实测报 `Unknown command: 'autocrop'`，任务包原文
有误）。所以本地先算出裁剪框，再让 siril 执行 `crop x y 宽 高`。

v0.9.34 做了什么（前一版为什么"没有作用"）
------------------------------------------
前一版有三个硬伤，任何一个都足以让节点看起来像没跑：

1. **阈值口径错的**。参数写着"0~1 相对动态范围"，默认 0.02，但代码直接拿
   它与**原始 ADU** 比较。实测一张 Seestar 子帧是 927~65535、背景中位 1201
   —— `0.02` 这个数永远不成立，于是"一行黑边都检测不到"，最后只剩
   `保留边缘` 那 4 个像素被切掉，肉眼看等于没动。
2. **判据只认"整行整列全黑"**。马赛克 / 对齐留下的黑边是**斜的、阶梯状的**
   （左下右下两个三角），每一列只有一部分行是黑的，列均值永远不低，
   逐列平均这一套从结构上就抓不到。
3. **参数给用户去算阈值**。四个参数（模式 / 黑边阈值 / 每边切掉 / 保留边缘）
   摊在一屏，还互相有前提，用户没法判断该填什么。

现在的做法：**逐像素判黑 → 积分图 + 贪心收边**。判黑阈值由程序按背景自己算，
用户一个数都不用填；然后从四条边往里收，每步砍掉"黑得最厉害"的那一边，
直到框里剩下的黑边占比低于容忍度。斜角、阶梯、直边一律通吃。

两种裁切方式
------------
    "自动检测"  程序自己找黑边（默认，参数只剩"力度"和"多切一点"）
    "按百分比"  四边各切掉指定比例（当你知道黑边宽度时很快）

阈值是怎么定的（不用用户操心，但代码要可解释）
----------------------------------------------
    med  = 整图中位数（天空背景占画面绝大多数，它就是背景电平）
    sigma= 1.4826 × MAD（稳健噪声，不受星点影响）
    thr  = max(med × 0.10, med − 12 × sigma)

取两者中**更严格**的那个：只要不比背景暗 12 倍噪声、也不低于背景 10%，
就算"有信号"。这样普通暗星云不会被误判成黑边，而真正的黑边（通常是 0
或接近偏置电平）离背景差几十上百个 sigma，一抓一个准。
"""

from ...graphics.port_item import GENERIC
from ...widgets.param_widgets import ParamSpec
from ..base import BaseNode
from ..base_node import CAT_CROP

# 判黑时"背景往下几个噪声"算黑边。12 是权衡：暗星云常比背景暗 5~8 sigma，
# 黑边比背景暗几十上百 sigma，12 这条线两边都够安全。
BLACK_SIGMA = 12.0
# 判黑时"低于背景中位数的百分之几"算黑边。设 10%：给"完全没有偏置电平、
# 黑边就是 0"的图兜底，同时不会把正常暗区吃掉。
BLACK_FRAC = 0.10
# 单步收边的厚度（占当前边长百分比）。1% 一步 → 最坏 100 步砍完一边，
# 既不会一次砍过头，也不至于迭代几千次。
STEP_FRAC = 0.01
# 收边最多走多少步（防死循环；正常图远用不到）。
MAX_STEPS = 400
# 无论怎么收，宽高都不小于原图的这个比例 —— 否则一张全黑图会被收成 1×1。
MIN_KEEP = 0.30
# 两档"力度"对应的"框内允许残留黑边占比"。
# 标准 0.5%：绝大多数情况下已经看不出黑边，且不会为了抠掉零星几个像素
# 而把有效画面切掉一大块；彻底 0.05%：一点黑角都不留，代价是斜边图可能
# 被迫收掉更多有效区域。
TOL_STANDARD = 0.005
TOL_STRICT = 0.0005


def noise_of(arr):
    """用 MAD 估稳健噪声（1.4826 × 中位绝对偏差）。"""
    import numpy as np

    a = np.asarray(arr)
    med = float(np.median(a))
    mad = float(np.median(np.abs(a - med)))
    return med, 1.4826 * mad


def detect_box(lum, tol=TOL_STANDARD, extra=0):
    """在亮度图上找"黑边尽量少"的矩形。

    Args:
        lum: 二维亮度数组（任意量级，阈值由程序按背景自算）。
        tol: 框内允许残留的黑边占比。
        extra: 框定完之后四边再往内多收几个像素（保住星芒光晕）。

    Returns:
        `(w, h, x, y, info)`；`info` 是给用户看的一句诊断（含四边各切多少），
        判定不了（空图 / 全黑 / 无法算背景）时返回 `None`。

    为什么要"贪心收边"而不是"逐行逐列找连续黑条"：
    黑边常常是斜的（马赛克拼接、旋转对齐），没有任何一整行/一整列全黑，
    但**每条边的第一小段**一定黑得最多。每步砍掉最黑的那一边，就等于
    "从黑得最厉害的地方开始削"，最后自然收敛到干净矩形。
    """
    import numpy as np

    a = np.asarray(lum, dtype=np.float32)
    if a.ndim != 2 or a.size == 0 or min(a.shape) < 4:
        return None
    h, w = int(a.shape[0]), int(a.shape[1])

    med, sigma = noise_of(a)
    if not np.isfinite(med) or med <= 0:
        # 整张图没有正的背景电平（全黑 / 全 NaN）→ 无从判断，不裁
        return None
    thr = max(med * BLACK_FRAC, med - BLACK_SIGMA * sigma)

    bad = a <= thr                 # True = 判为黑边
    total = h * w
    bad_ratio = float(bad.sum()) / total
    if bad_ratio <= tol:
        return w, h, 0, 0, ("没检测到黑边（判为黑边的像素只占 %.2f%%）"
                            % (bad_ratio * 100.0))

    # 积分图：任意矩形内的黑边像素数 O(1) 查询。
    # 不做积分图的话每收一步都要重算一遍 8M 像素，几百步下来要好几秒。
    ii = np.cumsum(np.cumsum(bad, axis=0, dtype=np.int32), axis=1, dtype=np.int32)

    def bad_in(y0, x0, y1, x1):
        """[y0,y1) × [x0,x1) 内的黑边像素数。"""
        s = int(ii[y1 - 1, x1 - 1])
        if y0 > 0:
            s -= int(ii[y0 - 1, x1 - 1])
        if x0 > 0:
            s -= int(ii[y1 - 1, x0 - 1])
        if y0 > 0 and x0 > 0:
            s += int(ii[y0 - 1, x0 - 1])
        return s

    y0, x0, y1, x1 = 0, 0, h, w
    min_h = max(4, int(h * MIN_KEEP))
    min_w = max(4, int(w * MIN_KEEP))

    for _ in range(MAX_STEPS):
        area = (y1 - y0) * (x1 - x0)
        if area <= 0 or bad_in(y0, x0, y1, x1) <= tol * area:
            break

        bw = max(1, int((x1 - x0) * STEP_FRAC))
        bh = max(1, int((y1 - y0) * STEP_FRAC))

        # 四条边各算"这一小段里黑边占多少"，挑最黑的那条收。
        # 挑"黑边占比最高"而不是"亮度最低"：占比高说明这一条几乎没内容，
        # 砍它损失最小 —— 底部两角全黑时，第一步就该收底部而不是左右。
        cands = []
        if (y1 - y0) - bh >= min_h:
            cands.append((bad_in(y0, x0, y0 + bh, x1) / float(bh * (x1 - x0)), 0))
            cands.append((bad_in(y1 - bh, x0, y1, x1) / float(bh * (x1 - x0)), 1))
        if (x1 - x0) - bw >= min_w:
            cands.append((bad_in(y0, x0, y1, x0 + bw) / float(bw * (y1 - y0)), 2))
            cands.append((bad_in(y0, x1 - bw, y1, x1) / float(bw * (y1 - y0)), 3))
        if not cands:
            break
        cands.sort(reverse=True)
        score, side = cands[0]
        if score <= 0.0:
            break                  # 四条边都没有黑边了，收手（容忍度已达标）
        if side == 0:
            y0 += bh
        elif side == 1:
            y1 -= bh
        elif side == 2:
            x0 += bw
        else:
            x1 -= bw

    # 多切一点：四边再往内收 extra 像素（保住星芒 / 光晕不被切掉一半）
    if extra > 0:
        k = int(extra)
        k = min(k, max(0, (x1 - x0) // 2 - 2), max(0, (y1 - y0) // 2 - 2))
        x0 += k
        y0 += k
        x1 -= k
        y1 -= k

    nw = max(1, x1 - x0)
    nh = max(1, y1 - y0)
    if x0 <= 0 and y0 <= 0 and nw >= w and nh >= h:
        return w, h, 0, 0, "没检测到黑边"
    info = "切掉 左%d 右%d 上%d 下%d 像素（原 %d×%d → %d×%d）" % (
        x0, w - x1, y0, h - y1, w, h, nw, nh)
    return nw, nh, x0, y0, info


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
        # 两个方式互斥，参数按方式只显示该方式要用的那条 —— 用户不用
        # 同时面对"阈值 / 百分比"两套互相无关的数（v0.9.34 精简）。
        ParamSpec("裁切方式", "combo", default="自动检测",
                  choices=["自动检测", "按百分比"]),
        # 力度：只是"框里允许残留多少黑角"，不是阈值。用户不需要懂数字。
        ParamSpec("力度", "combo", default="标准",
                  choices=["标准", "彻底"],
                  show_when=("裁切方式", ("自动检测",))),
        # 想保住最外圈星芒光晕（被切掉一半很难看）时往大调。
        ParamSpec("多切一点", "int", default=0, minimum=0, maximum=200,
                  show_when=("裁切方式", ("自动检测",))),
        # 百分比模式：每边切掉多少（按短边算）
        ParamSpec("每边切掉", "slider", default=0.02,
                  minimum=0.0, maximum=0.25, decimals=3,
                  show_when=("裁切方式", ("按百分比",))),
    ]

    description = "扫描图像边缘，自动切掉对齐 / 叠加 / 马赛克留下的黑边"

    # ---------------------------------------------------------------- #
    # 几何（纯函数，便于单测）
    # ---------------------------------------------------------------- #
    @staticmethod
    def compute_box(arr, tol=TOL_STANDARD, extra=0):
        """算出裁剪框 `(宽, 高, x, y)`；判不出来就原样返回整图。

        对外的稳定接口 —— `to_siril_command()` 与自检脚本都用这个签名。
        """
        import numpy as np

        got = detect_box(arr, tol=tol, extra=extra)
        if got is None:
            a = np.asarray(arr)
            if a.ndim >= 2:
                return int(a.shape[1]), int(a.shape[0]), 0, 0
            return 1, 1, 0, 0
        w, h, x, y, _info = got
        return max(1, w), max(1, h), max(0, x), max(0, y)

    @staticmethod
    def percent_box(w_img, h_img, frac):
        """按百分比模式算裁剪框（不读像素，快）。"""
        k = int(round(min(max(0.0, float(frac)), 0.45) * min(w_img, h_img)))
        w = max(1, int(w_img) - 2 * k)
        h = max(1, int(h_img) - 2 * k)
        return w, h, k, k

    # ---------------------------------------------------------------- #
    def prepare(self, ctx):
        """本地算出裁剪框，塞进 `ctx.extra["crop_box"]`。

        为什么走 `prepare` 而不是 `to_siril_command`：
        "扫描边界"这件事 siril 脚本做不到（`findstar` 找的是星点不是黑边）。
        所以本节点是**两段式**：本地算出 (宽, 高, x, y)，引擎再调
        `to_siril_command()` 生成 `crop`。

        **绝不用 `process()`**：那是"不需要外部软件"的分支，用了它
        命令就永远不会被生成（引擎二选一）。这里就是要让命令分支跑起来。
        """
        src = ctx.first_input()
        if not src or not self._exists(src):
            return None

        mode = str(ctx.p("裁切方式", "自动检测"))
        if mode == "按百分比":
            w_img, h_img = self._image_size(src) or (1000, 1000)
            frac = float(ctx.p("每边切掉", 0.02) or 0.0)
            box = self.percent_box(w_img, h_img, frac)
            ctx.extra["crop_box"] = box
            ctx.extra["crop_info"] = "按百分比每边切掉 %.1f%%（%d×%d → %d×%d）" % (
                frac * 100.0, int(w_img), int(h_img), box[0], box[1])
            return None

        tol = TOL_STRICT if str(ctx.p("力度", "标准")) == "彻底" else TOL_STANDARD
        extra = int(ctx.p("多切一点", 0) or 0)
        arr = self._read_lum(src)
        if arr is None:
            # 读不到像素就退回按百分比，宁可少切也不要整个节点失败。
            # 但必须**说清楚**——静默换成百分比会让用户以为检测过了。
            w_img, h_img = self._image_size(src) or (1000, 1000)
            box = self.percent_box(w_img, h_img, 0.02)
            ctx.extra["crop_box"] = box
            ctx.extra["crop_info"] = "读不到像素数据，已退回按百分比切 2%"
            return None

        got = detect_box(arr, tol=tol, extra=extra)
        if got is None:
            ctx.extra["crop_box"] = None
            ctx.extra["crop_info"] = "这张图没有可判断的背景电平（全黑或为空），未裁切"
            return None
        w, h, x, y, info = got
        ctx.extra["crop_box"] = (max(1, w), max(1, h), max(0, x), max(0, y))
        ctx.extra["crop_info"] = info
        return None

    # ---------------------------------------------------------------- #
    def to_siril_command(self, ctx):
        """生成 `crop x y 宽 高`（⚠️ 顺序见 basic_crop 的实测记录）。"""
        if not ctx.first_input():
            return []
        box = ctx.extra.get("crop_box")
        if box is None:
            return []
        w, h, x, y = [int(v) for v in box]
        if w < 1 or h < 1:
            return []
        # ⚠️ siril 1.4.4 的参数顺序是 **x y 宽 高**（v0.9.34 实测纠正，见
        # `basic_crop.py` 的文首记录）。写成 `w h x y` 会裁到完全不同的位置，
        # 大图上通常直接越界 —— 这也解释了"自动边缘裁剪没作用"的一半。
        cmds = [("crop", x, y, w, h)]
        if ctx.output:
            cmds.append(("save", ctx.output))
        return cmds

    # ---------------------------------------------------------------- #
    def after_run(self, ctx):
        """跑完把"四边各切多少"做成一行只读结果（用户不用展开日志）。"""
        info = ctx.extra.get("crop_info")
        if info:
            ctx.extra["result"] = info
        return info or ""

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
        """读成二维亮度数组（float32）；任何失败都返回 None。"""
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
                    # float32 而不是 float64：3840×2160 省一半内存（33MB vs 66MB），
                    # 判黑只比较大小，精度够用
                    data = np.asarray(hdul[0].data, dtype="float32")
                return _to_lum(data)
            except Exception:                       # noqa: BLE001
                return None
        # 没有 astropy：尝试按 siril 常见的 16 位无符号裸 FITS 读
        return _read_fits_simple(path)

    @staticmethod
    def _image_size(path):
        """不读数据、只要 (宽, 高)；拿不到返回 None。"""
        try:
            from astropy.io import fits
            with fits.open(path, memmap=False) as hdul:
                h = hdul[0].header
                return int(h["NAXIS1"]), int(h["NAXIS2"])
        except Exception:                           # noqa: BLE001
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
            return arr.reshape(naxis2, naxis1).astype("float32")
    except Exception:                               # noqa: BLE001
        return None


def _fits_int(hdr, key):
    """从 FITS 文本头里取一个整数值（找不到返回 0）。"""
    import re
    m = re.search(r"^%s\s*=\s*([-\d]+)" % key, hdr, re.M)
    return int(m.group(1)) if m else 0
