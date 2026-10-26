# -*- coding: utf-8 -*-
"""project_lib_qt.detail.groupmap —— 详情页「天区门槛漂移图」。

用户 2026-10-15 定案、2026-10-16 改位置：这张图**并在成品预览卡里**，是预览卡的
三个视图之一（原始帧 / 漂移图 / 成品图）。

它回答的问题是「**门槛切在哪、切完各片成品的画幅有多大**」：

  · **底层 = 分组范围**：每个分组画**一个带编号的小框**（＝该组所有帧指向的包围范围，
    只算跨度、不加视场），半透明填充 + 1px 描边 —— 框越大说明这一组内部漂得越开，
    框与框错开多少就是组间距离。
  · **上层 = 成品画幅**：**每个分组都画**（v3.1.41 起不再等悬停），边长按**处理卡里的
    画幅档**折算（最小化＝交集外接 / 重心＝以数据重心居中、无黑边的最大内接，≈一整帧 /
    最大化＝并集）—— 用户切一档就能直接看到「这一片最终出片的画幅多大」。
  · **颜色 = 滤镜**（v3.1.41，用户 2026-10-17 定）：同一滤镜的所有框用**同一种荧光色**
    （主色荧光紫），不同滤镜换色 —— 于是「哪些片是同一个滤镜」一眼可辨，画幅框也不再
    是一律亮蓝。组框用同色淡版、画幅框用同色浓版，靠深浅区分两层语义。
  · **尺子 = 门槛圆**：灰白虚线，**直径 ＝ 短边视场 × 门槛%**，以质心为锚；门槛数字
    一动它就变（纯内存重画，不等「重新分组」；真分组仍要点按钮）。
    v3.1.83 起判据是「组内任意两帧中心距离 < 直径」，所以画圆；原来画矩形
    （边长＝视场×门槛%，X/Y 各判一次）会跟新规则打架。

⚠️ 口径沿革：v3.1.37 首版画的是「每帧一个小散点」，6109 个点挤成一团、看不出取景
范围；用户 2026-10-17 指出「按夜画的框不对，要按原始帧分布画，分组结果统一亮蓝」，
v3.1.39 改成「每帧一个取景框」；随即用户反馈**眼花缭乱**（5888 帧 × 4 条边 ≈ 2.3 万
条线）。v3.1.40 按《分组预览优化》提示词的思路整层重做：线数压到「组数」量级、
低饱和 4 色循环、只填色不画满边、默认安静 + 悬停聚焦。v3.1.41：用户要求**成品画幅框
全部显示**、且**颜色按滤镜分**（主色荧光紫）—— 于是颜色语义从「组号」换成「滤镜」。

v3.1.109 起多一层「拼接模式」（用户 2026-10-25 定，放弃算法定位后改为人工拼接）：
成品图按**成品文件头里的坐标**平铺（不再与跨度中点同心），打开拼接开关后半透明、
可拖动、方向键微调、右键重置 —— 用户直接拿画面内容把马赛克拼齐。手动偏移落
`process_files/mosaic_manual.json`（数据层 `pm.load/save_mosaic_manual`），
随拖随存、重扫不碰；**不进可视范围计算**，否则一拖全图缩放就抖。

★ v3.1.112：**画布 x 轴方向掉过来了**（屏幕左 = 东，原来右 = 东）。原因是坐标 x 是
东向、而图像内容是「东在左」，两者对着干 → 贴图铺上去一直左右镜像（用户 2026-10-25
第一轮就报了「贴图和线框镜像了」，当时只改了 dx 符号，没找到这一层）。
细节见 `rect_of()` 的 docstring。副作用是整幅图（含散点 / 组框 / 门槛圆）左右镜像，
但方向从此与天图一致；用户已存的手拼偏移不用改，整体镜像一次正好翻正。

数据来源与成本：每帧的中心坐标只能**读帧头**得到（`pm.frame_pointing`）。NGC 1499
马赛克 6109 帧实测约 2.9s（J 盘）→ 必须**后台线程**读，读完**落盘缓存**
（`<过程文件目录>/group_map.json`，只存坐标，约 250KB）；素材与分组没变就直接用缓存，
进页面秒开。缓存失效判据＝帧清单指纹（路径 + 夜标签 + 组号 的 md5）。

（本模块是 `project_lib_qt/detail/` 的第五个 mixin，由 `page.ProjectDetailView` 组装。）
"""
import hashlib
import json
import math
import os
import threading
import time
import traceback

from PySide6.QtCore import QObject, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (QBrush, QColor, QFont, QImage, QImageReader, QPainter,
                           QPen, QPixmap)
from PySide6.QtWidgets import QSizePolicy, QWidget

from qfluentwidgets import RoundMenu, Action

import project_model as pm
from qt_ui_kit import PBtn, warn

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
_CACHE_V = 5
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


# 成品图开关存哪个键（`settings.json` 的 `ui` 段，所有项目共用，v3.1.93）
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
    try:
        names = os.listdir(d)
    except OSError:
        return out
    for fn in names:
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
        out[b] = os.path.join(d, fn)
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
    # 参考原点：与 `_project_points()` 同口径（全部帧 RA/DEC 的简单平均）——
    # 两边算法一旦不同，图上的点在框里就会整体平移，且只在某些项目上看得出来。
    ra_l, dec_l = [], []
    for s in ss:
        for f in (s.get("frames") or []):
            if isinstance(f, dict) and f.get("ra") is not None:
                try:
                    ra_l.append(float(f["ra"]))
                    dec_l.append(float(f["dec"]))
                except (TypeError, ValueError):
                    pass
    if not ra_l:
        return out
    ra0 = sum(ra_l) / len(ra_l)
    dec0 = sum(dec_l) / len(dec_l)
    cosd = math.cos(math.radians(dec0))
    try:
        bmp = _product_bitmap_index(pm.stack_product_dir(proj))
    except Exception:
        bmp = {}
    for p in products:
        ref = str(p.get("ref") or "")
        if not ref:
            continue                    # 老成品头没有 REFFRAME → 宁缺勿错
        gi = None
        for i, names in enumerate(names_of):
            if ref in names:
                gi = i
                break
        if gi is None:
            continue                    # 那一片已被拆分 / 合并掉了，别再挂错位置
        base = os.path.splitext(os.path.basename(str(p.get("path") or "")))[0]
        # ⚠️ `scan_stack_products()` 给的 path 常常是 **`_16bit.fits`**（同 base 里
        # 它排在后面、把 `fits` 槽占了），而位图索引的键已经去掉这个后缀 ——
        # 不在这里也去一次，22 张成品会一张都对不上（实测就是这么 0 匹配的）。
        if base.lower().endswith("_16bit"):
            base = base[:-6]
        img = bmp.get(base)
        if not img:
            continue
        # v3.1.109：`base`（成品位图基名）是手拼偏移的键，`ref`（参考帧名）供
        # 重跑堆栈后文件名变了时继承旧偏移 —— 两者都从这里带出去。
        rec = {"path": img, "base": base, "ref": ref}
        geo = p.get("canvas") or {}
        try:
            rec["x"] = ((float(geo["ra"]) - ra0) * cosd + float(geo["dx"]))
            rec["y"] = ((float(geo["dec"]) - dec0) + float(geo["dy"]))
            rec["w"] = float(geo["w"])
            rec["h"] = float(geo["h"])
        except (KeyError, TypeError, ValueError):
            pass                        # 没有几何 → 只当位图用，位置仍按估算
        out[gi] = rec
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


class GroupMapView(QWidget):
    """天区门槛漂移图：每组一个组色块（淡）+ 每个分组的成品画幅框（按**滤镜**上色）。

    v3.1.58 起它还是一个**可交互的选择器**（用户 2026-10-18 定）：
      · 点组框 → 选中该组（Ctrl 点加选 / Shift 点范围选 / 点空白清空）；
      · 选中集合与帧组表**双向同步**（本控件发 `selectionChanged`，外部调
        `set_selected()` 回灌，回灌时**不再发信号**，避免来回打环）；
      · 右上角两个小按钮「合并」「拆分」，发 `mergeRequested` / `splitRequested`；
      · 选中组保持原亮度，**其余组整体降到 50%**（`_DIM_OTHER`）。

    v3.1.93 起还有一层「成品图铺底」（用户 2026-10-24 定）：
      · 每个画幅框的范围内铺该组的成品位图，**图在框下面**（先画图、后画框线），
        于是图铺满框却不会把框遮住；
      · 右上角多一个「成品图」开关（默认开），关掉就是原来的纯线框视图；
      · 点有成品的那一片 → 发 `productClicked(组号)`，由外部跳到「成品图预览」看大图。
        ⚠️ Ctrl / Shift 点击**只做多选**（合并 / 拆分要用），不跳页。

    v3.1.109 起还有「拼接模式」（用户 2026-10-25 定）：
      · 成品图改按**成品文件头里的坐标**平铺（不再与跨度中点同心）；
      · 右上角多一个「拼接」开关：贴图半透明 45%，选中那片不透明 + 滤镜色粗边，
        其余压暗；帧组表选组 → 同组贴图高亮（复用已有的选中联动）；
      · 贴图可拖动（挪过 4px 才算拖），方向键微调（1px / Shift 10px），
        点贴图只选中、**不跳大图**；每只角上标「第N片」；右键「重置这一片 /
        重置全部」；
      · 手动偏移不进可视范围计算（否则一拖全图缩放就抖），由外部写进
        `process_files/mosaic_manual.json`。
    """

    #: 选中集合变了 → 组号列表（升序）
    selectionChanged = Signal(list)
    #: 点了「合并」（选中的组由外部去拿，本控件只报事件）
    mergeRequested = Signal()
    #: 点了「拆分」并选了组数 → int
    splitRequested = Signal(int)
    #: 点了某一片的成品图 → 组号（外部据此跳到成品预览看大图）
    productClicked = Signal(int)
    #: v3.1.109：某片的手动偏移变了（拖动 / 方向键）→ (组号, dx, dy)（度）。外部写盘
    mosaicAdjusted = Signal(int, float, float)
    #: v3.1.109：右键重置了哪几片 → 组号列表（外部据此删盘上记录；视图内部已清零）
    mosaicReset = Signal(list)
    #: 成品图后台读完一张 → (组号, (目标宽, 目标高), 图像)。跨线程，队列连接回主线程
    _prodReady = Signal(int, object, QImage)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("groupMapView")
        self.setMinimumHeight(GROUPMAP_H)
        # v3.1.38：竖直方向**可拉伸** —— 切到「漂移图预览」时它就是预览卡的主体，
        # 铺满整块区域（原先 `setFixedHeight` 把它钉在 200 高，多出来的高度全白）。
        # 水平方向仍忽略 sizeHint —— 宽度纯由卡片分，防内容撑宽（v3.1.33 的教训）。
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Expanding)
        self._pts = []          # [(x_deg, y_deg, 夜序号, 组号, 滤镜序号)]，相对质心
        self._nights = []       # ["2026-09-12", ...]
        self._filters = []      # ["LP", "IRCUT", ...]（按名字排序，序号即下标）
        self._fcolor = {}       # 滤镜名 → 荧光色
        self._areas = []        # [(cx, cy, 宽, 高, 组号, 帧数, 滤镜序号)] —— 小框（漂移范围）
        self._gboxes = []       # [(cx, cy, 宽, 高, 组号, 帧数, 滤镜序号)] —— 大框（画幅三档）
        # ★★ v3.1.103 / v3.1.106：大框与成品图是**两个框**，但**同心** ——
        #    大框永远按「项目当前」的帧、分组、画幅档算；成品图**位置**取同一片的
        #    漂移中点（＝大框中心），**尺寸**取成品文件里的真实画幅。
        #    为什么位置不用成品头：那儿的中心 = 参考帧报数 + 裁切偏移，而参考帧取
        #    「星点最多的那一帧」，跟位置无关（实测差中位 0.06°、最大 0.40°）。
        self._pboxes = []       # 成品图框（只含"有成品"的组）
        self._below = None      # 未分组帧的覆盖框 (cx, cy, 宽, 高)，没有就是 None
        # 交互（提示词第二档）：默认整体压暗，鼠标所在组提亮，点击锁定。
        # 没有这两步的话，十几个框仍是「一样重」的，眼睛不知道先看哪儿。
        self.setMouseTracking(True)
        self._hover_gi = -1     # 鼠标所在的组号（-1 = 不在任何组里）
        # v3.1.58：点选从「单个 `_sel_gi`」改为**集合** —— 帧组表能多选，图上也得能。
        self._sel_gis = set()
        self._anchor_gi = None  # Shift 范围选的锚点（上一次点的是哪个组）
        self._hit = []          # [(QRectF, 组号, 帧数)] —— paint 时刷新，供命中判定用
        self._merge_block_tip = ""   # 非空 = 合并按钮置灰并显示这个原因
        self._fx = self._fy = 0.0      # 一整幅视场（逐帧框的边长）
        self._hx = self._hy = 0.0      # 视场 × 门槛%（只用来定可视范围）
        self._r_thr = 0.0              # ★ v3.1.83：门槛圆的**直径** ＝ min(hx, hy)
        self._tol_pct = 0.0
        self._canvas_mode = "max"      # 画幅档：min / cog / max
        self._state = "empty"   # empty / loading / ready
        self._msg = ""
        # —— v3.1.93 成品图铺底 ——
        self._prod = {}         # 组号 → 成品位图路径（外部算好灌进来，本控件不认路径规则）
        self._prod_on = True    # 开关（默认开，用户 2026-10-24 选）
        self._pm = {}           # (组号, 宽, 高) → QPixmap | None（None＝读不出来，别反复重试）
        self._pm_req = set()    # 正在后台读的键，防同一张被重复排进队列
        self._prod_hit = []     # [(QRectF, 组号)] —— paint 时刷新，供点击跳大图判定
        self._prod_want = []    # 最近一次绘制缺的图，由 `_prod_timer` 统一排队
        self._prod_wh = (0, 0)  # 上次缓存的框尺寸（用来判断「真变了」还是抖了 2px）
        # v3.1.93：拖窗口时框尺寸连续变，每帧都会算出新的目标宽高 → 每帧排 22 张，
        # 拖一下能排几千次。用一个单次定时器防抖：停止变化一会儿才真正去读图。
        self._prod_timer = QTimer(self)
        self._prod_timer.setSingleShot(True)
        self._prod_timer.timeout.connect(self._flush_products)
        self._prodReady.connect(self._on_prod_ready)
        # —— v3.1.109 拼接模式（人工拼马赛克） ——
        self._mosaic_on = False        # 开关（默认关，状态存全局设置）
        self._pbox_base = {}           # 组号 → 成品图**布局中心**（不含手动偏移）——
                                        # 可视范围用它算，拖动时才不会全图抖动
        self._s = 1.0                  # 当前缩放（度→px），拖动 / 微调换算用
        self._drag_gi = -1             # 正在拖的片（-1 = 没拖）
        self._mosaic_last_gi = -1      # v3.1.113：最后挪过的那片 → 绘制时置顶
        self._dist_on = False          # v3.1.117：「堆栈分布」网格开关
        self._dist_cache = None        # v3.1.117：网格帧数缓存（点集变了才重算）
        self._drag_pos = None          # 按下时的屏幕位置（QPointF）
        self._drag_mx = self._drag_my = 0.0   # 按下时该片已有的偏移（度）
        self._moved = False            # 这次按压是否已变成拖动
        # 方向键微调要先能拿到键盘焦点（QWidget 默认不收焦点）
        self.setFocusPolicy(Qt.StrongFocus)
        self._mk_buttons()

    # ---------------- 右上角两个小按钮（v3.1.58） ---------------- #
    def _mk_buttons(self):
        """「合并」「拆分」—— 贴在图的右上角，选中态由 `_sync_btns()` 管。

        为什么做成图内的子控件而不是卡片上的工具栏：这两个动作的**作用对象就是
        图里框住的那些组**，跟着图走，眼睛不用在图上和卡头之间来回找。
        """
        self.btn_merge = PBtn("合并", parent=self)
        self.btn_merge.setToolTip("把选中的几个分组并成一组")
        self.btn_split = PBtn("拆分", parent=self)
        self.btn_split.setToolTip("把选中的那一组按坐标拆成几组")
        self.btn_merge.clicked.connect(lambda: self.mergeRequested.emit())
        self.btn_split.clicked.connect(self._pop_split_menu)
        # v3.1.93：成品图开关。默认开（用户 2026-10-24 选「默认开」）—— 进漂移图就能
        # 看到各片拼起来的样子；关掉回到纯线框视图。状态由外部存进项目，下次沿用。
        # v3.1.95：文字改成**点一下会发生什么**（用户 2026-10-24 定）：「成品图」
        # 三个字既看不出当前状态、也看不出按了会怎样，而且在窄按钮里被挤成一团。
        self.btn_prod = PBtn("", parent=self)
        self.btn_prod.setCheckable(True)
        self.btn_prod.setChecked(bool(self._prod_on))
        self.btn_prod.toggled.connect(self.set_products_on)
        self._sync_prod_btn()      # 填文字（线框 / 贴图）+ tooltip + 排位
        # v3.1.109：拼接模式开关。默认关（用户 2026-10-25 选「默认关」）——
        # 进漂移图看到的行为跟以前完全一样；要人工拼马赛克时才打开。
        self.btn_mosaic = PBtn("", parent=self)
        self.btn_mosaic.setCheckable(True)
        self.btn_mosaic.setChecked(bool(self._mosaic_on))
        self.btn_mosaic.toggled.connect(self.set_mosaic_on)
        self._sync_mosaic_btn()    # 填文字（拼接 / 完成）+ tooltip + 排位
        # v3.1.117：堆栈分布网格。默认关（用户 2026-10-26 要的「按需叠加」）；
        # 按钮贴在**左下角**（截图里圈出来的位置），不与右上角那排挤在一起。
        self.btn_dist = PBtn("", parent=self)
        self.btn_dist.setCheckable(True)
        self.btn_dist.setChecked(bool(self._dist_on))
        self.btn_dist.toggled.connect(self.set_stack_dist_on)
        self._sync_dist_btn()      # 填文字（堆栈分布 / 隐藏网格）+ tooltip + 排位
        self._sync_btns()

    def _sync_mosaic_btn(self):
        """拼接开关的按钮文字 / 提示（v3.1.109；文案口径同 `_sync_prod_btn`：
        写的是**按一下会发生什么**）。"""
        on = bool(self._mosaic_on)
        self.btn_mosaic.setText("完成" if on else "拼接")
        self.btn_mosaic.setToolTip(
            "退出拼接模式（当前：贴图半透明，选中后拖动 / 方向键微调 / 右键重置）"
            if on else
            "进入拼接模式：成品图半透明铺开，选中某一片后按住拖动，或按方向键微调"
            "（Shift 加大步长），右键可重置；挪动不影响画面缩放")
        self._place_btns()

    def set_mosaic_on(self, on):
        """开关拼接模式（按钮 toggled 走这里；外部直接调不会回发按钮信号）。"""
        on = bool(on)
        if on == self._mosaic_on:
            return
        self._mosaic_on = on
        if on and not self._prod_on:
            # 拼接离不开成品图：连带铺上。**不写全局状态** —— 退出拼接不收回，
            # 下次进项目仍按成品图开关自己的记录恢复。
            self.set_products_on(True)
        if self.btn_mosaic.isChecked() != on:
            self.btn_mosaic.blockSignals(True)
            self.btn_mosaic.setChecked(on)
            self.btn_mosaic.blockSignals(False)
        self._sync_mosaic_btn()
        self.update()

    def mosaic_on(self):
        return bool(self._mosaic_on)

    # ---------------- v3.1.117：堆栈分布网格 ---------------- #
    def _sync_dist_btn(self):
        """「堆栈分布」按钮的文字 / 提示 / 位置。

        文案口径同 `_sync_prod_btn`：写**按一下会发生什么**，不写当前状态。
        """
        on = bool(self._dist_on)
        self.btn_dist.setText("隐藏网格" if on else "堆栈分布")
        self.btn_dist.setToolTip(
            "收起堆栈分布网格（当前：每格显示该区域累计堆了多少帧）" if on else
            "在线框 / 贴图之上叠一层网格：按画幅自动划分，每格标出该区域"
            "累计堆了多少帧（＝有多少帧拍到了这里）")
        self._place_btns()

    def set_stack_dist_on(self, on):
        """开关堆栈分布网格（按钮 toggled 走这里）。"""
        on = bool(on)
        if on == self._dist_on:
            return
        self._dist_on = on
        if self.btn_dist.isChecked() != on:
            self.btn_dist.blockSignals(True)
            self.btn_dist.setChecked(on)
            self.btn_dist.blockSignals(False)
        if on:
            self._dist_cache = None      # 开的时候现算一份
        self._sync_dist_btn()
        self.update()

    def stack_dist_on(self):
        return bool(self._dist_on)

    def _stack_dist_counts(self):
        """网格每一格「累计堆了多少帧」—— 覆盖该格（取景矩形有交集）的帧数。

        「覆盖」＝该帧的取景矩形（中心 ± 半视场）与格子相交。用**二维差分**一次算完：
        几千帧也只是 O(帧数)，不必逐格去数。

        格子大小：取较长边 ÷ 8 当目标边长，格数随画幅自己变（格子近似正方形）。
        太少看不出分布、太多写不下「534帧」这种四五个字。

        Returns:
            `{"nx","ny","x0","y0","cw","ch","counts","max"}`；没有数据时 `None`。
            `counts[j][i]` 是第 j 行第 i 列那一格的帧数。
        """
        pts = self._pts or []
        if not pts:
            return None
        fx = float(self._fx or 0.0) or 1e-6
        fy = float(self._fy or 0.0) or 1e-6
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        x0 = min(xs) - fx / 2.0
        x1 = max(xs) + fx / 2.0
        y0 = min(ys) - fy / 2.0
        y1 = max(ys) + fy / 2.0
        w = max(x1 - x0, 1e-6)
        h = max(y1 - y0, 1e-6)
        cell = max(w, h) / 8.0
        nx = max(3, min(12, int(round(w / cell))))
        ny = max(3, min(12, int(round(h / cell))))
        cw, ch = w / nx, h / ny
        acc = [[0] * (nx + 1) for _ in range(ny + 1)]
        for p in pts:
            cx, cy = float(p[0]), float(p[1])
            fpx = float(p[5]) if len(p) > 5 and p[5] else fx
            fpy = float(p[6]) if len(p) > 6 and p[6] else fy
            i0 = int(math.floor((cx - fpx / 2.0 - x0) / cw))
            i1 = int(math.floor((cx + fpx / 2.0 - x0) / cw))
            j0 = int(math.floor((cy - fpy / 2.0 - y0) / ch))
            j1 = int(math.floor((cy + fpy / 2.0 - y0) / ch))
            i0 = max(0, min(nx - 1, i0))
            i1 = max(0, min(nx - 1, i1))
            j0 = max(0, min(ny - 1, j0))
            j1 = max(0, min(ny - 1, j1))
            if i1 < i0 or j1 < j0:
                continue
            acc[j0][i0] += 1
            acc[j0][i1 + 1] -= 1
            acc[j1 + 1][i0] -= 1
            acc[j1 + 1][i1 + 1] += 1
        counts = [[0] * nx for _ in range(ny)]
        for j in range(ny):                  # 先横向前缀和
            run = 0
            for i in range(nx):
                run += acc[j][i]
                counts[j][i] = run
        for i in range(nx):                  # 再纵向
            run = 0
            for j in range(ny):
                run += counts[j][i]
                counts[j][i] = run
        mx = max((max(r) for r in counts), default=0) or 0
        return {"nx": nx, "ny": ny, "x0": x0, "y0": y0, "cw": cw, "ch": ch,
                "counts": counts, "max": mx}

    def _paint_stack_dist(self, p, rect_of):
        """把网格画在**所有图层之上**（paintEvent 末尾调）—— 用户 2026-10-26 定。"""
        d = self._dist_cache
        if d is None:
            d = self._stack_dist_counts()
            self._dist_cache = d
        if not d or d["max"] <= 0:
            return
        nx, ny = d["nx"], d["ny"]
        cw, ch = d["cw"], d["ch"]
        x0, y0 = d["x0"], d["y0"]
        mx = float(d["max"])
        cells = []
        for j in range(ny):
            for i in range(nx):
                c = int(d["counts"][j][i])
                cx = x0 + (i + 0.5) * cw
                cy = y0 + (j + 0.5) * ch
                cells.append((rect_of(cx, cy, cw, ch), c, i, j))
        # ① 底色：**淡红 → 深红**，帧数越少越淡、越多越深（用户 2026-10-26 定）。
        #    两个维度一起走：颜色从「发白的淡红」压到「饱和的暗红」，不透明度也跟着
        #    从 60 加到 175。只改颜色不改浓度的话，在深色底上几乎看不出层次
        #    （实测：alpha 恒定 34 时淡红端叠出来是灰褐色，压根看不出红）。
        #    深红端刻意停在 (185,40,35)，不用纯红——这层压在星云照片上，太鲜会抢画面。
        p.setPen(Qt.NoPen)
        for r, c, _i, _j in cells:
            if c <= 0 or r.width() < 1.5 or r.height() < 1.5:
                continue
            t = min(1.0, c / mx)
            fill = QColor(int(215 - 30 * t), int(130 - 90 * t), int(125 - 90 * t))
            fill.setAlpha(int(55 + 100 * t))
            p.setBrush(QBrush(fill))
            p.drawRect(r)
        # ② 网线：一格一格的细白线（只在有数据的那片区域里画，四周留白不画）
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(255, 255, 255, 72), 1.0))
        for r, c, _i, _j in cells:
            if c <= 0:
                continue
            p.drawRect(r)
        # ③ 每格写「534帧」—— 格子太窄就不写（写了也是糊成一片）
        p.setPen(QPen(QColor(245, 245, 245, 225)))
        for r, c, _i, _j in cells:
            if c <= 0 or r.width() < 34.0 or r.height() < 13.0:
                continue
            p.drawText(r, Qt.AlignCenter, "%d帧" % c)

    def _sync_prod_btn(self):
        """成品开关的按钮文字 / 提示 / 位置（v3.1.95）。

        文字写的是**按一下会做什么**，不是当前状态 —— 用户 2026-10-24 的原话是
        「只显示线框的时候按钮应该是贴图，载入成品图的时候按钮应该显示线框」。
        字数变了宽度就会变，所以末尾必须重排一次，否则会挤到旁边的「合并」上。
        """
        on = bool(self._prod_on)
        self.btn_prod.setText("线框" if on else "贴图")
        self.btn_prod.setToolTip(
            "收起成品图，只看线框和分组（当前：已铺成品图，点图可看大图）" if on
            else "把每片的成品图铺进画幅框，点图可看大图（当前：只有线框）")
        self._place_btns()

    def _place_btns(self):
        """把四个小按钮按「成品开关 | 拼接 | 合并 | 拆分」贴在图的右上角。

        宽度按每个按钮自己需要的来（文字宽 + 左右留白），不写死 —— v3.1.94 及
        之前直接用 `sizeHint()`，换成比两字更长的文字时就会被挤成两行。
        v3.1.109：加了「拼接」，仍按各自 sizeHint 横排，窄了整体左移。
        """
        try:
            gap = 8
            btns = (self.btn_prod, self.btn_mosaic, self.btn_merge, self.btn_split)
            h = max(b.sizeHint().height() for b in btns)
            ws = [self._btn_w(b) for b in btns]
            x = max(8, self.width() - 10 - sum(ws) - gap * 3)
            for i, b in enumerate(btns):
                b.setGeometry(x, 10, ws[i], h)
                x += ws[i] + gap
            # ★ v3.1.117：「堆栈分布」单独贴在**左下角**（用户 2026-10-26 截图指定的位置），
            #    放在左下角那行图例（`ly = h − 12`）之上，别压住图例也别挤右上角那排。
            bd = getattr(self, "btn_dist", None)
            if bd is not None:
                bd.setGeometry(12, max(10, self.height() - h - 34),
                               self._btn_w(bd), h)
        except Exception:
            pass

    @staticmethod
    def _btn_w(btn):
        """按钮宽度：文字宽 + 左右留白，且不小于 sizeHint（qfw 自带内边距）。

        写死数字会在换字体 / 换缩放的机器上被挤；这里只兜一个下限，
        多出来的部分由 sizeHint 决定，视觉上和别的按钮一致。
        """
        try:
            need = btn.fontMetrics().horizontalAdvance(btn.text()) + 26
        except Exception:
            need = 0
        return max(int(btn.sizeHint().width()), int(need))

    def _sync_btns(self):
        n = len(self._sel_gis)
        if n >= 2:
            self.btn_merge.setEnabled(not self._merge_block_tip)
            self.btn_merge.setToolTip(self._merge_block_tip
                                      or "把选中的 %d 个分组并成一组" % n)
        else:
            self.btn_merge.setEnabled(False)
            self.btn_merge.setToolTip("选中 2 个以上分组后可合并")
        self.btn_split.setEnabled(n == 1)
        self.btn_split.setToolTip("把选中的那一组按坐标拆成几组"
                                  if n == 1 else "选中 1 个分组后可拆分")

    def set_merge_blocked(self, tip=""):
        """外部校验（画幅 / 滤镜不同）→ 置灰「合并」并给出原因。"""
        if (tip or "") != self._merge_block_tip:
            self._merge_block_tip = tip or ""
            self._sync_btns()

    def _pop_split_menu(self):
        """点「拆分」→ 就地弹出「拆成 N 组」，N 受该组帧数限制。"""
        n_frames = 0
        for _cx, _cy, _w, _h, gi, n, _fi in self._areas:
            if gi in self._sel_gis:
                n_frames = max(n_frames, int(n))
        # 最多列到 8 组（再多列表就顶出图外，而且人工划分也不会细到这个程度）
        top = min(8, max(2, n_frames))
        if top < 2:
            return
        menu = RoundMenu(parent=self)
        for k in range(2, top + 1):
            act = Action("拆成 %d 组" % k, parent=menu)
            act.triggered.connect(lambda _c=False, kk=k: self.splitRequested.emit(kk))
            menu.addAction(act)
        menu.exec(self.btn_split.mapToGlobal(self.btn_split.rect().bottomLeft()))

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        # 右上角三个按钮：距右 / 上各 10px，并排（成品开关 | 合并 | 拆分）。
        # v3.1.93：原先只有「合并」「拆分」两个；成品图开关也贴在图里，理由同上 ——
        # 它作用的对象就是图里的画幅框，眼睛不用在图和卡头之间来回找。
        # v3.1.95：几何算法收进 `_place_btns()`，换文字后那边也能重排。
        self._place_btns()
        # v3.1.93：框尺寸**实质**变了（>24px）才作废成品位图 —— 只是抖几个像素
        # 就别清了，否则拖窗口时每一帧都在重载 22 张图。
        wh = (self.width(), self.height())
        if (abs(wh[0] - self._prod_wh[0]) > 24
                or abs(wh[1] - self._prod_wh[1]) > 24):
            if self._prod_wh != (0, 0):
                self._pm.clear()
                self._pm_req.clear()
            self._prod_wh = wh
        if self._prod_on and self._prod:
            self._prod_timer.start(280)      # 拖动中一直往后延，停手才去读

    # ---------------- 选中态（双向同步的唯一进出口） ---------------- #
    def selected_groups(self):
        return sorted(self._sel_gis)

    def set_selected(self, gis, notify=False):
        """外部（帧组表）灌入选中的组号。

        `notify=False` 是默认 —— **外部灌入时绝不能再发 `selectionChanged`**，
        否则「表 → 图 → 表」会来回打环（Qt 里表现为选中项抖动 / 递归）。
        """
        try:
            new = {int(g) for g in (gis or [])}
        except (TypeError, ValueError):
            new = set()
        new = {g for g in new if g >= 0}
        if new == self._sel_gis:
            return
        self._sel_gis = new
        self._sync_btns()
        self.update()
        if notify:
            self.selectionChanged.emit(sorted(new))

    # ---------------- 数据入口 ---------------- #
    def set_loading(self, msg="正在读取帧头…"):
        self._state = "loading"
        self._msg = msg
        self._pts = []
        self._filters = []
        self._areas = []
        self._gboxes = []
        self._pboxes = []
        self._pbox_base = {}
        self._below = None
        self._hover_gi = -1
        self._sel_gis = set()
        self._anchor_gi = None
        self._drag_gi = -1
        self._mosaic_last_gi = -1
        self._dist_cache = None
        self._moved = False
        self._sync_btns()
        self._hit = []
        self.update()

    def set_empty(self, msg):
        self._state = "empty"
        self._msg = msg
        self._pts = []
        self._filters = []
        self._areas = []
        self._gboxes = []
        self._pboxes = []
        self._pbox_base = {}
        self._below = None
        self._hover_gi = -1
        self._sel_gis = set()
        self._anchor_gi = None
        self._drag_gi = -1
        self._mosaic_last_gi = -1
        self._dist_cache = None
        self._moved = False
        self._sync_btns()
        self._hit = []
        self.update()

    def set_points(self, pts, nights, fx, fy, tol_pct=0.0, canvas_mode="max",
                   filters=None):
        """灌入投影后的点。`pts` ＝ [(x_deg, y_deg, 夜序号, 组号, 滤镜序号,
        该帧视场宽, 该帧视场高)]，已相对质心。

        v3.1.103：点末尾可带**这一帧自己的视场**（度）。大框（画幅三档）按组取它算，
        不再用下面那两个全项目统一的 `fx/fy` —— 项目里混着整幅与半幅的组时，
        统一值会让半幅组被画成整幅大小。老数据短元组也认（退回统一值）。

        `fx` / `fy` 是**全项目通用的一整幅视场**（度）—— 门槛圆由它乘门槛% 派生，
        所以改门槛时只调 `set_tol` 就够，不必重灌数据。
        `filters` 是滤镜名列表（序号对应 `pts` 第 5 位），决定画幅框的颜色。
        """
        self._pts = list(pts)
        self._dist_cache = None      # v3.1.117：点集变了，网格要重算
        self._nights = list(nights)
        self._filters = list(filters or [])
        self._fcolor = _filter_color_map(self._filters)
        self._fx, self._fy = float(fx), float(fy)
        self._tol_pct = float(tol_pct)
        self._hx = self._fx * self._tol_pct / 100.0
        self._hy = self._fy * self._tol_pct / 100.0
        self._r_thr = min(self._hx, self._hy)     # 门槛圆直径（短边 × 门槛%）
        self._canvas_mode = canvas_mode or "max"
        self._rebuild_boxes()
        self._hover_gi = -1
        self._sel_gis = set()
        self._anchor_gi = None
        self._sync_btns()
        self._state = "ready"
        self._msg = ""
        self.update()

    def set_tol(self, tol_pct):
        """门槛改了 → 只换门槛圆尺寸并重画（纯内存，不重读素材）。"""
        pct = float(tol_pct)
        hx, hy = self._fx * pct / 100.0, self._fy * pct / 100.0
        if (abs(hx - self._hx) < 1e-9 and abs(hy - self._hy) < 1e-9
                and abs(pct - self._tol_pct) < 1e-12):
            return
        self._hx, self._hy = hx, hy
        self._r_thr = min(hx, hy)
        self._tol_pct = pct
        if self._state == "ready":
            self.update()

    def set_canvas_mode(self, mode):
        """处理卡里的画幅档变了 → 只重算分组框，不动门槛（纯内存）。"""
        mode = mode or "max"
        if mode == self._canvas_mode:
            return
        self._canvas_mode = mode
        self._rebuild_boxes()
        if self._state == "ready":
            self.update()

    # ---------------- 成品图铺底（v3.1.93） ---------------- #
    #
    # 用户 2026-10-24：「可不可以在漂移预览图里面把每个对应的成品预览照片放进去。
    # 画框不动成品的预览图全部放在画框的下面，不要把画框遮住了」「加一个按钮就是让
    # 用户可以开关成品预览」——「放在下面」指的是**图层**：图先画、框线后画，图铺满
    # 框但框线压在上面，所以框一点没被遮住。
    # 配套三件：右上角「成品图」开关（默认开）、点图跳大图（`productClicked`）、
    # 后台按目标尺寸解码（成品 PNG 单张十几 MB，整张读回来再缩会把界面冻住）。

    def set_products(self, mapping):
        """灌入「组号 → 成品」—— 每项可以是位图路径，也可以是
        `{path, x, y, w, h}`（v3.1.94：带画布真值就用真值，不带走估算）。

        映射由外部算（`_GroupMapMixin._groupmap_products()`）—— 本控件不认识
        `_g<N>` 这个命名：那是历史序号，跟当前第几片对不上（见 `project_model`
        模块头那条警告）。
        """
        new = {}
        for k, v in (mapping or {}).items():
            if not v:
                continue
            try:
                gi = int(k)
            except (TypeError, ValueError):
                continue
            if isinstance(v, dict):
                path = str(v.get("path") or "")
                if not path:
                    continue
                rec = {"path": path}
                try:
                    rec["x"] = float(v["x"])
                    rec["y"] = float(v["y"])
                    rec["w"] = float(v["w"])
                    rec["h"] = float(v["h"])
                    # v3.1.101：画面校准的修正量，组框要用（见 `_rebuild_boxes`）
                    if v.get("ddx") is not None:
                        rec["ddx"] = float(v["ddx"])
                        rec["ddy"] = float(v["ddy"])
                    # v3.1.109：手拼偏移（度）—— 摆放＝成品头坐标 + 它
                    if v.get("mdx") is not None:
                        rec["mdx"] = float(v["mdx"])
                    if v.get("mdy") is not None:
                        rec["mdy"] = float(v["mdy"])
                    if rec["w"] <= 0 or rec["h"] <= 0:
                        for kk in ("x", "y", "w", "h"):
                            rec.pop(kk, None)
                except (KeyError, TypeError, ValueError):
                    pass                # 老成品没几何 → 退回估算
                new[gi] = rec
            else:
                new[gi] = {"path": str(v)}
        if new == self._prod:
            return
        self._prod = new
        self._pm.clear()          # 路径和框尺寸都可能变，旧位图一律作废
        self._pm_req.clear()
        self._rebuild_boxes()     # 画布真值进了框尺寸 → 必须重算框
        self.update()

    @staticmethod
    def _prod_path(rec):
        """成品记录 → 位图路径（兼容老形状：直接给字符串）。"""
        if isinstance(rec, dict):
            return str(rec.get("path") or "")
        return str(rec or "")

    def set_products_on(self, on):
        """开关成品图（按钮 toggled 走这里；外部也可以直接调，不会回发按钮信号）。"""
        on = bool(on)
        if on == self._prod_on:
            return
        self._prod_on = on
        if self.btn_prod.isChecked() != on:
            self.btn_prod.blockSignals(True)
            self.btn_prod.setChecked(on)
            self.btn_prod.blockSignals(False)
        # 文字即动作：写「按一下会变成什么」。按钮的勾选态只在悬停 / 按下时换底，
        # 常态几乎看不出来，单靠 checked 判断不了「现在开还是关」，所以让文字自己说话。
        self._sync_prod_btn()
        self.update()

    def products_on(self):
        return bool(self._prod_on)

    def _on_prod_ready(self, gi, size, img):
        """后台读完一张（队列连接 → 主线程执行）：转 QPixmap 缓存并重画。"""
        try:
            w, h = int(size[0]), int(size[1])
        except (TypeError, IndexError, ValueError):
            return
        key = (int(gi), w, h)
        self._pm_req.discard(key)
        # QPixmap 只能在 GUI 线程建：解码放子线程（QImage），转 QPixmap 留在这里。
        if img is None or img.isNull():
            self._pm[key] = None          # 记成读不出来，别每次重画都再排一遍队
        else:
            self._pm[key] = QPixmap.fromImage(img)
        self.update()

    def _flush_products(self):
        """防抖到点：把这一轮缺的图排进后台队列。"""
        want = list(self._prod_want or [])
        if want:
            self._ensure_pixmaps(want)

    def _ensure_pixmaps(self, want):
        """缺哪张就后台读哪张。

        `want` ＝ [(组号, 路径, 目标宽, 目标高)]。用 `QImageReader.setScaledSize()`
        让 Qt **在解码阶段就缩到目标尺寸** —— 成品 PNG 动辄 2000×3700、单张十几 MB，
        先整张读进来再缩会在主线程卡好几秒，十几张一起能把窗口冻住。
        """
        todo = []
        for gi, path, w, h in want:
            if w < 4 or h < 4:
                continue
            key = (int(gi), int(w), int(h))
            if key in self._pm or key in self._pm_req:
                continue
            self._pm_req.add(key)
            todo.append((int(gi), str(path), int(w), int(h)))
        if not todo:
            return

        def _work():
            for gi, path, w, h in todo:
                img = QImage()
                try:
                    rd = QImageReader(path)
                    rd.setAutoTransform(True)
                    sz = rd.size()
                    if sz.isValid() and sz.width() > 0 and sz.height() > 0:
                        rd.setScaledSize(QSize(max(1, w), max(1, h)))
                    img = rd.read()
                except Exception:
                    img = QImage()
                try:
                    self._prodReady.emit(gi, (w, h), img)
                except RuntimeError:
                    return            # 页面已销毁：静默丢弃

        try:
            threading.Thread(target=_work, name="groupmap-products",
                             daemon=True).start()
        except Exception:
            for gi, _p, w, h in todo:
                self._pm_req.discard((gi, w, h))

    # ---------------- 内部：分组框 ---------------- #
    def _rebuild_boxes(self):
        """按组号聚合帧点 → 每组两个框。

        · **组框**（`_areas`）＝ 该组所有帧指向的包围框（只算跨度、不加视场），
          表达「这一组拍在哪儿、内部漂了多远」；
        · **大框**（`_gboxes`）＝ 按画幅档折算**堆栈会得到的画幅大小**（`min` 交集 /
          `cog` 重心 / `max` 并集）。★ v3.1.103 起**永远**用项目当前的分组与画幅档算，
          不再被成品头真值顶掉；视场用**这一组自己的**，不用全项目统一值。
        · **成品框**（`_pboxes`）＝ 成品图的摆放框。★★ v3.1.109（用户 2026-10-25
          拍板改「乙」）：**中心取成品文件头里的原始坐标**（`groupmap_products()`
          算好的 `rec["x"]/["y"]`）**加手动偏移**，**边长仍取成品文件里的真实
          画幅**。为什么不再用跨度中点：原始帧坐标算不准是共识，成品头坐标是
          引擎堆栈时按参考帧写下的**同一套口径**，至少各片之间彼此一致；剩下拼不齐
          的零头由「拼接模式」让用户拿画面内容手工调（偏移存盘、不进可视范围）。
          手动偏移只挪图、不挪组框 —— 框表达的还是帧头的指向。
        · 未分组帧（组号 < 0）只出一个灰色虚线的组框（`_below`）。

        两个框都带**滤镜序号** —— 颜色按滤镜取，不再按组号循环（见模块 docstring）。
        """
        acc = {}
        gfov = {}                    # 组号 → 该组自己的视场（取组内最大的一幅）
        for pt in self._pts:
            x, y, _ni, gi, fi = pt[0], pt[1], pt[2], pt[3], pt[4]
            if len(pt) > 6:
                _pfx, _pfy = float(pt[5] or 0.0), float(pt[6] or 0.0)
                if _pfx > 0.0 and _pfy > 0.0:
                    _o = gfov.get(gi)
                    gfov[gi] = ((_pfx, _pfy) if _o is None
                                else (max(_o[0], _pfx), max(_o[1], _pfy)))
            a = acc.get(gi)
            if a is None:
                acc[gi] = [x, x, y, y, 1, fi]
            else:
                a[4] += 1               # 该组帧数（点击标签要显示）
                if x < a[0]:
                    a[0] = x
                elif x > a[1]:
                    a[1] = x
                if y < a[2]:
                    a[2] = y
                elif y > a[3]:
                    a[3] = y
        boxes, areas, below, pboxes = [], [], None, []
        pbase = {}                   # 组号 → 成品图布局中心（不含手动偏移，v3.1.109）
        for gi in sorted(acc):
            x0, x1, y0, y1, n, fi = acc[gi]
            cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
            span_x, span_y = x1 - x0, y1 - y0
            # 组框：**组内帧中心的包围框**（只含跨度，不再加一整幅视场）。
            # ★ 为什么不加视场：门槛判据就是「组内中心点距离 < 短边×门槛%」，画中心
            #   跨度才能直接跟门槛圆比大小；加了视场后 9 个框几乎完全重合（实测重叠
            #   87%+），无论怎么配色都只会叠成一团（v3.1.40 首版就是这么糊的）。
            # 极小尺寸兜底：跨度可能只有视场的百分之一二，给个 5% 视场的下限才看得见。
            aw = max(span_x, self._fx * 0.05)
            ah = max(span_y, self._fy * 0.05)
            if gi < 0:
                below = (cx, cy, aw, ah)
                continue
            # ★★ v3.1.101：这一片若做过画面校准，组框要**跟着挪同一个量**。
            #    组框本身是用帧头 RA/DEC 算的包围框 —— 帧头不准，框就跟着不准；
            #    以前只挪了贴图和画幅框，于是「图对了、框留在原处」，实测差到 1.9°。
            rec = self._prod.get(gi) or {}
            ddx = float(rec.get("ddx") or 0.0)
            ddy = float(rec.get("ddy") or 0.0)
            areas.append((cx + ddx, cy + ddy, aw, ah, gi, n, fi))
            # ★★ v3.1.109（用户 2026-10-25 拍板「乙」）：成品图位置＝**成品文件头
            #    里的原始坐标**（`groupmap_products()` 算好的 `rec["x"]/["y"]`，
            #    不套坐标共模修正）**加手动偏移**（拼接模式拖出来的，`mdx/mdy`）。
            #    边长仍用成品文件里的真实画幅。布局中心另存 `_pbox_base` ——
            #    可视范围只认它，于是拖动贴图不会让全图缩放抖动。
            #    ⚠️ 不动堆栈与参考帧选择（归处理卡控件管）；`rec["x"]/["y"]` 同时
            #    仍供成品预览与校准指纹使用。
            if "x" in rec:
                bx, by = float(rec["x"]), float(rec["y"])
                mx = float(rec.get("mdx") or 0.0)
                my = float(rec.get("mdy") or 0.0)
                pboxes.append((bx + mx, by + my,
                               float(rec["w"]), float(rec["h"]), gi, n, fi))
                pbase[gi] = (bx, by)
            # ★★ v3.1.103：大框**一律由画幅三档算出来**，不再被成品头真值顶掉。
            #    用户 2026-10-24 定调：「漂移预览是前置工作，框是主、图是客」——
            #    大框 = 这一组按当前画幅档出片时的画幅大小，用来表达组与组的
            #    位置关系。以前有成品就换成成品头真值（v3.1.94），于是切画幅档
            #    对已有成品的那些组毫无反应，大框也就不是「画幅」了。
            bfx, bfy = gfov.get(gi) or (self._fx, self._fy)
            bw, bh = _canvas_extent(self._canvas_mode, span_x, span_y, bfx, bfy)
            if bw <= 0 or bh <= 0:          # 最小化档被压没了：这一组画不出大框
                continue                    # 但成品框已经进了 `pboxes`，贴图照旧
            boxes.append((cx, cy, bw, bh, gi, n, fi))
        # 提示词第一档：**大框先画、小框后画**（面积降序）—— 小框压在大框上，
        # 否则小框的边会被大框的半透明填充盖住，看着发灰。
        areas.sort(key=lambda b: b[2] * b[3], reverse=True)
        boxes.sort(key=lambda b: b[2] * b[3], reverse=True)
        pboxes.sort(key=lambda b: b[2] * b[3], reverse=True)
        self._areas = areas
        self._gboxes = boxes
        self._pboxes = pboxes
        self._pbox_base = pbase
        self._below = below

    # ---------------- 绘制 ---------------- #
    def _fcol(self, fi):
        """滤镜序号 → 荧光色（越界退回中性灰白，不抛异常）。"""
        try:
            nm = self._filters[int(fi)]
        except (IndexError, TypeError, ValueError):
            return QColor(_FILTER_COLORS[""])
        return QColor(self._fcolor.get(nm) or _FILTER_COLORS[""])

    def _fname(self, fi):
        """滤镜序号 → 显示名（空名说「未标注」）。"""
        try:
            return str(self._filters[int(fi)] or "") or "未标注"
        except (IndexError, TypeError, ValueError):
            return "未标注"

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        w, h = max(1, self.width()), max(1, self.height())
        # 底：比卡片再深一档的圆角块（内嵌区的观感），边框与卡片同色系
        p.setPen(QPen(QColor("#3a3a3a"), 1))
        p.setBrush(QBrush(QColor("#232323")))
        p.drawRoundedRect(QRectF(0.5, 0.5, w - 1.0, h - 1.0), 6.0, 6.0)

        f = QFont(self.font())
        f.setPixelSize(11)
        p.setFont(f)

        if self._state != "ready" or not self._pts:
            p.setPen(QPen(QColor(_TEXT_DIM)))
            p.drawText(self.rect(), Qt.AlignCenter,
                       self._msg or ("正在读取帧头…" if self._state == "loading"
                                     else "还没有帧组 —— 先扫描素材"))
            return

        # 选中集合：贴图层也要用（拼接模式的透明度/高亮），提前算好。
        # 表→图联动走 `set_selected()`， hover 只作无选中时的临时提示。
        hots = set(self._sel_gis)
        if not hots and self._hover_gi >= 0:
            hots = {self._hover_gi}

        # 可视范围：至少要容得下一整幅视场 —— 成品画幅框就是「视场 + 跨度」，
        # 若只按组中心框取范围，那些框会一路超出画布被裁掉。
        max_x = max([abs(cx) + bw / 2.0
                     for cx, _cy, bw, _bh, _g, _n, _f in self._areas]
                    + [self._hx / 2.0, self._fx / 2.0, 1e-6])
        max_y = max([abs(cy) + bh / 2.0
                     for _cx, cy, _bw, bh, _g, _n, _f in self._areas]
                    + [self._hy / 2.0, self._fy / 2.0, 1e-6])
        # v3.1.103：成品框（堆栈时的参数）与项目当前设置不一致时可能伸到外面，
        # 可视范围要把它一起算进来，否则图会被画布裁掉一半。
        for gx, gy, bw, bh, _g, _n, _f in self._gboxes:
            max_x = max(max_x, abs(gx) + bw / 2.0)
            max_y = max(max_y, abs(gy) + bh / 2.0)
        # ★★ v3.1.109：成品图算可视范围只用**布局中心**（`_pbox_base`，不含手动
        #    偏移）—— 否则拼接模式里拖一下贴图，范围就变、缩放 s 就变，整张图
        #    跟着抖，根本没法精细对位。
        for gx, gy, bw, bh, gi, _n, _f in self._pboxes:
            b = self._pbox_base.get(gi)
            if b is not None:
                gx, gy = b
            max_x = max(max_x, abs(gx) + bw / 2.0)
            max_y = max(max_y, abs(gy) + bh / 2.0)
        if self._below is not None:
            bx, by, bw, bh = self._below
            max_x = max(max_x, abs(bx) + bw / 2.0)
            max_y = max(max_y, abs(by) + bh / 2.0)
        pad = 18.0
        # 每方向留 12% 余量，框不至于贴着边框
        s = min((w - 2 * pad) / (2.0 * max_x * 1.12),
                (h - 2 * pad) / (2.0 * max_y * 1.12))
        # v3.1.109：记下当前缩放 —— 拖动 / 方向键微调要把「像素」换算成「度」
        self._s = s if s > 1e-6 else 1.0
        cx0, cy0 = w / 2.0, h / 2.0

        def rect_of(x, y, bw, bh):
            """(中心, 宽, 高) → 屏幕矩形。

            ★★ v3.1.112：**屏幕 x 向西为正**（原来向东为正）。
            坐标 x 是**东向**（`rec["x"]＝(ra−ra0)·cosδ + dx`，RA 大 = 东 = x 大），
            图像内容却是「北在上、东在左」（FITS 列号增大 = 赤经减小，
            CD1_1<0 在 98/98 个解算帧上实测成立）。两者原本对着干 —— 贴图铺上去
            就是左右镜像的。这里把 x 反过来，于是屏幕左 = 东，与图像内容一致；
            贴图不用翻转、`dx` 的负号也保持（两者配套才对得齐）。
            顺带：屏幕左 = 东、上 = 北，正好是天图的标准朝向。
            屏幕 y 向下，故上下取反。
            """
            x1, x2 = cx0 - (x + bw / 2.0) * s, cx0 - (x - bw / 2.0) * s
            y1, y2 = cy0 - (y + bh / 2.0) * s, cy0 - (y - bh / 2.0) * s
            # 取 min/max 兜住方向反转后 x1 > x2 的情况（QRectF 负宽会画不出来）
            return QRectF(QPointF(min(x1, x2), min(y1, y2)),
                          QPointF(max(x1, x2), max(y1, y2)))

        # ⓿ 成品图：铺在画幅框**里面**，且画在所有框**之前**（z 序在下层）。
        #    用户 2026-10-24：「成品的预览图全部放在画框的下面，不要把画框遮住了」。
        #    没有成品的那一片留空、只显示框 —— 正好一眼看出「哪几片还没堆」。
        self._prod_hit = []
        if self._prod_on and self._prod:
            want = []
            p.setRenderHint(QPainter.SmoothPixmapTransform, True)
            # ★★ v3.1.103：成品图贴**它自己那个框**（`_pboxes`，成品头里堆栈时的
            #    中心与边长），不是大框。大框跟项目当前设置走，成品图跟它自己
            #    堆栈时的设置走 —— 两边一致时两者重合，改了画幅档/分组时才分开，
            #    而且分开是**对的**：图本来就不是按现在这套参数堆出来的。
            #    老成品头没有几何的组退回它的「估出来」的大框（`_gboxes`），
            #    总比不显示强。
            _pgeo = {b[4]: b for b in self._pboxes}
            _order = list(self._pboxes) + [b for b in self._gboxes
                                           if b[4] not in _pgeo]
            # ★★ v3.1.113：正在拖的那片 / 最后挪过的那片**排到末尾**（最后画＝压在
            #    最上面）。QPainter 没有 z-order，绘制顺序就是层级 —— 不置顶的话，
            #    半透明的被拖片会被旁边的不透明片盖住，根本看不见自己在挪什么。
            # ★★ v3.1.115：优先级定成「正在拖的 > 只选中一片时的那片 > 最后挪过的」。
            #    用户在**帧组表**里点某一片，漂移图里它就立刻浮到最上层（表→图走
            #    `set_selected()`，那边已经 `update()`，所以是即时的）。
            #    用 `_sel_gis` 而不是 `hots` —— `hots` 含鼠标悬停，划过去就换层会跳。
            _top = self._drag_gi if self._drag_gi >= 0 else -1
            if _top < 0 and len(self._sel_gis) == 1:
                _top = next(iter(self._sel_gis))
            if _top < 0:
                _top = self._mosaic_last_gi
            if _top >= 0:
                _order.sort(key=lambda b: 1 if b[4] == _top else 0)
            for gx, gy, bw, bh, gi, _n, _fi in _order:
                path = self._prod_path(self._prod.get(gi))
                if not path:
                    continue
                r = rect_of(gx, gy, bw, bh)
                self._prod_hit.append((r, gi))
                iw, ih = int(round(r.width())), int(round(r.height()))
                if iw < 4 or ih < 4:
                    continue
                pmx = self._pm.get((gi, iw, ih))
                if pmx is None:
                    if (gi, iw, ih) not in self._pm:     # None＝确定读不出来，别再排
                        want.append((gi, path, iw, ih))
                    continue
                # ★★ v3.1.114：拼接模式只分两种状态，口径统一成
                #    「**要动的那片半透明、其余一律不透明**」：
                #      · 选中某片（静止）→ 那一片半透明、其余不透明
                #      · 拖动中 → 被拖那片半透明、其余不透明
                #      · 一片都没选 → 全部常态半透明（浏览用）
                #    为什么是「要动的透明」而不是「要动的清晰」：挪的那片必须能透出
                #    底下那张参照图，才看得见两边的星点对没对上。用户 2026-10-26 两次强调。
                op = 1.0
                if self._mosaic_on:
                    if self._drag_gi >= 0:
                        op = (_MOSAIC_OP_DRAG if gi == self._drag_gi else 1.0)
                    elif hots:
                        op = (_MOSAIC_OP_DRAG if gi in hots else 1.0)
                    else:
                        op = _MOSAIC_OP_IDLE
                if op < 0.999:
                    p.setOpacity(op)
                p.drawPixmap(r, pmx, QRectF(0.0, 0.0, float(pmx.width()),
                                            float(pmx.height())))
                if op < 0.999:
                    p.setOpacity(1.0)
                # 选中那片：滤镜色粗边 —— 拼接时「哪片是当前选中的」要一眼看出
                if self._mosaic_on and gi in hots:
                    col = self._fcol(_fi)
                    col.setAlpha(235)
                    p.setPen(QPen(col, _MOSAIC_HOT_W))
                    p.setBrush(Qt.NoBrush)
                    p.drawRect(r)
                # 每只角上标「第N片」（拼接时框线不画了，图自己就是框，
                # 编号跟着图走；太小的一片不写，写了也是糊成一团）
                if self._mosaic_on and r.width() > 46.0 and r.height() > 26.0:
                    p.setPen(QPen(QColor(255, 255, 255, 215)))
                    p.setBrush(Qt.NoBrush)
                    p.drawText(QRectF(r.left() + 5.0, r.top() + 3.0, 56.0, 13.0),
                               Qt.AlignLeft | Qt.AlignVCenter, "第%d片" % (gi + 1))
            self._prod_want = want
            if want and not self._prod_timer.isActive():
                # 不在 paintEvent 里直接起线程（槽里 update() 等于绘制中重入），
                # 也不立刻排队 —— 交给防抖定时器，拖窗口时才不会排几千次。
                self._prod_timer.start(150)

        # ① 组框：每组一个（同色半透明填充 + 1px 同色描边），颜色＝**该组的滤镜色**。
        #    v3.1.40：原先是「每帧一个取景框」—— 5888 帧 × 4 条边 ≈ 2.3 万条线叠在
        #    同一小块区域，必然糊成彩色密网。改成并集外轮廓后线数＝组数×2。
        # v3.1.58：选中是**集合**；没选中时退化成「鼠标所在的那一组」（悬停仍作临时提示）
        # （`hots` 在绘制开头算好，贴图层也要用）
        hit = []
        # v3.1.98：铺着成品图 → 框线/色块整体压到 20%（选中 / 悬停的不压）
        prod = bool(self._prod_on and self._prod)
        a_fill = _FILL_ALPHA_PROD if prod else _FILL_ALPHA
        a_stroke = _STROKE_ALPHA_PROD if prod else _STROKE_ALPHA
        a_canvas = _CANVAS_ALPHA_PROD if prod else _CANVAS_ALPHA
        for cx, cy, bw, bh, gi, n, fi in self._areas:
            r = rect_of(cx, cy, bw, bh)
            hit.append((r, gi, n))
            dim = _DIM_IDLE if not hots else (1.0 if gi in hots else _DIM_OTHER)
            col = self._fcol(fi)
            col.setAlpha(int((_FILL_ALPHA_HOT if gi in hots
                              else a_fill) * dim))
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(col))
            p.drawRect(r)
        # 描边单独走一遍：先把所有色块填完再描边，免得后画的块盖掉前一块的边
        p.setBrush(Qt.NoBrush)
        for cx, cy, bw, bh, gi, _n, fi in self._areas:
            dim = _DIM_IDLE if not hots else (1.0 if gi in hots else _DIM_OTHER)
            col = self._fcol(fi)
            col.setAlpha(int((_STROKE_ALPHA if gi in hots else a_stroke) * dim))
            p.setPen(QPen(col, _STROKE_W_HOT if gi in hots
                          else _STROKE_W))
            p.drawRect(rect_of(cx, cy, bw, bh))
        self._hit = hit

        # ② 成品画幅框：**每个分组都画**（v3.1.41，用户 2026-10-17 定）。
        #    边长＝按处理卡「画幅」档折算的成品大小；颜色＝该组的滤镜色 ——
        #    切一档画幅就能直接看到「这一片最终出片多大」。
        #    只描边不填色：`max` 档下这些框本身就有好几个组那么大，填色会把底下全糊掉。
        #    未锁定时全部按满强度画（不再「悬停才显示」）；悬停 / 锁定的那一组加粗。
        # ★★ v3.1.109：拼接模式**不画成品框描边**（用户定「图即框」）—— 半透明的
        #    图上再压一圈荧光边只会干扰对位；要看画幅档关系就退出拼接。
        p.setBrush(Qt.NoBrush)
        # v3.1.93 曾为「框线压在亮星云上看不见」在下面垫一圈深色宽线。v3.1.98 起铺图时
        # 框线只有 20%，那圈 2.6px 的黑线反而变成最抢眼的东西（用户：「线框挡住视线了」）
        # —— 铺图时**不垫底**；纯线框视图本来压在深灰底上，也用不着。
        if not (self._mosaic_on and self._prod_on):
            if not prod and self._prod_hit:
                p.setPen(QPen(QColor(8, 8, 8, 160), _CANVAS_W + 1.6))
                for gx, gy, bw, bh, _gi, _n, _fi in self._gboxes:
                    p.drawRect(rect_of(gx, gy, bw, bh))
            for gx, gy, bw, bh, gi, _n, fi in self._gboxes:
                dim = _DIM_IDLE if not hots else (1.0 if gi in hots else _DIM_OTHER)
                col = self._fcol(fi)
                col.setAlpha(int((_CANVAS_ALPHA if gi in hots else a_canvas) * dim))
                p.setPen(QPen(col, _CANVAS_W_HOT if gi in hots
                              else _CANVAS_W))
                p.drawRect(rect_of(gx, gy, bw, bh))

        # ②b 组号：小框**左上角**写数字（原先写正中 —— 几组几乎同一位置时数字会
        #     叠成乱码）。框小于 12px 不写；两个号会互相压住时，后画的那个跳过
        #     （写上去只会糊成一团，不如留白）。
        fm = p.fontMetrics()
        placed = []
        for cx, cy, bw, bh, gi, _n, fi in self._areas:
            r = rect_of(cx, cy, bw, bh)
            if r.width() < 12.0 or r.height() < 12.0:
                continue
            num = str(gi + 1)
            tr = QRectF(r.left() + 3.0, r.top() + 1.0,
                        fm.horizontalAdvance(num) + 2.0, 13.0)
            if any(tr.intersects(q) for q in placed):
                continue
            placed.append(tr)
            dim = _DIM_IDLE if not hots else (1.0 if gi in hots else _DIM_OTHER)
            col = self._fcol(fi).lighter(155)
            col.setAlpha(int(255 * dim))
            p.setPen(QPen(col))
            p.setBrush(Qt.NoBrush)
            p.drawText(tr, Qt.AlignLeft | Qt.AlignVCenter, num)
        # 未分组帧：灰色虚线的组框（它们不会参与出片）
        if self._below is not None:
            bx, by, bw, bh = self._below
            p.setPen(QPen(QColor(_NO_GROUP_COLOR), 1.0, Qt.DashLine))
            p.drawRect(rect_of(bx, by, bw, bh))

        # ②c v3.1.109：拼接模式顶部提示条（左上角，避开右上的按钮排）。
        #    玩法就三句，写在图上比藏在 tooltip 里好找。
        if self._mosaic_on and self._prod_on:
            tip = "拼接模式：按住拖动调位置 ｜ 选中后方向键微调（Shift 加大）｜ 右键重置"
            tw = p.fontMetrics().horizontalAdvance(tip)
            tx = 8.0
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(QColor(18, 18, 18, 205)))
            p.drawRoundedRect(QRectF(tx, 6.0, tw + 14.0, 20.0), 4.0, 4.0)
            p.setPen(QPen(QColor(232, 232, 232)))
            p.drawText(QPointF(tx + 7.0, 20.0), tip)

        # ③ 门槛尺子（v3.1.83 改**圆**）：直径 ＝ 短边视场 × 门槛%，以质心为锚。
        #    判据是「组内任意两帧中心距离 < 直径」，所以画圆才对得上 —— 原来画的是
        #    边长＝视场×门槛% 的矩形（X/Y 各判一次），规则换成圆形后矩形会骗人。
        #    ★ v3.1.99：**铺着成品图时不画**（用户 2026-10-24：「贴图的时候，中间虚线
        #    圆圈，隐藏掉」）—— 它正好压在画面正中，跟「看拼接结果」这件事没关系；
        #    切回纯线框视图（调门槛的时候）照常显示。
        if self._r_thr > 0 and not prod:
            p.setPen(QPen(QColor(_TOL_COLOR), 1.2, Qt.DashLine))
            p.setBrush(Qt.NoBrush)
            rr = rect_of(0.0, 0.0, self._r_thr, self._r_thr)
            p.drawEllipse(rr)

        # ④ 右下角：读数
        p.setPen(QPen(QColor("#cfcfcf")))
        txt = ("门槛 %g%%（中心距≤%.2f°）｜ 视场 %.2f°×%.2f° ｜ %d 片 / %d 滤镜"
               "（画幅%s）｜ %d 帧 / %d 夜" % (
                   self._tol_pct, self._r_thr, self._fx, self._fy,
                   len(self._gboxes), max(1, len(self._filters)),
                   _canvas_label(self._canvas_mode),
                   len(self._pts), len(self._nights)))
        p.drawText(QRectF(8, h - 22, w - 16, 16), Qt.AlignRight | Qt.AlignVCenter, txt)

        # ⑤ 左下角：图例。**颜色＝滤镜**（v3.1.41），所以图例逐个列出本项目实际
        #    出现的滤镜色；再补一条「门槛」。组号 / 画幅在悬停标签里给。
        lx, ly = 10.0, h - 12.0
        for nm in (self._filters or [""]):
            col = QColor(self._fcolor.get(nm) or _FILTER_COLORS[""])
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(col))
            p.drawRect(QRectF(lx, ly - 8.0, 8.0, 8.0))
            p.setPen(QPen(QColor(_TEXT_DIM)))
            tag = "滤镜 %s" % (str(nm or "") or "未标注")
            p.drawText(QPointF(lx + 12.0, ly), tag)
            lx += 12.0 + 11.0 * len(tag) + 14.0
        p.setPen(QPen(QColor(_TOL_COLOR), 1.0, Qt.DashLine))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(QRectF(lx, ly - 8.0, 8.0, 8.0))
        p.setPen(QPen(QColor(_TEXT_DIM)))
        p.drawText(QPointF(lx + 12.0, ly), "门槛圆")

        # ⑤b v3.1.117：堆栈分布网格 —— 画在所有框和贴图**之上**（用户 2026-10-26 定）；
        #     关着的时候一次都不算，开了才现算一份（`set_points()` 会清缓存）。
        if self._dist_on:
            self._paint_stack_dist(p, rect_of)

        # ⑥ 悬停 / 点选：在框右上角标「第几片 ｜ 滤镜 ｜ 画幅 ｜ 帧数」
        # 标签跟着**鼠标**走：多选时给每个选中组都挂标签会叠成一团，只在悬停时报一个；
        # 没有悬停时，单选就报那一组，多选就不报（组号数字本身已经在框上了）。
        # v3.1.63：叫法统一成「第N片」—— 帧组表备注里的编号也是这个序（同一个
        # `sessions` 下标），此前图上写「组4」、备注写「第7片」，用户看着像两回事。
        label_gi = self._hover_gi if self._hover_gi >= 0 else (
            next(iter(hots)) if len(hots) == 1 else -1)
        if label_gi >= 0:
            gb = {b[4]: b for b in self._gboxes}      # 组号 → 画幅框
            for cx, cy, bw, bh, gi, n, fi in self._areas:
                if gi != label_gi:
                    continue
                r = rect_of(cx, cy, bw, bh)
                b = gb.get(gi)
                if b is not None:
                    label = "第%d片 ｜ %s ｜ 画幅 %.2f° × %.2f° ｜ %d 帧" % (
                        gi + 1, self._fname(fi), b[2], b[3], n)
                else:                       # 最小化档被压没了：报组内跨度
                    label = "第%d片 ｜ %s ｜ 组内跨度 %.2f° × %.2f° ｜ %d 帧" % (
                        gi + 1, self._fname(fi), bw, bh, n)
                tw = p.fontMetrics().horizontalAdvance(label)
                tx = min(max(8.0, r.right() - tw - 6.0), max(8.0, w - tw - 8.0))
                ty = max(14.0, min(r.top() - 6.0, h - 26.0))
                p.setPen(Qt.NoPen)
                p.setBrush(QBrush(QColor(18, 18, 18, 215)))
                p.drawRoundedRect(QRectF(tx - 5.0, ty - 13.0, tw + 10.0, 18.0),
                                  3.0, 3.0)
                p.setPen(QPen(self._fcol(fi).lighter(135)))
                p.drawText(QPointF(tx, ty), label)
                break

    # ---------------- 交互（提示词第二档） ---------------- #
    def _group_at(self, pos):
        """屏幕坐标命中的组号：取**面积最小**的那个框（小框压在大框上）。"""
        best, best_a = -1, None
        for r, gi, _n in self._hit:
            if not r.contains(QPointF(pos)):
                continue
            a = r.width() * r.height()
            if best_a is None or a < best_a:
                best, best_a = gi, a
        return best

    def _prod_at(self, pos):
        """屏幕坐标命中的成品图组号（拼接模式的拖动/微调都从它开始）。"""
        for r, hgi in self._prod_hit:
            if r.contains(QPointF(pos)):
                return hgi
        return -1

    def mouseMoveEvent(self, ev):
        pos = ev.position()
        # v3.1.109：拼接模式拖动中 —— 只挪这一片，不动别的（可视范围不含偏移，
        # 缩放 s 稳定，所以拖多少是多少，不会越拖越缩放）。
        if self._drag_gi >= 0:
            if not self._moved:
                d = pos - self._drag_pos
                if abs(d.x()) > _MOSAIC_DRAG_PX or abs(d.y()) > _MOSAIC_DRAG_PX:
                    self._moved = True
                    self.setCursor(Qt.ClosedHandCursor)
            if self._moved:
                d = pos - self._drag_pos
                s = self._s if self._s > 1e-6 else 1.0
                rec = self._prod.get(self._drag_gi)
                if rec is not None:
                    # 屏幕 x 向东为正、y 向北为正；屏幕坐标 y 向下，取反
                    # ★ v3.1.112：屏幕 **x 向西**为正了（见 `rect_of`），故 x 也取反
                    rec["mdx"] = self._drag_mx - d.x() / s
                    rec["mdy"] = self._drag_my - d.y() / s
                    self._rebuild_boxes()
                    self.update()
            return
        gi = self._group_at(pos)
        if gi != self._hover_gi:
            self._hover_gi = gi
            self.update()
        # 拼接模式：手放在贴图上换「抓手」光标，提示这里可以拖
        if self._mosaic_on and self._prod_on:
            self.setCursor(Qt.OpenHandCursor if self._prod_at(pos) >= 0
                           else Qt.ArrowCursor)
        super().mouseMoveEvent(ev)

    def leaveEvent(self, ev):
        if self._hover_gi != -1:
            self._hover_gi = -1
            self.update()
        if self._mosaic_on and self._prod_on:
            self.unsetCursor()
        super().leaveEvent(ev)

    def mousePressEvent(self, ev):
        """点组框选中；Ctrl 加选 / Shift 范围选 / 点空白清空（v3.1.58）。

        操作习惯与帧组表（ExtendedSelection）保持一致 —— 用户在表上怎么选，在图上
        就怎么选。选中变化后发 `selectionChanged` 让表跟上；反方向是外部调
        `set_selected()`，**那边不发信号**，所以不会来回打环。

        v3.1.109 拼接模式：点贴图**只选中、不起跳**（挪图时顺手点一下不该把页面
        切走），同时记住「从哪片开始拖」；Ctrl / Shift 仍走多选语义。
        """
        if ev.button() == Qt.LeftButton:
            pos = ev.position()
            mods = ev.modifiers()
            # v3.1.93：成品图上的点击**也算点中该组** —— 画幅框比组框大一圈，
            # 对着铺好的成品图点，命中点很可能落在组框外面。
            # Ctrl / Shift 点击只做多选、不跳页（合并 / 拆分要停在图上看）。
            # v3.1.109：拼接模式下任何修饰键都认贴图命中（要起拖），只是不跳页。
            prod_gi = -1
            if self._prod_on and (self._mosaic_on
                                  or not (mods & (Qt.ControlModifier | Qt.ShiftModifier))):
                prod_gi = self._prod_at(pos)
            gi = self._group_at(pos)
            if gi < 0 and prod_gi >= 0:
                gi = prod_gi
            if gi < 0:
                # 点空白：不带修饰键才清空（Ctrl / Shift 点空白保留当前选择）
                if not (mods & (Qt.ControlModifier | Qt.ShiftModifier)):
                    self._sel_gis = set()
                    self._anchor_gi = None
            elif mods & Qt.ControlModifier:
                if gi in self._sel_gis:
                    self._sel_gis.discard(gi)
                else:
                    self._sel_gis.add(gi)
                self._anchor_gi = gi
            elif mods & Qt.ShiftModifier and self._anchor_gi is not None:
                lo, hi = sorted((self._anchor_gi, gi))
                exist = {b[4] for b in self._areas}
                self._sel_gis = {g for g in range(lo, hi + 1) if g in exist}
            else:
                self._sel_gis = {gi}
                self._anchor_gi = gi
            self._hover_gi = gi
            self._sync_btns()
            self.update()
            self.selectionChanged.emit(sorted(self._sel_gis))
            if prod_gi >= 0 and not self._mosaic_on:
                # 选中先照常发出（表要跟上），再报「看这一片的大图」
                self.productClicked.emit(prod_gi)
            if prod_gi >= 0 and self._mosaic_on:
                # 记住拖动起点（含该片已有偏移）；挪过 4px 才算拖（见 mouseMoveEvent）
                self._drag_gi = prod_gi
                self._drag_pos = pos
                rec = self._prod.get(prod_gi) or {}
                self._drag_mx = float(rec.get("mdx") or 0.0)
                self._drag_my = float(rec.get("mdy") or 0.0)
                self._moved = False
                self.setFocus()      # 方向键微调要作用于刚选中的这片
        super().mousePressEvent(ev)

    def mouseReleaseEvent(self, ev):
        """v3.1.109：松手收尾 —— 真拖过的才报偏移（点击在 press 里已处理完）。"""
        if self._drag_gi >= 0 and ev.button() == Qt.LeftButton:
            gi, moved = self._drag_gi, self._moved
            self._drag_gi = -1
            self._moved = False
            self.unsetCursor()
            if moved:
                # v3.1.113：刚挪好的这片记住 → 绘制时置顶（用户 2026-10-26 定）
                self._mosaic_last_gi = gi
                rec = self._prod.get(gi) or {}
                try:
                    self.mosaicAdjusted.emit(
                        gi, float(rec.get("mdx") or 0.0),
                        float(rec.get("mdy") or 0.0))
                except (TypeError, ValueError):
                    pass
            return
        super().mouseReleaseEvent(ev)

    def keyPressEvent(self, ev):
        """v3.1.109：拼接模式 + 只选中一片 → 方向键微调（1px，Shift 10px）。"""
        if self._mosaic_on and len(self._sel_gis) == 1:
            step = 10 if (ev.modifiers() & Qt.ShiftModifier) else 1
            dx = dy = 0
            # ★ v3.1.112：屏幕 x 向西为正（`rect_of`），左键＝屏幕左＝东＝x 增大
            if ev.key() == Qt.Key_Left:
                dx = step
            elif ev.key() == Qt.Key_Right:
                dx = -step
            elif ev.key() == Qt.Key_Up:
                dy = step              # 屏幕 y 向下，图坐标 y 向北
            elif ev.key() == Qt.Key_Down:
                dy = -step
            else:
                super().keyPressEvent(ev)
                return
            ev.accept()
            gi = next(iter(self._sel_gis))
            rec = self._prod.get(gi)
            if rec is None:
                return
            s = self._s if self._s > 1e-6 else 1.0
            rec["mdx"] = float(rec.get("mdx") or 0.0) + dx / s
            rec["mdy"] = float(rec.get("mdy") or 0.0) + dy / s
            self._mosaic_last_gi = gi          # v3.1.113：微调过也置顶
            self._rebuild_boxes()
            self.update()
            try:
                self.mosaicAdjusted.emit(gi, float(rec.get("mdx") or 0.0),
                                         float(rec.get("mdy") or 0.0))
            except (TypeError, ValueError):
                pass
            return
        super().keyPressEvent(ev)

    def contextMenuEvent(self, ev):
        """v3.1.109：拼接模式右键贴图 → 「重置这一片 / 重置全部」。

        重置＝把手动偏移清零，回到成品头坐标平铺的位置；盘上的记录由外部删
        （`mosaicReset`）。
        """
        if not (self._mosaic_on and self._prod_on):
            super().contextMenuEvent(ev)
            return
        gi = self._prod_at(ev.position())
        if gi < 0:
            super().contextMenuEvent(ev)
            return
        menu = RoundMenu(parent=self)
        act1 = Action("重置这一片", parent=menu)
        act1.triggered.connect(lambda _c=False, g=gi: self._mosaic_reset([g]))
        act2 = Action("重置全部", parent=menu)
        act2.triggered.connect(lambda _c=False: self._mosaic_reset(None))
        menu.addAction(act1)
        menu.addAction(act2)
        try:
            menu.exec(ev.globalPos())
        except Exception:
            pass

    def _mosaic_reset(self, gis):
        """清零偏移（`gis=None` 表示全部）→ 重算框 + 报外部写盘。"""
        if gis is None:
            touched = [int(g) for g in self._prod]
        else:
            touched = [int(g) for g in gis]
        for g in touched:
            rec = self._prod.get(g)
            if rec is not None:
                rec.pop("mdx", None)
                rec.pop("mdy", None)
        self._rebuild_boxes()
        self.update()
        if touched:
            try:
                self.mosaicReset.emit(sorted(set(touched)))
            except (TypeError, ValueError):
                pass


class _MapReader(QObject):
    """后台读帧头的结果回传口（emit 在子线程，Qt 会自动排队到主线程）。"""

    done = Signal(object)       # [(ra, dec, night, fx, fy, 组号, 滤镜), ...]


class _AlignWorker(QObject):
    """后台做「按画面校准」（v3.1.97）：读图提星点 + 两两匹配，约 7~12 秒。

    用 `threading.Thread` 而不是 `QThread`：活儿纯 numpy，不碰 QWidget；
    结果通过信号回主线程（QImageReader 在非 GUI 线程读图是安全的，QPixmap 才不行）。
    """

    done = Signal(str, object, object)      # (项目 id, items, {gi: {...}})

    def __init__(self, items, pid, parent=None):
        super().__init__(parent)
        self._items = list(items)
        self._pid = str(pid)

    def start(self):
        threading.Thread(target=self._run, name="galign", daemon=True).start()

    def _run(self):
        try:
            res = galign.compute(self._items)
        except Exception:
            traceback.print_exc()
            res = {}
        try:
            self.done.emit(self._pid, self._items, res)
        except RuntimeError:
            pass                # 页面已销毁：静默丢弃


class _GroupMapMixin:
    """漂移图的数据准备：缓存读写 + 后台读帧头 + 与门槛框 / 画幅档联动。"""

    # ---------------- 帧清单 / 缓存 ---------------- #
    def _groupmap_rows(self):
        """项目里所有可用帧 → [(path, 夜标签, 组号, 滤镜, ra, dec, fov_x, fov_y)]。

        夜标签取所属拍摄批次的日期；组号＝`sessions` 的下标（分组结果就是它）；
        滤镜＝该组的 `filter` 字段（三级分组保证同组内一致，v3.1.41 用它定框色）。

        ★★ v3.1.104：后四位是**扫描时已经存进帧记录**的指向与视场。以前只传前四位，
          漂移图拿到路径后又逐帧开了一遍文件 —— 2372 帧要等十几秒，其实纯属白读
          （用户 2026-10-24：「每次进项目漂移框里都要全部读一遍原始帧吗？」）。
          帧记录缺 `fov_x` 的老项目退回该组的 `fov_x`，再缺就留 0（走读文件的兜底）。
        """
        rows = []
        for gi, s in enumerate(((self.proj or {}).get("sessions") or [])):
            if not isinstance(s, dict):
                continue
            night = str(s.get("date") or "")
            filt = str(s.get("filter") or "")
            s_fx = s.get("fov_x") or 0.0
            s_fy = s.get("fov_y") or 0.0
            for f in (s.get("frames") or []):
                if not isinstance(f, dict):
                    continue
                p = f.get("path")
                if not p:
                    continue
                rows.append((p, night, gi, filt,
                             f.get("ra"), f.get("dec"),
                             f.get("fov_x") or s_fx or 0.0,
                             f.get("fov_y") or s_fy or 0.0))
        return rows

    @staticmethod
    def _groupmap_fp(rows):
        """帧清单指纹 —— 素材增删 / 换夜 / **重新分组** / **换滤镜** / **坐标或视场变了** 即失效。

        ★★ v3.1.108：后四位（ra / dec / fov_x / fov_y）也必须进指纹。
        以前只认「路径 + 夜 + 组号 + 滤镜」，于是「坐标被共模偏移修正过」
        （v3.1.107 的 `coord_fix`）与「坐标没变」会算出**同一个指纹** ——
        漂移图继续命中老缓存，用户重新扫描一遍，图上纹丝不动，完全看不出为什么
        （2026-10-25 用户实测报的就是这个）。
        """
        h = hashlib.md5()
        for r in rows:
            p, n, gi, ft = r[0], r[1], r[2], r[3]
            h.update(p.encode("utf-8", "ignore"))
            h.update(b"\0")
            h.update((n or "").encode("utf-8", "ignore"))
            h.update(b"\1")
            h.update(str(gi).encode("ascii", "ignore"))
            h.update(b"\2")
            h.update((ft or "").encode("utf-8", "ignore"))
            h.update(b"\3")
            # 坐标 / 视场：None 与脏值都要有稳定表示（否则同一份数据两次算出
            # 不同指纹，缓存永远命不中，白算一遍）
            for i, sep in ((4, b"\4"), (5, b"\5"), (6, b"\6"), (7, b"\7")):
                v = r[i] if len(r) > i else None
                try:
                    t = "" if v is None else repr(float(v))
                except (TypeError, ValueError):
                    t = ""
                h.update(t.encode("ascii", "ignore"))
                h.update(sep)
        return h.hexdigest()

    def _groupmap_cache_path(self):
        try:
            d = pm.process_dir_of(self.proj)
        except Exception:
            d = ""
        return os.path.join(d, _CACHE_NAME) if d else ""

    def _groupmap_read_cache(self, fp):
        p = self._groupmap_cache_path()
        if not p or not os.path.isfile(p):
            return None
        try:
            with open(p, encoding="utf-8") as fh:
                d = json.load(fh)
        except Exception:
            return None
        if not isinstance(d, dict) or d.get("v") != _CACHE_V or d.get("fp") != fp:
            return None
        pts = d.get("pts")
        nights = d.get("nights")
        filters = d.get("filters")
        if (not isinstance(pts, list) or not isinstance(nights, list)
                or not isinstance(filters, list)):
            return None
        try:
            # ⚠️ v3.1.105：这里**不能**先写 `pts = []` 再 `for _p in pts` ——
            #    那样遍历的是刚清空的列表，缓存明明有几千个点，读出来永远是 0 个，
            #    漂移图于是显示「还没有帧组 —— 先扫描素材」，重扫也没用（只要指纹
            #    对得上就一直命中这个空结果）。v3.1.103 就是这么写坏了的。
            pts = [(float(p[0]), float(p[1]), int(p[2]), int(p[3]), int(p[4]),
                    float(p[5]) if len(p) > 5 else 0.0,
                    float(p[6]) if len(p) > 6 else 0.0)
                   for p in pts]
        except (TypeError, ValueError, IndexError):
            return None
        if not pts:                      # 空缓存 = 坏缓存，当作没有，让上层重算
            return None
        return {"pts": pts, "nights": [str(x) for x in nights],
                "filters": [str(x) for x in filters],
                "fx": float(d.get("fx") or 0.0), "fy": float(d.get("fy") or 0.0)}

    def _groupmap_write_cache(self, fp, pts, nights, filters, fx, fy, keys=None):
        p = self._groupmap_cache_path()
        if not p:
            return
        try:
            os.makedirs(os.path.dirname(p), exist_ok=True)
            tmp = p + ".tmp"
            _pp = []
            for _p in pts:                 # v3.1.103：连每帧视场一起落盘
                _pp.append([round(float(_p[0]), 5), round(float(_p[1]), 5),
                            int(_p[2]), int(_p[3]), int(_p[4]),
                            round(float(_p[5]) if len(_p) > 5 else 0.0, 5),
                            round(float(_p[6]) if len(_p) > 6 else 0.0, 5)])
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump({"v": _CACHE_V, "fp": fp, "fx": fx, "fy": fy,
                           "nights": nights, "filters": filters,
                           "keys": list(keys or []), "pts": _pp},
                          fh)
            os.replace(tmp, p)          # 先 .tmp 再替换（与 pm.save_stack_result 同规矩）
        except Exception:
            pass                        # 缓存写不进不算错：下次重读而已

    @staticmethod
    def _gmap_key(path):
        """帧路径 → 12 位短键（只是「这帧是谁」的标记，不进指纹）。"""
        try:
            k = os.path.normcase(os.path.abspath(str(path))).encode("utf-8", "ignore")
        except Exception:
            return ""
        return hashlib.md5(k).hexdigest()[:12]

    def _groupmap_reuse(self, rows, fp=None):
        """分组变了但**帧没变** → 用旧坐标配新组号，不读盘（v3.1.44）。

        用户 2026-10-17：重新分组后漂移图的视框要「实时更新」。重读 8822 个帧头
        要 10 秒，而重新分组只改了「哪帧归哪组」—— 坐标一个都不用重算。缓存 v4
        里每个点都带路径短键，于是这里按路径把旧坐标接上新的组号 / 夜序号 /
        滤镜序号，实测 200ms 内出新图。

        只在**帧集合完全一致**时复用；扫描增删了帧就返回 None，老老实实重读。

        v3.1.108：加 `fp` 参数（帧清单指纹）。指纹不符 → 说明坐标/视场也变了
        （典型：项目设了共模偏移修正后重新扫描），此时旧坐标不能再复用。
        """
        p = self._groupmap_cache_path()
        if not p or not os.path.isfile(p):
            return None
        try:
            with open(p, encoding="utf-8") as fh:
                d = json.load(fh)
        except Exception:
            return None
        if not isinstance(d, dict) or d.get("v") != _CACHE_V:
            return None
        # v3.1.108：缓存必须还是**这一份坐标**存的。坐标被修正过（coord_fix）
        # 时指纹会变，这里直接退回重算 —— 否则复用出去的还是老坐标的点。
        if fp is not None and d.get("fp") != fp:
            return None
        keys, pts = d.get("keys"), d.get("pts")
        if (not isinstance(keys, list) or not isinstance(pts, list)
                or len(keys) != len(pts)):
            return None
        old_nights = [str(x) for x in (d.get("nights") or [])]
        old_filters = [str(x) for x in (d.get("filters") or [])]
        table = {}
        try:
            for k, pt in zip(keys, pts):
                table[str(k)] = (float(pt[0]), float(pt[1]), int(pt[2]), int(pt[4]),
                                 float(pt[5]) if len(pt) > 5 else 0.0,
                                 float(pt[6]) if len(pt) > 6 else 0.0)
        except (TypeError, ValueError, IndexError):
            return None
        nights = sorted({r[1] for r in rows})
        filters = sorted({r[3] for r in rows})
        ni = {n: i for i, n in enumerate(nights)}
        fi = {n: i for i, n in enumerate(filters)}
        out = []
        miss = 0
        for r in rows:
            path, gi = r[0], r[2]
            hit = table.get(self._gmap_key(path))
            if hit is None:              # 这帧上次就读不到头（或新加的）→ 跳过
                miss += 1
                continue
            x, y, oni, ofi, pfx, pfy = hit
            onight = old_nights[oni] if 0 <= oni < len(old_nights) else ""
            ofilt = old_filters[ofi] if 0 <= ofi < len(old_filters) else ""
            out.append((x, y, ni.get(onight, 0), int(gi), fi.get(ofilt, 0),
                        pfx, pfy))
        # 缺得太多（> 2% 且 > 5 帧）说明素材真的变了，别拿旧坐标凑
        if not out or miss > max(5, len(rows) * 0.02):
            return None
        return {"pts": out, "nights": nights, "filters": filters,
                "fx": float(d.get("fx") or 0.0), "fy": float(d.get("fy") or 0.0)}

    # ---------------- 装配 / 启动 ---------------- #
    def _groupmap_start(self):
        """进详情页时调用：有缓存直接画，没有就后台读帧头。"""
        view = getattr(self, "gmap", None)
        if view is None:
            return
        self._groupmap_wire_canvas()
        self._groupmap_wire_selection()      # v3.1.58：表 ↔ 图选中 + 合并/拆分按钮
        self._groupmap_wire_products()       # v3.1.93：成品图开关 + 点图跳大图
        rows = self._groupmap_rows()
        if not rows:
            view.set_empty("还没有帧组 —— 先扫描素材")
            return
        fp = self._groupmap_fp(rows)
        cached = self._groupmap_read_cache(fp)
        if cached:
            self._groupmap_show(cached)
            return
        # v3.1.44：分组变了但帧没变 → 复用旧坐标（200ms 出新图，不读 8822 个帧头）
        reuse = self._groupmap_reuse(rows, fp)
        if reuse:
            self._groupmap_show(reuse)
            self._groupmap_write_cache(fp, reuse["pts"], reuse["nights"],
                                       reuse["filters"], reuse["fx"], reuse["fy"],
                                       keys=[self._gmap_key(r[0]) for r in rows])
            return
        # ★★ v3.1.104：帧记录里**坐标和视场都齐**就直接用，一次都不碰磁盘。
        #    以前这里必走 `_groupmap_read_async` 逐帧开文件 —— 2372 帧要等十几秒，
        #    而那些数在扫描素材时早就读进项目里了。
        if self._groupmap_all_ready(rows):
            self._groupmap_on_read(self._groupmap_build(rows), fp)
            return
        view.set_loading("正在读取帧头…（约 %d 帧）" % len(rows))
        self._groupmap_read_async(rows, fp)

    @staticmethod
    def _groupmap_all_ready(rows):
        """每一帧的 ra / dec / fov 都在帧记录里？（缺一个就走读文件的兜底）"""
        if not rows:
            return False
        for r in rows:
            try:
                if r[4] is None or r[5] is None:
                    return False
                if len(r) < 8 or float(r[6] or 0.0) <= 0 or float(r[7] or 0.0) <= 0:
                    return False
            except (TypeError, ValueError, IndexError):
                return False
        return True

    def _groupmap_build(self, rows):
        """行 → `_groupmap_on_read` 要的 `(raw, keys)`（纯内存，不开文件）。

        口径与 `_groupmap_read_async._work()` 完全一致，区别只是数据来源从「读帧头」
        换成「帧记录里已经存好的那份」。两者一旦不一致，图的点位就会跟读文件时对不上。
        """
        out, keys = [], []
        for r in rows:
            night, gi, ft = r[1], r[2], r[3]
            try:
                ra, dec = float(r[4]), float(r[5])
                fx, fy = float(r[6] or 0.0), float(r[7] or 0.0)
            except (TypeError, ValueError, IndexError):
                continue
            out.append((ra, dec, night, fx, fy, gi, ft))
            keys.append(self._gmap_key(r[0]))
        return (out, keys)

    # ---------------- 帧组表 ↔ 漂移图：双向选中 + 合并/拆分（v3.1.58） ---------------- #
    #
    # 用户 2026-10-18 定的口径（三条追问逐条确认）：
    #   ① 点组 → 图上对应框亮、**其余降到 50%**；表里多选 → 图上多个亮；
    #   ② 图上点框 → 表里同步选中；
    #   ③ 图上右上角两个小按钮：合并（多选 ≥2）、拆分（单选 1 个、选拆成几组）；
    #      拆分按**坐标聚簇**；画幅或滤镜不同时**合并按钮置灰**；
    #      改完立即同步表，但「重新扫描 / 重新分组」会按坐标重算（操作后提示一句）。
    #
    # ⚠️ 防打环：两个方向共用 `_gsync_busy`。表 → 图用 `set_selected()`（不发信号）；
    #    图 → 表用 `tree.blockSignals(True)`。缺任何一边都会反复互相触发（选中抖动）。
    def _groupmap_wire_selection(self):
        """把表的选中、图的选中、两个按钮接起来（幂等，可重复调）。"""
        if getattr(self, "_gsync_wired", False):
            return
        view = getattr(self, "gmap", None)
        tree = getattr(self, "tree", None)
        if view is None or tree is None:
            return
        try:
            tree.itemSelectionChanged.connect(self._gsync_from_tree)
            view.selectionChanged.connect(self._gsync_from_map)
            view.mergeRequested.connect(self._gsync_merge)
            view.splitRequested.connect(self._gsync_split)
            self._gsync_wired = True
        except Exception:
            traceback.print_exc()

    def _gsync_tree_gis(self):
        """帧组表当前选中的**顶层行**组号（选中子行时上溯到父行），升序。"""
        out, seen = [], set()
        tree = getattr(self, "tree", None)
        if tree is None:
            return out
        for it in tree.selectedItems():
            top = it
            while top.parent() is not None:
                top = top.parent()
            gi = tree.indexOfTopLevelItem(top)
            if gi >= 0 and gi not in seen:
                seen.add(gi)
                out.append(gi)
        return sorted(out)

    def _gsync_from_tree(self):
        """表里改了选中 → 灌给图（**不发信号**，避免打环）。"""
        if getattr(self, "_gsync_busy", False):
            return
        view = getattr(self, "gmap", None)
        if view is None:
            return
        gis = self._gsync_tree_gis()
        self._gsync_busy = True
        try:
            view.set_selected(gis)
            self._gsync_block_merge(gis)
        finally:
            self._gsync_busy = False
        # ★★ v3.1.116：把**键盘焦点**交给画布 —— 用户 2026-10-26：
        #    「鼠标在帧组表选择好天区之后，键盘的方向键直接移动贴图」。
        #    以前焦点还在表格里，方向键是在切换表格行，必须回图上点一下才能微调。
        #    放在这里而不是 `set_selected()` 里，是因为「点的是已经选中的那一行」时
        #    选中集没变化、`set_selected()` 会提前 return，那种情况下照样要能拿焦点。
        #    条件限定「拼接开 + 铺着图 + 只选一片 + 可见」，免得线框视图或页面初始化
        #    把焦点从别的输入框抢走。
        if (getattr(view, "_mosaic_on", False) and getattr(view, "_prod_on", False)
                and len(gis) == 1 and view.isVisible()):
            view.setFocus()

    def _gsync_from_map(self, gis):
        """图上改了选中 → 选中表里对应的顶层行（挡掉信号，避免打环）。"""
        if getattr(self, "_gsync_busy", False):
            return
        tree = getattr(self, "tree", None)
        if tree is None:
            return
        want = set()
        for g in (gis or []):
            try:
                want.add(int(g))
            except (TypeError, ValueError):
                pass
        self._gsync_busy = True
        try:
            tree.blockSignals(True)
            try:
                tree.clearSelection()
                for i in range(tree.topLevelItemCount()):
                    if i in want:
                        tree.topLevelItem(i).setSelected(True)
                if want:
                    tree.scrollToItem(tree.topLevelItem(min(want)))
            finally:
                tree.blockSignals(False)
            self._gsync_block_merge(sorted(want))
        finally:
            self._gsync_busy = False

    def _gsync_gkey(self, gi):
        """分组的画幅 / 滤镜键（`(宽, 高, 滤镜)`）—— 合并校验用，带缓存。

        老项目里 session 没存 `size_text` / `size_key`，只能读每组第一帧的头；
        缓存键含帧数与首帧路径，分组一变（合并 / 拆分 / 重扫）自动失效。
        """
        sess = (self.proj or {}).get("sessions") or []
        if not (0 <= gi < len(sess)) or not isinstance(sess[gi], dict):
            return (0, 0, "")
        fr = sess[gi].get("frames") or []
        ck = (gi, len(fr), (fr[0] or {}).get("path") if fr else "")
        cache = getattr(self, "_gsync_gkey_cache", None)
        if cache is None:
            cache = self._gsync_gkey_cache = {}
        if ck in cache:
            return cache[ck]
        try:
            key = pm.group_key_of_frame(fr[0]) if fr else (0, 0, "")
        except Exception:
            key = (0, 0, "")
        cache[ck] = key
        return key

    def _gsync_block_merge(self, gis):
        """选中 ≥2 组时先校验画幅 / 滤镜，不合格就把「合并」置灰并写清原因。"""
        view = getattr(self, "gmap", None)
        if view is None:
            return
        if len(gis) < 2:
            view.set_merge_blocked("")
            return
        keys = [self._gsync_gkey(int(g)) for g in gis]
        sizes = sorted({"%d×%d" % (k[0], k[1]) for k in keys if k[0] and k[1]})
        filts = sorted({str(k[2] or "").strip() for k in keys})
        if len(sizes) > 1:
            view.set_merge_blocked("画幅不同（%s）—— 合到一起叠，画布会取并集、"
                                   "成品边缘会有黑边" % " / ".join(sizes))
        elif len(filts) > 1:
            view.set_merge_blocked("滤镜不同（%s）—— 合到一起会把两种滤镜的帧"
                                   "混着叠" % " / ".join(f or "未标注" for f in filts))
        else:
            view.set_merge_blocked("")

    def _gsync_merge(self):
        """图上点了「合并」→ 把选中的几组并成一组。"""
        view = getattr(self, "gmap", None)
        if view is None or not self.proj:
            return
        gis = view.selected_groups()
        if len(gis) < 2:
            return
        new, err = pm.merge_sessions(self.proj.get("sessions") or [], gis)
        if err:
            warn("不能合并", err, self)
            return
        self._gsync_apply(new, "已合并 %d 组" % len(gis))

    def _gsync_split(self, n):
        """图上点了「拆分」并选了组数 → 把选中的那一组按坐标拆成 n 组。"""
        view = getattr(self, "gmap", None)
        if view is None or not self.proj:
            return
        gis = view.selected_groups()
        if len(gis) != 1:
            return
        gi = gis[0]
        sess = self.proj.get("sessions") or []
        if not (0 <= gi < len(sess)):
            return
        pct = self.proj.get("pointing_tol_pct") or self.proj.get("group_tol_pct")
        out, err = pm.split_session_into(sess[gi], n, tol_pct=pct)
        if err:
            warn("拆不开", err, self)
            return
        new = list(sess[:gi]) + list(out) + list(sess[gi + 1:])
        self._gsync_apply(new, "已拆成 %d 组" % len(out))

    def _gsync_apply(self, new_sessions, title):
        """合并 / 拆分统一收尾：写回项目、打手动标记、落盘、重建表、重算图、提示一句。"""
        if self.proj is None:
            return
        self.proj["sessions"] = new_sessions
        # ★ v3.1.60：打上「手动划分过」的标记 —— 一键执行据此**不再按坐标重算**
        # 分组（见 `pipeline_runner.stackable_groups`），直接照这一份出图。
        # 没有它，用户在图上刚合并 / 拆完，一键执行又按旧坐标聚一遍，等于白改。
        self.proj["sessions_manual"] = True
        self.proj["modified"] = time.strftime("%Y-%m-%d %H:%M")
        # 组号整体变了 → 旧选中指向的是别的组，必须先清掉再重建（否则会亮错）
        self._gsync_busy = True
        try:
            tree = getattr(self, "tree", None)
            if tree is not None:
                tree.clearSelection()
            view = getattr(self, "gmap", None)
            if view is not None:
                view.set_selected([])
                view.set_merge_blocked("")
        finally:
            self._gsync_busy = False
        self._gsync_gkey_cache = {}
        self._fill_sessions(new_sessions)     # 内部 refresh_stat + 漂移图重算（坐标复用，秒出）
        self._refresh_stat()
        self._refresh_inherit_hint()
        # 立刻写进项目库 —— 不然关掉程序这次划分就没了（只有点「保存」才落盘）。
        # 静默保存：本操作已有提示，不再叠一个「已保存」/「保存失败」的弹框。
        saved = True
        fn = getattr(self, "save_quiet", None)
        if callable(fn):
            saved = bool(fn())
        n_frames = sum(len(s.get("frames") or []) for s in new_sessions
                       if isinstance(s, dict))
        self._success(title,
                      "现在共 %d 组、%d 帧；一键执行会照这个划分出图。"
                      "点「扫描」或「重新分组」才会按坐标重算并覆盖它。%s"
                      % (len(new_sessions), n_frames,
                         "" if saved else "（⚠️ 写库失败，本次只存在于内存）"), 6000)

    def _groupmap_wire_canvas(self):
        """把「画幅」下拉接到图上 —— 切一档，分组框大小立刻跟着变（幂等）。"""
        if getattr(self, "_groupmap_canvas_wired", False):
            return
        cb = (getattr(self, "_w", {}) or {}).get("canvas")
        if cb is None:
            return
        try:
            cb.currentTextChanged.connect(lambda _t: self._groupmap_sync_canvas())
            self._groupmap_canvas_wired = True
        except Exception:
            pass

    def _groupmap_read_async(self, rows, fp):
        reader = _MapReader()
        # 信号跨线程 → 默认队列连接，槽在主线程执行
        reader.done.connect(lambda res, f=fp: self._groupmap_on_read(res, f))
        self._groupmap_reader = reader        # 持引用，别让 GC 收掉

        def _work():
            out, keys = [], []
            for r in rows:
                path, night, gi, ft = r[0], r[1], r[2], r[3]
                # v3.1.104：帧记录里已有坐标就用它，只有缺的才开文件 —— 这样即使
                # 个别老帧缺字段，也不会把整个项目都重读一遍。
                ra = r[4] if len(r) > 4 else None
                dec = r[5] if len(r) > 5 else None
                fx = r[6] if len(r) > 6 else 0.0
                fy = r[7] if len(r) > 7 else 0.0
                if ra is None or dec is None or not fx or not fy:
                    try:
                        ra, dec, fx, fy = pm.frame_pointing(path)
                    except Exception:
                        continue
                    if ra is None or dec is None:
                        continue
                    # v3.1.61：读到的坐标顺手登记进 pm 的坐标记忆 —— 之后点「重新分组」
                    # 直接复用，不必再逐帧开文件（用户实测：7898 帧重读帧头 78 秒）。
                    try:
                        pm.cache_pointing(path, ra, dec, fx, fy)
                    except Exception:
                        pass
                out.append((float(ra), float(dec), night,
                            float(fx or 0.0), float(fy or 0.0), gi, ft))
                keys.append(self._gmap_key(path))     # v3.1.44：坐标↔帧的对应表
            try:
                reader.done.emit((out, keys))
            except RuntimeError:
                pass                          # 页面已销毁：静默丢弃

        threading.Thread(target=_work, name="groupmap-read",
                         daemon=True).start()

    def _groupmap_on_read(self, res, fp):
        """子线程读完 → 投影 → 画 + 落缓存（都在主线程做，量很小）。"""
        # v3.1.44：信号载荷从「点列表」变成「(点列表, 路径短键)」，兼容旧形状
        if isinstance(res, tuple) and len(res) == 2:
            raw, keys = res
        else:
            raw, keys = res, None
        view = getattr(self, "gmap", None)
        if view is None or not raw:
            if view is not None and not raw:
                view.set_empty("读不到帧头里的指向坐标（RA/DEC）")
            return
        data = _project_points(raw)
        if data is None:
            view.set_empty("帧头里没有可用的视场信息")
            return
        pts, nights, filters, fx, fy = data
        self._groupmap_last = {"pts": pts, "nights": nights,
                               "filters": filters, "fx": fx, "fy": fy}
        self._groupmap_write_cache(fp, pts, nights, filters, fx, fy, keys=keys)
        self._groupmap_show(self._groupmap_last)

    # ---------------- 成品图铺底（v3.1.93） ---------------- #
    def _groupmap_products(self):
        """组号 → 成品位图记录（逻辑在模块级 `groupmap_products()`，便于单独验）。

        v3.1.109：在这里把**手动拼接偏移**叠上去（`process_files/mosaic_manual.json`）。
        键＝成品位图基名；键不见了但**参考帧名**对得上（重跑堆栈后文件名变了），
        旧偏移继承到新键上，并把盘上的旧键删掉 —— 用户拼好的位置不白丢。
        """
        prods = groupmap_products(self.proj)
        if not prods:
            return prods
        try:
            data = pm.load_mosaic_manual(self.proj)
        except Exception:
            data = {}
        if not isinstance(data, dict):
            data = {}
        by_ref = {}
        for k, v in data.items():
            r = str((v or {}).get("ref") or "")
            if r and r not in by_ref:
                by_ref[r] = str(k)
        keys, refs, changed = {}, {}, False
        for gi, rec in prods.items():
            key = str(rec.get("base") or "")
            ref = str(rec.get("ref") or "")
            if not key:
                continue
            keys[gi] = key
            if ref:
                refs[gi] = ref
            it = data.get(key)
            if it is None and ref:
                # 重跑堆栈 / 重新分组后文件名变了：按参考帧继承，顺手把旧键挪成新键
                src_k = by_ref.get(ref)
                if src_k and src_k != key:
                    src = data.get(src_k) or {}
                    try:
                        it = {"dx": float(src.get("dx") or 0.0),
                              "dy": float(src.get("dy") or 0.0), "ref": ref}
                    except (TypeError, ValueError):
                        it = None
                    if it is not None:
                        data.pop(src_k, None)
                        data[key] = it
                        changed = True
            if it:
                try:
                    rec["mdx"] = float(it.get("dx") or 0.0)
                    rec["mdy"] = float(it.get("dy") or 0.0)
                except (TypeError, ValueError):
                    pass
        self._mosaic_manual = data
        self._mosaic_keys = keys
        self._mosaic_refs = refs
        if changed:
            try:
                pm.save_mosaic_manual(self.proj, data)
            except Exception:
                pass
        return prods

    def _mosaic_touch(self, gi, dx, dy):
        """某片偏移变了（拖动 / 方向键）→ 立刻写小文件（崩了不丢，不等项目保存）。"""
        try:
            gi = int(gi)
        except (TypeError, ValueError):
            return
        key = (getattr(self, "_mosaic_keys", None) or {}).get(gi)
        if not key:
            return
        data = getattr(self, "_mosaic_manual", None)
        if not isinstance(data, dict):
            data = {}
        try:
            item = {"dx": round(float(dx), 6), "dy": round(float(dy), 6),
                    "ref": str((getattr(self, "_mosaic_refs", None) or {}).get(gi) or "")}
        except (TypeError, ValueError):
            return
        data[key] = item
        self._mosaic_manual = data
        try:
            pm.save_mosaic_manual(self.proj, data)
        except Exception:
            pass

    def _mosaic_reset_keys(self, gis):
        """右键重置：删掉这几片在盘上的偏移记录（视图内部已清零、已重画）。"""
        keys = getattr(self, "_mosaic_keys", None) or {}
        data = getattr(self, "_mosaic_manual", None)
        if not isinstance(data, dict):
            data = {}
        hit = False
        for g in (gis or []):
            try:
                k = keys.get(int(g))
            except (TypeError, ValueError):
                k = None
            if k and k in data:
                data.pop(k, None)
                hit = True
        self._mosaic_manual = data
        if hit:
            try:
                pm.save_mosaic_manual(self.proj, data)
            except Exception:
                pass

    def _groupmap_save_mosaic(self, on):
        """拼接开关的状态存全局设置（与成品图开关同款，所有项目共用）。"""
        try:
            pm.set_ui_state(_MOSAIC_UI_KEY, bool(on))
        except Exception:
            pass

    def _groupmap_wire_products(self):
        """成品图开关：初始状态读全局设置、切换写回；点图跳成品预览。

        v3.1.109 起同时接「拼接模式」：开关初始态 / 状态写回 / 偏移写盘 / 重置删记录。
        """
        view = getattr(self, "gmap", None)
        if view is None or getattr(self, "_prod_wired", False):
            return
        self._prod_wired = True
        try:
            view.set_products_on(bool(pm.get_ui_state(_PROD_UI_KEY, True)))
        except Exception:
            pass
        view.btn_prod.toggled.connect(self._groupmap_save_prod)
        view.productClicked.connect(self._groupmap_open_product)
        # —— v3.1.109 拼接模式 ——
        try:
            view.set_mosaic_on(bool(pm.get_ui_state(_MOSAIC_UI_KEY, False)))
        except Exception:
            pass
        view.btn_mosaic.toggled.connect(self._groupmap_save_mosaic)
        view.mosaicAdjusted.connect(self._mosaic_touch)
        view.mosaicReset.connect(self._mosaic_reset_keys)
        # ★★ v3.1.102：**停用**画面校准（`galign`）。
        #    实测它会把高度重叠的马赛克片「串」到隔壁面板上，给出 1.4°~1.7° 的假位移，
        #    反而把本来对得上的图拼乱（NGC 6960 校准后同一段面纱弧线出现在两个位置，
        #    头坐标版只有一条）。根因：这类片的星场本身高度相似，「重合星点多」证明不了
        #    匹配对——头坐标本来就是准的（强边实测只差 0.003°~0.26°）。
        #    `galign.py` 保留作研究代码，但界面不再调用、`groupmap_products()` 默认不应用。
        # 原调用：self._galign_wire()

    # ---------------- 按画面校准（v3.1.97） ---------------- #
    def _galign_wire(self):
        """第一次进漂移图：缓存没有 / 过期就后台算一遍，算完自动重铺。

        为什么放后台：19 片要读图提星点、两两匹配，约 7~12 秒，同步做会把界面卡住。
        算的期间照常显示（按头坐标），算完再整体换成校准后的位置。
        """
        if getattr(self, "_galign_busy", False):
            return
        proj = self.proj
        if not isinstance(proj, dict) or not proj.get("id"):
            return
        try:
            items = groupmap_items(proj)
        except Exception:
            return
        if len(items) < 2:
            return                    # 只有一片，没什么可对
        pid = str(proj.get("id"))
        try:
            if galign.cache_load(pid, items):
                return                # 已经算过且没过期
        except Exception:
            pass
        fp = galign.fingerprint(items)
        tried = getattr(self, "_galign_tried", None)
        if tried is None:
            tried = set()
            self._galign_tried = tried
        if fp in tried:
            return                    # 这一轮已经试过（失败的不反复重算）
        tried.add(fp)
        self._galign_busy = True
        worker = _AlignWorker(items, pid)
        worker.done.connect(self._galign_done)
        self._galign_worker = worker          # 持引用，别让 GC 收掉
        worker.start()

    def _galign_done(self, pid, items, res):
        """后台算完（主线程执行）：写缓存 + 重铺成品图。"""
        self._galign_busy = False
        try:
            if res:
                galign.cache_save(pid, items, res)
        except Exception:
            traceback.print_exc()
        cur = (self.proj or {}).get("id") if isinstance(self.proj, dict) else None
        if str(cur or "") != str(pid):
            return                    # 算的过程中换了项目，结果作废
        view = getattr(self, "gmap", None)
        if view is None or not res:
            return
        try:
            view.set_products(groupmap_products(self.proj))
        except Exception:
            traceback.print_exc()
        view.update()

    def _groupmap_save_prod(self, on):
        try:
            pm.set_ui_state(_PROD_UI_KEY, bool(on))
        except Exception:
            pass

    def _groupmap_open_product(self, gi):
        """点某一片的成品图 → 切到「成品图预览」页并显示那一张。"""
        view = getattr(self, "gmap", None)
        rec = (getattr(view, "_prod", {}) or {}).get(int(gi)) if view else None
        path = GroupMapView._prod_path(rec) if view else ""
        if not path:
            return
        try:
            items = self._scan_products()      # 刚堆完的可能还没进列表
            if items:
                self._pv_items = items
        except Exception:
            pass
        items = list(getattr(self, "_pv_items", []) or [])
        idx = -1
        key = os.path.normcase(os.path.abspath(path))
        for i, it in enumerate(items):
            try:
                if os.path.normcase(os.path.abspath(it[0])) == key:
                    idx = i
                    break
            except (TypeError, IndexError, ValueError):
                continue
        # 先切到「成品图预览」页，再 show —— 顺序反了的话 show_preview 会作用在
        # 隐藏页上，切过来还得再刷一次（用户看到的是「点了没反应」）。
        # v3.1.96：必须走 `_pv_switch("product")`，不能只 `setCurrentWidget` ——
        # 那样只换了页，卡片头（`_pv_head`）还停在「漂移图预览」，用户看到的
        # 是「图已经是成品了，头顶上还亮着漂移图」（2026-10-24 报）。
        pg = getattr(self, "_pv_page", None)
        st = getattr(self, "_pv_stack", None)
        switched = False
        if st is not None:
            try:
                self._pv_switch("product")     # 换页 + 重建卡片头，一次做完
                switched = True
            except Exception:
                traceback.print_exc()
        if not switched and pg is not None and st is not None:
            try:
                st.setCurrentWidget(pg)        # 兜底：老路径，头可能不同步
            except Exception:
                pass
        if idx >= 0:
            try:
                self.show_preview(idx, reset_view=True)
            except Exception:
                pass

    def _groupmap_show(self, data):
        """把投影结果画到图上；门槛框用框里当前的值、分组框用画幅档当前的值。

        ⚠️ 必须在这里留一份 `self._groupmap_last` —— 门槛 / 画幅联动都要用它。
        **缓存命中的路径也会走到这**（不经过 `_groupmap_on_read`），漏了这一步就会
        出现「读盘进页面时改门槛、框不动」。
        """
        view = getattr(self, "gmap", None)
        if view is None or not data:
            return
        self._groupmap_last = data
        # 成品图要在 `set_points()` 之前灌 —— 那边末尾会 update()，先设好就能
        # 让第一帧绘制直接带上成品图，不用等下一次重画。
        try:
            view.set_products(self._groupmap_products())
        except Exception:
            traceback.print_exc()
        fx, fy = float(data.get("fx") or 0.0), float(data.get("fy") or 0.0)
        pct = self._groupmap_tol_pct()
        view.set_points(data["pts"], data["nights"], fx, fy, pct,
                        self._groupmap_canvas_mode(),
                        filters=data.get("filters") or [])

    def _groupmap_tol_pct(self):
        """门槛框里的当前值（读不到就用项目存的值，再不行用默认）。"""
        try:
            t = (self.tol_edit.text() or "").strip()
            if t:
                return pm.normalize_pointing_tol(float(t))
        except Exception:
            pass
        try:
            return pm.normalize_pointing_tol((self.proj or {}).get("pointing_tol_pct"))
        except Exception:
            return pm.DEFAULT_POINTING_TOL_PCT

    def _groupmap_canvas_mode(self):
        """处理卡里的画幅档（min / cog / max）；读不到按默认「最大化」。"""
        try:
            txt = (self._w["canvas"].currentText() or "").strip()
            for k, v in pm.CANVAS_VALUES.items():
                if v == txt:
                    return k
        except Exception:
            pass
        return "max"

    def _groupmap_sync_tol(self):
        """门槛框数字变了 → 只改门槛框（纯内存）。缓存没读过时什么都不做。"""
        view = getattr(self, "gmap", None)
        data = getattr(self, "_groupmap_last", None)
        if view is None or not data:
            return
        try:
            view.set_tol(self._groupmap_tol_pct())
        except Exception:
            pass

    def _groupmap_sync_canvas(self):
        """画幅档变了 → 只重算分组框大小（纯内存）。"""
        view = getattr(self, "gmap", None)
        if view is None:
            return
        try:
            view.set_canvas_mode(self._groupmap_canvas_mode())
        except Exception:
            pass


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

    # 质心（简单平均；指向聚簇尺度远小于球面尺度，够用）
    ra0 = sum(r[0] for r in raw) / len(raw)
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
