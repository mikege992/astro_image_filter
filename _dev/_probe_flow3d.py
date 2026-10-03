# -*- coding: utf-8 -*-
"""Cover Flow 侧卡两种画法的像素对比：

  A  横向压缩 —— 项目当前做法（project_lib_qt.CoverFlowView._layout_rects）：
     宽 × cos(倾角)，高度不变 → 侧卡**仍是矩形**，四条边照样互相垂直。
  B  真 3D 透视 —— iPod Cover Flow 的做法：
     矩形绕竖轴旋转 θ，再做透视投影 → 侧卡是**梯形**，朝中心那条边更高、
     背向中心那条边更矮，上下两条边是斜线。

判据用**正圆**：任何非等比缩放都会把它变成椭圆；真透视则把它压成上小下大的
「蛋形」，但左右不会被捏窄。卡片四角另画直角标记，方便看直角有没有被拉开。

用法：
    python _probe_flow3d.py [输出.png] [real] [焦距倍数]
    加 real 则用**真实项目库的封面**当卡片内容（看真实观感），否则用带正圆的判据卡。
"""
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))  # noqa: E402
import math
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "windows")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PySide6.QtCore import QPointF, QRectF, Qt              # noqa: E402
from PySide6.QtGui import (QColor, QFont, QImage, QPainter,  # noqa: E402
                           QPen, QPixmap, QPolygonF, QTransform)
from PySide6.QtWidgets import QApplication                   # noqa: E402

OUT = sys.argv[1] if len(sys.argv) > 1 else "_shot_flow3d_cmp.png"
USE_REAL = any(a.lower() == "real" for a in sys.argv[2:])
FOCAL_MUL = 2.4
for a in sys.argv[2:]:
    try:
        FOCAL_MUL = float(a)
    except ValueError:
        pass

W_IMG, H_IMG = 980, 720
CARD_W, CARD_H = 150, 200
FOCAL = CARD_W * FOCAL_MUL    # 焦距：越小透视越猛（iPod 实机约 3.5~5）
MAX_TILT = math.radians(60.0)  # 侧卡最大倾角（与项目一致：1.05 rad ≈ 60°）
GAP = CARD_W * 0.70
CX = W_IMG / 2.0
ROW_A_Y = 200.0
ROW_B_Y = 540.0


def make_card():
    """带方向性的测试卡：网格 + 正圆 + 双色条（上青下黄，便于看上下边是否倾斜）。"""
    pm = QPixmap(CARD_W, CARD_H)
    pm.fill(QColor(40, 46, 60))
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing, True)
    # 网格
    p.setPen(QPen(QColor(94, 108, 130), 1))
    for gx in range(0, CARD_W + 1, 25):
        p.drawLine(gx, 0, gx, CARD_H)
    for gy in range(0, CARD_H + 1, 25):
        p.drawLine(0, gy, CARD_W, gy)
    # 上下色条：真透视下这两条会变成斜线且上宽下窄（或反之）
    p.fillRect(0, 0, CARD_W, 14, QColor(86, 198, 255))
    p.fillRect(0, CARD_H - 14, CARD_W, 14, QColor(255, 196, 74))
    # 正圆（判据本体）
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(QColor(255, 118, 92), 4))
    r = 50
    p.drawEllipse(QPointF(CARD_W / 2.0, CARD_H / 2.0), r, r)
    # 中心十字
    p.setPen(QPen(QColor(122, 255, 208), 2))
    p.drawLine(CARD_W // 2, 20, CARD_W // 2, CARD_H - 20)
    p.drawLine(20, CARD_H // 2, CARD_W - 20, CARD_H // 2)
    p.end()
    return pm


CARDS = []


def scale_for(ad):
    return max(0.45, 1.0 - 0.13 * min(ad, 3.5))


def tilt_for(ad):
    return min(ad, 1.0) * MAX_TILT


def x_for(d):
    gap = CARD_W * 0.62
    ad = abs(d)
    sign = 1.0 if d >= 0 else -1.0
    if ad <= 1.0:
        return CX + sign * gap * ad
    return CX + sign * (gap + (ad - 1.0) * (gap * 0.6 + 8.0))


def draw_flat(p, card, cx, cy, sc, theta):
    """A：横向压缩。矩形四角仍互相垂直，高度处处相等。"""
    w = CARD_W * sc * math.cos(theta)
    h = CARD_H * sc
    r = QRectF(cx - w / 2.0, cy - h / 2.0, w, h)
    p.drawPixmap(r, card, QRectF(card.rect()))
    p.setPen(QPen(QColor(255, 118, 92), 1.2, Qt.DotLine))
    p.setBrush(Qt.NoBrush)
    p.drawRect(r)
    # 四角直角标记
    p.setPen(QPen(QColor(150, 220, 255), 1.4))
    m = 9
    for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
        px = r.center().x() + sx * r.width() / 2.0
        py = r.center().y() + sy * r.height() / 2.0
        p.drawLine(QPointF(px + sx * m, py), QPointF(px, py))
        p.drawLine(QPointF(px, py), QPointF(px, py + sy * m))


def persp_quad(cx, cy, sc, theta, dirn, cw=CARD_W, ch=CARD_H):
    """B：绕竖轴旋转 + 透视投影后的四角屏幕坐标。

    dirn = +1（卡在中心右侧，左边缘朝中心）/ -1（卡在中心左侧，右边缘朝中心）。
    朝中心的那条边 z 为负（离观察者近）→ 透视放大 → 该边更高。
    """
    w = cw * sc
    h = ch * sc
    c, s = math.cos(theta), math.sin(theta)
    pts = []
    for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
        x = sx * w / 2.0
        z = dirn * s * x                   # 绕竖轴旋转后的深度
        k = FOCAL / (FOCAL + z)            # 透视除法
        pts.append(QPointF(cx + x * c * k, cy + sy * h / 2.0 * k))
    return pts


def draw_persp(p, card, cx, cy, sc, theta, dirn):
    quad = persp_quad(cx, cy, sc, theta, dirn)
    t = QTransform()
    if QTransform.quadToQuad(QRectF(0, 0, card.width(), card.height()),
                             QPolygonF(quad), t):
        p.save()
        p.setTransform(t, False)
        p.drawPixmap(0, 0, card)
        p.restore()
    p.setPen(QPen(QColor(122, 255, 208), 1.2, Qt.DotLine))
    p.setBrush(Qt.NoBrush)
    p.drawPolygon(QPolygonF(quad))
    # 四角直角标记：真透视下内侧直角会被拉开，不再等于 90°
    p.setPen(QPen(QColor(150, 220, 255), 1.4))
    for i in range(4):
        a, b = quad[i], quad[(i + 1) % 4]
        ux, uy = b.x() - a.x(), b.y() - a.y()
        n = math.hypot(ux, uy) or 1.0
        ux, uy = ux / n * 9, uy / n * 9
        p.drawLine(a, QPointF(a.x() + ux, a.y() + uy))
    return quad


def label(p, x, y, text, color, size=13, w=58.0):
    f = QFont()
    f.setPointSize(size)
    p.setFont(f)
    p.setPen(color)
    p.drawText(QRectF(x - w / 2.0, y, w, 20), Qt.AlignHCenter | Qt.AlignVCenter, text)


def main():
    global CARDS
    app = QApplication([])
    ds = [-2, -1, 0, 1, 2]
    if USE_REAL:
        import json
        import project_lib_qt as pl
        import project_model as pm
        lib = json.load(open(pm.library_path(), encoding="utf-8"))
        projs = pm.sort_projects(lib.get("projects", []), "modified")
        CARDS = [pl.cover_pixmap(projs[i % len(projs)], CARD_W, CARD_H)
                 for i in range(len(ds))]
    else:
        CARDS = [make_card() for _ in ds]

    img = QImage(W_IMG, H_IMG, QImage.Format_RGB32)
    img.fill(QColor(22, 24, 28))
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing, True)
    p.setRenderHint(QPainter.SmoothPixmapTransform, True)

    hdr = QFont()
    hdr.setPointSize(14)
    hdr.setBold(True)

    # ---- 行 A：横向压缩 ----
    p.setFont(hdr)
    p.setPen(QColor(255, 150, 130))
    p.drawText(QRectF(40, 26, 900, 26), Qt.AlignLeft | Qt.AlignVCenter,
               "A   横向压缩 — 项目现状（宽 × cos 倾角，高度不变）")
    p.setFont(QFont())
    p.setPen(QColor(190, 190, 190))
    p.drawText(QRectF(40, 50, 900, 22), Qt.AlignLeft | Qt.AlignVCenter,
               "侧卡仍是矩形：上下边水平、左右边等高、四角是 90° —— 只是被横向捏窄")

    for k, d in enumerate(ds):
        ad = abs(d)
        sc = scale_for(ad)
        th = tilt_for(ad)
        cx = x_for(d)
        draw_flat(p, CARDS[k], cx, ROW_A_Y, sc, th)
        label(p, cx, ROW_A_Y + CARD_H / 2.0 + 6,
              "d=%+d" % d if d else "d=0", QColor(205, 205, 205), 11)

    # 上下沿辅助线：横向压缩下所有卡片上下沿都落在同一水平线上
    p.setPen(QPen(QColor(255, 118, 92, 90), 1, Qt.DashLine))
    h0 = CARD_H / 2.0
    p.drawLine(QPointF(60, ROW_A_Y - h0), QPointF(W_IMG - 60, ROW_A_Y - h0))
    p.drawLine(QPointF(60, ROW_A_Y + h0), QPointF(W_IMG - 60, ROW_A_Y + h0))

    # 分隔
    p.setPen(QPen(QColor(70, 74, 84), 1))
    p.drawLine(QPointF(60, 328), QPointF(W_IMG - 60, 328))

    # ---- 行 B：真 3D 透视 ----
    p.setFont(hdr)
    p.setPen(QColor(130, 240, 200))
    p.drawText(QRectF(40, 352, 900, 26), Qt.AlignLeft | Qt.AlignVCenter,
               "B   真 3D 透视 — iPod Cover Flow（绕竖轴旋转 + 透视除法）")
    p.setFont(QFont())
    p.setPen(QColor(190, 190, 190))
    p.drawText(QRectF(40, 376, 900, 22), Qt.AlignLeft | Qt.AlignVCenter,
               "侧卡是梯形：朝中间那条边更高、外侧那条边更矮，上下边倾斜；四角被拉开 ≠ 90°")

    for k, d in enumerate(ds):
        ad = abs(d)
        sc = scale_for(ad)
        th = tilt_for(ad)
        cx = x_for(d)
        dirn = 1.0 if d >= 0 else -1.0
        if d == 0:
            dirn = 1.0
        draw_persp(p, CARDS[k], cx, ROW_B_Y, sc, th, dirn)
        quad = persp_quad(cx, ROW_B_Y, sc, th, dirn)
        inner_side = -1 if d >= 0 else 1          # 朝中心那条边
        ix = [q.x() for q in quad if (q.x() - cx) * inner_side > 0]
        iy = [q.y() for q in quad if (q.x() - cx) * inner_side > 0]
        hi = (max(iy) - min(iy)) if iy else 0
        oy = [q.y() for q in quad if (q.x() - cx) * inner_side < 0]
        ho = (max(oy) - min(oy)) if oy else 0
        label(p, cx, ROW_B_Y + 118,
              "d=%+d" % d if d else "d=0", QColor(205, 205, 205), 11)

    p.end()
    img.save(OUT)
    print("写出", OUT, img.width(), "x", img.height())

    # 数值证据
    print()
    print("  d   倾角   A 内边高  A 外边高   B 内边高  B 外边高   圆(宽×高)")
    for d in ds:
        ad = abs(d)
        sc = scale_for(ad)
        th = tilt_for(ad)
        cx = x_for(d)
        wA = CARD_W * sc * math.cos(th)
        print("  %2d  %4.0f°  %7.1f  %7.1f  " % (d, math.degrees(th),
                                                   CARD_H * sc, CARD_H * sc), end="")
        dirn = 1.0 if d >= 0 else -1.0
        quad = persp_quad(cx, ROW_B_Y, sc, th, dirn)
        inner_side = -1 if d >= 0 else 1
        iy = [q.y() for q in quad if (q.x() - cx) * inner_side > 0]
        oy = [q.y() for q in quad if (q.x() - cx) * inner_side < 0]
        hi = (max(iy) - min(iy)) if iy else 0
        ho = (max(oy) - min(oy)) if oy else 0
        # 圆的横向直径：A 下是 2r*sc*cos，B 下内外不同，报内边处的
        print("%7.1f  %7.1f   " % (hi, ho), end="")
        print("A: %.0f×%.0f   B: %.0f×%.0f" % (
            2 * 50 * sc * math.cos(th), 2 * 50 * sc,
            2 * 50 * sc * math.cos(th),
            2 * 50 * sc * (FOCAL / (FOCAL + dirn * math.sin(th) * (CARD_W * sc / 2)))))


if __name__ == "__main__":
    main()
