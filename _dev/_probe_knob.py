# -*- coding: utf-8 -*-
"""量开关「胶囊」与「圆点」的真实像素几何（直接分析页面截图）。

qfluentwidgets 的 Indicator 内部硬编码 setFixedSize(42, 22)，圆点固定画
drawEllipse(sliderX, 5, 12, 12)：直径 12、y=5、x 在 5(off) / 25(on)。
外层 SwitchButton 的尺寸是否够装下这个 Indicator，只能靠像素说话。

注意：下方 SW 列表的坐标是「控件矩形」，会随 ui_metrics.SW_W 变化，
改宽后请用 _probe_switch_geom.py 重新取坐标（它自动扫描，无需硬编码）。

用法：
    python _probe_knob.py _shot_v3033.png
"""
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))  # noqa: E402
import sys

from PIL import Image

path = sys.argv[1] if len(sys.argv) > 1 else "_shot_v3032.png"
im = Image.open(path).convert("RGB")
print("图片", im.size)


def _track(c):
    """胶囊：有色相（青/蓝系）。"""
    r, g, b = c
    return (abs(r - g) + abs(g - b)) > 40 and (r + g + b) < 640


def _light(c):
    """圆点（浅色主题下为纯白 #FFFFFF）。

    阈值必须高于卡片背景 #FAFAFA(250,250,250)，否则背景会被算进圆点、
    bbox 直接铺满整个胶囊矩形。
    """
    r, g, b = c
    return r >= 252 and g >= 252 and b >= 252


def _dark(c):
    """圆点（深色主题下为黑色）。"""
    r, g, b = c
    return r < 70 and g < 70 and b < 70


def bbox(x0, y0, x1, y1, pred):
    xs, ys = [], []
    for y in range(y0, y1):
        for x in range(x0, x1):
            if pred(im.getpixel((x, y))):
                xs.append(x)
                ys.append(y)
    if not xs:
        return None
    return (min(xs), min(ys), max(xs), max(ys))


def report(tag, cx0, cy0, cx1, cy1, dot_pred):
    tr = bbox(cx0 - 3, cy0 - 3, cx1 + 3, cy1 + 3, _track)
    print("--- %s   控件矩形 (%d,%d)~(%d,%d)  宽%d 高%d"
          % (tag, cx0, cy0, cx1, cy1, cx1 - cx0, cy1 - cy0))
    if tr is None:
        print("    未检测到胶囊")
        print()
        return
    tx0, ty0, tx1, ty1 = tr
    print("    胶囊 %.0fx%.0f  绝对 (%d,%d)~(%d,%d)"
          % (tx1 - tx0 + 1, ty1 - ty0 + 1, tx0, ty0, tx1, ty1))
    print("    胶囊相对控件：左偏 %d  右内缩 %d  上偏 %d  下内缩 %d"
          % (tx0 - cx0, cx1 - tx1, ty0 - cy0, cy1 - ty1))
    dot = bbox(tx0, ty0, tx1 + 1, ty1 + 1, dot_pred)
    if dot is None:
        print("    未检测到圆点")
        print()
        return
    kx0, ky0, kx1, ky1 = dot
    kw, kh = kx1 - kx0 + 1, ky1 - ky0 + 1
    print("    圆点 %dx%d  绝对 (%d,%d)~(%d,%d)" % (kw, kh, kx0, ky0, kx1, ky1))
    print("    圆点/胶囊高度比 = %.2f" % (kh / float(ty1 - ty0 + 1)))
    print("    圆点到胶囊四边：左%d 右%d 上%d 下%d"
          % (kx0 - tx0, tx1 - kx1, ky0 - ty0, ty1 - ky1))
    print("    圆点中心相对胶囊中心 dx=%+.1f dy=%+.1f"
          % ((kx0 + kx1) / 2.0 - (tx0 + tx1) / 2.0,
             (ky0 + ky1) / 2.0 - (ty0 + ty1) / 2.0))
    print()


# 页面里各开关的控件矩形（来自 _probe_switch_geom.py 的实测，SW_W=44 时）
SW = [
    ("输出卡·保存FITS (开)", 1088, 342, 1132, 366),
    ("输出卡·PNG      (开)", 1450, 342, 1494, 366),
    ("输出卡·过程文件 (关)", 1450, 374, 1494, 398),
    ("处理卡·天光归一 (开)", 697, 534, 741, 558),
    ("处理卡·使用暗平 (开)", 697, 694, 741, 718),
]
DARK = len(sys.argv) > 2 and sys.argv[2].lower() in ("dark", "1", "true")
if DARK:
    print("（深色主题：开启时圆点为黑色，关闭时为白色）\n")
for tag, x0, y0, x1, y1 in SW:
    report(tag, x0, y0, x1, y1, _dark if DARK else _light)
