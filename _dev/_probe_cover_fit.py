# -*- coding: utf-8 -*-
"""封面比例体检：封面源图是 3:2 横图时，画进 3:4 的封面框会不会被拉伸？

做法：造一张**已知比例**的测试图（3:2 横图，画一个正圆 + 正方形网格），
当成项目封面，渲染 CoverFlowView 中间那张，然后量：
  - 正圆在画面上是否还是正圆（长宽比 1:1）
  - 画面里出现的比例 = 框比例(240/320=0.75) 还是 原图比例(1.5)

用法：
    python _probe_cover_fit.py [输出png]
"""
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))  # noqa: E402
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, QRectF, Qt          # noqa: E402
from PySide6.QtGui import QColor, QImage, QPainter, QPen  # noqa: E402
from PySide6.QtWidgets import QApplication            # noqa: E402

OUT = sys.argv[1] if len(sys.argv) > 1 else "_shot_cover_fit.png"
SW, SH = 900, 600          # 源图 3:2 横图（典型成片导出比例）

app = QApplication([])
import project_lib_qt as pl                            # noqa: E402
import project_model as pm                             # noqa: E402

# ---- 1. 造一张 3:2 的测试图：正圆 + 网格 + 四角标记 ----
img = QImage(SW, SH, QImage.Format_RGB32)
p = QPainter(img)
p.fillRect(0, 0, SW, SH, QColor(24, 34, 60))
p.setPen(QPen(QColor(90, 110, 150), 2))
for x in range(0, SW, 100):
    p.drawLine(x, 0, x, SH)
for y in range(0, SH, 100):
    p.drawLine(0, y, SW, y)
p.setPen(QPen(QColor(255, 90, 90), 6))
p.drawEllipse(QPoint(SW // 2, SH // 2), 200, 200)      # 正圆：拉伸后会变椭圆
p.setPen(QPen(QColor(255, 230, 90), 0))
p.drawRect(0, 0, SW - 1, SH - 1)
p.end()
TEST = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_probe_cover_src.png")
img.save(TEST)
print("源图 %dx%d  比例 %.3f (3:2)" % (SW, SH, SW / SH))

# ---- 2. 做成项目封面，渲染封面流 ----
proj = pm.default_project("比例体检")
proj["cover"] = TEST
view = pl.CoverFlowView()
view.resize(1200, 640)
view.set_projects([proj])
view.show()
for _ in range(8):
    app.processEvents()
view.grab().save(OUT)

# ---- 3. 量画面中间那张封面里红圆的外接框 ----
im = QImage(OUT)
W, H = im.width(), im.height()
red = []
for y in range(H):
    for x in range(W):
        c = im.pixelColor(x, y)
        if c.red() > 180 and c.green() < 120 and c.blue() < 120:
            red.append((x, y))
if not red:
    print("没找到红圆（渲染可能失败）")
    raise SystemExit(1)
x0 = min(r[0] for r in red); x1 = max(r[0] for r in red)
y0 = min(r[1] for r in red); y1 = max(r[1] for r in red)
bw, bh = x1 - x0, y1 - y0
print("画面 %dx%d" % (W, H))
print("红圆外接框 %dx%d  宽高比 %.3f  （原本是正圆，应 ≈1.0）" % (bw, bh, bw / max(1, bh)))
if bw / max(1, bh) < 0.85:
    print("→ 圆被【横向压扁】= 横图被拉成竖图（封面比例 3:4），确认存在拉伸")
elif bw / max(1, bh) > 1.18:
    print("→ 圆被【纵向压扁】")
else:
    print("→ 圆仍是正圆，比例未被破坏")

# 黄框（原图边缘）是否可见：可见说明画的是「整张原图」而不是裁切填满
yellow = 0
for y in range(H):
    for x in range(W):
        c = im.pixelColor(x, y)
        if c.red() > 200 and c.green() > 180 and c.blue() < 120:
            yellow += 1
print("黄框像素 %d 张（>0 说明原图四边都还看得见 = 没裁切）" % yellow)
print("写出 %s" % OUT)
