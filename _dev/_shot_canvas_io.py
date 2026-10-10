# -*- coding: utf-8 -*-
"""出阶段十一 ~ 十四的外观图（真实平台渲染，带字）。

    _shots/_canvas_io_v095.png        加载 FITS（贴标题 + 长名省略 + 预览居中
                                      + 右上角放大镜）+ 保存图像
    _shots/_canvas_io_v095_empty.png  未选素材的空节点（验证底部不留白）
    _shots/_canvas_io_v095_single.png 单帧超长文件名（验证不出框）
    _shots/_canvas_zoom_dialog.png    放大查看窗口

跑法::

    C:/Users/Administrator/AppData/Local/Python/bin/python.exe -u _dev/_shot_canvas_io.py

⚠️ 必须用**真机解释器**（离屏平台没有字体，渲染出来全是方块）；
**不要** `view.show()`（本机无显示环境会卡住）；内嵌控件要转几圈事件循环
才会排版（否则预览是空的）；`sc.render` 必须同时给 target 与 source。
"""

import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtWidgets import QApplication

app = QApplication.instance() or QApplication([])

from canvas_module.data import thumbnail_cache as tc                    # noqa: E402
from canvas_module.graphics.node_item import NodeItem                   # noqa: E402
from canvas_module.nodes.io import load_fits as LF                      # noqa: E402
from canvas_module.nodes.io import save_image as SI                     # noqa: E402
from canvas_module.ui.canvas_scene import CanvasScene                   # noqa: E402
from canvas_module.widgets.image_dialog import (ImageDialog,            # noqa: E402
                                                frame_caption)

SHOTS = os.path.join(_ROOT, "_shots")

# 底色与画布一致（截图里节点周围不该是纯黑）
BG = QColor("#1e1e1e")

# 刻意用**用户报的那种超长名**（含中文目录 + 55 字文件名）：截图要能证明
# "不出框、带省略号"，用短名字截图等于没验证。
LONG_NAME = ("J:/蝴蝶星云 马赛克/"
             "starless_STACK_g1_1060frames_20261007_002553_16bit.tif")
FRAMES = (LONG_NAME + "\n"
          "S:/night1/LP/Light_0002.fit\n"
          "S:/night2/LP/Light_0003.fit")


def _render_scene(scene, rect, path):
    """渲染场景的一块区域（**必须同时给 target 与 source**）。"""
    pix = QPixmap(int(rect.width()), int(rect.height()))
    pix.fill(BG)
    p = QPainter(pix)
    scene.render(p, pix.rect(), rect)
    p.end()
    pix.save(path)
    return pix


def _render_widget(widget, path):
    """渲染一个控件。"""
    pix = QPixmap(widget.size())
    pix.fill(Qt.black)
    p = QPainter(pix)
    widget.render(p, pix.rect().topLeft())
    p.end()
    pix.save(path)
    return pix


# ---------------- 1. 两个节点 ----------------
sc = CanvasScene()
n1 = NodeItem("加载 FITS", node_type="io/load_image",
              inputs=[], outputs=[("图像", "generic", True, False, False)],
              params=list(LF.LoadFitsNode.spec().params),
              params_tight=True)
n2 = NodeItem("保存图像", node_type="io/export_image",
              inputs=[("图像", "generic", False, True, False)],
              outputs=[("保存路径", "generic", True, False, False)],
              params=list(SI.SaveImageNode.spec().params))
sc.addItem(n1)
sc.addItem(n2)
n1.setPos(20, 20)
n2.setPos(300, 20)
n1.set_param("导入素材", FRAMES)
n2.set_param("格式", "FITS")
n2.set_param("前缀", "AK_")
for _ in range(4):
    app.processEvents()

src = QRectF(0, 0, 560, 300)
pix = _render_scene(sc, src, os.path.join(SHOTS, "_canvas_io_v095.png"))
print("saved:", os.path.join(SHOTS, "_canvas_io_v095.png"),
      pix.width(), "x", pix.height())

# ---------------- 1a. 空节点（未选素材，验证底部不留白）----------------
sc_e = CanvasScene()
ne = NodeItem("加载 FITS", node_type="io/load_image",
              inputs=[], outputs=[("图像", "generic", True, False, False)],
              params=list(LF.LoadFitsNode.spec().params),
              params_tight=True)
sc_e.addItem(ne)
ne.setPos(20, 20)
for _ in range(4):
    app.processEvents()
pix = _render_scene(sc_e, QRectF(0, 0, 280, 190),
                    os.path.join(SHOTS, "_canvas_io_v095_empty.png"))
print("saved:", os.path.join(SHOTS, "_canvas_io_v095_empty.png"),
      pix.width(), "x", pix.height())

# ---------------- 1b. 单帧 + 超长文件名（用户报的那一幕）----------------
sc_s = CanvasScene()
n3 = NodeItem("加载 FITS", node_type="io/load_image",
              inputs=[], outputs=[("图像", "generic", True, False, False)],
              params=list(LF.LoadFitsNode.spec().params),
              params_tight=True)
sc_s.addItem(n3)
n3.setPos(20, 20)
n3.set_param("导入素材", LONG_NAME)
for _ in range(4):
    app.processEvents()
pix = _render_scene(sc_s, QRectF(0, 0, 300, 290),
                    os.path.join(SHOTS, "_canvas_io_v095_single.png"))
print("saved:", os.path.join(SHOTS, "_canvas_io_v095_single.png"),
      pix.width(), "x", pix.height())

# ---------------- 2. 放大窗口 ----------------
big = tc.get_thumbnail("S:/night1/LP/Light_0001.fit", {}, size=(900, 700))
dlg = ImageDialog(big,
                  title="Light_0001.fit",
                  caption=frame_caption(1, 1049, "S:/night1/LP/Light_0001.fit"))
dlg.resize(760, 620)
for _ in range(3):
    app.processEvents()
out = QPixmap(dlg.size())
out.fill(Qt.black)
p = QPainter(out)
dlg.render(p, out.rect().topLeft())
p.end()
out.save(os.path.join(SHOTS, "_canvas_zoom_dialog.png"))
print("saved:", os.path.join(SHOTS, "_canvas_zoom_dialog.png"),
      out.width(), "x", out.height())
os._exit(0)
