# -*- coding: utf-8 -*-
"""文件输入输出分类的规格（**兼容层，阶段八起已由 nodes/io/ 取代**）。

本文件现在只剩一个作用：**保证旧的导入路径 `from .specs_io import SPECS_IO`
不会因为文件消失而报错**。

阶段八之前，这两个节点的规格是写死在这里的纯数据；阶段八把它们迁成了
真正的节点类（`nodes/io/load_fits.py` / `nodes/io/save_image.py`），
因为执行时需要节点自己生成 siril 命令，光有说明书不够用。

为什么留这个文件而不是直接删：
项目里可能还有别处（比如用户自己写的验证脚本、或将来某个还没改过来的
模块）在 import 它。留一层薄薄的转发，删掉真代码，两边都不得罪。
新代码**请直接用** `node_registry`，不要 import 本文件。
"""

from .io.load_fits import LoadFitsNode
from .io.save_image import SaveImageNode

# 与阶段三同名的出口，指向新的节点类产出的规格（顺序保持：先加载、后保存）
SPECS_IO = [LoadFitsNode.spec(), SaveImageNode.spec()]

__all__ = ["SPECS_IO"]
