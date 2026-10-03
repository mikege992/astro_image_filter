# -*- coding: utf-8 -*-
"""v3.0.34 真机截图：筛选参数齿轮入口 + 三档并排弹框。

用法（深色真机，勿加 timeout/env）：
    QT_QPA_PLATFORM=windows python -u _shot_3034.py

产出：
    v3.0.34_详情页.png            整窗（含齿轮入口那一行）
    v3.0.34_筛选参数行特写.png    该行 2× 放大（下拉框 + 灰色齿轮）
    v3.0.34_筛选参数弹框.png      遮罩压暗 + 卡片居中（合成，可复现）
    v3.0.34_筛选参数弹框_本体.png 卡片本体（透明处补 PANEL_BG）

※ 特写一律从**主窗口**截图裁剪（单独 grab 子控件会丢页面底色 → 白底）。
※ 悬浮卡片不用 grabWindow(0)（依赖窗口前台，自动化下会被别的窗口挡住），
  改确定性合成：**弹对话框之前**先取背景底图 → 按遮罩色压暗 → 卡片居中贴回。
  带 QGraphicsDropShadowEffect 的卡片 grab 前须临时禁用效果，否则二次绘制出残影。
  详见 GOTCHAS G21。
"""
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))  # noqa: E402
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PySide6.QtCore import Qt, QTimer, QPoint        # noqa: E402
from PySide6.QtGui import QColor, QImage, QPainter, QPixmap  # noqa: E402
from PySide6.QtTest import QTest                     # noqa: E402
from PySide6.QtWidgets import QApplication           # noqa: E402

app = QApplication([])
import astro_filter_gui_qt as gui                    # noqa: E402
import project_lib_qt as pl                          # noqa: E402
import project_model as pm                           # noqa: E402
from qfluentwidgets import ToolButton, BodyLabel     # noqa: E402

W, H = 1600, 940
win = gui.MainWindow()
win.resize(W, H)
win.show()
for _ in range(4):
    app.processEvents()

lib = win.library_page
win._switch_page("library")
for _ in range(3):
    app.processEvents()
print("platform:", app.platformName(), "| win", win.width(), "x", win.height())


def crop(src_pix, x0, y0, x1, y1, scale=1):
    x0, y0 = max(0, x0), max(0, y0)
    x1 = min(src_pix.width(), x1)
    y1 = min(src_pix.height(), y1)
    out = src_pix.copy(x0, y0, x1 - x0, y1 - y0)
    if scale != 1:
        out = out.scaled(out.width() * scale, out.height() * scale,
                         Qt.KeepAspectRatio, Qt.SmoothTransformation)
    return out


# ---- 1) 详情页 ----
proj = pm.default_project("筛选参数演示")
proj["gear"]["telescope"] = "ZWO Seestar S30 Pro"
proj["raw_dir"] = "H:/astro_image_filter/demo_frames"
d = lib.detail
d.load_project(proj)
lib.stack.setCurrentWidget(d)
try:
    lib.bar.hide()
except Exception:
    pass
for _ in range(6):
    app.processEvents()
QTest.qWait(400)          # 滑块/动画是定时器驱动的，不推进时间会截到中途
shot = win.grab()
shot.save("v3.0.34_详情页.png")
print("saved 详情页")

# ---- 2) 筛选参数行特写（下拉框 + 灰色齿轮），2× ----
gears = [b for b in d.findChildren(ToolButton, "formIconBtn")
         if "自定义三档" in (b.toolTip() or "")]
if gears:
    g = gears[0]
    row = g.parent()                       # _BtnRow(下拉框 + 齿轮)
    lbls = [b for b in d.findChildren(BodyLabel) if b.text() == "筛选参数"]
    stack = d._w["stack"]
    x0 = (lbls[0].mapTo(win, QPoint(0, 0)).x() if lbls else row.x())
    y0 = row.mapTo(win, QPoint(0, 0)).y()
    x1 = stack.mapTo(win, QPoint(stack.width(), 0)).x()
    crop(shot, x0 - 6, y0 - 6, x1 + 6, y0 + row.height() + 6, scale=2) \
        .save("v3.0.34_筛选参数行特写.png")
    print("saved 筛选参数行特写 | 齿轮 %dx%d @x=%d 下拉框宽 %d"
          % (g.width(), g.height(), g.x(), row.field.width()))
else:
    print("★ 未找到齿轮入口")

# ---- 3) 弹框：先取背景底图（必须在弹框**之前**！否则 win.grab 会连带渲染子窗口）----
base_img = win.grab().toImage().convertToFormat(QImage.Format_ARGB32)
p0 = QPainter(base_img)
p0.fillRect(base_img.rect(), QColor(0, 0, 0, 153))    # 遮罩 rgba(0,0,0,0.6)
p0.end()

dlg = pl.ScreenPresetDialog(win)
# 造几个「改过」的样子，截图能看出自定义态（只改界面，不落盘）
dlg._cells[("min_stars", "strict")].setText("120")
dlg._cells[("sat_level", "balanced")].setText("0.93")
dlg._cells[("star_sigma", "coarse")].setText("3.5")


def shoot_dialog():
    eff = dlg.widget.graphicsEffect()
    if eff is not None:
        eff.setEnabled(False)             # 带阴影效果 grab 会二次绘制出残影
    card = dlg.widget.grab().toImage().convertToFormat(QImage.Format_ARGB32)
    if eff is not None:
        eff.setEnabled(True)
    p1 = QPainter(card)
    p1.setCompositionMode(QPainter.CompositionMode_DestinationOver)
    p1.fillRect(card.rect(), QColor(43, 43, 43))      # PANEL_BG #2b2b2b
    p1.end()
    base = base_img.copy()
    x = (base.width() - card.width()) // 2
    y = (base.height() - card.height()) // 2
    p2 = QPainter(base)
    p2.drawImage(x, y, card)
    p2.end()
    QPixmap.fromImage(base).save("v3.0.34_筛选参数弹框.png")
    QPixmap.fromImage(card).save("v3.0.34_筛选参数弹框_本体.png")
    print("saved 弹框 | 卡片 %dx%d 居中于 %dx%d"
          % (card.width(), card.height(), base.width(), base.height()))
    QTimer.singleShot(200, lambda: (dlg.reject(), app.quit()))


QTimer.singleShot(600, shoot_dialog)      # > showEvent 的 200ms 淡入
dlg.exec()
for _ in range(3):
    app.processEvents()

win.close()
print("done")
os._exit(0)                               # 不主动退出会被外层 timeout 杀掉，看着像卡死
