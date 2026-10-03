# -*- coding: utf-8 -*-
"""_shot_3037.py —— v3.0.37 三档筛选参数弹框真机截图（含拉线判据四行）。

用法（深色真机，勿加 timeout）：
    QT_QPA_PLATFORM=windows python -u _shot_3037.py

产出：
    v3.0.37_筛选参数弹框.png        遮罩压暗 + 卡片居中（合成，可复现）
    v3.0.37_筛选参数弹框_本体.png   卡片本体（透明处补 PANEL_BG）
    v3.0.37_拉线参数行特写.png      拉线四行 2× 放大（开关 + 隐藏后的空位）

※ 走 dlg.exec() 而不是 app.exec()——后者永不返回，会被外层 timeout 杀掉，
  看着像卡死（与 _shot_3034.py 同一套写法）。
※ 带 QGraphicsDropShadowEffect 的卡片 grab 前须临时禁用效果，否则二次绘制残影。
※ 配置目录隔离到临时目录，绝不碰用户自己的 screen_presets.json。
"""
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))  # noqa: E402
import os
import sys
import tempfile

os.environ["QT_QPA_PLATFORM"] = "windows"
# 截图会往三档里塞演示值，必须隔离，别污染用户真实配置
os.environ["ASTRO_FILTER_CONFIG_DIR"] = tempfile.mkdtemp(prefix="aif_shot37_")

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PySide6.QtCore import Qt, QTimer, QPoint          # noqa: E402
from PySide6.QtGui import QColor, QImage, QPainter, QPixmap  # noqa: E402
from PySide6.QtWidgets import QApplication, QWidget    # noqa: E402

app = QApplication([])
import project_lib_qt as pl                            # noqa: E402

W, H = 1600, 940
host = QWidget()
host.resize(W, H)
host.setStyleSheet("background:#202020;")
host.show()
for _ in range(6):
    app.processEvents()
print("platform:", app.platformName(), "| host", host.width(), "x", host.height())

# ---- 背景底图必须在弹框**之前**取，否则 grab 会连带渲染子窗口 ----
base_img = host.grab().toImage().convertToFormat(QImage.Format_ARGB32)
p0 = QPainter(base_img)
p0.fillRect(base_img.rect(), QColor(0, 0, 0, 153))     # 遮罩 rgba(0,0,0,0.6)
p0.end()

dlg = pl.ScreenPresetDialog(host)
# 造几个「改过」的样子（只改界面，不落盘）
dlg._cells[("min_stars", "strict")].setText("120")
dlg._cells[("elongated_ratio", "strict")].setText("1.9")
dlg._cells[("small_elongated_ratio", "balanced")].setText("1.55")
dlg._cells[("max_elongated_ratio", "strict")].setText("")   # 留空 = 不判占比


def shoot_dialog():
    eff = dlg.widget.graphicsEffect()
    if eff is not None:
        eff.setEnabled(False)
    card = dlg.widget.grab().toImage().convertToFormat(QImage.Format_ARGB32)
    if eff is not None:
        eff.setEnabled(True)
    p1 = QPainter(card)
    p1.setCompositionMode(QPainter.CompositionMode_DestinationOver)
    p1.fillRect(card.rect(), QColor(43, 43, 43))       # PANEL_BG #2b2b2b
    p1.end()

    base = base_img.copy()
    x = (base.width() - card.width()) // 2
    y = (base.height() - card.height()) // 2
    p2 = QPainter(base)
    p2.drawImage(x, y, card)
    p2.end()
    QPixmap.fromImage(base).save("v3.0.37_筛选参数弹框.png")
    QPixmap.fromImage(card).save("v3.0.37_筛选参数弹框_本体.png")
    print("saved 弹框 | 卡片 %dx%d 居中于 %dx%d"
          % (card.width(), card.height(), base.width(), base.height()))

    # ---- 拉线四行 2× 特写 ---- #
    sw = dlg._switches[("elong", "strict")]
    last = dlg._cells[("max_elongated_ratio", "strict")]
    y0 = sw.parent().mapTo(dlg.widget, QPoint(0, 0)).y() - 4
    y1 = last.mapTo(dlg.widget, QPoint(0, last.height())).y() + 4
    sub = QPixmap.fromImage(card).copy(0, y0, card.width(), y1 - y0)
    sub = sub.scaled(sub.width() * 2, sub.height() * 2,
                     Qt.KeepAspectRatio, Qt.SmoothTransformation)
    sub.save("v3.0.37_拉线参数行特写.png")
    print("saved 拉线特写 %dx%d（粗略档三格应为隐藏态）"
          % (sub.width(), sub.height()))

    QTimer.singleShot(200, lambda: (dlg.reject(), app.quit()))


QTimer.singleShot(600, shoot_dialog)       # > showEvent 的 200ms 淡入
dlg.exec()
for _ in range(3):
    app.processEvents()
print("done")
os._exit(0)                                # 不主动退出会被外层 timeout 杀掉
