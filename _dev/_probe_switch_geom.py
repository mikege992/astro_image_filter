# -*- coding: utf-8 -*-
"""量出详情页里开关/输入控件的**页面绝对坐标**，并据此裁剪放大图。

与 _probe_layout.py 的区别：那个量的是相对父卡片的坐标，这个量的是
相对整页的绝对坐标，可以直接拿去裁截图。

用法：
    QT_QPA_PLATFORM=windows python _probe_switch_geom.py 1522 900 _shot_win_now.png
"""
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))  # noqa: E402
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PySide6.QtCore import QPoint  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import (QApplication, QAbstractSpinBox,  # noqa: E402
                               QComboBox, QLineEdit)

import project_lib_qt as pl  # noqa: E402
import project_model as pm   # noqa: E402

W = int(sys.argv[1]) if len(sys.argv) > 1 else 1522
H = int(sys.argv[2]) if len(sys.argv) > 2 else 900
OUT = sys.argv[3] if len(sys.argv) > 3 else "_shot_win_now.png"
DARK = len(sys.argv) > 4 and sys.argv[4].lower() in ("dark", "1", "true")

app = QApplication([])
if DARK:
    # 实机是恒定深色主题（astro_filter_gui_qt.apply_theme → setTheme(Theme.DARK)）。
    # 不设主题时 isDarkTheme() 为假，开关圆点会按浅色分支画成白色，与实机不符。
    from qfluentwidgets import Theme, setTheme
    setTheme(Theme.DARK)

page = pl.ProjectDetailView(None)
proj = pm.default_project("截图")
proj["name"] = "IC 1805 心脏星云"
proj["gear"]["telescope"] = "WO Seestar S50 Pro"
page.load_project(proj)
page.resize(W, H)
page.show()
for _ in range(6):
    app.processEvents()
# 滑块是 120ms 的 QPropertyAnimation，由定时器驱动——只 processEvents 不推进时间，
# 截到的圆点会停在动画中途（看起来「偏左、没贴右端」）。必须让时间真的流逝。
QTest.qWait(400)
for _ in range(6):
    app.processEvents()

# ---- 开关（qfluentwidgets SwitchButton）----
sws = []
try:
    from qfluentwidgets import SwitchButton
    for sw in page.findChildren(SwitchButton):
        p = sw.mapTo(page, QPoint(0, 0))
        sws.append((p.y(), p.x(), p.x() + sw.width(), sw.isChecked()))
except Exception as e:  # noqa: BLE001
    print("no SwitchButton:", e)

print("=== 开关（y, x0, x1, checked）===")
for row in sorted(sws):
    print("  ", row)
print("开关右缘集合:", sorted({r[2] for r in sws}))

# ---- 输入类控件右缘，作为列基准线 ----
edges = []
for cls in (QLineEdit, QComboBox, QAbstractSpinBox):
    for c in page.findChildren(cls):
        p = c.mapTo(page, QPoint(0, 0))
        edges.append((p.y(), p.x(), p.x() + c.width()))
print("=== 输入控件右缘集合 ===")
print("  ", sorted({e[2] for e in edges}))
print("=== 输入控件前 12 条（y, x0, x1）===")
for row in sorted(edges)[:12]:
    print("  ", row)

# ---- 裁剪 ----
pix = page.grab()
pix.save(OUT)
print("saved", OUT, pix.width(), pix.height())

try:
    from PIL import Image
    im = Image.open(OUT).convert("RGB")

    def band(y0, y1, x0, x1, z, name):
        c = im.crop((x0, y0, x1, y1))
        c = c.resize((int(c.width * z), int(c.height * z)), Image.LANCZOS)
        fn = "_shot_%s.png" % name
        c.save(fn)
        print("写出", fn, c.size)

    # 右半屏 = 输出卡，左半屏 = 处理卡（含校准段）
    right = [r for r in sws if r[1] >= W // 2]
    left = [r for r in sws if r[1] < W // 2]
    if right:
        band(min(r[0] for r in right) - 30, max(r[0] for r in right) + 70,
             min(r[1] for r in right) - 340, max(r[2] for r in right) + 28,
             2, "P_输出卡_开关与输入框右缘")
    if left:
        band(min(r[0] for r in left) - 40, max(r[0] for r in left) + 40,
             min(r[1] for r in left) - 330, max(r[2] for r in left) + 28,
             2, "Q_处理卡_开关与输入框右缘")
    band(20, H - 20, 0, W, 1, "R_整页")
except Exception as e:  # noqa: BLE001
    print("crop skipped:", e)
