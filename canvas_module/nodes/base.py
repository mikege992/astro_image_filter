# -*- coding: utf-8 -*-
"""节点父类 —— 每个节点"是什么 + 怎么执行"的统一写法。

一句话
------
`BaseNode` 是一个**节点类**的父类：一个节点 = 一个类，类里写清
「它叫什么、有哪些输入输出、有哪些参数、执行时要跑哪些命令」。

和 `NodeSpec` 什么关系
---------------------
`NodeSpec`（`base_node.py`）是**一张说明书**（纯数据：名字、端口、参数列表）；
`BaseNode` 是**一个会干活的类**（说明书 + 执行时生成命令的方法）。

用大白话打比方：
    NodeSpec  = 「这道菜的菜单条目」（菜名、配料表、价格）
    BaseNode  = 「会做这道菜的厨师」（除了知道菜谱，还能真的下锅）

界面上要显示什么、拖进画布时造什么样的框，只读说明书就够了（所以工具箱
不必实例化任何节点）；而执行流程时引擎需要"命令"，只有厨师会写（所以
要有一个真正带方法的类）。

为什么 13 个节点要各写一个类
----------------------------
1. **命令不一样**：`subsky 2` 和 `crop 100 100 0 0` 是两种东西，一个
   大 if-else 会随节点增多迅速失控；
2. **参数不一样**：每个节点的参数名、类型、范围都不同，写在类里最直观；
3. **可以单独测**：`to_siril_command(ctx)` 是纯函数（给上下文、吐命令列表），
   不碰 Qt、不碰磁盘，写验证脚本极容易；
4. **加节点不改引擎**：引擎只调 `to_siril_command()`，加第 14 个节点
   不需要动 `engine/` 里任何一行。

子类要写什么
------------
最少只要两样：

    class MyNode(BaseNode):
        node_type = "crop/my_node"     # 全局唯一，只增不改
        title = "我的节点"
        category = CAT_CROP
        inputs = [("图像", MONO_FITS)]
        outputs = [("图像", MONO_FITS)]
        params = [ParamSpec("强度", "slider", default=0.5, minimum=0.0, maximum=1.0)]

        def to_siril_command(self, ctx):
            return [("mycmd", ctx.p("强度"), ctx.output)]

然后把它加进 `node_registry.py` 的 `NODE_CLASSES` 列表即可。

三个钩子
--------
    to_siril_command(ctx)  → 命令列表；返回空列表表示"不需要外部软件"
    process(ctx)           → 纯本地处理（不需要 siril 的节点写它）；返回产物路径
    validate()             → 参数自检；返回错误信息字符串，None 表示没问题

`ctx` 是 `engine.workflow_engine.NodeContext`，提供：
    ctx.index / ctx.name / ctx.params
    ctx.inputs（上游产物路径列表，按顺序）
    ctx.first_input() / ctx.p("参数名") / ctx.output / ctx.work_dir

命令写法（两种都行，混用也可以）
--------------------------------
    "load \"a.fit\""                字符串：原样一行（自己保证格式）
    ("load", "a.fit")               元组：自动加引号 / 转正斜杠（**推荐**）

本模块零 Qt 依赖（只 import `param_widgets.ParamSpec`，那是纯数据类），
可脱离 QApplication 导入——验证脚本依赖这点。
"""

from .base_node import NodeSpec


class BaseNode(object):
    """一个节点的父类（子类只需填类属性 + 覆写 `to_siril_command`）。

    类属性（子类必须给前四个，其余可省）
    ------------------------------------
        node_type    全局唯一标识，约定 `分类英文/动作`，如 `crop/basic_crop`。
                     **存盘与执行链的唯一键，只增不改**。
        title        界面上显示的中文名。
        category     所属分类，取 `base_node.CAT_*` 之一。
        inputs       输入端口表，元素 (名称, 数据类型[, 可多连][, 必需])。
        outputs      输出端口表，格式同上。
        params       `ParamSpec` 列表（完整声明）；默认空。
        description  一句话说明（工具提示 / 搜索用）。
        placeholder  True = 占位节点（工具箱标灰、不可拖）。
        needs_siril  True = 这个节点要调 siril（决定引擎走不走外部命令分支）。
        params_tight True = 参数区紧贴标题（不吃端口行那份空白）。见 `NodeSpec`。
        port_modes   `{参数名: {取值: 输入口序号}}`，声明每个模式用到哪几个口。见 `NodeSpec`。
    """

    # ---- 子类必须覆盖 ---- #
    node_type = ""
    title = ""
    category = ""
    inputs = ()
    outputs = ()

    # ---- 子类按需覆盖 ---- #
    params = ()
    description = ""
    placeholder = False
    needs_siril = True
    params_tight = False
    # 每个模式用到哪几个输入口（v0.9.32）。空 = 所有口始终有效。
    port_modes = {}
    # 宽度可变（v0.9.33）：0 = 常规 220；resizable = 右下角可拖宽。
    node_w = 0.0
    resizable = False

    # ------------------------------------------------------------------ #
    # 说明书
    # ------------------------------------------------------------------ #
    @classmethod
    def spec(cls):
        """产出这个节点的说明书（`NodeSpec`），交给注册表 / 工具箱消费。

        为什么由类算而不是手写一份：手写的话「类属性」和「说明书」两处
        容易改一处漏一处，节点一多必然对不上。这里只做一次翻译。
        """
        return NodeSpec(
            node_type=cls.node_type,
            title=cls.title,
            category=cls.category,
            inputs=list(cls.inputs),
            outputs=list(cls.outputs),
            params=list(cls.params),
            description=cls.description,
            placeholder=bool(cls.placeholder),
            params_tight=bool(cls.params_tight),
            port_modes=dict(getattr(cls, "port_modes", None) or {}),
            node_w=float(getattr(cls, "node_w", 0.0) or 0.0),
            resizable=bool(getattr(cls, "resizable", False)),
        )

    @classmethod
    def param_names(cls):
        """全部参数名（按声明顺序）。"""
        return [p.name for p in cls.params]

    @classmethod
    def default_params(cls):
        """参数默认值（参数名 → 值）。"""
        return {p.name: p.default for p in cls.params}

    # ------------------------------------------------------------------ #
    # 三个钩子（子类覆写）
    # ------------------------------------------------------------------ #
    def to_siril_command(self, ctx):
        """生成这个节点的 siril 命令列表。

        Args:
            ctx: `NodeContext`。

        Returns:
            list —— 元素是字符串（原样一行）或元组（`(命令名, 参数...)`）。
            **返回空列表表示这个节点不需要外部软件**（引擎走本地分支）。

        重要：本方法必须是**纯函数**——只看 `ctx` 里的东西，不读磁盘、
        不碰界面。这样它才能在验证脚本里被直接调用、逐条断言。
        """
        return []

    def prepare(self, ctx):
        """**本地准备**：算中间结果，但不写产物文件。

        为什么要把"算"和"做"分开
        ------------------------
        有些节点是两段式：先在本地算出某个中间量，再拿它去生成 siril 命令。
        最典型的是「自动边缘裁剪」——要扫一遍像素才能知道该裁哪里，而
        "扫像素"这件事 siril 脚本做不到（`findstar` 找的是星点不是黑边）。

        于是分成两个钩子，引擎按固定顺序调用：

            prepare(ctx)            算中间量 → 塞进 `ctx.extra`
            to_siril_command(ctx)   读 `ctx.extra` → 生成命令
            process(ctx)            只在"不需要外部软件"时才走

        **顺序不能反**：先要命令的话，命令里读不到中间量，节点会静默
        生成一条空脚本（实测踩到过：脚本跑"成功"但一个产物都没有，
        属于最难查的一类 bug）。

        失败的代价要小：算不出来时不抛异常，让图原样传下去，
        比"流程断在中间要重跑前面全部节点"对用户友好得多。
        """
        return None

    def process(self, ctx):
        """**纯本地处理**：不需要 siril、直接产出文件的节点覆写它。

        Returns:
            产物路径（字符串）或 None。

            返回路径时引擎会把 `ctx.output` 换成它 —— 「保存图像」选 PNG
            时写的是 `.png`，而引擎默认给的是 `.fit`，这条返回路径
            就是纠正它用的。

        什么时候会被调用：`to_siril_command()` 返回空列表时。
        所以"既想调 siril 又想在本地做点事"的节点应该用 `prepare()`，
        不是 `process()`。
        """
        return None

    def after_run(self, ctx, lines, ok):
        """**跑完之后的动作**（v0.9.24）：看外部软件的输出，得出一行只读结果。

        Args:
            ctx: `NodeContext`。
            lines: 这一轮 siril 的**完整原始输出**（**未经过界面精简过滤**，
                失败行也在里面）。
            ok: 这一轮是否成功。

        典型用途：把 siril 日志里算出来的关键数值抠出来贴到节点上。
        「星点解析」就是这么做的 —— 它从
            `焦距： 162.78 mm` / `像素尺寸： 2.90 µm`
        抠出两个数，写进 `ctx.extra["result"]`，引擎转成 `node_result` 信号
        发给界面，节点上就多出一行只读的「解析结果」。

        为什么是"只读结果"而不是"写回参数"（用户 2026-10-10 口径）：参数里的
        「焦距」是**给 siril 的覆盖值**，把解算结果写回去，换个不同焦距的素材
        时那个旧值会被当成用户设定传下去 —— 用只读结果就没有这个坑。

        本方法**不应抛异常**（引擎会兜底吞掉，但吞掉就等于这条结果没有了）。
        """
        return None

    def validate(self):
        """参数自检。返回错误提示字符串；没问题返回 None。

        典型用途：裁剪区域必须大于 0、采样点至少要 3 个、阶数只能是 1~4。
        引擎在执行前调用它，能提前拦下"必然失败"的节点，省掉一次进程启动。
        """
        return None

    # ------------------------------------------------------------------ #
    # 兼容出口（阶段七引擎已有的调用点）
    # ------------------------------------------------------------------ #
    def build_commands(self, ctx):
        """引擎找命令时的入口（阶段七的 `_commands_for` 调它）。

        这里直接转给 `to_siril_command()`。保留这个名字是为了**不打断
        已经写好的引擎**——引擎不需要知道节点内部改叫了什么。
        """
        return list(self.to_siril_command(ctx) or [])

    # ------------------------------------------------------------------ #
    # 杂项
    # ------------------------------------------------------------------ #
    @classmethod
    def commands_preview(cls, params=None, inputs=None, output=None):
        """给界面/验证脚本用：用假上下文算一遍命令，看看长什么样。

        不需要真跑流程就能看到"这个节点会生成什么脚本"——工具箱的
        "查看命令"按钮、以及阶段八的验证脚本都靠它。
        """
        from ..engine.workflow_engine import NodeContext
        vals = dict(cls.default_params())
        if params:
            vals.update(params)
        ctx = NodeContext(
            index=1,
            node=None,
            name=cls.title,
            params=vals,
            inputs=list(inputs or ["D:/work/in.fit"]),
            output=output or "D:/work/n01_%s.fit" % cls.title,
            work_dir="D:/work",
        )
        return cls().to_siril_command(ctx)

    def __repr__(self):
        return "<%s %s %r>" % (type(self).__name__, self.node_type, self.title)
