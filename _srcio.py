# -*- coding: utf-8 -*-
"""护栏专用：读取「某个模块的源码文本」——同时兼容**单文件**与**拆分后的包**。

背景：`_selftest_*` 里有若干「该删的确实删了」的反向断言，需要直接拿到源码文本
（不是 import 后取属性）。巨石模块拆分成包之后，同一个模块对应多个文件，
这里统一处理两种形态，避免每个护栏各写一份。

用法（护栏脚本内）::

    import _srcio
    text = _srcio.read_source("project_lib_qt")      # 单文件或包都能读
    for path in _srcio.source_files("project_lib_qt"): ...

约定：`name` 可以是「模块名（不带 .py）」「目录名」或「具体文件名」。
"""
import os

_HERE = os.path.dirname(os.path.abspath(__file__))


def source_files(name):
    """→ 该模块对应的源文件绝对路径列表。

    包 = 目录内全部 .py，**含子包**（`__pycache__` 跳过）；顺序为
    「顶层文件按名排序 → 各子包依次递归」，等价于拆分前的那一个单文件。
    """
    p = os.path.join(_HERE, name)
    if os.path.isdir(p):
        files = []
        for root, dirs, names in os.walk(p):
            dirs[:] = sorted(d for d in dirs if d != "__pycache__")
            files.extend(os.path.join(root, f)
                         for f in sorted(names) if f.endswith(".py"))
        if files:
            return files
    for cand in (p, p + ".py"):
        if os.path.isfile(cand):
            return [cand]
    raise FileNotFoundError("找不到模块源码：%s" % p)


def read_source(name, encoding="utf-8"):
    """→ 源码文本。包时按 `source_files` 的顺序拼接。"""
    chunks = []
    for f in source_files(name):
        with open(f, "r", encoding=encoding, errors="replace") as fh:
            chunks.append(fh.read())
    return "\n".join(chunks)
