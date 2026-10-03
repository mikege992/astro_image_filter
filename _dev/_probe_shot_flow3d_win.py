# -*- coding: utf-8 -*-
"""_probe_shot_flow3d_win.py —— 真机渲染 v3.0.36 封面流（windows 平台 + 真实封面）。

渲染两个宽度（1000 / 1900，模拟默认窗口与最大化）各存一张 png，
验证：侧卡为 iPod 同款梯形透视、倒影随梯形倾斜、宽度自适应铺满整窗。
"""
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))  # noqa: E402
import json
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "windows")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PySide6.QtGui import QImage, QColor, QPalette          # noqa: E402
from PySide6.QtWidgets import QApplication                   # noqa: E402
from qfluentwidgets import Theme, setTheme                   # noqa: E402

import project_lib_qt as pl                                  # noqa: E402
import project_model as pm                                   # noqa: E402


def shoot(view, width, out, height=560):
    view.resize(width, height)
    img = QImage(view.size(), QImage.Format_ARGB32)
    img.fill(QColor(0, 0, 0))
    view.render(img)
    img.save(out)
    print("写出", out, img.width(), "x", img.height())


def main():
    app = QApplication([])
    # 复刻 _probe_shot_dark.py：setTheme(DARK) + 同步深色 palette（isDarkTheme 才为真）
    setTheme(Theme.DARK)
    pal = QPalette()
    base = QColor(32, 32, 32)
    text = QColor(240, 240, 240)
    for role, col in ((QPalette.Window, base), (QPalette.WindowText, text),
                      (QPalette.Base, base), (QPalette.AlternateBase, base),
                      (QPalette.Text, text), (QPalette.Button, QColor(45, 45, 45)),
                      (QPalette.ButtonText, text), (QPalette.ToolTipBase, base),
                      (QPalette.ToolTipText, text)):
        pal.setColor(role, col)
    app.setPalette(pal)
    lib = json.load(open(pm.library_path(), encoding="utf-8"))
    projs = pm.sort_projects(lib.get("projects", []), "modified")
    print("项目数:", len(projs))
    view = pl.CoverFlowView()
    view.set_projects(projs)
    view._offset = view._target = 2.0
    shoot(view, 1000, "_shot_flow36_w1000.png")
    shoot(view, 1900, "_shot_flow36_w1900.png")
    shoot(view, 1900, "_shot_flow44_max.png", height=900)   # v3.0.44 最大化


if __name__ == "__main__":
    main()
