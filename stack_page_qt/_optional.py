# -*- coding: utf-8 -*-
"""stack_page_qt._optional —— 可选依赖（引擎）的统一导入点。

同原实现：引擎缺失不致命，置 None 继续。
"""
try:
    import astro_stack as ast
except Exception:                                            # 引擎缺失不致命
    ast = None

try:
    import astro_image_filter as af
except Exception:
    af = None

# v3.1.22：收帧时要问「这是不是已堆栈成品」（`pm.is_stacked_file`）——
# 判定口径归数据层，界面只调；取不到就退回不过滤（宁可按老行为收全）。
try:
    import project_model as pm
except Exception:
    pm = None
