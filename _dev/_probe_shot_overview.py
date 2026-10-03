# -*- coding: utf-8 -*-
"""对用户截图做像素级量测 v4：逐行打印完整游程，精确还原每个行内元素。"""
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))  # noqa: E402
import sys
import numpy as np
from PIL import Image

path = sys.argv[1]
a = np.asarray(Image.open(path).convert("RGB")).astype(np.int16)
H, W, _ = a.shape
lum = a.mean(axis=2).round().astype(int)

def runs(y, minlen=2):
    row = lum[y]
    out, s = [], 0
    for x in range(1, W):
        if row[x] != row[s]:
            if x - s >= minlen:
                out.append((int(row[s]), s, x - 1))
            s = x
    if W - s >= minlen:
        out.append((int(row[s]), s, W - 1))
    return out

ROWS = [(50, "项目名称"), (82, "天体名"), (114, "天体类型"), (146, "星座"),
        (178, "赤经 RA"), (210, "赤纬 Dec"), (242, "标签"),
        (274, "目标备注"), (306, "封面图"), (338, "caption")]

print("卡片 x 11..549   y 7..356    层: 39=页底 57=卡底 69=控件")
for y, name in ROWS:
    print("\n--- y=%3d  %s ---" % (y, name))
    segs = []
    for L, x0, x1 in runs(y):
        if L >= 100:
            k = "TXT"          # 文字
        elif L >= 80:
            k = "BOR"          # 描边/图标
        elif L >= 62:
            k = "FLD"          # 控件填充
        elif L >= 50:
            k = "CRD"          # 卡片底
        else:
            k = "BG "          # 页面底
        segs.append("%s[%d..%d]" % (k, x0, x1))
    print("   " + " ".join(segs))
