# -*- coding: utf-8 -*-
"""_selftest_3031_fixes.py —— v3.0.31 四项修复护栏（离屏 Qt）。

覆盖：
  1. 新建项目：点「创建」后打开的是**刚建的那个**项目（旧版按列表末位取，默认
     降序排列时末位是最旧的项目，会打开别人的项目）；
  2. 删除项目：删除后光标停在原位置的相邻项，不再跳回第一个；
  3. 返回项目库：只触发一次 refresh（旧版 _on_detail_back 与 _leave_detail 叠加，
     同一次返回连刷两遍，是卡顿的直接来源）；保存后返回同样只刷一次；
  4. 开关对齐：页内所有开关的右缘只落在 359 / 718 两条列线上（与输入框右缘重合）；
  5. 封面缓存：同一项目重复取封面只读一次盘，modified 变化后缓存自动失效。

离屏运行：QT_QPA_PLATFORM=offscreen。
"""
import atexit
import os
import shutil
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
# 隔离配置目录：本测试会走 lib._save() 落盘，绝不能碰真实 projects.json
_TMP = tempfile.mkdtemp(prefix="ast3031_")
os.environ["ASTRO_FILTER_CONFIG_DIR"] = _TMP
atexit.register(lambda: shutil.rmtree(_TMP, ignore_errors=True))

from PySide6.QtWidgets import (QApplication, QAbstractSpinBox,  # noqa: E402
                               QComboBox, QLineEdit, QWidget)
from qfluentwidgets import SwitchButton  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import project_lib_qt as pl    # noqa: E402
import project_model as pm     # noqa: E402

_ok = 0
_all = 0
_SRC = os.path.dirname(os.path.abspath(__file__))


def chk(name, cond, detail=""):
    global _ok, _all
    _all += 1
    if cond:
        _ok += 1
        print("  ok %2d  %s" % (_all, name))
    else:
        print("  FAIL   %s   %s" % (name, detail))


class _StubDlg:
    """桩掉新建悬浮卡片：直接交回一份合法的三要素。"""

    def __init__(self, *a, **k):
        self.data = {"name": "护栏新建项目", "telescope": "护栏设备",
                     "raw_dir": _SRC}

    def exec(self):
        return 1                      # QDialog.Accepted


class _StubBtn:
    def setText(self, _t):
        pass


class _StubBox:
    """桩掉删除确认框：一律点「删除」。"""

    def __init__(self, *a, **k):
        self.yesButton = _StubBtn()
        self.cancelButton = _StubBtn()

    def exec(self):
        return 1


def main():
    app = QApplication.instance() or QApplication([])

    # ================= 1. 新建项目 ================= #
    print("== 1. 新建项目：打开的是刚建的那个 ==")
    pl.NewProjectDialog = _StubDlg
    lib = pl.ProjectLibraryPage(None)
    lib.resize(1522, 800)
    # 先塞两个老项目，制造「末位是最旧的」这一场景
    for nm, mt in (("老项目甲", "2026-01-01 09:00"), ("老项目乙", "2026-02-01 09:00")):
        p = pm.default_project(nm)
        p["created"] = p["modified"] = mt
        lib.projects.append(p)
    lib._save()
    lib.refresh()
    lib.new_project()
    cur = lib.flow.current_project()
    chk("新建后当前项目 == 刚建的项目",
        cur is not None and cur.get("name") == "护栏新建项目",
        "当前 = %r" % (cur.get("name") if cur else None))
    gear = (cur or {}).get("gear") or {}
    chk("三要素·拍摄设备名称已写入", gear.get("telescope") == "护栏设备",
        "实测 %r" % gear.get("telescope"))
    chk("三要素·素材存放位置已写入", (cur or {}).get("raw_dir") == _SRC,
        "实测 %r" % (cur or {}).get("raw_dir"))
    chk("详情页载入的也是同一项目",
        lib.detail.proj is cur
        or (lib.detail.proj or {}).get("id") == (cur or {}).get("id"))

    # ================= 2. 删除后停在原地 ================= #
    print("== 2. 删除项目：光标停在原地 ==")
    pl.MessageBox = _StubBox
    lib.projects = []
    for nm, mt in (("项目A", "2026-10-01 10:00"),
                   ("项目B", "2026-10-01 10:01"),
                   ("项目C", "2026-10-01 10:02")):
        p = pm.default_project(nm)
        p["created"] = p["modified"] = mt
        lib.projects.append(p)
    lib._save()
    lib.refresh()
    names = [p.get("name") for p in lib.flow.projects()]
    chk("默认排序为降序 [C, B, A]", names == ["项目C", "项目B", "项目A"],
        "实测 %r" % names)
    lib.flow.set_current_index(1, animate=False)
    victim = lib.flow.current_project()
    chk("选中的是「项目B」", (victim or {}).get("name") == "项目B")
    lib.delete_project()
    after = lib.flow.current_project()
    chk("删除后停在原位置（项目A），而非跳回第一个（项目C）",
        after is not None and after.get("name") == "项目A",
        "实测 %r" % (after.get("name") if after else None))

    # ================= 3. 返回只刷一次 ================= #
    print("== 3. 返回项目库：只刷新一次 ==")
    cnt = {"n": 0}
    _orig_refresh = lib.refresh

    def _counting(*a, **k):
        cnt["n"] += 1
        return _orig_refresh(*a, **k)

    lib.refresh = _counting
    lib._enter_detail()
    chk("已进入详情页", lib.in_detail())
    lib._on_detail_back()
    chk("无改动返回：refresh 恰好 1 次", cnt["n"] == 1, "实测 %d 次" % cnt["n"])

    cnt["n"] = 0
    lib._enter_detail()
    lib._on_detail_saved()
    lib._on_detail_back()
    chk("保存后返回：refresh 恰好 1 次（不再 2 次）",
        cnt["n"] == 1, "实测 %d 次" % cnt["n"])
    del lib.refresh

    # ================= 4. 开关右缘对齐 ================= #
    print("== 4. 开关右缘与控件列右缘重合 ==")
    page = pl.ProjectDetailView(None)
    proj = pm.default_project("几何")
    page.load_project(proj)
    page.resize(1522, 900)
    page.show()
    for _ in range(4):
        app.processEvents()
    sws = page.findChildren(SwitchButton)
    rights = sorted({sw.x() + sw.width() for sw in sws})
    # 参照物：同一张卡里「直接铺在栅格上」的输入类控件（parentWidget 就是卡）的右缘。
    # 用相对比较而不是写死像素——窗口尺寸一变，绝对值就不成立。
    refs = set()
    for card in {sw.parentWidget() for sw in sws if sw.parentWidget() is not None}:
        for c in card.findChildren(QWidget):
            if (c.parentWidget() is card
                    and isinstance(c, (QLineEdit, QComboBox, QAbstractSpinBox))):
                refs.add(c.x() + c.width())
    chk("页内开关数量 >= 6（输出 4 + 处理 2）", len(sws) >= 6, "实测 %d" % len(sws))
    chk("开关右缘 == 同卡输入控件右缘（不再缩在列左、右侧空一截）",
        len(rights) >= 2 and set(rights) <= refs,
        "开关 %r · 输入控件 %r" % (rights, sorted(refs)))

    # ================= 5. 封面缓存 ================= #
    print("== 5. 封面缓存：同项目只读一次盘 ==")
    pl._COVER_CACHE.clear()
    calls = {"n": 0}
    _orig_auto = pm.auto_cover

    def _counting_auto(p):
        calls["n"] += 1
        return _orig_auto(p)

    pm.auto_cover = _counting_auto
    p = pm.default_project("缓存")
    pl.cover_pixmap(p)
    first = calls["n"]
    pl.cover_pixmap(p)
    chk("第二次取封面直接命中缓存",
        first == 1 and calls["n"] == 1,
        "首次 %d 次 · 累计 %d 次" % (first, calls["n"]))
    p2 = dict(p)
    p2["modified"] = "2099-01-01 00:00"
    pl.cover_pixmap(p2)
    chk("modified 变化后缓存失效并重新读盘", calls["n"] == 2,
        "实测 %d 次" % calls["n"])
    pm.auto_cover = _orig_auto

    print()
    print("3031 fixes: %d/%d" % (_ok, _all))
    return 0 if _ok == _all else 1


if __name__ == "__main__":
    sys.exit(main())
