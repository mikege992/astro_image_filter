# -*- coding: utf-8 -*-
"""_selftest_3034_presets.py —— v3.0.34 三档筛选参数自定义护栏（离屏 Qt）。

背景：v3.0.14 起「筛选参数」只有严格 / 适中 / 粗略三个档位名，真正的阈值是
`project_model.SCREEN_PRESETS` 里的**硬编码常量**，界面上没有任何入口能看到或
修改。v3.0.34 把它改成「内置默认 + 用户自定义」：处理卡下拉框右侧加一个灰色
齿轮，点开弹出一张卡片，三档并排成三列可改可存，落盘到
`config_dir()/screen_presets.json`。

本护栏七节，越往下越接近真相：
  1. 数据层：内置默认 / 参数表 / 未自定义时等于内置；
  2. 落盘：只存「与内置默认不同的项」，全等于默认时删文件（原子写）；
  3. 坏数据收敛：未知档位/参数、越界、类型错、坏 JSON —— 一律丢弃回退默认；
  4. 交叉校验：fwhm_min > fwhm_max 时丢弃该档 fwhm_max 覆盖；
  5. 端到端：filter_params_for_project 真的读到自定义值（**这条最关键**——
     参数能改但引擎读不到＝白改）；v3.0.36 起含拉线三项透传；
  6. 弹框结构：4 列（参数名 + 三档）× 12 行 = 30 输入框 + 6 开关；
     含「拉线检出」开关关闭后该档三格隐藏、且旧值不丢；
  7. 入口与像素：齿轮在处理卡里、紧跟下拉框、28×28、图标是次级灰 #9a9a9a。

离屏运行：QT_QPA_PLATFORM=offscreen。
"""
import json
import os
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
# 必须与用户真实配置隔离：本护栏会反复写 screen_presets.json，
# 不隔离就把用户自己的自定义值覆盖掉了
os.environ["ASTRO_FILTER_CONFIG_DIR"] = tempfile.mkdtemp(prefix="aif_st3034_")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QDialog, QWidget  # noqa: E402
from qfluentwidgets import LineEdit, SwitchButton, ToolButton  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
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


def _read_cfg():
    p = pm.screen_presets_path()
    if not os.path.exists(p):
        return None
    with open(p, "r", encoding="utf-8") as f:
        return json.load(f)


def _icon_dominant_color(icon, size=28):
    """图标里出现次数最多的不透明像素色（用于验证「灰色齿轮」真的是灰色）。"""
    img = icon.pixmap(size, size).toImage()
    cnt = {}
    for y in range(img.height()):
        for x in range(img.width()):
            c = img.pixelColor(x, y)
            if c.alpha() < 200:
                continue
            cnt[(c.red(), c.green(), c.blue())] = cnt.get((c.red(), c.green(), c.blue()), 0) + 1
    if not cnt:
        return None
    return max(cnt.items(), key=lambda kv: kv[1])


def main():
    app = QApplication.instance() or QApplication([])
    pm.reset_screen_presets()

    # ================= 1. 数据层 ================= #
    print("== 1. 内置默认 / 参数表 ==")
    chk("内置快照与 SCREEN_PRESETS 同源",
        pm.SCREEN_PRESETS_DEFAULT == pm.SCREEN_PRESETS)
    chk("参数表 12 项", len(pm.SCREEN_PARAM_SPECS) == 12,
        "实测 %d" % len(pm.SCREEN_PARAM_SPECS))
    keys = [s[0] for s in pm.SCREEN_PARAM_SPECS]
    chk("参数表键名与内置默认逐项对应",
        all(set(pm.SCREEN_PRESETS_DEFAULT[lv]) == set(keys)
            for lv in pm.SCREEN_LEVELS),
        "默认键 %r" % sorted(pm.SCREEN_PRESETS_DEFAULT["strict"]))
    blanks = [s[0] for s in pm.SCREEN_PARAM_SPECS if s[3]]
    chk("允许留空的只有 fwhm_max / max_elongated_ratio",
        sorted(blanks) == ["fwhm_max", "max_elongated_ratio"],
        "实测 %r" % blanks)
    chk("内置默认含拉线四项且严格档为 1.8/1.4/0.02",
        pm.SCREEN_PRESETS_DEFAULT["strict"]["elongated_ratio"] == 1.8
        and pm.SCREEN_PRESETS_DEFAULT["strict"]["small_elongated_ratio"] == 1.4
        and pm.SCREEN_PRESETS_DEFAULT["strict"]["max_elongated_ratio"] == 0.02
        and pm.SCREEN_PRESETS_DEFAULT["strict"]["elong"] is True,
        "实测 %r" % pm.SCREEN_PRESETS_DEFAULT["strict"])
    chk("适中档拉线三项 = 引擎基准值（老用户行为不变）",
        pm.SCREEN_PRESETS_DEFAULT["balanced"]["elongated_ratio"] == 2.2
        and pm.SCREEN_PRESETS_DEFAULT["balanced"]["small_elongated_ratio"] == 1.6
        and pm.SCREEN_PRESETS_DEFAULT["balanced"]["max_elongated_ratio"] == 0.05)
    chk("粗略档拉线检出默认关闭（与 trail 的档位语义一致）",
        pm.SCREEN_PRESETS_DEFAULT["coarse"]["elong"] is False)
    chk("未自定义时 screen_params == 内置默认",
        pm.screen_params("strict") == pm.SCREEN_PRESETS_DEFAULT["strict"])
    chk("未知档位回退适中",
        pm.screen_params("nope") == pm.SCREEN_PRESETS_DEFAULT["balanced"])
    chk("screen_params_effective 覆盖三档",
        set(pm.screen_presets_effective()) == set(pm.SCREEN_LEVELS))
    # 返回的是副本：改它不该污染内置默认（否则界面一改就「出厂值也变了」）
    got = pm.screen_params("strict")
    got["min_stars"] = -999
    chk("返回的是副本，改它不影响内置默认",
        pm.SCREEN_PRESETS_DEFAULT["strict"]["min_stars"] == 80)

    # ================= 2. 只存差异 ================= #
    print("== 2. 落盘只存「与内置默认不同的项」 ==")
    eff = pm.screen_presets_effective()
    eff["strict"]["min_stars"] = 99
    eff["coarse"]["sat_level"] = 0.5
    chk("save_screen_presets 成功", pm.save_screen_presets(eff))
    raw = _read_cfg()
    body = (raw or {}).get("screen_presets", {})
    chk("文件只含被改动的两档", set(body) == {"strict", "coarse"},
        "实测 %r" % sorted(body))
    chk("严格档只落 min_stars", body.get("strict") == {"min_stars": 99},
        "实测 %r" % body.get("strict"))
    chk("粗略档只落 sat_level", body.get("coarse") == {"sat_level": 0.5},
        "实测 %r" % body.get("coarse"))
    chk("读回生效：strict.min_stars=99", pm.screen_params("strict")["min_stars"] == 99)
    chk("读回生效：coarse.sat_level=0.5", pm.screen_params("coarse")["sat_level"] == 0.5)
    chk("没动过的项仍是内置默认",
        pm.screen_params("balanced")["min_stars"] == 50
        and pm.screen_params("strict")["fwhm_max"] == 3.5)
    # 全部等于默认 → 不留空壳文件
    pm.save_screen_presets(pm.SCREEN_PRESETS_DEFAULT)
    chk("全等于默认时删除配置文件（不留空壳）",
        not os.path.exists(pm.screen_presets_path()))
    chk("删掉后回到内置默认", pm.screen_params("strict")["min_stars"] == 80)

    # ================= 3. 坏数据收敛 ================= #
    print("== 3. 坏数据一律丢弃回退默认 ==")
    chk("未知档位被丢弃",
        pm.clean_screen_overrides({"bogus": {"min_stars": 9}}) == {})
    chk("未知参数键被丢弃",
        pm.clean_screen_overrides({"strict": {"nope": 1, "min_stars": 9}})
        == {"strict": {"min_stars": 9}})
    chk("负值 / 越界被丢弃",
        pm.clean_screen_overrides({"strict": {"min_stars": -5,
                                              "sat_level": 3.0}}) == {})
    chk("类型错（字符串/布尔冒充数值）被丢弃",
        pm.clean_screen_overrides({"strict": {"min_stars": "80",
                                              "star_sigma": True}}) == {})
    chk("非整数冒充整数被丢弃",
        pm.clean_screen_overrides({"strict": {"min_stars": 3.5}}) == {})
    chk("空串 / None 对必填项视为非法",
        pm.clean_screen_overrides({"strict": {"min_stars": None,
                                              "fwhm_min": ""}}) == {})
    chk("fwhm_max 的 None 是合法值（＝关闭上限）",
        pm.clean_screen_overrides({"coarse": {"fwhm_max": None}})
        == {"coarse": {"fwhm_max": None}})
    chk("非 dict 结构整体丢弃",
        pm.clean_screen_overrides("garbage") == {}
        and pm.clean_screen_overrides({"strict": 3}) == {})
    # 真·坏文件：写一段非法 JSON，screen_presets() 必须兜住
    with open(pm.screen_presets_path(), "w", encoding="utf-8") as f:
        f.write("{ this is not json ")
    chk("坏 JSON 不炸程序，回退全内置",
        pm.screen_presets() == {}
        and pm.screen_params("strict")["min_stars"] == 80)
    # 裸格式（手写 {档位: {...}}，没有外层 screen_presets 包装）也要认
    with open(pm.screen_presets_path(), "w", encoding="utf-8") as f:
        json.dump({"strict": {"min_stars": 66}}, f)
    chk("兼容裸格式配置", pm.screen_params("strict")["min_stars"] == 66)
    pm.reset_screen_presets()

    # ================= 4. 交叉校验 ================= #
    print("== 4. 交叉校验：下限不能超过上限 ==")
    both = {"strict": {"fwhm_min": 9.0, "fwhm_max": 1.0}}
    chk("上下限同时覆盖且冲突 → 这一对整体退回默认",
        pm.clean_screen_overrides(both) == {},
        "实测 %r" % pm.clean_screen_overrides(both))
    # 关键：只改下限也可能与**默认上限**冲突。只丢「上限覆盖」是没用的
    # （clean 里本来就没有上限），合并后照样 min > max。
    chk("只改下限、与默认上限冲突 → 丢弃下限覆盖（否则生效值仍非法）",
        pm.clean_screen_overrides({"strict": {"fwhm_min": 9.0}}) == {},
        "实测 %r" % pm.clean_screen_overrides({"strict": {"fwhm_min": 9.0}}))
    chk("上下限一起改且不冲突 → 照常保留",
        pm.clean_screen_overrides({"strict": {"fwhm_min": 2.0, "fwhm_max": 4.0}})
        == {"strict": {"fwhm_min": 2.0, "fwhm_max": 4.0}})
    chk("关掉上限后下限随便填都不冲突",
        pm.clean_screen_overrides({"strict": {"fwhm_max": None, "fwhm_min": 9.0}})
        == {"strict": {"fwhm_max": None, "fwhm_min": 9.0}})
    # 冲突项被丢掉后，剩下的合法项仍要留住（不能一起被扔掉）
    chk("冲突只影响上下限这一对，其余项照留",
        pm.clean_screen_overrides({"strict": {"fwhm_min": 9.0, "min_stars": 33}})
        == {"strict": {"min_stars": 33}},
        "实测 %r" % pm.clean_screen_overrides(
            {"strict": {"fwhm_min": 9.0, "min_stars": 33}}))
    pm.save_screen_presets(pm.SCREEN_PRESETS_DEFAULT)

    # ================= 5. 端到端：引擎真的读到 ================= #
    print("== 5. 端到端：流水线取到自定义值 ==")
    eff = pm.screen_presets_effective()
    eff["strict"]["min_stars"] = 42
    eff["strict"]["fwhm_max"] = None          # 关掉上限判据
    eff["strict"]["elongated_ratio"] = 3.3            # v3.0.36 拉线三项
    eff["strict"]["small_elongated_ratio"] = 2.7
    eff["strict"]["max_elongated_ratio"] = None       # 留空 = 不判占比
    eff["coarse"]["trail"] = True             # 粗略档打开轨迹检出
    eff["coarse"]["elong"] = True             # 粗略档打开拉线检出
    assert pm.save_screen_presets(eff)
    fp = pm.filter_params_for_project({"screen": "strict"})
    chk("filter_params_for_project 读到 min_stars=42", fp["min_stars"] == 42,
        "实测 %r" % fp.get("min_stars"))
    chk("上限关闭 → enable_fwhm_max 为 False", fp["enable_fwhm_max"] is False,
        "实测 %r" % fp.get("enable_fwhm_max"))
    # ★ v3.0.36：填进三档但 filter_params 不覆盖 = 白改，这里守住整条链
    chk("端到端：拉线形状比透传到引擎（3.3）", fp["elongated_ratio"] == 3.3,
        "实测 %r" % fp.get("elongated_ratio"))
    chk("端到端：小星点拉线形状比透传到引擎（2.7）",
        fp["small_elongated_ratio"] == 2.7,
        "实测 %r" % fp.get("small_elongated_ratio"))
    chk("端到端：拉线占比上限留空 → 哨兵值 1.0（永不触发）",
        fp["max_elongated_ratio"] == 1.0, "实测 %r" % fp.get("max_elongated_ratio"))
    fp2 = pm.filter_params_for_project({"screen": "coarse"})
    chk("粗略档 trail 打开 → enable_trail 为 True", fp2["enable_trail"] is True,
        "实测 %r" % fp2.get("enable_trail"))
    chk("粗略档 elong 打开 → enable_elong 为 True", fp2["enable_elong"] is True,
        "实测 %r" % fp2.get("enable_elong"))
    chk("未改动的档不受影响",
        pm.filter_params_for_project({"screen": "balanced"})["min_stars"] == 50)
    pm.reset_screen_presets()

    # ================= 6. 弹框结构 ================= #
    print("== 6. 悬浮弹框结构 ==")
    eff = pm.screen_presets_effective()
    eff["strict"]["min_stars"] = 71
    assert pm.save_screen_presets(eff)
    # MaskDialogBase 的 __init__ 会用 parent 的尺寸铺遮罩，parent 不能为 None
    host = QWidget()
    host.resize(1600, 940)
    dlg = pl.ScreenPresetDialog(host)
    chk("卡片宽 == CARD_W(780)", dlg.widget.width() == pl.ScreenPresetDialog.CARD_W,
        "实测 %d" % dlg.widget.width())
    chk("卡片强制居中（否则定宽卡片会贴左）",
        bool(dlg._hBoxLayout.itemAt(0).alignment() & Qt.AlignHCenter),
        "对齐标志 %r" % int(dlg._hBoxLayout.itemAt(0).alignment()))
    cells = dlg.findChildren(LineEdit, "presetCell")
    chk("输入框 30 个（10 数值项 × 3 档）", len(cells) == 30, "实测 %d" % len(cells))
    sws = dlg.findChildren(SwitchButton)
    chk("开关 6 个（拉线检出 + 轨迹检出，各 × 3 档）", len(sws) == 6,
        "实测 %d" % len(sws))
    heads = [lb.text() for lb in dlg.findChildren(pl.StrongBodyLabel, "presetLevelHead")]
    chk("列头是严格 / 适中 / 粗略三档",
        heads == ["严格", "适中", "粗略"], "实测 %r" % heads)
    chk("打开时载入当前生效值（strict.min_stars=71）",
        dlg._cells[("min_stars", "strict")].text() == "71",
        "实测 %r" % dlg._cells[("min_stars", "strict")].text())
    chk("「粗略」档 FWHM 上限留空（＝关闭上限）",
        dlg._cells[("fwhm_max", "coarse")].text() == "",
        "实测 %r" % dlg._cells[("fwhm_max", "coarse")].text())
    chk("浮点项保留小数形态（6.0 不显示成 6）",
        dlg._cells[("star_sigma", "strict")].text() == "6.0",
        "实测 %r" % dlg._cells[("star_sigma", "strict")].text())

    # 标签不许被裁：定宽 + 右对齐的 QLabel 一旦装不下，会从**左侧**切掉字
    # （真机 8× 特写下「FWHM 上限 (px)（可留空）」变成了「M 上限 (px)（可留空）」）。
    # 这里按字体实际宽度逐项核对，换字体 / 改措辞都能拦住。
    names = [s[1] for s in pm.SCREEN_PARAM_SPECS]
    lbls = [b for b in dlg.findChildren(pl.BodyLabel)
            if b.width() == pl.ScreenPresetDialog.LABEL_W and b.text() in names]
    chk("参数名标签全部找齐（%d 个）" % len(names), len(lbls) == len(names),
        "实测 %d" % len(lbls))
    clipped = [(b.text(), b.fontMetrics().horizontalAdvance(b.text()))
               for b in lbls
               if b.fontMetrics().horizontalAdvance(b.text())
               > pl.ScreenPresetDialog.LABEL_W]
    chk("参数名标签都不超出 LABEL_W(%d)（超出会被裁掉左侧字符）"
        % pl.ScreenPresetDialog.LABEL_W, not clipped,
        "超宽 %r" % clipped)
    chk("可留空项的输入框带「留空」提示",
        "留空" in dlg._cells[("fwhm_max", "coarse")].placeholderText()
        and "留空" in dlg._cells[("max_elongated_ratio", "coarse")].placeholderText(),
        "实测 %r / %r" % (dlg._cells[("fwhm_max", "coarse")].placeholderText(),
                          dlg._cells[("max_elongated_ratio", "coarse")].placeholderText()))

    # ---- v3.0.36：「拉线检出」总开关的显隐联动 ---- #
    chk("拉线三项 × 三档的格子都建出来了",
        all((k, lv) in dlg._cells
            for k in pm.ELONG_KEYS for lv in pm.SCREEN_LEVELS))
    chk("粗略档拉线开关初始为关（内置默认就是关）",
        dlg._switches[("elong", "coarse")].isChecked() is False)
    # 注意用 isHidden()（只认「被显式隐藏」）而不是 isVisible()：离屏环境下弹框
    # 没真 show，isVisible() 恒为 False，会把所有格子都误判成隐藏
    chk("粗略档三个拉线参数格被隐藏",
        all(dlg._cells[(k, "coarse")].isHidden() for k in pm.ELONG_KEYS),
        "实测 %r" % {k: dlg._cells[(k, "coarse")].isHidden()
                     for k in pm.ELONG_KEYS})
    chk("严格 / 适中档三个拉线参数格没被隐藏",
        all(not dlg._cells[(k, lv)].isHidden()
            for k in pm.ELONG_KEYS for lv in ("strict", "balanced")))
    chk("隐藏只是不可见，格内旧值仍在（再打开不丢）",
        dlg._cells[("elongated_ratio", "coarse")].text() == "2.8"
        and dlg._cells[("small_elongated_ratio", "coarse")].text() == "2.0",
        "实测 %r / %r" % (dlg._cells[("elongated_ratio", "coarse")].text(),
                          dlg._cells[("small_elongated_ratio", "coarse")].text()))
    # 隐藏的格子不能触发必填报错（否则关了开关就保存不了）
    _d, _e = dlg._collect()
    chk("拉线开关关闭时，隐藏格不报必填错误",
        _d is not None, "实测 %r" % _e)
    # 打开开关 → 三格恢复、值还在
    dlg._switches[("elong", "coarse")].setChecked(True)
    chk("打开粗略档拉线开关 → 三格恢复显示",
        all(not dlg._cells[(k, "coarse")].isHidden() for k in pm.ELONG_KEYS))
    chk("恢复显示后旧值没被清掉",
        dlg._cells[("max_elongated_ratio", "coarse")].text() == "0.12",
        "实测 %r" % dlg._cells[("max_elongated_ratio", "coarse")].text())
    dlg._switches[("elong", "coarse")].setChecked(False)

    # 校验：必填留空 / 交叉越界 —— 都不许关框
    dlg._cells[("fwhm_min", "balanced")].setText("")
    data, err = dlg._collect()
    chk("必填项留空 → 报错且点名档位+参数",
        data is None and "不能留空" in err and "适中" in err and "FWHM 下限" in err,
        "实测 %r" % err)
    dlg._cells[("fwhm_min", "balanced")].setText("1.2")
    dlg._cells[("fwhm_min", "strict")].setText("9.0")
    data, err = dlg._collect()
    chk("下限 > 上限 → 报错", data is None and "不能大于上限" in err, "实测 %r" % err)
    dlg._cells[("fwhm_min", "strict")].setText("1.8")
    dlg._cells[("sat_level", "strict")].setText("99")
    data, err = dlg._collect()
    chk("超出范围 → 报错且带区间", data is None and "超出范围" in err, "实测 %r" % err)
    dlg._cells[("sat_level", "strict")].setText("0.9")

    # 恢复默认：只改格子、不落盘
    dlg._restore()
    chk("恢复默认把格子填回内置默认",
        dlg._cells[("min_stars", "strict")].text() == "80",
        "实测 %r" % dlg._cells[("min_stars", "strict")].text())
    chk("恢复默认**不落盘**（仍需点保存）",
        pm.screen_params("strict")["min_stars"] == 71,
        "实测 %r" % pm.screen_params("strict")["min_stars"])

    # 保存：落盘 + 关框
    dlg._cells[("min_stars", "strict")].setText("55")
    dlg._cells[("fwhm_max", "coarse")].setText("")          # 留空 = 关闭上限
    dlg._save()
    # MaskDialogBase.done() 是**带动画的**：它先起一个 100ms 的淡出，动画 finished
    # 才回调 _onDone() → QDialog.done()。所以 result() 不是立刻置位。
    # 生产路径 `exec()` 会阻塞到那一刻，写法没毛病；测试必须等动画走完。
    QTest.qWait(300)
    chk("保存后关框（Accepted）", dlg.result() == QDialog.Accepted,
        "实测 %r（动画未走完？）" % dlg.result())
    chk("保存后落盘生效", pm.screen_params("strict")["min_stars"] == 55,
        "实测 %r" % pm.screen_params("strict")["min_stars"])
    chk("留空的 FWHM 上限存成 None（＝关闭）",
        pm.screen_params("coarse")["fwhm_max"] is None,
        "实测 %r" % pm.screen_params("coarse")["fwhm_max"])
    pm.reset_screen_presets()

    # ================= 7. 入口：齿轮紧跟下拉框 ================= #
    print("== 7. 入口位置与图标 ==")
    page = pl.ProjectDetailView(None)
    page.load_project(pm.default_project("齿轮"))
    page.resize(1600, 940)
    page.show()
    for _ in range(6):
        app.processEvents()
    gears = [b for b in page.findChildren(ToolButton, "formIconBtn")
             if "自定义三档" in (b.toolTip() or "")]
    chk("处理卡里找得到齿轮入口", len(gears) == 1, "实测 %d 个" % len(gears))
    if gears:
        g = gears[0]
        chk("齿轮 28×28（与其它行内图标按钮同规格）",
            g.width() == pl.FORM_ICON_W and g.height() == pl.FORM_CTRL_H,
            "实测 %d x %d" % (g.width(), g.height()))
        chk("齿轮是 23 号预设图标按钮家族的成员（objectName 一致）",
            g.objectName() == "formIconBtn", "实测 %r" % g.objectName())
        # 「放在下拉框后面」的结构断言：齿轮与下拉框同在一个 _BtnRow 里，
        # 且齿轮在右、下拉框在左
        row = g.parent()
        chk("齿轮与筛选参数下拉框同在一个 _BtnRow 内",
            isinstance(row, pl._BtnRow) and row.field is page._w["screen"],
            "父级 %r" % type(row).__name__)
        chk("齿轮在下拉框右侧（『放在下拉框后面』）",
            g.x() > row.field.x(), "齿轮 x=%d 下拉框 x=%d" % (g.x(), row.field.x()))
        chk("齿轮右缘 = 组合体右缘（守住列右缘）",
            abs((g.x() + g.width()) - row.width()) <= 1,
            "齿轮右缘 %d  组合体宽 %d" % (g.x() + g.width(), row.width()))
        chk("齿轮图标已挂上（不是空图标/文字按钮）",
            not g.icon().isNull(), "icon.isNull() 为真")
        top = _icon_dominant_color(g.icon())
        chk("齿轮图标是次级灰 #9a9a9a",
            top is not None and top[0] == (154, 154, 154) and top[1] > 30,
            "实测主色 %r（占比 %s 像素）" % (top[0] if top else None,
                                            top[1] if top else "-"))
        chk("齿轮 tooltip 说明用途", "筛选参数" in g.toolTip(), "实测 %r" % g.toolTip())
    chk("下拉框 tooltip 带当前档位生效值摘要",
        "当前「适中」档" in (page._w["screen"].toolTip() or ""),
        "实测 %r" % (page._w["screen"].toolTip() or "")[:60])

    print()
    print("3034 presets: %d/%d" % (_ok, _all))
    return 0 if _ok == _all else 1


if __name__ == "__main__":
    sys.exit(main())
