# -*- coding: utf-8 -*-
"""astro_gui.filterpage.viewer —— `_PreviewMixin`：右栏单帧预览。

单击表格行 → 生成预览（灰度拉伸 + 星点标记）、彩色 / 黑白切换、缩放与适应、
以及「星点标记」开关的联动（`_sync_marks_state`）。

（自 `astro_gui/filterpage.py` 拆分而来；对外接口由包 `__init__` 统一再导出。）
"""
import os

from ..preview import PreviewWorker


class _PreviewMixin:
    """预览：选中渲染 / 星点标记 / 彩色模式 / 缩放，以及标记开关联动。"""

    def _sync_marks_state(self):
        """标记开关联动：控件尚未构建时安全跳过"""
        sw = getattr(self, "marks_sw", None)
        if sw is None:
            return
        on = bool(sw.isChecked())
        for name in ("btn_zoom_out", "btn_zoom_in", "btn_fit"):
            w = getattr(self, name, None)
            if w is not None:
                w.setEnabled(True)
        if getattr(self, "_pv_source", None) is not None:
            self.pv_info.setText("星点标记：%s" % ("开" if on else "关"))

    # ------------------------------------------------------------------ #
    # 预览
    # ------------------------------------------------------------------ #
    def on_select(self):
        sel = self.table.selectionModel().selectedRows()
        if not sel:
            return
        idx = sel[0].row()
        if idx >= len(self.rows):
            return
        row = self.rows[idx]
        if not row.get("path"):
            return
        try:
            params = self.get_params()
        except Exception:
            params = None
        self.pv_info.setText("正在渲染 %s …" % os.path.basename(row.get("path", "")))
        self._pv_worker = PreviewWorker(row, params, self.marks_sw.isChecked(), self)
        self._pv_worker.sig_ok.connect(self._on_preview_ok)
        self._pv_worker.sig_fail.connect(self._on_preview_fail)
        self._pv_worker.start()

    def _on_preview_ok(self, plain_mono, marked_mono, plain_color, marked_color,
                       info, path, _note):
        self._preview_plain = plain_mono
        self._preview_marked = marked_mono
        # v3.0.8：彩色份（本帧无彩色信息时为 None，届时按钮自动退回黑白）
        self._preview_plain_c = plain_color
        self._preview_marked_c = marked_color
        self._preview_has_color = plain_color is not None
        self._preview_path = path
        self._preview_info = info
        self.pv_info.setText(info)
        self._sync_color_btn()
        if self._color_mode and not self._preview_has_color:
            self._color_mode = False        # 该帧无彩色，退回黑白并同步按钮文案
        self._render_preview_now(reset=True)

    def _on_preview_fail(self, msg, path):
        self.pv_info.setText(msg)
        self.view.clear("%s\n%s" % (os.path.basename(path or ""), msg))

    def _render_preview_now(self, reset=False):
        pil = self._cur_preview()
        if pil is None:
            return
        if reset:
            self.view.clear()
        self.view.set_pil(pil, reset_view=reset)
        # v3.0.75：`zoom` 是 PvView 的**只读属性**（@property），此前多写了一对
        # 括号当成方法调用 → `'float' object is not callable`，预览一渲染就抛异常。
        self.zoom_lb.setText("%d%%" % int(round(self.view.zoom * 100)))

    def _cur_preview(self):
        """按「标记开关 + 彩色/黑白」取当前应显示的 PIL。"""
        marked = self.marks_sw.isChecked()
        if self._color_mode and getattr(self, "_preview_has_color", False):
            return (self._preview_marked_c if marked else self._preview_plain_c)
        return (self._preview_marked if marked else self._preview_plain)

    def _clear_color_cache(self):
        """v3.0.8：丢弃彩色预览缓存并把按钮复位（换帧 / 清空预览时调用）。"""
        self._preview_plain_c = None
        self._preview_marked_c = None
        self._preview_has_color = False
        self._color_mode = False
        btn = getattr(self, "btn_color", None)
        if btn is not None:
            self._sync_color_btn()

    def _sync_color_btn(self):
        """彩色按钮：本帧有彩色才可用，文案显示当前显示模式。"""
        has = bool(getattr(self, "_preview_has_color", False))
        self.btn_color.setEnabled(has)
        self.btn_color.setText("彩色" if self._color_mode else "黑白")
        self.btn_color.setToolTip(
            "单帧预览的显示方式：点击在彩色 / 黑白之间切换\n"
            + ("当前：%s" % ("彩色" if self._color_mode else "黑白"))
            + ("" if has else "\n（本帧无彩色信息，仅黑白可用）"))

    def toggle_color_mode(self):
        """v3.0.8：单帧预览在彩色 / 黑白之间切换（同一帧已缓存两份，切换不重读盘）。"""
        if not getattr(self, "_preview_has_color", False):
            self.status_lb.setText("本帧无彩色信息，只能按黑白显示")
            return
        self._color_mode = not self._color_mode
        self._sync_color_btn()
        if self._cur_preview() is None:
            return
        self.view.clear()
        self._render_preview_now(reset=True)
        self.status_lb.setText("预览色彩：%s" % ("彩色" if self._color_mode else "黑白"))

    def toggle_marks(self):
        if self._preview_plain is None:
            return
        self._render_preview_now(reset=False)
        self.status_lb.setText("预览标记：%s" % ("显示" if self.marks_sw.isChecked() else "隐藏"))

    def zoom_preview(self, ratio):
        if not self.view.has_image():
            return
        self.view.zoom_by(ratio)
        # v3.0.75：`zoom` 是 PvView 的**只读属性**（@property），此前多写了一对
        # 括号当成方法调用 → `'float' object is not callable`，预览一渲染就抛异常。
        self.zoom_lb.setText("%d%%" % int(round(self.view.zoom * 100)))

    def fit_preview(self):
        if not self.view.has_image():
            return
        self.view.fit()
        self.zoom_lb.setText("100%")
