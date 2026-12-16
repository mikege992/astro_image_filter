# -*- coding: utf-8 -*-
"""astro_gui.filterpage.table —— `_TableMixin`：结果表格与帧操作。

结果表的填充与排序、双击改判定、右键菜单、删除选中图片（跨平台进回收站）、
导出 CSV。列宽与列名取自 `styles`，判定徽章由 `VerdictDelegate` 绘制。

（自 `astro_gui/filterpage.py` 拆分而来；对外接口由包 `__init__` 统一再导出。）
"""
from i18n import t  # i18n
import csv
import os
import sys

from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import QApplication, QFileDialog, QTableWidgetItem
from qfluentwidgets import isDarkTheme

from ..config import _write_error_log
from .._optional import pm
from ..styles import (BAD_ROW_TX, COL_JUDGE_KEYS, HEADERS, LEFT_ALIGN_COLS,
                      TABLE_COLS, ZEBRA_EVEN, ZEBRA_ODD, verdict_tint)
from ..trash import (TRASH_NAME, is_readonly, path_key, send_to_trash,
                     trash_target_ok)


def _fmt_opt(val, fmt):
    """v3.1.25：背景光害三项可能为 None（ERROR 行 / 数据不足）→ 显示 "-"。"""
    if val is None:
        return "-"
    try:
        return fmt % float(val)
    except (TypeError, ValueError):
        return "-"


class _TableMixin:
    """结果表格：填充 / 排序 / 改判定 / 删除 / 导出 CSV。"""

    # ------------------------------------------------------------------ #
    # 表格
    # ------------------------------------------------------------------ #
    def _row_values(self, row):
        trail_on = row.get("trail_on", True)
        sat_txt = (t("是") if row.get("satellite") else t("否")) if trail_on else "-"
        plane_txt = (t("是") if row.get("airplane") else t("否")) if trail_on else "-"
        return (os.path.basename(row.get("path", "")), row.get("verdict", ""),
                row.get("n_stars", 0), row.get("mean_fwhm", 0.0),
                # v2.12.0：亮星口径（最亮 N 颗的 FWHM 中位）—— 跨帧可比的星点大小
                _fmt_opt(row.get("fwhm_top"), "%.2f"),
                row.get("n_elongated", 0), "%.4f" % (float(row.get("sat_ratio", 0.0)) * 100),
                sat_txt, plane_txt, "%.4f" % float(row.get("sky_bg", 0.0)),
                # v3.1.25：背景光害三项（未拉伸原始亮度）——水位 / 坡度是 ADU，
                # 方向性无量纲（越大越杂乱）。数值与「原因」列里的判据说明同一口径。
                _fmt_opt(row.get("sky_adu"), "%.0f"),
                _fmt_opt(row.get("sky_grad"), "%.0f"),
                _fmt_opt(row.get("sky_lin"), "%.3f"),
                row.get("issues", ""))

    @staticmethod
    def _tint(kind):
        """判定 → (徽章底色, 文字色, 描边色)。v3.0.9 起统一走 verdict_tint。

        旧口径是「判定格整格铺底」，底色沿用 Tk 版深蓝色板，与 Fluent 深灰界面
        不同系，且 BAD / OK 的突出程度几乎一样（对比度 1.13 vs 1.14）。现在只有
        BAD 会拿到实心底色，OK / ERROR 只描边。
        """
        return verdict_tint(kind)

    def _zebra(self, idx):
        """斑马纹。v3.0.9：改为中性深灰，去掉旧 Tk 版的深蓝调（#13233c）。"""
        dark = isDarkTheme()
        pair = ZEBRA_ODD if idx % 2 == 0 else ZEBRA_EVEN
        return QColor(pair[0] if dark else pair[1])

    def _append_table_row(self, row):
        idx = self.table.rowCount()
        self.table.insertRow(idx)
        self._fill_row(idx, row)

    def _fill_row(self, idx, row):
        verdict = str(row.get("verdict") or "").strip().upper()
        zebra = self._zebra(idx)
        is_bad = verdict == "BAD"
        for c, txt in enumerate(self._row_values(row)):
            it = self.table.item(idx, c)
            if it is None:
                it = QTableWidgetItem()
                self.table.setItem(idx, c, it)
            it.setText(str(txt))
            # v3.1.25：对齐方式按**列名**判（此前按写死的列号 `(0, 9)`，插列即错位）
            it.setTextAlignment(
                Qt.AlignLeft | Qt.AlignVCenter
                if TABLE_COLS[c] in LEFT_ALIGN_COLS else Qt.AlignCenter)
            # v3.0.9：所有列统一中性行底；判定格的徽章交给 VerdictDelegate 绘制，
            # 这里不再给判定格铺底色，避免与徽章叠色
            it.setBackground(zebra)
            # BAD 行的文件名同步转淡红，横向扫视时能一眼定位废帧；
            # 其余行清空自定义前景色，回退到主题默认文字色（防止复用 item 时残留）
            if is_bad and TABLE_COLS[c] == "file":
                it.setForeground(QBrush(QColor(BAD_ROW_TX)))
            else:
                it.setForeground(QBrush())
        self._mark_ref_row()

    def refresh_table(self):
        self.table.setRowCount(0)
        for idx, row in enumerate(self.rows):
            self._append_table_row(row)

    def _sync_column_visibility(self):
        """v3.1.25：未启用的判据 → 隐藏对应列（所见即所得）。

        依据是**当前实际生效值**（该档全局值 + 本页微调合并后），不是只看选了哪一档：
        在识别参数卡里临时关掉某条判据，那一列立刻收起。常显列（文件 / 判定 / 原因）
        以及数据层不可用（pm=None）时一律全显。

        ⚠️ 导出 CSV **不受此影响**（始终全列）—— 界面少几列是为了不挤，数据该全。
        """
        if getattr(self, "table", None) is None:
            return
        eff = None
        if pm is not None:
            try:
                eff = pm.screen_params_merged(self._screen_level,
                                              self._collect_overlay()[0])
            except Exception:
                eff = None
        for i, c in enumerate(TABLE_COLS):
            keys = COL_JUDGE_KEYS.get(c)
            if not keys or eff is None:
                self.table.setColumnHidden(i, False)
                continue
            self.table.setColumnHidden(
                i, not any(bool(eff.get(k, True)) for k in keys))

    def _on_header_clicked(self, col_idx):
        if col_idx < 0 or col_idx >= len(TABLE_COLS):
            return
        col = TABLE_COLS[col_idx]
        if self._sort_col == col:
            self._sort_rev = not self._sort_rev
        else:
            self._sort_col = col
            self._sort_rev = False
        self.rows.sort(key=self._sort_key(col), reverse=self._sort_rev)
        for i, c in enumerate(TABLE_COLS):
            suffix = ""
            if c == self._sort_col:
                suffix = " ▼" if self._sort_rev else " ▲"
            self.table.horizontalHeaderItem(i).setText(HEADERS[c] + suffix)
        self.refresh_table()

    def _sort_key(self, col):
        if col == "file":
            return lambda r: os.path.basename(r.get("path", "")).lower()
        if col == "verdict":
            order = {"OK": 0, "BAD": 1, "ERROR": 2}
            return lambda r: order.get(r.get("verdict"), 9)
        if col == "n_stars":
            return lambda r: r.get("n_stars", 0)
        if col == "fwhm":
            return lambda r: r.get("mean_fwhm", 0.0)
        if col == "fwhm_top":
            return lambda r: float(r.get("fwhm_top") or 0.0)
        if col == "elong":
            return lambda r: r.get("n_elongated", 0)
        if col == "sat":
            return lambda r: float(r.get("sat_ratio", 0.0)) * 100
        if col == "satellite":
            return lambda r: 0 if r.get("satellite") else 1
        if col == "airplane":
            return lambda r: 0 if r.get("airplane") else 1
        if col == "sky":
            return lambda r: float(r.get("sky_bg", 0.0))
        # v3.1.25：背景光害三项按数值排序（ERROR 行是 None，按 0 排在最小端）
        if col == "water":
            return lambda r: float(r.get("sky_adu") or 0.0)
        if col == "grad":
            return lambda r: float(r.get("sky_grad") or 0.0)
        if col == "lin":
            return lambda r: float(r.get("sky_lin") or 0.0)
        return lambda r: str(r.get("issues", ""))

    def _mark_ref_row(self):
        pass

    # ------------------------------------------------------------------ #
    # 双击改判定
    # ------------------------------------------------------------------ #
    def on_double_click(self):
        rows = self.table.selectionModel().selectedRows()
        if not rows:
            return
        idx = rows[0].row()
        if idx >= len(self.rows):
            return
        row = self.rows[idx]
        if row.get("verdict") == "ERROR":
            self._warn(t("无法修改"), t("该帧分析失败（ERROR），无法手动标记 OK/BAD。"))
            return
        old = row.get("verdict")
        row["verdict"] = "BAD" if old == "OK" else "OK"
        self._fill_row(idx, row)
        # v3.1.156：手动改的判定必须跟着回项目 —— 以前写回只发生在「识别跑完那一刻」，
        # 之后再双击改的就只停在内存里，返回详情页就没了。
        try:
            self._manual_dirty = True
        except Exception:
            pass
        n_ok = sum(1 for r in self.rows if r.get("verdict") == "OK")
        n_bad = sum(1 for r in self.rows if r.get("verdict") == "BAD")
        n_err = sum(1 for r in self.rows if r.get("verdict") == "ERROR")
        self.status_lb.setText(t("OK:%d BAD:%d 错误:%d 共 %d（双击行可手动切换）")
                               % (n_ok, n_bad, n_err, len(self.rows)))
        if self._preview_path and path_key(self._preview_path) == path_key(row.get("path", "")):
            self._preview_info = self._preview_info.replace(
                t("判定=") + old, t("判定=") + row["verdict"], 1)
            self.pv_info.setText(self._preview_info)

    # ------------------------------------------------------------------ #
    # 删除（跨平台：回收站 / 废纸篓）
    # ------------------------------------------------------------------ #
    def _show_table_menu(self, pos):
        rows = self.table.selectionModel().selectedRows()
        if not rows:
            return
        self._menu.exec(self.table.viewport().mapToGlobal(pos))

    def delete_selected_images(self):
        rows = self.table.selectionModel().selectedRows()
        if not rows:
            return
        idxs = sorted({r.row() for r in rows}, reverse=True)
        sel_rows = [self.rows[i] for i in idxs if 0 <= i < len(self.rows)]
        paths = [r.get("path") for r in sel_rows if r.get("path")]
        if not paths:
            return
        names = "\n".join(os.path.basename(p) for p in paths[:5])
        if len(paths) > 5:
            names += t("\n... 等共 %d 张") % len(paths)

        readonly = [p for p in paths if is_readonly(p)]
        norecycle = []
        for p in paths:
            ok_pos, why_pos = trash_target_ok(p)
            if not ok_pos:
                norecycle.append((p, why_pos))
        tip = ""
        if readonly:
            tip += (t("\n\n注意：其中 %d 张为只读文件（本工具不会自动修改文件属性，"
                    "若失败请先去除只读）。") % len(readonly))

        if not self._ask(t("删除确认"),
                         t("确定删除选中的 %d 张图片并移入%s？\n%s%s")
                         % (len(paths), TRASH_NAME, names, tip)):
            return

        if norecycle:
            detail = "\n".join("- %s（%s）" % (os.path.basename(p), why)
                               for p, why in norecycle[:8])
            if len(norecycle) > 8:
                detail += t("\n... 等共 %d 张") % len(norecycle)
            if not self._ask(t("该位置没有%s，将永久删除") % TRASH_NAME,
                             t("以下 %d 张位于没有%s的位置，删除后无法还原（永久删除）：\n%s\n\n"
                             "仍要继续吗？") % (len(norecycle), TRASH_NAME, detail)):
                return

        QApplication.setOverrideCursor(Qt.WaitCursor)
        self.status_lb.setText(t("正在删除 %d 张图片…") % len(paths))
        QApplication.processEvents()
        removed_keys = set()
        failed = []
        missing = []
        try:
            for p in paths:
                try:
                    if not os.path.lexists(p):
                        missing.append(p)
                        removed_keys.add(path_key(p))
                        continue
                    ok_one, why = send_to_trash(p)
                except Exception as e:
                    _write_error_log(t("删除失败"), sys.exc_info())
                    ok_one, why = False, t("未知异常：%s") % e
                if ok_one:
                    removed_keys.add(path_key(p))
                else:
                    failed.append((p, why))
        finally:
            QApplication.restoreOverrideCursor()

        sel_keys = {path_key(p) for p in paths}
        keep = []
        for r in self.rows:
            k = path_key(r.get("path", ""))
            if k in sel_keys and (k in removed_keys or not os.path.lexists(r.get("path", ""))):
                continue
            keep.append(r)
        self.rows = keep
        self.refresh_table()
        self.btn_export.setEnabled(bool(self.rows))

        if self._preview_path is not None and path_key(self._preview_path) in removed_keys:
            self._preview_plain = None
            self._preview_marked = None
            self._preview_path = None
            self._preview_info = ""
            self._clear_color_cache()
            self.view.clear(t("已删除该帧，请点击其它行预览"))
            self.pv_info.setText("")

        n_done = len(removed_keys)
        # v3.1.156：删掉的帧也要跟着回项目（否则删了又冒出来）
        try:
            if n_done:
                self._manual_dirty = True
        except Exception:
            pass
        self.status_lb.setText(t("已删除 %d 张（移入%s），剩余 %d 张")
                               % (n_done, TRASH_NAME, len(self.rows)))

        if failed:
            detail = "\n".join("- %s：%s" % (os.path.basename(p), why)
                               for p, why in failed[:10])
            if len(failed) > 10:
                detail += t("\n... 其余 %d 张：%s") % (len(failed) - 10, failed[10][1])
            extra = ""
            if missing:
                extra = t("\n另有 %d 张在删除前已不在磁盘上，已按删除处理。") % len(missing)
            head = ((t("已移入%s %d 张，%d 张失败：") % (TRASH_NAME, n_done, len(failed))
                     if n_done else t("%d 张全部删除失败：") % len(failed)))
            if n_done:
                self._warn(t("部分删除失败"), head + "\n" + detail + extra)
            else:
                self._err(t("删除失败"), head + "\n" + detail + extra)
        elif missing:
            self._warn(t("删除完成"), t("已删除 %d 张；另有 %d 张在删除前已不在磁盘上。")
                        % (n_done, len(missing)))

    # ------------------------------------------------------------------ #
    # 导出 CSV
    # ------------------------------------------------------------------ #
    def export_csv(self):
        if not self.rows:
            self._warn(t("导出 CSV"), t("当前没有可导出的识别结果。"))
            return
        default = os.path.join(
            os.path.dirname(self.input_path()) if os.path.isfile(self.input_path())
            else (self.input_path() or os.path.expanduser("~")),
            t("AstroImageFilter_识别结果.csv"))
        path, _f = QFileDialog.getSaveFileName(self, t("导出识别结果 CSV"), default,
                                               t("CSV 文件 (*.csv)"))
        if not path:
            return
        if not path.lower().endswith(".csv"):
            path += ".csv"
        try:
            with open(path, "w", newline="", encoding="utf-8-sig") as f:
                w = csv.writer(f)
                w.writerow([t("文件"), t("完整路径"), t("判定"), t("星点数"), t("平均FWHM"),
                            t("中位FWHM"), t("亮星FWHM"), t("拉线数"), t("过曝%"), t("卫星"),
                            t("飞机"), t("天光"),
                            t("水位"), t("不均衡"), t("方向性"), t("耗时s"), t("原因")])
                for r in self.rows:
                    trail_on = r.get("trail_on", True)
                    w.writerow([
                        os.path.basename(r.get("path", "")), r.get("path", ""),
                        r.get("verdict", ""), r.get("n_stars", 0),
                        "%.3f" % float(r.get("mean_fwhm", 0.0)),
                        "%.3f" % float(r.get("median_fwhm", 0.0)),
                        _fmt_opt(r.get("fwhm_top"), "%.3f"),
                        r.get("n_elongated", 0),
                        "%.4f" % (float(r.get("sat_ratio", 0.0)) * 100),
                        ((t("是") if r.get("satellite") else t("否")) if trail_on else "-"),
                        ((t("是") if r.get("airplane") else t("否")) if trail_on else "-"),
                        "%.4f" % float(r.get("sky_bg", 0.0)),
                        # v3.1.25：CSV **始终全列**（不受界面「未启用隐藏列」影响）
                        _fmt_opt(r.get("sky_adu"), "%.1f"),
                        _fmt_opt(r.get("sky_grad"), "%.1f"),
                        _fmt_opt(r.get("sky_lin"), "%.4f"),
                        "%.2f" % float(r.get("elapsed") or 0.0),
                        r.get("issues", "")])
            self.status_lb.setText(t("已导出 %d 行到 %s") % (len(self.rows), path))
            self._info(t("导出完成"), t("已导出 %d 行识别结果：\n%s") % (len(self.rows), path))
        except Exception as e:
            _write_error_log(t("导出 CSV 失败"), sys.exc_info())
            self._err(t("导出失败"), t("写入失败：%s: %s") % (type(e).__name__, e))
