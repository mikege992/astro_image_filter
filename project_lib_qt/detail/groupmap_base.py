# -*- coding: utf-8 -*-
"""project_lib_qt.detail.groupmap_base —— 漂移图的常量与纯数据函数。

（v3.1.132 自 `groupmap.py`（2718 行）按职责拆出；`groupmap.py` 仍是统一入口，
  `from .groupmap import X` 的写法无需改动。）

本文件装两样东西：

1. **全部常量**：滤镜荧光色表、绘制强度（填充/描边/透明度）、拼接模式透明度、
   缓存文件名与版本号。三个文件都要用，放这里避免互相 import。
2. **纯数据函数**：把项目里的帧记录折算成「漂移图要画的点 / 框 / 成品位图」。
   没有 Qt 依赖，可以脱离界面单独调用与测试。

上游：`project_model`（项目数据）+ `galign`（天区校准）。
下游：`groupmap_view`（绘制）、`groupmap_data`（读缓存 / 与表格联动）。
"""
import csv
import json
import math
import os
import traceback

import project_model as pm

from . import galign

# 图高下限（8pt 栅格，25 格）。v3.1.38 起漂移图**不再定死 200**：它和原始帧 /
# 成品图并列为预览卡的一个视图，切过去就吃满整张卡（`QSizePolicy.Expanding`），
# 这里只保一个「再挤也别小于 200」的下限。
GROUPMAP_H = 200
# 缓存（落在项目的过程文件目录；只存坐标，不存像素）
_CACHE_NAME = "group_map.json"
# v3.1.41：点从 (x, y, 夜, 组号) 变 (x, y, 夜, 组号, 滤镜序号) —— 旧缓存没有滤镜，版本 +1
# v3.1.44：多存一列「每点的路径短键」，于是**重新分组后不用重读帧头**：
#          帧集合没变就按路径把旧坐标配上新组号（用户 2026-10-17：重组后视框要实时更新）。
# v3.1.103：每点多存「该帧视场宽/高」两列 —— 大框（画幅三档）要按组算，不能再吃
#           全项目众数（混整幅/半幅时半幅组会被画成整幅大小）。旧缓存没有这两列，
#           版本 +1 让它重算一次。
# ★★ v3.1.178：赤经中心从「算术平均」改成「圆周平均」（v3.1.177 的修复）。
#           赤经跨 0 点的项目，旧坐标整体偏了 60~170 度（宇宙问号实测 x≈-66.9，
#           正确应是 ±1）。**缓存不失效的话，点用旧坐标、贴图用新坐标，两者差
#           65 度 —— 屏幕上就是「贴图和漂移框相距甚远」**（用户 2026-11-23 报的
#           正是这个）。版本 +1，让所有旧缓存重算一次。
# ★★ v3.1.208：漂移图坐标优先用**上次对齐的真实位移**（reg_data.csv），帧头坐标
#           只在没有对齐结果时兜底。Seestar 一类设备的帧头写的是**计划指向**，
#           同一晚几十帧的 RA/DEC 几乎一样（实测 SH2-273：帧头跨度 40px，实际
#           偏移 737px）—— 旧缓存里那些「挤成一团」的坐标必须作废，否则图上
#           永远看不出偏离。版本 +1。
# ★★ v3.1.209：对齐覆盖率门槛 90% → 50%。用户加了素材之后（890 帧里只有
#           792 帧有对齐记录 = 89%）整批不替换，图上又退回「挤成一个小点」，
#           看着就像上一版没生效。旧缓存是在那个错误前提下算的，作废重算。
_CACHE_V = 8
# 滤镜色：**一个滤镜一个荧光色**（用户 2026-10-17 定：「不同滤镜用不同的颜色，不要统一
# 用亮蓝的，可以用荧光紫」）。已知滤镜名固定映射 —— 同一个滤镜在哪个项目里都是同一个
# 颜色；没登记的滤镜按出现顺序从后备色板取，同一个项目内保持稳定。
# ★ 这套色比底层组色（低饱和）**亮一档、饱和一档**：层级上画幅框是「结论」，要比
#   组框显眼；色相则错开，不至于看成一类东西。
_FILTER_COLORS = {
    "LP": "#c77dff",        # 荧光紫（主色，用户点名）
    "IRCUT": "#5ef0a8",     # 荧光绿
    "HA": "#ff6ec7",        # 荧光粉
    "OIII": "#5ce1f0",      # 荧光青
    "SII": "#ffb454",       # 荧光橙
    "UVIR": "#5ef0a8",
    "": "#c9c9c9",          # 老项目没记滤镜 → 中性灰白
}
_FILTER_FALLBACK = ("#c77dff", "#5ef0a8", "#5ce1f0", "#ffb454",
                    "#ff6ec7", "#b6f05e", "#ff8a5c", "#9fa8ff")
# 没分到组的帧（组号 < 0）用这个灰
_NO_GROUP_COLOR = "#7a7a7a"
# —— 绘制强度 ——
# 底色块（组中心范围）：淡填充，只做「这一组拍在哪儿」的底
_FILL_ALPHA = 58
_STROKE_ALPHA = 150
# 画幅框（成品范围）：v3.1.41 起**全部画**。只描边不填色 —— 它的面积通常覆盖好几个
# 组（`max` 档下一整幅视场 + 跨度），填色会把底下所有东西糊掉。
_CANVAS_ALPHA = 205
# v3.1.50：画幅框线宽 1.8 / 3.0 → 1.0 / 1.6（用户 2026-10-17：「外框显示太粗了，
# 改细一点」）。1.0 与组框同粗，层次感改由**透明度**（205 vs 150）和滤镜亮色承担 ——
# 画幅框的边长本来就比组框大一圈，靠尺寸已经能分辨，不必再加粗。
_CANVAS_W = 1.0
_CANVAS_W_HOT = 1.6
# ★★ v3.1.98：**铺着成品图时**框线一律压到 20%（用户 2026-10-24：「在贴图预览的时候，
# 线框挡住视线了，把线框的透明度降低到 20%」）。22 个画幅框 + 组框色块叠在图上，205 的
# 荧光紫几乎把星云盖住；框此时的职责只是「标出边界」，不该抢图。
# 纯线框视图（没铺图）仍用原强度 —— 那时框是主角。选中 / 悬停的那一组不压，否则选不中
# 也看不见反馈。
_CANVAS_ALPHA_PROD = 51     # 20%
_FILL_ALPHA_PROD = 18       # 组框填充：58 → 18（约 7%）
_STROKE_ALPHA_PROD = 51     # 组框描边：150 → 51
# 悬停 / 点选：其余组降透明度（默认态不压暗 —— 框数量已是「组数」量级）
_DIM_IDLE = 1.0
# v3.1.58：0.22 → **0.5**（用户 2026-10-18 定：「选中的组亮度不变，其他亮度降低 50%」）。
# 同时把「点选」从「只认一个组」升级为**集合**（可多选，见 `_sel_gis`）。
_DIM_OTHER = 0.5
_FILL_ALPHA_HOT = 96       # 悬停 / 选中：填充提到 ~38%
_STROKE_W = 1.0            # 统一 1px（Qt 逻辑坐标已含设备像素比，高 DPI 自动适配）
_STROKE_W_HOT = 2.6        # 悬停：+1.6px
# 门槛框：灰白虚线（用户 2026-10-17 定：原方案的「白／灰门槛框」，不用黄）
_TOL_COLOR = "#d8d8d8"
# —— v3.1.109 拼接模式（人工拼马赛克） ——
# 开关存哪个键（`settings.json` 的 `ui` 段，与成品图开关同款，所有项目共用）
_MOSAIC_UI_KEY = "groupmap_mosaic"
# 贴图透明度。v3.1.114 起绘制只用 `_IDLE` 与 `_DRAG` 两个值：
#   · 一片没选 → 全部 `_IDLE`（浏览）
#   · 选中 / 正在拖 → 那一片 `_DRAG`（半透明，透出底下的参照图），其余 1.0 不透明
# `_HOT` / `_OTHER` 是 v3.1.109~113 的三档口径，已不参与绘制，留着备查。
_MOSAIC_OP_IDLE = 0.45
_MOSAIC_OP_HOT = 1.0
_MOSAIC_OP_OTHER = 0.25
# **要动的那片**的透明度 —— 必须半透明才透得出底下几片的画面，凭重叠的星点 /
# 云气对位（用户 2026-10-26 两次强调：「正在移动的片半透明、其他片不透明」）。
# 觉得太淡就调大、太实就调小，只改这一个数。
_MOSAIC_OP_DRAG = 0.45
_MOSAIC_HOT_W = 3.0        # 选中片描边宽（px，滤镜色）
# 挪过这么多像素才算「拖动」；没超过就是点击（点击在拼接模式下只选中、不跳大图）
_MOSAIC_DRAG_PX = 4

# 次级说明文字（空态提示 / 图例「滤镜 ××」「门槛圆」）—— 文件内唯一出处。
# v3.1.131 起不再各处写死；值刻意与 `project_lib_qt.style.HINT_COLOR` 相同，
# 但**不 import**：本文件是自绘控件，保持零样式模块依赖。
_TEXT_DIM = "#9a9a9a"

def _filter_color_map(names):
    """[滤镜名] → {滤镜名: 荧光色}。

    已知滤镜（LP / IRCUT / HA / OIII / SII …）走固定表 —— 同一个滤镜在任何项目里
    都是同一个颜色，用户不用重新认。没登记的按出现顺序从后备色板取，跳过已被占用的。
    """
    out = {}
    for nm in names:
        key = (nm or "").strip().upper()
        if key in _FILTER_COLORS:
            out[nm] = _FILTER_COLORS[key]
    used = set(out.values())
    free = [c for c in _FILTER_FALLBACK if c not in used] or list(_FILTER_FALLBACK)
    i = 0
    for nm in names:
        if nm in out:
            continue
        out[nm] = free[i % len(free)]
        i += 1
    return out


def _canvas_label(mode):
    """读数里的画幅短标签。

    v3.1.88：重心口径改成「以数据重心为中心、无黑边的最大内接矩形」，它**不小于**
    最小化、也不超过一整幅视场。预览只能估算（取一整幅视场），实际出图会略小，
    所以标一句「≈整帧」，免得用户拿它当精确值对账。
    """
    nm = pm.CANVAS_VALUES.get(mode, mode).split("：")[0]
    return (nm + "≈整帧") if mode == "cog" else nm


def _canvas_extent(mode, span_x, span_y, fx, fy):
    """该组按「画幅」档折算出的成品画幅大小（度）。

    Args:
        mode: `min` / `cog` / `max`，对应处理卡里的画幅下拉。
        span_x, span_y: 该组内帧指向的跨度（度）。
        fx, fy: **该组自己的**一整幅视场（度）。v3.1.103 起由调用方按组传入 ——
            项目里混着整幅（2160×3840）与半幅（1080×1920）的组时，用全项目统一值
            会把半幅组画大一倍。

    Returns:
        (宽, 高)：该组出片时的画幅在角度上的边长；`min` 档可能压到 0。
    """
    if mode == "min":
        # 最小化（v3.1.89 起＝交集**之内**、四角干净的最大矩形）。这里算的是交集
        # **外接**矩形，也就是它的上界 —— 实际出图会再切掉四个角、小一圈。
        # 预览本来就是估算（真值要跑完对齐才知道），宁大勿小，所以沿用外接。
        return max(fx - span_x, 0.0), max(fy - span_y, 0.0)
    if mode == "cog":
        # v3.1.88 起重心口径重写：「并集区域内、以数据重心为**严格中心**、无黑边的
        # 最大内接矩形」（用户 2026-10-23 原话：「三帧的中心组成一个三角形，以三角形
        # 的中心点为中心截出没有黑边的最大画幅」）。
        # 旧口径是「交集内部最大的无洞矩形」——交集本来就小，再缩一圈，画幅被压到
        # 只有最大化的一半（用户对照截图后判定「标准反了」）。
        # 预览算不出精确值（旋转 / 每帧边缘不齐都要跑完对齐才知道），但上界很明确：
        # 无黑边内接矩形不可能超过**一整幅视场**。所以这里取一整幅视场当估算值，
        # 实际出图只会比它小一点 —— 宁可估大，也不要再出现「预览比实际小一半」。
        return fx, fy
    return fx + span_x, fy + span_y         # 最大化：全体帧并集


# 成品图开关的**旧全局键**（`settings.json` 的 `ui` 段，v3.1.93 起）。
# v3.1.166 起状态按项目各记一份（见 `pm.load_groupmap_ui`），这个键**不再读写**，
# 只留作 byid 兜底键的命名前缀；旧设置文件里那个残留值不影响任何项目。
_PROD_UI_KEY = "groupmap_products"


def _product_bitmap_index(d):
    """输出目录 → {成品 base: 位图路径}（同一次输出只留一张图，v3.1.93）。

    一次堆栈会写出同名的一串文件（`.fits` / `_16bit.fits` / `.png`），漂移图铺底
    要的是能直接贴的位图，不是 FITS。`base` 与 `stackresult._product_base()` 同口径
    （去掉 `_16bit` 后缀），这样拿 FITS 的文件名就能查到对应的那张图。
    """
    out = {}
    if not d:
        return out
    # v3.1.151：位图现在落在 png_out，根目录也照扫（旧成品还在根下）
    try:
        names = [(fd, fn) for fd in pm.product_dirs(d) for fn in os.listdir(fd)]
    except OSError:
        return out
    for fd, fn in names:
        b, ext = os.path.splitext(fn)
        if ext.lower() not in pm.COVER_BITMAP_EXTS:
            continue
        try:
            if not pm.is_stack_product_file(fn):
                continue
        except Exception:
            continue
        if b.lower().endswith("_16bit"):
            b = b[:-6]
        out[b] = os.path.join(fd, fn)
    return out


def groupmap_products(proj, aligned=False):
    """组号 → `{path, x, y, w, h}`（漂移图铺底用，v3.1.93 / v3.1.94）。

    靠**成品头里的参考帧名**反查属于哪一片 —— `_g<N>` 是历史序号，重新分组后
    就跟当前第几片对不上了（`project_model/__init__.py` 模块头那条警告）。
    组号取 `sessions` 下标，与 `_groupmap_rows()` 同一口径；**不能复用
    `project_summary()` 里那份 per_group 的下标**（它只含 light 组，会错位）。

    v3.1.94：除了位图路径，还给出**画布中心与边长**（度，与本控件的点坐标同一
    原点）。来源是成品头的 `RA/DEC` + `CROPX/CROPY` + `NAXIS1/2` + 光学参数，见
    `pm.product_canvas()` —— 这是文件里记着的**真值**，不是按组内帧中心估算的
    （用户 2026-10-24：「成品加载之后，漂移图显示拼接结果是不是准」，实测估算
    中心差 1~390 px、尺寸差 7~54%）。

    `x/y/w/h` 缺一项（老成品没有 `ORIGW` 之类）就不带几何，调用方退回估算。

    读成品头走 `pm.scan_stack_products()` —— 它内部有 mtime 缓存，反复进页面
    不会重复开文件。
    """
    out = {}
    try:
        products = pm.scan_stack_products(proj)[0]
    except Exception:
        return out
    ss = [s for s in ((proj or {}).get("sessions") or [])
          if isinstance(s, dict)]
    if not products or not ss:
        return out
    names_of = [{os.path.basename(str(f.get("path") or ""))
                 for f in (s.get("frames") or []) if isinstance(f, dict)}
                for s in ss]
    # 参考原点：与 `_project_points()` 同口径（赤经用圆周平均、赤纬用算术平均，
    # 见 `_circ_mean_ra`）—— 两边算法一旦不同，图上的点在框里就会整体平移，
    # 且只在某些项目上看得出来（RA 跨 0 点的那种最明显）。
    # v3.1.165：顺手记下**每片中心**与帧视场，供「成品头没有参考帧名」时按坐标兜底。
    # ★★ v3.1.208：坐标口径必须与漂移图一致 —— 漂移图现在优先用「上次对齐的
    #     真实位移」（`apply_align_points`），成品框若还按帧头坐标算原点，两者
    #     会差出几百像素，贴图整体错位（Seestar 这类帧头写「计划指向」的尤其明显）。
    #     做法：先摊平所有帧 → 统一替换 → 再按组回填。
    _flat, _paths, _pos = [], [], []
    for _si, _s in enumerate(ss):
        for _fi, _f in enumerate(_s.get("frames") or []):
            if not (isinstance(_f, dict) and _f.get("ra") is not None):
                continue
            try:
                _flat.append((float(_f["ra"]), float(_f["dec"]), "",
                              float(_f.get("fov_x") or 0),
                              float(_f.get("fov_y") or 0), 0, ""))
                _paths.append(str(_f.get("path") or ""))
                _pos.append((_si, _fi))
            except (TypeError, ValueError):
                pass
    try:
        _fixed = apply_align_points(_flat, _paths, pm.process_dir_of(proj))
    except Exception:
        traceback.print_exc()
        _fixed = _flat
    _coord = {k: (float(v[0]), float(v[1])) for k, v in zip(_pos, _fixed)}
    ra_l, dec_l, centers, fovs = [], [], [], []
    for si, s in enumerate(ss):
        sra, sdec = [], []
        for fi, f in enumerate(s.get("frames") or []):
            if isinstance(f, dict) and f.get("ra") is not None:
                try:
                    ra, dec = float(f["ra"]), float(f["dec"])
                    _c = _coord.get((si, fi))
                    if _c is not None:
                        ra, dec = _c
                    ra_l.append(ra)
                    dec_l.append(dec)
                    sra.append(ra)
                    sdec.append(dec)
                    fovs.append((float(f.get("fov_x") or 0),
                                 float(f.get("fov_y") or 0)))
                except (TypeError, ValueError):
                    pass
        centers.append((_circ_mean_ra(sra), sum(sdec) / len(sdec))
                       if sra else None)
    if not ra_l:
        return out
    ra0 = _circ_mean_ra(ra_l)
    dec0 = sum(dec_l) / len(dec_l)
    cosd = math.cos(math.radians(dec0))
    try:
        bmp = _product_bitmap_index(pm.stack_product_dir(proj))
    except Exception:
        bmp = {}
    fov_max = max((max(a, b) for a, b in fovs if a > 0 and b > 0), default=0.0)
    near_tol = fov_max * 0.25 if fov_max > 0 else 1.0   # 度

    def _emit(p, gi, ref, inferred=False):
        """把一份成品挂到第 gi 片；缺位图 / 无几何都不算失败。"""
        base = os.path.splitext(os.path.basename(str(p.get("path") or "")))[0]
        # ⚠️ `scan_stack_products()` 给的 path 常常是 **`_16bit.fits`**（同 base 里
        # 它排在后面、把 `fits` 槽占了），而位图索引的键已经去掉这个后缀 ——
        # 不在这里也去一次，22 张成品会一张都对不上（实测就是这么 0 匹配的）。
        if base.lower().endswith("_16bit"):
            base = base[:-6]
        img = bmp.get(base)
        if not img:
            return
        # v3.1.109：`base`（成品位图基名）是手拼偏移的键，`ref`（参考帧名）供
        # 重跑堆栈后文件名变了时继承旧偏移 —— 两者都从这里带出去。
        rec = {"path": img, "base": base, "ref": ref}
        if inferred:
            rec["inferred"] = True
        geo = p.get("canvas") or {}
        try:
            # ★ v3.1.176：赤经差必须走环绕（`_ang_sep_signed`），不能直接相减 ——
            #   成品头 RA=359.2°、项目中心 ra0=0.5° 时，直接减会得到 358.7°，
            #   整片图被贴到画布外几百度的位置。用户 2026-11-22 的「宇宙问号」
            #   项目（RA 跨 0 点）正好会踩到。
            rec["x"] = (pm._ang_sep_signed(float(geo["ra"]), ra0) * cosd
                        + float(geo["dx"]))
            rec["y"] = ((float(geo["dec"]) - dec0) + float(geo["dy"]))
            rec["w"] = float(geo["w"])
            rec["h"] = float(geo["h"])
        except (KeyError, TypeError, ValueError):
            pass                        # 没有几何 → 只当位图用，位置仍按估算
        out[gi] = rec

    def _nearest_group(p):
        """成品头没有参考帧名时，按**画布中心**反查属于哪一片（v3.1.165）。

        中文参考帧名写不进 FITS 头（只收 ASCII），`save_fits_stack()` 里那句
        `except: continue` 会把它静默丢掉；这类成品以前直接被跳过，漂移图上
        永远贴不出来。画布中心 = 头里的 RA/DEC 加上 `product_canvas()` 给的
        dx/dy，与帧记录的 RA/DEC 同口径，实测同片距离 < 0.1°、第二近 ≥ 0.2°。

        两条都不满足就不贴：① 离最近片不超过四分之一片视场；② 最近片要
        明显比第二近片近。宁可留空，也不能把图贴到别人的片上去。
        """
        geo = p.get("canvas") or {}
        try:
            # ★ v3.1.176：加完 dx 后折回 0~360，否则 ra=359.5 + 0.8 会变成 360.3，
            #   下面再跟中心比较就多绕一圈。
            ra_c = (float(geo["ra"]) + float(geo["dx"]) / cosd) % 360.0
            dec_c = float(geo["dec"]) + float(geo["dy"])
        except (KeyError, TypeError, ValueError):
            return None
        ds = sorted((math.hypot(pm._ang_sep_signed(ra_c, c[0]) * cosd,
                                dec_c - c[1]), i)
                    for i, c in enumerate(centers) if c is not None)
        if not ds:
            return None
        d0, g0 = ds[0]
        if d0 > near_tol:
            return None
        if len(ds) > 1 and d0 > ds[1][0] * 0.75:
            return None
        return g0

    # 有参考帧名的先挂（**优先级最高**），没名字的留给第二轮按坐标兜底，
    # 且不允许覆盖第一轮的结果 —— 免得「猜」出来的把「认出来」的挤掉。
    inferred = []
    for p in products:
        ref = str(p.get("ref") or "")
        if not ref:
            inferred.append(p)
            continue
        gi = None
        for i, names in enumerate(names_of):
            if ref in names:
                gi = i
                break
        if gi is None:
            continue                    # 那一片已被拆分 / 合并掉了，别再挂错位置
        _emit(p, gi, ref)
    for p in inferred:
        gi = _nearest_group(p)
        if gi is None or gi in out:
            continue
        _emit(p, gi, "", inferred=True)
    # ★★ v3.1.97：应用「按画面校准」的修正（`galign`）。
    #    头里的 RA/DEC 与实际画面差 0.05°~1.7°（视场 2.24°×3.99°），只按头坐标摆
    #    永远拼不齐（用户 2026-10-24 截图三次）。修正量由 `galign.compute()` 离线
    #    算好存缓存；这里只做加法，不读图、不耗时。
    try:
        items = groupmap_items(proj) if aligned else []
        for k, (dx, dy) in (galign.adjust((proj or {}).get("id"), items) or {}).items():
            if k in out and "x" in out[k]:
                out[k]["x"] += dx
                out[k]["y"] += dy
                # v3.1.101：修正量也带出去 —— 组框（`_areas`，用帧头算的包围框）要把
                # 同一个量加上去，否则会出现「图挪对了、框还留在原处」（实测差 1.9°）。
                out[k]["ddx"] = dx
                out[k]["ddy"] = dy
                out[k]["aligned"] = True
    except Exception:
        traceback.print_exc()
    return out


def groupmap_items(proj):
    """组号 → 只带**成品头几何**的清单（未做画面校准）。

    `groupmap_products()` 应用修正时要用它算指纹，后台校准（`galign.compute`）
    也要用同一份 —— 两边构造口径必须一致，否则指纹永远对不上、每次进页面都重算。
    """
    m = groupmap_products(proj, aligned=False)
    return [{"gi": int(k), "path": v["path"], "x": float(v["x"]),
             "y": float(v["y"]), "w": float(v["w"]), "h": float(v["h"])}
            for k, v in sorted(m.items()) if "x" in v]



def _circ_mean_ra(vals):
    """赤经的**圆周平均**（度）—— 环形量不能用算术平均。

    赤经是 0~360 的环形值：358.9° 与 2.7° 其实是同一片天区，算术平均却给出
    180.8°，于是每帧都被判成「偏离中心 170 多度」，画布被撑成 340° 宽、
    单片 2.24° 的框在 900px 画布上只剩十几像素。
    用户 2026-11-22 新建「宇宙问号」项目（RA 358.9° / 2.7° 跨 0 点）时，
    漂移图上「只有一个极小的框」就是这条。

    做法：把每个赤经当单位向量，sin / cos 分别求和再 atan2 回角度。

    Args:
        vals: 赤经列表（度，0~360）。

    Returns:
        圆周平均后的赤经（度，0~360）。列表为空返回 0.0；向量和恰好抵消
        （跨度接近 180°、真实项目不会出现）时退回第一个值，避免 atan2(0,0)。
    """
    vals = [float(v) for v in (vals or [])]
    if not vals:
        return 0.0
    s = sum(math.sin(math.radians(v)) for v in vals)
    c = sum(math.cos(math.radians(v)) for v in vals)
    if abs(s) < 1e-12 and abs(c) < 1e-12:
        return vals[0] % 360.0
    return math.degrees(math.atan2(s, c)) % 360.0


def _project_points(raw):
    """[(ra,dec,night,fx,fy,组号,滤镜)] → (pts, 夜名, 滤镜名, fx, fy)，以质心为原点。

    `pts` 的每项是 `(x, y, 夜序号, 组号, 滤镜序号, 该帧视场宽, 该帧视场高)`。
    v3.1.103 起末尾多带**这一帧自己的视场**（度）—— 大框（画幅三档）按组取它，
    不再用全项目众数（混整幅/半幅时会把半幅组画成整幅大小）。
    投影用 (dRA·cosδ, dDec)（度）—— 与 `pm._ang_offsets_deg` 同一口径，
    但要**带符号**（那个函数返回 abs，画图会丢方向）。夜名 / 滤镜名都排序，
    序号才稳定（缓存与配色都依赖它）。
    """
    if not raw:
        return None
    nights, filters = [], []
    for _ra, _dec, night, _fx, _fy, _g, ft in raw:
        if night not in nights:
            nights.append(night)
        if ft not in filters:
            filters.append(ft)
    nights.sort()                      # 按日期先后，图上夜序才稳定
    filters.sort()                     # 滤镜按名字排，配色才稳定
    ni = {n: i for i, n in enumerate(nights)}
    fi = {n: i for i, n in enumerate(filters)}

    # 质心（★ v3.1.176：赤经用**圆周平均**，见 `_circ_mean_ra` —— 算术平均在
    # RA 跨 0 点的项目上会把中心算到 180° 附近，画布被撑成几百度的空图。
    # 赤纬不是环形量，仍用算术平均。）
    ra0 = _circ_mean_ra([r[0] for r in raw])
    dec0 = sum(r[1] for r in raw) / len(raw)
    cosd = math.cos(math.radians(dec0))
    pts = []
    for ra, dec, night, pfx, pfy, gi, ft in raw:
        x = pm._ang_sep_signed(ra, ra0) * cosd
        y = dec - dec0
        # ★★ v3.1.103：**每帧自己的视场跟着点一起走**。
        #   大框（画幅三档）必须按「这一组自己的视场」算 —— 一个项目里可能同时有
        #   整幅 2160×3840（2.2431°×3.99°）和半幅 1080×1920（约 1.12°×1.99°）的
        #   组，以前 `_rebuild_boxes` 只拿到全项目那个众数视场，于是半幅组的大框
        #   被画成整幅大小（尺寸差整整一倍）。用户 2026-10-24 指出的「大框大小不对」
        #   就是这一条。
        pts.append((x, y, ni[night], int(gi), fi[ft],
                    float(pfx or 0.0), float(pfy or 0.0)))
    # 视场取「非零值的众数」—— 同批帧通常同尺寸，个别缺字段的帧不该拉偏门槛
    fx = _mode_fov([r[3] for r in raw])
    fy = _mode_fov([r[4] for r in raw])
    if fx <= 0 or fy <= 0:
        return None
    return pts, nights, filters, fx, fy


def read_align_offsets(proc_dir):
    """读「上次对齐结果」里的每帧真实位移（v3.1.208）→ dict / None。

    为什么要它：漂移图原来只看帧头 RA/DEC，而 Seestar 这类设备写的是**计划
    指向**——同一批素材几十帧的坐标几乎一模一样（SH2-273 实测：帧头横向跨度
    40px，实际偏移 737px），图上自然挤成一个小点，用户看不出「哪几帧跑偏了」。
    对齐结果（`reg_data.csv`）里的 `dx/dy` 才是逐帧真实位移。

    Args:
        proc_dir: 过程文件目录（`pm.process_dir_of(proj)`）。

    Returns:
        dict | None：`{"ref": 参考帧文件名, "W": 宽, "H": 高,
        "frames": {文件名: (dx, dy)}}`；文件不在 / 读不出 → None。

    ⚠️ 只用于**漂移图显示**：分组仍按帧头坐标（`pm.group_frames`），
       改这里不会动 `GROUP_ALGO`，也不会改变已有分组。
    """
    path = os.path.join(proc_dir, "reg_data.csv") if proc_dir else ""
    if not path or not os.path.isfile(path):
        return None
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            lines = f.readlines()
    except OSError:
        return None
    if len(lines) < 2:
        return None
    meta = {}
    head = lines[0].strip()
    if head.startswith("#") and "=" in head:
        try:
            meta = json.loads(head.split("=", 1)[1].strip()) or {}
        except (ValueError, TypeError):
            meta = {}
    if not isinstance(meta, dict):
        meta = {}
    frames = {}
    try:
        for row in csv.DictReader(lines[1:]):
            if str(row.get("状态") or "").strip().upper() != "OK":
                continue
            name = os.path.basename(str(row.get("文件") or "").strip())
            if not name:
                continue
            try:
                frames[name] = (float(row.get("dx") or 0.0),
                                float(row.get("dy") or 0.0))
            except (TypeError, ValueError):
                continue
    except Exception:
        traceback.print_exc()
        return None
    if not frames:
        return None
    try:
        W = int(float(meta.get("W") or 0))
        H = int(float(meta.get("H") or 0))
    except (TypeError, ValueError):
        W = H = 0
    return {"ref": os.path.basename(str(meta.get("ref") or "")),
            "W": W, "H": H, "frames": frames}


def apply_align_points(out, paths, proc_dir):
    """把对齐结果的真实位移换进帧头坐标（v3.1.208）→ 新的 `out`（原地不动原表）。

    只换 `ra` / `dec` 两项，夜序号 / 组号 / 滤镜 / 视场全部沿用原值 —— 这样
    「哪一帧归哪一组」还是分组时定的，图上只是把点摆到它**实际**在的位置。

    覆盖率低于 50% 就整批不动：对齐结果可能是上次跑的、帧集合已经变了，
    硬套会把没跑过的帧摆到错误位置。**别卡到 90%** —— 用户加了素材之后
    （SH2-273：890 帧里只有 792 帧有对齐记录 = 89%）整批失效，图上又退回
    「挤成一个小点」，看起来就像这次改动没生效。

    Args:
        out: `[(ra, dec, night, fx, fy, gi, ft), ...]`（`_groupmap_read_async` 的产物）。
        paths: 与 `out` 一一对应的帧路径。
        proc_dir: 过程文件目录。

    Returns:
        list：换了坐标的新列表；没有可用对齐数据时返回原列表。
    """
    amap = read_align_offsets(proc_dir)
    if not amap or not out or len(paths) != len(out):
        return out
    fr = amap.get("frames") or {}
    hit = sum(1 for p in paths if os.path.basename(str(p)) in fr)
    if hit < max(3, int(len(out) * 0.5)):
        return out
    # 参考帧：对齐时那一帧的位移恒为 0，用它当原点最准；找不到就退回第一条
    ri = 0
    for i, p in enumerate(paths):
        if os.path.basename(str(p)) == amap.get("ref"):
            ri = i
            break
    try:
        ref_ra, ref_dec = float(out[ri][0]), float(out[ri][1])
        fx, fy = float(out[ri][3] or 0.0), float(out[ri][4] or 0.0)
    except (TypeError, ValueError, IndexError):
        return out
    W, H = int(amap.get("W") or 0), int(amap.get("H") or 0)
    if fx <= 0 or fy <= 0 or W <= 0 or H <= 0:
        return out
    sx, sy = fx / float(W), fy / float(H)
    cosd = max(0.05, math.cos(math.radians(ref_dec)))
    fixed = list(out)
    for i, p in enumerate(paths):
        d = fr.get(os.path.basename(str(p)))
        if d is None:
            continue
        dx, dy = d
        # FITS 列号增大 = 赤经减小（CD1_1<0）；行号增大 = 赤纬减小。
        # 与 `_project_points` 的 (dRA·cosδ, dDec) 同一口径，符号不能反。
        x_east = -dx * sx
        y_north = -dy * sy
        old = out[i]
        fixed[i] = (ref_ra + x_east / cosd, ref_dec + y_north,
                    old[2], old[3], old[4], old[5], old[6])
    return fixed


def _mode_fov(vals):
    """一批视场值里取出现次数最多的那个（忽略 0）；全 0 → 0。"""
    cnt = {}
    for v in vals:
        if v > 0:
            k = round(float(v), 4)
            cnt[k] = cnt.get(k, 0) + 1
    if not cnt:
        return 0.0
    return max(cnt.items(), key=lambda kv: (kv[1], -kv[0]))[0]
