# -*- coding: utf-8 -*-
"""文件输入输出分类的节点规格（阶段三：2 个真节点）。

为什么单独一个文件
------------------
README 的目录结构要求「每个分类一个目录、每个节点一个文件」。阶段三先落
规格（静态外观），把两个节点写在这里；阶段五做节点链时，这两个规格会各自
迁到 `nodes/io/load_image.py` / `nodes/io/export_image.py`，届时本文件退化成
一个只做汇总的 `__init__`（对外接口不变，调用方无感）。

端口设计说明
------------
「加载 FITS」输出**单通道**路径：FITS 在数据层面是路径字符串，不带通道语义；
真正的通道数要等执行时读 header 才知道。因此输出端口用 GENERIC（灰），
避免误标成彩色（蓝）让用户以为一定是 RGB。

「保存图像」输入用 GENERIC 同理——它能存单通道也能存彩色。
标签写「图像」是给用户看的，类型是给程序看的，两者不必一致。
"""

from ..graphics.port_item import COLOR_FITS, GENERIC, MONO_FITS
from ..widgets.param_widgets import ParamSpec
from .base_node import CAT_IO, NodeSpec

SPECS_IO = [
    NodeSpec(
        node_type="io/load_image",
        title="加载 FITS",
        category=CAT_IO,
        inputs=[
            ("文件路径", GENERIC, False, True),
        ],
        outputs=[
            ("图像", GENERIC),
        ],
        params=[
            ParamSpec("帧序号", "int", default=0, minimum=0, maximum=9999),
            ParamSpec("自动拉伸", "check", default=True),
            ParamSpec("拉伸强度", "slider", default=0.5,
                      minimum=0.0, maximum=1.0, decimals=2),
        ],
        description="从磁盘读取一帧 FITS 图像，输出其文件路径供下游节点使用",
    ),
    NodeSpec(
        node_type="io/export_image",
        title="保存图像",
        category=CAT_IO,
        inputs=[
            ("图像", GENERIC, False, True),
        ],
        outputs=[
            ("保存路径", GENERIC),
        ],
        params=[
            ParamSpec("格式", "combo", default="PNG", choices=["PNG", "TIFF", "JPG"]),
            ParamSpec("品质", "slider", default=0.9,
                      minimum=0.1, maximum=1.0, decimals=2),
            ParamSpec("覆盖已有", "check", default=False),
        ],
        description="把上游图像写成图片文件（PNG / TIFF / JPG）",
    ),
]
