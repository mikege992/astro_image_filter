# -*- coding: utf-8 -*-
"""节点注册表 —— 全局唯一的"有哪些节点"的账本。

职责（只做一件事）
------------------
登记全部 `NodeSpec`，并提供「按分类取 / 按名字搜 / 按类型查」三个出口。
工具箱面板和画布场景都从这里取规格，**任何地方都不许硬编码节点清单**。

为什么要有它
------------
节点会越来越多（README 的目录结构里规划了 9 个分类）。如果工具箱、场景、
存盘、执行各写一份节点表，加一个节点就要改四处、且必然漏掉一处。
集中成一张表之后，加节点 = 在 `_build()` 里加一行。

本阶段（阶段三）只登记 2 个真节点（加载 FITS / 保存图像），其余分类
以 `placeholder=True` 占位——树的外形完整，但拖不动，避免用户拖出一个
空壳节点后一脸困惑。后续阶段把 placeholder 逐条换成真规格即可。

零 Qt 依赖：本模块可在无 QApplication 环境下导入（验证脚本依赖这点）。
"""

from .base_node import (CAT_BG, CAT_CHANNEL, CAT_CROP, CAT_ENHANCE,
                        CAT_GRAXPERT, CAT_IO, CAT_STAR, CAT_STRETCH,
                        CATEGORIES, NodeSpec)
from .specs_io import SPECS_IO

# --------------------------------------------------------------------------- #
# 占位分类：树里要显示，但不给真节点
# --------------------------------------------------------------------------- #
# 每条写 (分类, 该类下预计的节点名列表)。名字只是"预告"，让用户知道这个
# 分类将来干什么的；因为 placeholder=True，工具箱里会标灰且不可拖。
_PLACEHOLDER_PLAN = [
    (CAT_CROP, ["裁剪画布", "缩放到指定尺寸", "旋转 / 翻转"]),
    (CAT_BG, ["背景提取", "背景扣除", "平场校正"]),
    (CAT_CHANNEL, ["分离通道", "通道合成", "抽亮度"]),
    (CAT_STRETCH, ["自动拉伸", "直方图拉伸", "曲线调整"]),
    (CAT_STAR, ["星点检测", "星点去除", "星点回贴"]),
    (CAT_ENHANCE, ["去噪", "锐化", "饱和度"]),
    (CAT_GRAXPERT, ["背景提取（GraXpert）", "去噪（GraXpert）"]),
]


def _build():
    """组装全部规格（真节点 + 占位）。返回 (全部规格列表, 真节点数)。"""
    specs = list(SPECS_IO)
    for cat, names in _PLACEHOLDER_PLAN:
        for nm in names:
            specs.append(NodeSpec(
                node_type="placeholder/%s" % nm,
                title=nm, category=cat, placeholder=True,
                description="%s（该节点将在后续阶段实现）" % cat))
    real = len([s for s in specs if not s.placeholder])
    return specs, real


_ALL_SPECS, _REAL_COUNT = _build()

# 按 node_type 建索引（唯一性在 _check_unique 里保证）
_BY_TYPE = {}
for _s in _ALL_SPECS:
    _BY_TYPE[_s.node_type] = _s


def _check_unique():
    """同一 node_type 不许登记两次——重复会让存盘/执行取到不确定的那个。"""
    seen = {}
    for s in _ALL_SPECS:
        if s.node_type in seen:
            raise ValueError("node_type 重复登记：%s" % s.node_type)
        seen[s.node_type] = s


_check_unique()


# --------------------------------------------------------------------------- #
# 对外出口
# --------------------------------------------------------------------------- #
def all_specs(include_placeholder=True):
    """全部规格（默认含占位）。返回列表副本，调用方改动不影响注册表。"""
    if include_placeholder:
        return list(_ALL_SPECS)
    return [s for s in _ALL_SPECS if not s.placeholder]


def real_specs():
    """只取可真正使用的节点（不含占位）。"""
    return all_specs(include_placeholder=False)


def spec_for(node_type):
    """按 node_type 取规格；不存在返回 None（不抛异常）。"""
    return _BY_TYPE.get(node_type)


def categories(include_placeholder=True):
    """按显示顺序返回分类 → 规格列表。

    只含**有内容**的分类；空分类不出现在树里（避免点开是空的）。
    """
    out = []
    for cat in CATEGORIES:
        rows = [s for s in _ALL_SPECS
                if s.category == cat
                and (include_placeholder or not s.placeholder)]
        if rows:
            out.append((cat, rows))
    return out


def search(text, include_placeholder=True):
    """按关键字搜索（名称 / 类型 / 说明），保持分类顺序返回。"""
    return [s for s in _ALL_SPECS
            if s.matches(text)
            and (include_placeholder or not s.placeholder)]


def count():
    """(全部条数, 可用条数) —— 工具箱底部会显示。"""
    return len(_ALL_SPECS), _REAL_COUNT
