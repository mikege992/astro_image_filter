# -*- coding: utf-8 -*-
"""_selftest_3023_kappa.py —— v3.0.23 kappa 数据层统一清洗护栏（纯逻辑，无 Qt）。

覆盖：
  1. pm.norm_kappa 各输入形态；
  2. normalize_project 对旧库数据的就地修正（"3.0,2.5" → "3"）；
  3. ASTRO_FILTER_CONFIG_DIR 隔离环境下的 load_library → save_library 落盘清洗。
"""
import json
import os
import sys
import tempfile

import project_model as pm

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


def main():
    print("== 1. norm_kappa 纯函数 ==")
    cases = [
        ("3", "3"), ("3.0", "3"), ("3.0,2.5", "3"), ("2.5,1.5", "2.5"),
        (" 3.0 , 2.5 ", "3"), ("", "3"), (None, "3"), ("abc", "3"),
        ("2.75", "2.75"), (3, "3"), (3.0, "3"), (2.5, "2.5"),
        ("nan", "3"), ("inf", "3"),
    ]
    for inp, want in cases:
        got = pm.norm_kappa(inp)
        chk("norm_kappa(%r) == %r" % (inp, want), got == want, "got %r" % got)

    print("== 2. normalize_project 就地修正 ==")
    p = pm.default_project("测试")
    p["process"]["kappa"] = "3.0,2.5"
    p["process"]["kappa_iters"] = "3.0"
    n = pm.normalize_project(p)
    chk("旧两档 kappa 清洗为 '3'", n["process"]["kappa"] == "3", n["process"]["kappa"])
    chk("kappa_iters 3.0 → '3'", n["process"]["kappa_iters"] == "3",
        n["process"]["kappa_iters"])

    print("== 3. 落盘链路（隔离目录） ==")
    with tempfile.TemporaryDirectory() as td:
        os.environ["ASTRO_FILTER_CONFIG_DIR"] = td
        try:
            p1 = pm.default_project("M31")
            p1["process"]["kappa"] = "3.0,2.5"
            p2 = pm.default_project("IC1805")
            p2["process"]["kappa"] = "3.0"
            pm.save_library([p1, p2])
            # 磁盘上应已是清洗后的值
            raw = json.load(open(os.path.join(td, "projects.json"),
                                 encoding="utf-8-sig"))
            ks = [x["process"]["kappa"] for x in raw["projects"]]
            chk("save_library 落盘即清洗", ks == ["3", "3"], ks)
            projs = pm.load_library()
            chk("load_library 读回全部 '3'",
                all(x["process"]["kappa"] == "3" for x in projs),
                [x["process"]["kappa"] for x in projs])
        finally:
            os.environ.pop("ASTRO_FILTER_CONFIG_DIR", None)

    print("KAPPA_GUARD %d/%d %s" % (_ok, _all,
                                    "PASS" if _ok == _all else "FAIL"))
    return 0 if _ok == _all else 1


if __name__ == "__main__":
    sys.exit(main())
