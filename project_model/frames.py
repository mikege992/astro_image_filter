# -*- coding: utf-8 -*-
"""project_model.frames —— FITS 头读取、帧类型/滤镜/曝光识别、目录扫描。

（自原单文件 `project_model.py` 拆分而来；对外接口由包 `__init__` 统一再导出。）
"""
from i18n import t  # i18n
import math
import os
import re
import time

from .paths import (FITS_DEVICE_KEYS, FITS_EXTS, NAME_SUFFIXES, SCAN_EXTS,
                    SCAN_SKIP_DIRS, SCAN_SKIP_EXTS)


def is_ignored_source(path, root=None):
    """该文件是不是「后期处理产物 / 图片文件」→ 收帧时应当直接忽略（v3.1.76）。

    两条判据，命中任一即忽略：
      ① 扩展名在 `SCAN_SKIP_EXTS`（png / jpg / jpeg / tif / tiff）；
      ② **相对 root 的路径**里出现 `SCAN_SKIP_DIRS` 中的目录名（stack / process
         / aligned / process_files / 旧成品 …）。

    为什么必须给 root：判据只看**素材根目录以下**的那几段。素材根自己叫 `stack`
    （`D:/photos/stack/`）时，相对路径为空，不会把自己整个跳掉。

    root 传 None 时按整条绝对路径的目录段判断（调用方拿不到根目录时的兜底）。
    """
    p = str(path or "")
    if not p:
        return True
    if os.path.splitext(p)[1].lower() in SCAN_SKIP_EXTS:
        return True
    try:
        r = str(root or "")
        rel = os.path.relpath(p, r) if r else p
        if rel.startswith(".."):        # 不在 root 下：退回整条路径
            rel = p
    except (ValueError, OSError):
        rel = p
    parts = [x for x in re.split(r"[\\/]+", os.path.dirname(rel)) if x]
    if not parts and root is None:
        parts = [x for x in re.split(r"[\\/]+", os.path.dirname(p)) if x]
    return any(x.lower() in SCAN_SKIP_DIRS for x in parts)


def skip_walk_dir(name):
    """`os.walk` 剪枝用：这个子目录名要不要整目录跳过（v3.1.76）。"""
    return str(name or "").lower() in SCAN_SKIP_DIRS


def _fits_card_value(card):
    """从 80 列卡片里抠出「值」；不像 `KEY = value` 的卡片返回 None。

    v3.1.65：只在**引号外**的 `/` 处截注释。原来直接 `split("/", 1)[0]`，于是
    `FILTER = 'UV/IR Cut'` 会被截成 `'UV`（滤镜名从此变成 UV），而且这种帧的
    滤镜键与别的帧对不上，三级分组会把同一批素材拆成两组。
    """
    if "=" not in card[:9]:
        return None
    out, quote = [], None
    for ch in card.split("=", 1)[1]:
        if quote:
            out.append(ch)
            if ch == quote:
                quote = None
        elif ch in ("'", '"'):
            quote = ch
            out.append(ch)
        elif ch == "/":
            break
        else:
            out.append(ch)
    return "".join(out).strip()


def read_fits_cards(path, max_blocks=64):
    """轻量解析 FITS 主头所有卡片，返回 {KEY: value_str}；非 FITS / 损坏返回 {}。

    只读头块、不碰像素，与 astro_stack.parse_fits_geometry 思路一致但保留全部
    卡片（类型 / 滤镜 / 曝光 / 拍摄时间 / 增益 / 温度 / 是否已堆栈都从这里取）。

    v3.1.81：**fpack 压缩文件（`.fit.fz`）自动穿透到扩展头**。Seestar 导出的
    堆栈成品主头只有 `NAXIS=0` + `EXTEND=T`，真正的图像参数（STACKCNT / EXPTIME /
    FILTER / ZNAXIS1…）全在后面那个 BINTABLE 扩展头里 —— 只读主头会什么都拿不到。
    判据：主头读到 END 时若 `NAXIS=0`，继续往读到**扩展头的 END** 为止（普通帧
    `NAXIS=2/3`，行为与从前一字不差，不多读一个字节）。
    """
    cards = {}
    saw_end = False
    try:
        with open(path, "rb") as f:
            for _ in range(max_blocks):
                blk = f.read(2880)
                if len(blk) < 2880:
                    break
                for k in range(0, 2880, 80):
                    card = blk[k:k + 80].decode("ascii", "ignore")
                    if card[:8].strip() == "END":
                        # 第一个 END：主头结束。主头没有图像数据（NAXIS=0，fpack
                        # 的典型形状）→ 后面还有扩展头，继续；否则到此为止。
                        if (not saw_end
                                and str(cards.get("NAXIS") or "").strip()
                                .startswith("0")):
                            saw_end = True
                            continue
                        return cards
                    if "=" in card[:9]:
                        key = card[:8].strip().upper()
                        v = _fits_card_value(card)
                        if key and v and key not in cards:
                            cards[key] = v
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


def _fov_from_cards(cards, w=0, h=0):
    """由帧头光学参数算视场 → (fx_deg, fy_deg)；算不出返回 (0.0, 0.0)。

    需要 FOCALLEN（mm）+ XPIXSZ（μm）+ 画幅像素数，缺任一项就算不出来。
    """
    try:
        foc = float((cards.get("FOCALLEN") or "0").split("/")[0])
        px = float((cards.get("XPIXSZ") or cards.get("PIXSIZE") or "0")
                   .split("/")[0])
    except (TypeError, ValueError, AttributeError):
        return 0.0, 0.0
    if foc <= 0 or px <= 0 or w <= 0 or h <= 0:
        return 0.0, 0.0
    scale = 206.264806 * px / foc           # arcsec / px
    return w * scale / 3600.0, h * scale / 3600.0


def size_from_cards(cards):
    """从帧头卡片取画幅像素数 → (宽, 高)；读不到返回 (0, 0)。

    v3.1.61：扫描时和坐标一起存进帧记录（`naxis1` / `naxis2`），于是
    `group_key_of_frame()` 可以完全零 IO —— 分组前两级不用再开文件。
    v3.1.81：fpack 压缩文件（`.fit.fz`）主头 `NAXIS=0`，`NAXIS1/2` 是压缩表的
    尺寸（24×11520 之类），真画幅在扩展头的 `ZNAXIS1/2` —— 遇到 NAXIS=0 改读
    Z 系，否则外来成品的「画幅」会显示成 24×11520。
    """
    def _i(key):
        try:
            return int(float((cards.get(key) or "0").split("/")[0]))
        except (TypeError, ValueError):
            return 0
    if str(cards.get("NAXIS") or "").strip().startswith("0"):
        w, h = _i("ZNAXIS1"), _i("ZNAXIS2")
    else:
        w, h = _i("NAXIS1"), _i("NAXIS2")
    return (max(0, w), max(0, h))


# v3.1.61：**画幅记忆**。读头这件事有两个地方要（坐标要 RA/DEC，分组前两级要
# NAXIS1/2 + FILTER），老项目没有存档时两边各读一次 = 同一帧开两遍文件。
# 这里共享一份「这一次已经读到过的画幅」，谁是第一个读的谁登记，另一个直接用。
_SIZE_CACHE = {}
_SIZE_CACHE_MAX = 60000


def cached_size(path):
    """这一帧的画幅**已经读到过** → (宽, 高)；没读过 → None（调用方自己读）。"""
    try:
        return _SIZE_CACHE[os.path.normcase(os.path.abspath(str(path)))]
    except Exception:
        return None


def remember_size(path, w, h):
    """登记「这一帧的画幅已经读到了」，供 `cached_size()` 复用。"""
    try:
        key = os.path.normcase(os.path.abspath(str(path)))
    except Exception:
        return
    if len(_SIZE_CACHE) >= _SIZE_CACHE_MAX:
        _SIZE_CACHE.clear()
    _SIZE_CACHE[key] = (int(w or 0), int(h or 0))


def clear_size_cache():
    """清空画幅记忆（重扫素材 / 换了素材目录时调）。"""
    _SIZE_CACHE.clear()


def pointing_from_cards(cards):
    """从**已读到的帧头卡片**里算指向 → (ra_deg, dec_deg, fov_x, fov_y)。

    v3.1.61：与 `grouping.frame_pointing()` 是同一套判据，区别只在「卡片已经在手」。
    扫描本来就要读每一帧的头（`scan_frames`），顺手把坐标算出来存进帧记录，
    之后按坐标重新分组就不必再开一次文件——实测 7898 帧重读帧头要 78 秒，
    用存档坐标聚簇只要 0.04 秒。

    RA/DEC 是帧头的**图像中心坐标**（实测 ZWO Seestar 会给）。部分设备只给
    赤经赤纬、没有光学参数，此时视场返回 0（交给调用方按默认视场兜底）。
    读不到 → (None, None, 0.0, 0.0)。
    """
    if not cards:
        return None, None, 0.0, 0.0

    def _v(*keys):
        for k in keys:
            s = (cards.get(k) or "").split("/")[0].strip().strip("'\"")
            if s:
                try:
                    return float(s)
                except ValueError:
                    continue
        return None

    ra = _v("RA", "OBJCTRA", "CRVAL1")
    dec = _v("DEC", "OBJCTDEC", "CRVAL2")
    if ra is None or dec is None:
        return None, None, 0.0, 0.0
    w, h = size_from_cards(cards)
    fx, fy = _fov_from_cards(cards, w, h)
    return ra, dec, fx, fy


def apply_coord_fix(ra, dec, fix):
    """把帧头坐标按「共模偏移」修正成实际图像中心（v3.1.107，路线二）。

    **为什么需要**：Seestar 的 `RA/DEC` 是**拍摄时输入的目标（计划）坐标**，
    不是实际成像中心。实测 NGC7000 马赛克 13 片（与 Siril 星表解算比对）：
    Seestar 报的数系统性地比真值大 `dRA·cosδ ≈ +595"`、`dDEC ≈ +346"`，
    而相邻片中心只隔 0.2°~0.4° —— 偏差与片间距同量级，直接拿它拼马赛克必然错位。

    `fix` 接受 None / dict / (dra, ddec) 二元组，单位**角秒**，含义是
    「Seestar 报的数比真值大多少」。返回修正后的 `(ra, dec)`；
    `ra` 为 None（没读到坐标）时原样返回，绝不猜。

    ⚠️ **这是权宜之计（路线二）**：偏移量每片略有出入（实测 516~648"），
    换设备 / 换项目也会变。精确做法是读外部板解真值（Siril / ASTAP 的
    `CRVAL`）—— 即「路线一」，界面入口（漂移卡上的解析按钮）留待后续版本，
    到时候真值优先、本修正自动退居兜底。
    """
    if ra is None or dec is None:
        return ra, dec
    if not fix:
        return ra, dec
    if isinstance(fix, dict):
        try:
            dra = float(fix.get("dra") or 0.0)
            ddec = float(fix.get("ddec") or 0.0)
        except (TypeError, ValueError):
            return ra, dec
    else:
        try:
            dra = float(fix[0] or 0.0)
            ddec = float(fix[1] or 0.0)
        except (TypeError, ValueError, IndexError):
            return ra, dec
    if not dra and not ddec:
        return ra, dec
    try:
        ra, dec = float(ra), float(dec)
    except (TypeError, ValueError):
        return ra, dec
    # DEC 先减；RA 的修正量是**天球弧长**，要按修正后的纬度折算成赤经差
    dec2 = dec - ddec / 3600.0
    if abs(dec2) >= 89.9:          # 极点附近 cosδ 爆掉 → 只修 DEC
        return ra, dec2
    ra2 = ra - (dra / 3600.0) / math.cos(math.radians(dec2))
    return ra2, dec2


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


def stack_count_from_cards(cards):
    """头里的「这一帧代表多少帧」→ int；不是堆栈成品返回 0（v3.1.81 新增）。

    看的是 `STACKCNT`（Siril / Seestar 堆栈成品都写）或 `NCOMBINE`（多帧合成），
    >1 才算数 —— 普通亮帧没有这两个关键字，或写的是 1。
    这是「别人交来的堆栈成品」与普通亮帧的**唯一**分界：不猜文件名
    （Stacked_ / stack_ 命名五花八门），也不看文件夹（文件夹名跟内容无关）。
    """
    for k in ("STACKCNT", "NCOMBINE"):
        v = _hdr_str(cards, k)
        if v:
            try:
                n = float(v)
            except (TypeError, ValueError):
                continue
            if n > 1:
                return int(n)
    return 0


def is_stacked_file(path):
    """只看**文件名**判「已堆栈成品」（不看 FITS 头）。

    与 `is_stacked(cards, name)` 的名字那一条同口径（含 stack / master /
    integrated / final / autostack / drizzle 任一关键词即算）。收帧环节的
    统一粗筛：② 堆栈页（指定目录 / 输入目录 / 识别 OK 帧）与 ① 筛选识别页
    都调它，别再各写一套「只看 STACK_ 前缀」。

    背景（用户 2026-10-12）：成品按设计留在素材目录里，上一轮跑完、下一轮
    再收帧就会被当成素材收进来 —— FITS 成品能正常读，会**静默参与叠加**
    （实测「指向分段：492/77/1/1」，那两个 1 帧的段就是成品）；PNG 成品则因
    路径含中文被 cv2 读不了，报成「读取失败」，把「这是成品」误说成「读坏了」。
    """
    try:
        return is_stacked({}, os.path.basename(str(path or "")))
    except Exception:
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
            # v3.1.76：后期工作目录不当素材 —— 探设备型号时也不能从 stack/ 里
            # 那个裁切过的成品去读（读到的设备名可能对，但口径应当与扫描一致）。
            dirnames[:] = [d for d in dirnames if not skip_walk_dir(d)]
            for fn in sorted(filenames):
                seen += 1
                if seen > max_items:
                    return ""
                _ext = os.path.splitext(fn)[1].lower()
                if _ext in FITS_EXTS and _ext not in SCAN_SKIP_EXTS:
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


# ★★ v3.1.241（用户 2026-12-15）：「我觉得还要验证拍摄的机器编号」——
#    内容去重（DATE-OBS + 曝光 + 滤镜）在两台同型号望远镜**同一秒**拍同一目标时
#    会误判为同一帧。把**机器编号**也放进键里。
#    Seestar 系列把头写在 `TELESCOP = 'S30 Pro_98a9e244'` —— 型号后面 `_` 接编号
#    （`probe_device_name()` 会把它剥掉只留型号，这里反过来要保留编号）。
_FITS_SERIAL_KEYS = ("SERIAL", "SERIALNUMBER", "SERIAL_NUMBER", "SERIAL_NO",
                     "SERIALNO", "CAMERA_SERIAL", "DEVICE_ID", "DEVICE_SERIAL",
                     "DEVICE_SN", "INSTRUMENT_SERIAL", "INSTSN")
_DEV_ID_TAIL_RE = re.compile(r"[_\-\s]([0-9a-f]{6,}|[0-9]{4,})\s*$", re.I)


def _detect_device_id(cards):
    """这台机器是谁 → 编号串（小写）；读不到返回 `""`（v3.1.241）。

    优先级：
      ① 专用序列号键（`SERIAL` / `SERIALNO` / `CAMERA_SERIAL` / `DEVICE_ID` …）；
      ② 型号字段（`TELESCOP` / `INSTRUME` / `CAMERA`）尾部 `_编号`：
         Seestar 头 `TELESCOP = 'S30 Pro_98a9e244'` → `98a9e244`。
    """
    v = _hdr_str(cards, *_FITS_SERIAL_KEYS).strip()
    if v:
        return v.lower()
    for k in ("TELESCOP", "INSTRUME", "CAMERA"):
        s = _hdr_str(cards, k).strip()
        if not s:
            continue
        m = _DEV_ID_TAIL_RE.search(s)
        if m:
            return m.group(1).lower()
    return ""


# ★★ v3.1.236：`(1)` / `(2)` 这类后缀是 Windows 复制重名文件时自动加的。
#    同一目录里 `X.fit` 与 `X(1).fit` 是**同一帧的两份拷贝**，收帧只留一份。
#    用户 2026-12-14：「素材库里有重复的文件，后来删了，但堆栈累计还含重复帧数」——
#    11-28 那次 1388 条记录里 486 条是已删副本，曝光被按两份累加成了 23 小时。
# ★★ v3.1.240（用户 2026-12-15）：「重复文件有可能不是加了带括号的后缀呢？」
#    —— 副本还会叫 `X - 副本.fit` / `X - 副本 (2).fit` / `X(Copy).fit` / `X_copy.fit`
#    / `X copy.fit`，甚至改名、放到另一个目录。所以这里扩展成
#    `strip_dup_suffix()` 统一剥，另外收帧时再加一层**内容判据**
#    （DATE-OBS + 曝光 + 滤镜，见 `scan_frames` 里的 `_seen_obs`）。
_DUP_TAIL_RE = re.compile(
    r"(?:\s*-\s*副本(?:\s*\(\d+\))?|\s*\(Copy\)(?:\s*\(\d+\))?|_copy|\s+copy)\s*$",
    re.I)
_DUP_NUM_RE = re.compile(r"\(\d+\)\s*$")


def strip_dup_suffix(name):
    """剥掉「复制产生的副本后缀」，用于判两个文件名是不是同一帧（v3.1.240）。

    覆盖：`X(1)`、`X - 副本`、`X - 副本 (2)`、`X(Copy)`、`X_copy`、`X copy`
    （大小写不敏感）。循环剥到不再变化（`X - 副本 (2)` → `X`）。

    ⚠️ 只在「判副本」语境用：本来就有意命名带 `(1)` 的也会被剥（与 236 同口径）。
    """
    stem, ext = os.path.splitext(str(name or ""))
    prev = None
    while stem != prev:
        prev = stem
        stem = _DUP_TAIL_RE.sub("", stem)
        stem = _DUP_NUM_RE.sub("", stem)
    return stem + ext


def _dedup_dir_files(names, exts, dropped=None):
    """同一目录内「同名副本」只留一份（v3.1.236 / 后缀表 v3.240）。

    Args:
        names: 该目录下的文件名列表（不修改原列表）。
        exts: 允许收的扩展名集合。
        dropped: 可选 list —— 追加 `(副本名, 保留名)`（v3.1.242：扫描完提示用）。

    Returns:
        list[str]：去副本后的文件列表。保留**没有副本后缀**的原名优先；
        都带后缀时保留按名排序在前的那份。非素材文件原样附在后面。

    判据只按**文件名**，且只在**同一目录**内做：不同子文件夹里的同名文件可能
    属于不同分组，跨目录合并会把用户的组织方式抹掉。**跨目录**的重复交给
    `scan_frames` 的内容判据（同一帧 DATE-OBS + 曝光 + 滤镜相同）。
    """
    def _ok(n):
        e = os.path.splitext(n)[1].lower()
        return e in exts and e not in SCAN_SKIP_EXTS

    others = [n for n in names if not _ok(n)]
    cands = sorted((n for n in names if _ok(n)),
                   key=lambda n: (strip_dup_suffix(n) != n, n))
    seen, kept, keep_of = set(), [], {}
    for n in cands:
        b = strip_dup_suffix(n).lower()
        if b in seen:
            if dropped is not None:
                dropped.append((n, keep_of.get(b, "")))
            continue
        seen.add(b)
        keep_of[b] = n
        kept.append(n)
    return kept + others


def scan_frames(root, exts=None, on_progress=None, coord_fix=None, dups=None):
    """递归扫描素材目录，识别原始帧并自动分组（已堆栈的忽略）。

    返回 sessions 列表，每个元素结构与 default_session() 兼容，并额外带 `frames`
    逐帧清单（供处理栏目录级继承与列表展开）：
      {id, kind, filter, exposure, count, gain, temp, date, dir, note, frames:[...]}
    分组键 = (所在文件夹, 拍摄日期, 类型, 滤镜, 曝光)（v3.0.59 起加入文件夹，
    旧版不含文件夹，会把不同子文件夹的素材合并）；按 日期→文件夹→类型→滤镜→曝光 排序。

    非 FITS（RAW/PNG/TIFF）没有标准头，类型/滤镜/曝光靠文件名推断，拍摄日期
    退回文件修改时间；FITS 全部走 read_fits_cards 读头。识别不出细节时留空/0，
    不抛异常。

    on_progress（v3.0.61）：可选回调 `on_progress(已扫描文件数, 当前文件名)`，
    每读一帧调一次——界面据此显示扫描进度（此前是静默扫描，用户提过）。

    coord_fix（v3.1.107）：可选 `(dra, ddec)` 或 `{"dra":…, "ddec":…}`，单位角秒，
    含义「帧头坐标比真实图像中心大多少」。传了就在存帧记录前把每帧的
    `ra/dec` 修正掉（见 `apply_coord_fix()`）—— Seestar 的 RA/DEC 是**拍摄时
    输入的计划坐标**，与真实中心有系统性共模偏移，不修正马赛克必错位。

    dups（v3.1.242）：可选 list —— **被判定为重复、没有收进分组的副本**会追加进来，
    每项 `{"copy": 跳过的那份路径, "keep": 保留的那份路径, "why": "同目录副本"|"同内容"}`。
    界面拿它弹「发现重复帧，是否移到回收站」（用户 2026-12-15）。不传则完全按旧行为。

    v3.1.76：**后期工作目录整目录跳过**（`SCAN_SKIP_DIRS`：stack / process /
    aligned / process_files / 旧成品 …），**图片扩展名不收**（`SCAN_SKIP_EXTS`：
    png / jpg / tif …）。判据出口是 `is_ignored_source()`。用户场景：Siril 的
    `stack/` 里 `L_00008.fit` 与真素材 `L_00108.fit` 同一套命名，只看文件名
    永远分不出来，会多出一堆「2 种尺寸」的假帧组。

    v3.1.81：**子文件夹里的外来堆栈成品**（用户：「如果是有单独文件夹里放了一个
    堆栈好的文件，那就把这个堆栈好的拍摄者、堆栈时间也统计进去，帧组也纳入进去」）。
    判据 = 文件在**子文件夹**里（素材根直接摊的不算，用户口径只算单独文件夹的）
    且头里 `STACKCNT/NCOMBINE > 1`（`stack_count_from_cards()`）→ 作为一组单独
    成组：`count` 按头里的帧数算（764）、`exposure` 按单帧曝光算（30s），
    `foreign_stack=True`。这类文件以前要么被 `is_stacked()` 按名字丢掉
    （`Stacked_…` / `stack_…`），要么被当成 1 帧收进来（挂在「add」这种文件夹名下）。
    顺带：扩展名加 `.fz`（Seestar 导出的 fpack 压缩 fits）—— 只加在**项目扫描**
    这里，筛选识别页 / 堆栈页不收。
    """
    if exts is None:
        exts = tuple(SCAN_EXTS) + (".fz",)   # v3.1.81：只项目扫描认 fpack 压缩 fits
    root = (root or "").strip()
    if not root or not os.path.isdir(root):
        return []
    root_norm = os.path.normcase(os.path.abspath(root))
    frames = []
    # v3.1.240：**内容判据**去重（副本不一定带 `(n)` 后缀：也可能是 `- 副本`、
    # `(Copy)`、改过名、或者复制到另一个目录）。同一帧的 DATE-OBS（到秒）+ 曝光 +
    # 滤镜必然相同 —— 按这组键跨目录合并，只留先读到的那份。
    # v3.1.241：键再加**机器编号**；v3.1.242：值改成「保留的路径」，供提示用。
    _seen_obs = {}
    seen = 0
    for dirpath, dirnames, files in os.walk(root):
        # v3.1.76：整目录剪枝 —— 后期工作目录（stack / process / aligned …）里
        # 放的是加工产物，收进来会变成「2 种尺寸」的假帧组，还要用户手动删。
        dirnames[:] = [d for d in dirnames if not skip_walk_dir(d)]
        # v3.1.81：这个目录是不是素材根自己（外来成品只在**子文件夹**里认，
        # 根目录散文件维持原口径 —— 用户 2026-10-22 定的范围）
        in_sub = os.path.normcase(os.path.abspath(dirpath)) != root_norm
        # v3.1.236：先去掉同名副本（`X.fit` 与 `X(1).fit` 只收一份），再进循环 ——
        # 放在读头之前，副本连头都不用读。
        _dropped = []
        files = _dedup_dir_files(files, exts, _dropped)
        if _dropped and dups is not None:
            for _c, _k in _dropped:
                dups.append({"copy": os.path.join(dirpath, _c),
                             "keep": os.path.join(dirpath, _k),
                             "why": t("同目录副本")})
        for fn in files:
            ext = os.path.splitext(fn)[1].lower()
            if ext not in exts or ext in SCAN_SKIP_EXTS:
                continue
            fp = os.path.join(dirpath, fn)
            seen += 1
            if on_progress is not None:
                try:
                    on_progress(seen, fn)
                except Exception:
                    pass
            try:
                cards = read_fits_cards(fp)
            except Exception:
                cards = {}
            base = os.path.splitext(fn)[0]
            # v3.1.81：先认「外来堆栈成品」（子文件夹 + 头里 STACKCNT/NCOMBINE>1）。
            # 命中就收（以前这类文件要么被 is_stacked 按名字丢掉、要么被当 1 帧）；
            # 没命中才走原来的「已堆栈忽略」。
            # ★ v3.1.160：判据从「看名字」改成「看目录 + 看头」。
            #   三个成品目录（`32bit_out` / `16bit_out` / `png_out`）在 walk 阶段
            #   就整目录剪掉了；剩下的子文件夹里，**带 stack 字样的文件一律照收**，
            #   头里有 STACKCNT/NCOMBINE>1 就按外来堆栈成品记帧数。旧口径用
            #   `is_stack_product_file()` 把「本程序自己出的成品」挡在「外来」之外，
            #   于是 `28p/` 里那两张被下面的名字规则丢掉 —— 用户 2026-11-07：
            #   「除了这三个 out 文件夹里的，其他文件夹里的带 stack 的文件还是保留」。
            #   根目录散文件维持原口径（`in_sub=False` → 不进这条，交给下面的
            #   `is_stacked()` 按头/名字忽略）。
            st_n = stack_count_from_cards(cards) if in_sub else 0
            if not st_n and is_stacked(cards, base):
                continue
            if not st_n:
                # v3.1.240：内容判据去重 —— 同一帧（DATE-OBS 到秒 + 曝光 + 滤镜）
                # 跨目录只收一份。不依赖文件名，改名 / `- 副本` / `(Copy)` 都抓得住。
                _obs = _hdr_str(cards, "DATE-OBS", "DATE_OBS").strip().lower()
                if _obs:
                    # v3.1.241：再加**机器编号** —— 两台同型号望远镜同一秒同曝光同
                    # 滤镜拍同一目标时，不加会把其中一台的整批帧当成副本删掉。
                    _dk = (_obs, _detect_exposure(cards, base),
                           str(_detect_filter(cards, base) or "").lower(),
                           _detect_device_id(cards))
                    _prev = _seen_obs.get(_dk)
                    if _prev is not None:
                        if dups is not None:
                            dups.append({"copy": fp, "keep": _prev,
                                         "why": t("同内容")})
                        continue
                    _seen_obs[_dk] = fp
            _pt = pointing_from_cards(cards)   # v3.1.61：坐标随扫描一起存
            # v3.1.107：按项目的共模偏移修正（路线二）。只在扫描时做一次，
            # 之后帧记录就是修正后的值，分组 / 漂移图 / 摘要全部自动一致。
            if coord_fix and _pt[0] is not None:
                _fx, _fy = apply_coord_fix(_pt[0], _pt[1], coord_fix)
                _pt = (_fx, _fy, _pt[2], _pt[3])
            _wh = size_from_cards(cards)       # v3.1.61：画幅也一起存（分组前两级零 IO）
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
                # v3.1.61：**顺手把坐标存下来**（卡片已经在手，零额外读盘）。
                # 以前只存路径，于是每次「重新分组」都要把每一帧的头再读一遍：
                # 7898 帧冷启动 78 秒，界面整段卡死。存了坐标之后，按坐标重新
                # 分组直接算，不再碰硬盘（实测 0.04 秒）。
                "ra": _pt[0], "dec": _pt[1],
                "fov_x": _pt[2], "fov_y": _pt[3],
                "naxis1": _wh[0], "naxis2": _wh[1],
                # v3.1.81：外来堆栈成品在这一个文件里代表的帧数（普通帧=0）
                "stack_n": st_n,
            })
    # v3.0.59：分组键加上「所在文件夹」。
    # 旧版是 (日期, 类型, 滤镜, 曝光)，**不看目录**——于是根目录下不同子文件夹
    # 的素材，只要那四项相同就被合并成一组（用户：子文件夹名字常代表「另一批
    # 素材 / 另一个人拍的」，合并后完全分不出来）。
    # 加上目录后每个子文件夹各自成组；同一文件夹内同晚同参数的多帧照旧正常合并。
    # v3.1.81：键再加「是不是外来堆栈成品」—— 成品组绝不能与同文件夹的普通亮帧
    # 混编（一个文件代表几百帧，混进去统计就乱了）。
    groups = {}
    for f in frames:
        key = (os.path.dirname(f["path"]), f["date"], f["kind"],
               f["filter"], f["exposure"], bool(f.get("stack_n")))
        groups.setdefault(key, []).append(f)
    sessions = []
    for (folder, date, kind, filt, exp, is_foreign), fr in groups.items():
        fr_sorted = sorted(fr, key=lambda x: x["path"])
        if is_foreign:
            # 外来成品：count 不是「文件数」，是头里写着的帧数总和
            # （764 帧的堆栈成品 + 755 帧的 = 1519）。
            # ★ v3.1.233：**同一份堆栈的多种输出只算一次** —— `xxx.fits` /
            #   `xxx_16bit.fits` / `xxx_32bit.fits` 是同一批帧的三个文件
            #   （用户 2026-12-13：M42 的 g2 里 32bit 与 16bit 各 184 帧被加成 368）。
            _by_base = {}
            for x in fr_sorted:
                _b = re.sub(r"(_\d+bit)$", "",
                            os.path.splitext(str(x.get("name") or ""))[0])
                _by_base[_b] = max(_by_base.get(_b, 0),
                                   int(x.get("stack_n") or 1))
            cnt = sum(_by_base.values())
        else:
            cnt = len(fr_sorted)
        sess = {
            "id": "s%s_%d" % (int(time.time()), len(sessions)),
            "kind": kind, "filter": filt, "exposure": exp,
            "count": cnt,
            "gain": fr_sorted[0]["gain"], "temp": fr_sorted[0]["temp"],
            "date": date, "dir": folder, "note": "",
            "frames": [{"path": x["path"], "name": x["name"], "kind": x["kind"],
                        "filter": x["filter"], "exposure": x["exposure"],
                        "date": x["date"], "gain": x["gain"], "temp": x["temp"],
                        "ra": x["ra"], "dec": x["dec"],
                        "fov_x": x["fov_x"], "fov_y": x["fov_y"],
                        "naxis1": x["naxis1"], "naxis2": x["naxis2"],
                        "stack_n": x.get("stack_n") or 0}
                       for x in fr_sorted],
        }
        if is_foreign:
            sess["foreign_stack"] = True
        sessions.append(sess)
    sessions.sort(key=lambda s: (s["date"], s["dir"], s["kind"],
                                 s["filter"], s["exposure"]))
    return sessions
