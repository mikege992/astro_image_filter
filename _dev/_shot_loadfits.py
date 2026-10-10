# -*- coding: utf-8 -*-
"""出「加载 FITS」节点的预览外观图（竖版 / 横版素材各一张）。

    _shots/_canvas_loadfits_vert.png   竖版素材（马赛克堆栈 2160×3840）
    _shots/_canvas_loadfits_horz.png   横版素材（原始 Light 帧）

跑法::

    C:/Users/Administrator/AppData/Local/Python/bin/python.exe -u _dev/_shot_loadfits.py

⚠️ 必须用**真机解释器**（离屏平台没有字体，渲染出来全是方块）；
**不要** `view.show()`（本机无显示环境会卡住）；内嵌控件要转几圈事件循环
才会排版。读 FITS 要一两秒，属于正常。
"""
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from PySide6.QtCore import QRectF
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtWidgets import QApplication, QWidget

app = QApplication.instance() or QApplication([])

from canvas_module.graphics.node_item import NodeItem                    # noqa: E402
from canvas_module.nodes.io.load_fits import LoadFitsNode as LF          # noqa: E402
from canvas_module.ui.canvas_scene import CanvasScene                    # noqa: E402

SHOTS = os.path.join(_ROOT, "_shots")
os.makedirs(SHOTS, exist_ok=True)
BG = QColor("#1e1e1e")

VERT = ("J:/蝴蝶星云 马赛克/V2011 Cygni_sub/"
        "STACK_418frames_20261005_203509.fits")
HORZ = ("J:/蝴蝶星云 马赛克/V2011 Cygni_sub/KIT V2011 Cygni_sub/"
        "Light_V2011 Cygni_60.0s_LP_20260930-230133.fit")


def build(src, pos=(20.0, 20.0)):
    sc = CanvasScene()
    n = NodeItem(LF.title, node_type=LF.node_type,
                 inputs=list(LF.inputs), outputs=list(LF.outputs),
                 params=list(LF.spec().params), params_tight=LF.params_tight)
    sc.addItem(n)
    n.setPos(*pos)
    n.set_param("导入素材", src)
    for _ in range(10):
        app.processEvents()
    return sc, n


def dump(n, tag):
    panel = n._param_panel
    row = panel._handles["导入素材"]["preview_row"]
    prev = row.findChild(QWidget, "paramFilePrev")
    br = n.boundingRect()
    print("[%s] 节点 %.0f x %.0f | 预览行高 %d | 预览格 %d x %d"
          % (tag, br.width(), br.height(), row.height(),
             prev.width(), prev.height()))


def shot(sc, rect, name):
    pix = QPixmap(int(rect.width()), int(rect.height()))
    pix.fill(BG)
    p = QPainter(pix)
    sc.render(p, pix.rect(), rect)
    p.end()
    path = os.path.join(SHOTS, name)
    pix.save(path)
    print("saved:", path, pix.width(), "x", pix.height())


sc1, n1 = build(VERT)
dump(n1, "竖版素材")
shot(sc1, QRectF(0, 0, 300, 290), "_canvas_loadfits_vert.png")

sc2, n2 = build(HORZ)
dump(n2, "横版素材")
shot(sc2, QRectF(0, 0, 300, 290), "_canvas_loadfits_horz.png")

sys.stdout.flush()
os._exit(0)
