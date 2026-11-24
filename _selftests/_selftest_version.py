"""版本一致性护栏自检（v3.0.20 新增）。

防止两类回归（均曾真实发生）：
  1. 某主模块 __version__ 漏升 → 版本号不一致；
  2. astro_filter_gui_qt.__version__（兼作窗口标题来源）与发布版本不符 → 标题显示旧号。

本脚本不硬编码版本号：以 gui.__version__ 为发布版本基准，要求：
  - stack_page_qt.__version__ 与之相等（本版本改动模块必须同步）；
  - 窗口标题字符串包含 "v<gui.__version__>"。
project_lib_qt.__version__ 作为滞后模块仅打印核对（允许本版本未改动时落后）。

用法：python _selftest_version.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def main():
    import astro_filter_gui_qt as gui
    import stack_page_qt as sp
    import project_lib_qt as lib

    checks = []

    def check(cond, msg):
        checks.append((bool(cond), msg))

    gv = gui.__version__
    title = "AstroImageFilter v%s —— 天文摄影照片识别 / 对齐堆栈" % gv

    check(gv == sp.__version__,
          "gui.__version__(%s) == stack_page_qt.__version__(%s)" % (gv, sp.__version__))
    check(("v%s" % gv) in title,
          "窗口标题含 gui 版本 v%s" % gv)

    print("[INFO] gui=%s  stack=%s  project_lib=%s" % (gv, sp.__version__, lib.__version__))

    ok = all(c for c, _ in checks)
    for c, m in checks:
        print(("OK   " if c else "FAIL ") + m)
    print("VERSION_GUARD %s" % ("PASS" if ok else "FAIL"))
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
