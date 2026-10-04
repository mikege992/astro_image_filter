# -*- coding: utf-8 -*-
"""保存图像 —— 流程的出口节点。

做什么
------
把上游图像写成文件。格式支持 **FITS / TIFF / JPG / PNG**。

siril 命令（**1.4.4 实测，不是猜的**）
--------------------------------------
    save    "out"            → 写 out.fit（siril 自己补 .fit 扩展名，
                               **不要**自己带扩展名，否则会变成 out.fit.fit）
    savetif  out             → 写 out.tif
    savejpg  out 90          → 写 out.jpg，品质是 **0~100 的百分数**
    savepng  out             → 写 out.png

实测踩到的两处坑（写在这里免得后人再踩）：
1. `savejpg out 0.9` 报错 —— 它要的是 90 这种百分数，不是 0.9 的小数；
2. `savetif` / `savejpg` / `savepng` **必须有文件名参数**，只写命令名会报
   `invalid number of arguments`（不像 `save` 那样能省）。

为什么保存路径要在 `.ssf` 里写死
--------------------------------
siril 的 `save` 参数就是文件名，写死才能保证文件出现在我们知道的位置
（引擎要靠它做"产物校验"：脚本成功但文件没出现 = 脚本有问题，得报出来）。
"""

import os

from ...graphics.port_item import COLOR_FITS, GENERIC, MONO_FITS
from ...widgets.param_widgets import ParamSpec
from ..base import BaseNode
from ..base_node import CAT_IO

# 格式名 → (siril 命令名, 扩展名)
#
# `save` 命令自己补 `.fit`，其余三个要我们把扩展名带上——
# 因为实测 `savetif out` 生成的确实是 `out.tif`，但为了"产物校验"能
# 精确判断文件在不在，扩展名统一由我们给出，不依赖 siril 的默认行为。
FORMATS = {
    "FITS": ("save", ".fit"),
    "TIFF": ("savetif", ".tif"),
    "JPG": ("savejpg", ".jpg"),
    "PNG": ("savepng", ".png"),
}

# 中文别名：界面上写中文更好懂，参数值仍用英文键（存盘稳定）
FORMAT_CHOICES = ["FITS", "TIFF", "JPG", "PNG"]


class SaveImageNode(BaseNode):

    node_type = "io/export_image"
    title = "保存图像"
    category = CAT_IO

    inputs = [
        ("图像", GENERIC, False, True),
    ]
    outputs = [
        ("保存路径", GENERIC),
    ]

    params = [
        ParamSpec("格式", "combo", default="FITS", choices=FORMAT_CHOICES),
        # 品质是百分数（1.4.4 实测口径），图标滑 0.9 会直接报错
        ParamSpec("品质", "slider", default=90, minimum=1, maximum=100,
                  decimals=0),
        ParamSpec("文件名", "text", default=""),
    ]

    description = "把上游图像写成图片文件（FITS / TIFF / JPG / PNG）"

    # ---------------------------------------------------------------- #
    def output_stem(self, ctx):
        """算出"不带扩展名的保存路径"。

        两种情况：
        1. 用户填了「文件名」→ 用它（相对路径按过程目录算），
           把已有的扩展名剥掉（扩展名由格式决定，免得出现 `a.png.jpg`）；
        2. 没填 → 用引擎分配的 `ctx.output`（`process_files/n03_保存图像.fit`）
           再去掉扩展名。
        """
        name = str(ctx.p("文件名") or "").strip()
        if name:
            # 用户可能只写了文件名，也可能写了路径
            if not os.path.isabs(name) and not (len(name) > 1
                                                and name[1] == ":"):
                name = os.path.join(ctx.work_dir or "", name)
            stem, _ext = os.path.splitext(name)
            return stem
        stem, _ext = os.path.splitext(ctx.output or "")
        return stem

    def target_path(self, ctx):
        """本节点最终写出的文件路径（带扩展名）。"""
        _cmd, ext = FORMATS.get(str(ctx.p("格式", "FITS")).upper(),
                                FORMATS["FITS"])
        return self.output_stem(ctx) + ext

    # ---------------------------------------------------------------- #
    def to_siril_command(self, ctx):
        """生成保存命令。上游没接东西时不生成（没什么可存的）。"""
        if not ctx.first_input():
            return []
        fmt = str(ctx.p("格式", "FITS")).upper()
        cmd, _ext = FORMATS.get(fmt, FORMATS["FITS"])
        stem = self.output_stem(ctx)
        dst = self.target_path(ctx)

        # 告诉引擎"产物实际在哪"——引擎默认给的是 `.fit`，而我们按格式
        # 换成了 `.png` / `.jpg`。不报备的话引擎会去查一个不存在的 `.fit`，
        # 把一次成功的保存判成失败，而且下游节点也拿不到正确的路径。
        ctx.extra["output_path"] = dst

        if cmd == "save":
            # save 自己补 .fit，传带扩展名的路径会得到 out.fit.fit（实测踩过）
            return [("save", stem)]
        if cmd == "savejpg":
            quality = int(round(float(ctx.p("品质", 90) or 90)))
            quality = max(1, min(100, quality))
            return [("savejpg", stem, quality)]
        return [(cmd, stem)]

    # ---------------------------------------------------------------- #
    def process(self, ctx):
        """本地分支：不想调 siril 时直接复制/转存。

        为什么要这个兜底：用户可能只是想把一张图搬到别的位置，
        为这事起一次 siril 进程不值得。同时它也让"产物校验"在没有
        siril 的机器上依然能跑通。

        注意：格式是 JPG / PNG 时**不在这里转**——那是真转码工作，
        交给 siril 更靠谱（本地复制出来的还是 FITS 数据，改了扩展名
        反而会让下游以为拿到了 JPG）。这里只在"源就是目标"或"FITS→FITS"
        时动手。
        """
        src = ctx.first_input()
        if not src or not os.path.exists(src):
            return None
        fmt = str(ctx.p("格式", "FITS")).upper()
        if fmt != "FITS":
            # 要真转码 → 让引擎走 siril 分支（to_siril_command 已经生成好了）
            return None
        dst = self.target_path(ctx)
        try:
            d = os.path.dirname(os.path.abspath(dst))
            if d:
                os.makedirs(d, exist_ok=True)
            if os.path.abspath(src) != os.path.abspath(dst):
                import shutil
                shutil.copyfile(src, dst)
        except OSError:
            return None
        # 告诉引擎"产物实际在这个路径"（扩展名可能跟默认的 .fit 不一样）
        ctx.extra["output_path"] = dst
        return dst

    # ---------------------------------------------------------------- #
    def validate(self):
        fmt = "FITS"
        return None if fmt in FORMATS else "不支持的格式：%s" % fmt
