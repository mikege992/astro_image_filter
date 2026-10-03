# -*- coding: utf-8 -*-
"""_selftest_3052_focus.py —— v3.0.52 库页「焦点恢复 + 平铺选中删除」护栏（离屏 Qt）。

守两条用户报的 bug：
  1. 进项目详情再返回，焦点跑掉（不是刚进去的项目）
     —— 根因：返回按**索引**恢复，而默认排序 modified 降序，详情页里保存后
        项目排到最前，索引指向的已不是原来那个。修法：按项目 id 定位。
  2. 平铺模式下点「删除」删的不是选中的项目
     —— 根因：平铺选中从不同步给封面流，delete_project 却读 flow.current_project()。
        修法：新增统一出口 _selected_index/_selected_project，双向同步。

覆盖：
  §1 统一出口存在、且四处操作入口已改用它（源码级）；
  §2 平铺选中 → 封面流同步（双向）；
  §3 平铺模式下删除命中的是选中项，删后焦点落在原序号；
  §4 _build_tiles 重建后恢复选中行；
  §5 返回库页按 id 恢复焦点（含「保存后项目排到最前」这一真实错位场景）；
  §6 反向断言：操作入口不再直接读 flow.current_project()。
"""
import atexit
import inspect
import os
import shutil
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_TMP = tempfile.mkdtemp(prefix="ast3052_")          # 配置隔离，绝不碰真实 projects.json
os.environ["ASTRO_FILTER_CONFIG_DIR"] = _TMP
atexit.register(lambda: shutil.rmtree(_TMP, ignore_errors=True))

from PySide6.QtWidgets import QApplication           # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import project_lib_qt as pl                          # noqa: E402
import project_model as pm                           # noqa: E402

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


class _Stub:
    def setText(self, *a, **k):
        pass


class _StubBox:
    """delete_project 的确认框桩：RESULT=1 表示「删除」。"""
    RESULT = 1

    def __init__(self, *a, **k):
        self.yesButton = _Stub()
        self.cancelButton = _Stub()

    def exec(self):
        return _StubBox.RESULT


def _mk(name, modified, pid):
    p = pm.default_project(name)
    p["id"] = pid
    p["name"] = name
    p["modified"] = modified
    return p


def main():
    app = QApplication.instance() or QApplication([])
    L = pl.ProjectLibraryPage
    src = lambda m: inspect.getsource(getattr(L, m))

    print("== 1. 统一「当前选中」出口 ==")
    chk("_selected_index 存在", hasattr(L, "_selected_index"))
    chk("_selected_project 存在", hasattr(L, "_selected_project"))
    chk("_on_tile_current_changed 存在", hasattr(L, "_on_tile_current_changed"))
    for m in ("delete_project", "duplicate_project",
              "open_in_filter_page", "open_in_stack_page", "_update_info"):
        chk("%s 改走 _selected_project" % m, "_selected_project()" in src(m))
    chk("refresh 支持 focus_pid", "focus_pid" in src("refresh"))
    chk("_build_tiles 支持 focus_index", "focus_index" in src("_build_tiles"))
    chk("_leave_detail 按 _detail_pid 恢复", "_detail_pid" in src("_leave_detail"))
    chk("open_detail 记录 _detail_pid", "_detail_pid = proj.get(\"id\")" in src("open_detail"))

    print("== 2. 平铺选中 ↔ 封面流同步 ==")
    lib = pl.ProjectLibraryPage(None)
    lib.resize(1600, 940)
    pm.save_library([
        _mk("C项目", "2026-01-03 00:00", "pC"),
        _mk("B项目", "2026-01-02 00:00", "pB"),
        _mk("A项目", "2026-01-01 00:00", "pA"),
    ])
    lib.refresh()
    # 默认排序 modified 降序 → [C, B, A]
    chk("排序为 modified 降序", [p["name"] for p in lib.flow.projects()] == ["C项目", "B项目", "A项目"],
        str([p["name"] for p in lib.flow.projects()]))

    lib._set_view("tiles")
    chk("平铺视图已建满", lib.tiles.count() == 3, str(lib.tiles.count()))
    chk("切平铺后默认选中第 0 行", lib.tiles.currentRow() == 0)

    lib.tiles.setCurrentRow(1)
    chk("平铺选中行 = 1", lib.tiles.currentRow() == 1)
    chk("选中同步到封面流（flow index=1）", lib.flow.current_index() == 1,
        str(lib.flow.current_index()))
    chk("_selected_project 取到 B项目",
        (lib._selected_project() or {}).get("name") == "B项目")
    chk("信息条跟着选中项刷新", "B项目" in lib.info_lb.text(), lib.info_lb.text()[:60])

    lib._set_view("flow")
    chk("切回封面流仍停在索引 1", lib.flow.current_index() == 1)
    lib._set_view("tiles")
    chk("再切回平铺选中行仍是 1（双向同步）", lib.tiles.currentRow() == 1,
        str(lib.tiles.currentRow()))

    print("== 3. 平铺模式下删除的是选中项 ==")
    real_box = pl.MessageBox
    pl.MessageBox = _StubBox
    try:
        lib.tiles.setCurrentRow(1)               # 选中 B项目
        lib.delete_project()
    finally:
        pl.MessageBox = real_box
    names = [p["name"] for p in lib.projects]
    chk("删掉的确实是 B项目（选中的那个）", "B项目" not in names, str(names))
    chk("其余两项保留", sorted(names) == ["A项目", "C项目"], str(names))
    chk("删后焦点落在原序号 1（即后一个项目 A）",
        (lib._selected_project() or {}).get("name") == "A项目",
        str((lib._selected_project() or {}).get("name")))

    print("== 4. _build_tiles 重建后恢复选中 ==")
    lib._build_tiles(focus_index=2)
    chk("focus_index=2 越界时钳到末行", lib.tiles.currentRow() == lib.tiles.count() - 1,
        "%s / count=%d" % (lib.tiles.currentRow(), lib.tiles.count()))
    lib._build_tiles(focus_index=0)
    chk("focus_index=0 生效", lib.tiles.currentRow() == 0)
    lib._build_tiles()
    chk("不传 focus_index 时沿用当前索引", lib.tiles.currentRow() == lib.flow.current_index())

    print("== 5. 返回库页按 id 恢复焦点（保存后排序变化的真实场景）==")
    lib2 = pl.ProjectLibraryPage(None)
    lib2.resize(1600, 940)
    pm.save_library([
        _mk("C项目", "2026-01-03 00:00", "pC"),
        _mk("B项目", "2026-01-02 00:00", "pB"),
        _mk("A项目", "2026-01-01 00:00", "pA"),
    ])
    lib2.refresh()
    lib2.open_detail(2)                          # 进「A项目」（索引 2）
    chk("open_detail 记下 _detail_pid", lib2._detail_pid == "pA", lib2._detail_pid)
    lib2._enter_detail()

    # 模拟详情页保存：A 的 modified 变最新 → 排序后它排到最前（索引变了）
    for p in lib2.projects:
        if p.get("id") == "pA":
            p["modified"] = "2026-09-09 00:00"
    lib2._save()
    lib2._leave_detail()
    order = [p["name"] for p in lib2.flow.projects()]
    chk("保存后 A项目 排到最前（排序确实变了）", order[0] == "A项目", str(order))
    chk("返回后焦点仍停在刚进去的 A项目（按 id 恢复）",
        (lib2.flow.current_project() or {}).get("name") == "A项目",
        str((lib2.flow.current_project() or {}).get("name")))
    lib2._set_view("tiles")
    chk("平铺视图选中行同步为 0", lib2.tiles.currentRow() == 0, str(lib2.tiles.currentRow()))

    print("== 6. 反向断言：入口不再直接读 flow.current_project ==")
    for m in ("delete_project", "duplicate_project",
              "open_in_filter_page", "open_in_stack_page"):
        chk("%s 不再直接读 flow.current_project" % m,
            "self.flow.current_project()" not in src(m), src(m).split("\n")[0])

    print("3052 focus: %d/%d" % (_ok, _all))
    return 0 if _ok == _all else 1


if __name__ == "__main__":
    sys.exit(main())
