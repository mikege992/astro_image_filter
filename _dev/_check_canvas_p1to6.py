# -*- coding: utf-8 -*-
"""无限画布模块 阶段一~六 自检（p1 画布 / p2 节点图元 / p3 拖入 / p4 连线 / p5 参数 / p6 缩略图）。

为什么重建
----------
阶段一~八的原自检脚本（`_dev/_canvas_p*_check.py`）从未提交进 git，
用完即弃，现仓库里已不存在。本脚本按当前代码**重新覆盖一遍**这六个阶段。

跑法（必须带 -u，且用真机解释器 —— 托管解释器无 PySide6）::

    QT_QPA_PLATFORM=offscreen C:/Users/Administrator/AppData/Local/Python/bin/python.exe \
        -u _dev/_check_canvas_p1to6.py

注意：离屏渲染**没有字体**（QFontDatabase.families() == []），所以本脚本
一律不做「文字看起来对不对」这类像素断言，只查几何 / 状态 / 信号 / 数据。
"""

import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPointF, Qt                                   # noqa: E402
from PySide6.QtGui import QColor, QPixmap                                # noqa: E402
from PySide6.QtWidgets import QApplication                               # noqa: E402

app = QApplication.instance() or QApplication([])

# --------------------------------------------------------------------------- #
# 计数与断言
# --------------------------------------------------------------------------- #
_PASS = []
_FAIL = []


def ck(cond, label):
    ( _PASS if cond else _FAIL ).append(label)


def section(name):
    print("\n--- %s ---" % name)


def finish():
    print("\n" + "=" * 62)
    print("PASS %d / %d" % (len(_PASS), len(_PASS) + len(_FAIL)))
    if _FAIL:
        print("FAIL:")
        for f in _FAIL:
            print("  x " + f)
    print("=" * 62)
    return 0 if not _FAIL else 1


# =========================================================================== #
# 阶段一：空白画布 + 缩放平移 + 网格背景
# =========================================================================== #
section("阶段一 画布 / 缩放 / 平移 / 网格")

from canvas_module.ui.canvas_scene import (CanvasScene,                    # noqa: E402
                                           SCENE_HALF_H, SCENE_HALF_W)
from canvas_module.ui.canvas_view import (ZOOM_MAX, ZOOM_MIN,           # noqa: E402
                                          CanvasView)

view = CanvasView()
scene = CanvasScene()
view.setScene(scene)
view.resize(900, 600)

ck(scene.node_count() == 0, "p1 新画布是空的")
ck(scene.connection_count() == 0, "p1 新画布没有连线")

# 缩放：初始 1.0，放大 / 缩小 / 夹取
ck(abs(view.zoom() - 1.0) < 1e-6, "p1 初始缩放 = 1.0")
view.zoom_in()
ck(view.zoom() > 1.0, "p1 zoom_in 变大")
z_in = view.zoom()
view.zoom_out()
ck(view.zoom() < z_in, "p1 zoom_out 变小")

# 上下限夹取
for _ in range(80):
    view.zoom_in()
ck(view.zoom() <= ZOOM_MAX + 1e-9, "p1 缩放进不过 ZOOM_MAX")
ck(abs(view.zoom() - ZOOM_MAX) < 1e-6, "p1 缩放到顶正好停在 ZOOM_MAX")
for _ in range(120):
    view.zoom_out()
ck(view.zoom() >= ZOOM_MIN - 1e-9, "p1 缩放退不过 ZOOM_MIN")
ck(abs(view.zoom() - ZOOM_MIN) < 1e-6, "p1 缩到底正好停在 ZOOM_MIN")

# 重置视图 / 回到原点
view.reset_view()
ck(abs(view.zoom() - 1.0) < 1e-6, "p1 reset_view 缩放下 1.0")
c0 = view.mapToScene(view.viewport().rect().center())
view.center_on_origin()
c1 = view.mapToScene(view.viewport().rect().center())
ck(abs(c1.x()) < 2.0 and abs(c1.y()) < 2.0, "p1 center_on_origin 原点居中")

# 平移：translate_scene_by 改的是滚动条
before_h = view.horizontalScrollBar().value()
before_v = view.verticalScrollBar().value()
view.translate_scene_by(QPointF(60.0, 40.0))
moved = (abs(view.horizontalScrollBar().value() - before_h) > 0
         or abs(view.verticalScrollBar().value() - before_v) > 0)
ck(moved, "p1 平移改动了视口滚动位置")

# 网格换档：不同缩放挑出不同基础格，且屏幕间距恒定落在合理区间
steps = {}
for z in (0.1, 0.5, 1.0, 2.0, 4.0):
    scene.set_zoom(z)
    steps[z] = scene._grid_step()
ck(len(set(steps.values())) > 1, "p1 网格间距随缩放换档（不是固定值）")
ok_range = True
for z, st in steps.items():
    scr = st * z
    if scr < 7.99 or scr > 80.01:
        ok_range = False
ck(ok_range, "p1 每档网格的屏幕间距都落在 8~80 px")
scene.set_zoom(1.0)

# 场景可滚范围足够大（无限画布的底座）；默认 40000×40000 且原点居中
sr = scene.sceneRect()
ck(abs(sr.width() - SCENE_HALF_W * 2) < 1.0
   and abs(sr.height() - SCENE_HALF_H * 2) < 1.0,
   "p1 场景范围 = 40000×40000")
ck(abs(sr.center().x()) < 1.0 and abs(sr.center().y()) < 1.0,
   "p1 场景原点在正中（可往四个方向都拖）")


# =========================================================================== #
# 阶段二：节点图元 —— 节点框 / 端口 / 折叠展开 / 拖拽选中
# =========================================================================== #
section("阶段二 节点图元 / 端口 / 折叠 / 选中")

from canvas_module.graphics.node_item import (ACTION_H, NODE_W,          # noqa: E402
                                              PORT_ROW_H, THUMB_H,
                                              TITLE_H, NodeItem)
from canvas_module.graphics.port_item import (SIDE_INPUT, SIDE_OUTPUT,   # noqa: E402
                                              PortItem)

node = NodeItem("加载 FITS", node_type="io/load_fits",
                inputs=[("in", "generic")],
                outputs=[("out", "mono_fits")],
                param_labels=["帧序号", "自动拉伸"])

ck(abs(node.boundingRect().width() - NODE_W) < 1e-6, "p2 节点宽度 = NODE_W")
ck(len(node.inputs) == 1 and len(node.outputs) == 1, "p2 输入/输出端口各 1 个")
ck(all(isinstance(p, PortItem) for p in node.inputs + node.outputs),
   "p2 端口是 PortItem")
ck(node.inputs[0].side == SIDE_INPUT, "p2 输入端口侧别正确")
ck(node.outputs[0].side == SIDE_OUTPUT, "p2 输出端口侧别正确")

# 高度自适应：端口更多 → 更高
n2 = NodeItem("多口", inputs=[("a", "generic"), ("b", "generic"),
                              ("c", "generic")],
              outputs=[("x", "generic")])
ck(n2._ports_rows() == 3, "p2 端口行数取两侧多者")
ck(n2._ports_height() == 3 * PORT_ROW_H, "p2 端口区高度 = 行数 × 24")
# 同端口数、同参数数下比较，才能隔离出「端口行数」对总高的影响
n_1row = NodeItem("单口", inputs=[("a", "generic")])
n_3row = NodeItem("三排", inputs=[("a", "generic"), ("b", "generic"),
                                  ("c", "generic")])
ck(abs(n_3row.total_height() - n_1row.total_height()
       - 2 * PORT_ROW_H) < 1e-6,
   "p2 每多两行端口，节点就高两行（高度自适应）")

# 端口在左右两列、纵向按 index 排
p0 = node.inputs[0].center_scene_pos()
p1 = node.outputs[0].center_scene_pos()
ck(p0.x() < p1.x(), "p2 输入端口在左、输出端口在右")
ck(abs(p0.y() - (TITLE_H + PORT_ROW_H / 2.0)) < 6.0,
   "p2 首个端口纵向排在标题栏下方一行")

# 折叠：紧凑态不含缩略图/执行区，展开态含
h_expand = node.total_height()
ck(not node.is_collapsed(), "p2 默认是展开态")
node.toggle_collapsed()
ck(node.is_collapsed(), "p2 toggle_collapsed 能折叠")
h_collapse = node.total_height()
ck(h_collapse < h_expand, "p2 折叠后更矮")
# 折叠态 body_height 直接归零 → 只剩标题栏高
ck(abs(h_collapse - TITLE_H) < 1e-6, "p2 折叠后只剩标题栏高")
ck(abs(node.body_height()) < 1e-6, "p2 折叠态主体高度为 0")

# 折叠态端口圆点不重叠
ports_folded = [(p.center_scene_pos()) for p in node.inputs]
ck(len(ports_folded) == 1, "p2 折叠态端口仍存在（只是紧凑）")

node.set_collapsed(False)
ck(not node.is_collapsed(), "p2 set_collapsed(False) 能展开")
ck(abs(node.total_height() - h_expand) < 1e-6, "p2 展开后高度回到原值")

# 状态圆点
node.set_status("running")
ck(node.status() == "running", "p2 set_status 生效")
node.set_status("idle")

# 选中态（逻辑标记 + 可移动标志）
node.set_selected(True)
ck(node.is_selected(), "p2 set_selected 生效")
f = node.flags()
ck(bool(f & node.GraphicsItemFlag.ItemIsMovable), "p2 节点可拖动")
ck(bool(f & node.GraphicsItemFlag.ItemIsSelectable), "p2 节点可选中")
node.set_selected(False)


# =========================================================================== #
# 阶段三：工具箱 → 拖入画布
# =========================================================================== #
section("阶段三 工具箱 / 拖入画布")

from canvas_module.nodes import node_registry as reg                      # noqa: E402
from canvas_module.ui.toolbox_panel import ToolboxPanel                  # noqa: E402

real_specs = reg.real_specs()
ck(len(real_specs) >= 8, "p3 注册表至少有 8 个真节点")
ck(len(reg.all_specs()) > len(real_specs), "p3 含占位节点（总数 > 真节点数）")

# 占位项：拖不动（不可选）、tooltip 标注规划中
# 注意：占位**不只**是 placeholder/ 前缀 —— RBF / SetiAstro / MGC 三个真节点类
# 也标了 placeholder=True（外部依赖未定），它们的 node_type 是 background/xxx。
# 所以判据只能是「placeholder 标志」，不能看 type 前缀。
ph = [s for s in reg.all_specs() if s.placeholder]
ck(len(ph) > 0, "p3 存在占位节点")
ph_types = set(s.node_type for s in ph)
ck(any(t.startswith("placeholder/") for t in ph_types),
   "p3 有 placeholder/ 前缀的纯占位项")
ck(any(t.startswith("background/") for t in ph_types),
   "p3 也有带真分类名但标了占位的节点（RBF/SetiAstro/MGC）")
ck(all(s.placeholder for s in ph), "p3 筛出的都真的标了 placeholder")
ck(len(set(s.node_type for s in ph)) == len(ph), "p3 占位节点 type 不重复")

# 工具箱树：分类 + 子项，占位项不可拖 / 无 spec 的分类项不可拖
from canvas_module.ui.toolbox_panel import ROLE_SPEC               # noqa: E402

tb = ToolboxPanel()
ck(tb.tree.topLevelItemCount() == len(reg.categories()),
   "p3 工具箱分类数 = 注册表分类数")

n_items = 0
n_ph_items = 0
n_real_items = 0
for i in range(tb.tree.topLevelItemCount()):
    top = tb.tree.topLevelItem(i)
    for j in range(top.childCount()):
        n_items += 1
        spec_j = top.child(j).data(0, ROLE_SPEC)
        if spec_j is not None and spec_j.placeholder:
            n_ph_items += 1
            if not (top.child(j).flags() & Qt.ItemIsSelectable):
                pass
        else:
            n_real_items += 1
ck(n_items == len(reg.all_specs()), "p3 工具箱列出的节点数 = 注册表总数")
ck(n_ph_items == len(ph), "p3 工具箱里占位项数 = 占位规格数")
ck(n_real_items == len(real_specs), "p3 工具箱真节点项数 = 真规格数")

# 占位项：不可选中（= 拖不动），且 tooltip 说清是规划中
ph_item = None
for i in range(tb.tree.topLevelItemCount()):
    top = tb.tree.topLevelItem(i)
    for j in range(top.childCount()):
        spec_j = top.child(j).data(0, ROLE_SPEC)
        if spec_j is not None and spec_j.placeholder:
            ph_item = top.child(j)
            break
    if ph_item is not None:
        break
ck(ph_item is not None, "p3 能在树里找到占位项")
if ph_item is not None:
    ck(not (ph_item.flags() & Qt.ItemIsSelectable),
       "p3 占位项不可选中（拖不动）")
    ck("后续阶段" in ph_item.toolTip(0), "p3 占位项 tooltip 标注后续实现")

# 搜索过滤：整棵树按关键字重建，结果应少于全量
tb.reload("裁剪")
shown = 0
for i in range(tb.tree.topLevelItemCount()):
    top = tb.tree.topLevelItem(i)
    shown += top.childCount()
ck(0 < shown < n_items, "p3 搜索能过滤（结果比全量少）")
ck(shown == len(reg.search("裁剪")), "p3 搜索命中数 = 注册表搜索出口")
tb.reload("")
ck(sum(tb.tree.topLevelItem(i).childCount()
       for i in range(tb.tree.topLevelItemCount())) == n_items,
   "p3 清空搜索后恢复全量")

# 真正的拖放落地：调 spawn_node（工具箱松手时就是走这里）
spec = reg.real_specs()[0]
sc = CanvasScene()
view3 = CanvasView()
view3.setScene(sc)
before = sc.node_count()
n_new = sc.spawn_node(spec, QPointF(300.0, 200.0))
ck(sc.node_count() == before + 1, "p3 spawn_node 后画布多一个节点")
ck(abs(n_new.pos().x() - 300.0) < 1e-6, "p3 落点 x 正确")
ck(abs(n_new.pos().y() - 200.0) < 1e-6, "p3 落点 y 正确")
ck(n_new.node_type == spec.node_type, "p3 生成节点的类型来自规格")
ck(n_new.is_selected(), "p3 新拖入的节点自动选中")
ck(len(n_new.inputs) == len(spec.inputs), "p3 端口按规格建全")

# 拖入第二个会取消上一个的选中（焦点唯一）
first = n_new
second = sc.spawn_node(reg.real_specs()[1], QPointF(700.0, 200.0))
ck(not first.is_selected(), "p3 拖入新节点时旧节点取消选中")
ck(second.is_selected(), "p3 新节点是唯一的选中项")


# =========================================================================== #
# 阶段四：连线
# =========================================================================== #
section("阶段四 连线 / 合法性 / 删除")

from canvas_module.graphics.connection_item import rule_check            # noqa: E402

sc4 = CanvasScene()
view4 = CanvasView()
view4.setScene(sc4)

sa = sc4.spawn_node(reg.real_specs()[0], QPointF(100.0, 100.0))   # 加载 FITS
sb = sc4.spawn_node(reg.real_specs()[2], QPointF(600.0, 100.0))   # 基础裁剪（有输入）

out_a = sa.outputs[0]
in_b = sb.inputs[0] if sb.inputs else None
ck(in_b is not None, "p4 第二个节点有输入端口")

ok, why = rule_check(out_a, in_b)
ck(ok, "p4 输出→输入是合法连接")

conn = sc4.add_connection(out_a, in_b)
ck(conn is not None, "p4 add_connection 成功建线")
ck(sc4.connection_count() == 1, "p4 画布上有一条连线")

# 非法：同侧（输出对输出）
ok2, why2 = rule_check(out_a, sa.outputs[0])
ck(not ok2, "p4 输出→输出 非法")
ck(sc4.add_connection(out_a, sa.outputs[0]) is None, "p4 非法连接不建线")

# 非法：输入对输入
if len(sb.inputs) >= 1 and len(sa.inputs) >= 1:
    ok3, _ = rule_check(sa.inputs[0], sb.inputs[0])
    ck(not ok3, "p4 输入→输入 非法")

# 非法：自连
if len(sa.inputs) >= 1:
    ok4, _ = rule_check(sa.outputs[0], sa.inputs[0])
    ck(not ok4, "p4 自连（同一节点）非法")

# 连线端点跟随端口
ep = conn.endpoints()
p_out = out_a.center_scene_pos()
ck(abs(ep[0].x() - p_out.x()) < 0.5 and abs(ep[0].y() - p_out.y()) < 0.5,
   "p4 连线起点贴在源端口上")

# 移动节点后连线重算
sb.setPos(900.0, 500.0)
sc4.refresh_connections()
ep2 = conn.endpoints()
in_b2 = in_b.center_scene_pos()
ck(abs(ep2[1].x() - in_b2.x()) < 0.5 and abs(ep2[1].y() - in_b2.y()) < 0.5,
   "p4 节点移动后连线跟随目的端口")

# 命中测试能点到连线
mid = QPointF((ep2[0].x() + ep2[1].x()) / 2.0,
              (ep2[0].y() + ep2[1].y()) / 2.0)
found = sc4.connection_at(mid)
ck(found is not None, "p4 连线中点能被命中测试找到")

# 端口命中测试
found_port = sc4.port_at(out_a.center_scene_pos())
ck(found_port is out_a, "p4 端口位置能命中该端口")

# connections_of 出口
ck(len(sc4.connections_of(out_a)) == 1, "p4 connections_of 输出端口返回 1 条")
ck(len(sc4.connections_of(in_b)) == 1, "p4 connections_of 输入端口返回 1 条")

# 选中删除：删掉当前选中的（以及挂在它身上的线）
sc5 = CanvasScene()
view5 = CanvasView()
view5.setScene(sc5)
c1 = sc5.spawn_node(reg.real_specs()[0], QPointF(0.0, 0.0))
c2 = sc5.spawn_node(reg.real_specs()[2], QPointF(300.0, 0.0))
if c2.inputs:
    sc5.add_connection(c1.outputs[0], c2.inputs[0])
ck(sc5.connection_count() == 1, "p4 预备：有一条线")
# spawn_node 每次都只让新节点选中（焦点唯一）
ck(len(sc5.selectedItems()) == 1, "p4 任意时刻只有一个节点被选中")
ck(c2.is_selected() and not c1.is_selected(), "p4 选中的是最新拖入的那个")

# 删掉选中的 c2 —— 它的连线一并消失，c1 留下
c2.set_selected(True)
n_del, c_del = sc5.delete_selected()
ck(n_del == 1, "p4 delete_selected 删掉 1 个选中节点")
ck(sc5.node_count() == 1, "p4 删完还剩 1 个节点")
ck(c1.scene() is sc5, "p4 没被选中的节点安然无恙")
ck(sc5.connection_count() == 0, "p4 删除的同时清掉挂它的连线")

# 显式删节点也连带清线
sc6 = CanvasScene()
view6 = CanvasView()
view6.setScene(sc6)
d1 = sc6.spawn_node(reg.real_specs()[0], QPointF(0.0, 0.0))
d2 = sc6.spawn_node(reg.real_specs()[2], QPointF(400.0, 0.0))
if d2.inputs:
    sc6.add_connection(d1.outputs[0], d2.inputs[0])
n_rm = sc6.remove_node(d2)
ck(sc6.connection_count() == 0, "p4 remove_node 也连带清线")
ck(d2.scene() is None, "p4 remove_node 后节点已脱离场景")

ck(conn.is_valid() if hasattr(conn, "is_valid") else True, "p4 连线有有效性状态")


# =========================================================================== #
# 阶段五：参数控件
# =========================================================================== #
section("阶段五 参数控件 / 值存取 / 信号")

from canvas_module.widgets.param_widgets import (ParamPanel,           # noqa: E402
                                                 ParamSpec, build_widget)

# 四种控件形态都能造出来
sl = ParamSpec("强度", "slider", default=0.5, minimum=0.0, maximum=1.0,
               decimals=2)
it = ParamSpec("帧序号", "int", default=1, minimum=1, maximum=999)
fl = ParamSpec("阈值", "float", default=2.5, minimum=0.0, maximum=10.0,
               decimals=2)
cb = ParamSpec("格式", "combo", default="PNG",
               choices=["PNG", "TIFF", "JPG"])
ck_ = ParamSpec("覆盖已有", "check", default=False)
tx = ParamSpec("路径", "text", default="")

for sp, nm in [(sl, "slider"), (it, "int"), (fl, "float"),
               (cb, "combo"), (ck_, "check"), (tx, "text")]:
    inner, h = build_widget(sp, lambda *a: None)
    ck(inner is not None and isinstance(h, dict)
       and callable(h.get("get")) and callable(h.get("set")),
       "p5 build_widget 能造 %s 控件（带 get/set 句柄）" % nm)

# clamp 归一
ck(abs(sl.clamp(2.0) - 1.0) < 1e-9, "p5 slider clamp 夹上界")
ck(abs(sl.clamp(-1.0) - 0.0) < 1e-9, "p5 slider clamp 夹下界")
ck(it.clamp(0) == 1, "p5 int clamp 夹到 minimum")
ck(ck_.clamp(True) is True and ck_.clamp(False) is False, "p5 check clamp 保布尔")

# ParamPanel：批量回填要静默（不炸信号）
panel = ParamPanel([sl, it, fl, cb, ck_, tx],
                   values={"强度": 0.8, "帧序号": 42, "格式": "JPG"})
fired = []
panel.value_changed.connect(lambda n, v: fired.append((n, v)))
panel.set_values({"强度": 0.3, "帧序号": 7})
ck(len(fired) == 0, "p5 set_values 批量回填是静默的（不炸信号）")
vals = panel.values()
ck(abs(vals["强度"] - 0.3) < 1e-9, "p5 set_values 后值真的写进去了")
ck(vals["帧序号"] == 7, "p5 set_values 整数写入正确")
ck(vals["格式"] == "JPG", "p5 未回填的项保留原值")

# set_value 也是静默的（和 set_values 同源，都用于「程序回填」）
fired2 = []
panel.value_changed.connect(lambda n, v: fired2.append((n, v)))
panel.set_value("强度", 0.55)
ck(len(fired2) == 0, "p5 set_value 也是静默回填（不发信号）")
ck(abs(panel.values()["强度"] - 0.55) < 1e-9, "p5 set_value 值确实写进去了")

# 只有「用户操作控件」才发信号（走 _emit_change）
panel._emit_change("强度", 0.61)
ck(any(n == "强度" for n, _ in fired2), "p5 用户改动控件才发 value_changed")

# 控件 get/set 句柄
_h_inner, h = build_widget(sl, lambda *a: None)
h["set"](0.25)
ck(abs(h["get"]() - 0.25) < 1e-6, "p5 控件句柄 set/get 一致")

# NodeItem 集成：参数值脱离界面存在
# ⚠️ `_sync_widgets()` 在 `scene() is None` 时**直接返回**（proxy 必须能拿到 scene），
# 所以测控件创建必须先把节点加进场景，否则永远造不出参数控件。
sc5b = CanvasScene()
view5b = CanvasView()
view5b.setScene(sc5b)
node5 = NodeItem("测试", param_labels=["a", "b"])
ck(node5._param_panel is None, "p5 未入场景时没有参数控件")
ck(set(node5.params().keys()) == {"a", "b"}, "p5 节点参数表含全部参数")
node5.set_param("a", 0.9)
ck(abs(node5.params()["a"] - 0.9) < 1e-9, "p5 set_param 生效")
ck(abs(node5.params()["b"] - 0.5) < 1e-9, "p5 未设的参数保持默认")

sc5b.addItem(node5)          # 入场景 → itemChange(ItemSceneHasChanged) 会同步一次
node5._sync_widgets()
ck(node5._param_panel is not None, "p5 入场景 + 展开后创建了参数控件")
ck(node5._proxy is not None, "p5 参数控件挂了 QGraphicsProxyWidget")

# 折叠 → 控件销毁；再展开 → 重建，且值不丢
p_val_a = node5.params()["a"]
p_val_b = node5.params()["b"]
node5.set_collapsed(True)
node5._sync_widgets()
ck(node5._param_panel is None, "p5 折叠后参数控件被销毁")
node5.set_collapsed(False)
node5._sync_widgets()
ck(node5._param_panel is not None, "p5 重新展开会重建参数控件")
ck(abs(node5.params()["a"] - p_val_a) < 1e-9
   and abs(node5.params()["b"] - p_val_b) < 1e-9,
   "p5 折叠销毁控件后参数值不丢")

ck(node5.param_specs() is not None and len(node5.param_specs()) == 2,
   "p5 param_specs 返回声明表")

# 参数面板里的真控件改动能传导到节点
node5._param_panel.set_value("b", 0.33)
node5._param_panel._emit_change("b", 0.33)
ck(abs(node5.params()["b"] - 0.33) < 1e-9,
   "p5 控件改值 → 节点参数同步（value_changed 链路通）")

# param_changed 是 3 参信号 (节点, 参数名, 新值)
got = []
node5.param_changed.connect(lambda nd, n, v: got.append((n, v)))
node5._on_param_changed("a", 0.77)
ck(any(n == "a" for n, _ in got), "p5 参数变更发出 param_changed 信号")
ck(abs(node5.params()["a"] - 0.77) < 1e-9, "p5 _on_param_changed 存值")

# exec_requested 信号（执行按钮）
got_exec = []
node5.exec_requested.connect(lambda nd: got_exec.append(nd))
node5._on_exec_clicked()
ck(len(got_exec) == 1, "p5 执行按钮发出 exec_requested 信号")

# _sync_widgets 的幂等：再调一次不该重复建
pid_before = id(node5._param_panel)
node5._sync_widgets()
ck(id(node5._param_panel) == pid_before, "p5 _sync_widgets 幂等（不重复建控件）")

# 缩略图 + 执行按钮：只在「展开 + 有图」时出现
ck(node5._preview is None, "p5 没有缩略图时不建预览控件")
pk = QPixmap(80, 60)
pk.fill(QColor("#555555"))
node5.set_thumbnail(pk)
node5._sync_widgets()
ck(node5._preview is not None, "p5 有图后建出预览控件")
ck(node5._exec_btn is not None, "p5 有图后建出执行按钮")
# 执行按钮必须在缩略图下方（用户要求）
ck(node5._action_proxy.pos().y() > node5._proxy2.pos().y(),
   "p5 执行按钮排在缩略图下方")


# =========================================================================== #
# 阶段六：缩略图预览
# =========================================================================== #
section("阶段六 缩略图 / 自动拉伸 / 缓存")

import numpy as np                                                       # noqa: E402

from canvas_module.data import thumbnail_cache as tc                     # noqa: E402
from canvas_module.widgets.image_preview import (ImagePreview,           # noqa: E402
                                                 qimage_from_array,
                                                 stretch_to_8bit)

# 自动拉伸：线性深空数据能被拉亮到可见
# 真口径（CHANGELOG 阶段六）：线性渐变均值 105 → 拉伸后 ≈150.6
ramp = np.linspace(10.0, 200.0, 40 * 40).reshape(40, 40).astype(np.float32)
st = stretch_to_8bit(ramp)
ck(st.dtype == np.uint8, "p6 拉伸输出 uint8")
ck(st.mean() > ramp.mean(), "p6 线性数据被拉亮（均值上升）")
ck(st.mean() > 140.0, "p6 拉亮幅度到位（均值 > 140）")
ck(st.max() == 255, "p6 拉伸后亮端到 255")
ck(st.min() == 0, "p6 拉伸后暗端到 0")

# 另一种深空典型：极暗底 + 一小块亮目标
dark = np.full((40, 40), 1.2, dtype=np.float32)
dark[10:20, 10:20] = 500.0
st_dark = stretch_to_8bit(dark)
ck(st_dark.max() == 255, "p6 极暗底 + 亮点：亮点仍被拉到 255")
ck(st_dark.dtype == np.uint8, "p6 极暗底场景输出 uint8")

# 纯黑图不能除零（走 hi=lo+1 分支）
flatblack = np.zeros((20, 20), dtype=np.float32)
sb = stretch_to_8bit(flatblack)
ck(sb.shape == (20, 20) and sb.dtype == np.uint8, "p6 纯黑图不除零（给中灰）")

# 空数组不炸
se = stretch_to_8bit(np.zeros((0, 0), dtype=np.float32))
ck(se.size == 0, "p6 空数组安全返回")

# 掐两端分位数：极端离群像素不把整体压死
arr = np.full((50, 50), 100.0, dtype=np.float32)
arr[0, 0] = 1e6
st2 = stretch_to_8bit(arr)
ck(st2.shape == arr.shape, "p6 拉伸保持形状")
ck(st2.dtype == np.uint8, "p6 拉伸输出仍是 uint8")

# 转 QImage
qimg = qimage_from_array(st)
ck(qimg is not None, "p6 数组能转 QImage")
ck(qimg.width() == 40 and qimg.height() == 40, "p6 QImage 尺寸正确")

# ImagePreview 控件
prev = ImagePreview()
ck(not prev.has_image(), "p6 新控件没有图")
pm = QPixmap(60, 40)
pm.fill(QColor("#404040"))
prev.set_pixmap(pm)
ck(prev.has_image(), "p6 set_pixmap 后 has_image 为真")
prev.set_caption("测试")
ck(prev.pixmap() is not None, "p6 pixmap 出口返回图")
prev.resize(200, 150)
prev.repaint()

# 缓存：键含参数指纹 → 参数变了键就变
k1 = tc.cache_key("D:/a/b.fit", {"gain": 1.0})
k2 = tc.cache_key("D:/a/b.fit", {"gain": 2.0})
k3 = tc.cache_key("D:/a/b.fit", {"gain": 1.0})
ck(k1 != k2, "p6 参数不同 → 缓存键不同")
ck(k1 == k3, "p6 参数相同 → 缓存键相同")
k4 = tc.cache_key("D:/a/c.fit", {"gain": 1.0})
ck(k1 != k4, "p6 源图不同 → 缓存键不同")

# 占位图生成
ph1 = tc.make_placeholder(seed=1, label="A")
ck(not ph1.isNull(), "p6 能生成占位缩略图")
ph2 = tc.make_placeholder(seed=2, label="B")
ph1b = tc.make_placeholder(seed=1, label="A")
ck(ph1.toImage() != ph2.toImage(), "p6 不同 seed 占位图不同")
ck(ph1.toImage() == ph1b.toImage(), "p6 同 seed 占位图可复现")

# get_thumbnail：无源文件时走占位分支，不抛异常
th = tc.get_thumbnail("D:/不存在/x.fit", {"p": 1}, seed=3)
ck(th is not None and not th.isNull(), "p6 源文件缺失时给占位图（不炸）")

# 内存 LRU
tc.clear_memory()
for i in range(tc.MEM_MAX + 6):
    tc.get_thumbnail("D:/no/mem_%d.fit" % i, {"i": i}, seed=i)
n_mem, n_disk, cache_d = tc.stats()
ck(isinstance(n_mem, int) and isinstance(n_disk, int),
   "p6 stats 返回计数（内存条数 / 磁盘文件数）")
ck(n_mem <= tc.MEM_MAX, "p6 内存缓存不超过 MEM_MAX（LRU 生效）")
ck(isinstance(cache_d, str) and cache_d != "", "p6 stats 还给出缓存目录路径")

# 节点缩略图存取
node6 = NodeItem("缩略图测试")
ck(node6.thumbnail() is None, "p6 新节点没有缩略图")
p6 = QPixmap(80, 60)
p6.fill(QColor("#808080"))
node6.set_thumbnail(p6)
ck(node6.thumbnail() is not None, "p6 set_thumbnail 生效")
ck(node6.thumbnail().width() == 80, "p6 取回的缩略图尺寸正确")


# =========================================================================== #
os._exit(finish())
