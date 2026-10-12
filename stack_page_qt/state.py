# -*- coding: utf-8 -*-
"""stack_page_qt.state —— 左栏宽度策略、联动状态、源信息与帧列表。

（自原单文件 `stack_page_qt.py` 拆分而来；对外接口由包 `__init__` 再导出。）
"""
import os

from PIL import Image

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QFileDialog, QTableWidgetItem
from qfluentwidgets import isDarkTheme

from ._optional import af, ast, pm
from .const import (
    CANVAS_ITEM, EXTS, REF_ITEM, REF_ITEM_R, SEG_OFF, SRC_ALL, SRC_DIR, SRC_OK,
)
from .layout import LEFT_CONTENT_PAD, VIEW_CONTENT_PAD, _left_min_panel_width
from .utils import fold_filename


class _StateMixin:
    """左栏宽度策略 / 联动状态 / 源信息与帧列表（原 StackPageQt 的状态职责）。"""


    # ---- v3.0.5：左栏宽度策略 ---- #
    def _width_avail(self):
        """左栏参数区当前可用内容宽度（扣掉滚动条 / 承载件 / 卡片边距等固定损耗）。

        v3.0.5：口径取「左栏自身宽度」与「滚动视口宽度」两者的最小值——
        首帧 / 分栏结算过程中承载件几何可能滞后于左栏，只看视口会把控件算宽、
        导致内容被左栏裁掉；只看左栏又可能忽略已经出现的纵向滚动条。
        取最小值可保证任何瞬时状态下控件都不会超出左栏可见宽度。
        """
        cands = []
        split = getattr(self, "_splitter", None)
        if split is not None and split.count() > 0:
            left = split.widget(0)
            if left is not None and left.width() > 0:
                cands.append(int(left.width()) - LEFT_CONTENT_PAD)
        scroll = getattr(self, "scroll", None)
        if scroll is not None:
            vw = int(scroll.viewport().width())
            if vw > 0:
                cands.append(vw - VIEW_CONTENT_PAD)
        if not cands:
            cands.append(int(self.width()) - LEFT_CONTENT_PAD)
        return max(0, int(min(cands)))

    def _left_min_width(self):
        """左栏最小宽度：按字体推算（分栏拖到最窄也放得下「标签 + 控件」）。"""
        return _left_min_panel_width(self.fontMetrics())

    def _apply_width_policy(self):
        """按左栏当前可用宽度重算标签列与各控件宽度上限。"""
        self._width.apply(self._width_avail())

    # ------------------------------------------------------------------ #
    # 联动状态
    # ------------------------------------------------------------------ #
    def _sync_src_state(self):
        need = self.src_box.currentText() == SRC_DIR
        self.src_dir_edit.setEnabled(need)
        self.btn_src_dir.setEnabled(need)

    def _sync_seg_state(self):
        # v3.0.51：段号输入框已移除，只剩「交集门限」的启用联动
        val = self.seg_box.currentText()
        self.segminf_box.setEnabled(val != SEG_OFF)

    def _sync_ref_state(self):
        manual = REF_ITEM.get(self.ref_box.currentText(), "best") == "manual"
        self.ref_frame_edit.setEnabled(manual)
        self._mark_ref_row()

    def _sync_canvas_state(self):
        is_max = CANVAS_ITEM.get(self.canvas_box.currentText(), "min") == "max"
        self.mincover_edit.setEnabled(is_max)

    def _sync_out_state(self):
        on = self.out_custom_sw.isChecked()
        self.out_dir_edit.setEnabled(on)
        self.btn_out_dir.setEnabled(on)

    def _sync_proc_state(self):
        clean = self.clean_proc_sw.isChecked()
        self.save_rep_sw.setEnabled(not clean)
        if clean:
            self.save_rep_sw.setChecked(False)

    def _on_astrgy_changed(self):
        self.perf_lb.setText(self._perf_hint() or
                             "本机性能探测不可用，将按档位默认值执行（均衡=物理核-1）")

    # ------------------------------------------------------------------ #
    # 目录选择
    # ------------------------------------------------------------------ #
    def _pick_dir(self, title, edit):
        d = QFileDialog.getExistingDirectory(self, title, edit.text().strip() or "")
        if d:
            edit.setText(d)

    def _pick_src_dir(self):
        self._pick_dir("选择指定帧目录", self.src_dir_edit)

    def _pick_out_dir(self):
        self._pick_dir("选择成品输出目录", self.out_dir_edit)

    def _pick_proc_dir(self):
        self._pick_dir("选择过程文件目录", self.proc_dir_edit)

    def _reset_proc_dir(self):
        self.proc_dir_edit.setText("")

    # ------------------------------------------------------------------ #
    # 帧收集
    # ------------------------------------------------------------------ #
    def _filter_page(self):
        """返回「① 筛选识别页」实例（v3.0.7）。

        self.app 在正常运行中是主窗口 MainWindow，而识别结果 rows 与输入目录
        input_path() 挂在筛选页 FilterPageQt 上；此前直接读 self.app.rows /
        self.app.input_path() 恒为空（MainWindow 两者都没有），导致本页收不到
        OK 帧与输入目录。这里统一解析：优先取主窗口的 filter_page，取不到再退回
        self.app（自检可能直接把筛选页当 app 传入）。
        """
        for cand in (getattr(self.app, "filter_page", None), self.app):
            if cand is not None and hasattr(cand, "rows"):
                return cand
        return self.app

    def _ok_frames(self):
        out = []
        for r in (getattr(self._filter_page(), "rows", None) or []):
            if not isinstance(r, dict):
                continue
            if str(r.get("verdict")) != "OK":
                continue
            p = r.get("path")
            if p and os.path.exists(p) and p.lower().endswith(EXTS):
                out.append(p)
        return sorted(out)

    def _all_frames(self):
        d = ""
        try:
            # v3.0.7：输入目录在筛选页上，不再问主窗口要
            d = self._filter_page().input_path()
        except Exception:
            d = ""
        if not d or not os.path.exists(d):
            return []
        if os.path.isfile(d):
            return [d]
        files = af.collect_files(d, EXTS) if af is not None else []
        return files

    def _dir_frames(self):
        d = self.src_dir_edit.text().strip()
        if not d or not os.path.isdir(d):
            return []
        out = []
        for root, _dirs, names in os.walk(d):
            for nm in sorted(names):
                if nm.lower().endswith(EXTS):
                    out.append(os.path.join(root, nm))
        return sorted(out)

    def _split_stacked(self, files):
        """把收进来的帧分成「留下的 / 已堆栈成品」两拨（v3.1.22）。

        成品按设计就落在素材目录里（`out_dir` 留空时引擎直接写回源帧文件夹），
        于是**上一轮跑完、下一轮再收帧就会把它们当素材收进来**：FITS 成品读得
        动、会静默参与叠加；PNG 成品撞上中文路径读不了，报成「读取失败」——
        用户 2026-10-12 反馈的就是后者（实查那次 571 帧里混了 3 张成品）。

        判定口径由数据层给（`pm.is_stacked_file`：名字含 stack / master /
        integrated / final / autostack / drizzle），与项目扫素材（帧组）同一条，
        界面不再自己写「只看 STACK_ 前缀」。
        """
        if pm is None or not files:
            return list(files or []), []
        kept, dropped = [], []
        for f in files:
            try:
                if pm.is_stacked_file(f):
                    dropped.append(f)
                    continue
            except Exception:
                pass
            kept.append(f)
        return kept, dropped

    def _gather_files(self, quiet=False):
        mode = self.src_box.currentText()
        if mode == SRC_OK:
            files = self._ok_frames()
        elif mode == SRC_ALL:
            files = self._all_frames()
        else:
            files = self._dir_frames()
            if self._test_frame_limit > 0:      # 自检用（正常使用恒为 0）
                files = files[:self._test_frame_limit]
        # v3.1.22：三条来路（识别 OK 帧 / 输入目录 / 指定目录）统一过一道
        # 「已堆栈成品」筛 —— 此前只有「输入目录全部帧」挡了 STACK_ 前缀，
        # 「指定目录」这条完全没挡，成品就这么混进来了。
        # 剔掉的名单记在 self._dropped_stacked，由 start() 在**日志清空之后**统一打，
        # 否则会被 start() 的 _clear_log() 冲掉。
        files, self._dropped_stacked = self._split_stacked(files)
        if not files and not quiet:
            if mode == SRC_OK:
                self._warn("暂无 OK 帧",
                           "① 页还没有识别结果。请先到「筛选识别」页跑一次识别，\n"
                           "或把帧来源改成「输入目录全部帧」。")
            elif mode == SRC_ALL:
                self._warn("无可用帧", "输入目录里没找到支持的图像文件。")
            else:
                self._warn("无可用帧", "指定目录不存在或没有支持的图像文件。")
        return files

    def _refresh_src_info(self):
        mode = self.src_box.currentText()
        try:
            files = list(self._gather_files(quiet=True))
        except Exception:
            files = []
        if mode == SRC_OK:
            txt = "可用帧：%d（① 页识别 OK 帧）" % len(files)
        elif mode == SRC_ALL:
            txt = "可用帧：%d（输入目录全部帧）" % len(files)
        else:
            txt = "可用帧：%d（指定目录全部帧）" % len(files)
        self.src_info.setText(txt)
        self._fill_frame_list(files)

    def refresh_source_info(self):
        self._refresh_src_info()

    def sync_from_filter(self, path):
        """把①页的输入目录同步到本页「指定目录」输入框（v3.0.7）。

        覆盖条件刻意收紧：只有该输入框为空、或当前内容正是上一次自动同步进去的值
        时才写入。用户手工挑过目录（内容既非空也不等于上次自动值）就一律不动，
        避免①页换目录时把用户的选择顶掉。

        返回是否真的改动了输入框，供调用方决定要不要顺带刷新帧统计。
        """
        path = (path or "").strip()
        if not path or not os.path.isdir(path):
            return False
        cur = self.src_dir_edit.text().strip()
        if cur and cur != self._auto_src_dir:
            return False        # 用户手工指定过，不覆盖
        if cur == path:
            return False        # 已经是这个目录，无需重复写（免得触发多余刷新）
        self.src_dir_edit.setText(path)
        self._auto_src_dir = path
        return True

    # ------------------------------------------------------------------ #
    # 帧列表
    # ------------------------------------------------------------------ #
    @staticmethod
    def _norm_path(path):
        try:
            return os.path.normcase(os.path.abspath(path))
        except Exception:
            return str(path)

    def _row_map(self):
        out = {}
        # v3.0.7：星点数据来自筛选页 rows，走 _filter_page() 解析
        for r in (getattr(self._filter_page(), "rows", None) or []):
            if not isinstance(r, dict):
                continue
            p = r.get("path")
            if p:
                out[self._norm_path(p)] = r
        return out

    @staticmethod
    def _fmt_num(v, nd):
        if v is None or v == "":
            return "-"
        try:
            f = float(v)
        except (TypeError, ValueError):
            return str(v)
        if nd <= 0:
            return str(int(round(f)))
        return ("%%.%df" % nd) % f

    @staticmethod
    def _verdict_color(verdict):
        dark = isDarkTheme()
        if verdict == "OK":
            return QColor("#5fe39a" if dark else "#0f7b3f")
        if verdict == "ERROR":
            return QColor("#9aa7b8" if dark else "#5a6472")
        return QColor("#ff8f9d" if dark else "#b3161f")

    def _fill_frame_list(self, files):
        self._list_files = list(files or [])
        rows = self._row_map()
        tbl = self.frame_list
        tbl.setRowCount(0)
        tbl.setRowCount(len(self._list_files))
        n_known = 0
        for i, path in enumerate(self._list_files, 1):
            r = rows.get(self._norm_path(path)) or {}
            if r:
                n_known += 1
            verdict = str(r.get("verdict") or "-")
            # v3.0.4：文件名过长折叠成「前段*后段」显示（保留扩展名段），
            # 该列悬停提示始终给出完整文件名，避免折叠后认不出是哪个文件。
            fname = os.path.basename(path)
            shown, _folded = fold_filename(fname)
            vals = [str(i), shown,
                    self._fmt_num(r.get("n_stars"), 0),
                    self._fmt_num(r.get("mean_fwhm"), 2), verdict]
            for c, txt in enumerate(vals):
                it = QTableWidgetItem(txt)
                if c in (0, 2, 3, 4):
                    it.setTextAlignment(Qt.AlignCenter)
                if c == 1:
                    it.setToolTip(fname)          # 悬停显示完整文件名
                if c == 4:
                    it.setForeground(self._verdict_color(verdict))
                tbl.setItem(i - 1, c, it)
        self._mark_ref_row()
        self.list_info.setText(
            "共 %d 帧（%d 帧带①页星点数据）；FWHM 越小星点越锐，序号＝引擎整批 1-based 序号"
            % (len(self._list_files), n_known))

    def _reload_frame_list(self, files=None):
        if files is None:
            try:
                files = self._gather_files(quiet=True)
            except Exception:
                files = []
        self._fill_frame_list(files)

    def _ref_target_row(self):
        spec = self.ref_frame_edit.text().strip()
        mode = REF_ITEM.get(self.ref_box.currentText(), "best")
        files = self._list_files
        if mode != "manual" or not spec:
            return None
        if spec.lstrip("#").isdigit():
            idx = int(spec.lstrip("#"))
            return (idx - 1) if 1 <= idx <= len(files) else None
        low = spec.lower()
        for i, f in enumerate(files):
            if low in os.path.basename(f).lower():
                return i
        return None

    def _mark_ref_row(self):
        tbl = self.frame_list
        target = self._ref_target_row()
        try:
            tbl.clearSelection()
        except Exception:
            pass
        if target is None or target >= tbl.rowCount():
            return
        try:
            tbl.selectRow(target)
            tbl.scrollToItem(tbl.item(target, 0))
        except Exception:
            pass

    def _on_list_select(self):
        rows = self.frame_list.selectionModel().selectedRows()
        if not rows:
            return
        self._preview_frame(rows[0].row() + 1)

    def _on_list_double(self):
        rows = self.frame_list.selectionModel().selectedRows()
        if not rows:
            return
        idx = rows[0].row() + 1
        files = self._list_files
        if not (1 <= idx <= len(files)):
            return
        self.ref_box.setCurrentText(REF_ITEM_R["manual"])
        self.ref_frame_edit.setText(str(idx))
        self._sync_ref_state()
        self._append_log("参考帧 → 第 %d 帧：%s（已切到「手动指定」）"
                         % (idx, os.path.basename(files[idx - 1])))

    def _preview_frame(self, idx):
        """读单帧并拉伸成 8bit 显示在预览区（只读，不写盘）。"""
        files = self._list_files
        if ast is None or not (1 <= idx <= len(files)):
            return
        path = files[idx - 1]
        try:
            p = ast.default_params()
            res = ast.read_frame_hwc(path, p)
            hwc = res[0] if isinstance(res, tuple) else res
            img8 = ast.stretch_to_8bit(hwc, p["png_lo_pct"], p["png_hi_pct"],
                                       p["png_asinh"], lo_mode=p["png_lo_mode"],
                                       lo_sigma=p["png_lo_sigma"])
            arr = img8
            pil = Image.fromarray(arr if getattr(arr, "ndim", 2) == 2
                                  else arr[:, :, :3])
        except Exception as exc:
            self._append_log("预览第 %d 帧失败：%s: %s"
                             % (idx, type(exc).__name__, exc))
            if not self.view.has_image():
                self.view.clear("第 %d 帧读取失败：%s（详见下方日志）"
                                % (idx, os.path.basename(path)))
                self.prev_hint.setText("第 %d 帧读取失败：%s"
                                       % (idx, os.path.basename(path)))
            return
        self._preview_mode = "frame"
        self._stack_pil = self._stack_pil      # 保留成品图（回成品按钮用）
        self.view.set_pil(pil, reset_view=True)
        self.prev_hint.setText("单帧预览 #%d ｜ %s（双击该行可设为参考帧）"
                               % (idx, os.path.basename(path)))
        self.btn_back_stack.setEnabled(self._stack_pil is not None)

    def _show_stack_preview(self):
        if self._stack_pil is None:
            return
        self._preview_mode = "stack"
        self.view.set_pil(self._stack_pil, reset_view=False)
        self.prev_hint.setText("成品预览（滚轮缩放 / 拖拽平移）")
        self.btn_back_stack.setEnabled(False)
