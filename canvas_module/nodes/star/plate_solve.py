# -*- coding: utf-8 -*-
"""星点解析 —— 给图像解算出它在天上的坐标（siril `platesolve`）。

做什么
------
读取图像里的星点分布，跟在线星表比对，算出这张图**在天球上的位置与朝向**，
把结果（WCS）写进 FITS 头。之后 siril 就能拿它做星表标注、测光定标（`pcc`）、
像素坐标 ↔ 天球坐标互换等事。

siril 命令（**1.4.4 实测，不是猜的**）
--------------------------------------
    load "a.fit"
    platesolve [中心坐标] [-focal=] [-pixelsize=] [-catalog=]
               [-platesolve] [-noflip] [-downscale]
    save "a"                    ← **必须跟一条 save，见下**

### ★ 实测：`platesolve` 不会自己改文件，必须 `save` 才落盘

本节点开发时用真实素材（NGC 1499，含 RA/DEC 头）实测过：

    只有 load + platesolve → 原文件 md5 **完全不变**、时间戳不变、
                              FITS 卡片数不变（还是 43 张）、头里没有 WCS。
    加了 save 之后         → 卡片数 43 → **106 张**，WCS 全套写进去了：
                              CTYPE1=RA---TAN-SIP、CRVAL1/2、CRPIX1/2、
                              CD 矩阵、PLTSOLVD=True、OBJCTRA/OBJCTDEC。

原因：`load` 把文件读进**内存**，`platesolve` 改的是**内存里那份图像的头**；
脚本跑完进程退出，内存一释放，没落盘就全没了。这是 siril 的设计，不是 bug。

### 实测：没有坐标就不干活

头里既没有 `RA`/`DEC`、参数里也没给中心坐标时，siril 直接报：

    Cannot plate solve, no target coordinates passed and image header
    doesn't contain any either

Seestar 这类设备的素材头里天生带 `RA`/`DEC`，所以默认参数（中心坐标留空）
就能直接解。手工拍/裁剪过的图没有坐标，就得在「中心坐标」里填一个大致值。

### 实测：会联网

siril 按视场大小自动挑星表（NGC 1499 那张 4.58° 视场用的是 Tycho-2，
1200×800 的测试图用的是 NOMAD），**要联网下载星表**，单张约 **3.4 秒**。
它还会把解出来的焦距/像素尺寸**写回 siril 自己的全局设置**
（日志里那句 "Saved focal length 162.71 and pixel size 2.90 as default values"）
—— 这是 siril 自身行为，脚本层拦不住，也无害。

就地覆盖（用户口径）
--------------------
`save` 的目标是**上游产物自己**（不是引擎分配的新路径），跑完目录里文件数不变，
只是文件头里多了 WCS。

⚠️ **安全边界在 v0.9.7 变了**：上游「加载 FITS」**不再存副本**，直接把用户选的
原素材路径传下来 —— 所以就地覆盖**碰的就是 J 盘上的原始素材本体**（多帧时逐帧
都覆盖）。这是用户明确选择的行为（"就覆盖原素材"），写在这里当警示。

### ★ 实测：`save` 的扩展名规则（1.4.4，2026-10-10 真机）

    save "o.fit"    →  o.fit          ┐ 以小写 .fit/.fits/.fts 结尾
    save "o.fits"   →  o.fits         ├ → **原样使用**（就地覆盖能成立）
    save "o.fts"    →  o.fts          ┘
    save "o3"       →  o3.fit         ┐ 其它一律**追加 .fit**
    save "o2.tif"   →  o2.tif.fit     ├ （大小写敏感：大写 .FITS → .FITS.fit）
    save "o6.FITS"  →  o6.FITS.fit    ┘

结论：**"就地覆盖"只在源名是小写 FITS 后缀时成立** —— 把**原路径原样**交给 siril，
它就写回原文件。旧写法一律剥掉扩展名，靠 `.fit` 源"碰巧对"；换成 `.fits` 源它会
写到**另一个** `<主干>.fit` 去 —— 原文件根本没解算，而引擎拿原文件去校验（文件在）
会**判成功**，下游拿到的是没有 WCS 的原图。**静默出错，最坏的一种**。
现在的取法见 `save_paths()`。

怎么让引擎接受"产物不是它分配的那个路径"
----------------------------------------
引擎跑完外部命令会校验 `ctx.output` 这个文件在不在，不在就报
「siril 报告成功，但输出文件没生成」。就地覆盖时 `ctx.output`
（引擎分配的 `n02_星点解析.fit`）永远不会被创建，所以要主动报备：

    ctx.extra["output_path"] = 实际落盘的那个路径     # 就地覆盖时 = 上游路径

引擎本来就有这个口子（`workflow_engine._run_external`：
`want = ctx.extra.get("output_path") or ctx.output`），报备后它拿上游路径去
校验（文件当然在）、并把它交给下游。**不需要改引擎一行代码**。

多帧：一帧一组命令，串在同一份脚本里（用户口径）
------------------------------------------------
上游给多帧时（选了文件夹 / 多个文件），为**每一帧**拼一组
`load + platesolve + save`，全塞进同一份 `.ssf`。

为什么不用"引擎逐帧各起一次 siril"：那要给引擎加一条"节点可被调用多次"的
新机制，而引擎是 12 个节点共用的，改动影响面大。串在一份脚本里零风险，
代价是中途某帧失败会整批停下（重跑时已解过的帧会因"已解算"被自动跳过，
不会白跑——见下一条）。

`-platesolve`（强制重解）默认关：关着时 siril 遇到**已经解算过**的帧会直接
跳过，所以"跑挂了一半再重跑"能接着做，不用从头来。

预判：解过的帧根本不进命令列表（v0.9.8，用户口径）
--------------------------------------------------
siril 虽然会跳过已解算帧的**解算**，但脚本里那条 `save` 照样执行 —— 文件还是
被**重写一次**（md5 变、内容不变）。本节点做的是就地覆盖，重写等于白碰一次
原素材。所以**动手之前先自己看一眼**（`is_solved()` 读 FITS 头的 `PLTSOLVD`
或 `CTYPE1=RA---*`）：解过的帧干脆不拼进命令列表，连 `save` 都不发。

- 只在**「强制重解」没勾**时预判；勾了就是用户明确要重来，全部照做。
- 读不到头（没装 astropy / 文件损坏）当"没解算过"，宁可多解一次也不漏活。
- 全都被跳过时返回空命令列表，改用 `ctx.extra["note"]` 说明"N 帧已解算，全跳过"，
  引擎按**成功**收尾（不报错、不中断整条流程）。
"""

import os
import re

from ...graphics.port_item import COLOR_FITS, GENERIC
from ...widgets.param_widgets import ParamSpec
from ..base import BaseNode
from ..base_node import CAT_STAR

# 星表候选（`-catalog=` 的合法值，实测文档口径）。
# 第一个是"自动"——不等于任何星表名，所以拼命令时要跳过它。
CATALOG_AUTO = "自动"
CATALOGS = [CATALOG_AUTO, "tycho2", "nomad", "gaia", "ppmxl",
            "brightstars", "apass"]

# --------------------------------------------------------------------------- #
# 从 siril 输出里抠解算结果（v0.9.24）
# --------------------------------------------------------------------------- #
# 解算成功后 siril 会打这么两行（**冒号是全角**，实测）：
#     焦距： 162.78 mm
#     像素尺寸： 2.90 µm
#
# ⚠️ 这两行的数字**必须取最后一条匹配**，不能取第一条：解算开始前它还会打
#     `使用图像中的焦距：160.00` / `使用图像中的像素尺寸：2.90`
# —— 那是"头里的初值"，不是解算结果。两处措辞都含「焦距：」「像素尺寸：」，
# 按出现顺序取最后一条正好是解算结果（它在日志里靠后）。
# 另外 `将焦距162.78和像素尺寸2.90保存为缺省值` 这句**没有冒号**，不会误match。
_RESULT_FOCAL_RE = re.compile(r"焦距[：:]\s*([0-9]+(?:\.[0-9]+)?)")
_RESULT_PIXEL_RE = re.compile(r"像素尺寸[：:]\s*([0-9]+(?:\.[0-9]+)?)")


class PlateSolveNode(BaseNode):

    node_type = "star/plate_solve"
    title = "星点解析"
    category = CAT_STAR

    # 第 5 项 False = 只画圆点、不画"图像"两个字（本节点输入输出都是图，
    # 名字写不写都懂；省下的横向空间给参数区）。
    inputs = [
        ("图像", COLOR_FITS, False, True, False),
    ]
    outputs = [
        ("图像", COLOR_FITS, True, False, False),
    ]

    params = [
        # 中心坐标：**在节点里显示成上下两行（赤经 / 赤纬）**，但仍是一个参数、
        # 一个值 —— 取出来是空格分隔的一串（`20:58:00 +44:20:00`），与传给
        # siril 的写法完全一致（见 `param_widgets._make_coord()`）。
        #
        # 为什么拆两行显示（v0.9.17，用户要求）：写成一串时文字宽 109px，
        # 而输入框可用宽只有 102px → **开头两个字符被裁掉**，用户看不见自己
        # 填了什么。标签列又缩不了（最长参数名要 72px，`LABEL_W`=76 只剩 4px），
        # 所以只能让它自己占两行。
        #
        # 格式两种都收：`20:58:00 +44:20:00` 或十进制度数 `314.5 +44.33`。
        # 两行都留空 = 用头里的 RA/DEC（Seestar 素材天生就有）。
        ParamSpec("中心坐标", "coord", default=""),
        # 焦距 / 像素尺寸：留空 = 用头里的 FOCALLEN / XPIXSZ；填了就覆盖。
        # 用 text 而不是 float：要能表达"留空"，float 控件表达不了。
        ParamSpec("焦距", "text", default="", suffix=" mm"),
        ParamSpec("像素尺寸", "text", default="", suffix=" µm"),
        ParamSpec("星表", "combo", default=CATALOG_AUTO, choices=CATALOGS),
        # 强制重解：关（默认）= 已解算过的帧跳过；开 = 重新解一遍。
        ParamSpec("强制重解", "check", default=False),
        # 不翻转：siril 默认会把"倒置"的图翻正（会改像素），开这个就不翻。
        ParamSpec("不翻转", "check", default=False),
    ]

    # 两侧端口都不画文字 → 参数区可以紧贴标题（v0.9.4 的机制）
    params_tight = True

    description = ("把图像与在线星表比对，解算出它在天上的坐标与朝向，"
                   "WCS 结果写回图像文件（就地覆盖，不产生新文件）")

    # ---------------------------------------------------------------- #
    # 取"这一轮要处理哪些帧"
    # ---------------------------------------------------------------- #
    def frames_of(self, ctx):
        """要处理的帧列表。

        多帧信息由上游「加载 FITS」塞进 `ctx.extra["frames"]`
        （见那边 `prepare()`）；拿不到就退回单帧（`first_input()`）。

        用 `ctx.extra` 而不是自己解析参数：这样"多帧怎么在节点之间传递"
        只有一个来源，将来换规范只改一处。
        """
        fs = ctx.extra.get("frames") if isinstance(ctx.extra, dict) else None
        if isinstance(fs, (list, tuple)) and fs:
            return [str(f) for f in fs if str(f).strip()]
        one = ctx.first_input()
        return [one] if one else []

    # ---------------------------------------------------------------- #
    # 参数 → 命令行片段（纯函数，便于单测）
    # ---------------------------------------------------------------- #
    @staticmethod
    def _number(text):
        """参数里填的数值 → float；留空 / 填了非数字返回 None。

        为什么要手动转：这两个参数用 `text` 控件（要能表达"留空"），
        值可能是空的、可能带空格。siril 那边只认真实数字，
        与其拼一个 `-focal=` 让 siril 报参数错，不如当作"没填"跳过。
        """
        s = str(text or "").strip()
        if not s:
            return None
        try:
            return float(s)
        except ValueError:
            return None

    def options(self, ctx):
        """把参数翻译成 `platesolve` 的命令行片段列表。

        拆出来单独一个方法，是因为"多帧时每一帧都要用同一份选项"——
        写在 `to_siril_command()` 里循环时容易漏掉某一帧的某个参数。
        """
        opts = []

        # 中心坐标：可留空（留空则用头里的 RA/DEC）。
        # **原样原样传给 siril**（不加引号）：siril 要的是 `20:58:00 +44:20:00`
        # 这种两段式写法，用 shlex 那样拆开它会当成两个参数。
        center = str(ctx.p("中心坐标", "") or "").strip()
        if center:
            opts.append(center)

        focal = self._number(ctx.p("焦距"))
        if focal is not None:
            opts.append("-focal=%g" % focal)

        pix = self._number(ctx.p("像素尺寸"))
        if pix is not None:
            opts.append("-pixelsize=%g" % pix)

        cat = str(ctx.p("星表", CATALOG_AUTO) or "").strip()
        if cat and cat != CATALOG_AUTO:
            opts.append("-catalog=%s" % cat)

        if bool(ctx.p("强制重解", False)):
            opts.append("-platesolve")
        if bool(ctx.p("不翻转", False)):
            opts.append("-noflip")
        return opts

    # ---------------------------------------------------------------- #
    # save 该写到哪（扩展名规则见模块文档，2026-10-10 真机实测）
    # ---------------------------------------------------------------- #
    # 这几个后缀（**必须小写**），siril 会原样使用 → 真·就地覆盖；
    # 其它后缀 / 没后缀，siril 一律在后面追加 `.fit`（写成另一个文件）。
    SAVE_KEEP_EXTS = (".fit", ".fits", ".fts")

    def save_paths(self, src):
        """这一帧的 `save` 怎么拼 —— 返回 `(交给 siril 的名字, 实际落盘路径)`。

        - 源名是小写 `.fit`/`.fits`/`.fts` → 两个都是**源路径本身**（就地覆盖）。
        - 其它（大写后缀 / `.tif` / `.png` / 没后缀…）→ 剥掉原后缀交给 siril
          （它补 `.fit`），**实际落盘 = `<主干>.fit`，不是原文件** —— 所以
          报备给引擎、传下游的路径都必须是它，否则下游读到的还是没有 WCS 的原图。

        为什么要分这两种（而不是像旧版那样一律剥扩展名）：旧写法只在源名正好
        是 `.fit` 时碰巧覆盖对了源文件，`.fits`/`.fts`/大写 都会静默写偏 ——
        原文件没解算，而原文件存在 → 引擎判成功。详见模块文档的实测表。
        """
        # ⚠️ **不能把整条路径转小写再判**（`str(src).lower().endswith(...)`）：
        # siril 是**大小写敏感**的，大写 `.FIT` 会被它写成 `.FIT.fit` ——
        # 转小写就把这种情况误判成"能就地覆盖"了，等于把要修的 bug 又带回来。
        # 只取扩展名本身跟**小写**名单比。
        stem, ext = os.path.splitext(str(src))
        if ext in self.SAVE_KEEP_EXTS:
            return src, src
        return stem, stem + ".fit"

    # ---------------------------------------------------------------- #
    # 预判：这一帧是不是已经解算过（v0.9.8）
    # ---------------------------------------------------------------- #
    @staticmethod
    def is_solved(path):
        """看一眼 FITS 头，判断这张图是不是已经解算过（有没有 WCS）。

        判据取两个（有一个就算"解过"）：
            `PLTSOLVD` 为真 —— siril / astrometry 解完都会写这个布尔卡；
            `CTYPE1` 里带 `RA---` —— 天球坐标系的标志（如 `RA---TAN-SIP`）。

        为什么要自己判、不交给 siril：siril 遇到已解算的帧确实会跳过**解算**，
        但脚本里紧跟着的那条 `save` 照样执行 —— 文件还是被**重写一次**
        （md5 变、内容不变）。本节点做的是"就地覆盖"，重写就等于白碰一次
        原素材，能避免就避免。所以**动手之前先自己看一眼**，解过的帧
        干脆不进命令列表（连 save 都不发）。

        读不到头（没装 astropy / 文件损坏 / 不是 FITS）一律当"没解算过"处理
        —— 宁可多解一次，也别把该干的活跳过。
        """
        try:
            from astropy.io import fits
        except ImportError:
            return False
        try:
            with fits.open(path, memmap=False) as hdul:
                h = hdul[0].header
        except Exception:                               # noqa: BLE001
            return False
        try:
            if bool(h.get("PLTSOLVD", False)):
                return True
        except Exception:                               # noqa: BLE001
            pass
        ctype1 = str(h.get("CTYPE1", "") or "").upper()
        return "RA---" in ctype1

    def _pending_frames(self, ctx):
        """从要处理的帧里挑出**还没解算过**的那些。

        返回 `(待解帧列表, 跳过的帧数)`。

        什么时候才预判：**「强制重解」没勾**的时候。勾了就是用户明确
        "不管解没解、给我重来一遍"，那就不预判、全部照做（与 siril 的
        `-platesolve` 语义一致，不多加新概念）。
        """
        frames = self.frames_of(ctx)
        if bool(ctx.p("强制重解", False)):
            return list(frames), 0
        todo = []
        skipped = 0
        for src in frames:
            if self.is_solved(src):
                skipped += 1
            else:
                todo.append(src)
        return todo, skipped

    # ---------------------------------------------------------------- #
    # 解算完：把焦距 / 像素尺寸抠出来，做成一行只读结果（v0.9.24）
    # ---------------------------------------------------------------- #
    @staticmethod
    def parse_result(lines):
        """从 siril 的**完整原始输出**里抠出解算结果。

        Returns:
            `{"focal": float, "pixel": float}` —— 抠不到的那一项不出现；
            一行都对不上就是空 dict。

        ⚠️ **取最后一条匹配**（不是第一条）：解算开始前 siril 会先打
        `使用图像中的焦距：160.00` / `使用图像中的像素尺寸：2.90`（那是**初值**），
        解算结果那两行在日志里更靠后。详见上面的正则注释。
        """
        text = "\n".join(str(x) for x in (lines or ()))
        out = {}
        for key, rx in (("focal", _RESULT_FOCAL_RE), ("pixel", _RESULT_PIXEL_RE)):
            hits = rx.findall(text)
            if not hits:
                continue
            try:
                out[key] = float(hits[-1])
            except (TypeError, ValueError):
                pass
        return out

    def after_run(self, ctx, lines, ok):
        """解算成功后，把结果做成一行的只读文本交给界面（v0.9.24）。

        用户口径（2026-10-10）：**不写回「焦距」「像素尺寸」两个输入框**。
        那两个框的身份是"给 siril 的覆盖值"，把解算结果写回去，等用户换成
        另一套不同焦距的素材时，旧值会被当成用户设定传下去 —— 反而添乱。
        所以只在节点上多显示一行只读的「解析结果」。

        写法：`ctx.extra["result"] = "焦距 162.78 mm ／ 像素 2.90 µm"`
        （引擎转成 `node_result` 信号，`NodeItem.set_result_text()` 画在节点上）

        抠不到（老版本 siril 措辞变了 / 输出被截断）就**什么都不做**：节点上
        不会出现那一行，但流程照常成功 —— 这属于"锦上添花"，不该拖垮流程。
        """
        if not ok:
            return None
        got = self.parse_result(lines)
        parts = []
        if "focal" in got:
            parts.append("焦距 %.2f mm" % got["focal"])
        if "pixel" in got:
            parts.append("像素 %.2f µm" % got["pixel"])
        if parts:
            ctx.extra["result"] = " ／ ".join(parts)
        return None

    # ---------------------------------------------------------------- #
    def to_siril_command(self, ctx):
        """生成"逐帧 load + platesolve + save"的命令列表。

        没有上游输入 → 返回空（引擎走本地分支，原样传下去，不报错）。

        单帧时就是三条命令；多帧时是 3×N 条。**就地覆盖**：
        `save` 的目标是这一轮读进来的那个文件本身。

        ★ v0.9.8 起**先做预判**（见 `is_solved()` / `_pending_frames()`）：
        已经解算过的帧不进来，连 `save` 都不发（免得白白重写一次原文件）。
        全都被跳过时返回**空命令列表**，并把这件事记进 `ctx.extra["solved_skip"]`
        与 `ctx.extra["note"]`，让引擎当作**成功**收尾、日志里说清楚。
        """
        all_frames = self.frames_of(ctx)
        if not all_frames:
            return []

        frames, skipped = self._pending_frames(ctx)

        # 全都被跳过：没有命令可发。把产物路径照常报给下游，然后**提前返回**，
        # 别让引擎去跑一份空脚本（`ssf_generator.build()` 命令数为 0 会抛错）。
        if not frames:
            ctx.extra["frames"] = list(all_frames)
            ctx.extra["output_path"] = all_frames[-1]
            ctx.extra["solved_skip"] = skipped
            ctx.extra["note"] = ("%d 帧已经解算过，全部跳过（要重来请勾「强制重解」）"
                                 % skipped)
            return []
        if skipped:
            ctx.extra["solved_skip"] = skipped

        opts = self.options(ctx)
        cmds = []
        landed = []                                  # 每帧**真实**落盘路径
        for src in frames:
            cmds.append(("load", src))
            cmds.append(("platesolve",) + tuple(opts) if opts
                        else ("platesolve",))
            # 小写 FITS 后缀 → 给 siril 原路径，它写回原文件（就地覆盖）；
            # 其它后缀 → 去掉原后缀交给它（它补 .fit），实际落盘是 `<主干>.fit`。
            # 规则与理由见 `save_paths()` 与模块文档的实测表。
            target, real = self.save_paths(src)
            cmds.append(("save", target))
            landed.append(real)

        # 报备"产物实际在哪"：就地覆盖时引擎分配的路径永远不会存在，
        # 不说的话它会把一次成功的解算判成失败。
        # 多帧时报最后一帧——引擎只认一个路径做校验/给下游；
        # 完整列表放 `ctx.extra["frames"]` 让下游自己去遍历。
        # ⚠️ 报给下游的必须是**真实落盘**的路径：源名不是小写 FITS 后缀时
        # siril 写的是另一个 `<主干>.fit`，还报原路径的话下游读到的没 WCS。
        real_of = dict(zip(frames, landed))
        solved_paths = [real_of.get(f, f) for f in all_frames]
        ctx.extra["frames"] = solved_paths
        if len(all_frames) > 1:
            ctx.extra["solved_frames"] = solved_paths
        ctx.extra["output_path"] = landed[-1]

        notes = []
        if skipped:
            notes.append("跳过 %d 帧（已解算过），本次解算 %d 帧"
                         % (skipped, len(frames)))
        moved = [p for p in landed if p not in frames]
        if moved:
            notes.append("源名不是小写 FITS 后缀，解算结果另存为 %s"
                         % os.path.basename(moved[-1]))
        if notes:
            ctx.extra["note"] = "；".join(notes)
        return cmds

    # ---------------------------------------------------------------- #
    def process(self, ctx):
        """本地分支：**只在"所有帧都已解算、一帧都不用解"时会被走到**。

        怎么走到这里的：`to_siril_command()` 发现没有一帧需要解算，返回了
        **空命令列表** → 引擎认为"这节点不用外部软件" → 转 `_run_local()`，
        而 `_run_local()` 第一顺位就是调本方法。

        必须覆写它的原因：不覆写的话 `_run_local()` 会走到**打桩分支**
        （有输入就 `shutil.copyfile` 到 `ctx.output`）—— 那会凭空多出一个
        文件，正好跟"不产生新文件"的初衷相反。

        这里什么都不写，只把上游产物路径原样交给下游，并留一句日志说明
        为什么没干活。返回路径 → 引擎把 `ctx.output` 换成它。
        """
        src = ctx.extra.get("output_path") or ctx.first_input()
        if not src:
            return None
        ctx.output = src
        ctx.extra.setdefault(
            "note", "%d 帧已经解算过，全部跳过（要重来请勾「强制重解」）"
                    % int(ctx.extra.get("solved_skip") or 0))
        return src

    # ---------------------------------------------------------------- #
    def validate(self):
        """参数自检：只拦"填了但填错"的情况，留空一律放行。"""
        for name in ("焦距", "像素尺寸"):
            raw = str(self.default_params().get(name, "") or "").strip()
            if raw and self._number(raw) is None:
                return "%s 只能是数字（也可以留空，留空就用图像头里的值）" % name
        return None
