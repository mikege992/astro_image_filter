# -*- coding: utf-8 -*-
"""纵向预算实验（v3.0.29 一次性诊断工具）

详情页内容高度已经贴着视口（v3.0.27 记录：1600x940 溢出 20px）。
在把行距 / 控件高归整到 8pt 栅格之前，先实测几组候选值到底会溢出多少，
避免「改完才发现装不下」。

用法：  python _probe_budget.py
"""
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))  # noqa: E402
import io
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

from PySide6.QtWidgets import QApplication, QScrollArea  # noqa: E402

import project_lib_qt as pl  # noqa: E402
import project_model as pm   # noqa: E402

# (控件高, 行距) 候选；★ = 落在 8pt 栅格上
CANDS = [
    (30, 2, "现状 v3.0.27：30+2=32 节距（8pt 对齐，但行距 2 不在刻度）"),
    (30, 4, "保守：30 非 8px 刻度"),
    (28, 4, "紧凑档：28(半格)+4(半格)=32 节距，高度零增长"),
    (32, 4, "标准档：32(8x4)+4(半格)=36 节距，Fluent 标准控件高"),
    (32, 8, "标准档：32+8=40 节距，最教科书的 8pt"),
]

SIZES = [(1600, 940), (1838, 858), (1366, 768)]


def measure(app, ctrl_h, row_gap, w, h):
    pl.FORM_CTRL_H = ctrl_h
    pl.FORM_LABEL_H = ctrl_h
    pl.FORM_ROW_GAP = row_gap
    page = pl.ProjectDetailView(None)
    proj = pm.default_project("预算实验")
    proj["name"] = "什么脑星云"
    page.load_project(proj)
    page.resize(w, h)
    page.show()
    for _ in range(3):
        app.processEvents()
    sa = page.findChild(QScrollArea)
    inner = sa.widget()
    need = inner.sizeHint().height()
    vp = sa.viewport().height()
    vp_w = sa.viewport().width()
    hint_w = inner.sizeHint().width()
    page.hide()
    page.deleteLater()
    app.processEvents()
    return need, vp, vp_w, hint_w


def main():
    app = QApplication([])
    for w, h in SIZES:
        print("=" * 86)
        print("窗口 %dx%d" % (w, h))
        print("=" * 86)
        print("  %-14s %-9s %-9s %-9s %s" % ("控件高+行距", "内容高", "视口高", "溢出", "横向"))
        for ch, rg, note in CANDS:
            need, vp, vp_w, hint_w = measure(app, ch, rg, w, h)
            over = need - vp
            flag = "OK" if over <= 0 else ("轻滚" if over <= 60 else "滚动 %dpx" % over)
            hs = "OK" if hint_w <= vp_w else "横向溢出 %d" % (hint_w - vp_w)
            print("  %-14s %-9d %-9d %-9s %s   %s"
                  % ("%d + %d" % (ch, rg), need, vp, flag, hs, note))
        print()


if __name__ == "__main__":
    main()
