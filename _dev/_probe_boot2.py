# -*- coding: utf-8 -*-
"""真机启动耗时探针（第二层）：定位 showMaximized() 内部 6.8s 花在哪。

第一层探针（_probe_boot.py）实测出：
    进程→MainWindow() 构造完成  3466 ms
    showMaximized() 调用期间     6845 ms   ← 异常，正常应在 100ms 内
本脚本给窗口挂事件过滤器，把 Show / Resize / Paint / LayoutRequest 的时间戳
全部打出来，看看到底是哪个阶段卡住。

用法：
    QT_QPA_PLATFORM=windows <py> _probe_boot2.py
"""
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))  # noqa: E402
import os
import sys
import time

os.environ.setdefault("QT_QPA_PLATFORM", "windows")
_T0 = time.perf_counter()


def ms(t=None):
    return "%.0f" % ((time.perf_counter() - (t or _T0)) * 1000)


from PySide6.QtWidgets import QApplication          # noqa: E402
from PySide6.QtCore import Qt, QTimer, QObject, QEvent  # noqa: E402

app = QApplication(sys.argv)
import astro_filter_gui_qt as ag                    # noqa: E402

_t = time.perf_counter()
win = ag.MainWindow()
print("[b2] MainWindow() 完成       %s ms" % ms(), flush=True)

# 关心的事件类型：按发生顺序打时间戳
_WATCH = {
    QEvent.Show: "Show",
    QEvent.ShowToParent: "ShowToParent",
    QEvent.Resize: "Resize",
    QEvent.LayoutRequest: "LayoutRequest",
    QEvent.Paint: "Paint",
    QEvent.WindowStateChange: "WindowStateChange",
    QEvent.UpdateRequest: "UpdateRequest",
    QEvent.PolishRequest: "PolishRequest",
}


class _Watch(QObject):
    def __init__(self, target):
        super().__init__()
        self.target = target
        self.counts = {}
        self.first = {}
        target.installEventFilter(self)

    def eventFilter(self, obj, ev):
        if obj is self.target:
            name = _WATCH.get(ev.type())
            if name:
                self.counts[name] = self.counts.get(name, 0) + 1
                if name not in self.first:
                    self.first[name] = time.perf_counter()
                    print("[b2]   %-18s 首次 %s ms" % (name, ms()),
                          flush=True)
        return False


w = _Watch(win)

_t_show = time.perf_counter()
print("[b2] ---- 进入 showMaximized() ---- (t=%s)" % ms(), flush=True)
win.showMaximized()
print("[b2] ---- showMaximized() 返回 ---- (t=%s, 耗时 %s ms)"
      % (ms(), ms(_t_show)), flush=True)


def _report():
    print("[b2] -------- 事件统计 --------", flush=True)
    for k in sorted(w.counts, key=lambda x: w.first.get(x, 9e9)):
        print("[b2]   %-18s x%-4d 首次 %s ms"
              % (k, w.counts[k], ms(w.first[k])), flush=True)
    os._exit(0)


QTimer.singleShot(1500, _report)
app.exec()
