# -*- coding: utf-8 -*-
"""project_model.screen —— 筛选/判据参数、三档预设、判据卡与规格表、预设落盘。

（自原单文件 `project_model.py` 拆分而来；对外接口由包 `__init__` 统一再导出。）
"""
from i18n import t  # i18n
import copy
import json
import os

from .paths import (LIB_SCHEMA, SCREEN_FILENAME, SETTINGS_ALIGN_LOCAL_WARP,
                    SETTINGS_ALIGN_MAX_ROT_DEG, SETTINGS_ALIGN_MAX_STARS,
                    SETTINGS_ALIGN_QUALITY_FILTER, SETTINGS_ALIGN_REFINE,
                    SETTINGS_DEMOSAIC_QUALITY, SETTINGS_WARP_INTERP,
                    config_dir, load_settings, save_settings)

def norm_kappa(v):
    """把任意来源的 kappa 值规范化为干净的字符串（v3.0.23，数据层统一定义）。

    - 旧两档格式 "3.0,2.5" 取第一段（引擎只接受单值 kappa）；
    - 整数值去掉小数尾巴（"3.0" → "3"），其余保留 2 位小数；
    - 无法解析（非数字 / 空 / None）→ 默认 "3"（v3.0.19：kappa 默认整数 3）。

    stack_page_qt.StackPageQt._norm_kappa 与本函数语义一致；GUI 侧已改为
    调用本函数，避免两处实现漂移。
    """
    s = v.strip() if isinstance(v, str) else ("" if v is None else str(v).strip())
    if not s:
        return "3"
    s = s.split(",")[0].strip()          # 兼容旧 "高,低" 两档写法
    try:
        f = float(s)
    except ValueError:
        return "3"
    if f != f or f in (float("inf"), float("-inf")):
        return "3"
    return str(int(f)) if f == int(f) else ("%.2f" % f).rstrip("0").rstrip(".")


def base_filter_params():
    """识别参数基准值（v3.0.24，供后台执行器使用）。

    与 astro_filter_gui_qt.PARAM_GROUPS 各 spec 的 default 逐项一致——
    ⚠️ 改 PARAM_GROUPS 默认值时必须同步本函数（_selftest_3024 有一致性断言）。
    enable_* 判据开关默认全开，与筛选页初始状态一致。
    """
    # v3.1.110：star_sigma / star_percentile 的默认值跟着「检测基础三项全局单值」
    # 一起改（灵敏度 5.0 → 1.3）。这两项不再按档位区分，见 SCREEN_GLOBAL_DEFAULTS。
    # v3.1.147：背景分位默认 85 → 99，与引擎 CLI 的 --star-percentile 默认值对齐
    # （那边一直是 99，界面这边写 85，两边本来就不一致）。
    return {
        "min_stars": 30, "fwhm_min": 1.5, "fwhm_max": 6.0,
        # v2.12.0 亮星口径：最亮 fwhm_top_n 颗的 FWHM 中位，按本批中位 × 系数判。
        # 全帧平均/中位会被「检出了哪些星」带偏（噪声高→阈值高→只剩亮星），
        # 跨帧不可比；亮星口径与噪声的相关从 +0.87 降到 −0.50。
        "fwhm_top_n": 200, "fwhm_top_factor": 1.25, "enable_fwhm_top": False,
        # v2.14.0：亮星 FWHM 的**绝对上限**（逐帧判，与组内构成无关）
        "fwhm_top_abs": 6.0, "enable_fwhm_top_abs": True,
        "star_sigma": 1.3, "star_percentile": 99.0,
        "min_star_area": 6, "max_star_area": 2000,
        "sat_level": 0.95, "max_sat_ratio": 0.0005,
        "elongated_ratio": 2.2, "small_elongated_ratio": 1.6,
        "big_elongated_ratio": 1.8,     # v2.11.3 大星（面积>=100）用
        "max_elongated_ratio": 0.05,
        # v2.11.2 星点重影：引擎新增判据，这里必须给默认值，否则引擎
        # params["max_ghost_ratio"] KeyError（所有帧 ERROR）。
        "max_ghost_ratio": 0.12, "enable_ghost": True,
        "trail_pix_sigma": 2.5, "trail_min_line_frac": 0.35,
        "trail_sig_frac": 0.50, "trail_sig_mean": 1.2,
        "trail_downsample": 2, "trail_votes": 100, "trail_max_gap": 60,
        "max_sky_bg": 0.30,
        "max_water": 1.60, "max_grad": 1.50, "max_lin": 0.22,
        "enable_min_stars": True, "enable_fwhm_min": True, "enable_fwhm_max": False,
        "enable_sat": True, "enable_elong": True, "enable_trail": True,
        "enable_sky": True, "enable_water": True, "enable_grad": False,
        "enable_lin": False,
    }


# 档位预设键名 → 引擎参数名的映射：只有这两个是老写法（当时界面先有名字、
# 引擎后加 enable_ 前缀），其余键名与引擎逐字相同。新加参数请直接用引擎名。
_SCREEN_ALIAS = {"elong": "enable_elong", "trail": "enable_trail"}

# 对外只读一份（界面要拿它把「参数表键名」换成「引擎参数名」做比较，例如
# 旧配置迁移时与 base_filter_params() 逐项比对）。
SCREEN_ALIAS = dict(_SCREEN_ALIAS)

# 需要按整数送进引擎的项（预设里可能被写成 6.0 这类浮点文本）
_SCREEN_INT_KEYS = ("min_stars", "min_star_area", "max_star_area",
                    "trail_downsample", "trail_votes", "trail_max_gap")


def screen_params_merged(level, overlay=None):
    """某档的**界面口径**生效预设 = 该档全局值 ← 微调（overlay）。

    overlay 只放「与全局值不同」的项（手动筛选页的微调），键名与参数表一致；
    未知键一律丢弃。这就是「出厂基准 → 该档全局值 → 本次微调」三层里的后两层，
    界面与一键执行共用同一条链，两边口径不会走偏。
    """
    merged = dict(screen_params(level))
    if isinstance(overlay, dict):
        for k, v in overlay.items():
            if k in SCREEN_PARAM_KEYS and k not in SCREEN_GLOBAL_KEYS:
                merged[k] = v
    return merged


def engine_filter_params(preset):
    """把「界面口径」的预设翻译成识别引擎参数（以 base_filter_params() 为底）。

    v3.0.76：改成**按参数表遍历**——预设里有什么就覆盖什么，不再逐项点名。这样
    以后往 SCREEN_PARAM_SPECS 里加一行，后台执行器自动跟上，不会出现「界面能调、
    引擎收不到」；三档扩到引擎全集也是靠这一条落地的。三处特例仍单独处理：

    · fwhm_max = None → 关掉上限判据；有值时看 enable_fwhm_max 开关（v3.0.77 起
      三档也有了这个开关，与识别页一一对应）。留空就一定判不了，所以留空时开关
      一律视为关，避免出现「开关开着、值却是空的」这种自相矛盾的状态；
    · max_elongated_ratio 留空 → 引擎里这一条判据没有独立开关（只有 enable_elong），
      而占比 n_elongated/n_stars 数学上不可能 > 1.0，拿 1.0 当哨兵即可永不触发
      ——不改引擎、也不与用户手动填 1.0 冲突；
    · elong / trail → 引擎叫 enable_elong / enable_trail。
    """
    p = base_filter_params()
    for k, v in (preset or {}).items():
        if k == "enable_fwhm_max":
            continue                 # 由下面 fwhm_max 那一支统一决定
        if k == "fwhm_max":
            p["enable_fwhm_max"] = (v is not None) and bool(
                preset.get("enable_fwhm_max", True))
            if v is not None:
                p["fwhm_max"] = float(v)
            continue
        if k == "max_elongated_ratio":
            p[k] = 1.0 if v is None else float(v)
            continue
        name = _SCREEN_ALIAS.get(k, k)
        if name not in p:            # 表里有、引擎不认的键：跳过，不塞脏键
            continue
        p[name] = bool(v) if name.startswith("enable_") else v
    for k in _SCREEN_INT_KEYS:
        p[k] = int(p[k])
    return p


def filter_params_for_screen(level, overlay=None):
    """手动筛选页用：档位 + 微调 → 识别引擎参数。

    与一键执行走**同一条合成链**（screen_params_merged → engine_filter_params），
    所以「手动页按某一档跑出来的结果」和「一键执行同一档」口径完全一致。
    """
    return engine_filter_params(screen_params_merged(level, overlay))


def filter_params_for_project(proc):
    """由项目 process 配置生成识别引擎参数（v3.0.24 后台执行器用）。

    三层叠加：base_filter_params()（出厂基准）→ 项目所选档位的全局值 →
    process.screen_overlay（可选微调）。一键执行当前不写 screen_overlay 这个键，
    即恒为空——手动页的微调默认不回写，所以自动流程的结果不受影响。
    """
    proc = proc or {}
    return filter_params_for_screen(proc.get("screen", "balanced"),
                                    proc.get("screen_overlay"))


def merge_screen_overlay_into_preset(level, overlay):
    """把微调**写回**全局「level」档（仅当用户勾选「同时保存到全局」时调）。

    只写 overlay 里登记过的键，覆盖该档现有的全局值。返回 (ok, 说明文字)；
    调用方拿它给用户提示——数据层不弹窗、不碰界面。
    """
    if level not in SCREEN_LEVELS:
        return False, t("未知档位：%s") % level
    items = dict((k, v) for k, v in (overlay or {}).items()
                 if k in SCREEN_PARAM_KEYS and k not in SCREEN_GLOBAL_KEYS)
    if not items:
        return False, t("没有需要保存的微调")
    eff = screen_presets_effective()
    tgt = dict(eff.get(level) or {})
    tgt.update(items)
    eff[level] = tgt
    if not save_screen_presets(eff):
        return False, t("写入全局参数失败（配置目录不可写）")
    return True, (t("已把 %d 项微调写入全局「%s」档 —— 所有选用该档的项目"
                  "（含一键执行）都会跟着变")
                  % (len(items), SCREEN_LEVELS.get(level, level)))
CANVAS_VALUES = {"min": t("最小化：公共区域内四角干净的最大框（推荐）"),
                 # v3.1.88：口径重写 —— 旧文案「避开未覆盖角（画幅更大）」是错的：
                 # 旧实现是「交集内部最大的无洞矩形」，画幅只会比最小化**更小**
                 # （用户 2026-10-23：「我感觉你把最小化和重心标准设置反了」）。
                 "cog": t("重心：以数据重心为中心，截没有黑边的最大画幅"),
                 "max": t("最大化：全体帧并集（画幅最大）")}
#: 画幅口径版本（v3.1.75）。引擎 v1.31.8 起 `max` 真的把画布扩到全体帧并集，
#: 同一组帧重跑会得到**更大的画幅**。把它混进参数指纹，让「最大化」项目的老成品
#: 自动被判成「有变化」—— 否则用户升级后点「只做有变化的」会得到「已是最新」，
#: 永远看不到新画幅（用户 2026-10-22 就是先发现「选了最大化尺寸还是原样」）。
#: ⚠️ 引擎侧画幅口径再变必须 +1。
CANVAS_ALGO = "2026-10-22.v1"
#: 「重心」画幅口径版本（v3.1.88）。引擎 v1.31.10 把重心从「交集内部最大的无洞
#: 矩形」改成「并集区域内、以数据重心为严格中心、无黑边的最大内接矩形」——
#: 同一组帧重跑会得到**大得多**的画幅（NGC7000 实测 1323x3198 → 接近一整帧）。
#: ⚠️ 单独一个戳，**不要**并进 CANVAS_ALGO：那个是「最大化」的，共用一个戳会让
#: 所有最大化项目整体重算（用户有个 7898 帧的项目，代价太大）。
COG_ALGO = "2026-10-23.v2"
#: ⚠️ v2（GUI v3.1.90 / 引擎 v1.31.12）：画幅口径没动，但**成品数值变了** ——
#: 合成时原来只在「最大化」档按每帧有效区剥离越界产生的 0，cog 被假定「每像素全帧
#: 覆盖」而跳过；改成「并集内接、只要 1 帧覆盖」之后边缘只有少数帧真采到，其余帧的
#: 0 被算进平均，整条边被稀释变暗（NGC7000 第 5 片实测四角只剩中心的 1/4）。补上
#: 屏蔽后同批素材边缘/中心回到 0.99~1.04。旧成品是错的，必须判「有变化」重做，
#: 所以这个戳要 +1（它进 `pipeline_runner._sp_key`，就是「这组要不要重跑」的判据）。
#: 「最小化」画幅口径版本（v3.1.89）。引擎 v1.31.11 把最小化从「交集区域的**外接**
#: 矩形」（四角留暗角）改成「交集**之内**、四边四角都盖满的最大矩形」（用户
#: 2026-10-23：「最小化的话，四角应该是没有洞的」）。同一组帧重跑画幅会小一圈，
#: 但四角干净。与 CANVAS_ALGO / COG_ALGO 各自独立，**不要合并**。
MIN_ALGO = "2026-10-23.v1"
STACK_VALUES = {"kappa": "Kappa-Sigma", "mean": t("均值"), "median": t("中位数")}
REF_VALUES = {"best": t("星点最多"), "cover": t("覆盖优先"), "first": t("首帧"),
              "middle": t("中间帧"), "manual": t("手动指定")}
PAR_VALUES = {"eco": t("省电（单进程）"), "balanced": t("均衡（推荐）"),
              "aggressive": t("激进（最快）"), "custom": t("自定义（指定进程数）")}
# v3.1.24：内存预算百分比 —— 引擎口径「(当前可用物理内存 − 预留 2048MB) × 比例」，
# 每次开始堆栈时实时探测。v3.1.30：上限不再写死（原引擎 MEM_MAX_MB=32768，现按本机
# 物理内存总量 − 2GB 动态推导），默认比例 60% → 90%（引擎 MEM_AUTO_FRAC）。
# 这里只存**档位**，比例换算见 mem_frac_of()。
# "auto" = 沿用引擎默认（当前 90%），与显式 "90" 行为相同、但跟随引擎默认值走。
MEM_PCT_VALUES = {"auto": t("自动（90%）"), "40": "40%", "50": "50%", "60": "60%",
                  "70": "70%", "80": "80%", "90": "90%"}
# v3.1.20：GPU「强制」档**下线** —— 实测它对速度零影响（开关只改日志文字，像素路径
# 仍是 CPU 的 warpAffine，见 CHANGELOG v3.1.20），留着一个"看着像用了显卡"的档只会
# 误导。CUDA 加速本身标记为**待开发**：本程序当前没有一处计算跑在 GPU 上。
# 取值仍只用引擎认识的 auto / off；旧的 "force"（settings.json 或项目 process 段里）
# 会被 _norm_perf_choice / model.normalize 判为非法 → 回默认 auto，不报错。
GPU_VALUES = {"auto": t("自动：CUDA 加速（待开发）"), "off": t("关闭：只用 CPU")}
# v3.1.26：天光处理档位（**唯一出处**）—— 一个下拉同时管「组归一化」与「帧内减曲面」
# 两件事，界面侧把它拆成引擎的两个开关（sky_norm / sky_flat）：
#   off   = 都不做（sky_norm=False, sky_flat=False）
#   group = 只做组归一化（各帧亮度拉到同一基准，无损）
#   flat  = 只做帧内减曲面（压平帧内光害坡度，有损：会动星云的大尺度亮度）
#   both  = 两者都做（引擎侧**先帧内、后组**）
#   auto  = 全自动：一键执行时按筛选刚算出的结论决定（水位超标→开组；坡度超标明显
#           多于方向性超标→开帧内）；没跑筛选（直接进堆栈页手动开跑）时回退
#           「只做组归一化 · 加性平移」，即 v3.1.25 前的默认行为。
# v3.1.221：选项名瘦身，与 stack_page_qt/const.py::SKY_LEVEL_ITEM 逐字一致（两处同步改）。
# 说明文字见 stack_page_qt/const.py::TIP_SKY_NORM。
SKY_NORM_LEVELS = {
    "off": t("关闭"), "group": t("组归一化"), "flat": t("帧内减曲面"),
    "both": t("全部"), "auto": t("自动"),
}
# 组归一化方式（引擎 sky_norm_mode）：add=只加常量，保目标通量；mul=连透过率差一起拉平
SKY_MODE_VALUES = {"add": t("加性平移（保通量）"), "mul": t("乘性缩放（拉平滤镜差）")}
# 帧内减曲面阶数（引擎 sky_flat_order）：1=倾斜平面（对应识别引擎「方向性」小的情况）；
# 2=平面+弯曲（能修拱形/碗形背景，更易贴到星云尺度）
SKY_ORDER_VALUES = {1: t("一阶：倾斜平面（推荐）"), 2: t("二阶：平面 + 弯曲")}
ALIGN_STRGY_VALUES = {"chain": t("链式（默认）"), "parallel": t("并行")}
ALIGN_VALUES = {"similarity": t("相似变换"), "translation": t("纯平移")}
# 以下三项在堆栈页里以「下拉框当前文本」形式存取（见 stack_page_qt.SEG_VALUES /
# SRC_VALUES），必须逐字相同，否则 apply_config() 认不出来
SEG_TEXTS = [t("只堆最大段（推荐）"), t("逐段全部输出"), t("不分段：全部帧一起叠加")]
# v3.0.51：移除「指定段号」策略（原索引 2）。索引含义已变——调用方一律用
# **末项** `SEG_TEXTS[-1]` 判定「不分段」，不要再写死 3。
# ★★ v3.1.87：**分段策略与段内交集门限整体下线**（用户 2026-10-23 决定）。
#   理由：上一版起「一键执行」已按漂移把素材拆成互不重叠的片天区、每片单独出图
#   （`pm.GROUP_ALGO` / `cluster_by_pointing`），一组的跨度被「短边视场 × 门槛%」
#   卡住，引擎再切一道段已经没有意义，只会把同一片天区的帧悄悄丢掉一部分
#   （「只堆最大段」会把小段整段扔掉）。
#   现状：界面两处（项目详情页「处理」卡、堆栈页③）都不再有这两个控件；
#   `normalize_project()` 把任何历史值一律归一到末项（不分段）；
#   `pipeline_runner._stack_params()` 恒下发 `segment_mode="off"` + `seg_min_frac=0`。
#   ⚠️ 这三项字符串**保留不动**：老项目存档里存的是中文文本，读写都要认；
#     引擎（冻结）也靠它们判档。删掉会炸历史数据与 `_selftest_3051_segone`。
SRC_TEXTS = [t("识别结果 OK 帧"), t("输入目录全部帧"), t("指定目录")]

# 深空拍摄常用分类（界面下拉用，用户可自由填写，不强制）
TARGET_TYPES = [t("发射星云"), t("反射星云"), t("暗星云"), t("行星状星云"), t("超新星遗迹"),
                t("星系"), t("星系团"), t("球状星团"), t("疏散星团"), t("银河 / 星野"),
                t("彗星 / 小行星"), t("月面 / 行星"), t("其它")]
CAMERA_TYPES = {"osc": t("彩色相机（OSC）"), "mono": t("黑白相机 + 滤镜轮"),
                "dslr": t("单反 / 微单（改机或未改机）"), "other": t("其它")}
FRAME_KINDS = {"light": t("亮帧（Light）"), "dark": t("暗场（Dark）"),
               "flat": t("平场（Flat）"), "bias": t("偏置（Bias）"),
               "flatdark": t("暗平（Flat-Dark）")}
FILTER_PRESETS = ["L", "R", "G", "B", "Ha", "OIII", "SII", "Hβ", "LRGB",
                  "L-eXtreme", "L-Ultimate", "SHO", "UV/IR Cut", t("无（黑白）")]
SCREEN_LEVELS = {"strict": t("严格"), "balanced": t("适中"), "coarse": t("粗略")}

# v3.0.34：下面这份是**内置默认值**（出厂基准）。用户在「全局设置」页改过的值存到
# config_dir()/screen_presets.json，只存「与内置默认不同的项」，由 screen_params()
# 合并生效——所以内置默认后续可以继续演进，用户没动过的项会自动跟上，不会被一份
# 全量快照锁死。
#
# v3.0.76：三档从 12 项扩到**引擎全集**（20 项数值 + 6 个判据开关）。新增项的内置
# 默认一律取「与识别引擎基准值 base_filter_params() 相同的值」→ 扩表本身**不改变**
# 任何档位现有的判定结果，只是把原先写死在代码里的旋钮交到用户手里。
# v3.1.25：新增三个「背景光害」判据的档位值（v3.1.25 前不存在，故三档必须都写全）。
#   max_water / max_grad = 相对**本批全体帧中位数**的倍数上限（> 系数即判 BAD）；
#   max_lin = 方向性（杂乱度）的**绝对**上限。
# 三档方向一律「严格更紧」：严格档系数最小 / 门限最低 → 剔得最多 → 留下的最干净。
# 坡度是主判据（修不了），水位是兜底（归一化能修，故门槛宽）、方向性只联合坡度用。
_SCREEN_TIER_BASE = {
    "strict":   {"min_stars": 80, "fwhm_min": 1.8, "fwhm_max": 3.5,
                 "sat_level": 0.90, "max_sat_ratio": 0.02,
                 "elong": True, "elongated_ratio": 1.8,
                 "small_elongated_ratio": 1.4, "big_elongated_ratio": 1.6,
                 "max_elongated_ratio": 0.02,
                 "trail": True, "trail_sig_frac": 0.60,
                 "max_water": 1.50, "max_grad": 1.30, "max_lin": 0.20,
                 # v2.12.0 相对口径（比本组中位大多少）—— v2.14.0 起默认关
                 "fwhm_top_factor": 1.15, "enable_fwhm_top": False,
                 # v2.14.0 绝对口径：亮星 FWHM 超过这条线就判这一帧，不牵连别人
                 "fwhm_top_abs": 5.5, "enable_fwhm_top_abs": True,
                 "enable_fwhm_max": False},
    "balanced": {"min_stars": 50, "fwhm_min": 1.2, "fwhm_max": 5.0,
                 "sat_level": 0.95, "max_sat_ratio": 0.05,
                 "elong": True, "elongated_ratio": 2.2,
                 "small_elongated_ratio": 1.6, "big_elongated_ratio": 1.8,
                 "max_elongated_ratio": 0.05,
                 "trail": True, "trail_sig_frac": 0.50,
                 "max_water": 1.65, "max_grad": 1.50, "max_lin": 0.22,
                 "fwhm_top_factor": 1.25, "enable_fwhm_top": False,
                 "fwhm_top_abs": 6.0, "enable_fwhm_top_abs": True,
                 "enable_fwhm_max": False},
    "coarse":   {"min_stars": 20, "fwhm_min": 0.5, "fwhm_max": None,
                 "sat_level": 0.98, "max_sat_ratio": 0.15,
                 "elong": False, "elongated_ratio": 2.8,
                 "small_elongated_ratio": 2.0, "big_elongated_ratio": 2.4,
                 "max_elongated_ratio": 0.12,
                 "trail": False, "trail_sig_frac": 0.35,
                 "max_water": 1.80, "max_grad": 1.70, "max_lin": 0.24,
                 "fwhm_top_factor": 1.40, "enable_fwhm_top": False,
                 "fwhm_top_abs": 6.5, "enable_fwhm_top_abs": True,
                 "enable_fwhm_max": False},
}

# v3.0.76 新增项：三档同值（＝识别引擎基准值）。想让三档真正拉开差距，由用户在
# 全局设置页里按档改；内置默认不替用户做这个决定，免得悄悄改变已有项目的筛选结果。
_SCREEN_EXTRA_COMMON = {
    "trail_pix_sigma": 2.5, "trail_min_line_frac": 0.35, "trail_sig_mean": 1.2,
    "trail_downsample": 2, "trail_votes": 100, "trail_max_gap": 60,
    # v2.12.0：亮星取样数（取最亮的这么多颗算 FWHM 中位）——三档同值，
    # 它决定「怎么量」而不是「判不判」，跟 fwhm_top_factor（判的门槛）分开。
    "fwhm_top_n": 200,
    "max_sky_bg": 0.30,
    "enable_min_stars": True, "enable_fwhm_min": True,
    "enable_sat": True, "enable_sky": True,
    # v3.1.148：「坡度（不均衡）」与「方向性」默认关闭 —— 这两项依赖「本批全体帧中位数」，
    # 帧数少或混了不同目标/滤镜时容易误判；水位（整体亮度）保持默认开启。
    "enable_water": True, "enable_grad": False, "enable_lin": False,
}

# v3.1.110：**检测基础三项不再分档**（用户拍板「三档合并、只留一个位置」）。
# 这几项定的是「怎么数星」而不是「判不判」，本来就与严格/适中/粗略无关（改前
# 三档同值即是证据）；分三份只会让人不知道该改哪一格，且切档位会把改动冲掉。
# 因此从三档表里整卡搬出来，落 `screen_presets.json` 的 `global` 段，三档共用。
#
# 灵敏度为什么能到 1.3：引擎的检出阈值是
#     thr = max(noise * star_sigma, percentile(sub, star_percentile))
# 背景分位若留在 99（实测 ≈3.79σ），灵敏度调到 3.79 以下就完全失效——
# 用户把三档都改成 1.3 后毫无变化，就是这个原因（2026-10-25 实测）。
# 分位降到 85（实测 ≈1.14σ，两帧一致）后 1.3 才真正生效，同时保留一道
# 「噪声估计崩坏时」的绝对保底线。
# v3.1.145：**星点重影占比上限也不分档**（用户 2026-10-30：「这个重影参数应该是不
# 分档的，在 gui 里面给我加进去」）。它和上面四项一样只有一份值：重影是拍摄/光学
# 层面的问题，严格档看到了也不会因此变得更不可接受，分三份只会让人不知道该改哪格。
# 默认 0.12 沿用引擎口径（正常帧实测 0~1.6%，整幅重影约 24%，留约十倍余量）。
SCREEN_GLOBAL_DEFAULTS = {
    "star_sigma": 1.3,
    "star_percentile": 99.0,
    "min_star_area": 6,
    "max_star_area": 2000,
    "max_ghost_ratio": 0.12,
}
#: 三档共用（不分档）的参数键。overlay / 档位表 / 保存一律按它剔除。
SCREEN_GLOBAL_KEYS = frozenset(SCREEN_GLOBAL_DEFAULTS)
#: 配置文件里放它们的那一段（不是档位名，别与 SCREEN_LEVELS 混用）。
SCREEN_GLOBAL_SECTION = "global"

SCREEN_PRESETS = dict(
    (lv, dict(base, **_SCREEN_EXTRA_COMMON))
    for lv, base in _SCREEN_TIER_BASE.items())

# 内置默认的只读快照（「恢复默认」按钮与护栏断言引用它，避免把字面量 80/50/20
# 散落到测试里——见 _selftest_3034_presets.py）。
SCREEN_PRESETS_DEFAULT = copy.deepcopy(SCREEN_PRESETS)

# 参数分组：**顺序即界面上的行顺序**。SCREEN_PARAM_SPECS 由它逐组展平而来——单一
# 出处，不会出现「表里有、界面没画」或反过来的情况（下方 assert 把关）。
# 组名与逐项中文名一律沿用识别页 PARAM_GROUPS 的措辞，不自创。
SCREEN_PARAM_GROUPS = (
    (t("星点检测"), ("min_stars", "fwhm_min", "fwhm_max", "fwhm_top_abs",
                  "fwhm_top_factor", "fwhm_top_n", "star_sigma",
                  "star_percentile", "min_star_area", "max_star_area",
                  "max_ghost_ratio")),
    (t("曝光与拉线"), ("sat_level", "max_sat_ratio", "elongated_ratio",
                    "small_elongated_ratio", "big_elongated_ratio",
                    "max_elongated_ratio")),
    (t("轨迹与天光"), ("trail_pix_sigma", "trail_min_line_frac", "trail_sig_frac",
                    "trail_sig_mean", "trail_downsample", "trail_votes",
                    "trail_max_gap", "max_sky_bg")),
    # v3.1.25：背景光害三判据（水位 / 坡度 / 方向性）。数值一律在**未拉伸**的
    # 原始亮度（ADU）上算；水位与坡度是「相对本批中位数的倍数」，方向性是绝对值。
    (t("背景光害"), ("max_water", "max_grad", "max_lin")),
    (t("判据开关"), ("enable_min_stars", "enable_fwhm_min", "enable_fwhm_max",
                  "enable_fwhm_top_abs", "enable_fwhm_top",
                  "enable_sat", "elong", "trail", "enable_sky",
                  "enable_water", "enable_grad", "enable_lin")),
)

# key → (中文名, 类型, 是否允许留空)
_SCREEN_SPEC_ATTR = {
    "min_stars":             (t("最少星点数量"),             "int",   False),
    "fwhm_min":              (t("FWHM 下限 (px)"),           "float", False),
    "fwhm_max":              (t("FWHM 上限 (px)"),           "float", True),
    "fwhm_top_abs":          (t("亮星 FWHM 绝对上限"),      "float", False),
    "fwhm_top_factor":       (t("亮星 FWHM 倍数上限"),       "float", False),
    "fwhm_top_n":            (t("亮星取样数"),               "int",   False),
    "star_sigma":            (t("检出灵敏度 (σ)"),           "float", False),
    "star_percentile":       (t("背景百分位"),               "float", False),
    "min_star_area":         (t("最小面积"),                 "int",   False),
    "max_star_area":         (t("最大面积"),                 "int",   False),
    "max_ghost_ratio":       (t("星点重影占比上限"),         "float", False),
    "sat_level":             (t("饱和判定线"),               "float", False),
    "max_sat_ratio":         (t("过曝占比上限"),             "float", False),
    "elongated_ratio":       (t("拉线形状比"),               "float", False),
    "small_elongated_ratio": (t("小星点拉线形状比"),         "float", False),
    "big_elongated_ratio":   (t("大星拉线形状比"),           "float", False),
    "max_elongated_ratio":   (t("拉线占比上限"),             "float", True),
    "trail_pix_sigma":       (t("轨迹选点阈值 (σ)"),         "float", False),
    "trail_min_line_frac":   (t("轨迹最短长度(对角比)"),     "float", False),
    "trail_sig_frac":        (t("轨迹显著占比下限"),         "float", False),
    "trail_sig_mean":        (t("轨迹沿线均值(σ)"),          "float", False),
    "trail_downsample":      (t("轨迹降采样倍数"),           "int",   False),
    "trail_votes":           (t("轨迹 Hough 票数"),          "int",   False),
    "trail_max_gap":         (t("轨迹最大断裂 (px)"),        "int",   False),
    "max_sky_bg":            (t("背景天光上限"),             "float", False),
    "max_water":             (t("水位倍数上限"),             "float", False),
    "max_grad":              (t("坡度倍数上限"),             "float", False),
    "max_lin":               (t("方向性上限"),               "float", False),
    "enable_min_stars":      (t("最少星点数量 · 启用"),      "bool",  False),
    "enable_fwhm_min":       (t("FWHM 下限 · 启用"),         "bool",  False),
    "enable_fwhm_max":       (t("FWHM 上限 · 启用"),         "bool",  False),
    "enable_fwhm_top_abs":   (t("亮星绝对 · 启用"),         "bool",  False),
    "enable_fwhm_top":       (t("亮星相对 · 启用"),         "bool",  False),
    "enable_sat":            (t("过曝占比上限 · 启用"),      "bool",  False),
    "elong":                 (t("拉线检出"),                 "bool",  False),
    "trail":                 (t("轨迹检出"),                 "bool",  False),
    "enable_sky":            (t("背景天光上限 · 启用"),      "bool",  False),
    "enable_water":          (t("水位兜底 · 启用"),          "bool",  False),
    "enable_grad":           (t("不均衡光害 · 启用"),        "bool",  False),
    "enable_lin":            (t("方向性 · 启用"),            "bool",  False),
}

assert set(_SCREEN_SPEC_ATTR) == set(
    _k for _g, _ks in SCREEN_PARAM_GROUPS for _k in _ks), \
    t("SCREEN_PARAM_GROUPS 与 _SCREEN_SPEC_ATTR 的键集合必须一致")

# 参数表：顺序 / 中文名 / 类型 / 是否允许留空。界面与校验**共用这一张表**，
# 不要在页面里另抄一份。
#   「允许留空」两项：fwhm_max（留空 = 关闭上限判据 → None）、
#   max_elongated_ratio（留空 = 不判拉线占比）；其余留空一律视为非法、保存时点名报错。
SCREEN_PARAM_SPECS = tuple(
    (k,) + _SCREEN_SPEC_ATTR[k]
    for _grp, _keys in SCREEN_PARAM_GROUPS for k in _keys)

# 参数键集合：微调（overlay）与写回时用来过滤未知键，出处同参数表。
SCREEN_PARAM_KEYS = frozenset(
    k for _grp, _ks in SCREEN_PARAM_GROUPS for k in _ks)
# 允许留空的键（留空 = 不判该条）。界面校验与数据层清洗共用这一条口径。
SCREEN_BLANK_KEYS = frozenset(
    k for k, _n, _t, _b in SCREEN_PARAM_SPECS if _b)

# --------------------------------------------------------------------------- #
# 判据卡片（v3.0.83）——「哪个开关管哪些参数」的唯一出处
#
# 全局设置页按这张表分卡：**一个判据一张卡**，开关与它管的参数在同一张卡里上下
# 相邻（开关行 → 它控制的参数行）。某档的开关关掉 → 该档那些参数格变灰、不可改
# （值照旧保留，重新打开即恢复）。界面不再把 7 个开关集中到最后一张「判据开关」
# 卡里、跟它们管的参数隔着一整屏。取代了 v3.0.76 的孤儿常量 ELONG_KEYS（它当时
# 只登记了拉线的 3 个参数，且没有任何使用点）。
#
#   (卡片名, ((开关键, (受该开关控制的参数键…)), …), …)
#
# 开关键用**参数表里的键名**（拉线 / 轨迹在表里就叫 elong / trail，引擎侧另由
# SCREEN_ALIAS 翻成 enable_elong / enable_trail）。下面的 assert 锁死覆盖：卡里
# 出现过的键 + 基础卡的键，必须**不重不漏**地等于参数表全集——以后往表里加一行
# 却忘了挂到卡上，导入时就报错，不会再出现「表里有、页面没画」。
# --------------------------------------------------------------------------- #
SCREEN_JUDGE_CARDS = (
    ("stars", t("星点数量"), (("enable_min_stars", ("min_stars",)),)),
    ("fwhm", t("星点尺寸 (FWHM)"), (("enable_fwhm_min", ("fwhm_min",)),
                                 ("enable_fwhm_max", ("fwhm_max",)),
                                 ("enable_fwhm_top_abs", ("fwhm_top_abs",)),
                                 ("enable_fwhm_top", ("fwhm_top_factor",)))),
    ("sat", t("过曝"), (("enable_sat", ("sat_level", "max_sat_ratio")),)),
    ("elong", t("星点拉线"), (("elong", ("elongated_ratio", "small_elongated_ratio",
                                      "big_elongated_ratio",
                                      "max_elongated_ratio")),)),
    ("trail", t("轨迹线"), (("trail", ("trail_pix_sigma", "trail_min_line_frac",
                                    "trail_sig_frac", "trail_sig_mean",
                                    "trail_downsample", "trail_votes",
                                    "trail_max_gap")),)),
    ("sky", t("背景天光"), (("enable_sky", ("max_sky_bg",)),
                        ("enable_water", ("max_water",)))),
    # v3.1.25：不均衡光害 —— 坡度是**主判据**；方向性**只联合坡度**用：仅当坡度
    # 已超本档门槛时，再看方向性决定是否判 BAD（「坡又大又乱」= 1 阶平面也修不掉的
    # 多区域光害，才是真正只能剔的）。单独按方向性判 BAD 会误伤幅度极小、形态驳杂的
    # 干净帧（实测 1005 夜 146 帧全部误伤），故引擎侧刻意不给它独立触发路径。
    ("grad", t("不均衡光害"), (("enable_grad", ("max_grad",)),
                            ("enable_lin", ("max_lin",)))),
)

# 没有判据开关可挂的**检测阈值**（决定「怎么算」，不决定「判不判」）：单独一张卡，
# 卡内参数始终可改、不随任何开关变灰。例如「检出灵敏度」影响的是数出多少颗星，
# 而不是「星点数量偏少」这条判据本身。
SCREEN_BASE_CARD = ("basic", t("星点检测基础"),
                    ("star_sigma", "star_percentile", "min_star_area",
                     "max_star_area", "max_ghost_ratio", "fwhm_top_n"))

# 卡片表展平出来的键集合（供 assert 与界面遍历共用）。
SCREEN_CARD_SWITCH_KEYS = frozenset(
    _sw for _k, _t, _sws in SCREEN_JUDGE_CARDS for _sw, _owns in _sws)
SCREEN_CARD_PARAM_KEYS = frozenset(
    _k for _c, _t, _sws in SCREEN_JUDGE_CARDS for _sw, _owns in _sws for _k in _owns)
SCREEN_BASE_KEYS = frozenset(SCREEN_BASE_CARD[2])
SCREEN_CARD_KEYS = frozenset(
    [_c for _c, _t, _sws in SCREEN_JUDGE_CARDS] + [SCREEN_BASE_CARD[0]])

assert SCREEN_CARD_SWITCH_KEYS | SCREEN_CARD_PARAM_KEYS | SCREEN_BASE_KEYS \
    == SCREEN_PARAM_KEYS, t("判据卡片表与参数表必须键集合一致（不重不漏）")
assert not (SCREEN_CARD_PARAM_KEYS & SCREEN_BASE_KEYS), \
    t("同一个参数不能既挂在判据卡上、又出现在检测基础卡里")
assert not (SCREEN_CARD_SWITCH_KEYS & SCREEN_CARD_PARAM_KEYS), \
    t("开关键与受控参数键不该重叠")

# 页面上的**分区**（v3.0.84）：把上面这些卡按「看什么」归组，界面照它分区渲染。
# 用户口径——「不要平铺铺满整个页面」，靠分区 + 留白节奏做出层次。
# 每行 = (分区键, 区名, 一句话说明, 该区装的卡片键…)。
SCREEN_JUDGE_SECTIONS = (
    ("shape", t("星点形态"), t("星点有多少、多大、圆不圆、有没有拉线"),
     ("stars", "fwhm", "elong", "trail")),
    ("frame", t("画面整体"), t("整幅画面的曝光与背景"), ("sat", "sky", "grad")),
    ("basic", t("检测基础"), t("数星星、判重影的阈值，不分档位"), ("basic",)),
)
_SECTION_CARD_KEYS = [_k for _s, _t, _n, _ks in SCREEN_JUDGE_SECTIONS for _k in _ks]
assert frozenset(_SECTION_CARD_KEYS) == SCREEN_CARD_KEYS, \
    t("分区表与判据卡片表必须键集合一致（有一张卡没归区，或有卡键写错）")
assert len(_SECTION_CARD_KEYS) == len(SCREEN_CARD_KEYS), \
    t("同一张卡只能出现在一个分区里（有卡被挂了两次）")

# 数值合法区间（闭区间；用于 load 时的逐项校验收敛，UI 校验同一口径）。
#   6 个判据开关为 bool，不在此表。
#   形状比两项下限 1.0：1 = 正圆，小于 1 没有物理意义（长轴/短轴之比）。
SCREEN_PARAM_RANGES = {
    "min_stars":            (0, 1000000),
    "fwhm_min":             (0.0, 100.0),
    "fwhm_max":             (0.0, 100.0),
    # 亮星口径的绝对上限（px）：与像元尺度绑定，换设备要重标
    "fwhm_top_abs":         (1.0, 30.0),
    # 亮星口径的相对倍数（对比本组中位），1.0 = 不允许比本组中位更糊
    "fwhm_top_factor":      (1.0, 10.0),
    "fwhm_top_n":           (10, 5000),
    "star_sigma":           (0.1, 100.0),
    "star_percentile":      (0.0, 100.0),
    "min_star_area":        (0, 1000000),
    "max_star_area":        (0, 1000000),
    # 重影占比是「成对星点数 / 总星点数」，数学上不可能超过 1.0
    "max_ghost_ratio":      (0.0, 1.0),
    "sat_level":            (0.01, 1.0),
    "max_sat_ratio":        (0.0, 1.0),
    "elongated_ratio":      (1.0, 10.0),
    "small_elongated_ratio": (1.0, 10.0),
    "big_elongated_ratio":  (1.0, 10.0),
    "max_elongated_ratio":  (0.0, 1.0),
    "trail_pix_sigma":      (0.1, 100.0),
    "trail_min_line_frac":  (0.0, 1.0),
    "trail_sig_frac":       (0.0, 1.0),
    "trail_sig_mean":       (0.0, 100.0),
    "trail_downsample":     (1, 1000),
    "trail_votes":          (1, 1000000),
    "trail_max_gap":        (0, 1000000),
    "max_sky_bg":           (0.0, 10.0),
    # v3.1.25：水位 / 坡度是「相对本批全体帧中位数的倍数」，下限 1.0 —— 小于 1 会把
    # 中位数以下的帧也判 BAD，没有物理意义；方向性是无量纲比值，0~10 足够。
    "max_water":            (1.0, 10.0),
    "max_grad":             (1.0, 10.0),
    "max_lin":              (0.0, 10.0),
}

_SCREEN_DROP = object()      # 「非法，丢弃」哨兵：不能与合法的 None（关闭上限）混用

# key → spec 的索引（避免每次取值都重建 dict）
_SCREEN_SPEC_BY_KEY = dict((s[0], s) for s in SCREEN_PARAM_SPECS)


def _coerce_screen_value(key, value):
    """把单个参数值收敛为合法值；非法返回 _SCREEN_DROP。

    只认 SCREEN_PARAM_SPECS 里登记过的 key，未知 key 一律丢弃——这样手改坏了
    配置文件也不会把脏键带进引擎参数。
    """
    spec = _SCREEN_SPEC_BY_KEY.get(key)
    if spec is None:
        return _SCREEN_DROP
    kind = spec[2]
    if kind == "bool":
        return bool(value) if isinstance(value, bool) else _SCREEN_DROP
    # JSON 里 null → Python None：只有允许留空的项能接住
    if value is None:
        return None if spec[3] else _SCREEN_DROP
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return _SCREEN_DROP
    lo, hi = SCREEN_PARAM_RANGES.get(key, (None, None))
    if kind == "int":
        if float(value) != int(value):          # 3.5 不是合法整数
            return _SCREEN_DROP
        value = int(value)
    else:
        value = float(value)
    if lo is not None and value < lo:
        return _SCREEN_DROP
    if hi is not None and value > hi:
        return _SCREEN_DROP
    return value


def clean_screen_overrides(raw):
    """清洗「用户自定义值」结构，只留合法项：{档位或 global: {key: value}}。

    - 非 dict / 未知档位 / 未知参数键 → 丢弃；
    - 非法值 → 丢弃（回退内置默认）；
    - 交叉校验：合并后 fwhm_min > fwhm_max 时，把该档上下限的覆盖**一起退回**
      默认（只丢上限没用：冲突也可能来自「只改下限」+「默认上限」）。

    v3.1.110：允许 `global` 段（三档共用的检测基础项），其余档位段里若还残留
    这几个键（旧版本写下的），一律**丢弃**——它们的唯一出处已改成 global 段，
    留着会让「同一个键两处生效」的歧义重现。

    v3.1.158：但丢弃前先**迁移**——文件里没有 global 段（v3.1.110 之前的存档）
    时，把档位段里的那几个值抬进 global 段，按「适中 → 严格 → 粗略」取第一份。
    改前这段迁移写在 `screen_globals()` 里，可那份数据已经过本函数清洗、键早被
    丢掉，等于从来没生效；用户存过的灵敏度 / 背景分位在升级后直接变回出厂值。
    """
    out = {}
    if not isinstance(raw, dict):
        return out
    # 有没有显式 global 段：有就以它为准，档位段里的残留不再抬上来
    has_global = isinstance(raw.get(SCREEN_GLOBAL_SECTION), dict)
    lifted = {}                              # {档位: {共用键: 值}}，旧格式残留
    for level, items in raw.items():
        if level != SCREEN_GLOBAL_SECTION and level not in SCREEN_LEVELS:
            continue
        if not isinstance(items, dict):
            continue
        clean = {}
        for k, v in items.items():
            if level != SCREEN_GLOBAL_SECTION and k in SCREEN_GLOBAL_KEYS:
                if not has_global:
                    got = _coerce_screen_value(k, v)
                    if got is not _SCREEN_DROP:
                        lifted.setdefault(level, {})[k] = got
                continue                     # 唯一出口是 global 段
            got = _coerce_screen_value(k, v)
            if got is not _SCREEN_DROP:
                clean[k] = got
        if level == SCREEN_GLOBAL_SECTION:
            clean = dict((k, v) for k, v in clean.items()
                         if k in SCREEN_GLOBAL_KEYS)
            if clean:
                out[SCREEN_GLOBAL_SECTION] = clean
            continue
        # 交叉校验要拿「合并后的有效值」比，否则默认的 fwhm_max 可能漏检：
        # 只改下限、与**默认上限**冲突时，只丢上限覆盖是没用的（clean 里本来
        # 就没有上限），合并后依然 min > max。所以冲突时把这一对的上下限覆盖
        # **一起退回默认**——落盘后的生效值永远合法（R4：非法一律回退默认）。
        eff = dict(SCREEN_PRESETS_DEFAULT.get(level, {}))
        eff.update(clean)
        if eff.get("fwhm_max") is not None and eff.get("fwhm_min") is not None \
                and eff["fwhm_min"] > eff["fwhm_max"]:
            clean.pop("fwhm_min", None)
            clean.pop("fwhm_max", None)
        if clean:
            out[level] = clean
    if not has_global and lifted:
        # 「适中 → 严格 → 粗略」：后面的 update 覆盖前面的，所以倒着叠，适中优先
        merged = {}
        for lv in ("coarse", "strict", "balanced"):
            merged.update(lifted.get(lv, {}))
        if merged:
            out[SCREEN_GLOBAL_SECTION] = merged
    return out


def screen_presets():
    """用户自定义覆盖（只含与内置默认不同的项）。每次都读盘，保证多窗口一致。

    文件不存在 / 损坏 / 无权限 → 返回 {}（等同「全部用内置默认」），
    绝不因配置坏掉而让程序起不来。
    兼容两种格式：带外层 `screen_presets` 包装的（本程序写出的），
    以及直接就是 {档位: {...}} 的裸格式（手写/早期版本）。
    """
    try:
        with open(screen_presets_path(), "r", encoding="utf-8") as f:
            raw = json.load(f)
        if isinstance(raw, dict) and isinstance(raw.get("screen_presets"), dict):
            raw = raw["screen_presets"]
        return clean_screen_overrides(raw)
    except Exception:
        return {}


def screen_globals():
    """三档共用的「检测基础」参数（v3.1.110）：内置默认 ← 用户全局段。

    迁移：旧版把这几项**存在每个档位里**（三档同值）。文件里没有 `global` 段时，
    按「适中 → 严格 → 粗略」的顺序取第一份找到的值——用户当初三档都改成了 1.3，
    这样升级后立刻沿用，不用他再填一遍。取到就当已迁移，写回由下一次保存完成。
    """
    out = dict(SCREEN_GLOBAL_DEFAULTS)
    data = screen_presets()
    g = data.get(SCREEN_GLOBAL_SECTION)
    if isinstance(g, dict):
        out.update(dict((k, v) for k, v in g.items() if k in SCREEN_GLOBAL_KEYS))
        return out
    for lv in ("balanced", "strict", "coarse"):
        items = data.get(lv) or {}
        picked = dict((k, v) for k, v in items.items() if k in SCREEN_GLOBAL_KEYS)
        if picked:
            out.update(picked)
            break
    return out


def set_screen_global(key, value):
    """改一项全局检测参数并落盘（v3.1.110，筛选页直接改就用它）。

    只接受 `SCREEN_GLOBAL_KEYS` 里的键；非法值 / 越界值一律不写，返回 False。
    与 `save_screen_presets` 共用同一套清洗与原子写，不另造一条落盘路径。
    """
    if key not in SCREEN_GLOBAL_KEYS:
        return False
    got = _coerce_screen_value(key, value)
    if got is _SCREEN_DROP:
        return False
    cur = screen_globals()
    cur[key] = got
    data = dict((lv, dict(screen_params(lv))) for lv in SCREEN_LEVELS)
    data[SCREEN_GLOBAL_SECTION] = cur
    return save_screen_presets(data)


def screen_params(level):
    """返回某档位的**生效**筛选参数（内置默认 ← 用户自定义覆盖 ← 全局检测项）。

    缺省/未知档位回退适中。这是引擎侧唯一入口——`filter_params_for_project`
    通过它拿值，所以用户在齿轮弹框里改完立刻生效，无需改流水线代码。

    v3.1.110：最后再叠一层 `screen_globals()`——检测基础三项（灵敏度 / 背景分位 /
    面积上下限）不属于任何档位，三档拿到的是同一份值。
    """
    base = dict(SCREEN_PRESETS_DEFAULT.get(level)
                or SCREEN_PRESETS_DEFAULT["balanced"])
    base.update(screen_presets().get(level, {}))
    base.update(screen_globals())
    return base


def screen_presets_effective():
    """三档的生效值（弹框初始化用）：{level: {key: value}}。"""
    return dict((lv, screen_params(lv)) for lv in SCREEN_LEVELS)
def screen_presets_path():
    """三档筛选参数的用户自定义文件（v3.0.34）。"""
    return os.path.join(config_dir(), SCREEN_FILENAME)


def save_screen_presets(data):
    """原子写「三档筛选参数自定义值」。data 为 {level: {key: value}} 的**生效值**。

    只落盘**与内置默认不同**的项——这样内置默认以后还能继续演进，用户没动过的
    参数会自动跟上，不会被一份全量快照永久锁死。非法键值由 clean_screen_overrides
    丢弃；清洗后为空则删除该文件（等价于「全部恢复默认」）。
    """
    try:
        os.makedirs(config_dir(), exist_ok=True)
        # v3.1.158：这次写入没提 global 段，就沿用磁盘上已有的那份。写入方
        # （「微调写回全局该档」等）只关心档位，不能因为没点名就把用户存过的
        # 灵敏度 / 背景分位 / 面积上下限 / 重影上限**整段删掉**——删掉后读回
        # 就是出厂默认值（用户 2026-11-05：「改任意参数，星点检测阈值跳回默认」）。
        if isinstance(data, dict) and SCREEN_GLOBAL_SECTION not in data:
            prev = screen_presets().get(SCREEN_GLOBAL_SECTION)
            if prev:
                data = dict(data)
                data[SCREEN_GLOBAL_SECTION] = dict(prev)
        clean = clean_screen_overrides(data)
        diff = {}
        for level, items in clean.items():
            default = (SCREEN_GLOBAL_DEFAULTS if level == SCREEN_GLOBAL_SECTION
                       else SCREEN_PRESETS_DEFAULT.get(level, {}))
            d = dict((k, v) for k, v in items.items() if default.get(k) != v)
            if d:
                diff[level] = d
        path = screen_presets_path()
        if not diff:
            # 全部等于默认 → 不留空壳文件，下次改动才是「真·自定义」
            if os.path.exists(path):
                os.remove(path)
            return True
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"schema_version": LIB_SCHEMA, "screen_presets": diff},
                      f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
        return True
    except Exception:
        return False


def reset_screen_presets():
    """把三档筛选参数恢复为内置默认（删掉自定义文件）。"""
    try:
        path = screen_presets_path()
        if os.path.exists(path):
            os.remove(path)
        return True
    except Exception:
        return False


# --------------------------------------------------------------------------- #
# 全局「性能」设置（v3.1.11 并行档位 / GPU；v3.1.24 增内存预算）—— **所有项目共用**
# --------------------------------------------------------------------------- #
# 为什么搬到全局：这两项与「哪颗星、哪几帧」毫无关系，只跟本机算力有关。原先它们
# 存在**每个项目**的 process 段里（详情页「处理」卡上各一个下拉），于是每建一个
# 项目都要重设一遍；而③堆栈页另有一份同名控件（存 config.json 的 stack 段）——
# 同一件事三处存在、改一处另一处不知道。
# v3.1.11 起唯一出口就是这里（落 `config_dir()/settings.json` 的 `perf` 段）：
# 详情页不再提供入口，一键执行也只读这一份（见 pipeline_runner.stack_params_for_project）。
SETTINGS_PERF_SECTION = "perf"
DEFAULT_PERF_PARALLEL = "balanced"      # = PAR_VALUES 里的默认档
DEFAULT_PERF_GPU = "auto"               # = GPU_VALUES 里的默认档
DEFAULT_PERF_MEM = "auto"               # = MEM_PCT_VALUES 里的默认档（引擎默认 90%）
DEFAULT_PERF_WORKERS = 0                # 「自定义」档之外的进程数恒为 0（按档位自动）

_PERF_PARALLEL_KEY = "parallel"
_PERF_GPU_KEY = "gpu"
_PERF_MEM_KEY = "mem_pct"               # 内存预算百分比档位；key 里的 % 不进 JSON
_PERF_WORKERS_KEY = "workers"           # 「自定义」档的进程数（1..逻辑核）


def _norm_perf_choice(v, table, default):
    """把读到的值夹进合法取值表（非法 / 空 / 未设置 → 回默认）。"""
    return v if v in table else default


def _norm_perf_workers(v):
    """并行进程数：0 或 1..64 的整数；其它一律回 0（= 按档位自动）。"""
    try:
        n = int(v)
    except (TypeError, ValueError):
        return DEFAULT_PERF_WORKERS
    return n if 1 <= n <= 64 else DEFAULT_PERF_WORKERS


def mem_frac_of(pct):
    """内存预算档位 → 引擎 `auto_mem_budget_mb(frac=...)` 的比例；"auto" → None。

    界面只认 MEM_PCT_VALUES 里的档；非法值一律回 None（= 引擎默认 90%）。
    """
    if pct in MEM_PCT_VALUES and pct != "auto":
        try:
            return int(pct) / 100.0
        except (TypeError, ValueError):
            return None
    return None


def perf_settings():
    """取全局性能设置 → `(parallel, workers, mem_pct, gpu)`，各自回默认。

    分别是：并行档位（`PAR_VALUES`）/ 自定义进程数（0=按档位自动）/
    内存预算百分比档（`MEM_PCT_VALUES`，换算见 `mem_frac_of`）/ GPU 档。

    这是这几项**唯一**的读取入口：没写过 / 读坏 / 值不合法一律回默认。
    """
    d = load_settings().get(SETTINGS_PERF_SECTION)
    d = d if isinstance(d, dict) else {}
    return (_norm_perf_choice(d.get(_PERF_PARALLEL_KEY), PAR_VALUES,
                              DEFAULT_PERF_PARALLEL),
            _norm_perf_workers(d.get(_PERF_WORKERS_KEY)),
            _norm_perf_choice(d.get(_PERF_MEM_KEY), MEM_PCT_VALUES,
                              DEFAULT_PERF_MEM),
            _norm_perf_choice(d.get(_PERF_GPU_KEY), GPU_VALUES, DEFAULT_PERF_GPU))


def set_perf_settings(parallel=None, workers=None, mem_pct=None, gpu=None):
    """写全局性能设置。某一项传 None = 删掉该项、回默认。

    返回是否写入成功（False = 配置目录不可写）。
    """
    data = load_settings()
    d = data.get(SETTINGS_PERF_SECTION)
    d = dict(d) if isinstance(d, dict) else {}
    if parallel is None:
        d.pop(_PERF_PARALLEL_KEY, None)
    else:
        d[_PERF_PARALLEL_KEY] = _norm_perf_choice(parallel, PAR_VALUES,
                                                  DEFAULT_PERF_PARALLEL)
    if workers is None:
        d.pop(_PERF_WORKERS_KEY, None)
    else:
        d[_PERF_WORKERS_KEY] = _norm_perf_workers(workers)
    if mem_pct is None:
        d.pop(_PERF_MEM_KEY, None)
    else:
        d[_PERF_MEM_KEY] = _norm_perf_choice(mem_pct, MEM_PCT_VALUES,
                                             DEFAULT_PERF_MEM)
    if gpu is None:
        d.pop(_PERF_GPU_KEY, None)
    else:
        d[_PERF_GPU_KEY] = _norm_perf_choice(gpu, GPU_VALUES, DEFAULT_PERF_GPU)
    if d:
        data[SETTINGS_PERF_SECTION] = d
    else:
        data.pop(SETTINGS_PERF_SECTION, None)
    return save_settings(data)


# --------------------------------------------------------------------------- #
# 全局堆栈对齐参数（v3.1.59）：settings.json 的 `stack` 段，所有项目共用。
# 默认值与引擎 astro_stack.DEFAULTS 一致；界面未设置 / 读坏一律回默认。
# --------------------------------------------------------------------------- #

# 默认值（与引擎 DEFAULTS 对齐；改这里必须同步 astro_stack.py）
ALIGN_DEFAULTS = {
    "max_rot_deg": 15.0,     # 允许的最大旋转角（度）—— 跨夜长焦距场旋常超 8°
    "max_stars": 400,        # 每帧参与匹配的星点数上限 —— 空间覆盖更均匀
    "local_warp": True,      # 残差场局部修正（治星点被抹开的根本项）
    "quality_filter": True,  # 对齐质量筛选（剔除残差超标的脏帧）
    "refine": False,         # 迭代精修（RANSAC 内部已有 LM 精修，默认关）
    "demosaic_quality": False,  # v1.31.18：默认关 ＝ OpenCV 双线性。MHC 与 Lanczos4 一起
                                #   时会在亮星边缘叠出黑点（实测关掉后 54 → 0）；开 = MHC 5x5
    "warp_interp": "linear",    # v1.31.17：对齐重采样默认改回双线性（Lanczos4 在
                                #   3.7″/px 粗采样上会把亮星边缘锐出过冲黑点、加重方块感）
}
ALIGN_MAX_ROT_MIN, ALIGN_MAX_ROT_MAX = 1.0, 45.0
ALIGN_MAX_STARS_MIN, ALIGN_MAX_STARS_MAX = 50, 5000
ALIGN_WARP_INTERP = ("lanczos4", "linear")


def _norm_align_rot(v):
    """旋转上限清洗：float，夹到 [1, 45]；非法 → 默认。"""
    try:
        x = float(v)
    except (TypeError, ValueError):
        return ALIGN_DEFAULTS["max_rot_deg"]
    if x != x or x in (float("inf"), float("-inf")):
        return ALIGN_DEFAULTS["max_rot_deg"]
    return max(ALIGN_MAX_ROT_MIN, min(ALIGN_MAX_ROT_MAX, x))


def _norm_align_stars(v):
    """星点数上限清洗：int，夹到 [50, 5000]；非法 → 默认。"""
    try:
        n = int(float(str(v).strip()))
    except (TypeError, ValueError):
        return ALIGN_DEFAULTS["max_stars"]
    return max(ALIGN_MAX_STARS_MIN, min(ALIGN_MAX_STARS_MAX, n))


def _norm_align_bool(v, key):
    """开关清洗：bool；None（未设置）→ 默认，其余按真值。"""
    if v is None:
        return ALIGN_DEFAULTS[key]
    return bool(v)


def _norm_align_warp(v):
    """重采样插值清洗：只认 lanczos4 / linear；其它（含未设置）→ 默认。"""
    s = str(v or "").strip().lower()
    return s if s in ALIGN_WARP_INTERP else ALIGN_DEFAULTS["warp_interp"]


def align_settings():
    """取全局堆栈对齐参数 → dict（键见 ALIGN_DEFAULTS）。

    这是这几项**唯一**的读取入口：没写过 / 读坏 / 值不合法一律回默认。
    """
    st = load_settings().get("stack")
    st = st if isinstance(st, dict) else {}
    return {
        "max_rot_deg": _norm_align_rot(st.get(SETTINGS_ALIGN_MAX_ROT_DEG)),
        "max_stars": _norm_align_stars(st.get(SETTINGS_ALIGN_MAX_STARS)),
        "local_warp": _norm_align_bool(st.get(SETTINGS_ALIGN_LOCAL_WARP), "local_warp"),
        "quality_filter": _norm_align_bool(
            st.get(SETTINGS_ALIGN_QUALITY_FILTER), "quality_filter"),
        "refine": _norm_align_bool(st.get(SETTINGS_ALIGN_REFINE), "refine"),
        "demosaic_quality": _norm_align_bool(
            st.get(SETTINGS_DEMOSAIC_QUALITY), "demosaic_quality"),
        "warp_interp": _norm_align_warp(st.get(SETTINGS_WARP_INTERP)),
    }


def set_align_settings(max_rot_deg=None, max_stars=None, local_warp=None,
                       quality_filter=None, refine=None,
                       demosaic_quality=None, warp_interp=None):
    """写全局堆栈对齐参数。某一项传 None = 删掉该项、回默认。

    返回是否写入成功（False = 配置目录不可写）。
    """
    data = load_settings()
    st = data.get("stack")
    st = dict(st) if isinstance(st, dict) else {}
    if max_rot_deg is None:
        st.pop(SETTINGS_ALIGN_MAX_ROT_DEG, None)
    else:
        st[SETTINGS_ALIGN_MAX_ROT_DEG] = _norm_align_rot(max_rot_deg)
    if max_stars is None:
        st.pop(SETTINGS_ALIGN_MAX_STARS, None)
    else:
        st[SETTINGS_ALIGN_MAX_STARS] = _norm_align_stars(max_stars)
    if local_warp is None:
        st.pop(SETTINGS_ALIGN_LOCAL_WARP, None)
    else:
        st[SETTINGS_ALIGN_LOCAL_WARP] = bool(local_warp)
    if quality_filter is None:
        st.pop(SETTINGS_ALIGN_QUALITY_FILTER, None)
    else:
        st[SETTINGS_ALIGN_QUALITY_FILTER] = bool(quality_filter)
    if refine is None:
        st.pop(SETTINGS_ALIGN_REFINE, None)
    else:
        st[SETTINGS_ALIGN_REFINE] = bool(refine)
    if demosaic_quality is None:
        st.pop(SETTINGS_DEMOSAIC_QUALITY, None)
    else:
        st[SETTINGS_DEMOSAIC_QUALITY] = bool(demosaic_quality)
    if warp_interp is None:
        st.pop(SETTINGS_WARP_INTERP, None)
    else:
        st[SETTINGS_WARP_INTERP] = _norm_align_warp(warp_interp)
    if st:
        data["stack"] = st
    else:
        data.pop("stack", None)
    return save_settings(data)
