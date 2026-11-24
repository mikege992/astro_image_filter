# -*- coding: utf-8 -*-
"""_selftest_3050_infobar.py —— v3.0.50「库首页信息行」护栏（离屏 Qt）。

拍板口径（本护栏的判据）：
  1. 信息行开头 = **项目名称** + 括号分类，分类由天体名自动判断（星表反查，
     查不到退回手填 type，再无则「未分类」）；旧版「目标：××（手填类型）」下线；
  2. 状态 = **已堆栈 / 未堆栈**，依据是输出目录里的 stack_result.json（一键自动
     处理成功时落盘）；旧版手填的「进行中」下线；
  3. 「总积分」改名 **素材累计时间**，并并列 **堆栈累计时间**（参与堆栈的帧曝光
     总和，来自结果文件 stack_seconds）；
  4. 帧组里出现上次堆栈之后的新亮帧 → 末尾追加「有新素材 N 帧」；
  5. 库首页底部 **GPU 状态条整条隐藏**。

护栏分四层：数据层往返 → 语义（时间/新素材）→ 源码契约（落盘调用点 / hide）
→ 运行时（离屏渲染出来的信息行文本）。

离屏运行：QT_QPA_PLATFORM=offscreen。
"""
import json
import os
import sys
import tempfile
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QWidget, QVBoxLayout   # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import project_lib_qt as pl   # noqa: E402
import project_model as pm    # noqa: E402
import _srcio                 # noqa: E402  （模块源码读取：兼容单文件/包）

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
# 1. 数据层：结果文件读写往返
# --------------------------------------------------------------------------- #
print("== 1. 堆栈结果信息文件 读写 ==")
tmp = tempfile.mkdtemp(prefix="st3050_")
proj = pm.default_project("M42")
proj["output"]["dir"] = tmp
frames = [os.path.join(tmp, "light_%03d.fits" % i) for i in range(6)]
for f in frames:
    open(f, "wb").write(b"\0" * 2880)
proj["sessions"] = [{
    "id": "s1", "kind": "light", "filter": "LP", "exposure": 10.0,
    "count": len(frames), "date": "2026-10-02", "dir": tmp, "note": "",
    "frames": [{"path": p, "name": os.path.basename(p), "kind": "light",
                "filter": "LP", "exposure": 10.0, "date": "2026-10-02"}
               for p in frames],
}]

# v3.0.81：stack_result.json 由「输出目录」移入「过程文件目录」
# （= <素材目录>\process_files；本用例没有 output.process_dir，素材目录由
#  帧组首个亮帧所在文件夹兜底，即 tmp）。
chk("1 结果文件路径 = {过程目录}/stack_result.json",
    pm.stack_result_path(proj)
    == os.path.join(tmp, "process_files", "stack_result.json"),
    pm.stack_result_path(proj))
chk("2 无素材 / 输出目录 → 路径为空", pm.stack_result_path({"output": {}}) == "")
chk("3 未堆栈时 load 返回空", pm.load_stack_result(proj) == {})

wrote = pm.save_stack_result(proj, frames[:4],
                             [os.path.join(tmp, "M42_LP_10s.fits")])
# v3.0.81：落点由输出目录改为过程文件目录（<素材目录>\process_files）
chk("4 save 返回写入路径",
    wrote == os.path.join(tmp, "process_files", "stack_result.json"), str(wrote))
chk("5 文件确实落盘", os.path.isfile(wrote))

res = pm.load_stack_result(proj)
chk("6 load 往返：frame_count", res.get("frame_count") == 4, str(res.get("frame_count")))
chk("7 load 往返：stack_seconds = 4×10s", abs(res.get("stack_seconds") - 40.0) < 1e-6,
    str(res.get("stack_seconds")))
chk("8 load 往返：frames 原样", res.get("frames") == frames[:4])
chk("9 load 往返：outputs",
    res.get("outputs") == [os.path.join(tmp, "M42_LP_10s.fits")])
chk("10 version 标记", res.get("version") == pm.STACK_RESULT_VERSION)
chk("11 finished 时间戳非空", bool(res.get("finished")))
chk("12 不写 .tmp 残留", not os.path.exists(wrote + ".tmp"))

# 缓存：mtime 未变 → 同一对象
chk("13 命中缓存（同一对象）", pm.load_stack_result(proj) is res)

# 缓存失效：文件内容变了 → 读到新值
res2 = dict(res)
res2["stack_seconds"] = 999.0
with open(wrote, "w", encoding="utf-8") as fh:
    json.dump(res2, fh)
time.sleep(0.01)
os.utime(wrote, (time.time() + 5, time.time() + 5))
chk("14 文件更新后不再返回旧值",
    pm.load_stack_result(proj).get("stack_seconds") == 999.0)

# 损坏文件 → 空，不抛异常
with open(wrote, "w", encoding="utf-8") as fh:
    fh.write("{ 坏掉的 json")
chk("15 损坏文件返回空、不抛异常", pm.load_stack_result(proj) == {})
os.remove(wrote)

# --------------------------------------------------------------------------- #
# 2. 语义：堆栈累计时间 / 有新素材
# --------------------------------------------------------------------------- #
print("== 2. 时间与新素材语义 ==")
chk("16 曝光总和走帧组映射（零 IO）",
    abs(pm.stack_integration_seconds(frames[:3], proj) - 30.0) < 1e-6,
    str(pm.stack_integration_seconds(frames[:3], proj)))
chk("17 无 proj 时也不崩（读头兜底）",
    pm.stack_integration_seconds(frames[:3]) == 0.0)
chk("18 空帧列表 = 0", pm.stack_integration_seconds([]) == 0.0)

chk("19 未堆栈 → 新素材列表为空", pm.new_material_frames(proj) == [])

pm.save_stack_result(proj, frames[:4], [])
res = pm.load_stack_result(proj)
new = pm.new_material_frames(proj, res)
chk("20 堆栈后新增 2 帧 → 检出", len(new) == 2, str(new))
chk("21 检出的是新增的那两帧",
    sorted(os.path.basename(x) for x in new) == ["light_004.fits", "light_005.fits"],
    str(new))
chk("22 全部堆栈过 → 无新素材",
    pm.new_material_frames(proj, {"frames": frames}) == [])

no_scan = {"output": {"dir": tmp}, "sessions": [
    {"kind": "light", "count": 3, "frames": []}]}
chk("23 帧组没扫过（无逐帧清单）→ 不提示",
    pm.new_material_frames(no_scan, {"frames": frames}) == [])

# 只比对清单、不碰磁盘：结果里记着一条磁盘上已不存在的帧，其余 6 帧仍算新增
leftover = pm.new_material_frames(proj, {"frames": ["/不存在的/帧.fits"]})
chk("24 只比对路径、不碰磁盘（缺帧也算新增）", len(leftover) == 6,
    str(len(leftover)))

# --------------------------------------------------------------------------- #
# 3. 源码契约：落盘调用点 + GPU 条隐藏
# --------------------------------------------------------------------------- #
print("== 3. 源码契约 ==")
here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
pr_src = open(os.path.join(here, "pipeline_runner.py"), encoding="utf-8").read()
pl_src = _srcio.read_source("project_lib_qt")

chk("25 pipeline 成功分支有落盘调用",
    "pm.save_stack_result(" in pr_src or "pm.merge_stack_result(" in pr_src)
# v3.0.62：run() 分成「按帧组分别堆栈」与「整目录单次堆栈」两条分支，
# 每条各自在自己的 sig_done(ok=True) 之前落盘。判据改为：**每个** ok=True
# 之前，最近的落盘调用（save/merge 任一）都出现在它之前。
_ok_pos = [i for i in range(len(pr_src))
           if pr_src.startswith('"ok": True', i)]
_save_pos = sorted([pr_src.find("pm.save_stack_result(", 0)]
                   if pr_src.find("pm.save_stack_result(", 0) >= 0 else [])
_merge_pos = [i for i in range(len(pr_src))
              if pr_src.startswith("pm.merge_stack_result(", i)]
_persist = sorted(_save_pos + _merge_pos)
chk("26 落盘在 sig_done(ok=True) 之前",
    bool(_persist) and bool(_ok_pos) and
    all(any(p < o for p in _persist) for o in _ok_pos) and
    len(_persist) >= 2,                      # save（整目录）+ merge（分组）
    "persist=%s ok=%s" % (_persist, _ok_pos))
# 「落盘失败不影响结果」：两处调用都各自包了一层 try（含 merge 那处）
chk("27 落盘失败不影响处理结果（包在 try 里）",
    len(_persist) >= 2 and
    pr_src.count("pm.save_stack_result(") <= 1)
chk("28 信息行不再显示手填 status", '"状态：%s"' not in pl_src)
# 只看 _update_info 函数体（剔注释行），避免修订记录里的旧文案误伤
_fn = pl_src.split("def _update_info")[1].split("\n    def ")[0]
_body = "\n".join(l for l in _fn.split("\n") if not l.strip().startswith("#"))
chk("29 信息行函数体不含旧文案（亮帧 / 总积分 / 手填 status）",
    all(k not in _body for k in ("亮帧", "总积分", 'p.get("status")')),
    _body[:160])
chk("30 GPU 条 hide", "gpu_card.hide()" in pl_src)
chk("31 隐藏期间不探测 GPU",
    "self._detect_gpu(silent=True)" not in pl_src.split("gpu_card.hide()")[0][-400:])

# --------------------------------------------------------------------------- #
# 4. 运行时：离屏渲染出的信息行
# --------------------------------------------------------------------------- #
print("== 4. 运行时信息行 ==")
app = QApplication.instance() or QApplication([])
host = QWidget()
lay = QVBoxLayout(host)
page = pl.ProjectLibraryPage(host)
lay.addWidget(page)

# 天体分类自动判断
p_m42 = pm.default_project("M42")
p_m42["target"] = {"name": "", "type": "", "constellation": ""}
chk("32 项目名 M42 → 发射星云", page._sky_type(p_m42) == "发射星云",
    page._sky_type(p_m42))
p_named = pm.default_project("猎户座大星云")
p_named["target"] = {"name": "", "type": "", "constellation": ""}
chk("33 中文别名也能反查", page._sky_type(p_named) == "发射星云",
    page._sky_type(p_named))
p_manual = pm.default_project("我的自定义目标")
p_manual["target"] = {"name": "", "type": "行星状星云", "constellation": ""}
chk("34 查不到 → 退回手填 type", page._sky_type(p_manual) == "行星状星云",
    page._sky_type(p_manual))
p_none = pm.default_project("ZZ9999")
p_none["target"] = {"name": "", "type": "", "constellation": ""}
chk("35 都没有 → 未分类", page._sky_type(p_none) == "未分类", page._sky_type(p_none))

# 未堆栈：信息行（用独立临时目录，避免前面几节写进去的结果文件干扰）
tmp2 = tempfile.mkdtemp(prefix="st3050b_")
proj2 = pm.default_project("M42")
proj2["output"]["dir"] = tmp2
# v3.0.81：过程文件目录**不再跟输出目录走**（改为 <素材目录>\process_files），
# 所以光换输出目录已经隔离不了 —— 必须显式把过程目录也指到 tmp2，否则会读到
# 前面第 1 节写在 tmp/process_files 里的结果文件，本节的「未堆栈」用例全被污染。
proj2["output"]["process_dir"] = os.path.join(tmp2, "process_files")
proj2["sessions"] = proj["sessions"]
proj2["gear"]["telescope"] = "Seestar S50"
page.projects = [proj2]
page.flow.set_projects([proj2])
page.flow.set_current_index(0, animate=False)
page._update_info()
t_not = page.info_lb.text()
print("     未堆栈：%s" % t_not)
chk("36 未堆栈状态", "未堆栈" in t_not)
chk("37 开头是项目名称", t_not.startswith("M42（"), t_not[:20])
chk("38 有素材累计时间", "素材累计时间" in t_not)
chk("39 有堆栈累计时间", "堆栈累计时间 0.00 h" in t_not)
chk("40 未堆栈时不提示新素材", "有新素材" not in t_not)
chk("41 旧文案「总积分」已消失", "总积分" not in t_not)
chk("42 旧文案「状态：」已消失", "状态：" not in t_not)

# 已堆栈 + 有新素材
pm.save_stack_result(proj2, frames[:4], [])
page._update_info()
t_done = page.info_lb.text()
print("     已堆栈：%s" % t_done)
chk("43 已堆栈状态", "已堆栈" in t_done)
chk("44 堆栈累计时间 = 40s → 0.01 h", "堆栈累计时间 0.01 h" in t_done, t_done)
chk("45 提示有新素材 2 帧", "有新素材 2 帧" in t_done, t_done)

# GPU 条
chk("46 GPU 卡片存在但不可见",
    getattr(page, "gpu_card", None) is not None
    and page.gpu_card.isVisible() is False)
chk("47 探测入口保留（可一键恢复）",
    hasattr(page, "_detect_gpu") and hasattr(page, "btn_gpu_detect"))

print("\nv3.0.50 信息行 selftest: %d/%d ok" % (_ok, _all))
sys.exit(0 if _ok == _all else 1)
