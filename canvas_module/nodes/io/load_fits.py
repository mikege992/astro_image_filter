# -*- coding: utf-8 -*-
"""加载 FITS —— 流程的源头节点。

做什么
------
从磁盘读一帧 FITS，输出"这个文件的路径"，供下游节点使用。

为什么输出的是**路径**而不是像素
--------------------------------
本模块的执行引擎是"每个节点起一次 siril、产物落盘再给下一个节点读"的
模式（用户口径）。所以节点之间传的是**文件路径**，不是内存里的数组——
这样单节点可重跑、日志按节点切分、出错点一目了然。
将来若要支持"内存直传"（少写几次盘），改的也只是引擎的分支，
节点这一层的签名（返回命令列表）不用动。

siril 命令（**1.4.4 实测**）
-----------------------------
    load "D:/work/a.fit"        ← 路径必须是正斜杠 + 引号，否则中文/空格路径会挂

为什么还要 `cd`：引擎生成的脚本第一行就 `cd "过程目录"`，让脚本里的相对
路径都相对它；本节点仍写**绝对路径**，避免用户手工改脚本时踩坑。
"""

from ...graphics.port_item import COLOR_FITS, GENERIC, MONO_FITS
from ...widgets.param_widgets import ParamSpec
from ..base import BaseNode
from ..base_node import CAT_IO


class LoadFitsNode(BaseNode):

    node_type = "io/load_image"
    title = "加载 FITS"
    category = CAT_IO

    inputs = [
        # 输入是"路径来源"（例如上游有节点产出路径文本），可选；
        # 为空时读参数里的「文件路径」。
        ("文件路径", GENERIC, False, False),
    ]
    outputs = [
        # 输出类型用 GENERIC（灰）而不是 MONO/COLOR：
        # FITS 的通道数要读了 header 才知道，标成单通道或彩色都可能骗人。
        ("图像", GENERIC),
    ]

    params = [
        ParamSpec("文件路径", "text", default=""),
        ParamSpec("帧序号", "int", default=0, minimum=0, maximum=9999),
        ParamSpec("读取为当前图像", "check", default=True),
    ]

    description = "从磁盘读取一帧 FITS 图像，输出其文件路径供下游节点使用"

    # ---------------------------------------------------------------- #
    def source_path(self, ctx):
        """找出这一轮该加载哪个文件。

        优先用上游给的路径（连线接进来的），没有才用参数里填的。
        为什么这个优先级：连线是"用户画出来的意图"，参数只是兜底；
        两者冲突时连线的意图更新（用户刚改的动作）。
        """
        p = ctx.first_input()
        if p:
            return p
        return str(ctx.p("文件路径") or "").strip()

    # ---------------------------------------------------------------- #
    def to_siril_command(self, ctx):
        """生成 `load "..."` 一行。

        siril 的 `load` 之后图像就进了内存，后续命令直接用，不需要再传路径。
        因此本节点的"产物"是**它加载进来的文件本身**（引擎会把
        `ctx.output` 记成一份副本路径，供下游节点读）。

        没有任何可用路径时返回空列表 → 引擎走本地分支生成占位图，
        让整条流程在"还没选文件"的状态下也能跑通（便于验证拓扑排序）。
        """
        src = self.source_path(ctx)
        if not src:
            return []

        cmds = [("load", src)]

        # 帧序号 > 0：从序列里挑第 N 帧再载入。
        # siril 的 `seq` 命令用于选帧：seq 0 表示"挑第 0 帧并载入内存"。
        # 1.4.4 实测 `seq 0` 不带文件名参数时作用于当前序列，因此要先
        # 把序列读进来（`link` / `convert` 那种重活本节点不做，交给校准时序
        # 节点），这里只支持"单文件 + 帧序号 0"的常见情形；
        # 序号 > 0 时给出注释而不是错误，让用户看到自己填了什么。
        idx = int(ctx.p("帧序号", 0) or 0)
        if idx > 0:
            cmds.append("# 帧序号 %d：当前为单文件模式，未做多帧抽取"
                        % idx)

        # 保存一份副本作为本节点产物：下游节点读它，而不是读用户的原始文件
        # （否则"改了参数重跑"会把用户的原图覆盖掉 —— 绝对不能发生）。
        if ctx.output:
            cmds.append(("save", ctx.output))
        return cmds
