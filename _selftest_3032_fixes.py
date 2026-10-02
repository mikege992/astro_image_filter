# -*- coding: utf-8 -*-
"""_selftest_3032_fixes.py —— v3.0.32 两处修复护栏（离屏 Qt）。

覆盖：
  1. 开关文本：qfluentwidgets SwitchButton 的 text / onText / offText 是三套独立
     属性，只清 text 时胶囊内仍会绘制「On」「Off」，40×24 装不下 → 右缘被切字。
     断言页内每个开关的三个属性都为空。
  2. 校准段列线：FormGrid.param 旧实现把参数行包进子栅格（标签列仅 44 宽），
     整行比常规行右移 56px。断言参数行的标签右缘 / 控件左缘与同卡常规行完全一致
     ——用**相对比较**（同卡内互相比），不写死像素，窗口尺寸变了也成立。

离屏运行：QT_QPA_PLATFORM=offscreen。
"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import (QApplication, QAbstractSpinBox,  # noqa: E402
                               QComboBox, QLineEdit)
from qfluentwidgets import BodyLabel, CaptionLabel, SwitchButton  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import project_lib_qt as pl  # noqa: E402
import project_model as pm   # noqa: E402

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


def main():
    app = QApplication.instance() or QApplication([])

    page = pl.ProjectDetailView(None)
    proj = pm.default_project("几何")
    proj["name"] = "IC 1805 心脏星云"
    page.load_project(proj)
    page.resize(1522, 900)
    page.show()
    for _ in range(6):
        app.processEvents()

    # ================= 1. 开关三套文本属性全空 ================= #
    print("== 1. 开关内不再绘制 On / Off ==")
    sws = page.findChildren(SwitchButton)
    chk("页内开关数量 >= 6（输出 4 + 处理 2）", len(sws) >= 6, "实测 %d" % len(sws))
    dirty = [(sw.text, sw.onText, sw.offText) for sw in sws
             if sw.text or sw.onText or sw.offText]
    chk("text / onText / offText 三者皆空（只由药丸表达状态）",
        not dirty, "仍有文本的开关：%r" % dirty)

    # ================= 2. 校准段列线与常规行一致 ================= #
    print("== 2. 校准段参数行与常规行同一列线 ==")
    tt = page._w["match_temp_tol"]
    gt = page._w["match_gain_tol"]
    et = page._w["match_exp_tol"]
    card = tt.parentWidget()
    chk("三个容差控件都在同一张卡上",
        gt.parentWidget() is card and et.parentWidget() is card)

    # 同卡内「直接铺在卡片上」的输入控件左缘，只应落在两条列线上
    # （PySide6 的 findChildren 不接受类型元组，逐个类型查）
    ctrls = []
    for _cls in (QLineEdit, QComboBox, QAbstractSpinBox):
        ctrls += [c for c in card.findChildren(_cls) if c.parentWidget() is card]
    lefts = sorted({c.x() for c in ctrls})
    chk("同卡输入控件的左缘只落在两条列线上（旧版参数行会多出偏右的一条）",
        len(lefts) == 2, "实测 %r" % lefts)
    if len(lefts) == 2:
        chk("温度±℃ / 增益 分列落在两条列线上",
            {tt.x(), gt.x()} == set(lefts), "实测 tt=%d gt=%d" % (tt.x(), gt.x()))
        chk("曝光±s 落在左列（与上方各行的左列同行）",
            et.x() == lefts[0], "实测 et=%d lefts=%r" % (et.x(), lefts))

    # 标签：参数行（CaptionLabel）右缘 == 同卡常规行（BodyLabel）右缘
    def _lb(text):
        for _cls in (CaptionLabel, BodyLabel):
            for l in card.findChildren(_cls):
                if l.text() == text and l.parentWidget() is card:
                    return l
        return None

    l_cal = _lb("温度±℃")      # 参数行的小标签
    l_reg = _lb("Binning")      # 常规行标签（与参数行同为左列）
    l_dir = _lb("偏置库")       # 校准段里走常规 row 的标签
    chk("三个参照标签都能找到",
        l_cal is not None and l_reg is not None and l_dir is not None)
    if l_cal and l_reg and l_dir:
        r_cal = l_cal.x() + l_cal.width()
        r_reg = l_reg.x() + l_reg.width()
        r_dir = l_dir.x() + l_dir.width()
        chk("参数行标签右缘 == 常规行标签右缘", r_cal == r_reg,
            "参数行 %d · 常规行 %d" % (r_cal, r_reg))
        chk("参数行标签右缘 == 校准段常规行标签右缘", r_cal == r_dir,
            "参数行 %d · 校准常规行 %d" % (r_cal, r_dir))

    # 参数行的控件右缘也应与同列常规控件一致
    reg_left = [c for c in ctrls if c.x() == lefts[0] and c is not tt] if len(lefts) == 2 else []
    if reg_left:
        ref_right = reg_left[0].x() + reg_left[0].width()
        chk("参数行控件右缘 == 同列常规控件右缘",
            tt.x() + tt.width() == ref_right,
            "参数行 %d · 常规行 %d" % (tt.x() + tt.width(), ref_right))

    print()
    print("3032 fixes: %d/%d" % (_ok, _all))
    return 0 if _ok == _all else 1


if __name__ == "__main__":
    sys.exit(main())
