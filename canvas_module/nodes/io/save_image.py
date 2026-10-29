# -*- coding: utf-8 -*-
"""保存图像 —— 流程的出口节点。

做什么
------
把上游图像写成文件。格式支持 **FITS / TIFF / JPG / PNG**。

单帧 / 多帧（v0.9.2 起）
------------------------
- 上游给**单帧** → 存一个文件（行为与旧版一致）；
- 上游给**多帧**（`ctx.extra["frames"]` 非空，由「加载 FITS」选了一堆素材
  或一个文件夹时填的）→ **逐帧各存一个文件**，文件名 = 前缀 + 源名。
  上限 `MAX_FRAMES`（200）保护：误选一个上千帧的文件夹时不会当场写爆磁盘，
  超出部分在日志里明确说"只保存了前 N 帧"。

落盘位置 / 命名（v0.9.21，用户口径）
-------------------------------------
成品落**素材目录**（源帧所在那一层），不再落在 `process_files/` 子目录里
（中间节点的临时产物仍留在 `process_files/`）。
命名 = **`out_` + 源文件主干**：`Light_0001.fit` → `out_Light_0001.fit`。
这个前缀干两件事：① 一眼认出是"处理过的"；② **保证输出名 ≠ 源名** →
不会覆盖原始素材。「保存文件名」框里默认就写着 `out_`，运行时自动接源名；
**用户只能改前缀**（v0.9.21 口径：下划线后面的源素材名不要改）——
填 `SS_` 就得到 `SS_Light_0001.fit`；填 `SS` 会自动补成 `SS_`；
清空则回到默认 `out_`。**一个输入框解决，跟 siril 的 `save` 一个路子**。

siril 命令（**1.4.4 实测，不是猜的**）
--------------------------------------
    save     "out"            → 写 out.fit（siril 自己补 .fit 扩展名，
                              **不要**自己带扩展名，否则会变成 out.fit.fit）
    savetif   out [-astro] [-deflate]   → 写 out.tif，**16bit**
    savetif8  out [-astro] [-deflate]   → 写 out.tif，**8bit**
    savetif32 out [-astro] [-deflate]   → 写 out.tif，**32bit（浮点）**
    savejpg   out 90          → 写 out.jpg，品质是 **0~100 的百分数**
    savepng   out             → 写 out.png

位深 / 品质到底谁认（v0.9.16 逐条实测，见 `_write_fits_depth` 的换算口径）
----------------------------------------------------------------------------
| 格式 | 位深 | 符号 | 品质 | 其它 |
|---|---|---|---|---|
| FITS | 跟随源图：源 16bit→16bit 整数、源 32bit→32bit 浮点 | 无符号整数 或 IEEE 浮点 | 无 | 扩展名由 SETEXT 定；`-chksum` 写校验和；可 `setcompress` 压缩 |
| TIFF | 8 / 16 / 32 三档**可选** | 8/16 无符号整数、32 是浮点 | 无 | `-astro` 存带 WCS 的天文 TIFF；`-deflate` 压缩 |
| JPG  | 固定 8bit | 无符号 | **有**：1~100，默认 100 | 有损 |
| PNG  | 跟随源图：源 16/32bit→16bit、源 8bit→8bit | 无符号 | **没有** | 无损 |

⚠️ **siril 的 `set16bits` / `set32bits` 不要用**：实测（1.4.4）把它们写进
脚本，`save` 出来的 FITS 位深**照样跟随源图**（加一步运算也一样）。所以
本节点要"按用户指定换 FITS 位深"时，**只能自己读写**（`_write_fits_depth`）。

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

from ...graphics.port_item import GENERIC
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

# ---- 位深（v0.9.16） ----
# FITS 多一档"跟随源图"：siril 的 save 本来就跟随源图，保持现状最省事。
FITS_BITS_CHOICES = ["跟随源图", "16bit", "32bit"]
FOLLOW_SRC = FITS_BITS_CHOICES[0]
# TIFF 三档都能真选（siril 有三个对应命令）
TIFF_BITS_CHOICES = ["8bit", "16bit", "32bit"]
TIFF_BITS_CMD = {"8bit": "savetif8", "16bit": "savetif", "32bit": "savetif32"}
TIFF_BITS_DEFAULT = "16bit"          # siril 的 savetif 就是 16bit，跟默认命令一致

# 多帧保存的上限（保护磁盘：误选上千帧的文件夹时不要一口气全写出来）
MAX_FRAMES = 200

# 输出文件名的**默认前缀**（v0.9.21 用户口径：框里只改前缀，下划线后面的
# 源素材名不要改）。「保存文件名」框里默认显示它，运行时后面自动接源素材名，
# 例如 `Light_0001.fit` → `out_Light_0001.fit`。
# ⚠️ 实际取前缀走 `prefix_of(ctx)`（唯一出处）：清空回到这里、末尾没 `_` 会补上。
# 前缀恒非空、恒以 `_` 结尾 → 输出名一定长于源名主干 → **不可能覆盖原始素材**。
OUT_PREFIX = "out_"


class SaveImageNode(BaseNode):

    node_type = "io/export_image"
    title = "保存图像"
    category = CAT_IO

    # 端口元组第 5 项 False = 只留圆点、不画文字（v0.9.2 用户口径）
    inputs = [
        ("图像", GENERIC, False, True, False),
    ]
    outputs = [
        ("保存路径", GENERIC, True, False, False),
    ]

    # 参数区紧贴标题（v0.9.18，用户口径「布局按你推荐的调整」）：
    # 本节点两侧端口都不画文字（输入第 5 项、输出第 5 项都是 False），
    # 端口那一行 24px 里空空如也 —— 参数区没必要在它下面等着，直接顶上去。
    # 端口圆点位置不动（贴边、与第一行参数并排），连线与命中不受影响。
    # 效果：节点整体矮 24px + PAD_Y，参数区从原来的"端口行下方"上移到标题下沿。
    params_tight = True

    params = [
        ParamSpec("格式", "combo", default="FITS", choices=FORMAT_CHOICES),
        # ---- 位深 / 选项：**只在对应格式下显示**（v0.9.16 用户口径） ----
        # 用两个独立的「位深」参数而不是一个动态候选的下拉：候选随另一个参数
        # 变会让控件工厂多一层"候选可调用"的机制，而这里本来就只有两种格式
        # 各用各的——拆开写，候选固定、判断简单，界面上同一时刻也只出现一个。
        ParamSpec("FITS 位深", "combo", default=FOLLOW_SRC,
                  choices=FITS_BITS_CHOICES, show_when=("格式", ("FITS",))),
        ParamSpec("TIFF 位深", "combo", default=TIFF_BITS_DEFAULT,
                  choices=TIFF_BITS_CHOICES, show_when=("格式", ("TIFF",))),
        ParamSpec("Astro-TIFF", "check", default=False,
                  show_when=("格式", ("TIFF",))),
        ParamSpec("TIFF 压缩", "check", default=False,
                  show_when=("格式", ("TIFF",))),
        # 品质是百分数（1.4.4 实测口径），图标滑 0.9 会直接报错。
        # ⚠️ **只有 JPG 用得上**：PNG 是无损（siril 的 savepng 不收品质），
        # FITS / TIFF 也没有品质。所以这一行只在格式=JPG 时出现。
        ParamSpec("品质", "slider", default=90, minimum=1, maximum=100,
                  decimals=0, show_when=("格式", ("JPG",))),
        # 「保存文件名」= **输出文件名前缀**（v0.9.21 用户口径：框里只能改前缀、
        # 下划线后面的源素材名不要改）。
        # 默认值**留空**（空 = 用默认 `out_`，见 `prefix_of()`），因为框里要显示
        # 灰色提示 `out_<素材名>` —— 有值时提示是不显示的（v0.9.22 用户口径：
        # "光显示一个 out_ 有点奇怪，把素材名接在后面显示，超长就用 ... 代替"）。
        # `{src}` 由 `NodeItem._sync_param_hints()` 换成上游素材名（拿不到就用
        # 「原素材名」四个字），超长由 `_HintEdit` 自动按 `...` 省略。
        ParamSpec("保存文件名", "text", default="", placeholder="out_{src}"),
    ]

    description = ("把上游图像写成图片文件（FITS / TIFF / JPG / PNG）；"
                   "默认存到素材目录、文件名用「前缀 + 源素材名」（框里只改前缀）；"
                   "TIFF 可选 8/16/32 位深，JPG 可调品质；"
                   "上游给多帧时逐帧各存一个文件")

    # ---------------------------------------------------------------- #
    def default_output_dir(self, ctx):
        """默认输出目录 = **素材目录**（v0.9.19 用户口径，唯一出处）。

        素材目录 = 源帧所在那一层，也正是过程目录 `process_files/` 的**上一级**
        （`ctx.work_dir` 就是 `process_files`）。取法优先级：
          1. 从**源输入**推（最准）—— `first_input()` 所在目录；
          2. 源拿不到 → 退回 `work_dir` 的上一级；
          3. 都没有 → 用 `work_dir` 本身（保证永远给一个确定目录，下游不用判空）。
        """
        src = ctx.first_input()
        if src:
            d = os.path.dirname(os.path.abspath(str(src)))
            if d:
                return d
        wd = str(ctx.work_dir or "")
        if wd:
            return os.path.dirname(os.path.abspath(wd)) or os.path.abspath(wd)
        return wd

    def prefix_of(self, ctx):
        """「保存文件名」框里的内容 = 输出文件名**前缀**（v0.9.21，**唯一出处**）。

        用户口径（2026-10-10）：**框里只能改前缀，下划线后面的源素材名
        永远由程序补**——用户填 `SS_`，源 `Light_0001.fit` → `SS_Light_0001.fit`。
        规则：
          1. **清空** → 用默认 `OUT_PREFIX`（`out_`）—— 保证输出名 ≠ 源名；
          2. 末尾**不是 `_` 就自动补一个**（`SS` → `SS_`；`SS_` 保持原样）；
          3. 路径分隔符换成 `_`：框里只该填前缀，混进 `/` `\\` 会写到别处去。
        因为前缀恒非空且恒以 `_` 结尾，输出名**一定长于**源名主干 →
        **永远不可能等于源名** → 不可能覆盖原始素材。
        """
        p = str(ctx.p("保存文件名") or "").strip()
        if not p:
            p = OUT_PREFIX
        p = p.replace("/", "_").replace("\\", "_")
        if not p.endswith("_"):
            p += "_"
        return p

    def output_stem(self, ctx):
        """算出"不带扩展名的保存路径"（**唯一出处**）。

        v0.9.21 起（用户口径「框里只改前缀，下划线后面的源素材名不要改」）：
        输出名 = **`prefix_of(ctx)` + 源文件主干**，落**素材目录**
        （`Light_0001.fit` → `<素材目录>/out_Light_0001`）。
        单帧、多帧都走同一套"素材目录"取法（`default_output_dir()`）。
        """
        src = ctx.first_input()
        if src:
            base = os.path.splitext(os.path.basename(str(src)))[0]
        else:
            # 没有源输入时退回引擎序号名（此时也没东西可存，仅为路径完整）
            base = os.path.splitext(os.path.basename(str(ctx.output or "")))[0]
        return os.path.join(self.default_output_dir(ctx),
                            self.prefix_of(ctx) + (base or "output"))

    def target_path(self, ctx):
        """本节点最终写出的文件路径（带扩展名）。"""
        _cmd, ext = FORMATS.get(str(ctx.p("格式", "FITS")).upper(),
                                FORMATS["FITS"])
        return self.output_stem(ctx) + ext

    def frame_target(self, ctx, src, taken=None):
        """多帧时"某一帧"的落盘路径（v0.9.19）。

        命名：`<素材目录>/<前缀><源文件主干><格式扩展名>`（前缀见 `prefix_of()`）
        例：前缀 `out_`、源 `Light_0001.fit`、格式 FITS
            → `<素材目录>/out_Light_0001.fit`

        `taken` 传一个 set 用来去重（不同目录下的同名源帧撞在一起时
        加 `_2` / `_3`），避免后写的把先写的覆盖掉。
        """
        _cmd, ext = FORMATS.get(str(ctx.p("格式", "FITS")).upper(),
                                FORMATS["FITS"])
        base = os.path.splitext(os.path.basename(str(src or "")))[0]
        stem = self.prefix_of(ctx) + (base or "frame")
        folder = self.default_output_dir(ctx)
        cand = os.path.join(folder, stem + ext)
        if taken is not None:
            n = 2
            while cand.lower() in taken:
                cand = os.path.join(folder, "%s_%d%s" % (stem, n, ext))
                n += 1
            taken.add(cand.lower())
        return cand

    def frames_of(self, ctx):
        """本节点要处理的帧列表。

        多帧信息由上游「加载 FITS」塞进 `ctx.extra["frames"]`（见那边
        `prepare()`）；拿不到就退回单帧（`first_input()`）。
        用 `ctx.extra` 而不是自己解析参数：这样"多帧怎么在节点间传递"
        这件事只有一个来源，将来换规范只改一处。
        """
        fs = ctx.extra.get("frames") if isinstance(ctx.extra, dict) else None
        if isinstance(fs, (list, tuple)) and fs:
            return [str(f) for f in fs if str(f).strip()]
        one = ctx.first_input()
        return [one] if one else []

    # ---------------------------------------------------------------- #
    # ---------------------------------------------------------------- #
    # 位深 / 选项读数（**唯一出处**：命令、本地分支、校验都从这里取）
    # ---------------------------------------------------------------- #
    def fits_bits(self, ctx):
        """「FITS 位深」当前值；认不出来就退回"跟随源图"。"""
        v = str(ctx.p("FITS 位深", FOLLOW_SRC) or FOLLOW_SRC)
        return v if v in FITS_BITS_CHOICES else FOLLOW_SRC

    def tiff_bits(self, ctx):
        """「TIFF 位深」当前值；认不出来就退回默认档。"""
        v = str(ctx.p("TIFF 位深", TIFF_BITS_DEFAULT) or TIFF_BITS_DEFAULT)
        return v if v in TIFF_BITS_CHOICES else TIFF_BITS_DEFAULT

    def tiff_extra(self, ctx):
        """TIFF 的附加选项：`-astro`（带 WCS 的天文 TIFF）、`-deflate`（压缩）。"""
        out = []
        if bool(ctx.p("Astro-TIFF", False)):
            out.append("-astro")
        if bool(ctx.p("TIFF 压缩", False)):
            out.append("-deflate")
        return out

    def tiff_command(self, ctx):
        """TIFF 用哪条 siril 命令（位深三档各有各的命令名）。"""
        return TIFF_BITS_CMD.get(self.tiff_bits(ctx), "savetif")

    @staticmethod
    def source_fits_bits(src):
        """读源 FITS 的 BITPIX → "16bit" / "32bit"；读不到返回空串。

        只读文件头（不碰数据），代价可以忽略。用途：判断"用户要的位深是不是
        本来就跟源图一样"——是的话直接用 siril 的 `save`（等价、还快）。
        """
        try:
            from astropy.io import fits
            with fits.open(src) as hdul:
                bitpix = int(hdul[0].header.get("BITPIX", 0))
        except Exception:                               # noqa: BLE001
            return ""
        if bitpix == 16:
            return "16bit"
        if bitpix == -32:
            return "32bit"
        return ""

    # ---------------------------------------------------------------- #
    def to_siril_command(self, ctx):
        """生成保存命令。上游没接东西时不生成（没什么可存的）。

        多帧时**刻意返回空**：`.ssf` 是"一条命令处理一张当前图"的模型，
        逐帧各存一个文件用它表达不了（而且 siril 一次只 load 一张）。
        返回空 → 引擎走本地分支 → 我们自己在 `_save_frames()` 里逐帧复制。

        v0.9.16 起：
        - **TIFF** 按「TIFF 位深」挑 `savetif8` / `savetif` / `savetif32`，
          再按两个开关追加 `-astro` / `-deflate`；
        - **FITS** 选「跟随源图」（或选的档位跟源图本来就一样）→ 照旧 `save`；
          选了跟源图**不同**的位深 → 返回空命令，改由 `process()` 自己读写
          （siril 的 `set16bits`/`set32bits` 实测不改变 `save` 的位深）。
        """
        if len(self.frames_of(ctx)) > 1:
            return []
        if not ctx.first_input():
            return []
        fmt = str(ctx.p("格式", "FITS")).upper()
        stem = self.output_stem(ctx)
        dst = self.target_path(ctx)

        # 告诉引擎"产物实际在哪"——引擎默认给的是 `.fit`，而我们按格式
        # 换成了 `.png` / `.jpg`。不报备的话引擎会去查一个不存在的 `.fit`，
        # 把一次成功的保存判成失败，而且下游节点也拿不到正确的路径。
        ctx.extra["output_path"] = dst

        if fmt == "TIFF":
            args = [stem] + self.tiff_extra(ctx)
            return [(self.tiff_command(ctx),) + tuple(args)]

        if fmt == "FITS":
            want = self.fits_bits(ctx)
            if want == FOLLOW_SRC or want == self.source_fits_bits(ctx.first_input()):
                return [("save", stem)]
            # 要真换位深 → 空命令 → 引擎走本地分支 → `process()` 自己写
            ctx.extra["fits_bits"] = want
            return []

        cmd, _ext = FORMATS.get(fmt, FORMATS["FITS"])
        if cmd == "savejpg":
            # 品质**只有 JPG 用得上**：PNG 无损、FITS/TIFF 也没有这个参数。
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

        v0.9.2 起：上游给**多帧**（`ctx.extra["frames"]` 有货）时逐帧各存
        一个文件，走 `_save_frames()`。判断放在最前面——多帧在
        `to_siril_command()` 里已经短路成空命令，所以一定会走到这里。
        """
        frames = self.frames_of(ctx)
        if len(frames) > 1:
            return self._save_frames(ctx, frames)

        src = ctx.first_input()
        if not src or not os.path.exists(src):
            return None
        fmt = str(ctx.p("格式", "FITS")).upper()
        if fmt != "FITS":
            # 要真转码 → 让引擎走 siril 分支（to_siril_command 已经生成好了）
            return None
        dst = self.target_path(ctx)
        # FITS 指定了 16bit/32bit 时，`to_siril_command()` 会返回空命令，
        # 于是走到这里 —— 由我们自己读写一遍换位深（siril 不认那个开关）。
        want = self.fits_bits(ctx)
        if want in ("16bit", "32bit"):
            ok, note = self._write_fits_depth(src, dst, want)
            if not ok:
                ctx.extra["note"] = note
                return None
            ctx.extra["output_path"] = dst
            ctx.extra["note"] = note
            return dst
        if not self._copy(src, dst):
            return None
        # 告诉引擎"产物实际在这个路径"（扩展名可能跟默认的 .fit 不一样）
        ctx.extra["output_path"] = dst
        return dst

    # ---------------------------------------------------------------- #
    @staticmethod
    def _copy(src, dst):
        """把一个文件复制到 dst（自动建目录）。成功返回 True。

        源与目标同一路径时直接当成功（用户可能把输出指回了素材本身）。
        """
        try:
            d = os.path.dirname(os.path.abspath(dst))
            if d:
                os.makedirs(d, exist_ok=True)
            if os.path.abspath(src) != os.path.abspath(dst):
                import shutil
                shutil.copyfile(src, dst)
        except OSError:
            return False
        return True

    @staticmethod
    def _write_fits_depth(src, dst, bits):
        """把 FITS 重新写成指定 16bit / 32bit。返回 `(成功?, 一句话说明)`。

        为什么要自己写：siril 的 `save` **位深跟随源图**，而
        `set16bits` / `set32bits` 实测（1.4.4）改不动它（写进脚本也一样）。
        所以"按用户指定换位深"只能自己读一遍、写一遍。

        换算口径**照抄 siril**（实测出来的一对一关系）：
            16bit 存 **0~65535 整数**  ↔  32bit 存 **0~1 浮点**
            → 16bit 转 32bit 除 65535；32bit 转 16bit 乘 65535（超出范围截断）
        这样"转过去再转回来"跟原文件一致，跟 siril 自己存出来的也对得上。

        图像头原样带走（WCS 等都在里面）；BITPIX / NAXIS* 清掉交给 astropy
        按新数据重算，BZERO / BSCALE 也清掉（那是"整数伪装成有符号"的老把戏，
        留着会跟新位深打架）。
        """
        try:
            import numpy as np
            from astropy.io import fits
        except ImportError:
            return False, "本机没有 astropy，无法换 FITS 位深"
        try:
            with fits.open(src, memmap=False) as hdul:
                data = hdul[0].data
                header = hdul[0].header.copy()
                rest = [h.copy() for h in hdul[1:]]
        except Exception as e:                          # noqa: BLE001
            return False, "读源 FITS 失败：%s" % e
        if data is None:
            return False, "源 FITS 里没有图像数据"

        arr = np.asarray(data)
        clipped = 0
        if bits == "16bit":
            if np.issubdtype(arr.dtype, np.integer):
                out = np.clip(arr, 0, 65535).astype(np.uint16)
            else:
                f = np.asarray(arr, dtype=np.float64) * 65535.0
                clipped = int(np.count_nonzero((f < 0.0) | (f > 65535.0)))
                out = np.clip(f, 0.0, 65535.0).round().astype(np.uint16)
        elif np.issubdtype(arr.dtype, np.floating):
            out = np.asarray(arr, dtype=np.float32)
        else:
            out = (np.asarray(arr, dtype=np.float64) / 65535.0).astype(np.float32)

        for k in ("BITPIX", "NAXIS", "NAXIS1", "NAXIS2", "NAXIS3", "NAXIS4",
                  "BZERO", "BSCALE", "DATAMIN", "DATAMAX"):
            header.pop(k, None)
        try:
            d = os.path.dirname(os.path.abspath(dst))
            if d:
                os.makedirs(d, exist_ok=True)
            hdu = fits.PrimaryHDU(data=out, header=header)
            fits.HDUList([hdu] + rest).writeto(dst, overwrite=True)
        except Exception as e:                          # noqa: BLE001
            return False, "写 FITS 失败：%s" % e

        note = "已按 %s 写出 %s" % (bits, os.path.basename(dst))
        if clipped:
            note += "（%d 个像素超出 0~65535 被截断）" % clipped
        return True, note

    def _save_frames(self, ctx, frames):
        """多帧：逐帧各存一个文件（v0.9.2 用户口径 B①）。

        - 上限 `MAX_FRAMES`（200）：误选上千帧的文件夹时不写爆磁盘，
          超出部分在 `ctx.extra["note"]` 里明确说明；
        - 文件名 = 前缀（见 `prefix_of()`）+ 源名去扩展名 + 格式扩展名，
          落在**素材目录**（`default_output_dir()`）；
        - 格式不是 FITS 时**不做假转码**：按源扩展名原样落盘，在 note 里
          说明"该格式需要 siril，本次按原文件复制"——绝不写一个
          扩展名是 .png 内容却是 FITS 的假文件出去；
        - FITS 且指定了 16bit / 32bit 时，逐帧走 `_write_fits_depth()`
          真换位深（逐帧读写比复制慢，但用户选了就得照做）；
        - `ctx.extra["output_path"]` 报第一个文件（引擎只认一个路径做校验），
          `ctx.extra["saved_frames"]` 报全部，下游想要完整列表从这里取。
        """
        fmt = str(ctx.p("格式", "FITS")).upper()
        _cmd, want_ext = FORMATS.get(fmt, FORMATS["FITS"])
        fit_like = fmt == "FITS"
        # FITS 指定了跟"跟随源图"不同的档位 → 逐帧重写位深
        convert = None
        if fit_like:
            want = self.fits_bits(ctx)
            convert = want if want in ("16bit", "32bit") else None

        todo = list(frames)[:MAX_FRAMES]
        skipped = len(frames) - len(todo)

        taken = set()
        saved = []
        failed = 0
        # 逐帧进度（v0.9.51）：一个文件一行，节点卡片上边存边亮
        report = getattr(ctx, "step", None) or (lambda *a, **k: None)
        nf = len(todo)
        for si, src in enumerate(todo, 1):
            name = os.path.basename(src)
            report(si, nf, name, 0.15, "run")
            if not os.path.exists(src):
                failed += 1
                report(si, nf, name, 1.0, "skip")
                continue
            if fit_like:
                dst = self.frame_target(ctx, src, taken)
            else:
                # 非 FITS：不真转码，按源文件原样落盘（保留源扩展名）
                src_ext = os.path.splitext(src)[1] or want_ext
                base = os.path.splitext(os.path.basename(src))[0] or "frame"
                folder = self.default_output_dir(ctx)
                stem = self.prefix_of(ctx) + base
                cand = os.path.join(folder, stem + src_ext)
                n = 2
                while cand.lower() in taken:
                    cand = os.path.join(folder, "%s_%d%s" % (stem, n, src_ext))
                    n += 1
                taken.add(cand.lower())
                dst = cand
            ok_this = False
            if convert:
                ok_this, _note = self._write_fits_depth(src, dst, convert)
                if ok_this:
                    saved.append(dst)
                else:
                    failed += 1
            elif self._copy(src, dst):
                saved.append(dst)
                ok_this = True
            else:
                failed += 1
            report(si, nf, name, 1.0, "ok" if ok_this else "fail")

        if not saved:
            return None

        notes = ["已保存 %d 帧（文件名 = %r + 源名，落素材目录）"
                 % (len(saved), self.prefix_of(ctx))]
        if convert:
            notes.append("FITS 位深已换成 %s" % convert)
        if skipped > 0:
            notes.append("超过上限 %d，只保存了前 %d 帧，还有 %d 帧未保存"
                         % (MAX_FRAMES, len(todo), skipped))
        if failed:
            notes.append("%d 帧读取失败被跳过" % failed)
        if not fit_like:
            notes.append("格式 %s 需要 siril 真转码，本次按原文件复制"
                         % fmt)

        ctx.extra["saved_frames"] = saved
        ctx.extra["output_path"] = saved[0]
        ctx.extra["note"] = "；".join(notes)
        return saved[0]

    # ---------------------------------------------------------------- #
    def validate(self):
        """静态检查（引擎在跑之前调）。

        查三样：格式、FITS 位深、TIFF 位深的下拉值写对了没 —— 都是下拉选的，
        正常不会错；但项目文件是文本可改的，改坏了要有个明确报错，
        而不是静默落到默认档。
        帧数为 0（上游没接东西）**不在这里拦**：那是"还没连好"，不是错误，
        引擎自己会跳过。

        ⚠️ 取默认值用 `default_params()`（**类方法**，画布这条版本线上叫这个）。
        原先这里写的是 `default_values()`，那个名字只存在于旧的 `base_node.py`，
        在 `base.py` 这条线上没有 —— 也就是说这个方法一调就抛 AttributeError，
        从来没真正跑过。v0.9.16 顺手改正。
        """
        d = self.default_params()
        fmt = str(d.get("格式", "FITS")).upper()
        if fmt not in FORMATS:
            return "不支持的格式：%s（可选：%s）" % (fmt, " / ".join(FORMAT_CHOICES))
        fb = str(d.get("FITS 位深", FOLLOW_SRC))
        if fb not in FITS_BITS_CHOICES:
            return ("不支持的 FITS 位深：%s（可选：%s）"
                    % (fb, " / ".join(FITS_BITS_CHOICES)))
        tb = str(d.get("TIFF 位深", TIFF_BITS_DEFAULT))
        if tb not in TIFF_BITS_CHOICES:
            return ("不支持的 TIFF 位深：%s（可选：%s）"
                    % (tb, " / ".join(TIFF_BITS_CHOICES)))
        return None
