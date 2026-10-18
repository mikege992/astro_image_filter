#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""AstroImageFilter 主程序入口（薄壳）。

界面实现已按职责拆分到包 `astro_gui/`（见包内各子模块 docstring）。本文件只做三件事：

1. **先把启动小窗摆出来**（v3.1.55，v3.1.59 起只在主进程里摆）——`app_splash`
   只用标准库 ctypes 画一个 Win32 小窗，导入成本接近 0；下面 `from astro_gui import *`
   那一步要吃掉 1.5 秒左右（PySide6 + qfluentwidgets），这段时间里屏幕上有东西可看，
   用户不会以为「双击没反应」又去双击第二遍。所以这几行必须留在**最上面**，
   任何重库都不许插到它前面；
2. 保留原来的命令行入口——
       python astro_filter_gui_qt.py [--selftest shots|filter|stack ...]
   `启动_GUI.bat` 与 `dev.py smoke` 都按这个用法调用，**未变**；
3. 把包内全部名字再导出，`import astro_filter_gui_qt as gui; gui.__version__`
   之类的旧写法照旧可用。

真正的主窗口 / 各页 / 工具函数都在 `astro_gui` 包里。
"""
import sys

# ★ 启动小窗：必须在下面所有重库导入之前。`app_splash` 任何异常都自己吞，
#   连 import 失败（比如打包时漏了文件）也不许影响启动。
#
# ⚠️⚠️ 必须判 `__name__ == "__main__"`（v3.1.59 的「小提示框自动弹出来还卡死」
# 就是这个坑）：堆栈时的多进程 worker 由 `spawn` 启动，子进程会把**主入口模块
# 重新导入一遍**（那时 `__name__` 是 `"__mp_main__"`）。模块顶层这几行不设防的话，
# 每个 worker 都会在屏幕正中再开一个启动小窗，而且永远走不到下面的 `__main__`
# 分支、也就永远没人 `stop()` —— 桌面上一下冒出十来个盖在最前面、又不响应任何
# 操作的小黑框。实测一台机器上挂了 11 个。
_IS_MAIN = __name__ == "__main__"
app_splash = None
if _IS_MAIN:
    try:
        import app_splash
    except Exception:                   # pragma: no cover
        app_splash = None
    if app_splash is not None:
        try:
            # v3.1.62：卡面内容（版本号 / 本版更新 / 署名）由 app_splash 自己按文件
            # 读 astro_gui/version.py 与 astro_gui/whatsnew.py —— 那一步不能 import
            # astro_gui 包，否则就把下面要等的 1.5 秒提前吃掉了。
            app_splash.start()
        except Exception:
            pass

from astro_gui import *                 # noqa: E402,F401,F403
from astro_gui import __version__       # noqa: E402,F401
from astro_gui.entry import main        # noqa: E402

if __name__ == "__main__":
    _code = 0
    try:
        _code = main()
    finally:
        # main() 里已经关过一次；这里兜底（比如启动中途抛异常，小窗还在）
        if app_splash is not None:
            try:
                app_splash.stop()
            except Exception:
                pass
    sys.exit(_code)
