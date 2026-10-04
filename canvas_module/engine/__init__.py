# -*- coding: utf-8 -*-
"""执行引擎包 —— 把画布上的流程图跑起来。

对外主要出口：
    WorkflowEngine      引擎本体（独立线程执行、发状态信号）
    WorkflowController  引擎 + 场景的粘合层（界面用这个）
    Graph / NodeContext DAG 与节点上下文
    run_scene()         同步跑一次的便捷函数（自检脚本用）

子模块：
    ssf_generator   拼 siril 脚本
    siril_runner    起进程、读输出、判定成败
    status_monitor  节点状态表 + 变更广播
"""

from .status_monitor import (DONE, ERROR, IDLE, READY, RUNNING, SKIPPED,
                             StatusMonitor, NodeStatus)
from .workflow_engine import (CycleError, Graph, NodeContext, NodeFailed,
                              WorkflowController, WorkflowEngine,
                              WorkflowError, run_scene)

__all__ = [
    "WorkflowEngine", "WorkflowController", "Graph", "NodeContext",
    "WorkflowError", "CycleError", "NodeFailed", "run_scene",
    "StatusMonitor", "NodeStatus",
    "IDLE", "READY", "RUNNING", "DONE", "ERROR", "SKIPPED",
]
