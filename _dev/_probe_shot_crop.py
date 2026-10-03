# -*- coding: utf-8 -*-
"""把截图里可疑区域裁出来放大，便于目视核对。"""
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))  # noqa: E402
import sys
from PIL import Image

path = sys.argv[1]
im = Image.open(path).convert("RGB")
print("原始尺寸", im.size)

CROPS = [
    ("A_天体名行右侧", (390, 58, 564, 104), 5),
    ("B_项目名称行右侧", (390, 32, 564, 72), 5),
    ("C_天体类型行右侧", (400, 96, 564, 136), 5),
    ("D_封面图行右侧", (460, 288, 564, 326), 5),
    ("E_标签列", (10, 30, 155, 330), 3),
    ("F_caption", (140, 322, 430, 357), 4),
]
for name, box, z in CROPS:
    c = im.crop(box)
    c = c.resize((c.width * z, c.height * z), Image.NEAREST)
    fn = "_shot_crop_%s.png" % name
    c.save(fn)
    print("写出", fn, c.size)
