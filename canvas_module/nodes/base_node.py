# -*- coding: utf-8 -*-
"""节点规格 —— 「一个节点长什么样」的唯一说明书。

职责（只做一件事）
------------------
用一份纯数据（`NodeSpec`）把一个节点的**静态外观**描述清楚，供三处消费：

    工具箱面板  读它来列分类树 / 搜索过滤 / 生成拖动时的预览标签
    画布场景    拖放落地时按它 new 出 `NodeItem`
    执行引擎    按 `node_type` 反查它，拿到端口表去组织执行链

**它不干活**：不查文件、不调 siril、不碰 Qt 界面。整个模块零 Qt 依赖，
因此可以在没有 QApplication 的环境里当普通数据导入（本阶段验证脚本依赖这点）。

为什么规格和节点框（NodeItem）要分开
------------------------------------
`NodeItem` 是"画出来的那个框"，属于界面层；`NodeSpec` 是"这个节点是什么"，
属于数据层。分开之后：
1. 加一个新节点 = 往注册表加一条规格，不用碰任何界面代码；
2. 工具箱在拖动过程中只需要规格（画个带名字的虚影），没必要先造出真节点；
3. 将来 `data/workflow_serializer.py` 存盘只存 `node_type` + 参数值，
   重新打开时靠规格重建外观——规格是可序列化契约的一部分。

端口描述为什么用元组而不是 dict
------------------------------
端口在规格里出现上百次，元组写起来短（`("图像", MONO_FITS)`）、出错少
（键名拼错不会静默失败），而且 `NodeItem._make_port()` 本来就吃元组。
需要更多字段时继续往后加，位置参数含义固定：

    (名称, 数据类型)                     最简
    (名称, 数据类型, 可多连)
    (名称, 数据类型, 可多连, 必需)
    (名称, 数据类型, 可多连, 必需, 画不画文字)   v0.9.2 起

最后一项 `show_label`（v0.9.2 阶段十一加）：
    True / 省略 → 端口旁边照常画名称文字；
    False 或 "nolabel" → **只画圆点、不画字**（`PortItem.show_label`）。
用在"名字显而易见、省下横向空间给内容"的端口上（如「加载 FITS」的输出）。
它**只影响画不画文字**——端口本身、命中区域、能否连线一概不变。

配套的 `params_tight`（v0.9.4 加，见 `NodeSpec`）解决的是它的**纵向副作用**：
两侧端口都不画文字时，端口那一行的 24px 里什么都没有，参数区却仍要从它下面
开始，节点顶部就白白空出一块。
"""

# 分类常量：既是树的分组名，也是 `node_type` 的前缀。
# 顺序即工具箱里分类的显示顺序（文件输入输出在最前，最常用）。
CAT_IO = "文件输入输出"
CAT_CROP = "裁剪与尺寸调整"
CAT_BG = "背景与校准"
CAT_CHANNEL = "通道处理"
CAT_STRETCH = "拉伸与色彩"
CAT_COLOR = "色彩校准"
CAT_STAR = "星点处理"
CAT_ENHANCE = "增强与降噪"
CAT_GRAXPERT = "GraXpert 集成"

# 全部分类按显示顺序排列
CATEGORIES = [CAT_IO, CAT_CROP, CAT_BG, CAT_CHANNEL, CAT_STRETCH, CAT_COLOR,
              CAT_STAR, CAT_ENHANCE, CAT_GRAXPERT]


class NodeSpec(object):
    """一个节点的静态规格（纯数据，不可变使用）。"""

    __slots__ = ("node_type", "title", "category", "inputs", "outputs",
                 "param_labels", "params", "description", "placeholder",
                 "params_tight", "port_modes", "node_w", "resizable")

    def __init__(self, node_type, title, category, inputs=(), outputs=(),
                 param_labels=(), params=(), description="", placeholder=False,
                 params_tight=False, port_modes=None, node_w=0.0,
                 resizable=False):
        """
        Args:
            node_type: 全局唯一标识，约定 `分类英文/动作`，如 `io/load_image`。
                存盘与执行链都靠它，**改名等于破坏已有工作流**，只增不改。
            title: 工具箱与节点标题栏显示的中文名。
            category: 所属分类，取 CAT_* 之一。
            inputs: 输入端口元组列表，见模块文档。
            outputs: 输出端口元组列表。
            param_labels: 参数名列表（**简写**：只给名字，界面自动按"滑块 0~1"
                造控件）。要精细控制范围 / 类型 / 下拉项时改用 `params`。
            params: `widgets.param_widgets.ParamSpec` 列表（**完整声明**）。
                与 `param_labels` 二选一，`params` 优先。
            description: 一句话说明，用于工具提示与搜索的次要匹配项。
            placeholder: True 表示"占个分类位置、还不能用"，工具箱里标灰且不可拖。
            params_tight: True 表示**参数区紧贴标题栏**（不吃端口行那份空白）。
                默认 False = 老样子：端口占一行 24px，参数从它下面开始——那是给
                **端口文字**留的位置（输入名在左、输出名在右，各约 78px 宽）。
                当节点两侧端口**都不画文字**、参数又要占满整行时，那份空白纯属
                浪费（「加载 FITS」就是：左边没输入口、右边唯一的口不画字）。
                注意它**只影响纵向排布**：端口圆点、连线、命中区域一概不变，
                圆点会与第一行参数并排（各自贴左右边缘，不会撞上）。
                这一类节点应在自己的类里写 `params_tight = True`。
            node_w / resizable: 展开态宽度（0=常规 220）与"右下角能否拖宽"
                （v0.9.33）。**只给内容本身是图的节点用**（「预览图像」）：
                220 宽塞一张预览图看不清星点，所以它默认 420 且可拖到 900。
                其余节点保持固定宽度，画布才不会参差不齐。
            port_modes: `{参数名: {取值: 输入口序号元组}}`，声明"哪种模式下
                哪几个输入口真的参与计算"（v0.9.32）。界面只拿它**画灰**
                当前用不到的口，口数、序号、连线一概不变——端口序号是连线的
                锚点（引擎的边记的是"第几个输入口"），增删口会让已连的线错位。
                只对"一个节点管多种模式、各模式所需口数不同"的节点有意义。

        为什么同时留 `param_labels` 和 `params`：前者让写规格时少打字
        （大量参数就是"0~1 的滑块"），后者用于需要范围 / 单位 / 下拉的场合。
        两者最终都会被翻译成 `ParamSpec` 列表（见 `param_specs()`）。
        """
        self.node_type = node_type
        self.title = title
        self.category = category
        self.inputs = tuple(inputs)
        self.outputs = tuple(outputs)
        self.param_labels = tuple(param_labels)
        self.params = tuple(params)
        self.description = description
        self.placeholder = bool(placeholder)
        self.params_tight = bool(params_tight)
        # 「哪个模式用哪几个输入口」（v0.9.32）：`{参数名: {取值: 输入口序号元组}}`。
        # 只有一个节点管多种模式、而各模式所需口数不同时才需要它
        # （合成节点：HOO 用 2 个、RGB 用 3 个、HaRGB 用 5 个，端口只能按最大值摆）。
        # 界面据此把当前模式用不到的口画灰；**口本身不增不减**，连线不受影响。
        self.port_modes = {k: dict(v) for k, v in (port_modes or {}).items()}
        # 宽度可变（v0.9.33）：`node_w`=0 表示用常规宽度 220；
        # `resizable`=True 时节点右下角出现拖拽把手。只给"内容本身是图"的
        # 节点（「预览图像」）用 —— 其余节点一律固定宽度，避免画布参差不齐。
        self.node_w = float(node_w or 0.0)
        self.resizable = bool(resizable)

    def param_specs(self):
        """把规格翻译成 `ParamSpec` 列表（界面层唯一的参数来源）。

        `params` 非空就用它；否则把 `param_labels` 的每个名字包装成
        "0~1 / 两位小数 / 默认 0.5"的滑块——这是最常见的参数形态。
        """
        if self.params:
            return list(self.params)
        from ..widgets.param_widgets import ParamSpec
        return [ParamSpec(lb, "slider", default=0.5, minimum=0.0, maximum=1.0,
                          decimals=2) for lb in self.param_labels]

    def default_values(self):
        """全部参数的默认值（参数名 → 值）。节点新建时用它初始化。"""
        return {s.name: s.default for s in self.param_specs()}

    def matches(self, text):
        """搜索匹配：中文名 / 类型标识 / 说明，任一命中即算匹配。

        大小写不敏感，空串视为"不过滤"。
        """
        t = (text or "").strip().lower()
        if not t:
            return True
        return (t in self.title.lower()
                or t in self.node_type.lower()
                or t in self.description.lower())

    def __repr__(self):
        return ("NodeSpec(%r, %r, %r)%s"
                % (self.node_type, self.title, self.category,
                   " [placeholder]" if self.placeholder else ""))
