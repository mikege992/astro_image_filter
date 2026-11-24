# -*- coding: utf-8 -*-
"""_selftest_3053_coverorder.py —— v3.0.53「封面从中间焦点往两边加载」护栏（离屏 Qt）。

背景：启动后封面缓慢加载，且是**从两侧往中间**填，中间焦点项目反而最后才出来。
根因：`_COVER_QUEUE` 是 FIFO，而入队顺序 = 绘制顺序（`_layout_rects()` 按 |d| 降序，
远的先画）→ 两端先入队、先生成。

覆盖：
  §1 源码级：`_cover_pick` / `_cover_distance` 存在，worker 走 `_cover_pick` 且不再 pop(0)，
     队列元素是 (seq, key, proj)；
  §2 焦点优先：焦点项第一个出，之后按环形距离递增，同距离按入队顺序；
  §3 环形距离：焦点在 0 时，末项 p4 的距离是 1（不是 4）；
  §4 翻页后动态重排：焦点改到 4，新的第一个就是 p4（距离取任务时现算，不用重排队列）；
  §5 兜底：项目不在视图列表里（算不出距离）时排到最后，退回先到先得。
"""
import atexit
import inspect
import os
import shutil
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_TMP = tempfile.mkdtemp(prefix="ast3053_")
os.environ["ASTRO_FILTER_CONFIG_DIR"] = _TMP
atexit.register(lambda: shutil.rmtree(_TMP, ignore_errors=True))

from PySide6.QtWidgets import QApplication           # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import project_lib_qt as pl                          # noqa: E402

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


def _fill(view, items, order):
    """按 order 依次入队（模拟 paintEvent 的「远的先画」顺序）。"""
    pl._COVER_QUEUE.clear()
    for seq, i in enumerate(order, start=1):
        pl._COVER_QUEUE.append((seq, "k%d" % i, items[i]))
    return pl._COVER_QUEUE


def main():
    app = QApplication.instance() or QApplication([])

    print("== 1. 源码级：worker 改走 _cover_pick ==")
    chk("_cover_pick 存在", hasattr(pl, "_cover_pick"))
    chk("_cover_distance 存在", hasattr(pl, "_cover_distance"))
    chk("_COVER_SEQ 存在（同距离先到先得）", hasattr(pl, "_COVER_SEQ"))
    s_run = inspect.getsource(pl._CoverWorker.run)
    chk("worker 用 _cover_pick 取任务", "_cover_pick" in s_run)
    chk("worker 不再 FIFO pop(0)", "pop(0)" not in s_run, s_run)
    s_req = inspect.getsource(pl.cover_request)
    chk("入队为三元组 (seq, key, proj)", "_COVER_QUEUE.append((_COVER_SEQ, key, proj))" in s_req)
    chk("cover_request 文档说明顺序不再由入队决定", "环形" in s_req)

    print("== 2. 焦点优先，之后按距离递增 ==")
    items = _items()
    view = pl.CoverFlowView()
    view.set_projects(items)
    view.set_current_index(2, animate=False)
    chk("焦点索引 = 2", view.current_index() == 2)

    # 入队顺序按「远的先画」：4,3,2,1,0（这正是旧版 FIFO 填图的顺序）
    _fill(view, items, [4, 3, 2, 1, 0])
    got = []
    while True:
        picked = pl._cover_pick()
        if not picked:
            break
        got.append(picked[1]["id"])
    chk("出队顺序：焦点先出，再一圈圈往两边",
        got == ["p2", "p3", "p1", "p4", "p0"], str(got))
    chk("焦点项目是**第一个**生成的", got and got[0] == "p2", str(got[:1]))
    chk("旧版 FIFO 顺序（两端先出）已不成立",
        got != ["p4", "p3", "p2", "p1", "p0"], str(got))

    print("== 3. 环形距离（焦点在首项时，末项距离应为 1）==")
    view.set_current_index(0, animate=False)
    chk("p4 距焦点 0 的环形距离 = 1（非 4）",
        pl._cover_distance(items[4], view) == 1,
        str(pl._cover_distance(items[4], view)))
    chk("p3 距焦点 0 的环形距离 = 2", pl._cover_distance(items[3], view) == 2,
        str(pl._cover_distance(items[3], view)))
    _fill(view, items, [3, 4, 1, 2, 0])
    got2 = []
    while True:
        picked = pl._cover_pick()
        if not picked:
            break
        got2.append(picked[1]["id"])
    chk("焦点在首项：p0 先出", got2[0] == "p0", str(got2))
    chk("两侧对称扩散（p1/p4 距离同为 1，按入队序）",
        got2[1:3] == ["p4", "p1"], str(got2))
    chk("队列全部消费完", len(got2) == 5, str(got2))

    print("== 4. 翻页后动态重排（不用回头改队列）==")
    _fill(view, items, [0, 1, 2, 3, 4])
    view.set_current_index(4, animate=False)      # 入队后才翻页
    picked = pl._cover_pick()
    chk("翻页后第一个取的是新焦点 p4", picked[1]["id"] == "p4", str(picked[1]["id"]))

    print("== 5. 兜底：算不出距离的项目排最后 ==")
    pl._COVER_QUEUE.clear()
    pl._COVER_QUEUE.append((1, "kX", {"id": "pX", "name": "不在列表", "modified": ""}))
    pl._COVER_QUEUE.append((2, "k2", items[2]))
    view.set_current_index(2, animate=False)
    got3 = []
    while True:
        picked = pl._cover_pick()
        if not picked:
            break
        got3.append(picked[1]["id"])
    chk("不在列表里的项目排到最后（退回先到先得）",
        got3 == ["p2", "pX"], str(got3))

    print("== 6. 空队列安全 ==")
    pl._COVER_QUEUE.clear()
    chk("空队列返回 None", pl._cover_pick() is None)

    print("3053 coverorder: %d/%d" % (_ok, _all))
    return 0 if _ok == _all else 1


if __name__ == "__main__":
    sys.exit(main())
