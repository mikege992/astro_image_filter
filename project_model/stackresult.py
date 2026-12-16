# -*- coding: utf-8 -*-
"""project_model.stackresult —— 堆栈结果落盘/合并、成品判据、帧曝光与时光数据。

（自原单文件 `project_model.py` 拆分而来；对外接口由包 `__init__` 统一再导出。）
"""
from i18n import t  # i18n
import json
import os
import re
import time

from . import jsonfile
from .frames import (_detect_filter, _fov_from_cards, _num, cached_size,
                     read_fits_cards, remember_size, size_from_cards,
                     strip_dup_suffix)
from .paths import NAME_SUFFIXES, process_dir_of

STACK_RESULT_NAME = "stack_result.json"
STACK_RESULT_VERSION = 1
_STACK_RESULT_CACHE = {}      # 路径(规范化) -> (mtime, data)


def stack_result_path(proj):
    """堆栈结果信息文件路径 = {过程文件目录}/stack_result.json（v3.0.81 前在输出目录）。

    与其它过程文件（台账 / 报告 / 对齐数据）同处，素材目录里不再散落杂项；
    无过程目录返回 ""。
    """
    d = process_dir_of(proj)
    return os.path.join(d, STACK_RESULT_NAME) if d else ""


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


def merge_stack_result(proj, frames, outputs=None, extra=None):
    """把本次的堆栈结果**并入**已有的堆栈结果文件（v3.0.62）。

    用于「按帧组分别堆栈」：每组堆完各调一次，帧清单取并集、输出取并集，
    这样库首页的「已堆栈 / 堆栈累计时间」反映的是**全部组**，而不是最后一组。

    ⚠️ **时长是累加的**（v3.1.46）。v3.0.62 ～ v3.1.45 一直是「拿合并后的全部帧
    重算一遍」，而重算时素材一旦被搬走 / 删掉，那些帧的曝光查不到就按 0 计 ——
    于是累计时间**越堆越少**（NGC 1499 马赛克：素材 143.7h，显示成 86.3h，记录里
    有 3658 帧的路径早已不存在）。现在只把**本次新增**的帧算出来，加在旧值上，
    历史累计不再受素材变动影响；同一批帧重复并入不会重复计时。

    首组（没有旧文件 / 旧文件没写时长）时等价于 `save_stack_result`。失败返回 ""。
    """
    path = stack_result_path(proj)
    if not path:
        return ""
    old, old_frames, old_outs = {}, [], []
    try:
        if os.path.isfile(path):
            with open(path, "r", encoding="utf-8") as f:
                got = json.load(f)
            if isinstance(got, dict):
                old = got
                old_frames = [str(x) for x in (got.get("frames") or []) if x]
                old_outs = [str(x) for x in (got.get("outputs") or []) if x]
    except (OSError, TypeError, ValueError):
        old, old_frames, old_outs = {}, [], []
    # 并集（保持出现顺序）：老帧在前，本次新帧追加
    merged_frames = list(old_frames)
    seen = {os.path.normcase(p) for p in merged_frames}
    new_only = []
    for f in (frames or []):
        f = str(f)
        if f and os.path.normcase(f) not in seen:
            merged_frames.append(f)
            seen.add(os.path.normcase(f))
            new_only.append(f)
    merged_outs = list(old_outs)
    for o in (outputs or []):
        o = str(o)
        if o and o not in merged_outs:
            merged_outs.append(o)
    # 旧记录里没按时长（更老的写法）→ 交给 save_stack_result 全量重算
    if "stack_seconds" in old:
        try:
            base = float(old.get("stack_seconds") or 0.0)
        except (TypeError, ValueError):
            base = 0.0
        extra = dict(extra or {})
        extra["stack_seconds"] = round(base + stack_integration_seconds(new_only, proj), 3)
    return save_stack_result(proj, merged_frames, merged_outs, extra or None)


# v3.1.61：这个函数每调一次就要开一次文件（读 NAXIS1/2）。它是「按坐标重新
# 分组」前两级的必经之路，7898 帧的项目因此多花几十秒（用户实测：点「重新分组」
# 后程序卡住）。加一层进程内记忆后，同一路径只读一次头。
_SIZE_KEY_CACHE = {}
_SIZE_KEY_CACHE_MAX = 60000


def _size_filter_key(path, filter_hint=""):
    """取一帧的「尺寸 + 滤镜」分组键 → `(宽, 高, 滤镜)`。

    ⚠️ **只做「一层半」的粗键**：它只覆盖三级规则里的前两级（尺寸、滤镜），
    第三级「位移」需要坐标，由 `group_frames()` 负责往下切。

    尺寸读 `NAXIS1/NAXIS2`；滤镜优先用**调用方已经判好的**（帧 dict 里的
    `filter` 字段，来自扫描），没给才现读头卡。读不到尺寸返回 0 —— 那种帧
    会自己落进一个 `(0,0,滤镜)` 桶，不影响其它帧的分组。

    别处不必直接调用它，用 `group_key_of()` / `group_key_of_frame()` /
    `group_frames()` —— 后两个会优先用帧记录里存下的画幅，压根不读盘。
    """
    ck = (os.path.normcase(os.path.abspath(str(path or ""))),
          str(filter_hint or "").strip())
    hit = _SIZE_KEY_CACHE.get(ck)
    if hit is not None:
        return hit
    w = h = 0
    cards = None
    wh = cached_size(path)               # v3.1.61：别人已经读过就直接用
    if wh is not None:
        w, h = wh
    else:
        try:
            cards = read_fits_cards(path)
            w, h = size_from_cards(cards)
        except Exception:
            w, h = 0, 0
        remember_size(path, w, h)
    filt = str(filter_hint or "").strip()
    if not filt:
        try:
            if cards is None:
                cards = read_fits_cards(path)
            filt = _detect_filter(cards, os.path.basename(path))
        except Exception:
            filt = ""
    out = (w, h, filt)
    if len(_SIZE_KEY_CACHE) >= _SIZE_KEY_CACHE_MAX:
        _SIZE_KEY_CACHE.clear()
    _SIZE_KEY_CACHE[ck] = out
    return out


def clear_size_key_cache():
    """清空画幅记忆（重扫素材 / 换了素材目录时调）。"""
    _SIZE_KEY_CACHE.clear()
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
    data = jsonfile.read_dict(path)
    if not data:
        return {}
    _STACK_RESULT_CACHE[key] = (mt, data)
    return data


def live_stack_outputs(proj, result=None):
    """堆栈记录里的成品中**当前真实存在**的那些 → (存活路径列表, 缺失数)。

    v3.0.71：修「界面显示已堆栈、文件夹里一个成品都没有」。`stack_result.json`
    是**累计快照** —— `merge_stack_result` 取并集，后来的运行不会清掉旧路径；
    用户一旦把成品挪走 / 删掉（或成品当时压根没写成功），记录里那些路径就成了
    幽灵，界面照样报「已堆栈」（IC 4996 事故）。这里逐条核实文件是否真的在，
    由调用方（库首页信息行）据此显示，**不再让记录单方面说了算**。

    不去改 `load_stack_result()` 的返回值：那里被复用逻辑（`_build_reg_hint` /
    `new_material_frames`）与既有自检**按原样**依赖，过滤输出会连带改语义。

    记录里**没有 outputs 字段**（老版本写的）时返回 ([], 0)，由调用方按老口径
    显示 —— 不能因为老记录没这个字段就一律报「未堆栈」。
    """
    res = result if result is not None else load_stack_result(proj)
    outs = [str(x) for x in ((res or {}).get("outputs") or []) if x]
    if not outs:
        return [], 0
    alive, miss = [], 0
    for o in outs:
        try:
            if os.path.isfile(o):
                alive.append(o)
            else:
                miss += 1
        except OSError:
            miss += 1
    return alive, miss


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

# --------------------------------------------------------------------------- #
# 项目信息摘要（v3.1.77）：素材累计 / 堆栈累计 / 拍摄者 / 每片明细
#
# 用户 2026-10-22：「我想这个位置提供用户一段项目信息摘要：素材累计：帧数 X 曝光时间
# ｜ 堆栈累计：帧数 X 曝光时间 ｜ 几组天区    拍摄者：***（帧数）…」
#
# 三个数据源，按可信度依次退：
#   ① 输出目录里的成品文件（读头 NCOMBINE / EXPTIME / REFFRAME）—— 能分组、最准；
#   ② 过程目录的 `stack_result.json`（frame_count / stack_seconds）—— 只有项目级总账，
#      成品被删掉之后仍然能报历史成绩；
#   ③ 都没有 → 0。
# ⚠️ 别拿日志文本去解析：那里只有「第N片 完成：OK x / BAD y」，OK 帧数 ≠ 堆进成品的
#    帧数（`seg=只堆最大段` 时差得远），而且格式随时会变。
# --------------------------------------------------------------------------- #
_PRODUCT_GROUP_RE = re.compile(r"_g(\d+)(?:_seg\d+)?_")
_PRODUCT_TS_RE = re.compile(r"_(\d{8})_(\d{6})")
_PRODUCT_NF_RE = re.compile(r"_(\d+)f_")
_SERIAL_RE = re.compile(r"^\s*\d+\s*[.、,，_\-]?\s*")
# 一眼就不是拍摄者的目录名（缓存 / 系统默认名）
_NOT_A_NAME = frozenset(("cache", "caches", t("缓存"), t("临时"), "tmp", "temp",
                         t("新建文件夹"), "new folder", "output", "out",
                         # v3.1.81：这几个是「另存 / 附加」的杂项文件夹名，
                         # 不是人名 —— 里面放的外来成品从**文件名**取人名
                         "add", "adds", "extra", "misc", "others", "other"))
_PRODUCT_CACHE = {}          # 成品路径(规范化) -> (mtime, info)


def clear_product_cache():
    """清掉「成品读头」缓存（v3.1.136）。

    漂移图的「刷新成品」按钮要用：堆栈重跑会覆盖同名文件，靠 mtime 判定在
    某些文件系统上压不住（同一秒内改写），清一次最稳。成本只是下次重开几个
    FITS 头（每片一个），可以忽略。
    """
    try:
        _PRODUCT_CACHE.clear()
    except Exception:
        pass


def _product_base(name):
    """同一份成品写出的 `.fits` / `_16bit.fits` / `.png` 归成同一个 base。"""
    s = os.path.splitext(os.path.basename(str(name or "")))[0]
    if s.lower().endswith("_16bit"):
        s = s[:-6]
    return s


def _read_product(path):
    """读一份成品的头 → 帧数 / 单帧曝光 / 参考帧 / 画幅；读不出来返回 None。

    带 mtime 缓存：界面每次刷新摘要都会走这条路，几十份成品不该每次都读盘。
    """
    key = os.path.normcase(os.path.abspath(path))
    try:
        mt = os.path.getmtime(path)
    except OSError:
        return None
    hit = _PRODUCT_CACHE.get(key)
    if hit and hit[0] == mt:
        return hit[1]
    try:
        cards = read_fits_cards(path)
    except Exception:
        return None
    frames = int(_num(cards, "NCOMBINE", "STACKCNT", "NFRAMES") or 0)
    exptime = float(_num(cards, "EXPTIME", "EXPOSURE", "EXP_TIME") or 0.0)
    ref = ""
    for k in ("REFFRAME", "REFFRAME1", "REFNAME"):
        v = str(cards.get(k) or "").strip().strip("'").strip()
        if v and v.upper() not in ("NONE", "NULL"):
            ref = v
            break
    info = {"frames": frames, "exptime": exptime,
            "ref": os.path.basename(ref) if ref else "",
            "w": int(_num(cards, "NAXIS1") or 0),
            "h": int(_num(cards, "NAXIS2") or 0),
            "canvas": product_canvas(cards)}
    _PRODUCT_CACHE[key] = (mt, info)
    return info


def product_canvas(cards):
    """成品画布在天上的**位置与尺寸** —— 漂移图铺成品图靠它（v3.1.94）。

    三条事实（都在成品头里，**不是估算**）：

    · `CROPX` / `CROPY` ＝ 画布左上角落在**参考帧**的第几列 / 第几行（可 0，不倒负）；
    · `NAXIS1/2` ＝ 画布像素数，`RA/DEC` ＝ 参考帧指向（＝参考帧画幅中心）；
    · `ORIGW/ORIGH` ＝ 源帧像素数；`FOCALLEN` + `XPIXSZ` ＝ 每像素角度。

    ★ 为什么不能用「组内帧中心的包围框」：一堆帧的中心跟**画布中心**根本不是一回事
    （画幅档会裁、参考帧未必在整组正中）；实测 22 片差 1~390 px，尺寸差 7~54%
    （半幅源帧 g9~g13 差一倍，因为视场只有 1.20°×2.13°）。用户 2026-10-24 用三处
    同一个暗星云指出「拼接位置不对」，根子就在这。

    ★ `CROP` 语义已实测确认：把参考帧按 `[CROPY:CROPY+H, CROPX:CROPX+W]` 裁出来，
    与成品做相位相关，g1/g9/g15/g20 偏移全在 ±4 px 内（峰值 78~594 倍）。
    `CANVORG` **不可用**（min / cog 档恒为 `0,0`）。

    Args:
        cards: 成品 FITS 头（`read_fits_cards()` 的返回）。

    Returns:
        `{"dx", "dy", "w", "h"}` —— 画布中心相对**参考帧中心**的偏移（度，x 东
        y 北）与画布边长（度）；缺关键字算不出 → `None`（调用方退回估算）。
    """
    try:
        cropx = _num(cards, "CROPX")
        cropy = _num(cards, "CROPY")
        w = int(_num(cards, "NAXIS1") or 0)
        h = int(_num(cards, "NAXIS2") or 0)
        ow = int(_num(cards, "ORIGW") or 0)
        oh = int(_num(cards, "ORIGH") or 0)
    except Exception:
        return None
    if w <= 0 or h <= 0 or ow <= 0 or oh <= 0:
        return None
    cw, ch = _fov_from_cards(cards, w, h)          # 画布视场（度）
    fw, fh = _fov_from_cards(cards, ow, oh)        # 一整幅源帧视场（度）
    if cw <= 0 or ch <= 0 or fw <= 0 or fh <= 0:
        return None
    # 每「源帧像素」多少度 —— 用源帧整幅视场除源帧像素数，半幅 / 不同焦距都自动适配
    sx, sy = fw / float(ow), fh / float(oh)
    ra = _num(cards, "RA")
    dec = _num(cards, "DEC")
    # ★ 两个负号都是必需的，因为成品图是「北朝上、东在左」的标准朝向：
    #   列号向右增大 ＝ 往西（赤经减小），行号向下增大 ＝ 往南（赤纬减小）。
    #   实测铁证（2026-10-25）：NGC7000 里 98 个被天文解算过的帧，头里自带的
    #   方向矩阵 CD1_1 / CD2_2 **98/98 全为负**（x 增 → 赤经减、y 增 → 赤纬减）。
    #   v3.1.109 之前 dx 漏了负号，漂移图上的成品贴图因此左右镜像，
    #   用户 2026-10-25 用截图直接指了出来。
    return {"dx": -(cropx + w / 2.0 - ow / 2.0) * sx,   # 列号向右增大 ＝ 向西
            "dy": -(cropy + h / 2.0 - oh / 2.0) * sy,   # 行号向下增大 ＝ 向南
            "w": cw, "h": ch, "ra": ra, "dec": dec}


def scan_stack_products(proj, out_dir=None):
    """扫输出目录里的成品 → 每一片只留**最新**一份（按参考帧名认片，v3.1.168）。

    ⚠️ 以前是按文件名里的 `_g<N>` 归堆。但 `_g<N>` 只是「帧数从多到少」排出来的
    临时序号，补素材重分片后同一个号会指向另一片，按号归堆会把成品整份吃掉
    （漂移图上就是空框）。现在优先用成品头的 `REFFRAME` 反查它属于当前第几片。

    Args:
        proj: 项目 dict。
        out_dir: 覆盖输出目录（不给则取项目的 `output.dir`）。

    Returns:
        (products, total_frames, total_seconds)。products 每项::

            {"tag": "g1", "path": "...", "frames": 475, "exptime": 60.0,
             "seconds": 28500.0, "ts": "20261019_212402", "ref": "L_00656.fit"}

    Raises:
        不抛：目录不存在 / 无权限一律返回空清单。
    """
    from .cover import is_stack_product_file, stack_product_dir, product_dirs

    d = str(out_dir or "").strip() or stack_product_dir(proj)
    if not d or not os.path.isdir(d):
        return [], 0, 0.0
    # v3.1.151：成品分三类落到 `32bit_out` / `16bit_out` / `png_out` 子目录
    # （引擎 `astro_stack.PRODUCT_SUBDIRS`）。这里**根目录也照扫**——改版前出的
    # 成品都躺在根下，不认它们等于把用户已有的图弄丢。
    scan_dirs = product_dirs(d)

    entries = []                # [(所在目录, 文件名)]
    for _d in scan_dirs:
        try:
            names = os.listdir(_d)
        except OSError:
            continue
        entries.extend((_d, nm) for nm in names)

    # 1) 按 base 归并（.fits / _16bit.fits / .png 是同一次输出）
    groups = {}
    for _dir, nm in entries:
        if not is_stack_product_file(nm):
            continue
        base = _product_base(nm)
        mts = _PRODUCT_TS_RE.search(nm)
        ts = ("%s_%s" % (mts.group(1), mts.group(2))) if mts else ""
        slot = groups.setdefault(base, {"ts": ts, "fits": "", "any": ""})
        slot["any"] = slot["any"] or os.path.join(_dir, nm)
        if slot["ts"] < ts:
            slot["ts"], slot["fits"] = ts, ""
        if os.path.splitext(nm)[1].lower() in (".fits", ".fit", ".fts"):
            slot["fits"] = os.path.join(_dir, nm)

    # 2) 每一片只留时间戳最新的那一份
    #    ★★ v3.1.168：认片的依据是**成品头里的参考帧名**，不再是文件名里的 `_g<N>`。
    #    `_g<N>` 是「按帧数从多到少」排出来的临时序号：往某一片加素材后整片重排，
    #    同一个号就落到了**另一片**身上 —— 原来按号归堆，会把被挤走那片的成品整份
    #    吃掉（用户 2026-11-18：R1C2 / R3C4 补帧重叠后，漂移图上两片空框）。
    #    参考帧名跟着帧走，重新分组不会变；成品头实在没记参考帧名，才退回按号归堆。
    ref_group = {}                  # 帧文件名（小写） → 当前是第几片（0 起）
    for _gi, _s in enumerate(((proj or {}).get("sessions") or [])):
        if not isinstance(_s, dict):
            continue
        for _f in (_s.get("frames") or []):
            if isinstance(_f, dict) and _f.get("path"):
                ref_group.setdefault(
                    os.path.basename(str(_f["path"])).lower(), _gi)
    per_key = {}
    _em = None                      # 曝光兜底表：只在真的缺 EXPTIME 时才建一次
    for base, slot in groups.items():
        path = slot["fits"] or slot["any"]
        info = _read_product(path) if slot["fits"] else None
        mts = _PRODUCT_NF_RE.search(os.path.basename(path))
        nf = int(mts.group(1)) if mts else 0
        frames = int((info or {}).get("frames") or nf or 0)
        exptime = float((info or {}).get("exptime") or 0.0)
        if not exptime:
            # 成品头没有 EXPTIME 时，用同一批帧在帧组里记的曝光兜底
            if _em is None:
                _em = frame_exposure_map(proj)
            vals = [v for v in _em.values() if v > 0]
            exptime = (sum(vals) / len(vals)) if vals else 0.0
        tag_m = _PRODUCT_GROUP_RE.search(base)
        tag = ("g" + tag_m.group(1)) if tag_m else base
        ref = str((info or {}).get("ref") or "")
        gi = ref_group.get(ref.lower()) if ref else None
        if gi is not None:
            key, prio = "group%d" % gi, 2   # 明确认出是哪一片 → 同片只留最新
        elif tag_m:
            # 认不出具体片（参考帧名没写进头 / 帧已不在项目里）：拿文件名里的号
            # 当「它大概是第几片」的线索，但**优先级最低** —— 同一片只要有一份
            # 靠参考帧名认出来的成品，这份就绝不会顶掉它（宁可少算，不贴错图）。
            key = "group%d" % (int(tag_m.group(1)) - 1)
            prio = 1 if ref else 0
        else:
            # v3.1.221：认不出片，而且文件名里也没有 `_g<N>`。典型是 **PNG 成品** ——
            # 它没有 FITS 头，读不到参考帧名。用户 2026-12-08 报「堆栈累计 1584 帧，
            # 比素材 729 帧还多」：同一次堆栈的 PNG 与 16bit FITS 各算了一遍。
            # 单组项目里所有成品必然属于这一片 → 归 group0（优先级 0，最低），
            # 同片只要有一份靠参考帧名认出来的就顶掉它，最终只留最新那 792 帧。
            # 多组项目不这么归（认不出是哪片，宁可多算也不能贴错片）。
            _ns = [s for s in ((proj or {}).get("sessions") or [])
                   if isinstance(s, dict)]
            if len(_ns) == 1:
                key, prio = "group0", 0
            else:
                key = ("ref:" + ref.lower()) if ref else ("file:" + base)
                prio = 0
        rec = {"tag": tag, "path": path, "frames": frames, "exptime": exptime,
               "seconds": round(frames * exptime, 1), "ts": slot["ts"],
               "ref": ref,
               "canvas": (info or {}).get("canvas")}
        old = per_key.get(key)
        if old is None or (old["_prio"], old["ts"]) < (prio, rec["ts"]):
            rec["_prio"] = prio
            per_key[key] = rec

    for _r in per_key.values():
        _r.pop("_prio", None)
    products = sorted(per_key.values(), key=lambda r: r["ts"])
    return (products,
            sum(int(p["frames"]) for p in products),
            round(sum(float(p["seconds"]) for p in products), 1))


def contributor_of(path, root=""):
    """从素材路径推「拍摄者」→ 名字串（推不出返回 ""）（v3.1.77）。

    用户口径：「根据素材放置的文件夹名推断，序号排除，中文名和英文字母代号就是
    拍摄者的名字，没有名称就留空」。

    规则：取**相对素材根目录的第一级文件夹**，去掉开头的序号，再取第一段。
      `1 葛` → `葛`；`1 葛 SH2-103` → `葛`；`10 Cinnamoroll` → `Cinnamoroll`；
      `3 波粒二象性` → `波粒二象性`；`3`、`新建文件夹` → `""`。
    """
    p = str(path or "")
    if not p:
        return ""
    try:
        r = str(root or "")
        rel = os.path.relpath(p, r) if r else p
        if rel.startswith(".."):
            rel = p
    except (ValueError, OSError):
        rel = p
    parts = [x for x in re.split(r"[\\/]+", rel) if x]
    if len(parts) < 2:                 # 没有子文件夹 → 不知道是谁拍的
        return ""
    raw = parts[0]
    # ① 名字以 `_sub` / `_lights` / `_raw` 结尾 → 这是**下载目录**（`IC 1318B_sub`、
    #    `Sadr_sub`、`hudie2-1_sub`），里面装的是某一夜/某个目标的素材，不是某个人。
    #    少了这条，蝴蝶星云那种项目会被报成「拍摄者：IC | GAIA | Sadr」。
    if raw.lower().endswith(("_sub", "_subs", "_lights", "_light", "_raw", "_raws",
                             "_frames", "_frame")):
        return ""
    if raw.lower() in _NOT_A_NAME:
        return ""
    first = _SERIAL_RE.sub("", raw).strip()
    name = first.split()[0] if first.split() else ""
    name = name.strip(" .。、,，;；:：")
    if not name or name.isdigit() or name.lower() in _NOT_A_NAME:
        return ""
    # ② 第一级目录要是 `lights` / `subs` / `raw` 这类**帧类型名**（素材直接摊在 lights
    # 下、根本没人名可推，如 `J:/.../IC 1396_sub/lights/...`）→ 按「没有名称」留空。
    # 复用 `NAME_SUFFIXES`：它本来就是「帧类型 / 处理状态后缀」集合，口径一致。
    if name.lower() in NAME_SUFFIXES:
        return ""
    return name


# 文件名里不像人名的段（小写比对）：滤镜 / 处理状态 / 天体编号那一类
_FILENAME_STOP = frozenset((
    "stack", "stacked", "master", "integrated", "final", "result", "drizzle",
    "autostack", "mosaic", "composite", "hoo", "lp", "ircut", "uv", "ir",
    "cut", "ha", "halpha", "oiii", "sii", "rgb", "lrgb", "l", "r", "g", "b",
    "ngc", "ic", "sh2", "ldn", "m", "light", "lights", "fits", "fit", "fz",
    "bit", "siril", "seestar", "dss", "pixinsight", "wb", "duo", "osc",
))
_PERSON_TOKEN_RE = re.compile(r"^[A-Za-z][A-Za-z]+$")   # 纯字母、至少两位


def _person_from_filename(name):
    """从**文件名**里推人名拼音 → 找不到返回 ""（v3.1.81 新增）。

    场景：`add/` 这种「没有名字的文件夹」里躺着别人交来的堆栈成品，人名只写在
    文件名里（`NGC_7000_764x30sec_jiroujiaoshou.fit`、`Stacked_1115_…_dengchao_2`、
    `stack_…_duantianya_16bit.fits`）。按 `_` 切段**从右往左**找第一段「像人名」的：

      · 纯字母（`_PERSON_TOKEN_RE`）—— 带数字的段是尺寸 / 帧数 / 位深
        （`764x30sec`、`257f`、`16bit`），带点是曝光（`10.0s`），都排除；
      · 不在 `_FILENAME_STOP` 黑名单里、不是帧类型后缀（`NAME_SUFFIXES`）；
      · `dengchao_2` 的尾段 `2` 是数字被跳过 → 取到 `dengchao`。

    用户口径：拼音**照原样显示**，不猜中文（「jiroujiaoshou」就是「肌肉教授」，
    但程序认不准，宁肯原样摆出来）。
    """
    base = os.path.splitext(str(name or ""))[0]
    if base.lower().endswith(".fit"):
        base = base[:-4]
    for tok in reversed(base.split("_")):
        t = tok.strip()
        if not t or len(t) < 3:
            continue
        if not _PERSON_TOKEN_RE.match(t):
            continue
        low = t.lower()
        if low in _FILENAME_STOP or low in NAME_SUFFIXES:
            continue
        return t
    return ""


def foreign_stack_contributor(path, root=""):
    """外来堆栈成品的「拍摄者」→ 文件夹名优先，文件名兜底（v3.1.81 新增）。

    用户口径（2026-10-22）：「文件夹名优先，文件名兜底」。`4 肌肉教授/…fit.fz`
    从文件夹取到「肌肉教授」；`add/…_jiroujiaoshou.fit` 的文件夹叫 add（没名字）
    → 从文件名取 `jiroujiaoshou`。
    """
    nm = contributor_of(path, root)
    if nm:
        return nm
    return _person_from_filename(os.path.basename(str(path or "")))


def stack_totals(proj, out_dir=None):
    """「堆栈累计」总数（帧 / 秒 / 来源 / 成品列表）—— **唯一口径出口**（v3.1.243）。

    项目库卡片、项目库信息条、详情页摘要行、详细窗口全都走这里（`project_summary()`
    内部也调它）。用户 2026-12-16：「检查各个地方的累计堆栈时间计算口径是否一致」
    —— 以前库页两处独立读 `stack_result.json.stack_seconds`，去副本 / 多天区汇总 /
    外来兜底这些修正都没跟上。

    口径（用户 2026-12-08 ~ 12-16 逐步定）：
      · 以上一次堆栈结果为准；
      · 单天区：本程序记录优先（按唯一画面去重、秒数等比缩），无记录读成品头；
      · 多天区（按**组数**判，不是成品份数）：各片取最新成品汇总；
      · 外来成品只在本程序 / 输出目录都没有结果时兜底。

    Args:
        proj: 项目 dict。
        out_dir: 覆盖输出目录。

    Returns:
        dict: {"frames": int, "seconds": float, "source": str, "products": list}
    """
    ss = [s for s in ((proj or {}).get("sessions") or [])
          if isinstance(s, dict) and s.get("kind") == "light"]
    foreign_frames, foreign_seconds = 0, 0.0
    for s in ss:
        if not s.get("foreign_stack"):
            continue
        try:
            n = int(float(s.get("count") or 0)) or len(s.get("frames") or [])
            exp = float(s.get("exposure") or 0.0)
        except (TypeError, ValueError):
            n, exp = 0, 0.0
        foreign_frames += n
        foreign_seconds += n * exp
    # v3.1.234：外来成品已从 sessions 移出（折算量记在 proj["foreign_stats"]），
    # 老项目仍在 sessions 里 —— 只在 sessions 没算到时兜底，别重复加。
    _fs = (proj or {}).get("foreign_stats") or {}
    if isinstance(_fs, dict) and _fs and not foreign_frames:
        foreign_frames = int(_fs.get("frames") or 0)
        foreign_seconds = float(_fs.get("seconds") or 0.0)

    products, sf, ssec = scan_stack_products(proj, out_dir)
    # v3.1.222：本程序的记录（`stack_result.json`）才是「堆过」的事实；v3.1.238：
    # 记录可能含 `X(1).fit` 副本，按去掉副本后缀的名字去重、秒数等比缩。
    rec = load_stack_result(proj)
    rf, rsec = 0, 0.0
    if rec:
        _frs = rec.get("frames") or []
        _uniq = set()
        for _p in _frs:
            _b = strip_dup_suffix(os.path.basename(str(_p))).lower()
            if _b:
                _uniq.add(_b)
        _raw_n = len(_frs)
        rf = len(_uniq) if _uniq else int(rec.get("frame_count") or 0)
        rsec = float(rec.get("stack_seconds") or 0.0)
        if _raw_n and rf and rf != _raw_n:
            rsec = rsec * float(rf) / float(_raw_n)
        if rf and not rsec:
            rsec = stack_integration_seconds(rec.get("frames") or [], proj)
    if rf and rsec:
        try:
            _exps = sorted(float(f.get("exposure") or 0)
                           for s in ((proj or {}).get("sessions") or [])
                           if isinstance(s, dict)
                           for f in (s.get("frames") or [])
                           if isinstance(f, dict)
                           and float(f.get("exposure") or 0) > 0)
            if _exps:
                rf = int(round(rsec / _exps[len(_exps) // 2]))
        except (TypeError, ValueError):
            pass
    _n_piece = len([s for s in ss if not s.get("foreign_stack")])
    if _n_piece > 1 and products:
        source = "products"
    elif rf or rsec:
        sf, ssec = rf, round(rsec, 1)
        source = "record"
    else:
        source = "products" if products else "none"
    if foreign_frames and source == "none":
        sf += foreign_frames
        ssec = round(float(ssec) + foreign_seconds, 1)
        source = "foreign"
    return {"frames": int(sf), "seconds": round(float(ssec), 1),
            "source": source, "products": products}


def project_summary(proj, out_dir=None):
    """项目信息摘要（v3.1.77）—— 摘要行与「详细」窗口共用这一份结果。

    Args:
        proj: 项目 dict。
        out_dir: 覆盖输出目录。

    Returns:
        dict::

            {"material": {"frames": int, "seconds": float},
             "stack":    {"frames": int, "seconds": float, "source": "products|record|none",
                          "products": [...]},
             "groups":   int,
             "contributors": [{"name": str, "frames": int, "seconds": float}, ...],
             "per_group": [{"idx": 1, "frames": int, "seconds": float,
                            "filter": str, "date": str, "dir": str,
                            "stack_frames": int, "stack_seconds": float,
                            "product": ""|tag}, ...]}

    Raises:
        不抛：任何单项算不出来就留 0 / 空。
    """
    from .paths import first_frame_dir

    ss = [s for s in ((proj or {}).get("sessions") or [])
          if isinstance(s, dict) and s.get("kind") == "light"]
    root = (str((proj or {}).get("raw_dir") or "").strip()
            or first_frame_dir(proj or {}) or "")

    material = {"frames": 0, "seconds": 0.0}
    contrib = {}                       # 名字 -> [帧数, 秒数]
    per = []
    for i, s in enumerate(ss):
        try:
            n = int(float(s.get("count") or 0))
            exp = float(s.get("exposure") or 0.0)
        except (TypeError, ValueError):
            n, exp = 0, 0.0
        if not n:
            n = len(s.get("frames") or [])
        sec = n * exp
        # ★ v3.1.233：**外来成品不是素材**。以前先无条件累加 material，再判是否为
        #   外来成品 —— 结果成品头里折算的帧数（184）被算进了「素材累计」，用户
        #   2026-12-13 看到的就是「成品被当成原始素材」。成品只进「堆栈累计」。
        is_foreign = bool(s.get("foreign_stack"))
        if not is_foreign:
            material["frames"] += n
            material["seconds"] += sec
        per.append({"idx": i + 1, "frames": n, "seconds": round(sec, 1),
                    "filter": str(s.get("filter") or ""),
                    "date": str(s.get("date") or ""),
                    "dir": str(s.get("dir") or ""),
                    "foreign": is_foreign,
                    # v3.1.81：外来成品自己就是堆栈结果 —— 堆栈列直接填自身，
                    # 不用（也不能）靠输出目录成品反查
                    "stack_frames": (n if is_foreign else 0),
                    "stack_seconds": (round(sec, 1) if is_foreign else 0.0),
                    "product": ""})
        if is_foreign:
            # 拍摄者按**组**归：一个文件代表 n 帧，全记在一个人头上
            # （文件夹名优先，`add` 这种没名字的文件夹退文件名拼音）
            nm = ""
            for f in (s.get("frames") or []):
                if isinstance(f, dict) and f.get("path"):
                    nm = foreign_stack_contributor(f["path"], root)
                    if nm:
                        break
            if nm:
                slot = contrib.setdefault(nm, [0, 0.0])
                slot[0] += n
                slot[1] += sec
            continue
        for f in (s.get("frames") or []):
            if not isinstance(f, dict):
                continue
            nm = contributor_of(f.get("path"), root)
            if not nm:
                continue
            slot = contrib.setdefault(nm, [0, 0.0])
            slot[0] += 1
            try:
                slot[1] += float(f.get("exposure") or 0.0)
            except (TypeError, ValueError):
                pass

    # v3.1.243：堆栈累计统一走 `stack_totals()`（与库页同一口径，只算一次）
    _st = stack_totals(proj, out_dir)
    sf, ssec = _st["frames"], _st["seconds"]
    source = _st["source"]
    products = _st["products"]

    # 成品 → 当前分组：靠参考帧文件名反查（`_g<N>` 是历史序号，不等于当前第几片）
    # v3.1.244：每组名字只建一次（原来每个成品把各组名字集重建一遍，24×35 慢）；
    #   匹配不到任何当前分组的成品（参考帧已删 / 组被重分）→ 记成「未归属」，
    #   由按片表追加一行，使「按片合计 = 堆栈累计总数」。
    _un_frames, _un_sec = 0, 0.0
    _multi = len(per) > 1
    _per_names = [set(os.path.basename(str(f.get("path") or ""))
                      for f in (s.get("frames") or []) if isinstance(f, dict))
                  for s in ss]
    if products:
        for p in products:
            ref = p.get("ref")
            _hit = False
            if ref:
                for _row, _names in zip(per, _per_names):
                    if ref in _names:
                        _row["stack_frames"] += int(p["frames"])
                        _row["stack_seconds"] = round(
                            _row["stack_seconds"] + float(p["seconds"]), 1)
                        _row["product"] = ", ".join(
                            x for x in (_row["product"], str(p["tag"])) if x)
                        _hit = True
                        break
            if not _hit and _multi:
                _un_frames += int(p.get("frames") or 0)
                _un_sec += float(p.get("seconds") or 0.0)

    # ★★ v3.1.243（用户 2026-12-16「检查各个地方的堆栈累计口径是否一致」）：
    #   单天区**只有一片** → 按片那一格直接取总堆栈量（同一口径）。以前它靠成品头
    #   匹配（`products`），而总行（单天区）读记录 —— M42 实测同一张表出现
    #   「总 902 帧 · 15.03h，按片 1388 帧 · 23.13h（含已删副本）」。多天区仍逐片
    #   匹配（与总 = 各片成品汇总同源）。
    if len(per) == 1 and not per[0].get("foreign"):
        per[0]["stack_frames"] = int(sf)
        per[0]["stack_seconds"] = round(float(ssec), 1)
    # v3.1.244：总来源是 products / record 时（本程序/输出目录有结果），外来成品**不计入**
    # 总数（它只在完全没结果时兜底）→ 按片表里外来那行的堆栈列也清零，否则
    # 按片合计会比总多出它那几帧（蝴蝶实测 3716 + 2857 = 6573 vs 总 6571）。
    if source in ("products", "record"):
        for _r in per:
            if _r.get("foreign"):
                _r["stack_frames"] = 0
                _r["stack_seconds"] = 0.0

    contributors = sorted(
        ({"name": k, "frames": v[0], "seconds": round(v[1], 1)}
         for k, v in contrib.items()),
        key=lambda r: (-r["frames"], r["name"]))

    return {"material": {"frames": material["frames"],
                         "seconds": round(material["seconds"], 1)},
            "stack": {"frames": sf, "seconds": round(float(ssec), 1),
                      "source": source, "products": products},
            "groups": len(ss),
            "stack_unassigned": {"frames": int(_un_frames),
                                 "seconds": round(_un_sec, 1)},
            "contributors": contributors,
            "per_group": per}
