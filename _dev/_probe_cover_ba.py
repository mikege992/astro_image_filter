# -*- coding: utf-8 -*-
"""封面「改前 / 改后」对比：用**真实项目库**渲染封面流，深色主题（实机外观）。

改前 = 直接把 KeepAspectRatioByExpanding 的结果整张贴进 3:4 的框（旧行为，靠
       monkeypatch 把 _fill_crop 换回旧实现复现）
改后 = _fill_crop（保持原比例 + 居中裁切填满）

用法：
    QT_QPA_PLATFORM=offscreen python _probe_cover_ba.py [宽] [高] [居中项目名]
"""
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))  # noqa: E402
import json
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PySide6.QtCore import Qt                                          # noqa: E402
from PySide6.QtGui import QColor, QPalette                             # noqa: E402
from PySide6.QtTest import QTest                                       # noqa: E402
from PySide6.QtWidgets import QApplication                             # noqa: E402
from qfluentwidgets import Theme, setTheme                             # noqa: E402

W = int(sys.argv[1]) if len(sys.argv) > 1 else 1200
H = int(sys.argv[2]) if len(sys.argv) > 2 else 640
FOCUS = sys.argv[3] if len(sys.argv) > 3 else "C33"

app = QApplication([])
setTheme(Theme.DARK)
pal = QPalette()
base = QColor(32, 32, 32)
col = QColor(240, 240, 240)
for role, c in ((QPalette.Window, base), (QPalette.WindowText, col),
                (QPalette.Base, base), (QPalette.AlternateBase, base),
                (QPalette.Text, col), (QPalette.Button, QColor(45, 45, 45)),
                (QPalette.ButtonText, col), (QPalette.ToolTipBase, base),
                (QPalette.ToolTipText, col)):
    pal.setColor(role, c)
app.setPalette(pal)

import project_lib_qt as pl   # noqa: E402
import project_model as pm    # noqa: E402

lib = json.load(open(pm.library_path(), encoding="utf-8"))
projs = lib.get("projects", lib if isinstance(lib, list) else [])
projs = pm.sort_projects(projs, "modified")
print("项目 %d 个：%s" % (len(projs), " / ".join(p.get("name") or "?" for p in projs)))

_fill_crop_new = pl._fill_crop


def _fill_crop_old(pix, w, h):
    """v3.0.33 及以前的真实行为：只放大、不裁切。"""
    if pix is None or pix.isNull():
        return pix
    return pix.scaled(int(w), int(h), Qt.KeepAspectRatioByExpanding,
                      Qt.SmoothTransformation)


def render(tag, out):
    pl._COVER_CACHE.clear()               # 否则第二次会命中第一次的封面
    view = pl.CoverFlowView()
    view.resize(W, H)
    view.set_projects(projs)
    idx = 0
    for i, p in enumerate(projs):
        if FOCUS and FOCUS in (p.get("name") or ""):
            idx = i
            break
    view._offset = float(idx)
    view._target = float(idx)
    view.show()
    for _ in range(8):
        app.processEvents()
    QTest.qWait(260)                      # 翻页动画 340ms，等它彻底停下
    for _ in range(8):
        app.processEvents()
    view.grab().save(out)
    print("  %-4s 居中项目 = %s   写出 %s" % (tag, projs[idx].get("name"), out))
    return projs[idx]


pl._fill_crop = _fill_crop_old
render("旧", "_shot_cover_old.png")
pl._fill_crop = _fill_crop_new
render("新", "_shot_cover_new.png")
