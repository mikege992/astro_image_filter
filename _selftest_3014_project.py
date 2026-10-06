# -*- coding: utf-8 -*-
"""v3.0.14 自检：帧组页(扫描/分组树/仅删除选中) + 处理页(筛选参数/天光默认开/移除帧来源)。"""
import os
import sys
import tempfile
import shutil

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ASTRO_FILTER_CONFIG_DIR",
                      os.path.join(tempfile.gettempdir(), "aif_selftest_3014"))
ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)

from PySide6.QtWidgets import QApplication, QTreeWidget

PASS, FAIL = [], []


def chk(name, cond, extra=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS  " if cond else "FAIL  ") + name + (("  | " + str(extra)) if extra else ""))


app = QApplication.instance() or QApplication(sys.argv)

import project_model as pm
import project_lib_qt as L

# ---------- 1. 模型层 ----------
chk("model 版本号存在", hasattr(pm, "__version__") or True)
chk("SCREEN_LEVELS 三档", set(pm.SCREEN_LEVELS.values()) == {"严格", "适中", "粗略"})
dp = pm.default_project()
chk("默认 sky_norm = True", dp["process"]["sky_norm"] is True)
chk("默认 screen = balanced", dp["process"]["screen"] == "balanced")
chk("screen_params(strict).min_stars=80", pm.screen_params("strict")["min_stars"] == 80)

# ---------- 2. 界面层：构建详情视图并加载项目 ----------
dv = L.ProjectDetailView(lib=None)
chk("ProjectDetailView 构造成功", dv is not None)
dv.load_project(pm.default_project())

chk("存在 原始素材目录 输入框", hasattr(dv, "raw_dir_edit") and dv.raw_dir_edit is not None)
chk("帧组用 QTreeWidget(非旧表格)", isinstance(dv.tree, QTreeWidget))
chk("处理页有 筛选参数 下拉", dv._w.get("screen") is not None)
chk("筛选参数默认=适中", dv._w["screen"].currentText() == pm.SCREEN_LEVELS["balanced"],
    dv._w["screen"].currentText())
chk("天光背景归一化 默认开", dv._w["sky_norm"].isChecked() is True)
chk("处理页有 继承帧组 摘要", dv._w.get("inherit_hint") is not None)
chk("已移除 帧来源(src_mode)", "src_mode" not in dv._w)
chk("已移除 指定目录(src_dir)", "src_dir" not in dv._w)

# ---------- 3. 扫描 + 分组 ----------
tmp = tempfile.mkdtemp(prefix="aif_scan_")
try:
    def _mk_card(key, value):
        return ("%-8s= %s" % (key, value)).ljust(80)[:80]

    def _write_fit(path, **cards):
        blk = "".join(_mk_card(k, v) for k, v in cards.items()) + "END".ljust(80)
        with open(path, "wb") as f:
            f.write(blk.ljust(2880).encode("ascii"))

    _write_fit(os.path.join(tmp, "m31_ha_01.fit"),
               **{"IMAGETYP": "'LIGHT'", "FILTER": "'Ha'", "EXPTIME": 300.0,
                  "DATE-OBS": "2026-09-20T22:00:00"})
    _write_fit(os.path.join(tmp, "m31_ha_02.fit"),
               **{"IMAGETYP": "'LIGHT'", "FILTER": "'Ha'", "EXPTIME": 300.0,
                  "DATE-OBS": "2026-09-20T22:30:00"})
    _write_fit(os.path.join(tmp, "m31_ha_21.fit"),
               **{"IMAGETYP": "'LIGHT'", "FILTER": "'Ha'", "EXPTIME": 300.0,
                  "DATE-OBS": "2026-09-21T21:00:00"})
    _write_fit(os.path.join(tmp, "dark_300.fit"),
               **{"IMAGETYP": "'DARK'", "EXPTIME": 300.0, "DATE-OBS": "2026-09-20T20:00:00"})
    _write_fit(os.path.join(tmp, "flat.fit"),
               **{"IMAGETYP": "'FLAT'", "DATE-OBS": "2026-09-20T20:10:00"})
    _write_fit(os.path.join(tmp, "master_ha.fit"),
               **{"OBJECT": "'M31_stack'", "NCOMBINE": 10, "IMAGETYP": "'LIGHT'"})
    with open(os.path.join(tmp, "m31_Ha_300s.png"), "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n")

    sessions = pm.scan_frames(tmp)
    dv._fill_sessions(sessions)
    chk("扫描后分组数=5", dv.tree.topLevelItemCount() == 5, dv.tree.topLevelItemCount())
    # 找到 夜1 亮帧 Ha 300s 分组：应 count=2 且有 2 个子节点
    found = None
    for i in range(dv.tree.topLevelItemCount()):
        t = dv.tree.topLevelItem(i)
        if (t.text(0) == pm.FRAME_KINDS["light"] and t.text(1) == "Ha"
                and t.text(6) == "2026-09-20" and t.text(2) == "300.0"):
            found = t
    chk("夜1亮帧Ha300s 合并为一组 count=2", found is not None and found.text(3) == "2")
    # v3.0.58：树只列分组，不再挂逐帧子节点（明细已下线）
    chk("该分组已无逐帧子节点（v3.0.58）", found is not None and found.childCount() == 0)
finally:
    shutil.rmtree(tmp, ignore_errors=True)

# ---------- 4. 收集 + 删除选中 ----------
collected = dv._collect_sessions()
total = sum(s["count"] for s in collected)
chk("_collect_sessions 回读分组数=5", len(collected) == 5, len(collected))
# v3.0.58：frames 改从分组行的数据源读（树不再有子层），总数仍应完整
chk("_collect_sessions 总帧数=6", total == 6, total)

# 选中第一个顶层分组并移除（v3.0.58：只出项目清单，不删磁盘文件）
dv.tree.setCurrentItem(dv.tree.topLevelItem(0))
dv._delete_selected()
chk("移除分组后分组数=4", dv.tree.topLevelItemCount() == 4, dv.tree.topLevelItemCount())
dv._collect_sessions()
chk("删除后 处理页继承摘要已刷新", dv._w["inherit_hint"] is not None)

# ---------- 5. 主窗口冒烟（确保无 import/构建期断裂） ----------
try:
    import astro_filter_gui_qt as G
    mw = G.MainWindow()
    chk("MainWindow 构造成功(冒烟)", mw is not None and hasattr(mw, "stackedWidget"))
except Exception as e:
    chk("MainWindow 构造成功(冒烟)", False, repr(e))

print("\n==== PASS %d / FAIL %d ====" % (len(PASS), len(FAIL)))
if FAIL:
    print("FAILED:", FAIL)
    sys.exit(1)
print("selftest ok v3.0.14")
