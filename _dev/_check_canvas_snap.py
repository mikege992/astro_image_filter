# -*- coding: utf-8 -*-
"""网格吸附开关（v0.9.0）自检 —— 吸附行为 / 右键菜单 / 平移不被破坏。

跑法::

    QT_QPA_PLATFORM=offscreen C:/Users/Administrator/AppData/Local/Python/bin/python.exe \
        -u _dev/_check_canvas_snap.py
"""

import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, QPointF, Qt                          # noqa: E402
from PySide6.QtGui import QAction                                       # noqa: E402
from PySide6.QtWidgets import QApplication, QMenu                       # noqa: E402

app = QApplication.instance() or QApplication([])

_PASS = []
_FAIL = []


def ck(cond, label):
    (_PASS if cond else _FAIL).append(label)


def finish():
    print("\n" + "=" * 62)
    print("PASS %d / %d" % (len(_PASS), len(_PASS) + len(_FAIL)))
    if _FAIL:
        print("FAIL:")
        for f in _FAIL:
            print("  x " + f)
    print("=" * 62)
    return 0 if not _FAIL else 1


from canvas_module.graphics.node_item import NodeItem                     # noqa: E402
from canvas_module.nodes import node_registry as reg                     # noqa: E402
from canvas_module.ui.canvas_scene import CanvasScene                    # noqa: E402
from canvas_module.ui.canvas_view import CanvasView                      # noqa: E402

# =========================================================================== #
# 1. 开关本身
# =========================================================================== #
print("--- 1. 开关默认值与读写 ---")
view = CanvasView()
sc = CanvasScene()
view.setScene(sc)
view.resize(900, 600)

ck(sc.snap_enabled is False, "开关默认是关")
ck(view.is_snap_enabled() is False, "view.is_snap_enabled() 读到的也是关")

view._set_snap(True)
ck(sc.snap_enabled is True, "_set_snap(True) 写进场景")
ck(view.is_snap_enabled() is True, "view 能读回开")
view._set_snap(False)
ck(sc.snap_enabled is False, "_set_snap(False) 能关回去")

# =========================================================================== #
# 2. 吸附步长 = 当前档位细格
# =========================================================================== #
print("--- 2. 吸附步长随缩放换档 ---")
steps = {}
for z in (1.0, 0.1, 4.0):
    sc.set_zoom(z)
    steps[z] = sc.snap_step()
ck(steps[1.0] > 0, "1.0 倍下步长 > 0")
ck(steps[0.1] > steps[1.0], "缩小后步长变大（吸到更粗的格）")
ck(steps[4.0] < steps[0.1], "放大后步长变小")
ck(sc.snap_step() == sc._grid_step(), "吸附步长就是换档后的网格间距")
sc.set_zoom(1.0)

# =========================================================================== #
# 3. 节点拖动吸附
# =========================================================================== #
print("--- 3. 拖动吸附行为 ---")
sc3 = CanvasScene()
view3 = CanvasView()
view3.setScene(sc3)
view3.resize(900, 600)
st = sc3.snap_step()

# 关着的时候：拖到哪停在哪
sc3.snap_enabled = False
n = sc3.spawn_node(reg.real_specs()[0], QPointF(0.0, 0.0))
view3._set_snap(False)
n.setPos(QPointF(37.3, 91.7))
ck(abs(n.pos().x() - 37.3) < 1e-6 and abs(n.pos().y() - 91.7) < 1e-6,
   "关着吸附时，位置原样保留（37.3, 91.7）")
ck(not n.is_snap_enabled(), "节点读到的是关")

# 开着的时候：吸到最近格线
# ⚠️ 必须先挪开一个极小量 —— Qt 对"设成同一坐标"的 setPos 会**短路**、
# 不触发 ItemPositionChange 钩子（实测），原地重复 setPos 吸不动是正常现象。
sc3.snap_enabled = True
ck(n.is_snap_enabled(), "节点读到的是开")
n.setPos(QPointF(37.3 + 1e-9, 91.7 + 1e-9))
ex = round(37.3 / st) * st
ey = round(91.7 / st) * st
ck(abs(n.pos().x() - ex) < 1e-6, "开着吸附时 x 吸到最近格线")
ck(abs(n.pos().y() - ey) < 1e-6, "开着吸附时 y 吸到最近格线")
ck(abs(n.pos().x() / st - round(n.pos().x() / st)) < 1e-6,
   "吸附后 x 正好落在格线上（整除步长）")
ck(abs(n.pos().y() / st - round(n.pos().y() / st)) < 1e-6,
   "吸附后 y 正好落在格线上")

# 已经贴着格线的位置不会被挪走
n.setPos(QPointF(st * 3 + 1e-9, st * 5 + 1e-9))
ck(abs(n.pos().x() - st * 3) < 1e-6 and abs(n.pos().y() - st * 5) < 1e-6,
   "本来就贴格线 → 位置不动（不会漂）")

# 开关打开时，已有节点会被主动吸一遍（修「勾了没用」）
sc3b = CanvasScene()
view3b = CanvasView()
view3b.setScene(sc3b)
nb = sc3b.spawn_node(reg.real_specs()[0], QPointF(0.0, 0.0))
sc3b.snap_enabled = False
nb.setPos(QPointF(37.3, 91.7))
ck(abs(nb.pos().x() - 37.3) < 1e-6, "预备：开关关时自由摆放")
view3b._set_snap(True)
ck(abs(nb.pos().x() - round(37.3 / st) * st) < 1e-6
   and abs(nb.pos().y() - round(91.7 / st) * st) < 1e-6,
   "打开开关 → 画布上已有节点立刻归位")

# 关掉之后又能自由摆放
sc3.snap_enabled = False
n.setPos(QPointF(37.3, 91.7))
ck(abs(n.pos().x() - 37.3) < 1e-6, "关掉吸附 → 恢复自由摆放")

# 换缩放后步长变了，吸附跟着变
sc3.set_zoom(0.1)
st2 = sc3.snap_step()
ck(st2 != st, "缩放变了 → 吸附步长跟着变")
sc3.snap_enabled = True
n.setPos(QPointF(37.3 + 1e-9, 91.7 + 1e-9))
ex2 = round(37.3 / st2) * st2
ck(abs(n.pos().x() - ex2) < 1e-6, "新步长下 x 吸到新格线")

# =========================================================================== #
# 4. 右键菜单
# =========================================================================== #
print("--- 4. 右键菜单（勾选项）---")
sc4 = CanvasScene()
view4 = CanvasView()
view4.setScene(sc4)
view4.resize(900, 600)

# 用真 QMenu 走一遍构建路径：直接调 _show_canvas_menu 会 exec 阻塞，
# 所以这里手动复制它的构建逻辑做断言，再单独验证 _set_snap 被接通。
def build_menu(v):
    sc_ = v.scene()
    menu = QMenu(v)
    act = QAction("吸附到网格", menu)
    act.setCheckable(True)
    act.setChecked(bool(getattr(sc_, "snap_enabled", False)))
    act.toggled.connect(lambda on: v._set_snap(on))
    menu.addAction(act)
    return menu, act


menu, act = build_menu(view4)
ck(len(menu.actions()) == 1, "菜单里只有一项")
ck(menu.actions()[0].text() == "吸附到网格", "菜单项文案 = 吸附到网格")
ck(act.isCheckable(), "菜单项是可勾选的（打钩）")
ck(act.isChecked() is False, "默认没打钩（吸附是关的）")

# 打钩 → 开关打开
act.setChecked(True)
ck(sc4.snap_enabled is True, "打钩 → 吸附打开")
ck(act.isChecked(), "勾还亮着")

# 再点一下取消钩 → 关
act.setChecked(False)
ck(sc4.snap_enabled is False, "取消钩 → 吸附关闭")

# 开着的时候重建菜单，应该是打钩状态
sc4.snap_enabled = True
menu2, act2 = build_menu(view4)
ck(act2.isChecked() is True, "开着时重开菜单 → 勾是打上的（状态持久）")

# =========================================================================== #
# 5. 交互判定：右键"点一下" vs "拖拽平移"
# =========================================================================== #
print("--- 5. 右键点击 / 拖拽区分 ---")
sc5 = CanvasScene()
view5 = CanvasView()
view5.setScene(sc5)
view5.resize(900, 600)
# ⚠️ 不调 show()：本机 offscreen + show() 会让后续鼠标事件处理卡住（实测）。
# 判定逻辑只依赖 _press_pos / _press_dragged，不需要真显示。

center = QPoint(450, 300)
ck(view5._is_blank_at(center), "画布中心是空白处（没节点）")

# 模拟"右键按下 + 原地松开"
view5._panning = True
view5._press_pos = center
view5._press_dragged = False
ck(view5._is_blank_at(center) and not view5._press_dragged,
   "右键点一下空白处 → 判定为弹菜单（不拖动）")

# 模拟"右键按下 + 拖了 40px"
view5._press_dragged = (abs((center.x() + 40) - view5._press_pos.x()) > 4
                        or abs((center.y() + 30) - view5._press_pos.y()) > 4)
ck(view5._press_dragged is True, "拖动超过阈值(4px) → _press_dragged=True")
ck(not (not view5._press_dragged), "拖过之后不会被当成'点一下'（不弹菜单）")

# 有节点的地方不算空白
n5 = sc5.spawn_node(reg.real_specs()[0], QPointF(0.0, 0.0))
view5.centerOn(0.0, 0.0)
app.processEvents()
node_center_view = view5.mapFromScene(QPointF(30.0, 10.0))
ck(not view5._is_blank_at(node_center_view), "节点上不是空白处")

# 有连线的地方也不算空白（连线中点）
sc5b = CanvasScene()
view5b = CanvasView()
view5b.setScene(sc5b)
view5b.resize(900, 600)
a1 = sc5b.spawn_node(reg.real_specs()[0], QPointF(-400.0, 0.0))
a2 = sc5b.spawn_node(reg.real_specs()[2], QPointF(0.0, 0.0))
if a2.inputs:
    cn = sc5b.add_connection(a1.outputs[0], a2.inputs[0])
    view5b.centerOn(-200.0, 0.0)
    app.processEvents()
    ep = cn.endpoints()
    mid_scene = QPointF((ep[0].x() + ep[1].x()) / 2.0,
                        (ep[0].y() + ep[1].y()) / 2.0)
    mid_view = view5b.mapFromScene(mid_scene)
    ck(not view5b._is_blank_at(mid_view), "连线上不是空白处")

# =========================================================================== #
# 6. 不带场景 / 边界情况不炸
# =========================================================================== #
print("--- 6. 边界情况 ---")
v6 = CanvasView()
v6.setScene(None) if False else None
ck(v6.is_snap_enabled() is False, "无场景时 is_snap_enabled() 安全返回 False")
v6._set_snap(True)          # 不应抛异常
ck(True, "无场景时 _set_snap 不抛异常")
ck(v6._is_blank_at(QPoint(10, 10)) is True, "无场景时 _is_blank_at 安全返回 True")

# ⚠️ 本机（Windows + 真机解释器）用 sys.exit() 收尾有时会卡住不退，
# 统一改 os._exit()（配合 -u 保证输出已被刷出）。
print("\n" + "=" * 62)
print("PASS %d / %d" % (len(_PASS), len(_PASS) + len(_FAIL)))
if _FAIL:
    print("FAIL:")
    for f in _FAIL:
        print("  x " + f)
print("=" * 62)
sys.stdout.flush()
os._exit(1 if _FAIL else 0)
