# -*- coding: utf-8 -*-
"""间距审计探针（v3.0.29 新增，一次性诊断工具）

静态扫描界面源码里所有「间距来源」，把它们摊平成 (文件, 行号, 调用, 数值, 语义)，
并判定每个数值是否落在 8pt 栅格上：

    · 8pt 主格：8 的倍数（8/16/24/32…）——页面边距、区块间距、卡片内边距、列间距、控件高
    · 4pt 半格：4 的倍数但不是 8 的倍数（4/12/20/28…）——行距、行内元素、紧凑区
    · 不合规  ：既非 8 也非 4 的倍数（2/3/5/6/7/10/14/18/22/30…）

用法：  python _probe_space.py            # 打印审计表 + 统计
"""
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))  # noqa: E402
import io
import os
import re
import sys

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

HERE = os.path.dirname(os.path.abspath(__file__))

# 参与审计的界面文件（纯界面层；算法文件不查）
TARGETS = [
    "project_lib_qt.py",
    "astro_filter_gui_qt.py",
    "stack_page_qt.py",
    "qt_ui_kit.py",
]

# 匹配 setContentsMargins(12, 5, 12, 7) / setSpacing(6) / setXxxSpacing(18) / addSpacing(56)
RE_MARGINS = re.compile(r"setContentsMargins\(\s*([-\d,\s]+?)\s*\)")
RE_SPACING = re.compile(r"set(?:Horizontal|Vertical)?Spacing\(\s*(\d+)\s*\)")
RE_ADDSPC = re.compile(r"addSpacing\(\s*(\d+)\s*\)")
RE_FIXED = re.compile(r"set(?:Fixed|Minimum|Maximum)(?:Height|Width)\(\s*(\d+)\s*\)")


def grid_class(v):
    """返回 '8pt' / '4pt' / 'BAD'。"""
    if v == 0:
        return "8pt"          # 0 视为合规（意为不留空）
    if v % 8 == 0:
        return "8pt"
    if v % 4 == 0:
        return "4pt"
    return "BAD"


def scan(path):
    rows = []
    with open(path, "r", encoding="utf-8") as f:
        lines = f.readlines()
    for i, ln in enumerate(lines, 1):
        code = ln.split("#")[0]
        for m in RE_MARGINS.finditer(code):
            nums = [int(x) for x in re.findall(r"-?\d+", m.group(1))]
            for n in nums:
                rows.append((i, "setContentsMargins", n, grid_class(abs(n))))
        for m in RE_SPACING.finditer(code):
            n = int(m.group(1))
            rows.append((i, "setSpacing", n, grid_class(n)))
        for m in RE_ADDSPC.finditer(code):
            n = int(m.group(1))
            rows.append((i, "addSpacing", n, grid_class(n)))
    return rows


def main():
    grand_bad = 0
    grand_all = 0
    for name in TARGETS:
        path = os.path.join(HERE, name)
        if not os.path.exists(path):
            continue
        rows = scan(path)
        if not rows:
            continue
        bad = [r for r in rows if r[3] == "BAD"]
        half = [r for r in rows if r[3] == "4pt"]
        ok = [r for r in rows if r[3] == "8pt"]
        grand_bad += len(bad)
        grand_all += len(rows)
        print("=" * 78)
        print("%s  —— 间距出现 %d 处：8pt 网格 %d / 4pt 半格 %d / 不合规 %d"
              % (name, len(rows), len(ok), len(half), len(bad)))
        print("=" * 78)
        if bad:
            print("  !! 不合 8pt/4pt 刻度的值：")
            for ln, call, n, _c in bad:
                print("     L%-5d %-22s %s" % (ln, call, n))
        # 值分布直方
        from collections import Counter
        cnt = Counter(r[2] for r in rows)
        dist = "  ".join("%d×%d" % (v, c) for v, c in sorted(cnt.items()))
        print("  值分布：%s" % dist)
        print()
    print("=" * 78)
    print("合计：%d 处间距，其中 %d 处落在 8pt 栅格之外（%.0f%%）"
          % (grand_all, grand_bad, 100.0 * grand_bad / max(1, grand_all)))


if __name__ == "__main__":
    main()
