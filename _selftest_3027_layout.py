# -*- coding: utf-8 -*-
"""_selftest_3027_layout.py —— v3.0.27 详情页栅格排版护栏（离屏 Qt）。

取代 v3.0.25 的「限宽对齐」测试（那套做法已废弃）：v3.0.27 把详情页表单改成
栅格（FormGrid），对齐由 QGridLayout 的列保证，不再依赖人工宽度常量。本测试
只取「卡片的直接子控件」（即栅格放置的那一层，坐标同空间），逐项核对：

  1. 同卡所有标签右缘落在同一条竖线上，标签列宽 == FORM_LABEL_W（跨卡统一）；
  2. 同卡同列控件左缘一致（双列卡两条线，单列卡一条线）；
  3. 双列卡两列等宽；单列卡控件右缘 == 卡片内容右缘（不参差、不溢出）；
  4. _w 里登记的所有输入控件高 == FORM_CTRL_H；行节距 == 32（8×4，v3.0.29）；
  5. 行内按钮定宽（添加 / 扫描 / 删除选中）——不被布局抻成长条；
  6. 数值参数格宽度 >= FORM_CELL_MIN_W（增益 / 温度 / 容差不再被挤到截断）；
  7. 无横向滚动条；1600x940 纵向免滚（v3.0.30 三卡合并入处理卡后实测 -72px）；
  8. 帧组卡目录行：路径框 <= FORM_PATH_W，两个动作按钮定宽；
  9. 结构：统计小字归位页头、继承摘要归位帧组卡、区块分割线占一整行节距。

离屏运行：QT_QPA_PLATFORM=offscreen（几何真实，配色假象不影响本测试）。
"""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import sys

from PySide6.QtWidgets import (QApplication, QLabel, QWidget, QLineEdit,  # noqa: E402
                               QComboBox, QAbstractSpinBox, QScrollArea)
from qfluentwidgets import (CardWidget, PushButton, StrongBodyLabel,  # noqa: E402
                            ToolButton)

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


def is_field(w):
    return isinstance(w, (QLineEdit, QComboBox, QAbstractSpinBox))


def slot(w):
    """栅格槽位：输入控件本身，或「输入框 + 按钮」/参数格这类组合体。"""
    return is_field(w) or (type(w) is QWidget and w.layout() is not None)


def main():
    app = QApplication.instance() or QApplication([])
    page = pl.ProjectDetailView(None)
    proj = pm.default_project()
    proj["name"] = "栅格排版测试"
    page.load_project(proj)
    page.resize(1600, 940)
    page.show()
    for _ in range(3):
        app.processEvents()

    sa = page.findChild(QScrollArea)
    inner = sa.widget()
    cards = {}
    for c in inner.findChildren(CardWidget):
        title = ""
        for lb in c.findChildren(StrongBodyLabel):
            title = lb.text()
            break
        if title:
            cards[title] = c

    print("== 1. 标签列：右缘成一条竖线 + 全页同宽 ==")
    rights_all = {}
    for name, card in cards.items():
        lbs = [c for c in card.children()
               if isinstance(c, QLabel) and c.isVisible() and c.text()
               and c.width() == pl.FORM_LABEL_W]
        if not lbs:
            continue
        rights = sorted({lb.x() + lb.width() for lb in lbs})
        rights_all[name] = rights
        # 单列卡只应有一条线；双列卡第二条是第二列表签（首列仍必须是 128）
        chk("%s 卡 %d 个标签：首列右缘 %d、共 %d 条竖线"
            % (name, len(lbs), rights[0], len(rights)),
            rights[0] == 12 + pl.FORM_LABEL_W and len(rights) <= 2)
    chk("跨卡首列标签右缘一致（都是 %d）" % (12 + pl.FORM_LABEL_W),
        all(r[0] == 12 + pl.FORM_LABEL_W for r in rights_all.values()),
        str(rights_all))

    print("== 2. 同卡同列控件左缘一致 ==")
    for name, card in cards.items():
        slots = [c for c in card.children()
                 if isinstance(c, QWidget) and c.isVisible() and slot(c)]
        if not slots:
            continue
        # 跨满整卡内容的项（区块分割线、整行参数格）从卡片内边距起排，
        # 不算「控件列的一条线」，单独排除后再数
        row_full = card.width() - 24
        xs = sorted({c.x() for c in slots if c.width() < row_full})
        chk("%s 卡控件列左缘 %s（<=2 条线）" % (name, xs), len(xs) <= 2)

    print("== 3. 列宽：右缘对齐到卡片内容右缘 / 列间距 ==")
    for name, card in cards.items():
        slots = [c for c in card.children()
                 if isinstance(c, QWidget) and c.isVisible() and slot(c)]
        if not slots:
            continue
        right = card.width() - 12
        label_xs = {c.x() for c in card.children()
                    if isinstance(c, QLabel) and c.isVisible()
                    and c.width() == pl.FORM_LABEL_W}
        bad = []
        for c in slots:
            r = c.x() + c.width()
            if r == right or (r + pl.FORM_COL_GAP) in label_xs:
                continue
            bad.append((c.x(), c.width(), r))
        chk("%s 卡槽位右缘要么到内容右缘 %d、要么距下一列表签 %d（越界 %s）"
            % (name, right, pl.FORM_COL_GAP, bad), not bad)
        # 同一行放两个字段的行：两列必须等宽
        by_y = {}
        for c in slots:
            by_y.setdefault(c.y(), []).append(c)
        for y, grp in by_y.items():
            if len(grp) == 2:
                # v3.0.29：允许 ±1px——QGridLayout 均分宽度时余数会给某列多 1px
                # （卡内容宽 745 = 239+12+238+... 除不尽），不是排版错误。
                chk("%s 卡 y=%d 一行两字段等宽（%s）"
                    % (name, y, [g.width() for g in grp]),
                    abs(grp[0].width() - grp[1].width()) <= 1)

    print("== 4. 控件高度 / 行距统一 ==")
    bad = [(k, type(w).__name__, w.height()) for k, w in page._w.items()
           if isinstance(w, QWidget) and w.isVisible() and is_field(w)
           and w.height() != pl.FORM_CTRL_H]
    chk("_w 登记的输入控件高 == FORM_CTRL_H(%d)" % pl.FORM_CTRL_H, not bad, str(bad))
    # v3.0.29：行距/控件高改由 8pt 栅格令牌供给，这里断言「行节距落在 8pt 主格上」
    # 而不写死数值——令牌本身由 _selftest_3029_grid.py 的 A 段守。
    chk("行节距 FORM_CTRL_H + FORM_ROW_GAP == 32（8×4）",
        pl.FORM_CTRL_H + pl.FORM_ROW_GAP == 32,
        "实测 %d" % (pl.FORM_CTRL_H + pl.FORM_ROW_GAP))
    step = pl.FORM_CTRL_H + pl.FORM_ROW_GAP
    for name, card in cards.items():
        slots = [c for c in card.children()
                 if isinstance(c, QWidget) and c.isVisible() and slot(c)]
        ys = sorted({c.y() for c in slots})
        if len(ys) < 3:
            continue
        # 行距按 step 递增；两行参数格（62 高）会让下一行整体再挪一倍
        diffs = {ys[i + 1] - ys[i] for i in range(len(ys) - 1)}
        ok = all(d % step == 0 for d in diffs)
        hs = {c.height() for c in slots}
        chk("%s 卡行距均为 %d 的整数倍（%s）、槽位高 %s" % (name, step, diffs, hs),
            ok and hs <= {pl.FORM_CTRL_H, 2 * pl.FORM_CTRL_H + pl.FORM_ROW_GAP})

    print("== 5. 行内按钮定宽（不被拉伸） ==")
    want = {"添加": pl.FORM_BTN_W_ADD,
            "扫描": pl.FORM_BTN_W_SCAN, "移除分组": pl.FORM_BTN_W_DEL}
    seen = set()
    for b in page.findChildren(PushButton):
        t = b.text()
        if t in want:
            seen.add(t)
            chk("「%s」%dx%d 定宽" % (t, b.width(), b.height()),
                b.width() == want[t] and b.height() == pl.FORM_CTRL_H,
                "%dx%d" % (b.width(), b.height()))
    chk("行内按钮都在（%s）" % sorted(seen), seen == set(want))
    ibtns = page.findChildren(ToolButton, "formIconBtn")
    chk("图标按钮 %d 个、均 %d 宽 %d 高"
        % (len(ibtns), pl.FORM_ICON_W, pl.FORM_CTRL_H),
        len(ibtns) >= 5 and all(b.width() == pl.FORM_ICON_W
                                and b.height() == pl.FORM_CTRL_H for b in ibtns),
        str([(b.width(), b.height()) for b in ibtns]))

    print("== 6. 数值参数格不被挤没 ==")
    # v3.0.57：校准段默认折叠——隐藏件的 width() 是「没被布局分配过」的
    # 默认值（实测 100，恰好也 ≥ FORM_CELL_MIN_W，会**假绿**），量之前先
    # 展开拿真实列宽（折叠行为本身由 _selftest_3057_newproj.py 守）。
    page.calib_fold.set_collapsed(False)
    app.processEvents()
    cells = [(k, page._w[k].width()) for k in
             ("gain", "sensor_temp", "binning", "match_temp_tol",
              "match_gain_tol", "match_exp_tol") if k in page._w]
    chk("参数格宽度均 >= %d（%s）" % (pl.FORM_CELL_MIN_W, cells),
        all(wd >= pl.FORM_CELL_MIN_W for _k, wd in cells))

    print("== 7. 滚动条 ==")
    chk("无横向滚动条", inner.sizeHint().width() <= sa.viewport().width(),
        "%d > %d" % (inner.sizeHint().width(), sa.viewport().width()))
    over = inner.sizeHint().height() - sa.viewport().height()
    # v3.0.30：概览 / 器材 / 校准三卡并入处理卡后内容高大幅下降，1600x940 免滚；
    # 阈值只拦「版面失控式变高」。
    # ⚠️ 注意本条量的是**最坏情况** —— 上面第 6 步把「校准」折叠段展开了，
    # 所以这里算的是「折叠段全开」的高度，不是用户默认看到的高度。
    # v3.1.28：下栏右栏加第三张卡「运行进度」（约 +214px）后，最坏情况实测 82px。
    # 这是**已知且已被用户接受**的：其默认态两个折叠段都收起，1600×940 实测
    # **-74px（仍有余量，不滚）**（见 `_selftest_3029_grid.py` 的同类断言）；
    # 用户 2026-10-15 在布局方案里明确选过「剩余高度接受滚动」。
    # 故阈值由 8 放宽到 240 —— 仍然拦得住「失控式变高」（真失控是四位数）。
    chk("1600x940 纵向溢出 <= 240px（折叠段全开的最坏情况；实测 %d）" % over,
        over <= 240)

    print("== 8. 帧组卡目录行 ==")
    pb = page.raw_dir_edit.parent()
    chk("路径框 <= FORM_PATH_W(%d)，实测 %d" % (pl.FORM_PATH_W, pb.width()),
        pb.width() <= pl.FORM_PATH_W)
    row_btns = [b for b in pb.parent().children() if isinstance(b, PushButton)]
    # v3.0.95：这一行自 v3.0.65 起是三个动作按钮（扫描 / 重新分组 / 移除分组），
    # 旧断言只列两个 → 从那时起就一直 FAIL。按实际三个按钮 + 各自常量重写。
    chk("目录行三个动作按钮定宽",
        sorted(b.width() for b in row_btns) == sorted([pl.FORM_BTN_W_SCAN,
                                                       pl.FORM_BTN_W_RESPLIT,
                                                       pl.FORM_BTN_W_DEL]),
        str([(b.text(), b.width()) for b in row_btns]))
    chk("路径框与按钮同高", pb.height() == pl.FORM_CTRL_H)
    # v3.0.58：帧组树高度改为随分组数自适应（3~8 行），不再是死高。
    # 上限对应 8 行 = 32(表头) + 28*8 + 4 = 272。
    chk("帧组树限高 3~8 行内嵌（<= 272，实测 %d）" % page.tree.maximumHeight(),
        page.tree.maximumHeight() <= 272, page.tree.maximumHeight())
    chk("帧组树最小 3 行（<= 160）", page.tree.minimumHeight() <= 160,
        page.tree.minimumHeight())

    print("== 9. 结构约束 ==")
    chk("项目名在页头只读显示（name 输入框已下线）",
        page.head_name.text() == "栅格排版测试" and "name" not in page._w)
    chk("页头有拍摄设备名与封面图标按钮",
        hasattr(page, "head_gear") and page.findChild(ToolButton, "btnCoverPick")
        is not None)
    in_card = [c for c in inner.findChildren(CardWidget)
               if c.isAncestorOf(page._w["stat"])]
    chk("统计小字不在任何卡片内（归位页头）", not in_card)
    # v3.1.78 起帧组卡尾部是**两行**：第一行「素材/堆栈累计 + 详细按钮」，
    # 第二行全是拍摄者（长名单要换行，不能挤在一行）。所以「x 大于标签列」
    # 这个旧判据已经不成立（第二行从 x=0 起），改成判「两行同一个竖排容器」。
    chk("摘要两行同容器（都在帧组卡尾部）",
        page._w["inherit_hint"].parentWidget() is
        page._w["summary_head"].parentWidget())
    chk("FormGrid 类存在且 _frow/_num_row 已退役",
        hasattr(pl, "FormGrid") and not hasattr(pl.ProjectDetailView, "_frow")
        and not hasattr(pl.ProjectDetailView, "_num_row"))
    # v3.0.30：处理卡用分割线分成三段（堆栈参数 / 器材匹配 / 校准）
    secs = [w for w in page.findChildren(QWidget)
            if w.objectName() == "formSection" and w.isVisible()]
    chk("处理卡有 2 条区块分割线（三段式）", len(secs) == 2,
        "n=%d" % len(secs))
    chk("分割线行高 == FORM_SECTION_H(%d)（与普通行同节距）"
        % pl.FORM_SECTION_H,
        all(s.height() == pl.FORM_SECTION_H for s in secs),
        str([s.height() for s in secs]))

    print()
    print("3027 layout: %d/%d" % (_ok, _all))
    return 0 if _ok == _all else 1


if __name__ == "__main__":
    sys.exit(main())
