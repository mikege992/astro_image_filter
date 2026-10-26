# -*- coding: utf-8 -*-
"""settings_cards._common —— 设置页各卡片共用的颜色常量与配置键。

（v3.1.133 自 `settings_page_qt.py` 拆出。值一字未改，仅集中到这里，
  避免四张卡片文件各抄一遍。）
"""

# 与 project_lib_qt 的表单提示色保持一致（次级文字 / 校验错误）
_HINT = "#9a9a9a"
_ERR = "#ff7b72"
_DIM = "#6f6f6f"        # 比 _HINT 更淡：「这条判据三档都关着」这类「没在用」的说明

# 记住「哪些分区被用户收起了」的键（落 settings.json 的 ui 段）
UI_KEY_COLLAPSED = "judge_collapsed_sections"
