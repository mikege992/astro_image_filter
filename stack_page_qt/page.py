# -*- coding: utf-8 -*-
"""stack_page_qt.page —— 主类 StackPageQt：组合各职责 mixin，保留构造与尺寸钩子。

（自原单文件 `stack_page_qt.py` 拆分而来；对外接口由包 `__init__` 再导出。）
"""
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QWidget

from .build import _BuildMixin
from .cfg import _CfgMixin
from .layout import _LeftWidthPolicy
from .run import _RunMixin
from .state import _StateMixin


class StackPageQt(_BuildMixin, _StateMixin, _RunMixin, _CfgMixin, QWidget):
    """② 对齐堆栈页（Qt / Fluent 版，v3.0.0）。"""

    def __init__(self, app, parent=None):
        super().__init__(parent)
        self.app = app
        self._running = False
        self._stop = False
        self._results = []
        self._worker = None
        self._runlog = None        # v3.0.70：本次堆栈的运行流水（见 applog）
        self._cover_hook = None    # v3.0.79：主窗口注入；成功后按输出目录刷新项目封面
        self._list_files = []
        self._pv_job = None
        self._stack_pil = None
        self._stack_src = None
        self._stack_src_note = ""
        self._preview_mode = "stack"
        self._pv_sliders = {}
        self._pv_val_lb = {}
        self._pv_jobs = {}
        self._test_frame_limit = 0     # 自检用：>0 时只取前 N 帧（正常使用恒为 0）
        # v3.1.21：分带（第三步）进度计时 —— 逐带写日志、进度行补「已用 / 预计剩余」
        self._stk_reset()
        # v3.1.22：上一次收帧剔掉的「已堆栈成品」（start() 在日志清空后统一播报）
        self._dropped_stacked = []
        # v3.0.7：上一次由①页自动同步进来的目录（用于判断能否覆盖「指定目录」）
        self._auto_src_dir = ""
        # v3.0.5：左栏宽度策略（登记标签与控件，按字体 + 左栏可用宽度推算宽度上限）
        self._width = _LeftWidthPolicy()
        self._build()
        # v3.1.225：Ctrl+Enter 开始对齐堆栈，只在堆栈页有焦点时触发。
        try:
            from PySide6.QtGui import QKeySequence, QShortcut
            _sc = QShortcut(QKeySequence("Ctrl+Return"), self)
            _sc.setContext(Qt.WidgetWithChildrenShortcut)
            _sc.activated.connect(self.start)
        except Exception:
            pass

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._apply_width_policy()

    def showEvent(self, e):
        super().showEvent(e)
        self._apply_width_policy()
        # v3.0.5：首次显示时左栏 / 分栏几何可能还没结算完，事件循环下一拍按真实
        # 宽度再复算一次（单次延时，不会递归触发）。
        QTimer.singleShot(0, self._apply_width_policy)
