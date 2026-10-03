# -*- coding: utf-8 -*-
"""一次性探针：人工确认「新建项目悬浮卡片」的遮罩是否真的盖在窗口上（真机）。

⚠️ 只用于人工核验，**不用于产出交付图**：`grabWindow(0)` 抓的是屏幕像素，
谁在最前台就抓谁——自动化/非交互会话下主窗口常被别的窗口盖住，结果不可复现。
交付图请用 `_shot_3030.py` 的确定性合成路径（见 GOTCHAS G21）。

MaskDialogBase 是 WA_TranslucentBackground 的顶层窗口，widget.grab() 抓不到
它的内容；这里走 exec()（真实使用路径），并在事件循环里截图。

运行：& "…\\Python\\pythoncore-3.14-64\\python.exe" _shot_dialog.py  （须带 PySide6）
"""
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))  # noqa: E402
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PySide6.QtCore import QTimer                 # noqa: E402
from PySide6.QtWidgets import QApplication        # noqa: E402

app = QApplication([])
import astro_filter_gui_qt as gui                 # noqa: E402
import project_lib_qt as pl                       # noqa: E402

win = gui.MainWindow()
win.resize(1280, 800)
win.show()
for _ in range(4):
    app.processEvents()

dlg = pl.NewProjectDialog(win.library_page)
dlg.e_name.setText("M42 窄带 SHO")
dlg.e_dev.setText("ZWO Seestar S30 Pro")
dlg.e_dir.setText("H:/astro_image_filter/demo_frames")


def shoot():
    print("dialog size   :", dlg.size().width(), "x", dlg.size().height())
    print("mask visible  :", dlg.windowMask.isVisible(),
          "| geom", dlg.windowMask.geometry().width(),
          "x", dlg.windowMask.geometry().height())
    print("card geom     :", dlg.widget.geometry().x(), dlg.widget.geometry().y(),
          dlg.widget.width(), "x", dlg.widget.height())
    scr = app.primaryScreen().grabWindow(0)
    scr.save("v3.0.30_新建卡片_整屏.png")
    print("saved 整屏", scr.width(), "x", scr.height())
    dlg.widget.grab().save("v3.0.30_新建项目卡片_本体.png")
    QTimer.singleShot(300, lambda: (dlg.reject(), app.quit()))
    QTimer.singleShot(900, lambda: os._exit(0))


QTimer.singleShot(500, shoot)
dlg.exec()
print("exec returned")
os._exit(0)
