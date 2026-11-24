#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""_selftest_3051_segone.py — v3.0.51「移除指定段号策略 + 段号参数」护栏

背景：用户点名删除「分段策略」里的「指定段号」一项，以及随之失效的「段号」参数。
本自检把这条删除固化成护栏，防止被后续改动悄悄加回来：

  1. 数据层 SEG_TEXTS 只剩三项、不含「指定段号」；
  2. 默认项目模板不再产出 seg_no；
  3. 旧项目里选过「指定段号」的自动回退为「只堆最大段（推荐）」，已存 seg_no 不动；
  4. 执行层不再下发自定义 seg_index（非「不分段」时一律 0）；
  5. 界面层（堆栈页 / 项目详情页）不再有段号控件与 seg_no 读写；
  6. 引擎 astro_stack.py 仍支持段号（冻结未改），只是 GUI 不再让用户指定。

跑法（真机解释器；必须用隔离配置目录，避免污染用户配置）：
  $env:QT_QPA_PLATFORM = "offscreen"
  $env:ASTRO_FILTER_CONFIG_DIR = "$env:TEMP\\aif_selftest_3051"
  & $py _selftest_3051_segone.py
"""
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ASTRO_FILTER_CONFIG_DIR",
                      os.path.join(os.environ.get("TEMP", "/tmp"), "aif_selftest_3051"))

import project_model as pm          # noqa: E402  无 Qt 依赖
import pipeline_runner as plr       # noqa: E402  需要 PySide6（真机解释器有）

FAILS = []
N = [0]


def chk(name, cond, extra=""):
    """断言并记账：cond 为真记 OK，否则记 FAIL 并把线索打出来。"""
    N[0] += 1
    ok = bool(cond)
    print("%s %-58s" % ("OK  " if ok else "FAIL", name)
          + ("" if ok else "  -> %r" % (extra,)))
    if not ok:
        FAILS.append(name)


def src(name):
    """读源码文本（用于「该删的确实删了」这类反向断言）。

    `name` 既可以是单个文件，也可以是**包目录**（巨石模块拆分后的形态）：
    传目录时把包内所有 `.py` 拼接起来，等价于拆分前的那个单文件。
    """
    p = os.path.join(HERE, name)
    if os.path.isdir(p):
        chunks = []
        for fn in sorted(os.listdir(p)):
            if fn.endswith(".py"):
                with open(os.path.join(p, fn), "rb") as f:
                    chunks.append(f.read().decode("utf-8", "replace"))
        return "\n".join(chunks)
    with open(p, "rb") as f:
        return f.read().decode("utf-8", "replace")


print("== 1 数据层：SEG_TEXTS 只剩三项 ==")
chk("1 SEG_TEXTS 不含「指定段号」", "指定段号" not in pm.SEG_TEXTS, pm.SEG_TEXTS)
chk("2 SEG_TEXTS 长度为 3", len(pm.SEG_TEXTS) == 3, pm.SEG_TEXTS)
chk("3 末项是「不分段：全部帧一起叠加」",
    pm.SEG_TEXTS[-1] == "不分段：全部帧一起叠加", pm.SEG_TEXTS[-1])
chk("4 首项仍是「只堆最大段（推荐）」",
    pm.SEG_TEXTS[0] == "只堆最大段（推荐）", pm.SEG_TEXTS[0])

print("== 2 默认模板不再产出 seg_no ==")
d = pm.default_project("默认项目")
chk("5 process 不含 seg_no 键", "seg_no" not in d["process"], sorted(d["process"]))
# v3.0.57：新建默认由「只堆最大段」改为「不分段：全部帧一起叠加」＝末项
chk("6 process.seg 默认等于 SEG_TEXTS[-1]（不分段）",
    d["process"]["seg"] == pm.SEG_TEXTS[-1], d["process"]["seg"])

print("== 3 旧数据兼容：回退 seg、保留 seg_no ==")
old = pm.default_project("旧项目选过指定段号")
old["process"]["seg"] = "指定段号"
old["process"]["seg_no"] = 7
pm.normalize_project(old)
chk("7 v3.1.87 分段下线：旧值「指定段号」也归一到末项（不分段）",
    old["process"]["seg"] == pm.SEG_TEXTS[-1], old["process"]["seg"])
chk("8 旧 seg_no 字段保留不动（不清理用户数据）",
    old["process"].get("seg_no") == 7, old["process"].get("seg_no"))

print("== 4 执行层：不再下发自定义段号 ==")
sp0 = plr.stack_params_for_project(old)
chk("9 v3.1.87 分段下线：不论项目存什么，segment_mode 恒 off",
    sp0.get("segment_mode") == "off", sp0)
chk("10 回退后 seg_index=0（不再读 seg_no=7）", sp0.get("seg_index") == 0, sp0)
p_off = pm.default_project("不分段")
p_off["process"]["seg"] = pm.SEG_TEXTS[-1]
sp_off = plr.stack_params_for_project(p_off)
chk("11 不分段 → segment_mode=off", sp_off.get("segment_mode") == "off", sp_off)
p_all = pm.default_project("逐段")
p_all["process"]["seg"] = pm.SEG_TEXTS[1]
chk("12 v3.1.87 分段下线：is_seg_all 恒 False（逐段分支走不到）",
    plr.is_seg_all(p_all) is False, p_all["process"]["seg"])
chk("13 不分段不被 is_seg_all 误判", plr.is_seg_all(p_off) is False,
    p_off["process"]["seg"])
sp_all = plr.stack_params_for_project(p_all)
chk("14 逐段全部输出 seg_index=0", sp_all.get("seg_index") == 0, sp_all)

print("== 5 界面层：段号控件与 seg_no 读写已删除（源码反向断言）==")
s_stack = src("stack_page_qt")
s_lib = src("project_lib_qt")
s_run = src("pipeline_runner.py")
s_model = src("project_model")
chk("15 堆栈页不再定义 SEG_ONE 常量", 'SEG_ONE = "指定段号"' not in s_stack)
chk("16 堆栈页 SEG_VALUES 只剩三项",
    "SEG_VALUES = [SEG_LARGEST, SEG_ALL, SEG_OFF]" in s_stack)
chk("17 堆栈页不再创建段号输入框", "self.segno_edit = Edit(" not in s_stack)
chk("18 堆栈页不再有「段号」控件行", '_row("段号"' not in s_stack)
chk("19 堆栈页 collect_config 不再产出 seg_no", '"seg_no": max(1' not in s_stack)
chk("20 堆栈页 apply_config 不再回填 seg_no",
    'self.segno_edit.setText(' not in s_stack)
chk("21 详情页不再有「段号」SpinBox", '("段号", self._spin("seg_no"' not in s_lib)
chk("22 详情页不再写入 pr[seg_no]",
    'pr["seg_no"] = int(w["seg_no"].value())' not in s_lib)
chk("23 详情页不再回填 seg_no", 'w["seg_no"].setValue(' not in s_lib)
chk("24 执行层不再读 seg_no", 'pr.get("seg_no")' not in s_run)
chk("25 数据层默认模板不再有 seg_no: 1", '"seg_no": 1,' not in s_model)

print("== 6 引擎未动 / 版本与索引 ==")
s_engine = src("astro_stack.py")
chk("26 引擎仍支持 seg_index（冻结未改）", "seg_index" in s_engine)
chk("27 v3.1.87 执行层恒下发 segment_mode=off（不再按项目值分档）",
    'p["segment_mode"] = "off"' in s_run and "pm.SEG_TEXTS[3]" not in s_run)
chk("28 3022 自检的索引已同步修复",
    "pm.SEG_TEXTS[3]" not in src("_selftest_3022_pipeline.py"))
# v3.0.52 起改为「不低于」式：后续版本继续升号不应把本护栏判红
#（写死 3.0.51 时，v3.0.52 一提交这里就误报）
def _ver_ge(src_text, v):
    """源码里的 __version__ 是否 >= v（不低于式：后续升号不误报）。"""
    for ln in src_text.splitlines():
        if ln.startswith("__version__"):
            try:
                cur = tuple(int(x) for x in ln.split('"')[1].split("."))
            except Exception:
                return False
            return cur >= tuple(int(x) for x in v.split("."))
    return False


chk("29 project_lib_qt 版本号 ≥ 3.0.51", _ver_ge(s_lib, "3.0.51"))
# v3.0.57：原先对 stack_page_qt 写死 '__version__ = "3.0.51"'，堆栈页一升号
# 就误报（本次升到 3.0.57 时踩到）→ 与 29 一样改「不低于」式
chk("30 stack_page_qt 版本号 ≥ 3.0.51", _ver_ge(s_stack, "3.0.51"))

print("")
print("合计 %d 项，失败 %d 项" % (N[0], len(FAILS)))
if FAILS:
    for f in FAILS:
        print("  FAIL: " + f)
    sys.exit(1)
print("ALL PASS")
sys.exit(0)
