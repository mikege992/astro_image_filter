# -*- coding: utf-8 -*-
"""settings_cards.skymap_solve —— 「星图」分页：贴图定位方式与在线解析服务（v3.1.192）。

星图贴图原先只认帧头坐标，而 Seestar 这类设备写的是「计划目标」不是画面真实中心
（实测 M 31 偏 0.4°、NGC 6960 偏 2° 以上）。这张卡给一个更准的路子：

  把项目的封面 / 成品 PNG / 参考帧送到 astrometry.net 解一次星点，拿回真实中心与
  像素尺度，存进项目里。星图页优先用它，没解过的照旧走帧头坐标兜底。

上传会把图发到外网（公开性设为 n），所以默认不填 key、不解析 —— 用户自己决定要不要用。

取值走数据层：`pm.skymap_solve.api_key() / set_api_key()`、`api_url() / set_api_url()`；
本卡不自己解析配置。
"""
from i18n import t  # i18n
import traceback

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout

from qfluentwidgets import CardWidget, StrongBodyLabel, BodyLabel, CaptionLabel, LineEdit

import project_model as pm
from qt_ui_kit import PBtn, Lbl
import ui_metrics as M

from ._common import _ERR, _HINT
from .screen import ScreenPresetCard


class _SolveWorker(QThread):
    """逐个把没解析过的项目送去解；一个项目一张图。"""

    one = Signal(str, bool, str)      # 项目名, 是否成功, 状态说明
    prog = Signal(int, int)           # 已完成, 总数

    def __init__(self, jobs, key, url, parent=None):
        super().__init__(parent)
        self.jobs = jobs              # [(id, name, proj_dict), ...]
        self.key = key
        self.url = url
        self._stop = False

    def stop(self):
        self._stop = True

    def run(self):
        total = len(self.jobs)
        for i, (pid, name, proj) in enumerate(self.jobs):
            if self._stop:
                break
            self.prog.emit(i, total)
            try:
                res, err = pm.skymap_solve.solve_project(
                    proj, key=self.key, url=self.url,
                    should_stop=lambda: self._stop)
            except Exception:
                traceback.print_exc()
                res, err = None, t("解析时出错了")
            if res:
                wrote = pm.skymap_solve.store_to_library(pid, res)
                if wrote:
                    self.one.emit(name, True,
                                  t("中心 %.3f° / %.3f°，%.2f°×%.2f°")
                                  % (res["ra"], res["dec"], res["fw"], res["fh"]))
                else:
                    self.one.emit(name, False, t("算出来了，但写回项目库失败"))
            else:
                self.one.emit(name, False, err or t("解析失败"))
            self.prog.emit(i + 1, total)
        self.prog.emit(total, total)


class SkymapSolveCard(CardWidget):
    """「星图」分类的下半张卡：解析服务地址 + API key + 批量解析。"""

    solvedChanged = Signal()      # 解析写回项目库后发一次，主窗口让星图页重新取数

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMaximumWidth(ScreenPresetCard.CARD_MAX_W)
        self._w_label = 132
        self._worker = None
        self._ok_n = 0
        self._fail_n = 0
        self._stale_n = 0         # 解过但来源图已换的项目数（摘要里标红用）
        self._fails = []          # 失败项目名（最多留 3 条，够看出病根）

        v = QVBoxLayout(self)
        v.setContentsMargins(*M.PAD_CARD)
        v.setSpacing(M.ROW_GAP)
        v.addWidget(Lbl(StrongBodyLabel, t("定位方式"), self))

        note = Lbl(CaptionLabel,
                   t("默认按每个项目帧头记的坐标摆贴图。设备写的是「计划目标」而不是"
                   "画面真实中心时会有偏差；填上解析服务的 API key 后，可以逐个项目"
                   "做一次星点解析，位置和大小都按真实天区算。"), self)
        note.setWordWrap(True)
        note.setStyleSheet("color:%s;" % _HINT)
        v.addWidget(note)

        v.addSpacing(M.GAP_XS)

        # ① 解析服务地址
        row1 = QHBoxLayout()
        row1.setContentsMargins(0, 0, 0, 0)
        row1.setSpacing(M.GAP_SM)
        lb1 = Lbl(BodyLabel, t("解析服务"), self)
        lb1.setFixedWidth(self._w_label)
        row1.addWidget(lb1)
        self.url_edit = LineEdit(self)
        self.url_edit.setFixedWidth(300)
        self.url_edit.setFixedHeight(M.CTRL_H)
        self.url_edit.setPlaceholderText(pm.skymap_solve.DEFAULT_URL)
        row1.addWidget(self.url_edit)
        row1.addStretch(1)
        v.addLayout(row1)

        hint1 = Lbl(CaptionLabel,
                    t("留空就用 astrometry.net 官方；自己搭的 nova 实例也可以填在这里"), self)
        hint1.setStyleSheet("color:%s;" % _HINT)
        hint1.setContentsMargins(self._w_label + M.GAP_SM, 0, 0, 0)
        v.addWidget(hint1)

        # ② API key
        row2 = QHBoxLayout()
        row2.setContentsMargins(0, 0, 0, 0)
        row2.setSpacing(M.GAP_SM)
        lb2 = Lbl(BodyLabel, "API key", self)
        lb2.setFixedWidth(self._w_label)
        row2.addWidget(lb2)
        self.key_edit = LineEdit(self)
        self.key_edit.setFixedWidth(300)
        self.key_edit.setFixedHeight(M.CTRL_H)
        self.key_edit.setPlaceholderText("")
        self.key_edit.textChanged.connect(self._refresh_hint)
        row2.addWidget(self.key_edit)
        row2.addStretch(1)
        v.addLayout(row2)

        # 一行提示，按有没有 key 换内容：没填时告诉他去哪申请，填了才说明上传的事。
        # 两段各写一条会堆成三行说明，这句换文比加行干净。
        self.lb_hint = Lbl(CaptionLabel, "", self)
        self.lb_hint.setWordWrap(True)
        self.lb_hint.setStyleSheet("color:%s;" % _HINT)
        self.lb_hint.setContentsMargins(self._w_label + M.GAP_SM, 0, 0, 0)
        v.addWidget(self.lb_hint)

        v.addSpacing(M.GAP_SM)

        # ③ 进度 + 按钮
        self.lb_prog = Lbl(CaptionLabel, "", self)
        self.lb_prog.setStyleSheet("color:%s;" % _HINT)
        v.addWidget(self.lb_prog)

        self.lb_state = Lbl(CaptionLabel, "", self)
        self.lb_state.setWordWrap(True)
        self.lb_state.setStyleSheet("color:%s;" % _HINT)
        v.addWidget(self.lb_state)

        bar = QHBoxLayout()
        bar.setContentsMargins(0, 0, 0, 0)
        bar.setSpacing(M.GAP_SM)
        self.b_stop = PBtn(t("停止"), parent=self)
        self.b_stop.setFixedHeight(M.CTRL_H)
        self.b_stop.clicked.connect(self._stop)
        self.b_stop.hide()
        self.b_solve = PBtn(t("开始解析"), parent=self)
        self.b_solve.setFixedHeight(M.CTRL_H)
        self.b_solve.clicked.connect(self._start)
        self.b_save = PBtn(t("保存"), primary=True, parent=self)
        self.b_save.setFixedHeight(M.CTRL_H)
        self.b_save.clicked.connect(self._save)
        bar.addWidget(self.b_stop)
        bar.addStretch(1)
        bar.addWidget(self.b_solve)
        bar.addWidget(self.b_save)
        v.addLayout(bar)

        self.reload()

    # ------------------------------------------------------------------ 状态
    def reload(self):
        self.url_edit.setText(pm.skymap_solve.api_url())
        self.key_edit.setText(pm.skymap_solve.api_key())
        self._refresh_hint()
        self._say(self._summary(), ok=not self._stale_n)

    def _refresh_hint(self):
        """没填 key 时告诉他去哪申请；填了才讲上传那档事。"""
        if self.key_edit.text().strip():
            self.lb_hint.setText(t("解析时会把选中的那张图上传到该网站（设为不公开）；"
                                 "图只用来算位置，不会替你保存成作品"))
        else:
            self.lb_hint.setText(t("还没有 API Key：到 nova.astrometry.net 注册（免费），"
                                 "登录后进 My Profile 页复制"))

    def _summary(self):
        try:
            lib = pm.load_library()
        except Exception:
            return ""
        total = len(lib)
        done = 0
        stale = []            # 解过、但当初那张图换了（换了自定义封面最常见）
        for p in lib:
            try:
                if pm.skymap_solve.solved(p) is not None:
                    done += 1
                elif pm.skymap_solve.outdated(p):
                    stale.append(str((p.get("target") or {}).get("name")
                                     or p.get("name") or t("未命名")))
            except Exception:
                pass
        self._stale_n = len(stale)
        if not total:
            return t("项目库还是空的")
        names = ""
        if stale:
            names = "、".join(stale[:3]) + (t("等") if len(stale) > 3 else "")
        if not done:
            if stale:
                return (t("共 %d 个项目，其中 %d 个的来源图已换、需重新解析（%s）")
                        % (total, len(stale), names))
            return t("共 %d 个项目，都还没做星点解析") % total
        if stale:
            return (t("共 %d 个项目，其中 %d 个已解析；%d 个的来源图已换，需重新解析（%s）")
                    % (total, done, len(stale), names))
        return t("共 %d 个项目，其中 %d 个已解析（其余走帧头坐标兜底）") % (total, done)

    def _say(self, text, ok=False):
        self.lb_state.setStyleSheet("color:%s;background:transparent;"
                                    % (_HINT if ok else _ERR))
        self.lb_state.setText(text)

    def _busy(self):
        return self._worker is not None and self._worker.isRunning()

    # ------------------------------------------------------------------ 保存
    def _save(self):
        url = self.url_edit.text().strip()
        key = self.key_edit.text().strip()
        ok_url = pm.skymap_solve.set_api_url(url)
        ok_key = pm.skymap_solve.set_api_key(key)
        if not (ok_url and ok_key):
            self._say(t("写入配置失败——配置目录不可写？"))
            return
        self.url_edit.setText(pm.skymap_solve.api_url())
        self._say(t("已保存") + (t("；现在可以点「开始解析」") if key else t("；还没填 API key")),
                  ok=True)

    # ------------------------------------------------------------------ 解析
    def _start(self):
        if self._busy():
            return
        key = self.key_edit.text().strip()
        if not key:
            self._say(t("还没有 API Key，填上才能解析"))
            return
        url = self.url_edit.text().strip()
        # 点按钮即视为确认这一份配置，先落盘，免得解析完发现没保存
        pm.skymap_solve.set_api_url(url)
        pm.skymap_solve.set_api_key(key)
        url = pm.skymap_solve.api_url()
        try:
            lib = pm.load_library()
        except Exception:
            traceback.print_exc()
            self._say(t("读项目库失败"))
            return
        jobs = []
        for p in lib:
            try:
                if pm.skymap_solve.solved(p) is not None:
                    continue
            except Exception:
                pass
            path, _kind = pm.skymap_solve.pick_image(p)
            if not path:
                continue
            jobs.append((str(p.get("id") or ""),
                         str((p.get("target") or {}).get("name") or p.get("name") or ""),
                         p))
        if not jobs:
            self._say(t("没有需要解析的项目（都已经解过，或还没有封面 / 成品 / 参考帧）"),
                      ok=True)
            return
        self._ok_n = 0
        self._fail_n = 0
        self._fails = []
        w = _SolveWorker(jobs, key, url, self)
        w.prog.connect(self._on_prog)
        w.one.connect(self._on_one)
        w.finished.connect(self._on_finished)
        self._worker = w
        self.b_solve.setEnabled(False)
        self.b_stop.show()
        self._say(t("开始解析：共 %d 个项目，一个接一个上传，可能要几分钟到几十分钟")
                  % len(jobs))
        w.start()

    def _stop(self):
        if self._worker is not None:
            self._worker.stop()
            self._say(t("正在收尾，等这一张解析完就停"))

    def _on_prog(self, done, total):
        if total:
            self.lb_prog.setText(t("进度 %d / %d") % (min(done, total), total))
        else:
            self.lb_prog.setText("")

    def _on_one(self, name, ok, detail):
        if ok:
            self._ok_n += 1
        else:
            self._fail_n += 1
            if len(self._fails) < 3:
                self._fails.append("%s：%s" % (name or t("项目"), detail))
        self._say("%s：%s" % (name or t("项目"), detail), ok=ok)

    def _on_finished(self):
        self.b_solve.setEnabled(True)
        self.b_stop.hide()
        self._worker = None
        self.lb_prog.setText("")
        if self._fail_n:
            # 失败的那几条留在这里，别被下一条盖掉（批量跑 20 多个时尤其重要）
            head = t("成功 %d 个，失败 %d 个") % (self._ok_n, self._fail_n)
            rows = "；".join(self._fails)
            if self._fail_n > len(self._fails):
                rows += t("；另有 %d 个") % (self._fail_n - len(self._fails))
            self._say(t("%s。%s。失败的项目仍按帧头坐标摆。") % (head, rows))
        else:
            self._say(self._summary() + t("。回到星图页即可看到新的位置"),
                      ok=not self._stale_n)
        try:
            self.solvedChanged.emit()
        except Exception:
            pass

    def stop_worker(self):
        """给主窗口在退出时调用：让后台线程尽快收尾。"""
        if self._worker is not None:
            self._worker.stop()
            self._worker.wait(3000)
