# -*- coding: utf-8 -*-
"""_selftest_3054_coverquality.py —— v3.0.54「封面清晰度」护栏（离屏 Qt）。

用户反馈「项目封面分辨率很低」。根因是**尺寸**不是压缩：落盘/缓存目标一直写死
240×320，而那只是布局基准；中心卡按 k=min(2.0, h/560) 放大后 4K 全屏要 480×640，
240×320 等于放大 2 倍（实测锐度 4.6 vs 480×640 的 223）。

覆盖：
  §1 常量：落盘 480×640、图源与数据层同值、q92、缓存上限 32；
  §2 反向断言：布局基准 COVER_W/COVER_H 仍是 240×320（改了会撑坏版式）；
  §3 三处尺寸必须一致（缓存查询 / 入队键 / worker 生成），否则缓存永不命中；
  §4 jpeg_size() 纯 Python 解析正确（数据层不许依赖 Qt）；
  §5 cover_file_valid()：旧 240×320 失效 / 新 480×640 有效 / 缺失失效 / 非 JPEG 保守有效；
  §6 build_cover_file() 产出确实是 480×640；
  §7 库页首次 refresh 会补建尺寸不足的旧封面；
  §8 清晰度实测：480×640 图源放大后的锐度显著高于 240×320。
"""
import atexit
import inspect
import os
import shutil
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_TMP = tempfile.mkdtemp(prefix="ast3054_")
os.environ["ASTRO_FILTER_CONFIG_DIR"] = _TMP
atexit.register(lambda: shutil.rmtree(_TMP, ignore_errors=True))

from PySide6.QtGui import QImage                      # noqa: E402
from PySide6.QtWidgets import QApplication            # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import project_lib_qt as pl                           # noqa: E402
import project_model as pm                            # noqa: E402

_ok = 0
_all = 0


def chk(name, cond, detail=""):
    global _ok, _all
    _all += 1
    if cond:
        _ok += 1
        print("  ok %2d  %s" % (_all, name))
    else:
        print("  FAIL   %s   %s" % (name, detail))


def _src(path, w=1600, h=1200):
    """造一张有细节的模拟成片（暗场 + 星点 + 噪点）。"""
    try:
        import numpy as np
        rng = np.random.default_rng(3)
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        base = 20.0 + 45.0 * np.exp(-(((xx - w / 2) / (w / 2.4)) ** 2 +
                                      ((yy - h / 2) / (h / 2.4)) ** 2))
        a = np.clip(base + rng.normal(0, 7, (h, w)) + rng.normal(0, 30, (h, w)) *
                    (rng.random((h, w)) < 0.0015), 0, 255).astype(np.uint8)
        QImage(a.data, w, h, w, QImage.Format_Grayscale8).convertToFormat(
            QImage.Format_RGB888).save(path, "JPG", 95)
    except Exception:
        im = QImage(w, h, QImage.Format_RGB888)
        im.fill(60)
        im.save(path, "JPG", 95)
    return path


def _sharp(im):
    """拉普拉斯方差：越大越锐（放大糊化会显著下降）。"""
    try:
        import numpy as np
    except Exception:
        return 0.0
    a = im.convertToFormat(QImage.Format_Grayscale8)
    bw, bh = a.width(), a.height()
    if bw < 3 or bh < 3:
        return 0.0
    arr = np.frombuffer(bytes(a.constBits()), dtype=np.uint8).reshape(bh, bw).astype(np.float32)
    lap = (arr[:-2, 1:-1] + arr[2:, 1:-1] + arr[1:-1, :-2] + arr[1:-1, 2:]
           - 4.0 * arr[1:-1, 1:-1])
    return float(lap.var())


def main():
    app = QApplication.instance() or QApplication([])
    L = pl.ProjectLibraryPage
    src = _src(os.path.join(_TMP, "src.jpg"))

    print("== 1. 常量：落盘与图源都提到 480×640 ==")
    chk("pm.COVER_FILE_W = 480", pm.COVER_FILE_W == 480, str(pm.COVER_FILE_W))
    chk("pm.COVER_FILE_H = 640", pm.COVER_FILE_H == 640, str(pm.COVER_FILE_H))
    chk("pl.COVER_SRC_W = 480", pl.COVER_SRC_W == 480, str(pl.COVER_SRC_W))
    chk("pl.COVER_SRC_H = 640", pl.COVER_SRC_H == 640, str(pl.COVER_SRC_H))
    chk("图源与数据层同值（不会两处打架）",
        (pl.COVER_SRC_W, pl.COVER_SRC_H) == (pm.COVER_FILE_W, pm.COVER_FILE_H))
    chk("COVER_FILE_QUALITY = 92", pl.COVER_FILE_QUALITY == 92, str(pl.COVER_FILE_QUALITY))
    chk("_COVER_CACHE_MAX = 32", pl._COVER_CACHE_MAX == 32, str(pl._COVER_CACHE_MAX))

    print("== 2. 反向断言：布局基准没被污染 ==")
    chk("COVER_W 仍是 240（卡间距/焦距/minHeight 的基准）", pl.COVER_W == 240, str(pl.COVER_W))
    chk("COVER_H 仍是 320", pl.COVER_H == 320, str(pl.COVER_H))
    chk("图源与布局基准确已分离", (pl.COVER_SRC_W, pl.COVER_SRC_H) != (pl.COVER_W, pl.COVER_H))

    print("== 3. 三处尺寸必须一致（否则缓存永不命中）==")
    s_cached = inspect.getsource(pl.cover_pixmap_cached)
    s_req = inspect.getsource(pl.cover_request)
    s_run = inspect.getsource(pl._CoverWorker.run)
    chk("cover_pixmap_cached 默认用 COVER_SRC", "w=COVER_SRC_W, h=COVER_SRC_H" in s_cached)
    chk("cover_request 键用 COVER_SRC", "_cover_cache_key(proj, COVER_SRC_W, COVER_SRC_H)" in s_req)
    chk("worker 生成用 COVER_SRC", "_cover_image_uncached(proj, COVER_SRC_W, COVER_SRC_H)" in s_run)
    proj0 = {"id": "t1", "name": "测试", "modified": "2026-01-01 00:00", "cover": src}
    k1 = pl._cover_cache_key(proj0, pl.COVER_SRC_W, pl.COVER_SRC_H)
    k2 = pl._cover_cache_key(proj0, pl.COVER_W, pl.COVER_H)
    chk("两种尺寸的缓存键不同（旧键不会误命中）", k1 != k2)

    print("== 4. jpeg_size() 纯 Python 解析（数据层不依赖 Qt）==")
    p240 = os.path.join(_TMP, "small.jpg")
    p480 = os.path.join(_TMP, "big.jpg")
    QImage(240, 320, QImage.Format_RGB888).fill(80)
    im_s = QImage(240, 320, QImage.Format_RGB888)
    im_s.fill(80)
    im_s.save(p240, "JPG", 92)
    im_b = QImage(480, 640, QImage.Format_RGB888)
    im_b.fill(80)
    im_b.save(p480, "JPG", 92)
    chk("240×320 解析正确", pm.jpeg_size(p240) == (240, 320), str(pm.jpeg_size(p240)))
    chk("480×640 解析正确", pm.jpeg_size(p480) == (480, 640), str(pm.jpeg_size(p480)))
    chk("源图解析正确", pm.jpeg_size(src) == (1600, 1200), str(pm.jpeg_size(src)))
    txt_f = os.path.join(_TMP, "notjpg.txt")
    open(txt_f, "wb").write(b"hello")
    chk("非 JPEG 返回 (0,0)", pm.jpeg_size(txt_f) == (0, 0), str(pm.jpeg_size(txt_f)))

    print("== 5. cover_file_valid()：旧封面尺寸不足即失效 ==")
    chk("旧 240×320 判失效（触发重建）",
        pm.cover_file_valid({"cover_file": p240}) is False)
    chk("新 480×640 判有效", pm.cover_file_valid({"cover_file": p480}) is True)
    chk("文件不存在判失效", pm.cover_file_valid({"cover_file": ""}) is False)
    chk("路径不存在判失效",
        pm.cover_file_valid({"cover_file": os.path.join(_TMP, "nope.jpg")}) is False)
    chk("非 JPEG 保守判有效（不反复重建）",
        pm.cover_file_valid({"cover_file": txt_f}) is True)
    s_valid = inspect.getsource(pm.cover_file_valid)
    chk("确实做了尺寸校验", "COVER_FILE_W" in s_valid and "jpeg_size" in s_valid)

    print("== 6. build_cover_file() 产出 480×640 ==")
    proj = {"id": "t2", "name": "清晰度测试", "modified": "2026-01-02 00:00",
            "cover": src, "output": {"dir": _TMP}}
    path, origin, err = pl.build_cover_file(proj)
    chk("封面文件已生成", bool(path) and os.path.isfile(path), str((path, err)))
    if path:
        chk("产出尺寸 = 480×640", pm.jpeg_size(path) == (480, 640), str(pm.jpeg_size(path)))
        kb = os.path.getsize(path) / 1024.0
        chk("体积在合理区间（5~120KB）", 5.0 <= kb <= 120.0, "%.1f KB" % kb)
        chk("生成后 cover_file_valid 为真", pm.cover_file_valid({"cover_file": path}) is True)

    print("== 7. 库页首次 refresh 补建旧封面 ==")
    s_ref = inspect.getsource(L.refresh)
    chk("refresh 有一次性封面尺寸检查", "_cover_size_checked" in s_ref)
    chk("检查后调用 cover_file_request 补建", "cover_file_request(_p)" in s_ref)
    chk("判定走 pm.cover_file_valid（含尺寸）", "pm.cover_file_valid(_p)" in s_ref)

    print("== 8. 清晰度实测：放大到中心卡尺寸后 ==")
    im240 = pl._read_image_scaled(src, 240, 320)
    im480 = pl._read_image_scaled(src, 480, 640)
    chk("图源可按 480×640 生成", im480.width() == 480 and im480.height() == 640,
        "%dx%d" % (im480.width(), im480.height()))
    up240 = im240.scaled(480, 640, pl.Qt.KeepAspectRatioByExpanding, pl.Qt.SmoothTransformation)
    s240, s480 = _sharp(up240), _sharp(im480)
    chk("480×640 图源锐度显著高于 240×320 放大（≥3 倍）",
        s480 >= s240 * 3.0, "240→480:%.1f  480 原生:%.1f" % (s240, s480))

    print("3054 coverquality: %d/%d" % (_ok, _all))
    return 0 if _ok == _all else 1


if __name__ == "__main__":
    sys.exit(main())
