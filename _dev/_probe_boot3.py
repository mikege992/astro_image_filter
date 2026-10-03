# -*- coding: utf-8 -*-
"""真机启动耗时探针（第三层）：归因 showMaximized() 里那 5.9 秒属于哪个页面。

做法：把三个页面分别装进 1600x940 的 host 里单独 show，各测「构造」与
「show」两段耗时，谁慢谁就是瓶颈。

用法：
    QT_QPA_PLATFORM=windows <py> _probe_boot3.py
"""
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))  # noqa: E402
import os
import sys
import time

os.environ.setdefault("QT_QPA_PLATFORM", "windows")

from PySide6.QtWidgets import QApplication, QWidget, QVBoxLayout  # noqa: E402
from PySide6.QtCore import Qt, QTimer                             # noqa: E402

app = QApplication(sys.argv)

import project_lib_qt as pl                     # noqa: E402
import stack_page_qt as sq                      # noqa: E402
import astro_filter_gui_qt as ag                # noqa: E402


def measure(label, factory):
    """构造 + show 分别计时；show 用 processEvents 逼出同步布局/绘制。"""
    host = QWidget()
    host.setWindowTitle("probe " + label)
    lay = QVBoxLayout(host)
    lay.setContentsMargins(0, 0, 0, 0)

    t0 = time.perf_counter()
    w = factory()
    t1 = time.perf_counter()
    lay.addWidget(w)
    host.resize(1600, 940)
    t2 = time.perf_counter()
    host.show()
    t3 = time.perf_counter()
    # 逼出挂起的 polish / layout / paint（等价于事件循环第一圈干的活）
    for _ in range(3):
        app.processEvents()
    t4 = time.perf_counter()

    print("[b3] %-22s 构造 %5.0f ms | show %5.0f ms | processEvents %5.0f ms"
          % (label,
             (t1 - t0) * 1000, (t3 - t2) * 1000, (t4 - t3) * 1000),
          flush=True)
    host.close()
    host.deleteLater()
    app.processEvents()
    return w


print("[b3] —— 逐页面归因（1600x940） ——", flush=True)
p1 = measure("ProjectLibraryPage", lambda: pl.ProjectLibraryPage(None))
p2 = measure("FilterPageQt", lambda: ag.FilterPageQt(None))
p3 = measure("StackPageQt", lambda: sq.StackPageQt(None))

print("[b3] 项目数 =", len(getattr(p1, "projects", []) or []), flush=True)
os._exit(0)
