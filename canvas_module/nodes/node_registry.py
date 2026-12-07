# -*- coding: utf-8 -*-
"""节点注册表 —— 全局唯一的"有哪些节点"的账本。

职责（只做一件事）
------------------
收集全部**节点类**（`BaseNode` 子类），把它们的 `spec()` 汇成一张表，
并提供「按分类取 / 按名字搜 / 按类型查」三个出口。
工具箱面板和画布场景都从这里取规格，**任何地方都不许硬编码节点清单**。

为什么要有它
------------
节点会越来越多（README 的目录结构里规划了 9 个分类）。如果工具箱、场景、
存盘、执行各写一份节点表，加一个节点就要改四处、且必然漏掉一处。
集中成一张表之后，加节点 = 在 `NODE_CLASSES` 里加一行。

为什么收**类**而不是收**规格**
-------------------------------
规格（`NodeSpec`）是只读的说明书，而执行时需要节点自己生成命令
（`to_siril_command()`）。收类的话两件事一次办完：

    spec = SomeNode.spec()                 # 说明书（工具箱用）
    cmds = SomeNode().to_siril_command(ctx) # 命令（引擎用）

类在模块导入时就被解析（不需要实例化），所以工具箱依然**不用造对象**
就能列出全部节点。

加节点三步
----------
    1. 在 `nodes/<分类>/` 下新建一个 `.py`，写一个 `BaseNode` 子类；
    2. 在下面 `NODE_CLASSES` 里 import 它并加进列表；
    3. 完事——工具箱、画布、执行引擎都会自动认得它。

占位节点（`placeholder = True`）照样登记：工具箱里标灰、拖不动，
但能显示"这个功能在规划中"，比直接不存在更清楚。

零 Qt 依赖：本模块可在无 QApplication 环境下导入（验证脚本依赖这点）。
"""

from .base_node import (CAT_ENHANCE, CAT_GRAXPERT, CAT_STAR,
                        CATEGORIES, NodeSpec)

# --------------------------------------------------------------------------- #
# 真节点（每个节点一个文件，见 nodes/<分类>/）
# --------------------------------------------------------------------------- #
# 文件输入输出
from .io.load_fits import LoadFitsNode
from .io.save_image import SaveImageNode
from .io.preview_image import PreviewImageNode
# 裁剪与尺寸调整
from .crop.basic_crop import BasicCropNode
from .crop.auto_crop import AutoCropNode
from .crop.resize_align import ResizeAlignNode
# 背景与校准
from .background.background_extract import BackgroundExtractNode
from .background.white_balance import WhiteBalanceNode
from .background.vignette_correct import VignetteCorrectNode
from .background.setiastro_dbe import SetiAstroDBENode
from .background.manual_dbe import ManualDBENode
from .background.mgc import MGCNode
from .background.brightness_match import BrightnessMatchNode
# 通道处理
from .channel.demosaic import DemosaicNode
from .channel.extract_ha_oiii import ExtractHaOIIINode
from .channel.compose_color import ComposeColorNode
from .channel.extract_luminance import ExtractLuminanceNode
# 拉伸处理（v0.9.38 起有了真节点，同分类的灰占位全部撤掉）
from .stretch.asinh import AsinhStretchNode
from .stretch.curve import CurveStretchNode
from .stretch.masked_curve import MaskedCurveNode
from .stretch.mtf import MtfStretchNode
from .stretch.hdr_blend import HdrBlendNode
from .enhance.highlight_rolloff import HighlightRolloffNode
from .stretch.core_recover import CoreRecoverNode
from .stretch.ght import GhtStretchNode
# 色彩校准（v0.9.43 新分类：走 siril 命令、就地改写原图，与上面本地算法的拉伸分开）
from .color.photometric_cc import PhotometricCCNode
from .color.scnr import SCNRNode
from .color.color_adjust import ColorAdjustNode
# 星点处理
from .star.plate_solve import PlateSolveNode
from .star.star_separate import StarSeparateNode
from .star.star_reduce import StarReduceNode
from .star.star_reblend import StarReblendNode
# 增强与降噪（v0.9.58 起有真节点：à trous 小波锐化）
from .enhance.wavelet_sharpen import WaveletSharpenNode
from .enhance.denoise import DenoiseNode

# 全部节点类，**按工具箱里希望出现的顺序**排（同一分类内就是拖动顺序）
NODE_CLASSES = [
    # 文件输入输出（最常用，放最前）
    LoadFitsNode,
    PreviewImageNode,
    SaveImageNode,
    # 裁剪与尺寸调整
    BasicCropNode,
    AutoCropNode,
    ResizeAlignNode,
    # 背景与校准
    BackgroundExtractNode,
    WhiteBalanceNode,
    VignetteCorrectNode,
    SetiAstroDBENode,
    ManualDBENode,
    MGCNode,
    BrightnessMatchNode,
    # 通道处理（去马赛克排最前：Bayer 原始帧进任何其它节点前都得先做这步）
    DemosaicNode,
    ExtractHaOIIINode,
    ComposeColorNode,
    ExtractLuminanceNode,
    # 拉伸处理（顺序对应用户点的四个模块：反双曲正弦 / 曲线 / 直方图 / 广义双曲）
    AsinhStretchNode,
    CurveStretchNode,
    MaskedCurveNode,
    MtfStretchNode,
    HdrBlendNode,
    HighlightRolloffNode,
    CoreRecoverNode,
    GhtStretchNode,
    # 色彩校准
    PhotometricCCNode,
    SCNRNode,
    ColorAdjustNode,
    # 星点处理
    PlateSolveNode,
    StarSeparateNode,
    StarReduceNode,
    StarReblendNode,
    # 增强与降噪
    WaveletSharpenNode,
    DenoiseNode,
]

# 建类索引：node_type → 类（存盘后重开工作流时靠它找回实现）
_BY_TYPE_CLS = {}
for _cls in NODE_CLASSES:
    _BY_TYPE_CLS[_cls.node_type] = _cls

# --------------------------------------------------------------------------- #
# 占位分类：分类下暂时还没有任何真节点时，给个占位撑住树的外形
# --------------------------------------------------------------------------- #
# 已经落了真节点的分类（文件输入输出 / 裁剪 / 背景 / 通道 / 拉伸）
# **不再需要**占位；剩下的分类（星点、增强、GraXpert）留给后续阶段。
_PLACEHOLDER_PLAN = [
    # 星点处理：v0.9.6 起「星点检测」升级成真节点并改名「星点解析」
    # （它做的就是解算星场、得出天球坐标，叫"检测"容易和"找星点位置"混淆），
    # 所以这里不再给它留占位（v0.9.60 起分离、回贴两个都成了真节点）。
    (CAT_ENHANCE, ["饱和度"]),
    (CAT_GRAXPERT, ["背景提取（GraXpert）", "去噪（GraXpert）"]),
]


def _build():
    """组装全部规格（真节点 + 占位）。返回 (全部规格列表, 真节点数)。"""
    specs = [cls.spec() for cls in NODE_CLASSES]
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


def class_for(node_type):
    """按 node_type 取**节点类**（执行时要用它的 `to_siril_command`）。

    找不到返回 None（存盘里可能有已删除节点的记录，不能因此崩掉）。
    """
    return _BY_TYPE_CLS.get(node_type)


def node_classes():
    """全部真节点类（按登记顺序），供引擎 / 验证脚本遍历。"""
    return list(NODE_CLASSES)


def instantiate(node_type):
    """按 node_type 造一个节点实例；找不到返回 None。"""
    cls = _BY_TYPE_CLS.get(node_type)
    return cls() if cls is not None else None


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
