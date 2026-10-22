# -*- coding: utf-8 -*-
"""project_lib_qt.detail —— 项目详情页子包（`ProjectDetailView`）。

（自 `project_lib_qt/detail.py`（1864 行）拆分而来；`project_lib_qt` 包本身把各
  子模块的名字再导出，本文件同样把 `detail` 包内全部名字再导出，因此
  `project_lib_qt.detail.ProjectDetailView` 与拆分前的取用方式保持一致。）

拆分后的文件与职责：
  · `page.py`     骨架：信号 / STATUS / `__init__` / 通用动作 / 表单小工具 + 组装类
  · `build.py`    界面搭建：页头 / 正文 / 底栏 + 处理卡、输出卡、帧组卡
  · `scan.py`     目录扫描、三级分组、按天区拆分
  · `tree.py`     帧组树：填充、右键菜单、交互
  · `loadsave.py` 载入 / 收集 / 保存 / 脏标记 / 离开确认
  · `summary.py`  帧组卡尾部的项目信息摘要 + 「详细」窗口（v3.1.77）

⚠️ 与其它包同样的语义变化：子模块里的名字在**各子模块内部**绑定。若要「替换
   类/函数」式打桩，必须打到使用它所在的子模块（如 `pl.detail.tree.pm`），
   写在包上不会回灌到子模块内已 `from ... import` 过去的那份绑定。
"""
from . import build, loadsave, page, scan, summary, tree  # noqa: F401

_SUBMODULES = (build, scan, tree, loadsave, page, summary)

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
