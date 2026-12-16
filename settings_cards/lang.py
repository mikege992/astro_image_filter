# -*- coding: utf-8 -*-
"""settings_cards.lang —— 界面语言卡片（v3.1.245）。

中文 / English 二选一，**选中即写入 config.json 的 `language`**，重启程序后生效
（`i18n` 在模块导入时读它，界面常量都按当时的语言求值 → 必须重启最稳）。
只维护语言这一项，不碰其他配置键。
"""
import json
import os

from PySide6.QtWidgets import QVBoxLayout, QHBoxLayout

from qfluentwidgets import CardWidget, StrongBodyLabel, CaptionLabel, ComboBox

import i18n
from qt_ui_kit import Lbl
import ui_metrics as M

from ._common import _HINT
from .screen import ScreenPresetCard


def _config_file():
    for p in i18n._config_candidates():
        return p
    return os.path.join(os.path.expanduser("~"), "config.json")


def _read_lang():
    try:
        with open(_config_file(), "r", encoding="utf-8-sig") as f:
            d = json.load(f)
        return "en" if str((d or {}).get("language") or "").lower().startswith("en") else "zh"
    except Exception:
        return "zh"


def _write_lang(lang):
    p = _config_file()
    d = {}
    try:
        with open(p, "r", encoding="utf-8-sig") as f:
            d = json.load(f) or {}
    except Exception:
        d = {}
    if not isinstance(d, dict):
        d = {}
    d["language"] = "en" if str(lang or "").lower().startswith("en") else "zh"
    os.makedirs(os.path.dirname(p) or ".", exist_ok=True)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=2)
    os.replace(tmp, p)


class LanguageCard(CardWidget):
    """界面语言：中文 / English（保存即写配置，重启程序生效）。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMaximumWidth(ScreenPresetCard.CARD_MAX_W)
        v = QVBoxLayout(self)
        v.setContentsMargins(*M.PAD_CARD)
        v.setSpacing(M.ROW_GAP)
        v.addWidget(Lbl(StrongBodyLabel, i18n.t("界面语言"), self))

        note = Lbl(CaptionLabel,
                   i18n.t("界面语言：中文 / English。选完立即保存，重启程序后生效。"),
                   self)
        note.setWordWrap(True)
        note.setStyleSheet("color:%s;" % _HINT)
        v.addWidget(note)
        v.addSpacing(M.GAP_XS)

        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(M.GAP_SM)
        self.combo = ComboBox(self)
        self.combo.addItem("中文", userData="zh")
        self.combo.addItem("English", userData="en")
        cur = "en" if _read_lang() == "en" else "zh"
        self.combo.setCurrentIndex(1 if cur == "en" else 0)
        row.addWidget(self.combo)
        self.lb_state = Lbl(CaptionLabel, "", self)
        self.lb_state.setStyleSheet("color:%s;" % _HINT)
        row.addWidget(self.lb_state)
        row.addStretch(1)
        v.addLayout(row)

        self.lb_err = Lbl(CaptionLabel, "", self)
        v.addWidget(self.lb_err)
        self.combo.currentIndexChanged.connect(self._on_pick)

    def _on_pick(self, idx):
        try:
            lang = str(self.combo.itemData(idx) or "zh")
        except Exception:
            lang = "zh"
        try:
            _write_lang(lang)
            self.lb_err.setText("")
            self.lb_state.setText(i18n.t("已保存，重启程序后生效"))
        except Exception as e:
            self.lb_err.setText(str(e))
