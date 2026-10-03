# -*- coding: utf-8 -*-
"""量化：每行字段的「内容宽度 vs 控件宽度」空置率，以及标签列的实际占用。"""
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

ROWS = [(36, 63, "项目名称", 149, 538), (68, 95, "天体名", 149, 462),
        (100, 127, "天体类型", 149, 538), (132, 159, "星座", 149, 538),
        (164, 191, "赤经 RA", 149, 538), (196, 223, "赤纬 Dec", 149, 538),
        (228, 255, "标签", 149, 538), (260, 287, "目标备注", 149, 538),
        (292, 319, "封面图", 149, 506)]

print("=== 标签列实际占用（右缘统一 = 右对齐线）===")
lab_lefts = []
for y0, y1, nm, fx0, fx1 in ROWS:
    sub = (lum[y0 + 6:y1 - 5, 12:146] > 110) & (~RED[y0 + 6:y1 - 5, 12:146])
    xs = np.flatnonzero(sub.sum(axis=0) > 0)
    if xs.size:
        l, r = int(xs[0]) + 12, int(xs[-1]) + 12
        lab_lefts.append(l)
        print("  %-9s  x %3d..%3d  宽=%3d" % (nm, l, r, r - l + 1))
print("  标签列可用起点 = 卡片内左边距 21；右对齐线 = 136")
print("  → 最长标签 %d px，标签列实际占 %d px"
      % (max(136 - l + 1 for l in lab_lefts), max(136 - l + 1 for l in lab_lefts)))

print("\n=== 每行内容宽度 vs 控件宽度（空置率）===")
print("  %-9s  控件w  内容x0..x1  内容w  空置   空置率" % "行")
tot = []
for y0, y1, nm, fx0, fx1 in ROWS:
    inner = (lum[y0 + 4:y1 - 3, fx0 + 4:fx1 - 1] > 100) & \
            (~RED[y0 + 4:y1 - 3, fx0 + 4:fx1 - 1])
    xs = np.flatnonzero(inner.sum(axis=0) > 0)
    W = fx1 - fx0 + 1
    if xs.size:
        cx0 = int(xs[0]) + fx0 + 4
        cx1 = int(xs[-1]) + fx0 + 4
        cw = cx1 - cx0 + 1
        # 内容左起点相对控件左缘
        off = cx0 - fx0
        free = 538 - 4 - cx1          # 到公共右对齐线(538)还差多少
        r = 100.0 * free / (538 - fx0 + 1)
        print("  %-9s  %4d   %3d..%3d   %4d  %4d   %4.0f%%   (内容起点距控件左缘 %d)"
              % (nm, W, cx0, cx1, cw, free, r, off))
        tot.append((nm, cw, free))
    else:
        print("  %-9s  %4d   (空)" % (nm, W))

print("\n=== 汇总 ===")
if tot:
    print("  最宽内容 %d px（%s）" % (max(t[1] for t in tot),
                                    max(tot, key=lambda t: t[1])[0]))
    print("  平均内容宽 %.0f px，控件宽 390 px" % (sum(t[1] for t in tot) / len(tot)))
    print("  平均空置率 %.0f%%" % (sum(100.0 * t[2] / 390 for t in tot) / len(tot)))
