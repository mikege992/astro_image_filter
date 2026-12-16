# -*- coding: utf-8 -*-
"""astro_gui.workers —— 批量识别后台线程（BatchWorker）。

（自原单文件 `astro_filter_gui_qt.py` 拆分而来；对外接口由包 `__init__` 再导出。）
"""
from i18n import t  # i18n
import sys
import traceback

import astro_image_filter as af
from PySide6.QtCore import QThread, Signal

from .config import _write_error_log


class BatchWorker(QThread):
    """识别工作线程：引擎 analyze_batch 在工作线程跑，行/进度经信号回主线程。"""

    sig_row = Signal(int, object, int)
    sig_done = Signal(int, int, int, int, bool, int)
    sig_error = Signal(str, str)

    def __init__(self, files, params, workers, reserved, stop_fn, pause_fn, parent=None):
        super().__init__(parent)
        self._files = files
        self._params = params
        self._workers = workers
        self._reserved = reserved
        self._stop_fn = stop_fn
        self._pause_fn = pause_fn

    def run(self):
        n_ok = n_bad = n_err = 0
        stopped = False
        used = 0
        total_so_far = 0

        def on_row(idx, row, total):
            self.sig_row.emit(int(idx), row, int(total or 0))

        try:
            _rows, n_ok, n_bad, n_err, stopped, used = af.analyze_batch(
                self._files, self._params, workers=self._workers, use_parallel=True,
                reserved_cores=self._reserved, on_row=on_row,
                should_stop=self._stop_fn, should_pause=self._pause_fn)
        except Exception as e:
            _write_error_log(t("批量分析失败"), sys.exc_info())
            self.sig_error.emit("%s: %s" % (type(e).__name__, e), traceback.format_exc())
            self.sig_done.emit(0, 0, 1, 0, True, 0)
            return
        self.sig_done.emit(n_ok, n_bad, n_err, total_so_far, bool(stopped), int(used or 0))
