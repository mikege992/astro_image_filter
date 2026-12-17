# -*- coding: utf-8 -*-
"""project_lib_qt.detail.scan —— 目录扫描、三级分组与按天区拆分。

包含「扫描」按钮的完整流程（进度条 / 三态判定：不动、只重算位移层、完整重跑）、
「重新分组」按钮、以及按指向（天区）把帧组拆到硬盘子文件夹的入口。
分组口径统一走 `project_model.group_frames`，此处只做界面与提示。

（自 `project_lib_qt/detail.py` 拆分而来；对外接口由包 `__init__` 统一再导出。）
"""
from i18n import t  # i18n
import os
import traceback

from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (QAbstractItemView, QFileDialog, QHeaderView,
                               QTableWidgetItem)
from qfluentwidgets import (BodyLabel, CaptionLabel, InfoBar, InfoBarPosition,
                            MessageBoxBase, SubtitleLabel, TableWidget)

import project_model as pm

from ..widgets import _ScanWorker

# v3.1.49：分组建议表格的配色 —— 覆盖率低于「组内公共覆盖下限」时标暖橙，
# 与缺帧提示同一支色（深色主题下不刺眼，但一眼能看到）。
_COV_WARN = "#e5a14a"

# 表格列（7 列）：漂移 X / Y 分开显示（用户 2026-10-17 明确要求「x y 两轴都显示」），
# v3.1.83 再补一列「径向」—— 判据已改成「中心点直线距离 < 短边×门槛%」，
# 真正拿尺量的是这一列；X / Y 两列留着给人看方向。
_SPLIT_COLS = (t("组"), t("帧数"), t("画幅 / 滤镜"), t("漂移 X"), t("漂移 Y"), t("径向"),
               t("组内重叠率"))


# v3.1.242：主程序（astro_gui）启动时把「移到回收站」实现注入进来 ——
# `project_lib_qt` 不反向 import `astro_gui`（分层），所以留一个可注入的钩子。
# 未注入时（纯库环境）扫描发现重复帧只弹窗提示、不做删除。
_TRASH_FN = None


def set_trash_fn(fn):
    """注入 `(path) -> (ok, why)` 的「移到回收站」实现（astro_gui 启动时调）。"""
    global _TRASH_FN
    _TRASH_FN = fn


class _SplitReportDialog(MessageBoxBase):
    """扫描结果「会分成 N 组」的明细弹窗（v3.1.49）。

    用户口径（2026-10-17）：「这个提示窗口里的分组建议结果，我希望描述的详细一些，
    以表格形式展现出来，按建议门槛值分组的话有多少组，每组多少帧，漂移距离是多少，
    每组内的帧重叠率覆盖率是多少（相当于是最小画幅？）」。

    · 漂移用**视场百分比**（与门槛同一把尺，能直接看出这道门槛把哪几片分开了），
      X / Y 两个方向各一列 + 一列「径向」（v3.1.83 起判据就是径向）；
    · 「组内重叠率」＝组内所有帧**共同覆盖面积 / 单帧面积**，也就是按这个门槛分组后
      这一片最保守还能保住多大画幅（1 = 完全重合，越小说明帧散得越开）。
    """

    def __init__(self, title, summary, clusters, note="", parent=None):
        super().__init__(parent)
        self.viewLayout.setSpacing(8)
        self.viewLayout.addWidget(SubtitleLabel(title, self))
        head = BodyLabel(summary, self)
        head.setWordWrap(True)
        self.viewLayout.addWidget(head)
        self.table = self._make_table(clusters)
        self.viewLayout.addWidget(self.table)
        if note:
            n = CaptionLabel(note, self)
            n.setWordWrap(True)
            self.viewLayout.addWidget(n)
        self.yesButton.setText(t("按此口径重组"))
        self.cancelButton.setText(t("暂不处理"))
        # 宽度**定死**：概述那段是自动换行的长文本，QLabel 的 sizeHint 按「一行」算，
        # 不设上限会把弹窗撑到整屏宽（实测 1887px，1920 屏上几乎铺满）。
        try:
            self.widget.setFixedWidth(800)
        except Exception:
            pass

    # ---- 表格 ---- #
    def _make_table(self, clusters):
        rows = list(clusters or [])
        t = TableWidget(self)
        t.setColumnCount(len(_SPLIT_COLS))
        t.setHorizontalHeaderLabels(list(_SPLIT_COLS))
        t.verticalHeader().setVisible(False)
        t.setBorderVisible(True)
        t.setBorderRadius(8)
        t.setWordWrap(False)
        t.setEditTriggers(QAbstractItemView.NoEditTriggers)
        t.setSelectionBehavior(QAbstractItemView.SelectRows)
        t.setSelectionMode(QAbstractItemView.SingleSelection)
        t.setRowCount(len(rows))
        for i, c in enumerate(rows):
            t.setRowHeight(i, 30)
            self._fill_row(t, i, c)
        hdr = t.horizontalHeader()
        for col, width, mode in ((0, 62, QHeaderView.Fixed),
                                 (1, 64, QHeaderView.Fixed),
                                 (2, 0, QHeaderView.Stretch),
                                 (3, 76, QHeaderView.Fixed),
                                 (4, 76, QHeaderView.Fixed),
                                 (5, 76, QHeaderView.Fixed),
                                 (6, 116, QHeaderView.Fixed)):
            hdr.setSectionResizeMode(col, mode)
            if mode == QHeaderView.Fixed:
                t.setColumnWidth(col, width)
        # 最多露 12 行，再多表内滚动（别把弹窗撑出屏幕）
        n = max(1, min(len(rows), 12))
        t.setFixedHeight(38 + 30 * n + 6)
        return t

    def _fill_row(self, tbl, i, c):
        cnt = int(c.get("count") or 0)
        it = QTableWidgetItem(t("组%d") % (i + 1))
        tbl.setItem(i, 0, it)
        it = QTableWidgetItem(str(cnt))
        it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
        tbl.setItem(i, 1, it)
        tbl.setItem(i, 2, QTableWidgetItem(str(c.get("size_text") or "")))
        for col, ax in ((3, "x"), (4, "y")):
            pct = c.get("drift_%s_pct" % ax)
            span = float(c.get("span_%s" % ax) or 0.0)
            fov = float(c.get("fov_%s" % ax) or 0.0)
            txt = "—" if pct is None else "%.1f%%" % pct
            if fov > 0:
                tip = (t("%s 方向跨度 %.3f°（视场%s %.2f°）")
                       % (ax.upper(), span, t("宽") if ax == "x" else t("高"), fov))
            else:
                tip = t("%s 方向跨度 %.3f°（视场读不到）") % (ax.upper(), span)
            it = QTableWidgetItem(txt)
            it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            it.setToolTip(tip)
            tbl.setItem(i, col, it)
        # ★ v3.1.83：径向漂移 —— 判据就是它（< 门槛% 才算同一片天区）
        rpct = c.get("drift_r_pct")
        span_r = float(c.get("span_r") or 0.0)
        fshort = float(c.get("fov_short") or 0.0)
        rtxt = "—" if rpct is None else "%.1f%%" % rpct
        if fshort > 0:
            rtip = (t("组内中心点最大距离 %.3f°（短边视场 %.2f°）\n"
                    "判据：这个数 < 门槛 %% 才算同一片天区")
                    % (span_r, fshort))
        else:
            rtip = t("组内中心点最大距离 %.3f°（视场读不到）") % span_r
        it = QTableWidgetItem(rtxt)
        it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
        it.setToolTip(rtip)
        tbl.setItem(i, 5, it)
        cov = c.get("cover")
        fx = float(c.get("fov_x") or 0.0)
        fy = float(c.get("fov_y") or 0.0)
        sx = float(c.get("span_x") or 0.0)
        sy = float(c.get("span_y") or 0.0)
        if cov is None:
            txt, tip = "—", t("视场读不到，算不出覆盖率")
        else:
            txt = "%.0f%%" % (cov * 100.0)
            tip = (t("最小可用画幅 ≈ %.0f%% × %.0f%%（相对单帧；= 组内所有帧共同覆盖的面积）")
                   % (max(0.0, (1.0 - sx / fx) * 100.0) if fx > 0 else 0.0,
                      max(0.0, (1.0 - sy / fy) * 100.0) if fy > 0 else 0.0))
        it = QTableWidgetItem(txt)
        it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
        it.setToolTip(tip)
        if cov is not None and cov < pm.SUGGEST_COV_MIN_INSIDE:
            it.setForeground(QBrush(QColor(_COV_WARN)))
            it.setToolTip(tip + t("\n低于 %.0f%%：这一组里可能塞进了两片天区")
                          % (pm.SUGGEST_COV_MIN_INSIDE * 100.0))
        tbl.setItem(i, 6, it)


class _ResplitWorker(QThread):
    """「重新分组」后台线程（v3.1.61）。

    用户 2026-10-18：「如果原帧数量很多，按下重新分组按钮之后，程序会卡住」。
    卡的原因不是聚簇算法慢，而是**把每一帧的 FITS 头又读了一遍**（NGC 1499
    马赛克 7898 帧、J: 盘，冷读 78 秒；坐标已经在手时聚簇只要 0.04 秒），
    而且是同步跑在界面线程上 —— 这段时间界面完全无响应，看起来就是卡死。

    挪到这里之后界面一直能动，`progress` 还能实时报「已处理 N 帧」。
    """

    done = Signal(object)          # (新 sessions 或 None, 门槛百分比, 出错串)
    progress = Signal(int, int)    # (已处理帧数, 总帧数)

    def __init__(self, sessions, pct):
        super().__init__()
        self.sessions = list(sessions or [])
        self.pct = pct

    def run(self):
        def _on_prog(n, total):
            try:
                self.progress.emit(int(n), int(total))
            except Exception:
                pass
        try:
            new = pm.split_sessions_by_pointing(
                self.sessions, tol_pct=self.pct, on_progress=_on_prog)
            err = ""
        except Exception as exc:              # 坏帧 / 盘掉线不该把页面搞崩
            new, err = None, str(exc)
        try:
            self.done.emit((new, self.pct, err))
        except RuntimeError:
            pass                              # 页面已销毁：静默丢弃


class _SuggestWorker(QThread):
    """门槛建议的后台重算（v3.1.73）。

    为什么必须挪到线程里：算一次要逐档过门槛（6109 帧实测 5.8 秒），而它要触发的
    时机偏偏是「用户刚点完扫描、界面正在等反馈」—— 同步跑就是一次 5.8 秒假死，
    用户会以为程序坏了。

    只读 `frames`（帧 dict 列表的浅拷贝），不碰项目、不碰界面；结果由 `done` 送回
    界面线程再写库。
    """

    done = Signal(object)          # 建议 dict 或 None（算不出）

    def __init__(self, frames):
        super().__init__()
        self.frames = list(frames or [])

    def run(self):
        try:
            sug = pm.suggest_pointing_tol_range(self.frames)
        except Exception:              # 坏坐标 / 盘掉线不该把页面搞崩
            sug = None
        try:
            self.done.emit(sug)
        except RuntimeError:
            pass                       # 页面已销毁：静默丢弃


class _ScanMixin:
    """扫描 / 重新分组 / 指向分裂检测与拆分。"""

    def _pick_raw_dir(self):
        d = QFileDialog.getExistingDirectory(self, t("选择素材目录"),
                                            self.raw_dir_edit.text())
        if d:
            self.raw_dir_edit.setText(d)

    def _scan_clicked(self):
        root = self.raw_dir_edit.text().strip()
        if not root or not os.path.isdir(root):
            try:
                InfoBar.warning(t("未选择目录"), t("请先选择素材目录"),
                                duration=2000, position=InfoBarPosition.TOP,
                                parent=self)
            except Exception:
                pass
            return
        # v3.1.65：连点两下会开两个扫描线程，两份结果互相覆盖（还可能把旧项目的
        # 结果灌进新项目）→ 正在扫就直接忽略第二次点击。
        w0 = getattr(self, "_scan_worker", None)
        if w0 is not None and w0.isRunning():
            self._info(t("正在扫描"), t("上一次扫描还没结束，请稍候…"), 2500)
            return
        # v3.0.61：扫描期间显示进度条 + 「已读 N 帧」，扫完在 _on_scan_done 收起
        self._scan_begin()
        # v3.1.65：记下「这次扫描是给哪个项目扫的」—— 扫描期间用户切到别的项目时，
        # 结果必须丢掉，不能往新项目的 `sessions` 里灌（会串项目）。
        self._scan_owner = self.proj
        self._scan_worker = _ScanWorker(root, self._coord_fix())
        self._scan_worker.progress.connect(self._on_scan_progress)
        self._scan_worker.finished.connect(self._on_scan_done)
        self._scan_worker.start()

    def _coord_fix(self):
        """项目的坐标共模偏移修正 → 喂给扫描线程（v3.1.107，路线二）。

        读 `proj["coord_fix"]`：`{"dra":…, "ddec":…}`，单位**角秒**，含义
        「帧头坐标比真实图像中心大多少」。没有这一项 / 两个都是 0 → None（不修正）。

        ⚠️ 这是**权宜之计**：偏移量每片略有出入、换设备会变。精确做法是读
        外部板解真值（Siril 的 `CRVAL`），入口（漂移卡上的解析按钮）留待后续版本，
        真值到位后本修正自动退居兜底。
        """
        try:
            fx = (self.proj or {}).get("coord_fix") or {}
            dra = float(fx.get("dra") or 0.0)
            ddec = float(fx.get("ddec") or 0.0)
        except (TypeError, ValueError, AttributeError):
            return None
        if not dra and not ddec:
            return None
        return {"dra": dra, "ddec": ddec}

    def _merge_frame_coords(self, new_sessions):
        """把新扫出的帧坐标按 path 合并回 `proj["sessions"]`（v3.1.107）。

        只在「素材无增减 → 分组结构不动」那条路上调：分组是老的划分、不能动，
        但**帧头坐标可能已经变了**——项目新设了共模偏移修正，或换了素材目录。
        只覆盖 `ra/dec/fov_x/fov_y/naxis1/naxis2` 这几个数值字段，
        `kind/filter/exposure/date/gain/temp` 一概不碰（那些不随坐标变）。

        返回更新了几帧（调试用）；没有可更新的返回 0。
        """
        cur = (self.proj or {}).get("sessions") or []
        if not cur:
            return 0
        idx = {}
        for s in (new_sessions or []):
            if not isinstance(s, dict):
                continue
            for f in (s.get("frames") or []):
                if isinstance(f, dict) and f.get("path"):
                    idx[str(f["path"])] = f
        if not idx:
            return 0
        n = 0
        for s in cur:
            if not isinstance(s, dict):
                continue
            for f in (s.get("frames") or []):
                if not isinstance(f, dict):
                    continue
                nf = idx.get(str(f.get("path") or ""))
                if nf is None:
                    continue
                for k in ("ra", "dec", "fov_x", "fov_y", "naxis1", "naxis2"):
                    if k in nf:
                        f[k] = nf[k]
                n += 1
        return n

    def _scan_begin(self):
        """扫描开始：进度条 + 帧数提示就位（v3.0.61 / v3.1.79 走 `_scan_ui`）。"""
        try:
            self.scan_bar.setRange(0, 0)           # 循环态（总数未知）
            self.scan_hint.setText(t("扫描中…"))
            self._scan_ui(True)
        except Exception:
            pass

    def _scan_end(self):
        """扫描结束（成功或失败都要收）：隐藏进度条（v3.0.61）。

        v3.1.42：顺手重核一遍「帧还在不在盘上」—— 扫描就是把盘面搬进项目，
        这次读完盘面上的缺口才是最新的（结果对位不上会自动重查）。
        """
        try:
            self._scan_ui(False)
        except Exception:
            pass
        try:
            self._verify_start(force=True)
        except Exception:
            traceback.print_exc()

    def _on_scan_progress(self, n, name):
        """扫描进度回调（v3.0.61）：只更新帧数提示，进度条走循环态。"""
        try:
            self.scan_hint.setText(t("已读 %d 帧") % int(n))
        except Exception:
            pass

    def _on_scan_done(self, sessions):
        """扫描完成 —— 按「素材有没有增减」分三种情况处理（v3.1.3 重写）。

        用户口径（2026-10-09）：
          · 扫描一律**从素材文件夹重新读 FITS 头**（`_ScanWorker` → `pm.scan_frames`），
            不看项目里原来的分组；
          · 拿新扫描的**原始素材清单**（筛掉成品 / 孤立尺寸中间文件之后的帧路径集合）
            与「上次扫描留下的清单」比对，**按完整路径严格比每一帧**（不能只比数量，
            也不能只比文件名）；
          · **没变化** → 分组**一律不动**；只有当门槛框的数值**被改过**时，
            才只重算第三层（位移），变了才变；提示「已重新扫描，无增减，分组不变」；
          · **增加 / 减少** → 按三级规则**完整重跑一遍**，位移门槛取**门槛框里的值**，
            并告诉用户增减了多少帧。
        """
        owner = getattr(self, "_scan_owner", None)
        if owner is not None and owner is not self.proj:
            # 扫描期间换了项目：这份结果属于上一个项目，直接丢掉 —— 灌进来会把
            # 新项目的帧组换成上一个项目的（用户完全不知道发生了什么）。
            try:
                self._scan_ui(False)
            except Exception:
                pass
            self._info(t("扫描结果已丢弃"), t("扫描期间切换了项目，本次结果未写入"), 3000)
            return
        self._scan_end()
        # v3.1.61：素材刚重读过一遍，之前记下的坐标 / 画幅可能已经过期（换过滤镜、
        # 换过素材目录）→ 一把清掉，后面谁要谁再读。
        try:
            pm.clear_pointing_cache()
            pm.clear_size_cache()
        except Exception:
            pass
        if self.proj is None:
            self._fill_sessions(sessions)
            return

        # 上次扫描留下的清单（老项目没有这个字段 → 视为首次扫描）
        old_manifest = self.proj.get("scan_manifest") or []
        new_manifest = pm.scan_manifest(sessions)
        delta, added, removed = pm.manifest_delta(None, sessions, old_manifest)
        total = sum(s.get("count", 0) for s in sessions)
        cur_pct = self._tol_pct()
        tol_moved = pm.tol_changed(self.proj, cur_pct)

        # 「素材有增减」= 清单多了 / 少了帧（含同时有增有减）
        has_change = delta in ("add", "del", "mix")
        is_first = (delta == "first")

        # ★★ v3.1.120：分组被**删空**了，但素材一帧没变 —— 这种情况必须走完整重跑。
        #    「移除分组」把 sessions 删光之后并不动 `scan_manifest`（见 `tree.py`
        #    `_delete_selected()`），于是这里判定「素材无增减」，掉进第 ① 条
        #    「分组不变」→ 用户点扫描得到「无增减，分组不变」，可表里一个组都没有；
        #    而「移除分组」的提示明明写着「需要恢复可重新点『扫描』」（自相矛盾）。
        #    用户 2026-10-26 实测报的就是这个（NGC 5907）。
        #    判据：项目里的分组为空、而素材里确实有帧。
        sessions_empty = (not (self.proj.get("sessions") or [])) and total > 0

        # ① 素材没变化，且门槛也没改 → 分组一动不动，直接收工
        #
        # ★ v3.1.14 唯一例外：项目里记的分组算法版本与当前不一致 —— 说明它存的是
        # 老算法算出来的组（单天区被切成 3 个批次、或滤镜那一层漏算过），这里补算
        # 一次（要读一遍素材头）。补算成功由 `_resplit_by_tol` 自己填表 + 提示；
        # 已按当前算法核对过的项目零开销，照旧走下面那句。
        if not has_change and not is_first and not tol_moved and not sessions_empty:
            self.proj["scan_manifest"] = new_manifest
            # v3.1.107：素材没变 → 分组结构不动，但**帧坐标要更新**（项目可能
            #   新设了共模偏移修正）。不更新的话，用户设了修正、重扫一遍，
            #   漂移图还是拿老坐标画，等于修正没生效（用户完全看不出为什么）。
            self._merge_frame_coords(sessions)
            if pm.needs_regroup(self.proj):
                if self._resplit_by_tol(
                        cur_pct, why=t("扫描：素材无增减，按当前分组算法补算一次")):
                    self._refresh_stat()
                    self._refresh_inherit_hint()
                    self._kick_suggest_if_stale(sessions)
                    return
            self._fill_sessions(self.proj.get("sessions") or [])
            self._info(t("已重新扫描"), t("无增减，分组不变"), 3000)
            self._refresh_stat()
            self._refresh_inherit_hint()
            # v3.1.73：素材没变也要检查一次「建议值是不是老算法算的」—— 否则算法
            # 升级后用户重扫一遍，建议还是老数字（2026-10-22 用户实测报的就是这个）。
            self._kick_suggest_if_stale(sessions)
            return

        # ② 素材没变化，但用户改过门槛 → **只重算第三层（位移）**
        if not has_change and not is_first and tol_moved and not sessions_empty:
            self._fill_sessions(self.proj.get("sessions") or [])
            self.proj["scan_manifest"] = new_manifest
            self._resplit_by_tol(cur_pct, why=t("扫描：素材无增减，门槛值有改动"))
            self._refresh_stat()
            self._refresh_inherit_hint()
            return

        # ③ 素材有增减（或首次扫描）→ 按三级规则完整重跑
        #    · 首次扫描：给个门槛建议并**填入门槛框**
        #    · 有增减：v3.1.35 起**也给**（此前只有首扫给，加了新素材后建议会一直
        #      停在老值上）—— 但**框里是你自己填的值就一个字不动**
        sug = None
        if is_first or self._auto_tol or has_change:
            all_f = [f for s in sessions for f in (s.get("frames") or [])
                     if isinstance(f, dict) and f.get("path")]
            try:
                sug = pm.suggest_pointing_tol_range(all_f)
            except Exception:
                sug = None
            self._store_tol_suggest(sug)      # 算不出 → 保留上次的值不动
        self._auto_tol = False
        keep_box = (not is_first) and (not self._tol_is_program_value(cur_pct))
        if sug is not None and not keep_box:
            try:
                self.tol_edit.setText("%g" % sug["mid"])
            except Exception:
                pass
        use_pct = cur_pct if (sug is None or keep_box) else sug["mid"]

        # ★ v3.1.65：先写回项目再建表 —— `_fill_sessions()` 里会触发漂移图重算，
        # 而它是按 `proj["sessions"]` 取帧的；顺序反了就会拿**旧分组**画图（用户会
        # 看到「表里是新分组、图上还是老框」）。
        # ★★ v3.1.234（用户 2026-12-13「不留成品组」）：**外来堆栈成品不进组表**。
        #    它是「一个整文件的结果」，不是一片天区 —— 留在 sessions 里会被编成
        #    「第 2 片 / 共 3 片」、画进漂移图、还可能被当成堆栈候选（用户截图：
        #    「帧组表把成品单独成组，漂移框里也出现该成品」）。
        #    处理：从 sessions 摘掉，折算量记到 `proj["foreign_stats"]`，只参与
        #    「堆栈累计」统计。组表 / 漂移图 / 分组 / 堆栈候选因此全自动干净，
        #    不必逐处过滤。
        _fgn = [s for s in sessions
                if isinstance(s, dict) and s.get("foreign_stack")]
        if _fgn:
            sessions = [s for s in sessions
                        if not (isinstance(s, dict) and s.get("foreign_stack"))]
            # 帧数：同一份堆栈的 `xxx.fits` / `xxx_16bit.fits` 只算一次（取头里
            # 的 NCOMBINE），别像以前那样按文件数 × 2 翻倍。
            _by_base = {}
            for _s in _fgn:
                for _f in (_s.get("frames") or []):
                    if not isinstance(_f, dict):
                        continue
                    _b = os.path.splitext(os.path.basename(
                        str(_f.get("path") or "")))[0]
                    for _suf in ("_16bit", "_32bit"):
                        if _b.endswith(_suf):
                            _b = _b[:-len(_suf)]
                            break
                    _by_base[_b] = max(_by_base.get(_b, 0),
                                       int(_f.get("stack_n") or 1))
            _exp = {}
            for _s in _fgn:
                for _f in (_s.get("frames") or []):
                    if isinstance(_f, dict):
                        _exp[str(_f.get("exposure") or 0)] = float(
                            _f.get("exposure") or 0)
            _eavg = (sum(_exp.values()) / len(_exp)) if _exp else 0.0
            self.proj["foreign_stats"] = {
                "frames": int(sum(_by_base.values())),
                "seconds": round(sum(_by_base.values()) * _eavg, 1),
                "files": [str(_f.get("path") or "")
                          for _s in _fgn for _f in (_s.get("frames") or [])
                          if isinstance(_f, dict)],
            }
        else:
            self.proj.pop("foreign_stats", None)
        self.proj["sessions"] = sessions
        self._fill_sessions(sessions)
        # v3.1.60：扫描 = 按素材重来 → 之前的手动合并 / 拆分作废（否则下一步
        # 一键执行还会照已经过时的划分出图）。提示文案里会说明这一点。
        self.proj["sessions_manual"] = False
        self.proj["scan_manifest"] = new_manifest
        # ★★ v3.1.179：记下「这轮每个组新增了几帧」—— 用户 2026-12-02：往素材夹
        #    里加了不少料、重扫之后，看不出来是哪几个组多了。帧组表「帧数」列
        #    会显示成 `1015（新增 120）`，保留到下一次扫描。
        #    键用 `pm.session_key`（目录+日期+类型）而不是下标 —— `renumber_sessions`
        #    会按天区位置重排组号，用下标存就会把标记挂到别的组头上。
        try:
            # 首次扫描没有「上次」可比 —— added 是全部帧，标成「新增」等于每组都挂
            # 一个标记，纯噪音。只有真做过一轮扫描、这轮又多出帧时才有意义。
            add_keys = set(added or []) if not is_first else set()
            book = {}
            if add_keys:
                for s in sessions:
                    mine = 0
                    for f in (s.get("frames") or []):
                        p = str(f.get("path") or "") if isinstance(f, dict) else ""
                        if not p:
                            continue
                        try:
                            k = pm._frame_key(p)
                        except Exception:
                            k = os.path.normcase(os.path.abspath(p))
                        if k in add_keys:
                            mine += 1
                    if mine:
                        book[pm.session_key(s)] = mine
            self.proj["scan_added"] = book
        except Exception:
            traceback.print_exc()
        self.proj["pointing_tol_pct"] = use_pct
        self.proj["group_tol_pct"] = use_pct
        # v3.0.57：新建项目首次扫描后按帧组自动定「使用暗平」（一次性）
        if self._auto_calib:
            self._auto_calib = False
            self._apply_auto_flat_dark()
        self._refresh_stat()
        self._refresh_inherit_hint()

        # 提示文案：说清楚是首次 / 增加了多少 / 减少了多少
        if is_first:
            msg = t("识别 %d 个分组、共 %d 帧原始帧") % (len(sessions), total)
            if sug is not None:
                msg += (t("。位移门槛已按素材自动建议为视场 %s")
                        % pm.format_pointing_tol_range(sug))
        else:
            bits = []
            if added:
                bits.append(t("增加 %d 帧") % len(added))
            if removed:
                bits.append(t("减少 %d 帧") % len(removed))
            if sessions_empty:
                # v3.1.120：素材没变、是「分组被删空」触发的重跑 —— 别再说「素材有变化」
                msg = (t("分组已清空 → 已按素材重新分组：现共 %d 帧、%d 个分组，"
                       "门槛取门槛框里的 %g%%") % (total, len(sessions), use_pct))
            else:
                msg = (t("素材%s（现共 %d 帧、%d 个分组）→ 已按"
                       "「尺寸 → 滤镜 → 位移」重新分组，门槛取门槛框里的 %g%%")
                       % ("，".join(bits) or t("有变化"), total, len(sessions), use_pct))
            if sug is not None:
                if keep_box:
                    msg += (t("；按新素材重算的门槛建议为视场 %s，你手填的值未改动")
                            % pm.format_pointing_tol_range(sug))
                else:
                    msg += (t("；门槛建议按新素材重算为视场 %s，已同步到门槛框")
                            % pm.format_pointing_tol_range(sug))
        self._success(t("扫描完成"), msg, 4200 if sug is not None else 3500)

        # v3.1.242：扫描发现了重复副本 → 问要不要移到回收站（用户 2026-12-15：
        #   「只要还有重复帧存在，就每次都提示」）。选「先不处理」= 什么都不做。
        try:
            self._ask_about_dups()
        except Exception:
            traceback.print_exc()

        # v3.0.61 / v3.1.2：扫完检查「按三级规则会分成几组」——有就弹窗问是否重组
        QTimer.singleShot(300, self._check_pointing_split)

    def _ask_about_dups(self):
        """扫描发现重复帧 → 弹窗问是否把多余的副本移到回收站（v3.1.242）。

        用户 2026-12-15 定的口径：
          · 删除去向 = 回收站（可恢复）；
          · 只要盘上还有重复副本，**每次扫描都提示**（不记「忽略」名单）。
        清单来自 `_ScanWorker.dups`（`pm.scan_frames(..., dups=…)` 收集）：
        每项 `{copy, keep, why}` —— `copy` 是被跳过的那份、`keep` 是保留的那份。
        """
        w = getattr(self, "_scan_worker", None)
        dups = [x for x in (getattr(w, "dups", None) or [])
                if isinstance(x, dict)
                and os.path.isfile(str(x.get("copy") or ""))]
        if not dups:
            return
        try:
            total_mb = sum(os.path.getsize(x["copy"])
                           for x in dups) / 1048576.0
        except OSError:
            total_mb = 0.0
        lines = []
        for x in dups[:8]:
            lines.append(t("● %s\n    保留 %s（%s）") % (
                os.path.basename(x["copy"]),
                os.path.basename(str(x.get("keep") or "")),
                x.get("why") or t("重复")))
        if len(dups) > 8:
            lines.append(t("… 还有 %d 个副本") % (len(dups) - 8))
        text = (t("扫描时发现 %d 个重复帧副本（共约 %.1f MB），"
                "它们没有被重复收进分组：\n\n%s\n\n"
                "要把多余的副本移到回收站吗？移入后随时可恢复；"
                "选「先不处理」则留在盘上，下次扫描还会提示。")
                % (len(dups), total_mb, "\n".join(lines)))
        fn = _TRASH_FN
        if fn is None:
            try:
                self._info(t("发现重复帧"),
                           t("%d 个重复副本（约 %.1f MB），当前环境无法移入回收站")
                           % (len(dups), total_mb), 4000)
            except Exception:
                pass
            return
        try:
            box = self._msgbox(t("发现重复帧"), text, yes=t("移到回收站"),
                               cancel=t("先不处理"))
            if not box.exec():
                return
        except Exception:
            traceback.print_exc()
            return
        ok_n, bad = 0, []
        for x in dups:
            try:
                ok, why = fn(x["copy"])
            except Exception as e:
                ok, why = False, str(e)
            if ok:
                ok_n += 1
            else:
                bad.append("%s：%s" % (os.path.basename(x["copy"]), why))
        if bad:
            self._info(t("部分副本未移走"),
                       t("已移入回收站 %d 个，%d 个失败：%s")
                       % (ok_n, len(bad), "；".join(bad[:3])), 5000)
        else:
            self._success(t("已移入回收站"),
                          t("%d 个重复副本已移入回收站（可恢复）") % ok_n, 3500)

    def _resplit_by_tol(self, pct, why=""):
        """同步重算第三层（**扫描结束那两条路用**）→ 返回 True = 变了并已落表。

        v3.1.61 起按钮不再走这里 —— 帧数多的项目重算要几十秒，同步跑会把界面
        顶死，按钮改走 `_resplit_async()`（后台线程 + 进度条）。这里保留同步版
        给「扫描刚结束」用：那时素材头刚读完，走坐标记忆是毫秒级。

        只重算第三层为什么够：尺寸 / 滤镜这两层跟门槛值无关，重算结果必然一样；
        门槛只影响「同一 (尺寸, 滤镜) 桶内怎么按坐标聚簇」。
        """
        sessions = (self.proj or {}).get("sessions") or []
        if not sessions:
            return False
        try:
            new = pm.split_sessions_by_pointing(sessions, tol_pct=pct)
        except Exception:
            return False
        return self._resplit_apply(new, pct, why)

    def _resplit_apply(self, new, pct, why=""):
        """把重算结果落进项目（**必须在主线程**）：门槛记录 → 分组表 → 统计 → 提示。"""
        if self.proj is None or not new:
            return False
        sessions = self.proj.get("sessions") or []
        changed = self._groups_differ(sessions, new)
        # 无论变没变，都把「本次用的门槛」记下来（下次判断「改没改」以它为准）
        self.proj["group_tol_pct"] = pct
        self.proj["pointing_tol_pct"] = pct
        # ★ v3.1.14：也把「算分组用的算法版本」记下来 —— 变了才不重复补算。
        # 结果没变也要写：写了才代表「这一版算法已经核对过，结果一致」。
        self.proj["group_algo"] = pm.GROUP_ALGO
        # v3.1.60：重新分组 = 回到「按坐标算」→ 手动划分标记作废（结果没变也清）
        # v3.1.121：把「改前是不是手动划分」记下来 —— 提示里要告诉用户这一下
        #   把他手动合并/拆分的成果覆盖掉了（以前门槛改了才走得到这儿，现在
        #   点了就算，更得说清楚）。
        _was_manual = bool(self.proj.get("sessions_manual"))
        self.proj["sessions_manual"] = False
        if not changed:
            self._info(t("分组不变"),
                       t("%s：按视场 %g%% 重算，分组结果没有变化"
                       "%s") % (why or t("门槛"), pct,
                               t("；手动划分的标记已清除") if _was_manual else ""),
                       3000)
            return False
        self.proj["sessions"] = new
        self._fill_sessions(new)
        self._refresh_stat()
        self._refresh_inherit_hint()
        self._success(t("已重新分组（尺寸 → 滤镜 → 位移）"),
                      t("%d 个帧组 → %d 组（位移门槛：视场 %g%%）%s")
                      % (len(sessions), len(new), pct,
                         t("；手动合并 / 拆分的结果已作废") if _was_manual else ""),
                      4000)
        return True

    # ------------------------------------------------------------------ #
    # 后台重算（v3.1.61）—— 帧数多的项目不再顶死界面
    # ------------------------------------------------------------------ #
    def _resplit_async(self, pct, why=""):
        """发起后台重算 → 返回 True 表示已发起（False = 没帧 / 上一次还在跑）。"""
        sessions = (self.proj or {}).get("sessions") or []
        if not sessions:
            # ★ v3.1.120：分组被删空后点「重新分组」本来就是死路（没东西可拆），
            #   以前是**静默** return —— 用户点了毫无反应，还以为按钮坏了。
            #   直接指路到「扫描」。
            self._info(t("没有分组可重算"),
                       t("分组已清空，点「扫描」可按素材重新分出来"), 3500)
            return False
        if getattr(self, "_resplit_busy", False):
            self._info(t("正在重算"), t("上一次「重新分组」还没算完，请稍候…"), 2500)
            return False
        self._resplit_busy = True
        self._resplit_why = why
        self._resplit_owner = self.proj        # v3.1.65：结果只准落到发起它的项目
        self._resplit_btn_busy(True)
        self._resplit_ui_begin()
        w = _ResplitWorker(sessions, pct)
        w.progress.connect(self._on_resplit_progress)
        w.done.connect(self._on_resplit_done)
        self._resplit_worker = w          # 持引用，别让 GC 收掉
        w.start()
        return True

    def _resplit_btn_busy(self, on):
        """「重新分组」按钮置灰 + 改字，防止重复点（控件可能还没建好，都兜住）。"""
        btn = getattr(self, "_dir_b_tol", None)
        if btn is None:
            return
        try:
            btn.setEnabled(not on)
            btn.setText(t("重算中…") if on else t("重新分组"))
        except Exception:
            pass

    def _resplit_ui_begin(self):
        """进度条 + 提示就位（复用扫描那一条，位置本来就挨着这个按钮）。"""
        try:
            self.scan_bar.setRange(0, 0)          # 循环态（总数已知前先转圈）
            self.scan_hint.setText(t("正在重算分组…"))
            self._scan_ui(True)
        except Exception:
            pass

    def _on_resplit_progress(self, n, total):
        try:
            if total > 0:
                self.scan_hint.setText(t("正在重算分组… %d / %d 帧") % (n, total))
            else:
                self.scan_hint.setText(t("正在重算分组… 已处理 %d 帧") % n)
        except Exception:
            pass

    def _resplit_ui_end(self):
        """收进度条。**不走 `_scan_end()`** —— 那会顺带再核一遍「帧还在不在盘上」，
        重算分组跟盘面无关，没必要多跑一趟。"""
        try:
            self._scan_ui(False)
        except Exception:
            pass

    def _on_resplit_done(self, pack):
        """子线程算完 → 回主线程落表（信号跨线程默认队列连接，这里必在主线程）。"""
        self._resplit_busy = False
        self._resplit_btn_busy(False)
        self._resplit_ui_end()
        if getattr(self, "_resplit_owner", None) is not self.proj:
            return                            # v3.1.65：算完前换了项目 → 丢弃
        try:
            new, pct, err = pack
        except (TypeError, ValueError):
            return
        if err:
            try:
                InfoBar.warning(t("重算失败"), t("按坐标重新分组时出错：%s") % err,
                                 duration=5000, position=InfoBarPosition.TOP,
                                 parent=self)
            except Exception:
                pass
            return
        if not new:
            return
        self._resplit_apply(new, pct, getattr(self, "_resplit_why", "") or "")

    @staticmethod
    def _groups_differ(a, b):
        """两组 sessions 的**分组结果**是否不同（只比「哪些帧在哪一组」）。"""
        def sig(sess):
            out = []
            for s in (sess or []):
                if not isinstance(s, dict):
                    continue
                fr = s.get("frames") or []
                keys = sorted(pm._frame_key((f or {}).get("path")
                                            if isinstance(f, dict) else f)
                              for f in fr)
                out.append(tuple(k for k in keys if k))
            out.sort()
            return out
        try:
            return sig(a) != sig(b)
        except Exception:
            return True

    def _frame_paths_of(self, proj):
        """取项目里所有帧的路径集合（用于判断「有没有新素材」）。"""
        out = set()
        for s in ((proj or {}).get("sessions") or []):
            if not isinstance(s, dict):
                continue
            for f in (s.get("frames") or []):
                p = (f or {}).get("path") if isinstance(f, dict) else f
                if p:
                    out.add(str(p))
        return out

    # ------------------------------------------------------------------ #
    # 指向分裂检测与拆分（v3.0.61）
    # ------------------------------------------------------------------ #
    def _split_report(self, sessions):
        """★ 跨组一次性检测「扫描结果会分成几组」（v3.1.2 重写）。

        ⚠️ 老版本是 `for s in sessions` **逐帧组各自检测**——只能看出「某个帧组
        里混了两个指向」，而「两个帧组分别用了不同画幅 / 不同滤镜」这种跨组问题
        完全看不见。现在改为：

          · 把所有帧组里的帧**汇总**，调 `pm.detect_pointing_split()` 一次，
            它内部走 `pm.group_frames()` 统一入口（尺寸 → 滤镜 → 位移 + 剔孤立
            尺寸），与表格「重新分组」、一键执行**同一口径**；
          · 返回 (report, 帧组数)，report 为 None 表示「就是 1 组、没问题」。

        视场由每帧头里的 FOCALLEN / XPIXSZ 现算（用户明确：不许写死视场），
        门槛百分比取项目设置（见 `_tol_pct`）。
        """
        tol = self._tol_pct()
        frames = []
        for s in (sessions or []):
            if not isinstance(s, dict):
                continue
            for f in (s.get("frames") or []):
                if isinstance(f, dict) and f.get("path"):
                    frames.append(f)
        if len(frames) < 2:
            return None, len(sessions or [])
        try:
            rep = pm.detect_pointing_split(frames, tol_pct=tol)
        except Exception:
            return None, len(sessions or [])
        if not rep.get("has_split"):
            return None, len(sessions or [])
        return rep, len(sessions or [])

    def _tol_pct(self):
        """当前项目的天区分组门槛（视场百分比）。控件没建好时读 proj。"""
        try:
            return pm.normalize_pointing_tol(self.tol_edit.text())
        except Exception:
            pass
        try:
            return pm.normalize_pointing_tol((self.proj or {}).get("pointing_tol_pct"))
        except Exception:
            return pm.DEFAULT_POINTING_TOL_PCT

    # ------------------------------------------------------------------ #
    # 天区门槛的「建议区间」（v3.1.35）—— 门槛框右边那行常驻小字
    #   算：`pm.suggest_pointing_tol_range()`（只在首扫 / 素材有增减时跑一次）
    #   存：`proj["pointing_tol_suggest"]`（显示路径**绝不现算** —— 千帧项目秒级）
    # ------------------------------------------------------------------ #
    def _store_tol_suggest(self, sug):
        """把建议区间写进项目（v3.1.35）。算不出 / 不合法 → **保留旧值不动**。

        为什么失败时保留：算不出通常只说明「素材太少 / 只有一片天区」，那种项目
        本来就没有分组问题；上一次的观测值仍比空白有用，抹掉反而像是坏了。
        """
        d = pm.normalize_pointing_suggest(sug)
        old = pm.normalize_pointing_suggest(
            (self.proj or {}).get("pointing_tol_suggest"))
        if d:
            self.proj["pointing_tol_suggest"] = d
            # v3.1.73：算出了就记下「按哪一版算法算过」，`pm.suggest_stale()` 靠它
            # 判断要不要重算。
            self.proj["pointing_tol_suggest_algo"] = pm.SUGGEST_ALGO
        elif not old:
            # ★★ v3.1.105：算不出、项目里也**从来没有**建议值 → **不要**记算法版本号。
            #    记了就等于告诉 `pm.suggest_stale()`「这版已经算过」，从此永不再算；
            #    而显示那边是「没建议就整条隐藏」 → 那行黄字永久消失，怎么重扫都不回来
            #    （用户 2026-10-24：「门槛建议的黄色提示文字也不见」）。
            #    不记 → 下次扫描 / 载入项目会再算一次（代价几秒，只落在这种项目上）。
            self.proj["pointing_tol_suggest_algo"] = ""
        else:
            # 算不出但项目里**有旧建议**：保留旧值（比空白有用），并记下版本号，
            # 免得每次扫描都白算一遍。
            self.proj["pointing_tol_suggest_algo"] = pm.SUGGEST_ALGO
        self._refresh_tol_hint()

    def _kick_suggest_if_stale(self, sessions=None):
        """项目里的建议值是老算法算的 → 后台重算一次（v3.1.73）。

        触发点：① 扫描结束（素材有增减 / 没增减两条路都会走到这里）；② 载入项目。
        不过期就一次字符串比较返回，零开销；已经在算就不重复起线程。
        """
        try:
            if self.proj is None or not pm.suggest_stale(self.proj):
                return
            if getattr(self, "_suggest_worker", None) is not None:
                return
            src = sessions if sessions is not None else (self.proj.get("sessions") or [])
            frames = [f for s in src for f in (s.get("frames") or [])
                      if isinstance(f, dict) and f.get("path")]
            if not frames:
                return
            owner = self.proj
            w = _SuggestWorker(frames)
            w.done.connect(lambda sug, _o=owner: self._on_suggest_done(sug, _o))
            w.finished.connect(self._on_suggest_thread_end)
            self._suggest_worker = w
            w.start()
        except Exception:
            traceback.print_exc()

    def _on_suggest_thread_end(self):
        """线程对象撒手 —— 不置空的话下一次判断会以为「还在算」，永远不再重算。"""
        self._suggest_worker = None

    def _on_suggest_done(self, sug, owner=None):
        """后台算出建议 → 写进项目；界面没有未保存改动时顺手落盘（v3.1.73）。

        为什么要求「没有未保存改动」才落盘：用户可能在这几秒里正在调参数，
        自动保存会把人家改到一半的东西一起写进库。有改动就只更新内存里的项目，
        等他自己点保存（`collect_to_project` 会把 `pointing_tol_suggest` 一起带走）。
        """
        if owner is not None and owner is not self.proj:
            return                     # 算的这段时间换了项目 → 丢弃
        if self.proj is None:
            return
        try:
            dirty = bool(self.is_dirty())
        except Exception:
            dirty = True
        try:
            self._store_tol_suggest(sug)
            if not dirty:
                try:
                    self.save_quiet()
                except Exception:
                    traceback.print_exc()
            if sug is not None:
                self._info(t("门槛建议已更新"),
                           t("按新算法重算：视场 %s")
                           % pm.format_pointing_tol_range(sug), 4000)
        except Exception:
            traceback.print_exc()

    def _tol_is_program_value(self, cur_pct):
        """门槛框里的值是不是**程序填的**（＝用户没手改过）。

        判据 = 与上次存下的建议中值相等 → 重扫时跟着素材更新；不等 = 用户手填
        → 一个字不动。⚠️ 别改成「与上次算分组用的值比」：用户手填 14% 并点了
        「重新分组」之后那两个值就相等了，再重扫会被误判成「没改过」而冲掉。
        """
        d = pm.normalize_pointing_suggest(
            (self.proj or {}).get("pointing_tol_suggest"))
        if not d:
            return False
        try:
            return abs(float(cur_pct) - float(d["mid"])) < 0.05
        except (TypeError, ValueError):
            return False

    def _refresh_tol_hint(self):
        """重画门槛框右边那行建议小字（v3.1.35）。

        三种状态：
          · 没有建议（没算过 / 算不出）→ 整条隐藏，不留空壳；
          · 当前值**在**建议区间内 → 灰色「建议 X~Y%」；
          · 当前值**不在**区间内 → 变色 + 补「（当前 N 在区间外）」。
        三种状态都**可点**：点一下把建议值填进门槛框（不自动重新分组）。
        """
        # v3.1.37：门槛数字一变，漂移图上那个「门槛方框」（尺子）跟着变 —— 纯内存
        # 重画，不重读素材、也不重新分组。放在最前：它不依赖那行小字是否存在。
        try:
            self._groupmap_sync_tol()
        except Exception:
            pass
        h = getattr(self, "tol_hint", None)
        if h is None:
            return
        d = pm.normalize_pointing_suggest(
            (self.proj or {}).get("pointing_tol_suggest"))
        if not d:
            # ★ v3.1.105：算不出建议时不再「整条隐藏」—— 以前隐藏了，用户只会觉得
            #   功能丢了（「门槛建议的黄色提示文字也不见」），而且配上一个 bug 之后
            #   重扫也永远不回来。这里给一句灰字说明，**不可点**（点了没东西可填）。
            h.apply(t("没算出建议区间（素材过于分散）"),
                    warn=False, clickable=False,
                    tip=t("这个项目里各片天区有的几乎重合、有的又散得很开，找不到一个"
                        "既能把同一天区归拢、又不会把相邻天区并到一起的门槛，所以不给建议。"
                        "可以先试一个值，对照漂移图上各组的相对位置看。"))
            return
        txt = pm.format_pointing_tol_range(d)
        try:
            cur = self._tol_pct()
        except Exception:
            cur = None
        # 悬停提示：把「为什么选中这一段」讲清楚 —— 片内最松处 vs 片间最密处
        # （v3.1.35）。数字直接取自算建议时顺手算出的重叠率，不重算、不落盘以外
        # 的来源；缺了就少说一句，不影响显示。
        bits = []
        if d.get("clusters"):
            bits.append(t("共分 %d 片") % d["clusters"])
        if d.get("cov_in") is not None:
            bits.append(t("片内最松处重合 %.0f%%") % (d["cov_in"] * 100))
            if d.get("cov_out") is not None:
                bits.append(t("片间最密处重合 %.0f%%") % (d["cov_out"] * 100))
        more = "（%s）" % "，".join(bits) if bits else ""
        tip = (t("建议 %s%s：这一段里任取一值，分组结果相同。\n"
               "「片内最松处」低于 %.0f%% 说明一片里塞了两片天区（成品会看到"
               "两块背景拼在一起）；\n「片间最密处」比它高，说明同一片被拆碎了。\n"
               "点一下把 %g%% 填入门槛框；真分组仍要点「重新分组」。")
               % (txt, more, pm.SUGGEST_COV_MIN_INSIDE * 100, d["mid"]))
        if cur is not None and not (d["lo"] - 1e-9 <= cur <= d["hi"] + 1e-9):
            h.apply(t("建议 %s（当前 %g 在区间外）") % (txt, cur),
                    warn=True, clickable=True, tip=tip)
        else:
            h.apply(t("建议 %s") % txt, warn=False, clickable=True, tip=tip)
        # v3.1.43：目录行装不下这条小字时（≤ 993px）它不在任何布局里 ——
        # 必须压住，否则 show() 后会浮在 (0,0) 盖住别的控件。
        if not getattr(self, "_dir_show_hint", True):
            h.hide()

    def _apply_tol_suggest(self):
        """点建议小字 → 把建议值填进门槛框（**不自动重新分组**，v3.1.35）。

        与页面既有口径一致：改数字不联动分组，真分组仍要点「重新分组」。
        """
        d = pm.normalize_pointing_suggest(
            (self.proj or {}).get("pointing_tol_suggest"))
        if not d:
            return
        try:
            self.tol_edit.setText("%g" % d["mid"])
        except Exception:
            return
        self._info(t("已填入建议门槛"),
                   t("视场 %g%% —— 点「重新分组」才会按它重分") % d["mid"], 3000)

    def _resplit_pointing(self):
        """「重新分组」按钮 —— 按门槛框里的值重算第三层（v3.1.3 重写，v3.1.121 改为一律重算）。

        用户口径（2026-10-09）：
          · v3.1.121 起**一律重算**（哪怕门槛没改）—— 按钮就叫「重新分组」，
            点了却什么都不算，是「时灵时不灵」的根源；结果相同则由
            `_resplit_apply` 提示「分组结果没有变化」。
          · 提示语区分「门槛改过（X% → Y%）」与「门槛未改（Y%）」两种情况。

        不重新读盘（素材增减该走「扫描」这条路）。

        v3.1.61：真算的动作挪到后台线程（`_resplit_async`）。用户 2026-10-18
        「原帧数量很多，按下重新分组之后程序会卡住」—— 老项目每帧都要重读一次
        头，7898 帧 78 秒全卡在界面线程上。现在按钮立刻变「重算中…」并显示进度，
        算完自动落表。
        """
        if self.proj is None:
            return
        sessions = self.proj.get("sessions") or []
        if not sessions:
            self._info(t("还没扫描"), t("请先点「扫描」读取帧组"), 2000)
            return
        cur_pct = self._tol_pct()
        # 把框里的写法规格化（'50' → '50'，'50.0' → '50'），避免光标位置歧义
        try:
            self.tol_edit.setText("%g" % cur_pct)
        except Exception:
            pass
        # ★★ v3.1.121：**点了就重算**，不再因为「门槛没改」直接收工。
        #    用户 2026-10-26 实测（NGC 5907）：扫描分成 2 组 → 按 50% 点「重新分组」
        #    毫无动作（只提示「门槛未改动」）→ 改一下门槛数值再点，才真的合并成 1 组。
        #    按钮名字就叫「重新分组」，点了却什么都不算 —— 这是最难被理解的那种
        #    「正常」，用户只会认为按钮时灵时不灵。
        #    代价：门槛没改时也会真算一遍（后台线程 + 进度条；结果相同则由
        #    `_resplit_apply` 提示「分组结果没有变化」），大项目要等几秒 —— 比
        #    「点了没反应」值。原来那条「算法版本不一致才补算」的分支也一并去掉，
        #    因为重算必然写入 `group_algo`，覆盖面更全。
        if pm.tol_changed(self.proj, cur_pct):
            why = (t("门槛已从视场 %g%% 改为 %g%%，按新门槛重算")
                   % (pm.group_tol_pct_of(self.proj), cur_pct))
        else:
            why = t("门槛未改动（视场 %g%%），按此门槛重算") % cur_pct
        self._resplit_async(cur_pct, why=why)

    def _check_pointing_split(self):
        """扫描结束后检查「按三级规则会分成几组」—— 不止 1 组就弹窗提醒（v3.1.2）。

        ⚠️ 老版本口径与表格 / 一键执行**对不上**：它只按坐标聚簇、且逐帧组各自
        检测，看不到尺寸 / 滤镜造成的分组；文案却写「按天区重组」，而按下去的
        动作走的是三级口径 —— 说的和做的不是一回事。v3.1.2 起统一：
        检测与动作都走 `pm.group_frames()`（三级唯一入口）。

        用户口径：
          · 判据 = 三级规则分组后不止 1 组（尺寸不同 / 滤镜不同 / 位移超门槛，
            任一即可），视场由帧头现算；
          · 扫描完只提醒，重组要用户手动点；
          · 重组只在项目内存里做，硬盘上的原始素材不动。
        """
        if self.proj is None:
            return
        sessions = self.proj.get("sessions") or []
        rep, n_sess = self._split_report(sessions)
        if not rep:
            return

        reason_txt = {
            "size": t("画幅尺寸不同"),
            "filter": t("滤镜不同"),
            "pointing": t("拍摄指向（位移）超出门槛"),
        }.get(rep.get("split_reason") or "", t("素材属性不同"))

        cl = rep.get("clusters") or []
        src = t("帧头") if rep.get("fov_source") == "header" else t("默认")

        # v3.1.49：正文从「一行一句罗列前 8 组」改成**表格**（用户 2026-10-17：
        # 「描述得详细一些，以表格形式展现：有多少组、每组多少帧、漂移距离、
        # 组内重叠率覆盖率」）。概况仍用一句话交代总量 / 原因 / 门槛。
        summary = (t("这次扫描的 %d 个帧组、共 %d 帧，按「尺寸 → 滤镜 → 位移」三级规则"
                   "会分成 %d 组（主要因为%s）。\n"
                   "门槛：组内中心点距离超过短边视场的 %g%%（视场按%s算）就算另一片天区；"
                   "下表「径向」就是拿这把尺量的，「漂移 X / Y」只作方向参考；"
                   "「组内重叠率」即这一片堆出来最保守还能保住的画幅（相对单帧）。")
                   % (n_sess, rep.get("n_total", 0), rep.get("n_clusters", 0),
                      reason_txt, rep.get("tol_pct", 0), src))
        notes = []
        if rep.get("n_dropped"):
            notes.append(t("另有 %d 帧按「孤立尺寸」排除，不参与分组。") % rep["n_dropped"])
        if rep.get("n_no_coord"):
            notes.append(t("另有 %d 帧读不到坐标，进不了分组。") % rep["n_no_coord"])
        notes.append(t("同一组的帧会合成一大组，硬盘上的原始素材不动。"))
        box = _SplitReportDialog(t("扫描结果会分成 %d 组") % rep.get("n_clusters", 0),
                                 summary, cl, note="".join(notes), parent=self)
        # v3.0.63：这里原来有一句把 yesButton 的 clicked 信号整个 disconnect 掉的代码，
        # 它连 qfluentwidgets MessageBox 里 yesButton 默认的 accept() 也一并断掉了 ——
        # 点「按天区重组」按钮不会关闭对话框（exec 不返回，看着像没反应），
        # 点「暂不处理」/× 关闭时 exec 返回 0，于是两条路都不触发重组。
        # 现改为与「删除项目」一致：不做任何信号处理，直接靠 exec() 真假判断。
        # 第三个选项：硬盘上真正建子文件夹——挂在「暂不处理」的菜单上太绕，
        # 改用 InfoBar 在拆分后再给一次「去硬盘分」的入口（见 _split_in_project）。
        if box.exec():
            self._split_in_project()

    def _split_in_project(self):
        """方案①：不动硬盘，只在项目内存里**按天区重组成 N 大组**（v3.0.62）。

        v3.0.61 初版是「在每个帧组内部一分为二」，于是 15 个批次组被切成 29 个小组；
        用户实测后指出「不是只有 2 片（2 大组）吗」——本版改为**跨组重组**：
        把所有帧汇总后一次性按坐标聚簇，同一片天区合成一个大组（见
        `pm.split_sessions_by_pointing`）。硬盘上的原始素材一动不动。
        """
        if self.proj is None:
            return
        sessions = self.proj.get("sessions") or []
        pct = self._tol_pct()
        new = pm.split_sessions_by_pointing(sessions, tol_pct=pct)
        # v3.1.3：重组完把「本次用的门槛」记下来 —— 下次「重新分组」按钮据此判断
        # 用户有没有再改过门槛框。
        self.proj["group_tol_pct"] = pct
        self.proj["pointing_tol_pct"] = pct
        # v3.1.14：连同算法版本一起记（结果没变也要记，表示这版算法已核对过）
        self.proj["group_algo"] = pm.GROUP_ALGO
        # v3.1.60：重新分组 = 回到「按坐标算」→ 手动划分标记作废（结果没变也清）
        self.proj["sessions_manual"] = False
        if not self._groups_differ(sessions, new):
            self._info(t("无需重组"),
                       t("按「尺寸 → 滤镜 → 位移」三级规则，分组结果没有变化"), 2500)
            return
        self.proj["sessions"] = new
        self._fill_sessions(new)
        self._refresh_stat()
        self._refresh_inherit_hint()
        self._success(
            t("已按三级口径重组"),
            t("%d 个帧组 → %d 组（尺寸 → 滤镜 → 位移；硬盘上的原始素材没有动）。\n"
            "一键执行会为每组各出一张成品。")
            % (len(sessions), len(new)), 5000)

    def _split_on_disk(self, session):
        """方案②：在硬盘上把该分组的帧按指向分到 pointing_1 / pointing_2 子文件夹。

        用户口径：移动位置会让已有堆栈记录对不上——「不用管记录对不对得上」，
        所以这里只提醒一次，确认后就移动（`os.replace`，同盘不复制）。
        """
        if self.proj is None or not isinstance(session, dict):
            return
        rep = pm.detect_pointing_split(session.get("frames") or [],
                                       tol_pct=self._tol_pct())
        if not rep.get("has_split"):
            try:
                InfoBar.info(t("无需拆分"), t("这个分组没有检测到多个指向"),
                             duration=2000, position=InfoBarPosition.TOP,
                             parent=self)
            except Exception:
                pass
            return
        cl = rep.get("clusters") or []
        folder = session.get("dir") or ""
        box = self._msgbox(
            t("按坐标拆分到文件夹"),
            t("将在这个分组所在目录下新建 pointing_1 / pointing_2 … 子文件夹，\n"
            "把 %d 片天区各自 %s 帧分进去（移动，不复制）：\n\n%s\n\n"
            "注意：移动后已有的堆栈记录会对不上，需要重新扫描。确定要做吗？")
            % (len(cl), "/".join(str(c.get("count", 0)) for c in cl),
               folder or t("（未知目录）")),
            yes=t("开始移动"), cancel=t("取消"))
        if not box.exec():
            return
        sessions = self.proj.get("sessions") or []
        moved, new, err = pm.split_frames_into_folders(sessions)
        if err:
            try:
                InfoBar.error(t("拆分未完成"), err, duration=4000,
                              position=InfoBarPosition.TOP, parent=self)
            except Exception:
                pass
        self.proj["sessions"] = new
        # v3.1.60：按坐标拆到子文件夹 = 重新按坐标分过了 → 手动划分标记作废
        self.proj["sessions_manual"] = False
        self._fill_sessions(new)
        self._refresh_stat()
        self._refresh_inherit_hint()
        if not err:
            try:
                InfoBar.success(t("已按坐标拆分到文件夹"),
                                t("移动了 %d 帧，分入 pointing_* 子文件夹") % moved,
                                duration=3500, position=InfoBarPosition.TOP,
                                parent=self)
            except Exception:
                pass

    def _apply_auto_flat_dark(self):
        """按帧组自动定「使用暗平」（v3.0.57；只对新建项目的首次扫描生效）。

        规则在数据层 `pm.auto_use_flat_dark()`：帧组里有 dark（暗场）或 flatdark
        （暗平）任一种 → 开；只有亮场 / 平场 / 偏置 → 关。

        同时写控件与 self.proj：这样「不保存就返回」与「立刻保存」两条路结果一致；
        不重设 `_baseline`——扫描本身已经让项目变脏，返回时的保存询问是预期的
        （与 v3.0.30 起扫描后的行为一致）。
        """
        if self.proj is None:
            return
        try:
            on = bool(pm.auto_use_flat_dark(self.proj))
        except Exception:
            return
        sw = self._w.get("use_flat_dark")
        if sw is not None:
            sw.setChecked(on)
        try:
            self.proj.setdefault("calib", {})["use_flat_dark"] = on
        except Exception:
            pass
