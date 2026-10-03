# -*- coding: utf-8 -*-
"""验证：开关宽度 40 → 44 能否消除胶囊裁切、恢复圆点两侧对称边距。

做法：同一份真实页面渲染两次——基准（40×24）与实验（44×24），逐像素量
胶囊宽度和圆点四边边距。

用法：
    QT_QPA_PLATFORM=windows python _probe_knob_fix.py
"""
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))  # noqa: E402
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PySide6.QtCore import QPoint  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from qfluentwidgets import SwitchButton  # noqa: E402

import project_lib_qt as pl  # noqa: E402
import project_model as pm   # noqa: E402

W, H = 1522, 900


def is_track(c):
    """胶囊（青/蓝系，有色相且不亮）。"""
    return (c.red() + c.green() + c.blue()) < 660 and \
        (abs(c.red() - c.green()) + abs(c.green() - c.blue())) > 40


def is_dot(c):
    """浅色主题下开启态的圆点 = 纯白。"""
    return c.red() >= 252 and c.green() >= 252 and c.blue() >= 252


def bbox(img, x0, y0, x1, y1, pred):
    xs, ys = [], []
    for y in range(max(0, y0), min(img.height(), y1)):
        for x in range(max(0, x0), min(img.width(), x1)):
            if pred(img.pixelColor(x, y)):
                xs.append(x)
                ys.append(y)
    if not xs:
        return None
    return (min(xs), min(ys), max(xs), max(ys))


def main():
    app = QApplication([])
    page = pl.ProjectDetailView(None)
    proj = pm.default_project("实验")
    page.load_project(proj)
    page.resize(W, H)
    page.show()
    for _ in range(6):
        app.processEvents()
    QTest.qWait(400)
    for _ in range(6):
        app.processEvents()

    sw = page.findChildren(SwitchButton)[0]

    for w, h, tag in ((40, 24, "基准 40x24（现状）"), (44, 24, "实验 44x24")):
        sw.setFixedSize(w, h)
        page.update()
        for _ in range(8):
            app.processEvents()
        QTest.qWait(350)
        for _ in range(8):
            app.processEvents()

        p = sw.mapTo(page, QPoint(0, 0))
        pix = page.grab()
        pix.save("_shot_knob_%dx%d.png" % (w, h))
        img = pix.toImage()

        tr = bbox(img, p.x() - 4, p.y() - 4, p.x() + w + 4, p.y() + h + 4, is_track)
        print("== %s   控件 %d,%d  %dx%d" % (tag, p.x(), p.y(), w, h))
        if tr is None:
            print("   未检测到胶囊\n")
            continue
        tx0, ty0, tx1, ty1 = tr
        print("   胶囊 %d x %d    （设计满宽 40）" % (tx1 - tx0 + 1, ty1 - ty0 + 1))
        print("   胶囊相对控件：左偏 %d  右内缩 %d"
              % (tx0 - p.x(), p.x() + w - 1 - tx1))
        dot = bbox(img, tx0, ty0, tx1 + 1, ty1 + 1, is_dot)
        if dot is None:
            print("   未检测到圆点\n")
            continue
        kx0, ky0, kx1, ky1 = dot
        lft, rgt = kx0 - tx0, tx1 - kx1
        print("   圆点 %d x %d" % (kx1 - kx0 + 1, ky1 - ky0 + 1))
        print("   圆点边距：左 %d  右 %d  上 %d  下 %d"
              % (lft, rgt, ky0 - ty0, ty1 - ky1))
        # 开启态圆点本就靠右（左大右小），所以判据是「右边距是否等于设计值 4」
        # 而不是左右对称。
        print("   → 开启态右侧应留 4px（设计值）；实测右 %d px %s"
              % (rgt, "（正常）" if rgt >= 3 else "（贴边 —— 胶囊被裁）"))
        print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
