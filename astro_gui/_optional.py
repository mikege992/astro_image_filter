# -*- coding: utf-8 -*-
"""astro_gui._optional —— 可选依赖的统一导入点。

本机可能缺少某个页面模块（或它依赖的库）；原实现里每一处都用 try/except 兜成
None，好让「缺一页」不影响其它页。拆包后把这段逻辑收拢到这一处，其余模块直接
`from ._optional import stack_qt` 取用（取到的是同一个对象）。

⚠️ 同原实现：导入失败会打印 traceback，但**不抛出**。
"""
import traceback

try:                              # ② 对齐堆栈页（Qt 版；缺失时不影响筛选识别）
    import stack_page_qt as stack_qt
except Exception:                 # pragma: no cover
    stack_qt = None
    traceback.print_exc()

try:                              # ① 项目库页（v3.0.11 新增；缺失时不影响其它两页）
    import project_lib_qt as project_lib
except Exception:                 # pragma: no cover
    project_lib = None
    traceback.print_exc()

try:                              # ④ 全局设置页（v3.0.76 新增）
    import settings_page_qt
except Exception:                 # pragma: no cover
    settings_page_qt = None
    traceback.print_exc()

try:                              # 数据层（v3.0.77：识别页直接用三档参数 + 微调合成）
    import project_model as pm
except Exception:                 # pragma: no cover
    pm = None
    traceback.print_exc()
