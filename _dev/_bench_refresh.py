# -*- coding: utf-8 -*-
"""_bench_refresh.py —— 项目库刷新耗时基准（离屏 Qt，只读逻辑）。

造 N 个「有输出目录 + 目录里有成品图」的项目（这是封面色加载最重的场景），
分别测「冷缓存首次刷新」与「热缓存再次刷新」的墙钟耗时，用来判断返回项目库
是否达到「点下去立刻有反应」的体感目标。

用法：python _bench_refresh.py [项目数，默认 30]
"""
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))  # noqa: E402
import atexit
import os
import shutil
import sys
import tempfile
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_TMP = tempfile.mkdtemp(prefix="astbench_")
os.environ["ASTRO_FILTER_CONFIG_DIR"] = _TMP
atexit.register(lambda: shutil.rmtree(_TMP, ignore_errors=True))

from PySide6.QtGui import QColor, QImage  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import project_lib_qt as pl    # noqa: E402
import project_model as pm     # noqa: E402


def main():
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 30
    app = QApplication.instance() or QApplication([])

    outdir = os.path.join(_TMP, "out")
    os.makedirs(outdir, exist_ok=True)
    for i in range(8):
        im = QImage(96, 128, QImage.Format_RGB32)
        im.fill(QColor(20 + i * 12, 40, 70))
        im.save(os.path.join(outdir, "stack_%02d.png" % i))

    lib = pl.ProjectLibraryPage(None)
    lib.resize(1522, 800)
    lib.projects = []
    for i in range(n):
        p = pm.default_project("基准项目%02d" % i)
        p["output"]["dir"] = outdir
        lib.projects.append(p)
    lib._save()

    def run():
        t0 = time.perf_counter()
        lib.refresh()
        app.processEvents()
        return (time.perf_counter() - t0) * 1000.0

    pl._COVER_CACHE.clear()
    cold = run()
    hot1, hot2 = run(), run()
    pl._COVER_CACHE.clear()
    cold2 = run()

    print("项目数 = %d ｜ 每个项目输出目录内有 8 张成品图" % n)
    print("  冷缓存首次刷新 : %7.1f ms" % cold)
    print("  热缓存再次刷新 : %7.1f ms" % hot1)
    print("  热缓存再次刷新 : %7.1f ms" % hot2)
    print("  清缓存后复测   : %7.1f ms" % cold2)
    print()
    print("热缓存路径 = %.1f ms（返回项目库走的就是这条）" % ((hot1 + hot2) / 2.0))
    return 0


if __name__ == "__main__":
    sys.exit(main())
