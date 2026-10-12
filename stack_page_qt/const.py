# -*- coding: utf-8 -*-
"""stack_page_qt.const —— 堆栈页的取值表、下拉项与提示文案（纯数据）。

（自原单文件 `stack_page_qt.py` 拆分而来；对外接口由包 `__init__` 再导出。）
"""
from ._optional import af


EXTS = tuple(getattr(af, "SUPPORTED_EXTS", (
    ".fits", ".fit", ".fts", ".cr2", ".nef", ".arw", ".raf", ".dng", ".orf",
    ".rw2", ".tif", ".tiff", ".png", ".jpg", ".jpeg")))

# ---- 下拉取值表（与 Tk 版逐项一致，配置口径不变） ---- #
SRC_OK = "识别结果 OK 帧"
SRC_ALL = "输入目录全部帧"
SRC_DIR = "指定目录"
SRC_VALUES = [SRC_OK, SRC_ALL, SRC_DIR]

SEG_LARGEST = "只堆最大段（推荐）"
SEG_ALL = "逐段全部输出"
SEG_OFF = "不分段：全部帧一起叠加"
# v3.0.51：移除「指定段号」策略（SEG_ONE）与段号参数 seg_no——下拉只剩三项，
# 段由引擎自动选（只堆最大段）或逐段全出，不再让用户按段号指定。
SEG_VALUES = [SEG_LARGEST, SEG_ALL, SEG_OFF]

CANVAS_ITEM = {"最小化：全体帧公共交集（推荐）": "min",
               "重心：对准数据重心并避开未覆盖角（画幅更大）": "cog",
               "最大化：全体帧并集（画幅最大）": "max"}
CANVAS_ITEM_R = {v: k for k, v in CANVAS_ITEM.items()}
ALIGN_ITEM = {"相似变换（平移+旋转+缩放）": "similarity", "纯平移": "translation"}
ALIGN_ITEM_R = {v: k for k, v in ALIGN_ITEM.items()}
STACK_ITEM = {"Kappa-Sigma（推荐）": "kappa", "均值": "mean", "中位数": "median"}
STACK_ITEM_R = {v: k for k, v in STACK_ITEM.items()}
# v1.21：天光归一化方式（引擎 sky_norm_mode）——add=加性平移（保通量）；mul=乘性缩放（拉平滤镜差）
SKY_MODE_ITEM = {"加性平移": "add", "乘性缩放": "mul"}
SKY_MODE_ITEM_R = {v: k for k, v in SKY_MODE_ITEM.items()}
REF_ITEM = {"星点最多（推荐）": "best",
            "覆盖优先：帧数最多的段内取": "cover",
            "首帧": "first",
            "中间帧": "middle",
            "手动指定（填序号或文件名）": "manual"}
REF_ITEM_R = {v: k for k, v in REF_ITEM.items()}
PAR_ITEM = {"省电：单进程（占用最低）": "eco",
            "均衡：物理核-1（推荐）": "balanced",
            "激进：逻辑核-1（最快，占用最高）": "aggressive",
            # v3.1.24：第 4 档 —— 进程数自己填（引擎 parallel_workers）
            "自定义：用下方进程数": "custom"}
PAR_ITEM_R = {v: k for k, v in PAR_ITEM.items()}
# v3.1.20：GPU「强制」档下线（实测零收益、只改日志文字，见 CHANGELOG）；CUDA 标记待开发。
# 旧 config.json 里的 "force" 不在表中 → cfg.apply_config() 直接忽略、回落默认 auto。
GPU_ITEM = {"自动：CUDA 加速（待开发），未支持时用 CPU": "auto",
            "关闭：只用 CPU": "off"}
GPU_ITEM_R = {v: k for k, v in GPU_ITEM.items()}
ALIGN_STRGY_ITEM = {"链式（默认）：逐帧依赖上一帧，结果与历史逐位一致": "chain",
                    "并行：每帧独立对参考帧解算（可多进程，速度快）": "parallel"}
ALIGN_STRGY_ITEM_R = {v: k for k, v in ALIGN_STRGY_ITEM.items()}

# 悬停风险提示文案（沿用 v2.12.0 原文）
TIP_ALIGN_STRGY = (
    "风险提示：并行对齐会解除逐帧链式约束，在大位移或星点稀少时可能引入对齐偏差。\n"
    "追求与链式完全一致的像素结果，请保持「链式」（默认）。\n"
    "链式：每帧先直接对参考帧解算，失败则链式对齐上一成功帧，可救回大位移帧，只能串行。\n"
    "并行：每帧独立对同一参考帧解算，帧间零依赖、可多进程并行，速度快。")
TIP_PARALLEL = (
    "并行档位：控制多进程并发的规模（星点检测 / 对齐全并行 / 分带叠加共用本档位）。\n"
    "省电=单进程；均衡=物理核-1（默认）；激进=逻辑核-1（最快，内存占用最高）；\n"
    "自定义=用下方「进程数」填的数（留一两个核给系统更稳，超过逻辑核数没有意义）。\n"
    "注意：仅在「对齐模式」选「并行」时，本档位才会影响对齐阶段的耗时；\n"
    "选「链式」时对齐阶段逐帧链式依赖，保持串行，本档位只作用于星点检测与分带叠加。")
# v3.0.6：天光背景归一化（引擎 v1.19.0）开关说明
TIP_SKY_NORM = (
    "天光背景归一化（引擎 v1.19.0，默认关闭）：\n"
    "勾上后，合成前逐帧估计天光背景水平并加性平移到统一基准（只做加法、不做乘性缩放），\n"
    "用于消除大位移 / 多夜次 / 混滤镜（LP + IRCUT）堆栈时「不同区域实际参与合成的帧子集\n"
    "不同」造成的亮度台阶（成品一边偏亮、一边偏暗的平滑落差）。\n"
    "星点与目标的相对通量不变；关闭（默认）时引擎输出与 v1.18.0 逐位一致，可与历史成品对比。\n"
    "注意：它只把背景水平拉平，不改变单帧内的光害梯度与滤镜造成的目标色差。")


TIP_ROBUST_SIGMA = (
    "稳健 σ（引擎 v1.21.0，默认关闭）：\n"
    "开启后 Kappa-Sigma 的起点改用中位数、σ 改用 1.4826×MAD（沿帧轴逐像素），\n"
    "用于压制固定图案热像素——旧口径下同一位点反复偏高会把均值与 σ 一起抬高，\n"
    "离群点反而躲进 μ+κσ 里剔不掉。\n"
    "⚠️ 默认关闭：MAD 在星翼这种「带真实视宁度散布」的非高斯分布上偏小，会把星翼当真\n"
    "离群裁掉（孔径测光实测亮星变暗约 2.8%~7.5%）。素材无孤立热点时不要开；关闭时输出\n"
    "与旧版 v1.20.2 逐位一致。")
