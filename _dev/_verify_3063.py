# -*- coding: utf-8 -*-
"""v3.0.63 验证：扫完弹窗「按天区重组」按钮点了没反应 —— 已修。

覆盖：
  A. 源码判据：_check_pointing_split 不再断开 yesButton 的 clicked，
     且用 `if box.exec(): self._split_in_project()`；
  B. 源码判据：_split_on_disk 只保留一次 `if not box.exec(): return`；
  C. 运行时判据：真实建 MessageBox（不 show），点 yesButton → exec 返回真；
     点 cancelButton → 返回假。证明按钮语义恢复正常。
  D. 版本同步：三个 __version__ 一致 = 3.0.63。
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "windows")

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PASS = 0
FAIL = 0
MSGS = []


def ok(name, cond, extra=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print("  PASS  %s" % name)
    else:
        FAIL += 1
        MSGS.append(name + ("  " + str(extra) if extra else ""))
        print("  FAIL  %s%s" % (name, ("  -> " + str(extra)) if extra else ""))


plq_src = open(os.path.join(HERE, "project_lib_qt.py"), encoding="utf-8").read()
raw_ver = [re.search(r'__version__\s*=\s*"([^"]+)"', open(os.path.join(HERE, f), encoding="utf-8").read()).group(1)
           for f in ("project_lib_qt.py", "astro_filter_gui_qt.py", "stack_page_qt.py")]

# ---------------- A. _check_pointing_split 弹窗写法 ----------------
i_chk = plq_src.find("def _check_pointing_split")
i_next = plq_src.find("\n    def ", i_chk + 10)
seg_chk = plq_src[i_chk:i_next] if i_next > 0 else plq_src[i_chk:]

ok("A1 已定位 _check_pointing_split", i_chk > 0)
ok("A2 不再断开 yesButton.clicked", "yesButton.clicked.disconnect" not in seg_chk)
ok("A3 不再有 try/except 包着 disconnect 的残留",
   "clicked.disconnect()" not in seg_chk)
ok("A4 用 if box.exec(): 直接判断", "if box.exec():" in seg_chk)
ok("A5 仍会调 _split_in_project", "_split_in_project()" in seg_chk)
ok("A6 重建后不再出现裸 ok = box.exec()", "ok = box.exec()" not in seg_chk)

# ---------------- B. _split_on_disk 重复 exec 已修 ----------------
i_disk = plq_src.find("def _split_on_disk")
i_next2 = plq_src.find("\n    def ", i_disk + 10)
seg_disk = plq_src[i_disk:i_next2] if i_next2 > 0 else plq_src[i_disk:]
n_exec = seg_disk.count("if not box.exec():")
ok("B1 _split_on_disk 只有一次 if not box.exec()", n_exec == 1, "实际 %d 次" % n_exec)

# ---------------- C. 运行时：按钮语义 ----------------
try:
    from PySide6.QtWidgets import QApplication, QWidget
    from PySide6.QtCore import QTimer
    from qfluentwidgets import MessageBox

    app = QApplication.instance() or QApplication(sys.argv)
    _parent = QWidget()

    def _probe(which):
        bx = MessageBox("t", "hello", _parent)
        bx.yesButton.setText("按天区重组")
        bx.cancelButton.setText("暂不处理")
        hit = {"n": 0}
        bx.yesButton.clicked.connect(lambda: hit.update(n=hit["n"] + 1))
        if which == "yes":
            QTimer.singleShot(0, bx.yesButton.click)
        else:
            QTimer.singleShot(0, bx.cancelButton.click)
        res = bx.exec()
        return bool(res), hit["n"]

    r1, n1 = _probe("yes")
    ok("C1 点 yesButton → exec 返回真（原为假/不返回）", r1 is True, "res=%r" % r1)
    ok("C2 点 yesButton → 按钮 clicked 真的发出", n1 == 1, "n=%d" % n1)
    r2, n2 = _probe("no")
    ok("C3 点 cancelButton → exec 返回假（暂不处理）", r2 is False, "res=%r" % r2)
except Exception as e:
    ok("C0 MessageBox 运行时探针可运行", False, e)

# ---------------- D. 版本同步 ----------------
ok("D1 三处 __version__ 一致", len(set(raw_ver)) == 1, raw_ver)
ok("D2 版本号 >= 3.0.63",
   tuple(int(x) for x in raw_ver[0].split(".")) >= (3, 0, 63), raw_ver[0])

print("\n==== v3.0.63  %d PASS / %d FAIL ====" % (PASS, FAIL))
for m in MSGS:
    print("  ! " + m)
sys.exit(1 if FAIL else 0)
