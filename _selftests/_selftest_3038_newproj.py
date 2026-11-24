# -*- coding: utf-8 -*-
"""_selftest_3038_newproj.py —— v3.0.38 新建项目卡片护栏（离屏 Qt）。

用户要求三件事，本护栏按「数据层 → 界面结构 → 自动带出 → 端到端」四层守住：
  1. **素材存放位置排到第一行**（原来在第三行）。判据不是看代码顺序，而是量
     栅格第 0 行放的到底是不是素材位置；
  2. **选好目录后自动用文件夹名填项目名**；
  3. **选好目录后自动从素材里第一个 FITS 的头探设备型号**（INSTRUME → TELESCOP
     → CAMERA），并**取消「拍摄设备名称」的必填**——探不到留空也能创建。

三层最容易回归的点，各设一条断言：
  · 数据层：递归能找到子目录里的 FITS；头里没有型号键不硬凑；坏头不炸；
  · 「不覆盖手填」：用户改过的项目名 / 设备名，换目录时**不能**被冲掉；
  · 端到端：设备名留空 → `_accept()` 照样通过（这一条守的就是「取消必填」）。

离屏运行：QT_QPA_PLATFORM=offscreen。
"""
import os
import shutil
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QGridLayout, QLabel, QLineEdit  # noqa: E402
from qfluentwidgets import ToolButton  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import project_lib_qt as pl   # noqa: E402
import project_model as pm    # noqa: E402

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


# --------------------------------------------------------------------------- #
# 造素材：手写 FITS 头块（read_fits_cards 要求整块 2880 字节，不足即视为损坏）
# --------------------------------------------------------------------------- #
def _card(key, val):
    return ("%-8s= %s" % (key, val)).ljust(80)[:80]


def _make_fits(path, cards=None):
    blk = _card("SIMPLE", "T")
    blk += _card("BITPIX", "16")
    for k, v in (cards or {}).items():
        blk += _card(k, "'%s'" % v)      # 字符串型卡片：值带单引号
    blk += _card("END", "")
    with open(path, "wb") as f:
        f.write(blk.encode("ascii").ljust(2880, b" ")[:2880])


def main():
    app = QApplication.instance() or QApplication([])   # noqa: F841
    tmp = tempfile.mkdtemp(prefix="aif_st3038_")
    try:
        # ================= 1. 数据层：找 FITS / 探设备型号 ================= #
        print("== 1. 数据层 find_first_fits / probe_device_name ==")
        chk("FITS_EXTS 只认纯 FITS",
            pm.FITS_EXTS == (".fits", ".fit", ".fts"), str(pm.FITS_EXTS))
        chk("设备型号键优先级 INSTRUME→TELESCOP→CAMERA",
            pm.FITS_DEVICE_KEYS == ("INSTRUME", "TELESCOP", "CAMERA"),
            str(pm.FITS_DEVICE_KEYS))

        d_empty = os.path.join(tmp, "空目录")
        os.makedirs(d_empty)
        chk("空目录 → find_first_fits 返回空串", pm.find_first_fits(d_empty) == "",
            repr(pm.find_first_fits(d_empty)))
        chk("空目录 → 设备名为空", pm.probe_device_name(d_empty) == "",
            repr(pm.probe_device_name(d_empty)))
        chk("不存在的目录不炸，返回空", pm.find_first_fits(tmp + "/根本不存在") == "")

        # 顶层：非 FITS 排在前面，不应被误选
        d_top = os.path.join(tmp, "顶层素材")
        os.makedirs(d_top)
        open(os.path.join(d_top, "aaa_thumb.png"), "wb").write(b"\x89PNG")
        open(os.path.join(d_top, "bbb_log.txt"), "wb").write(b"x")
        f_top = os.path.join(d_top, "ccc_light.fit")
        _make_fits(f_top, {"INSTRUME": "ZWO Seestar S50", "TELESCOP": "Seestar"})
        chk("顶层命中 .fit（png/txt 排前面也不误选）",
            pm.find_first_fits(d_top) == f_top, repr(pm.find_first_fits(d_top)))
        chk("读 INSTRUME 得设备名",
            pm.probe_device_name(d_top) == "ZWO Seestar S50",
            repr(pm.probe_device_name(d_top)))

        # 递归：日期 / light 两层子目录
        d_deep = os.path.join(tmp, "M42_窄带_SHO")
        sub = os.path.join(d_deep, "2026-01-01", "light")
        os.makedirs(sub)
        _make_fits(os.path.join(sub, "frame_0001.fits"),
                   {"TELESCOP": "SkyWatcher 150P"})
        chk("递归进两层子目录也能找到",
            pm.find_first_fits(d_deep).endswith("frame_0001.fits"),
            repr(pm.find_first_fits(d_deep)))
        chk("INSTRUME 缺 → 退到 TELESCOP",
            pm.probe_device_name(d_deep) == "SkyWatcher 150P",
            repr(pm.probe_device_name(d_deep)))

        # 只有 CAMERA
        d_cam = os.path.join(tmp, "只有CAMERA")
        os.makedirs(d_cam)
        _make_fits(os.path.join(d_cam, "x.fits"), {"CAMERA": "ASI2600MM Pro"})
        chk("只有 CAMERA 时取 CAMERA",
            pm.probe_device_name(d_cam) == "ASI2600MM Pro",
            repr(pm.probe_device_name(d_cam)))

        # 头里没有这三个键
        d_none = os.path.join(tmp, "无型号")
        os.makedirs(d_none)
        _make_fits(os.path.join(d_none, "y.fits"), {"OBJECT": "M42"})
        chk("头里没有设备键 → 留空，不硬凑",
            pm.probe_device_name(d_none) == "",
            repr(pm.probe_device_name(d_none)))

        # 坏 FITS（头块不足 2880）
        d_bad = os.path.join(tmp, "坏文件")
        os.makedirs(d_bad)
        open(os.path.join(d_bad, "broken.fits"), "wb").write(b"SIMPLE  = T")
        chk("损坏 FITS 不炸，返回空", pm.probe_device_name(d_bad) == "",
            repr(pm.probe_device_name(d_bad)))

        # ================= 1b. 后缀清洗 strip_name_suffix（v3.0.39） ================= #
        print("== 1b. 后缀清洗 strip_name_suffix ==")
        S = pm.strip_name_suffix
        chk("_sub 被剥掉", S("M42_sub") == "M42", repr(S("M42_sub")))
        chk("大小写不敏感（_SUB 同样剥）", S("M42_SUB") == "M42", repr(S("M42_SUB")))
        chk("已知帧类型后缀都剥（light/dark/flat/bias/stack/master/aligned）",
            all(S("M42_%s" % k) == "M42" for k in
                ("light", "dark", "flat", "bias", "stack", "master", "aligned")),
            repr([S("M42_%s" % k) for k in
                  ("light", "dark", "flat", "bias", "stack", "master", "aligned")]))
        chk("只剥**最后一段**：M42_sub_light → M42_sub",
            S("M42_sub_light") == "M42_sub", repr(S("M42_sub_light")))
        chk("多段中文名不被误伤：M42_窄带_SHO 原样",
            S("M42_窄带_SHO") == "M42_窄带_SHO", repr(S("M42_窄带_SHO")))
        chk("滤镜后缀 Ha/OIII 不在白名单 → 保留",
            S("M42_Ha") == "M42_Ha" and S("M42_OIII") == "M42_OIII",
            "%r / %r" % (S("M42_Ha"), S("M42_OIII")))
        chk("无下划线 / 空串 / 首尾下划线都不动",
            S("M42") == "M42" and S("") == "" and S("_sub") == "_sub"
            and S("M42_") == "M42_",
            "%r %r %r %r" % (S("M42"), S(""), S("_sub"), S("M42_")))
        # 设备名专属：strip_short=True 额外剥纯数字 / ≤3 个 ASCII 字母
        chk("默认不剥 ASI2600MM_Pro（型号自带下划线）",
            S("ASI2600MM_Pro") == "ASI2600MM_Pro", repr(S("ASI2600MM_Pro")))
        chk("strip_short 不剥 Title case 型号词：ASI2600MM_Pro 完整保留",
            S("ASI2600MM_Pro", strip_short=True) == "ASI2600MM_Pro",
            repr(S("ASI2600MM_Pro", strip_short=True)))
        chk("strip_short 不剥 EQ6_Pro / AZ_Mini 这类型号词",
            S("EQ6_Pro", strip_short=True) == "EQ6_Pro"
            and S("AZ_Mini", strip_short=True) == "AZ_Mini",
            "%r / %r" % (S("EQ6_Pro", strip_short=True),
                         S("AZ_Mini", strip_short=True)))
        chk("strip_short 剥全大写短标记：Camera_RGB → Camera",
            S("Camera_RGB", strip_short=True) == "Camera",
            repr(S("Camera_RGB", strip_short=True)))
        chk("strip_short 剥纯数字尾段：S50_001 → S50",
            S("ZWO Seestar S50_001", strip_short=True) == "ZWO Seestar S50",
            repr(S("ZWO Seestar S50_001", strip_short=True)))
        chk("strip_short 剥 ≤3 字母短段：Camera_cam → Camera",
            S("Camera_cam", strip_short=True) == "Camera",
            repr(S("Camera_cam", strip_short=True)))
        chk("strip_short 不误伤中文短尾段（项目名不开这个开关）",
            S("M42_窄带") == "M42_窄带", repr(S("M42_窄带")))
        chk("白名单是集合且非空", isinstance(pm.NAME_SUFFIXES, frozenset)
            and len(pm.NAME_SUFFIXES) > 10, str(type(pm.NAME_SUFFIXES)))

        # 端到端：FITS 头里的 INSTRUME 带 _sub → 探出来的设备名已剥干净
        d_dev = os.path.join(tmp, "设备带后缀")
        os.makedirs(d_dev)
        _make_fits(os.path.join(d_dev, "f.fits"),
                   {"INSTRUME": "ZWO Seestar S50_sub"})
        chk("端到端：头里 INSTRUME 带 _sub → 剥干净",
            pm.probe_device_name(d_dev) == "ZWO Seestar S50",
            repr(pm.probe_device_name(d_dev)))

        # ================= 2. 界面结构：素材位置第一行 ================= #
        print("== 2. 新建卡片结构：素材存放位置排第一 ==")
        lib = pl.ProjectLibraryPage(None)
        lib.resize(1600, 940)
        dlg = pl.NewProjectDialog(lib)
        dlg.widget.layout().activate()

        vbox = dlg.widget.layout()
        grid = None
        for i in range(vbox.count()):
            if isinstance(vbox.itemAt(i), QGridLayout):
                grid = vbox.itemAt(i)
                break
        chk("卡片内找得到参数栅格", grid is not None)

        labels = []
        for r in range(grid.rowCount()):
            it = grid.itemAtPosition(r, 0)
            w = it.widget() if it else None
            if isinstance(w, QLabel):
                labels.append(w.text())
        chk("三行标签顺序：素材存放位置 → 项目名称 → 拍摄设备名称",
            labels[:3] == ["素材存放位置 *", "项目名称 *", "拍摄设备名称"],
            repr(labels[:3]))
        chk("拍摄设备名称不再是必填（标签无星号）",
            "拍摄设备名称" in labels and "*" not in
            [t for t in labels if "设备" in t][0],
            repr([t for t in labels if "设备" in t]))
        chk("素材位置行仍带「选目录」图标按钮",
            dlg.e_dir.parent().findChild(ToolButton, "formIconBtn") is not None)
        chk("三个输入框高一致 FORM_CTRL_H(%d)" % pl.FORM_CTRL_H,
            all(b.height() == pl.FORM_CTRL_H
                for b in (dlg.e_dir, dlg.e_name, dlg.e_dev)),
            str([b.height() for b in (dlg.e_dir, dlg.e_name, dlg.e_dev)]))
        chk("卡片内仍是 3 个输入框",
            len(dlg.widget.findChildren(QLineEdit)) == 3,
            str(len(dlg.widget.findChildren(QLineEdit))))

        # ================= 3. 自动带出：项目名 + 设备名 ================= #
        print("== 3. 选目录后自动带出（项目名 / 设备名）==")
        dlg.e_name.setText("")
        dlg.e_dev.setText("")
        dlg._apply_dir(d_deep)
        chk("项目名自动取文件夹名", dlg.e_name.text() == "M42_窄带_SHO",
            repr(dlg.e_name.text()))
        chk("设备名自动取 FITS 头型号",
            dlg.e_dev.text() == "SkyWatcher 150P", repr(dlg.e_dev.text()))

        # 手填不被覆盖
        dlg.e_name.setText("我的猎户座")
        dlg._apply_dir(d_top)          # 换一个目录：顶层那个
        chk("手填的项目名不被自动值覆盖",
            dlg.e_name.text() == "我的猎户座", repr(dlg.e_name.text()))
        chk("自动填的设备名（未被手改）会被换成新目录的型号",
            dlg.e_dev.text() == "ZWO Seestar S50", repr(dlg.e_dev.text()))

        # 手填设备名同样不被覆盖
        dlg.e_dev.setText("我手填的相机")
        dlg._apply_dir(d_deep)
        chk("手填的设备名不被自动值覆盖",
            dlg.e_dev.text() == "我手填的相机", repr(dlg.e_dev.text()))

        # 探不到就留空，且不报错
        dlg.e_dev.setText("")
        dlg._auto_dev = ""
        dlg._apply_dir(d_empty)
        chk("探不到设备型号 → 留空且不报错",
            dlg.e_dev.text() == "" and dlg.lb_err.text() == "",
            "dev=%r err=%r" % (dlg.e_dev.text(), dlg.lb_err.text()))

        # 手敲 / 粘贴路径（editingFinished）也要触发
        dlg.e_name.setText("")
        dlg._auto_name = ""
        dlg.e_dir.setText(d_deep)
        dlg.e_dir.editingFinished.emit()
        chk("手敲路径（editingFinished）也自动带出项目名",
            dlg.e_name.text() == "M42_窄带_SHO", repr(dlg.e_name.text()))
        dlg.e_dir.setText("不是目录")
        dlg.e_dir.editingFinished.emit()
        chk("手敲的不是有效目录 → 不探、不改已有项目名",
            dlg.e_name.text() == "M42_窄带_SHO", repr(dlg.e_name.text()))

        # 文件夹名带帧类型后缀 → 项目名剥干净
        d_suf = os.path.join(tmp, "M42_sub")
        os.makedirs(d_suf)
        dlg.e_name.setText("")
        dlg._auto_name = ""
        dlg._apply_dir(d_suf)
        chk("文件夹名 M42_sub → 项目名 M42（后缀不进项目名）",
            dlg.e_name.text() == "M42", repr(dlg.e_name.text()))

        # ================= 4. 端到端：设备名留空也能创建 ================= #
        print("== 4. 设备名取消必填 / 其余必填仍在 ==")
        for kw, msg in (({"name": "", "dir": d_deep}, "缺项目名"),
                        ({"name": "M42", "dir": ""}, "缺素材位置"),
                        ({"name": "M42", "dir": tmp + "/不存在"}, "目录不存在")):
            dlg.data = None
            dlg.e_name.setText(kw["name"])
            dlg.e_dev.setText("")
            dlg.e_dir.setText(kw["dir"])
            dlg._accept()
            chk("仍然拦住「%s」" % msg,
                dlg.data is None and dlg.lb_err.text() != "",
                "data=%r err=%r" % (dlg.data, dlg.lb_err.text()))

        dlg.data = None
        dlg.e_name.setText("M42 窄带")
        dlg.e_dev.setText("")                 # 设备名留空
        dlg.e_dir.setText(d_deep)
        dlg._accept()
        chk("设备名留空 → 仍可创建（取消必填）",
            dlg.data is not None,
            "data=%r err=%r" % (dlg.data, dlg.lb_err.text()))
        chk("留空的设备名写库为空串",
            dlg.data and dlg.data["telescope"] == "",
            str(dlg.data))
        chk("data 三项齐全且素材位置正确",
            dlg.data and set(dlg.data) == {"name", "telescope", "raw_dir"}
            and dlg.data["raw_dir"] == d_deep, str(dlg.data))

        # 端到端：走 new_project()，留空设备名不该在页头显示成乱七八糟的东西
        real_dlg = pl.NewProjectDialog

        class _StubDlg(object):
            def __init__(self, *a, **k):
                self.data = {"name": "端到端无设备", "telescope": "",
                             "raw_dir": d_deep}

            def exec(self):
                return pl.QDialog.Accepted

        try:
            pl.library.NewProjectDialog = _StubDlg
            n0 = len(lib.projects)
            lib.new_project()
            app.processEvents()
            cur = lib.flow.current_project()
            chk("端到端：项目已入库", len(lib.projects) == n0 + 1,
                "%d → %d" % (n0, len(lib.projects)))
            chk("端到端：空设备名写进 gear.telescope 为空串",
                (cur or {}).get("gear", {}).get("telescope") == "",
                repr((cur or {}).get("gear", {}).get("telescope")))
            dv = lib.detail
            dv.load_project(cur or {})
            app.processEvents()
            chk("端到端：详情页页头设备名为空串（不是 None/占位）",
                dv.head_gear.text() == "",
                repr(dv.head_gear.text()))
        finally:
            pl.library.NewProjectDialog = real_dlg
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print("\n3038 newproj: %d/%d" % (_ok, _all))
    return 0 if _ok == _all else 1


if __name__ == "__main__":
    sys.exit(main())
