# -*- coding: utf-8 -*-
"""v3.0.60 验证：筛选结果缓存 + 对齐数据复用接线。

覆盖：
  筛选缓存
    A1 首次跑：全量计算，缓存落盘
    A2 再跑（指纹未变）：全部命中缓存，一帧都不读图
    A3 中间改过某一帧：只有那一帧重算，其余命中
    A4 新增一帧：老帧命中、新帧重算
    A5 筛选参数变了：整份作废，全量重算
    A6 参数没变但缓存文件损坏：当没缓存（不崩）
    A7 汇总顺序与 files 一致；OK/BAD 计数口径正确
  对齐复用
    B1 首次跑（无旧记录）：只给 reg_out，不给 reg_in
    B2 再跑、本次 OK 帧全在旧记录里：reg_in 指向旧 CSV
    B3 有新帧（上次没堆过）：仍然 reuse（老帧矩阵接得上，新帧现算）
    B4 换了一批素材（本次 OK 帧上次没堆过）：不复用
    B5 旧 CSV 文件已不在：不复用
    B6 没有输出目录：什么都不给（不崩）
    B7 reg_csv 能通过 save_stack_result 落盘并被读回
"""
import json
import os
import sys
import tempfile
import traceback

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pipeline_runner as pr            # noqa: E402
import project_model as pm              # noqa: E402

OKN = FAILN = 0


def chk(name, cond, extra=""):
    global OKN, FAILN
    if cond:
        OKN += 1
        print("  PASS  %s" % name)
    else:
        FAILN += 1
        print("  FAIL  %s  %s" % (name, extra))


class FakeWorker(object):
    """替身：收集 sig_log / sig_stage 调用，不碰 Qt。"""
    def __init__(self):
        self.logs = []
        self.stages = []
        self._stop = False
        self.sig_log = self
        self.sig_stage = self

    def emit(self, *a):
        if len(a) == 1:
            self.logs.append(a[0])
        else:
            self.stages.append(a)


# ---------------------------------------------------------------- 假引擎
class FakeAF(object):
    """替身筛选引擎：记下每次真正被识别的文件，好断言「哪些帧读了图」。"""
    def __init__(self, verdict_of=None):
        self.calls = []                 # 每次 analyze_batch 收到的文件列表
        self.verdict_of = verdict_of or (lambda p: "OK")

    def analyze_batch(self, files, params, **kw):
        files = list(files)
        self.calls.append(files)
        rows = []
        for f in files:
            rows.append({"path": f, "file": os.path.basename(f),
                         "n_stars": 42, "verdict": self.verdict_of(f),
                         "issues": "", "params_seen": dict(params)})
        n_ok = sum(1 for r in rows if r["verdict"] == "OK")
        n_bad = sum(1 for r in rows if r["verdict"] == "BAD")
        for i, r in enumerate(rows):
            kw["on_row"](i, r, len(rows))
        return rows, n_ok, n_bad, 0, False, 1


def mkproj(root, outdir, frames):
    return {"id": "p1", "raw_dir": root,
            "output": {"dir": outdir, "process_dir": os.path.join(outdir, "process_files")},
            "process": {"screen": "balanced"}}


def touch(path, content=b"x"):
    d = os.path.dirname(path)
    if d:
        os.makedirs(d, exist_ok=True)
    with open(path, "wb") as f:
        f.write(content)
    return path


def main():
    tmp = tempfile.mkdtemp(prefix="v3060_")
    raw = os.path.join(tmp, "raw")
    out = os.path.join(tmp, "out")
    os.makedirs(raw, exist_ok=True)
    os.makedirs(out, exist_ok=True)

    f1 = touch(os.path.join(raw, "L_001.fit"))
    f2 = touch(os.path.join(raw, "L_002.fit"))
    f3 = touch(os.path.join(raw, "L_003.fit"))
    files = [f1, f2, f3]

    params = pm.filter_params_for_project({"screen": "balanced"})

    print("--- 筛选缓存 ---")
    # A1 首次跑
    af = FakeAF()
    pr.af = af
    w = FakeWorker()
    proj = mkproj(raw, out, files)
    rows, n_ok, n_bad, stopped = pr._screen_with_cache(proj, files, params, w)
    chk("A1 首跑：全量识别 3 帧", len(af.calls) == 1 and len(af.calls[0]) == 3,
        af.calls)
    chk("A1 首跑：OK 3 / BAD 0", (n_ok, n_bad) == (3, 0), (n_ok, n_bad))
    chk("A1 首跑：缓存文件已落盘",
        os.path.isfile(pm.screen_cache_path(proj)), pm.screen_cache_path(proj))
    cached = pm.load_screen_cache(proj)
    chk("A1 首跑：缓存里 3 条", len(cached.get("frames") or {}) == 3,
        len(cached.get("frames") or {}))
    chk("A1 首跑：缓存记了参数指纹",
        str(cached.get("params_key") or "") == pr._params_key(params),
        cached.get("params_key"))

    # A2 再跑（指纹未变）
    af = FakeAF()
    pr.af = af
    w = FakeWorker()
    rows2, n_ok2, n_bad2, _ = pr._screen_with_cache(proj, files, params, w)
    chk("A2 再跑：一帧都没读图（analyze_batch 未被调用）", af.calls == [], af.calls)
    chk("A2 再跑：仍返回 3 行", len(rows2) == 3, len(rows2))
    chk("A2 再跑：OK 3", n_ok2 == 3, n_ok2)
    chk("A2 再跑：有「复用」日志",
        any("筛选复用" in s for s in w.logs), w.logs)

    # A3 改过其中一帧
    f2 = touch(f2, b"y" * 100)          # 大小 + mtime 都变
    af = FakeAF()
    pr.af = af
    w = FakeWorker()
    rows3, n_ok3, _b, _s = pr._screen_with_cache(proj, files, params, w)
    got = af.calls[0] if af.calls else []
    chk("A3 改动帧：只重算 1 帧", len(got) == 1 and got[0] == f2, got)
    chk("A3 改动帧：返回仍是 3 行", len(rows3) == 3, len(rows3))

    # A4 新增一帧
    f4 = touch(os.path.join(raw, "L_004.fit"))
    files4 = [f1, f2, f3, f4]
    af = FakeAF()
    pr.af = af
    w = FakeWorker()
    rows4, n_ok4, _b, _s = pr._screen_with_cache(proj, files4, params, w)
    got = af.calls[0] if af.calls else []
    chk("A4 新增帧：只重算新帧", got == [f4], got)
    chk("A4 新增帧：返回 4 行", len(rows4) == 4, len(rows4))

    # A5 参数变了 → 整份作废
    params2 = pm.filter_params_for_project({"screen": "strict"})
    chk("A5 前置：两组参数指纹不同",
        pr._params_key(params) != pr._params_key(params2))
    af = FakeAF()
    pr.af = af
    w = FakeWorker()
    rows5, _n, _b, _s = pr._screen_with_cache(proj, files4, params2, w)
    chk("A5 参数变化：整份重算（4 帧全读）",
        len(af.calls) == 1 and len(af.calls[0]) == 4, af.calls)
    chk("A5 参数变化：旧缓存被换掉",
        str(pm.load_screen_cache(proj).get("params_key") or "")
        == pr._params_key(params2))

    # A6 缓存损坏
    with open(pm.screen_cache_path(proj), "w", encoding="utf-8") as f:
        f.write("{ this is not json")
    af = FakeAF()
    pr.af = af
    w = FakeWorker()
    try:
        rows6, _n, _b, _s = pr._screen_with_cache(proj, files4, params2, w)
        chk("A6 缓存损坏：当没缓存、全量重算且不崩",
            len(af.calls) == 1 and len(af.calls[0]) == 4 and len(rows6) == 4)
    except Exception:
        chk("A6 缓存损坏：当没缓存、全量重算且不崩", False,
            traceback.format_exc())

    # A7 顺序 & 计数
    af = FakeAF(verdict_of=lambda p: "BAD" if p == f3 else "OK")
    pr.af = af
    proj7 = mkproj(raw, os.path.join(tmp, "out7"), files)
    os.makedirs(os.path.join(tmp, "out7"), exist_ok=True)
    w = FakeWorker()
    rows7, n_ok7, n_bad7, _s = pr._screen_with_cache(proj7, files, params, w)
    chk("A7 顺序与 files 一致",
        [r["path"] for r in rows7] == files, [r["path"] for r in rows7])
    chk("A7 计数正确 OK 2 / BAD 1", (n_ok7, n_bad7) == (2, 1), (n_ok7, n_bad7))

    # A8 混合命中：老帧命中 + 新帧 BAD
    f5 = touch(os.path.join(raw, "L_005.fit"))
    files8 = files + [f5]
    af = FakeAF(verdict_of=lambda p: "BAD" if p == f5 else "OK")
    pr.af = af
    w = FakeWorker()
    rows8, n_ok8, n_bad8, _s = pr._screen_with_cache(proj7, files8, params, w)
    chk("A8 混合：只算新帧", af.calls[0] == [f5], af.calls)
    chk("A8 混合：老帧命中的结论没被新算覆盖",
        sum(1 for r in rows8 if r["verdict"] == "OK") >= 2,
        [r["verdict"] for r in rows8])

    print("--- 对齐数据复用 ---")
    fb = [touch(os.path.join(raw, "B_%03d.fit" % i)) for i in range(1, 5)]
    projB = mkproj(raw, out, fb)
    reg_out = pr.default_reg_out(projB)
    chk("B0 default_reg_out 落在过程目录",
        reg_out.lower().endswith(os.path.join("process_files", "reg_data.csv").lower()),
        reg_out)

    # B1 无旧记录
    h = pr._build_reg_hint(projB, fb, reg_out)
    chk("B1 首跑：只给 reg_out，不给 reg_in",
        h.get("reg_out") == reg_out and not h.get("reg_in"), h)

    # 造一份旧 stack_result + 旧 CSV，模拟「上次跑过」
    os.makedirs(os.path.dirname(reg_out), exist_ok=True)
    with open(reg_out, "w", encoding="utf-8") as f:
        f.write("# meta={}\n文件,段号\n")
    pm.save_stack_result(projB, fb, [], {"reg_csv": reg_out})

    h = pr._build_reg_hint(projB, fb, reg_out)
    chk("B2 再跑：reg_in 指向旧 CSV",
        h.get("reg_in") == reg_out and h.get("reg_out") == reg_out, h)

    # B3 新增一帧（上次没堆过）→ 引擎不支持增量，保守全量重算
    fb2 = fb + [touch(os.path.join(raw, "B_005.fit"))]
    h = pr._build_reg_hint(projB, fb2, reg_out)
    chk("B3 有新帧：不复用（引擎不吃增量，宁可重算）",
        not h.get("reg_in") and h.get("reg_out") == reg_out, h)

    # B4 换了一批素材（本次 OK 帧上次都没堆过）
    fc = [touch(os.path.join(raw, "C_%03d.fit" % i)) for i in range(1, 4)]
    h = pr._build_reg_hint(projB, fc, reg_out)
    chk("B4 换素材：不复用（reg_in 为空）",
        not h.get("reg_in") and h.get("reg_out") == reg_out, h)

    # B5 旧 CSV 不见了
    os.remove(reg_out)
    h = pr._build_reg_hint(projB, fb, reg_out)
    chk("B5 旧 CSV 不在：不复用", not h.get("reg_in"), h)

    # B6 没有输出目录
    proj6 = {"id": "p6", "output": {}, "process": {}}
    try:
        h = pr._build_reg_hint(proj6, fb, "")
        chk("B6 无输出目录：给空补丁、不崩", h == {}, h)
    except Exception:
        chk("B6 无输出目录：给空补丁、不崩", False, traceback.format_exc())

    # B7 reg_csv 能被读回
    with open(reg_out, "w", encoding="utf-8") as f:
        f.write("# meta={}\n文件,段号\n")
    pm.save_stack_result(projB, fb, [], {"reg_csv": reg_out})
    back = pm.load_stack_result(projB)
    chk("B7 reg_csv 落盘后能读回", back.get("reg_csv") == reg_out, back.get("reg_csv"))

    print("\n== %d PASS / %d FAIL ==" % (OKN, FAILN))
    return 1 if FAILN else 0


if __name__ == "__main__":
    sys.exit(main())
