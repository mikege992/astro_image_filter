# -*- coding: utf-8 -*-
"""_dev/_verify_3082.py —— v3.0.82 全局设置入口位置 + 设置页分类骨架 验证。

覆盖：
  1. 尺寸常量 SETTINGS_NAV_W（左栏宽度，唯一出处 ui_metrics）
  2. 分类清单 SETTINGS_SECTIONS 的形状（key 唯一 / 标题 / 内容工厂）
  3. 设置页结构：左栏行数 = 右页数 = 分类数；preset_card 属性仍在；切分类跟着切内容
  4. 导航：设置脱离导航组、独立成段；两段高亮**互斥**（切来切去都对）
  5. _seg_clear 本身：清完无当前项（paintEvent 随即不画高亮）
"""
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["ASTRO_FILTER_CONFIG_DIR"] = tempfile.mkdtemp(prefix="aif_st3082_")

from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

app = QApplication.instance() or QApplication(sys.argv)

import ui_metrics as M          # noqa: E402
import settings_page_qt as spg  # noqa: E402
import astro_filter_gui_qt as gq  # noqa: E402

R = []


def chk(cond, msg, extra=""):
    R.append((bool(cond), msg + (("  实测=%r" % (extra,)) if extra != "" else "")))


# ---------------- 1. 尺寸常量 ----------------
chk(M.SETTINGS_NAV_W == 160, "ui_metrics.SETTINGS_NAV_W = 160", M.SETTINGS_NAV_W)
chk(M.SETTINGS_NAV_W % 8 == 0, "左栏宽度落在 8pt 主格上", M.SETTINGS_NAV_W)

# ---------------- 2. 分类清单 ----------------
secs = spg.SETTINGS_SECTIONS
keys = [s[0] for s in secs]
chk(len(secs) == 6, "分类清单 6 类", len(secs))
chk(len(set(keys)) == len(keys), "分类 key 不重复", keys)
chk(all(s[1] for s in secs), "每类都有标题")
chk(all(callable(s[3]) for s in secs), "每类都有内容工厂")
chk("screen" in keys, "含「筛选与判据」")

# ---------------- 3. 页面结构 ----------------
host = QWidget()
host.resize(1600, 940)
page = spg.GlobalSettingsPage(host)

chk(page.nav.count() == len(secs), "左栏行数 = 分类数", page.nav.count())
chk(page.stack.count() == len(secs), "右侧内容页数 = 分类数", page.stack.count())
chk(page.nav.currentRow() == 0, "默认选中第一类", page.nav.currentRow())
chk(page.stack.currentIndex() == 0, "右侧默认显示第一类", page.stack.currentIndex())
chk(isinstance(page.preset_card, spg.ScreenPresetCard),
    "preset_card 仍是 ScreenPresetCard（3034 依赖）",
    type(page.preset_card).__name__)
chk(page.nav.parentWidget().maximumWidth() == M.SETTINGS_NAV_W,
    "左栏定宽 = SETTINGS_NAV_W",
    page.nav.parentWidget().maximumWidth())

page.nav.setCurrentRow(3)
chk(page.stack.currentIndex() == 3, "点第 4 类 → 右侧切到第 4 页",
    page.stack.currentIndex())
page.nav.setCurrentRow(0)

tips = [page.nav.item(i).toolTip() for i in range(page.nav.count())]
chk(all(tips), "每类都有 tooltip 说明", tips)

ph = page._bodies.get("paths")
chk(isinstance(ph, spg._Placeholder), "「文件与路径」是占位卡（本轮未接入真实项）",
    type(ph).__name__)

page.reload()
page.refresh_theme_colors()

# ---------------- 4. 导航：设置独立成段、两段互斥 ----------------
win = gq.MainWindow()
chk(win.settings_page is not None, "主窗口有设置页")
chk(win.nav_set is not None, "顶部有独立的设置段 nav_set")
chk("settings" not in getattr(win.nav_seg, "items", {}),
    "导航组里不再有 settings", list(getattr(win.nav_seg, "items", {}).keys()))
chk(list(getattr(win.nav_set, "items", {}).keys()) == ["settings"],
    "设置段只有一项", list(getattr(win.nav_set, "items", {}).keys()))

win._switch_page("settings")
chk(win.stackedWidget.currentWidget() is win.settings_page,
    "切到设置页 → 内容区是设置页")
chk(win.nav_set.currentRouteKey() == "settings", "设置段高亮",
    win.nav_set.currentRouteKey())
chk(win.nav_seg.currentRouteKey() is None, "左侧导航不高亮（互斥）",
    win.nav_seg.currentRouteKey())
chk(win._last_page == "settings", "_last_page 记住 settings", win._last_page)

win._switch_page("filter")
chk(win.stackedWidget.currentWidget() is win.filter_page, "切回筛选页")
chk(win.nav_seg.currentRouteKey() == "filter", "左侧高亮回到 filter",
    win.nav_seg.currentRouteKey())
chk(win.nav_set.currentRouteKey() is None, "设置段取消高亮（互斥）",
    win.nav_set.currentRouteKey())

win._switch_page("settings")
win._switch_page("library")
chk(win.nav_seg.currentRouteKey() == "library", "再切项目库高亮正确",
    win.nav_seg.currentRouteKey())
chk(win.nav_set.currentRouteKey() is None, "设置段仍不高亮",
    win.nav_set.currentRouteKey())

# ---------------- 5. _seg_clear 本身 ----------------
gq._seg_clear(win.nav_seg)
chk(win.nav_seg.currentItem() is None, "_seg_clear 后无当前项（不画高亮）")

ok = all(c for c, _ in R)
for c, m in R:
    print(("  ok   " if c else "  FAIL ") + m)
print("3082 验证：%d/%d" % (sum(1 for c, _ in R if c), len(R)))
sys.stdout.flush()
os._exit(0 if ok else 1)
