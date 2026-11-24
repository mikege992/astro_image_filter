# -*- coding: utf-8 -*-
"""_selftest_3056_clickfocus.py —— v3.0.56「点击侧卡按距离翻到中间 / 单击不再打开详情」护栏（离屏 Qt）。

用户：「鼠标放在侧卡上，侧面的卡也亮框，鼠标点击之后，立即转到最中间来」。
确认口径：① 动画时长**按距离给**——紧邻（环形距离 |d|<=1）0.15s 跟手，远处（|d|>=2）
仍 0.34s（翻快了等于瞬移、看不清过程）；② 单击**只负责翻页**，打开详情改为**双击**
（单击中卡直接进详情太容易误触）。

覆盖：
  §1 源码级：常量存在、`set_current_index` 有 `dur`、单击分支不再 emit itemActivated、
     双击仍是唯一打开详情入口、滚轮 / 方向键走 NEAR；
  §2 环形距离 → 时长：d=1 / d=2 / 环绕（点末项，实际距离 1）分别给 NEAR / FAR / NEAR；
  §3 单击行为：点侧卡只翻页不进详情；点中卡既不翻页也不进详情；双击才进详情；
  §4 无动画分支补了 `_refresh_hover()`（双击瞬时换人，不重算会串位）。
"""
import atexit
import inspect
import os
import shutil
import sys
import tempfile
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_TMP = tempfile.mkdtemp(prefix="ast3056_")
os.environ["ASTRO_FILTER_CONFIG_DIR"] = _TMP
atexit.register(lambda: shutil.rmtree(_TMP, ignore_errors=True))

from PySide6.QtCore import Qt, QPointF, QEvent              # noqa: E402
from PySide6.QtGui import QMouseEvent                        # noqa: E402
from PySide6.QtWidgets import QApplication                   # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import project_lib_qt as pl                                  # noqa: E402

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


SRC_PRESS = inspect.getsource(pl.CoverFlowView.mousePressEvent)
SRC_DCLICK = inspect.getsource(pl.CoverFlowView.mouseDoubleClickEvent)
SRC_SET = inspect.getsource(pl.CoverFlowView.set_current_index)
SRC_WHEEL = inspect.getsource(pl.CoverFlowView.wheelEvent)
SRC_KEY = inspect.getsource(pl.CoverFlowView.keyPressEvent)

app = QApplication.instance() or QApplication(sys.argv)

print("\n§1 源码级：常量与接线")
chk("1 新增 ANIM_DUR_NEAR / ANIM_DUR_FAR 常量",
    hasattr(pl, "ANIM_DUR_NEAR") and hasattr(pl, "ANIM_DUR_FAR"))
chk("2 时长取值符合确认口径（0.15 / 0.34）",
    abs(pl.ANIM_DUR_NEAR - 0.15) < 1e-9 and abs(pl.ANIM_DUR_FAR - 0.34) < 1e-9,
    "%s / %s" % (pl.ANIM_DUR_NEAR, pl.ANIM_DUR_FAR))
chk("3 set_current_index 新增 dur 参数（向后兼容）",
    "def set_current_index(self, i, animate=True, dur=None):" in SRC_SET)
chk("4 ⭐ 单击分支不再 emit itemActivated（改为双击才打开）",
    "itemActivated" not in SRC_PRESS, SRC_PRESS)
chk("5 双击仍是打开详情的入口",
    "itemActivated" in SRC_DCLICK)
chk("6 单击按距离选时长",
    "ANIM_DUR_NEAR if d <= 1 else ANIM_DUR_FAR" in SRC_PRESS)
chk("7 距离按**环形**算（支持循环翻页）",
    "min(d, n - d)" in SRC_PRESS)
chk("8 滚轮翻相邻一页用 NEAR",
    "dur=ANIM_DUR_NEAR" in SRC_WHEEL)
chk("9 方向键翻相邻一页用 NEAR",
    SRC_KEY.count("dur=ANIM_DUR_NEAR") == 2, SRC_KEY)
chk("10 无动画分支补了 _refresh_hover（双击瞬时换人不串位）",
    "self._refresh_hover()" in SRC_SET)

print("\n§2 环形距离 → 动画时长")


def _press(view, idx):
    """造一个落在第 idx 张卡上的左键按下事件。"""
    entry = [t for t in view._layout_rects() if t[0] == idx][0]
    c = entry[3].boundingRect().center()
    ev = QMouseEvent(QEvent.MouseButtonPress, QPointF(c.x(), c.y()),
                     Qt.LeftButton, Qt.LeftButton, Qt.NoModifier)
    view.mousePressEvent(ev)


v = pl.CoverFlowView()
v.resize(900, 520)
v.set_projects(_items(5))
v.set_current_index(0, animate=False)
chk("11 初始焦点在第 0 张", v.current_index() == 0, str(v.current_index()))

_press(v, 1)
chk("12 点紧邻（d=1）→ 0.15s",
    abs(v._anim_dur - pl.ANIM_DUR_NEAR) < 1e-9, str(v._anim_dur))
_dur_near = v._anim_dur

v.set_current_index(0, animate=False)
_press(v, 2)
chk("13 点远处（d=2）→ 0.34s",
    abs(v._anim_dur - pl.ANIM_DUR_FAR) < 1e-9, str(v._anim_dur))

v.set_current_index(0, animate=False)
_press(v, 4)
chk("14 ⭐ 环绕也算紧邻（cur=0 点末项，实际距离 1）→ 0.15s",
    abs(v._anim_dur - pl.ANIM_DUR_NEAR) < 1e-9, str(v._anim_dur))
chk("15 NEAR 确实比 FAR 快",
    _dur_near < pl.ANIM_DUR_FAR)

print("\n§3 单击 / 双击行为")
_fired = []
v.itemActivated.connect(lambda i: _fired.append(i))

v.set_current_index(0, animate=False)
_press(v, 2)
chk("16 单击侧卡：只翻页，不打开详情",
    len(_fired) == 0, str(_fired))
v._tick() if False else None
v._anim_t0 = time.perf_counter() - 10.0
v._tick()
chk("17 单击侧卡后它最终成为中心项",
    v.current_index() == 2, str(v.current_index()))

_fired.clear()
_press(v, 2)                      # 现在 2 就是中卡
chk("18 ⭐ 单击中卡：既不翻页也不打开详情（避免误触）",
    len(_fired) == 0 and v.current_index() == 2,
    "%s / %s" % (_fired, v.current_index()))

entry = [t for t in v._layout_rects() if t[0] == 3][0]
c = entry[3].boundingRect().center()
d_ev = QMouseEvent(QEvent.MouseButtonDblClick, QPointF(c.x(), c.y()),
                   Qt.LeftButton, Qt.LeftButton, Qt.NoModifier)
v.mouseDoubleClickEvent(d_ev)
chk("19 双击仍会打开详情",
    len(_fired) == 1 and _fired[0] == 3, str(_fired))
chk("20 双击会先把该卡切到中间（详情页与眼前一致）",
    v.current_index() == 3, str(v.current_index()))

print("\n§4 无动画切换也重算 hover（不串位）")
v.mapFromGlobal = lambda _p: __import__("PySide6.QtCore", fromlist=["QPoint"]).QPoint(-500, -500)
v._hover = 3
v.set_current_index(1, animate=False)
chk("21 animate=False 分支调用了 _refresh_hover（鼠标出界 → -1）",
    v._hover == -1, str(v._hover))

print("\n" + "=" * 62)
print("v3.0.56 点击翻页护栏：%d/%d" % (_ok, _all))
print("=" * 62)
sys.exit(0 if _ok == _all else 1)
