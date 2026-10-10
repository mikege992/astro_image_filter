# -*- coding: utf-8 -*-
"""出「星点解析」节点的外观图（真实平台渲染，带字）。

    _shots/_canvas_platesolve.png            展开态（未变）
    _shots/_canvas_platesolve_collapsed.png  收拢态（宽度自适应，缩到只剩标题）
    _shots/_canvas_platesolve_linked.png     收拢态对比：连了线的 vs 没连线的（端口显隐）
    _shots/_canvas_platesolve_leftzoom.png   收拢态左端放大特写

跑法::

    C:/Users/Administrator/AppData/Local/Python/bin/python.exe -u _dev/_shot_platesolve.py

⚠️ 必须用**真机解释器**（离屏平台没有字体，渲染出来全是方块，宽度自适应也会算错）；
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
from canvas_module.nodes.star.plate_solve import PlateSolveNode as PST  # noqa: E402
from canvas_module.ui.canvas_scene import CanvasScene                   # noqa: E402

SHOTS = os.path.join(_ROOT, "_shots")
os.makedirs(SHOTS, exist_ok=True)
BG = QColor("#1e1e1e")


def make_node(sc, pos=(20.0, 20.0)):
    n = NodeItem(PST.title, node_type=PST.node_type,
                 inputs=list(PST.inputs), outputs=list(PST.outputs),
                 params=list(PST.spec().params), params_tight=PST.params_tight)
    sc.addItem(n)
    n.setPos(*pos)
    return n


def settle(k=6):
    for _ in range(k):
        app.processEvents()


def shot(sc, rect, name, src=None):
    pix = QPixmap(int(rect.width()), int(rect.height()))
    pix.fill(BG)
    p = QPainter(pix)
    if src is None:
        sc.render(p, pix.rect(), rect)
    else:
        sc.render(p, pix.rect(), src)     # 给个小 source → 矢量放大，不糊
    p.end()
    path = os.path.join(SHOTS, name)
    pix.save(path)
    print("saved:", path, pix.width(), "x", pix.height())


def dump(n, tag):
    br = n.boundingRect()
    print("[%s] 节点宽 %.0f 高 %.0f（展开 NODE_W=220）"
          % (tag, br.width(), br.height()))
    for p in n.inputs + n.outputs:
        print("     端口 %-8s visible=%-5s 圆心x=%.1f"
              % (p.name, p.isVisible(), p.pos().x()))


# 1) 展开态 -------------------------------------------------------------
sc = CanvasScene()
n = make_node(sc)
n.set_param("中心坐标", "20:58:00 +44:20:00")
n.set_param("焦距", "162.7")
n.set_param("像素尺寸", "2.9")
settle()
dump(n, "展开态")
shot(sc, QRectF(0, 0, 300, 300), "_canvas_platesolve.png")

# 2) 收拢态（未连线）—— 宽度自适应、端口全隐 ---------------------------
sc2 = CanvasScene()
n2 = make_node(sc2)
n2.set_collapsed(True)
settle()
dump(n2, "收拢·未连线")
shot(sc2, QRectF(0, 0, 300, 80), "_canvas_platesolve_collapsed.png")

# 3) 收拢态对比：上游/下游都折叠，中间一根线 -----------------------------
#    上游：输出已连线 → 显示；输入未连线 → 隐藏
#    下游：输入已连线 → 显示；输出未连线 → 隐藏
#    孤立：都没连 → 全隐藏
sc3 = CanvasScene()
up = make_node(sc3, (20.0, 30.0))
down_linked = make_node(sc3, (20.0, 120.0))
down_free = make_node(sc3, (340.0, 30.0))
sc3.add_connection(up.outputs[0], down_linked.inputs[0])
for nd in (up, down_linked, down_free):
    nd.set_collapsed(True)
settle()
dump(up, "收拢·上游")
dump(down_linked, "收拢·下游已连线")
dump(down_free, "收拢·孤立未连线")
shot(sc3, QRectF(0, 0, 560, 195), "_canvas_platesolve_linked.png")

# 4) 收拢态左端放大特写 -------------------------------------------------
shot(sc2, QRectF(0, 0, 700, 500), "_canvas_platesolve_leftzoom.png",
     src=QRectF(8.0, 8.0, 70.0, 50.0))

sys.stdout.flush()
os._exit(0)
