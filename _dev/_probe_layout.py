"""v3.0.27 排版体检探针（只读，不修改任何逻辑）。

用法：
    python _probe_layout.py [宽 高]
离屏构建详情页，逐卡打印栅格内每个控件的真实几何（x / 宽 / 高），用于核对
「标签右缘对齐 / 控件左缘对齐 / 控件右缘对齐 / 按钮不被拉伸」四项。
"""
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))  # noqa: E402
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PySide6.QtWidgets import (QApplication, QWidget, QLabel, QLineEdit,  # noqa: E402
                               QComboBox, QAbstractSpinBox, QScrollArea)
from qfluentwidgets import (CardWidget, SwitchButton, PushButton,  # noqa: E402
                            ToolButton, StrongBodyLabel)

import project_lib_qt as pl  # noqa: E402
import project_model as pm   # noqa: E402


def kind(x):
    if isinstance(x, SwitchButton):
        return "SW"
    if isinstance(x, StrongBodyLabel):
        return "TITLE"
    if isinstance(x, QLabel):
        return "LBL"
    if isinstance(x, QLineEdit):
        return "EDIT"
    if isinstance(x, QComboBox):
        return "COMBO"
    if isinstance(x, QAbstractSpinBox):
        return "SPIN"
    if isinstance(x, PushButton):
        return "BTN"
    if isinstance(x, ToolButton):
        return "IBTN"
    return type(x).__name__


def main():
    w = int(sys.argv[1]) if len(sys.argv) > 1 else 1600
    h = int(sys.argv[2]) if len(sys.argv) > 2 else 940
    app = QApplication([])
    page = pl.ProjectDetailView(None)
    proj = pm.default_project("排版体检")
    proj["name"] = "什么脑星云"
    page.load_project(proj)
    page.resize(w, h)
    page.show()
    for _ in range(3):
        app.processEvents()

    sa = page.findChild(QScrollArea)
    inner = sa.widget()
    print("window %dx%d | viewport %dx%d | content %dx%d (hint %d)"
          % (w, h, sa.viewport().width(), sa.viewport().height(),
             inner.width(), inner.height(), inner.sizeHint().height()))
    print("v-scroll needed:", inner.sizeHint().height() > sa.viewport().height(),
          "| h-scroll needed:", inner.sizeHint().width() > sa.viewport().width())
    print()

    for card in inner.findChildren(CardWidget):
        cg = card.geometry()
        title = ""
        for lb in card.findChildren(StrongBodyLabel):
            title = lb.text()
            break
        print("### %-4s card %dx%d @(%d,%d)  内容宽 %d"
              % (title or "?", cg.width(), cg.height(), cg.x(), cg.y(),
                 cg.width() - 24))
        kids = [c for c in card.children() if isinstance(c, QWidget) and c.isVisible()
                and not isinstance(c, (StrongBodyLabel,))]
        kids.sort(key=lambda c: (c.y(), c.x()))
        last_y = None
        labels, fields = [], []
        rows = []
        for c in kids:
            g = c.geometry()
            if last_y is None or abs(g.y() - last_y) > 4:
                rows.append([])
                last_y = g.y()
            rows[-1].append(c)
        for r in rows:
            parts = []
            for c in sorted(r, key=lambda c: c.x()):
                g = c.geometry()
                parts.append("%s@%d w%d h%d" % (kind(c), g.x(), g.width(), g.height()))
                (labels if kind(c) == "LBL" else fields).append(c)
            print("    y=%-4d %s" % (r[0].y(), "  ".join(parts)))
        # 对齐体检
        if labels:
            rights = sorted({lb.x() + lb.width() for lb in labels if lb.text()})
            print("    标签右缘集合: %s" % rights)
        rights = sorted({c.x() + c.width() for c in fields
                         if kind(c) in ("EDIT", "COMBO", "SPIN", "BTN", "IBTN")})
        lefts = sorted({c.x() for c in fields
                        if kind(c) in ("EDIT", "COMBO", "SPIN")})
        print("    控件左缘集合: %s | 右缘集合: %s" % (lefts, rights))
        print()

    print("== 按钮尺寸核对（不应被拉伸）==")
    for attr in ("btnSaveProject", "btnRunProject"):
        b = page.findChild(QWidget, attr)
        if b is not None:
            print("  %-16s %dx%d" % (attr, b.width(), b.height()))
    for c in inner.findChildren(PushButton):
        print("  PBtn %-8r %dx%d" % (c.text(), c.width(), c.height()))


if __name__ == "__main__":
    sys.exit(main())
