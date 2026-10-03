# -*- coding: utf-8 -*-
"""离屏探针：采样左下角 PipelineCard 的像素，判断底板是否真的被填充。

用法：python _probe_card.py
"""
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))  # noqa: E402
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PySide6.QtWidgets import QApplication          # noqa: E402
from PySide6.QtGui import QColor                   # noqa: E402

app = QApplication([])
import astro_filter_gui_qt as gui                  # noqa: E402

win = gui.MainWindow()
win.resize(1600, 940)
win.show()
for _ in range(3):
    app.processEvents()

card = win.pipeline_card
card.on_snapshot([{"id": "p1", "name": "M31", "state": "running"},
                  {"id": "p2", "name": "NGC7000", "state": "pending"}])
card.on_stage("p1", "filter", 30, 100)
for _ in range(3):
    app.processEvents()

print("card visible :", card.isVisible())
print("card geometry:", card.geometry().getRect())
print("card attr WA_StyledBackground:",
      card.testAttribute(gui.Qt.WA_StyledBackground))
print("card autoFillBackground      :", card.autoFillBackground())

img = card.grab().toImage()
w, h = img.width(), img.height()
print("grab size    :", w, "x", h)


def px(x, y):
    c = QColor(img.pixel(x, y))
    return "#%02x%02x%02x" % (c.red(), c.green(), c.blue())


print("四角与四边中点 :", px(2, 2), px(w - 3, 2), px(2, h - 3), px(w - 3, h - 3))
print("顶部/底部中     :", px(w // 2, 2), px(w // 2, h - 3))
print("左侧/右侧中     :", px(2, h // 2), px(w - 3, h // 2))
# 卡片内部（避开内容）空白处
print("内部空隙样本    :", [px(x, y) for x, y in
                           ((w - 6, h // 2), (6, h // 2),
                            (w // 2, h - 6), (w - 6, 6))])

# 整卡非透明像素占比
opaque = sum(1 for y in range(0, h, 3) for x in range(0, w, 3)
             if QColor(img.pixel(x, y)).alpha() > 250)
total = len(range(0, h, 3)) * len(range(0, w, 3))
print("不透明像素占比 : %.1f%%（%d/%d）" % (100.0 * opaque / total, opaque, total))

# v3.0.28 的两个已知失效模式，一并体检
from PySide6.QtWidgets import QWidget as _QW           # noqa: E402

need = 0
for ch in card.findChildren(_QW):
    if ch.isVisible():
        try:
            need = max(need, ch.mapTo(card, ch.rect().topLeft()).y() + ch.height())
        except Exception:
            pass
print("高度包住内容   :", "OK" if card.height() >= need else "**被切**",
      "(height=%d 内容底=%d sizeHint=%d)" % (card.height(), need,
                                             card.sizeHint().height()))
print("底板色 / 描边  :", card.BG.name(), "/", card.BORDER.name(),
      " MARGIN =", card.MARGIN)
img.save("_probe_card.png")
print("saved _probe_card.png")
