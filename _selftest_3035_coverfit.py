# -*- coding: utf-8 -*-
"""_selftest_3035_coverfit.py —— v3.0.35 封面「保持原比例填满」护栏（离屏 Qt）。

背景（用户反馈「封面填充的图片比例被拉伸了」）：
    `_cover_pixmap_uncached` / `_fits_pixmap` 只做了
    `QPixmap.scaled(w, h, Qt.KeepAspectRatioByExpanding)`，得到的是**一张比封面框
    更大**的图（3:2 横图 → 480×320），而 paintEvent 里
    `drawPixmap(rect, pix, QRectF(pix.rect()))` 把整张图塞进 240×320 的框 ——
    「保持比例」白做，任何与封面框 3:4 不同的原图都被按框的比例**再拉伸一次**。
    实测：900×600 源图里半径 200 的正圆被画成 107×215（宽高比 0.498）。

本护栏分三层，越往下越接近真相：
  1. 实现层：两个缩放点都必须走 `_fill_crop`（防止有人再塞回裸 `.scaled(...)`）；
  2. 契约层：`cover_pixmap` 对**任意请求尺寸 × 任意源图比例**都必须产出**恰好
     w×h**，且内容比例与源图一致 —— 这是「不被拉伸」的充要条件；
  3. 像素层：真渲染一张封面流，量图内正圆的外接框宽高比（应 ≈1.0）。

离屏运行：QT_QPA_PLATFORM=offscreen。
"""
import inspect
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, Qt                        # noqa: E402
from PySide6.QtGui import QColor, QImage, QPainter, QPen     # noqa: E402
from PySide6.QtTest import QTest                             # noqa: E402
from PySide6.QtWidgets import QApplication                   # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import project_lib_qt as pl   # noqa: E402
import project_model as pm    # noqa: E402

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


def _make_src(path, sw, sh, radius_frac=0.33):
    """造一张已知比例、内含**实心正圆**的测试图。

    正圆是判据本体：任何非等比缩放都会把它变成椭圆。
    用**实心**而不是描边——描边在缩到 120px 宽时只有零点几个像素，
    被抗锯齿冲淡后色彩判定会失效（曾出现「未找到圆」的假失败）。
    """
    img = QImage(sw, sh, QImage.Format_RGB32)
    img.fill(QColor(20, 28, 46))
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing, True)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(255, 80, 80))
    r = int(min(sw, sh) * radius_frac)
    p.drawEllipse(QPoint(sw // 2, sh // 2), r, r)
    p.end()
    img.save(path)
    return r


def _circle_bbox(img, x0=None, y0=None, x1=None, y1=None):
    """红色圆的外接框；找不到返回 None。"""
    W, H = img.width(), img.height()
    x0 = 0 if x0 is None else max(0, x0)
    y0 = 0 if y0 is None else max(0, y0)
    x1 = W if x1 is None else min(W, x1)
    y1 = H if y1 is None else min(H, y1)
    xs, ys = [], []
    for y in range(y0, y1):
        for x in range(x0, x1):
            c = img.pixelColor(x, y)
            if c.red() > 170 and c.green() < 110 and c.blue() < 110:
                xs.append(x)
                ys.append(y)
    if not xs:
        return None
    return (min(xs), min(ys), max(xs), max(ys))


def main():
    tmp = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_st3035_src")
    os.makedirs(tmp, exist_ok=True)

    print("== 1. 实现层：两个缩放点都必须走 _fill_crop ==")
    chk("_fill_crop 已定义", callable(getattr(pl, "_fill_crop", None)))
    src_uncached = inspect.getsource(pl._cover_pixmap_uncached)
    chk("_cover_pixmap_uncached 走 _fill_crop", "_fill_crop(" in src_uncached,
        "源码里没有 _fill_crop 调用")
    chk("_cover_pixmap_uncached 不再裸调用 .scaled(",
        ".scaled(w, h, Qt.KeepAspectRatioByExpanding" not in src_uncached)
    src_fits = inspect.getsource(pl._fits_pixmap) + inspect.getsource(
        getattr(pl, "_fits_image", lambda: None))
    # v3.0.42：另一对话把 _fill_crop 挪进 _fits_image（QImage 化以便后台线程），
    # _fits_pixmap 只是 QPixmap 包装——功能等价，断言改为两处源码合并检查
    chk("_fits_pixmap(经 _fits_image) 走 _fill_crop", "_fill_crop(" in src_fits)

    print("== 2. 契约层：产出恒为 w×h，且内容比例与源图一致 ==")
    # (源图比例, 说明)：1.50 = 3:2 横图；0.5625 = 9:16 竖图（真实库里 5/6 是这个）
    #                    1.93 = M31 那批；0.75 = 恰好等于封面框（不该被裁/缩变形）
    cases = [(900, 600, 1.50, "3:2 横图"),
             (1080, 1920, 0.5625, "9:16 竖图（真实库最常见）"),
             (3490, 1807, 1.93, "2:1 横图（M31）"),
             (240, 320, 0.75, "恰好 3:4")]
    for i, (sw, sh, ratio, desc) in enumerate(cases):
        src = os.path.join(tmp, "s%02d.png" % i)
        _make_src(src, sw, sh)
        proj = pm.default_project("比例")
        proj["cover"] = src
        for (w, h) in ((240, 320), (120, 160), (300, 400)):
            tag = "%s → %d×%d" % (desc, w, h)
            pl._COVER_CACHE.clear()
            pix = pl.cover_pixmap(proj, w, h)
            chk("%s 产出尺寸" % tag,
                (pix.width(), pix.height()) == (w, h),
                "实测 %d×%d" % (pix.width(), pix.height()))
            bb = _circle_bbox(pix.toImage())
            if bb is None:
                chk("%s 内含正圆" % tag, False, "未找到圆")
                continue
            bw, bh = bb[2] - bb[0], bb[3] - bb[1]
            chk("%s 圆仍是正圆" % tag,
                abs(bw - bh) <= max(3, 0.04 * bh),
                "圆外接框 %d×%d  宽高比 %.3f" % (bw, bh, bw / max(1, bh)))
        # 旧实现的产出尺寸（说明为什么必须裁切）：只有比例相同的那个不多不少
        old = QImage(src).scaled(240, 320, Qt.KeepAspectRatioByExpanding,
                                 Qt.SmoothTransformation)
        bigger = old.width() > 240 or old.height() > 320
        chk("%s → 旧实现产出大于封面框（= 会被二次拉伸）" % desc,
            bigger or abs(float(ratio) - 0.75) < 0.01,
            "旧实现 %d×%d" % (old.width(), old.height()))

    print("== 3. 像素层：真渲染封面流，量中间那张的正圆 ==")
    src = os.path.join(tmp, "flow.png")
    _make_src(src, 900, 600)
    proj = pm.default_project("封面比例体检")
    proj["cover"] = src
    pl._COVER_CACHE.clear()
    # v3.0.42：封面改为后台生成后，`paintEvent` 只查缓存、未命中先画占位块。
    # 本节量的是**真封面**的圆是否被拉扁，所以先同步生成一次把缓存填好，
    # 再让封面流去画；否则截到的会是占位灰块（「整屏都没扫到红圆」）。
    pl.cover_pixmap(proj, pl.COVER_W, pl.COVER_H)
    view = pl.CoverFlowView()
    view.resize(1200, 640)
    view.set_projects([proj])
    view.show()
    for _ in range(8):
        app.processEvents()
    QTest.qWait(260)              # 翻页动画 340ms，等它停下再截图
    for _ in range(8):
        app.processEvents()
    shot = view.grab().toImage()
    bb = _circle_bbox(shot)
    if bb is None:
        chk("封面流内找到正圆", False, "整屏都没扫到红圆")
    else:
        bw, bh = bb[2] - bb[0], bb[3] - bb[1]
        chk("封面流内正圆宽高比 ≈ 1（旧版此处 0.5）",
            abs(bw - bh) <= 0.05 * bh,
            "实测 %d×%d 宽高比 %.3f" % (bw, bh, bw / max(1, bh)))
        chk("正圆直径接近封面宽（说明是放大填满而非整图塞入）",
            bw > 150, "实测直径 %d" % bw)

    print("\n%d/%d" % (_ok, _all))
    return 0 if _ok == _all else 1


if __name__ == "__main__":
    app = QApplication([])
    sys.exit(main())
