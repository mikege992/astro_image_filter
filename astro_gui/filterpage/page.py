# -*- coding: utf-8 -*-
"""astro_gui.filterpage.page —— 筛选识别页骨架与组装。

`_FilterPageBase` 承载三样东西：
  ① 页面状态初值与 `__init__`（末尾触发 `_build()`）；
  ② 主题相关刷新（`refresh_theme_colors`）与参数卡容器工厂（`_card`）；
  ③ 轻提示转发（`_win` / `_ask` / `_warn` / `_err` / `_info`，实现已收进 qt_ui_kit）。

`FilterPageQt` 由六个职责 mixin + 本基类组装而成，方法集合与拆分前一致；
各 mixin 的职责见其所在模块的 docstring。

（自 `astro_gui/filterpage.py` 拆分而来；对外接口由包 `__init__` 统一再导出。）
"""
from PySide6.QtWidgets import QVBoxLayout, QWidget
from qfluentwidgets import CardWidget, StrongBodyLabel
from qt_ui_kit import (Lbl, accent_text_color, apply_splitter_style,
                       ask as ask_box, err as err_box, info as info_box,
                       warn as warn_box)

import ui_metrics as M

from .._optional import pm
from ..styles import PARAM_GROUPS
from .build import _BuildMixin
from .cfg import _ConfigMixin
from .level import _LevelMixin
from .run import _RunMixin
from .table import _TableMixin
from .viewer import _PreviewMixin


class _FilterPageBase(QWidget):
    """骨架基类：状态初值 / 主题刷新 / 参数卡容器 / 提示框转发。"""

    def __init__(self, app, parent=None):
        super().__init__(parent)
        self.app = app
        self.rows = []
        self.files = []
        self.running = False
        self.paused = False
        self.stop_requested = False
        self._workers = None
        self._reserved = 1
        self._t0 = None
        self._worker = None
        self._pv_worker = None
        self._runlog = None          # v3.0.70：本次筛选的运行流水（见 applog）
        self._preview_path = None
        self._preview_plain = None
        self._preview_marked = None
        self._preview_info = ""
        # v3.0.8：彩色预览（同一帧缓存黑白 / 彩色两份，切换不重读盘）
        self._preview_plain_c = None
        self._preview_marked_c = None
        self._preview_has_color = False
        self._color_mode = False     # False=黑白（默认，与历史行为一致）
        self._sort_col = None
        self._sort_rev = False
        self._test_limit = 0        # 自检用：>0 时只取前 N 个文件（正常使用恒为 0）
        self._param_groups = PARAM_GROUPS
        self.params_vars = {}
        self.judge_switches = {}
        self._group_rows = {}
        self._accent_labels = []    # v3.0.1：随主题取色的强调色标题
        # v3.0.77：识别页直接调用全局三档参数 —— 页面上的值 = 该档全局值 + 本页微调。
        self._screen_level = "balanced"   # 首次打开默认「适中」，之后记住上次选的
        self._screen_overlay = {}         # 只放「与该档全局值不同」的项（含 enable_*）
        self._row_by_key = {}             # 参数表键名 → (行控件, 标签)，画微调标记用
        self._specs = (dict((s[0], s) for s in pm.SCREEN_PARAM_SPECS)
                       if pm is not None else {})
        self._filling = False             # 回填期间置位：别让 textChanged 白刷标记
        self._build()

    # ---- 主题相关刷新（v3.0.1） ---- #
    def refresh_theme_colors(self):
        """主题切换后刷新页面内「随主题取色」的样式（强调色标题 / 分栏手柄 / 预览）。"""
        css = "color:%s;" % accent_text_color()
        for lb in getattr(self, "_accent_labels", []):
            try:
                lb.setStyleSheet(css)
            except Exception:
                pass
        apply_splitter_style(getattr(self, "_splitter", None))
        try:
            self.view.update()
        except Exception:
            pass

    def _card(self, parent, title):
        """参数卡容器：PAD_CARD 内边距 + ROW_GAP 行距。
        v3.0.29：行距取 ROW_GAP(4)，与行高 28 合起来节距 32 = 8×4；
        参数行数量最多（识别参数 30+ 行），节距对齐栅格的效果在这里最明显。
        """
        card = CardWidget()
        v = QVBoxLayout(card)
        v.setContentsMargins(*M.PAD_CARD)
        v.setSpacing(M.ROW_GAP)
        v.addWidget(Lbl(StrongBodyLabel, title))
        parent.addWidget(card)
        return v

    # ------------------------------------------------------------------ #
    # 提示框（v3.0.66：实现已收进 qt_ui_kit，这里只做转发，取父窗口统一走 _win）
    # ------------------------------------------------------------------ #
    def _win(self):
        try:
            return self.window()
        except Exception:
            return None

    def _ask(self, title, text):
        return ask_box(title, text, self._win())

    def _warn(self, title, text):
        warn_box(title, text, self._win())

    def _err(self, title, text):
        err_box(title, text, self._win())

    def _info(self, title, text):
        info_box(title, text, self._win())


class FilterPageQt(_BuildMixin, _LevelMixin, _RunMixin, _TableMixin,
                   _PreviewMixin, _ConfigMixin, _FilterPageBase):
    """① 筛选识别页（Qt / Fluent 版，v3.0.0）。"""
