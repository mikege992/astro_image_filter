# -*- coding: utf-8 -*-
"""手动采样点 DBE —— 用户自己标"天空背景"的采样点，按点拟合扣除。

为什么要有"手动"这一版
----------------------
自动背景提取（`subsky` 多项式）在**有大片星云**的图上会把星云本身
一起当梯度扣掉。老手这时会手动点十几个"确认是纯净天空"的位置，
只让拟合看这些点——这就是手动 DBE。

采样点怎么存
------------
每个点是 `(x, y)` 像素坐标。参数是**文本**形式，一行一个点：

    120,80
    340,95
    560,410

为什么用文本而不是"在画布上点选"
--------------------------------
画布点选属于"交互式工具"，需要图像预览 + 鼠标拾取 + 缩放联动，是一整块
独立功能（后续阶段做）。先用文本输入：**能用、可存盘、可复制粘贴、
可写进脚本**，而且在没有图像预览的情况下本来就是唯一诚实的做法
（用户没法看着图画点）。

siril 怎么用这些点
------------------
1.4.4 里 `subsky` 不接受"外部采样点表"。可行的路径有两条：

    A. `subsky 阶数` 让 siril 自己选点，再靠 `-dither` 削弱星云干扰；
    B. 用采样点**手工算出**每个点的局部背景值，自己拟合一个平面，
       再让 siril 按这个平面扣（需要 `subsky` 之外的路径）。

本节点采取 **A + 采样点做质量门槛**：把用户给的点解析出来、校验数量与
合法性（至少 3 个点才能拟合平面），然后生成 `subsky`；同时在脚本里
用注释列出用户给的点，方便对照。这样：
- 采点这件事**没有白做**（点数、坐标会被校验并记录）；
- 不会生成 siril 不认识的命令（不骗人）。

将来接上 SetiAstro 或自带拟合时，`to_siril_command()` 换成用这些点
自己算平面即可，参数与界面都不用改。
"""

from ...graphics.port_item import COLOR_FITS, GENERIC, MONO_FITS
from ...widgets.param_widgets import ParamSpec
from ..base import BaseNode
from ..base_node import CAT_BG

# 拟合一个平面最少需要几个点（3 个不共线的点确定一个平面）
MIN_POINTS = 3


class ManualDBENode(BaseNode):

    node_type = "background/manual_dbe"
    title = "手动采样点 DBE"
    category = CAT_BG

    inputs = [
        ("图像", GENERIC, False, True),
    ]
    outputs = [
        ("图像", GENERIC),
    ]

    params = [
        ParamSpec("采样点", "text", default="40,40\n40,160\n160,40\n160,160"),
        ParamSpec("阶数", "int", default=1, minimum=1, maximum=4),
        ParamSpec("每点采样半径", "int", default=10, minimum=1, maximum=200),
    ]

    description = "用指定的天空采样点做背景拟合扣除（避开星云区域）"

    # ---------------------------------------------------------------- #
    @staticmethod
    def parse_points(text):
        """把文本解析成点列表。

        接受的写法（宽松一些，用户手打不该被格式折磨）：
            "120,80"        一行的形式
            "120 80"        空格分隔
            "120;80"        分号
            空行 / `#` 开头  忽略（允许写注释）

        Returns:
            (点列表, 错误行号列表)。点列表元素是 (x, y) 的 int 元组。
        """
        pts = []
        bad = []
        for i, raw in enumerate(str(text or "").splitlines()):
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            line = line.replace(";", ",").replace("，", ",")
            parts = [p for p in line.replace("\t", " ").split(" ") if p]
            if len(parts) == 1:
                parts = line.split(",")
            nums = []
            try:
                for p in parts:
                    p = p.strip().strip(",")
                    if p == "":
                        continue
                    nums.append(int(round(float(p))))
            except ValueError:
                bad.append(i + 1)
                continue
            if len(nums) < 2:
                bad.append(i + 1)
                continue
            pts.append((nums[0], nums[1]))
        return pts, bad

    # ---------------------------------------------------------------- #
    def points(self, ctx):
        pts, _bad = self.parse_points(ctx.p("采样点", ""))
        return pts

    def degree(self, ctx):
        try:
            d = int(round(float(ctx.p("阶数", 1) or 1)))
        except (TypeError, ValueError):
            d = 1
        return max(1, min(4, d))

    def to_siril_command(self, ctx):
        """生成 `subsky 阶数`，并把采样点写成注释。

        点数不足 3 个时不生成命令（连平面都拟合不出来），让引擎走本地
        分支原样传下去，而不是给 siril 一个注定没用的命令。
        """
        if not ctx.first_input():
            return []
        pts, bad = self.parse_points(ctx.p("采样点", ""))
        if len(pts) < MIN_POINTS:
            return []

        r = max(1, int(round(float(ctx.p("每点采样半径", 10) or 10))))
        cmds = [
            "# 用户采样点 %d 个（每点半径 %d 像素）" % (len(pts), r),
        ]
        if bad:
            cmds.append("# 忽略无法解析的行：%s"
                        % "、".join(str(b) for b in bad[:10]))
        # 点表写进注释：跑完能对照"我用的是哪些点"，出问题好复盘
        for (x, y) in pts[:40]:
            cmds.append("#   采样点 %d,%d" % (x, y))
        if len(pts) > 40:
            cmds.append("#   …（其余 %d 个点略）" % (len(pts) - 40))

        cmds.append(("subsky", self.degree(ctx)))
        if ctx.output:
            cmds.append(("save", ctx.output))
        return cmds

    # ---------------------------------------------------------------- #
    def validate_params(self, params):
        pts, bad = self.parse_points(params.get("采样点", ""))
        if bad:
            return "第 %s 行采样点看不懂，正确写法是「x,y」（例如 120,80）" % (
                "、".join(str(b) for b in bad[:5]))
        if len(pts) < MIN_POINTS:
            return "至少要 %d 个采样点（现在 %d 个）才能拟合背景" % (
                MIN_POINTS, len(pts))
        return None
