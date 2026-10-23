# -*- coding: utf-8 -*-
"""_selftest_3022_pipeline.py —— 自动处理后台队列 + 左下角进度卡片 + 详情页返回

v3.0.24 重写：顶部 PipelineBar 已移除，改为 pipeline_runner 独立后台执行器
（FIFO 队列）+ 左下角 PipelineCard 浮层。详情页改单页紧凑布局（无左导航分页）。

离屏运行（QT_QPA_PLATFORM=offscreen）。真实入队测试用「空临时目录」作素材：
worker 会真实启动并在筛选阶段以「没有可识别的图像文件」快速失败——借此验证
完整的 队列 → worker → 错误回报 链路，不触碰真实图像数据。
"""
import os
import sys
import tempfile
import time

# v3.0.34：三档筛选参数自本期起可由用户自定义落盘
# （config_dir()/screen_presets.json）。本套第 1 节断言的是**内置默认**
# （严格档 min_stars=80、粗略档关上限关轨迹…），不隔离配置目录的话，
# 用户一旦在齿轮弹框里改过值，这里就会「假失败」。
os.environ["ASTRO_FILTER_CONFIG_DIR"] = tempfile.mkdtemp(prefix="aif_st3022_")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

app = QApplication(sys.argv)

import astro_filter_gui_qt as G          # noqa: E402
import project_model as pm               # noqa: E402
import pipeline_runner as plr            # noqa: E402
import project_lib_qt as L               # noqa: E402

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


print("== 1. 参数构造（纯函数） ==")
fp = pm.filter_params_for_project({"screen": "coarse"})
chk("1 粗略档 fwhm_max 判据关闭", fp["enable_fwhm_max"] is False, fp)
chk("2 粗略档轨迹判据关闭", fp["enable_trail"] is False, fp)
fp2 = pm.filter_params_for_project({"screen": "strict"})
chk("3 严格档 min_stars=80 且为 int", fp2["min_stars"] == 80
    and isinstance(fp2["min_stars"], int), fp2["min_stars"])
# base_filter_params 与 PARAM_GROUPS 默认值一致性（防漂移）
pg = {}
for _g, specs in G.PARAM_GROUPS:
    for sp in specs:
        if sp.get("pkey"):
            pg[sp["pkey"]] = sp["default"]
base = pm.base_filter_params()
diff = {k: (pg.get(k), base.get(k)) for k in pg
        if k in base and pg[k] != base[k]}
chk("4 base_filter_params 与 PARAM_GROUPS 默认值一致", not diff, diff)

proj = pm.default_project("参数测试")
sp = plr.stack_params_for_project(proj)
chk("5 堆栈参数 kappa 浮点 3.0", sp["kappa"] == 3.0, sp["kappa"])
# v3.0.57：新建默认改为「不分段：全部帧一起叠加」→ 默认就是 off
chk("6 默认 seg=不分段 → segment off", sp["segment_mode"] == "off",
    sp["segment_mode"])
proj["process"]["seg"] = pm.SEG_TEXTS[0]
chk("6b v3.1.87 分段已下线：历史值「只堆最大段」也一律下发 off",
    plr.stack_params_for_project(proj)["segment_mode"] == "off")
proj["process"]["seg"] = pm.SEG_TEXTS[1]
chk("7 v3.1.87 逐段全部输出分支恒关（is_seg_all 恒 False）",
    plr.is_seg_all(proj) is False, proj["process"]["seg"])
proj["process"]["seg"] = pm.SEG_TEXTS[-1]   # v3.0.51：不分段（末项，不再依赖硬编码索引 3）
sp2 = plr.stack_params_for_project(proj)
chk("8 不分段 → segment off + seg_min_frac 0",
    sp2["segment_mode"] == "off" and sp2["seg_min_frac"] == 0.0, sp2)
proj["output"]["keep_process"] = False
sp3 = plr.stack_params_for_project(proj)
chk("9 不保留过程文件 → clean_process 且关报告",
    sp3["clean_process"] is True and sp3["save_report"] is False, sp3)

print("== 2. 主窗口装配：队列 + 卡片 ==")
w = G.MainWindow()
chk("10 pipeline_queue 装配", type(w.pipeline_queue).__name__
    == "ProjectPipelineQueue")
chk("11 pipeline_card 装配", type(w.pipeline_card).__name__ == "PipelineCard")
chk("12 顶部 PipelineBar 已移除", not hasattr(w, "pipeline_bar"))
chk("13 不再向进度卡片注入手动执行上报（v3.0.78：手动执行不进自动处理卡）",
    getattr(w.filter_page, "_pipeline_hook", None) is None and
    (w.stack_page is None or
     getattr(w.stack_page, "_pipeline_hook", None) is None))

print("== 3. 入队校验（只认 raw_dir 最顶层地址） ==")
bad = pm.default_project("无目录")
bad["raw_dir"] = ""
n_snap = []
w.pipeline_queue.sig_snapshot.connect(lambda items: n_snap.append(len(items)))
w.run_project_from_library(bad)
chk("14 raw_dir 为空 → 拒绝入队", not w.pipeline_queue.snapshot()
    and not n_snap, w.pipeline_queue.snapshot())
bad2 = pm.default_project("目录不存在")
bad2["raw_dir"] = "Z:/no_such_dir_xxx"
w.run_project_from_library(bad2)
chk("15 raw_dir 不存在 → 拒绝入队", not w.pipeline_queue.snapshot())

print("== 4. 队列逻辑（不启动 worker 的直接态） ==")
q = w.pipeline_queue
p1 = pm.default_project("甲")
p2 = pm.default_project("乙")
q._pending = [p1, p2]
q._emit_snapshot()
snap = q.snapshot()
chk("16 快照两项均 pending", [x["state"] for x in snap] == ["pending"] * 2,
    snap)
chk("17 position_of 排队位次", q.position_of(p2["id"]) == 3,
    q.position_of(p2["id"]))
r = q.cancel(p1["id"])
chk("18 取消排队项 → removed 且出队",
    r == "removed" and q.position_of(p1["id"]) == 0, r)
q._pending = []
q._emit_snapshot()

print("== 5. 真实入队（空目录 → 快速失败全链路） ==")
tmp = tempfile.mkdtemp(prefix="aif_q_")
ok_proj = pm.default_project("空目录项目")
ok_proj["raw_dir"] = tmp
done_events = []
q.sig_project_done.connect(lambda pid, ok, msg: done_events.append((pid, ok, msg)))
w.run_project_from_library(ok_proj)
chk("19 空目录可入队并立即运行", q.busy(), q.snapshot())
# 等 worker 失败收尾（引擎找不到图像文件会立刻报错，8s 足够）
t0 = time.time()
while time.time() - t0 < 8 and not done_events:
    app.processEvents()
    time.sleep(0.05)
chk("20 worker 失败经 sig_project_done 回报（ok=False）",
    len(done_events) == 1 and done_events[0][1] is False,
    done_events)
chk("21 失败原因=没有可识别图像", bool(done_events) and
    "没有可识别的图像文件" in done_events[0][2], done_events)
t0 = time.time()
while time.time() - t0 < 3 and q.busy():
    app.processEvents()
    time.sleep(0.05)
chk("22 失败后队列回空闲", not q.busy())

print("== 6. 卡片呈现 ==")
card = w.pipeline_card
card.on_snapshot([{"id": "a", "name": "M42", "state": "running"},
                  {"id": "b", "name": "M31", "state": "pending"}])
chk("23 排队行渲染（1 个排队）", card.pend_lay.count() == 1,
    card.pend_lay.count())
chk("24 运行项目名上卡（v3.0.45 起「项目：」行并入摘要行）",
    "M42" in card.summary_lb.text(), card.summary_lb.text())
card.on_stage("a", "filter", 5, 10)
chk("25 进度条跟进 5/10", card.prog.value() == 5 and card.prog.maximum() == 10,
    (card.prog.value(), card.prog.maximum()))
card.on_stage("a", "align", 1, 4)
chk("26 阶段推进 → filter 节点 done",
    card.nodes._state.get("filter") == "done", card.nodes._state)
card.on_project_done("a", True, "完成：OK 8 / BAD 2")
chk("27 完成 → 全节点 done", all(s == "done" for s in card.nodes._state.values()),
    card.nodes._state)
chk("28 卡片不再有「手动执行」行 / 事件入口（v3.0.78 整块撤除）",
    not hasattr(card, "manual_lb") and not hasattr(card, "manual_event"))
card.on_snapshot([])          # 队列跑空（模拟唯一项目跑完）
chk("29 队列跑空后摘要改报「已完成：项目名」（不再被手动消息顶掉）",
    "已完成" in card.summary_lb.text() and "M42" in card.summary_lb.text(),
    card.summary_lb.text())

print("== 7. 详情页单页布局 ==")
d = L.ProjectDetailView()
chk("30 无左导航/分页（nav/pages 属性已删）",
    not hasattr(d, "nav") and not hasattr(d, "pages"))
chk("31 GroupNavWidget 类已移除", not hasattr(L, "GroupNavWidget"))
# v3.1.9：帧组树挂回「文件夹子行」后，高度上限由 8 行放宽到 12 行 —— 断言改为
# 「按代码算出的上限」比对，以后再调行数上限不必回来改这一条。
chk("32 帧组树限高内嵌（3~12 行）",
    d.tree.maximumHeight() <= d._tree_height_for(12)
    and d.tree.minimumHeight() >= d._tree_height_for(3),
    (d.tree.minimumHeight(), d.tree.maximumHeight()))
d.load_project(pm.default_project("布局"))
# v3.0.26：状态控件已删（status 不再登记），关键字段改为校验现存字段
# v3.0.30：name / camera_model / cover_hint 随三卡合并下线，改校验并入处理卡的字段
# v3.1.52：save_fits 开关下线（四个输出开关改成恒 True，界面无控件）→ 换成 process_dir
need = ["kappa", "screen", "stack", "gain", "sensor_temp", "binning", "filters",
        "calib_mode", "dark_lib", "out_dir", "process_dir", "inherit_hint", "stat"]
chk("33 关键字段全部登记", all(k in d._w for k in need),
    [k for k in need if k not in d._w])
crumb = getattr(d, "crumb_lib", None)
chk("34 面包屑仍在", crumb is not None and crumb.text() == "项目库 /")
fired = []
d.onBack.connect(lambda: fired.append(1))
if crumb is not None:
    from PySide6.QtCore import QEvent, QPointF, Qt as _Qt
    from PySide6.QtGui import QMouseEvent
    ev = QMouseEvent(QEvent.MouseButtonRelease, QPointF(1, 1),
                     _Qt.LeftButton, _Qt.LeftButton, _Qt.NoModifier)
    d.eventFilter(crumb, ev)
chk("35 面包屑点击 → onBack", len(fired) == 1, fired)
try:
    from PySide6.QtGui import QShortcut
    shorts = d.findChildren(QShortcut)
    chk("36 ESC 快捷键仍在", any(s.key().toString() in ("Esc", "Escape")
                                 for s in shorts),
        [s.key().toString() for s in shorts])
except Exception as e:
    chk("36 ESC 快捷键仍在", False, repr(e))

print("== 8. 浮层底板绘制（v3.0.28 回归：底板必须真的看得见） ==")
# 背景：v3.0.24 的底板只靠 setStyleSheet 上色，且 NodeStrip.paintEvent 里漏了
# QRectF 的 import —— 每次重绘都抛 NameError，三个节点永远画不出来；同时底板
# 取色与身后的 Fluent 卡片同色（都 #2b2b2b），看起来就像「没有背景填充」。
# 这一节把「画得出来」和「看得见」两件事都钉住。
from PySide6.QtGui import QColor as _QC                     # noqa: E402

card.show_card()
card.on_snapshot([{"id": "a", "name": "M42", "state": "running"},
                  {"id": "b", "name": "M31", "state": "pending"}])
card.on_stage("a", "filter", 5, 10)
for _ in range(4):
    app.processEvents()

chk("37 底板改为自绘（PipelineCard.paintEvent 有实现）",
    "paintEvent" in G.PipelineCard.__dict__)
chk("38 底板带 WA_StyledBackground 兜底",
    card.testAttribute(G.Qt.WA_StyledBackground))

# 通用护栏：任何 paintEvent 抛异常都会让 grab() 直接把异常抛回 Python。
_paint_err = None
try:
    _card_img = card.grab()
except Exception as exc:                                     # pragma: no cover
    _paint_err = repr(exc)
chk("39 卡片整树重绘无异常（NodeStrip 不再抛 NameError）",
    _paint_err is None, _paint_err)

_strip_err = None
try:
    card.nodes.grab()
except Exception as exc:                                     # pragma: no cover
    _strip_err = repr(exc)
chk("40 节点条单独重绘无异常", _strip_err is None, _strip_err)

# 视觉可辨性：卡片内部 vs 紧邻卡片外侧，必须能拉开明显灰度差
_win_img = w.grab().toImage()
_g = card.geometry()


def _px(x, y):
    _c = _QC(_win_img.pixel(x, y))
    return (_c.red() + _c.green() + _c.blue()) // 3


_inside = _px(_g.x() + 10, _g.y() + _g.height() // 2)
_outside = _px(_g.x() - 12, _g.y() + _g.height() // 2)
chk("41 底板与身后内容灰度差 >= 12（看得出是浮层）",
    _inside - _outside >= 12, "in=%d out=%d" % (_inside, _outside))
chk("42 卡片内部为抬升表面色 #333333",
    _QC(_win_img.pixel(_g.x() + 10, _g.y() + _g.height() // 2)).name()
    == card.BG.name(),
    _QC(_win_img.pixel(_g.x() + 10, _g.y() + _g.height() // 2)).name())

# 底板必须包得住内容：on_snapshot 刚插进排队行时布局 sizeHint 还停在上一帧，
# 只调一次 adjustSize() 会让底板比内容矮一截（真机中文折行后尤其明显）。
from PySide6.QtWidgets import QWidget as _QW                  # noqa: E402


def _content_bottom(_c):
    _n = 0
    for _ch in _c.findChildren(_QW):
        if _ch.isVisible():
            try:
                _n = max(_n, _ch.mapTo(_c, _ch.rect().topLeft()).y() + _ch.height())
            except Exception:
                pass
    return _n


card.on_snapshot([{"id": "a", "name": "M42 猎户座大星云", "state": "running"},
                  {"id": "b", "name": "M31 仙女座大星系", "state": "pending"},
                  {"id": "c", "name": "NGC 7000 北美洲星云", "state": "pending"}])
for _ in range(4):
    app.processEvents()
_need = _content_bottom(card)
chk("43 底板高度包住全部内容（含 2 行排队）",
    card.height() >= _need, "height=%d 内容底=%d" % (card.height(), _need))
chk("44 高度已收敛（height == sizeHint）",
    card.height() == card.sizeHint().height(),
    "height=%d hint=%d" % (card.height(), card.sizeHint().height()))

print()
print("v3.0.28 pipeline selftest: %d/%d ok" % (_ok, _all))
sys.exit(0 if _ok == _all else 1)
