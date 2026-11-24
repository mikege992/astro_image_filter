# -*- coding: utf-8 -*-
"""v3.0.16 一键执行本项目 离屏自检：验证『一键执行本项目』按钮、raw_dir 持久化、运行入口。"""
import os, sys, traceback
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["ASTRO_FILTER_CONFIG_DIR"] = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "_selftest_cfg_3016")

from PySide6.QtWidgets import QApplication
app = QApplication(sys.argv)

import project_model as pm
import project_lib_qt as pl

ok = []
def check(cond, msg):
    assert cond, msg
    ok.append(msg)

# ---------------- ProjectDetailView 一键按钮 ---------------- #
dv = pl.ProjectDetailView(lib=None)
proj = pm.default_project("一键自检项目")
proj["sessions"].append(pm.default_session("light", "L", 120, 10,
                            os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "demo_frames")))
dv.load_project(proj)

# 1) 详情页底部有『一键执行本项目』按钮
check(getattr(dv, "b_run", None) is not None, "详情页存在一键执行按钮属性")
check(dv.b_run.text() == "一键执行本项目", "按钮文案=一键执行本项目")
check(dv.b_run.objectName() == "btnRunProject", "按钮 objectName=btnRunProject")

# 2) raw_dir 回填 + 收集 双向持久化
dv.raw_dir_edit.setText(r"D:\astro\raw\m42")
dv.collect_to_project()
check(proj["raw_dir"] == r"D:\astro\raw\m42", "raw_dir 收集写回 project")
# 重新载入应回填同一值
dv2 = pl.ProjectDetailView(lib=None)
dv2.load_project(proj)
check(dv2.raw_dir_edit.text() == r"D:\astro\raw\m42", "raw_dir 回填与收集一致（持久化）")

# 3) _run_project 存在且串接主窗口入口（不直接执行，避免启动 worker）
check(callable(getattr(dv, "_run_project", None)), "_run_project 方法存在")

# ---------------- 主窗口运行入口可调用 ---------------- #
import astro_filter_gui_qt as gui
win = gui.MainWindow()
win.show()
check(callable(getattr(win, "run_project_from_library", None)),
      "主窗口提供 run_project_from_library 串联入口")

# 运行入口对非法入参安全返回（proj 不是 dict / 缺素材）
try:
    win.run_project_from_library(None)
    win.run_project_from_library({"sessions": []})   # 无目录应安全退出不抛异常
    safe = True
except Exception as e:
    safe = False
    traceback.print_exc()
check(safe, "run_project_from_library 对空/缺参安全返回")

print("v3.0.16 project selftest: %d/%d ok" % (len(ok), len(ok)))
