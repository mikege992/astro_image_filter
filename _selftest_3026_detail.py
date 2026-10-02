# -*- coding: utf-8 -*-
"""_selftest_3026_detail.py —— v3.0.26 项目库/详情页版式与离开确认护栏（离屏 Qt）。

覆盖：
  1. 项目库页：「配置详情」按钮已删除、工具条引用保留；
  2. 详情页头部：项目名改只读标题、状态控件已删、保存按钮在底部且在「一键执行」左侧；
  3. 版式（v3.0.30）：帧组整行 → 处理 | 输出 并排；
     卡片水平 Ignored（按比例分宽），不产生横向滚动、纵向基本免滚；
  4. 进详情隐藏库页工具条、返回恢复；
  5. 未保存修改检测：载入即净 / 改动即脏 / 保存回净；
  6. confirm_leave 三态：取消拦住、不保存放行、保存放行且落盘（对话框用桩模拟）。
"""
import atexit
import os
import shutil
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
# 隔离配置目录：本测试会走 lib._save() 落盘，绝不能碰真实 projects.json
_TMP = tempfile.mkdtemp(prefix="ast3026_")
os.environ["ASTRO_FILTER_CONFIG_DIR"] = _TMP
atexit.register(lambda: shutil.rmtree(_TMP, ignore_errors=True))

from PySide6.QtWidgets import QApplication, QScrollArea, QSizePolicy
from qfluentwidgets import CardWidget

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import project_lib_qt as pl
import project_model as pm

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


def _click_dialog(answer):
    """按 answer(save/discard/cancel) 模拟点击 MessageBox 按钮的桩类。"""
    real = pl.MessageBox

    class _Box(real):
        def exec(self):
            if answer == "cancel":
                for i in range(self.buttonLayout.count()):
                    w = self.buttonLayout.itemAt(i).widget()
                    if w is not None and w.text() == "取消":
                        w.click()
                        return 0
            elif answer == "discard":
                self.cancelButton.click()
                return 0
            else:
                self.yesButton.click()
                return 1
            return 0

    return real, _Box


def main():
    app = QApplication.instance() or QApplication([])

    print("== 1. 项目库页：配置详情按钮已删 ==")
    lib = pl.ProjectLibraryPage(None)
    lib.resize(1600, 940)
    chk("无 btn_detail 属性", not hasattr(lib, "btn_detail"))
    chk("工具条引用保留（进详情要隐藏）", hasattr(lib, "bar"))

    print("== 2. 详情页头部与底部按钮 ==")
    d = lib.detail
    chk("项目名改只读标题 head_name", hasattr(d, "head_name"))
    chk("status 控件已删除", "status" not in d._w)
    chk("保存按钮 btnSaveProject 存在", d.b_save.objectName() == "btnSaveProject")
    chk("一键执行 btnRunProject 存在", d.b_run.objectName() == "btnRunProject")
    fl = d.b_save.parent().layout()
    i_save, i_run = fl.indexOf(d.b_save), fl.indexOf(d.b_run)
    chk("保存在一键执行左侧", 0 <= i_save < i_run, "save=%d run=%d" % (i_save, i_run))

    print("== 3. 版式：帧组整行 → 处理 | 输出 并排 ==")
    pm.save_library([pm.default_project("版式")])   # refresh 会重新读盘，先落盘
    lib.show()
    lib.resize(1600, 940)
    lib.refresh()
    app.processEvents()
    lib.open_detail(0)
    app.processEvents()
    sa = d.findChild(QScrollArea)
    inner = sa.widget()
    app.processEvents()
    cards = [c for c in inner.findChildren(CardWidget) if c.parent() is inner]
    rows = {}
    for c in cards:
        rows.setdefault(c.mapTo(inner, c.rect().topLeft()).y(), []).append(c)
    ys = sorted(rows.keys())
    chk("卡片分两行（帧组 / 处理+输出）", len(ys) == 2, str(ys))
    chk("卡片共三张（概览/器材/校准已取消）", len(cards) == 3,
        "n=%d %r" % (len(cards), [c.findChild(pl.StrongBodyLabel).text()
                                  for c in cards if c.findChild(pl.StrongBodyLabel)]))
    if len(ys) == 2:
        r0, r1 = rows[ys[0]], sorted(rows[ys[1]], key=lambda c: c.x())
        chk("首行只有帧组且近乎整行",
            len(r0) == 1 and r0[0].width() >= inner.width() - 20,
            "n=%d" % len(r0))
        chk("次行处理/输出两列（处理在左）",
            len(r1) == 2 and r1[0].x() < r1[1].x(),
            str([c.x() for c in r1]))
    chk("卡片水平策略为 Ignored（按比例不按 sizeHint）",
        all(c.sizePolicy().horizontalPolicy() == QSizePolicy.Ignored for c in cards),
        str([c.sizePolicy().horizontalPolicy() for c in cards]))
    chk("无横向滚动（内容宽 <= 视口 + 2）",
        inner.width() <= sa.viewport().width() + 2,
        "inner=%d vp=%d" % (inner.width(), sa.viewport().width()))
    # v3.0.29：8pt 栅格化后页内留白加大，纵向比 v3.0.26 多约 30px；
    # 阈值放到 96px（= 3 个行节距），仍能拦住「版式失控式变高」。
    chk("纵向基本免滚（内容高 <= 视口 + 96）",
        inner.sizeHint().height() <= sa.viewport().height() + 96,
        "content=%d vp=%d" % (inner.sizeHint().height(), sa.viewport().height()))

    print("== 4. 进出详情页：库页工具条隐藏 / 恢复 ==")
    chk("进详情后栈在详情页", lib.in_detail())
    chk("进详情后工具条隐藏", not lib.bar.isVisible())
    lib.request_leave_detail()
    app.processEvents()
    chk("离开后回到浏览页", not lib.in_detail())
    lib.show()
    app.processEvents()
    chk("离开后工具条恢复", lib.bar.isVisible())

    print("== 5. 未保存修改检测 ==")
    _p = pm.load_library()[0]
    d.load_project(_p)
    chk("载入即净", not d.is_dirty())
    d._w["gain"].setValue(321)
    chk("改字段即脏", d.is_dirty())
    d.save()
    chk("保存后回净", not d.is_dirty())
    d._w["match_temp_tol"].setValue(7.5)
    chk("再改又脏", d.is_dirty())

    print("== 6. confirm_leave 三态（桩模拟对话框点击） ==")
    real = pl.MessageBox
    try:
        d.load_project(lib.projects[0])
        d._w["gain"].setValue(432)           # 制造改动
        _r, Stub = _click_dialog("cancel")
        pl.MessageBox = Stub
        chk("「取消」→ 不放行", d.confirm_leave() is False)
        chk("取消后仍留在详情页语义（proj 未变）",
            int((d.proj.get("gear") or {}).get("gain") or 0) != 432)
        _r, Stub = _click_dialog("discard")
        pl.MessageBox = Stub
        chk("「不保存」→ 放行", d.confirm_leave() is True)
        d.load_project(lib.projects[0])
        d._w["gain"].setValue(432)
        _r, Stub = _click_dialog("save")
        pl.MessageBox = Stub
        res = d.confirm_leave()
        chk("「保存」→ 放行且已落盘为净", res is True and not d.is_dirty())
    finally:
        pl.MessageBox = real

    print("== 7. 主窗口离开钩子接线 ==")
    import inspect
    import astro_filter_gui_qt as G
    s1 = inspect.getsource(G.MainWindow._switch_page)
    chk("切页前先做详情页离开确认", "request_leave_detail" in s1)
    chk("用户取消则中止切换（导航回 library）",
        "setCurrentItem(\"library\")" in s1)
    s2 = inspect.getsource(G.MainWindow.closeEvent)
    chk("关窗前先做详情页离开确认", "request_leave_detail" in s2)
    s3 = inspect.getsource(pl.ProjectLibraryPage.request_leave_detail)
    chk("request_leave_detail 非详情页直接放行", "in_detail" in s3)

    print("3026 detail: %d/%d" % (_ok, _all))
    return 0 if _ok == _all else 1


if __name__ == "__main__":
    sys.exit(main())
