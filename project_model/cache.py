# -*- coding: utf-8 -*-
"""project_model.cache —— 扫描结果缓存（按素材目录签名复用）。

（自原单文件 `project_model.py` 拆分而来；对外接口由包 `__init__` 统一再导出。）
"""
import json
import os
import time

from .paths import process_dir_of
from .stackresult import _frame_key

SCREEN_CACHE_NAME = "screen_cache.json"
SCREEN_CACHE_VERSION = 1


def screen_cache_path(proj):
    """筛选缓存路径 = {过程文件目录}/screen_cache.json（v3.0.81 前在输出目录）。

    无过程目录返回 ""（与 `stack_result_path` 同一口径）。
    """
    d = process_dir_of(proj)
    return os.path.join(d, SCREEN_CACHE_NAME) if d else ""


def _stat_sig(path):
    """帧文件的「指纹」：(字节数, 修改时间)。取不到返回 None（该帧不缓存）。"""
    try:
        st = os.stat(str(path))
        return [int(st.st_size), int(st.st_mtime_ns)]
    except OSError:
        return None


def load_screen_cache(proj):
    """读筛选缓存 → dict；无 / 损坏 / 版本不符一律返回 {}（当作没缓存）。

    结构：
        {"version": 1, "params_key": "<筛选参数字符串>",
         "frames": {路径键: {"size":…, "mtime":…, "row": {筛选结论}}}}
    **参数指纹不一致时直接返回空**——筛选阈值变了，旧结论一个都不能信。
    """
    path = screen_cache_path(proj)
    if not path or not os.path.isfile(path):
        return {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    if int(data.get("version") or 0) != SCREEN_CACHE_VERSION:
        return {}
    if not isinstance(data.get("frames"), dict):
        return {}
    return data


def save_screen_cache(proj, params_key, rows, path_of=None):
    """把本次筛选结论落盘（先写 .tmp 再 os.replace，跟堆栈结果同一套做法）。

    rows  ：analyze_batch 的返回行（含 path 与各项结论）。
    path_of：可选，把路径转成缓存键的函数（默认 _frame_key）。
    返回写入路径；无输出目录 / 写失败返回 ""。
    """
    path = screen_cache_path(proj)
    if not path:
        return ""
    key_of = path_of or _frame_key
    frames = {}
    for r in (rows or []):
        if not isinstance(r, dict):
            continue
        p = r.get("path")
        if not p:
            continue
        sig = _stat_sig(p)
        if sig is None:
            continue
        frames[key_of(p)] = {"size": sig[0], "mtime": sig[1], "row": r}
    data = {"version": SCREEN_CACHE_VERSION,
            "params_key": str(params_key or ""),
            "saved": time.strftime("%Y-%m-%d %H:%M:%S"),
            "frames": frames}
    try:
        d = os.path.dirname(path)
        if d:
            os.makedirs(d, exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        os.replace(tmp, path)
    except (OSError, TypeError, ValueError):
        return ""
    return path
