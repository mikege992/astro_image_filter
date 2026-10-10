# -*- coding: utf-8 -*-
"""v3.0.81 迁移清单（**只读**）：把散在素材/输出目录里的过程文件，搬到
`<素材目录>\\process_files`。

本脚本不改任何文件，只打印清单，供用户确认后再搬。
"""
import fnmatch
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import project_model as pm       # noqa: E402

LIB = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"),
                   "AstroImageFilter", "projects.json")

# 要搬的东西（全部是过程文件 / 项目日志，不含成品）
PATTERNS = [
    "*_星点缓存.npz",       # 引擎星点缓存
    "reg_data.csv",         # 对齐数据 / 对齐报告
    "log_*.txt",            # 运行流水（applog LOG_PREFIX）
    "run_ledger.jsonl",     # 运行台账
    "筛选报告.csv",          # 筛选报告
    "screen_cache.json",    # 筛选结论缓存
    "stack_result.json",    # 堆栈结果记录
]


def hit(name):
    return any(fnmatch.fnmatch(name, p) for p in PATTERNS)


def scan_dir(d):
    out = []
    if not d or not os.path.isdir(d):
        return out
    try:
        names = os.listdir(d)
    except OSError:
        return out
    for n in sorted(names):
        fp = os.path.join(d, n)
        if os.path.isfile(fp) and hit(n):
            try:
                sz = os.path.getsize(fp)
            except OSError:
                sz = 0
            out.append((n, fp, sz))
    return out


def main():
    if not os.path.isfile(LIB):
        print("找不到项目库：%s" % LIB)
        return 1
    with open(LIB, "r", encoding="utf-8") as f:
        data = json.load(f)
    projs = data.get("projects") if isinstance(data, dict) else data
    projs = projs or []
    print("项目库：%s" % LIB)
    print("项目数：%d\n" % len(projs))

    total_n, total_b, n_proj = 0, 0, 0
    conflicts, skipped = [], []
    for p in projs:
        if not isinstance(p, dict):
            continue
        name = (p.get("name") or "未命名").strip()
        pid = p.get("id") or "-"
        o = p.get("output") or {}
        raw = str(p.get("raw_dir") or "").strip()
        base = raw or pm.first_frame_dir(p)
        cur = str(o.get("process_dir") or "").strip()
        outd = str(o.get("dir") or "").strip()

        if not base:
            skipped.append((name, pid, "没有素材目录（也没扫过帧组）"))
            continue

        target = os.path.join(base, pm.PROCESS_SUBDIR)
        # 过程文件可能散在：素材目录根、输出目录（若与素材目录不同）
        roots = [base]
        if outd and os.path.normcase(os.path.abspath(outd)) != \
                os.path.normcase(os.path.abspath(base)):
            roots.append(outd)

        found = []
        for r in roots:
            for n, fp, sz in scan_dir(r):
                found.append((n, fp, sz, r))

        # 配置值状态
        def _same(a, b):
            return bool(a) and bool(b) and \
                os.path.normcase(os.path.abspath(a)) == \
                os.path.normcase(os.path.abspath(b))

        if cur and not (_same(cur, base) or _same(cur, outd)):
            state = "手填的自定义过程目录（不动）"
        elif cur:
            state = "旧自动值 = %s（将改为子目录）" % cur
        else:
            state = "留空（按 <素材目录>\\process_files 生效）"

        if not found:
            if state.startswith("旧自动值"):
                print("· %s（%s）\n    素材目录：%s\n    %s\n    待搬：无\n"
                      % (name, pid, base, state))
            continue

        n_proj += 1
        print("· %s（%s）" % (name, pid))
        print("    素材目录：%s" % base)
        print("    过程目录：%s" % target)
        print("    现状：%s" % state)
        print("    待搬 %d 个：" % len(found))
        for n, fp, sz, r in found:
            tag = "" if os.path.normcase(os.path.abspath(r)) == \
                os.path.normcase(os.path.abspath(base)) else "   [来自输出目录]"
            print("      %-34s %9s 字节%s" % (n, sz, tag))
            dst = os.path.join(target, n)
            if os.path.exists(dst):
                conflicts.append((name, n, dst))
            total_n += 1
            total_b += sz
        print("")

    print("=" * 62)
    print("待搬合计：%d 个项目、%d 个文件、%.1f MB"
          % (n_proj, total_n, total_b / 1024.0 / 1024.0))
    if conflicts:
        print("\n⚠️ 目标已有同名文件（不会覆盖，将跳过）：")
        for name, n, dst in conflicts[:30]:
            print("   %s / %s" % (name, n))
    if skipped:
        print("\n跳过（没有素材目录）：")
        for name, pid, why in skipped[:20]:
            print("   %s（%s）：%s" % (name, pid, why))
    return 0


if __name__ == "__main__":
    rc = main()
    sys.stdout.flush()
    os._exit(rc)
