# -*- coding: utf-8 -*-
"""v3.0.65 验证：天区分组门槛做成「每项目可调」的参数。

覆盖：
  A. normalize_pointing_tol / pointing_tol_of —— 取值与夹取
  B. detect_pointing_split(tol_pct=...) —— 门槛真的改变分簇结果
  C. split_sessions_by_pointing(tol_pct=...) —— 门槛透传到聚簇
  D. pipeline_runner.stackable_groups —— 读项目里的门槛
  E. 真数据：IC 4996 门槛 50%→2 片、5%→4 片、100%→1 片
  F. 界面：帧组卡有「天区门槛」输入框 + 「重新分组」按钮（不 show）
  G. 版本 3.0.65
"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "windows")

import project_model as pm
import pipeline_runner as plr

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PASS = 0
FAIL = 0
MSGS = []


def ok(name, cond, extra=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print("  PASS  %s" % name)
    else:
        FAIL += 1
        MSGS.append(name)
        print("  FAIL  %s%s" % (name, ("  -> " + str(extra)) if extra else ""))


# ---------------- A. 取值与夹取 ----------------
ok("A1 默认 50", pm.normalize_pointing_tol(None) == 50.0)
ok("A2 数字直接用", pm.normalize_pointing_tol(30) == 30.0)
ok("A3 带 % 号能解析", pm.normalize_pointing_tol("70%") == 70.0)
ok("A4 字符串数字", pm.normalize_pointing_tol("25") == 25.0)
ok("A5 0 / 负数 → 默认 50", pm.normalize_pointing_tol(0) == 50.0)
ok("A6 超上限夹到 100", pm.normalize_pointing_tol(999) == 100.0)
ok("A7 超下限夹到 5", pm.normalize_pointing_tol(1) == 5.0)
ok("A8 乱填 → 默认 50", pm.normalize_pointing_tol("abc") == 50.0)
ok("A9 pointing_tol_of 空项目 → (0.5, 0.5)", pm.pointing_tol_of({}) == (0.5, 0.5))
ok("A10 pointing_tol_of 30 → (0.3, 0.3)",
   pm.pointing_tol_of({"pointing_tol_pct": 30}) == (0.3, 0.3))
ok("A11 default_project 带默认 50",
   pm.default_project("t").get("pointing_tol_pct") == 50.0)

# ---------------- B/C. 门槛透传（打桩坐标，不依赖磁盘） ----------------
_FP, _CL = pm.frame_pointing, pm.cluster_by_pointing


def _stub_fp(p):
    """按文件名造坐标：A* → RA 300.0，B* → RA 300.4（差 0.4°）。视场 1.0°。"""
    n = os.path.basename(str(p)).upper()
    return ((300.4, 10.0, 1.0, 1.0) if n.startswith("B") else (300.0, 10.0, 1.0, 1.0))


def _real_cluster(pts, hx, hy):
    return _CL(pts, hx, hy)


pm.frame_pointing = _stub_fp
pm.cluster_by_pointing = _real_cluster

# 视场 1.0°，两簇差 0.4°：
#   门槛 50% → hx=0.5 > 0.4 → 合为 1 簇
#   门槛 30% → hx=0.3 < 0.4 → 分成 2 簇
frames = [{"path": "D:/x/A1.fit"}, {"path": "d:/x/B1.fit"}]
r50 = pm.detect_pointing_split(frames, tol_pct=50)
r30 = pm.detect_pointing_split(frames, tol_pct=30)
r100 = pm.detect_pointing_split(frames, tol_pct=100)
ok("B1 门槛 50% → 1 簇（偏移 0.4 < 0.5）", r50["n_clusters"] == 1, r50["n_clusters"])
ok("B2 门槛 30% → 2 簇（偏移 0.4 > 0.3）", r30["n_clusters"] == 2, r30["n_clusters"])
ok("B3 门槛 100% → 1 簇", r100["n_clusters"] == 1, r100["n_clusters"])
ok("B4 报告带 tol_pct", r30.get("tol_pct") == 30.0, r30.get("tol_pct"))
ok("B5 门槛 50 hx=0.5", abs(r50["half_fov_x"] - 0.5) < 1e-6, r50["half_fov_x"])
ok("B6 门槛 30 hx=0.3", abs(r30["half_fov_x"] - 0.3) < 1e-6, r30["half_fov_x"])
ok("B7 不传 tol_pct → 默认 50 行为不变",
   pm.detect_pointing_split(frames)["n_clusters"] == 1)

sess = [{"id": "s1", "kind": "light",
         "frames": [{"path": "D:/x/A1.fit"}, {"path": "D:/x/B1.fit"}]}]
n50 = pm.split_sessions_by_pointing(sess, tol_pct=50)
n30 = pm.split_sessions_by_pointing(sess, tol_pct=30)
ok("C1 重组：门槛 50% → 原样 1 组", len(n50) == 1, len(n50))
ok("C2 重组：门槛 30% → 2 组", len(n30) == 2, len(n30))
ok("C3 重组：帧守恒", sum(len(s["frames"]) for s in n30) == 2)

# ---------------- D. pipeline_runner 读项目门槛 ----------------
proj = {"id": "x", "raw_dir": "", "pointing_tol_pct": 30,
        "sessions": [dict(sess[0])]}
g30 = plr.stackable_groups(proj)
ok("D1 项目门槛 30% → 2 片", len(g30) == 2, len(g30))
proj["pointing_tol_pct"] = 50
ok("D2 项目门槛 50% → 0 片（同一片，退回整目录）",
   plr.stackable_groups(proj) == [])

pm.frame_pointing, pm.cluster_by_pointing = _FP, _CL

# ---------------- E. 真数据（IC 4996） ----------------
lib = os.path.join(os.environ.get("APPDATA", ""), "AstroImageFilter", "projects.json")
projs = []
if os.path.isfile(lib):
    try:
        d = json.load(open(lib, encoding="utf-8"))
        projs = d if isinstance(d, list) else d.get("projects", [])
    except Exception:
        pass

ic = [x for x in projs if "IC 4996" in str(x.get("name") or "")
      or "IC 4996" in str(x.get("raw_dir") or "")]
if ic and os.path.isdir(str(ic[0].get("raw_dir") or "")):
    got = {}
    for tol in (5, 30, 50, 100):
        p = dict(ic[0])
        p["pointing_tol_pct"] = tol
        got[tol] = len(plr.stackable_groups(p))
    ok("E1 门槛 50% → 2 片（默认口径不变）", got[50] == 2, got)
    ok("E2 门槛 100% → 0 片（被合成一片）", got[100] == 0, got)
    ok("E3 门槛 5% → 比 50% 分得更细", got[5] > got[50], got)
    ok("E4 门槛 30% → 仍 2 片", got[30] == 2, got)
    print("      真数据 IC 4996：门槛 5%%→%d 片  30%%→%d 片  50%%→%d 片  100%%→%d 片"
          % (got[5], got[30], got[50], got[100]))
else:
    print("  (跳过 E：磁盘上没找到 IC 4996)")
    ok("E1 跳过（没数据）", True)
    ok("E2 跳过（没数据）", True)
    ok("E3 跳过（没数据）", True)
    ok("E4 跳过（没数据）", True)

# ---------------- F. 界面（不 show） ----------------
try:
    from PySide6.QtWidgets import QApplication
    import project_lib_qt as plq
    app = QApplication.instance() or QApplication(sys.argv)
    view = plq.ProjectDetailView()
    ok("F1 有 tol_edit 输入框", hasattr(view, "tol_edit"))
    ok("F2 输入框 objectName", view.tol_edit.objectName() == "pointingTolEdit",
       view.tol_edit.objectName())
    ok("F3 有 _tol_pct 方法", callable(getattr(view, "_tol_pct", None)))
    ok("F4 有 _resplit_pointing 方法",
       callable(getattr(view, "_resplit_pointing", None)))
    view.tol_edit.setText("30")
    ok("F5 _tol_pct 读控件", view._tol_pct() == 30.0, view._tol_pct())
    view.tol_edit.setText("abc")
    ok("F6 乱填回退默认 50", view._tol_pct() == 50.0, view._tol_pct())
    # 保存时写回项目
    view.proj = {"id": "t", "raw_dir": ""}
    view.tol_edit.setText("35")
    view.collect_to_project()
    ok("F7 保存写回 pointing_tol_pct=35",
       view.proj.get("pointing_tol_pct") == 35.0,
       view.proj.get("pointing_tol_pct"))
except Exception as e:
    ok("F0 界面探针可运行", False, e)

# ---------------- G. 版本 ----------------
vers = [re.search(r'__version__\s*=\s*"([^"]+)"',
                  open(os.path.join(HERE, f), encoding="utf-8").read()).group(1)
        for f in ("project_lib_qt.py", "astro_filter_gui_qt.py", "stack_page_qt.py")]
ok("G1 三处版本一致", len(set(vers)) == 1, vers)
ok("G2 版本 >= 3.0.65",
   tuple(int(x) for x in vers[0].split(".")) >= (3, 0, 65), vers[0])

print("\n==== v3.0.65  %d PASS / %d FAIL ====" % (PASS, FAIL))
for m in MSGS:
    print("  ! " + m)
sys.stdout.flush()
os._exit(1 if FAIL else 0)
