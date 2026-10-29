# -*- coding: utf-8 -*-
"""缩略图缓存 —— 生成一次、落盘一份、之后直接读。

职责（只做一件事）
------------------
给「一张图 + 一组参数」算出缩略图，并把结果缓存到磁盘。下次同样输入直接读文件，
不再重算。**它不做图像处理的业务逻辑**（拉伸/去马赛克是执行引擎的事），
只负责"拉伸到能看清 + 存起来 + 下次读出来"。

为什么要落盘而不是只放内存
--------------------------
画布上几十个节点、每个节点一张缩略图，全放内存要几百 MB；而且用户关掉程序
再打开，图还得重新生成。落盘之后：
1. 内存里只留最近用到的几张（`_MEM` 是个小 LRU）；
2. 重启后命中磁盘缓存，秒开；
3. 崩溃后不丢，调试时可以直接去看文件。

缓存目录为什么放在主程序配置目录下
----------------------------------
项目里所有用户数据都归 `<配置目录>/AstroImageFilter/`（`project_model.config_dir()`
的口径，含 `ASTRO_FILTER_CONFIG_DIR` 环境变量隔离）。画布模块作为主程序的一部分，
**必须复用这套规则**——否则自检会污染真实用户目录，也违反了项目既有约定。
这里不直接 import `project_model`（会让画布模块反向依赖主程序、破坏可独立运行），
而是**照抄同一套判定逻辑**并加注释说明来源。

缓存键为什么要带参数指纹
------------------------
同一张原图、改了拉伸参数，缩略图必须重新生成。所以键 = 源图路径 + 尺寸 +
参数哈希。只用文件名会让用户改了参数却看到旧图，是最容易被投诉的 bug。

与其它文件的关系
----------------
- 由 `widgets/image_preview.py` 调用（`get_thumbnail()` 拿 QPixmap）；
- 将来 `engine/workflow_engine.py` 执行完节点后，把结果图交给它生成缩略图；
- v0.9.26 起，**彩色 FITS 的读帧与自动拉伸都复用主程序引擎**
  （`astro_stack.read_frame_hwc` / `astro_stack.stretch_to_8bit`），
  本模块不再自己维护这两套口径。

修订记录
--------
v0.9.26  2026-10-12  按用户反馈「加载 FITS 节点预览失败，显示成噪声」：
    ① 新增 `_read_fits_color()`：FITS 先走引擎 `read_frame_hwc()` 要彩色
      （单通道 Bayer 帧按 BAYERPAT 去马赛克），**彩色相机单帧从此显示彩色**，
      灰度相机走原路返回 None 后仍按黑白显示；
    ② 拉伸口径随 `widgets/image_preview.py` 一起切到引擎实现
      （0.5% / 99.6% / asinh 2.5），本模块的调用点无需改动；
    ③ `CACHE_VERSION` 2 → 3，老缩略图全部作废重算。
v0.9.28  2026-10-13  配合画布「首帧预览按节点宽度缩放」：
    ① 新增 `PLACEHOLDER_SIZE`，占位图不再跟着调用方的索图盒子变形
      （盒子改高瘦之后，读不到的素材曾会显示成一条竖长条）；
    ② `CACHE_VERSION` 3 → 4。
v0.9.50  2026-10-29  拉伸口径改成**成品 PNG 那一组**（黑点＝背景中位−2.8σ、
    白点 99.0%、asinh 13），本模块的调用点无需改动；
    ③ `CACHE_VERSION` 4 → 5，否则磁盘里按旧口径拉好的缩略图会继续命中，
    界面看起来"改了没生效"。
"""

import hashlib
import os
import sys

# 缩略图默认尺寸（节点里的显示框是 220-24=196 宽 × 140 高，
# 这里生成 2 倍图，兼顾高分屏清晰度与体积）
THUMB_W = 392
THUMB_H = 280

# 占位图尺寸（v0.9.28）：**与调用方索图的盒子解耦**。
#
# 之前 `generate()` 直接拿调用方给的 `size` 造占位图 —— 于是"读不到的素材"
# 显示出来的假图，比例会跟着调用方的盒子走。画布 v0.9.28 把索图盒子改成了
# 高瘦形（宽 2×、高 4× 内容宽，为的是给竖版素材留足超采样），沿用旧写法
# 会让占位图变成一条竖长条。固定成 392×280（与 `THUMB_W/H` 同值，约 1.4
# 的横构图）之后就与盒子无关了。
PLACEHOLDER_SIZE = (THUMB_W, THUMB_H)

# 内存里最多留几张 QPixmap（每张约 0.44 MB）
MEM_MAX = 24

# 缓存文件格式：PNG（无损、缩略图体积小、Qt 原生支持）
CACHE_EXT = ".png"

# 缓存目录名（放在配置目录下）
CACHE_DIRNAME = "canvas_thumbs"

# 缓存条目上限：超过就先删最旧的（避免无限膨胀）
CACHE_MAX_FILES = 800

# 缓存版本号：改了生成算法（如换了拉伸方式）时 +1，老的缓存自动失效。
# **不要**指望用户手动清缓存。
#
# v2（v0.9.15）：改成"真读源图"（之前是随机占位图）；彩色 FITS 保留颜色
# （之前把通道平均成了灰度）。老缓存必须全部作废。
# v3（v0.9.26）：拉伸改用主程序引擎口径（0.5% / 99.6% / asinh 2.5）；
# 彩色相机单帧（2D uint16 + BAYERPAT）改走引擎去马赛克读帧。
# 两者都会让同一份素材的缩略图与 v2 完全不同，必须作废。
# v4（v0.9.28）：占位图尺寸与调用方索图盒子解耦（`PLACEHOLDER_SIZE`）——
# 同一个盒子键下"读不到的素材"会得到与 v3 不同尺寸的图，作废重算。
# v5（v0.9.50）：自动拉伸口径换成成品 PNG 那一组（见文件头修订记录）——
# 键里不含拉伸参数，不 +1 的话旧口径的缩略图会一直命中，看起来"改了没生效"。
CACHE_VERSION = 5


def config_dir():
    """与 `project_model.config_dir()` / `astro_filter_gui_qt.config_dir()` 同一口径。

    这里独立实现而不 import，是为了让画布模块能脱离主程序独立运行
    （`python canvas_module/main.py`）。三处逻辑必须保持一致：
    环境变量 `ASTRO_FILTER_CONFIG_DIR` 优先，其次按平台取标准配置位置。
    """
    override = os.environ.get("ASTRO_FILTER_CONFIG_DIR")
    if override:
        return override
    if sys.platform == "darwin":
        base = os.path.join(os.path.expanduser("~"), "Library",
                            "Application Support")
    elif sys.platform == "win32":
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
    else:
        base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(
            os.path.expanduser("~"), ".config")
    if not base:
        base = os.path.expanduser("~")
    return os.path.join(base, "AstroImageFilter")


def cache_dir():
    """缩略图缓存目录（不存在则创建）。"""
    d = os.path.join(config_dir(), CACHE_DIRNAME)
    try:
        os.makedirs(d, exist_ok=True)
    except OSError:
        pass
    return d


# --------------------------------------------------------------------------- #
# 缓存键
# --------------------------------------------------------------------------- #
def cache_key(src_path, params=None, size=(THUMB_W, THUMB_H)):
    """算缓存键（文件名，不含目录）。

    组成：源图路径 + 目标尺寸 + 参数指纹 + 缓存版本。
    源图还会带上 mtime —— 用户重新处理出同名文件时，图变了缓存必须失效。
    """
    parts = [str(src_path or ""), "%dx%d" % (size[0], size[1])]
    try:
        if src_path and os.path.exists(src_path):
            parts.append("%.0f" % os.path.getmtime(src_path))
    except OSError:
        pass
    # 参数指纹：按键排序后拼接，保证同一组参数顺序不同也算同一个键
    if params:
        try:
            items = sorted((str(k), repr(v)) for k, v in dict(params).items())
            parts.append("|".join("%s=%s" % kv for kv in items))
        except Exception:
            parts.append(repr(params))
    parts.append("v%d" % CACHE_VERSION)
    raw = "\x1f".join(parts)
    return hashlib.sha1(raw.encode("utf-8", "replace")).hexdigest() + CACHE_EXT


def cache_path(src_path, params=None, size=(THUMB_W, THUMB_H)):
    return os.path.join(cache_dir(), cache_key(src_path, params, size))


# --------------------------------------------------------------------------- #
# 内存 LRU
# --------------------------------------------------------------------------- #
_MEM = {}          # key -> QPixmap
_MEM_ORDER = []    # 最近使用顺序（末尾最新）


def _mem_get(key):
    if key in _MEM:
        try:
            _MEM_ORDER.remove(key)
        except ValueError:
            pass
        _MEM_ORDER.append(key)
        return _MEM[key]
    return None


def _mem_put(key, pix):
    _MEM[key] = pix
    try:
        _MEM_ORDER.remove(key)
    except ValueError:
        pass
    _MEM_ORDER.append(key)
    while len(_MEM_ORDER) > MEM_MAX:
        old = _MEM_ORDER.pop(0)
        _MEM.pop(old, None)


def clear_memory():
    """清空内存缓存（测试用；正常使用不需要）。"""
    _MEM.clear()
    del _MEM_ORDER[:]


# --------------------------------------------------------------------------- #
# 生成：占位图 / 真图
# --------------------------------------------------------------------------- #
def make_placeholder(width=THUMB_W, height=THUMB_H, seed=0, label=""):
    """生成一张"星空感"的占位图（阶段五/六还没有执行引擎时的临时图）。

    为什么要有占位图：本阶段的目标是打通「生成 → 拉伸 → 显示 → 缓存」这条链路，
    真实图像要等执行引擎（siril）接上。占位图让链路可以独立验证，
    而且**每张带不同的星点分布**，一眼能看出缓存有没有串号。

    用 `numpy` 而不是逐像素画：几千个星点逐像素会慢到卡界面。
    """
    from PySide6.QtGui import QImage, QPixmap
    import numpy as np

    rng = np.random.default_rng(seed)

    # 底色：深空渐变（上暗下略亮，模拟天光梯度）
    yy = np.linspace(0.0, 1.0, height, dtype=np.float32)[:, None]
    bg = 8.0 + 14.0 * yy + 6.0 * rng.standard_normal((height, width)).astype(np.float32)

    # 星点：随机位置撒高斯亮点，尺寸/亮度都随机
    n_star = 260
    xs = rng.integers(0, width, n_star)
    ys = rng.integers(0, height, n_star)
    bright = rng.uniform(40.0, 255.0, n_star)

    # 用散点累加代替逐星画圆：先把亮度写到对应像素，再用盒式模糊"晕开"
    star_layer = np.zeros((height, width), dtype=np.float32)
    star_layer[ys, xs] = bright

    # 简易 3x3 两遍模糊，得到柔和光斑（纯 numpy，不依赖 scipy）
    def _blur(a):
        out = a.copy()
        out[1:, :] += a[:-1, :]
        out[:-1, :] += a[1:, :]
        out[:, 1:] += a[:, :-1]
        out[:, :-1] += a[:, 1:]
        return out / 5.0
    glow = _blur(_blur(star_layer))

    # 合成 + 轻微噪声，最后转 8bit 灰度
    img = bg + star_layer + glow * 1.4
    img = np.clip(img, 0.0, 255.0).astype(np.uint8)

    # 灰度 → RGB（QImage 用 Format_Grayscale8 更快，但统一成 RGB32 便于下方画文字）
    rgb = np.repeat(img[:, :, None], 3, axis=2)
    rgb = np.ascontiguousarray(rgb)

    qi = QImage(rgb.data, width, height, width * 3, QImage.Format_RGB888)
    # QImage 不持有 numpy 内存，必须 copy 出来，否则 numpy 数组回收后图会花
    qi = qi.copy()
    return QPixmap.fromImage(qi)


# --------------------------------------------------------------------------- #
# 真图：读源图 → 抽稀 → 自动拉伸 → 按比例缩进盒子
# --------------------------------------------------------------------------- #
# 源图可能很大（Seestar 单帧 3840×2160 ≈ 830 万像素）。自动拉伸要算分位数
# （等价于排序），全量排一次要几百毫秒 —— 缩略图用不着那个精度，先等间隔
# 抽稀到 ~40 万像素再算，快一个数量级、肉眼看不出差别。
MAX_SAMPLE_PX = 400000

FITS_EXT = (".fit", ".fits", ".fts")


def _normalize_shape(arr):
    """把数组整成"能直接画"的形状：单色 (H, W)、彩色 (H, W, 3)。

    FITS 存彩色时通道在**最前面**（(3, H, W)），而 Qt 要的是 (H, W, 3)——
    不搬的话整张图会被当成"高只有 3 像素"，画面完全不对。

    **不做灰度化**：彩色素材就该显示彩色（`stretch_to_8bit` 本身支持 3 通道，
    三个通道共用一个拉伸区间）。之前这里把通道平均掉，彩色堆栈在预览里
    成了灰的。
    """
    import numpy as np
    a = np.asarray(arr, dtype=np.float32)
    if a.ndim == 2:
        return a
    if a.ndim > 3:
        return _normalize_shape(a[0])
    # ndim == 3：通道在最前（3 或 4 个）就搬到末尾
    if (a.shape[0] in (3, 4) and a.shape[0] <= a.shape[1]
            and a.shape[0] <= a.shape[2]):
        return np.ascontiguousarray(np.transpose(a, (1, 2, 0)))
    return a


def _read_fits_color(path):
    """走主程序引擎读 FITS → (H, W, 3) float32 彩色；拿不到彩色返回 None。

    **v0.9.26 起，彩色都从这里出。** 调的是主程序引擎的
    `astro_stack.read_frame_hwc()`（`H:\\astro_image_filter\\astro_stack.py`
    第 1096 行）—— 它把单通道 Bayer 原始帧（SeeStar S30 Pro 这类相机的
    2D uint16 + `BAYERPAT=GRBG`）按 BAYERPAT **去马赛克**成 3 通道，
    用的是与主程序成品**同一套通道映射表**（`astro_stack.BAYER2CV`，
    v1.11.0 修正过红蓝序），所以画布看到的颜色与成品一致。

    为什么非走它不可：不去马赛克的话，彩色相机拍的单帧在画布里只能按
    灰度显示，而且 Bayer 网格会加重"一片噪声"的观感 —— 这正是用户
    截图里那个问题的成因之一（另一半是拉伸口径，见 `image_preview.py`）。

    判据用返回形状：灰度相机 / 无 BAYERPAT 时引擎返回 (H,W,1)，
    这里视为"没有彩色信息"返回 None，由调用方退回灰度读取。
    """
    try:
        import astro_stack as astack
    except Exception:                                   # noqa: BLE001
        return None                                     # 引擎不可用 → 退回灰度
    try:
        hwc, _layout = astack.read_frame_hwc(
            str(path), {"debayer": True, "bayer_pattern": "auto"})
    except Exception:                                   # noqa: BLE001
        return None
    import numpy as np
    a = np.asarray(hwc, dtype=np.float32)
    if a.ndim != 3 or a.shape[2] < 3:
        return None
    return a[:, :, :3]


def _read_fits(path):
    """读 FITS → float32（单色 (H,W) 或彩色 (H,W,3)）；读不到返回 None。

    v0.9.26：**先向引擎要彩色**（含 Bayer 去马赛克，见 `_read_fits_color`），
    要不到才退回下面的 astropy 直读 —— 那条路只出灰度，与旧版行为一致。
    这样"彩色相机显示彩色、灰度相机显示黑白"两件事由一个入口统一决定。

    为什么用 astropy 而不是 Qt：Qt 不认识 FITS；而且 16/32 位的线性数据
    必须原样拿到手才能做自动拉伸（先转 8bit 再拉伸就没救了）。
    没装 astropy 时返回 None，由调用方退回占位图。
    """
    color = _read_fits_color(path)
    if color is not None:
        return color

    try:
        from astropy.io import fits
    except ImportError:
        return None
    try:
        with fits.open(str(path), memmap=False) as hdul:
            data = None
            for hdu in hdul:
                d = getattr(hdu, "data", None)
                if d is not None and getattr(d, "ndim", 0) >= 2:
                    data = d
                    break
    except Exception:                                   # noqa: BLE001
        return None
    if data is None:
        return None
    return _normalize_shape(data)


def _read_raster(path):
    """读普通位图（png/jpg/tif…）→ float32 灰度；读不到返回 None。"""
    try:
        from PySide6.QtGui import QImage
        import numpy as np
        img = QImage(str(path))
        if img.isNull():
            return None
        img = img.convertToFormat(QImage.Format_RGB888)
        w, h = img.width(), img.height()
        if w <= 0 or h <= 0:
            return None
        buf = img.constBits()
        a = np.frombuffer(buf, dtype=np.uint8, count=h * img.bytesPerLine())
        a = a.reshape(h, img.bytesPerLine())[:, :w * 3].reshape(h, w, 3)
        return np.asarray(a, dtype=np.float32)
    except Exception:                                   # noqa: BLE001
        return None


def read_source_array(path):
    """源图路径 → float32 数组（单色 (H,W) 或彩色 (H,W,3)）；读不到返回 None。

    FITS 走 astropy，其余交给 Qt 解码；两条路都不行就 None，
    调用方据此退回占位图（界面不白屏，但也绝不把假图当真图用）。
    """
    if not path:
        return None
    ext = os.path.splitext(str(path))[1].lower()
    if ext in FITS_EXT:
        return _read_fits(path)
    return _read_raster(path)


def _downsample(arr, max_px=MAX_SAMPLE_PX):
    """等间隔抽稀到不超过 max_px 个像素（只为提速，不做抗锯齿）。"""
    h, w = arr.shape[:2]
    if h * w <= max_px:
        return arr
    import math
    k = int(math.ceil(math.sqrt(h * w / float(max_px))))
    if k < 2:
        return arr
    return arr[::k, ::k]


def generate_from_source(src_path, size):
    """读源图 → 自动拉伸 → 按比例缩进 `size` 盒子 → QPixmap。

    读不到（路径不存在 / 格式不认识 / 没装 astropy / 文件损坏）返回
    **null QPixmap**，由 `generate()` 决定怎么兜底。

    返回的图**保留源图的宽高比**（用 `KeepAspectRatio` 缩进盒子）——
    调用方靠它反推"该给预览格分配多宽多高"。
    """
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QPixmap
    arr = read_source_array(src_path)
    if arr is None:
        return QPixmap()
    # 拉伸算法与显示层同一份（`widgets/image_preview.py`），避免两处口径不一。
    # 延迟 import：本模块要能脱离 PySide6/numpy 被 import（例如只查缓存键）。
    from ..widgets.image_preview import qimage_from_array, stretch_to_8bit
    img = qimage_from_array(stretch_to_8bit(_downsample(arr)))
    if img.isNull():
        return QPixmap()
    pix = QPixmap.fromImage(img)
    W, H = max(1, int(size[0])), max(1, int(size[1]))
    return pix.scaled(W, H, Qt.KeepAspectRatio, Qt.SmoothTransformation)


def generate(src_path=None, params=None, size=(THUMB_W, THUMB_H), seed=0):
    """生成缩略图。

    v0.9.15 起**真读源图**：FITS 走 astropy、位图走 Qt，自动拉伸后按比例
    缩进 `size` 盒子。

    读不到才退回占位图（`make_placeholder`）—— 这样界面不会白屏；
    但**只要读得到就一定显示真图**，不会再出现"显示的是随机假星空、
    跟素材毫无关系"的情况。

    调用方接口不变（还是 `get_thumbnail(...)` → QPixmap），
    所以 `widgets/` 那边不用改。
    """
    pix = generate_from_source(src_path, size)
    if pix is not None and not pix.isNull():
        return pix
    # 占位图用**固定尺寸**而不是调用方的 `size`（v0.9.28，见 `PLACEHOLDER_SIZE`）
    w, h = PLACEHOLDER_SIZE
    return make_placeholder(w, h, seed=seed)


# --------------------------------------------------------------------------- #
# 对外主入口
# --------------------------------------------------------------------------- #
def get_thumbnail(src_path, params=None, size=(THUMB_W, THUMB_H), seed=0,
                  allow_generate=True):
    """取缩略图（内存 → 磁盘 → 生成）。返回 QPixmap（可能为 null）。

    Args:
        src_path: 源图路径（可为 None，表示"还没有源图"，用占位图）。
        params: 参数字典（参与缓存键；改了参数会重新生成）。
        size: 目标尺寸（宽, 高）。
        seed: 占位图的随机种子（保证同一节点每次生成不同图）。
        allow_generate: 为 False 时只查缓存，不生成（用于"绘制路径上不许解码"
            这种性能铁律场景；当前阶段用不到，留好接口）。
    """
    from PySide6.QtGui import QPixmap

    key = cache_key(src_path, params, size)
    full = os.path.join(cache_dir(), key)

    # 1) 内存
    pix = _mem_get(key)
    if pix is not None:
        return pix

    # 2) 磁盘
    if os.path.exists(full):
        pix = QPixmap(full)
        if not pix.isNull():
            _mem_put(key, pix)
            return pix
        # 文件坏了 → 删掉重来（别让它永久挡住缓存）
        try:
            os.remove(full)
        except OSError:
            pass

    if not allow_generate:
        return QPixmap()

    # 3) 生成 + 落盘
    pix = generate(src_path, params, size, seed=seed)
    if pix is not None and not pix.isNull():
        try:
            pix.save(full, "PNG")
        except Exception:
            pass          # 存不进去不影响显示，静默降级
        _mem_put(key, pix)
    _prune()
    return pix


def _prune():
    """缓存文件超过上限就删最旧的几个。"""
    d = cache_dir()
    try:
        names = [n for n in os.listdir(d) if n.endswith(CACHE_EXT)]
    except OSError:
        return
    if len(names) <= CACHE_MAX_FILES:
        return
    fulls = [os.path.join(d, n) for n in names]
    try:
        fulls.sort(key=lambda p: os.path.getmtime(p))
    except OSError:
        return
    for p in fulls[:len(fulls) - CACHE_MAX_FILES]:
        try:
            os.remove(p)
        except OSError:
            pass


def stats():
    """返回 (内存缓存条数, 磁盘缓存文件数, 缓存目录) —— 供状态栏 / 验证脚本用。"""
    d = cache_dir()
    try:
        n = len([x for x in os.listdir(d) if x.endswith(CACHE_EXT)])
    except OSError:
        n = 0
    return len(_MEM), n, d


def clear_disk():
    """清空磁盘缓存（测试用；正常使用不需要）。"""
    d = cache_dir()
    try:
        for n in os.listdir(d):
            if n.endswith(CACHE_EXT):
                os.remove(os.path.join(d, n))
    except OSError:
        pass
