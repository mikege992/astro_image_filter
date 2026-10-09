# -*- coding: utf-8 -*-
"""保存图像 —— 流程的出口节点。

做什么
------
把上游图像写成文件。格式支持 **FITS / TIFF / JPG / PNG**。

单帧 / 多帧（v0.9.2 起）
------------------------
- 上游给**单帧** → 存一个文件（行为与旧版一致）；
- 上游给**多帧**（`ctx.extra["frames"]` 非空，由「加载 FITS」选了一堆素材
  或一个文件夹时填的）→ **逐帧各存一个文件**，文件名统一加前缀。
  上限 `MAX_FRAMES`（200）保护：误选一个上千帧的文件夹时不会当场写爆磁盘，
  超出部分在日志里明确说"只保存了前 N 帧"。

前缀（用户要求）
----------------
新增参数「前缀」，默认 `AK_`，加在**输出文件名前面**：
`Light_0001.fit` → `AK_Light_0001.fit`。这样用户一眼能把"处理过的"
和"原始素材"分开。留空则不前缀。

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

# 多帧保存的上限（保护磁盘：误选上千帧的文件夹时不要一口气全写出来）
MAX_FRAMES = 200

# 输出文件名默认前缀（用户口径：加在输出文件名前面）
DEFAULT_PREFIX = "AK_"


def apply_prefix(name, prefix):
    """给文件名加上前缀（**唯一出处**）。

    为什么要单独一个函数：前缀要同时用在"引擎分配的默认名"与"用户填的
    文件名"两条路径上，写两遍早晚会改漏一处；多帧那边也要用它。
    """
    prefix = str(prefix or "")
    if not prefix:
        return name
    d, base = os.path.split(name)
    return os.path.join(d, prefix + base) if d else prefix + base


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

    params = [
        ParamSpec("格式", "combo", default="FITS", choices=FORMAT_CHOICES),
        # 品质是百分数（1.4.4 实测口径），图标滑 0.9 会直接报错
        ParamSpec("品质", "slider", default=90, minimum=1, maximum=100,
                  decimals=0),
        ParamSpec("文件名", "text", default=""),
        # 加在输出文件名前面的前缀（用户口径），留空则不加
        ParamSpec("前缀", "text", default=DEFAULT_PREFIX),
    ]

    description = ("把上游图像写成图片文件（FITS / TIFF / JPG / PNG）；"
                   "上游给多帧时逐帧各存一个文件，统一加前缀")

    # ---------------------------------------------------------------- #
    def output_stem(self, ctx):
        """算出"不带扩展名的保存路径"（**已贴前缀**）。

        两种情况：
        1. 用户填了「文件名」→ 用它（相对路径按过程目录算），
           把已有的扩展名剥掉（扩展名由格式决定，免得出现 `a.png.jpg`）；
        2. 没填 → 用引擎分配的 `ctx.output`（`process_files/n03_保存图像.fit`）
           再去掉扩展名。

        最后统一经 `apply_prefix()` 贴「前缀」参数——单帧多帧都走这里，
        保证"前缀加在输出文件名前面"只有一处实现。
        """
        name = str(ctx.p("文件名") or "").strip()
        if name:
            # 用户可能只写了文件名，也可能写了路径
            if not os.path.isabs(name) and not (len(name) > 1
                                                and name[1] == ":"):
                name = os.path.join(ctx.work_dir or "", name)
            stem, _ext = os.path.splitext(name)
        else:
            stem, _ext = os.path.splitext(ctx.output or "")
        return apply_prefix(stem, ctx.p("前缀", DEFAULT_PREFIX))

    def target_path(self, ctx):
        """本节点最终写出的文件路径（带扩展名）。"""
        _cmd, ext = FORMATS.get(str(ctx.p("格式", "FITS")).upper(),
                                FORMATS["FITS"])
        return self.output_stem(ctx) + ext

    def frame_target(self, ctx, src, taken=None):
        """多帧时"某一帧"的落盘路径。

        命名规则（用户口径 C：前缀加在输出文件名前面）：
            <output_stem 所在目录>/<前缀><源文件主干><格式扩展名>
        例：`前缀=AK_`、源 `Light_0001.fit`、格式 FITS
            → `.../n03_保存图像/AK_Light_0001.fit`

        `taken` 传一个 set 用来去重（不同目录下的同名源帧撞在一起时
        加 `_2` / `_3`），避免后写的把先写的覆盖掉。
        """
        _cmd, ext = FORMATS.get(str(ctx.p("格式", "FITS")).upper(),
                                FORMATS["FITS"])
        prefix = str(ctx.p("前缀", DEFAULT_PREFIX) or "")
        base = os.path.splitext(os.path.basename(str(src or "")))[0] or "frame"
        if not base.strip():
            base = "frame"
        stem = apply_prefix(base, prefix)
        folder = os.path.dirname(os.path.abspath(self.output_stem(ctx)))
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
    def to_siril_command(self, ctx):
        """生成保存命令。上游没接东西时不生成（没什么可存的）。

        多帧时**刻意返回空**：`.ssf` 是"一条命令处理一张当前图"的模型，
        逐帧各存一个文件用它表达不了（而且 siril 一次只 load 一张）。
        返回空 → 引擎走本地分支 → 我们自己在 `_save_frames()` 里逐帧复制。
        """
        if len(self.frames_of(ctx)) > 1:
            return []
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

    def _save_frames(self, ctx, frames):
        """多帧：逐帧各存一个文件（v0.9.2 用户口径 B①）。

        - 上限 `MAX_FRAMES`（200）：误选上千帧的文件夹时不写爆磁盘，
          超出部分在 `ctx.extra["note"]` 里明确说明；
        - 文件名 = 前缀 + 源文件名去扩展名 + 格式扩展名，落在
          `output_stem()` 所在目录（`process_files/n03_保存图像/`）；
        - 格式不是 FITS 时**不做假转码**：按源扩展名原样落盘，在 note 里
          说明"该格式需要 siril，本次按原文件复制"——绝不写一个
          扩展名是 .png 内容却是 FITS 的假文件出去；
        - `ctx.extra["output_path"]` 报第一个文件（引擎只认一个路径做校验），
          `ctx.extra["saved_frames"]` 报全部，下游想要完整列表从这里取。
        """
        fmt = str(ctx.p("格式", "FITS")).upper()
        _cmd, want_ext = FORMATS.get(fmt, FORMATS["FITS"])
        fit_like = fmt == "FITS"

        todo = list(frames)[:MAX_FRAMES]
        skipped = len(frames) - len(todo)

        taken = set()
        saved = []
        failed = 0
        for src in todo:
            if not os.path.exists(src):
                failed += 1
                continue
            if fit_like:
                dst = self.frame_target(ctx, src, taken)
            else:
                # 非 FITS：不真转码，按源文件原样落盘（保留源扩展名）
                src_ext = os.path.splitext(src)[1] or want_ext
                base = os.path.splitext(os.path.basename(src))[0] or "frame"
                folder = os.path.dirname(os.path.abspath(self.output_stem(ctx)))
                stem = apply_prefix(base, ctx.p("前缀", DEFAULT_PREFIX))
                cand = os.path.join(folder, stem + src_ext)
                n = 2
                while cand.lower() in taken:
                    cand = os.path.join(folder, "%s_%d%s" % (stem, n, src_ext))
                    n += 1
                taken.add(cand.lower())
                dst = cand
            if self._copy(src, dst):
                saved.append(dst)
            else:
                failed += 1

        if not saved:
            return None

        notes = ["已保存 %d 帧（前缀 %r）"
                 % (len(saved), str(ctx.p("前缀", DEFAULT_PREFIX) or ""))]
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

        目前能查的只有"格式键写对了没"——格式是下拉框选的，正常不会错，
        但项目文件是文本可改的，改坏了要有个明确报错，而不是静默落到 FITS。
        帧数为 0（上游没接东西）**不在这里拦**：那是"还没连好"，不是错误，
        引擎自己会跳过。
        """
        fmt = str(self.default_values().get("格式", "FITS")).upper()
        if fmt not in FORMATS:
            return "不支持的格式：%s（可选：%s）" % (fmt, " / ".join(FORMAT_CHOICES))
        return None
