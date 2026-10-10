# -*- coding: utf-8 -*-
"""星点解析节点自检（阶段十五，v0.9.6）。

只管一件事：**「星点解析」这个节点会不会生成正确的 siril 脚本**。
不跑 siril、不读真实素材（解算本身已用真实素材单独实测过，结论写在
`nodes/star/plate_solve.py` 的文件头里）。

分九节：
    1. 规格 —— node_type / 标题 / 分类 / 端口 / 参数 / params_tight
    2. 参数 → 选项 —— 各参数组合拼出来的 `platesolve` 片段
    3. 单帧 —— 三段命令（load / platesolve / save）+ output_path 报备
    4. 多帧 —— 3×N 条命令、每帧独立三段、solved_frames 报备
    5. 边界 —— 无输入返回空 / validate /
              注册表登记 / 「星点检测」占位已清理
    6. 预判 —— 跳过已解算帧（读 PLTSOLVD / CTYPE1，v0.9.8）；
              没装 astropy 时这一节自动 SKIP
    7. save 的落盘路径 —— 扩展名规则（v0.9.23）：小写 .fit/.fits/.fts 原样用、
              其它追加 .fit；名不对时报备/传下游的必须是**真实落盘**的那份
    8. 解算结果 —— `after_run()` 从 siril 日志里抠焦距/像素尺寸（v0.9.24）；
              用的行**照抄用户贴的真实日志**
    9. 日志精简 —— `siril_runner.display_line()` 该掐的掐、该留的留（v0.9.24）

收尾一律 `os._exit()`：本机 `sys.exit()` 会卡住不退（见项目纪律）。
"""

import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from canvas_module.engine import ssf_generator as ssf                  # noqa: E402
from canvas_module.engine.workflow_engine import NodeContext           # noqa: E402
from canvas_module.nodes import node_registry as reg                   # noqa: E402
from canvas_module.nodes.star.plate_solve import (                     # noqa: E402
    CATALOG_AUTO, CATALOGS, PlateSolveNode)

_PASS = []
_FAIL = []


def ck(cond, what):
    (_PASS if cond else _FAIL).append(what)
    print(("PASS  " if cond else "FAIL  ") + what)


def text_of(c):
    """一条命令 → 显示文本（字符串原样，元组走 make_command）。"""
    if isinstance(c, str):
        return c
    return ssf.make_command(c[0], *c[1:])


def ctx_for(params=None, inputs=None, output="D:/proc/n02_solve.fit",
            frames=None):
    """造一个假 ctx（不碰 Qt、不碰磁盘）。"""
    n = PlateSolveNode()
    p = dict(n.default_params())
    if params:
        p.update(params)
    ctx = NodeContext(index=2, node=None, name="星点解析", params=p,
                      inputs=list(inputs if inputs is not None
                                  else ["D:/proc/n01_load.fit"]),
                      output=output, work_dir="D:/proc")
    if frames:
        ctx.extra["frames"] = list(frames)
    return n, ctx


# --------------------------------------------------------------------------- #
print("=" * 70)
print("1. 规格")
# --------------------------------------------------------------------------- #
n = PlateSolveNode()
ck(n.node_type == "star/plate_solve", "1.1 node_type = star/plate_solve")
ck(n.title == "星点解析", "1.2 标题 = 星点解析")
ck(n.category == "星点处理", "1.3 分类 = 星点处理")
ck(len(n.inputs) == 1 and len(n.outputs) == 1, "1.4 输入/输出各 1 个端口")
ck(bool(n.inputs[0][3]) is True, "1.5 输入端口是必需的")
ck(n.inputs[0][4] is False and n.outputs[0][4] is False,
   "1.6 两侧端口都不画文字（show_label=False）")
ck(n.params_tight is True, "1.7 params_tight = True（参数区紧贴标题）")
ck(n.needs_siril is True, "1.8 needs_siril = True（要调 siril）")
ck(n.placeholder is False, "1.9 不是占位节点")

names = [p.name for p in n.params]
ck(names == ["中心坐标", "焦距", "像素尺寸", "星表", "强制重解", "不翻转"],
   "1.10 六个参数的顺序与名字")

d = n.default_params()
ck(d["中心坐标"] == "" and d["焦距"] == "" and d["像素尺寸"] == "",
   "1.11 坐标/焦距/像素尺寸默认留空（留空=用图像头里的值）")
ck(d["星表"] == CATALOG_AUTO, "1.12 星表默认'自动'")
ck(d["强制重解"] is False and d["不翻转"] is False,
   "1.13 强制重解/不翻转默认都关")

types = {p.name: p.ptype for p in n.params}
ck(types["中心坐标"] == "coord" and types["焦距"] == "text"
   and types["像素尺寸"] == "text",
   "1.14 中心坐标用 coord（上下两行显示，值仍是一串）、焦距/像素尺寸用 text")
ck(types["星表"] == "combo" and types["强制重解"] == "check"
   and types["不翻转"] == "check", "1.15 星表 combo / 两个开关是 check")
ck("自动" in CATALOGS and "gaia" in CATALOGS and "tycho2" in CATALOGS,
   "1.16 星表候选含 自动 / gaia / tycho2")

# --------------------------------------------------------------------------- #
print()
print("=" * 70)
print("2. 参数 → platesolve 选项")
# --------------------------------------------------------------------------- #

# 2.1 全默认：什么都不加
n1, c1 = ctx_for()
ck(n1.options(c1) == [], "2.1 全默认 → 不加任何选项")

# 2.2 只给中心坐标
n2, c2 = ctx_for({"中心坐标": "20:58:00 +44:20:00"})
ck(n2.options(c2) == ["20:58:00 +44:20:00"],
   "2.2 中心坐标原样传入（两段式，不加引号）")

# 2.3 十进制坐标
n3, c3 = ctx_for({"中心坐标": "314.5 +44.33"})
ck(n3.options(c3) == ["314.5 +44.33"], "2.3 十进制坐标也原样传入")

# 2.4 焦距 / 像素尺寸
n4, c4 = ctx_for({"焦距": "160", "像素尺寸": "2.9"})
o4 = n4.options(c4)
ck("-focal=160" in o4, "2.4a 焦距 → -focal=160")
ck("-pixelsize=2.9" in o4, "2.4b 像素尺寸 → -pixelsize=2.9")

# 2.5 焦距带小数 / 前后空格
n5, c5 = ctx_for({"焦距": "  162.71  "})
ck("-focal=162.71" in n5.options(c5), "2.5 焦距会自动去空格并保留小数")

# 2.6 焦距填了非数字 → 当作没填（不拼出坏的 -focal=）
n6, c6 = ctx_for({"焦距": "abc"})
ck(n6.options(c6) == [], "2.6 焦距填非数字 → 当作没填，不拼坏选项")

# 2.7 星表：自动不加，指定才加
n7, c7 = ctx_for({"星表": CATALOG_AUTO})
ck(n7.options(c7) == [], "2.7 星表=自动 → 不加 -catalog")
n8, c8 = ctx_for({"星表": "gaia"})
ck(n8.options(c8) == ["-catalog=gaia"], "2.8 星表=gaia → -catalog=gaia")

# 2.9 两个开关
n9, c9 = ctx_for({"强制重解": True, "不翻转": True})
o9 = n9.options(c9)
ck("-platesolve" in o9, "2.9a 强制重解 → -platesolve")
ck("-noflip" in o9, "2.9b 不翻转 → -noflip")

# 2.10 全参数组合
n10, c10 = ctx_for({"中心坐标": "20:58:00 +44:20:00", "焦距": "160",
                    "像素尺寸": "2.9", "星表": "nomad",
                    "强制重解": True, "不翻转": True})
o10 = n10.options(c10)
ck(o10[0] == "20:58:00 +44:20:00", "2.10 全参数时坐标排在最前（siril 的位置参数）")
ck(set(o10[1:]) == {"-focal=160", "-pixelsize=2.9", "-catalog=nomad",
                    "-platesolve", "-noflip"}, "2.10 其余选项齐全")

# --------------------------------------------------------------------------- #
print()
print("=" * 70)
print("3. 单帧命令")
# --------------------------------------------------------------------------- #
ns, cs = ctx_for()
cmds = ns.to_siril_command(cs)
ck(len(cmds) == 3, "3.1 单帧生成 3 条命令")
ck(cmds[0] == ("load", "D:/proc/n01_load.fit"), "3.2 第一条是 load 上游产物")
ck(cmds[1] == ("platesolve",), "3.3 第二条是裸 platesolve")
ck(cmds[2] == ("save", "D:/proc/n01_load.fit"),
   "3.4 第三条是 save，目标是输入文件本身（就地覆盖：原路径原样给它）")
ck(cs.extra.get("output_path") == "D:/proc/n01_load.fit",
   "3.5 output_path 报备成上游路径（引擎据此通过产物校验）")

txt = [text_of(c) for c in cmds]
ck(txt[2] == 'save "D:/proc/n01_load.fit"',
   "3.6 save 命令文本正确（带引号、带扩展名、路径是正斜杠）")
ck("load" in txt[0] and "platesolve" in txt[1], "3.7 三条命令文本可读")

# 带参数的单帧
ns2, cs2 = ctx_for({"中心坐标": "20:58:00 +44:20:00", "焦距": "160"})
t2 = [text_of(c) for c in ns2.to_siril_command(cs2)]
ck(t2[1] == "platesolve 20:58:00 +44:20:00 -focal=160",
   "3.8 带参数时 platesolve 行拼装正确：%s" % t2[1])

# --------------------------------------------------------------------------- #
print()
print("=" * 70)
print("4. 多帧命令")
# --------------------------------------------------------------------------- #
frames = ["J:/s/a.fit", "J:/s/b.fit", "J:/s/c.fit"]
nm, cm = ctx_for(frames=frames)
cmds_m = nm.to_siril_command(cm)
ck(len(cmds_m) == 9, "4.1 3 帧 → 9 条命令（3 条/帧）")
ck(cmds_m[0] == ("load", "J:/s/a.fit"), "4.2 第 1 帧的 load")
ck(cmds_m[1] == ("platesolve",), "4.3 第 1 帧的 platesolve")
ck(cmds_m[2] == ("save", "J:/s/a.fit"), "4.4 第 1 帧的 save（就地覆盖）")
ck(cmds_m[3] == ("load", "J:/s/b.fit"), "4.5 第 2 帧的 load")
ck(cmds_m[5] == ("save", "J:/s/b.fit"), "4.6 第 2 帧的 save")
ck(cmds_m[8] == ("save", "J:/s/c.fit"), "4.7 第 3 帧的 save")
ck(cm.extra.get("solved_frames") == frames,
   "4.8 solved_frames 报备了全部帧")
ck(cm.extra.get("output_path") == "J:/s/c.fit",
   "4.9 output_path 报最后一帧（引擎只认一个路径做校验）")
ck(cm.extra.get("frames") == frames, "4.10 frames 也传给下游")

# 多帧 + 参数：每一帧都带同一份选项
nm2, cm2 = ctx_for(params={"不翻转": True}, frames=frames[:2])
c2m = [text_of(c) for c in nm2.to_siril_command(cm2)]
ck(c2m[1] == "platesolve -noflip" and c2m[4] == "platesolve -noflip",
   "4.11 多帧时每一帧都带同一份选项")

# --------------------------------------------------------------------------- #
print()
print("=" * 70)
print("5. 边界 / 注册表")
# --------------------------------------------------------------------------- #
ne, ce = ctx_for(inputs=[])
ck(ne.to_siril_command(ce) == [], "5.1 没有上游输入 → 返回空命令（引擎原样传下去）")

nv = PlateSolveNode()
ck(nv.validate() is None, "5.2 默认参数 validate 通过")

# validate 只拦"填了但填错"的
import copy                                                             # noqa: E402

# 直接构造一个"参数填错"的实例检查逻辑（validate 读的是类属性默认值，
# 所以这里临时换成错的默认值来验证拦截逻辑）
_orig = PlateSolveNode.params
PlateSolveNode.params = [
    copy.copy(p) if p.name not in ("焦距",) else
    type(p)("焦距", "text", default="abc")
    for p in _orig
]
ck(PlateSolveNode().validate() is not None,
   "5.3 焦距填了非数字 → validate 拦下")
PlateSolveNode.params = _orig
ck(PlateSolveNode().validate() is None, "5.4 恢复后 validate 又通过")

# 注册表
spec = reg.spec_for("star/plate_solve")
ck(spec is not None, "5.5 注册表里能找到 star/plate_solve")
ck(spec.title == "星点解析" and spec.placeholder is False,
   "5.6 它是真节点（placeholder=False）")
ck(spec.category == "星点处理", "5.7 落在星点处理分类")
ck(reg.instantiate("star/plate_solve") is not None, "5.8 instantiate 能造出实例")

real = reg.real_specs()
ck(any(s.node_type == "star/plate_solve" for s in real),
   "5.9 出现在真节点清单里")

star_rows = [s for s in reg.all_specs() if s.category == "星点处理"]
titles = [s.title for s in star_rows]
ck("星点解析" in titles, "5.10 星点处理分类下有'星点解析'")
ck("星点检测" not in titles,
   "5.11 旧的'星点检测'占位已清理（它就是星点解析）")
ck(titles.count("星点解析") == 1, "5.12 '星点解析'不重复")
ph_star = [s for s in star_rows if s.placeholder]
ck([s.title for s in ph_star] == ["星点去除", "星点回贴"],
   "5.13 星点处理分类只剩'星点去除/星点回贴'两个占位")

# 工具箱搜索也能命中
hits = reg.search("星点解析")
ck(any(s.title == "星点解析" for s in hits), "5.14 搜索'星点解析'能命中")

# --------------------------------------------------------------------------- #
print()
print("-" * 70)
print("6. 预判：跳过已解算的帧（v0.9.8）")
# --------------------------------------------------------------------------- #
# 造两张临时 FITS：一张没解算、一张已解算（PLTSOLVD=True）。
# 用真实文件（不是假路径），因为 `is_solved()` 要读头。
import tempfile                                                      # noqa: E402

_tmp = tempfile.mkdtemp(prefix="star_pre_")


def _mkfit(name, solved, via_ctype=False):
    """造一张最小 FITS；solved=True 就写解算标记。失败返回 None。"""
    p = os.path.join(_tmp, name)
    try:
        from astropy.io import fits
        import numpy as np
    except ImportError:
        return None
    h = fits.Header()
    h["NAXIS"] = 2
    h["NAXIS1"] = 32
    h["NAXIS2"] = 24
    if solved:
        if via_ctype:
            h["CTYPE1"] = "RA---TAN"       # 只靠 CTYPE1 判定
        else:
            h["PLTSOLVD"] = True
            h["CTYPE1"] = "RA---TAN-SIP"
    fits.PrimaryHDU(np.zeros((24, 32), "float32"), header=h).writeto(p)
    return p


_raw = _mkfit("raw.fit", False)          # 未解算
_sol = _mkfit("solved.fit", True)        # 已解算（PLTSOLVD）
_sol2 = _mkfit("solved2.fit", True, via_ctype=True)   # 只靠 CTYPE1

if not _raw or not _sol:
    # 真机有 astropy；托管解释器没有 → 跳过这一节（不判失败）。
    print("SKIP  6.x 没装 astropy，跳过预判检查（真机才有）")
else:
    ck(PlateSolveNode.is_solved(_raw) is False, "6.1 未解算帧 → is_solved False")
    ck(PlateSolveNode.is_solved(_sol) is True, "6.2 PLTSOLVD=True → is_solved True")
    ck(PlateSolveNode.is_solved(_sol2) is True,
       "6.3 只有 CTYPE1=RA---* → is_solved True")
    ck(PlateSolveNode.is_solved(os.path.join(_tmp, "x.fit")) is False,
       "6.4 文件不存在 → is_solved False（当未解算）")

    # 已解算单帧 → 空命令（不进脚本），走本地 process 且不写任何文件
    n6, c6 = ctx_for(frames=[_sol], inputs=[_sol])
    ck(n6.to_siril_command(c6) == [], "6.5 已解算单帧 → 空命令（不重写文件）")
    ck(c6.extra.get("solved_skip") == 1, "6.6 solved_skip = 1")
    ck("全部跳过" in (c6.extra.get("note") or ""), "6.7 note 说明全部跳过")
    ck(c6.extra.get("output_path") == _sol, "6.8 output_path 仍指素材（交下游）")
    _before = set(os.listdir(_tmp))
    _out = n6.process(c6)
    ck(_out == _sol, "6.9 process() 返回素材路径本身")
    ck(set(os.listdir(_tmp)) == _before, "6.10 process() 一个文件都没多写（关键）")

    # 「强制重解」无视预判
    n6b, c6b = ctx_for(frames=[_sol], inputs=[_sol], params={"强制重解": True})
    _cmds = n6b.to_siril_command(c6b)
    ck([x[0] for x in _cmds if isinstance(x, tuple)]
       == ["load", "platesolve", "save"], "6.11 勾强制重解 → 不预判、照做三条")
    ck("solved_skip" not in c6b.extra, "6.12 勾强制重解 → 不算跳过")

    # 多帧混合：只有未解算的那帧进命令
    n6c, c6c = ctx_for(frames=[_raw, _sol, _sol2], inputs=[_raw])
    _cmds = n6c.to_siril_command(c6c)
    _loads = [x[1] for x in _cmds if isinstance(x, tuple) and x[0] == "load"]
    ck(_loads == [_raw], "6.13 多帧混合 → 只有未解算的帧进命令")
    ck(c6c.extra.get("solved_skip") == 2, "6.14 跳过了 2 帧")
    ck(c6c.extra.get("frames") == [_raw, _sol, _sol2],
       "6.15 extra['frames'] 仍列全部帧（给下游遍历）")
    ck("跳过 2 帧" in (c6c.extra.get("note") or "")
       and "解算 1 帧" in (c6c.extra.get("note") or ""),
       "6.16 note 报'跳过 2 帧 / 解算 1 帧'")

    # 多帧全部已解算 → 空命令 + process
    n6d, c6d = ctx_for(frames=[_sol, _sol2], inputs=[_sol])
    ck(n6d.to_siril_command(c6d) == [], "6.17 全已解算 → 空命令")
    ck(n6d.process(c6d) == _sol2, "6.18 process() 交最后一帧")

import shutil                                                          # noqa: E402
shutil.rmtree(_tmp, ignore_errors=True)

# --------------------------------------------------------------------------- #
print()
print("=" * 70)
print("7. save 的落盘路径（扩展名规则，2026-10-10 真机 siril 1.4.4 实测）")
# --------------------------------------------------------------------------- #
# siril：名字以小写 .fit/.fits/.fts 结尾 → **原样使用**（就地覆盖能成立）；
#        其它一律**追加 .fit**（大小写敏感 → 大写 .FITS 也会被追加）。
n7 = PlateSolveNode()
_RULES = [
    ("J:/s/a.fit",   "J:/s/a.fit",   "J:/s/a.fit"),
    ("J:/s/a.fits",  "J:/s/a.fits",  "J:/s/a.fits"),
    ("J:/s/a.fts",   "J:/s/a.fts",   "J:/s/a.fts"),
    ("J:/s/a.FIT",   "J:/s/a",       "J:/s/a.fit"),      # 大写 → 另存
    ("J:/s/a.tif",   "J:/s/a",       "J:/s/a.fit"),      # 非 FITS → 另存
    ("J:/s/a",       "J:/s/a",       "J:/s/a.fit"),      # 没后缀 → 另存
]
for _i, (_src, _arg_w, _real_w) in enumerate(_RULES, 1):
    _arg, _real = n7.save_paths(_src)
    ck((_arg, _real) == (_arg_w, _real_w),
       "7.%d %s：给 siril %s，实际落盘 %s" % (_i, _src, _arg_w, _real_w))

# 命令级：小写 .fits 源 → 真的覆盖原文件，output_path 就是原文件
n7b, c7b = ctx_for(frames=["J:/s/a.fits"], inputs=["J:/s/a.fits"])
cm7b = n7b.to_siril_command(c7b)
ck(cm7b[2] == ("save", "J:/s/a.fits"), "7.7 .fits 源 → save 用原路径（覆盖自己）")
ck(c7b.extra.get("output_path") == "J:/s/a.fits", "7.8 output_path = 原文件")
ck(c7b.extra.get("frames") == ["J:/s/a.fits"], "7.9 frames 传下游 = 原文件")
ck("另存为" not in (c7b.extra.get("note") or ""), "7.10 就地覆盖时不写'另存'note")

# 命令级：.tif 源 → siril 会另写 a.fit，报备/传下游必须用**它**（旧代码会误报原文件）
n7c, c7c = ctx_for(frames=["J:/s/a.tif"], inputs=["J:/s/a.tif"])
cm7c = n7c.to_siril_command(c7c)
ck(cm7c[2] == ("save", "J:/s/a"), "7.11 .tif 源 → 剥掉后缀交给 siril")
ck(c7c.extra.get("output_path") == "J:/s/a.fit",
   "7.12 output_path = 真实落盘的 a.fit（不是原 .tif）")
ck(c7c.extra.get("frames") == ["J:/s/a.fit"], "7.13 frames 传下游 = 真解算过的那份")
ck("另存为" in (c7c.extra.get("note") or ""), "7.14 note 说明已另存")

# 多帧混合：只有名不对的那帧变成 .fit，其余仍是原路径
n7d, c7d = ctx_for(frames=["J:/s/a.fit", "J:/s/b.tif"],
                   inputs=["J:/s/a.fit"])
cm7d = n7d.to_siril_command(c7d)
ck(cm7d[2] == ("save", "J:/s/a.fit") and cm7d[5] == ("save", "J:/s/b"),
   "7.15 混合：.fit 走原路径、.tif 剥后缀")
ck(c7d.extra.get("frames") == ["J:/s/a.fit", "J:/s/b.fit"],
   "7.16 混合：frames 逐帧换成真落盘路径")
ck(c7d.extra.get("output_path") == "J:/s/b.fit", "7.17 output_path = 末帧真落盘路径")

# --------------------------------------------------------------------------- #
print()
print("=" * 70)
print("8. 解算完把焦距/像素尺寸抠出来（v0.9.24，after_run）")
# --------------------------------------------------------------------------- #
# ⚠️ 下面这些行**照抄自用户 2026-10-10 贴的真实 siril 1.4.4 日志**（含全角冒号、
#    行首的 `log: ` 前缀、以及前面那两行"使用图像中的…"初值），
#    这样测的是**真口径**，不是我们臆想的格式。
_SIRIL_LOG = [
    "log: 使用图像文件头中的目标坐标: 303.124995, 37.130833",
    "log: 使用图像中的像素尺寸：2.90",
    "log: 使用图像中的焦距：160.00",
    "log: 解析来自 在线 Tycho-2星表 的图像，视场为4.58度，极限星等为11.95",
    "log: 使用了 1795 个从图像中侦测到的星点。",
    "log: 分辨率：      3.675 角秒/像素",
    "log: 焦距：  162.78 mm",
    "log: 像素尺寸：      2.90 µm",
    "log: 视场:    02d 12m 17.39s x 03d 55m 10.91s",
    "log: 图像中心: alpha: 20 12 32.665, delta: +37 02 40.317",
    "log: 将焦距162.78和像素尺寸2.90保存为缺省值",
    "log: Siril 解析成功。",
]

_got = PlateSolveNode.parse_result(_SIRIL_LOG)
ck(_got.get("focal") == 162.78,
   "8.1 抠出焦距 162.78（**取最后一条**，不是初值 160.00）")
ck(_got.get("pixel") == 2.90, "8.2 抠出像素尺寸 2.90")

_n8, c8 = ctx_for()
_n8.after_run(c8, _SIRIL_LOG, True)
ck(c8.extra.get("result") == "焦距 162.78 mm ／ 像素 2.90 µm",
   "8.3 结果文本 = 「焦距 162.78 mm ／ 像素 2.90 µm」")

# 失败不给结果；抠不到也不给（节点上就不显示那一行），但都不算错
_n8b, c8b = ctx_for()
_n8b.after_run(c8b, _SIRIL_LOG, False)
ck(c8b.extra.get("result") is None, "8.4 这一轮失败 → 不给结果")

_n8c, c8c = ctx_for()
_n8c.after_run(c8c, ["log: Welcome to siril", "log: 脚本执行成功完成。"], True)
ck("result" not in c8c.extra, "8.5 日志里没有那两行 → 不设 result（节点不显示）")

_n8d, c8d = ctx_for()
_n8d.after_run(c8d, ["log: 焦距：  50.5 mm"], True)
ck(c8d.extra.get("result") == "焦距 50.50 mm", "8.6 只抠到一项就只显示那一项")

ck(PlateSolveNode.parse_result([]) == {}, "8.7 空日志 → 空结果（不抛异常）")

# --------------------------------------------------------------------------- #
print()
print("=" * 70)
print("9. 日志精简（v0.9.24，siril_runner.display_line）")
# --------------------------------------------------------------------------- #
from canvas_module.engine import siril_runner as _sr                  # noqa: E402

# 该掐的（用户口的"太复杂了"就是这些：横幅 / 支持类型 / 命令回显 / 进度 / 收尾）
_NOISE = [
    "log: Welcome to siril 1.4.4 for windows (x86_64 ucrt64) - CLI",
    "log: 支持的文件类型: BMP图像， PIC图像(IRIS)， PGM和PPM二进制图像…",
    "log: 设置当前工作目录 (CWD) 为 'J:/蝴蝶星云/process_files'",
    "log: 并行计算已启用：使用 12 个逻辑处理器。",
    "log: 启用色彩管理。",
    "log: 支持 JPEG ICC 色彩特性文件。",
    "log: 正在运行命令：load",
    "1791645954: running command load",
    "log: 恭喜！此脚本在当前版本的Siril上可用。",
    "log: 脚本执行成功完成。",
    "log: 总执行时间: 13.30 s",
    "closing pipes",
    "progress: 10.00%",
    "progress: , 0.00%",
    "# 由 AstroImageFilter 画布模块自动生成",
    "# 本文件请勿手工编辑——每次执行都会覆盖",
    "log: HDU 1: type=0, EXTNAME=",
    "log: 正在准备python虚拟环境：C:\\Users\\Administrator\\AppData\\Local\\siril\\venv。",
    "",
    "   ",
    "\x1b[2KT",
]
for _i, _ln in enumerate(_NOISE, 1):
    ck(_sr.display_line(_ln) is None,
       "9.%d 掐掉：%r" % (_i, _ln[:26]))

# 该留的（结果 / 进展 / 错误 —— 精简绝不能把这些吞掉）
_KEEP = [
    "log: 保存FITS：文件 Light_IC 4996.fit, 1图层，2160x3840像素，16位",
    "log: 使用了 1795 个从图像中侦测到的星点。",
    "log: 焦距：  162.78 mm",
    "log: 图像中心: alpha: 20 12 32.665, delta: +37 02 40.317",
    "log: Siril 解析成功。",
    "Error in line 9 ('crop'): command is only for a loaded single image.",
    "log: Cannot plate solve, no target coordinates passed",
]
for _i, _ln in enumerate(_KEEP, len(_NOISE) + 1):
    ck(_sr.display_line(_ln) == _ln, "9.%d 保留：%r" % (_i, _ln[:26]))

# 边界：批量版与逐行版口径一致（空行 / 跑腿行都被跳过）
ck(_sr.display_lines(["log: 用到 3 个星点", "", "log: Siril 解析成功。"])
   == ["log: 用到 3 个星点", "log: Siril 解析成功。"],
   "9.20 display_lines() 批量版：跳过空行与跑腿行，保留结果行")

# --------------------------------------------------------------------------- #
print()
print("=" * 70)
total = len(_PASS) + len(_FAIL)
print("PASS %d / %d" % (len(_PASS), total))
if _FAIL:
    print("失败项：")
    for f in _FAIL:
        print("  - " + f)
print("=" * 70)
# `os._exit()` 不刷缓冲（本机 `sys.exit()` 又会卡住不退），自己刷干净再退。
sys.stdout.flush()
sys.stderr.flush()
os._exit(0 if not _FAIL else 1)
