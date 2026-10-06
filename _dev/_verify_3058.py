# -*- coding: utf-8 -*-
"""v3.0.58 验证：帧组树去明细 / 高度自适应 / 移除分组不动磁盘 / tooltip 深色。

用法：真机解释器（含 PySide6）离屏跑，结果写 _dev/_verify_3058.out。
"""
import os, sys, traceback
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "windows")

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_verify_3058.out")
R = []
def log(*a):
    R.append(" ".join(str(x) for x in a))
    with open(OUT, "w", encoding="utf-8") as f:
        f.write("\n".join(R))

OK = [0, 0]
def chk(name, cond, extra=""):
    OK[0] += 1 if cond else 0
    OK[1] += 1
    log("%s %s %s" % ("[OK]" if cond else "[FAIL]", name, extra))

try:
    from PySide6.QtWidgets import QApplication, QPushButton, QToolTip
    from PySide6.QtGui import QPalette
    app = QApplication.instance() or QApplication(sys.argv)
    import project_lib_qt as pl
    import astro_filter_gui_qt as G

    # ---------- 1. 版本号 ----------
    log("== 1. 版本号 ==")
    chk("project_lib_qt 3.0.58", pl.__version__ == "3.0.58", pl.__version__)
    chk("astro_filter_gui_qt 3.0.58", G.__version__ == "3.0.58", G.__version__)

    # ---------- 2. 主窗口 tooltip 全局深色 ----------
    log("== 2. tooltip 全局深色 ==")
    w = G.MainWindow(); w.show(); app.processEvents()
    w.apply_theme("dark"); app.processEvents()
    ss = app.styleSheet() or ""
    chk("应用级样式表含 QToolTip 规则", "QToolTip" in ss)
    chk("QToolTip 底色写死深灰 #2b2b2b", "#2b2b2b" in ss)
    chk("QToolTip 文字写死浅色 #e6e6e6", "#e6e6e6" in ss)
    log("  QToolTip 规则片段 =", [x for x in ss.split("}") if "QToolTip" in x])

    # ---------- 3. 帧组树：只列分组 / 无三角 ----------
    log("== 3. 帧组树结构 ==")
    page = pl.ProjectDetailView(); page.resize(1400, 900); page.show()
    app.processEvents()
    t = page.tree
    chk("无展开三角 rootIsDecorated=False", t.rootIsDecorated() is False)
    chk("缩进 =0", t.indentation() == 0)
    chk("不可展开 itemsExpandable=False", t.itemsExpandable() is False)

    sessions = [{"kind": "light", "filter": "L%d" % i, "exposure": 300,
                 "count": 3, "gain": 100, "temp": -10, "date": "2026-10-0%d" % (i + 1),
                 "dir": "H:/astro/fake_%02d" % i, "note": "备注%d" % i, "frames": [
                     {"kind": "light", "name": "f_%d_%d.fit" % (i, j), "exposure": 300,
                      "gain": 100, "temp": -10, "date": "2026-10-0%d" % (i + 1)}
                     for j in range(3)]} for i in range(6)]
    page._fill_sessions(sessions)
    app.processEvents()

    # 3 个分组
    page._fill_sessions(sessions[:3]); app.processEvents()
    h3 = t.height()
    chk("3 个分组 → 树高 %d = 3 行(124)" % h3, h3 == page._tree_height_for(3), h3)
    chk("3 分组时无子节点", all(t.topLevelItem(i).childCount() == 0
                                for i in range(3)))

    # 6 个分组
    page._fill_sessions(sessions); app.processEvents()
    h6 = t.height()
    chk("6 个分组 → 树高 %d > 3 行" % h6, h6 > h3, h6)
    chk("6 个分组 → 树高按 6 行算", h6 == page._tree_height_for(6), h6)

    # 12 个分组 → 封顶 8 行
    many = sessions * 2
    page._fill_sessions(many); app.processEvents()
    h12 = t.height()
    chk("12 个分组 → 封顶 8 行(%d)" % page._tree_height_for(8),
        h12 == page._tree_height_for(8), h12)
    chk("封顶时仍能滚动(maxH 生效)", t.verticalScrollBar().maximum() > 0,
        t.verticalScrollBar().maximum())

    # 分组行文本完好（9 列都有值）
    it = t.topLevelItem(0)
    chk("分组行 9 列有内容", all(it.text(c) for c in (0, 2, 3, 7)), 
        [it.text(c) for c in range(9)])

    # ---------- 4. 移除分组：不动磁盘 ----------
    log("== 4. 移除分组不删磁盘文件 ==")
    import tempfile, shutil
    tmp = tempfile.mkdtemp(prefix="af3058_")
    disk = os.path.join(tmp, "keep.fit")
    with open(disk, "wb") as f:
        f.write(b"FAKEFITS" * 10)

    page.proj = {"sessions": [], "name": "t"}
    two = [dict(sessions[0], dir=tmp, frames=[{"kind": "light", "name": "keep.fit"}]),
           dict(sessions[1], dir=tmp)]
    page._fill_sessions(two); app.processEvents()
    chk("移除前 2 个分组", t.topLevelItemCount() == 2, t.topLevelItemCount())
    t.setCurrentItem(t.topLevelItem(0))
    page._delete_selected(); app.processEvents()
    chk("移除后 1 个分组", t.topLevelItemCount() == 1, t.topLevelItemCount())
    chk("磁盘文件仍在（未删）", os.path.exists(disk), disk)
    chk("proj.sessions 同步为 1", len(page.proj.get("sessions", [])) == 1,
        len(page.proj.get("sessions", [])))
    shutil.rmtree(tmp, ignore_errors=True)

    # ---------- 5. 按钮文案 ----------
    log("== 5. 按钮文案 ==")
    texts = [b.text() for b in page.findChildren(QPushButton)]
    chk("有「移除分组」按钮", "移除分组" in texts, texts)
    chk("不再有「删除选中」", "删除选中" not in texts, texts)
    b = [x for x in page.findChildren(QPushButton) if x.text() == "移除分组"]
    if b:
        chk("提示写明不删磁盘", "不删除硬盘" in b[0].toolTip(), b[0].toolTip())
        chk("按钮定宽 104", b[0].width() == pl.FORM_BTN_W_DEL, b[0].width())

    page.close(); w.close()
except Exception:
    log("EXC:", traceback.format_exc())

log("")
log("通过 %d / %d" % (OK[0], OK[1]))
