# -*- coding: utf-8 -*-
"""测光法色彩校准 —— 拿星表里恒星的已知颜色，反推这张图的白平衡（siril `pcc`）。

做什么
------
把画面里的恒星跟星表比对：每颗星在星表里有确定的颜色（B-V 或有效温度），
我们在图上量出它的 R/G/B 比例，两者一比就能反推出"这张图的三个通道差了多少"，
于是给出一组校正系数（K0/K1/K2），把白平衡拉到物理正确的位置。

跟"凭眼睛调饱和度/色温"的区别：它不靠主观判断，只要星表和解析准，结果就可复现。

siril 命令（**本机 1.4.4 的 `help pcc` 原文，不是猜的**）
---------------------------------------------------------
    pcc [-limitmag=[+-]] [-catalog=] [-bgtol=lower,upper]
    Run the Photometric Color Correction on the loaded plate-solved image.

原文对三个选项的说明：

- `-limitmag=`：极限星等由视场大小**自动算**，可以传 `+offset` / `-offset`
  微调，也可以直接给一个绝对星等值；
- `-catalog=`：默认 NOMAD；可选 `apass` / `localgaia` / `gaia`；
  本地装了 NOMAD 时可用 `-catalog=nomad` 强制走远程全量版；
- `-bgtol=lower,upper`：背景参考的外点容差（单位 σ），默认 **-2.8 / +2.0**。

### ★ 两个硬前提（官方文档 + 命令说明都写明）

1. **图必须已经解算过**（有 WCS）。命令说明第一句就是 "plate-solved image"。
   没解算的图 pcc 直接报错 —— 所以本节点在动手前先自己看一眼
   （`fits_util.wcs_state()`），**确认没解算**的帧跳过（用户 2026-10-28 拍板的口径：
   "跳过并在日志点名"，而不是让一帧把整批拖挂、也不是偷偷替用户去联网解算）；
   "读不到头"的帧不跳，交给 siril 报错（原因见 `_pending_frames()` 的说明）。
2. **图必须是未拉伸的线性图**。文档原话是"calibration of the colors by photometry
   must imperatively be carried out on a linear image whose histogram was not yet
   stretched. Otherwise, the photometric measurements will be wrong"。这条**没法**
   可靠地自动检测（拉伸过的图也能被读成"值域正常"），所以写在节点的
   `description` 里提醒，不做拦截。

就地覆盖（用户口径）
--------------------
`save` 的目标是这一轮读进来的那个文件本身，跑完目录里文件数不变，
只是像素值和白平衡被改过。⚠️ 上游「加载 FITS」**不存副本**，直接把用户选的
原素材路径传下来 —— 所以就地覆盖**碰的就是原始素材本体**（多帧时逐帧都覆盖）。

不是小写 FITS 后缀的源（`.tif` / 大写 `.FITS` / 没后缀）会被 siril 写成
`<主干>.fit`，那时**落盘路径不是原文件** —— 报给引擎和下游的必须是真实那份，
规则与理由见 `nodes/fits_util.py::save_targets()`。

多帧：一帧一组命令，串在同一份脚本里
------------------------------------
上游给多帧时，为**每一帧**拼一组 `load + pcc + save`，全塞进同一份 `.ssf`。
理由与「星点解析」相同：引擎是"一个节点一份脚本、一份产物"的模型，
让引擎逐帧各起一次 siril 要给引擎加新机制，影响面太大；串在一份脚本里零风险。

⚠️ 代价：中途某帧 pcc 失败（星太少 / 星表查不到 / 网络断）会整批停下，
前面已经校准过的帧**已经落盘**（pcc 是就地覆盖，不会回滚）。

为什么不解析 pcc 的结果
-----------------------
「星点解析」会把焦距/像素尺寸抠出来显示在节点上，是因为有**真实日志**可以照抄。
pcc 的输出（`Applying aperture photometry to 433 stars` / `K0: 0.843 (deviation: 0.140)`
这几行）来自**英文文档**，而这台机器的 siril 是中文界面（`platesolve` 打的是
"使用图像中的焦距：…"），实际措辞没实测过。凭文档猜正则，猜错了就是"节点上
永远不出现那一行"，用户还以为是代码坏了。所以本节点**不做结果解析**，
要看系数请展开运行日志。将来拿到真实 pcc 日志再补，不猜。
"""

import os

from ...graphics.port_item import COLOR_FITS
from ...widgets.param_widgets import ParamSpec
from ..base import BaseNode
from ..base_node import CAT_COLOR
from ..fits_util import save_targets, wcs_state

# `-catalog=` 的合法值，来自本机 `help pcc` 原文。
# 第一项是"不说这个选项" —— 不传 `-catalog=` 时 siril 用 NOMAD。
CATALOG_AUTO = "自动（NOMAD）"
CATALOGS = [CATALOG_AUTO, "APASS", "Gaia（远程）", "Gaia（本地）",
            "NOMAD（强制远程）"]

# 显示名 → 传给 siril 的值（"自动"不在表里 = 不拼这个选项）
_CAT_ARG = {
    "APASS": "apass",
    "Gaia（远程）": "gaia",
    "Gaia（本地）": "localgaia",
    "NOMAD（强制远程）": "nomad",
}


class PhotometricCCNode(BaseNode):

    node_type = "color/photometric_cc"
    title = "测光法色彩校准"
    category = CAT_COLOR

    # 第 5 项 False = 只画圆点、不画"图像"两个字（两侧都是图，写不写都懂）
    inputs = [
        ("图像", COLOR_FITS, False, True, False),
    ]
    outputs = [
        ("图像", COLOR_FITS, True, False, False),
    ]

    params = [
        # 星表：默认不传 -catalog=，让 siril 自己用 NOMAD。
        ParamSpec("星表", "combo", default=CATALOG_AUTO, choices=CATALOGS),
        # 极限星等：留空 = 按视场自动算；可填 +2 / -1（偏移）或 12.5（绝对值）。
        # 用 text 不用 float：要能表达"留空"，而 `+2` 这种带符号偏移
        # 用 float 控件也表达不出来（会被当成 2）。
        ParamSpec("极限星等", "text", default="",
                  placeholder="留空自动；可填 +2 / -1 / 12.5"),
        # 背景容差：留空 = siril 默认 -2.8,2.0
        ParamSpec("背景容差", "text", default="",
                  placeholder="留空默认 -2.8,2.0"),
    ]

    # 两侧端口都不画文字 → 参数区可以紧贴标题
    params_tight = True

    needs_siril = True

    description = ("按星表里恒星的已知颜色反推白平衡（siril pcc）。"
                   "要求图像已解算过、且是未拉伸的线性图；结果就地覆盖原图")

    # ---------------------------------------------------------------- #
    # 取"这一轮要处理哪些帧"
    # ---------------------------------------------------------------- #
    def frames_of(self, ctx):
        """要处理的帧列表。

        多帧信息由上游「加载 FITS」塞进 `ctx.extra["frames"]`
        （见那边 `prepare()`，跨节点由引擎白名单 `PASS_KEYS` 带过来）；
        拿不到就退回单帧（`first_input()`）。

        用 `ctx.extra` 而不是自己解析参数：这样"多帧怎么在节点之间传递"
        只有一个来源，将来换规范只改一处。
        """
        fs = ctx.extra.get("frames") if isinstance(ctx.extra, dict) else None
        if isinstance(fs, (list, tuple)) and fs:
            return [str(f) for f in fs if str(f).strip()]
        one = ctx.first_input()
        return [one] if one else []

    def _pending_frames(self, ctx):
        """从要处理的帧里挑出**能做的**（已解算的那些）。

        返回 `(待校准帧列表, 跳过的帧数)`。

        为什么跳过的是"没解算"的：pcc 第一句就是 "on the loaded plate-solved
        image"，没有 WCS 就没有"这颗星在星表里的哪个位置"可对，做不了。
        用户 2026-10-28 的口径：**跳过并在日志点名**，别让一帧把整批拖挂，
        也别偷偷替用户去联网解算（那是「星点解析」节点的活）。

        ⚠️ 只跳 **`wcs_state() is False`（确认没有 WCS）** 的帧。
        "读不到头"（`.tif` / `.png` / 文件不在 / 头坏了 → `None`）**不跳**，
        照做让 siril 去报错：那类情况可能是我们读不了而 siril 读得动，
        静默跳过就成了"程序假装干完了"，用户看不出问题在哪。
        """
        frames = self.frames_of(ctx)
        todo, skipped = [], 0
        for src in frames:
            if wcs_state(src) is False:
                skipped += 1
            else:
                todo.append(src)
        return todo, skipped

    # ---------------------------------------------------------------- #
    # 参数 → 命令行片段（纯函数，便于单测）
    # ---------------------------------------------------------------- #
    @staticmethod
    def _clean(text):
        """参数值 → 去掉首尾空白的字符串（留空返回空串）。"""
        return str(text or "").strip()

    def options(self, ctx):
        """把参数翻译成 `pcc` 的命令行片段列表。

        拆成单独方法：多帧时每一帧都要用同一份选项，写在循环里容易漏掉某一帧。
        任何一项留空/不合法都**不拼**，让 siril 用它自己的默认值 ——
        比拼一个它看不懂的参数、整条流程报错要好。
        """
        opts = []

        mag = self._clean(ctx.p("极限星等", ""))
        if mag:
            # `+2` / `-1` / `12.5` 都原样交给 siril（它认这三种写法）
            opts.append("-limitmag=%s" % mag)

        cat = self._clean(ctx.p("星表", CATALOG_AUTO))
        arg = _CAT_ARG.get(cat)
        if arg:
            opts.append("-catalog=%s" % arg)

        tol = self._clean(ctx.p("背景容差", ""))
        if tol:
            # 去掉可能的空格：`-2.8, 2.0` 里的空格会被 siril 当成参数分隔
            opts.append("-bgtol=%s" % tol.replace(" ", ""))

        return opts

    # ---------------------------------------------------------------- #
    def to_siril_command(self, ctx):
        """生成"逐帧 load + pcc + save"的命令列表。

        没有上游输入 → 返回空（引擎走本地分支，原样传下去，不报错）。

        单帧时三条命令；多帧时 3×N 条。**就地覆盖**：`save` 的目标是这一轮
        读进来的那个文件本身。

        已经解算过的帧才进来（见 `_pending_frames()`）。全都做不了时返回
        **空命令列表**，并把原因记进 `ctx.extra["note"]`，让引擎按**成功**收尾
        —— 用户要的是"整条流程继续走"，不是"一帧没解算就报警"。
        """
        all_frames = self.frames_of(ctx)
        if not all_frames:
            return []

        frames, skipped = self._pending_frames(ctx)

        # 全都做不了：没有命令可发。产物路径照常报给下游，然后**提前返回**，
        # 别让引擎去跑一份空脚本（命令数为 0 会抛错）。
        if not frames:
            ctx.extra["frames"] = list(all_frames)
            ctx.extra["output_path"] = all_frames[-1]
            ctx.extra["unsolved_skip"] = skipped
            ctx.extra["note"] = ("%d 帧都还没有解算过，全部跳过"
                                 "（先用「星点解析」）" % skipped)
            return []
        if skipped:
            ctx.extra["unsolved_skip"] = skipped

        opts = self.options(ctx)
        cmds = []
        landed = []                                  # 每帧**真实**落盘路径
        for src in frames:
            cmds.append(("load", src))
            cmds.append(("pcc",) + tuple(opts) if opts else ("pcc",))
            # 小写 FITS 后缀 → 给 siril 原路径（就地覆盖）；其它 → 它补 `.fit`，
            # 实际落盘是 `<主干>.fit`。规则见 `fits_util.save_targets()`。
            target, real = save_targets(src)
            cmds.append(("save", target))
            landed.append(real)

        # 报备"产物实际在哪"：就地覆盖时引擎分配的路径永远不会存在，
        # 不说的话它会把一次成功的校准判成失败。
        # 多帧时报最后一帧（引擎只认一个路径做校验/给下游）；
        # 完整列表放 `ctx.extra["frames"]` 让下游自己遍历。
        real_of = dict(zip(frames, landed))
        ctx.extra["frames"] = [real_of.get(f, f) for f in all_frames]
        ctx.extra["output_path"] = landed[-1]

        notes = []
        if skipped:
            notes.append("跳过 %d 帧（未解算），本次校准 %d 帧"
                         % (skipped, len(frames)))
        moved = [p for p in landed if p not in frames]
        if moved:
            notes.append("源名不是小写 FITS 后缀，校准结果另存为 %s"
                         % os.path.basename(moved[-1]))
        if notes:
            ctx.extra["note"] = "；".join(notes)
        return cmds

    # ---------------------------------------------------------------- #
    def process(self, ctx):
        """本地分支：**只在"一帧都做不了"时会被走到**。

        怎么走到这里的：`to_siril_command()` 发现没有一帧已解算，返回了
        **空命令列表** → 引擎认为"这节点不用外部软件" → 转 `_run_local()`，
        而它的第一顺位就是调本方法。

        必须覆写：不覆写的话 `_run_local()` 会掉进**打桩分支**
        （有输入就 `shutil.copyfile` 到 `ctx.output`）—— 凭空多出一个文件，
        正好跟"不产生新文件、就地覆盖"的初衷相反。

        这里什么都不写，只把上游产物路径原样交给下游，并留一句日志说明
        为什么没干活。返回路径 → 引擎把 `ctx.output` 换成它。
        """
        src = ctx.extra.get("output_path") or ctx.first_input()
        if not src:
            return None
        ctx.output = src
        ctx.extra.setdefault(
            "note", "%d 帧都还没有解算过，全部跳过（先用「星点解析」）"
                    % int(ctx.extra.get("unsolved_skip") or 0))
        return src

    # ---------------------------------------------------------------- #
    @classmethod
    def _check_values(cls, mag, tol):
        """纯函数：检查两项文本参数，没问题返回 None，有问题返回一句人话。

        跟 `validate()` 分开写的原因：引擎目前还没有调用 `validate()` 的地方
        （它是个预留钩子），自检脚本要能**直接喂非法值**验这段逻辑，
        不能只能靠"改默认值"来测。
        """
        mag = cls._clean(mag)
        if mag:
            try:
                float(mag.lstrip("+"))
            except ValueError:
                return ("极限星等 只能是数字，可带 + / - 前缀"
                        "（如 +2、-1、12.5；也可以留空，留空按视场自动算）")

        tol = cls._clean(tol)
        if tol:
            parts = [x.strip() for x in tol.split(",")]
            if len(parts) != 2:
                return "背景容差 要写成「下限,上限」两段（如 -2.8,2.0；留空用默认）"
            for x in parts:
                try:
                    float(x)
                except ValueError:
                    return "背景容差 的上下限都必须是数字（如 -2.8,2.0）"
        return None

    def validate(self):
        """参数自检：只拦"填了但填错"的情况，留空一律放行。"""
        d = self.default_params()
        return self._check_values(d.get("极限星等", ""), d.get("背景容差", ""))
