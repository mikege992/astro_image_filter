# -*- coding: utf-8 -*-
"""去绿 / 去紫 —— SCNR（Subtractive Chromatic Noise Reduction）。

做什么
------
深空天体里**几乎没有绿色的东西**：没有绿色的恒星，发射星云是深红，反射星云
是蓝，OIII 是蓝绿混合。所以一张白平衡正确的深空图上，凡是 R 和 B 都压不住的
绿，基本都是噪声（大气色散、拜耳插值、窄带混色）。这个节点把"多出来的绿"
**减掉**，而不是把绿整体调暗 —— 后者会让星点发灰、星云掉色。

反过来，"品红"（R 和 B 同时高出 G）在星点边缘和窄带合成图里同样常见，
它跟绿是一对互补的错误，所以同一个节点管两个方向。

算法出处（公开、可查、不是自己拍的）
------------------------------------
PixInsight 官方文档《SCNR Subtractive Chromatic Noise Reduction》给了四种
保护方式的完整公式（https://pixinsight.com/doc/legacy/LE/21_noise_reduction/scnr/scnr.html）。
设待压通道为 G，另两个为 R、B，强度为 a：

    平均中性（默认）   m = 0.5*(R+B)      G' = min(G, m)
    最大中性           m = max(R, B)      G' = min(G, m)
    最大掩膜           m = max(R, B)      G' = G*(1-a)*(1-m) + m*G
    加性掩膜           m = min(1, R+B)    G' = G*(1-a)*(1-m) + m*G

前两种是"硬夹"：绿只降到 R/B 的水平，**绝不会低于它**，所以不会压出黑洞。
后两种按掩膜渐进：m 越接近 1（该像素本来就很亮）保护越强，m=0 时全额压掉。

PI 文档同时写明："去红或去蓝时，把公式里的 G 换成对应通道即可"——
本节点的「红」「蓝」两档就是照这句做的。

**品红是本节点自己补的**（PI 的 SCNR 只认 R/G/B 单通道）：把 R、B 同时高出
G 的那部分一起减掉，
    excess = max(0, min(R,B) - G)；R' = R - a*excess；B' = B - a*excess。

数据口径
--------
读入 0~1（16 位文件自动除 65535），写出 32 位浮点 FITS（0~1），与拉伸节点
同一口径。**单通道图原样传下去，不产生新文件**——没有颜色可分，硬造一份
副本只会让下游多读一次磁盘。
"""

import os

import numpy as np

from ...graphics.port_item import COLOR_FITS
from ...widgets.param_widgets import ParamSpec
from ..base import BaseNode
from ..base_node import CAT_COLOR
from ..stretch.stretch_io import (product_path, read_normalized, split_channels,
                                  write_f32)

# 要压哪个方向的偏色（顺序即下拉顺序）
TARGETS = ("绿", "品红", "红", "蓝")
# 保护方式（与 PI 官方文档的四个选项同名同序）
METHODS = ("平均中性", "最大中性", "最大掩膜", "加性掩膜")


# --------------------------------------------------------------------------- #
# 纯函数核心（便于单测：不碰磁盘、不碰 Qt）
# --------------------------------------------------------------------------- #
def clip_channel(c, x, y, method="平均中性", amount=1.0):
    """把通道 `c` 压到"不超过 x、y 的水平"。

    Args:
        c: 待压通道（绿档就是 G）。
        x, y: 另外两个通道，用来算"该压到多少"。
        method: `METHODS` 之一。
        amount: 0~1。只有两种"掩膜"档用它；两种"中性"档是硬夹，与它无关
            ——这是 PI 的原话（"The Amount parameter k is not used for
            neutral protection"），照搬，不自己发明。

    Returns:
        与输入同形状的 float32，值域仍可能在 0~1 之外（由调用方统一裁剪）。
    """
    c = np.asarray(c, dtype=np.float32)
    x = np.asarray(x, dtype=np.float32)
    y = np.asarray(y, dtype=np.float32)

    if method == "平均中性":
        return np.minimum(c, np.float32(0.5) * (x + y))
    if method == "最大中性":
        return np.minimum(c, np.maximum(x, y))

    # 两种掩膜档：先算掩膜 m，再按 a 混回原值
    if method == "最大掩膜":
        m = np.maximum(x, y)
    else:                                   # 加性掩膜
        m = np.minimum(np.float32(1.0), x + y)
    a = np.float32(np.clip(float(amount), 0.0, 1.0))
    return c * (np.float32(1.0) - a) * (np.float32(1.0) - m) + m * c


def desaturate_magenta(r, g, b, amount=1.0):
    """把"品红"（R、B 同时高于 G）压回 G 的水平。

    返回 `(R', G', B')`。G 不动 —— 去品红不该改变绿通道，否则会在星点上
    留下绿色描边。
    """
    r = np.asarray(r, dtype=np.float32)
    g = np.asarray(g, dtype=np.float32)
    b = np.asarray(b, dtype=np.float32)
    excess = np.maximum(np.float32(0.0), np.minimum(r, b) - g)
    a = np.float32(np.clip(float(amount), 0.0, 1.0))
    return r - a * excess, g, b - a * excess


def apply_scnr(r, g, b, target="绿", method="平均中性", amount=1.0):
    """按 `target` 选方向，返回 `(R', G', B')`（未裁剪）。"""
    r = np.asarray(r, dtype=np.float32)
    g = np.asarray(g, dtype=np.float32)
    b = np.asarray(b, dtype=np.float32)

    if target == "绿":
        return r, clip_channel(g, r, b, method, amount), b
    if target == "红":
        # PI 文档："swap the corresponding symbol and G" —— 压红时，
        # 红是待压通道，另两个是绿和蓝。
        return clip_channel(r, g, b, method, amount), g, b
    if target == "蓝":
        return r, g, clip_channel(b, r, g, method, amount)
    if target == "品红":
        return desaturate_magenta(r, g, b, amount)
    return r, g, b


class SCNRNode(BaseNode):
    """去绿 / 去紫：把白平衡后仍多出来的绿或品红减掉。"""

    node_type = "color/scnr"
    title = "去绿去紫"
    category = CAT_COLOR

    inputs = [
        ("图像", COLOR_FITS, False, True),
    ]
    outputs = [
        ("图像", COLOR_FITS),
    ]

    params = [
        ParamSpec("目标色", "combo", default="绿", choices=TARGETS),
        ParamSpec("保护方式", "combo", default="平均中性", choices=METHODS),
        # 两种"中性"档不看强度（硬夹），界面上仍然保留它 —— 切到掩膜档时
        # 立刻有值可用，不用先改档再调数值。
        ParamSpec("强度", "slider", default=1.0, minimum=0.0, maximum=1.0,
                  decimals=2),
    ]

    description = ("把多出来的绿（或品红）减掉：绿只降到 R/B 的水平，不会压出"
                   "黑洞。四种保护方式照 PixInsight SCNR 公式，星点密集时可降到 0.5~0.8")
    params_tight = True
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

        chans = split_channels(arr)
        if chans is None:
            # 单通道图没有颜色可分：原样交给下游，不写新文件。
            ctx.extra["note"] = "单通道图，没有颜色可去，原样传下去"
            ctx.output = src
            return src

        r, g, b = [np.asarray(c, dtype=np.float32) for c in chans]
        target = str(ctx.p("目标色", "绿") or "绿")
        method = str(ctx.p("保护方式", "平均中性") or "平均中性")
        amount = float(ctx.p("强度", 1.0) or 0.0)

        r2, g2, b2 = apply_scnr(r, g, b, target, method, amount)
        out = np.clip(np.stack([r2, g2, b2], axis=0), 0.0, 1.0)

        path = product_path(ctx, "scnr")
        ok, err = write_f32(path, out,
                            "scnr target=%s method=%s amount=%g"
                            % (target, method, amount))
        if not ok:
            ctx.extra["note"] = err
            return None

        ctx.set_outputs([path])
        ctx.extra["note"] = "%s · 去%s · %s · 强度 %g · %d×%d" % (
            how, target, method, amount, out.shape[-1], out.shape[-2])
        return path

    # ---------------------------------------------------------------- #
    def validate(self):
        """参数自检：默认值必须落在候选里（存盘文件损坏/改过名字时能早点发现）。"""
        defaults = self.default_params()
        for name, allowed in (("目标色", TARGETS), ("保护方式", METHODS)):
            val = str(defaults.get(name, "") or "")
            if val not in allowed:
                return "%s 只能是 %s 之一，现在是 %r" % (name, "/".join(allowed), val)
        return None
