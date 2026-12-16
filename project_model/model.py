# -*- coding: utf-8 -*-
"""project_model.model —— 项目模板、字段补齐与归一化、项目库读写、排序。

（自原单文件 `project_model.py` 拆分而来；对外接口由包 `__init__` 统一再导出。）
"""
from i18n import t  # i18n
import copy
import json
import os
import time

import gear_presets as gp

from .grouping import DEFAULT_POINTING_TOL_PCT, normalize_pointing_suggest
from .paths import LIB_SCHEMA, config_dir, library_path, project_stats
from .screen import (ALIGN_STRGY_VALUES, ALIGN_VALUES, CAMERA_TYPES, CANVAS_VALUES,
                     FRAME_KINDS, GPU_VALUES, PAR_VALUES, REF_VALUES, SCREEN_LEVELS,
                     SEG_TEXTS, SKY_NORM_LEVELS, SRC_TEXTS, STACK_VALUES, TARGET_TYPES,
                     norm_kappa)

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
def default_project(name=t("新建项目")):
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
        # v3.0.65：天区分组门槛（偏移超过「视场 × 该百分比」就算换片）。
        # 默认 50 = 半个视场；每项目可调（详情页帧组卡有入口）。
        "pointing_tol_pct": DEFAULT_POINTING_TOL_PCT,
        # v3.1.3：**上次扫描留下的原始素材清单**（筛掉成品/中间文件之后的帧路径
        # 集合，排序后存）。用途 = 下次点「扫描」时比对素材有没有增减：
        #   · 一样 → 分组不动（除非用户改过门槛值）；
        #   · 增加 / 减少 → 按三级规则完整重跑一遍。
        # ⚠️ 它必须记**扫描那一刻**的清单，不能拿 `sessions` 反推——用户按过
        # 「重新分组」后 `sessions` 已是三级分组结果，反推出来的清单会失真。
        "scan_manifest": [],
        # v3.1.4：上次扫描/重新分组时**实际生效**的门槛值（用来判断用户有没有改过
        # 门槛框）。与 `pointing_tol_pct` 分开：后者是「当前在用值」，
        # 这个是「上次算分组时用的值」，两者不等 = 用户改过 → 需要重算第三层。
        "group_tol_pct": 0.0,
        # v3.1.35：天区门槛的**建议区间**（详情页门槛框旁边那行小字），
        # `{"lo","hi","mid","ratio"}` 或 None（＝算不出 / 还没算过 → 不显示小字）。
        # 由 `pm.suggest_pointing_tol_range()` 算，只在「首次扫描 / 素材有增减重扫」
        # 时更新一次（那时本来就要读全部帧头，增量成本可忽略）。
        # ⚠️ 别在**显示路径**上现算 —— 它要逐帧读头卡，千帧项目是秒级。
        "pointing_tol_suggest": None,
        # v3.1.73：算出上面那个建议值时用的**算法版本**（`pm.SUGGEST_ALGO`）。
        # 与建议值分开存：算不出建议时它是 None，光看它分不开「没算过」和「算过但
        # 没有」，这里留个版本戳就能分开 —— 老项目（空串）下次进详情页/重扫会补算一次。
        "pointing_tol_suggest_algo": "",
        # v3.1.60：**这几组是用户手动划分过的**（详情页漂移图上用过「合并 / 拆分」）。
        # True → 一键执行**不再按坐标重算分组**，直接照 `sessions` 现在的划分出图
        # （用户口径：手动改完就该按新的划分处理）。扫描 / 重新分组会清回 False，
        # 因为那两个动作的语义本来就是「按坐标重算」。
        "sessions_manual": False,
        "cover": "",              # 封面图路径（空=用默认星空占位）
        # v3.0.49：封面缩略图**落盘**。`cover` 是**源图**（用户选的那张大图），
        # `cover_file` 才是界面显示用的小缩略图——二者不要混用。
        "cover_file": "",         # 生成的封面缩略图文件（<配置目录>/project_covers/）
        "cover_origin": "",       # 来源：手动指定 / 成片导出 / 堆栈成品 / 默认封面
        "cover_error": "",        # 上次生成失败的原因（成功为空）
        # v3.1.192：星图贴图的在线星点解析结果（见 `project_model.skymap_solve`）。
        # 空 dict = 没解过，星图退回帧头坐标兜底。里面有 ra/dec/fw/fh/pixscale/orient
        # 和 `sig`（哪张图+修改时间）；图换了 sig 对不上，自动当过期处理。
        "sky_solve": {},
        "status": t("进行中"),        # 进行中 / 已完成 / 搁置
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
        # v3.1.179：本轮扫描「每个组新增了几帧」→ {session_key: 帧数}。
        # 帧组表把它显示成 `1015（新增 120）`，保留到下一次扫描；
        # 某组堆出图后由 `_clear_scan_added()` 删掉它那一项。
        "scan_added": {},
        # v3.1.201：哪些组被**手动筛过**（人真的改过结论 / 删过帧）→
        # {session_key: "YYYY-MM-DD HH:MM:SS"}。帧组表显示成「已手动筛选」；
        # 堆栈时把这个时间抄进台账（`screened_at`），之后时间变了就判「有变化、
        # 该重堆」。只进筛选页点了一遍开始、没动手的组不会记。
        "manual_screened": {},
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
            "src_mode": t("指定目录"),
            "src_dir": "",
            "screen": "balanced",    # v3.0.14：筛选参数三档（严格/适中/粗略）
            "align": "similarity",
            "align_strategy": "chain",
            "stack": "kappa",
            "ref": "best",
            "ref_frame": "",
            "kappa": "3",
            "kappa_iters": "3",
            # v1.21：非对称剔除阈值（留空 = 与 kappa 对称，即旧行为）；高侧收紧清热像素、
            # 低侧放宽保住无平场时边缘的暗弱信号
            "kappa_low": "",
            "kappa_high": "",
            # v1.21：稳健 σ（默认关）——开=中位数起点 + 1.4826×MAD，压制固定图案热像素；
            # 实测会把星翼当真离群裁掉（亮星测光暗约 3%），素材无孤立热点时保持关闭
            "robust_sigma": False,
            # v3.0.57：默认改为**不分段：全部帧一起叠加**（用户要求）。
            # 判定「不分段」一律用末项 SEG_TEXTS[-1]（v3.0.51 起索引含义已变）。
            # v3.1.87：分段策略下线，永远是不分段；`seg_min_frac` 同步落到 0。
            "seg": SEG_TEXTS[-1],
            "seg_min_frac": "0",
            "canvas": CANVAS_VALUES["max"],   # v3.0.15：画幅默认最大化
            "min_cover": "1",                  # v3.0.15：最小覆盖帧数（整数；引擎语义，非百分比）
            # v3.1.210：**自动跳过离群帧**的门槛（百分比，默认 20；"0" = 关闭）。
            # 一键执行堆栈前，按上次对齐数据逐帧试跳：跳过它后交集画幅面积能多出
            # 这个百分比才跳，否则停。不删原始帧、不改分组，只影响本次堆栈。
            # 用户 2026-12-07：「一键自动堆栈时不能因为漂移过大导致画幅太小」；
            # 同日追加「这个参数应该调的更大一些」→ 3 → 20（更严，少跳、防误伤）。
            "auto_drop_pct": "20",
            # v3.1.11：并行档位 / GPU 已改为**全局设置**（`settings.json` 的 perf 段，
            # 所有项目共用）—— 详情页不再有入口、一键执行也不读这两个键。此处保留
            # 新建默认值只为「存档字段完整」（下方 normalize 也会补），改它们不再有效果；
            # 唯一出口见 project_model.screen.perf_settings()。
            "parallel": "balanced",
            "gpu": "auto",
            # v3.1.26：天光处理档位（唯一出处 pm.SKY_NORM_LEVELS）—— 一个下拉同时管
            # 「组归一化」与「帧内减曲面」：off / group / flat / both / auto。
            # 默认 auto（全自动，按筛选结论决定；没跑筛选时回退「只做组 · 加性平移」）。
            "sky_norm_level": "auto",
            "sky_norm": True,        # v3.0.14：组归一化默认开启（引擎开关，由档位派生）
            "sky_norm_mode": "add",  # v1.21：add=加性平移（默认，保通量）；mul=乘性缩放（拉平混滤镜透过率差）
            "sky_flat_order": 1,     # v3.1.26：帧内减曲面阶数（1=倾斜平面 / 2=平面+弯曲）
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


def normalize_sky_solve(value):
    """星图解析结果 → 规范 dict；坏值 / 缺项一律清空（＝没解过，走兜底）。

    宁可退回帧头坐标，也不拿半截数据去算贴图 —— 一个 NaN 会让贴图飞到天球另一头。
    """
    if not isinstance(value, dict) or not value:
        return {}
    out = {}
    for k in ("ra", "dec", "fw", "fh", "pixscale", "orient"):
        try:
            v = float(value.get(k))
        except (TypeError, ValueError):
            return {}
        if v != v or not (-1e6 < v < 1e6):      # NaN / 离谱值
            return {}
        out[k] = v
    if not (out["fw"] > 0 and out["fh"] > 0):
        return {}
    out["ra"] = out["ra"] % 360.0
    for k in ("w", "h", "job", "up_side", "parity"):
        try:
            out[k] = int(value.get(k) or 0)
        except (TypeError, ValueError):
            out[k] = 0
    for k in ("file", "src", "sig", "at"):
        out[k] = str(value.get(k) or "")
    # v3.1.207：图像四角的天球坐标（左上 右上 左下 右下），标定文件直接算的。
    # 形状不对就整项丢掉 —— 宁可退回旧算法，也不能拿坏点去画图。
    cs = value.get("corners")
    if isinstance(cs, list) and len(cs) == 4:
        ok = True
        for pt in cs:
            try:
                a, d = float(pt[0]), float(pt[1])
            except (TypeError, ValueError, IndexError):
                ok = False
                break
            if a != a or d != d or not (-720.0 < a < 720.0 and -90.0 < d < 90.0):
                ok = False
                break
        if ok:
            out["corners"] = [[round(float(pt[0]) % 360.0, 6), round(float(pt[1]), 6)]
                              for pt in cs]
    return out


def normalize_project(proj):
    """读盘后补齐字段 + 修正非法取值（非法值一律回退默认，不写盘）。"""
    if not isinstance(proj, dict):
        return default_project()
    # v3.1.26：天光档位迁移要在 _fill 之前判断 —— _fill 会把缺键补成默认的 "auto"，
    # 之后就分不清「老项目从没有这个键」与「用户选了 auto」了。老项目主动关过
    # sky_norm（False）的要保持「关闭」，其余升到「全自动」（用户口径）。
    _had_sky_level = isinstance(proj.get("process"), dict) \
        and ("sky_norm_level" in proj["process"])
    p = _fill(proj, default_project(proj.get("name") or t("新建项目")))
    if not p.get("id"):
        p["id"] = new_id()
    # v3.0.49：封面三字段一律归一成字符串——老库里没有这些键时由 _fill 补 ""，
    # 若被写成 None / 数字，界面 `os.path.isfile(None)` 会抛，故再兜一层。
    for _k in ("cover", "cover_file", "cover_origin", "cover_error"):
        p[_k] = str(p.get(_k) or "")
    # v3.1.192：星图在线解析结果同样收口（坏值清空 → 星图退回帧头坐标兜底）
    p["sky_solve"] = normalize_sky_solve(p.get("sky_solve"))
    # v3.1.35：天区门槛「建议区间」只认规范 dict，其余（缺键 / 手改坏 / NaN）
    # 一律清成 None —— 界面按「没有建议」处理（不显示小字），而不是读的时候崩。
    p["pointing_tol_suggest"] = normalize_pointing_suggest(
        p.get("pointing_tol_suggest"))
    # v3.1.73：建议算法的版本戳 —— 归一成字符串；数字 / None / 手改坏一律当空串
    # （＝「没按当前算法算过」，下次触发重算，不会因为一个脏值卡住不动）。
    _sa = p.get("pointing_tol_suggest_algo")
    p["pointing_tol_suggest_algo"] = _sa if isinstance(_sa, str) else ""
    # v3.1.60：手动划分标记归一成 bool —— 库里可能是 "0"/"false"/None（手改坏），
    # 而 `pipeline_runner.stackable_groups()` 要靠它决定「要不要重算分组」，
    # 非空字符串一律会被当 True，所以这里必须收口。
    p["sessions_manual"] = bool(p.get("sessions_manual"))
    # v3.1.179：「本轮扫描每组新增帧数」只认 dict（{组身份键: 帧数}），手改坏 / None 清空
    _sa2 = p.get("scan_added")
    p["scan_added"] = _sa2 if isinstance(_sa2, dict) else {}
    # v3.1.201：手动筛选记录只认 dict，且值必须是字符串（键是组身份键）。
    # 手改坏 / None 一律清空 —— 读的时候 `manual_screened_at()` 只按字符串比较。
    _ms = p.get("manual_screened")
    p["manual_screened"] = ({str(k): str(v) for k, v in _ms.items()}
                            if isinstance(_ms, dict) else {})
    g = p["gear"]
    if g.get("camera_type") not in CAMERA_TYPES:
        g["camera_type"] = "osc"
    c = p["calib"]
    if c.get("mode") not in ("library", "session", "off"):
        c["mode"] = "library"
    pr = p["process"]
    if pr.get("canvas") not in CANVAS_VALUES.values():
        pr["canvas"] = CANVAS_VALUES["min"]
    # v3.1.210：自动跳过离群帧的门槛，缺键补 "20"（关闭＝"0"）；脏值也退回 20，
    # 免得界面里出现空框、一键执行拿到 None。
    _ad = str(pr.get("auto_drop_pct") or "").strip()
    try:
        _adv = float(_ad)
    except (TypeError, ValueError):
        _adv = 20.0
    pr["auto_drop_pct"] = "0" if _adv <= 0 else ("%g" % _adv)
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
    # ★★ v3.1.87：分段策略已下线（界面无入口，见 `SEG_TEXTS` 上方说明）。
    #   这里把**所有**历史值（含「只堆最大段」「逐段全部输出」）一律归一到末项
    #   （不分段）—— 已经不是「只修非法值」了，是「这档参数不再存在」。
    #   老项目照着旧值重跑会被判「参数有变化」，属预期：原来只堆最大段会丢帧。
    if pr.get("seg") != SEG_TEXTS[-1]:
        pr["seg"] = SEG_TEXTS[-1]
    if str(pr.get("seg_min_frac") or "").strip() not in ("", "0", "0.0"):
        pr["seg_min_frac"] = "0"
    if pr.get("src_mode") not in SRC_TEXTS:
        pr["src_mode"] = SRC_TEXTS[2]
    if pr.get("screen") not in SCREEN_LEVELS:
        pr["screen"] = "balanced"
    if "sky_norm" not in pr:          # v3.0.14：缺省默认开启
        pr["sky_norm"] = True
    # v1.21：新增键的就地补缺（旧库无这两项时给安全默认——留空/加性，与旧行为一致）
    pr.setdefault("kappa_low", "")
    pr.setdefault("kappa_high", "")
    pr["robust_sigma"] = bool(pr.get("robust_sigma", False))
    if pr.get("sky_norm_mode") not in ("add", "mul"):
        pr["sky_norm_mode"] = "add"
    # v3.1.26：天光档位的补缺 / 迁移（R4 只增不改）。
    #   ① 已有合法档位 → 原样保留，用户选过的值一律不动；
    #   ② 缺键或非法 → 由老的 sky_norm 反推：**主动关过的（False）保持「关闭」**，
    #      其余（含从没动过的缺省 True）升到「全自动」—— 用户口径「开着的升到全自动」。
    # ⚠️ 判据必须是「原档里本来就没有这个键」—— _fill 会把缺键补成默认的 "auto"，
    # 那是个合法值，光看「值非法」的话老项目永远进不了迁移分支。
    if (not _had_sky_level) or (pr.get("sky_norm_level") not in SKY_NORM_LEVELS):
        pr["sky_norm_level"] = ("off" if (not _had_sky_level
                                          and pr.get("sky_norm") is False) else "auto")
    try:
        pr["sky_flat_order"] = 1 if int(pr.get("sky_flat_order") or 1) < 2 else 2
    except (TypeError, ValueError):
        pr["sky_flat_order"] = 1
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
_LIB_CACHE = {"key": None, "data": None}


def load_library():
    """读取项目库；文件不存在 / 损坏时返回空库（调用方按空列表处理）。

    v3.1.216：按「文件修改时间 + 字节数」缓存**标准化之后**的结果。库有 52 MB 时
    一次 `load_library()` 要 2 秒（大头是 34 个项目的 `normalize_project`），
    而启动过程中主窗口、项目库页、星图页会各读一次 —— 实测白花 4 秒。
    命中缓存时走 `deepcopy`（52 MB 约 0.4 秒），调用方拿到的是**独立副本**，
    改了也不会污染缓存；`save_library` 写完文件 mtime 一变，缓存自动失效。
    """
    path = library_path()
    try:
        st = os.stat(path)
        key = (path, int(st.st_mtime_ns), int(st.st_size))
    except OSError:
        return []
    cache = _LIB_CACHE
    if cache.get("key") == key and cache.get("data") is not None:
        return copy.deepcopy(cache["data"])
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            return []
        items = data.get("projects")
        if not isinstance(items, list):
            return []
        result = [normalize_project(p) for p in items if isinstance(p, dict)]
        cache["key"], cache["data"] = key, result
        return copy.deepcopy(result)
    except Exception:
        return []


def save_library(projects):
    """原子写库（先 .tmp 再替换）。projects 为 dict 列表。

    v3.1.161：写之前先判「这一版是不是离奇地瘦了」—— 只要旧库 >1 MB 而新内容
    不到它的一半，就先把旧文件另存一份 `projects.json.before-shrink-<时间>`。
    起因是 2026-11-07 那次事故：34 个项目的库在一瞬间只剩 1 个（`loadsave.save()`
    在 `lib is None` 时走了 `save_library([p])`，见那边的注释）。多留一份的成本
    只有几十毫秒，丢掉的是一整晚的整理工作。
    """
    try:
        os.makedirs(config_dir(), exist_ok=True)
        path = library_path()
        tmp = path + ".tmp"
        payload = {"schema_version": LIB_SCHEMA,
                   "projects": [normalize_project(p) for p in projects]}
        blob = json.dumps(payload, ensure_ascii=False, indent=2)
        try:
            old_size = os.path.getsize(path)
        except OSError:
            old_size = 0
        if old_size > (1 << 20) and len(blob.encode("utf-8")) * 2 < old_size:
            try:
                import shutil
                shutil.copy2(path, "%s.before-shrink-%s"
                             % (path, time.strftime("%Y%m%d_%H%M%S")))
            except Exception:
                pass
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(blob)
        os.replace(tmp, path)
        return True
    except Exception:
        return False


def upsert_library_project(p):
    """把**一个**项目写进库（按 id 覆盖或追加），其它项目原样保留。

    ★ 绝对不要用 `save_library([p])` 代替它 —— 那是「整库只剩这一个项目」，
      2026-11-07 的事故就是这么把 34 个项目写没的。
    """
    if not isinstance(p, dict) or not p.get("id"):
        return False
    try:
        projects = load_library()
    except Exception:
        projects = []
    pid = str(p.get("id"))
    for i, it in enumerate(projects):
        if str(it.get("id")) == pid:
            projects[i] = p
            break
    else:
        projects.append(p)
    return save_library(projects)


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
