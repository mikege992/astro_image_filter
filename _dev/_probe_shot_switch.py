# -*- coding: utf-8 -*-
"""把详情页截图里的「开关/校准」区域裁出来放大，目视核对右缘对齐。

用法：
    python _probe_shot_switch.py _shot_win_now.png
"""
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))  # noqa: E402
import sys
from PIL import Image

path = sys.argv[1] if len(sys.argv) > 1 else "_shot_win_now.png"
im = Image.open(path).convert("RGB")
print("原始尺寸", im.size)

# (名字, 裁剪框 x0,y0,x1,y1, 放大倍数)
CROPS = [
    ("G_输出卡整体", (760, 270, 1522, 460), 2),
    ("H_输出卡开关列", (1360, 320, 1522, 445), 4),
    ("I_处理卡整体", (10, 270, 760, 890), 2),
    ("J_天光归一与使用暗平", (600, 520, 760, 730), 4),
    ("K_校准段完整", (20, 740, 560, 860), 3),
]
for name, box, z in CROPS:
    c = im.crop(box)
    c = c.resize((int(c.width * z), int(c.height * z)), Image.LANCZOS)
    fn = "_shot_%s.png" % name
    c.save(fn)
    print("写出", fn, c.size)
