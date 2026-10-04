# -*- coding: utf-8 -*-
"""裁剪与尺寸调整节点 —— 每个节点一个文件。

    basic_crop.py     基础裁剪
    auto_crop.py      自动边缘裁剪
    resize_align.py   尺寸调整与对齐

这里的三个节点都只用 siril 内置的 `crop` / `resample` 完成，不依赖外部插件。
"""
