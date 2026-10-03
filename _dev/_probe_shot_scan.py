# -*- coding: utf-8 -*-
"""逐像素扫描线：精确判定每个控件的左/右边界、间隙、标签右缘。"""
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))  # noqa: E402
import sys
import numpy as np
from PIL import Image

path = sys.argv[1]
a = np.asarray(Image.open(path).convert("RGB")).astype(np.int16)
H, W, _ = a.shape
R, G, B = a[:, :, 0], a[:, :, 1], a[:, :, 2]
lum = a.mean(axis=2)
RED = (R - G > 30) & (R - B > 30)

def scan(y, x0, x1, step=1, tag=""):
    print("\n=== 扫描线 y=%d  x %d..%d  %s ===" % (y, x0, x1, tag))
    prev = None
    s = x0
    for x in range(x0, x1 + 2):
        v = None if x > x1 else (int(lum[y, x]) if not RED[y, x] else -1)
        if v != prev:
            if prev is not None and x - s >= 1:
                print("   x %3d..%3d  lum=%4s  (%d px)" % (s, x - 1, prev, x - s))
            prev = v; s = x

ROWS = [(50, "项目名称"), (82, "天体名"), (114, "天体类型"), (146, "星座"),
        (178, "赤经 RA"), (210, "赤纬 Dec"), (242, "标签"),
        (274, "目标备注"), (306, "封面图")]
for y, nm in ROWS:
    scan(y, 420, 552, tag=nm + " 右段")

scan(82, 140, 152, tag="天体名 左边界")
scan(334, 100, 320, tag="caption 行文字")
