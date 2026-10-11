# -*- coding: utf-8 -*-
"""astro_gui.filterpage —— 识别 / 筛选页子包（`FilterPageQt`）。

（自 `astro_gui/filterpage.py`（1526 行）拆分而来；`astro_gui` 包本身把各子模块
  的名字再导出，本文件同样把 `filterpage` 包内全部名字再导出，因此
  `astro_gui.filterpage.FilterPageQt` 与拆分前的取用方式保持一致。）

拆分后的文件与职责：
  · `page.py`   骨架：`__init__` / 主题刷新 / 参数卡容器 / 提示框转发 + 组装类
  · `build.py`  界面搭建：主布局 + 任务设置卡 / 识别参数卡 / 图例卡 + 判据折叠
  · `level.py`  预设档位与参数微调：档位联动 / 微调标记 / 覆盖项读写 / 还原
  · `run.py`    运行：输入选择 / 参数收集 / 开始暂停停止 / 行回填 / 统计
  · `table.py`  结果表格：填充 / 排序 / 改判定 / 删除 / 导出 CSV
  · `viewer.py` 预览：选中渲染 / 星点标记 / 彩色模式 / 缩放
  · `cfg.py`    配置：读 / 写 / 旧配置迁移

⚠️ 与其它包同样的语义变化：子模块里的名字在**各子模块内部**绑定。若要「替换
   类/函数」式打桩，必须打到使用它所在的子模块
   （如 `astro_gui.filterpage.table.send_to_trash`），写在包上不会回灌到子模块内
   已 `from ... import` 过去的那份绑定。
"""
from . import build, cfg, level, page, run, table, viewer  # noqa: F401

_SUBMODULES = (build, level, run, table, viewer, cfg, page)

__all__ = []
for _m in _SUBMODULES:
    for _k, _v in vars(_m).items():
        if _k.startswith("__") and _k.endswith("__"):
            continue
        globals()[_k] = _v
        if _k not in __all__:
            __all__.append(_k)
for _m in _SUBMODULES:
    globals().setdefault(_m.__name__.rsplit(".", 1)[-1], _m)
del _m, _k, _v
