# -*- coding: utf-8 -*-
"""_verify_3088b.py —— 封面流：封面裁圆角（四角全圆）+ 倒影跟着圆 + 去掉侧卡灰描边。

口径：
  §1 机制层：`cover_round_path` 的几何（四角都切、上下对称）+ 裁切在仿射/透视变换下
       确实生效（角被切、边中部保留）；
  §2 像素层：真渲染封面流（7 项目、纯红封面）——
       中卡四角：四个角的最外像素都是背景、四边中部仍是封面；
       侧卡：整块再也扫不到「中灰」像素（旧的 1px 描边已删）；
  §3 源码层：paintEvent 裁切与描边共用同一条路径；倒影也拿它裁；旧灰描边字面量已不存在。
"""
import os
import sys
import tempfile

TMP = tempfile.mkdtemp(prefix="aif3088b_")
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["ASTRO_FILTER_CONFIG_DIR"] = TMP

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)) + os.sep + "..")
import inspect

from PySide6.QtCore import QRectF, QPointF, Qt
from PySide6.QtGui import QImage, QPainter, QPixmap, QColor, QPolygonF, QTransform
from PySide6.QtWidgets import QApplication

import project_lib_qt as pl
import project_model as pm

app = QApplication.instance() or QApplication(sys.argv)
_ok = _all = 0


def chk(name, cond, detail=""):
    global _ok, _all
    _all += 1
    if cond:
        _ok += 1
        print("  ok   %s" % name)
    else:
        print("  FAIL %s   %s" % (name, detail))


def redness(img, x, y):
    c = img.pixelColor(int(x), int(y))
    return c.red() - max(c.green(), c.blue())


print("== 1. 机制层：圆角路径 + 透视下的裁切 ==")
pix = QPixmap(480, 640)
pix.fill(QColor(220, 30, 30))
path = pl.cover_round_path(pix)
chk("路径有内容（不是空路径）", path.elementCount() > 0, path.elementCount())
chk("路径缓存命中同一对象", pl.cover_round_path(pix) is path)
r_expected = pl.M.COVER_RADIUS_RATIO * 480
chk("半径 = 显示宽度 × 比例（480×0.02=9.6；中卡显示 240px 时即 4.8）",
    abs(r_expected - 9.6) < 1e-6, r_expected)
chk("路径外接框 = 整张源图（四边都到边）",
    path.boundingRect() == QRectF(pix.rect()), path.boundingRect())
chk("左上角在路径外（角被切）", not path.contains(QPointF(0.5, 0.5)))
chk("右上角在路径外（角被切）", not path.contains(QPointF(479.5, 0.5)))
chk("左下角也在路径外（下缘两角同样圆，v3.0.89）",
    not path.contains(QPointF(2.0, 638.0)))
chk("右下角也在路径外（下缘两角同样圆，v3.0.89）",
    not path.contains(QPointF(478.0, 638.0)))
chk("四角裁切深度一致（上下左右对称）",
    path.contains(QPointF(3.0, 3.0)) == path.contains(QPointF(3.0, 637.0))
    and path.contains(QPointF(477.0, 3.0)) == path.contains(QPointF(477.0, 637.0)))
chk("顶边中部在路径内", path.contains(QPointF(240.0, 0.5)))
chk("底边中部在路径内（下缘不是一刀切平）", path.contains(QPointF(240.0, 639.5)))

# --- 仿射：简单缩放平移 ---
img = QImage(420, 420, QImage.Format_RGB32)
img.fill(QColor(10, 10, 10))
p = QPainter(img)
p.setRenderHint(QPainter.Antialiasing, True)
t = QTransform()
quad = QPolygonF(QRectF(60.0, 40.0, 300.0, 360.0))
QTransform.quadToQuad(QRectF(pix.rect()), quad, t)
p.setTransform(t, False)
p.setClipPath(pl.cover_round_path(pix))
p.drawPixmap(0, 0, pix)
p.end()
mp = t.map(path)
chk("仿射下左上角在路径外", not mp.contains(QPointF(61.0, 41.0)))
chk("仿射下左下角也在路径外（下缘两角也圆）", not mp.contains(QPointF(61.0, 399.0)))
chk("仿射下右下角也在路径外（下缘两角也圆）", not mp.contains(QPointF(359.0, 399.0)))
chk("仿射下底边中部仍在（只切两角）", mp.contains(QPointF(210.0, 399.0)))
chk("角(1,1) 被裁掉（原为纯红）", redness(img, 61, 41) < 100, img.pixelColor(61, 41).getRgb())
chk("卡角最外像素(60,40) 完全在路径外", redness(img, 60, 40) < 80,
    img.pixelColor(60, 40).getRgb())
chk("顶边中部仍是封面", redness(img, 60 + 60, 41) > 150, img.pixelColor(120, 41).getRgb())
chk("左边中部仍是封面", redness(img, 61, 40 + 60) > 150, img.pixelColor(61, 100).getRgb())
chk("左下角被裁掉（下缘两角也圆）", redness(img, 60, 399) < 80,
    img.pixelColor(60, 399).getRgb())
chk("右下角被裁掉（下缘两角也圆）", redness(img, 359, 399) < 80,
    img.pixelColor(359, 399).getRgb())
chk("底边中部仍是封面（只切两角）", redness(img, 210, 399) > 150,
    img.pixelColor(210, 399).getRgb())

# --- 透视：梯形 ---
img2 = QImage(520, 460, QImage.Format_RGB32)
img2.fill(QColor(10, 10, 10))
trap = QPolygonF([QPointF(360.0, 60.0), QPointF(440.0, 40.0),
                  QPointF(440.0, 400.0), QPointF(360.0, 420.0)])
ok_map = False
p2 = QPainter(img2)
p2.setRenderHint(QPainter.Antialiasing, True)
t2 = QTransform()
if QTransform.quadToQuad(QRectF(pix.rect()), trap, t2):
    ok_map = True
    p2.setTransform(t2, False)
    p2.setClipPath(pl.cover_round_path(pix))
    p2.drawPixmap(0, 0, pix)
p2.end()
chk("透视梯形也能建立变换", ok_map)
chk("透视下卡面中心在路径内", t2.map(path).contains(QPointF(400.0, 230.0)))
chk("透视下左上角在路径外（圆角跟着一起倾斜）",
    not t2.map(path).contains(QPointF(360.5, 60.5)))
_mb = t2.map(path).boundingRect()
chk("透视下路径仍贴到梯形四边（圆角只在角上啃掉不到 1.5px）",
    abs(_mb.left() - 360.0) < 0.01 and abs(_mb.right() - 440.0) < 0.01
    and _mb.top() - 40.0 < 1.5 and 420.0 - _mb.bottom() < 1.5, _mb)

print("== 2. 像素层：真渲染封面流 ==")
src = os.path.join(TMP, "cover.png")
im = QImage(480, 640, QImage.Format_RGB32)
im.fill(QColor(220, 30, 30))
im.save(src)
projs = []
for i in range(7):
    pr = pm.default_project("红封面 %d" % i)
    pr["cover"] = src
    projs.append(pr)
pl._COVER_CACHE.clear()
for pr in projs:
    pl.cover_pixmap(pr, pl.COVER_SRC_W, pl.COVER_SRC_H)
_warm = pl.cover_pixmap_cached(projs[0])
chk("封面缓存已预热（绘制路径能命中真图，不是占位块）",
    _warm is not None and not _warm.isNull(), _warm)
pl._COVER_RPATH_CACHE.clear()

view = pl.CoverFlowView()
view.resize(1200, 640)
view.set_projects(projs)
view._offset = view._target = 3.0
view.show()
for _ in range(12):
    app.processEvents()
shot = view.grab().toImage()

rows = view._layout_rects()
center = [e for e in rows if abs(e[7]) < 1e-9][0]
br = center[3].boundingRect()
bx, by, bw, bh = br.x(), br.y(), br.width(), br.height()
print("     中卡 bbox = (%.0f,%.0f,%.0f,%.0f)" % (bx, by, bw, bh))
_r_dev = pl.M.COVER_RADIUS_RATIO * bw      # 显示宽度 × 比例 = 设备像素圆角（中卡 240 → 4.8）
print("     中卡显示宽 = %.1f → 圆角 %.2f px" % (bw, _r_dev))
X0, Y0 = int(bx) + 1, int(by) + 1          # 卡内 1px：最外那 1px 是边界半透明，不作数
X1, Y1 = int(bx + bw) - 1, int(by + bh) - 1
for _n, _px, _py in (("左上", X0, Y0), ("右上", X1, Y0),
                     ("左下", X0, Y1), ("右下", X1, Y1)):
    chk("中卡%s角最外整格像素被切（四角全圆）" % _n, redness(shot, _px, _py) < 80,
        shot.pixelColor(_px, _py).getRgb())
chk("中卡顶边中部仍是封面", redness(shot, int(bx + bw / 2), Y0) > 150,
    shot.pixelColor(int(bx + bw / 2), Y0).getRgb())
chk("中卡底边中部仍是封面（下缘只切两角）", redness(shot, int(bx + bw / 2), Y1) > 150,
    shot.pixelColor(int(bx + bw / 2), Y1).getRgb())
chk("中卡左边中部仍是封面", redness(shot, X0, int(by + bh / 2)) > 150,
    shot.pixelColor(X0, int(by + bh / 2)).getRgb())
chk("中卡右边中部仍是封面", redness(shot, X1, int(by + bh / 2)) > 150,
    shot.pixelColor(X1, int(by + bh / 2)).getRgb())

side = [e for e in rows if 0.5 <= abs(e[7]) < 1.5][0]
sb = side[3].boundingRect()


def count_gray(x0, y0, x1, y1):
    n = 0
    for yy in range(int(y0), int(y1)):
        for xx in range(int(x0), int(x1)):
            c = shot.pixelColor(xx, yy)
            mx, mn = max(c.red(), c.green(), c.blue()), min(c.red(), c.green(), c.blue())
            avg = (c.red() + c.green() + c.blue()) / 3.0
            if mx - mn <= 25 and 55 <= avg <= 135:
                n += 1
    return n


g = count_gray(sb.x(), sb.y(), sb.x() + sb.width(), sb.y() + sb.height())
chk("侧卡整块扫不到中灰像素（1px 灰描边已删）", g <= 4, "实测 %d 个" % g)
chk("侧卡本身仍是封面（未被裁坏）",
    max(redness(shot, sb.x() + sb.width() * 0.5, sb.y() + sb.height() * 0.5),
        redness(shot, sb.x() + 6, sb.y() + sb.height() * 0.5)) > 100,
    shot.pixelColor(int(sb.x() + sb.width() * 0.5),
                    int(sb.y() + sb.height() * 0.5)).getRgb())

print("== 3. 源码层 ==")
src_paint = inspect.getsource(pl.CoverFlowView.paintEvent)
chk("裁切与描边共用同一条路径（cover_round_path）",
    src_paint.count("cover_round_path(pix)") >= 1 and "setClipPath(rpath)" in src_paint)
chk("描边用设备空间路径（t.map）", "t.map(rpath)" in src_paint)
chk("旧的 1px 中灰描边字面量已删", "QColor(90, 90, 90)" not in src_paint)
src_refl = inspect.getsource(pl.CoverFlowView._draw_reflection)
chk("倒影也拿同一条圆角路径裁（镜像后圆角自然对上，v3.0.89）",
    "cover_round_path(pix)" in src_refl and "setClipPath" in src_refl)
chk("悬停边保持 1.5px accent 半透明（v3.0.46 口径不变）",
    "QPen(edge, 1.5)" in src_paint and "setAlpha(90)" in src_paint)
chk("侧卡不再走 drawPolygon 描边", "drawPolygon" not in src_paint)
chk("不再有第二个半径值（drawRoundedRect 已撤）", "drawRoundedRect" not in src_paint)

print("\n%d/%d" % (_ok, _all))
sys.stdout.flush()
sys.exit(0 if _ok == _all else 1)
