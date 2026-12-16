# -*- coding: utf-8 -*-
"""settings_cards.skymap —— 星图贴图的外观设置（v3.1.185 / 地点 v3.1.187）。

「④ 星图」页把每个项目的成品图贴到它真实拍到的天区上。照片的天光（背景亮度）
比巡天底图亮，四周若硬边直切，就会在星空里切出一个浅色方块；原先是代码里写死
的 14% 渐隐，用户要求留个入口自己调。

v3.1.187 再加「观测地点」：星图右下角那个「地面」开关，盖的是地平线以下的部分，
地平线画在哪儿取决于「站在什么纬度」和「现在几点」。程序从来没收过地理位置，
默认北京（与「拍摄计划」工具一致），用户可在这里改成自己常去的地方。

取值 / 落盘全部走数据层：`pm.skymap_feather()` / `pm.set_skymap_feather()`、
`pm.skymap_site()` / `pm.set_skymap_site()`（`settings.json` 的 `ui` 段）。
本卡不自己解析配置。保存后发 `featherSaved(int)` / `siteSaved(float, float)`，
主窗口转给星图页即时生效。
"""
from i18n import t  # i18n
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
    """「星图」分类的上半张卡：贴图外观（边缘柔化宽度 + 地面层用的观测地点）。"""

    featherSaved = Signal(int)
    siteSaved = Signal(float, float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMaximumWidth(ScreenPresetCard.CARD_MAX_W)
        self._w_label = 132

        v = QVBoxLayout(self)
        v.setContentsMargins(*M.PAD_CARD)
        v.setSpacing(M.ROW_GAP)
        v.addWidget(Lbl(StrongBodyLabel, t("贴图外观"), self))

        note = Lbl(CaptionLabel,
                   t("「④ 星图」里贴上去的项目成品图，四周做一圈渐隐，让它落进星空里；"
                   "不做的话照片背景比巡天底图亮，硬边会切出一个浅色方块。"), self)
        note.setWordWrap(True)
        note.setStyleSheet("color:%s;" % _HINT)
        v.addWidget(note)

        v.addSpacing(M.GAP_XS)

        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(M.GAP_SM)
        lb = Lbl(BodyLabel, t("边缘柔化宽度"), self)
        lb.setFixedWidth(self._w_label)
        row.addWidget(lb)
        self.edit = LineEdit(self)
        self.edit.setFixedWidth(64)
        self.edit.setFixedHeight(M.CTRL_H)
        self.edit.setValidator(QIntValidator(int(pm.SKYMAP_FEATHER_MIN),
                                             int(pm.SKYMAP_FEATHER_MAX), self))
        self.edit.setToolTip(t("占图片边长的百分比。0 = 不柔化（硬边直切）；"
                             "默认 %d，可选 %d~%d")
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
                   t("默认 %d；可选 %d~%d，填 0 就是硬边")
                   % (pm.SKYMAP_FEATHER_DEFAULT, pm.SKYMAP_FEATHER_MIN,
                      pm.SKYMAP_FEATHER_MAX), self)
        hint.setStyleSheet("color:%s;" % _HINT)
        hrow.addWidget(hint)
        hrow.addStretch(1)
        v.addLayout(hrow)

        v.addSpacing(M.GAP_SM)

        # 观测地点：星图右下角「地面」层用它算地平线位置
        row2 = QHBoxLayout()
        row2.setContentsMargins(0, 0, 0, 0)
        row2.setSpacing(M.GAP_SM)
        lb2 = Lbl(BodyLabel, t("观测地点"), self)
        lb2.setFixedWidth(self._w_label)
        row2.addWidget(lb2)
        self.lat_edit = LineEdit(self)
        self.lat_edit.setFixedWidth(72)
        self.lat_edit.setFixedHeight(M.CTRL_H)
        self.lat_edit.setToolTip(t("北纬为正，南纬为负（例如 -33.9 是南纬 33.9°）"))
        self.lon_edit = LineEdit(self)
        self.lon_edit.setFixedWidth(72)
        self.lon_edit.setFixedHeight(M.CTRL_H)
        self.lon_edit.setToolTip(t("东经为正，西经为负（例如 -70.4 是西经 70.4°）"))
        row2.addWidget(Lbl(BodyLabel, t("纬度"), self))
        row2.addWidget(self.lat_edit)
        row2.addSpacing(M.GAP_MD)
        row2.addWidget(Lbl(BodyLabel, t("经度"), self))
        row2.addWidget(self.lon_edit)
        row2.addStretch(1)
        v.addLayout(row2)

        hrow2 = QHBoxLayout()
        hrow2.setContentsMargins(0, 0, 0, 0)
        hrow2.setSpacing(0)
        hrow2.addSpacing(self._w_label + M.GAP_SM)
        hint2 = Lbl(CaptionLabel,
                    t("星图右下角的「地面」用它算地平线；默认 %.3f / %.3f（北京），"
                    "换了常去的拍摄地就改这里")
                    % (pm.SKYMAP_SITE_LAT_DEFAULT, pm.SKYMAP_SITE_LON_DEFAULT), self)
        hint2.setStyleSheet("color:%s;" % _HINT)
        hrow2.addWidget(hint2)
        hrow2.addStretch(1)
        v.addLayout(hrow2)

        v.addSpacing(M.GAP_SM)

        bar = QHBoxLayout()
        bar.setContentsMargins(0, 0, 0, 0)
        bar.setSpacing(M.GAP_SM)
        self.lb_err = Lbl(CaptionLabel, "", self)
        self.b_reset = PBtn(t("恢复默认"), parent=self)
        self.b_reset.setFixedHeight(M.CTRL_H)
        self.b_reset.clicked.connect(self._restore)
        self.b_save = PBtn(t("保存"), primary=True, parent=self)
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
        lat, lon = pm.skymap_site()
        self.lat_edit.setText("%.3f" % lat)
        self.lon_edit.setText("%.3f" % lon)

    def _restore(self):
        self.edit.setText(str(pm.SKYMAP_FEATHER_DEFAULT))
        self.lat_edit.setText("%.3f" % pm.SKYMAP_SITE_LAT_DEFAULT)
        self.lon_edit.setText("%.3f" % pm.SKYMAP_SITE_LON_DEFAULT)
        self._say(t("已填回默认值，点「保存」后生效"), ok=True)

    def _say(self, text, ok=False):
        self.lb_err.setStyleSheet("color:%s;background:transparent;"
                                  % (_HINT if ok else _ERR))
        self.lb_err.setText(text)

    @staticmethod
    def _num(widget):
        """输入框 → 数字。认不出（空、字母、多个小数点）返回 None。"""
        txt = (widget.text() or "").strip().replace("，", ".").replace(",", ".")
        try:
            v = float(txt)
        except ValueError:
            return None
        return v if v == v else None            # NaN

    def _save(self):
        txt = self.edit.text().strip()
        try:
            n = int(txt)
        except ValueError:
            self._say(t("请填整数（%d~%d）") % (pm.SKYMAP_FEATHER_MIN,
                                              pm.SKYMAP_FEATHER_MAX))
            return
        if not (pm.SKYMAP_FEATHER_MIN <= n <= pm.SKYMAP_FEATHER_MAX):
            self._say(t("超出范围：应在 %d ~ %d 之间")
                      % (pm.SKYMAP_FEATHER_MIN, pm.SKYMAP_FEATHER_MAX))
            return
        lat = self._num(self.lat_edit)
        lon = self._num(self.lon_edit)
        if lat is None or lon is None:
            self._say(t("纬度和经度都要填数字（例如 39.904 / 116.407）"))
            return
        if not (-pm.SKYMAP_SITE_LAT_LIMIT <= lat <= pm.SKYMAP_SITE_LAT_LIMIT):
            self._say(t("纬度超出范围：应在 -%.1f ~ %.1f 之间")
                      % (pm.SKYMAP_SITE_LAT_LIMIT, pm.SKYMAP_SITE_LAT_LIMIT))
            return
        if not (-pm.SKYMAP_SITE_LON_LIMIT <= lon <= pm.SKYMAP_SITE_LON_LIMIT):
            self._say(t("经度超出范围：应在 -%.0f ~ %.0f 之间")
                      % (pm.SKYMAP_SITE_LON_LIMIT, pm.SKYMAP_SITE_LON_LIMIT))
            return
        if not pm.set_skymap_feather(n):
            self._say(t("写入配置失败——配置目录不可写？"))
            return
        if not pm.set_skymap_site(lat, lon):
            self._say(t("写入配置失败——配置目录不可写？"))
            return
        self.reload()
        self._say(t("已保存，星图页立即生效"), ok=True)
        self.featherSaved.emit(int(pm.normalize_skymap_feather(n)))
        self.siteSaved.emit(pm.normalize_skymap_lat(lat),
                            pm.normalize_skymap_lon(lon))
