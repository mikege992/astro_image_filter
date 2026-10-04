# -*- coding: utf-8 -*-
"""一次性跑完所有 _selftest_*.py，汇总结果到 stdout（临时脚本，用完即弃）。"""
import glob
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = sys.executable

env = dict(os.environ)
env["QT_QPA_PLATFORM"] = "windows"

FILES = sorted(glob.glob(os.path.join(HERE, "_selftest_*.py")))
bad = []
for f in FILES:
    name = os.path.basename(f)
    try:
        p = subprocess.run([PY, f], cwd=HERE, env=env, capture_output=True,
                           text=True, errors="replace", timeout=180)
        out = (p.stdout or "") + (p.stderr or "")
        m = re.findall(r"(\d+)\s*/\s*(\d+)", out)
        nums = [(int(a), int(b)) for a, b in m]
        good = [x for x in nums if x[0] == x[1]]
        verdict = "PASS" if (p.returncode == 0 and good) else ("PASS" if p.returncode == 0 and "ok" in out.lower() else "FAIL")
        last = ""
        for line in out.strip().splitlines():
            if re.search(r"通过|ok|PASS|FAIL|失败|/\s*\d+", line):
                last = line.strip()
        print("%-6s %-38s %s" % (verdict, name, last[:90]))
        if verdict != "PASS":
            bad.append(name)
    except subprocess.TimeoutExpired:
        print("%-6s %-38s <TIMEOUT>" % ("TIMEOUT", name))
        bad.append(name)
    except Exception as e:
        print("%-6s %-38s %s" % ("ERR", name, e))
        bad.append(name)

print("\n==== 自检合计 %d 个，异常 %d 个 ====" % (len(FILES), len(bad)))
for b in bad:
    print("  ! " + b)
