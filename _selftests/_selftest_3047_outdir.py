# -*- coding: utf-8 -*-
"""_selftest_3047_outdir.py —— v3.0.47「输出 / 过程目录 = 原始素材目录」护栏（离屏 Qt）。

用户（v3.0.47）：新建项目之后，项目详情页输出卡里的「输出目录」「过程目录」都用原始
素材目录的位置。**v3.0.81 用户改口径**：「过程文件单独占一个子文件夹，包括项目日志」
——故本护栏判据更新为：
  1. 输出目录 = **素材目录本身**（成品仍留在素材目录，这条不变）；
  2. 过程目录 = **素材目录下的 `process_files` 子目录**（原为素材目录本身；引擎的规矩
     是「填了就直接用该目录、不再套子目录」，填素材目录会让过程文件散在素材目录根）；
  3. **只在新建项目时写入一次**——旧项目不动，界面上手填 / 清空后不再回填；旧项目里
     「恰好等于素材目录」的旧自动值由 `pm.migrate_process_dir()` 打开详情页时修正，
     **手填的其它目录一律不碰**。

因此要守住的不只是「填对了」，还有「别越界」：
  · 新建 → output.dir == raw_dir、output.process_dir == raw_dir\\process_files；
  · 存 / 取不丢（normalize_project 之后仍在同一位置）；
  · 旧项目（两个框留空）载入详情页**不会**被自动填上——旧语义「留空＝引擎按
    帧组首个亮帧目录兜底」必须保留；
  · 用户手动清空后保存，写回的就是空，不被偷偷补回来。

离屏运行：QT_QPA_PLATFORM=offscreen。
"""
import copy
import os
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QDialog   # noqa: E402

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
# new_project() 的假宿主：只提供该方法真正用到的属性，避免构造整个库页
# --------------------------------------------------------------------------- #
class _FakeFlow(object):
    def __init__(self, projects):
        self._p = projects

    def projects(self):
        return self._p

    def set_current_index(self, k, animate=True):
        self.k = k


class _FakeLib(object):
    """new_project() 用到的属性：projects / flow / _save / refresh / open_detail。

    search_edit 故意不给——那段代码整体包在 try 里，属性缺失会被吞掉（真实
    ProjectLibraryPage 上它必然存在，这里只是免掉构造成本）。
    """

    def __init__(self):
        self.projects = []
        self.flow = _FakeFlow(self.projects)
        self.saved = False
        self.refreshed = False
        self.opened = None

    def window(self):
        return None

    def _save(self):
        self.saved = True

    def refresh(self, keep_index=False):
        self.refreshed = True

    def open_detail(self, index, auto_scan=False):
        self.opened = (index, auto_scan)


def _fake_dlg(data):
    """顶掉 NewProjectDialog：不弹框，直接把 data 交出去。"""

    class _Dlg(object):
        def __init__(self, parent):
            pass

        def exec(self):
            return QDialog.Accepted

    _Dlg.data = data
    return _Dlg


def main():
    app = QApplication.instance() or QApplication([])   # noqa: F841
    tmp = tempfile.mkdtemp(prefix="aif_st3047_")
    raw = os.path.join(tmp, "M42素材")          # 中文目录：顺带验路径不乱码
    os.makedirs(raw, exist_ok=True)

    # ================= 1. 端到端：新建项目 → 两个目录 = 素材目录 ============ #
    print("== 1. new_project() 端到端 ==")
    real_dlg = pl.NewProjectDialog
    try:
        pl.library.NewProjectDialog = _fake_dlg(
            {"name": "M42", "telescope": "ASI2600MM Pro", "raw_dir": raw})
        lib = _FakeLib()
        pl.ProjectLibraryPage.new_project(lib)
        chk("新建后项目库里有一个项目", len(lib.projects) == 1, str(len(lib.projects)))
        p = lib.projects[0] if lib.projects else {}
        o = p.get("output") or {}
        chk("输出目录 = 素材目录", o.get("dir") == raw, repr(o.get("dir")))
        # v3.0.81：过程目录改填素材目录下的 process_files 子目录
        chk("过程目录 = 素材目录\\process_files",
            o.get("process_dir") == os.path.join(raw, "process_files"),
            repr(o.get("process_dir")))
        chk("素材目录本身也写对了", p.get("raw_dir") == raw, repr(p.get("raw_dir")))
        chk("设备名不受影响", (p.get("gear") or {}).get("telescope")
            == "ASI2600MM Pro")
        chk("新建后落盘 + 进详情页", lib.saved and lib.opened is not None)
        chk("其余输出开关保持默认", bool(o.get("save_fits"))
            and bool(o.get("save_png")) and bool(o.get("save_report")))

        # 素材目录为空（对话框已校验 isdir，理论上到不了）：不写、不留垃圾值
        pl.library.NewProjectDialog = _fake_dlg({"name": "空", "telescope": "",
                                         "raw_dir": ""})
        lib2 = _FakeLib()
        pl.ProjectLibraryPage.new_project(lib2)
        o2 = (lib2.projects[0].get("output") or {}) if lib2.projects else {}
        chk("素材目录为空时不写输出目录", o2.get("dir") == "" and
            o2.get("process_dir") == "", repr(o2))
    finally:
        pl.library.NewProjectDialog = real_dlg

    # ================= 2. 数据层：存 / 取不丢 ============================== #
    print("== 2. normalize_project 保留两个目录 ==")
    keep = pm.normalize_project({"name": "M42",
                                 "output": {"dir": raw, "process_dir": raw}})
    chk("normalize 后输出目录仍在", (keep.get("output") or {}).get("dir") == raw)
    chk("normalize 后过程目录仍在",
        (keep.get("output") or {}).get("process_dir") == raw)
    # v3.0.48 起版本断言改「不低于」式：后续 bump 不再让本套护栏假报
    _v47 = tuple(int(x) for x in pl.__version__.split(".")[:3])
    chk("版本号 ≥ 3.0.47（本特性随 3.0.47 入库）", _v47 >= (3, 0, 47), pl.__version__)

    # ================= 3. 详情页：新建的项目两个框有值 ====================== #
    print("== 3. 详情页回填（新建项目）==")
    p3 = pm.default_project("M42")
    p3["raw_dir"] = raw
    p3["output"]["dir"] = raw
    p3["output"]["process_dir"] = os.path.join(raw, "process_files")   # v3.0.81 新口径
    dv = pl.ProjectDetailView(None)
    dv.load_project(p3)
    chk("输出目录框显示素材目录", dv._w["out_dir"].text() == raw,
        repr(dv._w["out_dir"].text()))
    chk("过程目录框显示 <素材目录>\\process_files",
        dv._w["process_dir"].text() == os.path.join(raw, "process_files"),
        repr(dv._w["process_dir"].text()))

    # ================= 4. 不越界：旧项目 / 手动清空都不回填 ================ #
    print("== 4. 旧项目留空 & 手动清空都不回填 ==")
    old = pm.default_project("旧项目")
    old["raw_dir"] = raw                      # 素材目录有值，但两个框留空
    dv2 = pl.ProjectDetailView(None)
    dv2.load_project(old)
    chk("旧项目输出目录仍留空", dv2._w["out_dir"].text() == "",
        repr(dv2._w["out_dir"].text()))
    chk("旧项目过程目录仍留空", dv2._w["process_dir"].text() == "",
        repr(dv2._w["process_dir"].text()))
    chk("旧项目素材目录照常回填", dv2.raw_dir_edit.text() == raw)

    # 用户在详情页把两个框清空 → 保存写回的就是空
    dv._w["out_dir"].setText("")
    dv._w["process_dir"].setText("")
    tgt = copy.deepcopy(dv.proj)
    dv.collect_to_project(tgt)
    chk("清空后写回为空（不被补回来）",
        (tgt.get("output") or {}).get("dir") == ""
        and (tgt.get("output") or {}).get("process_dir") == "",
        repr(tgt.get("output")))
    # 手填成别的目录也照写
    dv._w["out_dir"].setText(os.path.join(tmp, "别处"))
    tgt2 = copy.deepcopy(dv.proj)
    dv.collect_to_project(tgt2)
    chk("手填覆盖照常生效",
        (tgt2.get("output") or {}).get("dir") == os.path.join(tmp, "别处"))

    # ================= 5. v3.0.81 旧值修正（migrate_process_dir） ========== #
    print("== 5. v3.0.81 旧项目「过程目录 = 素材目录」修正 ==")
    old3 = pm.default_project("旧口径项目")
    old3["raw_dir"] = raw
    old3["output"]["dir"] = raw
    old3["output"]["process_dir"] = raw          # v3.0.47 的旧自动值
    ch, _was, _now = pm.migrate_process_dir(old3)
    chk("旧自动值（= 素材目录）修正为 <素材目录>\\process_files",
        ch and old3["output"]["process_dir"] == os.path.join(raw, "process_files"),
        repr(old3["output"]["process_dir"]))
    chk("修正幂等（第二次不动）", pm.migrate_process_dir(old3)[0] is False)
    chk("修正后 process_dir_of 返回子目录",
        pm.process_dir_of(old3) == os.path.join(raw, "process_files"))

    hand = pm.default_project("手填项目")
    hand["raw_dir"] = raw
    hand["output"]["process_dir"] = os.path.join(tmp, "我自己的过程目录")
    chk("手填的其它目录不碰", pm.migrate_process_dir(hand)[0] is False)
    chk("process_dir_of 尊重手填值",
        pm.process_dir_of(hand) == os.path.join(tmp, "我自己的过程目录"))
    blank = pm.default_project("留空项目")
    blank["raw_dir"] = raw
    chk("留空不改、process_dir_of 给默认子目录",
        pm.migrate_process_dir(blank)[0] is False
        and pm.process_dir_of(blank) == os.path.join(raw, "process_files"))

    print("\n==== 3047 汇总：%d/%d 通过 ====" % (_ok, _all))
    return 0 if _ok == _all else 1


if __name__ == "__main__":
    try:
        rc = main()
    except Exception:
        import traceback
        traceback.print_exc()
        rc = 1
    sys.stdout.flush()
    os._exit(rc)
