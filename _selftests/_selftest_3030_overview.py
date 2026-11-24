# -*- coding: utf-8 -*-
"""_selftest_3030_overview.py —— v3.0.30 新建流程 + 详情页结构重构护栏（离屏 Qt）。

覆盖：
  1. 新建项目悬浮卡片 NewProjectDialog：三项必填校验（名称 / 设备 / 素材目录，
     且目录必须真实存在）、通过后 data 正确、卡片宽度落栅格；
  2. 新建流程端到端（桩对话框）：名称 / 拍摄设备名称 / 素材位置写进项目，
     自动进详情页并触发一次自动扫描；
  3. 自动扫描时机：无目录 / 目录不存在 / 已有分组 → 不扫；有目录且无分组 → 扫；
  4. 详情页头部：项目名 18px 加粗只读 + 拍摄设备名 + 封面图标按钮（点击改封面）；
  5. 详情页结构：三张卡（帧组 / 处理 / 输出）、处理卡三条分割线分三段、
     字段归属正确、区块行高与普通行同节距；
  6. 帧组卡固定长说明已删（只剩动态继承摘要）；
  7. 数据兼容：已下线字段（target.* / tags / 相机型号…）collect 时不覆盖。

离屏运行：QT_QPA_PLATFORM=offscreen。
"""
import atexit
import os
import shutil
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
# 隔离配置目录：本测试会走 lib._save() 落盘，绝不能碰真实 projects.json
_TMP = tempfile.mkdtemp(prefix="ast3030_")
os.environ["ASTRO_FILTER_CONFIG_DIR"] = _TMP
atexit.register(lambda: shutil.rmtree(_TMP, ignore_errors=True))

from PySide6.QtWidgets import QApplication, QWidget, QLineEdit  # noqa: E402
from qfluentwidgets import CardWidget, ToolButton, MaskDialogBase  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import project_lib_qt as pl    # noqa: E402
import project_model as pm     # noqa: E402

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
    app = QApplication.instance() or QApplication([])
    _SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # 真实存在的目录，可当素材位置

    # ================= 1. 新建项目悬浮卡片 ================= #
    print("== 1. 新建项目卡片 NewProjectDialog ==")
    lib = pl.ProjectLibraryPage(None)
    lib.resize(1600, 940)
    dlg = pl.NewProjectDialog(lib)
    chk("继承 MaskDialogBase（遮罩 + 居中 + 淡入）",
        isinstance(dlg, MaskDialogBase))
    chk("卡片宽 == NewProjectDialog.CARD_W(%d)" % pl.NewProjectDialog.CARD_W,
        dlg.widget.width() == pl.NewProjectDialog.CARD_W,
        "实测 %d" % dlg.widget.width())
    chk("卡片宽落在 4pt 半格网格上",
        pl.NewProjectDialog.CARD_W % pl.FORM_ROW_GAP == 0)
    dlg.widget.layout().activate()
    check_boxes = [dlg.e_name, dlg.e_dev, dlg.e_dir]
    chk("卡片内三个输入框（项目名称 / 拍摄设备名称 / 素材存放位置）",
        all(isinstance(b, QLineEdit) for b in check_boxes)
        and len(dlg.widget.findChildren(QLineEdit)) == 3,
        str([type(b).__name__ for b in check_boxes]))
    chk("三个输入框高 == FORM_CTRL_H(%d)" % pl.FORM_CTRL_H,
        all(b.height() == pl.FORM_CTRL_H for b in check_boxes),
        str([b.height() for b in check_boxes]))
    chk("素材位置带「选目录」图标按钮",
        dlg.e_dir.parent().findChild(ToolButton, "formIconBtn") is not None)
    chk("卡片底部有「创建」按钮", dlg.b_ok.objectName() == "btnNewProjectOk")

    # 校验：四项都不通过时 data 必须保持 None（且不关闭卡片）
    for kw, msg in (({}, "全空"),
                    ({"name": "M42"}, "只有名称"),
                    ({"name": "M42", "dev": "S50"}, "缺素材位置"),
                    ({"name": "M42", "dev": "S50", "dir": _TMP + "/不存在"},
                     "素材目录不存在")):
        dlg.data = None
        dlg.e_name.setText(kw.get("name", ""))
        dlg.e_dev.setText(kw.get("dev", ""))
        dlg.e_dir.setText(kw.get("dir", ""))
        dlg._accept()
        chk("校验拦住「%s」" % msg, dlg.data is None and dlg.lb_err.text() != "",
            "data=%r err=%r" % (dlg.data, dlg.lb_err.text()))

    dlg.e_name.setText("  M42 窄带  ")
    dlg.e_dev.setText("ZWO Seestar S30 Pro")
    dlg.e_dir.setText(_SRC)
    dlg._accept()
    chk("三项齐全且目录存在 → 通过校验", dlg.data is not None)
    chk("名称首尾空格被清掉", dlg.data and dlg.data["name"] == "M42 窄带",
        str(dlg.data))
    chk("data 三项齐全（name / telescope / raw_dir）",
        dlg.data and set(dlg.data) == {"name", "telescope", "raw_dir"},
        str(dlg.data))

    # ================= 2. 新建流程端到端（桩对话框） ================= #
    print("== 2. 新建流程端到端（桩对话框） ==")
    scanned = []
    real_dlg = pl.NewProjectDialog

    class _StubDlg(object):
        """桩：直接给出三项数据，exec() 返回 Accepted。"""
        def __init__(self, *a, **k):
            self.data = {"name": "端到端项目", "telescope": "ZWO Seestar S50",
                         "raw_dir": _SRC}

        def exec(self):
            return pl.QDialog.Accepted

    try:
        pl.library.NewProjectDialog = _StubDlg
        lib.detail.auto_scan_once = lambda: scanned.append(1)
        n0 = len(lib.projects)
        lib.new_project()
        app.processEvents()
    finally:
        pl.library.NewProjectDialog = real_dlg
        try:
            del lib.detail.auto_scan_once   # 撤掉桩，恢复类方法（否则后面测不了）
        except AttributeError:
            pass
    chk("项目已入库（%d → %d）" % (n0, len(lib.projects)),
        len(lib.projects) == n0 + 1)
    p = lib.projects[-1]
    chk("项目名称写入", p.get("name") == "端到端项目", str(p.get("name")))
    chk("拍摄设备名称写入 gear.telescope",
        (p.get("gear") or {}).get("telescope") == "ZWO Seestar S50",
        str((p.get("gear") or {}).get("telescope")))
    chk("素材位置写入 raw_dir", p.get("raw_dir") == _SRC, str(p.get("raw_dir")))
    chk("落盘成功（重读仍在）",
        any(x.get("name") == "端到端项目" for x in pm.load_library()))
    chk("创建后进入详情页", lib.in_detail())
    chk("创建后触发一次自动扫描", len(scanned) == 1, "n=%d" % len(scanned))

    # ================= 3. 自动扫描触发时机 ================= #
    print("== 3. 自动扫描时机 ==")
    d = lib.detail
    calls = []
    real_scan = d._scan_clicked
    d._scan_clicked = lambda: calls.append(1)
    try:
        d.raw_dir_edit.setText("")
        d.tree.clear()
        d.auto_scan_once()
        chk("素材目录为空 → 不扫", not calls)

        d.raw_dir_edit.setText(_TMP + "/不存在的目录")
        d.auto_scan_once()
        chk("素材目录不存在 → 不扫", not calls)

        d.raw_dir_edit.setText(_SRC)
        _proj = pm.default_project("已有分组")
        _proj["sessions"] = [pm.default_session("light", "L", 120, 3, _SRC)]
        d.load_project(_proj)
        d.auto_scan_once()
        chk("已有分组 → 不重扫（避免每次进页白等）", not calls,
            "tree=%d" % d.tree.topLevelItemCount())

        d.load_project(pm.default_project("空分组"))
        chk("空分组项目载入后 tree 为空", d.tree.topLevelItemCount() == 0)
        d.raw_dir_edit.setText(_SRC)      # raw_dir 由用户/新建卡片给，这里补上
        d.auto_scan_once()
        chk("目录有效且无分组 → 扫一次", len(calls) == 1, "n=%d" % len(calls))
    finally:
        d._scan_clicked = real_scan

    # ================= 4. 详情页头部 ================= #
    print("== 4. 详情页头部 ==")
    d.load_project(p)
    f = d.head_name.font()
    chk("项目名字号 18px 且加粗（比正文 14px 大一号）",
        f.pixelSize() == 18 and f.bold(), "px=%d bold=%s" % (f.pixelSize(), f.bold()))
    chk("项目名只读显示（无 name 输入框）",
        d.head_name.text() == "端到端项目" and "name" not in d._w)
    chk("页头显示拍摄设备名称",
        d.head_gear.text() == "ZWO Seestar S50", d.head_gear.text())
    cov = d.findChild(ToolButton, "btnCoverPick")
    chk("页头有封面图标按钮", cov is not None)
    chk("封面按钮定宽同高（%d x %d）" % (pl.FORM_ICON_W, pl.FORM_CTRL_H),
        cov is not None and cov.width() == pl.FORM_ICON_W
        and cov.height() == pl.FORM_CTRL_H)
    d._cover_path = "H:/x/cover.png"
    d.collect_to_project()
    chk("封面路径经 _cover_path 写回 proj",
        d.proj.get("cover") == "H:/x/cover.png", str(d.proj.get("cover")))

    # ================= 5. 详情页结构：三卡 + 三段 ================= #
    print("== 5. 详情页结构 ==")
    lib.resize(1600, 940)
    lib.show()
    lib.refresh()
    app.processEvents()
    lib.open_detail(0)
    app.processEvents()
    from PySide6.QtWidgets import QScrollArea
    sa = d.findChild(QScrollArea)
    inner = sa.widget()
    cards = {}
    for c in inner.findChildren(CardWidget):
        if c.parent() is not inner:
            continue
        for lb in c.findChildren(pl.StrongBodyLabel):
            cards[lb.text()] = c
            break
    chk("三张卡：帧组 / 处理 / 输出",
        set(cards) == {"帧组", "处理", "输出"}, str(sorted(cards)))
    secs = [w for w in cards["处理"].findChildren(QWidget)
            if w.objectName() == "formSection" and w.isVisible()]
    chk("处理卡 2 条分割线（堆栈参数 / 器材匹配 / 校准 三段）",
        len(secs) == 2, "n=%d" % len(secs))
    chk("分割线行高 == FORM_SECTION_H(%d)，与普通行同节距"
        % pl.FORM_SECTION_H,
        all(s.height() == pl.FORM_SECTION_H for s in secs))
    # v3.0.57：校准段默认折叠——**隐藏件拿不到几何**（x/y 恒为 0），量段内
    # 字段归属前先展开（折叠行为本身由 _selftest_3057_newproj.py 守）。
    d.calib_fold.set_collapsed(False)
    app.processEvents()
    # 段内字段归属：靠 y 坐标判断「在哪条分割线之下」
    ys = sorted(s.mapTo(cards["处理"], s.rect().topLeft()).y() for s in secs)


    def _sec_of(key):
        w = d._w.get(key)
        if w is None:
            return -1
        y = w.mapTo(cards["处理"], w.rect().topLeft()).y()
        return sum(1 for sy in ys if y > sy)

    chk("「筛选参数」在段 1（堆栈参数）", _sec_of("screen") == 0,
        str(_sec_of("screen")))
    chk("「增益」在段 2（器材匹配）", _sec_of("gain") == 1, str(_sec_of("gain")))
    chk("「已用滤镜」在段 2", _sec_of("filters") == 1, str(_sec_of("filters")))
    chk("「校准方式」在段 3（校准）", _sec_of("calib_mode") == 2,
        str(_sec_of("calib_mode")))
    chk("「暗场库」在段 3", _sec_of("dark_lib") == 2, str(_sec_of("dark_lib")))
    chk("「输出目录」在输出卡（不在处理卡内）",
        cards["输出"].isAncestorOf(d._w["out_dir"]))

    # ================= 6. 帧组卡固定说明已删 ================= #
    print("== 6. 帧组卡文字 ==")
    import inspect
    src_sec = inspect.getsource(pl.ProjectDetailView._page_sessions)
    chk("帧组卡固定长说明已删（不再出现「已堆栈成品自动忽略…」整段）",
        "已堆栈成品自动忽略" not in src_sec
        and "处理卡按目录级继承" not in src_sec)
    chk("帧组卡保留动态继承摘要", "inherit_hint" in
        inspect.getsource(pl.ProjectDetailView._page_sessions_card))
    hints = [lb for lb in cards["帧组"].findChildren(pl.CaptionLabel)]
    chk("帧组卡只剩动态摘要一类小字（不超 2 条）", len(hints) <= 2,
        str([h.text()[:16] for h in hints]))

    # ================= 7. 已下线字段的数据兼容 ================= #
    print("== 7. 数据兼容 ==")
    keep = pm.default_project("兼容")
    keep["target"] = {"name": "M31", "type": "星系", "constellation": "仙女座",
                      "ra": "00h42m44s", "dec": "+41°16′09″", "note": "备注"}
    keep["tags"] = ["窄带", "SHO"]
    keep["gear"].update({"camera_model": "ASI2600MM Pro", "pixel_size": 3.76,
                         "aperture": 100, "focal": 550, "mount": "EQ6R",
                         "offset": 50, "guiding": "OAG"})
    d.load_project(keep)
    d._w["gain"].setValue(456)
    d.collect_to_project()
    chk("target.* 不被覆盖", d.proj["target"]["name"] == "M31"
        and d.proj["target"]["ra"] == "00h42m44s")
    chk("tags 不被覆盖", d.proj["tags"] == ["窄带", "SHO"])
    chk("gear 已下线字段不被覆盖",
        d.proj["gear"]["camera_model"] == "ASI2600MM Pro"
        and d.proj["gear"]["pixel_size"] == 3.76
        and d.proj["gear"]["mount"] == "EQ6R")
    chk("gear 在编字段正常写回", d.proj["gear"]["gain"] == 456)
    chk("name 不被覆盖（头部只读）", d.proj["name"] == "兼容")

    print()
    print("3030 overview: %d/%d" % (_ok, _all))
    return 0 if _ok == _all else 1


if __name__ == "__main__":
    sys.exit(main())
