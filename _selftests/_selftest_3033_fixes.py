# -*- coding: utf-8 -*-
"""_selftest_3033_fixes.py —— v3.0.33 开关宽度护栏（离屏 Qt）。

背景：qfluentwidgets 的 SwitchButton 内部 Indicator 是**硬编码 setFixedSize(42, 22)**，
另有 hBox 左边距 2px —— 控件至少需要 44px 宽才装得下。v3.0.29 为凑 8pt 整格把它
改成 40×24，右侧被裁掉 4px：胶囊右端圆角被切平、开启态圆点右边距从设计值 4px
压到 1px（贴边）。v3.0.33 收回 44。

本护栏分三层，越往下越接近真相：
  1. 令牌层：M.SW_W 存在、落在 4pt 尺寸网格上（尺寸只需 4 的倍数）；
  2. 布局层：每个开关的实际宽度 >= indicator 宽 + hBox 左边距（**本质约束**，
     qfluentwidgets 换版本、令牌再调，只要这条不破就不会切）；
  3. 像素层：真渲染一张图，量出胶囊的实际宽度（>=40）与开启态圆点右边距（>=3）。

离屏运行：QT_QPA_PLATFORM=offscreen。
"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402
from qfluentwidgets import SwitchButton  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import project_lib_qt as pl   # noqa: E402
import project_model as pm    # noqa: E402
import ui_metrics as M        # noqa: E402

_ok = 0
_all = 0


def chk(name, cond, detail=""):
    global _ok, _all
    _all += 1
    if cond:
        _ok += 1
        print("  ok %2d  %s" % (_all, name))
    else:
        print("  FAIL   %s   %s" % (name, detail))


def _is_track(c):
    """胶囊：有色相（青/蓝系）。"""
    r, g, b = c.red(), c.green(), c.blue()
    return (abs(r - g) + abs(g - b)) > 40 and (r + g + b) < 640


def _track_bbox(img, x0, y0, x1, y1):
    xs, ys = [], []
    for y in range(max(0, y0), y1):
        for x in range(max(0, x0), x1):
            if _is_track(img.pixelColor(x, y)):
                xs.append(x)
                ys.append(y)
    if not xs:
        return None
    return (min(xs), min(ys), max(xs), max(ys))


def _dot_bbox(img, region, dark_on):
    """在胶囊 bbox 内找圆点（深色主题开=黑、关=白；浅色主题相反）。"""
    x0, y0, x1, y1 = region
    if dark_on:
        pred = lambda c: c.red() < 70 and c.green() < 70 and c.blue() < 70  # noqa: E731
    else:
        pred = lambda c: c.red() >= 252 and c.green() >= 252 and c.blue() >= 252  # noqa: E731
    xs, ys = [], []
    for y in range(y0, y1 + 1):
        for x in range(x0, x1 + 1):
            if pred(img.pixelColor(x, y)):
                xs.append(x)
                ys.append(y)
    if not xs:
        return None
    return (min(xs), min(ys), max(xs), max(ys))


def main():
    app = QApplication.instance() or QApplication([])

    page = pl.ProjectDetailView(None)
    proj = pm.default_project("开关")
    proj["name"] = "IC 1805 心脏星云"
    page.load_project(proj)
    page.resize(1522, 900)
    page.show()
    for _ in range(6):
        app.processEvents()

    # ================= 1. 令牌层 ================= #
    print("== 1. 尺寸令牌 ==")
    chk("ui_metrics 暴露 SW_W", hasattr(M, "SW_W"), "缺 SW_W")
    if hasattr(M, "SW_W"):
        chk("SW_W == 44", M.SW_W == 44, "实测 %r" % M.SW_W)
        chk("SW_W 落在 4pt 尺寸网格上（is_aligned）",
            M.is_aligned(M.SW_W), "实测 %r" % M.SW_W)

    # ================= 2. 布局层（本质约束）================= #
    print("== 2. 开关宽度装得下内部 Indicator ==")
    sws = page.findChildren(SwitchButton)
    chk("页内开关数量 >= 6（输出 4 + 处理 2）", len(sws) >= 6, "实测 %d" % len(sws))
    if sws:
        need = max(sw.indicator.width() + sw.hBox.contentsMargins().left()
                   for sw in sws)
        widths = sorted({sw.width() for sw in sws})
        chk("所有开关同宽", len(widths) == 1, "实测 %r" % widths)
        chk("开关宽度 >= indicator 宽 + hBox 左边距（不裁切的本质条件）",
            widths[0] >= need,
            "控件 %d < 需要 %d（会被裁 %d px）" % (widths[0], need, need - widths[0]))
        heights = sorted({sw.height() for sw in sws})
        chk("所有开关同高", len(heights) == 1, "实测 %r" % heights)

    # ================= 3. 像素层 ================= #
    print("== 3. 真渲染：胶囊完整宽度 + 圆点右边距 ==")
    # 滑块是 120ms 的 QPropertyAnimation，由定时器驱动。只 processEvents 不推进
    # 时间的话会截到动画**中途**：圆点停在左端、看起来「右边距 26」，断言形同虚设。
    QTest.qWait(400)
    for _ in range(6):
        app.processEvents()
    img = page.grab().toImage()
    hit = 0
    for sw in sws:
        if not sw.isChecked():
            continue
        p = sw.mapTo(page, QPoint(0, 0))
        r = _track_bbox(img, p.x() - 8, p.y(), p.x() + sw.width() + 8, p.y() + sw.height())
        if r is None:
            continue
        hit += 1
        tx0, ty0, tx1, ty1 = r
        tw = tx1 - tx0 + 1
        dot = _dot_bbox(img, r, dark_on=False)   # 离屏默认浅色主题：开=白
        d_rgt = (tx1 - dot[2]) if dot else None
        print("     开关 @(%d,%d)  胶囊 %dx%d  圆点右边距 %s"
              % (p.x(), p.y(), tw, ty1 - ty0 + 1,
                 "-" if d_rgt is None else d_rgt))
        chk("胶囊宽度 >= 40（旧版 40px 控件下只有 38，右端被切平）",
            tw >= 40, "实测 %d" % tw)
        if d_rgt is not None:
            # 圆点距右端：设计值 4px，抗锯齿上下浮动 1~2px。
            # 上界是必须的：动画没走完时圆点停在**左端**（右边距 ~26），
            # 只写下界会放过这种假阳性。
            chk("开启态圆点贴右端（右边距 3~8，设计值 4；过大说明动画未走完）",
                3 <= d_rgt <= 8, "实测 %d" % d_rgt)
        break

    chk("至少量到一个开启态开关的胶囊", hit >= 1, "未检测到胶囊（渲染异常？）")

    print()
    print("3033 fixes: %d/%d" % (_ok, _all))
    return 0 if _ok == _all else 1


if __name__ == "__main__":
    sys.exit(main())
