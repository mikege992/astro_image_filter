# -*- coding: utf-8 -*-
"""v3.0.10 自检：切页不再有「下拉 / 弹入」动画。"""
import os
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
tmp = os.path.join(tempfile.gettempdir(), "aif_selftest_3010")
os.makedirs(tmp, exist_ok=True)
os.environ["ASTRO_FILTER_CONFIG_DIR"] = tmp

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QTimer

PASS, FAIL = [], []


def chk(name, cond, extra=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS  " if cond else "FAIL  ") + name + (("  | " + str(extra)) if extra else ""))


app = QApplication.instance() or QApplication(sys.argv)

import astro_filter_gui_qt as G

# v3.0.21：原写死 "3.0.10"，每次升版都会假失败。改为「特征下限」——本文件验证的
# 是无动画切页（v3.0.10 引入），只要版本不低于 3.0.10 该特性就必然在，不再随版本漂移。
# 版本号与窗口标题的一致性由 _selftest_version.py 动态守护（那里按实际 __version__ 断言）。
def _vt(v):
    return tuple(int(x) for x in str(v).split(".")[:3])

chk("1 GUI 版本 >= 3.0.10（无动画切页特性下限）", _vt(G.__version__) >= (3, 0, 10),
    G.__version__)

w = G.MainWindow()
chk("2 MainWindow 构造成功", w is not None)

sw = w.stackedWidget
chk("3 stackedWidget 存在", sw is not None)
try:
    enabled = sw.isAnimationEnabled()
except Exception as e:
    enabled = "ERR:%s" % e
chk("4 页面堆栈动画已关闭", enabled is False, "isAnimationEnabled=%r" % (enabled,))

# 内部 view 也应关闭
try:
    v_en = sw.view.isAnimationEnabled
except Exception:
    v_en = None
chk("5 内部 PopUpAniStackedWidget 动画已关闭", v_en is False, "view.isAnimationEnabled=%r" % (v_en,))

chk("6 两页都已注册", sw.count() >= 2, "count=%d" % sw.count())
if w.stack_page is not None:
    # v3.0.21：v3.0.11 起项目库置顶为①页，初始当前页不再是筛选页（原断言已过期）。
    chk("7 初始当前页 = 项目库页（v3.0.11 起置顶①页）",
        sw.currentWidget() is w.library_page,
        "current=%r" % (sw.currentWidget(),))

    # 切到②页
    w._switch_page("stack")
    app.processEvents()
    chk("8 切到②页后当前页 = 堆栈页", sw.currentWidget() is w.stack_page)
    p = w.stack_page.pos()
    chk("9 堆栈页 pos 无 y 位移（应为 0）", p.y() == 0, "pos=(%d,%d)" % (p.x(), p.y()))

    # 立即检查：不应存在 76px 的中间态
    chk("10 堆栈页未停在 y=76 中间态", w.stack_page.y() != 76, "y=%d" % w.stack_page.y())

    # 切回①页
    w._switch_page("filter")
    app.processEvents()
    chk("11 切回①页后当前页 = 筛选页", sw.currentWidget() is w.filter_page)
    q = w.filter_page.pos()
    chk("12 筛选页 pos 无 y 位移（应为 0）", q.y() == 0, "pos=(%d,%d)" % (q.x(), q.y()))

    # 往返 4 轮，位置始终为 0
    ok = True
    for i in range(4):
        w._switch_page("stack")
        app.processEvents()
        ok &= (w.stack_page.y() == 0 and sw.currentWidget() is w.stack_page)
        w._switch_page("filter")
        app.processEvents()
        ok &= (w.filter_page.y() == 0 and sw.currentWidget() is w.filter_page)
    chk("13 往返切换 4 轮：页序正确且无位移", ok)

    # switchTo 入口同样无动画
    w.switchTo(w.stack_page)
    app.processEvents()
    chk("14 switchTo 入口也无位移", sw.currentWidget() is w.stack_page and w.stack_page.y() == 0,
        "y=%d" % w.stack_page.y())
else:
    chk("7 堆栈页缺失（环境异常）", False)
    chk("8-14 跳过", False)

# 窗口标题版本
# v3.0.21：原写死 "v3.0.10"，改为按实际 __version__ 动态断言（不再随升版失效）。
chk("15 窗口标题含当前版本号 v%s" % G.__version__,
    ("v%s" % G.__version__) in w.windowTitle(), w.windowTitle())

print("\n==== PASS %d / FAIL %d ====" % (len(PASS), len(FAIL)))
if FAIL:
    print("FAILED:", FAIL)
    sys.exit(1)
print("selftest ok（v3.0.10 无动画切页特性；断言已去硬编码版本）")
