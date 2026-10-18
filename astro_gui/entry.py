# -*- coding: utf-8 -*-
"""astro_gui.entry —— 命令行入口（`_parse_argv` / `main`）。

（自原单文件 `astro_filter_gui_qt.py` 拆分而来；对外接口由包 `__init__` 再导出。）
"""
import os
import sys

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

import applog

from .config import config_dir, config_path
from .mainwindow import MainWindow
from .theme import prime_dark_theme
from .version import __version__


def _parse_argv(argv):
    args = {"selftest": "", "out_dir": "", "input": "", "limit": "0", "json": "",
            "shot": "", "png_only": False}
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--selftest" and i + 1 < len(argv):
            args["selftest"] = argv[i + 1]
            i += 2
        elif a == "--out-dir" and i + 1 < len(argv):
            args["out_dir"] = argv[i + 1]
            i += 2
        elif a == "--input" and i + 1 < len(argv):
            args["input"] = argv[i + 1]
            i += 2
        elif a == "--limit" and i + 1 < len(argv):
            args["limit"] = argv[i + 1]
            i += 2
        elif a == "--json" and i + 1 < len(argv):
            args["json"] = argv[i + 1]
            i += 2
        elif a == "--shot" and i + 1 < len(argv):
            args["shot"] = argv[i + 1]
            i += 2
        elif a == "--png-only":
            args["png_only"] = True
            i += 1
        else:
            i += 1
    return args


def main():
    # v3.1.55：命令行参数提前解出来——后面要靠 `--selftest` 决定「弹不弹启动
    # 提示窗」（自检要截图，不能被一个总在最前面的窗口挡住）。解析只读 sys.argv，
    # 不依赖任何控件，提前没有副作用。
    args = _parse_argv(sys.argv[1:])
    if sys.platform == "win32":
        try:                       # 任务栏图标按进程聚合显示
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
                "AstroImageFilter.Qt.3")
        except Exception:
            pass
    # v3.0.70：日志出口初始化。① 注入**权威** config_dir（就用本文件已有的那个，
    # 不另起一套口径）；② 装全局崩溃兜底 —— 此前 Qt 版一个都没装，任何没被主动
    # 接住的异常都会静默消失（pythonw 启动时连控制台都没有），这正是「失败被当成
    # 成功」能瞒过去的帮凶之一。
    applog.configure(config_dir=config_dir(), app_version=__version__)
    applog.install_crash_handler()
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv)
    # v3.0.97：**造窗口之前**先把深色落地。控件库出厂默认是浅色主题，晚了会被
    # 先按浅色构造一轮（Win11 上还会连带把 mica 玻璃底落成浅色），这正是
    # 「启动先白一下」的根。详见 prime_dark_theme()。
    prime_dark_theme()
    win = MainWindow()
    # v3.0.3：默认启动即最大化。showMaximized() 由系统按「屏幕可用区」铺满，
    # 任务栏不被遮挡；此前 _apply_geometry() 设好的普通尺寸 / 位置会被 Qt 记为
    # normalGeometry，用户点「还原」即可回到原来的大小与位置。
    if getattr(win, "_start_maximized", True):
        win.showMaximized()
    else:
        win.show()
    # v3.1.59：主窗口已经摆上桌面 → 把启动小窗**原地**换成「版本 + 本版更新 +
    # 署名」，点一下就走。此前这里是「关掉小窗 + 弹一张 Qt 信息卡」，那张卡是
    # ApplicationModal 的 QDialog：代码不等它，但它挡死主窗口的一切点击，只要
    # 没被关掉（按钮没响应、或被那张 WS_EX_TOPMOST 的小窗压在下面），用户看到
    # 的就是「界面卡死」。现在只有一个小窗，没有模态，也就没有能被卡住的东西。
    # 自检要截图，直接把小窗收掉、不弹更新。
    try:
        import app_splash
        if args["selftest"]:
            app_splash.stop()
        else:
            from . import whatsnew
            app_splash.show_release(
                version=__version__,
                items=whatsnew.LATEST,
                author=whatsnew.AUTHOR,
                product=whatsnew.PRODUCT,
                subtitle=whatsnew.SUBTITLE,
                section=whatsnew.LATEST_TITLE)
    except Exception:
        pass
    if not args["selftest"]:
        print("AstroImageFilter v%s（Qt/Fluent GUI）—— 识别引擎 astro_image_filter 未改动；"
              "堆栈引擎 astro_stack v1.19.0（新增天光背景归一化，默认关闭，"
              "关闭时与 v1.18.0 逐位一致）" % __version__)
        print("配置：%s" % config_path())
    if args["selftest"] == "shots":
        win.selftest_shots(args["out_dir"] or os.path.join(os.getcwd(), "shots"))
    elif args["selftest"] == "filter":
        win.selftest_filter(args["input"], args["limit"], args["json"], args["shot"])
    elif args["selftest"] == "stack":
        win.selftest_stack(args["input"], args["limit"],
                           args["out_dir"] or os.path.join(os.getcwd(), "stack_out"),
                           args["json"], args["shot"], args["png_only"])
    return app.exec()
