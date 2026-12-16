# -*- coding: utf-8 -*-
"""project_lib_qt.detail.loadsave —— 项目载入、界面↔数据收集、保存与离开确认。

含 `load_project` / `collect_to_project` / `save` 这条往返链，未保存修改的
基线快照与「离开前确认」三态对话框，以及封面提示的刷新与首次自动扫描。

（自 `project_lib_qt/detail.py` 拆分而来；对外接口由包 `__init__` 统一再导出。）
"""
from i18n import t  # i18n
import copy
import json
import os
import time
import traceback

from qfluentwidgets import PushButton

import project_model as pm

from ..widgets import ask_name


class _LoadSaveMixin:
    """载入 / 收集 / 保存 / 脏标记 / 离开确认 / 封面提示。"""

    # ---------------- 载入 / 收集 / 保存 ---------------- #
    def load_project(self, proj, auto_scan=False):
        """把项目载入详情页。

        Args:
            auto_scan: True 时（新建项目首次进页）自动触发一次帧组扫描。
        """
        self.proj = proj
        # v3.1.166：贴图 / 线框按项目各记一份 —— 换项目时恢复它上次的样子。
        # 按钮的信号只在第一次装配时连（_prod_wired），之后复用同一个页面对象，
        # 不重新读就会把上一个项目的开关带过来。
        try:
            self._groupmap_restore_prod()
        except Exception:
            traceback.print_exc()
        self._auto_calib = bool(auto_scan)   # v3.0.57：新建项目才自动定「使用暗平」
        # v3.1.2：本次扫描要不要跑「位移门槛自适应」（用户第 5 条：只在新建项目
        # 首次扫描 / 有新素材进来时才跑；没有新素材时重新扫描不触发重新分组）
        self._auto_tol = bool(auto_scan)
        self._fill_from_project()
        self._fill_sessions()
        # v3.1.77：帧组卡尾部的项目信息摘要 —— 进页面就先算一遍（旧实现只在
        # 扫描 / 合并 / 拆分之后刷新，光打开项目时永远停在上一个项目的文字上）。
        try:
            self._refresh_inherit_hint()
        except Exception:
            traceback.print_exc()
        self._goto("overview")
        self._refresh_cover_hint()
        # v3.1.27：左栏成品预览——按输出目录里的成品刷新画布与切换卡条。
        # 一张成品都没有时画布显示提示文案（不是错误）；读图失败也不抛出，
        # 免得一个坏成品把整个详情页载入打断。
        try:
            self.refresh_preview()
        except Exception:
            traceback.print_exc()
        # v3.1.38：预览卡多了「原始帧 / 漂移图 / 成品图」三个视图 —— 换项目时把
        # 原始帧那块清场（作废在途读帧请求、清缓存、清文件名说明），否则上一个
        # 项目的帧会残留在画布上。
        try:
            self._raw_reset()
        except Exception:
            traceback.print_exc()
        # v3.1.28：运行进度卡 —— 绑定后台队列信号（主窗口的队列建得比本页晚，
        # 故只能惰性绑）并把消息框清空：本卡**只显示本次运行**的消息（用户
        # 2026-10-15 定案），换项目时不能把上一个项目的日志留在框里。
        try:
            self._ensure_run_bound()
            self._reset_run_view()
        except Exception:
            traceback.print_exc()
        # v3.0.26：记录「刚载入」的界面值快照，作为未保存修改判断的基线
        self._baseline = self._snapshot()
        if auto_scan:
            self.auto_scan_once()
        # v3.1.73：门槛建议值若是老算法算的，进页面就在后台补算一次 —— 用户不必
        # 为了「建议值跟上新算法」特意去点扫描。不触发重分组、不改门槛框里的值。
        try:
            self._kick_suggest_if_stale()
        except Exception:
            traceback.print_exc()
        # v3.1.76：升级前扫进来的「后期处理文件」分组（stack/ 里的中间文件、
        # 成品 png）还留在项目里。这里只提示、不自动重扫 —— 扫描要逐个读 FITS 头，
        # 大目录几十秒，进页面就闷头跑更糟。点一下「重新扫描」即按新口径清掉。
        try:
            _root = (str(proj.get("raw_dir") or "").strip()
                     or pm.first_frame_dir(proj) or "")
            _bad = sum(1 for _p in (proj.get("scan_manifest") or [])
                       if pm.is_ignored_source(_p, _root))
            if _bad:
                self._info(t("有 %d 个后期文件还在分组里") % _bad,
                           t("点「重新扫描」自动清掉：后期目录与图片不再当素材"),
                           6000)
        except Exception:
            traceback.print_exc()

    def auto_scan_once(self):
        """进详情页后自动扫一次帧组目录（v3.0.30）。

        只在「素材目录已填且真实存在」且「当前还没有任何分组」时触发——
        已有分组的项目每次进页都重扫会白等一遍，需要时用户随时可点「扫描」。
        """
        try:
            root = self.raw_dir_edit.text().strip()
        except Exception:
            return
        if not root or not os.path.isdir(root):
            return
        if self.tree.topLevelItemCount() > 0:
            return
        self._scan_clicked()

    # ---------------- 未保存修改与离开确认（v3.0.26） ---------------- #
    def _snapshot(self):
        """把当前界面值 collect 到 proj 副本上并序列化，用于脏比较。

        写副本而非 self.proj，避免判断「有没有改」这件事本身改动数据；
        忽略 modified（collect 每次都会刷新它，会造成永远为脏的假象）。
        """
        if self.proj is None:
            return ""
        try:
            tmp = copy.deepcopy(self.proj)
            if self.collect_to_project(tmp) is None:
                return ""
            tmp.pop("modified", None)
            return json.dumps(tmp, sort_keys=True, ensure_ascii=False, default=str)
        except Exception:
            traceback.print_exc()
            return ""

    def is_dirty(self):
        """当前编辑是否与载入时不一致（有未保存修改）。"""
        if self.proj is None or self._baseline is None:
            return False
        return self._snapshot() != self._baseline

    def confirm_leave(self):
        """离开详情页前的询问（保存 / 不保存 / 取消）。

        Returns:
            bool: True = 可以离开（已保存或用户选择不保存）；False = 用户取消。
        """
        if not self.is_dirty():
            return True
        name = t("未命名项目")
        # v3.1.10：改读项目数据本身 —— v3.0.30 撤掉名称输入框后，`self._w["name"]`
        # 已不存在，这里一直静默取不到、对话框里的名字永远是「未命名项目」。
        try:
            name = (self.proj or {}).get("name") or name
        except Exception:
            pass
        box = self._msgbox(t("未保存的修改"), t("「%s」的配置有改动，是否保存？") % name,
                           yes=t("保存"), cancel=t("不保存"))
        choice = {"v": None}
        # 第三态「取消」（继续留在详情页）：Esc / 点遮罩关闭也算取消
        try:
            b_cancel = PushButton(t("取消"), box)
            box.buttonLayout.addWidget(b_cancel)

            def _on_cancel():
                choice["v"] = "cancel"
                box.reject()
            b_cancel.clicked.connect(_on_cancel)
        except Exception:
            traceback.print_exc()
        # 默认的「取消」按钮语义是 reject，这里改成显式「不保存」
        try:
            box.cancelButton.clicked.disconnect()
        except Exception:
            pass

        def _on_discard():
            choice["v"] = "discard"
            box.reject()
        box.cancelButton.clicked.connect(_on_discard)
        res = box.exec()
        if res and choice["v"] is None:
            choice["v"] = "save"
        if choice["v"] == "save":
            self.save()
            return True
        return choice["v"] == "discard"

    def _rename_project(self):
        """改项目名（v3.1.10）：页头项目名旁边那个铅笔按钮的落点。

        用户诉求（2026-10-11）：「新建项目之后，项目名称好像没有入口修改」——
        v3.0.30 改版把项目名输入框撤了，此后全程序没有改名入口。项目库侧另有
        一个右键「重命名」，两处弹的是同一个输入框（`widgets.ask_name`）。

        改完立刻走 `save()`（与点「保存」同一条路），名字即时落到项目库、页头
        标题同步刷新；**不动磁盘上的任何文件夹**。
        """
        if self.proj is None:
            return
        cur = (self.proj.get("name") or "").strip()
        new = ask_name(self, cur, title=t("修改项目名称"))
        if not new or new == cur:
            return
        self.proj["name"] = new
        try:
            self.head_name.setText(new)
        except Exception:
            traceback.print_exc()
        self.save()

    def _refresh_cover_hint(self):
        """刷新封面按钮的提示（自定义封面 / 自动封面 / 星空占位）。

        v3.0.30：封面在页头收成了一个图标按钮，没有地方写长提示文字，改成把
        来源写进 tooltip——鼠标停在按钮上就知道这张封面是从哪来的。
        """
        try:
            path, origin = pm.auto_cover(self.proj or {})
        except Exception:
            path, origin = "", ""
        # v3.0.49：已落盘的缩略图优先——界面上真正显示的就是这个文件
        try:
            _cf = (self.proj.get("cover_file") or "").strip()
        except Exception:
            _cf = ""
        if _cf and os.path.isfile(_cf):
            path = _cf
            origin = origin or (self.proj.get("cover_origin") or t("默认封面"))
        if path and origin:
            msg = t("封面：%s（%s）\n点击更换") % (origin, os.path.basename(path))
        elif path:
            msg = t("封面：自定义（%s）\n点击更换") % os.path.basename(path)
        else:
            msg = (t("封面：未设置，用星空占位（输出目录有成品时会自动取）"
                   "\n点击选择封面图"))
        try:
            self.b_cover.setToolTip(msg)
        except Exception:
            pass

    def _fill_from_project(self):
        p = pm.normalize_project(self.proj or {})
        self.proj = p
        g = p.get("gear", {}) or {}
        c = p.get("calib", {}) or {}
        o = p.get("output", {}) or {}
        pr = p.get("process", {}) or {}
        w = self._w
        # v3.0.30：项目名 / 拍摄设备名搬到页头，只读显示（改名入口不在本页）；
        # 天体信息与标签界面下线，数据层保留旧值、本页不再读写。
        self.head_name.setText(p.get("name") or t("未命名项目"))
        self.head_gear.setText(g.get("telescope") or "")
        self._cover_path = p.get("cover") or ""
        try:
            self.raw_dir_edit.setText(p.get("raw_dir") or "")   # v3.0.16：原始素材目录回填
        except Exception:
            pass
        try:   # v3.0.65：天区门槛回填（没存过 → 显示默认 50）
            self.tol_edit.setText("%g" % pm.normalize_pointing_tol(
                p.get("pointing_tol_pct")))
        except Exception:
            pass
        # v3.1.35：门槛「建议区间」小字（存在项目里、不现算）——框里的值可能没
        # 变（setText 不触发 textChanged），所以这里显式重画一次。
        self._refresh_tol_hint()
        # v3.1.37：天区门槛漂移图 —— 有缓存立刻画；没有就后台读帧头，读完自己出现
        # （不阻塞进页面）。读到的坐标回填也走这里，故必须放在 proj 已就位之后。
        # v3.1.44：调用点已收敛到 `_fill_sessions()` 末尾（分组一变就重算），
        # 本页载入走 `_fill_from_project()` → `_fill_sessions()`，那里会画。
        # v3.1.42：顺手核对登记的帧还在不在盘上（只列目录，<0.1s，不阻塞进页面）
        try:
            self._verify_start()
        except Exception:
            traceback.print_exc()
        st = pm.project_stats(p)
        # v3.0.27：统计挪到页头（概览卡省一行）——单行省略，全文进 tooltip
        self._set_elided(w["stat"],
                         t("亮帧 %d · 积分 %.2fh · %s · 创建 %s · 修改 %s")
                         % (st.get("light_frames", 0), st.get("light_hours", 0.0),
                            "/".join(st.get("filters", [])) or "—",
                            p.get("created") or "—", p.get("modified") or "—"),
                         560)
        # 器材：只回填「会被堆栈引擎读到」的 4 项（暗场匹配三判据 + 滤镜分组）。
        # 相机类型 / 型号 / 传感器 / 像元 / 偏置 / 口径 / 焦距 / 焦比 / 赤道仪 /
        # 导星界面已下线，数据层字段保留，改别的字段时不会覆盖它们。
        w["gain"].setValue(int(g.get("gain") or 0))
        w["sensor_temp"].setValue(float(g.get("sensor_temp") or 0))
        w["binning"].setCurrentText(str(g.get("binning") or 1))
        w["filters"].setText(", ".join(g.get("filters") or []))
        w["calib_mode"].setCurrentText({"library": t("主校准库"), "session": t("同批帧"),
                                        "off": t("不校准")}.get(c.get("mode"), t("主校准库")))
        w["dark_lib"].setText(c.get("dark_lib") or "")
        w["flat_lib"].setText(c.get("flat_lib") or "")
        w["bias_lib"].setText(c.get("bias_lib") or "")
        w["use_flat_dark"].setChecked(bool(c.get("use_flat_dark")))
        w["match_temp_tol"].setValue(float(c.get("match_temp_tol") or 0))
        w["match_gain_tol"].setValue(int(c.get("match_gain_tol") or 0))
        w["match_exp_tol"].setValue(float(c.get("match_exp_tol") or 0))
        w["out_dir"].setText(o.get("dir") or "")
        # v3.1.52：save_fits / save_png / save_report / keep_process 四个开关已下线
        # （用户 2026-10-17 定案，输出卡只留两条路径）→ 界面上没有对应控件，
        # 回填跳过；写回时恒 True，见下面输出段。
        w["process_dir"].setText(o.get("process_dir") or "")
        w["screen"].setCurrentText(pm.SCREEN_LEVELS.get(pr.get("screen"),
                                                       pm.SCREEN_LEVELS["balanced"]))
        w["align"].setCurrentText(pm.ALIGN_VALUES.get(pr.get("align"),
                                                     pm.ALIGN_VALUES["similarity"]))
        w["align_strategy"].setCurrentText(
            pm.ALIGN_STRGY_VALUES.get(pr.get("align_strategy"),
                                      pm.ALIGN_STRGY_VALUES["chain"]))
        w["stack"].setCurrentText(pm.STACK_VALUES.get(pr.get("stack"),
                                                      pm.STACK_VALUES["kappa"]))
        w["ref"].setCurrentText(pm.REF_VALUES.get(pr.get("ref"),
                                                  pm.REF_VALUES["best"]))
        w["ref_frame"].setText(pr.get("ref_frame") or "")
        w["kappa"].setText(pm.norm_kappa(pr.get("kappa")))          # v3.0.23
        w["kappa_iters"].setText(pm.norm_kappa(pr.get("kappa_iters")))
        # v3.1.87：分段策略 / 交集门限已下线，本页不再有这两个控件（见 pm.SEG_TEXTS）
        cv = pr.get("canvas")
        w["canvas"].setCurrentText(cv if cv in pm.CANVAS_VALUES.values()
                                   else pm.CANVAS_VALUES["min"])
        w["min_cover"].setText(str(pr.get("min_cover") or ""))
        # v3.1.210：自动跳过离群帧的门槛（老项目缺键 → 默认 20）
        w["auto_drop_pct"].setText(str(pr.get("auto_drop_pct") or "20"))
        # v3.1.11：并行档位 / GPU 已改为全局设置（不再存项目里）——本页不再回填。
        w["kappa_low"].setText(str(pr.get("kappa_low") or ""))
        w["kappa_high"].setText(str(pr.get("kappa_high") or ""))
        w["robust_sigma"].setChecked(bool(pr.get("robust_sigma")))
        # v3.1.26：天光档位回填（缺键 / 非法 → 由老 sky_norm 反推，与 pm.normalize 同口径）
        _lvl = pr.get("sky_norm_level")
        if _lvl not in pm.SKY_NORM_LEVELS:
            _lvl = "off" if pr.get("sky_norm") is False else "auto"
        w["sky_norm_level"].setCurrentText(pm.SKY_NORM_LEVELS[_lvl])
        w["sky_norm_mode"].setCurrentText(
            pm.SKY_MODE_VALUES.get(pr.get("sky_norm_mode"), pm.SKY_MODE_VALUES["add"]))
        try:
            _ord = 1 if int(pr.get("sky_flat_order") or 1) < 2 else 2
        except (TypeError, ValueError):
            _ord = 1
        w["sky_flat_order"].setCurrentText(pm.SKY_ORDER_VALUES[_ord])
        try:
            self._sync_sky_rows()          # 档位回填后同步两个细节行的显隐
        except Exception:
            pass

    def collect_to_project(self, target=None):
        """把界面控件的值写回 project dict（不落盘）。

        Args:
            target: 可选的目标 dict；不给则写入 self.proj。v3.0.26 起支持写副本，
                供 _snapshot 做「有没有改过」的比较（不污染主数据）。
        """
        if self.proj is None:
            return None
        w = self._w
        p = self.proj if target is None else target
        p["raw_dir"] = self.raw_dir_edit.text().strip()   # v3.0.16：原始素材目录
        # v3.0.65：天区分组门槛（视场百分比，默认 50）——每项目各自记
        try:
            p["pointing_tol_pct"] = pm.normalize_pointing_tol(self.tol_edit.text())
        except Exception:
            pass
        # v3.0.30：name / target.* / tags / status 在本页已无编辑入口——一律保留
        # 原值不覆盖（改别的字段时不会把这些记录冲掉）；封面仍由本页页头按钮管理。
        p["cover"] = self._cover_path
        g = p.setdefault("gear", {})
        # 器材只写回会被引擎读到的 4 项；其余 11 项界面下线，保持原值。
        g["gain"] = int(w["gain"].value())
        g["sensor_temp"] = float(w["sensor_temp"].value())
        try:
            g["binning"] = int(w["binning"].currentText())
        except ValueError:
            g["binning"] = 1
        g["filters"] = [x.strip() for x in w["filters"].text().split(",") if x.strip()]
        c = p.setdefault("calib", {})
        c["mode"] = {t("主校准库"): "library", t("同批帧"): "session",
                     t("不校准"): "off"}.get(w["calib_mode"].currentText(), "library")
        c["dark_lib"] = w["dark_lib"].text().strip()
        c["flat_lib"] = w["flat_lib"].text().strip()
        c["bias_lib"] = w["bias_lib"].text().strip()
        c["use_flat_dark"] = bool(w["use_flat_dark"].isChecked())
        c["match_temp_tol"] = float(w["match_temp_tol"].value())
        c["match_gain_tol"] = int(w["match_gain_tol"].value())
        c["match_exp_tol"] = float(w["match_exp_tol"].value())
        o = p.setdefault("output", {})
        o["dir"] = w["out_dir"].text().strip()
        # v3.1.52：四个开关下线、行为固定为「全开」（用户 2026-10-17）。写死 True
        # 而不是沿用旧值 —— 界面上已经没有入口，留 False 用户就再也改不回来。
        # ⚠️ keep_process=True 的含义是**保留**过程文件（引擎侧 clean_process=not …），
        # 所以对齐中间文件不再被自动清理。
        o["save_fits"] = True
        o["save_png"] = True
        o["save_report"] = True
        o["keep_process"] = True
        o["process_dir"] = w["process_dir"].text().strip()
        pr = p.setdefault("process", {})
        pr["screen"] = {v: k for k, v in pm.SCREEN_LEVELS.items()}.get(
            w["screen"].currentText(), "balanced")
        pr["align"] = {v: k for k, v in pm.ALIGN_VALUES.items()}.get(
            w["align"].currentText(), "similarity")
        pr["align_strategy"] = {v: k for k, v in pm.ALIGN_STRGY_VALUES.items()}.get(
            w["align_strategy"].currentText(), "chain")
        pr["stack"] = {v: k for k, v in pm.STACK_VALUES.items()}.get(
            w["stack"].currentText(), "kappa")
        pr["ref"] = {v: k for k, v in pm.REF_VALUES.items()}.get(
            w["ref"].currentText(), "best")
        pr["ref_frame"] = w["ref_frame"].text().strip()
        pr["kappa"] = pm.norm_kappa(w["kappa"].text())              # v3.0.23
        pr["kappa_iters"] = pm.norm_kappa(w["kappa_iters"].text())
        # v3.1.87：`seg` / `seg_min_frac` 不再由本页写回 —— 两个控件已下线；
        # `pm.normalize_project()` 会把历史值统一归一到「不分段」。
        cv = w["canvas"].currentText()
        pr["canvas"] = cv if cv in pm.CANVAS_VALUES.values() else pm.CANVAS_VALUES["min"]
        pr["min_cover"] = w["min_cover"].text().strip()
        # v3.1.210：门槛写回（归一化在 `pm.normalize_project()` 里统一收口）
        pr["auto_drop_pct"] = w["auto_drop_pct"].text().strip()
        # v3.1.11：并行档位 / GPU 已改为全局设置（不再存项目里）——本页不再写回。
        pr["kappa_low"] = w["kappa_low"].text().strip()
        pr["kappa_high"] = w["kappa_high"].text().strip()
        pr["robust_sigma"] = bool(w["robust_sigma"].isChecked())
        # v3.1.26：天光档位 + 两个细节。`sky_norm` 仍写回（旧版本 / 其它读取方还在读它），
        # 由档位派生 —— 只要档位带「组」（含全自动的回退档）就是 True，否则 False。
        _lvmap = {v: k for k, v in pm.SKY_NORM_LEVELS.items()}
        pr["sky_norm_level"] = _lvmap.get(w["sky_norm_level"].currentText(), "auto")
        _mdmap = {v: k for k, v in pm.SKY_MODE_VALUES.items()}
        pr["sky_norm_mode"] = _mdmap.get(w["sky_norm_mode"].currentText(), "add")
        _odmap = {v: k for k, v in pm.SKY_ORDER_VALUES.items()}
        try:
            pr["sky_flat_order"] = int(_odmap.get(w["sky_flat_order"].currentText(), 1))
        except (TypeError, ValueError):
            pr["sky_flat_order"] = 1
        pr["sky_norm"] = pr["sky_norm_level"] in ("group", "both", "auto")
        p["sessions"] = self._table_to_sessions()
        p["modified"] = time.strftime("%Y-%m-%d %H:%M")
        pm.project_stats(p)
        return p

    def save_quiet(self):
        """**不弹任何框**地把当前配置写进项目库 → True/False（v3.1.60）。

        用途：详情页漂移图上手动「合并 / 拆分」帧组之后立刻落盘。这类操作本身
        已有 InfoBar 反馈，再弹一句「已保存」/ 一个「保存失败」模态框只会变吵；
        失败时由调用方在自己的提示里带一句「没写进库」，用户照样知道。

        `collect_to_project()` 照用不误 —— 它会把界面上的值一起收进项目，
        保证「库里存的 = 界面上看到的」（帧组表刚被重建过，回读出来的正是
        手动划分后的那几组）。

        ⚠️ 与 `save()` 的差别只有：失败不弹框、不发 `onSaved`（不触发库页
        重建封面 / 弹「已保存」）。返回库页时会照常刷新列表，摘要不会失真。
        """
        try:
            p = self.collect_to_project()
            if p is None:
                return False
            # ★ v3.1.161：`lib` 为空时以前写的是 `save_library([p])` —— 那是
            #   「整库只剩这一个项目」，2026-11-07 就是这样把 34 个项目的库
            #   写成了 1 个。现在改成按 id 覆盖 / 追加，其它项目一个不动。
            ok = (self.lib._save() if self.lib is not None
                  else pm.upsert_library_project(p))
            if ok:
                self._baseline = self._snapshot()
            return bool(ok)
        except Exception:
            traceback.print_exc()
            return False

    def save(self):
        try:
            p = self.collect_to_project()
            if p is None:
                return
            # ★ v3.1.161：`lib` 为空时以前写的是 `save_library([p])` —— 那是
            #   「整库只剩这一个项目」，2026-11-07 就是这样把 34 个项目的库
            #   写成了 1 个。现在改成按 id 覆盖 / 追加，其它项目一个不动。
            ok = (self.lib._save() if self.lib is not None
                  else pm.upsert_library_project(p))
            if ok:
                self._baseline = self._snapshot()   # v3.0.26：保存后不再是「有改动」
                self.onSaved.emit(p)
            else:
                self._msgbox(t("保存失败"), t("项目库写入失败，请检查配置目录权限。"),
                             hide_cancel=True).exec()
        except Exception:
            traceback.print_exc()
