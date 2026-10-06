# -*- coding: utf-8 -*-
"""v3.0.80 验证：封面下方摘要补「堆栈累计时间」。

口径（v3.0.87 起）：`帧数 · 堆栈x.xh/素材x.xh`（堆栈在前，没堆栈过写 0）；
封面流 + 平铺共用唯一出口 `_cover_note`。
"""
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


import project_lib_qt as pl          # noqa: E402
import project_model as pm           # noqa: E402

# ------------------------------------------------------------------ 1)
proj = {"id": "p1",
        "stats": {"light_frames": 12, "light_hours": 8.5, "filters": ["Ha", "OIII"]}}
# v3.0.87（用户）：去掉「素材」「堆栈」两个中文标签，只剩「堆栈x.xh/素材x.xh」，
# 堆栈在前；从没堆栈过时堆栈位写 0。
chk("没堆栈（封面流口径）→ 堆栈位写 0",
    pl._cover_note(proj) == "12 帧 · 0/8.5h · Ha/OIII", pl._cover_note(proj))
chk("没堆栈（平铺口径）→ 堆栈位写 0",
    pl._cover_note(proj, 0.0, False) == "12 帧 · 0/8.5h",
    pl._cover_note(proj, 0.0, False))
chk("堆栈过 → 「堆栈/素材」（封面流）",
    pl._cover_note(proj, 8.3) == "12 帧 · 8.3h/8.5h · Ha/OIII",
    pl._cover_note(proj, 8.3))
chk("堆栈过 → 「堆栈/素材」（平铺，不带滤镜）",
    pl._cover_note(proj, 8.3, False) == "12 帧 · 8.3h/8.5h",
    pl._cover_note(proj, 8.3, False))
chk("文案里不再出现「素材」「堆栈」两个标签",
    "素材" not in pl._cover_note(proj) and "堆栈" not in pl._cover_note(proj),
    pl._cover_note(proj))
chk("堆栈 0.0 → 堆栈位仍是 0（不消失）",
    pl._cover_note(proj, 0.0, False) == "12 帧 · 0/8.5h",
    pl._cover_note(proj, 0.0, False))
chk("负数（异常值）→ 也按 0 处理",
    pl._cover_note(proj, -1.0, False) == "12 帧 · 0/8.5h",
    pl._cover_note(proj, -1.0, False))
chk("无滤镜 → 「无滤镜」",
    pl._cover_note({"stats": {"light_frames": 3, "light_hours": 0.5}})
    == "3 帧 · 0/0.5h · 无滤镜")

# ------------------------------------------------------------------ 2)
tmp = tempfile.mkdtemp(prefix="aif3080_")
try:
    outdir = os.path.join(tmp, "out")
    procdir = os.path.join(tmp, "proc")
    os.makedirs(outdir)
    os.makedirs(procdir)
    # v3.0.81 起结果文件落在**过程文件目录**（不再在输出目录）——用显式
    # output.process_dir 固定落点，避免依赖素材目录推断。
    p2 = {"id": "p2", "output": {"dir": outdir, "process_dir": procdir},
          "stats": {"light_frames": 10, "light_hours": 5.0, "filters": []}}
    res_path = pm.stack_result_path(p2)
    chk("结果文件落在过程文件目录",
        os.path.normcase(os.path.dirname(res_path)) == os.path.normcase(procdir),
        res_path)
    chk("没结果文件 → 0.0", pl.ProjectLibraryPage._stack_hours_of(p2) == 0.0)
    with open(res_path, "w", encoding="utf-8") as f:
        json.dump({"stack_seconds": 28800.0}, f)
    pm._STACK_RESULT_CACHE.clear()          # 掉缓存，确保读的是刚写的
    h = pl.ProjectLibraryPage._stack_hours_of(p2)
    chk("28800s → 8.00 h", abs(h - 8.0) < 1e-9, h)
    chk("接进文案 → 堆栈位 = 8.0h",
        pl._cover_note(p2, h, False) == "10 帧 · 8.0h/5.0h",
        pl._cover_note(p2, h, False))
    chk("无输出目录 → 0.0",
        pl.ProjectLibraryPage._stack_hours_of({"id": "p3"}) == 0.0)
    with open(res_path, "w", encoding="utf-8") as f:
        f.write("{坏掉的 json")
    pm._STACK_RESULT_CACHE.clear()
    chk("结果文件读坏 → 0.0（不抛）",
        pl.ProjectLibraryPage._stack_hours_of(p2) == 0.0)
finally:
    shutil.rmtree(tmp, ignore_errors=True)

# ------------------------------------------------------------------ 3)
src = open(os.path.join(ROOT, "project_lib_qt.py"), encoding="utf-8").read()
chk("唯一出口：1 处定义 + 2 处调用（修订记录里的提及不算）",
    src.count("def _cover_note(") == 1
    and src.count("sub = _cover_note(") == 1
    and src.count("meta = _cover_note(") == 1,
    (src.count("def _cover_note("), src.count("sub = _cover_note("),
     src.count("meta = _cover_note(")))
chk("封面流统计行改走出口", "sub = _cover_note(" in src)
chk("平铺 meta 改走出口", "meta = _cover_note(" in src)
chk("旧封面流拼接已消失", '"%d 帧 · %.1f h · %s"' not in src)
chk("旧平铺拼接已消失", '"%d 帧 · %.1f h" % (st.get("light_frames", 0)' not in src)
chk("刷新时预取（封面流 + 平铺同一份数）",
    "self._reload_stack_hours(self.projects)" in src)
chk("封面重建完顺手刷新该项", "self.flow.set_stack_hours(hours)" in src)
chk("时间表由封面流收下", "def set_stack_hours(self, hours):" in src)
chk("绘制路径不读盘（paintEvent 段未见 load_stack_result）",
    "load_stack_result" not in src.split("def paintEvent")[1].split("\n    def ")[0])

bad = [r for r in res if not r[0]]
for ok, name, extra in res:
    print("%s %s%s" % ("PASS" if ok else "FAIL", name,
                       ("   <- %s" % (extra,)) if (extra != "" and not ok) else ""))
print("\n%d/%d" % (len(res) - len(bad), len(res)))
print("RESULT: %s" % ("PASS" if not bad else "FAIL"))
sys.stdout.flush()
