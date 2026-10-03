# -*- coding: utf-8 -*-
"""采样文字字形色（取高分位）并算对比度。"""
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

def glyph(x0, y0, x1, y1, name, q=97):
    sub = a[y0:y1, x0:x1].reshape(-1, 3)
    m = ~RED[y0:y1, x0:x1].reshape(-1)
    sub = sub[m]
    if not len(sub):
        print("  %-18s -" % name); return None
    l = sub.mean(axis=1)
    thr = np.percentile(l, q)
    sel = sub[l >= thr]
    v = np.median(sel, axis=0).astype(int)
    print("  %-18s #%02X%02X%02X   (取前 %d%% 亮像素, n=%d)"
          % (name, v[0], v[1], v[2], 100 - q, len(sel)))
    return tuple(int(t) for t in v)

def rel(c):
    s = [(v / 255.0) for v in c]
    s = [(v / 12.92) if v <= 0.04045 else (((v + 0.055) / 1.055) ** 2.4) for v in s]
    return 0.2126 * s[0] + 0.7152 * s[1] + 0.0722 * s[2]

def C(c1, c2):
    l1, l2 = rel(c1), rel(c2)
    return (max(l1, l2) + 0.05) / (min(l1, l2) + 0.05)

CARD = (0x39, 0x39, 0x39)
FLD = (0x45, 0x45, 0x45)

print("=== 字形色 ===")
label = glyph(81, 42, 136, 58, "标签「项目名称」")
value = glyph(160, 42, 250, 58, "值 M31(项目名)")
ph_t = glyph(160, 232, 420, 248, "占位符(标签行)")
ph_z = glyph(160, 264, 420, 280, "占位符(备注行)")
gal = glyph(160, 104, 230, 124, "下拉值「星系」")
con = glyph(160, 136, 260, 152, "值「仙女座」")
cap = glyph(149, 328, 295, 341, "caption")
title = glyph(21, 17, 49, 29, "标题「概览」")
btn = glyph(500, 72, 530, 92, "按钮文字「识别」")

print("\n=== 对比度（WCAG 正文 >=4.5 / 大字 >=3.0 / UI 元件 >=3.0）===")
P = [("标签/卡片底", label, CARD), ("值/输入框填充", value, FLD),
     ("占位符/填充", ph_t, FLD), ("占位符2/填充", ph_z, FLD),
     ("下拉值/填充", gal, FLD), ("仙女座/填充", con, FLD),
     ("caption/卡片底", cap, CARD), ("标题/卡片底", title, CARD),
     ("按钮文字/填充", btn, FLD)]
for nm, c, bg in P:
    if c:
        r = C(c, bg)
        flag = "OK " if r >= 4.5 else ("大字OK" if r >= 3.0 else "偏低")
        print("  %-16s %.2f   %s" % (nm, r, flag))

print("\n=== 面/面 对比度 ===")
print("  输入框填充 #454545 / 卡片底 #393939 : %.2f" % C(FLD, CARD))
print("  卡片底 #393939 / 页面底 #272727     : %.2f" % C(CARD, (0x27,) * 3))
print("  控件边框 #494949 / 输入框填充       : %.2f" % C((0x49,) * 3, FLD))
