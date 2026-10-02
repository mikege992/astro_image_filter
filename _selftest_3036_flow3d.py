# -*- coding: utf-8 -*-
"""_selftest_3036_flow3d.py —— v3.0.36 封面流真 3D 透视 + 宽度自适应护栏（离屏 Qt）。

背景（用户选定 B 款 + 要求封面流宽度铺满窗口）：
    旧侧卡是「宽 × cos 倾角」的平面横向压缩——仍是矩形（高度不变、上下边水平、
    四角 90°），不是 iPod Cover Flow。且间距固定，最大化后一排封面只占中间
    一小条，两边大片留白。

本护栏分四层：
  1. 几何层：侧卡 quad 必须是梯形（朝中缝边更高、上下边倾斜、四角非 90°）；
     中心卡 quad 必须仍是矩形（上下边水平、左右等高、尺寸不变）；
  2. 命中层：`_hit_test` 用多边形判断——梯形高内边（旧矩形之外）要能点中，
     旧矩形有、梯形没有的外侧缺角不能点中；
  3. 宽度层：`_spread()` 随窗口宽度自适应——1900px 时最外侧卡要探到窗口
     两侧 20% 以内（铺满）且不越界，1000px 时铺开系数恒为 1.0（原观感不变）；
  4. 像素层：真渲染一张封面流（含倒影、标题），不崩溃、图非空白。

离屏运行：QT_QPA_PLATFORM=offscreen。
"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, QPointF, Qt              # noqa: E402
from PySide6.QtGui import QColor, QImage                    # noqa: E402
from PySide6.QtWidgets import QApplication                  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import project_lib_qt as pl                                 # noqa: E402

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


def _edge_height(quad, left):
    """quad 的左/右那条竖边的屏幕高度。"""
    if left:
        return abs(quad[3].y() - quad[0].y())   # BL - TL
    return abs(quad[2].y() - quad[1].y())       # BR - TR


def _fake_projects(n):
    out = []
    for i in range(n):
        out.append({"id": "p%d" % i, "name": "项目%d" % i,
                    "modified": "2026-10-02T10:%02d:00" % i, "stats": {}})
    return out


def main():
    app = QApplication([])
    view = pl.CoverFlowView()
    view.set_projects(_fake_projects(9))
    view.resize(1200, 520)
    view._offset = view._target = 2.0     # 中心对准第 2 项，两侧有 d=±1、±2

    # ---------- 1. 几何层：梯形 / 矩形 ----------
    by_d = {}
    for i, x, cy, quad, W, H, ad, d in view._layout_rects():
        by_d[int(round(d))] = (x, cy, quad, W, H, ad)

    q1 = by_d[1][2]         # d=+1（卡在右侧，左缘朝中缝）
    qm1 = by_d[-1][2]       # d=-1（卡在左侧，右缘朝中缝）
    q0 = by_d[0][2]         # 中心卡

    chk("d=+1 朝中缝边（左）比外边（右）高",
        _edge_height(q1, True) > _edge_height(q1, False) + 1.0,
        "inner=%.1f outer=%.1f" % (_edge_height(q1, True), _edge_height(q1, False)))
    chk("d=-1 朝中缝边（右）比外边（左）高",
        _edge_height(qm1, False) > _edge_height(qm1, True) + 1.0,
        "inner=%.1f outer=%.1f" % (_edge_height(qm1, False), _edge_height(qm1, True)))
    chk("d=+1 上边倾斜（TL.y != TR.y）",
        abs(q1[0].y() - q1[1].y()) > 0.5,
        "dy=%.2f" % abs(q1[0].y() - q1[1].y()))
    chk("d=+1 下边也倾斜（真透视，四角 ≠ 90°）",
        abs(q1[3].y() - q1[2].y()) > 0.5,
        "dy=%.2f" % abs(q1[3].y() - q1[2].y()))
    chk("中心卡仍是矩形（上下边水平）",
        abs(q0[0].y() - q0[1].y()) < 0.01 and abs(q0[3].y() - q0[2].y()) < 0.01)
    chk("中心卡尺寸 = COVER_W×COVER_H（sc=1，几何未回归）",
        abs(q0.boundingRect().width() - pl.COVER_W) < 0.01
        and abs(q0.boundingRect().height() - pl.COVER_H) < 0.01,
        "%.1f×%.1f" % (q0.boundingRect().width(), q0.boundingRect().height()))

    # ---------- 2. 命中层：多边形命中 ----------
    x1, cy1 = by_d[1][0], by_d[1][1]
    # 梯形高内边的顶部：在 quad 内，但在旧版矩形（高 H、宽 W·cos）之外
    inner_top = QPoint(int(q1[0].x()) + 2, int(q1[0].y()) + 4)
    chk("梯形高内边顶部可命中（旧矩形外，i=3）",
        q1.containsPoint(inner_top, Qt.OddEvenFill)
        and view._hit_test(inner_top) == 3,
        "hit=%s" % view._hit_test(inner_top))
    # 旧矩形有、梯形没有的外侧缺角：外侧边顶之上、旧矩形右缘内
    W1, H1 = by_d[1][3], by_d[1][4]
    outside_pt = QPoint(int(x1 + (W1 / 2.0) * 0.98), int(cy1 - H1 / 2.0) + 2)
    chk("旧矩形外角不再误判为 d=+1",
        not q1.containsPoint(outside_pt, Qt.OddEvenFill))

    # ---------- 3. 宽度层：自适应铺开 ----------
    view.resize(1000, 520)
    chk("_spread(1000) == 1.0（≤1100px 原观感不变）",
        abs(view._spread() - 1.0) < 1e-9, "spread=%.3f" % view._spread())
    view.resize(1900, 520)
    sp = view._spread()
    chk("_spread(1900) > 1.5（明显铺开）", sp > 1.5, "spread=%.3f" % sp)
    quads = [entry[3] for entry in view._layout_rects()]
    lefts = [q.boundingRect().left() for q in quads]
    rights = [q.boundingRect().right() for q in quads]
    lo, hi = min(lefts), max(rights)
    chk("1900px 下最外侧卡探入窗口两侧 20% 以内（铺满）",
        lo < 1900 * 0.20 and hi > 1900 * 0.80,
        "left=%.0f right=%.0f" % (lo, hi))
    chk("1900px 下不越界（左缘 ≥ -1，右缘 ≤ 宽+1）",
        lo >= -1 and hi <= 1900 + 1,
        "left=%.0f right=%.0f" % (lo, hi))

    # ---------- 4. 像素层：真渲染 ----------
    view.resize(1600, 560)
    img = QImage(view.size(), QImage.Format_ARGB32)
    img.fill(QColor(0, 0, 0))
    view.render(img)
    n_nonbg = 0
    for yy in range(0, img.height(), 7):
        for xx in range(0, img.width(), 7):
            c = img.pixelColor(xx, yy)
            if c.alpha() > 0 and (c.red() + c.green() + c.blue()) > 30:
                n_nonbg += 1
    chk("渲染非空白（含倒影/标题/梯形，采样非底色点）", n_nonbg > 50, "n=%d" % n_nonbg)

    print()
    print("通过 %d / %d" % (_ok, _all))
    return 0 if _ok == _all else 1


if __name__ == "__main__":
    sys.exit(main())
