# -*- coding: utf-8 -*-
"""v3.0.84 验证：设置页三区布局 / 三级留白 / 分区折叠（含持久化）/ 卡头摘要。

配置目录用临时目录隔离（绝不碰 %APPDATA% 里的真实配置）。
"""
import os
import sys
import json
import shutil
import tempfile

TMP = tempfile.mkdtemp(prefix="st3084_")
os.environ["ASTRO_FILTER_CONFIG_DIR"] = TMP
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import project_model as pm                                    # noqa: E402
assert pm.config_dir() == TMP, "配置目录没被隔离，拒绝继续"

from PySide6.QtWidgets import (QApplication, QWidget, QScrollArea)   # noqa: E402
from PySide6.QtCore import QPoint                                    # noqa: E402

app = QApplication(sys.argv)

import settings_page_qt as spg                                # noqa: E402
from qfluentwidgets import StrongBodyLabel, CaptionLabel      # noqa: E402
import ui_metrics as M                                        # noqa: E402

_ok = 0
_all = 0


def chk(name, cond, got=""):
    global _ok, _all
    _all += 1
    if cond:
        _ok += 1
        print("  ok %d  %s" % (_all, name))
    else:
        print("  XX %d  %s   实测 %s" % (_all, name, got))


def in_scroll(w):
    p = w.parentWidget()
    while p is not None:
        if isinstance(p, QScrollArea):
            return True
        p = p.parentWidget()
    return False


host = QWidget()
host.resize(1600, 940)
host.show()
app.processEvents()


def new_page():
    """新建一个页面并显示（拿到真实几何）。"""
    page = spg.GlobalSettingsPage(host)
    page.resize(1400, 900)
    page.show()
    for _ in range(3):
        app.processEvents()
    return page


print("== 1. 三区结构与数据层同源 ==")
page = new_page()
card = page.preset_card
secs = card._sections
chk("分区数与数据层一致（3）",
    len(secs) == len(pm.SCREEN_JUDGE_SECTIONS) == 3, len(secs))
chk("分区键与顺序 = 数据层",
    [s.key for s in secs] == [s[0] for s in pm.SCREEN_JUDGE_SECTIONS],
    [s.key for s in secs])
chk("各区卡数 = 数据层（4 / 2 / 1）",
    [s.body_layout.count() for s in secs]
    == [len(ks) for _s, _t, _n, ks in pm.SCREEN_JUDGE_SECTIONS],
    [s.body_layout.count() for s in secs])
chk("区头「N 项」文案",
    [s.lb_count.text() for s in secs] == ["4 项", "2 项", "1 项"],
    [s.lb_count.text() for s in secs])
chk("卡片总数 = 判据卡 6 + 基础卡 1",
    sum(s.body_layout.count() for s in secs) == 7,
    sum(s.body_layout.count() for s in secs))

print("== 2. 三级留白节奏（全部取自 ui_metrics）==")
for s in secs:
    s.parentWidget()          # noqa: B018  确认 parent 拿得到
iv = secs[0].parentWidget().layout()
chk("区之间 = SETTINGS_GROUP_GAP(%d)" % M.SETTINGS_GROUP_GAP,
    iv.spacing() == M.SETTINGS_GROUP_GAP, iv.spacing())
chk("卡之间 = GAP_SM(%d)" % M.GAP_SM,
    secs[0].body_layout.spacing() == M.GAP_SM, secs[0].body_layout.spacing())
first_card = secs[0].body_layout.itemAt(0).widget()
chk("卡内行间 = ROW_GAP(%d)" % M.ROW_GAP,
    first_card.grid.verticalSpacing() == M.ROW_GAP,
    first_card.grid.verticalSpacing())
chk("三级严格递增：分区 32 > 卡间 8 > 卡内 4",
    iv.spacing() > secs[0].body_layout.spacing() > first_card.grid.verticalSpacing())
chk("区头高度 = SETTINGS_GROUP_HEAD_H(%d)" % M.SETTINGS_GROUP_HEAD_H,
    secs[0].head.height() == M.SETTINGS_GROUP_HEAD_H, secs[0].head.height())

print("== 3. 档位列头固定在滚动区外 ==")
heads = card._head_labels
chk("列头仍是严格 / 适中 / 粗略三个（老护栏的判据）",
    [h.text() for h in heads] == ["严格", "适中", "粗略"], [h.text() for h in heads])
chk("列头不在滚动区里（卡片滚它不滚）",
    not any(in_scroll(h) for h in heads))
cell = card._cells[("min_stars", "strict")]
chk("输入格仍在滚动区里", in_scroll(cell))
head_box = heads[0].parentWidget()
chk("列头网格与卡片同宽（都限到 CARD_MAX_W）",
    head_box.width() == card.CARD_MAX_W,
    (head_box.width(), card.CARD_MAX_W))
chk("列头网格左缘 = 卡内网格左缘（同为 PAD_PAGE 起算）",
    head_box.mapTo(host, QPoint(0, 0)).x()
    == first_card.mapTo(host, QPoint(0, 0)).x(),
    (head_box.mapTo(host, QPoint(0, 0)).x(),
     first_card.mapTo(host, QPoint(0, 0)).x()))
chk("列头内容宽 = 卡片内容宽（两边都减左右 PAD_CARD）",
    head_box.width() - M.PAD_CARD[0] - M.PAD_CARD[2]
    == card.CARD_MAX_W - M.PAD_CARD[0] - M.PAD_CARD[2],
    (head_box.width(), card.CARD_MAX_W))
lbl_heads = [lb for lb in card.findChildren(StrongBodyLabel, "presetLevelHead")]
chk("列头 objectName 未被改动（findChildren 仍找得到）", len(lbl_heads) == 3,
    len(lbl_heads))

print("== 4. 默认全展开 + 格子永远不隐藏 ==")
chk("三个分区默认都是展开的",
    not any(s.body.isHidden() for s in secs),
    [s.body.isHidden() for s in secs])
chk("所有输入格 isHidden 全为 False（老护栏判据）",
    not any(e.isHidden() for e in card._cells.values()),
    [k for k, e in card._cells.items() if e.isHidden()])

print("== 5. 点区头收起 / 展开 ==")
s0 = secs[0]
s0.toggle()
app.processEvents()
chk("收起后卡体隐藏", s0.body.isHidden())
chk("收起后区头还在（否则再也打不开）", not s0.head.isHidden())
chk("收起后格子本身仍不算「被隐藏」",
    not any(e.isHidden() for e in card._cells.values()),
    [k for k, e in card._cells.items() if e.isHidden()])
chk("收起后「N 项」照显", s0.lb_count.text() == "4 项", s0.lb_count.text())
s0.toggle()
app.processEvents()
chk("再点一下又展开", not s0.body.isHidden())

print("== 6. 折叠态落 settings.json（本页是这条链路的第一个使用方）==")
secs[1].toggle()                       # 收起「画面整体」
app.processEvents()
sp = pm.settings_path()
chk("settings.json 写在配置目录里", sp == os.path.join(TMP, "settings.json"), sp)
chk("文件真的落盘了", os.path.isfile(sp))
saved = json.load(open(sp, encoding="utf-8"))
chk("存的是分区键列表",
    saved.get("ui", {}).get(spg.UI_KEY_COLLAPSED) == ["frame"], saved)
page2 = new_page()                     # 重新构造一次页面
chk("重开后「画面整体」仍是收起的",
    page2.preset_card._sections[1].body.isHidden())
chk("重开后另外两区照旧展开",
    not page2.preset_card._sections[0].body.isHidden()
    and not page2.preset_card._sections[2].body.isHidden())
page2.preset_card._sections[1].toggle()      # 再点回来（全展开）
app.processEvents()
saved2 = json.load(open(sp, encoding="utf-8"))
chk("全部展开时把这个键删掉（不留垃圾键）",
    spg.UI_KEY_COLLAPSED not in (saved2.get("ui") or {}), saved2.get("ui"))

print("== 7. 卡头状态摘要 ==")
trail_lb = [lb for lb, keys in card._summaries if "trail" in keys][0]


def want(keys):
    """按当前开关状态算出应有的摘要文案（不依赖出厂默认值）。"""
    on = [pm.SCREEN_LEVELS[lv] for lv in card._levels
          if any(card._switches[(k, lv)].isChecked() for k in keys)]
    if not on:
        return "三档都关"
    if len(on) == len(card._levels):
        return "三档都开"
    return " · ".join(on)


chk("初始摘要与开关状态一致", trail_lb.text() == want(("trail",)),
    (trail_lb.text(), want(("trail",))))
card._switches[("trail", "balanced")].setChecked(False)
app.processEvents()
chk("关掉「适中」档 → 摘要里不再出现「适中」",
    trail_lb.text() == want(("trail",)) and "适中" not in trail_lb.text(),
    (trail_lb.text(), want(("trail",))))
for lv in card._levels:
    card._switches[("trail", lv)].setChecked(False)
app.processEvents()
chk("三档都关 → 摘要「三档都关」", trail_lb.text() == "三档都关", trail_lb.text())
card._switches[("trail", "strict")].setChecked(True)
app.processEvents()
chk("只开「严格」→ 摘要「严格」", trail_lb.text() == "严格", trail_lb.text())
card.reload()
app.processEvents()
chk("reload 后摘要与开关状态重新一致",
    trail_lb.text() == want(("trail",)), (trail_lb.text(), want(("trail",))))
chk("至少有一张卡三档全开（摘要写「三档都开」）",
    any(lb.text() == "三档都开" for lb, _k in card._summaries),
    [lb.text() for lb, _k in card._summaries])
base_card = secs[2].body_layout.itemAt(0).widget()
chk("检测基础卡（无开关）摘要固定「始终可调」",
    base_card.sum_label.text() == "始终可调", base_card.sum_label.text())

print("== 8. 关掉判据仍只灰该档那一格（v3.0.83 行为没退化）==")
card._switches[("trail", "coarse")].setChecked(False)
app.processEvents()
chk("粗略档轨迹参数变灰",
    not card._cells[("trail_votes", "coarse")].isEnabled())
chk("严格档同一项仍可改",
    card._cells[("trail_votes", "strict")].isEnabled())
card.reload()

print("\n==== 3084 汇总：%d/%d 通过 ====" % (_ok, _all))
shutil.rmtree(TMP, ignore_errors=True)
sys.stdout.flush()
