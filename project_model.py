#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""AstroImageFilter · 项目库数据层（v3.0.11 新增）

职责：项目列表的读写、默认模板、字段补齐、统计计算、封面缓存路径。
只做数据，不含任何 Qt 依赖——界面层在 `project_lib_qt.py`。

存储位置
--------
`config_dir()/projects.json`，与 `config.json` 同目录：
Windows `%APPDATA%\\AstroImageFilter\\projects.json`，
自检时由环境变量 `ASTRO_FILTER_CONFIG_DIR` 隔离（与 config.json 同一套规则）。

设计约束（沿用项目铁律）
------------------------
- R4：键名与取值口径**只增不改**；读盘时逐项补齐缺失键，缺失/非法一律回退默认值，
  非法值不写盘。
- R10：与堆栈页口径一致——下面 STACK_* / REF_* 等取值表与 `stack_page_qt.py`
  的取值表**逐项相同**（这里独立定义一份，避免界面数据层反向依赖重型页面模块）。

修订记录
--------
v3.0.57 2026-10-03  新建项目默认「不分段」+「使用暗平」按帧组自动判断（用户要求）：
  1. `default_project()` 的 process.seg 由 SEG_TEXTS[0]（只堆最大段）改为
     **SEG_TEXTS[-1]（不分段：全部帧一起叠加）**——新建项目默认先把全部帧叠
     在一起，要按段出图再自己改；
  2. calib.use_flat_dark 默认 True → **False**（只有亮场时不该开），真值由
     新建项目首次扫描后的 `auto_use_flat_dark()` 决定；
  3. 新增 `auto_use_flat_dark(proj)` + 常量 `AUTO_FLATDARK_KINDS`：
     帧组里存在 dark（暗场）或 flatdark（暗平）任一种 → True，否则 False。
     纯数据、无 Qt 依赖（与 auto_cover 同层）；
  4. `normalize_project()` 里 seg 非法值回退仍是 SEG_TEXTS[0]——**只改新建默认、
     不改既有数据**，旧项目的合法取值一律不动。

v3.0.54 2026-10-03  封面清晰度：落盘缩略图 240×320 → **480×640**（用户「分辨率很低」）：
  1. 尺寸才是主因——界面 `COVER_W×COVER_H`(240×320) 是**布局基准**，而 v3.0.44 起
     中心卡会按 `k=min(2.0, h/560)` 放大，4K 全屏实际要 480×640，240×320 等于放大
     2 倍（实测锐度 4.6 vs 223）。落盘尺寸必须按**显示上限**定；
  2. 新增 `jpeg_size()`：纯 Python 读 JPEG SOF 头取尺寸（数据层不依赖 Qt）；
  3. `cover_file_valid()` 增加**尺寸校验**，不足 480×640 即判失效 → 旧封面自动
     后台重建；尺寸读不出来时判为有效（避免反复重建）。

v3.0.51 2026-10-02  移除「指定段号」策略与 `seg_no` 参数（用户点名删除）：
  1. `SEG_TEXTS` 由 4 项减为 3 项（删「指定段号」）——索引含义已变，调用方
     一律改用末项 `SEG_TEXTS[-1]` 判定「不分段」，不再依赖硬编码索引 3；
  2. `default_project()` 的 process 模板删掉 `seg_no`（不再产出该字段）；
  3. 旧项目兼容：`normalize_project()` 里 `seg not in SEG_TEXTS` 的回退不变，
     原选「指定段号」的项目自动回退为「只堆最大段（推荐）」；已存的 `seg_no`
     字段**不清理、也不再读取**（只增不改，不动用户数据）。

v3.0.50 2026-10-02  **堆栈结果信息文件**（配套界面层库首页信息行改造）：
  1. 新增 `{输出目录}/stack_result.json`：一键自动处理成功时落盘，记
     version / project_id / finished / frame_count / stack_seconds / frames /
     outputs。写 .tmp 再 os.replace，写坏不留半个 JSON；
  2. 新增纯数据层函数（无 Qt 依赖，可后台线程直接调）：
     `stack_result_path()` / `frame_exposure_map()` /
     `stack_integration_seconds()` / `save_stack_result()` /
     `load_stack_result()`（带 mtime 缓存，翻页不重复读盘）/
     `new_material_frames()`（当前帧组里上次堆栈之后新加入的亮帧）；
  3. 新增常量 `STACK_RESULT_NAME` / `STACK_RESULT_VERSION=1`。
     为什么**落盘而不塞进 projects.json**：上百条帧路径会让每次存/取项目库都变重，
     而它本质是产物元数据，跟产物放一起最自然，也便于用户直接查看或手工删除。

v3.0.49 2026-10-02  封面缩略图**落盘**配套（生成与显示都在界面层 `project_lib_qt.py`，
  本文件只提供数据层支撑）：
  1. 新增项目字段 `cover_file`（生成的缩略图文件）/ `cover_origin`（来源）/
     `cover_error`（失败原因），`normalize_project()` 自动补齐旧项目并统一成
     字符串；
  2. `auto_cover()` 优先级**重排为 手动指定 > 成片导出 > 堆栈成品**——原实现把
     「手动指定」放在末位，用户自己挑的封面会被输出目录里的成片盖住；手动命中
     时提前返回，连输出目录都不扫；
  3. 新增 `ensure_cover_dir()` / `safe_filename()`（清洗 Windows 9 个非法字符、
     去尾部点下划线、空名回退 `project`）/ `cover_file_path_for()`（文件名=项目名，
     重名加 `_2`；**本项目自己的旧封面文件复用不递增**）/ `cover_file_valid()`；
  4. 新增常量 `COVER_FILE_EXT=".jpg"` / `COVER_FILE_W=240` / `COVER_FILE_H=320`，
     与界面 `COVER_W×COVER_H` 同一口径（界面层引用本处，避免两处打架）。

v3.0.39 2026-10-02  自动带出的名字剥掉**下划线后缀**（用户要求：文件夹名 / 设备名里
                    的 `_sub` 之类尾巴不要带进项目名与设备名）：
                    ① 新增 `NAME_SUFFIXES`（已知帧类型 / 处理状态后缀集合）与
                      `strip_name_suffix(name, strip_short=False)`：只剥**最后一段**、
                      大小写不敏感、只认已知后缀——避免把 `M42_窄带_SHO` 砍成
                      `M42_窄带`、`ASI2600MM_Pro` 砍成 `ASI2600MM`；
                    ② `strip_short=True`（设备名专用）额外剥纯数字与 ≤3 个 ASCII
                      字母的短段，但**排除 Title case**（Pro/Max/Mini 是型号词），
                      且限定 ASCII 字母以免误剥中文尾段；
                    ③ `probe_device_name` 返回值先过一遍清洗（strip_short=True），
                      于是 `INSTRUME='ZWO Seestar S50_sub'` → `ZWO Seestar S50`。
v3.0.38 2026-10-02  新建项目「探设备型号」的两个底层工具（界面层 NewProjectDialog 用）：
                    ① `find_first_fits(root)`：递归找素材目录里的第一个 FITS
                       （.fits/.fit/.fts），只 stat 不读内容，带 50000 条上限——
                       用户指到磁盘根目录时不会把对话框卡死；目录内按名排序、
                       子目录按名排序，同一个素材目录每次探到的都是同一文件。
                    ② `probe_device_name(root)`：读那一个文件的头，按
                       INSTRUME → TELESCOP → CAMERA 取第一个非空值
                       （`FITS_DEVICE_KEYS`）；复用已有的 read_fits_cards /
                       _hdr_str，只读头块不碰像素。探不到（没 FITS / 没这几个键 /
                       坏头）一律返回 ""，由调用方决定留空——「拍摄设备名称」
                       自此不再是必填项。
v3.0.36 2026-10-02  三档筛选参数补上**拉线判据**四项：
                    ① 新增 elong（拉线检出总开关）/ elongated_ratio（拉线形状比）/
                       small_elongated_ratio（小星点拉线形状比）/
                       max_elongated_ratio（拉线占比上限），三档字典与
                       SCREEN_PARAM_SPECS 同步；
                    ② 内置默认：严格 1.8/1.4/0.02、适中 2.2/1.6/0.05（＝引擎基准值，
                       老用户行为不变）、粗略 2.8/2.0/0.12；elong 开关严格/适中开、
                       粗略关（与既有 trail 的档位语义一致）；
                    ③ filter_params_for_project() 覆盖循环加三项，并映射
                       enable_elong —— **漏了这步就等于白改**（引擎一直吃 base 的
                       2.2/1.6/0.05，改不到）；
                    ④ max_elongated_ratio 留空 = 不判占比：引擎该判据没有独立开关，
                       占比 n_elongated/n_stars 数学上不可能 > 1.0，用 1.0 作哨兵值；
                    ⑤ 新增 ELONG_KEYS 常量（界面层据此做开关联动显隐）。
v3.0.34 2026-10-02  三档筛选参数改为「内置默认 + 用户自定义」：SCREEN_PRESETS
                    定位为出厂基准（另加只读快照 SCREEN_PRESETS_DEFAULT），
                    新增 SCREEN_FILENAME / screen_presets_path() /
                    screen_presets() / save_screen_presets() /
                    reset_screen_presets() / screen_presets_effective() /
                    SCREEN_PARAM_SPECS / SCREEN_PARAM_RANGES /
                    clean_screen_overrides()；screen_params() 改为合并生效。
                    落盘只存「与内置默认不同的项」（原子写；全等于默认则删文件），
                    于是内置默认后续演进时用户没动过的参数会自动跟上。
                    非法键值/非法值/越界一律丢弃回退默认，坏文件不炸程序。
                    filter_params_for_project() 与流水线**一行未改**即自动生效。
v3.0.24 2026-10-01  ① 后台执行器参数构造：新增 base_filter_params()（与
                    PARAM_GROUPS 默认值一致，_selftest_3022 有一致性断言）与
                    filter_params_for_project()（筛选三档 → 引擎参数）。
                    ② new_id() 补 uuid 随机后缀——旧秒级时间戳在同一秒连续新建
                    项目时 id 冲突，队列按 id 匹配（cancel/position_of）会误伤。
v3.0.23 2026-09-30  Kappa 数据层统一清洗：新增 norm_kappa()（旧两档 "3.0,2.5"
                    取首段、整数去尾 ".0"、非法回退 "3"），并挂入
                    normalize_project()——load_library / save_library 时对全部
                    项目的 process.kappa / kappa_iters 就地修正，根治旧库数据
                    在详情页复现旧默认值的问题。
v3.0.14 2026-09-30  ① 处理页「筛选参数」三档：新增 SCREEN_LEVELS /
                    SCREEN_PRESETS（严格 / 适中 / 粗略，按识别引擎口径填值）与
                    screen_params()；default_project 的 process 加 screen=balanced、
                    sky_norm 默认 True（原 False）。
                    ② 帧组自动扫描：新增 read_fits_cards / is_stacked / scan_frames
                    及一众 detect_* 助手——递归扫素材目录、读 FITS 头识别
                    类型/滤镜/曝光/拍摄时间/增益/温度、忽略已堆栈帧、按
                    (日期,类型,滤镜,曝光) 分组并返回带 frames 逐帧清单的 sessions。
                    ③ normalize 补齐 screen（缺省 balanced）、sky_norm（缺省 True）、
                    session.frames（缺省 []）。
v3.0.13 2026-09-30  ① 器材预设：新建项目默认套用 gear_presets 的默认机型
                    （ZWO Seestar S30 Pro），gear 新增 `sensor` 键（只增不改）；
                    ② 封面：新增 auto_cover()——自动优先用「成片导出图 > 堆栈
                    成品图」，其次手动指定，最后程序化占位。
v3.0.11 2026-09-30  首次加入：项目库（管理多个深空拍摄项目及其配置）。
"""

import copy
import json
import os
import re
import sys
import time
from collections import Counter

import gear_presets as gp

PROJECTS_FILENAME = "projects.json"
SCREEN_FILENAME = "screen_presets.json"    # v3.0.34：三档筛选参数自定义值
LIB_SCHEMA = 1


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
    return {
        "min_stars": 30, "fwhm_min": 1.5, "fwhm_max": 6.0,
        "star_sigma": 5.0, "star_percentile": 99.0,
        "min_star_area": 6, "max_star_area": 2000,
        "sat_level": 0.95, "max_sat_ratio": 0.0005,
        "elongated_ratio": 2.2, "small_elongated_ratio": 1.6,
        "max_elongated_ratio": 0.05,
        "trail_pix_sigma": 2.5, "trail_min_line_frac": 0.35,
        "trail_sig_frac": 0.50, "trail_sig_mean": 1.2,
        "trail_downsample": 2, "trail_votes": 100, "trail_max_gap": 60,
        "max_sky_bg": 0.30,
        "enable_min_stars": True, "enable_fwhm_min": True, "enable_fwhm_max": True,
        "enable_sat": True, "enable_elong": True, "enable_trail": True,
        "enable_sky": True,
    }


def filter_params_for_project(proc):
    """由项目 process 配置生成识别引擎参数（v3.0.24 后台执行器用）。

    以 base_filter_params() 为底，用筛选三档预设（strict/balanced/coarse）
    覆盖各项阈值；fwhm_max=None 的档位关闭上限判据；
    trail / elong 两个布尔档位映射 enable_trail / enable_elong。
    """
    p = base_filter_params()
    preset = screen_params((proc or {}).get("screen", "balanced"))
    for k in ("min_stars", "fwhm_min", "star_sigma", "sat_level",
              "max_sat_ratio", "elongated_ratio", "small_elongated_ratio",
              "trail_sig_frac"):
        if preset.get(k) is not None:
            p[k] = preset[k]
    if preset.get("fwhm_max") is None:
        p["enable_fwhm_max"] = False
    else:
        p["fwhm_max"] = preset["fwhm_max"]
        p["enable_fwhm_max"] = True
    # 「拉线占比上限」留空 = 不判占比。引擎里这一条判据没有独立开关（只有
    # enable_elong），而占比 n_elongated/n_stars 数学上不可能 > 1.0，所以拿
    # 1.0 当哨兵值即可永不触发——不改引擎、也不与用户手动填 1.0 冲突。
    p["max_elongated_ratio"] = 1.0 \
        if preset.get("max_elongated_ratio") is None \
        else preset["max_elongated_ratio"]
    p["enable_trail"] = bool(preset.get("trail", True))
    p["enable_elong"] = bool(preset.get("elong", True))
    for k in ("min_stars", "min_star_area", "max_star_area"):
        p[k] = int(p[k])
    return p


# --------------------------------------------------------------------------- #
# 取值表（与 stack_page_qt.py 逐项一致，勿自创）
# --------------------------------------------------------------------------- #
CANVAS_VALUES = {"min": "最小化：全体帧公共交集（推荐）",
                 "cog": "重心：对准数据重心并避开未覆盖角（画幅更大）",
                 "max": "最大化：全体帧并集（画幅最大）"}
STACK_VALUES = {"kappa": "Kappa-Sigma", "mean": "均值", "median": "中位数"}
REF_VALUES = {"best": "星点最多", "cover": "覆盖优先", "first": "首帧",
              "middle": "中间帧", "manual": "手动指定"}
PAR_VALUES = {"eco": "省电（单进程）", "balanced": "均衡（推荐）",
              "aggressive": "激进（最快）"}
GPU_VALUES = {"auto": "自动", "force": "强制", "off": "关闭"}
ALIGN_STRGY_VALUES = {"chain": "链式（默认）", "parallel": "并行"}
ALIGN_VALUES = {"similarity": "相似变换", "translation": "纯平移"}
# 以下三项在堆栈页里以「下拉框当前文本」形式存取（见 stack_page_qt.SEG_VALUES /
# SRC_VALUES），必须逐字相同，否则 apply_config() 认不出来
SEG_TEXTS = ["只堆最大段（推荐）", "逐段全部输出", "不分段：全部帧一起叠加"]
# v3.0.51：移除「指定段号」策略（原索引 2）。索引含义已变——调用方一律用
# **末项** `SEG_TEXTS[-1]` 判定「不分段」，不要再写死 3。
SRC_TEXTS = ["识别结果 OK 帧", "输入目录全部帧", "指定目录"]

# 深空拍摄常用分类（界面下拉用，用户可自由填写，不强制）
TARGET_TYPES = ["发射星云", "反射星云", "暗星云", "行星状星云", "超新星遗迹",
                "星系", "星系团", "球状星团", "疏散星团", "银河 / 星野",
                "彗星 / 小行星", "月面 / 行星", "其它"]
CAMERA_TYPES = {"osc": "彩色相机（OSC）", "mono": "黑白相机 + 滤镜轮",
                "dslr": "单反 / 微单（改机或未改机）", "other": "其它"}
FRAME_KINDS = {"light": "亮帧（Light）", "dark": "暗场（Dark）",
               "flat": "平场（Flat）", "bias": "偏置（Bias）",
               "flatdark": "暗平（Flat-Dark）"}
FILTER_PRESETS = ["L", "R", "G", "B", "Ha", "OIII", "SII", "Hβ", "LRGB",
                  "L-eXtreme", "L-Ultimate", "SHO", "UV/IR Cut", "无（黑白）"]

# --------------------------------------------------------------------------- #
# 处理页「筛选参数」三档（v3.0.14 新增）
# --------------------------------------------------------------------------- #
# 把识别引擎（astro_image_filter.py）里那几个「筛选识别」参数收成三档：
#   严格 → 只留最干净的帧（星点密、无拖线、不过曝）；
#   适中 → 默认平衡；
#   粗略 → 尽量多留帧、容忍瑕疵。
# 取值口径与识别引擎逐项一致；fwhm_max=None 表示关闭该上限。
SCREEN_LEVELS = {"strict": "严格", "balanced": "适中", "coarse": "粗略"}

# v3.0.34：下面这份是**内置默认值**（出厂基准）。用户在详情页齿轮弹框里改过的
# 值存到 config_dir()/screen_presets.json，只存「与内置默认不同的项」，
# 由 screen_params() 合并生效——所以内置默认后续可以继续演进，用户没动过的项
# 会自动跟上，不会被一份全量快照锁死。
SCREEN_PRESETS = {
    "strict":   {"min_stars": 80, "fwhm_min": 1.8, "fwhm_max": 3.5,
                 "star_sigma": 6.0, "sat_level": 0.90, "max_sat_ratio": 0.02,
                 "elong": True, "elongated_ratio": 1.8,
                 "small_elongated_ratio": 1.4, "max_elongated_ratio": 0.02,
                 "trail": True, "trail_sig_frac": 0.60},
    "balanced": {"min_stars": 50, "fwhm_min": 1.2, "fwhm_max": 5.0,
                 "star_sigma": 5.0, "sat_level": 0.95, "max_sat_ratio": 0.05,
                 "elong": True, "elongated_ratio": 2.2,
                 "small_elongated_ratio": 1.6, "max_elongated_ratio": 0.05,
                 "trail": True, "trail_sig_frac": 0.50},
    "coarse":   {"min_stars": 20, "fwhm_min": 0.5, "fwhm_max": None,
                 "star_sigma": 4.0, "sat_level": 0.98, "max_sat_ratio": 0.15,
                 "elong": False, "elongated_ratio": 2.8,
                 "small_elongated_ratio": 2.0, "max_elongated_ratio": 0.12,
                 "trail": False, "trail_sig_frac": 0.35},
}

# 内置默认的只读快照（「恢复默认」按钮与护栏断言引用它，避免把字面量 80/50/20
# 散落到测试里——见 _selftest_3034_presets.py）。
SCREEN_PRESETS_DEFAULT = copy.deepcopy(SCREEN_PRESETS)

# 参数表：顺序 / 中文名（沿用识别页 PARAM_GROUPS 的措辞）/ 类型 / 是否允许留空。
# 界面与校验**共用这一张表**，不要在弹框里另抄一份。
#   「允许留空」目前两项：fwhm_max（留空 = 关闭上限判据 → None）、
#   max_elongated_ratio（留空 = 不判拉线占比）；其余留空一律视为非法、保存时点名报错。
#   elong 是拉线判据的总开关：关闭后该档三个拉线参数在弹框里隐藏、引擎侧判据整体不生效。
SCREEN_PARAM_SPECS = (
    # key                    中文名                    type      allow_blank
    ("min_stars",            "最少星点数量",           "int",    False),
    ("fwhm_min",             "FWHM 下限 (px)",         "float",  False),
    ("fwhm_max",             "FWHM 上限 (px)",         "float",  True),
    ("star_sigma",           "检出灵敏度 (σ)",         "float",  False),
    ("sat_level",            "饱和判定线",             "float",  False),
    ("max_sat_ratio",        "过曝占比上限",           "float",  False),
    ("elong",                "拉线检出",               "bool",   False),
    ("elongated_ratio",      "拉线形状比",             "float",  False),
    ("small_elongated_ratio", "小星点拉线形状比",      "float",  False),
    ("max_elongated_ratio",  "拉线占比上限",           "float",  True),
    ("trail",                "轨迹检出",               "bool",   False),
    ("trail_sig_frac",       "轨迹显著占比下限",       "float",  False),
)

# 拉线判据：elong 开关控制的三个参数（关闭开关时这三格在弹框里隐藏）
ELONG_KEYS = ("elongated_ratio", "small_elongated_ratio", "max_elongated_ratio")

# 数值合法区间（闭区间；用于 load 时的逐项校验收敛，UI 校验同一口径）。
#   elong / trail 为 bool，不在此表。
#   形状比两项下限 1.0：1 = 正圆，小于 1 没有物理意义（长轴/短轴之比）。
SCREEN_PARAM_RANGES = {
    "min_stars":            (0, 1000000),
    "fwhm_min":             (0.0, 100.0),
    "fwhm_max":             (0.0, 100.0),
    "star_sigma":           (0.1, 100.0),
    "sat_level":            (0.01, 1.0),
    "max_sat_ratio":        (0.0, 1.0),
    "elongated_ratio":      (1.0, 10.0),
    "small_elongated_ratio": (1.0, 10.0),
    "max_elongated_ratio":  (0.0, 1.0),
    "trail_sig_frac":       (0.0, 1.0),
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
    """清洗「用户自定义值」结构，只留合法项：{level: {key: value}}。

    - 非 dict / 未知档位 / 未知参数键 → 丢弃；
    - 非法值 → 丢弃（回退内置默认）；
    - 交叉校验：合并后 fwhm_min > fwhm_max 时，把该档上下限的覆盖**一起退回**
      默认（只丢上限没用：冲突也可能来自「只改下限」+「默认上限」）。
    """
    out = {}
    if not isinstance(raw, dict):
        return out
    for level, items in raw.items():
        if level not in SCREEN_LEVELS or not isinstance(items, dict):
            continue
        clean = {}
        for k, v in items.items():
            got = _coerce_screen_value(k, v)
            if got is not _SCREEN_DROP:
                clean[k] = got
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


def screen_params(level):
    """返回某档位的**生效**筛选参数（内置默认 ← 用户自定义覆盖）。

    缺省/未知档位回退适中。这是引擎侧唯一入口——`filter_params_for_project`
    通过它拿值，所以用户在齿轮弹框里改完立刻生效，无需改流水线代码。
    """
    base = dict(SCREEN_PRESETS_DEFAULT.get(level)
                or SCREEN_PRESETS_DEFAULT["balanced"])
    base.update(screen_presets().get(level, {}))
    return base


def screen_presets_effective():
    """三档的生效值（弹框初始化用）：{level: {key: value}}。"""
    return dict((lv, screen_params(lv)) for lv in SCREEN_LEVELS)


# 帧组扫描用的扩展名（与识别引擎 astro_image_filter.SUPPORTED_EXTS 同族）
SCAN_EXTS = (".fits", ".fit", ".fts", ".cr2", ".nef", ".arw", ".raf", ".dng",
             ".orf", ".rw2", ".tif", ".tiff", ".png", ".jpg", ".jpeg")

# v3.0.38：新建项目「探设备型号」只看**纯 FITS**（RAW/PNG 没有标准头可探）。
FITS_EXTS = (".fits", ".fit", ".fts")
# 设备型号关键字优先级：INSTRUME（仪器/相机）→ TELESCOP（望远镜）→ CAMERA。
FITS_DEVICE_KEYS = ("INSTRUME", "TELESCOP", "CAMERA")

# v3.0.39：自动带出时剥掉的**已知后缀**（帧类型 / 处理状态那一类）。
# 大小写不敏感匹配，且**只剥最后一段**——多段名（M42_窄带_SHO）与自带下划线的
# 型号（ASI2600MM_Pro）都不会被误伤。
NAME_SUFFIXES = frozenset((
    "sub", "subs", "light", "lights", "dark", "darks", "flat", "flats",
    "bias", "biases", "calib", "calibration", "raw", "raws", "frame",
    "frames", "stack", "stacked", "master", "align", "aligned", "register",
    "registered", "drizzle", "drizzled", "reject", "rejected", "bad", "good",
    "ok", "compressed", "conv", "converted", "solved", "debayer", "debayered",
))


# --------------------------------------------------------------------------- #
# 路径与读写
# --------------------------------------------------------------------------- #
def config_dir():
    """与 astro_filter_gui_qt.config_dir() 同一口径（这里独立实现，避免循环依赖）。"""
    override = os.environ.get("ASTRO_FILTER_CONFIG_DIR")
    if override:
        return override
    if sys.platform == "darwin":
        base = os.path.join(os.path.expanduser("~"), "Library", "Application Support")
    elif sys.platform == "win32":
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
    else:
        base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(
            os.path.expanduser("~"), ".config")
    if not base:
        base = os.path.expanduser("~")
    return os.path.join(base, "AstroImageFilter")


def library_path():
    return os.path.join(config_dir(), PROJECTS_FILENAME)


def cover_dir():
    """封面缩略图缓存目录。"""
    return os.path.join(config_dir(), "project_covers")


# v3.0.49：封面缩略图落盘（用户要求「新建项目流程里生成并持久化一份封面文件」）
COVER_FILE_EXT = ".jpg"          # 统一 JPG（480×640 星空图约 40KB，PNG 要大一个量级）
# v3.0.54：240×320 → **480×640**。界面 `COVER_W×COVER_H`(240×320) 是**布局基准**
#（卡间距 / 透视焦距 / minHeight 都按它算，k 最大放大 2.0），实际显示最大到
# 480×640——缩略图只有 240×320 就得放大 2 倍，实测锐度 4.6（糊），480×640 是 223。
# 落盘尺寸必须按**显示上限**定，不能按布局基准定。
COVER_FILE_W = 480
COVER_FILE_H = 640
_ILLEGAL_RE = re.compile(r'[\\/:*?"<>|\x00-\x1f]')   # Windows 文件名非法字符


def ensure_cover_dir():
    """确保封面目录存在；建不出来（权限 / 只读盘）返回 ""，由调用方记录原因。"""
    d = cover_dir()
    try:
        os.makedirs(d, exist_ok=True)
        return d if os.path.isdir(d) else ""
    except OSError:
        return ""


def safe_filename(name, default="project"):
    """把项目名洗成合法文件名：非法字符 → `_`，压空白，去尾点。

    中文是可用的（Windows / macOS / Linux 都允许），只处理**真的会写失败**的
    9 个 Windows 保留字符 + 控制字符；名字洗完为空时回退 `default`，
    保证「始终有封面落库」（用户边界要求）。
    """
    s = _ILLEGAL_RE.sub("_", (name or "").strip())
    # 尾部点 / 下划线 / 空格一并去掉：Windows 文件名不能以点或空格结尾，而下划线
    # 尾巴（"M42_sub*" → "M42_sub_"）看着像没洗干净的残留
    s = re.sub(r"\s+", " ", s).strip().rstrip("._")
    s = re.sub(r"_{2,}", "_", s)      # 连续下划线压成一个
    return s or default


def cover_file_path_for(proj, ext=COVER_FILE_EXT):
    """算出本项目封面的落盘路径：`<项目名>.jpg`，重名则 `<项目名>_2.jpg`。

    重名判据是「目标文件已存在**且不属于本项目**」——本项目自己的旧封面文件
    直接复用原路径覆盖，否则每重建一次就多一个序号、目录里堆一堆废图。
    """
    d = cover_dir()
    base = safe_filename((proj or {}).get("name"))
    cur = str((proj or {}).get("cover_file") or "").strip()
    cur_abs = os.path.abspath(cur) if cur else ""
    target = os.path.join(d, base + ext)
    if not os.path.exists(target) or os.path.abspath(target) == cur_abs:
        return target
    i = 2
    while i < 1000:
        alt = os.path.join(d, "%s_%d%s" % (base, i, ext))
        if not os.path.exists(alt) or os.path.abspath(alt) == cur_abs:
            return alt
        i += 1
    return os.path.join(d, "%s_%s%s" % (base, (proj or {}).get("id") or "x", ext))


def jpeg_size(path):
    """只读 JPEG 头取 (w, h)，**不解图**（数据层不许依赖 Qt）。

    走到 SOF 段（FFC0~FFCF）就能拿到尺寸，通常在文件头几百字节内；EXIF 可能
    在它前面，故一次读 256KB 兜底。解析不出来返回 (0, 0)——调用方对此应按
    「不当成失效」处理，避免因为读不出尺寸就反复重建。
    """
    try:
        with open(path, "rb") as f:
            data = f.read(262144)
    except Exception:
        return (0, 0)
    if data[:2] != b"\xff\xd8":
        return (0, 0)
    n = len(data)
    i = 2
    while i < n - 9:
        if data[i] != 0xFF:
            i += 1
            continue
        m = data[i + 1]
        if m in (0xD8, 0x01) or 0xD0 <= m <= 0xD7 or m == 0xFF:
            i += 2
            continue
        seg = int.from_bytes(data[i + 2:i + 4], "big")
        if m in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7,
                 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
            return (int.from_bytes(data[i + 7:i + 9], "big"),
                    int.from_bytes(data[i + 5:i + 7], "big"))
        if seg <= 0:
            break
        i += 2 + seg
    return (0, 0)


def cover_file_valid(proj):
    """已落盘的封面缩略图是否**可直接用**（不用重建）。

    两条判据：
      1. 文件还在（项目换机器 / 手删目录后应重新生成）；
      2. v3.0.54：**尺寸够不够**——旧项目落盘的是 240×320，而现目标是
         COVER_FILE_W×COVER_FILE_H（480×640）。尺寸不足即判失效，触发后台
         重建，否则用户打开软件看到的还是会被放大 2 倍的老缩略图。

    尺寸读不出来（非 JPEG / 头损坏）时**判为有效**——宁可先显示，也不要因为
    解析失败就每进一次详情页都重建一遍。
    """
    f = str((proj or {}).get("cover_file") or "").strip()
    if not f or not os.path.isfile(f):
        return False
    w, h = jpeg_size(f)
    if not w or not h:
        return True
    return w >= COVER_FILE_W and h >= COVER_FILE_H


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
        clean = clean_screen_overrides(data)
        diff = {}
        for level, items in clean.items():
            default = SCREEN_PRESETS_DEFAULT.get(level, {})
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


def _now_str():
    # R9：strftime 格式串内禁止中文，这里全数字格式，安全
    return time.strftime("%Y-%m-%d %H:%M")


def new_id():
    """项目 id（v3.0.24：补随机后缀）。

    旧实现只有秒级时间戳——同一秒内连续新建多个项目会得到相同 id，
    处理队列按 id 匹配（cancel / position_of）会误伤同名项目。
    """
    import uuid
    return "p%s-%s" % (time.strftime("%Y%m%d%H%M%S"), uuid.uuid4().hex[:6])


# --------------------------------------------------------------------------- #
# 默认模板
# --------------------------------------------------------------------------- #
def default_project(name="新建项目"):
    """新建一个项目的完整默认结构（所有键都给默认值，读盘缺失时按此补齐）。

    v3.0.13：器材默认套用 `gear_presets` 的默认机型（ZWO Seestar S30 Pro），
    像素尺寸 / 口径 / 焦距 / 焦比 / 滤镜 / 赤道仪一并填好，用户改型号即可整体换。
    """
    ts = _now_str()
    p = {
        "id": new_id(),
        "name": name,
        "target": {
            "name": "",           # 天体名，如 M42 / NGC 7000
            "type": TARGET_TYPES[0],
            "constellation": "",  # 星座
            "ra": "",             # 赤经（可选，留空即可）
            "dec": "",            # 赤纬（可选）
            "note": "",           # 目标备注
        },
        "created": ts,
        "modified": ts,
        "tags": [],
        "raw_dir": "",            # 原始素材目录（一键执行的筛选输入源；缺则回退首个亮帧组目录）
        "cover": "",              # 封面图路径（空=用默认星空占位）
        # v3.0.49：封面缩略图**落盘**。`cover` 是**源图**（用户选的那张大图），
        # `cover_file` 才是界面显示用的小缩略图——二者不要混用。
        "cover_file": "",         # 生成的封面缩略图文件（<配置目录>/project_covers/）
        "cover_origin": "",       # 来源：手动指定 / 成片导出 / 堆栈成品 / 默认封面
        "cover_error": "",        # 上次生成失败的原因（成功为空）
        "status": "进行中",        # 进行中 / 已完成 / 搁置
        "gear": {
            "camera_type": "osc",
            "camera_model": "",
            "sensor": "",          # v3.0.13：传感器型号（预设自动填，可手改）
            "pixel_size": 0.0,     # μm
            "gain": 100,
            "offset": 50,
            "sensor_temp": -10.0,  # 制冷温度 ℃
            "binning": 1,
            "telescope": "",
            "aperture": 0,         # mm
            "focal": 0,            # mm
            "f_ratio": 0.0,
            "mount": "",
            "guiding": "",
            "filters": [],         # 本次用到的滤镜（多选项，界面用复选）
        },
        "sessions": [],            # 帧组：见 default_session()
        "calib": {
            "mode": "library",     # library=用主校准库 / session=用同批帧 / off=不校准
            "dark_lib": "",
            "flat_lib": "",
            "bias_lib": "",
            # v3.0.57：默认**关**（只有亮场时不该开）；新建项目首次扫描后
            # 由 auto_use_flat_dark() 按帧组决定。
            "use_flat_dark": False,
            "match_temp_tol": 2.0,   # 暗场匹配温度容差 ℃
            "match_gain_tol": 0,     # 暗场匹配增益容差
            "match_exp_tol": 0.0,    # 暗场匹配曝光容差 秒
        },
        "output": {
            "dir": "",
            "name_tpl": "{target}_{filter}_{exp}s",
            "save_fits": True,
            "save_png": True,
            "save_report": True,
            "keep_process": False,
            "process_dir": "",
        },
        "process": {               # 键名与 stack_page_qt.collect_config() 保持一致
            "src_mode": "指定目录",
            "src_dir": "",
            "screen": "balanced",    # v3.0.14：筛选参数三档（严格/适中/粗略）
            "align": "similarity",
            "align_strategy": "chain",
            "stack": "kappa",
            "ref": "best",
            "ref_frame": "",
            "kappa": "3",
            "kappa_iters": "3",
            # v3.0.57：默认改为**不分段：全部帧一起叠加**（用户要求）。
            # 判定「不分段」一律用末项 SEG_TEXTS[-1]（v3.0.51 起索引含义已变）。
            "seg": SEG_TEXTS[-1],
            "seg_min_frac": "0.80",
            "canvas": CANVAS_VALUES["max"],   # v3.0.15：画幅默认最大化
            "min_cover": "1",                  # v3.0.15：最小覆盖帧数（整数；引擎语义，非百分比）
            "parallel": "balanced",
            "gpu": "auto",
            "sky_norm": True,        # v3.0.14：天光背景归一化默认开启
            "out_custom": False,
            "out_dir": "",
        },
        "stats": {                 # 由 project_stats() 重算，界面只读
            "light_frames": 0,
            "light_hours": 0.0,
            "filters": [],
            "last_session": "",
        },
    }
    # v3.0.13：默认器材（ZWO Seestar S30 Pro）。预设缺失时保持上面的空默认值。
    _d = gp.default_preset()
    if _d is not None:
        try:
            gp.apply_preset(p["gear"], _d)
        except Exception:
            pass
    return p


def default_session(kind="light", filt="L", exposure=300.0, count=0, directory=""):
    """一个帧组（同一夜 / 同一滤镜 / 同一曝光的一批帧）。"""
    return {
        "id": "s%s" % time.strftime("%Y%m%d%H%M%S"),
        "kind": kind,          # light / dark / flat / bias / flatdark
        "filter": filt,
        "exposure": exposure,  # 单帧曝光 秒
        "count": count,        # 帧数（可手填，可按目录扫描刷新）
        "gain": 100,
        "temp": -10.0,
        "date": time.strftime("%Y-%m-%d"),
        "dir": directory,
        "note": "",
        "frames": [],          # v3.0.14：扫描得到的逐帧清单（目录级继承用）
    }


# --------------------------------------------------------------------------- #
# 补齐 / 校验
# --------------------------------------------------------------------------- #
def _fill(dst, default):
    """按 default 递归补齐 dst 缺失的键；类型不符的整项回退默认值。"""
    for k, v in default.items():
        if k not in dst:
            dst[k] = v
            continue
        if isinstance(v, dict):
            if not isinstance(dst[k], dict):
                dst[k] = dict(v)
            else:
                _fill(dst[k], v)
        elif isinstance(v, list):
            if not isinstance(dst[k], list):
                dst[k] = list(v)
    return dst


def normalize_project(proj):
    """读盘后补齐字段 + 修正非法取值（非法值一律回退默认，不写盘）。"""
    if not isinstance(proj, dict):
        return default_project()
    p = _fill(proj, default_project(proj.get("name") or "新建项目"))
    if not p.get("id"):
        p["id"] = new_id()
    # v3.0.49：封面三字段一律归一成字符串——老库里没有这些键时由 _fill 补 ""，
    # 若被写成 None / 数字，界面 `os.path.isfile(None)` 会抛，故再兜一层。
    for _k in ("cover", "cover_file", "cover_origin", "cover_error"):
        p[_k] = str(p.get(_k) or "")
    g = p["gear"]
    if g.get("camera_type") not in CAMERA_TYPES:
        g["camera_type"] = "osc"
    c = p["calib"]
    if c.get("mode") not in ("library", "session", "off"):
        c["mode"] = "library"
    pr = p["process"]
    if pr.get("canvas") not in CANVAS_VALUES.values():
        pr["canvas"] = CANVAS_VALUES["min"]
    if pr.get("stack") not in STACK_VALUES:
        pr["stack"] = "kappa"
    # v3.0.23：kappa 在数据层统一清洗——旧项目库里遗留的 "3.0,2.5" / "3.0"
    # 会在 load_library / save_library 时被就地修正为 "3"，详情页不再显示旧值。
    pr["kappa"] = norm_kappa(pr.get("kappa"))
    pr["kappa_iters"] = norm_kappa(pr.get("kappa_iters"))
    if pr.get("ref") not in REF_VALUES:
        pr["ref"] = "best"
    if pr.get("align") not in ALIGN_VALUES:
        pr["align"] = "similarity"
    if pr.get("align_strategy") not in ALIGN_STRGY_VALUES:
        pr["align_strategy"] = "chain"
    if pr.get("parallel") not in PAR_VALUES:
        pr["parallel"] = "balanced"
    if pr.get("gpu") not in GPU_VALUES:
        pr["gpu"] = "auto"
    # v3.0.57：非法值回退仍是 SEG_TEXTS[0]——**只改新建默认、不改既有数据**：
    # normalize 只在读到非法值（如旧版「指定段号」）时才动它，合法取值一律保留。
    if pr.get("seg") not in SEG_TEXTS:
        pr["seg"] = SEG_TEXTS[0]
    if pr.get("src_mode") not in SRC_TEXTS:
        pr["src_mode"] = SRC_TEXTS[2]
    if pr.get("screen") not in SCREEN_LEVELS:
        pr["screen"] = "balanced"
    if "sky_norm" not in pr:          # v3.0.14：缺省默认开启
        pr["sky_norm"] = True
    for s in p["sessions"]:
        if not isinstance(s, dict):
            continue
        _fill(s, default_session())
        if s.get("kind") not in FRAME_KINDS:
            s["kind"] = "light"
        if not isinstance(s.get("frames"), list):
            s["frames"] = []
    return p


# --------------------------------------------------------------------------- #
# 库读写
# --------------------------------------------------------------------------- #
def load_library():
    """读取项目库；文件不存在 / 损坏时返回空库（调用方按空列表处理）。"""
    try:
        with open(library_path(), "r", encoding="utf-8-sig") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            return []
        items = data.get("projects")
        if not isinstance(items, list):
            return []
        return [normalize_project(p) for p in items if isinstance(p, dict)]
    except Exception:
        return []


def save_library(projects):
    """原子写库（先 .tmp 再替换）。projects 为 dict 列表。"""
    try:
        os.makedirs(config_dir(), exist_ok=True)
        path = library_path()
        tmp = path + ".tmp"
        payload = {"schema_version": LIB_SCHEMA,
                   "projects": [normalize_project(p) for p in projects]}
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
        return True
    except Exception:
        return False


# --------------------------------------------------------------------------- #
# 统计
# --------------------------------------------------------------------------- #
def first_frame_dir(proj):
    """返回帧组里首个亮帧（light）所在的目录，作为输出/过程目录的默认值。

    没有亮帧时退回第一个有逐帧清单的帧组目录；再没有则 ""。
    空字符串表示「由引擎按源帧目录兜底」。
    """
    if not isinstance(proj, dict):
        return ""
    for s in (proj.get("sessions") or []):
        if s.get("kind") not in ("light", None, ""):
            continue
        frames = s.get("frames") or []
        if frames:
            d = os.path.dirname(frames[0].get("path") or "")
            if d:
                return d
        if s.get("dir"):
            return s["dir"]
    for s in (proj.get("sessions") or []):
        frames = s.get("frames") or []
        if frames:
            d = os.path.dirname(frames[0].get("path") or "")
            if d:
                return d
    return ""


def default_output_dir(proj):
    """输出目录默认值：帧组首个亮帧所在文件夹（与引擎空 out_dir 行为一致）。"""
    return first_frame_dir(proj)


def default_process_dir(proj):
    """过程文件目录默认值：帧组首个亮帧所在文件夹下的 process_files。"""
    d = first_frame_dir(proj)
    return os.path.join(d, "process_files") if d else ""


def project_stats(proj):
    """重算项目统计：亮帧数 / 总积分（小时）/ 用到的滤镜 / 最近拍摄日期。"""
    frames = 0
    seconds = 0.0
    filts = []
    dates = []
    for s in proj.get("sessions", []):
        if not isinstance(s, dict) or s.get("kind") != "light":
            continue
        try:
            n = int(float(s.get("count") or 0))
            exp = float(s.get("exposure") or 0.0)
        except (TypeError, ValueError):
            continue
        frames += n
        seconds += n * exp
        f = (s.get("filter") or "").strip()
        if f and f not in filts:
            filts.append(f)
        d = (s.get("date") or "").strip()
        if d:
            dates.append(d)
    st = proj.setdefault("stats", {})
    st["light_frames"] = frames
    st["light_hours"] = round(seconds / 3600.0, 2)
    st["filters"] = filts
    st["last_session"] = max(dates) if dates else ""
    return st


def frame_count(proj, kind="light"):
    n = 0
    for s in proj.get("sessions", []):
        if isinstance(s, dict) and s.get("kind") == kind:
            try:
                n += int(float(s.get("count") or 0))
            except (TypeError, ValueError):
                pass
    return n


# --------------------------------------------------------------------------- #
# 帧组自动扫描（v3.0.14 新增，纯数据层、无 Qt 依赖）
# --------------------------------------------------------------------------- #
def read_fits_cards(path, max_blocks=64):
    """轻量解析 FITS 主头所有卡片，返回 {KEY: value_str}；非 FITS / 损坏返回 {}。

    只读头块、不碰像素，与 astro_stack.parse_fits_geometry 思路一致但保留全部
    卡片（类型 / 滤镜 / 曝光 / 拍摄时间 / 增益 / 温度 / 是否已堆栈都从这里取）。
    """
    cards = {}
    try:
        with open(path, "rb") as f:
            for _ in range(max_blocks):
                blk = f.read(2880)
                if len(blk) < 2880:
                    break
                for k in range(0, 2880, 80):
                    card = blk[k:k + 80].decode("ascii", "ignore")
                    if card[:8].strip() == "END":
                        return cards
                    if "=" in card[:9]:
                        key = card[:8].strip().upper()
                        if key and key not in cards:
                            cards[key] = card.split("=", 1)[1].split("/", 1)[0].strip()
    except Exception:
        return {}
    return cards


def _hdr_str(cards, *keys):
    for k in keys:
        v = cards.get(k.upper() if isinstance(k, str) else k)
        if v:
            return str(v).strip().strip("'").strip('"')
    return ""


def _num(cards, *keys):
    v = _hdr_str(cards, *keys)
    if v:
        try:
            return float(v)
        except (TypeError, ValueError):
            return 0.0
    return 0.0


def is_stacked(cards, name):
    """判断该帧是否「已经堆栈/合成好的成品」，扫描时应忽略。

    判定（任一命中即视为已堆栈）：
      - 头 NCOMBINE > 1（多帧合成）；
      - 头 OBJECT/TITLE 含 stack/integrated/master/final/result/auto；
      - 文件名含 stack/master/integrated/final/autostack/drizzle。
    关键词用子串匹配，避开了 _st / stars 这类误伤。
    """
    ncombine = _hdr_str(cards, "NCOMBINE")
    if ncombine:
        try:
            if float(ncombine) > 1:
                return True
        except (TypeError, ValueError):
            pass
    obj = _hdr_str(cards, "OBJECT", "TITLE", "IMAGEID").lower()
    if any(k in obj for k in ("stack", "integrated", "master", "final",
                              "result", "auto")):
        return True
    nl = name.lower()
    if any(k in nl for k in ("stack", "master", "integrated", "final",
                            "autostack", "drizzle")):
        return True
    return False


def _detect_kind(cards, name):
    t = _hdr_str(cards, "IMAGETYP", "FRAME", "OBSTYPE").lower()
    if t:
        if "dark" in t and "flat" in t:
            return "flatdark"
        if "flat" in t:
            return "flat"
        if "bias" in t or "zero" in t:
            return "bias"
        if "dark" in t:
            return "dark"
        if "light" in t:
            return "light"
    n = name.lower()
    if "flatdark" in n or "dflat" in n or "flat_dark" in n:
        return "flatdark"
    if "dark" in n:
        return "dark"
    if "flat" in n:
        return "flat"
    if "bias" in n or "zero" in n:
        return "bias"
    return "light"


def _detect_filter(cards, name):
    f = _hdr_str(cards, "FILTER", "FILT").strip()
    if f and f.lower() not in ("none", "n/a", "clear", "-", ""):
        return f
    nl = name.lower()
    # 优先匹配长 token，避免 "L" 误中 "light" 之类
    for tok in ("sho", "lrgb", "l-ultimate", "l-extreme", "uv/ir cut",
                "ha", "oiii", "sii", "hβ", "hα", "l", "r", "g", "b"):
        if tok in nl:
            # 单字母 token 需要词边界，避免 "l" 误中 "light"/"galaxy"
            if len(tok) == 1 and not re.search(r"(?<![a-z])%s(?![a-z])" % tok, nl):
                continue
            return tok.upper() if len(tok) == 1 else tok
    return ""


def _detect_exposure(cards, name):
    v = _hdr_str(cards, "EXPTIME", "EXPOSURE", "EXP_TIME", "EXPOSURE_TIME")
    if v:
        try:
            return round(float(v), 3)
        except (TypeError, ValueError):
            pass
    m = re.search(r"(\d+(?:\.\d+)?)\s*s\b", name, re.I)
    if m:
        return round(float(m.group(1)), 3)
    return 0.0


def _detect_date(cards, name, mtime):
    v = _hdr_str(cards, "DATE-OBS", "DATE_OBS", "DATE")
    if v:
        d = v.split("T")[0].strip()
        if re.match(r"\d{4}-\d{2}-\d{2}", d):
            return d
    return time.strftime("%Y-%m-%d", time.localtime(mtime))


def strip_name_suffix(name, strip_short=False):
    """剥掉尾部的**下划线后缀**；只剥最后一段，大小写不敏感（v3.0.39）。

    自动带出的项目名 / 设备名常常挂着帧类型尾巴（`M42_sub`、`Seestar S50_sub`），
    用户要的是名字本身。但**不能一律砍最后一段**——多段名 `M42_窄带_SHO` 会被
    砍成 `M42_窄带`、型号 `ASI2600MM_Pro` 会被砍成 `ASI2600MM`，都是误伤。
    所以只认**已知后缀**（`NAME_SUFFIXES`，帧类型 / 处理状态那一类）。

    Args:
        strip_short: True 时额外剥掉「纯数字」或「≤3 个 ASCII 字母」的尾段
            （设备名专用：`S50_001` 的 `001`；项目名不要开，否则中文短尾段
            `M42_窄带` 会被剥掉）。

    剥不动就原样返回；空串 / 无下划线 / 尾段为空都不动。
    """
    s = (name or "").strip()
    if "_" not in s:
        return s
    head, tail = s.rsplit("_", 1)
    if not head or not tail:
        return s                      # 以下划线开头或结尾：不是后缀，不动
    low = tail.lower()
    if low in NAME_SUFFIXES:
        return head
    if strip_short:
        if tail.isdigit():
            return head
        # 限定 ASCII 字母：中文尾段（「窄带」等）isalpha() 也是 True，不能误剥。
        # 且**排除 Title case**（Pro / Max / Mini / Plus 这类首字母大写的型号词）——
        # 只剥全小写或全大写的短标记（cam / v2 不是纯字母、RGB 全大写算标记）。
        if (len(tail) <= 3 and tail.isascii() and tail.isalpha()
                and (tail.islower() or tail.isupper())):
            return head
    return s


def find_first_fits(root, max_items=50000):
    """递归找素材目录里的**第一个** FITS 文件；找不到返回 ""。

    v3.0.38 新建项目用：只需读一个文件的头就能拿到设备型号，不必把所有帧都
    过一遍。遍历顺序稳定（目录内按名排序、子目录按名排序），所以同一个素材
    目录每次探到的都是同一个文件，不会时有时无。

    max_items 是**防卡界面**的上限：只 stat 不读内容，正常素材目录几十毫秒就能
    命中；万一用户指到了整个磁盘根目录，遍历到上限就放弃（返回 ""），不会把
    新建项目对话框卡死。
    """
    root = (root or "").strip()
    if not root or not os.path.isdir(root):
        return ""
    seen = 0
    try:
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames.sort()
            for fn in sorted(filenames):
                seen += 1
                if seen > max_items:
                    return ""
                if os.path.splitext(fn)[1].lower() in FITS_EXTS:
                    return os.path.join(dirpath, fn)
    except Exception:
        return ""
    return ""


def probe_device_name(root):
    """从素材目录探「拍摄设备名称」：找第一个 FITS → 读头取设备型号。

    关键字优先级 **INSTRUME → TELESCOP → CAMERA**，取第一个非空值（INSTRUME 是
    FITS 标准的「仪器 / 相机」键，TELESCOP 是望远镜名，两者覆盖绝大多数情况）。
    只读头块、不碰像素，几十 KB 的 IO，同步调用也不卡。

    探不到（目录里没 FITS、或头里没这几个键）一律返回 **""**，由调用方决定是
    留空还是提示——v3.0.38 起「拍摄设备名称」不再是必填项。

    v3.0.39：读到的值先过 `strip_name_suffix(..., strip_short=True)`，剥掉
    `Seestar S50_sub` 这类尾巴（设备名额外剥纯数字 / ≤3 字母的短段，如 `_001`）。
    """
    fp = find_first_fits(root)
    if not fp:
        return ""
    try:
        cards = read_fits_cards(fp)
    except Exception:
        return ""
    return strip_name_suffix(_hdr_str(cards, *FITS_DEVICE_KEYS),
                             strip_short=True)


def scan_frames(root, exts=None):
    """递归扫描素材目录，识别原始帧并自动分组（已堆栈的忽略）。

    返回 sessions 列表，每个元素结构与 default_session() 兼容，并额外带 `frames`
    逐帧清单（供处理栏目录级继承与列表展开）：
      {id, kind, filter, exposure, count, gain, temp, date, dir, note, frames:[...]}
    分组键 = (拍摄日期, 类型, 滤镜, 曝光)，按 日期→类型→滤镜→曝光 排序。

    非 FITS（RAW/PNG/TIFF）没有标准头，类型/滤镜/曝光靠文件名推断，拍摄日期
    退回文件修改时间；FITS 全部走 read_fits_cards 读头。识别不出细节时留空/0，
    不抛异常。
    """
    if exts is None:
        exts = SCAN_EXTS
    root = (root or "").strip()
    if not root or not os.path.isdir(root):
        return []
    frames = []
    for dirpath, _, files in os.walk(root):
        for fn in files:
            ext = os.path.splitext(fn)[1].lower()
            if ext not in exts:
                continue
            fp = os.path.join(dirpath, fn)
            try:
                cards = read_fits_cards(fp)
            except Exception:
                cards = {}
            base = os.path.splitext(fn)[0]
            if is_stacked(cards, base):
                continue
            try:
                mtime = os.path.getmtime(fp)
            except OSError:
                mtime = time.time()
            frames.append({
                "path": fp, "name": fn,
                "kind": _detect_kind(cards, base),
                "filter": _detect_filter(cards, base),
                "exposure": _detect_exposure(cards, base),
                "date": _detect_date(cards, base, mtime),
                "gain": _num(cards, "GAIN", "GAIN SET"),
                "temp": _num(cards, "CCD-TEMP", "CCDTEMP", "SET-TEMP",
                             "TEMPERAT", "DET-TEMP"),
            })
    groups = {}
    for f in frames:
        key = (f["date"], f["kind"], f["filter"], f["exposure"])
        groups.setdefault(key, []).append(f)
    sessions = []
    for (date, kind, filt, exp), fr in groups.items():
        fr_sorted = sorted(fr, key=lambda x: x["path"])
        dirs = [os.path.dirname(x["path"]) for x in fr_sorted]
        top = Counter(dirs).most_common(1)[0][0] if dirs else ""
        sessions.append({
            "id": "s%s_%d" % (int(time.time()), len(sessions)),
            "kind": kind, "filter": filt, "exposure": exp,
            "count": len(fr_sorted),
            "gain": fr_sorted[0]["gain"], "temp": fr_sorted[0]["temp"],
            "date": date, "dir": top, "note": "",
            "frames": [{"path": x["path"], "name": x["name"], "kind": x["kind"],
                        "filter": x["filter"], "exposure": x["exposure"],
                        "date": x["date"], "gain": x["gain"], "temp": x["temp"]}
                       for x in fr_sorted],
        })
    sessions.sort(key=lambda s: (s["date"], s["kind"], s["filter"], s["exposure"]))
    return sessions


def auto_cover(proj):
    """按优先级挑封面图路径，返回 (路径, 来源说明)。

    优先级（**v3.0.49 重排**——用户要求「自定义封面优先级最高」；v3.0.13~v3.0.48
    把「手动指定」排在最后，于是用户自己挑的图会被输出目录里的成片盖住）：
      1. 手动指定：proj["cover"]（用户选的那张，命中即返回，**连输出目录都不扫**）；
      2. 成片导出图：输出目录里最新的成品位图（PNG / JPG / TIF）——通常就是
         堆栈出图后再做后期、导出的那张（对应「堆栈预览图」这一级）；
      3. 堆栈成品图：输出目录里最新的 FITS（.fits/.fit/.fts），只取**一张**，
         绝不遍历 / 解码 / 合成全部帧；
      4. 都不存在 → 返回 ("", "")，界面用程序化星空占位（v3.0.49 起占位也会落盘）。

    判定「成片 vs 堆栈成品」用文件修改时间：位图比 FITS 新则视为成片导出
    （因为导出必然晚于堆栈）。目录不存在 / 为空时直接降级，不抛异常。

    Returns:
        (path, origin)：path 为 "" 表示没有可用封面；origin 是给界面显示的
        中文来源标记，如 "成片导出" / "堆栈成品" / "手动指定"。
    """
    if not isinstance(proj, dict):
        return "", ""
    # v3.0.49：手动指定提到第 1 级——命中就直接回，省掉一次输出目录扫描
    manual = (proj.get("cover") or "").strip()
    if manual and os.path.isfile(manual):
        return manual, "手动指定"
    out_dir = ((proj.get("output") or {}).get("dir") or "").strip()
    BITMAP = (".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp")
    FITS = (".fits", ".fit", ".fts")
    img_path, img_mt = "", -1.0       # 最新的成片位图
    fits_path, fits_mt = "", -1.0     # 最新的堆栈成品 FITS
    if out_dir and os.path.isdir(out_dir):
        try:
            for fn in os.listdir(out_dir):
                ext = os.path.splitext(fn)[1].lower()
                if ext not in BITMAP and ext not in FITS:
                    continue
                fp = os.path.join(out_dir, fn)
                if not os.path.isfile(fp):
                    continue
                try:
                    mt = os.path.getmtime(fp)
                except OSError:
                    continue
                if ext in BITMAP:
                    if mt > img_mt:
                        img_path, img_mt = fp, mt
                elif mt > fits_mt:
                    fits_path, fits_mt = fp, mt
        except OSError:
            pass
    if img_path and img_mt >= fits_mt:
        return img_path, "成片导出"
    if fits_path:
        return fits_path, "堆栈成品"
    return "", ""


# --------------------------------------------------------------------------- #
# 使用暗平：按帧组自动判断（v3.0.57）
# --------------------------------------------------------------------------- #
# 用户：「使用暗平 根据帧组 自动判断要不要打开，只有亮场的话应该是关闭的」。
# 判定规则（与用户确认）：帧组里**存在 dark（暗场）或 flatdark（暗平）任一种**
# 就开，否则关——不要求同时有平场（平场由主校准库 / 同批帧另给，是另一件事）。
#
# 调用时机由界面层掌握：**只在新建项目首次自动扫描后调一次**（ProjectDetailView
# ._apply_auto_flat_dark）；已建项目（含用户手工设过的）一律不动，也不新增
# 「是否已经自动过」的数据字段——改了就是改了，界面所见即所得。

AUTO_FLATDARK_KINDS = ("dark", "flatdark")


def auto_use_flat_dark(proj):
    """按帧组判断「使用暗平」该不该开（v3.0.57）。

    Returns:
        bool：有 dark / flatdark 帧组 → True；否则（只有亮场 / 平场 / 偏置）→ False。
    """
    if not isinstance(proj, dict):
        return False
    for s in proj.get("sessions", []) or []:
        if not isinstance(s, dict):
            continue
        if str(s.get("kind") or "").strip().lower() in AUTO_FLATDARK_KINDS:
            return True
    return False


# --------------------------------------------------------------------------- #
# 堆栈结果信息文件（v3.0.50）
# --------------------------------------------------------------------------- #
# 一键自动处理成功后，把「这次堆栈用了哪些帧 / 堆栈累计时间 / 出了哪些成品」
# 写进输出目录下的 stack_result.json。库首页信息行靠它显示
# 「已堆栈 / 未堆栈」「堆栈累计时间」，并与当前帧组清单比对出「有新素材」。
#
# 为什么落盘而不是写进 projects.json：结果动辄上百条帧路径，塞进项目记录会
# 让每次保存/读取都变重；而它本身属于「产物元数据」，跟产物放一起最自然，
# 也便于用户直接查看或手工删除。

STACK_RESULT_NAME = "stack_result.json"
STACK_RESULT_VERSION = 1
_STACK_RESULT_CACHE = {}      # 路径(规范化) -> (mtime, data)


def stack_result_path(proj):
    """堆栈结果信息文件路径 = {输出目录}/stack_result.json；无输出目录返回 ""。"""
    out = ((proj or {}).get("output") or {}).get("dir") or ""
    out = str(out).strip()
    return os.path.join(out, STACK_RESULT_NAME) if out else ""


def _frame_key(p):
    """帧路径规范化键（大小写/分隔符无关），用于集合比对。"""
    try:
        return os.path.normcase(os.path.abspath(str(p)))
    except Exception:
        return os.path.normcase(str(p))


def frame_exposure_map(proj):
    """{帧路径键: 曝光秒}——来自帧组已扫描的逐帧清单（零 IO）。"""
    m = {}
    for s in (proj or {}).get("sessions", []) or []:
        if not isinstance(s, dict):
            continue
        for f in s.get("frames") or []:
            if not isinstance(f, dict) or not f.get("path"):
                continue
            try:
                m[_frame_key(f["path"])] = float(f.get("exposure") or 0.0)
            except (TypeError, ValueError):
                pass
    return m


def stack_integration_seconds(frames, proj=None):
    """参与堆栈的帧的曝光总和（秒）——信息行的「堆栈累计时间」。

    优先查帧组已扫描的 exposure（零 IO）；查不到才读该帧头 EXPTIME 兜底
    （只读头块，百帧也就几十毫秒，且调用方本就在后台线程）。
    """
    emap = frame_exposure_map(proj) if proj else {}
    total = 0.0
    for p in frames or []:
        k = _frame_key(p)
        if k in emap:
            total += emap[k]
            continue
        try:
            total += _num(read_fits_cards(p), "EXPTIME", "EXPOSURE", "EXP_TIME")
        except Exception:
            pass
    return round(total, 3)


def save_stack_result(proj, frames, outputs=None, extra=None):
    """一键处理成功后写入堆栈结果；返回写入路径，失败返回 ""。

    先写 .tmp 再 os.replace：写到一半崩溃也不会留下半个坏 JSON。
    """
    path = stack_result_path(proj)
    if not path:
        return ""
    frames = [str(f) for f in (frames or []) if f]
    data = {
        "version": STACK_RESULT_VERSION,
        "project_id": str((proj or {}).get("id") or ""),
        "finished": time.strftime("%Y-%m-%d %H:%M:%S"),
        "frame_count": len(frames),
        "stack_seconds": stack_integration_seconds(frames, proj),
        "frames": frames,
        "outputs": [str(o) for o in (outputs or []) if o],
    }
    if isinstance(extra, dict):
        data.update(extra)
    try:
        d = os.path.dirname(path)
        if d:
            os.makedirs(d, exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
    except (OSError, TypeError, ValueError):
        return ""
    _STACK_RESULT_CACHE.pop(os.path.normcase(path), None)
    return path


def load_stack_result(proj):
    """读堆栈结果（带 mtime 缓存，翻页时不重复读盘）；无 / 损坏返回 {}。"""
    path = stack_result_path(proj)
    if not path or not os.path.isfile(path):
        return {}
    key = os.path.normcase(path)
    try:
        mt = os.path.getmtime(path)
    except OSError:
        return {}
    hit = _STACK_RESULT_CACHE.get(key)
    if hit and hit[0] == mt:
        return hit[1]
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    _STACK_RESULT_CACHE[key] = (mt, data)
    return data


def new_material_frames(proj, result=None):
    """当前帧组里「上次堆栈之后新加入」的亮帧路径列表（用于「有新素材」提示）。

    判据：帧组扫描清单里有、但上次堆栈结果里没有的亮帧。
    没堆栈过（无结果文件）或帧组没扫过（无逐帧清单）时返回 []——无从对比就不提示，
    避免新项目一进来就挂个莫名的红点。
    """
    res = result if result is not None else load_stack_result(proj)
    done = {_frame_key(p) for p in (res.get("frames") or [])}
    if not done:
        return []
    out = []
    for s in (proj or {}).get("sessions", []) or []:
        if not isinstance(s, dict) or s.get("kind") != "light":
            continue
        for f in s.get("frames") or []:
            if not isinstance(f, dict) or not f.get("path"):
                continue
            if _frame_key(f["path"]) not in done:
                out.append(str(f["path"]))
    return out


def sort_projects(projects, key="modified"):
    """排序：modified / created / name / integration（总积分降序）。"""
    def kf(p):
        if key == "name":
            return (p.get("name") or "").lower()
        if key == "integration":
            return -float(project_stats(p).get("light_hours") or 0)
        return str(p.get(key) or "")
    try:
        return sorted(projects, key=kf, reverse=(key in ("modified", "created")))
    except Exception:
        return list(projects)


if __name__ == "__main__":   # 自检：默认模板可归一化、可存可读
    # v3.0.34：本自检必须与「用户真实配置」隔离——三档筛选参数自本期起可由用户
    # 自定义落盘，不隔离的话用户一改值这里的默认值断言就会变红（假失败）。
    import tempfile as _tf
    os.environ.setdefault("ASTRO_FILTER_CONFIG_DIR",
                          _tf.mkdtemp(prefix="aif_selftest_cfg_"))
    p = default_project("测试项目")
    p["sessions"].append(default_session("light", "Ha", 300, 40, r"H:\data\Ha"))
    project_stats(p)
    assert p["stats"]["light_frames"] == 40
    assert abs(p["stats"]["light_hours"] - round(40 * 300 / 3600.0, 2)) < 1e-9
    bad = {"name": "缺字段项目"}
    n = normalize_project(bad)
    assert n["gear"]["camera_type"] == "osc"
    assert n["process"]["canvas"] == CANVAS_VALUES["max"]   # v3.0.15：画幅默认最大化
    assert n["process"]["min_cover"] == "1"                 # v3.0.15：最小覆盖帧数(整数)
    # v3.0.14：缺省 screen / sky_norm / session.frames
    assert n["process"]["screen"] == "balanced"
    assert n["process"]["sky_norm"] is True
    # 带帧组的项目 normalize 后 frames 缺省补齐为 []
    p2 = default_project()
    p2["sessions"].append(default_session("light", "L", 120, 10, "d:/x"))
    n2 = normalize_project(p2)
    assert n2["sessions"][0]["frames"] == []
    assert n2["sessions"][0]["kind"] == "light"
    assert set(SCREEN_LEVELS.values()) == {"严格", "适中", "粗略"}
    # v3.0.34：改对「内置默认」比较——用户可能在配置目录里存了自定义值，
    # 拿字面量 80 断言会随用户配置变红（护栏同口径，见 _selftest_3034）。
    assert SCREEN_PRESETS_DEFAULT["strict"]["min_stars"] == 80
    # v3.0.34：自定义覆盖的「存 → 读 → 合并」往返
    assert screen_params("strict")["min_stars"] == 80          # 无自定义 = 内置
    _eff = screen_presets_effective()
    _eff["strict"]["min_stars"] = 123
    assert save_screen_presets(_eff)
    assert screen_params("strict")["min_stars"] == 123          # 覆盖生效
    assert screen_params("balanced")["min_stars"] == 50         # 未动的档不受影响
    assert reset_screen_presets()
    assert screen_params("strict")["min_stars"] == 80           # 恢复默认
    # 坏文件不该炸：只丢弃非法项
    assert clean_screen_overrides({"strict": {"min_stars": -5, "nope": 1},
                                   "bogus": {"min_stars": 9}}) == {}
    assert clean_screen_overrides({"coarse": {"fwhm_max": None}}) \
        == {"coarse": {"fwhm_max": None}}
    # v3.0.36：拉线三项进三档，并一路透传到引擎参数（填进预设但 filter_params
    # 不覆盖 = 白改，这里守住整条链）
    _fp = filter_params_for_project({"screen": "strict"})
    assert _fp["elongated_ratio"] == 1.8 and _fp["small_elongated_ratio"] == 1.4
    assert _fp["max_elongated_ratio"] == 0.02 and _fp["enable_elong"] is True
    assert filter_params_for_project({"screen": "coarse"})["enable_elong"] is False
    _eff = screen_presets_effective()
    _eff["strict"]["max_elongated_ratio"] = None      # 留空 = 不判占比
    assert save_screen_presets(_eff)
    assert filter_params_for_project(
        {"screen": "strict"})["max_elongated_ratio"] == 1.0
    assert reset_screen_presets()
    # v3.0.14：scan_frames 扫描 + 识别 + 分组（忽略已堆栈）
    import tempfile, shutil
    tmp = tempfile.mkdtemp(prefix="aif_scan_")
    try:
        def _mk_card(key, value):
            return ("%-8s= %s" % (key, value)).ljust(80)[:80]
        def _write_fit(path, **cards):
            blk = ""
            for k, v in cards.items():
                blk += _mk_card(k, v)
            blk += "END".ljust(80)
            blk = blk.ljust(2880)
            with open(path, "wb") as f:
                f.write(blk.encode("ascii"))
        _write_fit(os.path.join(tmp, "m31_ha_01.fit"),
                   **{"IMAGETYP": "'LIGHT'", "FILTER": "'Ha'", "EXPTIME": 300.0,
                      "DATE-OBS": "2026-09-20T22:00:00"})
        _write_fit(os.path.join(tmp, "m31_ha_02.fit"),
                   **{"IMAGETYP": "'LIGHT'", "FILTER": "'Ha'", "EXPTIME": 300.0,
                      "DATE-OBS": "2026-09-20T22:30:00"})
        _write_fit(os.path.join(tmp, "m31_ha_21.fit"),
                   **{"IMAGETYP": "'LIGHT'", "FILTER": "'Ha'", "EXPTIME": 300.0,
                      "DATE-OBS": "2026-09-21T21:00:00"})
        _write_fit(os.path.join(tmp, "dark_300.fit"),
                   **{"IMAGETYP": "'DARK'", "EXPTIME": 300.0,
                      "DATE-OBS": "2026-09-20T20:00:00"})
        _write_fit(os.path.join(tmp, "flat.fit"),
                   **{"IMAGETYP": "'FLAT'", "DATE-OBS": "2026-09-20T20:10:00"})
        _write_fit(os.path.join(tmp, "master_ha.fit"), OBJECT="'M31_stack'",
                   NCOMBINE=10, IMAGETYP="'LIGHT'")
        with open(os.path.join(tmp, "m31_Ha_300s.png"), "wb") as f:
            f.write(b"\x89PNG\r\n\x1a\n")   # 非 FITS，靠文件名推断
        sess = scan_frames(tmp)
        total = sum(s["count"] for s in sess)
        assert total == 6, "应识别 6 帧原始帧（2亮Ha夜1 + 1亮Ha夜2 + 1暗 + 1平 + 1png），实际 %d" % total
        assert all(s["kind"] in FRAME_KINDS for s in sess)
        # 夜1 的亮帧 Ha 300s 应合为一组，count==2
        g = [s for s in sess if s["kind"] == "light" and s["filter"] == "Ha"
             and s["date"] == "2026-09-20" and s["exposure"] == 300.0]
        assert len(g) == 1 and g[0]["count"] == 2, "夜1亮Ha300s 应合并为一组 count=2"
        # 已堆栈的 master_ha.fit 必须被忽略（无 session 含该文件名）
        all_names = [fr["name"] for s in sess for fr in s["frames"]]
        assert "master_ha.fit" not in all_names, "已堆栈帧不应被扫描进列表"
        assert "m31_Ha_300s.png" in all_names, "非FITS应按文件名识别并收入"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("project_model selftest ok")
