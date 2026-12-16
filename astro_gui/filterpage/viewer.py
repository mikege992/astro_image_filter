# -*- coding: utf-8 -*-
"""astro_gui.filterpage.viewer —— `_PreviewMixin`：右栏单帧预览。

单击表格行 → 生成预览（灰度拉伸 + 星点标记）、彩色 / 黑白切换、缩放与适应、
以及「星点标记」开关的联动（`_sync_marks_state`）。

（自 `astro_gui/filterpage.py` 拆分而来；对外接口由包 `__init__` 统一再导出。）
"""
from i18n import t  # i18n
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
            self.pv_info.setText(t("星点标记：%s") % (t("开") if on else t("关")))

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
        path = row.get("path")
        self.pv_info.setText(t("正在渲染 %s …") % os.path.basename(path or ""))
        # v3.1.65：连点几行时上一次的线程可能还在读盘。先让它退役（置取消 +
        # 断开信号），再起新的；否则先点的慢帧最后回报，画面会「串帧」。
        self._retire_pv_worker()
        self._pv_expect = path
        w = PreviewWorker(row, params, self.marks_sw.isChecked(), self)
        self._pv_worker = w
        w.sig_base.connect(self._on_preview_base)   # v3.1.171：先出图
        w.sig_ok.connect(self._on_preview_ok)
        w.sig_fail.connect(self._on_preview_fail)
        w.start()

    def _retire_pv_worker(self):
        """把上一次的预览线程下线（v3.1.65）。

        没跑完的 QThread 不能被 Python 回收（run() 还在跑、C++ 对象先没了 =
        整进程崩），所以先挂到 `_pv_dead` 里，等它自己的 finished 到了再摘掉。
        """
        w = getattr(self, "_pv_worker", None)
        self._pv_worker = None
        if w is None:
            return
        try:
            w.cancel()
            for sig in (w.sig_ok, w.sig_fail):
                try:
                    sig.disconnect()
                except Exception:
                    pass
        except Exception:
            pass
        dead = getattr(self, "_pv_dead", None)
        if dead is None:
            dead = self._pv_dead = []
        dead.append(w)
        try:
            w.finished.connect(lambda _w=w: self._pv_reap(_w))
        except Exception:
            pass

    def _pv_reap(self, w):
        """线程收尾后从退役列表摘掉（v3.1.65）。"""
        dead = getattr(self, "_pv_dead", None)
        try:
            if dead and w in dead:
                dead.remove(w)
        except Exception:
            pass
        try:
            w.deleteLater()
        except Exception:
            pass

    def _on_preview_base(self, plain_mono, path, info):
        """一阶段：先把画面摆上（v3.1.171）。

        星点圈还没算出来，所以 `_preview_marked` 置空 —— `_cur_preview()` 会自动
        退回这张原图。这样在这 0.7 秒里拨标记开关也不会「没反应」，只是暂时没圈。
        """
        if path != getattr(self, "_pv_expect", path):
            return
        self._preview_plain = plain_mono
        self._preview_marked = None
        self._preview_plain_c = None
        self._preview_marked_c = None
        self._preview_has_color = False
        self._preview_path = path
        self._color_mode = False
        self.pv_info.setText(info)
        self._render_preview_now(reset=True)

    def _on_preview_ok(self, plain_mono, marked_mono, plain_color, marked_color,
                       info, path, _note):
        # v3.1.65：只认「当前选中那一帧」的结果。线程已经退役时信号也断过，
        # 这里再校一次路径，防断连失败（信号早排进队列）时把旧帧画上去。
        if path != getattr(self, "_pv_expect", path):
            return
        self._preview_plain = plain_mono
        self._preview_marked = marked_mono
        # v3.0.8：彩色份（本帧无彩色信息时为 None，届时按钮自动退回黑白）
        self._preview_plain_c = plain_color
        self._preview_marked_c = marked_color
        self._preview_has_color = plain_color is not None
        self._preview_path = path
        self._preview_info = info
        self.pv_info.setText(info)
        # v3.1.153：本帧生效模式 = 偏好 ∧ 本帧有彩色。
        # 旧写法「无彩色就把 _color_mode 置 False」会**永久**改掉模式，
        # 于是删帧/清空后再点别的帧就变回黑白了。
        self._color_mode = bool(self._color_pref) and self._preview_has_color
        self._sync_color_btn()
        # v3.1.171：二阶段只是把星点圈补上 —— 若一阶段的图已经摆上（has_image），
        # 保持当前缩放，别把用户刚放大的视图弹回「适应窗口」。
        self._render_preview_now(reset=not self.view.has_image())

    def _on_preview_fail(self, msg, path):
        # v3.1.65：同样只认当前选中那一帧的失败，别用旧帧的错误盖掉新帧
        if path != getattr(self, "_pv_expect", path):
            return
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
        if marked:
            # v3.1.171：星点圈可能还没算完（一阶段刚回来，marked 为空）——
            # 先给原图，别让画面空着、也别让开关看着像坏了。
            return self._preview_marked or self._preview_plain
        return self._preview_plain

    def _clear_color_cache(self):
        """丢弃彩色预览缓存（换帧 / 清空预览 / 删帧时调用）。

        v3.1.153：**只清缓存，不动 `_color_pref`** —— 用户选的黑白/彩色要记住。
        某帧没彩色时 `_color_mode` 归 False（临时按黑白画），偏好仍在，
        下一张有彩色的帧自动恢复。
        """
        self._preview_plain_c = None
        self._preview_marked_c = None
        self._preview_has_color = False
        self._color_mode = False
        btn = getattr(self, "btn_color", None)
        if btn is not None:
            self._sync_color_btn()

    def _sync_color_btn(self):
        """彩色按钮：本帧有彩色才可用，文案显示「当前该用哪种」。

        文案口径（v3.1.153）：有彩色帧时按本帧生效模式；无彩色帧/空预览时
        按用户偏好显示 —— 否则删完帧按钮自己变回「黑白」，看着就像模式丢了。
        """
        has = bool(getattr(self, "_preview_has_color", False))
        eff = self._color_mode if has else bool(getattr(self, "_color_pref", False))
        self.btn_color.setEnabled(has)
        self.btn_color.setText(t("彩色") if eff else t("黑白"))
        self.btn_color.setToolTip(
            t("单帧预览的显示方式：点击在彩色 / 黑白之间切换\n")
            + (t("当前：%s") % (t("彩色") if eff else t("黑白")))
            + ("" if has else t("\n（本帧无彩色信息，仅黑白可用）")))

    def toggle_color_mode(self):
        """单帧预览在彩色 / 黑白之间切换（同一帧已缓存两份，切换不重读盘）。

        v3.1.153：翻转的是**偏好** `_color_pref`（跨帧保持），本帧生效值跟着走。
        """
        if not getattr(self, "_preview_has_color", False):
            self.status_lb.setText(t("本帧无彩色信息，只能按黑白显示"))
            return
        self._color_pref = not bool(getattr(self, "_color_pref", False))
        self._color_mode = self._color_pref
        self._sync_color_btn()
        if self._cur_preview() is None:
            return
        self.view.clear()
        self._render_preview_now(reset=True)
        self.status_lb.setText(t("预览色彩：%s") % (t("彩色") if self._color_mode else t("黑白")))

    def toggle_marks(self):
        if self._preview_plain is None:
            return
        self._render_preview_now(reset=False)
        on = self.marks_sw.isChecked()
        if on and self._preview_marked is None:
            self.pv_info.setText(t("星点标记：正在计算…"))
        else:
            self.pv_info.setText(t("星点标记：%s") % (t("显示") if on else t("隐藏")))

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
