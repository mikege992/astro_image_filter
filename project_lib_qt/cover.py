# -*- coding: utf-8 -*-
"""project_lib_qt.cover —— 封面缩略图/封面文件的异步生成、缓存与圆角几何。

（自原单文件 `project_lib_qt.py` 拆分而来；对外接口由包 `__init__` 统一再导出。）

⚠️ 本模块持有若干**模块级可变状态**（`_COVER_QUEUE` / `_COVER_VIEWS` /
`_COVER_FILE_SINKS` …）：其它模块只能用 `.add()/.append()/.clear()` 之类
**原地变更**，不得重新赋值，否则状态会分叉。
"""
from i18n import t  # i18n
import hashlib
import os
import traceback
import weakref
from collections import OrderedDict

from PySide6.QtCore import QRectF, QThread, Qt, Signal
from PySide6.QtGui import (QColor, QImage, QImageReader, QLinearGradient, QPainter,
                           QPainterPath, QPixmap, QRadialGradient)

import project_model as pm
import ui_metrics as M

from .style import COVER_FILE_QUALITY, COVER_H, COVER_SRC_H, COVER_SRC_W, COVER_W

def _cover_note(proj, stack_hours=0.0, with_filters=True):
    """封面下方那行摘要 —— 封面流与平铺的**唯一**出处（v3.0.80 / v3.0.87）。

    格式：`帧数 · 堆栈 x.xh/素材 x.xh [· 滤镜]`。
    v3.0.87（用户）：去掉「素材」「堆栈」两个中文标签，只剩两个累计时间、用 `/`
    分隔，**堆栈在前**；从没堆栈过时堆栈位写 0（如 `212 帧 · 0/4.2h`）—— 留个 0
    是为了说清「这里并排的是两个数」，否则两个时间看着像同一类东西。
    两个时间的口径与库首页信息条 / 详情页**同一份数据**：素材 = 亮帧曝光总和；
    堆栈 = `pm.stack_totals()` 折小时（v3.1.243：以前这里写的是直接读
    stack_result.json 的 stack_seconds，去副本 / 多天区汇总 / 外来兜底都没跟上）。

    `with_filters`：封面流那行在标题带下方铺得开，带滤镜；平铺格子窄，不带。
    """
    st = (proj or {}).get("stats", {}) or {}
    mat = float(st.get("light_hours") or 0.0)
    stk = float(stack_hours or 0.0)
    times = ("%.1fh/%.1fh" % (stk, mat)) if stk > 0 else ("0/%.1fh" % mat)
    bits = [t("%d 帧") % (st.get("light_frames") or 0), times]
    if with_filters:
        bits.append("/".join(st.get("filters", [])[:4]) or t("无滤镜"))
    return " · ".join(bits)


def _placeholder_image(seed_text, w=COVER_W, h=COVER_H):
    """程序化生成星空占位封面（**QImage 版**，v3.0.49：可在后台线程里直接落盘）。

    没有缩略图时用；按项目名取种子，稳定不闪烁。QPixmap 版见下面
    `_placeholder_cover`（绘制路径用，QPixmap 只能主线程建）。
    """
    seed = int(hashlib.md5((seed_text or "astro").encode("utf-8")).hexdigest()[:8], 16)
    rnd_state = seed

    def rnd():
        nonlocal rnd_state
        rnd_state = (1103515245 * rnd_state + 12345) & 0x7FFFFFFF
        return rnd_state / 0x7FFFFFFF

    img = QImage(w, h, QImage.Format_RGB32)
    p = QPainter(img)
    g = QLinearGradient(0, 0, w * 0.6, h)
    hue = seed % 360
    c1 = QColor.fromHsl(hue, 90, 12)
    c2 = QColor.fromHsl((hue + 48) % 360, 80, 6)
    g.setColorAt(0.0, c1)
    g.setColorAt(1.0, c2)
    p.fillRect(0, 0, w, h, g)

    # 星云感：两团柔和辉光
    for _ in range(2):
        cx, cy = rnd() * w, rnd() * h
        r = (0.25 + rnd() * 0.35) * max(w, h)
        rg = QRadialGradient(cx, cy, r)
        cc = QColor.fromHsl((hue + int(rnd() * 120)) % 360, 140, 60)
        rg.setColorAt(0.0, QColor(cc.red(), cc.green(), cc.blue(), 90))
        rg.setColorAt(1.0, QColor(0, 0, 0, 0))
        p.fillRect(0, 0, w, h, rg)

    # 星点
    p.setPen(Qt.NoPen)
    for _ in range(160):
        x, y = rnd() * w, rnd() * h
        r = 0.5 + rnd() * 1.7
        a = 120 + int(rnd() * 135)
        p.setBrush(QColor(255, 255, 255, a))
        p.drawEllipse(QRectF(x, y, r, r))
    p.end()
    return img


def _placeholder_cover(seed_text, w=COVER_W, h=COVER_H):
    """`_placeholder_image` 的 QPixmap 包装（主线程绘制路径用）。"""
    return QPixmap.fromImage(_placeholder_image(seed_text, w, h))


def _read_image_scaled(path, w=COVER_W, h=COVER_H):
    """按**目标尺寸**读位图（v3.0.49）：大图不全解码，让解码器边解边缩。

    45MB 的成片如果先整解再缩，等于把整张图读进内存再丢掉 95%——这正是
    v3.0.42 实测「25 张封面冷生成 7842 ms」的根因。`QImageReader.setScaledSize`
    让 JPEG / PNG 解码器在解码阶段就降采样（Qt 的 JPEG 插件走 IDCT 缩放），
    内存与时间都按目标尺寸算，而不是按原图尺寸算。
    """
    try:
        r = QImageReader(path)
        r.setAutoTransform(True)                 # 尊重 EXIF 方向
        sz = r.size()
        if sz.isValid() and (sz.width() > w * 2 or sz.height() > h * 2):
            r.setScaledSize(sz.scaled(w * 2, h * 2, Qt.KeepAspectRatioByExpanding))
        img = r.read()
        if img.isNull():
            return QImage()
        return _fill_crop(img, w, h)
    except Exception:
        return QImage()


def _fill_crop(pix, w, h):
    """按「保持原比例 + 居中裁切」把图填满 w×h（等价 CSS object-fit: cover）。

    v3.0.34 修：旧实现只做 `KeepAspectRatioByExpanding`，得到的是**一张比目标框
    更大**的图（例如 3:2 横图缩成 480×320），可 `paintEvent` 里又执行
    `drawPixmap(rect, pix, pix.rect())` —— 把整张图塞进 240×320 的框，等于按框的
    比例**再拉伸一次**，任何与封面框 3:4 不同的原图都会被压扁/拉长：

        | 原图比例 | 封面框 3:4 = 0.75 | 形变 |
        |---|---|---|
        | 3:2  = 1.50   | 0.75 | 横向压 50% |
        | 9:16 = 0.5625 | 0.75 | 纵向压 25% |
        | 2:1  = 1.93   | 0.75 | 横向压 61% |

    这里把「缩放」和「裁切」凑齐：先按短边放大到刚好盖住目标框，再从中裁出
    w×h 的正中一块。产出的 pixmap 恒为 w×h，`drawPixmap(rect, pix, ...)` 才不会
    改比例；封面流侧封的横向压缩（`wscale=cos 倾角`）本就该有，不受影响。
    """
    if pix is None or pix.isNull() or w <= 0 or h <= 0:
        return pix
    out = pix.scaled(int(w), int(h), Qt.KeepAspectRatioByExpanding,
                     Qt.SmoothTransformation)
    if out.width() <= w and out.height() <= h:
        return out
    x = max(0, (out.width() - int(w)) // 2)
    y = max(0, (out.height() - int(h)) // 2)
    return out.copy(x, y, int(min(w, out.width())), int(min(h, out.height())))


def _fits_image(path, w=COVER_W, h=COVER_H):
    """`_fits_pixmap` 的 QImage 版（v3.0.43，封面后台生成配套）：可在**后台线程**里调用。

    QPixmap 是屏幕相关资源、只能在 GUI 线程创建，封面要挪到后台就必然先产出
    QImage。`qimg.copy()` 已脱离 numpy 缓冲区，跨线程持有是安全的。
    """
    try:
        import numpy as np
        import astro_stack as astack
        p = {"debayer": True, "bayer_pattern": "auto"}
        hwc, _layout = astack.read_frame_hwc(path, p)
        img8 = astack.stretch_to_8bit(hwc, 0.5, 99.6, 2.5)
        if img8.ndim == 2:                       # 灰度转 RGB
            img8 = np.repeat(img8[:, :, None], 3, axis=2)
        hh, ww = img8.shape[:2]
        qimg = QImage(bytes(np.ascontiguousarray(img8).data),
                      ww, hh, 3 * ww, QImage.Format_RGB888)
        qimg = qimg.copy()                       # 脱离 numpy 缓冲区
        # v3.0.34：缩放到刚好盖住目标框后**居中裁切**（见 _fill_crop）
        return _fill_crop(qimg, w, h)
    except Exception:
        return QImage()


def _fits_pixmap(path, w=COVER_W, h=COVER_H):
    """把单帧 FITS（含 Bayer 原始帧）渲染成封面 QPixmap。

    走堆栈引擎的读帧链路（去马赛克 + 百分位/asinh 拉伸），与筛选页单帧预览同源，
    因此 SeeStar / DWARF 这类输出 Bayer FITS 的智能望远镜文件也能正常显示，
    不会是全黑。引擎只调用不修改（R2）。
    """
    return QPixmap.fromImage(_fits_image(path, w, h))


_COVER_CACHE = OrderedDict()   # (id, modified, cover, out_dir, w, h) -> QPixmap
# v3.1.162：上限 32 → 48，并把「超限整清」换成 LRU 逐条淘汰。
#   整清是硬伤：项目数一旦超过上限（本机 34 个），每加满一次就把**全部**封面扔掉，
#   再画时只剩占位块 —— 用户 2026-11-08 报「平铺时封面不显示」就是这个
#   （离屏复现：34 个项目请求完，缓存里只剩 2 张）。
#   480×640 的 QPixmap 约 1.2MB，48 张约 58MB。
_COVER_CACHE_MAX = 48


def _cover_cache_key(proj, w, h):
    """封面缓存键：项目 id + 修改时间 + 手动封面 + 缩略图（含 mtime/大小）+ 输出目录 + 尺寸。

    带上 modified 是关键——项目一改（保存 / 扫描 / 换封面）键就变、缓存自然失效；
    没改的项目则完全不碰磁盘。旧版每次刷新都对每个项目重扫输出目录 + 逐个
    getmtime，项目一多就卡，这是「返回项目库会卡」的根因之一（v3.0.31）。

    ★ v3.1.228：`cover_file` 也带上 **mtime + 字节数**。用户 2026-12-11 报「蝴蝶
    星云马赛克的封面不显示」：缩略图被重建（同一路径、同名覆盖），而 `cover`
    路径和 modified 都可能没变 → 旧键命中「重建之前那张占位图」，永远灰块。
    stat 一次几十微秒，35 个项目也就一两毫秒。
    """
    _cf = (proj.get("cover_file") or "").strip()
    try:
        _st = os.stat(_cf) if _cf else None
        _cfv = ((_cf, int(_st.st_mtime_ns), int(_st.st_size)) if _st
                else (_cf, 0, 0))
    except OSError:
        _cfv = (_cf, 0, 0)
    return (proj.get("id") or proj.get("name") or "",
            proj.get("modified") or "",
            (proj.get("cover") or "").strip(),
            _cfv,
            ((proj.get("output") or {}).get("dir") or "").strip(),
            int(w), int(h))


def cover_pixmap(proj, w=COVER_W, h=COVER_H):
    """项目封面（v3.0.13 优先级；v3.0.31 加缓存）：

    1. 自动封面：输出目录里最新的**成片导出图**，其次是**堆栈成品 FITS**；
    2. 手动指定：proj["cover"]（支持 png/jpg/tif 等，**也支持单帧 FITS**）；
    3. 都没有 → 程序化星空占位。
    """
    key = _cover_cache_key(proj, w, h)
    hit = _COVER_CACHE.get(key)
    if hit is not None:
        _COVER_CACHE.move_to_end(key)      # 命中即提权（LRU）
        return hit
    pix = _cover_pixmap_uncached(proj, w, h)
    _cover_cache_put(key, pix)
    return pix


def _cover_cache_put(key, pix):
    """写缓存并按 LRU 逐条淘汰（v3.1.162）。

    ⚠️ 被淘汰的 key 必须从 `_COVER_QUEUED` 里摘掉：那个集合是「已请求过」的
    去重标记，不摘的话这张封面再也不会重新生成，会永久停在占位块。
    """
    _COVER_CACHE[key] = pix
    _COVER_CACHE.move_to_end(key)
    while len(_COVER_CACHE) > _COVER_CACHE_MAX:
        old_key, _old = _COVER_CACHE.popitem(last=False)
        _COVER_QUEUED.discard(old_key)


def _fallback_frame(proj):
    """没有成品 / 手动封面时，用**一帧素材**兜底（v3.1.229，用户 2026-12-11）。

    用户：「没有成品图应该用单帧素材兜底」——输出目录什么都没有的项目（或者
    成品被删了的）以前只能显示灰占位，其实项目自己的 light 帧就能当封面。

    选帧顺序：
    ① 对齐表里的参考帧（程序按「星点最多 / 最锐」挑的那帧，质量最有保证）；
    ② 第一张还在盘上的 light 帧。

    Args:
        proj: 项目 dict。

    Returns:
        str：帧路径；一帧都不可用 → `""`。
    """
    ref = ""
    try:
        _amap = pm.read_align_offsets(pm.process_dir_of(proj)) or {}
        ref = str(_amap.get("ref") or "")
    except Exception:
        ref = ""
    first = ""
    for s in (proj.get("sessions") or []):
        if not isinstance(s, dict) or s.get("kind") != "light":
            continue
        for f in (s.get("frames") or []):
            p = (f.get("path") or "").strip() if isinstance(f, dict) else ""
            if not p or not os.path.isfile(p):
                continue
            if not first:
                first = p
            if ref and os.path.basename(p) == ref:
                return p
        if first:
            break                       # 第一组里有可用帧就够了，不扫全部
    return first


def _cover_pixmap_uncached(proj, w, h):
    # v3.0.49：已落盘的封面缩略图优先——它是 240×320 的 JPG，读它等于读一张
    # 十几 KB 的小图，不必再去解码几十 MB 的成片 / FITS（冷启动首屏的主要开销）
    _cf = (proj.get("cover_file") or "").strip()
    if _cf and os.path.isfile(_cf):
        try:
            _pix = QPixmap(_cf)
            if not _pix.isNull():
                return _fill_crop(_pix, w, h)
        except Exception:
            pass
    auto, _origin = pm.auto_cover(proj)
    for path in (auto, (proj.get("cover") or "").strip()):
        if not path or not os.path.isfile(path):
            continue
        ext = os.path.splitext(path)[1].lower()
        try:
            if ext in (".fits", ".fit", ".fts"):
                pix = _fits_pixmap(path, w, h)
            else:
                pix = QPixmap(path)
            if not pix.isNull():
                # v3.0.34：保持原比例填满 + 居中裁切，不再把整张图塞进 3:4 的框
                return _fill_crop(pix, w, h)
        except Exception:
            continue
    # v3.1.229：成品 / 手动封面都没有 → 用一帧素材兜底（用户 2026-12-11）
    _fp = _fallback_frame(proj)
    if _fp:
        try:
            _ext = os.path.splitext(_fp)[1].lower()
            pix = (_fits_pixmap(_fp, w, h)
                   if _ext in (".fits", ".fit", ".fts") else QPixmap(_fp))
            if not pix.isNull():
                return _fill_crop(pix, w, h)
        except Exception:
            pass
    return _placeholder_cover(proj.get("name") or "astro", w, h)


# --------------------------------------------------------------------- #
# v3.0.42：封面后台生成（冷启动首屏不再干等）
# --------------------------------------------------------------------- #
# 实测归因：25 个项目的封面冷生成要 **7842 ms**，其中 99.8% 是「解码大图 +
# 缩放」（源文件 15~45 MB 级），而 `pm.auto_cover()` 找路径只占 12 ms。
# 原先这段全在 `paintEvent` 里同步做——表现就是主界面先空白好几秒才出内容。
#
# 改为：未命中先画占位块，真封面交给**一个**后台线程顺序生成，好了再重画。
#
# 两条硬约束：
#   1. **QPixmap 只能在 GUI 线程创建**（屏幕相关资源）。所以线程里产出
#      QImage，回主线程再 `QPixmap.fromImage` 写入 `_COVER_CACHE`。
#   2. **一个线程串行走完**，不开 N 个线程——封面生成是磁盘 / CPU 密集，
#      并发只会互相抢 IO，总量不变却把界面线程拖得更卡。
#
# `_fill_crop` 只用 isNull / scaled / width / height / copy，QImage 与 QPixmap
# 同名同义，因此可以直接喂 QImage，不必另写一份。

_COVER_PLACEHOLDER = None
# v3.0.53：队列元素为 (seq, cache_key, proj)。**不再按入队顺序消费**——
# 入队顺序 = 绘制顺序 = 「先画远的」，FIFO 的结果就是封面从两侧往中间慢慢填，
# 中间的焦点项目反而最后才出。改为 `_cover_pick()` 每次挑「离当前焦点最近」的。
_COVER_QUEUE = []                  # [(seq, cache_key, proj)] 待生成
_COVER_QUEUED = set()              # 已入队 / 已生成过的 key，防重复排队
_COVER_TRIES = {}                  # v3.1.249：每个 key 实际尝试次数（失败最多重试到 2 次）
_COVER_WORKER = None
_COVER_VIEWS = weakref.WeakSet()   # 需要重画的封面流（弱引用，视图销毁自摘）
_COVER_SEQ = 0                     # 入队序号：同优先级时先到先得


def cover_placeholder(w=COVER_W, h=COVER_H):
    """占位封面（模块级只建一次）：真封面还没生成完之前顶上去。

    返回真实 QPixmap 而非 None，这样 paintEvent 里 `pix.rect()` / `width()` /
    `drawPixmap` 等下游代码一行都不用改。
    """
    global _COVER_PLACEHOLDER
    if _COVER_PLACEHOLDER is None:
        pix = QPixmap(w, h)
        pix.fill(QColor(38, 38, 38))
        _COVER_PLACEHOLDER = pix
    return _COVER_PLACEHOLDER


def cover_pixmap_cached(proj, w=COVER_SRC_W, h=COVER_SRC_H):
    """只查缓存、**绝不生成**：命中返回 QPixmap，未命中返回 None。

    给绘制路径用——绘制里绝不能触发同步解码（那正是卡住首屏的原因）。

    v3.0.54：默认尺寸改为图源尺寸 480×640（`COVER_SRC_W/H`）。绘制时由
    `quadToQuad` 投到卡片 quad 上，卡片只有 240×320×k，多出来的采样密度就是
    清晰度。**必须与 `cover_request()` 用同一个尺寸**，否则缓存永不命中、
    每帧都重复入队。
    """
    key = _cover_cache_key(proj, w, h)
    pix = _COVER_CACHE.get(key)
    if pix is not None:
        _COVER_CACHE.move_to_end(key)      # 正在画它就别淘汰
    return pix


def _cover_image_uncached(proj, w, h):
    """`_cover_pixmap_uncached` 的 QImage 版：可在后台线程调用。

    失败（没素材 / 读不了）返回**空 QImage**，由调用方补程序化占位；v3.0.49 起
    占位可以直接用 `_placeholder_image` 在后台画（QImage 版），不必回主线程。

    v3.0.49：与 `_cover_pixmap_uncached` 一样，优先读已落盘的封面缩略图。
    """
    _cf = (proj.get("cover_file") or "").strip()
    if _cf and os.path.isfile(_cf):
        try:
            _img = QImage(_cf)
            if not _img.isNull():
                return _fill_crop(_img, w, h)
        except Exception:
            pass
    auto, _origin = pm.auto_cover(proj)
    for path in (auto, (proj.get("cover") or "").strip()):
        if not path or not os.path.isfile(path):
            continue
        ext = os.path.splitext(path)[1].lower()
        try:
            if ext in (".fits", ".fit", ".fts"):
                img = _fits_image(path, w, h)
            else:
                img = QImage(path)
            if not img.isNull():
                return _fill_crop(img, w, h)
        except Exception:
            continue
    # v3.1.229：成品 / 手动封面都没有 → 用一帧素材兜底（后台路径，QImage 版）
    _fp = _fallback_frame(proj)
    if _fp:
        try:
            _ext = os.path.splitext(_fp)[1].lower()
            img = (_fits_image(_fp, w, h)
                   if _ext in (".fits", ".fit", ".fts") else QImage(_fp))
            if not img.isNull():
                return _fill_crop(img, w, h)
        except Exception:
            pass
    return QImage()


def _cover_distance(proj, view):
    """proj 距该视图当前焦点有多远（**环形**距离），算不出返回 None。

    封面流是循环翻页的（`_offset` 可越界，`current_index()` 取模），所以距离
    要按环算：正向 d 与绕回去的 n-d 取小的那个。
    """
    try:
        items = view._items
        n = len(items)
        if not n:
            return None
        cur = view.current_index()
        kp = proj.get("id") or proj.get("name")
        idx = None
        for i, q in enumerate(items):
            if q is proj or (q.get("id") or q.get("name")) == kp:
                idx = i
                break
        if idx is None:
            return None
        d = abs(idx - cur) % n
        return min(d, n - d)
    except Exception:
        return None


def _cover_pick():
    """取下一个要生成的封面：**离当前焦点最近的先做**（v3.0.53）。

    返回 (cache_key, proj)；队列空返回 None。

    旧版 `_COVER_QUEUE.pop(0)` 是 FIFO，而入队顺序 = 绘制顺序（远的先画），
    于是封面从两侧往中间填——用户看到的「焦点项目反而最后才出来」就是这个。
    这里改成每次取任务时按环形距离挑最近的：
      · 启动时焦点不动 → 中间那张先出，再一圈圈往两边扩散；
      · 翻页后焦点变了 → 因为距离是**取任务时现算**的，新焦点附近会自动插队，
        不需要回头重排队列。
    没有可用视图（或项目已不在列表里）时退回先到先得。
    """
    if not _COVER_QUEUE:
        return None
    if len(_COVER_QUEUE) == 1:
        return _COVER_QUEUE.pop(0)[1:]
    views = list(_COVER_VIEWS)
    fallback = len(_COVER_QUEUE)          # 算不出距离时的兜底优先级（等同队尾）
    best_j, best_key = 0, None
    for j, item in enumerate(_COVER_QUEUE):
        rank = fallback
        for v in views:
            d = _cover_distance(item[2], v)
            if d is not None:
                rank = d
                break
        key = (rank, item[0])
        if best_key is None or key < best_key:
            best_j, best_key = j, key
    return _COVER_QUEUE.pop(best_j)[1:]


class _CoverWorker(QThread):
    """按优先级消费封面队列（近焦点优先），跑空即退。"""

    done_one = Signal(object, object)      # (cache_key, QImage 或 None)

    def run(self):
        while True:
            picked = _cover_pick()
            if not picked:
                return
            key, proj = picked
            img = _cover_image_uncached(proj, COVER_SRC_W, COVER_SRC_H)
            self.done_one.emit(key, img)


def _start_cover_worker():
    global _COVER_WORKER
    if _COVER_WORKER is not None:
        # ★★ v3.1.249（用户 2026-12-21 截图：启动后很快切平铺，中间 16 格封面永久
        #    灰块）：旧判断是 `isRunning()`——线程刚跑完时 isRunning() 已为 False，
        #    但它算好的封面结果（done_one 队列信号）还排在主线程事件队列里没派发。
        #    此时再调本函数会新建第二个 worker 并覆盖 _COVER_WORKER，旧 worker 被
        #    回收，排队中的 16 个结果直接丢失；对应的 key 又留在 _COVER_QUEUED 里
        #    不会再排队 → 那些格子永远停在占位灰块（切到平铺首次建的 17 个也救不回）。
        #    现在只要协调线程的引用还在就一律不新建；等它跑完，finished 槽
        #    `_on_cover_worker_done` 会把引用清掉并在队列非空时自己拉起下一个。
        return
    w = _CoverWorker()
    w.done_one.connect(_on_cover_ready)
    w.finished.connect(_on_cover_worker_done)
    _COVER_WORKER = w
    w.start()


def _on_cover_ready(key, img):
    """后台生成完一张：转 QPixmap 落缓存，并让所有在场的视图更新。"""
    pix = None
    try:
        if img is not None and not img.isNull():
            pix = QPixmap.fromImage(img)
            _cover_cache_put(key, pix)
            _COVER_TRIES.pop(key, None)     # v3.1.249：成功后清重试计数（被淘汰后还能再排队）
        else:
            # v3.1.249：空图（源临时读不了）不要一直占着 _COVER_QUEUED，允许重试（上限见
            # cover_request 的 _COVER_TRIES）；否则同样会永久停在占位块。
            _COVER_QUEUED.discard(key)
    except Exception:
        traceback.print_exc()
    for v in list(_COVER_VIEWS):
        try:
            # ★★ v3.1.231：平铺视图的封面是 **QListWidgetItem 的 icon**，`update()`
            #   只会让 delegate 重绘、而 delegate 读的还是那颗旧占位 icon ——
            #   以前只能靠 `_tiles_poll` 每 280ms 兜底补，轮询一旦出错/中断，
            #   格子就永久停在灰块（用户 2026-12-12 截图）。这里直接换 icon。
            _fn = getattr(v, "_on_cover_built", None)
            if _fn is not None:
                _fn(key, pix)
            else:
                v.update()
        except Exception:
            traceback.print_exc()


def _on_cover_worker_done():
    global _COVER_WORKER
    _COVER_WORKER = None
    if _COVER_QUEUE:                        # 跑的过程中又排了新任务
        _start_cover_worker()


def cover_request(proj):
    """封面未就绪时调用：入队后台生成并**立即返回**，不阻塞绘制。

    返回 True 表示「已入队，调用方请先画占位」。

    v3.0.53：入队顺序不再决定生成顺序——worker 每次取任务时按「离当前焦点的
    环形距离」挑最近的（见 `_cover_pick`），所以绘制顺序（远的先画）不会再把
    焦点项目排到最后。
    """
    global _COVER_SEQ
    key = _cover_cache_key(proj, COVER_SRC_W, COVER_SRC_H)
    if key in _COVER_CACHE or key in _COVER_QUEUED:
        return False
    if _COVER_TRIES.get(key, 0) >= 2:      # v3.1.249：空图重试上限，避免死循环排队
        return False
    _COVER_TRIES[key] = _COVER_TRIES.get(key, 0) + 1
    _COVER_QUEUED.add(key)
    _COVER_SEQ += 1
    _COVER_QUEUE.append((_COVER_SEQ, key, proj))
    _start_cover_worker()
    return True


# --------------------------------------------------------------------- #
# v3.1.164：屏幕外的封面提前排队（用户 2026-11-08）
# --------------------------------------------------------------------- #
# 「项目多到一屏放不下」时，界面外那些封面也得先备好：不然翻到 / 滚到才现做，
# 会先闪一下占位灰块。这里只负责**入队**，生成仍走上面那一个后台线程，
# `_cover_pick()` 天生「离焦点近的先做」，所以近处先好、远处慢慢补。
#
# 半径刻意压在 `_COVER_CACHE_MAX` 的一半以内：排队太多会互相把对方挤出缓存，
# 等于白做（被淘汰的 key 虽会重新入队，但来回生成只是白烧 CPU）。
_PREFETCH_RADIUS = 16


def cover_prefetch(items, center, radius=None, wrap=True):
    """把 center 附近、还没画到的项目提前排进封面生成队列。

    items  : 当前显示的项目列表（顺序必须与视图一致）
    center : 当前焦点下标
    wrap   : True = 封面流（环形，可绕回）；False = 平铺（有头有尾）
    """
    n = len(items or [])
    if n <= 1:
        return
    r = _PREFETCH_RADIUS if radius is None else int(radius)
    r = max(0, min(r, (_COVER_CACHE_MAX - 1) // 2))
    c = int(center) % n
    for step in range(1, r + 1):
        if wrap and step * 2 >= n:      # 环上已绕满一圈，别再重复排队
            break
        for i in (c - step, c + step):
            if wrap:
                cover_request(items[i % n])
            elif 0 <= i < n:
                cover_request(items[i])


# --------------------------------------------------------------------- #
# v3.0.49：封面缩略图**落盘**（用户：「新建项目流程中实现封面生成与持久化」）
# --------------------------------------------------------------------- #
# 三种来源（手动选择封面 / 自定义封面 / 系统自动匹配）在这里收敛成**一处**：
#   按优先级取源 → 缩到 240×320 → 存 JPG → 路径写回项目记录 `cover_file`。
#
# 两条硬约束：
#   1. **不解大图**：位图走 `_read_image_scaled`（解码器边解边缩），FITS 只取
#      **一张**（`_fits_image`）——绝不遍历 / 解码 / 合成全部帧；
#   2. **不阻塞**：只在后台 `_CoverFileWorker` 里做，一个线程顺序跑 + 按项目 id
#      去重，请求方立即返回——新建项目 / 详情页保存 / 打开详情页都不等它。
#
# 失败一律降级：源缺失 → 画星空占位**也落盘**（保证「始终有封面落库」）；只有
# 目录不可写 / 写失败才把 `cover_file` 留空，原因写进 `cover_error`，**不抛异常**。

_COVER_FILE_QUEUE = []        # [proj] 待生成
_COVER_FILE_QUEUED = set()    # 已入队的项目 id（防重复、防并发）
_COVER_FILE_WORKER = None
_COVER_FILE_SINKS = []        # 生成完的回写出口（项目库页注册）


def build_cover_file(proj, w=pm.COVER_FILE_W, h=pm.COVER_FILE_H):
    """生成封面缩略图文件并落盘，返回 (path, origin, error)。

    同步版（后台线程与自检都用它）。三来源按 `pm.auto_cover` 的优先级取
    （自定义 > 成片导出 > 堆栈成品），都没有就画程序化星空占位——**占位也落盘**，
    于是任何情况下项目都有一张封面文件可显示。
    """
    try:
        if not pm.ensure_cover_dir():
            return "", "", t("封面目录不可用：%s") % pm.cover_dir()
        target = pm.cover_file_path_for(proj)
        src, origin = pm.auto_cover(proj)
        img = QImage()
        if src and os.path.isfile(src):
            ext = os.path.splitext(src)[1].lower()
            if ext in (".fits", ".fit", ".fts"):
                img = _fits_image(src, w, h)          # 只解码这一帧
            else:
                img = _read_image_scaled(src, w, h)   # 解码器直出缩略尺寸
        if not img.isNull():
            if img.save(target, "JPG", COVER_FILE_QUALITY):
                return target, (origin or t("自动封面")), ""
            return "", "", t("封面写入失败：%s") % target
        # 没源 / 源读不出来：默认星空封面照落盘（新建项目最常见的情况）
        img = _placeholder_image((proj or {}).get("name") or "astro", w, h)
        if img.isNull() or not img.save(target, "JPG", COVER_FILE_QUALITY):
            return "", "", t("默认封面生成失败：%s") % target
        err = "" if not src else t("封面源读取失败：%s") % src
        return target, t("默认封面"), err
    except Exception as exc:
        return "", "", t("封面生成异常：%r") % (exc,)


class _CoverFileWorker(QThread):
    """顺序消费封面落盘队列，跑空即退（与 _CoverWorker 同构）。"""

    done_one = Signal(object, object, object, object)  # (proj_id, path, origin, error)

    def run(self):
        while True:
            try:
                proj = _COVER_FILE_QUEUE.pop(0)
            except IndexError:
                return
            pid = (proj or {}).get("id") or ""
            try:
                path, origin, err = build_cover_file(proj)
            except Exception as exc:        # 兜底：绝不让线程死在半路
                path, origin, err = "", "", t("封面生成异常：%r") % (exc,)
            self.done_one.emit(pid, path, origin, err)


def _start_cover_file_worker():
    global _COVER_FILE_WORKER
    if _COVER_FILE_WORKER is not None and _COVER_FILE_WORKER.isRunning():
        return                              # 已有线程在跑，它会自动取走新任务
    w = _CoverFileWorker()
    w.done_one.connect(_on_cover_file_done)
    w.finished.connect(_on_cover_file_worker_done)
    _COVER_FILE_WORKER = w
    w.start()


def _on_cover_file_done(pid, path, origin, err):
    """后台生成完一张：把结果交给所有注册方（项目库页写回记录并落盘）。"""
    for fn in list(_COVER_FILE_SINKS):
        try:
            fn(pid, path, origin, err)
        except Exception:
            traceback.print_exc()


def _on_cover_file_worker_done():
    global _COVER_FILE_WORKER
    _COVER_FILE_WORKER = None
    if _COVER_FILE_QUEUE:                   # 跑的过程中又排了新任务
        _start_cover_file_worker()


def cover_file_request(proj):
    """请求生成封面文件：**入队后立即返回**，不阻塞新建 / 保存 / 打开详情页。

    按项目 id 去重：同一项目在生成完之前重复请求只会排队一次。
    """
    pid = (proj or {}).get("id") or ""
    if not pid or pid in _COVER_FILE_QUEUED:
        return False
    _COVER_FILE_QUEUED.add(pid)
    _COVER_FILE_QUEUE.append(proj)
    _start_cover_file_worker()
    return True


def cover_file_forget(proj):
    """允许该项目下次再生成一次（换封面 / 源变了时用）。"""
    _COVER_FILE_QUEUED.discard((proj or {}).get("id") or "")


# ===================================================================== #
# Cover Flow 浏览控件
# ===================================================================== #
# ===================================================================== #
# 封面圆角路径（v3.0.88）
# ===================================================================== #
_COVER_RPATH_CACHE = {}


def cover_round_path(pix):
    """封面圆角路径 —— **裁切 / 描边 / 倒影三处共用的唯一几何**（v3.0.88/89）。

    两条规则：
    ① 半径 = 封面显示宽度 × `M.COVER_RADIUS_RATIO`（与平铺卡同一血缘）—— 平铺
       封面 150px → 3px、封面流中心卡 240px → 4.8px，两个视图观感一致；越远的
       侧卡按自己的显示宽度自动变小；
    ② **四个角一律圆角**（v3.0.89）：v3.0.88 那版只圆上方两角、下缘直角，用户
       要求「下缘两个直角也一并改为圆角，四个角统一自然」。四角对称还顺带
       解决了一件事 —— 倒影是**上下镜像**的，同一条路径拿来裁倒影即可，圆角
       天然对上，不必再写第二条镜像几何。

    路径建在**源图坐标系**里。调用方在 `setTransform()` 之后 `setClipPath()`，
    圆角便随同一个透视矩阵一起倾斜 —— 得到的是「一张圆角卡片被斜着看」，
    而不是把一个已经变形的圆角硬贴上去。描边则用 `t.map(path)` 投到设备空间
    再描，线宽不受缩放影响（侧卡缩得再小，悬停边也还是 1.5px）。
    """
    key = (pix.width(), pix.height())
    path = _COVER_RPATH_CACHE.get(key)
    if path is not None:
        return path
    w, h = float(pix.width()), float(pix.height())
    r = min(max(1.0, M.COVER_RADIUS_RATIO * w), w / 2.0, h / 2.0)
    path = QPainterPath()
    path.addRoundedRect(QRectF(0.0, 0.0, w, h), r, r)      # 四个角一律圆
    _COVER_RPATH_CACHE[key] = path
    return path
