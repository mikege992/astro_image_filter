# -*- coding: utf-8 -*-
"""出「保存图像」节点的外观图（真实平台渲染，带字）。

    _shots/_canvas_save_fits.png  格式=FITS（只有 FITS 位深，没有品质）
    _shots/_canvas_save_tiff.png  格式=TIFF（位深 + Astro-TIFF + TIFF 压缩）
    _shots/_canvas_save_jpg.png   格式=JPG（只有品质）
    _shots/_canvas_save_png.png   格式=PNG（只有 格式 / 文件名）

顺手打印每个状态下的节点宽高与"哪几行显示着"，用来自检显隐与高度。

跑法::

    C:/Users/Administrator/AppData/Local/Python/bin/python.exe -u _dev/_shot_saveimage.py

⚠️ 必须用**真机解释器**（离屏平台没有字体，渲染出来全是方块）；
**不要** `view.show()`（本机无显示环境会卡住）；内嵌控件要转几圈事件循环
才会排版，否则参数区是空的；`sc.render` 必须同时给 target 与 source。
"""
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from PySide6.QtCore import QRectF
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtWidgets import QApplication

app = QApplication.instance() or QApplication([])

from canvas_module.graphics.node_item import NodeItem                   # noqa: E402
from canvas_module.nodes.io.save_image import SaveImageNode as SI       # noqa: E402
from canvas_module.ui.canvas_scene import CanvasScene                   # noqa: E402

SHOTS = os.path.join(_ROOT, "_shots")
os.makedirs(SHOTS, exist_ok=True)
BG = QColor("#1e1e1e")


def settle(k=8):
    for _ in range(k):
        app.processEvents()


def make_node(sc, pos=(20.0, 20.0)):
    n = NodeItem(SI.title, node_type=SI.node_type,
                 inputs=list(SI.inputs), outputs=list(SI.outputs),
                 params=list(SI.spec().params), params_tight=SI.params_tight)
    sc.addItem(n)
    n.setPos(*pos)
    return n


def shot(sc, rect, name):
    pix = QPixmap(int(rect.width()), int(rect.height()))
    pix.fill(BG)
    p = QPainter(pix)
    sc.render(p, pix.rect(), rect)
    p.end()
    path = os.path.join(SHOTS, name)
    pix.save(path)
    print("saved:", path, pix.width(), "x", pix.height())


for fmt, fname in (("FITS", "_canvas_save_fits.png"),
                   ("TIFF", "_canvas_save_tiff.png"),
                   ("JPG", "_canvas_save_jpg.png"),
                   ("PNG", "_canvas_save_png.png")):
    sc = CanvasScene()
    n = make_node(sc)
    n.set_param("格式", fmt)
    settle()
    panel = n._param_panel
    vis = [s.name for s in SI.spec().params if panel.row_visible(s.name)]
    br = n.boundingRect()
    print("[%-4s] 节点 %.0f x %.0f  行: %s"
          % (fmt, br.width(), br.height(), "、".join(vis)))
    shot(sc, QRectF(0, 0, 300, 340), fname)

sys.stdout.flush()
os._exit(0)
