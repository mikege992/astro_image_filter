# -*- coding: utf-8 -*-
"""v3.0.64 验证：一键执行改为**按坐标**分天区（不再按帧组）。

覆盖：
  A. collect_stackable_frames —— 汇总规则（只 light/color、跳 STACK_、去重）
  B. stackable_groups —— 按坐标聚簇，1 片返回空、多片各出一组
  C. 真数据 C27 —— 旧逻辑 4 组 → 新逻辑 0 组（一片天区，整目录堆一张）
  D. 真数据 IC 4996 —— 仍是 2 片，没被改坏
  E. 版本同步 3.0.64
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


def _proj(sessions=None, raw_dir=""):
    return {"id": "x", "name": "t", "raw_dir": raw_dir, "sessions": sessions or []}


def _mk_frame(path, ra=None, dec=None):
    return {"path": path, "ra": ra, "dec": dec}


# ---------------- A. collect_stackable_frames ----------------
# 用真帧头构造（避免 mock）：直接借 C27 的一帧当模板太依赖磁盘，
# 这里只测「筛选规则」——靠 kind 与 STACK_ 前缀。
sess = [
    {"kind": "light", "frames": [_mk_frame("a/light1.fit"), _mk_frame("a/light2.fit")]},
    {"kind": "color", "frames": [_mk_frame("b/color1.fit")]},
    {"kind": "dark", "frames": [_mk_frame("c/dark1.fits")]},          # 应排除
    {"kind": "flat", "frames": [_mk_frame("c/flat1.fits")]},          # 应排除
    {"kind": "light", "frames": [_mk_frame("a/STACK_old.fit")]},      # 应排除
    {"kind": "light", "frames": [_mk_frame("a/light1.fit")]},         # 重复 → 去重
]
got = plr.collect_stackable_frames(_proj(sess))
ok("A1 只收 light/color", all(("dark" not in p and "flat" not in p) for p in got), got)
ok("A2 跳过 STACK_ 开头", not any("STACK_" in p for p in got), got)
ok("A3 去重", len(got) == len(set(got)), got)
ok("A4 帧数 = 3（light2 + color1 + light1）", len(got) == 3, got)
ok("A5 路径排序稳定", got == sorted(got), got)
ok("A6 字符串帧（非 dict）也能收", len(plr.collect_stackable_frames(
    _proj([{"kind": "light", "frames": ["z/x.fit", {"path": "z/y.fit"}]}]))) == 2)

# ---------------- B. stackable_groups 按坐标 ----------------
# B1: 全部同坐标 → 1 片 → 返回空
one = _proj([{"kind": "light", "frames": [_mk_frame("p/1.fit"), _mk_frame("p/2.fit")]}])
_orig_pointing, _orig_cluster = pm.frame_pointing, pm.cluster_by_pointing
pm.frame_pointing = lambda p: (100.0, 20.0, 2.0, 3.0)
pm.cluster_by_pointing = lambda pts, hx, hy: [list(range(len(pts)))] if False else [[p for _r, _d, p in pts]]
ok("B1 同一片天区 → 返回空", plr.stackable_groups(one) == [])

# B2: 两片 → 返回 2 组
def _fp_split(p):
    return (100.0, 20.0, 2.0, 3.0) if "/A/" in p else (110.0, 30.0, 2.0, 3.0)


pm.frame_pointing = _fp_split
pm.cluster_by_pointing = lambda pts, hx, hy: [
    [p for r, _d, p in pts if abs(r - 100.0) < 1.0],
    [p for r, _d, p in pts if abs(r - 110.0) < 1.0],
]
two = _proj([{"kind": "light", "frames": [_mk_frame("q/A/1.fit"), _mk_frame("q/A/2.fit"),
                                          _mk_frame("q/B/3.fit")]}])
gs = plr.stackable_groups(two)
ok("B2 两片天区 → 2 组", len(gs) == 2, len(gs))
ok("B3 组内帧数对（2 帧 + 1 帧）", sorted(len(g["frames"]) for g in gs) == [1, 2],
   [len(g["frames"]) for g in gs])
ok("B4 帧守恒（不丢不重）",
   sorted(f for g in gs for f in g["frames"]) == sorted(["q/A/1.fit", "q/A/2.fit", "q/B/3.fit"]))
ok("B5 带 label/note/seq", all(g.get("label") and g.get("note") and g.get("seq") for g in gs))

# B6: 只有 1 帧 → 返回空
pm.frame_pointing = _orig_pointing
pm.cluster_by_pointing = _orig_cluster
ok("B6 只有 1 帧 → 返回空", plr.stackable_groups(
    _proj([{"kind": "light", "frames": [_mk_frame("s/only.fit")]}])) == [])

# B7: 没有任何帧 → 返回空
ok("B7 空项目 → 返回空", plr.stackable_groups(_proj([])) == [])

# B8: 校准帧全被排除 → 返回空
ok("B8 只有校准帧 → 返回空", plr.stackable_groups(
    _proj([{"kind": "dark", "frames": [_mk_frame("t/d1.fit"), _mk_frame("t/d2.fit")]}])) == [])

# ---------------- C/D. 真数据 ----------------
lib = os.path.join(os.environ.get("APPDATA", ""), "AstroImageFilter", "projects.json")
projs = []
if os.path.isfile(lib):
    try:
        d = json.load(open(lib, encoding="utf-8"))
        projs = d if isinstance(d, list) else d.get("projects", [])
    except Exception as e:
        print("  (读库失败：%s)" % e)

c27 = [x for x in projs if "C27" in str(x.get("name") or "")]
if c27 and os.path.isdir(str(c27[0].get("raw_dir") or "")):
    n_sess = len([s for s in (c27[0].get("sessions") or [])
                  if s.get("kind") in ("light", "color")])
    gs = plr.stackable_groups(c27[0])
    ok("C1 C27 旧逻辑确实是多组（>=2 个帧组）", n_sess >= 2, n_sess)
    ok("C2 C27 新逻辑 → 0 组（一片天区，整目录堆一张）", gs == [], len(gs))
else:
    print("  (跳过 C：磁盘上没找到 C27)")

ic = [x for x in projs if "IC 4996" in str(x.get("name") or "")
      or "IC 4996" in str(x.get("raw_dir") or "")]
if ic and os.path.isdir(str(ic[0].get("raw_dir") or "")):
    gs2 = plr.stackable_groups(ic[0])
    ok("D1 IC 4996 仍是 2 片", len(gs2) == 2, len(gs2))
    ok("D2 IC 4996 帧守恒 849",
       sum(len(g["frames"]) for g in gs2) == 849, sum(len(g["frames"]) for g in gs2))
else:
    print("  (跳过 D：磁盘上没找到 IC 4996)")

# ---------------- E. 版本 ----------------
vers = [re.search(r'__version__\s*=\s*"([^"]+)"',
                  open(os.path.join(HERE, f), encoding="utf-8").read()).group(1)
        for f in ("project_lib_qt.py", "astro_filter_gui_qt.py", "stack_page_qt.py")]
ok("E1 三处版本一致", len(set(vers)) == 1, vers)
ok("E2 版本 >= 3.0.64",
   tuple(int(x) for x in vers[0].split(".")) >= (3, 0, 64), vers[0])

print("\n==== v3.0.64  %d PASS / %d FAIL ====" % (PASS, FAIL))
for m in MSGS:
    print("  ! " + m)
sys.stdout.flush()
os._exit(1 if FAIL else 0)
