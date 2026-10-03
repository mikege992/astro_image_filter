# -*- coding: utf-8 -*-
"""量各层文字的字形高/宽，判断排版层级。"""
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))  # noqa: E402
import sys
import numpy as np
from PIL import Image

path = sys.argv[1]
a = np.asarray(Image.open(path).convert("RGB")).astype(np.int16)
R, G, B = a[:, :, 0], a[:, :, 1], a[:, :, 2]
lum = a.mean(axis=2)
RED = (R - G > 30) & (R - B > 30)

def box(x0, y0, x1, y1, name, thr=110):
    sub = (lum[y0:y1, x0:x1] > thr) & (~RED[y0:y1, x0:x1])
    ys = np.flatnonzero(sub.sum(axis=1) > 0)
    xs = np.flatnonzero(sub.sum(axis=0) > 0)
    if not ys.size:
        print("  %-16s 无文字" % name); return
    h = int(ys[-1] - ys[0] + 1); w = int(xs[-1] - xs[0] + 1)
    print("  %-16s 字高=%2d  宽=%3d   y %3d..%3d   x %3d..%3d"
          % (name, h, w, int(ys[0]) + y0, int(ys[-1]) + y0,
             int(xs[0]) + x0, int(xs[-1]) + x0))

print("=== 各层文字实测 ===")
box(18, 12, 60, 34, "标题「概览」")
box(81, 40, 140, 60, "标签「项目名称」")
box(160, 40, 250, 60, "值 M31")
box(160, 102, 260, 126, "值「星系」")
box(160, 230, 420, 254, "占位符(标签行)")
box(149, 324, 300, 346, "caption")
box(498, 70, 534, 94, "按钮「识别」(含图标)")
box(505, 70, 534, 94, "按钮文字「识别」")
box(515, 296, 535, 318, "封面图图标")

print("\n=== 卡片内边距复核 ===")
print("  卡片 x 11..549  y 7..356")
print("  标题顶 y=17  → 上内边距 %d" % (17 - 7))
print("  首行控件顶 y=36，标题底 y=28 → 标题到内容 %d" % (36 - 28))
print("  末行控件底 y=319，caption 底 y=340 →  卡片底 y=356，下内边距 %d" % (356 - 340))
print("  卡片左 11 → 内容左 21，左内边距 %d" % (21 - 11))
print("  卡片右 549 → 控件右 538，右内边距 %d" % (549 - 538))
