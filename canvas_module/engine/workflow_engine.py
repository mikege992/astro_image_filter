# -*- coding: utf-8 -*-
"""执行引擎 —— 画布 → DAG → 拓扑排序 → 逐节点执行。

职责（按用户给的五步）
----------------------
    1. 遍历节点和连线，生成 DAG；
    2. 拓扑排序；
    3. **每个调外部软件的节点单独生成一份 .ssf**（用户口径）；
    4. `subprocess.Popen` 调 siril-cli；
    5. 读 stdout 更新节点状态；失败就停止并把节点标红。

**它不做**：不画界面、不生成缩略图、不定义每个节点的具体命令
（命令由节点自己提供，见下）。

执行粒度：为什么"每节点单独一个脚本"
------------------------------------
用户口径：**单个节点要调 siril 就单独生成一份脚本、单独执行一次**；
"全流程打包"只负责把节点**串联**起来（决定先后顺序、把上一个的输出
喂给下一个）。所以本引擎的主循环是：

    for 节点 in 拓扑序:
        解析输入（上一个节点的产物路径）
        计算这一轮的参数
        若该节点需要外部软件 → 生成 .ssf → 起进程 → 等它跑完
        否则 → 纯本地处理（本阶段打桩）
        产物落盘 → 记进"路径表"，供下游节点取用

代价是多次进程启动；好处是单节点可重跑、日志按节点切分、出错点一目了然。
对天文后期"一张图几秒到几分钟"的场景，启动开销可忽略。

**由此推出的铁律：每份脚本必须自己 `load` 一次输入。**
进程之间不共享内存，上一个节点 `load` 进来的图像在下一个进程里不存在
（实测报 `command is only for a loaded single image`）。这件事由引擎在
`_with_load()` 里统一补，节点作者不必每处都记着写 `load`。

为什么引擎跑在**独立线程**
--------------------------
`siril` 处理一张图要几分钟，跑在主线程里整个界面会冻住。所以本引擎
提供 `Thread` 包装（`run_async`）：引擎自己在工作线程里跑，
节点状态变更通过 Qt 信号（`status_monitor`）回到主线程刷界面。

节点的命令从哪来
----------------
本阶段（阶段七·框架）**不写死任何 siril 命令**。引擎按下面的顺序找命令：

    1. 节点对象上的 `build_commands(ctx)` 方法（最灵活，将来节点实现走这条）；
    2. 节点规格 `NodeSpec.commands` 属性（静态命令模板，支持占位符）；
    3. 都没有 → 该节点**不需要外部软件**，走本地处理分支。

占位符（第 2 条用）：
    {in}      第一个输入路径
    {in0} {in1} ...   按序号的输入路径
    {out}     本节点的输出路径
    {work}    过程目录
    {node}    节点标题
参数值用 `{p:参数名}` 取，例如 `{p:拉伸强度}`。

本阶段把第 3 条（本地处理）做成"打桩"——纯 numpy 生成/复制一张图，
让整条流水线在**没有 siril** 的情况下也能跑通、状态也能变，
从而验证拓扑排序与状态流转是对的。接真 siril 时只需给节点补上命令。

阶段的推进（谁负责什么）
------------------------
    阶段七：本文件（框架）—— 拓扑排序、状态流转、命令从哪来；
    阶段八：`nodes/` 下每个节点自己的 `to_siril_command()` ——
            具体生成什么命令（`subsky 2`、`crop 200 120 30 40` …），
            命令**全部按 siril 1.4.4 实机实测的语法**写。
    阶段八之后本文件不再需要改动：加节点 = 往 `nodes/` 加一个类。

与其它文件的关系
----------------
- `engine/ssf_generator.py`  拼脚本；
- `engine/siril_runner.py`   起进程、读输出、判定成败；
- `engine/status_monitor.py` 记状态、发信号给界面；
- `data/temp_manager.py`     分配过程文件路径；
- `ui/canvas_scene.py`       提供节点与连线（本引擎的输入）。
"""

import hashlib
import json
import os
import threading
import time

from PySide6.QtCore import QObject, Signal

from ..data import temp_manager as tm
from . import siril_runner as sr
from . import ssf_generator as ssf
from .status_monitor import StatusMonitor


# --------------------------------------------------------------------------- #
# 异常
# --------------------------------------------------------------------------- #
class WorkflowError(Exception):
    """流程无法开始（不是单个节点失败）。"""


class CycleError(WorkflowError):
    """图里有环，排不出执行顺序。"""


class NodeFailed(Exception):
    """某个节点执行失败（引擎会捕获它，标红、停止、跳过剩余）。"""

    def __init__(self, key, message, detail=""):
        super().__init__(message)
        self.key = key
        self.message = message
        self.detail = detail


# --------------------------------------------------------------------------- #
# DAG
# --------------------------------------------------------------------------- #
class Graph(object):
    """由画布上的节点与连线构建出的有向无环图。

    为什么自己建一个类而不是直接在场景上算：
    1. 引擎不该依赖 Qt 场景（将来命令行工具也要能跑）；
    2. 建图时顺手把"连线是否合法、有没有环"检查完，
       执行阶段就可以假设图是干净的。
    """

    def __init__(self):
        self.nodes = []            # 节点顺序 = 拓扑序（build 后填充）
        # key → [(上游 key, 上游第几个输出口), ...]
        #
        # v0.9.29 起每条边多带一个**输出端口序号**：一个节点可能产出多张图
        # （「提取 Ha / OIII」就同时出两张），下游连的是哪个口，就该拿哪一张。
        # 以前只记上游 key，第二个口的连线拿到的永远是第一张——静默错图，
        # 比报错难查得多。
        self.edges = {}
        self.node_of = {}          # key → 节点对象
        self.index_of = {}         # key → 执行序号（从 1 开始）

    # ---------------- 构建 ---------------- #
    @classmethod
    def from_scene(cls, scene, key_fn=None):
        """从画布场景建图。

        Args:
            scene: `canvas_module.ui.canvas_scene.CanvasScene`。
            key_fn: 可选，把节点对象映射成唯一 key；默认用
                `node_type + "@" + 序号`（同类型多节点也不会撞）。

        Returns:
            `Graph`（已排好拓扑序，`nodes` 就是执行顺序）。

        Raises:
            WorkflowError: 画布上一个节点都没有。
            CycleError: 存在环。
        """
        from ..graphics.connection_item import ConnectionItem
        from ..graphics.node_item import NodeItem

        node_items = [it for it in scene.items() if isinstance(it, NodeItem)]
        if not node_items:
            raise WorkflowError("画布上还没有节点，先拖几个进来再运行。")

        # 按场景里的稳定顺序排一下，避免每次运行 key 都变
        # （items() 的顺序与 z 值有关，节点一多就会飘）
        node_items.sort(key=lambda n: (round(n.pos().y(), 1),
                                       round(n.pos().x(), 1)))

        g = cls()
        for i, nd in enumerate(node_items):
            k = key_fn(nd) if key_fn else "%s@%d" % (nd.node_type, i)
            g.node_of[k] = nd
            g.edges[k] = []

        # 连线 → 边。只取"输出端口 → 输入端口"的连线；
        # 分不清方向的连线一律忽略（`rule_check` 本来就拦了，这里是双保险）。
        for it in scene.items():
            if not isinstance(it, ConnectionItem):
                continue
            src = getattr(it, "src_port", None)
            dst = getattr(it, "dst_port", None)
            if src is None or dst is None:
                continue
            up_item = src.parentItem()
            dn_item = dst.parentItem()
            if up_item is dn_item:
                continue
            up = _key_of(g, up_item)
            dn = _key_of(g, dn_item)
            if up is None or dn is None:
                continue
            # 输出端口序号决定"下游拿上游的第几张图"（单输出节点恒为 0）。
            # `PortItem.index` 在建节点时按 outputs 顺序给，稳定不变。
            op = getattr(src, "index", 0)
            try:
                op = int(op)
            except (TypeError, ValueError):
                op = 0
            # v0.9.30：**输入口序号也要记**（`ip`）。
            # 以前只记 (上游, 上游第几口)，下游拿到的是一个**压缩过的**列表：
            # 五输入的「合成彩色」只接了 R/G/B 三口时，列表就是 [R,G,B]，
            # 节点按位置取会把 R 当成 Ha —— 静默错图，比直接缺一张难查得多。
            # 记下 ip 之后下游能用 `ctx.input_at(i)` 按端口号精确取。
            ip = getattr(dst, "index", 0)
            try:
                ip = int(ip)
            except (TypeError, ValueError):
                ip = 0
            if (up, op, ip) not in g.edges[dn]:
                g.edges[dn].append((up, op, ip))

        g.nodes = g.topo_sort()
        for i, k in enumerate(g.nodes):
            g.index_of[k] = i + 1
        return g

    # ---------------- 拓扑排序 ---------------- #
    def topo_sort(self):
        """Kahn 算法排拓扑序。

        为什么不用递归 DFS：节点一多（几百个）递归会爆栈，而画布上
        节点数没有上限。Kahn 用一层循环就够，且天然能检出环。

        Returns:
            节点 key 列表（执行顺序）。

        Raises:
            CycleError: 有环（两者互相依赖）。
        """
        keys = list(self.edges.keys())
        indeg = {k: len(self.edges[k]) for k in keys}
        # 下游表：上游 → [下游...]
        down = {k: [] for k in keys}
        for k in keys:
            for edge in self.edges[k]:
                up = edge[0]                    # (上游 key, 输出口序号)
                if up in down:
                    down[up].append(k)

        # 入度为 0 的先来。同层按原顺序稳定输出（保证执行顺序可复现）
        ready = [k for k in keys if indeg[k] == 0]
        ready.sort(key=lambda k: self._ord(k))
        out = []
        while ready:
            k = ready.pop(0)
            out.append(k)
            for d in down[k]:
                indeg[d] -= 1
                if indeg[d] == 0:
                    ready.append(d)
            ready.sort(key=lambda k: self._ord(k))

        if len(out) != len(keys):
            left = [k for k in keys if k not in set(out)]
            names = "、".join(_name_of(self.node_of.get(k)) for k in left[:5])
            raise CycleError("连线构成了环，无法确定执行顺序：%s" % names)
        return out

    def _ord(self, key):
        """给 key 一个稳定的排序依据（建图时插入的先后）。"""
        try:
            return list(self.edges.keys()).index(key)
        except ValueError:
            return 0

    # ---------------- 查询 ---------------- #
    def upstreams(self, key):
        """某个节点的直接上游 key（去重；同一上游连两个口也只算一个）。

        返回**纯 key 列表**是为了不打断已经写好调用方（拓扑、状态、诊断都
        只关心"谁在上游"）。要端口信息的用 `upstream_edges()`。
        """
        out = []
        for edge in self.edges.get(key, ()):
            k = edge[0]
            if k not in out:
                out.append(k)
        return out

    def upstream_edges(self, key):
        """某个节点的上游边 —— `[(上游 key, 上游输出口序号, 本节点输入口序号), ...]`。

        顺序 = 建图时连线的先后（与 `scene.items()` 一致，可复现）。
        引擎靠它给下游装配输入：**第几个上游输出口出图、接到第几个输入口**。

        第三位 `ip` 是 v0.9.30 加的：多输入节点（如「合成彩色」的 R/G/B/Ha/OIII）
        必须知道每条线落在自己哪个口上，否则少接一个口就会整体错位。
        老调用方按 `edge[0]` 取上游 key 的写法完全不受影响。
        """
        out = []
        for edge in self.edges.get(key, ()):
            item = (edge[0], edge[1] if len(edge) > 1 else 0,
                    edge[2] if len(edge) > 2 else 0)
            if item not in out:
                out.append(item)
        return out

    def downstreams(self, key):
        """某个节点的直接下游。"""
        return [k for k, edges in self.edges.items()
                if any(e[0] == key for e in edges)]

    def upstream_closure(self, key):
        """`key` 自己 + 它**全部上游**（递归）。空集合 = key 不在图里。

        用途（v0.9.35）：画布右键「运行到此节点块」要知道"跑到这里需要哪些
        节点"。为什么取全上游闭包而不是"拓扑序里在它前面的所有节点"——
        后者会把同画布上另一条毫不相干的支路也跑一遍，白等几分钟。
        """
        seen = set()
        stack = [key]
        while stack:
            k = stack.pop()
            if k in seen or k not in self.edges:
                continue
            seen.add(k)
            stack.extend(self.upstreams(k))
        return seen

    def entries(self):
        """`(key, 显示名)` 列表（按执行顺序），交给 StatusMonitor 初始化。"""
        return [(k, _name_of(self.node_of.get(k))) for k in self.nodes]

    def __len__(self):
        return len(self.nodes)


def _key_of(graph, item):
    """反查一个 item 对应的 key（不在图里返回 None）。"""
    for k, nd in graph.node_of.items():
        if nd is item:
            return k
    return None


# ⚠️ v3.1.135：此处原有一份 `_name_of()`（`node_name or title` 带回退），
# 但文件后半段（产物账本那节）又定义了一份同名函数（只取 `node_name`），
# 后者一直覆盖前者 —— 也就是说「回退到 title」从来没生效过。为避免下次有人
# 以为改这里能生效，删掉这份死定义；真正生效的实现见下方「产物账本」一节。


# --------------------------------------------------------------------------- #
# 执行上下文
# --------------------------------------------------------------------------- #
class NodeContext(object):
    """交给节点自己用的上下文（算命令、定位产物都靠它）。

    Attributes:
        index: 执行序号（1 开始）。
        node: 画布节点对象。
        name: 节点显示名。
        params: 参数字典（节点对象里的当前值）。
        inputs: 上游产物路径列表（按上游顺序）。
        port_inputs: 输入口序号 → 该口的图路径（v0.9.30）。
        output: 本节点应该写出的路径。
        outputs: 本节点**实际产出的全部路径**（按输出口顺序；v0.9.29）。
        work_dir: 过程文件目录。
        script: 本节点的 .ssf 路径（需要外部软件时才有意义）。
        extra: 自由槽位。上游放进来的白名单键（见 `PASS_KEYS`）在
            `__init__` 时已经填好；本节点自己写进去的同类键，引擎跑完
            会接着传给下游（v0.9.41）。
    """

    __slots__ = ("index", "node", "name", "params", "inputs", "port_inputs",
                 "output", "outputs", "work_dir", "script", "extra", "engine",
                 "key")

    def __init__(self, index, node, name, params, inputs, output, work_dir,
                 script="", engine=None, port_inputs=None):
        self.index = index
        self.node = node
        self.name = name
        self.key = ""               # 节点 key（v0.9.51 起用于逐帧进度上报）
        self.params = dict(params or {})
        self.inputs = list(inputs or [])
        # 输入口序号 → 路径。五输入的合成节点靠它精确取某一路；
        # 空口**不占位**（字典里干脆没有这个键），所以形状天然可判。
        self.port_inputs = dict(port_inputs or {})
        self.output = output
        # 多产物：`outputs[i]` 就是第 i 个输出口的图。默认空 = 单产物，
        # 引擎按 `[ctx.output]` 处理，老节点一行都不用改。
        self.outputs = []
        self.work_dir = work_dir
        self.script = script
        self.extra = {}
        self.engine = engine

    def set_outputs(self, paths):
        """声明本节点产出了**多张**图（按输出口顺序）。

        Args:
            paths: 路径列表。空串 / None 会被剔除。

        为什么要这个出口而不是直接改 `outputs`：`ctx.output` 也必须跟着指向
        第一张（日志、产物校验、存盘都还在看它），两处要一起改才不会出现
        "日志写的是 OIII、下游拿的是 Ha" 这种错位。
        """
        self.outputs = [p for p in (paths or [])
                        if isinstance(p, str) and p]
        if self.outputs:
            self.output = self.outputs[0]
        return self.outputs

    def first_input(self):
        """第一个输入路径（没有就返回空串）。"""
        return self.inputs[0] if self.inputs else ""

    def input_at(self, index):
        """取**第 index 个输入口**上的图路径；那个口没接线返回空串。

        为什么要有它：`inputs` 是压缩过的列表（没接的线不占位），
        多输入节点按位置取会错位。例如五输入节点只接了 R/G/B 三口时
        `inputs == [R, G, B]`，`inputs[3]` 越界、`inputs[0]` 是 R 而不是 Ha。
        按端口号取（`input_at(0)`=R、`input_at(3)`=Ha）才是稳定的。
        """
        try:
            return self.port_inputs.get(int(index), "")
        except (TypeError, ValueError):
            return ""

    def p(self, name, default=None):
        """便捷取参数值。"""
        return self.params.get(name, default)

    def step(self, i, total, label="", frac=0.0, state="run", note=""):
        """上报「第 i 帧 / 共 total 帧，做到 frac」——节点卡片上的逐帧进度条。

        节点自己调（v0.9.51，界面显示在底部日志里）。典型用法（背景提取的逐帧循环里）::

            for i, path in enumerate(frames, 1):
                ctx.step(i, len(frames), os.path.basename(path), 0.05, "run")
                ...读文件（这里已经算 0.2）...
                ctx.step(i, len(frames), name, 0.2)
                ...每通道一次...
                ctx.step(i, len(frames), name, 1.0, "ok")

        几条约定：
            * `i` 从 1 开始；整批跑完**不用自己发**结束信号，引擎会发
              `state="end"` 让界面收成一行汇总；
            * 一帧失败就发 `state="fail"`、跳过就 `state="skip"`，界面按
              颜色区分，最后汇总里也会数出来；
            * 没接界面的场合（命令行跑引擎）这个调用什么都不会发生。

        ⚠️ 只发状态，**不碰界面对象**：本方法在工作线程里被调用，
        真正改控件的是 `Signal` 跨线程排队到主线程的那一头。
        """
        eng = self.engine
        if eng is None:
            return
        try:
            eng.node_step.emit(str(self.key), int(i), int(total),
                               str(label), float(frac), str(state),
                               str(note))
        except Exception:                           # noqa: BLE001
            # 进度条只是"看"，绝不能因为它把整批处理带崩
            pass


    def __repr__(self):
        return "NodeContext(#%d %s, in=%d)" % (self.index, self.name,
                                               len(self.inputs))


# --------------------------------------------------------------------------- #
# 引擎
# --------------------------------------------------------------------------- #
class WorkflowEngine(QObject):
    """把画布上的流程图跑起来。

    对外信号（都在主线程被接收，因为引擎跑在工作线程里发信号）：
        started(int)                  流程开始（参数 = 节点总数）
        node_started(str, str)        (key, 节点名)
        node_log(str, str)            (key, 一行日志)
        node_result(str, str)         (key, 一行只读结果)；v0.9.24
        node_preview(str, object)     (key, 抽稀后的原始数组)；v0.9.33
        node_step(str, int, int, str, float, str, str)
                                      (key, 第几帧, 共几帧, 文件名, 0~1, 状态,
                                      行尾附注)；
                                      底部日志里的一行逐帧进度（v0.9.52）。
                                      状态取 wait / run / ok / skip / fail，
                                      以及引擎在节点收尾时发的 end（收起清单）
        node_finished(str, bool, str) (key, 是否成功, 说明)
        progress(int, int)            (已结束, 总数)
        finished(bool, str)           (整体是否成功, 一句话总结)
    """

    started = Signal(int)
    node_started = Signal(str, str)
    node_log = Signal(str, str)
    node_result = Signal(str, str)
    node_preview = Signal(str, object)
    node_finished = Signal(str, bool, str)
    node_step = Signal(str, int, int, str, float, str, str)
    progress = Signal(int, int)
    finished = Signal(bool, str)

    def __init__(self, parent=None, siril_path=None, process_dir=None):
        """
        Args:
            siril_path: siril-cli 路径；None 表示走 `siril_runner.find_siril_cli()`
                自动查找（含环境变量 / PATH / 常见安装位置）。
            process_dir: 过程文件目录覆盖；None 表示按 `temp_manager` 的
                口径（源图旁的 process_files/）。
        """
        super().__init__(parent)
        self.siril_path = siril_path
        self.process_dir_override = process_dir
        self.status = StatusMonitor(self)
        self._cancel = threading.Event()
        self._thread = None
        self._proc = None               # 当前子进程（取消时要杀它）
        self._lock = threading.Lock()

        # 状态变化 → 再广播一层（界面只连一个地方，不用连两个）
        self.status.node_changed.connect(self._on_status_changed)
        self.status.progress_changed.connect(self.progress)

    # ---------------- 对外 ---------------- #
    def is_running(self):
        return self._thread is not None and self._thread.is_alive()

    def cancel(self):
        """请求取消：设标志 + 杀掉正在跑的 siril。"""
        self._cancel.set()
        with self._lock:
            proc = self._proc
        if proc is not None:
            sr.terminate(proc)

    def run_async(self, scene, only=None, until=None, force=False):
        """在工作线程里跑流程（界面调这个，不会卡）。

        Args:
            only: 只跑这一个节点（key）。它的输入直接取**盘上已有的**上游产物
                （v0.9.35，右键「单独运行一次」）。
            until: 跑到这个节点为止（key）——实际只跑它 + 它全部上游
                （v0.9.35，右键「运行到此节点块」）。
            两者都为 None = 整图跑一遍。
            force: 忽略上一轮的产物，从头全部重跑（v0.9.73）。
                **默认 False**：连整图运行也先问一句「参数变没变、文件还在不在」，
                没变的节点直接复用，只补变过的那一个和它的下游。

        Returns:
            True 表示已启动；False 表示上一轮还没跑完 / 参数不对。
        """
        if self.is_running():
            return False
        self._cancel.clear()
        t = threading.Thread(target=self._thread_main,
                             args=(scene, only, until, force),
                             name="workflow-engine", daemon=True)
        self._thread = t
        t.start()
        return True

    def run(self, scene, only=None, until=None, force=False):
        """**同步**跑一次（自检脚本 / 命令行工具用）。

        Returns:
            `(是否成功, 一句话总结)`
        """
        return self._thread_main(scene, only, until, force)

    # ---------------- 主流程（工作线程） ---------------- #
    def _thread_main(self, scene, only=None, until=None, force=False):
        t0 = time.time()
        try:
            graph = Graph.from_scene(scene)
        except WorkflowError as e:
            self.finished.emit(False, str(e))
            return False, str(e)

        # ---- 这一次到底要跑哪几个节点（v0.9.35）----
        # 默认整图；`until` 取上游闭包；`only` 就一个。
        plan = self._plan_nodes(graph, only, until)
        if isinstance(plan, str):                   # 参数不对，plan 里放的是错误话
            self.finished.emit(False, plan)
            return False, plan
        # 本阶段"源路径"从哪来：图里最上游、且自己有文件属性的节点。
        src_hint = self._guess_source(scene)
        target = only if only is not None else until

        # ---- 已经有能用的产物就别重跑（v0.9.37；整图运行也走这里，v0.9.73）----
        # 用户口径：「前面的节点已经运行过了，参数也没改，产物也在，
        # 为什么必须全部重跑一遍？」—— 确实不该。**点「运行全流程」也一样**：
        # 只改了「色彩微调」的饱和度，却要等前面九个节点重算十来分钟，
        # 是所有用户的痛点。所以跑之前先问一句「这个节点上一轮的产物还在不在、
        # 还是不是同一套参数」，能用的直接拿来当输入，只补真正缺的那几个。
        produced, reused = {}, []
        produced_extra = {}          # key → 该节点交出来的白名单键（v0.9.41）
        if not force:
            produced, produced_extra, plan, reused = self._plan_incremental(
                graph, src_hint, target)

        # 状态表要**包含被复用的节点**：只列待跑的，它们会一直停在灰色，
        # 用户看到"前面几个没跑"会以为结果没了（v0.9.73）。
        scope = (graph.upstream_closure(target) if target is not None
                 else set(graph.nodes))
        entries = [(k, _name_of(graph.node_of.get(k)))
                   for k in graph.nodes if k in scope]
        plan_set = set(plan)
        total = len(plan)
        self.status.reset(entries)
        self.status.begin()
        for key, _name in entries:
            if key not in plan_set:
                self.status.mark_done(key, "复用上一轮产物")
        self.started.emit(total)

        if reused:
            self.node_log.emit(
                target or (plan[0] if plan else ""),
                "复用上一轮产物（参数没变、文件还在）：%s" % "、".join(reused))

        ok = True
        msg = ""
        failed_key = None
        try:
            for key in plan:
                if self._cancel.is_set():
                    ok = False
                    msg = "已取消"
                    failed_key = key
                    break
                ctx = self._make_context(graph, key, produced, src_hint,
                                         produced_extra)
                node_ok, why = self._run_node(key, ctx, src_hint)
                if not node_ok:
                    ok = False
                    msg = why
                    failed_key = key
                    break
                outs = list(ctx.outputs) if ctx.outputs else (
                    [ctx.output] if ctx.output else [])
                # 白名单键（多帧清单）跟着往下走，**不看**有没有产物文件：
                # 「加载 FITS」的 outs 只有一个路径，28 帧全在 extra 里。
                extra_out = _collect_pass(ctx.extra)
                if extra_out:
                    produced_extra[key] = extra_out
                if outs:
                    produced[key] = outs
                    # 跑一个记一个：中途取消/失败时，已经跑完的那些
                    # 下次还能直接复用，不用从头再来。
                    self._remember(ctx, outs)
        except Exception as e:                      # noqa: BLE001
            # 引擎自身的意外错误也必须让界面看到，不能静默死在后台线程
            ok = False
            msg = "引擎内部错误：%s" % e
        finally:
            if not ok and failed_key is not None:
                self.status.skip_remaining(failed_key)
            self.status.end(ok)

        elapsed = time.time() - t0
        base = msg or self.status.summary_text()
        if reused:
            # 不复用的节点数才是真正算了多久的依据，用户要一眼看出"省了什么"
            base += "，复用 %d 个" % len(reused)
        summary = "%s（用时 %.1f 秒）" % (base, elapsed)
        self.finished.emit(ok, summary)
        return ok, summary

    @staticmethod
    def _plan_nodes(graph, only=None, until=None):
        """算这一次要跑的节点列表（拓扑序）。参数非法时返回错误话（字符串）。"""
        if only is None and until is None:
            return list(graph.nodes)
        target = only if only is not None else until
        if target not in graph.edges:
            return "找不到要运行的那个节点（画布刚变过？再点一次试试）。"
        need = {only} if only is not None else graph.upstream_closure(until)
        return [k for k in graph.nodes if k in need]

    def _plan_incremental(self, graph, src_hint, target):
        """算「跑到 target 为止」这一次真正要跑哪些节点，能复用的旧产物直接用。

        范围是 target 的**上游闭包**（不是 `_plan_nodes()` 给的那几个）：
        点「单独运行一次」时 plan 里本来只有 target 自己，如果只盯着 plan 看，
        上游既不在待跑清单里、也没被装进输入表——下游就会拿到空输入。
        v0.9.37 之前靠 `_seed_from_disk()` 补这一步，但它按「序号+节点名」
        猜文件名，而产物名是节点自己定的，永远猜不中（用户报的正是这个错）。

        **target=None 表示整图运行**（v0.9.73）：范围 = 全部节点，没有"用户点
        的那个"。此时**汇点（没有下游的节点，通常是「保存图像」）永远跑** ——
        否则"什么都没改就点运行"会 0 个节点执行，用户点完没反应、也拿不到新文件。

        返回 `(produced, extras, plan, reused)`：
            produced  已经能用的上游产物（key → 文件列表，按输出口顺序）
            extras    这些节点上一轮交出来的白名单键（key → {键: 值}）。
                      没有它就等于「复用产物但丢掉多帧清单」，下游又只跑第 1 帧。
            plan      要真正执行的节点（拓扑序）
            reused    复用了旧产物的节点显示名（只用来打日志）
        """
        folder = tm.process_dir(src_hint, override=self.process_dir_override,
                                create=False)
        if target is None:
            scope = set(graph.nodes)
            sinks = {k for k in graph.nodes if not graph.downstreams(k)}
        else:
            scope = graph.upstream_closure(target)
            sinks = set()
        produced, extras, plan, reused = {}, {}, [], []
        # `stale` = 这一轮已经确定要重跑的节点。它们的下游**也**必须重跑：
        # 上游参数一改，下游那份产物的输入就变了，拿旧图接着算出来的是
        # "用旧参数做的半成品"，比整段重跑更坑（用户看不出来哪里不对）。
        stale = set()
        for key in graph.nodes:             # 拓扑序 → 上下游关系已经就位
            if key not in scope:
                continue
            if key == target or key in sinks:   # 用户点的 / 汇点，永远跑
                plan.append(key)
                stale.add(key)
                continue
            ups = [e[0] for e in graph.upstream_edges(key)]
            if any(u in stale for u in ups):
                plan.append(key)
                stale.add(key)
                continue
            files = self._cached_products(graph, key, folder)
            if files:
                produced[key] = files
                ex = self._cached_extra(graph, key, folder)
                if ex:
                    extras[key] = ex
                reused.append(_name_of(graph.node_of.get(key)) or key)
            else:
                plan.append(key)
                stale.add(key)
        return produced, extras, plan, reused

    def _matched_record(self, graph, key, folder):
        """账本里与这个节点对得上的那条记录（类型 + 名 + 序号 + 参数指纹）。

        对不上返回 None —— 参数改过、或根本跑过之后才有的记录，都算"作废"。
        v0.9.41 抽出来给产物与白名单键两条线共用，免得各读一遍账本。
        """
        node = graph.node_of.get(key)
        if node is None:
            return None
        gtype = str(getattr(node, "node_type", "") or "")
        rec = _find_record(_load_index(folder), gtype, _name_of(node),
                           graph.index_of.get(key, 0))
        if rec is None or rec.get("hash") != _params_hash(node):
            return None
        # ★ v0.9.42：**没有 extra 键的记录是旧格式，整条作废**。
        # 旧版写账本只存 outputs，没存多帧清单。只凭 outputs 复用 = 文件对了、
        # 清单丢了 → 下游又退回只跑第 1 帧。而这条"退化"完全静默，用户只会
        # 看到「复用上一轮产物：加载 FITS」后面跟着「1 帧已经解算过」。
        # 作废的代价只是上游重跑一次（加载节点几乎零成本），换的是不再静默错帧；
        # 新版记录一定带 extra 键（哪怕是空字典），所以只影响升级后的第一次。
        if "extra" not in rec:
            return None
        return rec

    def _cached_extra(self, graph, key, folder):
        """这个节点上一轮交出来的白名单键（多帧清单）。没有就返回 `{}`。"""
        rec = self._matched_record(graph, key, folder)
        if rec is None:
            return {}
        return _collect_pass(rec.get("extra"))

    def _cached_products(self, graph, key, folder):
        """这个节点上一轮的产物还能不能用？能用就把路径列表交回来。

        三个条件全满足才算"能用"：
            1. `_node_products.json` 里有它的记录；
            2. 参数指纹与记录里的一致（改过参数、甚至只是拖了下滑杆，就得重跑）；
            3. 记录里的文件现在都还在盘上（被清理或手工删掉就得重跑）。
        返回顺序就是记录里的原顺序，也就是当初的输出口顺序——
        按文件名排序会把 Ha / OIII 排反，下游就拿到错通道了。
        """
        rec = self._matched_record(graph, key, folder)
        if rec is None:
            return []
        outs = [p for p in (rec.get("outputs") or []) if isinstance(p, str)]
        files = [p for p in outs if os.path.isfile(p)]
        # 少一个都算作废：多输出节点只捡回一张，下游那个口就成了空，
        # 用户会拿到一张"少一路通道"的合成图——比整段重跑难查得多。
        if not files or len(files) != len(outs):
            return []
        return files

    def _remember(self, ctx, outputs):
        """记账：这个节点这一轮写出了哪些文件（供下次单独运行复用）。

        为什么必须由引擎记账、不能靠文件名反推：产物名是**节点自己定**的
        （「提取 Ha/OIII」写 `n02_ha_oiii_Ha.fit`，「自动边缘裁剪」写
        `n02_自动边缘裁剪.fit`），跟节点显示名对不上。v0.9.35 靠
        `序号+节点名` 猜文件名，结果一次都猜不中，用户点「单独运行一次」
        就被判"上游没产物"——正是这次报错的来源。
        """
        if ctx is None:
            return
        folder = ctx.work_dir
        files = [p for p in (outputs or [])
                 if isinstance(p, str) and os.path.isfile(p)]
        rec = {"type": str(getattr(ctx.node, "node_type", "") or ""),
               "name": ctx.name or "",
               "index": int(ctx.index or 0),
               "hash": _params_hash(ctx.node),
               "outputs": files,
               # 白名单键也记账（v0.9.41）：点「单独运行一次」复用上游旧产物时，
               # 只捡回文件、丢掉多帧清单，下游照样只跑第 1 帧。
               "extra": _collect_pass(getattr(ctx, "extra", None)),
               "time": time.time()}
        records = [r for r in _load_index(folder)
                   if not (isinstance(r, dict)
                           and r.get("type") == rec["type"]
                           and r.get("name") == rec["name"]
                           and r.get("index") == rec["index"])]
        records.append(rec)
        _save_index(folder, records)

    def _guess_source(self, scene):
        """猜源图路径（用于定位 process_files/ 该建在哪）。

        当前阶段两个真节点都还没有"选文件"控件，所以这里返回 None，
        `temp_manager` 会兜底到配置目录。将来节点支持选文件后，
        从节点参数里读即可（例如 `params()["文件"]`）。
        """
        try:
            for it in scene.items():
                p = getattr(it, "params", None)
                if callable(p):
                    for v in (p() or {}).values():
                        if isinstance(v, str) and os.path.exists(v):
                            return v
        except Exception:                           # noqa: BLE001
            pass
        return None

    def _make_context(self, graph, key, produced, src_hint, produced_extra=None):
        """给一个节点装配执行上下文。"""
        node = graph.node_of.get(key)
        idx = graph.index_of.get(key, 0)
        name = _name_of(node)
        # 每条上游边 = (上游 key, 它从上游的第几个输出口连过来)。
        # 一个节点出几张图（如「提取 Ha / OIII」），下游连哪个口就拿哪一张。
        # 口越界 / 那张图没产出 → 这一路留空，绝不退而求其次塞第一张
        # （塞错了就是静默错图，比少一张难查得多）。
        inputs = []
        port_inputs = {}
        # 按**输入口序号**排序再装配：多输入节点（R/G/B/Ha/OIII）的取图
        # 顺序才与端口表一致，不受用户先连哪根线影响。
        edges = sorted(graph.upstream_edges(key), key=lambda e: e[2])
        for up, op, ip in edges:
            outs = produced.get(up) or []
            if 0 <= op < len(outs) and outs[op]:
                inputs.append(outs[op])
                port_inputs[ip] = outs[op]

        work = tm.process_dir(src_hint, override=self.process_dir_override)
        out = tm.node_output_path(src_hint, idx, name, ext=".fit",
                                  override=self.process_dir_override)
        script = tm.script_path(src_hint, idx, name,
                                override=self.process_dir_override)
        params = {}
        try:
            pf = getattr(node, "params", None)
            if callable(pf):
                params = pf() or {}
        except Exception:                           # noqa: BLE001
            params = {}
        ctx = NodeContext(idx, node, name, params, inputs, out, work,
                          script=script, engine=self, port_inputs=port_inputs)
        # 逐帧进度带上 key（v0.9.51）：同一轮里可能有好几个节点各自报进度，
        # 界面靠它区分是谁的行、要不要另起一行。
        ctx.key = key
        # ---- 白名单键跨节点透传（v0.9.41）----
        # 多个上游都带同一批键时**按输入口序号取第一个**，不合并：
        # 两路各接一个「加载 FITS」时帧清单是两套互不相干的序列，
        # 拼在一起会让下游对着一张图去解另一批帧。
        # 取了哪一路顺手记在 `_frames_src` 上，日志里给用户看；
        # 它不在 PASS_KEYS 里，不会继续往更下游跑。
        pool = produced_extra if isinstance(produced_extra, dict) else {}
        for up, _op, _ip in edges:
            got = _collect_pass(pool.get(up))
            if got:
                ctx.extra.update(got)
                ctx.extra["_frames_src"] = _name_of(graph.node_of.get(up)) or up
                break
        return ctx

    def _run_node(self, key, ctx, src_hint):
        """跑一个节点。返回 `(是否成功, 说明)`；内部负责状态与日志广播。"""
        t0 = time.time()
        self.status.mark_running(key, "执行中")
        self.node_started.emit(key, ctx.name)
        self.node_log.emit(key, "── #%d %s ──" % (ctx.index, ctx.name))
        if ctx.inputs:
            for p in ctx.inputs:
                self.node_log.emit(key, "  输入：%s" % p)
        else:
            self.node_log.emit(key, "  输入：（上游无产物，按源图处理）")
        # 多帧清单是唯一会跨节点走的数据（v0.9.41）。用户曾经在这里踩过
        # 「选了 28 帧只解了 1 帧」，日志里点明这一轮到底拿到几帧、从谁那儿拿的。
        fr = ctx.extra.get("frames") if isinstance(ctx.extra, dict) else None
        if isinstance(fr, list) and len(fr) > 1:
            src = str(ctx.extra.get("_frames_src") or "")
            self.node_log.emit(
                key, "  多帧：%d 帧%s，本节点将逐帧处理"
                % (len(fr), ("（来自「%s」）" % src) if src else ""))

        try:
            commands = self._commands_for(key, ctx)
            if commands:
                detail = self._run_external(key, ctx, commands)
            else:
                detail = self._run_local(key, ctx)
                # 本地节点自己攒的日志行（v0.9.46，见 `_flush_node_log`）
                self._flush_node_log(key, ctx)
        except NodeFailed as e:
            el = time.time() - t0
            self.status.mark_error(key, e.message, error=e.detail, elapsed=el)
            self.node_finished.emit(key, False, e.message)
            self.node_step.emit(key, 0, 0, "", 1.0, "end", "")
            return False, e.message
        except Exception as e:                      # noqa: BLE001
            el = time.time() - t0
            msg = "节点执行异常：%s" % e
            self.status.mark_error(key, msg, error=repr(e), elapsed=el)
            self.node_finished.emit(key, False, msg)
            self.node_step.emit(key, 0, 0, "", 1.0, "end", "")
            return False, msg

        el = time.time() - t0
        note = detail or ("已写出 %s" % os.path.basename(ctx.output))
        self.status.mark_done(key, note, elapsed=el)
        self.node_finished.emit(key, True, note)
        # 逐帧清单收成一行汇总（没清单的节点收到也无害，见 NodeItem.on_step）
        self.node_step.emit(key, 0, 0, "", 1.0, "end", "")
        self.node_log.emit(key, "  完成（%.1f 秒）%s" % (el, note))
        # 「预览图像」把要在画布上显示的原始小数组塞在 `ctx.extra["preview"]`，
        # 这里原文转给界面（v0.9.33）。跨线程发信号 → 界面在主线程收，
        # 再由界面自己拉伸成 8bit 图（QPixmap 不能在工作线程里造）。
        prev = ctx.extra.get("preview")
        if prev is not None:
            self.node_preview.emit(key, prev)
        return True, note

    # ---------------- 命令来源 ---------------- #
    def _commands_for(self, key, ctx):
        """问节点要命令列表；返回空表示"不需要外部软件"。

        四条来源，按优先级：
            1. 画布节点对象自己带的 `build_commands(ctx)`（最灵活）；
            2. **注册表里这个 `node_type` 对应的节点类**（阶段八的主路径：
               节点实现放在 `nodes/<分类>/xxx.py`，按 `node_type` 查表）；
            3. 节点规格（`NodeSpec`）上的 `commands` 静态模板；
            4. 都没有 → 返回 []（走本地处理）。

        为什么第 2 条要新加：画布上的节点（`NodeItem`）只是**一个框**，
        它不携带任何业务实现；真正的实现是 `nodes/` 下的 `BaseNode` 子类。
        两边靠 `node_type` 这个字符串认亲——存盘里也只存这个字符串，
        所以"重开工作流"和"运行时找命令"走的是同一条查表逻辑。
        """
        node = ctx.node

        fn = getattr(node, "build_commands", None)
        if callable(fn):
            try:
                cmds = fn(ctx)
            except TypeError:
                cmds = fn()                 # 兼容不收参数的实现
            return list(cmds or [])

        # ---- 按 node_type 从注册表找回节点实现 ----
        impl = self._node_impl(ctx)
        if impl is not None:
            # **先跑本地准备、再问命令**（顺序不能反）
            #
            # 有些节点是"两段式"：先在本地算出一个中间结果，再把这个结果
            # 交给 siril 执行。最典型的是「自动边缘裁剪」——要扫一遍像素
            # 才能算出裁剪框，而扫描这件事 siril 脚本做不到（`findstar`
            # 找的是星点不是黑边）。
            #
            # 引擎的责任就是把这两段按正确顺序串起来：`prepare()` 填进
            # `ctx.extra`，`to_siril_command()` 再读它。反过来的话命令里
            # 读不到任何东西，节点会**静默生成一条只有 load 的空脚本**
            # （实测踩到：脚本跑"成功"但一个产物都没有，最难查的一类 bug）。
            self._prepare(ctx, impl)

            # 记下"这次是哪个实现类在跑"：`_run_external()` 跑完之后要回来
            # 调它的 `after_run()`（v0.9.24，把外部软件算出的关键数值做成
            # 一行只读结果）。空命令分支也要用，所以**统一在这里挂一次**。
            ctx.extra["impl"] = impl

            cmds = []
            try:
                cmds = impl.to_siril_command(ctx)
            except TypeError:
                cmds = impl.to_siril_command()      # 兼容不收参数的实现
            except Exception as e:                  # noqa: BLE001
                # 节点自己算命令时炸了 → 明确报出来，别静默当"不需要外部软件"
                raise NodeFailed(key, "节点生成命令失败", repr(e))
            if cmds:
                return _with_load(list(cmds), ctx)
            # 命令为空**不直接返回**：可能这个节点本来就是纯本地处理
            # （比如占位节点），让它继续往下走到本地分支更合适。

        spec = getattr(node, "spec", None) or getattr(node, "node_spec", None)
        tpl = getattr(spec, "commands", None) if spec is not None else None
        if not tpl:
            return []
        return _with_load([_fill(t, ctx) for t in tpl], ctx)

    @staticmethod
    def _prepare(ctx, impl):
        """执行节点的**本地准备**步骤（`prepare(ctx)`），填好 `ctx.extra`。

        与 `process(ctx)` 的分工：
            prepare   只算中间结果（裁剪框、缩放比、采样点表…），
                      **不写产物文件**，结果放进 `ctx.extra` 给命令用。
            process   真正产出一个文件（本地处理分支用）。

        一个节点可以只有其中一个，也可以两个都要（例如「自动边缘裁剪」
        只有 prepare，「保存图像」只有 process）。

        准备步骤失败**不让整个节点失败**：算不出裁剪框时"原样传下去"
        比"报错停下"对用户更友好（流程断了要重跑前面全部节点）。
        错误信息挂在节点日志上，看得见、不致命。
        """
        fn = getattr(impl, "prepare", None)
        if not callable(fn):
            return
        try:
            fn(ctx)
        except Exception as e:                      # noqa: BLE001
            # 只记一行日志，不抛——见 docstring
            try:
                ctx.extra["_prepare_error"] = repr(e)
            except Exception:                       # noqa: BLE001
                pass

    @staticmethod
    def _node_impl(ctx):
        """按画布节点的 `node_type` 找回节点实现实例（找不到返回 None）。

        延迟 import：`nodes/` 会 import `engine.workflow_engine` 里的
        `NodeContext`（`base.py` 的 `commands_preview` 用到），顶层 import
        会形成循环。这里在调用时再导，代价可忽略（模块已被缓存）。
        """
        node = ctx.node
        ntype = getattr(node, "node_type", "")
        if not ntype:
            return None
        from ..nodes import node_registry as reg
        impl = reg.instantiate(ntype)
        return impl

    # ---------------- 外部软件分支 ---------------- #
    def _run_external(self, key, ctx, commands):
        """生成 .ssf → 起 siril → 读输出 → 判定成败。"""
        # 1) 拼脚本
        #
        # `# 输出：` 要写**真实产物**，不能只写 `ctx.output`（引擎分配的路径）——
        # 「加载 FITS」v0.9.7 起不产副本、「星点解析」就地覆盖，这两个节点的
        # `ctx.output` 那个文件**永远不会生成**，写上去就是骗人（实测脚本里
        # 出现过指着一个不存在的 process_files\n01_加载_FITS.fit 的注释）。
        # 所以先看节点自己报的 `ctx.extra["output_path"]`（它在 `to_siril_command()`
        # 里就填好了，本函数是之后才被调用的），没有才退回 `ctx.output`；
        # 节点声明 `no_output_file` 时干脆直说"不产出文件"。
        if ctx.extra.get("no_output_file"):
            out_line = "输出：不产出文件（产物路径原样传下游）"
        else:
            real_out = ctx.extra.get("output_path") or ctx.output
            out_line = "输出：%s" % real_out
        header = ["节点 #%d %s" % (ctx.index, ctx.name), out_line]
        try:
            ssf.write(ctx.script, commands, work_dir=ctx.work_dir,
                      header=header)
        except ssf.SsfError as e:
            raise NodeFailed(key, "生成脚本失败", str(e))

        self.node_log.emit(key, "  脚本：%s" % ctx.script)
        for c in commands:
            self.node_log.emit(key, "    | " + _cmd_text(c))

        # 2) 找 siril（没配置就明确失败，绝不假装成功）
        try:
            exe = sr.require_siril_cli(self.siril_path)
        except sr.SirilNotFound as e:
            raise NodeFailed(key, "找不到 siril-cli",
                             str(e) + "\n脚本已生成，可手工执行："+ctx.script)

        # 3) 起进程 + 逐行读输出
        try:
            proc = sr.popen(exe, ctx.script, cwd=ctx.work_dir,
                            work_dir=ctx.work_dir)
        except OSError as e:
            raise NodeFailed(key, "启动 siril 失败", str(e))

        with self._lock:
            self._proc = proc
        lines = []
        try:
            for line in sr.iter_lines(proc, cancel_event=self._cancel):
                # ⚠️ `lines` 收的是**未过滤的原始行**（判定成败、失败诊断、
                # 节点抠结果都靠它）；`node_log` 只推**给人看**的那些
                # （v0.9.24 精简：掐掉横幅/命令回显/进度等跑腿话）。
                lines.append(line)
                shown = sr.display_line(line)
                if shown is not None:
                    self.node_log.emit(key, "  " + shown)
                if self._cancel.is_set():
                    sr.terminate(proc)
                    raise NodeFailed(key, "已取消", "用户中止")
            rc = proc.poll()
            if rc is None:
                rc = sr.terminate(proc)
        finally:
            with self._lock:
                self._proc = None

        result = sr.judge(rc, lines, script=ctx.script)
        if not result.ok:
            detail = "\n".join(result.error_lines() or result.tail(10))
            raise NodeFailed(key, result.message, detail)

        # 产物校验：脚本跑成功但文件没出现，说明脚本内容有问题，
        # 让它在这里失败，而不是等下游节点读不到文件时报一个莫名其妙的错。
        #
        # 找哪个文件：**先看节点报的路径**（`ctx.extra["output_path"]`），
        # 再看引擎默认算出的 `ctx.output`。为什么不能只看后者——
        # 「保存图像」选 PNG 时写的是 `n04_保存图像.png`，而引擎默认给的是
        # `.fit`；只看默认路径会把一次成功的保存判成失败（实测踩到）。
        #
        # ★ v0.9.7 起：**"不产出文件"是合法行为**。
        # 有些节点本来就不产生新文件——最典型的是「加载 FITS」：它只把用户选好
        # 的素材路径**传下去**，没必要为此在过程目录里存一份副本（用户口径）。
        # 这类节点在 `to_siril_command()` 里主动声明：
        #     ctx.extra["no_output_file"] = True      # 我这一轮不写文件
        #     ctx.extra["output_path"] = <要传给下游的路径>
        # 引擎看到声明就**跳过存在性校验**，但仍把 `output_path` 当产物交给下游
        # （它指向的是上游/原素材路径，本来就在）。
        # 注意：声明为真时**不再报"输出文件没生成"**——那是它自己要求的。
        want = ctx.extra.get("output_path") or ctx.output
        no_file = bool(ctx.extra.get("no_output_file"))
        if want and not no_file and not os.path.exists(want):
            raise NodeFailed(key, "siril 报告成功，但输出文件没生成",
                             "期望：%s\n脚本：%s" % (want, ctx.script))
        if want:
            ctx.output = want            # 交给下游节点的是**真实存在**的路径

        # 4) 跑成功之后，回到节点自己的 `after_run()`（v0.9.24）
        #
        # 用途：把外部软件**算出来的关键数值**从日志里抠出来，做成节点上的
        # 一行只读结果（「星点解析」的焦距/像素尺寸就是这条）。用户口径是
        # "只显示、不写回输入框"，所以节点往 `ctx.extra["result"]` 塞一句话，
        # 由引擎用 `node_result` 信号发给界面（信号跨线程，界面收到时已在主线程）。
        #
        # 节点在这里出错**绝不能拖垮流程**：抠不到就当没有。
        self._after_run(key, ctx, lines, True)

        if no_file:
            return "siril 完成（%d 行输出，本节点不产出文件）" % len(lines)
        return "siril 完成（%d 行输出）" % len(lines)

    def _after_run(self, key, ctx, lines, ok):
        """调节点的 `after_run()`，并把结果转成 `node_result` 信号。"""
        impl = ctx.extra.get("impl")
        fn = getattr(impl, "after_run", None)
        if callable(fn):
            try:
                fn(ctx, lines, ok)
            except Exception:                       # noqa: BLE001
                pass
        res = ctx.extra.get("result")
        if isinstance(res, str) and res.strip():
            self.node_result.emit(key, res.strip())

    # ---------------- 本地分支 ---------------- #
    def _flush_node_log(self, key, ctx):
        """把节点自己攒的日志行推进节点日志（v0.9.46）。

        本地节点（不经 siril）以前**没有说话的渠道**：日志里只有引擎那两行
        「输入：…」「完成（1.2 秒）」，中间过程一概看不到。多帧节点尤其难受
        ——「亮度匹配」要按帧报"这一帧走的是重叠区回归还是背景对齐、系数是
        多少"，塞进一行 note 根本写不下。

        口径：节点往 `ctx.extra["log"]` 里 append 字符串，这里逐行推送。
        只处理**字符串元素**，其它类型一律忽略（节点写坏了不该让流程崩）。
        缩进两个空格，与引擎自己推的行对齐。
        """
        lines = ctx.extra.get("log") if isinstance(ctx.extra, dict) else None
        if not isinstance(lines, (list, tuple)):
            return
        for ln in lines:
            text = str(ln or "")
            if text.strip():
                self.node_log.emit(key, "  " + text)

    def _run_local(self, key, ctx):
        """不需要外部软件的节点（或不调 siril 的那一步）。

        优先级：
            1. **节点实现自己的 `process(ctx)`**（阶段八起的主路径）——
               例如「自动边缘裁剪」要在本地扫一遍像素才能算出裁剪框，
               「保存图像」在只有复制需求时不必起 siril；
            2. 画布节点对象上的 `process(ctx)`（自定义节点的口子）；
            3. 都没有 → 打桩：有输入就复制、没输入就造占位图。

        第 3 条保留的意义：让**还没实现的节点**（以及占位节点）在流程里
        原样把图传下去，而不是让整条链断掉。用户能看到"这个节点没做事，
        但流程走通了"，而不是一片红。
        """
        # 1) 注册表里的节点实现
        impl = ctx.extra.get("impl") or self._node_impl(ctx)
        fn = getattr(impl, "process", None) if impl is not None else None
        if callable(fn):
            try:
                out = fn(ctx)
            except NodeFailed:
                raise
            except Exception as e:                  # noqa: BLE001
                raise NodeFailed(key, "节点本地处理失败", repr(e))
            if isinstance(out, str) and out:
                ctx.output = out
            # 节点把产物写到了别的路径（例如「保存图像」按格式换扩展名）
            produced = ctx.extra.get("output_path")
            if isinstance(produced, str) and produced:
                ctx.output = produced
            # 节点可以在 `ctx.extra["note"]` 里留一句话（比如「保存图像」多帧时
            # 报"已保存 N 帧，超过上限…"），优先显示它 —— 否则用户只看到
            # 千篇一律的"本地处理完成"，多帧到底存了几张无从得知。
            note = ctx.extra.get("note")
            if isinstance(note, str) and note.strip():
                return note.strip()
            return "本地处理完成"

        # 2) 画布节点对象自己的实现（自定义节点用）
        fn = getattr(ctx.node, "process", None)
        if callable(fn):
            out = fn(ctx)
            if isinstance(out, str) and out:
                ctx.output = out
            return "本地处理完成"

        # ---- 打桩：复制输入 / 造占位图 ----
        src = ctx.first_input()
        if src and os.path.exists(src):
            try:
                import shutil
                shutil.copyfile(src, ctx.output)
                return "已复制上游产物"
            except OSError as e:
                raise NodeFailed(key, "写产物失败", str(e))

        # 完全没输入（比如最上游的"加载 FITS"）→ 造一张占位 FITS
        try:
            _write_placeholder_fits(ctx.output)
        except Exception as e:                      # noqa: BLE001
            raise NodeFailed(key, "生成占位产物失败", repr(e))
        return "已生成占位产物"

    # ---------------- 状态转发 ---------------- #
    def _on_status_changed(self, key, state, message):
        """状态表变化 → 这里不额外做事，只留给子类/界面挂钩。

        故意做成一层的意义：将来要在"状态变化时"加副作用（写执行报告、
        播声音、发系统通知），改这一处就够，不用碰状态表。
        """
        # 预留给后续阶段：执行报告 / 通知。
        return


# --------------------------------------------------------------------------- #
# 小工具
# --------------------------------------------------------------------------- #
# 产物账本：记「哪个节点上一轮写出了哪些文件」，放在过程目录里跟产物同处。
# 名字由 `temp_manager` 给（清理过程文件时会一起删掉）。
INDEX_VERSION = 1
INDEX_NAME = tm.INDEX_NAME

# ---- 跨节点透传的自由数据（v0.9.41）----
# `ctx.extra` 本来是「节点自己塞、自己看」的槽位，引擎**从不往下游带**。
# 于是「加载 FITS」在 `prepare()` 里塞的 28 帧清单，到了「星点解析」那一步
# 就没了，下游只能退回只处理第 1 帧（用户 2026-10-28 实测报的：28 帧只解了 1 帧）。
#
# 这里是**白名单**，不是全量转发：`extra` 里还装着 `impl`（节点实现对象）、
# `preview`（numpy 数组）、`result`（一句话）这类只在当步有意义的东西，
# 全转发既没意义、还可能被下游误读。要新开一条通道，把键名加进这个元组。
PASS_KEYS = ("frames",)


def _collect_pass(extra):
    """从 `ctx.extra` 里挑出白名单键（浅拷贝列表，防下游改上游那份）。"""
    if not isinstance(extra, dict):
        return {}
    out = {}
    for k in PASS_KEYS:
        if k not in extra:
            continue
        v = extra[k]
        if v is None:
            continue
        out[k] = list(v) if isinstance(v, list) else v
    return out


def _name_of(node):
    """取节点的显示名（`node_name`，取不到返回空串，绝不抛异常）。

    v3.1.135：这是**全文件唯一的实现**。上方 `_key_of` 后面原先还有一份带
    `title` 回退的同名函数，一直被本函数覆盖，已删除（行为不变）。
    """
    if node is None:
        return ""
    return getattr(node, "node_name", "") or ""


def _params_hash(node):
    """给节点的参数算一个指纹（用来判断"设置变了没变"）。

    只拿界面上的参数做输入，与参数顺序无关（`sort_keys`）：
    用户动过任何一个值，指纹就变，旧产物立刻作废。
    """
    pf = getattr(node, "params", None)
    params = {}
    if callable(pf):
        try:
            params = pf() or {}
        except Exception:                           # noqa: BLE001
            params = {}
    try:
        raw = json.dumps(params, ensure_ascii=False, sort_keys=True,
                         default=str)
    except (TypeError, ValueError):
        raw = repr(sorted(params.items())) if isinstance(params, dict) else ""
    return hashlib.md5(raw.encode("utf-8")).hexdigest()


def _load_index(folder):
    """读过程目录里的产物账本，返回记录列表（读不到就当空的）。"""
    try:
        with open(_index_path(folder), "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return []
    nodes = data.get("nodes") if isinstance(data, dict) else None
    return nodes if isinstance(nodes, list) else []


def _save_index(folder, records):
    """写产物账本（先写 .tmp 再换名，断电不会留半截 json）。"""
    if not folder:
        return
    tmp = _index_path(folder) + ".tmp"
    try:
        os.makedirs(folder, exist_ok=True)
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"version": INDEX_VERSION, "nodes": records}, f,
                      ensure_ascii=False, indent=1)
        os.replace(tmp, _index_path(folder))
    except OSError:
        pass


def _index_path(folder):
    return os.path.join(folder or "", INDEX_NAME)


def _find_record(records, gtype, name, index):
    """在账本里找某个节点的最新记录。

    匹配**先看类型、再看名字**，序号只用来在同名同类型的多条里挑一条
    （画布上加删节点会让序号整体挪位，光靠序号找等于每次都找不到）。
    """
    best = None
    for r in records:
        if not isinstance(r, dict):
            continue
        if gtype and r.get("type") and r.get("type") != gtype:
            continue
        if name and r.get("name") != name:
            continue
        if best is None:
            best = r
            continue
        rank = (int(r.get("index") or 0) == int(index),
                float(r.get("time") or 0))
        best_rank = (int(best.get("index") or 0) == int(index),
                     float(best.get("time") or 0))
        if rank > best_rank:
            best = r
    return best


def _cmd_text(c):
    """把一条命令（字符串或元组）转成显示文本。"""
    if isinstance(c, str):
        return c
    try:
        return ssf.make_command(c[0], *c[1:])
    except Exception:                               # noqa: BLE001
        return str(c)


def _loads_image(commands):
    """这串命令里有没有"把图像读进内存"的动作。

    判断依据：出现 `load` 或 `pyscript`（脚本通常自己读图）。
    用于避免重复插入 `load` —— 插两次不报错，但会白读一遍盘（大图上是秒级）。
    """
    for c in commands:
        name = c[0] if not isinstance(c, str) else c.strip().split(" ")[0]
        if str(name).strip().lower() in ("load", "pyscript", "convert", "link"):
            return True
    return False


def _with_load(commands, ctx):
    """在命令列表前面补一条 `load "上游产物"`。

    **这一步为什么必须由引擎统一做**
    --------------------------------
    用户口径是"每个要调 siril 的节点单独生成一份脚本、单独执行一次"。
    每份脚本跑在**各自独立的 siril 进程**里，上一次 `load` 进来的图像
    在下一个进程里根本不存在——实测直接报：

        Error in line 9 ('crop'): command is only for a loaded single image.

    所以每个节点的脚本都必须自己先把输入读进来。把这件事放在引擎里
    统一处理，而不是让 11 个节点各写一遍：
    1. 节点作者不用记得"要加 load"（忘了就是必然失败，而且报错很难懂）；
    2. 上游产物路径只有引擎知道（节点只给"我要做什么"）；
    3. 顺序可以统一保证——`load` 永远在第一行、`cd` 之后。

    节点自己已经 `load` 过（比如「加载 FITS」）就不重复插。
    """
    src = ctx.first_input()
    if not src:
        return commands
    if _loads_image(commands):
        return commands
    return [("load", src)] + list(commands)


def _fill(tpl, ctx):
    """把命令模板里的占位符换成实际值。"""
    s = str(tpl)
    reps = {
        "{work}": ctx.work_dir or "",
        "{out}": ctx.output or "",
        "{node}": ctx.name or "",
        "{script}": ctx.script or "",
    }
    for i, p in enumerate(ctx.inputs):
        reps["{in%d}" % i] = p
    reps["{in}"] = ctx.first_input()
    for k, v in reps.items():
        s = s.replace(k, str(v))
    # 参数占位 {p:名字}
    for nm, val in (ctx.params or {}).items():
        s = s.replace("{p:%s}" % nm, str(val))
    return s


def _write_placeholder_fits(path, width=64, height=64):
    """写一张最小的占位 FITS（纯标准库，不依赖 astropy / numpy）。

    为什么要有它：本阶段两个真节点都还没有真正的图像实现，但流程
    必须能跑通、必须真的产生一个文件，否则"产物校验"这一步就永远
    走不到，整条链路也就没被真正验证过。

    FITS 的最小结构：2880 字节一张卡片的整数倍
    --------
        第 1 张卡：SIMPLE  = T
        第 2 张卡：BITPIX  = 16 / 8 / -32
        第 3 张卡：NAXIS   = 2
        第 4 张卡：NAXIS1  = 宽
        第 5 张卡：NAXIS2  = 高
        … 其余卡片补空格，最后写 END 并对齐到 2880 的整数倍，再跟数据段。
    """
    w = int(width)
    h = int(height)
    cards = []

    def card(key, value=None, comment=""):
        """规范 FITS 卡片：8 字节关键字 + "= " + 值，共 80 字节。"""
        if value is None:
            s = "%-8s" % key
        else:
            s = "%-8s= %20s" % (key, value)
        if comment:
            s = s.ljust(30) + "/ " + comment
        cards.append(s.ljust(80)[:80])

    card("SIMPLE", "T", "conforms to FITS standard")
    card("BITPIX", "16", "16-bit integers")
    card("NAXIS", "2", "number of axes")
    card("NAXIS1", str(w), "width")
    card("NAXIS2", str(h), "height")
    card("BZERO", "32768", "offset for unsigned 16-bit")
    card("BSCALE", "1", "linear scale")
    # 无值卡片（ORIGIN / COMMENT）：FITS 里关键字后直接跟文本，没有 "= 值"。
    # 注意括号：`"..." % (元组) .ljust()` 会被解析成 `% ((元组).ljust())`，
    # 必须先把格式化结果括起来再调 ljust。
    cards.append(("%-8s  %s" % ("ORIGIN",
                                "AstroImageFilter canvas placeholder")
                  ).ljust(80)[:80])
    cards.append(("%-8s  %s" % ("COMMENT",
                                "generated by canvas workflow engine")
                  ).ljust(80)[:80])
    cards.append("END".ljust(80))

    header = "".join(cards)
    # 头部补到 2880 的整数倍
    pad = (-len(header)) % 2880
    header += " " * pad

    # 数据段：中间亮、边缘暗的一个柔和渐变（用 16 位无符号存）
    data = bytearray()
    import struct
    for y in range(h):
        for x in range(w):
            v = int(32768 + 8000 * ((x / max(1, w - 1)) - 0.5))
            v = max(0, min(65535, v))
            data += struct.pack("<H", v)
    pad = (-len(data)) % 2880
    data += b"\x00" * pad

    d = os.path.dirname(os.path.abspath(path))
    if d:
        try:
            os.makedirs(d, exist_ok=True)
        except OSError:
            pass
    with open(path, "wb") as f:
        f.write(header.encode("ascii"))
        f.write(bytes(data))
    return path


# --------------------------------------------------------------------------- #
# 便捷入口
# --------------------------------------------------------------------------- #
def run_scene(scene, siril_path=None, process_dir=None, on_log=None):
    """同步跑一次（自检脚本用）。返回 `(是否成功, 总结)`。

    Args:
        on_log: `fn(key, line)` 可选回调（自检时打印日志）。
    """
    eng = WorkflowEngine(siril_path=siril_path, process_dir=process_dir)
    if on_log is not None:
        eng.node_log.connect(on_log)
    return eng.run(scene)


class WorkflowController(QObject):
    """把「引擎 + 画布」粘起来的小控制器。

    界面只需要：
        ctl = WorkflowController(scene)
        ctl.run()          # 开始
        ctl.cancel()       # 停止
    状态会通过 `status.node_changed` 发出来，界面自己连上去刷颜色。
    """

    def __init__(self, scene, parent=None, siril_path=None, process_dir=None):
        super().__init__(parent)
        self.scene = scene
        self.engine = WorkflowEngine(self, siril_path=siril_path,
                                     process_dir=process_dir)

    @property
    def status(self):
        return self.engine.status

    def run(self, force=False):
        """开始执行整张图。返回 False 表示已经在跑了。

        Args:
            force: True = 忽略上一轮产物、从头全部重跑；False（默认）
                = 参数没变、产物还在的节点直接复用，只重跑变过的那一个
                和它下游（v0.9.73）。
        """
        return self.engine.run_async(self.scene, force=force)

    def run_until(self, key):
        """跑到某个节点为止：只跑它 + 它全部的**上游**（v0.9.35）。

        为什么不跑"拓扑序里在它前面的所有节点"：同画布上常有另一条毫不相干
        的支路，全跑一遍等于白等好几分钟。上游闭包才是"出这一张图真需要"。
        """
        return self.engine.run_async(self.scene, until=key)

    def run_one(self, key):
        """只跑这一个节点，输入取上游**盘上已有的**产物（v0.9.35）。"""
        return self.engine.run_async(self.scene, only=key)

    def cancel(self):
        self.engine.cancel()

    def is_running(self):
        return self.engine.is_running()

    def key_of(self, node):
        """反查画布节点对应的 key（不在图里返回 None）。"""
        try:
            graph = Graph.from_scene(self.scene)
        except WorkflowError:
            return None
        for k, nd in graph.node_of.items():
            if nd is node:
                return k
        return None

    def keys_involved(self, key, until=True):
        """这次跑会动到哪些 key（界面用来只把这些节点刷回灰）。

        `until=True` 取上游闭包（跑到某节点用），`False` 取它自己（单独运行用）。
        算不出来返回 None = 别限制，全刷。
        """
        try:
            graph = Graph.from_scene(self.scene)
        except WorkflowError:
            return None
        if key not in graph.edges:
            return None
        return graph.upstream_closure(key) if until else {key}

    def reset_nodes(self, keys=None):
        """把节点状态刷回灰（开始新一轮前调用）。

        Args:
            keys: 只刷这些 key；None = 全刷（老行为）。
                跑到某节点 / 单独运行某个节点时**只该刷会动到的那几个**——
                把别人刷灰会让用户以为"刚才跑好的结果没了"（v0.9.35）。
        """
        graph = None
        try:
            graph = Graph.from_scene(self.scene)
        except WorkflowError:
            graph = None
        if graph is None:
            return
        for k, nd in graph.node_of.items():
            if keys is not None and k not in keys:
                continue
            if hasattr(nd, "set_status"):
                nd.set_status("idle")
            # 上一轮的"只读结果"也清掉（v0.9.24）：这一轮要是失败了，
            # 留着上一轮的数字会让人以为"刚跑出来的就是这个"。
            clear = getattr(nd, "set_result_text", None)
            if callable(clear):
                clear("")

    def node_of(self, key):
        """按 key 找回画布节点（key 里带序号，能唯一定位）。"""
        try:
            graph = Graph.from_scene(self.scene)
        except WorkflowError:
            return None
        return graph.node_of.get(key)
