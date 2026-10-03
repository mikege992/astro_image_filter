# -*- coding: utf-8 -*-
"""v3.0.29 8pt 栅格改版截图（真机平台，不设 offscreen）。

用法：python _shot_3029.py
产出：v3.0.29_8pt栅格_详情页.png / _三列特写.png / _项目库.png / _进度浮层.png

※ 故意走真机：离屏字体偏矮，看不出「中文折行后装不装得下」（v3.0.28 的教训）。
"""
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))  # noqa: E402
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PySide6.QtWidgets import QApplication   # noqa: E402

app = QApplication([])
import astro_filter_gui_qt as gui            # noqa: E402
import project_model as pm                   # noqa: E402

W, H = 1600, 940
win = gui.MainWindow()
win.resize(W, H)
win.show()
for _ in range(4):
    app.processEvents()

lib = win.library_page
print("platform:", app.platformName())

# ---- 1) 项目库页 ----
win._switch_page("library")
for _ in range(3):
    app.processEvents()
win.grab().save("v3.0.29_8pt栅格_项目库.png")
print("saved 项目库")

# ---- 2) 详情页（用临时 project，不碰用户数据）----
proj = pm.default_project("8pt 栅格演示")
proj["name"] = "什么脑星云"
lib.detail.load_project(proj)
lib.stack.setCurrentWidget(lib.detail)
try:
    lib.bar.hide()
except Exception:
    pass
for _ in range(4):
    app.processEvents()
win.grab().save("v3.0.29_8pt栅格_详情页.png")
print("saved 详情页")

# ---- 3) 三列卡特写 ----
try:
    d = lib.detail
    cards = [c for c in d.findChildren(gui.CardWidget)]
    top3 = sorted(cards, key=lambda c: (c.mapTo(d, c.rect().topLeft()).y(),
                                        c.mapTo(d, c.rect().topLeft()).x()))[:3]
    x0 = min(c.mapTo(d, c.rect().topLeft()).x() for c in top3)
    y0 = min(c.mapTo(d, c.rect().topLeft()).y() for c in top3)
    x1 = max(c.mapTo(d, c.rect().topLeft()).x() + c.width() for c in top3)
    y1 = max(c.mapTo(d, c.rect().topLeft()).y() + c.height() for c in top3)
    shot = d.grab()
    shot.copy(x0 - 8, y0 - 8, (x1 - x0) + 16, (y1 - y0) + 16).save(
        "v3.0.29_8pt栅格_三列特写.png")
    print("saved 三列特写 区域", x0, y0, x1, y1)
except Exception as e:
    print("三列特写失败:", e)

# ---- 4) 进度浮层 ----
try:
    card = win.pipeline_card
    card.on_snapshot([{"id": "p1", "name": "什么脑星云", "state": "running"},
                      {"id": "p2", "name": "NGC 7000 北美洲", "state": "pending"},
                      {"id": "p3", "name": "M42 猎户座大星云", "state": "pending"}])
    card.on_stage("p1", "filter", 42, 100)
    for _ in range(6):
        app.processEvents()
    card.grab().save("v3.0.29_8pt栅格_进度浮层.png")
    print("saved 进度浮层", card.width(), "x", card.height(),
          "| MARGIN =", card.MARGIN)
except Exception as e:
    print("浮层失败:", e)

win.close()
print("done")
