# -*- coding: utf-8 -*-
"""v3.0.61 验证：帧组内多指向的检测与拆分（数据层 + 界面接线）。

不 show 主窗口（离屏探针铁律），只建树 / 调纯函数。
真数据（用户项目）：I:\\蝴蝶星云 马赛克\\IC 4996_sub  —— 期望 2 簇。
"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "windows")

import project_model as pm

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


# ---------------------------------------------------------------- #
# A. 视场由帧头现算（不写死）
# ---------------------------------------------------------------- #
# 竖幅传感器：NAXIS1=2160（宽）、NAXIS2=3840（高）——fx 对应 NAXIS1
fx, fy = pm._fov_from_cards({"FOCALLEN": "160", "XPIXSZ": "2.9"}, 2160, 3840)
ok("A1 视场 X≈2.243°", abs(fx - 2.2431) < 0.01, "got %.4f" % fx)
ok("A2 视场 Y≈3.988°", abs(fy - 3.9878) < 0.01, "got %.4f" % fy)
# 缺参数 → 0（退回默认）
ok("A3 缺 FOCALLEN → 0", pm._fov_from_cards({"XPIXSZ": "2.9"}, 3840, 2160) == (0., 0.))
ok("A4 缺 XPIXSZ → 0", pm._fov_from_cards({"FOCALLEN": "160"}, 3840, 2160) == (0., 0.))
# 不同镜头 → 不同视场（证明不写死）：同一画幅下 800mm 视场是 160mm 的 1/5
fx2, fy2 = pm._fov_from_cards({"FOCALLEN": "800", "XPIXSZ": "2.9"}, 2160, 3840)
ok("A5 长焦视场更小", abs(fx2 - fx / 5.0) < 0.01 and fx2 < fx,
   "got %.4f vs fx/5=%.4f" % (fx2, fx / 5.0))

# ---------------------------------------------------------------- #
# B. 角偏移分解（dx = dRA·cosδ，dy = dDEC）
# ---------------------------------------------------------------- #
dx, dy = pm._ang_offsets_deg(305.5, 37.1, 303.5, 37.1)
# 赤经方向弧长要乘 cosδ：2° × cos(37.1°) = 1.595°
ok("B1 纯 RA 差 → dx≈2cosδ", abs(dx - 2.0 * __import__("math").cos(
    __import__("math").radians(37.1))) < 0.01, "got %.4f" % dx)
ok("B2 纯 RA 差 → dy≈0", dy < 1e-6, "got %.6f" % dy)
dx, dy = pm._ang_offsets_deg(100.0, 10.0, 100.0, 10.5)
ok("B3 纯 DEC 差 → dy=0.5°", abs(dy - 0.5) < 1e-6, "got %.6f" % dy)
ok("B4 纯 DEC 差 → dx≈0", dx < 1e-6, "got %.6f" % dx)
# cosδ 收缩：δ=60° 时 2° 赤经差只对应 1° 天球
dx, _ = pm._ang_offsets_deg(100.0, 60.0, 102.0, 60.0)
ok("B5 高赤纬 cosδ 收缩", abs(dx - 1.0) < 0.02, "got %.4f" % dx)

# ---------------------------------------------------------------- #
# C. 聚簇判据 = X 与 Y **都**在半视场内（与关系）
# ---------------------------------------------------------------- #
hx, hy = 1.122, 1.994
# C1：两片天区（RA 差 2° > hx 1.122）→ 必须分 2 簇
pts = [(305.5, 37.1, "a%d" % i) for i in range(5)] + \
      [(303.5, 37.1, "b%d" % i) for i in range(3)]
cl = pm.cluster_by_pointing(pts, hx, hy)
ok("C1 RA 差 2° → 2 簇", len(cl) == 2, "got %d" % len(cl))
ok("C1b 大簇在前", len(cl[0]) == 5 and len(cl[1]) == 3,
   "got %s/%s" % (len(cl[0]), len(cl[1])))
# C2：DEC 差超半视场（dy 2.5 > hy 1.994），RA 相同 → 分 2 簇（旧「或」判据会漏）
pts2 = [(100.0, 10.0, "a%d" % i) for i in range(4)] + \
       [(100.0, 12.5, "b%d" % i) for i in range(4)]
cl2 = pm.cluster_by_pointing(pts2, hx, hy)
ok("C2 DEC 差 2.5° → 2 簇", len(cl2) == 2, "got %d" % len(cl2))
# C3：都在半视场内（RA 0.5° < 1.122°，DEC 0.5° < 1.994°）→ 1 簇
pts3 = [(100.0, 10.0, "a"), (100.5, 10.5, "b"), (100.2, 10.1, "c")]
cl3 = pm.cluster_by_pointing(pts3, hx, hy)
ok("C3 小漂移 → 1 簇", len(cl3) == 1, "got %d" % len(cl3))
# C4：连接式聚簇——中间有桥接点，首尾虽远仍应连成一簇
pts4 = [(100.0, 20.0, "a"), (100.9, 20.0, "b"), (101.8, 20.0, "c")]
cl4 = pm.cluster_by_pointing(pts4, hx, hy)
ok("C4 桥接仍成 1 簇", len(cl4) == 1, "got %d" % len(cl4))

# ---------------------------------------------------------------- #
# D. detect_pointing_split 报告结构
# ---------------------------------------------------------------- #
frames = [{"path": "x%d.fit" % i} for i in range(3)]
ok("D1 无坐标 → has_split False",
   pm.detect_pointing_split(frames)["has_split"] is False)
rep = pm.detect_pointing_split([])
ok("D2 空列表不崩", rep["n_total"] == 0 and rep["has_split"] is False)
ok("D3 报告含全部键",
   set(rep.keys()) >= {"has_split", "n_clusters", "n_total", "n_no_coord",
                       "half_fov_x", "half_fov_y", "fov_source", "clusters",
                       "max_offset_px"})
ok("D4 默认视场标记为 default", rep["fov_source"] == "default")

# ---------------------------------------------------------------- #
# E. 项目内拆分（不动硬盘）
# ---------------------------------------------------------------- #
sessions = [
    {"id": "s1", "kind": "light", "filter": "LP", "exposure": 60.0,
     "count": 4, "gain": 80, "temp": 5, "date": "2026-09-17",
     "dir": "D:/x", "note": "",
     "frames": [{"path": "D:/x/a%d.fit" % i} for i in range(4)]},
    {"id": "s2", "kind": "light", "filter": "LP", "exposure": 60.0,
     "count": 1, "dir": "D:/y", "note": "",
     "frames": [{"path": "D:/y/only.fit"}]},
]
out = pm.split_sessions_by_pointing(sessions)
ok("E1 无坐标组原样保留", len(out) == 2, "got %d" % len(out))
ok("E2 单帧组不被拆", len(out) == 2)

# ---------------------------------------------------------------- #
# F. scan_frames 的 on_progress 回调
# ---------------------------------------------------------------- #
tmp = tempfile.mkdtemp(prefix="v3061_")
seen = []
try:
    # 建两个假 .fits（内容不是真 FITS，scan_frames 会走「读头失败」分支但不崩）
    for i in range(3):
        with open(os.path.join(tmp, "f%d.fits" % i), "wb") as fh:
            fh.write(b"not a real fits")
    res = pm.scan_frames(tmp, on_progress=lambda n, nm: seen.append((n, nm)))
    ok("F1 进度回调被调用 3 次", len(seen) == 3, "got %d" % len(seen))
    ok("F2 序号递增", [s[0] for s in seen] == [1, 2, 3],
       "got %s" % [s[0] for s in seen])
    ok("F3 回调带文件名", all(s[1].endswith(".fits") for s in seen))
    ok("F4 on_progress=None 不崩", pm.scan_frames(tmp) is not None)
    # 回调抛异常也不能影响扫描
    def bad(n, nm):
        raise RuntimeError("boom")
    ok("F5 回调抛异常仍能扫完", len(pm.scan_frames(tmp, on_progress=bad)) >= 1)
finally:
    import shutil
    shutil.rmtree(tmp, ignore_errors=True)

# ---------------------------------------------------------------- #
# G. 真数据（存在才算，用户机器上跑）
# ---------------------------------------------------------------- #
REAL = r"I:\蝴蝶星云 马赛克\IC 4996_sub"
if os.path.isdir(REAL):
    ss = pm.scan_frames(REAL)
    tot = sum(s.get("count", 0) for s in ss)
    hits = 0
    for s in ss:
        r = pm.detect_pointing_split(s.get("frames") or [])
        if r.get("has_split"):
            hits += 1
    ok("G1 真数据扫出帧组", len(ss) >= 1, "got %d" % len(ss))
    ok("G2 真数据检测到分裂", hits >= 1, "hits=%d total=%d" % (hits, tot))
    if hits:
        for s in ss:
            r = pm.detect_pointing_split(s.get("frames") or [])
            if r.get("has_split"):
                MSGS.append("INFO 真数据：%d 帧 → %d 簇  半视场 X=%.3f Y=%.3f(%s)  最大偏移=%d%%视场"
                            % (r["n_total"], r["n_clusters"], r["half_fov_x"],
                               r["half_fov_y"], r["fov_source"],
                               r["max_offset_px"]))
                for i, c in enumerate(r["clusters"], 1):
                    MSGS.append("      簇%d: %d 帧  RA=%.3f DEC=%.3f"
                                % (i, c["count"], c["ra"], c["dec"]))
else:
    MSGS.append("SKIP 真数据目录不存在：%s" % REAL)

# ---------------------------------------------------------------- #
# H. 界面接线（导入即验证存在性，不 show）
# ---------------------------------------------------------------- #
try:
    import PySide6  # noqa: F401
    import project_lib_qt as plq
    ok("H1 版本 >= 3.0.61", tuple(int(x) for x in plq.__version__.split(".")) >= (3, 0, 61), plq.__version__)
    ok("H2 _ScanWorker 有 progress 信号", hasattr(plq._ScanWorker, "progress"))
    for m in ("_scan_begin", "_scan_end", "_on_scan_progress",
              "_check_pointing_split", "_split_in_project", "_split_on_disk",
              "_split_report"):
        ok("H3 ProjectDetailView.%s 存在" % m,
           hasattr(plq.ProjectDetailView, m))
except ImportError as exc:
    MSGS.append("SKIP 界面检查（无 PySide6）：%s" % exc)

print("\n".join(MSGS))
print("\n=== v3.0.61 验证：%d 通过 / %d 失败 ===" % (PASS, FAIL))
sys.exit(1 if FAIL else 0)
