# -*- coding: utf-8 -*-
"""stack_page_qt.worker —— 堆栈后台线程（_StackWorker）。

（自原单文件 `stack_page_qt.py` 拆分而来；对外接口由包 `__init__` 再导出。）
"""
import traceback

from PySide6.QtCore import QThread, Signal

from ._optional import ast


class _StackWorker(QThread):
    sig_log = Signal(str)
    sig_step = Signal(str, int, int, str)
    sig_done = Signal(object)
    sig_error = Signal(str, str)

    def __init__(self, files, params, seg_all, stop_fn, parent=None):
        super().__init__(parent)
        self._files = files
        self._params = params
        self._seg_all = seg_all
        self._stop_fn = stop_fn

    def run(self):
        try:
            if self._seg_all:
                results = ast.run_stack_all_segments(
                    self._files, self._params, on_step=self.sig_step.emit,
                    stop_flag=self._stop_fn, log=self.sig_log.emit)
            else:
                results = [ast.run_stack(
                    self._files, self._params, on_step=self.sig_step.emit,
                    stop_flag=self._stop_fn, log=self.sig_log.emit)]
        except Exception as exc:
            self.sig_error.emit("%s: %s" % (type(exc).__name__, exc),
                                traceback.format_exc())
            return
        self.sig_done.emit(results)
