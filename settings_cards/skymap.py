# -*- coding: utf-8 -*-
"""settings_cards.skymap —— 星图贴图的外观设置（v3.1.185）。

「④ 星图」页把每个项目的成品图贴到它真实拍到的天区上。照片的天光（背景亮度）
比巡天底图亮，四周若硬边直切，就会在星空里切出一个浅色方块；原先是代码里写死
的 14% 渐隐，用户要求留个入口自己调。

取值 / 落盘全部走数据层：`pm.skymap_feather()` / `pm.set_skymap_feather()`
（`settings.json` 的 `ui` 段，键 `skymap_feather_pct`）。本卡不自己解析配置。
保存后发 `featherSaved(int)`，主窗口转给星图页即时生效。
"""
from PySide6.QtCore import Signal
from PySide6.QtGui import QIntValidator
from PySide6.QtWidgets import QVBoxLayout, QHBoxLayout

from qfluentwidgets import CardWidget, StrongBodyLabel, BodyLabel, CaptionLabel, LineEdit

import project_model as pm
from qt_ui_kit import PBtn, Lbl
import ui_metrics as M

from ._common import _ERR, _HINT
from .screen import ScreenPresetCard


class SkymapCard(CardWidget):
    """「界面与显示」分类的内容：星图贴图的边缘柔化宽度。"""

    featherSaved = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMaximumWidth(ScreenPresetCard.CARD_MAX_W)
        self._w_label = 132

        v = QVBoxLayout(self)
        v.setContentsMargins(*M.PAD_CARD)
        v.setSpacing(M.ROW_GAP)
        v.addWidget(Lbl(StrongBodyLabel, "星图贴图", self))

        note = Lbl(CaptionLabel,
                   "「④ 星图」里贴上去的项目成品图，四周做一圈渐隐，让它落进星空里；"
                   "不做的话照片背景比巡天底图亮，硬边会切出一个浅色方块。", self)
        note.setWordWrap(True)
        note.setStyleSheet("color:%s;" % _HINT)
        v.addWidget(note)

        v.addSpacing(M.GAP_XS)

        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(M.GAP_SM)
        lb = Lbl(BodyLabel, "边缘柔化宽度", self)
        lb.setFixedWidth(self._w_label)
        row.addWidget(lb)
        self.edit = LineEdit(self)
        self.edit.setFixedWidth(64)
        self.edit.setFixedHeight(M.CTRL_H)
        self.edit.setValidator(QIntValidator(int(pm.SKYMAP_FEATHER_MIN),
                                             int(pm.SKYMAP_FEATHER_MAX), self))
        self.edit.setToolTip("占图片边长的百分比。0 = 不柔化（硬边直切）；"
                             "默认 %d，可选 %d~%d"
                             % (pm.SKYMAP_FEATHER_DEFAULT, pm.SKYMAP_FEATHER_MIN,
                                pm.SKYMAP_FEATHER_MAX))
        row.addWidget(self.edit)
        row.addWidget(Lbl(BodyLabel, "%", self))
        row.addStretch(1)
        v.addLayout(row)

        # 提示另起一行、与输入框左对齐（挤在同一行会把右边距顶满，见「性能」卡的口径）
        hrow = QHBoxLayout()
        hrow.setContentsMargins(0, 0, 0, 0)
        hrow.setSpacing(0)
        hrow.addSpacing(self._w_label + M.GAP_SM)
        hint = Lbl(CaptionLabel,
                   "默认 %d；可选 %d~%d，填 0 就是硬边"
                   % (pm.SKYMAP_FEATHER_DEFAULT, pm.SKYMAP_FEATHER_MIN,
                      pm.SKYMAP_FEATHER_MAX), self)
        hint.setStyleSheet("color:%s;" % _HINT)
        hrow.addWidget(hint)
        hrow.addStretch(1)
        v.addLayout(hrow)

        v.addSpacing(M.GAP_SM)

        bar = QHBoxLayout()
        bar.setContentsMargins(0, 0, 0, 0)
        bar.setSpacing(M.GAP_SM)
        self.lb_err = Lbl(CaptionLabel, "", self)
        self.b_reset = PBtn("恢复默认", parent=self)
        self.b_reset.setFixedHeight(M.CTRL_H)
        self.b_reset.clicked.connect(self._restore)
        self.b_save = PBtn("保存", primary=True, parent=self)
        self.b_save.setFixedHeight(M.CTRL_H)
        self.b_save.clicked.connect(self._save)
        bar.addWidget(self.lb_err)
        bar.addStretch(1)
        bar.addWidget(self.b_reset)
        bar.addWidget(self.b_save)
        v.addLayout(bar)

        self.reload()

    def reload(self):
        self.edit.setText(str(pm.skymap_feather()))

    def _restore(self):
        self.edit.setText(str(pm.SKYMAP_FEATHER_DEFAULT))
        self._say("已填回默认值，点「保存」后生效", ok=True)

    def _say(self, text, ok=False):
        self.lb_err.setStyleSheet("color:%s;background:transparent;"
                                  % (_HINT if ok else _ERR))
        self.lb_err.setText(text)

    def _save(self):
        txt = self.edit.text().strip()
        try:
            n = int(txt)
        except ValueError:
            self._say("请填整数（%d~%d）" % (pm.SKYMAP_FEATHER_MIN,
                                              pm.SKYMAP_FEATHER_MAX))
            return
        if not (pm.SKYMAP_FEATHER_MIN <= n <= pm.SKYMAP_FEATHER_MAX):
            self._say("超出范围：应在 %d ~ %d 之间"
                      % (pm.SKYMAP_FEATHER_MIN, pm.SKYMAP_FEATHER_MAX))
            return
        if not pm.set_skymap_feather(n):
            self._say("写入配置失败——配置目录不可写？")
            return
        self.reload()
        self._say("已保存，星图页立即生效", ok=True)
        self.featherSaved.emit(int(pm.normalize_skymap_feather(n)))
