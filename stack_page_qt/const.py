# -*- coding: utf-8 -*-
"""stack_page_qt.const —— 堆栈页的取值表、下拉项与提示文案（纯数据）。

（自原单文件 `stack_page_qt.py` 拆分而来；对外接口由包 `__init__` 再导出。）
"""
from i18n import t  # i18n
from ._optional import af


EXTS = tuple(getattr(af, "SUPPORTED_EXTS", (
    ".fits", ".fit", ".fts", ".cr2", ".nef", ".arw", ".raf", ".dng", ".orf",
    ".rw2", ".tif", ".tiff", ".png", ".jpg", ".jpeg")))

# ---- 下拉取值表（与 Tk 版逐项一致，配置口径不变） ---- #
SRC_OK = t("识别结果 OK 帧")
SRC_ALL = t("输入目录全部帧")
SRC_DIR = t("指定目录")
SRC_VALUES = [SRC_OK, SRC_ALL, SRC_DIR]

SEG_LARGEST = t("只堆最大段（推荐）")
SEG_ALL = t("逐段全部输出")
SEG_OFF = t("不分段：全部帧一起叠加")
# v3.0.51：移除「指定段号」策略（SEG_ONE）与段号参数 seg_no——下拉只剩三项，
# 段由引擎自动选（只堆最大段）或逐段全出，不再让用户按段号指定。
# ★★ v3.1.87：**分段策略整体下线**（用户 2026-10-23 决定）——界面不再有「分段方式」
#   与「段内交集门限」两个控件，`collect_params()` 恒传 `segment_mode="off"`。
#   这三个常量保留只为兼容旧配置文件里的中文值（`apply_config` 仍会读到），
#   别再据此造下拉框。
SEG_VALUES = [SEG_LARGEST, SEG_ALL, SEG_OFF]

# v3.1.221：选项名瘦身 —— 名称只留短词，技术说明移入 TIP_* 悬停提示。
# 显示文本只是字典 key、内部值不变；反向表 *_R 由下面自动派生，引用点全走 *_R[值] / *.get(文本)，
# 故改名不影响配置读写。**改这些文本前先确认没有别处硬编码了旧中文文本。**
CANVAS_ITEM = {t("最小化"): "min", t("对准重心"): "cog", t("最大化"): "max"}
CANVAS_ITEM_R = {v: k for k, v in CANVAS_ITEM.items()}
# v3.1.226：v3.1.221 选项瘦身前，画幅落盘存的是**显示文本本身**（长句），
# 老 config.json 里仍是旧长句。读配置时先映射回新短词，避免老用户画幅设置被重置成默认。
CANVAS_LEGACY = {
    t("最小化：全体帧公共交集（推荐）"): t("最小化"),
    t("重心：对准数据重心并避开未覆盖角（画幅更大）"): t("对准重心"),
    t("最大化：全体帧并集（画幅最大）"): t("最大化"),
}
ALIGN_ITEM = {t("相似变换"): "similarity", t("纯平移"): "translation"}
ALIGN_ITEM_R = {v: k for k, v in ALIGN_ITEM.items()}
STACK_ITEM = {"Kappa-Sigma": "kappa", t("均值"): "mean", t("中位数"): "median"}
STACK_ITEM_R = {v: k for k, v in STACK_ITEM.items()}
# v1.21：天光归一化方式（引擎 sky_norm_mode）——add=加性平移（保通量）；mul=乘性缩放（拉平滤镜差）
SKY_MODE_ITEM = {t("加性平移"): "add", t("乘性缩放"): "mul"}
SKY_MODE_ITEM_R = {v: k for k, v in SKY_MODE_ITEM.items()}
# v3.1.26：天光处理档位（引擎 sky_norm + sky_flat 的组合）—— 本页与项目详情页
# 「处理」卡同一口径。⚠️ 文本必须与 `project_model/screen.py::SKY_NORM_LEVELS`
# 逐字一致（本页刻意不 import project_model，故这里独立抄一份，改一处要同步另一处）。
# v3.1.221：与 screen.py::SKY_NORM_LEVELS 逐字一致（两处同步改，详情页共用同一口径）。
SKY_LEVEL_ITEM = {
    t("关闭"): "off", t("组归一化"): "group", t("帧内减曲面"): "flat",
    t("全部"): "both", t("自动"): "auto",
}
SKY_LEVEL_ITEM_R = {v: k for k, v in SKY_LEVEL_ITEM.items()}
# v3.1.26：帧内减曲面阶数（引擎 sky_flat_order）——1=倾斜平面；2=平面+弯曲
SKY_ORDER_ITEM = {t("一阶"): 1, t("二阶"): 2}
SKY_ORDER_ITEM_R = {v: k for k, v in SKY_ORDER_ITEM.items()}
REF_ITEM = {t("星点最多"): "best", t("覆盖优先"): "cover", t("首帧"): "first",
            t("中间帧"): "middle", t("手动指定"): "manual"}
REF_ITEM_R = {v: k for k, v in REF_ITEM.items()}
PAR_ITEM = {t("省电"): "eco", t("均衡"): "balanced", t("激进"): "aggressive",
            # v3.1.24：第 4 档 —— 进程数自己填（引擎 parallel_workers）
            t("自定义"): "custom"}
PAR_ITEM_R = {v: k for k, v in PAR_ITEM.items()}
# v3.1.20：GPU「强制」档下线（实测零收益、只改日志文字，见 CHANGELOG）；CUDA 标记待开发。
# 旧 config.json 里的 "force" 不在表中 → cfg.apply_config() 直接忽略、回落默认 auto。
GPU_ITEM = {t("自动"): "auto", "CPU": "off"}
GPU_ITEM_R = {v: k for k, v in GPU_ITEM.items()}
ALIGN_STRGY_ITEM = {t("链式"): "chain", t("并行"): "parallel"}
ALIGN_STRGY_ITEM_R = {v: k for k, v in ALIGN_STRGY_ITEM.items()}

# v3.1.221：选项瘦身后的逐项悬停说明（键＝新显示文本）。给走 _bind_tip 的下拉用，
# 让"技术说明"从选项名挪进 tooltip。有专门 TIP_* 长说明的组（对齐策略/并行档/天光/
# 稳健σ）不用这里的字典，它们本就绑了更详细的说明。
CANVAS_TIP = {t("最小化"): t("只保留所有帧都覆盖到的区域，四角无黑边（默认）"),
              t("对准重心"): t("以数据重心为中心，画幅比最小化大一圈"),
              t("最大化"): t("包含所有帧的完整范围，画幅最大")}
STACK_TIP = {"Kappa-Sigma": t("迭代剔除离群像素后平均，最常用（默认）"),
             t("均值"): t("逐像素直接平均所有帧"), t("中位数"): t("逐像素取中位数")}
REF_TIP = {t("星点最多"): t("自动挑星点数最多的帧（默认）"), t("覆盖优先"): t("取帧数最多的段内的位置"),
           t("首帧"): t("用第一帧"), t("中间帧"): t("用中间那帧"), t("手动指定"): t("在下方填序号或文件名")}
SKY_ORDER_TIP = {t("一阶"): t("倾斜平面（默认）"), t("二阶"): t("平面 + 弯曲，适合大视场")}
GPU_TIP = {t("自动"): t("自动选择可用的加速方式（默认，当前仅 CPU）"), "CPU": t("只使用 CPU")}
ALIGN_TIP = {t("相似变换"): t("平移 + 旋转 + 缩放（默认）"), t("纯平移"): t("只做平移，不旋转不缩放")}

# 悬停风险提示文案（沿用 v2.12.0 原文）
TIP_ALIGN_STRGY = (
    t("并行（默认）：每帧独立对同一参考帧解算，帧间零依赖、可多进程并行，速度快；\n"
    "残差不累积（LBN 576 实测星点更锐），大位移或星点稀少的帧失去链式回退、\n"
    "可能多判几帧对齐失败（由「丢弃对齐失败帧」与对齐质量筛选兜底）。\n"
    "链式：每帧先直接对参考帧解算，失败则链式对齐上一成功帧，可救回大位移帧，只能串行；\n"
    "追求与历史版本逐位一致的结果时选它。"))
TIP_PARALLEL = (
    t("并行档位：控制多进程并发的规模（星点检测 / 对齐全并行 / 分带叠加共用本档位）。\n"
    "省电=单进程；均衡=物理核-1（默认）；激进=逻辑核-1（最快，内存占用最高）；\n"
    "自定义=用下方「进程数」填的数（留一两个核给系统更稳，超过逻辑核数没有意义）。\n"
    "注意：仅在「对齐模式」选「并行」时，本档位才会影响对齐阶段的耗时；\n"
    "选「链式」时对齐阶段逐帧链式依赖，保持串行，本档位只作用于星点检测与分带叠加。"))
# v3.0.6 建、v3.1.26 重写：天光处理档位（引擎 v1.19.0 的组归一化 + v1.29.0 的帧内减曲面）
TIP_SKY_NORM = (
    t("天光处理（引擎 v1.19.0 / v1.29.0）：\n"
    "① 组归一化 —— 合成前逐帧估计天光背景水平，统一拉到同一基准（加性平移＝只加常量，\n"
    "   保目标通量；乘性缩放＝连混滤镜透过率差一起拉平，会改变目标绝对亮度）。修的是\n"
    "   「不同区域参与合成的帧子集不同」造成的亮度台阶（成品一边偏亮、一边偏暗）。**无损**。\n"
    "② 帧内减曲面 —— 逐帧拟合低阶背景曲面（一阶＝倾斜平面 / 二阶＝平面+弯曲）并减掉，\n"
    "   压平**帧内**的光害坡度（成品边缘偏亮、整片斜着亮）。曲面零均值，不改整帧亮度水平。\n"
    "   属**有损**：会削掉星云的大尺度亮度，故程序对「曲面幅度异常大」的帧自动跳过。\n"
    "两者都做时**先减帧内、再拉整组**。\n"
    "「全自动」：一键执行时按筛选刚算出的结论决定（有帧因水位超标 → 开组归一化；坡度\n"
    "超标的帧明显多于方向性超标 → 开帧内减曲面）；本页直接收帧堆栈时拿不到筛选结论，\n"
    "则按「只做组归一化 · 加性平移」执行（＝ v3.1.25 前项目详情的默认行为）。"))


TIP_ROBUST_SIGMA = (
    t("稳健 σ（引擎 v1.21.0，默认关闭）：\n"
    "开启后 Kappa-Sigma 的起点改用中位数、σ 改用 1.4826×MAD（沿帧轴逐像素），\n"
    "用于压制固定图案热像素——旧口径下同一位点反复偏高会把均值与 σ 一起抬高，\n"
    "离群点反而躲进 μ+κσ 里剔不掉。\n"
    "⚠️ 默认关闭：MAD 在星翼这种「带真实视宁度散布」的非高斯分布上偏小，会把星翼当真\n"
    "离群裁掉（孔径测光实测亮星变暗约 2.8%~7.5%）。素材无孤立热点时不要开；关闭时输出\n"
    "与旧版 v1.20.2 逐位一致。"))
