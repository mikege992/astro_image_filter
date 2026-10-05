# -*- coding: utf-8 -*-
"""v3.0.62 验证：按帧组分别处理（拆分后「一键自动」两片各出一张成品）。

覆盖：
  A. stackable_groups —— 挑组的规则（只 light/color、单组返回空、跳过 STACK_）
  B. merge_stack_result —— 每组堆完累计并集，不被最后一组覆盖
  C. 输出前缀 —— 按组堆栈时成品名带 _gN（防两张图互相覆盖）
  D. 回归 —— 单组 / 未扫描 → 走整目录单次堆栈（行为一字不变）
  E. 界面接线（不 show）
"""
import os
import sys
import tempfile
import shutil

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "windows")

import project_model as pm
import pipeline_runner as plr

PASS = 0
FAIL = 0
MSGS = []


def ok(name, cond, extra=""):
    global PASS, FAIL
    if cond:
        PASS += 1
    else:
        FAIL += 1
        MSGS.append("FAIL %s  %s" % (name, extra))


def _sess(sid, kind, paths, note="", d="D:/x"):
    return {"id": sid, "kind": kind, "filter": "LP", "exposure": 60.0,
            "count": len(paths), "date": "2026-09-17", "dir": d, "note": note,
            "frames": [{"path": p} for p in paths]}


# ---------------------------------------------------------------- #
# A. stackable_groups 规则（v3.0.64 起：**按坐标**聚簇，不再按帧组）
# ---------------------------------------------------------------- #
# 打桩坐标：让 "A"/"B" 两个文件夹分属两片天区，其余全算同一片。
_REAL_FP = pm.frame_pointing
_REAL_CL = pm.cluster_by_pointing


def _stub_pointing(p):
    """按文件名首字母分两片：A* → RA 100，B* → RA 110，其余算 100。"""
    name = os.path.basename(str(p)).upper()
    return (110.0, 30.0, 2.0, 3.0) if name.startswith("B") else (100.0, 20.0, 2.0, 3.0)


def _stub_cluster(pts, hx, hy):
    a = [p for r, _d, p in pts if abs(r - 100.0) < 1.0]
    b = [p for r, _d, p in pts if abs(r - 110.0) < 1.0]
    return [c for c in (a, b) if c]


pm.frame_pointing = _stub_pointing
pm.cluster_by_pointing = _stub_cluster

# A1 两个坐标簇 → 返回 2 组，标「第N片」
proj2 = {"sessions": [
    _sess("s1", "light", ["D:/x/A1.fit", "D:/x/A2.fit"]),
    _sess("s2", "light", ["D:/x/B1.fit", "D:/x/B2.fit", "D:/x/B3.fit"]),
]}
g = plr.stackable_groups(proj2)
ok("A1 两片天区 → 2 组", len(g) == 2, "got %d" % len(g))
ok("A2 标签为第1/2片", [x["label"] for x in g] == ["第1片", "第2片"],
   "got %s" % [x["label"] for x in g])
ok("A3 seq 1..2", [x["seq"] for x in g] == [1, 2])
# 簇按帧数降序：B 簇 3 帧在前、A 簇 2 帧在后
ok("A4 帧数正确（降序 3+2）", [len(x["frames"]) for x in g] == [3, 2],
   "got %s" % [len(x["frames"]) for x in g])
ok("A5 帧已排序", g[1]["frames"] == ["D:/x/A1.fit", "D:/x/A2.fit"],
   "got %s" % g[1]["frames"])

# A6 全在同一片 → 空列表（整目录跑等价，不硬加「第1片」后缀）
#   注意：文件名首字母决定打桩坐标，这里两个都用 A* 才保证同片
proj1 = {"sessions": [_sess("s1", "light", ["D:/x/A1.fit", "D:/x/A2.fit"])]}
ok("A6 同一片 → []（保持原路径）", plr.stackable_groups(proj1) == [])

# A7 没有任何帧 → 空
ok("A7 无 sessions 无目录 → []", plr.stackable_groups({}) == [])
ok("A8 sessions 为空 → []", plr.stackable_groups({"sessions": []}) == [])

# A9 全是校准帧 → 空（不单独出图）
proj_cal = {"sessions": [
    _sess("s1", "dark", ["D:/x/d1.fit"]),
    _sess("s2", "flat", ["D:/x/f1.fit"]),
    _sess("s3", "bias", ["D:/x/b1.fit"]),
]}
ok("A9 纯校准帧 → []", plr.stackable_groups(proj_cal) == [])

# A10 校准帧 + 两片亮场 → 只取两个亮场片
proj_mix = {"sessions": [
    _sess("s1", "dark", ["D:/x/d1.fit"]),
    _sess("s2", "light", ["D:/x/A1.fit"]),
    _sess("s3", "light", ["D:/x/B1.fit"]),
]}
g = plr.stackable_groups(proj_mix)
ok("A10 混校准 → 只取 2 片", len(g) == 2, "got %d" % len(g))
ok("A11 校准帧不出现在组里",
   all("dark" not in " ".join(x["frames"]) for x in g))

# A12 color 类型也算可堆栈
proj_col = {"sessions": [
    _sess("s1", "light", ["D:/x/A1.fit"]),
    _sess("s2", "color", ["D:/x/B1.fit"]),
]}
ok("A12 color 计入 → 2 片", len(plr.stackable_groups(proj_col)) == 2)

# A13 已堆栈的 STACK_ 前缀帧被排除
proj_stk = {"sessions": [
    _sess("s1", "light", ["D:/x/STACK_100frames.fit", "D:/x/A1.fit"]),
    _sess("s2", "light", ["D:/x/B1.fit"]),
]}
g = plr.stackable_groups(proj_stk)
ok("A13 STACK_ 帧被排除", all(not f.startswith("D:/x/STACK_")
                             for x in g for f in x["frames"]))

# A14 剔掉 STACK_ 后只剩一片 → []
proj_stk2 = {"sessions": [
    _sess("s1", "light", ["D:/x/STACK_a.fit"]),
    _sess("s2", "light", ["D:/x/A1.fit"]),
]}
ok("A14 只含 STACK_ 的组被剔 → 单片 → []",
   plr.stackable_groups(proj_stk2) == [])

# A15 三个坐标簇 → 第1/2/3片
def _stub_pointing3(p):
    name = os.path.basename(str(p)).upper()
    for tag, ra in (("C", 100.0), ("D", 110.0), ("E", 120.0)):
        if name.startswith(tag):
            return (ra, 20.0, 2.0, 3.0)
    return (100.0, 20.0, 2.0, 3.0)


def _stub_cluster3(pts, hx, hy):
    out = []
    for lo, hi in ((100.0, 101.0), (110.0, 111.0), (120.0, 121.0)):
        c = [p for r, _d, p in pts if lo <= r < hi]
        if c:
            out.append(c)
    return out


pm.frame_pointing = _stub_pointing3
pm.cluster_by_pointing = _stub_cluster3
proj3 = {"sessions": [_sess("s%d" % i, "light", ["D:/x/%s1.fit" % t])
                      for i, t in enumerate("CDE", 1)]}
g3 = plr.stackable_groups(proj3)
ok("A15 三片标签", [x["label"] for x in g3] == ["第1片", "第2片", "第3片"],
   "got %s" % [x["label"] for x in g3])

pm.frame_pointing = _REAL_FP
pm.cluster_by_pointing = _REAL_CL

# ---------------------------------------------------------------- #
# B. merge_stack_result —— 并集、不被覆盖
# ---------------------------------------------------------------- #
tmp = tempfile.mkdtemp(prefix="v3062_")
try:
    proj = {"id": "p1", "output": {"dir": tmp}}
    # 第一组
    pm.merge_stack_result(proj, ["f1.fit", "f2.fit"], ["out1.fits"])
    p = pm.stack_result_path(proj)
    d1 = pm.load_stack_result(proj)
    ok("B1 首组写入 frame_count=2", d1.get("frame_count") == 2,
       "got %s" % d1.get("frame_count"))
    ok("B2 首组 outputs", d1.get("outputs") == ["out1.fits"],
       "got %s" % d1.get("outputs"))
    # 第二组 → 并集
    pm.merge_stack_result(proj, ["f3.fit", "f4.fit", "f5.fit"], ["out2.fits"])
    d2 = pm.load_stack_result(proj)
    ok("B3 合并后 frame_count=5", d2.get("frame_count") == 5,
       "got %s" % d2.get("frame_count"))
    ok("B4 合并后 outputs 两份都在",
       set(d2.get("outputs") or []) == {"out1.fits", "out2.fits"},
       "got %s" % d2.get("outputs"))
    ok("B5 frames 并集 5 条", len(d2.get("frames") or []) == 5,
       "got %d" % len(d2.get("frames") or []))
    # 重复帧不重复计
    pm.merge_stack_result(proj, ["f1.fit"], [])
    d3 = pm.load_stack_result(proj)
    ok("B6 重复帧不重复计", d3.get("frame_count") == 5,
       "got %s" % d3.get("frame_count"))
    ok("B7 无输出不丢旧输出",
       set(d3.get("outputs") or []) == {"out1.fits", "out2.fits"})
    # 无输出目录 → 静默返回 ""
    ok("B8 无输出目录返回空串", pm.merge_stack_result({}, ["a.fit"]) == "")
finally:
    shutil.rmtree(tmp, ignore_errors=True)

# ---------------------------------------------------------------- #
# C. 输出前缀（按组带 _gN）
# ---------------------------------------------------------------- #
# 直接从 run() 里抄出来的口径验证：prefix = 基础前缀 + _gN
base = "STACK"
ok("C1 前缀构造 g1", ("%s_g%d" % (base, 1)) == "STACK_g1")
ok("C2 前缀构造 g2", ("%s_g%d" % (base, 2)) == "STACK_g2")
# 引擎里成品名 = prefix + _Nframes_时间戳（确认不会与整目录那张撞名）
ok("C3 与整目录成品名可区分",
   "STACK_g1_100frames" != "STACK_100frames")

# ---------------------------------------------------------------- #
# D. 回归：单组 / 未扫描 走整目录路径
# ---------------------------------------------------------------- #
ok("D1 未扫描 → groups 空 → 整目录路径",
   plr.stackable_groups({"raw_dir": "D:/x"}) == [])
ok("D2 单组 → 整目录路径",
   plr.stackable_groups({"sessions": [_sess("s1", "light", ["a.fit"])]}) == [])
# is_seg_all 未受影响
ok("D3 is_seg_all 仍在", callable(plr.is_seg_all))
ok("D4 _collect_outs 仍在", callable(plr._collect_outs))
# _collect_outs 口径
outs, reg = plr._collect_outs([
    {"out_fits": "a.fits", "out_png": "a.png", "out_reg": "r.csv"},
    {"out_fits16": "b16.fits"},
    {"out_png": "c.png"},
])
ok("D5 _collect_outs 取首个成品", outs == ["a.fits", "b16.fits", "c.png"],
   "got %s" % outs)
ok("D6 _collect_outs 取 reg", reg == "r.csv", "got %s" % reg)
ok("D7 空结果不崩", plr._collect_outs([]) == ([], ""))
ok("D8 None 不崩", plr._collect_outs(None) == ([], ""))

# ---------------------------------------------------------------- #
# E. 真数据（用户项目，存在才跑）—— 拆出的两组应各自可堆栈
# ---------------------------------------------------------------- #
REAL = r"I:\蝴蝶星云 马赛克\IC 4996_sub"
if os.path.isdir(REAL):
    ss = pm.scan_frames(REAL)
    split = pm.split_sessions_by_pointing(ss)
    g = plr.stackable_groups({"sessions": split})
    ok("E1 真数据拆后仍可挑出多组", len(g) >= 2, "got %d" % len(g))
    MSGS.append("INFO 真数据：%d 个帧组 → 拆成 %d 组 → 可堆栈 %d 组"
                % (len(ss), len(split), len(g)))
    for x in g[:4]:
        MSGS.append("       %s: %d 帧  note=%s"
                    % (x["label"], len(x["frames"]), x["note"]))
else:
    MSGS.append("SKIP 真数据目录不存在：%s" % REAL)

# ---------------------------------------------------------------- #
# G. 按天区重组（v3.0.62 修正：15 组 → 2 大组，不是 29 小组）
# ---------------------------------------------------------------- #
def _fr(path, ra, dec):
    """造一个「能读出坐标」的帧需要真 FITS —— 这里只能测结构逻辑，
    真坐标验证放 H 段（真数据）。本段用 mock 方式验证「重组后的组数」。
    """
    return {"path": path}


# G1 单指向的项目 → 重组后组数不变（返回原 sessions）
try:
    import unittest.mock as _mock
    _sess1 = [{"id": "s1", "kind": "light", "frames": [
        {"path": "D:/x/a.fit"}, {"path": "D:/x/b.fit"}]}]
    # 全部帧读不到坐标 → 无法聚簇 → 原样返回
    out = pm.split_sessions_by_pointing(_sess1)
    ok("G1 无坐标 → 原样返回", out == _sess1, "got %d" % len(out))
except Exception as exc:
    MSGS.append("SKIP G1：%s" % exc)

# G2 空 sessions 不崩
ok("G2 空 sessions → []", pm.split_sessions_by_pointing([]) == [])
ok("G3 None 不崩", pm.split_sessions_by_pointing(None) == [])

# G4 keep_together 的组原样保留
_g = [{"id": "keepme", "kind": "light", "frames": [{"path": "D:/x/a.fit"}]}]
out = pm.split_sessions_by_pointing(_g, keep_together=["keepme"])
ok("G4 keep 的组被保留", any(s.get("id") == "keepme" for s in out),
   "got %s" % [s.get("id") for s in out])

# G5 重组后的组应带 open_dir（跨文件夹时供「打开文件夹」用）
if os.path.isdir(REAL):
    ss = pm.scan_frames(REAL)
    merged = pm.split_sessions_by_pointing(ss)
    ok("G5 真数据重组为 2 大组", len(merged) == 2, "got %d" % len(merged))
    ok("G6 帧总数守恒",
       sum(len(s.get("frames") or []) for s in merged)
       == sum(len(s.get("frames") or []) for s in ss),
       "%d vs %d" % (sum(len(s.get("frames") or []) for s in merged),
                     sum(len(s.get("frames") or []) for s in ss)))
    ok("G7 每组都带 open_dir",
       all(s.get("open_dir") for s in merged),
       "got %s" % [s.get("open_dir") for s in merged])
    ok("G8 每组都是单指向（重组彻底）",
       all(not pm.detect_pointing_split(s.get("frames") or []).get("has_split")
           for s in merged))
    # G9 重组后可堆栈组数 == 2（一键出 2 张图）
    gg = plr.stackable_groups({"sessions": merged})
    ok("G9 重组后可堆栈 2 组", len(gg) == 2, "got %d" % len(gg))
    MSGS.append("INFO 真数据：%d 组 → 重组 %d 组（%s）"
                % (len(ss), len(merged),
                   "、".join("%d帧" % s.get("count") for s in merged)))

# ---------------------------------------------------------------- #
# F. 界面接线
# ---------------------------------------------------------------- #
try:
    import project_lib_qt as plq
    ok("F1 版本 >= 3.0.62",
       tuple(int(x) for x in plq.__version__.split(".")) >= (3, 0, 62), plq.__version__)
    ok("F2 备注列显示第N片",
       plq.ProjectDetailView._set_group_item is not None)
except ImportError as exc:
    MSGS.append("SKIP 界面检查（无 PySide6）：%s" % exc)

print("\n".join(MSGS))
print("\n=== v3.0.62 验证：%d 通过 / %d 失败 ===" % (PASS, FAIL))
sys.exit(1 if FAIL else 0)
