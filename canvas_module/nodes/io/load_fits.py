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

v0.9.24（阶段三十三）改了哪些（用户要求）
----------------------------------------
**连那一句 `load` 也不发了 —— 本节点不再启动 siril。**

原话：「我看到你多次从头调用 siril？调用流程能不能优化？」
那一句 load 的产物谁也拿不到（下游节点各自的脚本里都会重新 load），
等于白起一次进程、白读一遍盘，日志里还多出一整个节点的输出。
现在 `to_siril_command()` 恒返回空 → 引擎走**本地分支**，由 `process()`
把素材路径交给下游。

⚠️ `process()` 必须覆写：本地分支的第一顺位就是它，不覆写会掉进打桩分支
（`shutil.copyfile`）凭空多出一个副本文件。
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
        """**本节点不调 siril** —— 永远返回空列表（v0.9.24 起）。

        以前这里返回 `load "素材"` 一行，于是引擎为了这一句 load 就**单独启动
        一次 siril**：零点几秒的启动 + 把几十 MB 的素材读进一个马上要退出的
        进程，而这份"加载"的产物**谁也拿不到** —— 每个下游节点在自己的脚本里
        都会重新 `load` 一遍（进程之间不共享内存，见引擎文档）。

        用户 2026-10-10 在日志里点出了这次"白启"：「我看到你多次从头调用
        siril？调用流程能不能优化？」。现在返回空 → 引擎走**本地分支**，
        由下面的 `process()` 把素材路径直接交给下游。

        省下的：一次进程启动、一次读盘，以及日志里整整一个节点的噪音。
        行为不变的：`ctx.output` 仍然指向用户选的那张素材本身，下游照旧直接读它。
        """
        return []

    def process(self, ctx):
        """本地分支：把**素材路径**原样交给下游（不写任何文件）。

        为什么必须覆写它（不是可选的美化）：`to_siril_command()` 返回空会让
        引擎转到本地分支，而本地分支的第一顺位就是 `process()` —— 不覆写的
        话会掉进**打桩分支**（有输入就 `shutil.copyfile`），凭空多出一个副本文件，
        与"不产生过程文件"的初衷正相反。

        Returns:
            素材路径（字符串）；没选素材时 None（引擎按"没东西可传"收尾）。
        """
        fs = self.frames(ctx)
        src = fs[0] if fs else ""
        if not src:
            return None

        ctx.output = src
        # 报备"产物实际在哪"（下游与引擎的产物校验都看它）+ 声明本轮不写文件
        ctx.extra["output_path"] = src
        ctx.extra["no_output_file"] = True

        # 引擎优先显示 `ctx.extra["note"]` 当这一步的说明；不给的话界面只会
        # 干巴巴来一句"本地处理完成"，看不出加载了哪份素材、几帧。
        if len(fs) > 1:
            ctx.extra["note"] = ("已选中 %d 帧（第 1 帧 %s，多帧由下游节点处理）"
                                 % (len(fs), os.path.basename(src)))
        else:
            ctx.extra["note"] = "已加载 %s" % os.path.basename(src)
        return src

    # ---------------------------------------------------------------- #
    def validate(self):
        return None
