# -*- coding: utf-8 -*-
"""量校准段（含数值参数行）的页面绝对坐标，核查是否与上方常规行对齐。

用法：
    QT_QPA_PLATFORM=offscreen python _probe_calib.py 1522 900
"""
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))  # noqa: E402
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PySide6.QtCore import QPoint  # noqa: E402
from PySide6.QtWidgets import (QApplication, QAbstractSpinBox,  # noqa: E402
                               QLabel, QLineEdit)

import project_lib_qt as pl  # noqa: E402
import project_model as pm   # noqa: E402

W = int(sys.argv[1]) if len(sys.argv) > 1 else 1522
H = int(sys.argv[2]) if len(sys.argv) > 2 else 900

app = QApplication([])
page = pl.ProjectDetailView(None)
proj = pm.default_project("探针")
proj["name"] = "IC 1805 心脏星云"
page.load_project(proj)
page.resize(W, H)
page.show()
for _ in range(6):
    app.processEvents()

print("常量 FORM_LABEL_W=%d FORM_CELL_LABEL_W=%d FORM_COL_GAP=%d"
      % (pl.FORM_LABEL_W, pl.FORM_CELL_LABEL_W, pl.FORM_COL_GAP))
print()
print("=== y>=700（校准段）标签：text / 右缘 / 起点 ===")
rows = []
for lb in page.findChildren(QLabel):
    p = lb.mapTo(page, QPoint(0, 0))
    if p.y() >= 700 and p.x() < 400 and lb.text():
        rows.append((p.y(), p.x() + lb.width(), p.x(), lb.text(), lb.width()))
for y, xr, x0, t, w in sorted(rows):
    print("  y=%-4d 右缘=%-4d 左缘=%-4d 宽=%-4d %r" % (y, xr, x0, w, t))
print("  校准段标签右缘集合:", sorted({r[1] for r in rows}))
print()

print("=== y>=700 数值/输入控件：起点 / 右缘 ===")
crows = []
for cls in (QAbstractSpinBox, QLineEdit):
    for c in page.findChildren(cls):
        p = c.mapTo(page, QPoint(0, 0))
        if p.y() >= 700 and p.x() < 760:
            crows.append((p.y(), p.x(), p.x() + c.width(), cls.__name__))
for y, x0, x1, n in sorted(crows):
    print("  y=%-4d 左缘=%-4d 右缘=%-4d %s" % (y, x0, x1, n))
print("  校准段控件左缘集合:", sorted({r[1] for r in crows}))

print()
print("=== 对照：校准段之上的常规行（y 600~700）===")
for lb in sorted(page.findChildren(QLabel), key=lambda x: x.mapTo(page, QPoint(0, 0)).y()):
    p = lb.mapTo(page, QPoint(0, 0))
    if 590 <= p.y() < 700 and p.x() < 400 and lb.text():
        print("  标签 y=%-4d 右缘=%-4d %r" % (p.y(), p.x() + lb.width(), lb.text()))
for cls in (QAbstractSpinBox, QLineEdit):
    for c in page.findChildren(cls):
        p = c.mapTo(page, QPoint(0, 0))
        if 590 <= p.y() < 700 and p.x() < 760:
            print("  控件 y=%-4d 左缘=%-4d 右缘=%-4d %s"
                  % (p.y(), p.x(), p.x() + c.width(), cls.__name__))
