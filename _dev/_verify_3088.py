# -*- coding: utf-8 -*-
"""v3.0.88~90 检查：同心圆角 / 无虚线焦点框 / 三档文字 / 封面流对齐 / 卡片底。

只验直接相关项：令牌、样式表、委托的状态标志与尺寸、封面圆角的四个角、
整格渲染的像素（**常态就有卡片底 + 选中只提亮 + 封面两态逐像素相同**）、
三档字号与颜色。

v3.0.90 起口径变了：底板不再只在选中时出现 —— 每一格常态都有卡片底，
选中只是把它提亮一档（详见 `TileItemDelegate` 类注释）。
"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from PySide6.QtWidgets import (QApplication, QListWidget, QListWidgetItem,
                               QStyle, QStyleOptionViewItem)
from PySide6.QtGui import QIcon, QPixmap, QColor, QImage, QPainter
from PySide6.QtCore import Qt, QSize

import project_lib_qt as pl
import ui_metrics as M

FAIL = []
N = [0]


def chk(name, ok, got=None):
    N[0] += 1
    if not ok:
        FAIL.append("%s   got=%r" % (name, got))
        print("FAIL  %s   got=%r" % (name, got))


app = QApplication.instance() or QApplication([])

print("== 1. 圆角令牌（同心） ==")
chk("卡片圆角 = 封面圆角 + 内边距（v3.0.89 由 10 收到 7）",
    M.TILE_CARD_RADIUS == M.TILE_COVER_RADIUS + M.TILE_PAD == 7, M.TILE_CARD_RADIUS)
chk("内边距 = 4", M.TILE_PAD == 4, M.TILE_PAD)
chk("封面圆角 = 卡片圆角 − 内边距（严格同心）",
    M.TILE_COVER_RADIUS == M.TILE_CARD_RADIUS - M.TILE_PAD, M.TILE_COVER_RADIUS)
chk("封面圆角 > 0（不再是直角）", M.TILE_COVER_RADIUS > 0)
chk("委托圆角 == 卡片圆角（选中底板同值）",
    pl.TileItemDelegate.RADIUS == M.TILE_CARD_RADIUS, pl.TileItemDelegate.RADIUS)

print("== 2. 样式表：圆角同值、不再自带 padding ==")
src = open(os.path.join(ROOT, "project_lib_qt.py"), encoding="utf-8").read()
qss = src[src.index('self.tiles.setStyleSheet('):]
qss = qss[:qss.index('% (bg')]
chk("样式表不再写死 6px", "border-radius:6px" not in qss)
chk("样式表用统一令牌", qss.count("border-radius:%dpx") == 2)
chk("样式表撤掉 padding（内边距由委托算）", "padding" not in qss)

print("== 3. 离屏建一个平铺视图 ==")
v = QListWidget()
v.setObjectName("tileList")
v.setViewMode(QListWidget.IconMode)
v.setIconSize(QSize(150, 200))
v.resize(420, 320)
dg = pl.TileItemDelegate(v)
v.setItemDelegate(dg)
cover = QPixmap(150, 200)
cover.fill(QColor(200, 60, 40))                     # 纯色封面，像素好判
it = QListWidgetItem(QIcon(cover), "NGC 1499 马赛克\n\n1949 帧 · 0/32.5h")
v.addItem(it)
v.show()
app.processEvents()
v.setCurrentRow(0)
app.processEvents()
idx = v.model().index(0, 0)

print("== 4. 委托：两个状态标志被摘掉、原生不再画图/字 ==")
opt = QStyleOptionViewItem()
opt.initFrom(v)
opt.rect = v.visualItemRect(it)
opt.state |= QStyle.State_Selected | QStyle.State_HasFocus
dg.initStyleOption(opt, idx)
chk("选中标志已摘（图标不会被 Qt 染灰）", not (opt.state & QStyle.State_Selected))
chk("焦点标志已摘（虚线框的来源）", not (opt.state & QStyle.State_HasFocus))
chk("原生图标已清空（改由委托画圆角封面）", opt.icon.isNull())
chk("原生文字已清空（改由委托画三档文字）", opt.text == "")

print("== 5. sizeHint：卡片尺寸自己定 ==")
sh = dg.sizeHint(opt, idx)
block = dg._text_block_h()
chk("宽 = 封面宽 + 2×内边距", sh.width() == 150 + 2 * M.TILE_PAD, sh.width())
chk("高 = 内边距 + 封面高 + 封面间距 + 文字块 + 内边距",
    sh.height() == M.TILE_PAD * 2 + 200 + dg.COVER_GAP + block, sh.height())

print("== 6. 封面圆角：四个角全圆（v3.0.89） ==")
cov = dg._rounded_cover(QIcon(cover), 150, 200)
ci = cov.toImage()


def alpha(x, y):
    return ci.pixelColor(x, y).alpha()


chk("封面圆角令牌 = 3", M.TILE_COVER_RADIUS == 3, M.TILE_COVER_RADIUS)
for _n, _x, _y in (("左上", 0, 0), ("右上", 149, 0), ("左下", 0, 199), ("右下", 149, 199)):
    chk("%s角最外像素被裁掉（透明）" % _n, alpha(_x, _y) < 80, alpha(_x, _y))
for _n, _x, _y in (("左上", 2, 2), ("右上", 147, 2), ("左下", 2, 197), ("右下", 147, 197)):
    chk("%s角内侧已恢复不透明" % _n, alpha(_x, _y) > 200, alpha(_x, _y))
chk("顶边中点保留", alpha(75, 0) == 255, alpha(75, 0))
chk("底边中点保留（下缘只有两角被裁）", alpha(75, 199) == 255, alpha(75, 199))
chk("左边中点保留", alpha(0, 100) == 255, alpha(0, 100))
chk("中央不透明", alpha(75, 100) == 255, alpha(75, 100))

print("== 7. 整格渲染：常态就有卡片底 / 选中只提亮 / 封面零改动 ==")
r = opt.rect
BG = (43, 43, 43)                                    # 页面底色 #2b2b2b


def render_tile(selected):
    im = QImage(v.size(), QImage.Format_ARGB32)
    im.fill(QColor("#2b2b2b"))
    p2 = QPainter(im)
    o2 = QStyleOptionViewItem()
    o2.initFrom(v)
    o2.rect = r
    o2.state |= QStyle.State_Enabled
    if selected:
        o2.state |= QStyle.State_Selected
    dg.paint(p2, o2, idx)
    p2.end()
    return im


img_uns = render_tile(False)
img_sel = render_tile(True)


def rgb(im, x, y):
    c = im.pixelColor(x, y)
    return (c.red(), c.green(), c.blue())


chk("v3.0.90：**未选中**的格子也有卡片底（不再是页面底色）",
    rgb(img_uns, r.left() + 2, r.center().y()) != BG,
    rgb(img_uns, r.left() + 2, r.center().y()))
chk("未选中的底夹在「页面底色 < 常态 < 选中」之间",
    BG[0] < rgb(img_uns, r.left() + 2, r.center().y())[0]
    < rgb(img_sel, r.left() + 2, r.center().y())[0],
    (rgb(img_uns, r.left() + 2, r.center().y()),
     rgb(img_sel, r.left() + 2, r.center().y())))
chk("卡片底四角是圆的（角上仍是页面底色）",
    rgb(img_uns, r.left() + 1, r.top() + 1) == BG, rgb(img_uns, r.left() + 1, r.top() + 1))
chk("封面中央两态**逐像素相同**（没有任何一层盖住封面）",
    rgb(img_uns, r.left() + 60, r.top() + 100)
    == rgb(img_sel, r.left() + 60, r.top() + 100) == (200, 60, 40),
    (rgb(img_uns, r.left() + 60, r.top() + 100),
     rgb(img_sel, r.left() + 60, r.top() + 100)))
# ⚠️ 采样点要避开封面的**抗锯齿边缘**：圆角那一圈是半透明的，底色不一样
#    合成结果自然不一样 —— 那不是「被盖住」，是角本来就该透出底。
#    封面的不透明区 = 卡内 [4, 153] × [4, 203]，取更靠里的一圈来比。
chk("封面**不透明区**两态逐像素相同（没有任何一层盖住封面）",
    all(rgb(img_uns, r.left() + x, r.top() + y)
        == rgb(img_sel, r.left() + x, r.top() + y)
        for x in (10, 45, 79, 115, 145) for y in (10, 60, 100, 155, 195)))
chk("封面四个角都被裁（角上是卡片底，不是封面色）",
    all(rgb(im, r.left() + dx, r.top() + dy) != (200, 60, 40)
        for im in (img_uns, img_sel)
        for dx, dy in ((4, 4), (153, 4), (4, 203), (153, 203))),
    (rgb(img_uns, r.left() + 4, r.top() + 4),
     rgb(img_sel, r.left() + 4, r.top() + 4)))
chk("文字区两态都有表面，且选中更亮",
    rgb(img_uns, r.center().x(), r.bottom() - 8)[0]
    < rgb(img_sel, r.center().x(), r.bottom() - 8)[0],
    (rgb(img_uns, r.center().x(), r.bottom() - 8),
     rgb(img_sel, r.center().x(), r.bottom() - 8)))

print("== 8. 三档文字 ==")
chk("项目名 13px", dg._f_name.pixelSize() == 13, dg._f_name.pixelSize())
chk("次级 11px", dg._f_small.pixelSize() == 11, dg._f_small.pixelSize())
chk("项目名用中等字重", dg._f_name.weight() == pl.QFont.Weight.Medium, dg._f_name.weight())
chk("次级用常规字重", dg._f_small.weight() == pl.QFont.Weight.Normal, dg._f_small.weight())
chk("三档颜色互不相同",
    len({pl.CARD_NAME_COLOR, pl.CARD_SUB_COLOR, pl.CARD_META_COLOR}) == 3)
chk("字号确实分了档（13 > 11）", pl.TILE_NAME_PX > pl.TILE_SMALL_PX)

print("== 9. 封面流对齐 ==")
chk("摘要不再强制大写（原来 0/32.5H）", "sub.upper()" not in src)
chk("封面流名称用共享令牌", "QColor(CARD_NAME_COLOR) if dark" in src)
chk("封面流统计行用共享令牌", "QColor(CARD_META_COLOR) if dark" in src)
chk("封面流统计行不再额外压不透明度", "p.setOpacity(0.48)" not in src)
_flow_src = ""
try:
    import inspect as _insp
    _flow_src = _insp.getsource(pl.CoverFlowView.paintEvent)
except Exception:
    pass
chk("封面流中卡悬停圆角不再自成一套（走共享圆角路径）",
    "drawRoundedRect" not in _flow_src and "cover_round_path(pix)" in _flow_src)
_refl_src = ""
try:
    import inspect as _insp2
    _refl_src = _insp2.getsource(pl.CoverFlowView._draw_reflection)
except Exception:
    pass
chk("倒影也拿同一条圆角路径裁（镜像后圆角对上，v3.0.89）",
    "cover_round_path(pix)" in _refl_src and "setClipPath" in _refl_src)

print("\n%d 项，失败 %d 项" % (N[0], len(FAIL)))
for f in FAIL:
    print("  " + f)
sys.stdout.flush()
