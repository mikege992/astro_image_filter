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
