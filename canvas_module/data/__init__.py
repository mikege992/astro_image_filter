# -*- coding: utf-8 -*-
"""画布模块 · 数据层。

本包内的文件职责边界：

    temp_manager.py        临时文件统一管理（阶段七：执行引擎落盘中间结果）
    thumbnail_cache.py     缩略图缓存：生成一次、落盘一份、之后直接读
    workflow_serializer.py 工作流模板存盘 / 读盘（json，v0.9.39 起启用）

约定
----
1. 本层不做界面，也不执行处理；只管"文件放哪、叫什么、怎么读回来"；
2. **所有落盘路径必须走主程序配置目录的同一套规则**
   （`ASTRO_FILTER_CONFIG_DIR` 环境变量优先）——见 `thumbnail_cache.config_dir()`
   的说明。自检必须用隔离目录，禁止污染真实用户配置；
3. 删文件一律走回收站或 `os.remove`（缓存文件属程序自产，可直接删）；
   **用户的原始素材绝不能在这里被删**。
"""

from . import temp_manager
from . import thumbnail_cache
from . import workflow_serializer

__all__ = ["thumbnail_cache", "temp_manager", "workflow_serializer"]
