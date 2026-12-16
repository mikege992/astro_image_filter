# -*- coding: utf-8 -*-
"""project_model.paths —— 路径/文件名常量、配置目录、项目库与封面/设置/过程目录的读写口。

（自原单文件 `project_model.py` 拆分而来；对外接口由包 `__init__` 统一再导出，
调用方仍写 `import project_model as pm; pm.xxx`，无需改动。）

⚠️ 本模块是包内**最底层**之一：不得反向 import 任何兄弟模块，否则会形成导入环。
"""
from i18n import t  # i18n
import json
import os
import re
import sys

PROJECTS_FILENAME = "projects.json"
SCREEN_FILENAME = "screen_presets.json"    # v3.0.34：三档筛选参数自定义值
LIB_SCHEMA = 1
SCAN_EXTS = (".fits", ".fit", ".fts", ".cr2", ".nef", ".arw", ".raf", ".dng",
             ".orf", ".rw2", ".tif", ".tiff", ".png", ".jpg", ".jpeg")

# v3.1.76：扫描收帧时**整目录跳过**的文件夹名（小写比对）—— 这些位置放的是
# 后期处理的工作台，不是拍摄素材。用户 2026-10-22 报的就是 Siril 的 `stack`
# 目录被当成素材收了进来：
#   K:/NGC 6960_sub/stack/L_00008.fit      ← 后期中间文件
#   K:/NGC 6960_sub/stack/r_L_00008.fit    ← 已配准的中间文件
#   K:/NGC 6960_sub/stack/NGC 6960 MOSICA.png  ← 成品图
# ⚠️ 光看**文件名**分辨不出来：`L_00008.fit` 与真素材 `L_00108.fit` 同一套命名，
# 唯一区别就是父目录叫 stack —— 所以判据只能是目录名。
# ⚠️ 只比「相对素材根目录的路径段」，素材根本身叫 stack 时不会被误跳。
SCAN_SKIP_DIRS = frozenset((
    # 本程序自己的过程目录 / 旧成品（paths.PROCESS_SUBDIR 同名）
    "process_files", t("旧成品"),
    # v3.1.159：成品子目录（`astro_stack.PRODUCT_SUBDIRS` 的三个同名目录）。
    # 输出目录**常常就设成素材根目录本身**，于是成品（`stack_*.fits`）和 Siril 的
    # 中间文件（`m_00001.fit`）跟原始帧混在一棵树里，扫描会把它们当素材收进来。
    # 用户 2026-11-07 报的就是这个（J:/BNDH 的输出目录 = 素材根目录）。
    "32bit_out", "16bit_out", "png_out",
    # 常见后期工具与人工建的工作目录
    "process", "processed", "stack", "stacked", "stacks", "stacking",
    "aligned", "registered", "converted", "debayer", "debayered",
    "drizzle", "drizzled", "integrated", t("成品"),
))

# v3.1.76：扫描收帧时**跳过**的扩展名 —— 深空原始素材是 FITS / RAW，PNG、JPG、
# TIFF 在这一套流程里只会是成品图或截图，收进来只会污染帧组。
# ⚠️ 只作用于「项目扫描」与「② 筛选识别页收帧」；③ 对齐堆栈页仍按自己的
#    DEFAULTS_EXT 收（行星月面的 PNG/TIFF 序列在那里还要用）。
SCAN_SKIP_EXTS = frozenset((".png", ".jpg", ".jpeg", ".tif", ".tiff"))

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
# 数据目录（v3.1.66）：用户可以把它搬到别处
#
# 默认位置按平台定（Windows = `%APPDATA%\AstroImageFilter`）。用户可以把整个
# 数据目录搬到 D 盘 / 移动硬盘 / 同步盘 —— 做法是在**默认位置**留一张指针
# `datadir.json`（`{"data_dir": "D:/AstroData"}`），启动时读它。
#
# 为什么指针必须留在默认位置：数据目录本身被搬走了，指针要是跟着搬，就再也没
# 人知道新位置在哪。默认位置是**唯一一个程序永远找得到**的地方。
#
# 优先级：环境变量 `ASTRO_FILTER_CONFIG_DIR`（自检隔离用，设了它**不读指针**，
# 否则自检会读到用户真实的自定义目录）→ 指针指向的目录（可用时）→ 默认位置。
# --------------------------------------------------------------------------- #
DATADIR_FILENAME = "datadir.json"
DATADIR_KEY = "data_dir"

_CUSTOM_CACHE = None      # None=还没读；""=读过且没有自定义；其它=自定义目录


def default_config_dir():
    """平台默认的数据目录（不含任何覆盖）。"""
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


def datadir_pointer_path():
    """指针文件路径 —— **永远在默认位置**，不跟着数据目录搬。"""
    return os.path.join(default_config_dir(), DATADIR_FILENAME)


def _read_pointer():
    """读指针；文件不在 / 读坏 / 值为空 → ""（一律回退默认，坏文件不炸程序）。"""
    try:
        with open(datadir_pointer_path(), "r", encoding="utf-8") as f:
            data = json.load(f)
        p = str((data or {}).get(DATADIR_KEY) or "").strip()
        return os.path.abspath(os.path.expanduser(p)) if p else ""
    except Exception:
        return ""


def custom_data_dir(refresh=False):
    """用户设定的数据目录；没设 / 读不到 → ""。**不校验目录是否还在**。"""
    global _CUSTOM_CACHE
    if _CUSTOM_CACHE is None or refresh:
        _CUSTOM_CACHE = _read_pointer()
    return _CUSTOM_CACHE


def reset_config_dir_cache():
    """丢掉进程内缓存（改完指针、或换盘之后由界面调用）。"""
    global _CUSTOM_CACHE
    _CUSTOM_CACHE = None


def data_dir_state():
    """返回 `(状态, 路径)`，状态是 `default` / `custom` / `missing`。

    `missing` = 指针指向的目录当前不可用（移动硬盘没插 / 文件夹被删）。
    这时 `config_dir()` 暂用默认位置 —— 不能因为少一块盘就让整个软件打不开。
    """
    d = custom_data_dir()
    if not d:
        return "default", default_config_dir()
    if os.path.isdir(d):
        return "custom", d
    return "missing", d


def config_dir():
    """数据目录（**唯一出口**）：环境变量 → 自定义（可用时）→ 平台默认。"""
    override = os.environ.get("ASTRO_FILTER_CONFIG_DIR")
    if override:
        return override
    d = custom_data_dir()
    if d and os.path.isdir(d):
        return d
    return default_config_dir()


def set_data_dir(path):
    """设定数据目录；`path` 为空 = 改回默认位置。返回 `(ok, msg)`。

    只写指针，**不搬文件** —— 搬家由 `datadir.migrate_data_dir()` 负责，
    两者分开是为了「目标目录不可写 / 搬到一半失败」时不把用户指针改坏。
    """
    if os.environ.get("ASTRO_FILTER_CONFIG_DIR"):
        # 自检 / 临时隔离运行时指针不生效，写了只会污染真实环境
        return False, t("当前由环境变量 ASTRO_FILTER_CONFIG_DIR 指定位置，不能改用指针")
    p = str(path or "").strip()
    if not p:
        try:
            os.remove(datadir_pointer_path())
        except FileNotFoundError:
            pass
        except OSError as e:
            return False, t("删除指针文件失败：%s") % e
        reset_config_dir_cache()
        return True, t("已改回默认位置：%s") % default_config_dir()
    p = os.path.abspath(os.path.expanduser(p))
    if not os.path.isdir(p):
        return False, t("这个文件夹不存在或不可访问：%s") % p
    try:
        os.makedirs(default_config_dir(), exist_ok=True)
        tmp = datadir_pointer_path() + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({DATADIR_KEY: p}, f, ensure_ascii=False, indent=2)
        os.replace(tmp, datadir_pointer_path())
    except OSError as e:
        return False, t("写指针文件失败：%s") % e
    reset_config_dir_cache()
    return True, t("数据目录已设为：%s") % p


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
SETTINGS_FILENAME = "settings.json"

# 全局配置项键名（`settings.json` 的 `stack` 段）——「孤立尺寸出现次数上限」。
# 用途：分组前剔除外挂软件（Siril 等）逐帧裁出来的中间文件；默认 1，可选 1~3。
# 唯一修改入口 `pm.set_isolated_size_max_n()` / 读取口 `pm.isolated_size_max_n()`。
SETTINGS_ISOLATED_SIZE_MAX_N = "isolated_size_max_n"

# 全局配置项键名（`settings.json` 的 `stack` 段）—— 堆栈对齐参数（v3.1.59 新增）。
# 用途：全局设置页「堆栈对齐」卡片，所有项目共用；未设置时回引擎默认。
# 唯一修改入口 `pm.set_align_settings()` / 读取口 `pm.align_settings()`。
SETTINGS_ALIGN_MAX_ROT_DEG = "align_max_rot_deg"      # 允许的最大旋转角（度）
SETTINGS_ALIGN_MAX_STARS = "align_max_stars"          # 每帧参与匹配的星点数上限
SETTINGS_ALIGN_LOCAL_WARP = "align_local_warp"        # 残差场局部修正开关
SETTINGS_ALIGN_QUALITY_FILTER = "align_quality_filter"  # 对齐质量筛选开关
SETTINGS_ALIGN_REFINE = "align_refine"                # 迭代精修开关
SETTINGS_DEMOSAIC_QUALITY = "demosaic_quality"        # 去马赛克走 Malvar-He-Cutler（vs 双线性）
SETTINGS_WARP_INTERP = "warp_interp"                  # 对齐重采样插值：lanczos4 / linear

# 全局配置项（`settings.json` 的 `ui` 段）—— 星图页贴图的边缘柔化宽度（v3.1.185）。
# 单位是「占图片边长的百分比」：贴图落到天区上时，四周按这个宽度淡出。0 = 不留柔化
# （硬边直切）。唯一读取口 `pm.skymap_feather()` / 写入口 `pm.set_skymap_feather()`。
SKYMAP_FEATHER_KEY = "skymap_feather_pct"
SKYMAP_FEATHER_DEFAULT = 14
SKYMAP_FEATHER_MIN = 0
SKYMAP_FEATHER_MAX = 40

# 全局配置项（`settings.json` 的 `ui` 段）—— 星图页「地面」层用的观测地点（v3.1.187）。
# 地面 = 地平线以下那块（实际看不到星空），画在哪儿取决于「站在什么纬度」和「现在几点」，
# 所以必须知道地点。程序从来没收过地理位置，默认给北京（与「拍摄计划」工具一致）；
# 用户可在「全局设置 → 界面与显示 → 星图贴图」里改成自己常去的地方。
# 唯一读取口 `pm.skymap_site()` / 写入口 `pm.set_skymap_site()`。东经、北纬为正。
SKYMAP_SITE_LAT_KEY = "skymap_site_lat"
SKYMAP_SITE_LON_KEY = "skymap_site_lon"
SKYMAP_SITE_LAT_DEFAULT = 39.904
SKYMAP_SITE_LON_DEFAULT = 116.407
SKYMAP_SITE_LAT_LIMIT = 89.9      # 别贴到极点：cos(纬度) 归零会让赤经算不出来
SKYMAP_SITE_LON_LIMIT = 180.0


def settings_path():
    """全局设置文件路径（`config_dir()/settings.json`）。"""
    return os.path.join(config_dir(), SETTINGS_FILENAME)


def load_settings():
    """读全局设置。文件不存在 / 读坏 / 顶层不是对象 → 一律 `{}`（口径同 R4）。"""
    try:
        with open(settings_path(), "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_settings(data):
    """原子写全局设置（先写 .tmp 再 os.replace，写坏不留半个 JSON）。"""
    try:
        os.makedirs(config_dir(), exist_ok=True)
        path = settings_path()
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
        return True
    except Exception:
        return False


def get_ui_state(key, default=None):
    """读一项**界面状态**（`ui` 段）：记住用户上次的手势、展开态这类偏好。"""
    ui = load_settings().get("ui")
    return ui.get(key, default) if isinstance(ui, dict) else default


def set_ui_state(key, value):
    """写一项界面状态。value 传 `None` 表示删掉这一项（不留垃圾键）。"""
    data = load_settings()
    ui = data.get("ui")
    if not isinstance(ui, dict):
        ui = {}
    if value is None:
        ui.pop(key, None)
    else:
        ui[key] = value
    if ui:
        data["ui"] = ui
    else:
        data.pop("ui", None)
    return save_settings(data)


def normalize_skymap_feather(value):
    """任意输入 → 合法的柔化宽度（整数百分比，钳在 0~40）；认不出回默认 14。"""
    try:
        n = int(round(float(value)))
    except (TypeError, ValueError):
        return SKYMAP_FEATHER_DEFAULT
    return max(SKYMAP_FEATHER_MIN, min(SKYMAP_FEATHER_MAX, n))


def skymap_feather():
    """星图贴图的边缘柔化宽度（%）—— 该项**唯一**的读取入口。"""
    return normalize_skymap_feather(
        get_ui_state(SKYMAP_FEATHER_KEY, SKYMAP_FEATHER_DEFAULT))


def set_skymap_feather(value):
    """写星图贴图的柔化宽度。value 传 `None` 表示删掉该项、回默认。"""
    if value is None:
        return set_ui_state(SKYMAP_FEATHER_KEY, None)
    return set_ui_state(SKYMAP_FEATHER_KEY, normalize_skymap_feather(value))


def normalize_skymap_lat(value):
    """任意输入 → 合法纬度（-89.9 ~ 89.9）；认不出回默认。"""
    try:
        v = float(value)
    except (TypeError, ValueError):
        return SKYMAP_SITE_LAT_DEFAULT
    if v != v:                                   # NaN
        return SKYMAP_SITE_LAT_DEFAULT
    return max(-SKYMAP_SITE_LAT_LIMIT, min(SKYMAP_SITE_LAT_LIMIT, v))


def normalize_skymap_lon(value):
    """任意输入 → 合法经度（-180 ~ 180，东经为正）；认不出回默认。"""
    try:
        v = float(value)
    except (TypeError, ValueError):
        return SKYMAP_SITE_LON_DEFAULT
    if v != v:
        return SKYMAP_SITE_LON_DEFAULT
    return max(-SKYMAP_SITE_LON_LIMIT, min(SKYMAP_SITE_LON_LIMIT, v))


def skymap_site():
    """星图「地面」层用的观测地点 `(纬度, 经度)` —— 该项**唯一**的读取入口。"""
    return (normalize_skymap_lat(get_ui_state(SKYMAP_SITE_LAT_KEY,
                                              SKYMAP_SITE_LAT_DEFAULT)),
            normalize_skymap_lon(get_ui_state(SKYMAP_SITE_LON_KEY,
                                              SKYMAP_SITE_LON_DEFAULT)))


def set_skymap_site(lat, lon):
    """写观测地点。lat / lon 传 None 表示各自回默认。

    两键分两次落盘（`set_ui_state` 每次整份读改写）：这里只在设置页点「保存」时
    调用，不存在高频写；第二次失败也只是经度没更新，不至于把文件写坏。
    """
    if lat is None:
        ok_lat = set_ui_state(SKYMAP_SITE_LAT_KEY, None)
    else:
        ok_lat = set_ui_state(SKYMAP_SITE_LAT_KEY, normalize_skymap_lat(lat))
    if lon is None:
        ok_lon = set_ui_state(SKYMAP_SITE_LON_KEY, None)
    else:
        ok_lon = set_ui_state(SKYMAP_SITE_LON_KEY, normalize_skymap_lon(lon))
    return bool(ok_lat and ok_lon)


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


PROCESS_SUBDIR = "process_files"      # 过程文件子目录名
#  ↑ 与引擎 `astro_stack.PROCESS_SUBDIR` 同名同义（两处必须一致）


def process_dir_of(proj):
    """**过程文件目录 —— 唯一出口（v3.0.81）**。

    星点缓存 / 对齐数据 CSV / 运行流水 / 运行台账 / 筛选报告 / 筛选缓存 /
    堆栈结果 —— 全部落这一个目录，素材目录里只剩素材与成品。

    规则（顺序即优先级）：
      ① 项目设了 `output.process_dir`（详情页「过程目录」框）→ 原样用它；
      ② 没设 → `<素材目录>\\process_files`。素材目录取 `raw_dir`，没有则退到
         「帧组首个亮帧所在文件夹」——与引擎 `process_dir` 为空时的兜底一致；
      ③ 连基准目录都没有 → ""（由调用方决定退到哪）。

    背景：引擎（astro_stack）v1.13 起就默认落 `<源帧文件夹>\\process_files`，
    但 v3.0.47 新建项目时把本字段**显式填成了素材目录本身**，而引擎的规矩是
    「填了就直接用该目录、不再套子目录」→ 过程文件又散回素材目录根。
    v3.0.81 起新建填 `<素材目录>\\process_files`，旧值由 `migrate_process_dir()`
    在打开详情页时修正。
    """
    o = proj if isinstance(proj, dict) else {}
    d = str((o.get("output") or {}).get("process_dir") or "").strip()
    if d:
        return d
    base = str(o.get("raw_dir") or "").strip() or first_frame_dir(o)
    return os.path.join(base, PROCESS_SUBDIR) if base else ""


def default_process_dir(proj):
    """（旧名，等价 `process_dir_of`；保留给既有调用点，新代码请用后者）"""
    return process_dir_of(proj)


def migrate_process_dir(proj):
    """把「过程目录被填成素材目录本身」的旧项目修正成 `<素材目录>\\process_files`。

    v3.0.81：只改**能确定是旧自动值**的（值恰好等于素材目录 / 输出目录 /
    帧组首个亮帧目录）；**用户手填的其它目录一律不碰**。
    返回 `(changed, old, new)`：changed 为 True 时由调用方负责把 proj 落库。
    """
    if not isinstance(proj, dict):
        return False, "", ""
    out = proj.get("output")
    if not isinstance(out, dict):
        return False, "", ""
    cur = str(out.get("process_dir") or "").strip()
    if not cur:
        return False, "", ""

    def _norm(x):
        try:
            return os.path.normcase(os.path.abspath(str(x)))
        except (OSError, ValueError, TypeError):
            return ""

    c = _norm(cur)
    for x in (proj.get("raw_dir"), out.get("dir"), first_frame_dir(proj)):
        if x and c == _norm(x):
            new = os.path.join(cur, PROCESS_SUBDIR)
            out["process_dir"] = new
            return True, cur, new
    return False, cur, cur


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
