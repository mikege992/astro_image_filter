# -*- coding: utf-8 -*-
"""对比两张详情页截图里「开关胶囊 / 圆点」的像素几何（不依赖硬编码坐标）。

与 _probe_knob.py 的区别：那个用硬编码的控件矩形，改宽后坐标就失效；
这个在给定搜索区域内**自动定位胶囊**（有色相像素）与**胶囊内的圆点**
（深色主题开=黑、关=白），因此对 SW_W 的任何取值都成立。

用法：
    python _probe_knob_cmp.py 旧图.png 新图.png
"""
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))  # noqa: E402
import sys

from PIL import Image


def _track(c):
    """胶囊：有色相（青/蓝系）。"""
    r, g, b = c
    return (abs(r - g) + abs(g - b)) > 40 and (r + g + b) < 640


def _bbox(im, x0, y0, x1, y1, pred):
    xs, ys = [], []
    for y in range(y0, y1):
        for x in range(x0, x1):
            if pred(im.getpixel((x, y))):
                xs.append(x)
                ys.append(y)
    if not xs:
        return None
    return (min(xs), min(ys), max(xs), max(ys))


def _dot_pred(im, region):
    """按区域内平均亮度自动判断圆点色（深色主题：开=黑、关=白）。"""
    x0, y0, x1, y1 = region
    tot = 0
    n = 0
    for y in range(y0, y1):
        for x in range(x0, x1):
            r, g, b = im.getpixel((x, y))
            tot += (r + g + b) / 3.0
            n += 1
    mean = tot / max(1, n)
    # 背景亮 → 圆点是深色；背景暗 → 圆点是浅色
    if mean > 128:
        return lambda c: c[0] < 90 and c[1] < 90 and c[2] < 90
    return lambda c: c[0] >= 200 and c[1] >= 200 and c[2] >= 200


def measure(path, areas):
    """areas = [(标签, x0, y0, x1, y1), ...] 搜索区域（需含完整胶囊）。"""
    im = Image.open(path).convert("RGB")
    print("== %s  %s" % (path, im.size))
    out = []
    for tag, x0, y0, x1, y1 in areas:
        tr = _bbox(im, x0, y0, x1, y1, _track)
        if tr is None:
            print("   %-16s 未检测到胶囊" % tag)
            continue
        tx0, ty0, tx1, ty1 = tr
        tw, th = tx1 - tx0 + 1, ty1 - ty0 + 1
        pred = _dot_pred(im, tr)
        dot = _bbox(im, tx0, ty0, tx1 + 1, ty1 + 1, pred)
        if dot is None:
            print("   %-16s 胶囊 %dx%d  未检测到圆点" % (tag, tw, th))
            out.append((tag, tw, th, None, None, None))
            continue
        kx0, ky0, kx1, ky1 = dot
        kw, kh = kx1 - kx0 + 1, ky1 - ky0 + 1
        lft, rgt = kx0 - tx0, tx1 - kx1
        print("   %-16s 胶囊 %dx%d | 圆点 %dx%d | 圆点距边 左%d 右%d | 高比 %.2f"
              % (tag, tw, th, kw, kh, lft, rgt, kh / float(th)))
        out.append((tag, tw, th, kw, lft, rgt))
    return out


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("用法: python _probe_knob_cmp.py 旧图.png 新图.png")
        raise SystemExit(1)
    # 「保存 FITS」开启态开关：区域开在开关左侧留 12px 余量，右界取列线 +6
    AREAS = [("保存FITS(开)", 1076, 336, 1140, 372)]
    a = measure(sys.argv[1], AREAS)
    b = measure(sys.argv[2], AREAS)
    print()
    print("== 对比 ==")
    for (t1, tw1, th1, kw1, l1, r1), (t2, tw2, th2, kw2, l2, r2) in zip(a, b):
        print("   %s：胶囊 %d→%d  圆点右上距 %s→%s"
              % (t1, tw1, tw2,
                 "?" if r1 is None else r1, "?" if r2 is None else r2))
