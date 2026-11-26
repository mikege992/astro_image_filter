# -*- coding: utf-8 -*-
"""settings_cards —— 「全局设置」页的卡片集合（v3.1.133 自 `settings_page_qt.py` 拆出）。

拆分后各卡片按主题分文件，`settings_page_qt.GlobalSettingsPage` 只负责组装：

  · `_common.py`   颜色常量 + 配置键（四张卡共用）
  · `screen.py`    ScreenSection / ScreenJudgeCard / ScreenPresetCard（互相引用，同文件）
  · `param.py`     IsolatedSizeCard / AlignCard / PerfCard
  · `datadir.py`   DataDirCard
  · `skymap.py`    SkymapCard（星图贴图外观，v3.1.185）

对外的取用方式不变：`import settings_page_qt as sp; sp.AlignCard` 照旧可用
（`settings_page_qt` 会把这里全部名字再导出）。
"""
from ._common import _DIM, _ERR, _HINT, UI_KEY_COLLAPSED      # noqa: F401
from .screen import (ScreenSection, ScreenJudgeCard,          # noqa: F401
                     ScreenPresetCard, _ClickRow)
from .param import (IsolatedSizeCard, AlignCard, PerfCard)    # noqa: F401
from .datadir import DataDirCard                              # noqa: F401
from .skymap import SkymapCard                                # noqa: F401
from .skymap_solve import SkymapSolveCard                     # noqa: F401

__all__ = ["_ClickRow", "ScreenSection", "ScreenJudgeCard", "ScreenPresetCard",
           "IsolatedSizeCard", "AlignCard", "PerfCard", "DataDirCard", "SkymapCard",
           "SkymapSolveCard", "_HINT", "_ERR", "_DIM", "UI_KEY_COLLAPSED"]
