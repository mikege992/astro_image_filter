# -*- coding: utf-8 -*-
"""v3.0.81 验证：过程文件（含项目日志）统一落 <素材目录>\\process_files。"""
import json
import os
import shutil
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

res = []


def chk(name, cond, extra=""):
    res.append((bool(cond), name, extra))


import applog                    # noqa: E402
import project_model as pm       # noqa: E402
import run_ledger                # noqa: E402

SUB = pm.PROCESS_SUBDIR
assert SUB == "process_files", SUB

# ------------------------------------------------------------------ 1) 唯一出口
chk("设了 process_dir → 原样用",
    pm.process_dir_of({"output": {"process_dir": r"D:\x\pf"}}) == r"D:\x\pf")
_rt = os.path.join(tempfile.gettempdir(), "aif3081_raw")
chk("没设 → <素材目录>\\process_files",
    pm.process_dir_of({"raw_dir": _rt, "output": {}})
    == os.path.join(_rt, SUB))
_frame = os.path.join(_rt, "light", "a.fit")
chk("没设 raw_dir → 首帧目录\\process_files",
    pm.process_dir_of({"output": {},
                       "sessions": [{"kind": "light",
                                     "frames": [{"path": _frame}]}]})
    == os.path.join(os.path.dirname(_frame), SUB))
chk("什么都没有 → 空串", pm.process_dir_of({"output": {}}) == "")
chk("非 dict 输入不抛", pm.process_dir_of(None) == "")
chk("旧名 default_process_dir 等价",
    pm.default_process_dir({"raw_dir": _rt, "output": {}})
    == pm.process_dir_of({"raw_dir": _rt, "output": {}}))

# ------------------------------------------------------------------ 2) 旧值修正
def _mk(cur, raw=None, outd=None):
    p = {"id": "t", "output": {"process_dir": cur}}
    if raw:
        p["raw_dir"] = raw
    if outd:
        p["output"]["dir"] = outd
    return p


pure = r"D:\astro\IC4996"
p = _mk(pure, raw=pure)
ch, old, new = pm.migrate_process_dir(p)
chk("旧值 == 素材目录 → 修正为子目录",
    ch and new == os.path.join(pure, SUB) and p["output"]["process_dir"] == new,
    (ch, old, new))
chk("幂等：再修一次不动", pm.migrate_process_dir(p)[0] is False)

p = _mk(pure, outd=pure)
chk("旧值 == 输出目录 → 也修正", pm.migrate_process_dir(p)[0] is True)

p = _mk(os.path.dirname(_frame),
        raw=r"D:\astro\other")     # raw_dir 与首帧目录不同 → 按首帧目录认
p["sessions"] = [{"kind": "light", "frames": [{"path": _frame}]}]
chk("旧值 == 帧组首帧目录 → 也修正",
    pm.migrate_process_dir(p)[1] == os.path.dirname(_frame))

p = _mk(r"D:\my\own\proc", raw=pure)
chk("用户手填的其它目录 → 不碰", pm.migrate_process_dir(p)[0] is False)
p = _mk("", raw=pure)
chk("空的 → 不碰", pm.migrate_process_dir(p)[0] is False)
chk("没有 output 卡 → 不抛", pm.migrate_process_dir({"raw_dir": pure})[0] is False)

# ------------------------------------------------------------------ 3) 两个 JSON 落点
proj = {"id": "t", "raw_dir": _rt, "output": {"dir": _rt}}
chk("stack_result.json 落过程目录",
    pm.stack_result_path(proj)
    == os.path.join(_rt, SUB, "stack_result.json"), pm.stack_result_path(proj))
chk("screen_cache.json 落过程目录",
    pm.screen_cache_path(proj)
    == os.path.join(_rt, SUB, "screen_cache.json"), pm.screen_cache_path(proj))
chk("连 base 都没有 → 空串", pm.stack_result_path({"output": {}}) == "")

# ------------------------------------------------------------------ 4) 台账 / 报告同口径
tmp = tempfile.mkdtemp(prefix="aif3081_")
try:
    raw = os.path.join(tmp, "素材")
    os.makedirs(raw)
    p2 = {"id": "t2", "raw_dir": raw, "output": {"dir": raw}}
    want = os.path.join(raw, SUB)
    chk("run_ledger.process_root 与 pm 同口径",
        run_ledger.process_root(p2) == pm.process_dir_of(p2) == want,
        (run_ledger.process_root(p2), pm.process_dir_of(p2)))
    chk("台账路径 = 过程目录/run_ledger.jsonl",
        run_ledger.ledger_path(p2) == os.path.join(want, "run_ledger.jsonl"))
    chk("筛选报告路径 = 过程目录/筛选报告.csv",
        run_ledger.screen_report_path(p2) == os.path.join(want, "筛选报告.csv"))
    # 给一行筛选结论，好让「筛选报告」也真的写出来（rows 空时该函数按约定不落文件）
    rep, led = run_ledger.finish_run(
        p2, "一键执行", rows=[{"name": "a.fit", "verdict": "OK"}], results=[],
        ok=True, msg="自检")
    chk("finish_run 真的落在过程目录（并建出目录）",
        led == os.path.join(want, "run_ledger.jsonl") and os.path.isfile(led),
        led)
    chk("筛选报告也落在过程目录",
        rep == os.path.join(want, "筛选报告.csv") and os.path.isfile(rep), rep)
    chk("台账内容可读回", len(run_ledger.read_runs(p2)) >= 1)
    # 外部传 proc_dir 覆盖（pipeline_runner 的做法）
    other = os.path.join(tmp, "别处")
    rep2, led2 = run_ledger.finish_run(p2, "一键执行", rows=[], results=[],
                                       ok=True, proc_dir=other)
    chk("proc_dir= 覆盖生效", led2 == os.path.join(other, "run_ledger.jsonl")
        and os.path.isfile(led2), led2)

    # 运行流水：open_run 应把文件放进（并建出）过程目录
    rl = applog.open_run(os.path.join(tmp, "日志"), "自检")
    chk("open_run 会建出目标目录并落在里面",
        rl is not None and os.path.dirname(rl.path) == os.path.join(tmp, "日志")
        and os.path.isfile(rl.path), getattr(rl, "path", None))
    applog.finish(rl, ok=True, msg="ok")
finally:
    shutil.rmtree(tmp, ignore_errors=True)

# ------------------------------------------------------------------ 5) 静态接线
pr = open(os.path.join(ROOT, "pipeline_runner.py"), encoding="utf-8").read()
sp = open(os.path.join(ROOT, "stack_page_qt.py"), encoding="utf-8").read()
gu = open(os.path.join(ROOT, "astro_filter_gui_qt.py"), encoding="utf-8").read()
pl = open(os.path.join(ROOT, "project_lib_qt.py"), encoding="utf-8").read()
chk("一键执行流水落点 = pm.process_dir_of",
    "_logdir = pm.process_dir_of(proj) or applog.run_dir_of(" in pr)
chk("一键执行记账传 proc_dir", "proc_dir=pm.process_dir_of(proj)" in pr)
chk("default_reg_out 走唯一出口", "d = pm.process_dir_of(proj)" in pr)
chk("栈页流水落点 = 引擎 process_dir / process_files",
    '_proc = str(p.get("process_dir") or "").strip()' in sp
    and 'os.path.join(os.path.dirname(os.path.abspath(files[0])),\n'
        '                                 "process_files")' in sp)
chk("识别页流水落点 = <输入目录>\\process_files",
    '_proc = os.path.join(_in, "process_files") if _in else ""' in gu)
chk("新建项目填 <素材目录>\\process_files",
    'o["process_dir"] = os.path.join(_raw, pm.PROCESS_SUBDIR)' in pl)
chk("打开详情页做旧值修正",
    "if pm.migrate_process_dir(proj)[0]:" in pl)
chk("栈页带出项目的过程目录（同一口径）",
    '_proc = pm.process_dir_of(proj)' in pl
    and 'cfg["process_dir"] = _proc' in pl)
chk("详情页提示文案已改",
    "留空＝素材目录下的 process_files（自动，可手填覆盖）" in pl)
chk("旧提示文案已消失", "留空＝帧组文件夹下的 process_files" not in pl)

bad = [r for r in res if not r[0]]
for ok, name, extra in res:
    print("%s %s%s" % ("PASS" if ok else "FAIL", name,
                       ("   <- %s" % (extra,)) if (extra != "" and not ok) else ""))
print("\n%d/%d" % (len(res) - len(bad), len(res)))
print("RESULT: %s" % ("PASS" if not bad else "FAIL"))
sys.stdout.flush()
