# -*- coding: utf-8 -*-
"""project_model.jsonfile —— 小 JSON 文件读取的最小公共层。

项目里有十来个"小 JSON"（筛选缓存 / 手拼偏移 / 堆栈结果 / 分组运行记录 …），
读取口径本来就是一致的，但样板在 `cache.py`（3 处）与 `stackresult.py`（1 处）
各抄一遍：

    打开 → json.load → 顶层必须是 dict → 版本号必须对 → 否则一律当"没有"

v3.1.129 起统一到这里。**语义与原先逐行等价**：读不到、读坏、结构不符都返回
`{}`，绝不抛异常（`version` 字段本身是脏值时仍会抛 `ValueError`，与原先一致，
调用方一直没依赖这个分支）。
"""
import json
import os


def read_dict(path, version=None, need_key=None):
    """读一个小 JSON → dict；读不到 / 读坏 / 结构不符 → `{}`。

    path     : 文件路径。空串或文件不存在 → `{}`
    version  : 要求文件里的 `"version"` 等于它；`None` 表示不校版本
    need_key : 要求 `data[need_key]` 是 dict（缓存里的 `"frames"` / `"items"`）
    """
    if not path or not os.path.isfile(path):
        return {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    if version is not None and int(data.get("version") or 0) != version:
        return {}
    if need_key is not None and not isinstance(data.get(need_key), dict):
        return {}
    return data
