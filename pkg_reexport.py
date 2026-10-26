# -*- coding: utf-8 -*-
"""pkg_reexport —— 「把子模块的名字全量灌回包命名空间」的唯一实现。

本项目有三个包是从**单文件**拆出来的：`astro_gui`、`project_lib_qt`、
`stack_page_qt`。调用方（界面代码、自检脚本、外部用法）大量沿用旧写法
`gui.xxx` / `pl.xxx` / `sp.xxx`，所以每个包的 `__init__.py` 末尾都要把子模块的
名字全部再导出一次。

这段样板原先在三处**逐字重复**，v3.1.130 起统一到这里。

用法（包 `__init__.py` 末尾）：

    from pkg_reexport import reexport
    __all__ = reexport(globals(), _SUBMODULES)

注意：本模块**不负责 import 子模块**，`_SUBMODULES` 必须由调用方先导入好。
"""


def reexport(pkg_globals, submodules):
    """把 `submodules` 的全部公开名字写进 `pkg_globals`，返回 `__all__` 列表。

    两个副作用，与拆分前的行为逐条对应：

    1. `pkg_globals` 写入全部名字 —— 同名以**靠后的子模块**为准，与原先的
       覆盖顺序一致；
    2. 每个子模块自身以短名挂上（如 `astro_gui.mainwindow`），用 `setdefault`，
       **不覆盖**已有的同名名字。

    `__all__` 按「子模块顺序 → 模块内定义顺序」排列并去重，顺序与原先一致
    （`from astro_gui import *` 的导入顺序依赖它）。
    """
    names = []
    seen = set()
    for m in submodules:
        for k, v in vars(m).items():
            if k.startswith("__") and k.endswith("__"):
                continue
            pkg_globals[k] = v
            if k not in seen:
                seen.add(k)
                names.append(k)
    for m in submodules:
        pkg_globals.setdefault(m.__name__.rsplit(".", 1)[-1], m)
    return names
