# -*- coding: utf-8 -*-
"""v3.0.15 项目库/详情 离屏自检：覆盖本次 13 项需求的关键改动。"""
import os, sys, traceback
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["ASTRO_FILTER_CONFIG_DIR"] = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "_selftest_cfg_3015")

from PySide6.QtWidgets import QApplication
app = QApplication(sys.argv)

import project_model as pm
import project_lib_qt as pl

ok = []
def check(cond, msg):
    assert cond, msg
    ok.append(msg)

# ---------------- ProjectDetailView ---------------- #
dv = pl.ProjectDetailView(lib=None)
proj = pm.default_project("自检项目")
proj["sessions"].append(pm.default_session("light", "L", 120, 10,
                            os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "demo_frames")))
dv.load_project(proj)

w = dv._w
# v3.0.30：概览 / 器材 / 校准三张卡取消——会被引擎读到的字段并入处理卡三段，
# 其余（天体信息 / 标签 / 相机型号等）界面下线，数据层字段保留。
for key, name in (("gain", "增益"), ("sensor_temp", "传感器温度"),
                  ("binning", "Binning"), ("filters", "已用滤镜"),
                  ("calib_mode", "校准方式"), ("use_flat_dark", "使用暗平"),
                  ("dark_lib", "暗场库"), ("bias_lib", "偏置库"),
                  ("flat_lib", "平场库"), ("match_temp_tol", "温度容差"),
                  ("match_gain_tol", "增益容差"), ("match_exp_tol", "曝光容差")):
    check(w.get(key) is not None, "处理卡有%s（器材匹配/校准段）" % name)
for key, name in (("name", "项目名输入框"), ("target_name", "天体名输入框"),
                  ("target_type", "天体类型下拉"), ("target_const", "星座输入框"),
                  ("target_ra", "赤经输入框"), ("target_dec", "赤纬输入框"),
                  ("target_note", "目标备注"), ("tags", "标签输入框"),
                  ("cover", "封面输入框"), ("camera_model", "相机型号下拉"),
                  ("camera_type", "相机类型下拉"), ("pixel_size", "像元"),
                  ("offset", "偏置"), ("aperture", "口径"), ("focal", "焦距"),
                  ("mount", "赤道仪"), ("guiding", "导星")):
    check(w.get(key) is None, "%s已下线（数据层保留，界面不再出现）" % name)
check(dv.head_name.text() == "自检项目", "项目名在页头只读显示")
check(isinstance(dv.tree, pl.QTreeWidget), "帧组页有分组树")
check(isinstance(w.get("canvas"), pl.ComboBox), "处理页有画幅下拉")
check(w.get("min_cover") is not None, "处理页有最小覆盖帧数")
check(w.get("name_tpl") is None, "命名模板已下线（数据层保留）")
check(w.get("out_dir") is not None, "输出页有输出目录")
check(w.get("process_dir") is not None, "输出页有过程文件目录")

# 1) 下线字段的数据兼容：改别的字段不会冲掉已下线的记录
proj["target"]["name"] = "M42"
proj["target"]["constellation"] = "猎户座"
proj["tags"] = ["窄带", "SHO"]
proj["gear"]["camera_model"] = "ASI2600MM Pro"
dv.load_project(proj)
w["gain"].setValue(200)
dv.collect_to_project()
check(dv.proj["target"]["name"] == "M42", "下线字段 target.name 不被覆盖")
check(dv.proj["tags"] == ["窄带", "SHO"], "下线字段 tags 不被覆盖")
check(dv.proj["gear"]["camera_model"] == "ASI2600MM Pro", "下线字段 camera_model 不被覆盖")
check(dv.proj["gear"]["gain"] == 200, "在编字段 gain 正常写回")

# 2) 拍摄设备名称（新建时写入 gear.telescope）在页头只读显示
proj["gear"]["telescope"] = "ZWO Seestar S30 Pro"
dv.load_project(proj)
check(dv.head_gear.text() == "ZWO Seestar S30 Pro", "页头显示拍摄设备名称")

# 3) 帧组列表配色（透明背景继承卡片）
dv._apply_tree_theme()
ss = dv.tree.styleSheet()
check("QHeaderView::section" in ss, "帧组表头有主题样式")
check("background-color" in ss, "帧组树底色按主题（不再是默认白底）")

# 3b) 平铺视图底色 + 封面源尺寸统一
lib = pl.ProjectLibraryPage(app=None)
lib._apply_tiles_theme()
tss = lib.tiles.styleSheet()
check("#tileList" in tss, "平铺网格用 #id 选择器（优先级高于 Fluent）")
check("background-color" in tss, "平铺底色按主题（不再是默认白底）")
# 封面比例统一：平铺与封面流都用 3:4 源图
check(abs(pl.COVER_W / pl.COVER_H - 0.75) < 1e-9, "封面固定比例 3:4（240x320）")

# 4) 画幅默认最大化 + 最小覆盖帧数
check(w["canvas"].currentText() == pm.CANVAS_VALUES["max"], "画幅默认最大化")
check(w["min_cover"].text().strip() == "1", "最小覆盖帧数默认=1(整数)")

# 5) 命名模板已下线（v3.0.96）：界面不再有该控件，但数据层字段照旧保留
check(w.get("name_tpl") is None, "输出页不再出现命名模板")
dv.collect_to_project()
check(dv.proj["output"]["name_tpl"] == "{target}_{filter}_{exp}s",
      "命名模板字段不因下线被改写")

# ---------------- CoverFlowView 循环翻页 ---------------- #
cf = pl.CoverFlowView()
cf.set_projects([{"id": "a", "name": "A"}, {"id": "b", "name": "B"},
                 {"id": "c", "name": "C"}])
cf.set_current_index(0, animate=False)
cf._step_cyclic(-1)                                       # 上一页应绕回末尾
cf._offset = cf._target                                   # 同步完成动画
check(cf.current_index() == 2, "CoverFlow 循环：首→末")
cf.set_current_index(2, animate=False)
cf._step_cyclic(1)
cf._offset = cf._target
check(cf.current_index() == 0, "CoverFlow 循环：末→首(再+1)")

# ---------------- ProjectLibraryPage 平铺 + GPU 检测 ---------------- #
lib = pl.ProjectLibraryPage(app=None)
check(getattr(lib, "btn_view_flow", None) is not None, "库首页有封面流按钮")
check(getattr(lib, "btn_view_tile", None) is not None, "库首页有平铺按钮")
check(getattr(lib, "btn_gpu_detect", None) is not None, "库首页有 GPU 检测按钮")
lib._set_view("tiles")
check(lib.view_stack.currentIndex() == 1, "切到平铺视图")
check(lib.tiles.count() >= 0, "平铺视图可构建")
lib._detect_gpu()
check(len(lib.gpu_lb.text()) > 0, "GPU 检测有输出文本: %s" % lib.gpu_lb.text()[:40])

# ---------------- 主窗口冒烟 ---------------- #
import astro_filter_gui_qt as gui
win = gui.MainWindow()
win.show()
check(win is not None, "主窗口可构建")

print("v3.0.15 project selftest: %d/%d ok" % (len(ok), len(ok)))
