# -*- coding: utf-8 -*-
"""astro_gui.filterpage.cfg —— `_ConfigMixin`：识别页配置的读 / 写 / 迁移。

`apply_config` / `collect_config` / `_save_config`，以及旧格式配置（只有全量
params / judges）向「档位 + 微调」的迁移（`_legacy_overlay`）。

（自 `astro_gui/filterpage.py` 拆分而来；对外接口由包 `__init__` 统一再导出。）
"""
from .._optional import pm
from ..styles import (FILTER_SASH_MAX, FILTER_SASH_MIN, INT_PARAM_KEYS,
                      TABLE_COLS, WORKER_VALUES, _preset_key_of)


class _ConfigMixin:
    """配置：读 / 写 / 保存 / 旧格式迁移。"""

    # ------------------------------------------------------------------ #
    # 配置：读 / 写 / 恢复默认
    # ------------------------------------------------------------------ #
    def _legacy_overlay(self, cfg):
        """旧配置（只有全量 params / judges）→ 微调字典。

        旧版识别页的出厂默认就是 pm.base_filter_params()，所以只有**与基准不同**
        的项才算「用户改过」；否则会把一整份默认值当成微调，页面上二十多行全带 •。
        """
        base = pm.base_filter_params() if pm is not None else {}
        ov = {}
        saved = cfg.get("params")
        if isinstance(saved, dict):
            for key, val in saved.items():
                if key not in pm.SCREEN_PARAM_KEYS:
                    continue
                try:
                    fv = float(val)
                except (TypeError, ValueError):
                    continue
                if key in INT_PARAM_KEYS:
                    fv = int(fv)
                if base.get(key) != fv:
                    ov[key] = fv
        saved_judges = cfg.get("judges")
        if isinstance(saved_judges, dict):
            for judge, val in saved_judges.items():
                key = _preset_key_of(judge)
                if key not in pm.SCREEN_PARAM_KEYS:
                    continue
                eng = pm.SCREEN_ALIAS.get(key, key)
                if bool(base.get(eng)) != bool(val):
                    ov[key] = bool(val)
        return ov

    def apply_config(self, cfg):
        """启动时回填；缺失 / 损坏 / 非法项一律保持内置默认值。

        v3.0.77：认两组键 —— 新的 `screen_level` / `screen_overlay`（档位 + 微调），
        以及旧版的 `params` / `judges`（一份全量参数）。旧键会**迁移**成微调：只有
        与出厂基准不同的项才算用户改过的，免得把一整份默认值当成微调。
        """
        if not isinstance(cfg, dict):
            return
        if pm is not None:
            lv = cfg.get("screen_level")
            self._screen_level = lv if lv in pm.SCREEN_LEVELS else "balanced"
            ov = cfg.get("screen_overlay")
            self._screen_overlay = (
                dict((k, v) for k, v in ov.items() if k in pm.SCREEN_PARAM_KEYS)
                if isinstance(ov, dict) else self._legacy_overlay(cfg))
            self._reload_from_level()
        else:
            saved_params = cfg.get("params")
            if isinstance(saved_params, dict):
                for key, w in self.params_vars.items():
                    if key not in saved_params:
                        continue
                    try:
                        w.setText(str(float(saved_params[key])))
                    except (TypeError, ValueError):
                        pass
            saved_judges = cfg.get("judges")
            if isinstance(saved_judges, dict):
                for key, sw in self.judge_switches.items():
                    if key in saved_judges:
                        try:
                            sw.setChecked(bool(saved_judges[key]))
                        except Exception:
                            pass
            self._apply_fold()

        saved_input = cfg.get("input_dir")
        if isinstance(saved_input, str) and saved_input.strip():
            self.input_edit.setText(saved_input)

        saved_workers = cfg.get("workers")
        if isinstance(saved_workers, str) and saved_workers in WORKER_VALUES:
            self.worker_box.setCurrentText(saved_workers)

        v = cfg.get("skip_stack")
        if isinstance(v, bool):
            self.skip_stack_sw.setChecked(v)

        saved_cols = cfg.get("columns")
        if isinstance(saved_cols, dict):
            for i, c in enumerate(TABLE_COLS):
                try:
                    width = int(saved_cols.get(c))
                except (TypeError, ValueError):
                    continue
                if 40 <= width <= 3000:
                    self.table.setColumnWidth(i, width)

    def collect_config(self):
        """落盘本页配置。

        v3.0.77：不再存「一份全量参数」，改存「选了哪一档 + 相对该档的微调」——
        这样用户在全局设置里改完某档，本页**没微调过的项会自动跟上**；此前是把
        一份全量快照锁死，改完全局这边也纹丝不动（用户问的「相互覆盖 / 割裂」
        就是这个）。
        """
        cfg = {
            "screen_level": self._screen_level,
            "screen_overlay": {},
            "input_dir": self.input_path(),
            "workers": self.worker_box.currentText(),
            "skip_stack": bool(self.skip_stack_sw.isChecked()),
            "geometry": self.app.geometry_str(),
            "columns": {c: int(self.table.columnWidth(i))
                        for i, c in enumerate(TABLE_COLS)},
        }
        if pm is not None:
            cfg["screen_overlay"] = self._collect_overlay()[0] or {}
        else:                                # 数据层缺失：退回存全量（老格式）
            params = {}
            for key, w in self.params_vars.items():
                try:
                    params[key] = float(w.text().strip())
                except ValueError:
                    continue                 # 非法输入不写盘，保留上次有效值
            cfg["params"] = params
            cfg["judges"] = {k: bool(sw.isChecked())
                             for k, sw in self.judge_switches.items()}
        try:
            sizes = self._splitter.sizes()
            if sizes:
                # v3.1.25：**钳到合理区间再存**。窗口被挤窄时左栏会被压到它的最小
                # 宽度（旧版 135px），照存下去就成了「下次启动又按最小值摆」的死循环
                # —— 用户实测拿到过 sash=136，左栏因此永远宽不起来。读取端同钳
                # （mainwindow._apply_config）。
                cfg["sash"] = int(max(FILTER_SASH_MIN,
                                      min(FILTER_SASH_MAX, sizes[0])))
        except Exception:
            pass
        return cfg

    def _save_config(self):
        self.app.save_config_now()
