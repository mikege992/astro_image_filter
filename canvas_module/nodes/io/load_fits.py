# -*- coding: utf-8 -*-
"""加载 FITS —— 流程的源头节点。

做什么
------
让用户用**一个「导入素材」按钮**（弹系统选择框）挑素材：
    - 选**单个文件**  → 单帧引入；
    - 选**多个文件**  → 多帧（批量/序列）引入；
    - 选**一整个文件夹** → 往**里递归**找所有子文件夹里的图像，多帧引入。
然后把选中的素材路径交给下游节点。

为什么输出的是**路径**而不是像素
--------------------------------
本模块的执行引擎是"每个节点起一次 siril、产物落盘再给下一个节点读"的
模式（用户口径）。所以节点之间传的是**文件路径**，不是内存里的数组——
这样单节点可重跑、日志按节点切分、出错点一目了然。
将来若要支持"内存直传"（少写几次盘），改的也只是引擎的分支，
节点这一层的签名（返回命令列表）不用动。

参数「导入素材」为什么值存"换行分隔的路径列表"
----------------------------------------------
见 `widgets/param_widgets.py` 的模块文档：存盘层只认「参数名 → 值」的
字典，值必须是纯数据；路径列表拍成 `"a.fit\nb.fit"` 天然是字符串。
单帧就是只有一行的列表，**两种引入方式共用同一个形状**。

v0.9.2（阶段十一）改了哪些（用户要求）
--------------------------------------
1. **删掉左侧「文件路径」输入端口** —— 素材来源改成"用户在这个节点上选"，
   不再接受上游喂路径（一个"加载"节点被上游喂路径，语义上本来就绕）。
2. **输出端口只留圆点**（`show_label=False`）—— 这个节点永远只有一个输出，
   名字写不写都懂，省下的横向空间留给内容。
3. **控件重构**：去掉「文件路径」文本框 / 「帧序号」/「读取为当前图像」三个
   参数，只留一个「导入素材」按钮（+ 选择摘要 + 多帧缩略图条）。
4. **多帧也要能往下传**：单帧时 `ctx.output` 是该帧路径（与旧版一致，
   引擎逻辑一行没动）；多帧时**额外**往 `ctx.extra["frames"]` 塞整份路径列表，
   供下游（如「保存图像」）逐帧处理。**多帧在节点之间怎么表达还没有定论，
   本轮只把数据备好、不定规范**（用户明确要求先放一放）。

v0.9.7（阶段十六）改了哪些（用户要求）
--------------------------------------
**本节点不再产生过程文件副本**。原话：

> 「选好单帧或者多帧之后，不需要产生过程文件，把文件地址传递下去就行了，
>   原来说的每个节点必须产生过程文件的要求是不对的，
>   有些节点不产生过程文件也可以的」

旧做法（`load` + `save 副本`）换成了**只 load、把素材路径直接传下去**：
`ctx.output` 指向素材本身，并声明 `ctx.extra["no_output_file"] = True`
让引擎跳过产物存在性校验（见 `engine/workflow_engine.py` 那一段）。

所以过程目录里**不再有 `n01_加载_FITS.fit`**，下游读的就是用户的原素材。

siril 命令（**1.4.4 实测**）
-----------------------------
    load "D:/work/a.fit"        ← 路径必须是正斜杠 + 引号，否则中文/空格路径会挂

为什么还要 `cd`：引擎生成的脚本第一行就 `cd "过程目录"`，让脚本里的相对
路径都相对它；本节点仍写**绝对路径**，避免用户手工改脚本时踩坑。
"""

import os

from ...graphics.port_item import GENERIC
from ...widgets.param_widgets import ParamSpec
from ..base import BaseNode
from ..base_node import CAT_IO

# 递归找素材时认这些扩展名（大小写不敏感，见 `_looks_like_image`）
IMAGE_EXTS = (".fit", ".fits", ".fts", ".tif", ".tiff",
              ".png", ".jpg", ".jpeg")

# 文件选择框的过滤串（给 QFileDialog 用）
FILE_FILTER = ("图像文件 (*.fit *.fits *.fts *.tif *.tiff *.png *.jpg *.jpeg);;"
               "FITS (*.fit *.fits *.fts);;"
               "所有文件 (*)")


class LoadFitsNode(BaseNode):

    node_type = "io/load_image"
    title = "加载 FITS"
    category = CAT_IO

    # 没有输入端口（v0.9.2 起）：素材由本节点自己选，不接受上游喂路径。
    inputs = []
    outputs = [
        # 输出类型用 GENERIC（灰）而不是 MONO/COLOR：
        # FITS 的通道数要读了 header 才知道，标成单通道或彩色都可能骗人。
        # 第 5 项 False = **只画圆点、不画"图像"两个字**（用户要求）。
        ("图像", GENERIC, True, False, False),
    ]

    params = [
        ParamSpec("导入素材", "file", default="",
                  file_mode="both", file_filter=FILE_FILTER),
    ]

    # 参数区紧贴标题（v0.9.4，用户要求「导入素材 行位置往上放，贴着标题来」）：
    # 本节点两侧端口都不画文字（左边没输入口、右边唯一的口 show_label=False），
    # 端口那一行 24px 里空空如也 —— 参数区没必要在它下面等着，直接顶上去。
    # 端口圆点仍在原处（贴右边缘、与第一行参数并排），连线与命中不受影响。
    params_tight = True

    description = ("选择单个 / 多个文件或一个文件夹来加载；选文件夹会往里"
                   "递归找所有子文件夹里的图像（多帧按序列引入）")

    # ---------------------------------------------------------------- #
    # 素材路径解析
    # ---------------------------------------------------------------- #
    @staticmethod
    def _looks_like_image(path):
        """按扩展名粗判是不是图像文件（递归扫文件夹时用它筛）。"""
        return str(path).lower().endswith(IMAGE_EXTS)

    @staticmethod
    def scan_folder(folder, recursive=True):
        """扫一个文件夹，返回里面**全部图像文件**的路径（已排序）。

        为什么排序：序列的"第 1 帧"必须稳定。文件系统给的顺序在不同机器 /
        不同时刻可能不一样，同一份素材两次跑出不同结果是最难查的一类问题。

        为什么递归：用户口径是"往里递归找子文件夹"。深空素材常按
        `夜/滤镜/` 这类多层目录堆放，不递归就只能选中一层、还得手动重复几次。
        排序用**相对路径**（而不是文件名），这样 `LP/Light_0001.fit` 与
        `IRCUT/Light_0001.fit` 的相对次序稳定且符合人的目录直觉。
        """
        folder = str(folder or "")
        if not folder or not os.path.isdir(folder):
            return []
        out = []
        try:
            if recursive:
                for root, _dirs, names in os.walk(folder):
                    for nm in names:
                        p = os.path.join(root, nm)
                        if LoadFitsNode._looks_like_image(p):
                            out.append(p)
            else:
                for nm in os.listdir(folder):
                    p = os.path.join(folder, nm)
                    if os.path.isfile(p) and LoadFitsNode._looks_like_image(p):
                        out.append(p)
        except OSError:
            # 权限不足 / 盘符掉线等情况：能扫多少算多少，不抛——
            # 一个读不到的目录不该让整个节点崩掉。
            pass
        base = os.path.abspath(folder)
        out.sort(key=lambda p: os.path.relpath(os.path.abspath(p), base).lower())
        return out

    def frames(self, ctx):
        """把参数里的选择展开成**完整的帧路径列表**。

        单帧 → 长度 1 的列表；多帧 → 全部；选的是文件夹 → 递归扫出来。
        没选任何东西 → 空列表（引擎走本地分支生成占位图，与旧版行为一致）。
        """
        raw = str(ctx.p("导入素材") or "")
        picked = [ln.strip() for ln in raw.splitlines() if ln.strip()]
        out = []
        for p in picked:
            if os.path.isdir(p):
                out.extend(self.scan_folder(p, recursive=True))
            else:
                out.append(p)
        # 去重且保序：用户可能手改参数造出重复行
        seen = set()
        uniq = []
        for p in out:
            k = os.path.abspath(p) if p else p
            if k not in seen:
                seen.add(k)
                uniq.append(p)
        return uniq

    def source_path(self, ctx):
        """这一轮该加载哪个文件 = 序列里的**第 1 帧**。

        为什么是第 1 帧而不是"什么都不加载"：引擎当前是"一个节点一份脚本、
        一份产物"的模型，`ctx.output` 只能装一个路径。多帧的完整列表
        **同时**放进 `ctx.extra["frames"]`，让能逐帧处理的下游（保存图像）
        自己去遍历；不能逐帧处理的节点就只看到第 1 帧——行为与 v0.9.1 之前的
        "单文件模式"完全一致，不会把流程弄断。

        v0.9.7 起 `ctx.output` 就指到这个路径本身（不再有副本），
        见 `to_siril_command()`。
        """
        fs = self.frames(ctx)
        return fs[0] if fs else ""

    # ---------------------------------------------------------------- #
    def prepare(self, ctx):
        """把多帧列表挂到 `ctx.extra`。

        为什么用 `prepare()` 而不是只在 `to_siril_command()` 里做：
        引擎的调用顺序是 `prepare()` → `to_siril_command()`，
        而**本地分支（`process()`）不看命令**。把"这轮有哪些帧"写在
        `prepare()` 里，则命令分支与本地分支都能拿到同一份列表，
        不必各算一遍（算两遍早晚会算出不一样的结果）。
        """
        try:
            fs = self.frames(ctx)
        except Exception:                       # noqa: BLE001
            fs = []
        if len(fs) > 1:
            ctx.extra["frames"] = list(fs)
        return None

    def to_siril_command(self, ctx):
        """生成 `load "..."` 一行。

        siril 的 `load` 之后图像就进了内存，后续命令直接用，不需要再传路径。

        ★ v0.9.7 起：**不再存过程文件副本**（用户口径）
        -------------------------------------------------
        老做法是 `load` 完再 `save` 一份副本到过程目录，让下游读副本，
        为的是"下游写回原地时不会碰到用户的原图"。用户明确否定这条：
        「不需要产生过程文件，把文件地址传递下去就行了；原来说的每个节点
        必须产生过程文件的要求是不对的，有些节点不产生过程文件也可以的」。

        现在改成：**本节点的产物就是用户选的那张素材本身**。做法是
        ① `ctx.output` 指向它（引擎会把它交给下游）；
        ② 声明 `no_output_file`（引擎跳过"产物文件存不存在"的校验——
           本节点确实什么都没写）。

        副作用（已告知用户）：下游节点读的就直接是原始素材了。实测确认
        各处理节点都是"读入 → 处理 → 存**自己的新产物**"，唯一会写回原地的是
        「星点解析」（就地覆盖设计），也就是说去掉副本后它覆盖的对象从副本
        变成了原素材 —— 这正是用户上一轮明确要的行为（"就覆盖原素材"）。

        没有任何可用素材时返回空列表 → 引擎走本地分支生成占位图，
        让整条流程在"还没选文件"的状态下也能跑通（便于验证拓扑排序）。
        """
        src = self.source_path(ctx)
        if not src:
            return []

        cmds = [("load", src)]

        # 多帧时在脚本里留一行注释：用户打开脚本能看见"这个节点其实管着 N 帧"，
        # 而不是看到一句 load 以为只加载了一帧（诚实比好看重要）。
        n = len(ctx.extra.get("frames") or [])
        if n > 1:
            cmds.append("# 本节点选中 %d 帧；当前脚本只加载第 1 帧"
                        "（多帧处理由下游节点决定）" % n)

        # 产物 = 素材本身，不写任何文件（v0.9.7）
        ctx.extra["output_path"] = src
        ctx.extra["no_output_file"] = True
        return cmds

    # ---------------------------------------------------------------- #
    def validate(self):
        return None
