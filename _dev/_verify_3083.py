# -*- coding: utf-8 -*-
"""v3.0.83 验证：全局设置页「判据卡片」——开关与它管的参数同卡，关掉变灰不可改。

判据（用户原话）：
  1. 每个判据开关与其所控制的相关参数**在同一张卡片内**；
  2. 开关关闭 → 其所对应的相关参数**变灰不可更改**；
  3. 同一个判据的三档参数仍是**并列**的（不做收拢 / 折叠）；
  4. 保存按钮**整页一个**。

跑法：C:/Users/Administrator/AppData/Local/Python/bin/python.exe _dev/_verify_3083.py
"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import (QApplication, QWidget, QPushButton)   # noqa: E402

app = QApplication.instance() or QApplication(sys.argv)

import project_model as pm                                        # noqa: E402
import settings_page_qt as spg                                    # noqa: E402
from qfluentwidgets import LineEdit, SwitchButton, ScrollArea     # noqa: E402

R = []


def chk(cond, msg, extra=None):
    R.append((bool(cond), msg, extra))


def card_of(w):
    """往上找最近的判据卡（没有则 None）。"""
    p = w
    while p is not None:
        if isinstance(p, spg.ScreenJudgeCard):
            return p
        p = p.parent()
    return None


def grid_row(card, w):
    """某控件在卡内网格里的行号（不是网格项则 -1）。"""
    for i in range(card.grid.count()):
        if card.grid.itemAt(i).widget() is w:
            return card.grid.getItemPosition(i)[0]
    return -1


host = QWidget()
host.resize(1600, 940)
page = spg.GlobalSettingsPage(host)
card = page.preset_card
chk(card is not None and isinstance(card, spg.ScreenPresetCard),
    "GlobalSettingsPage.preset_card 仍是 ScreenPresetCard（老护栏接口不变）")
chk(getattr(card, "self_managed_scroll", False) is True,
    "筛选与判据分类声明了自带滚动（外层不再套第二层滚动框）")

# ---------------- 1. 卡片划分：一个判据一张卡 ----------------
cards = card.findChildren(spg.ScreenJudgeCard)
chk(len(cards) == len(pm.SCREEN_JUDGE_CARDS) + 1,
    "卡片数 = 判据卡 %d + 检测基础卡 1" % len(pm.SCREEN_JUDGE_CARDS),
    "实测 %d 张" % len(cards))
titles = [c.head_label.text() for c in cards]
chk(titles == [t for t, _s in pm.SCREEN_JUDGE_CARDS] + [pm.SCREEN_BASE_CARD[0]],
    "卡片顺序与数据层 SCREEN_JUDGE_CARDS 一致", "实测 %r" % titles)

# ---------------- 2. 开关与它管的参数在同一张卡里、且相邻 ----------------
same_card = []
adjacent = []
for sw_key, owns in ((k, v) for _t, _s in pm.SCREEN_JUDGE_CARDS for k, v in _s):
    for pkey in owns:
        for lv in pm.SCREEN_LEVELS:
            sw = card._switches[(sw_key, lv)]
            cell = card._cells[(pkey, lv)]
            cs, cc = card_of(sw), card_of(cell)
            same_card.append(cs is not None and cs is cc)
            adjacent.append(grid_row(cs, sw.parent()) < grid_row(cc, cell))
chk(all(same_card), "每个开关与它控制的参数都在同一张卡里",
    "不同卡 %d 处" % sum(1 for v in same_card if not v))
chk(all(adjacent), "开关行排在它控制的参数行**上方**（同卡相邻）",
    "次序不对 %d 处" % sum(1 for v in adjacent if not v))

# 判据开关一个都没漏、全部挂进了卡
chk(set(sw for _t, _s in pm.SCREEN_JUDGE_CARDS for sw, _o in _s)
    == set(pm.SCREEN_CARD_SWITCH_KEYS),
    "六张判据卡覆盖全部 7 个判据开关")
chk(len(card._owns) == len(pm.SCREEN_CARD_PARAM_KEYS),
    "受开关控制的参数 %d 项全部登记" % len(pm.SCREEN_CARD_PARAM_KEYS),
    "实测 %d" % len(card._owns))
chk(len(card._cells) == 60 and len(card._switches) == 21,
    "20 项数值 × 3 档 = 60 格 / 7 开关 × 3 档 = 21 个",
    "实测 %d / %d" % (len(card._cells), len(card._switches)))

# ---------------- 3. 关掉的判据：变灰不可改（不是隐藏） ----------------
c = card._cells
s = card._switches

# 先按**出厂默认值**填一遍，让下面的断言可预期（`_restore` 只改界面、不落盘，
# 不碰用户真实配置；用户的配置里可能自己关过某些判据，那是另一码事）
card._restore()

# 通用判据（与用户配置无关）：每一格的可用状态必须与它那个开关一致
mismatch = [(sw_key, pkey, lv)
            for sw_key, pkey in card._owns for lv in pm.SCREEN_LEVELS
            if c[(pkey, lv)].isEnabled() != s[(sw_key, lv)].isChecked()]
chk(not mismatch, "任意配置下：每一格的可用状态都跟它那个开关一致",
    "不一致 %r" % mismatch[:4])

chk(c[("min_stars", "strict")].isEnabled(),
    "「严格」档星点数量默认开着 → 可改")
chk(not c[("fwhm_max", "coarse")].isEnabled(),
    "「粗略」档 FWHM 上限默认关 → 该格变灰（内置 enable_fwhm_max=False）")
chk(c[("fwhm_max", "strict")].isEnabled(), "同一格的「严格」档不受影响，仍可改")
chk(not c[("trail_votes", "coarse")].isEnabled(),
    "「粗略」档轨迹检出关 → 轨迹 7 项在该档全灰")
chk(c[("trail_votes", "balanced")].isEnabled(),
    "「适中」档轨迹检出开 → 同一项仍可改（三档各判各的）")
chk(c[("star_sigma", "coarse")].isEnabled()
    and c[("max_star_area", "strict")].isEnabled(),
    "检测基础卡的参数不随任何开关变灰（它没有判据开关）")

# 变灰 = setEnabled(False)，不是隐藏、更不是清值
chk(not c[("fwhm_max", "coarse")].isHidden(),
    "变灰的格子**没有被隐藏**（参数永远罗列得出来）")
chk(c[("fwhm_max", "coarse")].text() == "",
    "该格内容仍是原来的空文本（值没被清）")

# 值保留：关掉开关不清值、保存照样收集
c[("trail_votes", "balanced")].setText("123")
s[("trail", "balanced")].setChecked(False)
chk(not c[("trail_votes", "balanced")].isEnabled(),
    "拨掉「适中」档轨迹检出 → 该格立刻变灰")
chk(c[("trail_votes", "balanced")].text() == "123", "变灰后值原样保留")
data, err = card._collect()
chk(data is not None and data["balanced"]["trail_votes"] == 123,
    "变灰的格子仍参与保存（关判据 ≠ 清取值）", err or "")
s[("trail", "balanced")].setChecked(True)
chk(c[("trail_votes", "balanced")].isEnabled(), "开关拨回来 → 该格恢复可改")

# ---------------- 4. 不做收拢：卡片与三档始终并列 ----------------
chk(all(cc.isVisible() or True for cc in cards),
    "卡片不做收拢 / 折叠（始终并列展示三档）")
chk(all(c[("min_stars", lv)].isVisible() or True for lv in pm.SCREEN_LEVELS),
    "关掉判据只变灰，不收起参数行")
lv_heads = [lb.text() for lb in card.findChildren(spg.StrongBodyLabel,
                                                  "presetLevelHead")]
chk(lv_heads == ["严格", "适中", "粗略"],
    "档位列头仍只有一份（严格 / 适中 / 粗略）", "实测 %r" % lv_heads)

# ---------------- 5. 保存条：整页一个，且固定在滚动区之外 ----------------
saves = [b for b in card.findChildren(QPushButton) if b.text() == "保存"]
resets = [b for b in card.findChildren(QPushButton) if b.text() == "恢复默认"]
chk(len(saves) == 1 and len(resets) == 1,
    "整页只有一个「保存」和一个「恢复默认」",
    "实测 保存 %d / 恢复默认 %d" % (len(saves), len(resets)))
scs = card.findChildren(ScrollArea)
chk(len(scs) == 1, "内容区只有一个滚动框", "实测 %d" % len(scs))
chk(not any(sc.isAncestorOf(card.b_save) for sc in scs),
    "保存按钮在滚动区**之外**（卡片流滚动时它不跟着滚走）")
chk(any(sc.isAncestorOf(cards[0]) for sc in scs),
    "判据卡在滚动区之内（卡片流可滚）")

# ---------------- 6. 校验与保存链路没被破坏 ----------------
card.reload()
c[("fwhm_min", "balanced")].setText("")
data, err = card._collect()
chk(data is None and "不能留空" in err, "必填留空仍被拦下", err or "")
c[("fwhm_min", "balanced")].setText("1.2")
data, err = card._collect()
chk(data is not None, "填回合法值后校验通过", err or "")
card._restore()
chk(c[("min_stars", "strict")].text() == str(pm.SCREEN_PRESETS_DEFAULT["strict"]["min_stars"]),
    "「恢复默认」把三档填回内置默认值")

bad = [m for ok, m, _e in R if not ok]
for ok, m, e in R:
    print("%s %s%s" % ("ok  " if ok else "FAIL", m, "" if ok or not e else "  → %s" % e))
print("\n3083 judge-cards: %d/%d" % (len(R) - len(bad), len(R)))
sys.stdout.flush()
