"""详情页截图探针（只读，不修改任何逻辑）。

用法：
    python _shot_detail.py [宽 高] [输出png]

离屏构建详情页并整页截图，用于肉眼核对排版（与 _probe_layout.py 配套：
探针出数字，这个出画面）。
"""
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))  # noqa: E402
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PySide6.QtWidgets import QApplication  # noqa: E402

import project_lib_qt as pl  # noqa: E402
import project_model as pm   # noqa: E402


def main():
    w = int(sys.argv[1]) if len(sys.argv) > 1 else 1522
    h = int(sys.argv[2]) if len(sys.argv) > 2 else 900
    out = sys.argv[3] if len(sys.argv) > 3 else "_shot_detail.png"
    app = QApplication([])
    page = pl.ProjectDetailView(None)
    proj = pm.default_project("截图")
    proj["name"] = "IC 1805 心脏星云"
    proj["gear"]["telescope"] = "WO Seestar S50 Pro"
    page.load_project(proj)
    page.resize(w, h)
    page.show()
    for _ in range(6):
        app.processEvents()
    pix = page.grab()
    pix.save(out)
    print("saved", out, pix.width(), pix.height())


if __name__ == "__main__":
    sys.exit(main())
