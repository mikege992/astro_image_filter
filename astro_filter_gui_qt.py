#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""AstroImageFilter 主程序入口（薄壳）。

界面实现已按职责拆分到包 `astro_gui/`（见包内各子模块 docstring）。本文件只做两件事：

1. 保留原来的命令行入口——
       python astro_filter_gui_qt.py [--selftest shots|filter|stack ...]
   `启动_GUI.bat` 与 `dev.py smoke` 都按这个用法调用，**未变**；
2. 把包内全部名字再导出，`import astro_filter_gui_qt as gui; gui.__version__`
   之类的旧写法照旧可用。

真正的主窗口 / 各页 / 工具函数都在 `astro_gui` 包里。
"""
import sys

from astro_gui import *                 # noqa: F401,F403
from astro_gui import __version__       # noqa: F401
from astro_gui.entry import main

if __name__ == "__main__":
    sys.exit(main())
