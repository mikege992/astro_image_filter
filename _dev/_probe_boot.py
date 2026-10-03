# -*- coding: utf-8 -*-
"""真机启动耗时探针（v3.0.39）：分阶段计时，抓「首帧绘制完成」的真实时刻。

只做测量，不改产品代码。跑完 os._exit(0)（真机 GUI 进程不优雅退出会挂住）。
用它回答两个问题：
  1. 双击后到窗口内容画出来，到底花了几秒；
  2. 窗口 show 之后到首帧绘制之间有没有「空白期」（白屏窗口）。

用法：
    QT_QPA_PLATFORM=windows <py> _probe_boot.py
"""
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))  # noqa: E402
import os
import sys
import time

os.environ.setdefault("QT_QPA_PLATFORM", "windows")
_T0 = time.perf_counter()


def ms(t=None):
    """返回距进程起点（或给定时刻）的毫秒数。"""
    base = _T0 if t is None else t
    return "%.0f" % ((time.perf_counter() - base) * 1000)


print("[boot] t=0 进程起点", flush=True)

import numpy                                    # noqa: E402
import cv2                                      # noqa: E402
print("[boot] numpy+cv2      %s ms" % ms(), flush=True)

from PySide6.QtWidgets import QApplication      # noqa: E402
from PySide6.QtCore import Qt, QTimer, QObject, QEvent  # noqa: E402

app = QApplication(sys.argv)
print("[boot] QApplication   %s ms" % ms(), flush=True)

import astro_filter_gui_qt as ag                # noqa: E402
print("[boot] import gui     %s ms" % ms(), flush=True)

_t_win = time.perf_counter()
win = ag.MainWindow()
print("[boot] MainWindow()   %s ms（本段 %s ms）"
      % (ms(), ms(_t_win)), flush=True)


class _PaintWatch(QObject):
    """抓窗口第一次 Paint 事件 = 窗口内容真正画出来的时刻。"""

    def __init__(self, target):
        super().__init__()
        self.target = target
        self.first_paint = None
        self.n_paint = 0
        self.t_show = None
        target.installEventFilter(self)

    def eventFilter(self, obj, ev):
        if obj is self.target and ev.type() == QEvent.Paint:
            self.n_paint += 1
            if self.first_paint is None:
                self.first_paint = time.perf_counter()
                print("[boot] ★ 首帧绘制     %s ms（show 后 %s ms）"
                      % (ms(), ms(self.t_show)), flush=True)
        return False


watch = _PaintWatch(win)
_t_show = time.perf_counter()
watch.t_show = _t_show
win.showMaximized()
print("[boot] showMaximized  %s ms" % ms(), flush=True)


def _report():
    print("[boot] -------- 汇总 --------", flush=True)
    print("[boot] 进程→窗口 show   : %s ms" % ms(_t_show), flush=True)
    if watch.first_paint:
        gap = "%.0f" % ((watch.first_paint - watch.t_show) * 1000)
        print("[boot] 窗口 show→首帧   : %s ms  ← 这段就是白屏时长" % gap,
              flush=True)
        print("[boot] 进程→首帧总耗时  : %s ms" % ms(watch.first_paint),
              flush=True)
    print("[boot] Paint 事件累计   : %d 次" % watch.n_paint, flush=True)
    os._exit(0)


QTimer.singleShot(2500, _report)
app.exec()
