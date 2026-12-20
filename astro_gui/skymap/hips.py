# -*- coding: utf-8 -*-
"""HiPS 巡天瓦片客户端 —— 星图底图（DSS2 彩色）的下载 / 缓存 / 重采样。

替代原 QtWebEngine 里 Aladin Lite 负责的部分：
  · 按视野算 HiPS 层级（order 0~9，瓦片 512×512 JPEG）
  · 后台并发下载（QThreadPool，4 路），内存 LRU + 磁盘缓存（config_dir/skymap_hips）
  · 屏幕像素 → 天球坐标 → HEALPix 像素 → 瓦片像素（实测排列：行 = fx、列 = fy）

瓦片地址规则（China-VO 节点实测可用）：
    {base}/Norder{order}/Dir{(ipix//10000)*10000}/Npix{ipix}.jpg

高级瓦片缺失（404，巡天本身有空洞）时，会拿低层级祖先瓦片裁出对应象限顶上。
"""

import os
import time
import urllib.request
from collections import OrderedDict

import numpy as np
from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal

import project_model as pm
from . import healpix as hpx
from .projection import TanView

TILE = 512
MAX_ORDER = 9
CACHE_DIR_NAME = "skymap_hips"
CACHE_MAX_BYTES = 400 * 1024 * 1024
MEM_MAX_TILES = 128
PAL_MAX_TILES = 64        # 每个层级常驻调色板槽位（一次重采样直接向量查表）
PAL_KEEP_ORDERS = 2       # 最多留几套层级调色板（切层级淘汰最旧的，按需从内存重建）
HTTP_TIMEOUT = 20
FAIL_COOLDOWN = 30.0
_UA = "Mozilla/5.0 (AstroImageFilter skymap)"

# HiPS 规范：order k 的瓦片像素角尺度 = sqrt(4π / (12 * (512 * 2^k)^2)) rad
_ORDER_SCALE_DEG = [
    float(np.degrees(np.sqrt(4.0 * np.pi / (12.0 * (TILE * (2 ** k)) ** 2))))
    for k in range(MAX_ORDER + 1)
]


def choose_order(fov_deg, width_px):
    """按屏幕像素尺度选 HiPS 层级：瓦片像素不粗于屏幕像素的最小层级。"""
    dpp = float(fov_deg) / max(1.0, float(width_px))
    for k, sc in enumerate(_ORDER_SCALE_DEG):
        if sc <= dpp:
            return k
    return MAX_ORDER


def tile_url(base, order, ipix):
    d = (int(ipix) // 10000) * 10000
    return "%s/Norder%d/Dir%d/Npix%d.jpg" % (str(base).rstrip("/"), int(order), d, int(ipix))


def disk_root():
    return os.path.join(pm.config_dir(), CACHE_DIR_NAME)


def _disk_path(order, ipix):
    d = (int(ipix) // 10000) * 10000
    return os.path.join(disk_root(), "Norder%d" % int(order), "Dir%d" % d,
                        "Npix%d.jpg" % int(ipix))


def _decode(path):
    """文件 → (512,512,3) uint8。失败返回 None。"""
    try:
        from PIL import Image
        with Image.open(path) as im:
            im = im.convert("RGB")
            if im.size != (TILE, TILE):
                im = im.resize((TILE, TILE), Image.BILINEAR)
            return np.ascontiguousarray(np.asarray(im, dtype=np.uint8))
    except Exception:
        return None


class _Sig(QObject):
    ready = Signal(int, int)         # (order, ipix) 已下载并落盘
    failed = Signal(int, int)


class _Job(QRunnable):
    def __init__(self, url, path, order, ipix, sig):
        super().__init__()
        self._url = url
        self._path = path
        self._order = int(order)
        self._ipix = int(ipix)
        self._sig = sig
        self.setAutoDelete(True)

    def run(self):
        tmp = "%s.tmp%d" % (self._path, os.getpid() % 100000)
        try:
            folder = os.path.dirname(self._path)
            os.makedirs(folder, exist_ok=True)
            req = urllib.request.Request(self._url, headers={"User-Agent": _UA})
            with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT) as r:
                data = r.read()
                status = getattr(r, "status", 200)
            if status != 200 or len(data) < 200:
                raise IOError("bad response")
            with open(tmp, "wb") as f:
                f.write(data)
            os.replace(tmp, self._path)
            self._sig.ready.emit(self._order, self._ipix)
        except Exception:
            try:
                os.remove(tmp)
            except OSError:
                pass
            try:
                self._sig.failed.emit(self._order, self._ipix)
            except RuntimeError:
                pass


class _PruneJob(QRunnable):
    """磁盘缓存超过上限时删最旧的瓦片（后台跑，不挡界面）。"""

    def __init__(self, root, max_bytes):
        super().__init__()
        self._root = root
        self._max = int(max_bytes)
        self.setAutoDelete(True)

    def run(self):
        try:
            items = []
            total = 0
            for base, _dirs, files in os.walk(self._root):
                for fn in files:
                    if not fn.endswith(".jpg"):
                        continue
                    p = os.path.join(base, fn)
                    try:
                        st = os.stat(p)
                    except OSError:
                        continue
                    items.append((st.st_mtime, st.st_size, p))
                    total += st.st_size
            if total <= self._max:
                return
            target = int(self._max * 0.8)
            items.sort()
            for _m, sz, p in items:
                if total <= target:
                    break
                try:
                    os.remove(p)
                    total -= sz
                except OSError:
                    pass
        except Exception:
            pass


class HipsClient(QObject):
    """瓦片缓存 + 下载调度。只做主线程内的状态维护；网络在后台线程。"""

    changed = Signal()               # 内存里多了瓦片（画布该重画）

    def __init__(self, base_url, parent=None):
        super().__init__(parent)
        self._base = str(base_url).rstrip("/")
        self._mem = OrderedDict()        # (order, ipix) -> ndarray(512,512,3)
        self._tables = OrderedDict()     # order -> 调色板（lut + pal 连续内存）
        self._pending = set()
        self._cool = {}                  # key -> 解禁时间戳
        self._sig = _Sig(self)
        self._sig.ready.connect(self._on_ready)
        self._sig.failed.connect(self._on_failed)
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(4)
        self._done_count = 0
        self._last_prune = 0.0
        self.version = 0

    # ------------------------------------------------------------ 内存缓存
    def get(self, order, ipix):
        key = (int(order), int(ipix))
        arr = self._mem.get(key)
        if arr is not None:
            self._mem.move_to_end(key)
        return arr

    def _remember(self, order, ipix, arr):
        key = (int(order), int(ipix))
        self._mem[key] = arr
        self._mem.move_to_end(key)
        while len(self._mem) > MEM_MAX_TILES:
            self._mem.popitem(last=False)
        t = self._tables.get(int(order))
        if t is not None:
            if t["lut"][int(ipix)] < 0 and t["n"] >= PAL_MAX_TILES:
                self._rebuild_table(int(order))
            elif t["lut"][int(ipix)] < 0:
                self._table_add(t, int(ipix), arr)
        self.version += 1

    # ------------------------------------------------------------ 调色板（gather 用）
    @staticmethod
    def _new_table(order):
        ntot = 12 * (4 ** int(order))
        pal = np.zeros((PAL_MAX_TILES, TILE, TILE, 3), dtype=np.uint8)
        return {"lut": np.full(ntot, -1, dtype=np.int32), "pal": pal,
                "flat": pal.reshape(-1, 3), "n": 0}

    @staticmethod
    def _table_add(t, ipix, arr):
        if t["lut"][ipix] >= 0 or t["n"] >= PAL_MAX_TILES:
            return
        slot = t["n"]
        t["n"] = slot + 1
        t["lut"][ipix] = slot
        t["pal"][slot] = arr

    def _rebuild_table(self, order):
        t = self._new_table(order)
        for (o, ip), arr in self._mem.items():
            if o == int(order):
                self._table_add(t, int(ip), arr)
        self._tables[int(order)] = t
        return t

    def _table_for(self, order):
        order = int(order)
        t = self._tables.get(order)
        if t is not None:
            self._tables.move_to_end(order)
            return t
        t = self._rebuild_table(order)
        while len(self._tables) > PAL_KEEP_ORDERS:
            self._tables.popitem(last=False)
        return t

    # ------------------------------------------------------------ 请求入口
    def ensure(self, order, tiles):
        """保证这些瓦片最终会到内存里（命中内存/磁盘就立即加载，否则排队下载）。"""
        now = time.time()
        added = False
        for ip in tiles:
            key = (int(order), int(ip))
            if key in self._mem or key in self._pending:
                continue
            if now < self._cool.get(key, 0.0):
                continue
            p = _disk_path(order, ip)
            if os.path.isfile(p):
                arr = _decode(p)
                if arr is not None:
                    self._remember(order, ip, arr)
                    added = True
                    continue
                try:
                    os.remove(p)
                except OSError:
                    pass
            self._pending.add(key)
            self._pool.start(_Job(tile_url(self._base, order, ip), p, order, ip, self._sig))
        if added:
            self.changed.emit()

    def _on_ready(self, order, ipix):
        key = (int(order), int(ipix))
        self._pending.discard(key)
        arr = _decode(_disk_path(order, ipix))
        if arr is not None:
            self._remember(order, ipix, arr)
            self._done_count += 1
            self._maybe_prune()
            self.changed.emit()
        else:
            self._cool[key] = time.time() + FAIL_COOLDOWN

    def _on_failed(self, order, ipix):
        key = (int(order), int(ipix))
        self._pending.discard(key)
        self._cool[key] = time.time() + FAIL_COOLDOWN
        # 高级瓦片缺失 → 用低层级祖先瓦片裁出对应象限顶上（画面不留黑洞）
        if int(order) > 0 and self._synth_from_ancestor(int(order), int(ipix)):
            self.changed.emit()

    def _synth_from_ancestor(self, order, ipix):
        for ao in range(order - 1, -1, -1):
            delta = order - ao
            ap = ipix >> (2 * delta)
            arr = self.get(ao, ap)
            if arr is None:
                p = _disk_path(ao, ap)
                if os.path.isfile(p):
                    arr = _decode(p)
            if arr is None:
                continue
            cur = arr
            for lv in range(delta - 1, -1, -1):
                q = (ipix >> (2 * lv)) & 3
                r0 = (q & 1) * 256
                c0 = ((q >> 1) & 1) * 256
                cur = cur[r0:r0 + 256, c0:c0 + 256]
                cur = np.repeat(np.repeat(cur, 2, axis=0), 2, axis=1)
            self._remember(order, ipix, np.ascontiguousarray(cur))
            return True
        return False

    def _maybe_prune(self):
        now = time.time()
        if self._done_count % 200 == 0 and now - self._last_prune > 300:
            self._last_prune = now
            self._pool.start(_PruneJob(disk_root(), CACHE_MAX_BYTES))

    # ------------------------------------------------------------ 可见瓦片
    def visible_tiles(self, view, order, step=24.0):
        """当前视野覆盖到的 NESTED 瓦片号集合（粗采样即可：瓦片在屏上 ≥256px）。"""
        W, H = view.w, view.h
        xs = np.arange(step * 0.5, W, step, dtype=np.float64)
        ys = np.arange(step * 0.5, H, step, dtype=np.float64)
        if xs.size == 0:
            xs = np.array([W * 0.5])
        if ys.size == 0:
            ys = np.array([H * 0.5])
        ra, dec = view.pix2world(xs[None, :], ys[:, None])
        ip = hpx.ang2pix_nest(ra, dec, order)
        return [int(v) for v in np.unique(ip)]

    # ------------------------------------------------------------ 重采样
    def render(self, view, order, step, upsample=True):
        """屏幕全幅底图 → uint8 (H, W, 3)；upsample=False 时只返回粗采样小块 (ny,nx,3)。

        step=采样步长（拖动时粗采样 4~7），交由 QPainter 用最近邻放大更省（省掉
        numpy 的整幅放大拷贝）。

        快路径：float32 反投影 + 查表 HEALPix + 调色板一次向量 gather（1600×950
        全分辨率约 180ms，拖动粗采样约 15ms；结果与逐瓦片 mask 循环逐像素一致）。
        """
        W, H = view.w, view.h
        f32 = np.float32
        xs = np.arange(0, W, step, dtype=f32) + f32(step * 0.5)
        ys = np.arange(0, H, step, dtype=f32) + f32(step * 0.5)
        phi, z = view.pix2world_rad_z(xs[None, :], ys[:, None])
        ip, fx, fy = hpx.ang2pix_nest_radz(phi, z, order, local=True)
        row = (fx * f32(TILE)).astype(np.int32)
        np.minimum(row, TILE - 1, out=row)
        col = (fy * f32(TILE)).astype(np.int32)
        np.minimum(col, TILE - 1, out=col)
        t = self._table_for(order)
        slot = t["lut"][ip]
        bad = slot < 0
        flat = slot * (TILE * TILE) + row * TILE + col
        if bad.any():
            flat[bad] = 0
        out = t["flat"][flat]
        if bad.any():
            out[bad] = 0
        if step > 1 and upsample:
            # 最近邻放大到整幅（严格补齐到 H×W，别让 QImage 尺寸和缓冲对不上）
            ny, nx = out.shape[0], out.shape[1]
            yi = np.minimum(np.arange(H, dtype=np.int32) // step, ny - 1)
            xi = np.minimum(np.arange(W, dtype=np.int32) // step, nx - 1)
            out = out[yi][:, xi]
        return np.ascontiguousarray(out)
