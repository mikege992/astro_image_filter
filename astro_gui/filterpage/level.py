# -*- coding: utf-8 -*-
"""astro_gui.filterpage.level —— `_LevelMixin`：预设档位与参数微调。

识别页的值 = 全局该档位值 + 本页微调。本模块只管与「档位」相关的联动：
档位下拉（`_build_level_head`）、微调标记刷新、覆盖项读写（`_collect_overlay` /
`_maybe_write_back_overlay`）与还原为全局档位（`_restore_level`）。

（自 `astro_gui/filterpage.py` 拆分而来；对外接口由包 `__init__` 统一再导出。）
"""
from i18n import t  # i18n
from PySide6.QtWidgets import QHBoxLayout
from qfluentwidgets import (BodyLabel, CaptionLabel, CheckBox, ComboBox,
                            InfoBar, InfoBarPosition)
from qt_ui_kit import Lbl, PBtn, fmt_param_text

from .._optional import pm
from ..styles import _preset_key_of


class _LevelMixin:
    """档位：预设档位下拉 / 微调标记 / 覆盖项读写 / 还原为全局档位。"""

    # ---- v3.0.77：预设档位 + 微调 ---- #
    def _build_level_head(self, v):
        """识别参数卡顶部：「预设档位」下拉 + 微调摘要 + 还原 + 「一并存回全局」勾选。

        页面上的值 = 「该档全局值」+ 本页微调（三层里的后两层，合成见
        project_model.screen_params_merged）。选档即整片回填；手改过的行标签前带
        • 标记，点「还原为本档」清掉全部微调。改动**默认只作用于本次识别**，
        不碰全局；只有勾了下面那个复选框才会在开始识别时写回该档。
        """
        if pm is None:              # 数据层缺失：退回老行为（页面自己一套值）
            return
        row = QHBoxLayout()
        row.addWidget(Lbl(BodyLabel, t("预设档位")))
        self.level_box = ComboBox()
        self.level_box.addItems([pm.SCREEN_LEVELS[k] for k in pm.SCREEN_LEVELS])
        self.level_box.setMinimumWidth(96)
        self.level_box.currentIndexChanged.connect(lambda _i: self._on_level_changed())
        row.addWidget(self.level_box, 0)
        self.btn_restore = PBtn(t("还原为本档"))
        self.btn_restore.setToolTip(t("清掉本页的全部微调，参数回到该档的全局值"))
        self.btn_restore.clicked.connect(self._restore_level)
        row.addWidget(self.btn_restore, 0)
        self.level_note = Lbl(CaptionLabel, "")
        row.addWidget(self.level_note, 1)
        v.addLayout(row)

        self.wb_sw = CheckBox(t("开始识别时，把本次微调一并保存到全局该档"))
        self.wb_sw.setToolTip(
            t("默认不勾：微调只作用于本次识别，全局参数与「一键执行」都不受影响。\n"
            "勾选后，开始识别时会把带 • 的项写进全局设置里对应的那一档 ——\n"
            "⚠️ 所有选用该档的项目（含一键执行）都会跟着变。"))
        self.wb_sw.setChecked(False)
        self.wb_sw.setEnabled(False)
        v.addWidget(self.wb_sw)
        self._sync_level_widgets()

    def _sync_level_widgets(self):
        """下拉框的位置同步到当前档位（blockSignals，避免触发 _on_level_changed）。"""
        box = getattr(self, "level_box", None)
        if box is None or pm is None:
            return
        keys = list(pm.SCREEN_LEVELS)
        idx = keys.index(self._screen_level) if self._screen_level in keys else 0
        if box.currentIndex() != idx:
            box.blockSignals(True)
            box.setCurrentIndex(idx)
            box.blockSignals(False)

    def _level_key_now(self):
        """下拉框当前文本 → 档位键名。"""
        box = getattr(self, "level_box", None)
        if box is None or pm is None:
            return self._screen_level
        txt = box.currentText()
        for k, name in pm.SCREEN_LEVELS.items():
            if name == txt:
                return k
        return "balanced"

    def _on_level_changed(self):
        """换档：以该档全局值整片回填，并**清空微调**（微调是相对某一档的偏移）。"""
        if pm is None:
            return
        new = self._level_key_now()
        if new == self._screen_level:
            return
        n = len(self._collect_overlay()[0])
        if n and not self._ask(
                t("切换预设档位"),
                t("本页有 %d 项微调，切换档位会清空它们（那些格子会被新档的全局值\n"
                "覆盖）。是否继续？") % n):
            self._sync_level_widgets()          # 用户取消：下拉弹回原档
            return
        self._screen_level = new
        self._screen_overlay = {}
        self._reload_from_level()
        self._save_config()
        self.status_lb.setText(t("已切到「%s」档") % pm.SCREEN_LEVELS[new])

    def apply_project_screen_params(self, proc):
        """把项目记录的筛选口径搬上本页（v3.1.86，帧组「手动筛选」用）。

        Args:
            proc: 项目的 `process` 段（`proj["process"]`）。

        Returns:
            True = 已按项目口径设置；False = 数据层缺席或档位非法（维持原样）。

        为什么必须搬：一键执行用的是
        `pm.filter_params_for_project(proj["process"])`
        → `filter_params_for_screen(process.screen, process.screen_overlay)`。
        手动页若停在别的档位（或带着自己的微调），算出来的**参数指纹**就跟
        项目缓存里的那个不一样 —— 写回时会被判成「参数变了」，别的组的结论
        整份作废。搬过来之后两边字典逐键相同，合并写才安全。
        """
        if pm is None:
            return False
        proc = proc if isinstance(proc, dict) else {}
        lvl = str(proc.get("screen") or "balanced")
        if lvl not in pm.SCREEN_LEVELS:
            lvl = "balanced"
        ov = proc.get("screen_overlay")
        self._screen_level = lvl
        self._screen_overlay = dict(ov) if isinstance(ov, dict) else {}
        self._reload_from_level()
        return True

    def _reload_from_level(self):
        """用「当前档全局值 + 已有微调」整片回填界面。

        回填后立刻把微调重新叠上去——否则切档或重载回来微调就丢了。
        """
        if pm is None:
            return
        merged = pm.screen_params_merged(self._screen_level, self._screen_overlay)
        self._filling = True              # 回填期间别让 textChanged 触发标记刷新
        try:
            for key, w in self.params_vars.items():
                spec = self._specs.get(key)
                w.setText(fmt_param_text(merged.get(key),
                                        spec[2] if spec else "float"))
            for judge, sw in self.judge_switches.items():
                sw.setChecked(bool(merged.get(_preset_key_of(judge), True)))
        finally:
            self._filling = False
        self._sync_level_widgets()
        self._apply_fold()
        self._refresh_overlay_marks()

    def _commit_global_params(self):
        """把界面上的「三档共用」检测项写回全局（v3.1.110）。

        这几项（灵敏度 / 背景分位 / 面积上下限）**不是微调**：改了就是改全局，
        所有档位、所有项目一起变，所以不能像其它项那样等「勾选存回全局」。
        写盘走 `pm.set_screen_global`（与全局设置页同一条清洗 + 原子写）。
        非法 / 越界 / 未改动 → 什么都不做，交给 get_params 的报错路径。
        """
        if pm is None or self._filling:
            return
        keys = getattr(pm, "SCREEN_GLOBAL_KEYS", ())
        changed = []
        try:
            cur = pm.screen_globals()
        except Exception:
            return
        for key in keys:
            w = self.params_vars.get(key)
            if w is None:
                continue
            txt = w.text().strip()
            if not txt:
                continue
            spec = self._specs.get(key)
            kind = spec[2] if spec else "float"
            try:
                val = int(float(txt)) if kind == "int" else float(txt)
            except ValueError:
                continue
            if kind == "int" and float(txt) != int(float(txt)):
                continue                    # 面积写 6.5 这种：交给 get_params 报错
            if cur.get(key) == val:
                continue
            if pm.set_screen_global(key, val):
                changed.append(key)
        if changed:
            self.status_lb.setText(t("检测基础参数已存为全局（三档共用）"))

    def _on_param_edited(self):
        """数值格被改动：刷新微调标记与摘要（回填过程中跳过，免得白刷二十多行）。"""
        if self._filling or pm is None:
            return
        self._refresh_overlay_marks()

    def _on_judge_toggled(self):
        """判据开关被拨动：先按开关折叠参数行，再刷新微调标记。"""
        self._apply_fold()
        self._on_param_edited()

    def _collect_overlay(self):
        """界面值与「该档全局值」逐项比对，返回 (微调字典, 非法的键列表)。

        既是取本次运行参数的入口（get_params 用），也是「哪些行算微调」的判定。
        留空：只有参数表登记过允许留空的项（FWHM 上限 / 拉线占比上限）留空 = None
        （＝不判），其余项留空或非法一律进 bad。

        v3.1.110：**三档共用的检测基础项不算微调**（`pm.SCREEN_GLOBAL_KEYS`）——
        它们改成「改一次全档生效」，进 overlay 就会被「切档位清空微调」冲掉，
        也写不进项目 cfg（那里存的是「相对某一档的偏移」）。
        """
        base = pm.screen_params(self._screen_level)
        overlay = {}
        bad = []
        for key, w in self.params_vars.items():
            txt = w.text().strip()
            if not txt and key in pm.SCREEN_BLANK_KEYS:
                val = None
            else:
                try:
                    val = float(txt)
                except ValueError:
                    bad.append(key)
                    continue
            if key in pm.SCREEN_GLOBAL_KEYS:
                continue
            if base.get(key) != val:            # 50 == 50.0，不会误判成微调
                overlay[key] = val
        for judge, sw in self.judge_switches.items():
            key = _preset_key_of(judge)
            if key not in pm.SCREEN_PARAM_KEYS:
                continue
            val = bool(sw.isChecked())
            if bool(base.get(key)) != val:
                overlay[key] = val
        return overlay, bad

    def _overlay_ui_keys(self):
        """界面上当前算「微调」的键集合（不看合法性，纯标记用）。"""
        base = pm.screen_params(self._screen_level)
        keys = set()
        for key, w in self.params_vars.items():
            if key in pm.SCREEN_GLOBAL_KEYS:
                continue                    # 三档共用项永不标「微调」（v3.1.110）
            txt = w.text().strip()
            try:
                val = None if (not txt and key in pm.SCREEN_BLANK_KEYS) else float(txt)
            except ValueError:
                continue
            if base.get(key) != val:
                keys.add(key)
        for judge, sw in self.judge_switches.items():
            key = _preset_key_of(judge)
            if key in pm.SCREEN_PARAM_KEYS and bool(base.get(key)) != bool(sw.isChecked()):
                keys.add(key)
        return keys

    def _refresh_overlay_marks(self):
        """给微调过的行加 • 标记 + 悬停说明，并刷新顶部摘要与勾选框可用性。"""
        if pm is None:
            return
        base = pm.screen_params(self._screen_level)
        tweaked = self._overlay_ui_keys()
        for key, (_fr, lbl) in self._row_by_key.items():
            txt = lbl.text().lstrip("• ").strip()
            if key in tweaked:
                lbl.setText("• " + txt)
                spec = self._specs.get(key)
                lbl.setToolTip(t("已微调：本档全局值为 %s")
                               % (fmt_param_text(base.get(key),
                                                 spec[2] if spec else "float") or t("不判")))
            else:
                lbl.setText(txt)
                lbl.setToolTip("")
        n = len(tweaked)
        name = pm.SCREEN_LEVELS.get(self._screen_level, self._screen_level)
        self.level_note.setText(t("已微调 %d 项（只影响本次识别）") % n if n
                                else t("与「%s」档一致") % name)
        wb = getattr(self, "wb_sw", None)
        if wb is not None:
            wb.setEnabled(n > 0 and not self.running)

    def _restore_level(self):
        """还原为本档：清掉全部微调，参数回到该档的全局值。"""
        if pm is None:
            return
        name = pm.SCREEN_LEVELS.get(self._screen_level, self._screen_level)
        n = len(self._overlay_ui_keys())
        if not n:
            self.status_lb.setText(t("本页与「%s」档一致，无需还原") % name)
            return
        if not self._ask(t("还原为本档"),
                         t("将把 %d 项微调清除，全部参数回到「%s」档的全局值，\n"
                         "是否继续？") % (n, name)):
            return
        self._screen_overlay = {}
        self._reload_from_level()
        self._save_config()
        self.status_lb.setText(t("已还原为「%s」档") % name)

    def _maybe_write_back_overlay(self, overlay):
        """勾了「一并保存到全局」才把微调写回该档；返回 True 表示确实写回了。

        默认不勾：微调只作用于本次运行，全局参数与「一键执行」都不受影响。
        写回成功后就地清空微调并重刷界面（那些项现在与全局值一致，• 标记随之消失）。
        """
        wb = getattr(self, "wb_sw", None)
        if pm is None or not overlay or wb is None or not wb.isChecked():
            return False
        ok, msg = pm.merge_screen_overlay_into_preset(self._screen_level, overlay)
        cls = InfoBar.success if ok else InfoBar.warning
        try:
            cls(t("已写入全局参数") if ok else t("未写入全局参数"), msg,
                duration=4200, position=InfoBarPosition.TOP, parent=self)
        except Exception:
            pass
        if ok:
            self._screen_overlay = {}
            self._reload_from_level()
        return ok
