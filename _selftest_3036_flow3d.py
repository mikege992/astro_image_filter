# -*- coding: utf-8 -*-
"""_selftest_3036_flow3d.py —— 封面流 3D 透视护栏（离屏 Qt）。

v3.0.36 建立时验证「真 3D 透视（梯形）+ 宽度自适应铺开」；
**v3.0.40 按经典 Cover Flow 重做后，侧卡透视方向翻转**，断言随之反转：

    v3.0.36（错）：侧卡**朝中缝**的边离观察者更近 → 被放大成 330px > 中卡 320px，
                   上下轮廓呈锯齿、中卡被两侧顶穿。
    v3.0.40（对）：侧卡**外侧**边离观察者更近、朝中缝的边转向纵深变矮，
                   且透视钳制 k≤1（只缩不放）→ 侧卡永远顶不穿中卡。

本护栏五层：
  1. 方向层：侧卡朝中缝边 < 外侧边（v3.0.40 本体）；
  2. 钳制层：任何侧卡的任何一边都不得高过中卡（COVER_H）；
  3. 地面层：所有卡的最低下角落在同一条地面线上（底缘共地线）；
  4. 版式层：统一标题带基线 + 倒影收敛（≤60px）；
  5. 交互/像素层：梯形命中仍准确、宽度自适应铺满、真渲染非空白。

离屏运行：QT_QPA_PLATFORM=offscreen。
"""
import inspect
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, Qt                       # noqa: E402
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
    return [{"id": "p%d" % i, "name": "项目%d" % i,
             "modified": "2026-10-02T10:%02d:00" % i, "stats": {}} for i in range(n)]


def _row_width(view):
    """v3.0.41：当前布局整排的外接宽度。"""
    quads = [e[3].boundingRect() for e in view._layout_rects()]
    return max(q.right() for q in quads) - min(q.left() for q in quads)


def main():
    app = QApplication([])
    view = pl.CoverFlowView()
    view.set_projects(_fake_projects(9))
    view.resize(1200, 560)
    view._offset = view._target = 2.0     # 中心对准第 2 项，两侧有 d=±1、±2

    by_d = {}
    for i, x, cy, quad, W, H, ad, d in view._layout_rects():
        by_d[int(round(d))] = (x, cy, quad, W, H, ad)

    q1 = by_d[1][2]         # d=+1（卡在右侧：左缘朝中缝，右缘朝外）
    qm1 = by_d[-1][2]       # d=-1（卡在左侧：右缘朝中缝，左缘朝外）
    q0 = by_d[0][2]         # 中心卡

    # ---------- 1. 方向层（v3.0.40 翻转） ----------
    chk("d=+1 外侧边（右）高于朝中缝边（左）",
        _edge_height(q1, False) > _edge_height(q1, True) + 1.0,
        "outer=%.1f inner=%.1f" % (_edge_height(q1, False), _edge_height(q1, True)))
    chk("d=-1 外侧边（左）高于朝中缝边（右）",
        _edge_height(qm1, True) > _edge_height(qm1, False) + 1.0,
        "outer=%.1f inner=%.1f" % (_edge_height(qm1, True), _edge_height(qm1, False)))
    chk("侧卡上下边仍倾斜（真透视，四角 ≠ 90°）",
        abs(q1[0].y() - q1[1].y()) > 0.5 and abs(q1[3].y() - q1[2].y()) > 0.5,
        "top_dy=%.2f bot_dy=%.2f" % (abs(q1[0].y() - q1[1].y()),
                                     abs(q1[3].y() - q1[2].y())))

    # ---------- 2. 钳制层 ----------
    worst = 0.0
    for k, (x, cy, quad, W, H, ad) in by_d.items():
        if k == 0:
            continue
        worst = max(worst, _edge_height(quad, True), _edge_height(quad, False))
    chk("侧卡任一边都 ≤ 中卡高（透视只缩不放，天际线不锯齿）",
        worst <= pl.COVER_H + 0.01, "worst=%.1f center=%.1f" % (worst, pl.COVER_H))
    chk("中心卡仍是矩形（上下边水平、尺寸不变）",
        abs(q0[0].y() - q0[1].y()) < 0.01
        and abs(q0.boundingRect().width() - pl.COVER_W) < 0.01
        and abs(q0.boundingRect().height() - pl.COVER_H) < 0.01)

    # ---------- 3. 地面层 ----------
    floor = view._floor_y()
    bottoms = [max(ent[2][2].y(), ent[2][3].y()) for ent in by_d.values()]
    chk("所有卡最低下角共地面线（±0.01）",
        all(abs(b - floor) < 0.01 for b in bottoms),
        "floor=%.1f spread=%.2f" % (floor, max(bottoms) - min(bottoms)))

    # ---------- 4. 版式层 ----------
    chk("倒影收敛 ≤ 60px（REFLECT_DRAW）", pl.REFLECT_DRAW <= 60,
        "REFLECT_DRAW=%d" % pl.REFLECT_DRAW)
    ty = view._title_y()
    chk("标题带在地面线之下且不出界（统一基线）",
        ty > floor + 4 and ty + pl.TITLE_BAND_H + pl.STATS_BAND_H <= view.height(),
        "floor=%.1f title_y=%.1f h=%d" % (floor, ty, view.height()))
    chk("标题基线与卡片无关（换中心项仍是同一条线）",
        abs(ty - view._title_y()) < 1e-9)

    # ---------- 5. 交互 / 像素层 ----------
    # 外侧高边的顶部（v3.0.40 下它是最高点）应可命中
    outer_top = QPoint(int(q1[1].x()) - 2, int(q1[1].y()) + 4)
    chk("梯形外侧高边顶部可命中（i=3）",
        q1.containsPoint(outer_top, Qt.OddEvenFill) and view._hit_test(outer_top) == 3,
        "hit=%s" % view._hit_test(outer_top))
    W1, H1, cy1 = by_d[1][3], by_d[1][4], by_d[1][1]
    dead = QPoint(int(by_d[1][0] + (W1 / 2.0) * 0.98), int(cy1 - H1 / 2.0) + 2)
    chk("梯形之外的旧矩形区域不误判", not q1.containsPoint(dead, Qt.OddEvenFill))

    view.resize(1000, 560)
    gap1000 = view._gap()
    chk("_gap(1000, n=9) 落在 [0.30, 1.2]×COVER_W",
        pl.COVER_W * 0.30 <= gap1000 <= pl.COVER_W * 1.2 + 0.01,
        "gap=%.1f" % gap1000)
    view.resize(1900, 560)
    gap1900 = view._gap()
    # v3.0.92：铺满优先（用户「两边不要留空」）——窗宽放大时间距随之上浮，不再设
    #   COVER_W×1.2 上限。旧的 285 vs 288 是衰减 0.05 时代的擦边值，衰减改回 0.13
    #   （外侧卡更窄、要铺满就得更大缝隙）后必然破，而这条上限与「铺满」本就冲突。
    chk("_gap(1900) 随窗宽增大（铺满优先，间距自适应）",
        gap1900 > gap1000,
        "gap1000=%.1f gap1900=%.1f" % (gap1000, gap1900))
    quads = [e[3] for e in view._layout_rects()]
    lo = min(q.boundingRect().left() for q in quads)
    hi = max(q.boundingRect().right() for q in quads)
    chk("1900px 下探入两侧 20% 以内且不越界",
        lo < 1900 * 0.20 and hi > 1900 * 0.80 and lo >= -1 and hi <= 1901,
        "left=%.0f right=%.0f" % (lo, hi))

    # ---------- 6. 密排层（v3.0.41：间距由宽度预算反解，项目多→密且满） ----------
    view.resize(1900, 560)
    chk("_max_ad：≤9 张仍为 4.2（观感不变）",
        abs(view._max_ad() - 4.2) < 1e-9, "max_ad=%.2f" % view._max_ad())
    gap9 = view._x_for_delta(1)
    row9 = _row_width(view)
    view.set_projects(_fake_projects(15))
    view._offset = view._target = 2.0
    chk("_max_ad(15) 放宽到 7.0（多露卡）",
        abs(view._max_ad() - 7.0) < 1e-9, "max_ad=%.2f" % view._max_ad())
    gap15 = view._x_for_delta(1)
    row15 = _row_width(view)
    chk("同样 1900px 窗口下 15 张的间距 < 9 张（项目多→密）",
        gap15 < gap9 * 0.95, "gap15=%.1f gap9=%.1f" % (gap15, gap9))
    chk("15 张时一排露出 ≥ 13 张（旧版最多 9）",
        len(view._layout_rects()) >= 13, "visible=%d" % len(view._layout_rects()))
    chk("15 张与 9 张都铺满窗宽（v3.0.91：宽度优先，密度靠多露卡）",
        row15 >= 1900 * 0.90 and row9 >= 1900 * 0.90,
        "row15=%.0f row9=%.0f" % (row15, row9))
    chk("n=9 行宽占比 ≥ 78%（v3.0.42 铺满优先，不再 64%）",
        row9 >= 1900 * 0.78, "row9=%.0f (%.0f%%)" % (row9, row9 / 19.0))
    chk("间距不低于 0.30×COVER_W（不挤成一团）",
        gap15 >= pl.COVER_W * 0.30 - 0.01, "gap15=%.1f" % gap15)
    view.set_projects(_fake_projects(9))
    view._offset = view._target = 2.0
    view.set_projects(_fake_projects(9))
    view._offset = view._target = 2.0

    # ---------- 7b. 中卡高亮边层（v3.0.46：悬停才显形 + 淡细边） ----------
    chk("默认无 hover（中卡不常驻高亮边）", view._hover == -1,
        "hover=%s" % view._hover)
    chk("开启鼠标跟踪（悬停显形的前提）", view.hasMouseTracking())
    src = inspect.getsource(pl.CoverFlowView.paintEvent)
    chk("中卡不再有 3px 硬描边（源码层）", "3 if ad < 0.5" not in src)
    chk("高亮边为 1.5px 且 accent 半透明（alpha 90）",
        "QPen(edge, 1.5)" in src and "setAlpha(90)" in src)
    chk("hover 跟踪已接通（有 mouseMoveEvent 写 _hover）",
        "self._hover = i" in inspect.getsource(pl.CoverFlowView.mouseMoveEvent))
    # 悬停中卡后整卡仍在该位置可命中（边框改动不影响命中几何）
    c0 = [e for e in view._layout_rects() if e[7] == 0][0]
    center_pt = QPoint(int(c0[3].boundingRect().center().x()),
                       int(c0[3].boundingRect().center().y()))
    chk("中卡中心点可命中（命中项 = 中心项）",
        view._hit_test(center_pt) == c0[0], "hit=%s" % view._hit_test(center_pt))

    # ---------- 7. 缩放层（v3.0.44：整块随视图高度等比放大） ----------
    view.resize(1200, 560)
    chk("_k(560)==1.0（默认/探针高度观感不变）",
        abs(view._k() - 1.0) < 1e-9, "k=%.3f" % view._k())
    view.resize(1200, 900)
    k9 = view._k()
    chk("_k(900)≈1.24 且在 [1,2] 内",
        abs(k9 - 900 / 560.0) < 1e-9 and 1.0 <= k9 <= 2.0, "k=%.3f" % k9)
    ents9 = view._layout_rects()
    q0_9 = [e for e in ents9 if e[7] == 0][0][3]
    chk("k 缩放后中卡仍为 COVER_H×k 高的矩形",
        abs(q0_9.boundingRect().height() - pl.COVER_H * k9) < 0.01
        and abs(q0_9.boundingRect().width() - pl.COVER_W * k9) < 0.01,
        "w=%.1f h=%.1f" % (q0_9.boundingRect().width(),
                           q0_9.boundingRect().height()))
    fl9 = view._floor_y()
    bots9 = [max(e[3][2].y(), e[3][3].y()) for e in ents9]
    chk("放大后底缘仍共地面线", all(abs(b - fl9) < 0.01 for b in bots9))
    ty9 = view._title_y()
    chk("放大后标题带不出界（块仍垂直居中在视图内）",
        ty9 + pl.TITLE_BAND_H + pl.STATS_BAND_H <= view.height(),
        "title_y=%.1f h=%d" % (ty9, view.height()))
    c_top = min(e[3][0].y() for e in ents9 if e[7] == 0)
    s_top = min(e[3][1].y() for e in ents9 if e[7] != 0)
    chk("侧卡顶缘仍不高于中卡（缩放不破坏天际线）",
        s_top >= c_top - 0.01, "center_top=%.1f side_top=%.1f" % (c_top, s_top))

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
    chk("真渲染非空白", n_nonbg > 50, "n=%d" % n_nonbg)

    print()
    print("通过 %d / %d" % (_ok, _all))
    return 0 if _ok == _all else 1


if __name__ == "__main__":
    sys.exit(main())
