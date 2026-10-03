# -*- coding: utf-8 -*-
"""渲染**真实深色主题**的详情页截图（实机外观）。

与 _probe_switch_geom.py 的区别：那个只 setTheme(DARK)，qfluentwidgets 的 QSS 会
接管大部分控件，但**未注册 QSS 的原生容器**（QScrollArea 视口 / QFrame 等）仍保留
浅色 QApplication 调色板 → 深色下卡片仍是白底、浅色文字糊在白底上看不清。
这里复刻 astro_filter_gui_qt._apply_app_palette 的深色分支，补上这一步。

用法：
    QT_QPA_PLATFORM=windows python _probe_shot_dark.py 1522 900 _shot_dark_out.png
"""
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))  # noqa: E402
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PySide6.QtGui import QColor, QPalette  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402
from qfluentwidgets import Theme, setTheme  # noqa: E402

W = int(sys.argv[1]) if len(sys.argv) > 1 else 1522
H = int(sys.argv[2]) if len(sys.argv) > 2 else 900
OUT = sys.argv[3] if len(sys.argv) > 3 else "_shot_dark_out.png"

app = QApplication([])
setTheme(Theme.DARK)

# —— 复刻 astro_filter_gui_qt._apply_app_palette("dark") 的取值 ——
pal = QPalette()
base = QColor(32, 32, 32)
window = QColor(32, 32, 32)
text = QColor(240, 240, 240)
btn = QColor(45, 45, 45)
for role, col in ((QPalette.Window, window),
                  (QPalette.WindowText, text),
                  (QPalette.Base, base),
                  (QPalette.AlternateBase, window),
                  (QPalette.Text, text),
                  (QPalette.Button, btn),
                  (QPalette.ButtonText, text),
                  (QPalette.ToolTipBase, base),
                  (QPalette.ToolTipText, text)):
    pal.setColor(role, col)
app.setPalette(pal)

import project_lib_qt as pl  # noqa: E402
import project_model as pm   # noqa: E402

page = pl.ProjectDetailView(None)
proj = pm.default_project("深色截图")
proj["name"] = "IC 1805 心脏星云"
proj["gear"]["telescope"] = "WO Seestar S50 Pro"
page.load_project(proj)
page.resize(W, H)
page.show()
for _ in range(6):
    app.processEvents()
QTest.qWait(400)          # 让 120ms 的滑块动画走完，否则截到中途
for _ in range(6):
    app.processEvents()

page.grab().save(OUT)
print("saved %s %dx%d" % (OUT, W, H))
