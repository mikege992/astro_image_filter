# -*- coding: utf-8 -*-
"""连通域分析 v2：剔除红色批注像素后，拆出每个控件的精确矩形。"""
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))  # noqa: E402
import sys
from collections import deque
import numpy as np
from PIL import Image

path = sys.argv[1]
a = np.asarray(Image.open(path).convert("RGB")).astype(np.int16)
H, W, _ = a.shape
R, G, B = a[:, :, 0], a[:, :, 1], a[:, :, 2]
lum = a.mean(axis=2)

RED = (R - G > 30) & (R - B > 30)            # 用户画的批注
M = (lum >= 62) & (~RED)

lab = np.zeros((H, W), np.int32)
cur = 0
comps = []
for y in range(H):
    for x in range(W):
        if M[y, x] and lab[y, x] == 0:
            cur += 1
            q = deque([(y, x)]); lab[y, x] = cur
            ys, xs = [], []
            while q:
                cy, cx = q.popleft()
                ys.append(cy); xs.append(cx)
                for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    ny, nx = cy + dy, cx + dx
                    if 0 <= ny < H and 0 <= nx < W and M[ny, nx] and lab[ny, nx] == 0:
                        lab[ny, nx] = cur; q.append((ny, nx))
            if len(ys) > 120:
                comps.append((min(xs), min(ys), max(xs), max(ys), len(ys)))

comps.sort(key=lambda c: (c[1], c[0]))
elems = [c for c in comps if c[2] - c[0] + 1 >= 40 and c[3] - c[1] + 1 >= 18]

NAMES = ["项目名称", "天体名", "天体类型", "星座", "赤经 RA", "赤纬 Dec",
         "标签", "目标备注", "封面图"]
print("=== 控件级元素 ===")
for i, (x0, y0, x1, y1, n) in enumerate(elems, 1):
    print("  #%d  x %3d..%3d  w=%3d   y %3d..%3d  h=%2d"
          % (i, x0, x1, x1 - x0 + 1, y0, y1, y1 - y0 + 1))

print("\n右缘集合:", sorted({c[2] for c in elems}))
print("左缘集合:", sorted({c[0] for c in elems}))
print("控件高集合:", sorted({c[3] - c[1] + 1 for c in elems}))
tops = sorted({c[1] for c in elems})
print("顶缘集合:", tops)
print("行节距:", [b - a_ for a_, b in zip(tops, tops[1:])])

# 标签列文字右缘
print("\n=== 每一行「标签文字」的右缘（x<145 内的文字层）===")
TXT = (lum > 110) & (~RED)
bands = sorted({c[1] for c in elems})
for y0, y1, nm in zip(bands, [c[3] for c in elems], NAMES):
    sub = TXT[y0:y1 + 1, 11:146]
    colsum = sub.sum(axis=0)
    xs = np.flatnonzero(colsum > 0)
    if xs.size:
        print("  %-9s 标签 x %3d..%3d   右缘=%3d  宽=%2d"
              % (nm, int(xs[0]) + 11, int(xs[-1]) + 11, int(xs[-1]) + 11, int(xs[-1]) - int(xs[0]) + 1))

# caption 行文字范围
print("\n=== caption 行（y 322..352）文字范围 ===")
sub = TXT[322:353, 11:549]
xs = np.flatnonzero(sub.sum(axis=0) > 0)
if xs.size:
    print("  文字 x %d..%d  （共 %d px）" % (int(xs[0]) + 11, int(xs[-1]) + 11, xs.size))
