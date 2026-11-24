# -*- coding: utf-8 -*-
"""_selftest_3029_grid.py —— v3.0.29 8pt 栅格间距护栏（三层断言）。

背景：此前界面间距全是字面量，审计 244 处里 68 处（28%）不在 8pt 栅格上
（6 / 10 / 14 / 2 / 5 / 7 混着用）。v3.0.29 把所有间距收敛到 `ui_metrics.py`
的令牌表，界面代码不再写字面量。本测试分三层守住这个约定：

  A. 令牌层：刻度值合法、语义层级单调（接近性原则的量化表达）、
             控件高 + 行距 == 行节距 == 8 的倍数；
  B. 源码层：三个界面文件里不再出现「不在刻度上」的间距字面量
             （setSpacing / setContentsMargins / addSpacing 全扫）；
  C. 运行层：离屏构建详情页与进度浮层，实测
             （v3.1.26：统计跳过显式隐藏的控件 —— geometry 是陈旧值；被隐藏的
               表单行不占高度，由「纵向溢出 <= 60px」那条间接守住）
             · 页根内边距 == PAD_PAGE、框架间距 == FRAME_GAP
             · 卡片内边距 == PAD_CARD
             · 卡片横间距 == CARD_GAP、纵间距 == SECTION_GAP
             · 表单行节距 == ROW_PITCH（= 8×4）
             · 控件高 == CTRL_H、标签右缘成一条竖线、控件左缘成一条竖线
             · 浮层宽度 / 边距 / 内边距全部落在 8pt 刻度上

离屏运行（QT_QPA_PLATFORM=offscreen）：几何真实，配色假象不影响本测试。
"""
import atexit
import os
import re
import shutil
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
# v3.1.56：**隔离真实配置**。本用例要量「左右两列默认 2:1」，而用户拖过分隔条后
# `settings.json` 的 `ui.detail_split` 会落盘（本机实测 0.528 → 819/733），读到
# 真实配置就必然误报。用临时配置目录，量到的才是出厂默认值。
_CFG_TMP = tempfile.mkdtemp(prefix="astr_grid_cfg_")
os.environ.setdefault("ASTRO_FILTER_CONFIG_DIR", _CFG_TMP)
atexit.register(shutil.rmtree, _CFG_TMP, True)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import (QApplication, QLabel, QWidget, QScrollArea,  # noqa: E402
                               QLineEdit, QComboBox, QAbstractSpinBox)
from qfluentwidgets import CardWidget  # noqa: E402

import ui_metrics as M        # noqa: E402
import project_lib_qt as pl   # noqa: E402
import project_model as pm    # noqa: E402
import _srcio                 # noqa: E402  （模块源码读取：兼容单文件/包）

_ok = 0
_all = 0
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def chk(name, cond, detail=""):
    global _ok, _all
    _all += 1
    if cond:
        _ok += 1
        print("  ok %2d  %s" % (_all, name))
    else:
        print("  FAIL   %s   %s" % (name, detail))


# ===================================================================== #
# A. 令牌层
# ===================================================================== #
def test_tokens():
    print("\n-- A. 令牌层：刻度与语义层级 --")
    chk("UNIT == 8（8pt 主格）", M.UNIT == 8, "UNIT=%r" % M.UNIT)
    chk("HALF == 4（4pt 半格）", M.HALF == 4, "HALF=%r" % M.HALF)

    # 所有刻度值必须是 4 的倍数（半格对齐）
    bad = [v for v in M.SCALE if v % M.HALF != 0]
    chk("刻度值全部是 4 的倍数", not bad, "违规 %r" % bad)
    chk("刻度不含 8pt 之外的「随机值」",
        set(M.SCALE) == {0, 4, 8, 12, 16, 24, 32, 40}, "%r" % (M.SCALE,))

    chk("is_on_grid(0) 视为合规", M.is_on_grid(0))
    chk("is_on_grid(6) 判为不合规", not M.is_on_grid(6))
    chk("is_on_grid(10) 判为不合规", not M.is_on_grid(10))

    # 接近性原则：间距 = 关系强度，层级必须单调
    chk("INLINE_GAP(4) <= ROW_GAP(4)：行内不比行间疏", M.INLINE_GAP <= M.ROW_GAP)
    chk("TITLE_GAP(4) <= ROW_GAP(4)：标题与首行同属一卡", M.TITLE_GAP <= M.ROW_GAP)
    chk("ROW_GAP(4) < CARD_GAP(16)：卡内行成组", M.ROW_GAP < M.CARD_GAP)
    chk("ROW_GAP(4) < SECTION_GAP(12)：段内行成组", M.ROW_GAP < M.SECTION_GAP)
    chk("FRAME_GAP(8) < CARD_GAP(16)：框架紧于并列卡片",
        M.FRAME_GAP < M.CARD_GAP)
    chk("LABEL_GAP(12) < CARD_GAP(16)：标签贴控件", M.LABEL_GAP < M.CARD_GAP)
    chk("LABEL_GAP(12) > INLINE_GAP(4)：字段组松于知觉单元",
        M.LABEL_GAP > M.INLINE_GAP)

    # 容器留白：卡片上下留白 > 行距 —— 「共同区域」分组线索
    chk("PAD_CARD 全部在刻度上", all(M.is_on_grid(v) for v in M.PAD_CARD),
        "%r" % (M.PAD_CARD,))
    chk("PAD_PAGE 全部在刻度上", all(M.is_on_grid(v) for v in M.PAD_PAGE),
        "%r" % (M.PAD_PAGE,))
    chk("PAD_CARD 上下(8) > ROW_GAP(4)：贴边比行间松",
        M.PAD_CARD[1] > M.ROW_GAP and M.PAD_CARD[3] > M.ROW_GAP)
    chk("FLOAT_PAD 全部在刻度上", all(M.is_on_grid(v) for v in M.FLOAT_PAD),
        "%r" % (M.FLOAT_PAD,))

    # 尺寸层：行节距必须落在 8pt 主格上
    chk("CTRL_H(28) 是半格倍数", M.CTRL_H % M.HALF == 0, "%r" % M.CTRL_H)
    chk("ROW_GAP(4) 在刻度上", M.is_on_grid(M.ROW_GAP))
    chk("行节距 CTRL_H+ROW_GAP == 32 == 8×4",
        M.ROW_PITCH == 32 and M.ROW_PITCH % M.UNIT == 0,
        "节距=%r" % M.ROW_PITCH)


# ===================================================================== #
# B. 源码层：界面文件不再出现「不合刻度」的间距字面量
# ===================================================================== #
RE_MARGINS = re.compile(r"setContentsMargins\(\s*([-\d,\s]+?)\s*\)")
RE_SPACING = re.compile(r"set(?:Horizontal|Vertical)?Spacing\(\s*(\d+)\s*\)")
RE_ADDSPC = re.compile(r"addSpacing\(\s*(\d+)\s*\)")


def scan_literals(path):
    """返回 [(行号, 调用, 数值)]，只收字面量（走令牌的调用扫不到，正是目的）。"""
    out = []
    with open(path, "r", encoding="utf-8") as f:
        for i, ln in enumerate(f, 1):
            code = ln.split("#")[0]
            for m in RE_MARGINS.finditer(code):
                for n in re.findall(r"-?\d+", m.group(1)):
                    out.append((i, "setContentsMargins", abs(int(n))))
            for m in RE_SPACING.finditer(code):
                out.append((i, "setSpacing", int(m.group(1))))
            for m in RE_ADDSPC.finditer(code):
                out.append((i, "addSpacing", int(m.group(1))))
    return out


def test_source():
    print("\n-- B. 源码层：间距字面量必须落在 8pt 刻度上 --")
    for name in ("project_lib_qt", "astro_gui", "stack_page_qt"):
        rows = []
        for path in _srcio.source_files(name):
            rows += scan_literals(path)
        bad = [(ln, call, v) for ln, call, v in rows if not M.is_on_grid(v)]
        chk("%s：%d 处间距字面量全部合规" % (name, len(rows)), not bad,
            "违规 %r" % bad[:6])
    # 令牌模块本身必须被三个界面文件引用
    for name in ("project_lib_qt", "astro_gui", "stack_page_qt"):
        src = _srcio.read_source(name)
        chk("%s 已 import ui_metrics" % name, "import ui_metrics as M" in src)


# ===================================================================== #
# C. 运行层：实测几何
# ===================================================================== #
def _y(w, root):
    return w.mapTo(root, w.rect().topLeft()).y()


def _x(w, root):
    """控件左缘在 root 坐标系里的 x（v3.1.47：两列各自包了一层容器，
    geometry() 是**各容器内**的坐标，跨列比较必须换算到同一坐标系）。"""
    return w.mapTo(root, w.rect().topLeft()).x()


def test_detail_runtime(app):
    print("\n-- C1. 运行层：详情页实测几何 --")
    page = pl.ProjectDetailView(None)
    proj = pm.default_project("8pt 栅格自检")
    proj["name"] = "什么脑星云"
    page.load_project(proj)
    page.resize(1600, 940)
    page.show()
    for _ in range(3):
        app.processEvents()

    # 页根
    root = page.layout()
    m = root.contentsMargins()
    chk("页根内边距 == PAD_PAGE",
        (m.left(), m.top(), m.right(), m.bottom()) == M.PAD_PAGE,
        "实测 %r" % ((m.left(), m.top(), m.right(), m.bottom()),))
    chk("页根间距 == FRAME_GAP(8)", root.spacing() == M.FRAME_GAP,
        "实测 %d" % root.spacing())

    sa = page.findChild(QScrollArea)
    body = sa.widget()
    bv = body.layout()
    # v3.1.36：正文由「帧组整行 + 下栏分栏」的纵向排布改为**左右两列**，
    # 根布局由 QVBoxLayout 换成 QHBoxLayout → 列间距走 CARD_GAP（并列卡片同档）。
    chk("正文列间距 == CARD_GAP(16)", bv.spacing() == M.CARD_GAP,
        "实测 %d" % bv.spacing())

    # v3.1.38：预览卡改成「一张卡、三个卡片头」后**没有文字标题**（卡片头就是
    # 标题行）→ 单独按 objectName 认它；其余四张仍按标题认。
    prev = page.findChild(CardWidget, "cardPreview")
    cards = {}
    for card in body.findChildren(CardWidget):
        if card is prev:
            continue
        title = ""
        for lb in card.findChildren(QLabel):
            if lb.text() and lb.parent() is card:
                title = lb.text()
                break
        cards[title] = card
    # v3.0.30：概览/器材/校准三卡取消，字段并入处理卡三段
    # v3.1.27：下栏改「左成品预览 | 右 处理 / 输出 竖排」→ 卡片集合多出预览卡
    # v3.1.28：右栏第三张卡「运行进度」落地（原定「分步执行」的位置，用户改口
    #          只做进度+日志）→ 卡片集合再多一张
    # v3.1.38：输出卡挪到左列、预览卡改三个头（无文字标题）
    chk("详情页四张表单卡：帧组/处理/输出/运行进度",
        set(cards) == {"帧组", "处理", "输出", "运行进度"}, "实测 %r" % sorted(cards))
    chk("预览卡存在（objectName=cardPreview）", prev is not None)
    chk("详情页共五张卡", len(body.findChildren(CardWidget)) == 5,
        "实测 %d" % len(body.findChildren(CardWidget)))

    # 卡片内边距（预览卡也算 —— 它同样走 PAD_CARD）
    for t, c in list(cards.items()) + [("预览", prev)]:
        if c is None:
            continue
        lay = c.layout()
        if lay is None:
            continue
        mm = lay.contentsMargins()
        got = (mm.left(), mm.top(), mm.right(), mm.bottom())
        chk("「%s」卡内边距 == PAD_CARD%s" % (t, M.PAD_CARD), got == M.PAD_CARD,
            "实测 %r" % (got,))

    # 卡片间距（v3.1.38 **左列四卡 + 右列单卡**）：
    #   左列竖排「帧组 → 处理 → 输出 → 运行进度」，段距 SECTION_GAP；
    #   右列只有预览卡（吃满整列）；两列之间（帧组右缘 ↔ 预览左缘）用 CARD_GAP。
    # 沿革：v3.1.27 是「帧组整行 → 下栏 左预览 | 右三卡竖排」，v3.1.36 改左右两列
    # （左三卡 / 右预览+输出），v3.1.38 输出卡挪到左列、右列只剩预览 —— 相邻关系
    # 又整体换了一次，故整段重写。
    frames, proc = cards.get("帧组"), cards.get("处理")
    out, runc = cards.get("输出"), cards.get("运行进度")
    if frames and proc:
        g = proc.geometry().y() - (frames.geometry().y() + frames.geometry().height())
        chk("左列 帧组→处理 纵间距 == SECTION_GAP(12)", g == M.SECTION_GAP, "实测 %d" % g)
    if proc and out:
        g = out.geometry().y() - (proc.geometry().y() + proc.geometry().height())
        chk("左列 处理→输出 纵间距 == SECTION_GAP(12)", g == M.SECTION_GAP,
            "实测 %d" % g)
    if out and runc:
        g = runc.geometry().y() - (out.geometry().y() + out.geometry().height())
        chk("左列 输出→运行进度 纵间距 == SECTION_GAP(12)", g == M.SECTION_GAP,
            "实测 %d" % g)
    if frames and prev:
        g = _x(prev, page) - (_x(frames, page) + frames.width())
        chk("左列右缘→右列预览卡 横间距 == CARD_GAP(16)", g == M.CARD_GAP, "实测 %d" % g)
        # 两列默认 2:1（v3.1.47 起可拖，默认值写死 SPLIT_DEFAULT=2/3；此前 5:2 → 1:1）。
        # 判据用「左宽 - 右宽×2」的偏差，容差放到 SECTION_GAP。
        lw, rw = frames.geometry().width(), prev.geometry().width()
        chk("左右两列默认 2:1（偏差 ≤%d）" % M.SECTION_GAP, abs(lw - rw * 2) <= M.SECTION_GAP,
            "左 %d / 右 %d" % (lw, rw))
        # v3.1.47：两列之间是可拖的分隔条，把手宽 = CARD_GAP（视觉缝隙与以前一样）
        sp = page.findChild(QWidget, "detailColSplitter")
        chk("两列之间是可拖的分隔条（handle == CARD_GAP）",
            sp is not None and sp.handleWidth() == M.CARD_GAP,
            "splitter=%r handle=%r" % (sp is not None,
                                       sp.handleWidth() if sp is not None else None))
        # 两列各自竖直贴顶（y 相同）—— 一个列里卡再多也不该把另一列推下去
        chk("左右两列顶部对齐", frames.geometry().y() == prev.geometry().y(),
            "左 %d / 右 %d" % (frames.geometry().y(), prev.geometry().y()))

    # v3.1.38：预览卡「三个卡片头 + 三页叠放」
    heads = [page.findChild(QWidget, "pvHead_" + k)
             for k in ("raw", "map", "product")]
    chk("预览卡三个卡片头齐全（raw/map/product）",
        all(h is not None for h in heads),
        "实测 %r" % [h is not None for h in heads])
    chk("三个卡片头等宽（定宽 PV_HEAD_W，不许跟文字自适应）",
        len({h.width() for h in heads if h is not None}) == 1,
        "实测 %r" % [h.width() for h in heads if h is not None])
    chk("预览默认停在「成品图」页（卡片头与栈页**一致**）",
        page._pv_head == "product" and page._pv_stack.currentIndex() == 2,
        "head=%r 栈下标=%d" % (page._pv_head, page._pv_stack.currentIndex()))
    page._pv_switch("raw")
    for _ in range(2):
        app.processEvents()
    chk("切到「原始帧」页 → 栈下标 0", page._pv_stack.currentIndex() == 0,
        "实测 %d" % page._pv_stack.currentIndex())
    page._pv_switch("map")
    for _ in range(2):
        app.processEvents()
    chk("切到「漂移图」页 → 栈下标 1", page._pv_stack.currentIndex() == 1,
        "实测 %d" % page._pv_stack.currentIndex())
    chk("漂移图在预览页里**吃满**（高 > 卡内下限 200，不再是死高 200）",
        page.gmap.height() > 200 + M.SECTION_GAP, "实测 %d" % page.gmap.height())
    page._pv_switch("product")
    for _ in range(2):
        app.processEvents()

    # 表单节距 / 控件高 / 对齐线
    #
    # 只统计「栅格标签」——定宽 == FORM_LABEL_W 的 QLabel。它们每个字段一个，
    # 且不像 SwitchButton（24 高在 28 行内居中，有 2px 偏移）或参数格那样带偏移，
    # 所以标签的 y 序列就是干净的「行网格」。对齐线同样取这些标签的右缘。
    height_bad, pitch_bad = [], {}
    first_col_right = {}
    for t, c in cards.items():
        lay = c.layout()
        if lay is None:
            continue
        grid = None
        for i in range(lay.count()):
            it = lay.itemAt(i)
            if it is not None and it.layout() is not None:
                grid = it.layout()
                break
        if grid is None:
            continue
        ys, rights = set(), []
        for i in range(grid.count()):
            it = grid.itemAt(i)
            w = it.widget() if it is not None else None
            if w is None:
                continue
            if w.isHidden():
                # v3.1.26：显式隐藏的控件被布局跳过、geometry 是陈旧值，不能进统计
                # —— 处理卡的「归一化方式 / 帧内阶数」两行会按天光档位显隐
                # （见 FormGrid.set_row_visible）。用 isHidden() 而非 isVisible()：
                # 离屏构建时顶层窗口没 show，isVisible() 会全 False，断言会假绿。
                continue
            if isinstance(w, (QLineEdit, QComboBox, QAbstractSpinBox)) \
                    and w.height() != M.CTRL_H:
                height_bad.append((t, type(w).__name__, w.height()))
            if isinstance(w, QLabel) and w.width() == pl.FORM_LABEL_W:
                ys.add(w.y())
                rights.append(w.x() + w.width())
        if rights:
            first_col_right[t] = min(rights)
        order = sorted(ys)
        # 节距必须是 ROW_PITCH 的整数倍：普通行恰好 1 倍；数值参数格（多行盒子）
        # 占整数个行位（1 行格 32、2 行格 64、3 行格 96），纵向节奏仍与 8pt 同频。
        bad = [b - a for a, b in zip(order, order[1:])
               if (b - a) % M.ROW_PITCH != 0]
        if bad:
            pitch_bad[t] = bad

    chk("表单行节距是 ROW_PITCH(%d) 的整数倍" % M.ROW_PITCH, not pitch_bad,
        "异常 %r" % pitch_bad)
    chk("输入控件高全部 == CTRL_H(%d)" % M.CTRL_H, not height_bad,
        "异常 %r" % height_bad[:6])
    want_right = pl.FORM_LABEL_W + M.PAD_CARD[0]
    chk("各卡第一列标签右缘 == %d（全页同一条竖线）" % want_right,
        set(first_col_right.values()) == {want_right},
        "实测 %r" % first_col_right)
    inner = sa.widget()
    chk("1600x940 无横向滚动",
        inner.sizeHint().width() <= sa.viewport().width(),
        "内容 %d vs 视口 %d" % (inner.sizeHint().width(), sa.viewport().width()))
    over = inner.sizeHint().height() - sa.viewport().height()
    # v3.1.28：下栏右栏加第三张卡「运行进度」后，1600×940 实测仍留 74px 余量
    #（内容 778 / 视口 852）—— 阈值 60 不变，它守的是「不出现明显纵向滚动」。
    chk("1600x940 纵向溢出 <= 60px（v3.1.28 实测 -74px，仍有余量）", over <= 60,
        "溢出 %d" % over)
    print("     （参考）纵向溢出 %dpx，内容 %d / 视口 %d"
          % (over, inner.sizeHint().height(), sa.viewport().height()))
    page.hide()


def test_pipeline_card(app):
    print("\n-- C2. 运行层：进度浮层几何 --")
    import astro_filter_gui_qt as ag
    C = ag.PipelineCard
    chk("浮层宽 CARD_W 是 4pt 网格倍数（320 = 8×40）",
        M.is_aligned(C.CARD_W) and C.CARD_W % M.UNIT == 0, "%r" % C.CARD_W)
    chk("浮层外边距 MARGIN == FLOAT_MARGIN(24)", C.MARGIN == M.FLOAT_MARGIN,
        "实测 %r" % C.MARGIN)
    win = QWidget()
    win.resize(1600, 940)
    card = C(win)
    lay = card.layout()
    cm = lay.contentsMargins()
    got = (cm.left(), cm.top(), cm.right(), cm.bottom())
    chk("浮层内边距 == FLOAT_PAD%s" % (M.FLOAT_PAD,), got == M.FLOAT_PAD,
        "实测 %r" % (got,))
    chk("浮层根间距 == GAP_SM(8)", lay.spacing() == M.GAP_SM,
        "实测 %d" % lay.spacing())
    chk("浮层消息行宽 == CARD_W - 2×12",
        card.msg_lb.width() == C.CARD_W - 2 * M.FLOAT_PAD[0],
        "实测 %d" % card.msg_lb.width())


def test_settings_density(app):
    """C3. 运行层：设置浮层里的卡片**不被拉伸**（v3.1.57）。

    用户 2026-10-18 报「设置卡片里红框那几个界面，文字或者输入框的间距都太大」。
    真因不是间距常量：单卡页面（素材与分组 / 文件与路径 / 处理默认值 / 性能 /
    无限画布 / 界面与显示 / 高级与诊断）的 body 直接被塞进 setWidgetResizable
    的滚动区，被拉到视口满高，卡内 QVBoxLayout 又把多余高度**平摊给每个子项**
    （实测 716px 高，标题 220、说明 220、输入行 220）。所以本组量的是
    「控件有没有被撑开」，不是「常量多少」。

    判据三条（都是**切到该分类**之后量的 —— 卡片只在真正显示时才被容器拉伸，
    不切页量到的永远是 sizeHint，会假绿）：
      ① 视口高度 +200，该页卡片高度不变 —— 抓「被拉伸」最灵的一条；
      ② 卡内直接子控件不超过自己的 sizeHint —— 抓「被均分撑开」；
      ③ 卡内相邻元素空隙 ≤ GAP_MD(12) —— 抓「均分式大空档」。
    「筛选与判据」自管滚动（卡片流 + 固定列头），不在本组范围。
    """
    print("\n-- C3. 运行层：设置页卡片不被拉伸 --")
    import settings_page_qt as spg

    page = spg.GlobalSettingsPage()
    page.resize(960, 732)
    page.show()
    for _ in range(4):
        app.processEvents()

    keys = [k for k, b in page._bodies.items()
            if not getattr(b, "self_managed_scroll", False)]
    # v3.1.66：不再写死个数 —— 分类清单加一行（新增「项目数据与备份」）就会误报。
    # 口径：单卡分类数 == 清单行数 − 自管滚动的分类数（「筛选与判据」自管）。
    n_all = len(spg.SETTINGS_SECTIONS)
    n_self = sum(1 for b in page._bodies.values()
                 if getattr(b, "self_managed_scroll", False))
    chk("单卡分类数与分类清单一致（自管滚动的另算）",
        len(keys) == n_all - n_self,
        "实测 %d，清单 %d，自管 %d" % (len(keys), n_all, n_self))

    grew, over_tall, big_gap = [], [], []
    for key in keys:
        page.nav.setCurrentRow(list(page._bodies).index(key))
        for _ in range(4):
            app.processEvents()
        body = page._bodies[key]
        h1 = body.height()

        # ②③ 卡内几何（当前页已显示才有真实几何）
        lay = body.layout()
        if lay is not None:
            lay.activate()
            prev_bottom = None
            prev_is_card = False
            for i in range(lay.count()):
                it = lay.itemAt(i)
                w, sub = it.widget(), it.layout()
                if w is not None:
                    if w.height() - w.sizeHint().height() > 8:
                        over_tall.append((key, type(w).__name__,
                                          w.height(), w.sizeHint().height()))
                    rect = w.geometry()
                elif sub is not None:
                    rect = sub.geometry()
                else:
                    continue      # addSpacing 的 spacer：本就不是元素
                if prev_bottom is not None and rect.top() - prev_bottom > M.GAP_MD:
                    # v3.1.66：**卡片与卡片之间**按 CARD_GAP(16) 算（`ui_metrics`
                    # 的规范值，如「项目数据与备份」里三张子卡竖排）；其余相邻
                    # 元素仍要 ≤ GAP_MD(12)，否则就是均分式大空档。
                    both_card = prev_is_card and isinstance(w, CardWidget)
                    if not both_card or rect.top() - prev_bottom > M.CARD_GAP:
                        big_gap.append((key, rect.top() - prev_bottom))
                prev_bottom = rect.top() + rect.height()
                prev_is_card = isinstance(w, CardWidget)

        # ① 视口变高 200
        page.resize(960, 932)
        for _ in range(4):
            app.processEvents()
        h2 = body.height()
        page.resize(960, 732)
        for _ in range(4):
            app.processEvents()
        if h2 - h1 > 4:
            grew.append((key, h1, h2))

    chk("视口变高 200 后各页卡片高度不变（没被滚动区拉伸）",
        not grew, "实测变化 %r" % (grew[:4],))
    chk("卡内子控件不高于自身 sizeHint（没被均分撑开）", not over_tall,
        "实测 %r" % (over_tall[:4],))
    chk("卡内相邻元素空隙 ≤ GAP_MD(%d)（不出现均分式大空档）" % M.GAP_MD,
        not big_gap, "实测 %r" % (big_gap[:4],))

    page.hide()


def main():
    app = QApplication.instance() or QApplication([])
    print("=" * 72)
    print("v3.0.29 8pt 栅格间距自检")
    print("=" * 72)
    test_tokens()
    test_source()
    test_detail_runtime(app)
    test_pipeline_card(app)
    test_settings_density(app)
    print("\n" + "=" * 72)
    print("结果：%d / %d" % (_ok, _all))
    print("=" * 72)
    return 0 if _ok == _all else 1


if __name__ == "__main__":
    sys.exit(main())
