# -*- coding: utf-8 -*-
"""_selftest_3055_hoveredge.py —— v3.0.55「淡蓝框只在鼠标悬停时显形」护栏（离屏 Qt）。

背景：用户报「封面滚动的时候，中间的项目四周的淡蓝色框会出现；之前不是鼠标放到
中间项目上才出现吗」。

根因：paintEvent 里一行判定——
    hot = (i == self._hover) or (ad < 0.5 and self._timer.isActive())
第二项的 `_timer` 是翻页动画的 16ms 定时器，滚动 / 翻页的 0.34s 里 `isActive()`
恒为真 → 中心卡整段动画无条件画 accent 淡蓝边，与鼠标位置无关。这是 v3.0.46
留下的（注释写「悬停或翻转动画进行中」，后者把前者架空）。

覆盖：
  §1 源码级：判定式已改为「悬停 and 不在动画中」，旧写法消失；`_refresh_hover`
     存在且用 QCursor 真实坐标；`_tick` 动画结束分支会调它；QCursor 已导入；
  §2 真值表：直接 eval 源码里的判定式——动画中哪怕 i==_hover 也不亮（关键修复点），
     非动画 + 悬停才亮；
  §3 `_refresh_hover()` 行为：鼠标在中心卡 → 命中中心索引；鼠标在侧卡 → 命中侧卡
     （保留「可点」反馈）；鼠标出界 → -1；
  §4 翻页串位修复：只滚滚轮（鼠标不动，mouseMoveEvent 不触发）也能把 hover 重算到
     鼠标底下那张；`_tick` 结束时确实调用了一次。
"""
import atexit
import os
import re
import shutil
import sys
import tempfile
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_TMP = tempfile.mkdtemp(prefix="ast3055_")
os.environ["ASTRO_FILTER_CONFIG_DIR"] = _TMP
atexit.register(lambda: shutil.rmtree(_TMP, ignore_errors=True))

from PySide6.QtCore import QPoint                      # noqa: E402
from PySide6.QtWidgets import QApplication            # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import project_lib_qt as pl                            # noqa: E402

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


def _items(n=5):
    return [{"id": "p%d" % i, "name": "项目%d" % i,
             "modified": "2026-01-%02d 00:00" % (i + 1)} for i in range(n)]


app = QApplication.instance() or QApplication(sys.argv)

SRC = open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        "project_lib_qt.py"), "r", encoding="utf-8").read()

print("\n§1 源码级：判定式与接线")
chk("1 判定式改为「悬停 and 不在动画中」",
    "hot = (i == self._hover) and not self._timer.isActive()" in SRC)
chk("2 旧的「动画中中卡也显形」写法已消失",
    "or (ad < 0.5 and self._timer.isActive())" not in SRC)
_hot_lines = re.findall(r"^\s*hot = (.+?)\s*$", SRC, re.M)
chk("3 hot 判定只有一处（无第二处漏改）",
    len(_hot_lines) == 1, str(_hot_lines))
chk("4 新增 _refresh_hover() 方法",
    "def _refresh_hover(self):" in SRC)
chk("5 _refresh_hover 用 QCursor 真实坐标（不是入参）",
    "QCursor.pos()" in SRC)
chk("6 _tick 动画结束分支调用了 _refresh_hover",
    re.search(r"self\._timer\.stop\(\)\s*\n\s*#.*\n\s*self\._refresh_hover\(\)", SRC)
    is not None)
chk("7 QCursor 已导入",
    re.search(r"from PySide6\.QtGui import \([^)]*QCursor", SRC, re.S) is not None)
chk("8 mouseMoveEvent 未被破坏（移动仍更新 hover + 手型光标）",
    "def mouseMoveEvent(self, ev):" in SRC and "Qt.PointingHandCursor" in SRC)

print("\n§2 真值表：直接 eval 源码里的判定式")
EXPR = _hot_lines[0]


class _FakeTimer(object):
    def __init__(self, active):
        self._a = active

    def isActive(self):
        return self._a


class _FakeSelf(object):
    def __init__(self, hover, active):
        self._hover = hover
        self._timer = _FakeTimer(active)


def hot_of(i, hover, active):
    return eval(EXPR, {"__builtins__": {}},
                {"i": i, "self": _FakeSelf(hover, active)})


chk("9 非动画 + 悬停那张 → 亮（正常 hover）",
    hot_of(2, 2, False) is True)
chk("10 非动画 + 未悬停 → 不亮",
    hot_of(2, 3, False) is False)
chk("11 ⭐ 动画中 + 悬停中心卡 → 不亮（修复点：旧行为 True）",
    hot_of(2, 2, True) is False)
chk("12 ⭐ 动画中 + 未悬停 → 不亮（旧行为对中卡为 True）",
    hot_of(2, 3, True) is False)
chk("13 判定式不再引用 ad（与是否中心卡无关）",
    "ad" not in EXPR, EXPR)

print("\n§3 _refresh_hover() 行为")
v = pl.CoverFlowView()
v.resize(900, 520)
v.set_projects(_items(5))
layouts = v._layout_rects()
chk("14 视图能算出布局（中心卡 + 侧卡）",
    len(layouts) == 5, str(len(layouts)))

_center = [t for t in layouts if t[6] < 0.5][0]
_side = [t for t in layouts if t[6] >= 0.5][0]
c_pt = QPoint(int(_center[3].boundingRect().center().x()),
              int(_center[3].boundingRect().center().y()))
s_pt = QPoint(int(_side[3].boundingRect().center().x()),
              int(_side[3].boundingRect().center().y()))

v._hover = -1
v.mapFromGlobal = lambda _p, q=c_pt: q
v._refresh_hover()
chk("15 鼠标在中心卡上 → hover 命中中心索引",
    v._hover == _center[0], "%s vs %s" % (v._hover, _center[0]))
chk("16 中心索引 == current_index()",
    _center[0] == v.current_index())

v._hover = -1
v.mapFromGlobal = lambda _p, q=s_pt: q
v._refresh_hover()
chk("17 鼠标在侧卡上 → hover 命中侧卡（保留可点反馈）",
    v._hover == _side[0], "%s vs %s" % (v._hover, _side[0]))

v.mapFromGlobal = lambda _p: QPoint(-500, -500)
v._refresh_hover()
chk("18 鼠标移出控件 → hover 置 -1（不画框）",
    v._hover == -1, str(v._hover))

print("\n§4 翻页串位修复（鼠标不动、只滚滚轮）")
v._hover = -1
v.mapFromGlobal = lambda _p, q=c_pt: q
v._refresh_hover()
_before = v._hover
v.set_current_index(_before + 2, animate=False)     # 翻两页，鼠标没动
v._refresh_hover()                                   # 定时器结束会调它
_after = v._hover
chk("19 翻页后重算 hover → 落在鼠标底下那张（不再是老索引）",
    _after != _before and _after == v.current_index(),
    "before=%s after=%s cur=%s" % (_before, _after, v.current_index()))

_calls = []
_real = v._refresh_hover
v._refresh_hover = lambda: (_calls.append(1), _real())[1]
v._anim_from = 0.0
v._target = 3.0
v._anim_t0 = time.perf_counter() - 10.0              # 让 t 远大于 1
v._timer.start()
v._tick()
chk("20 _tick 动画结束时确实调用了 _refresh_hover",
    len(_calls) == 1, str(len(_calls)))
chk("21 结束时定时器已停 → 之后 hover 框可以正常显形",
    not v._timer.isActive())
chk("22 结束时 offset 已落到 target",
    abs(v._offset - 3.0) < 1e-9, str(v._offset))

print("\n" + "=" * 62)
print("v3.0.55 淡蓝框护栏：%d/%d" % (_ok, _all))
print("=" * 62)
sys.exit(0 if _ok == _all else 1)
