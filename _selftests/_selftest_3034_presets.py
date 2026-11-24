# -*- coding: utf-8 -*-
"""_selftest_3034_presets.py —— v3.0.34 三档筛选参数自定义护栏（离屏 Qt）。

背景：v3.0.14 起「筛选参数」只有严格 / 适中 / 粗略三个档位名，真正的阈值是
`project_model.SCREEN_PRESETS` 里的**硬编码常量**，界面上没有任何入口能看到或
修改。v3.0.34 把它改成「内置默认 + 用户自定义」：处理卡下拉框右侧加一个灰色
齿轮，点开弹出一张卡片，三档并排成三列可改可存，落盘到
`config_dir()/screen_presets.json`。（v3.0.76 起入口搬到顶部「④ 全局设置」页，
项目详情里只留「选哪一档」的下拉框；参数表也从 12 项扩到引擎全集 27 项。
v3.0.77 起识别页也直接调这三档：页面上的值 = 该档全局值 + 本页微调（第 8 节护栏）。
v3.1.25 再补「背景光害」三项（水位 / 坡度 / 方向性）+ 三个判据开关 → 参数表 33 项。）

本护栏七节，越往下越接近真相：
  1. 数据层：内置默认 / 参数表 / 未自定义时等于内置；
  2. 落盘：只存「与内置默认不同的项」，全等于默认时删文件（原子写）；
  3. 坏数据收敛：未知档位/参数、越界、类型错、坏 JSON —— 一律丢弃回退默认；
  4. 交叉校验：fwhm_min > fwhm_max 时丢弃该档 fwhm_max 覆盖；
  5. 端到端：filter_params_for_project 真的读到自定义值（**这条最关键**——
     参数能改但引擎读不到＝白改）；v3.0.36 起含拉线三项透传；
  6. 全局设置页的三档卡结构：4 列（参数名 + 三档）× 33 项（23 数值 + 10 开关）
     = 69 输入框 + 30 开关；所有格子一律可见（v3.0.76 起不再「关掉开关就藏起来」）；
  7. 入口：项目详情里**只剩**选档下拉框（齿轮已迁走），tooltip 指向全局设置页；
  8. v3.0.77 识别页与三档参数的关系：档位下拉整片回填 / 微调只叠在本次运行上且
     **不落盘** / 留空规则 / 落盘往返 / 旧配置迁移 / 换档清空微调 / 写回全局默认关。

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
from qfluentwidgets import (LineEdit, SwitchButton, ToolButton,  # noqa: E402
                            StrongBodyLabel, BodyLabel)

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
    chk("参数表 40 项（v3.0.76 扩到引擎全集，v3.0.77 补 FWHM 上限开关，"
        "v3.1.25 补背景光害三项 + 三个开关，v3.1.145 补星点重影占比上限，"
        "v3.1.146 补大星拉线形状比，v3.1.150 补亮星 FWHM 倍数/取样数/开关，"
        "v3.1.155 补亮星 FWHM 绝对上限 + 开关）",
        len(pm.SCREEN_PARAM_SPECS) == 40,
        "实测 %d" % len(pm.SCREEN_PARAM_SPECS))
    chk("分组键集合 == 参数表键集合（单一出处）",
        set(k for _g, _ks in pm.SCREEN_PARAM_GROUPS for k in _ks)
        == set(s[0] for s in pm.SCREEN_PARAM_SPECS))
    _base = pm.base_filter_params()
    chk("三档同值项内置默认 == 引擎基准值（扩表本身不改任何档位的行为）",
        all(pm.SCREEN_PRESETS_DEFAULT[lv][k] == _base[k]
            for lv in pm.SCREEN_LEVELS
            for k in ("trail_pix_sigma", "trail_min_line_frac", "trail_sig_mean",
                      "trail_downsample", "trail_votes", "trail_max_gap",
                      "max_sky_bg", "enable_min_stars", "enable_fwhm_min",
                      "enable_sat", "enable_sky")))
    # v3.1.110：检测基础四项不再分档 —— 默认值单列一份，同样要与引擎基准一致
    chk("三档共用项（检测基础）默认 == 引擎基准值",
        all(pm.SCREEN_GLOBAL_DEFAULTS[k] == _base[k]
            for k in pm.SCREEN_GLOBAL_KEYS),
        "实测 %r" % {k: (pm.SCREEN_GLOBAL_DEFAULTS[k], _base[k])
                     for k in pm.SCREEN_GLOBAL_KEYS})
    chk("三档表里不含共用项（唯一出处 = global 段）",
        all(k not in pm.SCREEN_PRESETS_DEFAULT[lv]
            for lv in pm.SCREEN_LEVELS for k in pm.SCREEN_GLOBAL_KEYS))
    # v3.0.77：三档与识别页的判据开关一一对应（7 个），且「FWHM 上限 · 启用」
    # 必须与该项的值同步 —— 粗略档 fwhm_max 留空，开关就得是关的，不许自相矛盾。
    # v3.1.150：判据开关从 10 个变 11 个（新增「亮星 FWHM · 启用」）。
    _sw = [s[0] for s in pm.SCREEN_PARAM_SPECS if s[2] == "bool"]
    chk("三档各含 %d 个判据开关（与识别页一一对应）" % len(_sw),
        all(all(k in pm.SCREEN_PRESETS_DEFAULT[lv] for k in _sw)
            for lv in pm.SCREEN_LEVELS),
        "实测 %r" % {lv: len([k for k in pm.SCREEN_PRESETS_DEFAULT[lv] if k in _sw])
                     for lv in pm.SCREEN_LEVELS})
    # v3.1.150：默认口径变了 —— 「亮星 FWHM」三档都开，「平均 FWHM 上限」三档都关
    # （平均值会被背景噪声与检出样本带偏，跨帧不可比，只留作可选）。
    chk("亮星 FWHM 绝对口径三档默认开、相对口径与平均口径三档默认关",
        all(pm.SCREEN_PRESETS_DEFAULT[lv]["enable_fwhm_top_abs"]
            for lv in pm.SCREEN_LEVELS)
        and not any(pm.SCREEN_PRESETS_DEFAULT[lv]["enable_fwhm_top"]
                    for lv in pm.SCREEN_LEVELS)
        and not any(pm.SCREEN_PRESETS_DEFAULT[lv]["enable_fwhm_max"]
                    for lv in pm.SCREEN_LEVELS))
    chk("亮星 FWHM 绝对上限逐档递减（严格 5.5 / 适中 6.0 / 粗略 6.5）",
        [pm.SCREEN_PRESETS_DEFAULT[lv]["fwhm_top_abs"]
         for lv in pm.SCREEN_LEVELS] == [5.5, 6.0, 6.5],
        "实测 %r" % [pm.SCREEN_PRESETS_DEFAULT[lv]["fwhm_top_abs"]
                     for lv in pm.SCREEN_LEVELS])
    chk("阈值留空 ⇒ 对应开关为关（不许自相矛盾）",
        all(pm.SCREEN_PRESETS_DEFAULT[lv]["fwhm_max"] is not None
            or not pm.SCREEN_PRESETS_DEFAULT[lv]["enable_fwhm_max"]
            for lv in pm.SCREEN_LEVELS))
    keys = [s[0] for s in pm.SCREEN_PARAM_SPECS]
    chk("参数表键名与内置默认逐项对应（共用项由 global 段承担）",
        all(set(pm.SCREEN_PRESETS_DEFAULT[lv]) == set(keys) - pm.SCREEN_GLOBAL_KEYS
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
    # v3.1.110：screen_params 现在还叠了「三档共用项」，比的是同一份叠加结果
    _full = lambda lv: dict(pm.SCREEN_PRESETS_DEFAULT[lv], **pm.SCREEN_GLOBAL_DEFAULTS)
    chk("未自定义时 screen_params == 内置默认 + 共用项",
        pm.screen_params("strict") == _full("strict"))
    chk("未知档位回退适中",
        pm.screen_params("nope") == _full("balanced"))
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

    # ================= 6. 全局设置页 · 三档参数卡 ================= #
    print("== 6. 全局设置页 · 三档参数卡 ==")
    import settings_page_qt as spg
    eff = pm.screen_presets_effective()
    eff["strict"]["min_stars"] = 71
    assert pm.save_screen_presets(eff)
    host = QWidget()
    host.resize(1600, 940)
    page = spg.GlobalSettingsPage(host)
    card = page.preset_card
    cells = card.findChildren(LineEdit, "presetCell")
    # v3.1.110：检测基础四项三档共用 → 每项只一格（22×3 + 5×1 = 71）
    chk("输入框 74 个（23 数值项 × 3 档 + 5 共用项 × 1）", len(cells) == 74,
        "实测 %d" % len(cells))
    sws = card.findChildren(SwitchButton)
    chk("开关 36 个（12 个判据开关 × 3 档）", len(sws) == 36, "实测 %d" % len(sws))
    heads = [lb.text() for lb in card.findChildren(StrongBodyLabel, "presetLevelHead")]
    chk("列头是严格 / 适中 / 粗略三档",
        heads == ["严格", "适中", "粗略"], "实测 %r" % heads)
    chk("打开时载入当前生效值（strict.min_stars=71）",
        card._cells[("min_stars", "strict")].text() == "71",
        "实测 %r" % card._cells[("min_stars", "strict")].text())
    chk("「粗略」档 FWHM 上限留空（＝关闭上限）",
        card._cells[("fwhm_max", "coarse")].text() == "",
        "实测 %r" % card._cells[("fwhm_max", "coarse")].text())
    chk("浮点项保留小数形态（1.3 不显示成 1）",
        card._cells[("star_sigma", pm.SCREEN_GLOBAL_SECTION)].text() == "1.3",
        "实测 %r" % card._cells[("star_sigma", pm.SCREEN_GLOBAL_SECTION)].text())

    # v3.0.76：三档扩到引擎全集，「所有参数都罗列出来」——新增项也必须有格子
    new_num = ("trail_pix_sigma", "trail_min_line_frac", "trail_sig_mean",
               "trail_downsample", "trail_votes", "trail_max_gap", "max_sky_bg")
    new_g = ("star_percentile", "min_star_area", "max_star_area",
             "max_ghost_ratio")
    new_sw = ("enable_min_stars", "enable_fwhm_min", "enable_sat", "enable_sky",
              "enable_fwhm_max")
    chk("新增的分档数值项都有输入格",
        all((k, lv) in card._cells for k in new_num for lv in pm.SCREEN_LEVELS))
    chk("新增的三档共用项各一格（global 段）",
        all((k, pm.SCREEN_GLOBAL_SECTION) in card._cells for k in new_g))
    chk("新增的 5 个判据开关都有开关格",
        all((k, lv) in card._switches for k in new_sw for lv in pm.SCREEN_LEVELS))
    chk("所有格子一律可见（不再「关掉开关就藏起来」）",
        not any(e.isHidden() for e in card._cells.values()),
        "被隐藏 %r" % [k for k, e in card._cells.items() if e.isHidden()])

    # 标签不许被裁：定宽 + 右对齐的 QLabel 一旦装不下，会从**左侧**切掉字
    names = [s[1] for s in pm.SCREEN_PARAM_SPECS]
    lbls = [b for b in card.findChildren(BodyLabel)
            if b.width() == spg.ScreenPresetCard.LABEL_W
            and b.text().replace("（共用）", "") in names]
    chk("参数名标签全部找齐（%d 个）" % len(names), len(lbls) == len(names),
        "实测 %d" % len(lbls))
    clipped = [(b.text(), b.fontMetrics().horizontalAdvance(b.text()))
               for b in lbls
               if b.fontMetrics().horizontalAdvance(b.text())
               > spg.ScreenPresetCard.LABEL_W]
    chk("参数名标签都不超出 LABEL_W(%d)（超出会被裁掉左侧字符）"
        % spg.ScreenPresetCard.LABEL_W, not clipped, "超宽 %r" % clipped)
    chk("可留空项的输入框带「留空」提示",
        "留空" in card._cells[("fwhm_max", "coarse")].placeholderText()
        and "留空" in card._cells[("max_elongated_ratio", "coarse")].placeholderText(),
        "实测 %r / %r" % (card._cells[("fwhm_max", "coarse")].placeholderText(),
                          card._cells[("max_elongated_ratio", "coarse")].placeholderText()))
    chk("必填项的输入框没有「留空」提示",
        not card._cells[("min_stars", "strict")].placeholderText())

    # 校验：必填留空 / 交叉越界 / 超范围 —— 三种都不许写进配置
    card._cells[("fwhm_min", "balanced")].setText("")
    data, err = card._collect()
    chk("必填项留空 → 报错且点名档位+参数",
        data is None and "不能留空" in err and "适中" in err and "FWHM 下限" in err,
        "实测 %r" % err)
    card._cells[("fwhm_min", "balanced")].setText("1.2")
    card._cells[("fwhm_min", "strict")].setText("9.0")
    data, err = card._collect()
    chk("下限 > 上限 → 报错", data is None and "不能大于上限" in err, "实测 %r" % err)
    card._cells[("fwhm_min", "strict")].setText("1.8")
    card._cells[("max_sky_bg", "strict")].setText("99")   # 新项共用同一套区间
    data, err = card._collect()
    chk("新项（背景天光上限）超出范围 → 报错且带区间",
        data is None and "超出范围" in err, "实测 %r" % err)
    card._cells[("max_sky_bg", "strict")].setText("0.3")

    # 恢复默认：只改格子、不落盘
    card._restore()
    chk("恢复默认把格子填回内置默认",
        card._cells[("min_stars", "strict")].text() == "80",
        "实测 %r" % card._cells[("min_stars", "strict")].text())
    chk("恢复默认**不落盘**（仍需点保存）",
        pm.screen_params("strict")["min_stars"] == 71,
        "实测 %r" % pm.screen_params("strict")["min_stars"])

    # 保存：落盘；页面不关框，改在页内给提示
    card._cells[("min_stars", "strict")].setText("55")
    card._cells[("fwhm_max", "coarse")].setText("")          # 留空 = 关闭上限
    card._save()
    chk("保存后页内提示成功", "已保存" in card.lb_err.text(),
        "实测 %r" % card.lb_err.text())
    chk("保存后落盘生效", pm.screen_params("strict")["min_stars"] == 55,
        "实测 %r" % pm.screen_params("strict")["min_stars"])
    chk("留空的 FWHM 上限存成 None（＝关闭）",
        pm.screen_params("coarse")["fwhm_max"] is None,
        "实测 %r" % pm.screen_params("coarse")["fwhm_max"])
    pm.reset_screen_presets()

    # ================= 7. 入口：处理卡只剩「选档位」 ================= #
    print("== 7. 项目详情里只留「选档位」 ==")
    detail = pl.ProjectDetailView(None)
    detail.load_project(pm.default_project("入口"))
    detail.resize(1600, 940)
    detail.show()
    for _ in range(6):
        app.processEvents()
    gear_like = [b for b in detail.findChildren(ToolButton, "formIconBtn")
                 if "筛选参数" in (b.toolTip() or "")]
    chk("处理卡里不再有筛选参数齿轮入口（v3.0.76 已迁到全局设置页）",
        len(gear_like) == 0, "实测 %d 个" % len(gear_like))
    tip = detail._w["screen"].toolTip() or ""
    chk("下拉框仍能选三档", detail._w["screen"].count() == 3,
        "实测 %d" % detail._w["screen"].count())
    chk("下拉框 tooltip 仍带当前档位摘要", "当前「适中」档" in tip,
        "实测 %r" % tip[:80])
    chk("下拉框 tooltip 指向全局设置页", "全局设置" in tip, "实测 %r" % tip[:160])

    # 主程序里真的挂上了第四页
    import astro_filter_gui_qt as gq
    chk("主程序导入得到全局设置页模块", gq.settings_page_qt is not None)

    # ================= 8. 识别页：档位 + 微调（v3.0.77） ================= #
    # 用户口径：识别页应当直接调用全局三档参数，页面上改的只算微调、不覆盖全局；
    # 另给一个选项让用户自行决定要不要把微调写回全局。本节守住整条链。
    print("== 8. 识别页直接调用三档参数 ==")

    class _AppStub:
        def geometry_str(self):
            return "1440x900+0+0"

        def save_config_now(self):
            return True

    def _new_page():
        pg = gq.FilterPageQt(_AppStub())
        pg._ask = lambda *a, **k: True      # 挡掉确认框（自动确认）
        return pg

    pm.reset_screen_presets()
    fpg = _new_page()
    chk("参数卡顶部有「预设档位」下拉，三档齐",
        [fpg.level_box.itemText(i) for i in range(fpg.level_box.count())]
        == ["严格", "适中", "粗略"])
    chk("首次打开默认「适中」", fpg._screen_level == "balanced")
    chk("数值格 28 个 / 判据开关 12 个，键名全在参数表里",
        len(fpg.params_vars) == 28 and len(fpg.judge_switches) == 12
        and set(fpg._row_by_key) <= pm.SCREEN_PARAM_KEYS,
        "格 %d 开关 %d" % (len(fpg.params_vars), len(fpg.judge_switches)))
    chk("按「适中」档整片回填（最少星点 30→50、FWHM 上限 6.0→5.0）",
        fpg.params_vars["min_stars"].text() == "50"
        and fpg.params_vars["fwhm_max"].text() == "5.0",
        "实测 %r / %r" % (fpg.params_vars["min_stars"].text(),
                          fpg.params_vars["fwhm_max"].text()))
    chk("未微调时：摘要写「与…档一致」、勾选框不可用、微调为空",
        fpg.level_note.text() == "与「适中」档一致" and not fpg.wb_sw.isEnabled()
        and fpg._collect_overlay()[0] == {})
    chk("与一键执行同一条合成链：识别页「适中」档 == 一键执行「适中」档",
        fpg.get_params() == pm.filter_params_for_project({"screen": "balanced"}))

    fpg.params_vars["min_stars"].setText("77")
    fpg.judge_switches["trail"].setChecked(False)
    ov, bad = fpg._collect_overlay()
    chk("微调被逐项识别（最少星点 77、轨迹检出关）",
        ov == {"min_stars": 77.0, "trail": False} and not bad,
        "实测 %r %r" % (ov, bad))
    chk("微调行带 • 标记、摘要报数、勾选框转为可用",
        fpg._row_by_key["min_stars"][1].text().startswith("• ")
        and "已微调 2 项" in fpg.level_note.text() and fpg.wb_sw.isEnabled(),
        "实测 %r / %r" % (fpg._row_by_key["min_stars"][1].text(),
                          fpg.level_note.text()))
    _fp = fpg.get_params()
    chk("微调盖过档位值，没动的项仍取档位值",
        _fp["min_stars"] == 77 and _fp["enable_trail"] is False
        and _fp["fwhm_max"] == 5.0, "实测 %r" % _fp)
    chk("微调**不落盘**：全局「适中」档没被改动",
        pm.screen_params("balanced")["min_stars"] == 50
        and pm.screen_params("balanced")["trail"] is True)

    fpg.params_vars["max_sky_bg"].setText("")
    chk("不允许留空的项留空 → 计入非法（会弹窗拦下）",
        fpg._collect_overlay()[1] == ["max_sky_bg"],
        "实测 %r" % fpg._collect_overlay()[1])
    fpg.params_vars["max_sky_bg"].setText("0.30")
    fpg.params_vars["fwhm_max"].setText("")
    _ov2, _bad2 = fpg._collect_overlay()
    chk("允许留空的 FWHM 上限留空 → 微调为 None 且引擎关掉上限判据",
        _ov2.get("fwhm_max", "缺失") is None and not _bad2
        and fpg.get_params()["enable_fwhm_max"] is False,
        "实测 %r %r" % (_ov2, _bad2))

    _cfg = fpg.collect_config()
    chk("落盘格式 = 档位 + 微调（不再存一份全量快照）",
        _cfg["screen_level"] == "balanced" and "params" not in _cfg
        and _cfg["screen_overlay"].get("min_stars") == 77.0,
        "实测 %r" % _cfg.get("screen_overlay"))
    _fpg2 = _new_page()
    _fpg2.apply_config(_cfg)
    chk("回填后微调原样恢复",
        _fpg2.params_vars["min_stars"].text() == "77"
        and _fpg2._collect_overlay()[0].get("trail") is False,
        "实测 %r" % _fpg2._collect_overlay()[0])

    _base2 = pm.base_filter_params()
    _fpg3 = _new_page()
    _fpg3.apply_config({"params": {k: float(_base2[k]) for k in _fpg3.params_vars},
                        "judges": {j: bool(_base2["enable_" + j])
                                   for j in _fpg3.judge_switches}})
    chk("旧配置（全等于出厂基准）迁移后**没有**微调（不会满屏 • 标记）",
        _fpg3._collect_overlay()[0] == {},
        "实测 %r" % _fpg3._collect_overlay()[0])
    _fpg4 = _new_page()
    _fpg4.apply_config({"params": {"min_stars": 99}, "judges": {"trail": False}})
    chk("旧配置里真正改过的两项被迁移成微调",
        sorted(_fpg4._collect_overlay()[0]) == ["min_stars", "trail"],
        "实测 %r" % sorted(_fpg4._collect_overlay()[0]))

    _fpg4.level_box.setCurrentIndex(0)
    chk("换到「严格」档：整片回填、微调清空",
        _fpg4._screen_level == "strict"
        and _fpg4.params_vars["min_stars"].text() == "80"
        and _fpg4.params_vars["fwhm_max"].text() == "3.5"
        and _fpg4._collect_overlay()[0] == {},
        "实测 %s %r" % (_fpg4._screen_level, _fpg4._collect_overlay()[0]))
    _fpg4.level_box.setCurrentIndex(2)
    chk("换到「粗略」档：FWHM 上限留空且开关自动为关（该档内置就是关的）",
        _fpg4._screen_level == "coarse" and _fpg4.params_vars["fwhm_max"].text() == ""
        and _fpg4.judge_switches["fwhm_max"].isChecked() is False)
    _g4 = _fpg4.get_params()
    chk("粗略档引擎参数：上限 / 拉线 / 轨迹三条判据都关",
        _g4["enable_fwhm_max"] is False and _g4["enable_trail"] is False
        and _g4["enable_elong"] is False)

    _fpg4.level_box.setCurrentIndex(1)
    _fpg4.params_vars["min_stars"].setText("12")
    _fpg4._restore_level()
    chk("「还原为本档」：清空微调、参数回到该档全局值",
        _fpg4.params_vars["min_stars"].text() == "50"
        and _fpg4._collect_overlay()[0] == {})

    _fpg4.wb_sw.setChecked(False)
    chk("不勾「一并保存」→ 微调只作用于本次运行，全局纹丝不动",
        _fpg4._maybe_write_back_overlay({"min_stars": 44}) is False
        and pm.screen_params("balanced")["min_stars"] == 50)
    _fpg4.params_vars["min_stars"].setText("33")
    _fpg4.wb_sw.setChecked(True)
    chk("勾了「一并保存」→ 写进全局该档，页面微调随之清空",
        _fpg4._maybe_write_back_overlay(_fpg4._collect_overlay()[0]) is True
        and pm.screen_params("balanced")["min_stars"] == 33
        and _fpg4._collect_overlay()[0] == {},
        "实测 %r" % pm.screen_params("balanced")["min_stars"])
    chk("写回未知键直接失败（不许往全局塞脏键）",
        pm.merge_screen_overlay_into_preset("balanced", {"nope": 1})[0] is False)
    pm.reset_screen_presets()

    print()
    print("3034 presets: %d/%d" % (_ok, _all))
    return 0 if _ok == _all else 1


if __name__ == "__main__":
    sys.exit(main())
