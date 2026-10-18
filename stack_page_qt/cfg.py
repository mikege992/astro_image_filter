# -*- coding: utf-8 -*-
"""stack_page_qt.cfg —— 主题色刷新与配置读写（collect_config / apply_config）。

（自原单文件 `stack_page_qt.py` 拆分而来；对外接口由包 `__init__` 再导出。）
"""
import traceback

from qt_ui_kit import apply_splitter_style, make_scroll_theme_aware

import project_model as pm

from .const import (
    ALIGN_ITEM, ALIGN_ITEM_R, ALIGN_STRGY_ITEM_R, CANVAS_ITEM, GPU_ITEM,
    GPU_ITEM_R,
    PAR_ITEM, PAR_ITEM_R, REF_ITEM, REF_ITEM_R, SEG_VALUES, SKY_LEVEL_ITEM,
    SKY_LEVEL_ITEM_R,
    SKY_MODE_ITEM, SKY_MODE_ITEM_R, SKY_ORDER_ITEM, SKY_ORDER_ITEM_R,
    SRC_VALUES, STACK_ITEM, STACK_ITEM_R,
)


class _CfgMixin:
    """主题色刷新 / collect_config / apply_config（原 StackPageQt 的配置职责）。"""


    # ------------------------------------------------------------------ #
    # 主题刷新（v3.0.1：主窗口切换浅色/暗色后回调）
    # ------------------------------------------------------------------ #
    def refresh_theme_colors(self):
        """让参数区滚动容器与分栏手柄的配色跟上当前主题（修暗色白底残留）。"""
        try:
            make_scroll_theme_aware(getattr(self, "scroll", None))
        except Exception:
            pass
        apply_splitter_style(getattr(self, "_splitter", None))
        apply_splitter_style(getattr(self, "_right_split", None))   # v3.0.2：右栏上下分栏
        apply_splitter_style(getattr(self, "_top_split", None))     # v3.0.2：右栏右上左右分栏
        try:
            self.view.update()
        except Exception:
            pass

    # ------------------------------------------------------------------ #
    # 配置读写（键名与 Tk 版 v2.12.0 逐项一致）
    # ------------------------------------------------------------------ #
    def collect_config(self):
        return {
            "src_mode": self.src_box.currentText(),
            "src_dir": self.src_dir_edit.text().strip(),
            "align": ALIGN_ITEM.get(self.align_box.currentText(), "similarity"),
            "align_strategy": self._astrgy_value(),
            "stack": STACK_ITEM.get(self.stack_box.currentText(), "kappa"),
            "ref": REF_ITEM.get(self.ref_box.currentText(), "best"),
            "ref_frame": self.ref_frame_edit.text().strip(),
            "kappa": self.kappa_edit.text().strip(),
            "kappa_iters": self.kiter_edit.text().strip(),
            "kappa_low": self.klo_edit.text().strip(),
            "kappa_high": self.khi_edit.text().strip(),
            "robust_sigma": bool(self.robust_sw.isChecked()),   # v1.21：只增键，旧配置兼容
            "seg": self.seg_box.currentText(),
            "seg_min_frac": self.segminf_box.currentText().strip(),
            "canvas": self.canvas_box.currentText(),
            "min_cover": self.mincover_edit.text().strip(),
            "parallel": PAR_ITEM.get(self.par_box.currentText(), "balanced"),
            # v3.1.24：自定义档的进程数（只在档位=自定义时进引擎参数）
            "workers": self.par_workers_edit.text().strip(),
            "gpu": GPU_ITEM.get(self.gpu_box.currentText(), "auto"),
            # v3.1.26：天光档位（5 档）+ 两个细节。旧的 sky_norm 布尔仍写回（R4 只增
            # 不改），由档位派生 —— 带「组」（含 auto 的回退档）即 True。
            "sky_norm_level": SKY_LEVEL_ITEM.get(self.sky_level_box.currentText(), "auto"),
            "sky_norm": (SKY_LEVEL_ITEM.get(self.sky_level_box.currentText(), "auto")
                         in ("group", "both", "auto")),
            "sky_norm_mode": SKY_MODE_ITEM.get(self.sky_mode_box.currentText(), "add"),
            "sky_flat_order": int(SKY_ORDER_ITEM.get(
                self.sky_ord_box.currentText(), 1) or 1),
            "out_custom": bool(self.out_custom_sw.isChecked()),
            "out_dir": self.out_dir_edit.text().strip(),
            "save_fits": bool(self.save_fits_sw.isChecked()),
            "save_png": bool(self.save_png_sw.isChecked()),
            "save_report": bool(self.save_rep_sw.isChecked()),
            "process_dir": self.proc_dir_edit.text().strip(),
            "clean_process": bool(self.clean_proc_sw.isChecked()),
            "pv_ev": round(self._pv_raw("ev"), 2),
            "pv_hi": round(self._pv_raw("hi"), 3),
            "pv_asinh": round(self._pv_raw("asinh"), 2),
        }

    def _norm_kappa(self, v):
        """kappa 清洗统一委托 pm.norm_kappa（v3.0.23，数据层唯一定义）。"""
        return pm.norm_kappa(v)

    def apply_config(self, d):
        if not isinstance(d, dict):
            return
        try:
            v = d.get("src_mode")
            if v in SRC_VALUES:
                self.src_box.setCurrentText(v)
            v = d.get("src_dir")
            if isinstance(v, str):
                self.src_dir_edit.setText(v)
            v = d.get("align")
            if v in ALIGN_ITEM_R:
                self.align_box.setCurrentText(ALIGN_ITEM_R[v])
            v = d.get("align_strategy")
            if v in ALIGN_STRGY_ITEM_R:
                self.astrgy_box.setCurrentText(ALIGN_STRGY_ITEM_R[v])
                self._on_astrgy_changed()
            v = d.get("stack")
            if v in STACK_ITEM_R:
                self.stack_box.setCurrentText(STACK_ITEM_R[v])
            v = d.get("ref")
            if v in REF_ITEM_R:
                self.ref_box.setCurrentText(REF_ITEM_R[v])
            v = d.get("ref_frame")
            if isinstance(v, str):
                self.ref_frame_edit.setText(v)
            v = d.get("kappa")
            if isinstance(v, str) and v.strip():
                self.kappa_edit.setText(self._norm_kappa(v))
            v = d.get("kappa_iters")
            if isinstance(v, str) and v.strip():
                self.kiter_edit.setText(v)
            v = d.get("kappa_low")
            if isinstance(v, str):
                self.klo_edit.setText(v.strip())
            v = d.get("kappa_high")
            if isinstance(v, str):
                self.khi_edit.setText(v.strip())
            v = d.get("robust_sigma")               # v1.21：旧配置无此键 -> 保持默认关
            if isinstance(v, bool):
                self.robust_sw.setChecked(v)
            v = d.get("seg")
            if v in SEG_VALUES:
                self.seg_box.setCurrentText(v)
            v = d.get("seg_min_frac")
            if isinstance(v, str) and v.strip():
                try:
                    # v3.0.98：EditableComboBox 是**字符串精确匹配**，项目里存的 "0.80"
                    # 与预设项 "0.8" 对不上会静默回落到第 0 项（=0），用户看到的默认值
                    # 一直是错的。这里改成「先按数值规格化为 %g 再填」，兼容 0.8 / 0.80 /
                    # 0.800 等历史写法；规格化后仍不在预设里才追加进去（保留自定义值）。
                    fv = float(v)
                    if 0.0 <= fv <= 0.95:
                        s = "%g" % fv
                        if self.segminf_box.findText(s) < 0:
                            self.segminf_box.addItem(s)
                        self.segminf_box.setCurrentText(s)
                except ValueError:
                    pass
            v = d.get("canvas")
            if v in CANVAS_ITEM:
                self.canvas_box.setCurrentText(v)
            v = d.get("min_cover")
            if isinstance(v, str) and v.strip():
                try:
                    if int(float(v)) >= 1:
                        self.mincover_edit.setText(v.strip())
                except ValueError:
                    pass
            v = d.get("parallel")
            # v3.1.65：老配置存的是**中文显示文本**（collect_config 以前直接存
            # currentText()），这里一并认，别让老用户的档位在选择后失效。
            if v not in PAR_ITEM_R and v in PAR_ITEM:
                v = PAR_ITEM[v]
            if v in PAR_ITEM_R:
                self.par_box.setCurrentText(PAR_ITEM_R[v])
            v = d.get("workers")          # v3.1.24：旧配置无此键 → 保持默认填值
            if isinstance(v, str) and v.strip():
                try:
                    if int(float(v)) >= 1:
                        self.par_workers_edit.setText(str(int(float(v))))
                except ValueError:
                    pass
            self._sync_par_workers()
            v = d.get("gpu")
            if v not in GPU_ITEM_R and v in GPU_ITEM:
                v = GPU_ITEM[v]               # v3.1.65：兼容老配置里的中文文本
            if v in GPU_ITEM_R:
                self.gpu_box.setCurrentText(GPU_ITEM_R[v])
            # v3.1.26：天光档位。旧配置没有 sky_norm_level 键 → 由老 sky_norm 反推
            # （主动关过的=False 保持「关闭」，其余升到「全自动」），与数据层同口径。
            v = d.get("sky_norm_level")
            if v not in SKY_LEVEL_ITEM_R:
                v = "off" if d.get("sky_norm") is False else "auto"
            self.sky_level_box.setCurrentText(SKY_LEVEL_ITEM_R[v])
            v = d.get("sky_norm_mode")
            if v in SKY_MODE_ITEM_R:
                self.sky_mode_box.setCurrentText(SKY_MODE_ITEM_R[v])
            try:
                _ord = int(d.get("sky_flat_order") or 1)
            except (TypeError, ValueError):
                _ord = 1
            self.sky_ord_box.setCurrentText(SKY_ORDER_ITEM_R[1 if _ord < 2 else 2])
            try:
                self._sync_sky_rows()       # 档位回填后同步两个细节行的显隐
            except Exception:
                pass
            v = d.get("out_custom")
            if isinstance(v, bool):
                self.out_custom_sw.setChecked(v)
            v = d.get("out_dir")
            if isinstance(v, str):
                self.out_dir_edit.setText(v)
            for key, sw in (("save_fits", self.save_fits_sw),
                            ("save_png", self.save_png_sw),
                            ("save_report", self.save_rep_sw)):
                v = d.get(key)
                if isinstance(v, bool):
                    sw.setChecked(v)
            v = d.get("process_dir")
            if isinstance(v, str):
                self.proc_dir_edit.setText(v)
            v = d.get("clean_process")
            if isinstance(v, bool):
                self.clean_proc_sw.setChecked(v)
            # 成品预览滑块回填（越界值一律忽略）
            for key, skey, lo, hi in (("pv_ev", "ev", -3.0, 4.0),
                                      ("pv_hi", "hi", 95.0, 99.99),
                                      ("pv_asinh", "asinh", 0.0, 30.0)):
                v = d.get(key)
                if isinstance(v, (int, float)) and lo <= float(v) <= hi:
                    self._pv_sliders[skey].setValue(int(round(float(v) * 10)))
        except Exception:
            traceback.print_exc()
        self._sync_src_state()
        self._sync_seg_state()
        self._sync_ref_state()
        self._sync_canvas_state()
        self._sync_out_state()
        self._sync_proc_state()
        for key in ("ev", "hi", "asinh"):
            self._sync_pv_label(key)
        self._reload_frame_list()

    def _save_config(self):
        """把本页设置并回主界面的配置写盘（不覆盖其它节）。"""
        try:
            self.app.save_config_now()
        except Exception:
            traceback.print_exc()
