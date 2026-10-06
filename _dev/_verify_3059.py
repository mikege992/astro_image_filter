# -*- coding: utf-8 -*-
"""v3.0.59 验证：分组含文件夹 / 目录列短路径 / 右键打开文件夹。"""
import os, sys, traceback, tempfile, shutil
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "windows")

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_verify_3059.out")
R = []
def log(*a):
    R.append(" ".join(str(x) for x in a))
    open(OUT, "w", encoding="utf-8").write("\n".join(R))

OK = [0, 0]
def chk(name, cond, extra=""):
    OK[0] += 1 if cond else 0
    OK[1] += 1
    log("%s %s %s" % ("[OK]" if cond else "[FAIL]", name, extra))

try:
    from PySide6.QtWidgets import QApplication
    from PySide6.QtCore import Qt
    app = QApplication.instance() or QApplication(sys.argv)
    import project_model as pm
    import project_lib_qt as pl

    log("== 1. 版本号 ==")
    chk("project_lib_qt 3.0.59", pl.__version__ == "3.0.59", pl.__version__)

    # ---------- 2. rel_dir_display ----------
    log("== 2. 目录短写法 ==")
    root = "D:\\Astro\\IC1318B"
    cases = [
        ("D:\\Astro\\IC1318B", "..\\"),
        ("D:\\Astro\\IC1318B\\", "..\\"),
        ("D:\\Astro\\IC1318B\\张工_20240812", "..\\张工_20240812"),
        ("D:\\Astro\\IC1318B\\张工\\light", "..\\张工\\light"),
        ("D:/Astro/IC1318B/李工", "..\\李工"),          # 正斜杠输入也要转反斜杠
        ("D:\\Astro\\Other", "D:\\Astro\\Other"),        # 不在根下 → 原样
        ("D:\\Astro\\IC1318BEE", "D:\\Astro\\IC1318BEE"),  # 名字前缀撞车不算在内
    ]
    for folder, want in cases:
        got = pm.rel_dir_display(folder, root)
        chk("rel(%s) -> %s" % (folder, want), got == want, "实得 %r" % got)
    chk("根目录为空 → 原样返回", pm.rel_dir_display("D:\\x\\y", "") == "D:\\x\\y")

    # ---------- 3. 分组含文件夹 ----------
    log("== 3. 分组把「所在文件夹」算进去 ==")
    tmp = tempfile.mkdtemp(prefix="af3059_")
    root2 = os.path.join(tmp, "IC1318B")
    dirs = {
        "A_张工": [("l1.fit", "2024-08-12"), ("l2.fit", "2024-08-12")],
        "B_李工": [("l1.fit", "2024-08-12"), ("l2.fit", "2024-08-12"),
                   ("l3.fit", "2024-08-12")],
        "C_我自己": [("l1.fit", "2024-08-20")],
    }
    for sub, files in dirs.items():
        d = os.path.join(root2, sub)
        os.makedirs(d, exist_ok=True)
        for fn, _dt in files:
            with open(os.path.join(d, fn), "wb") as f:
                f.write(b"x" * 64)

    real = pm.scan_frames(root2)
    log("  扫描出 %d 个分组" % len(real))
    for s in real:
        log("    dir=%s date=%s 帧数=%s" % (s["dir"], s["date"], s["count"]))
    chk("同一晚不同文件夹不再被合并（3 组）", len(real) == 3, len(real))
    chk("A_张工 独立成组 2 帧",
        any(s["count"] == 2 and s["dir"].endswith("A_张工") for s in real))
    chk("B_李工 独立成组 3 帧",
        any(s["count"] == 3 and s["dir"].endswith("B_李工") for s in real))
    chk("每组只来自一个文件夹（dir 唯一）",
        len({s["dir"] for s in real}) == len(real))

    # ---------- 4. 界面：目录列短写法 + 右键 + 打开文件夹 ----------
    log("== 4. 界面 ==")
    page = pl.ProjectDetailView(); page.resize(1500, 950); page.show()
    app.processEvents()
    page.raw_dir_edit.setText(root2)
    page.proj = {"sessions": [], "name": "IC 1318B"}
    page._fill_sessions(real)
    app.processEvents()

    t = page.tree
    shown = sorted(t.topLevelItem(i).text(7) for i in range(t.topLevelItemCount()))
    log("  目录列显示 =", shown)
    chk("目录列显示 ..\\子文件夹 形式",
        all(x.startswith("..\\") for x in shown), shown)
    chk("目录列不含盘符（未显示绝对路径）",
        all(not x.startswith("D:") and not x.startswith("C:") for x in shown), shown)
    # 完整路径仍在数据里
    full = t.topLevelItem(0).data(0, Qt.UserRole).get("dir")
    chk("UserRole 里仍是完整路径", os.path.isabs(full), full)

    chk("树已挂右键菜单策略",
        t.contextMenuPolicy() == Qt.CustomContextMenu,
        t.contextMenuPolicy())
    chk("_tree_menu 方法存在", hasattr(page, "_tree_menu"))
    chk("_open_folder 方法存在", hasattr(page, "_open_folder"))

    # 右键菜单：直接调方法，验证它能定位到该行的 dir（不真弹菜单）
    item = t.topLevelItem(0)
    s0 = item.data(0, Qt.UserRole)
    chk("首行 dir 指向真实存在的目录", os.path.isdir(s0.get("dir", "")),
        s0.get("dir"))

    # 目录不存在时给提示而不是崩（用不存在的路径调 _open_folder）
    try:
        page._open_folder(os.path.join(tmp, "不存在的目录"))
        chk("目录不存在时不抛异常", True)
    except Exception as e:
        chk("目录不存在时不抛异常", False, repr(e))
    # 空路径直接返回
    try:
        page._open_folder("")
        chk("空路径不抛异常", True)
    except Exception as e:
        chk("空路径不抛异常", False, repr(e))

    shutil.rmtree(tmp, ignore_errors=True)
    page.close()
except Exception:
    log("EXC:", traceback.format_exc())

log("")
log("通过 %d / %d" % (OK[0], OK[1]))
