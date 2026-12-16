# -*- coding: utf-8 -*-
"""astro_gui.mainwindow_selftest —— 主窗口的命令行自检入口（截图 / 筛选 / 堆栈）。

（v3.1.134 自 `mainwindow.py` 拆出；正文逐行搬运，逻辑未改。）

这三条只在 `python astro_filter_gui_qt.py --selftest ...` 时被调用，
正常使用不涉及。原先长在主窗口类尾部近 160 行，与界面逻辑无关，故独立成 mixin。
"""
from i18n import t  # i18n
import json
import os

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication


class _SelftestMixin:
    """命令行自检：批量出截图、跑一遍筛选、跑一遍堆栈。"""

    # ------------------------------------------------------------------ #
    # 自检（仅命令行 --selftest 触发，正常使用不涉及）
    # ------------------------------------------------------------------ #
    def selftest_shots(self, out_dir):
        """输出截图（每页一张），完成后退出。v3.0.8 起只有深色一套。"""
        os.makedirs(out_dir, exist_ok=True)
        # v3.0.8：只保留深色配色，浅色截图步骤随之取消
        steps = [("dark", self.filter_page, t("01_筛选识别.png")),
                 ("dark", self.stack_page, t("02_对齐堆栈.png"))]
        queue = list(steps)
        done = []

        def shot():
            if not queue:
                self.set_status(t("截图完成：%d 张") % len(done))
                print("SHOTS_DONE", json.dumps(done, ensure_ascii=False))
                QTimer.singleShot(300, QApplication.quit)
                return
            theme, page, name = queue.pop(0)
            if theme != self._theme:
                self.apply_theme(theme)
            if page is not None:
                self.switchTo(page)
            QTimer.singleShot(700, lambda: capture(theme, page, name))

        def capture(theme, page, name):
            try:
                pix = self.grab()
                path = os.path.join(out_dir, name)
                pix.save(path)
                done.append(path)
                print("SHOT", path, pix.width(), pix.height())
            except Exception as e:
                print("SHOT_FAIL", name, e)
            QTimer.singleShot(250, shot)

        QTimer.singleShot(1200, shot)

    def selftest_filter(self, input_dir, limit, out_json, shot_path=""):
        """真实跑一次筛选识别流程，完成/失败后打印结果并退出。"""
        self.switchTo(self.filter_page)
        if input_dir:
            self.filter_page.input_edit.setText(input_dir)
        self.filter_page._test_limit = int(limit or 0)
        self.filter_page.worker_box.setCurrentText(t("自动"))

        def on_done(*_a):
            result = {
                "files": len(self.filter_page.files),
                "rows": len(self.filter_page.rows),
                "ok": sum(1 for r in self.filter_page.rows if r.get("verdict") == "OK"),
                "bad": sum(1 for r in self.filter_page.rows if r.get("verdict") == "BAD"),
                "err": sum(1 for r in self.filter_page.rows if r.get("verdict") == "ERROR"),
                "status": self.filter_page.status_lb.text(),
                "stat": self.filter_page.stat_lb.text(),
                "sample": [{"file": os.path.basename(r.get("path", "")),
                            "verdict": r.get("verdict"),
                            "n_stars": r.get("n_stars"),
                            "fwhm": round(float(r.get("mean_fwhm") or 0.0), 3)}
                           for r in self.filter_page.rows[:8]],
            }
            print("FILTER_DONE", json.dumps(result, ensure_ascii=False))
            if out_json:
                try:
                    with open(out_json, "w", encoding="utf-8") as f:
                        json.dump(result, f, ensure_ascii=False, indent=2)
                except Exception:
                    pass
            if shot_path:      # 自检用：留存实跑完成后的界面截图
                try:
                    os.makedirs(os.path.dirname(shot_path), exist_ok=True)
                    if self.grab().save(shot_path):
                        print("FILTER_SHOT", shot_path)
                except Exception:
                    pass
            QTimer.singleShot(400, QApplication.quit)

        self.filter_page._worker_done_hook = on_done
        try:
            self.filter_page._worker.sig_done.disconnect()
        except Exception:
            pass
        QTimer.singleShot(1500, self.filter_page.start_batch)

        def wait():
            if not self.filter_page.running and self.filter_page.rows:
                on_done()
                return
            QTimer.singleShot(800, wait)

        self.filter_page._stat_timer.start()
        QTimer.singleShot(2500, wait)

    def selftest_stack(self, input_dir, limit, out_dir, out_json, shot_path="",
                       png_only=False):
        """真实跑一次对齐堆栈流程（成品落到 out_dir），完成后打印并退出。

        png_only=True 时只写盘一张 PNG 预览（不写 FITS），用于自检时控制体积。
        """
        if self.stack_page is None:
            print("STACK_DONE", json.dumps({"error": t("stack_page_qt 未加载")},
                                          ensure_ascii=False))
            QApplication.quit()
            return
        sp = self.stack_page
        self.switchTo(sp)
        if input_dir:
            sp.src_box.setCurrentText(t("指定目录"))
            sp.src_dir_edit.setText(input_dir)
        sp._test_frame_limit = int(limit or 0)
        sp.out_custom_sw.setChecked(True)
        sp.out_dir_edit.setText(out_dir)
        sp.save_fits_sw.setChecked(not png_only)
        sp.save_png_sw.setChecked(bool(png_only))
        sp.save_rep_sw.setChecked(False)
        sp.clean_proc_sw.setChecked(True)
        if png_only:
            sp._extra_params = {"save_fits16": False}      # 自检用：不额外写 16 位 FITS
        sp._sync_src_state()
        sp._sync_out_state()
        sp._sync_proc_state()
        os.makedirs(out_dir, exist_ok=True)

        def poll():
            if not sp._running and (sp._results or sp.ptext.text().startswith(t("失败"))):
                ok = [r for r in sp._results if r and r.get("ok")]
                result = {
                    "segments": len(ok),
                    "used": int(ok[0].get("used", 0)) if ok else 0,
                    "dropped": int(ok[0].get("n_dropped", 0)) if ok else 0,
                    "align_strategy": (ok[0].get("align_strategy") if ok else ""),
                    "out_fits": (ok[0].get("out_fits") if ok else ""),
                    "summary": sp.ptext.text(),
                    "log_tail": sp.log_txt.toPlainText().splitlines()[-14:],
                }
                result["out_png"] = (ok[0].get("out_png") if ok else "")
                print("STACK_DONE", json.dumps(result, ensure_ascii=False))
                if out_json:
                    try:
                        with open(out_json, "w", encoding="utf-8") as f:
                            json.dump(result, f, ensure_ascii=False, indent=2)
                    except Exception:
                        pass
                if shot_path:      # 自检用：留存实跑完成后的界面截图
                    try:
                        os.makedirs(os.path.dirname(shot_path), exist_ok=True)
                        if self.grab().save(shot_path):
                            print("STACK_SHOT", shot_path)
                    except Exception:
                        pass
                QTimer.singleShot(500, QApplication.quit)
                return
            QTimer.singleShot(1000, poll)

        QTimer.singleShot(1500, sp.start)
        QTimer.singleShot(3000, poll)
