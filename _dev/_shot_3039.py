# -*- coding: utf-8 -*-
"""_shot_3039.py —— v3.0.39 后缀清洗真机截图（M42_sub → M42）。

用法（深色真机，勿加 timeout）：
    QT_QPA_PLATFORM=windows python -u _shot_3039.py

产出：
    v3.0.39_后缀清洗_弹框.png     遮罩压暗 + 卡片居中（合成）
    v3.0.39_后缀清洗_卡片.png     卡片本体（透明处补 PANEL_BG）
    v3.0.39_后缀清洗_三行特写.png  三行 2× 放大（看剥掉 _sub 后的项目名 / 设备名）

素材目录刻意取 `M42_sub`、FITS 头 INSTRUME 刻意写 `ZWO Seestar S50_sub`——
两处都应被剥成「M42」与「ZWO Seestar S50」。

※ 走 dlg.exec() 而不是 app.exec()——后者永不返回，会被外层 timeout 杀掉。
※ 带 QGraphicsDropShadowEffect 的卡片 grab 前须临时禁用效果，否则二次绘制残影。
"""
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))  # noqa: E402
import os
import shutil
import sys
import tempfile

os.environ["QT_QPA_PLATFORM"] = "windows"
os.environ["ASTRO_FILTER_CONFIG_DIR"] = tempfile.mkdtemp(prefix="aif_shot39_")

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PySide6.QtCore import Qt, QTimer, QPoint          # noqa: E402
from PySide6.QtGui import QColor, QImage, QPainter, QPixmap  # noqa: E402
from PySide6.QtWidgets import QApplication, QWidget    # noqa: E402

app = QApplication([])
import project_lib_qt as pl                            # noqa: E402
import project_model as pm                             # noqa: E402

W, H = 1600, 940
host = QWidget()
host.resize(W, H)
host.setStyleSheet("background:#202020;")
host.show()
for _ in range(6):
    app.processEvents()
print("platform:", app.platformName(), "| host", host.width(), "x", host.height())

# ---- 素材目录名带 _sub，FITS 头设备名也带 _sub ----
tmp = tempfile.mkdtemp(prefix="aif_shot39_mat_")
mat = os.path.join(tmp, "M42_sub")
sub = os.path.join(mat, "2026-01-01", "light")
os.makedirs(sub)


def _card(key, val):
    return ("%-8s= %s" % (key, val)).ljust(80)[:80]


blk = _card("SIMPLE", "T") + _card("BITPIX", "16") \
    + _card("INSTRUME", "'ZWO Seestar S50_sub'") + _card("OBJECT", "'M42'") \
    + _card("END", "")
with open(os.path.join(sub, "frame_0001.fits"), "wb") as f:
    f.write(blk.encode("ascii").ljust(2880, b" ")[:2880])
print("文件夹名:", os.path.basename(mat), "| 头里 INSTRUME: 'ZWO Seestar S50_sub'")
print("探到的设备名:", repr(pm.probe_device_name(mat)))

base_img = host.grab().toImage().convertToFormat(QImage.Format_ARGB32)
p0 = QPainter(base_img)
p0.fillRect(base_img.rect(), QColor(0, 0, 0, 153))
p0.end()

dlg = pl.NewProjectDialog(host)
dlg.e_dir.setText(mat)
dlg._apply_dir(mat)
print("自动带出 → 项目名 %r / 设备名 %r"
      % (dlg.e_name.text(), dlg.e_dev.text()))


def shoot_dialog():
    eff = dlg.widget.graphicsEffect()
    if eff is not None:
        eff.setEnabled(False)
    card = dlg.widget.grab().toImage().convertToFormat(QImage.Format_ARGB32)
    if eff is not None:
        eff.setEnabled(True)
    p1 = QPainter(card)
    p1.setCompositionMode(QPainter.CompositionMode_DestinationOver)
    p1.fillRect(card.rect(), QColor(43, 43, 43))
    p1.end()

    base = base_img.copy()
    x = (base.width() - card.width()) // 2
    y = (base.height() - card.height()) // 2
    p2 = QPainter(base)
    p2.drawImage(x, y, card)
    p2.end()
    QPixmap.fromImage(base).save("v3.0.39_后缀清洗_弹框.png")
    QPixmap.fromImage(card).save("v3.0.39_后缀清洗_卡片.png")
    print("saved 弹框 | 卡片 %dx%d" % (card.width(), card.height()))

    y0 = dlg.e_dir.parent().mapTo(dlg.widget, QPoint(0, 0)).y() - 6
    y1 = dlg.e_dev.mapTo(dlg.widget, QPoint(0, dlg.e_dev.height())).y() + 6
    subimg = QPixmap.fromImage(card).copy(0, y0, card.width(), y1 - y0)
    subimg = subimg.scaled(subimg.width() * 2, subimg.height() * 2,
                           Qt.KeepAspectRatio, Qt.SmoothTransformation)
    subimg.save("v3.0.39_后缀清洗_三行特写.png")
    print("saved 三行特写 %dx%d" % (subimg.width(), subimg.height()))

    QTimer.singleShot(200, lambda: (dlg.reject(), app.quit()))


QTimer.singleShot(600, shoot_dialog)
dlg.exec()
for _ in range(3):
    app.processEvents()
shutil.rmtree(tmp, ignore_errors=True)
print("done")
os._exit(0)
