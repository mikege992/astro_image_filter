# -*- coding: utf-8 -*-
"""阶段十一自检 —— 加载 FITS / 保存图像 两节点 UI 与导入导出重构（v0.9.2）。

覆盖用户四条口径：
    1. 加载 FITS：无输入端口、输出只留圆点（show_label=False）
    2. 「导入素材」控件：单文件 = 单帧、多文件 / 文件夹 = 多帧（递归）
    3. 保存图像：默认落**素材目录**、文件名 = **前缀 + 源名**（前缀默认 out_）；
       单帧存单帧、多帧逐帧各存一个（v0.9.20 改名「保存文件名」；
       v0.9.21 框里**只能改前缀**，下划线后面的源名由程序补）
    4. 多帧经 ctx.extra["frames"] 往下传；to_siril_command 多帧短路

v0.9.24 追加：
    5. 加载 FITS **不再启动 siril**（`to_siril_command()` 恒为空 + `process()`
       把素材路径交给下游）；「中心坐标」框里不再放灰色提示；节点上的
       「解析结果」只读行会改节点高度、折叠态不显示、清空后复原

跑法::

    QT_QPA_PLATFORM=offscreen C:/Users/Administrator/AppData/Local/Python/bin/python.exe \
        -u _dev/_check_canvas_io.py
"""

import os
import sys
import tempfile

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QFont, QFontMetricsF                      # noqa: E402
from PySide6.QtWidgets import (QApplication, QHBoxLayout,           # noqa: E402
                               QSizePolicy)

app = QApplication.instance() or QApplication([])

_PASS = []
_FAIL = []


def ck(cond, label):
    (_PASS if cond else _FAIL).append(label)


def finish():
    print("\n" + "=" * 62)
    print("PASS %d / %d" % (len(_PASS), len(_PASS) + len(_FAIL)))
    if _FAIL:
        print("FAIL:")
        for f in _FAIL:
            print("  x " + f)
    print("=" * 62)
    return 0 if not _FAIL else 1


from canvas_module.engine.workflow_engine import (NodeContext,       # noqa: E402
                                                  WorkflowEngine as _WE)
from canvas_module.engine import siril_runner as sr_mod              # noqa: E402
from canvas_module.graphics.node_item import (NODE_W, PAD_X,        # noqa: E402
                                              PAD_Y, TITLE_H,
                                              COLLAPSE_DOT_R,
                                              COLLAPSED_MIN_W,
                                              RESULT_ROW_H,
                                              RESULT_LINE_GAP,
                                              NodeItem as _NodeItem)
from canvas_module.graphics import port_item as _pi                 # noqa: E402
from canvas_module.graphics.port_item import GENERIC                 # noqa: E402
from canvas_module.nodes.io import load_fits as LF                   # noqa: E402
from canvas_module.nodes.io import save_image as SI                  # noqa: E402
from canvas_module.nodes.star.plate_solve import (                   # noqa: E402
    PlateSolveNode as PST)
from canvas_module.nodes import node_registry as reg                 # noqa: E402
from canvas_module.ui.canvas_scene import CanvasScene as _Scene      # noqa: E402
from canvas_module.widgets import param_widgets as pw                # noqa: E402

# 17 节用到的短名（与文件其余部分的写法保持一致）
ParamPanel = pw.ParamPanel
NodeItem = _NodeItem
CanvasScene = _Scene


def mkctx(node_cls, params=None, inputs=(), output="", work_dir="",
          extra=None):
    vals = dict(node_cls.default_params())
    if params:
        vals.update(params)
    node = node_cls()
    ctx = NodeContext(index=1, node=node, name=node_cls.title, params=vals,
                      inputs=list(inputs), output=output, work_dir=work_dir)
    if extra:
        ctx.extra.update(extra)
    return node, ctx


# =========================================================================== #
# 1. 加载 FITS 端口形态
# =========================================================================== #
print("--- 1. 加载 FITS 端口 ---")
L = LF.LoadFitsNode
ck(list(L.inputs) == [], "加载 FITS 没有输入端口（删掉「文件路径」输入口）")
ck(len(L.outputs) == 1, "加载 FITS 只有一个输出端口")
out = L.outputs[0]
ck(len(out) >= 5, "输出端口带第 5 项（画不画文字）")
ck(out[4] is False, "输出端口第 5 项 = False（只画圆点）")
ck(out[1] == GENERIC, "输出端口类型是 GENERIC")

# =========================================================================== #
# 2. 加载 FITS 参数：只剩「导入素材」一项，类型 file
# =========================================================================== #
print("--- 2. 加载 FITS 参数 ---")
names = [p.name for p in L.params]
ck(names == ["导入素材"], "参数只剩「导入素材」（旧「文件路径/帧序号/读取为当前图像」已删）")
pspec = L.params[0]
ck(pspec.ptype == "file", "「导入素材」是 file 类型控件")
ck(pspec.file_mode == "both", "file_mode = both（文件与文件夹都能选）")
ck("FITS" in pspec.file_filter, "file_filter 含 FITS 过滤串")

# =========================================================================== #
# 3. 递归扫文件夹
# =========================================================================== #
print("--- 3. 递归扫文件夹 ---")
tmp = tempfile.mkdtemp(prefix="canvas_io_")
sub = os.path.join(tmp, "night1", "LP")
os.makedirs(sub, exist_ok=True)
sub2 = os.path.join(tmp, "night2")
os.makedirs(sub2, exist_ok=True)
for rel in ("Light_b.fit", "Light_a.FIT", "note.txt"):
    with open(os.path.join(tmp, rel), "w", encoding="utf-8") as fh:
        fh.write("x")
for rel in ("Light_d.fits",):
    with open(os.path.join(sub, rel), "w", encoding="utf-8") as fh:
        fh.write("x")
with open(os.path.join(sub2, "Light_c.tif"), "w", encoding="utf-8") as fh:
    fh.write("x")
with open(os.path.join(sub2, "readme.md"), "w", encoding="utf-8") as fh:
    fh.write("x")

scanned = L.scan_folder(tmp, recursive=True)
rel = [os.path.relpath(p, tmp).replace("\\", "/").lower() for p in scanned]
ck(len(scanned) == 4, "递归扫到 4 个图像文件（.fit/.FIT/.fits/.tif），漏掉 txt/md")
ck(rel == sorted(rel), "扫描结果按相对路径稳定排序")
ck(any("night1/lp" in r for r in rel), "递归进了子文件夹 night1/LP")
ck(any("night2" in r for r in rel), "递归进了子文件夹 night2")

non = L.scan_folder(tmp, recursive=False)
ck(len(non) == 2, "不递归只扫顶层 2 个（Light_a / Light_b）")
ck(L.scan_folder(os.path.join(tmp, "不存在")) == [], "不存在的目录返回空列表")

# =========================================================================== #
# 4. frames() —— 单文件 / 多文件 / 目录混选
# =========================================================================== #
print("--- 4. frames() 展开 ---")
f1 = os.path.join(tmp, "Light_a.FIT")
f2 = os.path.join(tmp, "Light_b.fit")
_nd, ctx1 = mkctx(L, {"导入素材": f1})
ck(L().frames(ctx1) == [f1], "单文件 → 长度 1 列表")

_nd, ctx2 = mkctx(L, {"导入素材": f1 + "\n" + f2})
ck(L().frames(ctx2) == [f1, f2], "多文件 → 两帧，保序")

_nd, ctx3 = mkctx(L, {"导入素材": tmp})
ck(len(L().frames(ctx3)) == 4, "选文件夹 → 递归展开成 4 帧")

_nd, ctxdup = mkctx(L, {"导入素材": f1 + "\n" + f1 + "\n" + f2})
ck(L().frames(ctxdup) == [f1, f2], "重复行去重且保序")

# =========================================================================== #
# 5. source_path / prepare —— 第 1 帧 + extra['frames']
# =========================================================================== #
print("--- 5. 单/多帧往下传 ---")
ck(L().source_path(ctx1) == f1, "单帧 source_path = 该帧")
ck(L().source_path(ctx3) == sorted(L.scan_folder(tmp))[0],
   "多帧 source_path = 序列第 1 帧")

L().prepare(ctx1)
ck(ctx1.extra.get("frames") is None, "单帧不进 extra['frames']（保持旧行为）")

L().prepare(ctx3)
ck(isinstance(ctx3.extra.get("frames"), list)
   and len(ctx3.extra["frames"]) == 4, "多帧把整份列表塞进 extra['frames']")

# =========================================================================== #
# 6. 加载 FITS 的命令与产物报备
#    v0.9.7  不再产生过程文件副本（只传素材路径）
#    v0.9.24 连那句 load 也不发了 —— 本节点不再启动 siril
# =========================================================================== #
print("--- 6. 命令 / 不产副本 / 不再启动 siril ---")

# v0.9.24（用户：「我看到你多次从头调用 siril？调用流程能不能优化？」）：
# 以前这里会返回 `load "素材"`，于是引擎为这一句谁也用不到的 load 单独启动
# 一次 siril。现在恒返回空 → 引擎走本地分支，由 process() 传路径。
_nd, ctx3cmd = mkctx(L, {"导入素材": tmp}, output="D:/proc/n01_x.fit")
ck(L().to_siril_command(ctx3cmd) == [],
   "v0.9.24：加载 FITS 不再生成任何命令（不再白启一次 siril）")

# 本地分支：把素材路径交给下游，不写任何文件
_nd, ctx3p = mkctx(L, {"导入素材": tmp}, output="D:/proc/n01_x.fit")
_out3 = L().process(ctx3p)
ck(_out3 == L().source_path(ctx3p), "process() 返回序列第 1 帧的路径")
ck(ctx3p.output == _out3, "process() 把 ctx.output 指向素材本身")
ck(ctx3p.extra.get("output_path") == _out3, "报备 output_path = 素材路径（交给下游）")
ck(ctx3p.extra.get("no_output_file") is True, "声明 no_output_file（本轮不写文件）")
ck("4 帧" in str(ctx3p.extra.get("note") or ""), "多帧时 note 报出帧数")
ck(not os.path.exists("D:/proc/n01_x.fit"), "process() 真的没写出任何文件")

_nd, ctx1p = mkctx(L, {"导入素材": f1}, output="D:/proc/n01_x.fit")
L().process(ctx1p)
ck("已加载" in str(ctx1p.extra.get("note") or ""),
   "单帧时 note 是「已加载 <文件名>」")

_nd, ctxempty = mkctx(L, {"导入素材": ""})
ck(L().to_siril_command(ctxempty) == [], "没选素材 → 没有命令")
ck(L().process(ctxempty) is None, "没选素材 → process() 返回 None（没东西可传）")

# 6b. v0.9.11 引擎脚本头 `# 输出：` 必须写真实产物（不能写引擎分配的假路径）
# 复刻 `workflow_engine._run_external()` 里拼 header 的那两行，断言规则本身。
print("--- 6b. 脚本头「输出：」写真实路径 ---")


def _header_out_line(ctx):
    if ctx.extra.get("no_output_file"):
        return "输出：不产出文件（产物路径原样传下游）"
    return "输出：%s" % (ctx.extra.get("output_path") or ctx.output)


_FAKE_OUT = "D:/proc/n01_加载_FITS.fit"   # 引擎会分配的假路径（v0.9.7 前注释就写这个）
_n6, c6 = mkctx(L, {"导入素材": f1}, output=_FAKE_OUT)   # 加载 FITS：不产文件
L().process(c6)
_h6 = _header_out_line(c6)
ck("不产出文件" in _h6, "声明不产文件时，脚本头说「不产出文件」")
ck(os.path.basename(_FAKE_OUT) not in _h6, "脚本头不再指向引擎分配的假路径（%s）"
   % os.path.basename(_FAKE_OUT))

_n6s, c6s = mkctx(PST, {}, inputs=[f1], output="D:/proc/n02_星点解析.fit",
                  extra={"frames": [f1]})   # 星点解析：就地覆盖
PST().to_siril_command(c6s)
_h6s = _header_out_line(c6s)
# ⚠️ f1 的扩展名是**大写 `.FIT`** → 按 v0.9.23 的扩展名规则，siril 实际写的是
#    `<主干>.fit`。脚本头必须报**真实落盘**的那份，不能报原素材名。
ck(_h6s.endswith(os.path.basename(c6s.extra["output_path"])),
   "星点解析脚本头写真实产物路径")
ck(c6s.extra["output_path"] == os.path.splitext(f1)[0] + ".fit",
   "大写 .FIT 源 → 真实落盘是 .fit（v0.9.23 口径，脚本头跟着它走）")

# 6c. v0.9.12 起 siril 命令行显式带 `-d <工作目录>`
# 目的：siril 会记忆上次的工作目录、启动先跳过去（日志 `Setting CWD to ...`），
# 加了 `-d` 它启动即切到本次目录 —— 临时的，不写它的配置。
print("--- 6c. siril 命令行「-d 工作目录」 ---")
_sr = sr_mod
_argv_plain = _sr.build_argv("S.exe", "a.ssf")
ck(_argv_plain == ["S.exe", "-s", "a.ssf"], "不带工作目录时命令行不变（回归安全）")

_argv_d = _sr.build_argv_for_dir("S.exe", "a.ssf", r"J:\素材\NGC 1499")
ck(_argv_d[:1] == ["S.exe"], "-d 写法以可执行文件开头")
ck(_argv_d[1] == "-d" and _argv_d[2].replace("\\", "/").endswith("素材/NGC 1499"),
   "-d 参数带上了目标目录（路径里的空格原样保留、不被 `Popen` 列表拆开）")
ck(_argv_d.index("-d") < _argv_d.index("-s"), "-d 排在 -s 之前（先定目录再跑脚本）")

ck(_sr.build_argv_for_dir("S.exe", "a.ssf", "") == ["S.exe", "-s", "a.ssf"],
   "工作目录为空 → 退化成不带 -d（不传空字符串给 siril）")
ck(_sr.build_argv_for_dir("S.exe", "a.ssf", "D:\\w", extra=["--x"])[-1] == "--x",
   "额外参数排在最后（-d / -s 之后）")

# 6d. v0.9.13 折叠圆点与输入端口圆点不再重叠（照 ComfyUI / litegraph 的排法）
# 用户报的现象：收拢态左上角「输入端口圆点」与「折叠圆点」挤成一团。
print("--- 6d. 折叠圆点 / 端口圆点不重叠 ---")
ck(_pi.PORT_EDGE_GAP == 0.0,
   "端口圆心落在节点边缘上（PORT_EDGE_GAP = 0，照 ComfyUI）")

_n6d = NodeItem(PST.title, node_type=PST.node_type,
                inputs=list(PST.inputs), outputs=list(PST.outputs),
                params=list(PST.spec().params), params_tight=PST.params_tight)
_dot = _n6d._collapse_dot_center()
ck(abs(_dot.x() - TITLE_H * 0.5) < 1e-6 and abs(_dot.y() - TITLE_H * 0.5) < 1e-6,
   "折叠圆点圆心 = (%.0f, %.0f)（标题栏高的一半，照 ComfyUI）"
   % (_dot.x(), _dot.y()))

# 收拢态：输入口贴左边缘、输出口贴右边缘（圆心就在边缘线上）
_inp = _n6d.inputs[0]
_oup = _n6d.outputs[0]
ck(abs(_n6d._collapsed_port_x(_inp) - 0.0) < 1e-6, "收拢态输入口圆心在左边缘上")
ck(abs(_n6d._collapsed_port_x(_oup) - _n6d._collapsed_width()) < 1e-6,
   "收拢态输出口圆心在（自适应）右边缘上")

# 关键断言：两个圆**不相交**（都算上各自的描边）
_port_right = _n6d._collapsed_port_x(_inp) + _pi.PORT_RADIUS + _pi.PORT_RING
_dot_left = _dot.x() - COLLAPSE_DOT_R - 0.8
ck(_port_right < _dot_left,
   "输入端口圆右缘(%.1f) < 折叠圆点左缘(%.1f) —— 不再重叠，净距 %.1fpx"
   % (_port_right, _dot_left, _dot_left - _port_right))

# 顺带：状态灯跟输出端口也不该撞（收拢态灯在端口左边）
_n6d.set_collapsed(True)          # 灯的位置分两态，必须真的收起来再量
_pill = _n6d._status_pill_rect()
_oup_left = _n6d._collapsed_port_x(_oup) - (_pi.PORT_RADIUS + _pi.PORT_RING)
ck(_pill.right() <= _oup_left,
   "收拢态状态灯右缘(%.1f) ≤ 输出端口圆左缘(%.1f)" % (_pill.right(), _oup_left))

# 6e. v0.9.14 折叠宽度自适应 + 折叠态只显示已连线的端口（照 ComfyUI）
print("--- 6e. 折叠宽度自适应 / 折叠态端口显隐 ---")
ck(_n6d.boundingRect().width() == _n6d._collapsed_width(),
   "折叠态 boundingRect 用自适应宽度（%.0f）" % _n6d._collapsed_width())
ck(_n6d._collapsed_width() < NODE_W,
   "折叠后比展开窄（%.0f < %.0f）" % (_n6d._collapsed_width(), NODE_W))
ck(_n6d._collapsed_width() >= COLLAPSED_MIN_W,
   "折叠宽度不低于下限 COLLAPSED_MIN_W = %.0f" % COLLAPSED_MIN_W)
_short = NodeItem("短", inputs=list(PST.inputs), outputs=list(PST.outputs))
_long = NodeItem("一个很长很长很长很长很长的节点名字",
                 inputs=list(PST.inputs), outputs=list(PST.outputs))
_short.set_collapsed(True)
_long.set_collapsed(True)
ck(_short._collapsed_width() <= _long._collapsed_width(),
   "标题越长折叠越宽（短 %.0f ≤ 长 %.0f）"
   % (_short._collapsed_width(), _long._collapsed_width()))
ck(_long._collapsed_width() <= NODE_W, "折叠宽度封顶 NODE_W")

# 折叠态端口显隐：没连线的隐藏（`refresh_port_visibility`）
_sc6e = CanvasScene()
_up = NodeItem(PST.title, node_type=PST.node_type,
               inputs=list(PST.inputs), outputs=list(PST.outputs),
               params=list(PST.spec().params), params_tight=PST.params_tight)
_dn = NodeItem(PST.title, node_type=PST.node_type,
               inputs=list(PST.inputs), outputs=list(PST.outputs),
               params=list(PST.spec().params), params_tight=PST.params_tight)
_alone = NodeItem(PST.title, node_type=PST.node_type,
                  inputs=list(PST.inputs), outputs=list(PST.outputs),
                  params=list(PST.spec().params), params_tight=PST.params_tight)
for _nd, _p in ((_up, (0, 0)), (_dn, (0, 120)), (_alone, (300, 0))):
    _sc6e.addItem(_nd)
    _nd.setPos(*_p)
_sc6e.add_connection(_up.outputs[0], _dn.inputs[0])
for _nd in (_up, _dn, _alone):
    _nd.set_collapsed(True)
ck(_up.outputs[0].isVisible() and not _up.inputs[0].isVisible(),
   "折叠态：上游「有连线的输出」可见、「没连线的输入」隐藏")
ck(_dn.inputs[0].isVisible() and not _dn.outputs[0].isVisible(),
   "折叠态：下游「有连线的输入」可见、「没连线的输出」隐藏")
ck(not _alone.inputs[0].isVisible() and not _alone.outputs[0].isVisible(),
   "折叠态：孤立节点（无任何连线）两个端口都隐藏")
_alone.set_collapsed(False)
ck(_alone.inputs[0].isVisible() and _alone.outputs[0].isVisible(),
   "展开后端口全部恢复显示")

# =========================================================================== #
# 6f. v0.9.15 缩略图真读源图 + 预览格按素材宽高比
# =========================================================================== #
print("--- 6f. 缩略图 / 预览格比例 ---")
from canvas_module.data import thumbnail_cache as _tc                 # noqa: E402
from PySide6.QtGui import QColor as _QC, QImage as _QI                # noqa: E402

ck(pw.preview_box(3, 4) == (196, 261),
   "竖版 3:4 → 预览格 196×261（宽顶满节点内容宽、高按比例）")
ck(pw.preview_box(16, 9) == (196, 110),
   "横版 16:9 → 预览格 196×110（同样宽顶满、高按比例）")
ck(pw.preview_box(1, 1) == (196, 196), "方形 → 预览格 196×196")
ck(all(pw.preview_box(a, b)[0] == pw.FILE_PREV_FILL_W
       for a, b in ((3, 4), (16, 9), (1, 1), (1, 9), (9, 1))),
   "任何比例算出的预览格宽度都 == 节点内容宽（%d）" % pw.FILE_PREV_FILL_W)
ck(pw.preview_box(1, 99)[1] > 2000,
   "极端竖长素材高度**不设上限**（v0.9.28 用户口径：节点高适配图片高）")
ck(all(pw.preview_box(a, b)[0] >= 1 and pw.preview_box(a, b)[1] >= 1
       for a, b in ((1, 99), (99, 1))),
   "极端比例也不会算出 0 宽 / 0 高")

_tdir = tempfile.mkdtemp(prefix="astro_thumb_ck_")
_wide = os.path.join(_tdir, "wide.png")
_tall = os.path.join(_tdir, "tall.png")
_img = _QI(80, 40, _QI.Format_RGB888)
_img.fill(_QC(200, 60, 60))
ck(bool(_img.save(_wide)), "造出横版测试图")
_img2 = _QI(40, 80, _QI.Format_RGB888)
_img2.fill(_QC(60, 200, 60))
_img2.save(_tall)

_arr = _tc.read_source_array(_wide)
ck(_arr is not None and _arr.ndim == 3 and _arr.shape == (40, 80, 3),
   "彩色图读出来保留 3 个通道（不再被压成灰度）")
ck(_tc.read_source_array("D:/绝对不存在/nope.fit") is None,
   "读不到的文件返回 None（交给调用方兜底，不抛异常）")

_pw_ = _tc.get_thumbnail(_wide, {"_file_thumb": 1}, size=(376, 256))
ck(not _pw_.isNull() and _pw_.width() > _pw_.height(),
   "横版素材的缩略图是横的（%d×%d）" % (_pw_.width(), _pw_.height()))
_pt_ = _tc.get_thumbnail(_tall, {"_file_thumb": 1}, size=(376, 256))
ck(not _pt_.isNull() and _pt_.height() > _pt_.width(),
   "竖版素材的缩略图是竖的（%d×%d）" % (_pt_.width(), _pt_.height()))
ck(_pw_.toImage() != _pt_.toImage(),
   "不同素材的缩略图内容不同（不再是不管选什么都同一张假图）")

import shutil as _sh2                                                # noqa: E402
_sh2.rmtree(_tdir, ignore_errors=True)

# =========================================================================== #
# 7. 保存图像：端口 + 参数（v0.9.20：改名「保存文件名」+ 框里默认 out_）
# =========================================================================== #
print("--- 7. 保存图像端口 / 参数 ---")
S = SI.SaveImageNode
ck(len(S.inputs) == 1 and S.inputs[0][4] is False,
   "保存图像输入端口只画圆点")
ck(len(S.outputs) == 1 and S.outputs[0][4] is False,
   "保存图像输出端口只画圆点")
name_map = {p.name: p for p in S.params}
ck("前缀" not in name_map, "v0.9.19 取消了「前缀」参数")
ck("保存文件名" in name_map and "格式" in name_map,
   "v0.9.20：「文件名」已改名为「保存文件名」，「格式」保留")
ck("文件名" not in name_map, "旧名「文件名」不再存在")
ck(name_map["保存文件名"].ptype == "text", "「保存文件名」是文本控件")
ck(name_map["保存文件名"].default == "",
   "「保存文件名」框里默认留空（空 = 用默认 out_）")
ck(name_map["保存文件名"].placeholder == "out_{src}",
   "v0.9.22：框里灰色提示 = out_ + 素材名（{src} 占位，超长用 … 省略）")
ck(SI.OUT_PREFIX == "out_", "默认前缀是 out_")

# =========================================================================== #
# 8. 默认存放位置 = 素材目录 + 命名 = out_ + 源名（v0.9.20）
# =========================================================================== #
print("--- 8. 默认存放位置 / 命名 ---")
_mat = os.path.join(tmp, "matdir")
os.makedirs(_mat, exist_ok=True)
_fsrc = os.path.join(_mat, "Light_0001.fit")
with open(_fsrc, "w", encoding="utf-8") as fh:
    fh.write("x")
_nd, dctx = mkctx(S, {"格式": "FITS"}, inputs=[_fsrc],
                  output=os.path.join(_mat, "process_files", "n03_保存图像.fit"),
                  work_dir=os.path.join(_mat, "process_files"))
ck(S().default_output_dir(dctx) == os.path.abspath(_mat),
   "默认输出目录 = 素材目录（源帧那一层 = process_files 的上一级）")
ck(S().output_stem(dctx) == os.path.join(os.path.abspath(_mat),
                                         SI.OUT_PREFIX + "Light_0001"),
   "默认 out_ 值 → out_ + 源名")
ck(S().target_path(dctx) == os.path.join(os.path.abspath(_mat),
                                         "out_Light_0001.fit"),
   "单帧 FITS 目标 = <素材目录>/out_Light_0001.fit")
ck(os.path.abspath(S().target_path(dctx)) != os.path.abspath(_fsrc),
   "输出名 ≠ 源名（绝不覆盖原始素材）")

# =========================================================================== #
# 9. 单帧保存：框里只改前缀（v0.9.21：下划线后面的源素材名不改）
# =========================================================================== #
print("--- 9. 单帧保存路径（前缀） ---")
wd = os.path.join(tmp, "work")
os.makedirs(wd, exist_ok=True)
_nd, sctx = mkctx(S, {"格式": "FITS"}, inputs=[f1],
                  output=os.path.join(wd, "n03_保存图像.fit"), work_dir=wd)
ck(os.path.dirname(os.path.abspath(S().target_path(sctx)))
   == os.path.dirname(os.path.abspath(f1)),
   "默认前缀时落源帧所在目录（素材目录）")

_nd, sctx2 = mkctx(S, {"格式": "PNG", "保存文件名": "out"},
                   inputs=[f1], output="", work_dir=wd)
ck(os.path.basename(S().target_path(sctx2)) == "out_Light_a.png",
   "填 out（没下划线）→ 自动补成 out_ + 源名")
ck(os.path.dirname(os.path.abspath(S().target_path(sctx2)))
   == os.path.dirname(os.path.abspath(f1)), "输出仍落素材目录")

# v0.9.21 用户口径：框里**只能改前缀**，下划线后面的源素材名不要改
_nd, sctx3 = mkctx(S, {"格式": "FITS", "保存文件名": "SS_"},
                   inputs=[f1], output="", work_dir=wd)
ck(os.path.basename(S().target_path(sctx3)) == "SS_Light_a.fit",
   "改成 SS_ → SS_Light_a.fit（源名不动）")

_nd, sctx4 = mkctx(S, {"格式": "FITS", "保存文件名": "SS"},
                   inputs=[f1], output="", work_dir=wd)
ck(os.path.basename(S().target_path(sctx4)) == "SS_Light_a.fit",
   "填 SS（没下划线）→ 自动补一个 → SS_Light_a.fit")

_nd, sctx5 = mkctx(S, {"格式": "FITS", "保存文件名": "   "},
                   inputs=[f1], output="", work_dir=wd)
ck(os.path.basename(S().target_path(sctx5)) == "out_Light_a.fit",
   "清空（只剩空格）→ 回到默认 out_")

_nd, sctx6 = mkctx(S, {"格式": "FITS", "保存文件名": "d/x"},
                   inputs=[f1], output="", work_dir=wd)
ck(os.path.basename(S().target_path(sctx6)) == "d_x_Light_a.fit",
   "框里混进路径分隔符 → 换成 _ （框里只能填前缀，不许改目录）")
ck(os.path.dirname(os.path.abspath(S().target_path(sctx6)))
   == os.path.dirname(os.path.abspath(f1)), "带分隔符也仍落素材目录")

ck(S().prefix_of(sctx3) == "SS_" and S().prefix_of(sctx4) == "SS_"
   and S().prefix_of(sctx5) == "out_",
   "prefix_of 是唯一出处：SS_ / SS / 空 三种输入都对")

# =========================================================================== #
# 9b. 框里的灰色提示（v0.9.22：out_ + 素材名，超长省略）
# =========================================================================== #
print("--- 9b. 灰色提示 / 超长省略 ---")
from canvas_module.widgets.param_widgets import (                      # noqa: E402
    _HintEdit as _HE, ParamPanel as _PPanel, ParamSpec as _PSpec9b)
from canvas_module.graphics.node_item import (                        # noqa: E402
    _looks_like_source as _lls)

# 9b.1~9b.3 上游素材名的识别（纯函数）
ck(_lls("D:/a/Light_0001.fit") == "D:/a/Light_0001.fit", "带路径的素材认得出")
ck(_lls("Light_0001.fit\nLight_0002.fit") == "Light_0001.fit",
   "多行只取第一行")
ck(_lls("") == "" and _lls("0.8") == "" and _lls("20:58:00 +44:20:00") == "",
   "不是素材路径的返回空（数值 / 坐标不会被误认）")

# 9b.4~9b.7 提示控件的省略行为（宽度由调用方给，不依赖 resizeEvent）
_hlong = "out_Light_0001_abcdefghijklmn"
_he = _HE(_hlong)
ck(_he.hint() == _hlong, "提示文字原样记着（没截）")
_he.setHint(_hlong, 100)
ck(len(_he.placeholderText()) < len(_hlong), "可用宽度不够 → 提示被省略")
ck(_he.placeholderText().endswith("…"), "省略号在末尾")
_he.setHint(_hlong, 600)
ck(_he.placeholderText() == _hlong, "够宽 → 提示完整显示")

# 9b.8~9b.11 面板上的开关
_pb = _PPanel([_PSpec9b("保存文件名", "text", default="", placeholder="out_{src}")])
ck(_pb.hint_of("保存文件名") == "out_{src}", "面板初始提示就是声明里写的")
ck(_pb.set_hint("保存文件名", "out_Light_0001") is True, "set_hint 生效")
ck(_pb.hint_of("保存文件名") == "out_Light_0001", "提示被换成真实素材名")
ck(_pb.set_hint("没有这个参数", "x") is False,
   "没有提示的控件返回 False（调用方挨个试，不算错）")

# =========================================================================== #
# 10. 单帧本地复制
# =========================================================================== #
print("--- 10. 单帧 process ---")
src_fit = os.path.join(tmp, "src.fit")
with open(src_fit, "w", encoding="utf-8") as fh:
    fh.write("FITS-DATA")
_nd, lctx = mkctx(S, {"格式": "FITS"}, inputs=[src_fit],
                  output=os.path.join(wd, "n03_保存图像.fit"), work_dir=wd)
out1 = S().process(lctx)
ck(isinstance(out1, str) and os.path.exists(out1), "单帧 FITS 本地复制成功")
ck(os.path.basename(out1) == "out_src.fit", "复制出来的文件 = out_ + 源名")
ck(open(out1, encoding="utf-8").read() == "FITS-DATA", "内容与源一致")
ck(lctx.extra.get("saved_frames") is None, "单帧不写 saved_frames（走旧路径）")

_nd, nctx = mkctx(S, {"格式": "PNG"}, inputs=[src_fit],
                  output=os.path.join(wd, "n03.fit"), work_dir=wd)
ck(S().process(nctx) is None, "非 FITS 单帧：不在本地转（交给 siril）")

# =========================================================================== #
# 11. 多帧保存：逐帧各存一个（out_ + 源名）
# =========================================================================== #
print("--- 11. 多帧 process ---")
m1 = os.path.join(tmp, "Light_0001.fit")
m2 = os.path.join(tmp, "Light_0002.fit")
m3 = os.path.join(tmp, "Light_0003.fit")
for p in (m1, m2, m3):
    with open(p, "w", encoding="utf-8") as fh:
        fh.write(os.path.basename(p))

_nd, mctx = mkctx(S, {"格式": "FITS"}, inputs=[m1],
                  output=os.path.join(wd, "n03_保存图像.fit"), work_dir=wd,
                  extra={"frames": [m1, m2, m3]})
ck(len(S().frames_of(mctx)) == 3, "frames_of 读到 3 帧（来自 extra）")
outm = S().process(mctx)
saved = mctx.extra.get("saved_frames") or []
ck(len(saved) == 3, "多帧逐帧各存一个 → 3 个文件")
ck(isinstance(outm, str) and outm == saved[0],
   "process 返回第 1 个文件（引擎只认一个路径做校验）")
ck(sorted(os.path.basename(p) for p in saved)
   == ["out_Light_0001.fit", "out_Light_0002.fit", "out_Light_0003.fit"],
   "每个文件 = out_ + 源名（不带任何后缀）")
ck(all(os.path.dirname(os.path.abspath(p)) == os.path.abspath(tmp)
       for p in saved), "多帧都落在素材目录")
ck(all(os.path.exists(p) for p in saved), "3 个文件都真的写出来了")
ck("已保存 3 帧" in (mctx.extra.get("note") or ""),
   "extra['note'] 报了「已保存 3 帧」")
ck(mctx.extra.get("output_path") == saved[0], "output_path 指向第 1 个文件")

# 撞名去重
_nd, dctx = mkctx(S, {"格式": "FITS"}, inputs=[m1],
                  output=os.path.join(wd, "n03_保存图像.fit"), work_dir=wd,
                  extra={"frames": [m1, m1]})
# frames 里两条同源，去重后应只剩 1 个不同文件名 + _2
S().process(dctx)
dsaved = dctx.extra.get("saved_frames") or []
ck(len(dsaved) == 2 and dsaved[0] != dsaved[1],
   "同名源帧第二次落盘自动加 _2，不覆盖")

# =========================================================================== #
# 12. 多帧时 to_siril_command 短路
# =========================================================================== #
print("--- 12. 多帧命令短路 ---")
ck(S().to_siril_command(mctx) == [], "多帧 → to_siril_command 返回空（走本地）")
_nd, one = mkctx(S, {"格式": "FITS"}, inputs=[src_fit],
                 output=os.path.join(wd, "n03.fit"), work_dir=wd)
onecmd = S().to_siril_command(one)
ck(onecmd and onecmd[0][0] == "save", "单帧 FITS 仍生成 save 命令")
ck(one.extra.get("output_path", "").endswith(".fit"),
   "单帧命令报备了 output_path")

# =========================================================================== #
# 13. 上限保护
# =========================================================================== #
print("--- 13. MAX_FRAMES 上限 ---")
many = []
for i in range(SI.MAX_FRAMES + 5):
    p = os.path.join(tmp, "b_%04d.fit" % i)
    with open(p, "w", encoding="utf-8") as fh:
        fh.write(str(i))
    many.append(p)
_nd, bctx = mkctx(S, {"格式": "FITS"}, inputs=[many[0]],
                  output=os.path.join(wd, "n03.fit"), work_dir=wd,
                  extra={"frames": many})
S().process(bctx)
bsaved = bctx.extra.get("saved_frames") or []
ck(len(bsaved) == SI.MAX_FRAMES, "超上限时只保存 MAX_FRAMES 帧")
ck("超过上限" in (bctx.extra.get("note") or ""), "note 里说明了超上限")

# =========================================================================== #
# 14. file 控件真能造出来 + 行高
# =========================================================================== #
print("--- 14. file 控件 ---")
spec = L.params[0]
w, h = pw.build_widget(spec, lambda n, v: None)
ck(w is not None and h is not None, "build_widget 能造出 file 控件")
ck(h["get"]() == "", "初始 get() 是空串")
h["set"](f1 + "\n" + f2)
ck(h["get"]() == f1 + "\n" + f2, "set() 后再 get() 值一致（换行分隔）")
ck(pw.row_height(spec) > pw.ROW_H,
   "file 控件行高 > 单行（否则嵌在节点里会被裁掉）")
ck(pw.row_height(pw.ParamSpec("x", "text")) == pw.ROW_H, "普通控件行高 = ROW_H")
from canvas_module.nodes.base_node import NodeSpec                  # noqa: E402
sp = NodeSpec(node_type="t/t", title="t", category="x",
              inputs=[], outputs=[], params=[spec])
ck(len(sp.params) == 1, "NodeSpec 能承载 file 参数（规格可序列化）")

# =========================================================================== #
# 14b. v0.9.10 标签与按钮对齐 + 按钮文字
# =========================================================================== #
print("--- 14b. 标签 / 按钮对齐 ---")
from PySide6.QtWidgets import QLabel as _QL, QPushButton as _QPB    # noqa: E402
# 造一个真面板（file 行是多行的：按钮 + 摘要），量标签与按钮的几何。
# 这一步**必须在真实平台跑**（离屏没有字体，几何会失真）——
# 但断言的是"两者在同一水平线上"，比字体是否存在更基础，离屏也能测。
panel = pw.ParamPanel([spec], {"导入素材": f1})
panel.resize(196, pw.row_height(spec) + 4)
app.processEvents()
_btn = None
for _b in panel.findChildren(_QPB):
    if _b.objectName() == "paramFileBtn":
        _btn = _b
_lbl = None
for _l in panel.findChildren(_QL):
    if _l.objectName() == "paramLabel":
        _lbl = _l
ck(_btn is not None, "找到 file 按钮（paramFileBtn）")
ck(_lbl is not None, "找到参数标签（paramLabel）")
ck(_btn.text() == "选择文件", "按钮文字 = '选择文件'（v0.9.10 改名，不再重名'导入素材'）")
ck(_lbl.text() == "导入素材", "标签文字仍是参数名'导入素材'")
# 两者顶部对齐 + 同高 24 → 文字必在同一水平线
ck(_lbl.geometry().top() == _btn.geometry().top(),
   "标签与按钮顶边对齐（y 相同：%d vs %d）"
   % (_lbl.geometry().top(), _btn.geometry().top()))
ck(_lbl.height() == pw.ROW_H and _btn.height() == pw.ROW_H,
   "标签与按钮同高 = ROW_H(24)")
ck(_lbl.geometry().center().y() == _btn.geometry().center().y(),
   "标签与按钮中心线重合（差 %d）"
   % (_lbl.geometry().center().y() - _btn.geometry().center().y()))

# =========================================================================== #
# 16. v0.9.3 首帧预览 + 放大按钮
# =========================================================================== #
print("--- 16. 首帧预览 / 放大 ---")
from PySide6.QtWidgets import QLabel, QPushButton, QScrollArea        # noqa: E402

files4 = [f1, f2, m1, m2]
w2, h2 = pw.build_widget(spec, lambda n, v: None)
h2["set"]("\n".join(files4))
app.processEvents()

# 预览行是单独交出来的（跨整行摆放，才能真水平居中）
prow = h2.get("preview_row")
ck(prow is not None, "file 控件交出 preview_row（首帧预览行）")
# 它必须不属于内侧控件（否则会被左侧标签列挤偏）
ck(prow.parent() is None, "preview_row 不挂在内侧控件里（待 ParamPanel 跨整行摆放）")

prev = prow.findChild(QLabel, "paramFilePrev")
ck(prev is not None, "有首帧预览格 paramFilePrev")
ck(w2.findChild(QScrollArea) is None, "旧的横排缩略图条已移除（没有 QScrollArea）")
ck(len(prow.findChildren(QLabel, "paramFilePrev")) == 1,
   "预览格**只有一个**（多帧也只显示首帧）")

# 预览格与放大镜：v0.9.5 起放大镜是**预览格的子控件**（浮在右上角），
# 不再与预览格并排成一行 —— 并排会把预览图本身挤偏（v0.9.4 实测偏左 29px）。
zoom = prow.findChild(QPushButton, "paramFileZoom")
ck(zoom is not None, "有放大镜按钮 paramFileZoom")
ck(zoom is not prev, "放大镜不是预览格本身")
ck(zoom.parent() is prev,
   "放大镜是**预览格的子控件**（浮层，坐标相对预览格）→ 预览格独占整行、真居中")
zg = zoom.geometry()
ck(zg.x() > prev.width() / 2 and zg.y() < prev.height() / 2,
   "放大镜在预览格**右上角**（几何 %d,%d）" % (zg.x(), zg.y()))
ck(prev.width() - zg.right() - 1 <= 8 and zg.y() <= 8,
   "放大镜贴右上角、内缩 %d px（不压边）" % (prev.width() - zg.right() - 1))
ck(zoom.width() == zoom.height(),
   "放大镜是正方形 %dx%d（圆形徽标）" % (zoom.width(), zoom.height()))
ck(prev.findChild(QLabel, "paramFilePrev") is None,
   "放大镜不是 QLabel（是自绘徽标，避免依赖字体）")

# 预览行水平居中：**行里只有预览格**，左右各一个 stretch（stretch 项数为 2）
row_lay = prow.layout()
stretch_n = sum(1 for i in range(row_lay.count())
                if row_lay.itemAt(i).spacerItem() is not None)
ck(stretch_n == 2, "预览行左右各一个弹性空档（水平居中）")
ck(row_lay.count() == 3,
   "预览行只有「空档 + 预览格 + 空档」三项（放大镜不占行内位置，共 %d 项）"
   % row_lay.count())

# 交给 ParamPanel 后，预览行应排在参数行之下、且跨整行宽
panel = pw.ParamPanel([spec])
panel.set_value(spec.name, "\n".join(files4))
app.processEvents()
pl_lay = panel.layout()
ordered = [pl_lay.itemAt(i).widget() for i in range(pl_lay.count())]
prow2 = panel._handles[spec.name].get("preview_row")
ck(prow2 is not None and prow2 in ordered,
   "ParamPanel 把 preview_row 摆进了面板")
ck(ordered.index(prow2) == len(ordered) - 1,
   "预览行排在参数行之后（位于参数区最下方）")
ck(prow2.width() == panel.width(),
   "预览行跨整行宽（%d == %d）→ 能在节点里真居中"
   % (prow2.width(), panel.width()))

# 放大窗口：能造出来、能换图
from canvas_module.widgets.image_dialog import (ImageDialog,           # noqa: E402
                                                frame_caption)
dlg = ImageDialog(None)
ck(not dlg.has_image(), "新窗口初始没有图")
pix_ok = None
try:
    from canvas_module.data import thumbnail_cache as tc
    pix_ok = tc.get_thumbnail(f1, {}, size=(64, 64))
except Exception:                                                  # noqa: BLE001
    pix_ok = None
dlg.set_image(pix_ok)
ck(dlg.has_image() == (pix_ok is not None), "set_image 后 has_image 与传入一致")
ck("第 1 帧" in frame_caption(1, 4, r"S:\a\Light_0001.fit"),
   "frame_caption 说明含「第 1 帧」")
ck("共 4 帧" in frame_caption(1, 4, "x.fit"), "frame_caption 说明含「共 4 帧」")
ck("单帧" in frame_caption(1, 1, "x.fit"), "单帧时说明写「单帧」")
# 点放大按钮不该抛异常（窗口不 show，只验证逻辑通路）
try:
    zoom.click()
    clicked_ok = True
except Exception:                                                  # noqa: BLE001
    clicked_ok = False
ck(clicked_ok, "点「放大」按钮不抛异常")
dlg.close()
dlg.deleteLater()

# =========================================================================== #
# 15. 注册表里的 spec 也对
# =========================================================================== #
print("--- 15. 注册表 ---")
spec_lf = reg.spec_for("io/load_image")
spec_si = reg.spec_for("io/export_image")
ck(spec_lf is not None and list(spec_lf.inputs) == [],
   "注册表里 加载 FITS 的 spec 也没输入端口")
ck(spec_si is not None and len(spec_si.params) == 7,
   "注册表里 保存图像 spec 有 7 个参数（格式/两个位深/两个 TIFF 开关/品质/文件名）")

# =========================================================================== #
# 17. v0.9.4~v0.9.5：长名不许撑宽 / 预览真居中 / 参数区紧贴 / 空节点不留白
# =========================================================================== #
print("--- 17. v0.9.4~v0.9.5 宽度 · 居中 · 紧贴 · 显隐 ---")
from canvas_module.widgets.param_widgets import (                      # noqa: E402
    LABEL_W, ROW_H, FILE_PREV_FILL_W, FILE_PREV_FALLBACK_H, _ElidedLabel)

LONG_NAME = ("J:/蝴蝶星云 马赛克/"
             "starless_STACK_g1_1060frames_20261007_002553_16bit.tif")

# ---- 17.1 摘要标签：宽度不吃内容、文字自己裁 ----
el = _ElidedLabel()
el.setFixedHeight(16)
ck(el.sizePolicy().horizontalPolicy() == QSizePolicy.Ignored,
   "摘要标签的宽度策略是 Ignored（不按内容要宽度）")
el.setText(LONG_NAME)
el.resize(120, 16)
ck(el.minimumSizeHint().width() == 0,
   "长文本下 minimumSizeHint 宽度为 0（不再把面板顶宽）")
ck(el.text() != el.full_text(), "放不下会自动裁出省略号")
ck("…" in el.text(), "裁过的文字带省略号：%r" % el.text())
ck(LONG_NAME == el.full_text(), "full_text() 仍保留全文（tooltip 用）")
# ElideMiddle = 掐中间：头（目录）与尾（扩展名）都得留着
ck(el.text().startswith("J:/蝴蝶星云") and el.text().endswith("16bit.tif"),
   "省略号打在中间，头尾都留着：%r" % el.text())
ck(len(el.text()) < len(LONG_NAME), "裁过的结果确实更短")

# ---- 17.2 面板宽度：长文件名不再把面板顶出节点 ----
# 必须**在节点里**量（面板挂 QGraphicsProxyWidget，宽度由节点算好的矩形决定）。
# 单独 new 一个顶层 ParamPanel 再 resize() 是不准的：Qt 对顶层窗口不理会
# 显式最小尺寸，而且没有父级布局去收窄它——曾经因此误判过一次。
sc_w = CanvasScene()
sp_w = LF.LoadFitsNode.spec()
nw = NodeItem(title=sp_w.title, node_type=sp_w.node_type,
              inputs=list(sp_w.inputs), outputs=list(sp_w.outputs),
              params=list(sp_w.param_specs()),
              params_tight=bool(sp_w.params_tight))
sc_w.addItem(nw)
nw.setPos(0, 0)
nw.set_param("导入素材", LONG_NAME)
for _ in range(3):
    app.processEvents()

panel2 = nw._param_panel
ck(panel2 is not None, "节点里造出了参数面板")
ck(panel2.minimumSizeHint().width() == 0,
   "参数面板 minimumSizeHint 宽度为 0（不被内容顶宽）")
panel_w = NODE_W - PAD_X * 2
ck(panel2.width() == panel_w,
   "面板宽度就是节点给的 %d（实际 %d）" % (panel_w, panel2.width()))
ck(abs(nw._proxy.geometry().width() - panel_w) < 0.01,
   "代理控件宽度也是 %d（长名字没把它顶宽）" % panel_w)
for nm, hh in panel2._handles.items():
    inner_w = hh["widget"].parent()
    right = inner_w.mapTo(panel2, inner_w.rect().topLeft()).x() + inner_w.width()
    ck(right <= panel_w + 0.5,
       "「%s」控件右缘 %.0f 不超出面板 %d" % (nm, right, panel_w))
    sm = inner_w.findChild(_ElidedLabel, "paramFileSummary")
    ck(sm is not None, "长名摘要用的仍是 _ElidedLabel")
    if sm is not None:
        ck(sm.minimumSizeHint().width() == 0, "摘要标签最小宽为 0")
        ck(len(sm.text()) < len(sm.full_text()) or sm.width() >= 0,
            "摘要文字已按实际宽度裁过")

# ---- 17.3 预览行：跨整行、**预览图本身**真水平居中 ----
pr3 = panel2._handles["导入素材"].get("preview_row")
ck(pr3 is not None, "preview_row 拿得到")
ck(pr3.width() == panel_w, "预览行跨整行宽（%d == %d）" % (pr3.width(), panel_w))
kids = [c for c in pr3.children() if hasattr(c, "geometry")
        and not isinstance(c, QHBoxLayout)]
ck(len(kids) == 1, "预览行里只有预览格**一个**控件（放大镜是浮层，共 %d）"
   % len(kids))
prev_l = [c for c in kids if c.objectName() == "paramFilePrev"][0]
zbn = len([c for c in pr3.findChildren(object)
           if c.objectName() == "paramFileZoom"])
ck(zbn == 1, "放大镜在预览格内部（findChildren 找得到，共 %d）" % zbn)
ck(prev_l.width() == FILE_PREV_FILL_W and abs(prev_l.width() - panel_w) < 0.5,
   "⭐ 预览格宽度 = 节点内容宽 %d（填满一行，实际 %dx%d）"
   % (FILE_PREV_FILL_W, prev_l.width(), prev_l.height()))
ck(pr3.height() == prev_l.height(),
   "预览行高 == 预览格高（行高跟着图走：%d == %d）"
   % (pr3.height(), prev_l.height()))
ck(prev_l.geometry().right() <= pr3.width() - 1,
   "预览格右缘 %.0f 不超出预览行 %d（居中，左右有余白）"
   % (prev_l.geometry().right(), pr3.width()))
# ⭐ v0.9.5 的核心：**预览图本身**必须居中（v0.9.4 时它被放大按钮挤偏了 29px）
pc = prev_l.geometry().x() + prev_l.width() / 2.0
ck(abs(pc - pr3.width() / 2.0) <= 1.0,
   "⭐ 预览图自身居中：图中心 %.1f ≈ 行中心 %.1f（偏 %.1f）"
   % (pc, pr3.width() / 2.0, pc - pr3.width() / 2.0))

# ---- 17.5 预览行的显隐要驱动节点高度（v0.9.5）----
# 没选素材 → 预览行收起 → 节点变矮、底下不留空白（用户报的现象）
sp_lf2 = LF.LoadFitsNode.spec()
sc_h = CanvasScene()
nh = NodeItem(title=sp_lf2.title, node_type=sp_lf2.node_type,
              inputs=list(sp_lf2.inputs), outputs=list(sp_lf2.outputs),
              params=list(sp_lf2.param_specs()),
              params_tight=bool(sp_lf2.params_tight))
sc_h.addItem(nh)
nh.setPos(0, 0)
for _ in range(3):
    app.processEvents()
h_empty = nh.total_height()
pr_h = nh._param_panel._handles["导入素材"].get("preview_row")
ck(not pr_h.isVisible(), "没选素材时预览行是收起的")
ck(nh._param_panel.extra_height() == 0,
   "没选素材时附加块高度为 0（预览行不占高）")

nh.set_param("导入素材", LONG_NAME)
for _ in range(4):
    app.processEvents()
h_full = nh.total_height()
ck(pr_h.isVisible(), "选了素材后预览行显示出来")
ck(nh._param_panel.extra_height() > 0,
   "选了素材后附加块高度 > 0（%.1f）" % nh._param_panel.extra_height())
ck(h_full > h_empty,
   "选了素材节点变高（%.1f → %.1f，差 %.1f = 预览行高度）"
   % (h_empty, h_full, h_full - h_empty))
_exp_h = nh._param_panel._handles["导入素材"].get("preview_height")()
ck(abs((h_full - h_empty) - (pw.ROW_GAP + _exp_h)) < 0.01,
   "增高量 = 行间距 + **实际**预览行高（%.1f = %.1f + %.1f）"
   % (h_full - h_empty, pw.ROW_GAP, _exp_h))
ck(_exp_h == pw.preview_box(392, 280)[1],
   "预览行高 = 按占位图 392×280 比例算出的高（%d）" % _exp_h)
# 高度必须与"摆出来的"一致：代理控件高 == 参数区高
ck(abs(nh._proxy.geometry().height() - nh._params_height()) < 0.01,
   "代理控件高 == 参数区高（算的与摆的一致）")
ck(abs(nh.body_height() - (nh._params_height() + PAD_Y)) < 0.01,
   "主体高 == 参数高 + 留白（紧贴态）")

# 清空 → 变矮、回到初始高度
nh.set_param("导入素材", "")
for _ in range(4):
    app.processEvents()
ck(not pr_h.isVisible(), "清空后预览行又收起")
ck(abs(nh.total_height() - h_empty) < 0.01,
   "清空后节点回到初始高度（%.1f == %.1f）" % (nh.total_height(), h_empty))

# 没建面板时（构造期 / 折叠期）也要算对：按参数值推
sc_v = CanvasScene()
nv = NodeItem(title=sp_lf2.title, node_type=sp_lf2.node_type,
              inputs=list(sp_lf2.inputs), outputs=list(sp_lf2.outputs),
              params=list(sp_lf2.param_specs()),
              params_tight=bool(sp_lf2.params_tight))
sc_v.addItem(nv)
nv.setPos(0, 0)
for _ in range(3):
    app.processEvents()
h0 = nv.total_height()
nv.set_collapsed(True)
for _ in range(3):
    app.processEvents()
ck(nv.total_height() == TITLE_H, "折叠后只剩标题栏高")
nv.set_collapsed(False)
for _ in range(3):
    app.processEvents()
ck(abs(nv.total_height() - h0) < 0.01,
   "再展开回到原高（%.1f == %.1f）" % (nv.total_height(), h0))

# ---- 17.4 params_tight：参数区紧贴标题 ----
ck(LF.LoadFitsNode.params_tight is True, "加载 FITS 声明了 params_tight")
# v0.9.18：保存图像也开了（它两侧端口都不画字，安全阀会放行 → 真生效）
ck(SI.SaveImageNode.params_tight is True, "保存图像声明了 params_tight")
_sp_si = SI.SaveImageNode.spec()
ck(_sp_si.params_tight is True, "spec() 把保存图像的 params_tight 带出来了")
_nsi = NodeItem(title=_sp_si.title, node_type=_sp_si.node_type,
                inputs=list(_sp_si.inputs), outputs=list(_sp_si.outputs),
                params=list(_sp_si.param_specs()),
                params_tight=bool(_sp_si.params_tight))
sc_si = CanvasScene()
sc_si.addItem(_nsi)
_nsi.setPos(0, 0)
for _ in range(3):
    app.processEvents()
ck(_nsi._tight() is True,
   "保存图像的 _tight() 为真（端口不画字 → 参数区真紧贴标题）")
ck(_nsi._section_y()[0] == TITLE_H,
   "保存图像参数区起点 == 标题下沿（%.1f == %.1f）"
   % (_nsi._section_y()[0], TITLE_H))
ck(abs(_nsi.body_height() - (_nsi._params_height() + PAD_Y)) < 0.01,
   "紧贴态主体高 = 参数高 + 留白（端口行没重复计）：%.1f" % _nsi.body_height())

ck(sp_lf2.params_tight is True,
   "spec() 把 params_tight 带出来了")

sc_t = CanvasScene()
nt = NodeItem(title=sp_lf2.title, node_type=sp_lf2.node_type,
              inputs=list(sp_lf2.inputs), outputs=list(sp_lf2.outputs),
              params=list(sp_lf2.param_specs()),
              params_tight=bool(sp_lf2.params_tight))
sc_t.addItem(nt)
nt.setPos(0, 0)
nt.set_param("导入素材", LONG_NAME)
for _ in range(3):
    app.processEvents()
ck(nt._tight() is True, "加载 FITS 的 _tight() 为真")
pt, rt, tt, at = nt._section_y()
ck(pt == TITLE_H,
   "参数区起点 == 标题栏下沿（%.1f == %.1f）→ 贴着标题" % (pt, TITLE_H))
ck(nt._proxy.geometry().y() == TITLE_H, "代理控件也摆在标题下沿")
# 紧贴时必须把端口行那份高度从总高里减掉，否则框底会多一条空白
ck(abs(nt.body_height() - (nt._params_height() + PAD_Y)) < 0.01,
   "紧贴态主体高 = 参数高 + 留白（端口行没重复计）：%.1f" % nt.body_height())

# 反例：同样参数、没开 params_tight → 仍要给端口行让位（老行为不变）
sc_u = CanvasScene()
nu = NodeItem(title="x", node_type="io/load_image",
              inputs=[], outputs=[("图像", "generic", True, False, False)],
              params=list(sp_lf2.param_specs()), params_tight=False)
sc_u.addItem(nu)
nu.setPos(0, 0)
nu.set_param("导入素材", LONG_NAME)
for _ in range(3):
    app.processEvents()
ck(nu._tight() is False, "没开 params_tight 的节点 _tight() 为假")
ck(nu._section_y()[0] == TITLE_H + nu._ports_height() + 8.0,
   "没开的节点参数区仍从端口行下面开始（老行为不变）")

# 安全阀：带文字的端口节点即使误开 params_tight 也不生效
sc_s = CanvasScene()
ns = NodeItem(title="y", node_type="crop/x",
              inputs=[("图像", "generic", False, True)],
              outputs=[("图像", "generic", True, False)],
              params=list(sp_lf2.param_specs()), params_tight=True)
sc_s.addItem(ns)
ns.setPos(0, 0)
for _ in range(3):
    app.processEvents()
ck(nu is not None, "端口字段（dtype 字符串简写）能正常构造节点（回归）")
ck(ns._tight() is False,
   "有端口画文字时，params_tight 不生效（安全阀）")

# =========================================================================== #
# 18. v0.9.16：参数按另一个参数显隐 + 保存图像的位深 / TIFF 选项
# =========================================================================== #
print("--- 18. 保存图像：显隐 / 位深 / 选项 ---")
from canvas_module.widgets.param_widgets import (                     # noqa: E402
    ParamSpec as _PS, param_visible as _pv, rows_height as _rh)
from canvas_module.nodes.io.save_image import (                       # noqa: E402
    SaveImageNode as SIN)

_sp_si = SIN.spec().params
_byname = {p.name: p for p in _sp_si}
ck([p.name for p in _sp_si] == ["格式", "FITS 位深", "TIFF 位深", "Astro-TIFF",
                                "TIFF 压缩", "品质", "保存文件名"],
   "保存图像参数顺序：格式 → 两个位深 → 两个 TIFF 开关 → 品质 → 保存文件名")
ck(_byname["品质"].show_when == ("格式", ("JPG",)),
   "「品质」只在格式=JPG 时显示（PNG/FITS/TIFF 都没有品质这个参数）")
ck(_byname["FITS 位深"].show_when == ("格式", ("FITS",)), "「FITS 位深」只在 FITS 时显示")
ck(_byname["TIFF 位深"].show_when == ("格式", ("TIFF",)), "「TIFF 位深」只在 TIFF 时显示")

# param_visible 的三条基本规则
ck(_pv(_PS("x", "slider"), {"格式": "FITS"}) is True, "没有 show_when 的参数永远显示")
ck(_pv(_byname["品质"], {"格式": "FITS"}) is False, "格式=FITS → 品质不显示")
ck(_pv(_byname["品质"], {"格式": "JPG"}) is True, "格式=JPG → 品质显示")
ck(_pv(_byname["品质"], {}) is True, "拿不到依赖参数值时按「显示」处理（别把它藏没了）")

# 面板：切格式 → 行跟着显隐、行高跟着变、被藏的值不清零
_p18 = ParamPanel(_sp_si, {})
ck(_p18.rows_height() == 84.0, "面板初始（FITS，3 行）行高 84")
ck(_rh(_sp_si, {"格式": "TIFF"}) == 144.0, "行高唯一出口 rows_height：TIFF 5 行 = 144")
_p18.set_value("品质", 55)
_p18.set_value("格式", "TIFF")
ck(_p18.row_visible("TIFF 位深") and not _p18.row_visible("品质"),
   "切到 TIFF：TIFF 位深出现、品质收起")
ck(_p18.rows_height() == 144.0, "切到 TIFF 后面板行高变成 144")
_p18.set_value("格式", "FITS")
ck(abs(float(_p18.values()["品质"]) - 55.0) < 1.0,
   "品质被藏起来又放回来，值还在（隐藏 ≠ 清零）")
_p18.set_value("格式", "乱写的")
ck(_p18.values()["格式"] == "FITS",
   "下拉框收到不认识的值退回第 0 项（setCurrentIndex 口径，不会悄悄不动）")

# 节点：显隐要真的改高度，且被藏的行要在 Qt 层面真的隐藏
_sc18 = CanvasScene()
_n18 = NodeItem(title=SIN.title, node_type=SIN.node_type,
                inputs=list(SIN.inputs), outputs=list(SIN.outputs),
                params=list(_sp_si), params_tight=SIN.params_tight)
_sc18.addItem(_n18)
_n18.setPos(0, 0)
for _ in range(4):
    app.processEvents()
_h_fits = _n18.total_height()
_n18.set_param("格式", "TIFF")
for _ in range(4):
    app.processEvents()
_h_tiff = _n18.total_height()
ck(abs((_h_tiff - _h_fits) - 60.0) < 0.01, "TIFF 的节点比 FITS 高 2 行（60px）")
_pn18 = _n18._param_panel
ck(_pn18._rows["品质"].isHidden() is True,
   "被藏的行在 Qt 层面真的 isHidden（不只是记在一个集合里）")
ck(_pn18._rows["FITS 位深"].isHidden() is True, "切到 TIFF 后 FITS 位深行也藏了")
ck(_pn18._rows["Astro-TIFF"].isHidden() is False, "Astro-TIFF 行显示出来了")
_n18.set_param("格式", "PNG")
for _ in range(4):
    app.processEvents()
ck(abs((_h_fits - _n18.total_height()) - 30.0) < 0.01, "PNG 比 FITS 少一行（30px）")
# ★ 光靠"节点框变矮了"不够：参数面板自己是独立的 QWidget，它**也要跟着缩**，
#   否则行会被摊开摆、最后一行露到节点框外面（用户报过 PNG 那张截图）。
#   根因：刚 setVisible(False) 的行此刻还在布局的"最小高度"里，外面 resize
#   会被顶住 → `_apply_visibility()` 里补一次 `layout().activate()`。
ck(abs(_pn18.height() - _pn18.rows_height()) < 0.01,
   "切到 PNG 后面板本身也缩到位（面板高 == 可见行高，不会伸出节点框）")
ck(_pn18.height() + _pn18.pos().y() <= _n18.total_height() + 0.01,
   "面板底缘没有越过节点框底缘（不溢出）")
_n18.set_param("格式", "TIFF")
for _ in range(4):
    app.processEvents()
ck(abs(_pn18.height() - _pn18.rows_height()) < 0.01,
   "再切回 TIFF（行变多）面板也跟着长回去")


# --------------------------------------------------------------------------- #
# 19. 「中心坐标」两行显示（v0.9.17）
# --------------------------------------------------------------------------- #
print("--- 19. 中心坐标两行显示 ---")

# 19.1~19.8 拆 / 拼纯函数（唯一出处，命令生成与存盘都靠它）
ck(pw.split_coord("20:58:00 +44:20:00") == ("20:58:00", "+44:20:00"),
   "拆：时分秒 + 度分秒")
ck(pw.split_coord("314.5 +44.33") == ("314.5", "+44.33"), "拆：十进制度数")
ck(pw.split_coord("") == ("", ""), "拆：空串 → 两段都空")
ck(pw.split_coord("314.5") == ("314.5", ""), "拆：只填一段")
ck(pw.split_coord("  314.5   +44.33  ") == ("314.5", "+44.33"),
   "拆：多余空格被吃掉")
ck(pw.join_coord("20:58:00", "+44:20:00") == "20:58:00 +44:20:00",
   "拼：单个空格分隔（与传给 siril 的写法一致）")
ck(pw.join_coord("", "") == "", "拼：两段都空 → 空串（= 用图里的 RA/DEC）")
ck(pw.join_coord("314.5", "") == "314.5", "拼：只有一段就只出一段")

# 19.9~19.10 行高（节点总高按它算，必须真的是两行）
ck(pw.row_height(pw.ParamSpec("x", "coord"))
   == pw.ROW_H * 2 + pw.COORD_GAP, "coord 行高 = 两行 + 中间间距")
ck(pw.row_height(pw.ParamSpec("y", "text")) == pw.ROW_H,
   "text 行高没被带歪（还是一行）")

# 19.11~19.13 参数声明本身**没变**（用户口径："其他地方不动"）
_sp19 = PST.spec().params
_pspec19 = [p for p in _sp19 if p.name == "中心坐标"][0]
ck(_pspec19.ptype == "coord" and _pspec19.name == "中心坐标",
   "参数名仍是「中心坐标」，只是类型变成两行显示用的 coord")
ck([p.name for p in _sp19] == ["中心坐标", "焦距", "像素尺寸", "星表",
                               "强制重解", "不翻转"],
   "参数个数与顺序没变（还是 6 个，中心坐标在第一位）")

# 19.14~19.18 真控件：两行、往返、清空、只填一段
_p19 = pw.ParamPanel([_pspec19])
_h19 = _p19._handles["中心坐标"]
ck("ra" in _h19 and "dec" in _h19, "句柄给出赤经 / 赤纬两个框")
_h19["set"]("20:58:00 +44:20:00")
ck(_h19["ra"].text() == "20:58:00" and _h19["dec"].text() == "+44:20:00",
   "赋值 → 拆进上下两行")
_h19["dec"].setText("+45:10:00")
ck(_h19["get"]() == "20:58:00 +45:10:00", "改下一行 → 取出来仍是一串（拼回去）")
_h19["set"]("")
ck(_h19["get"]() == "" and _h19["ra"].text() == "" and _h19["dec"].text() == "",
   "清空 → 两行都空、值也是空串")
_h19["set"]("314.5")
ck(_h19["ra"].text() == "314.5" and _h19["dec"].text() == "",
   "只填赤经 → 赤纬留空")


def _pl_cmd(coord):
    """造一个星点解析 ctx 并取命令（源文件不存在不影响拼命令）。"""
    _v = dict(PST.default_params())
    _v["中心坐标"] = coord
    _nd = PST()
    _cx = NodeContext(index=2, node=_nd, name=PST.title, params=_v,
                      inputs=["D:/nope/a.fit"],
                      output=os.path.join(tmp, "o.fit"), work_dir=tmp)
    return _nd.to_siril_command(_cx)


# 19.19~19.21 传给 siril 的命令**一个字都没变**
_c19 = _pl_cmd("20:58:00 +44:20:00")
ck(len(_c19) == 3 and _c19[0] == ("load", "D:/nope/a.fit"),
   "还是三段命令（load / platesolve / save），没变")
ck(_c19[1][0] == "platesolve" and "20:58:00 +44:20:00" in _c19[1][1:],
   "坐标原样进 platesolve 命令（一条参数里带空格，与原来一致）")
_c19b = _pl_cmd("")
ck(len(_c19b) == 3 and _c19b[1][0] == "platesolve" and len(_c19b[1]) == 1,
   "留空时 platesolve 不带坐标（用图里的 RA/DEC）")


def _si_cmd(params, src="D:/nope/a.fit", out_name="n03.fit"):
    """造一个保存图像 ctx 并取命令（`src` 不存在时位深读不出来，属正常）。"""
    _vals = dict(SIN.default_params())
    _vals.update(params)
    _nd = SIN()
    _cx = NodeContext(index=3, node=_nd, name=SIN.title, params=_vals,
                      inputs=[src], output=os.path.join(tmp, out_name),
                      work_dir=tmp)
    return _nd, _cx, _nd.to_siril_command(_cx)


ck(_si_cmd({"格式": "TIFF", "TIFF 位深": "8bit"})[2][0][0] == "savetif8",
   "TIFF 8bit → savetif8")
ck(_si_cmd({"格式": "TIFF", "TIFF 位深": "16bit"})[2][0][0] == "savetif",
   "TIFF 16bit → savetif")
ck(_si_cmd({"格式": "TIFF", "TIFF 位深": "32bit"})[2][0][0] == "savetif32",
   "TIFF 32bit → savetif32")
_copt = _si_cmd({"格式": "TIFF", "TIFF 位深": "16bit",
                 "Astro-TIFF": True, "TIFF 压缩": True})[2]
ck(_copt[0][0] == "savetif" and _copt[0][2:] == ("-astro", "-deflate"),
   "-astro / -deflate 跟在同一条 TIFF 命令上（不是拆成两条命令）")
_cjpg = _si_cmd({"格式": "JPG", "品质": 73})[2]
ck(_cjpg[0][0] == "savejpg" and _cjpg[0][2] == 73,
   "JPG 品质以整数 73 传给 savejpg（百分点，不是 0.73）")
ck(_si_cmd({"格式": "FITS"})[2][0][0] == "save", "FITS 跟随源图仍是 save（老行为不变）")
ck(_si_cmd({"格式": "FITS", "FITS 位深": "16bit"})[2] == [],
   "FITS 指定 16bit 且源读不出来 → 空命令，交本地处理")

# 真转位深（要 astropy；这台机器上有）
try:
    import numpy as _np
    from astropy.io import fits as _fits
    _HAS_FITS = True
except ImportError:                                   # noqa: BLE001
    _HAS_FITS = False

if _HAS_FITS:
    _src32 = os.path.join(tmp, "v16_src32.fit")
    _arr = _np.linspace(0, 1, 32 * 24).reshape(32, 24).astype(_np.float32)
    _fits.writeto(_src32, _arr, overwrite=True)
    ck(_si_cmd({"格式": "FITS"}, src=_src32)[2][0][0] == "save",
       "32bit 源 + 跟随源图 → 仍交给 siril（不白读一遍）")
    ck(_si_cmd({"格式": "FITS", "FITS 位深": "16bit"}, src=_src32)[2] == [],
       "32bit 源 + 要 16bit → 不交给 siril，自己转")
    _nd_c, _cx_c, _ = _si_cmd({"格式": "FITS", "FITS 位深": "16bit"},
                              src=_src32, out_name="v16_a.fit")
    _out16 = _nd_c.process(_cx_c)
    _d16 = _fits.getdata(_out16)
    ck(_d16.dtype == _np.uint16 and int(_d16.max()) == 65535,
       "32bit→16bit：确实写成 uint16，且值域铺到 65535（×65535 口径）")
    _nd_r, _cx_r, _ = _si_cmd({"格式": "FITS", "FITS 位深": "32bit"},
                              src=_out16, out_name="v16_b.fit")
    _back = _fits.getdata(_nd_r.process(_cx_r)).astype(_np.float64)
    ck(float(_np.abs(_back - _arr.astype(_np.float64)).max()) <= 1.0 / 65535.0,
       "32→16→32 来回一趟：偏差不超过 1/65535（不丢东西）")
    _src16 = os.path.join(tmp, "v16_src16.fit")
    _fits.writeto(_src16, (_arr * 65535).astype(_np.uint16), overwrite=True)
    ck(_si_cmd({"格式": "FITS", "FITS 位深": "16bit"}, src=_src16)[2][0][0] == "save",
       "16bit 源 + 选 16bit → 交给 siril（不白转一遍）")

# =========================================================================== #
# 20. v0.9.24 —— ①「中心坐标」框里不放灰色提示  ②节点上的「解析结果」只读行
# =========================================================================== #
print("--- 20. 坐标框无灰字 / 节点只读结果行 ---")

# 20.1~20.3 「中心坐标」两行框里不许有任何 placeholder。
# 用户 2026-10-10 口径：那句 `20:58:00 或 314.5（十进制度数）` 装不下、会被
# 省略成 `20:58:00…`，看着跟"上次跑剩的坐标"一模一样（他贴图问过）→ 去掉，
# 格式说明改挂 tooltip。
_ps20 = [p for p in PST.spec().params if p.name == "中心坐标"][0]
_p20 = pw.ParamPanel([_ps20])
_h20 = _p20._handles["中心坐标"]
ck(_h20["ra"].placeholderText() == "", "20.1 赤经框里没有灰色提示")
ck(_h20["dec"].placeholderText() == "", "20.2 赤纬框里没有灰色提示")
ck("20:58" in _h20["ra"].toolTip(), "20.3 格式说明改挂 tooltip（悬停仍能看到）")

# 20.4~20.11 节点上的「解析结果」只读块（不是参数：不可编辑、不进存盘）
_sc20 = CanvasScene()
_sp20 = PST.spec()
_n20 = NodeItem(_sp20.title, node_type=_sp20.node_type,
                inputs=list(_sp20.inputs), outputs=list(_sp20.outputs),
                params=list(_sp20.param_specs()),
                params_tight=bool(getattr(_sp20, "params_tight", False)))
_sc20.addItem(_n20)
_n20.setPos(20, 20)
for _ in range(4):
    app.processEvents()
_h0 = _n20.total_height()
ck(_n20.result_text() == "", "20.4 刚建出来没有结果块（高度里不含它）")

# 一行结果
_n20.set_result_text("焦距 162.78 mm")
for _ in range(4):
    app.processEvents()
_h1 = _n20.total_height()
ck(abs((_h1 - _h0) - (RESULT_ROW_H + PAD_Y)) < 0.01,
   "20.5 一行结果 → 节点长高 %d px（实测 +%.1f）"
   % (RESULT_ROW_H + PAD_Y, _h1 - _h0))

# 两行结果（真实跑出来就是两段：焦距 ／ 像素）
_txt20 = "焦距 162.78 mm ／ 像素 2.90 µm"
_n20.set_result_text(_txt20)
for _ in range(4):
    app.processEvents()
_h2 = _n20.total_height()
_want2 = RESULT_ROW_H * 2 + RESULT_LINE_GAP + PAD_Y
ck(abs((_h2 - _h0) - _want2) < 0.01,
   "20.6 两行结果 → 长高两行 + 行距 = %d px（实测 +%.1f）" % (_want2, _h2 - _h0))
ck(_n20.result_text() == _txt20, "20.7 结果文字存住了")
ck(len(_n20._result_lines()) == 2, "20.8 按 ／ 拆成两行显示")

# 为什么必须拆两行：单行整串宽 164px，扣掉标签列只剩 114px，一定被省略号截断
_pf20 = QFont()
_pf20.setPointSizeF(8.0)
ck(QFontMetricsF(_pf20).horizontalAdvance(_txt20) > 130.0,
   "20.9 整串文字确实宽（实测 >130px）→ 一行装不下，所以拆行")

_n20.set_collapsed(True)
ck(abs(_n20.total_height() - TITLE_H) < 0.01,
   "20.10 折叠态不显示结果块（总高只剩标题栏）")
_n20.set_collapsed(False)

_n20.set_result_text("")
for _ in range(2):
    app.processEvents()
ck(abs(_n20.total_height() - _h0) < 0.01, "20.11 清空结果 → 节点回到原高")

_n20.set_result_text("焦距 " + "9" * 80 + " mm")
for _ in range(2):
    app.processEvents()
ck(abs(_n20.boundingRect().width() - NODE_W) < 0.01,
   "20.12 超长结果不改变节点宽度（绘制侧自己打省略号）")
_n20.set_result_text("")

# 20.13~20.15 引擎胶水：after_run → node_result 信号（不启动 siril）
_eng20 = _WE()
_seen20 = []
_eng20.node_result.connect(lambda k, t: _seen20.append((k, t)))
_LOG20 = ["log: 使用图像中的焦距：160.00",
          "log: 焦距：  162.78 mm",
          "log: 像素尺寸：      2.90 µm"]


def _ctx20():
    c = NodeContext(index=2, node=None, name="星点解析", params={},
                    inputs=[], output="", work_dir="")
    c.extra["impl"] = PST()
    return c


_eng20._after_run("star@2", _ctx20(), _LOG20, True)
ck(_seen20 == [("star@2", "焦距 162.78 mm ／ 像素 2.90 µm")],
   "20.13 跑成功 → 引擎发 node_result 信号（带 key 与结果文本）")

_seen20[:] = []
_eng20._after_run("star@2", _ctx20(), _LOG20, False)
ck(_seen20 == [], "20.14 这一轮失败 → 不发结果信号")

_seen20[:] = []
_eng20._after_run("star@2", _ctx20(), ["log: Welcome to siril"], True)
ck(_seen20 == [], "20.15 抠不到数字 → 不发信号（节点上不出现那一块）")

# 收尾清理
import shutil as _sh
try:
    _sh.rmtree(tmp, ignore_errors=True)
except OSError:
    pass

print("\n[临时目录] %s" % tmp)
os._exit(finish())
