# -*- coding: utf-8 -*-
"""settings_cards.datadir —— 「项目数据与备份」卡（数据目录搬迁 / 备份 / 恢复）。

（v3.1.133 自 `settings_page_qt.py` 拆出；正文逐行搬运，逻辑未改。）
"""
from i18n import t  # i18n
import os

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QFileDialog)

from qfluentwidgets import (CardWidget, StrongBodyLabel, BodyLabel, CaptionLabel,
                            LineEdit)

import project_model as pm
from qt_ui_kit import PBtn, Lbl, ask, err, info, warn
import ui_metrics as M

from ._common import _ERR, _HINT
from .screen import ScreenPresetCard

class DataDirCard(QWidget):
    """「项目数据与备份」分类的内容（v3.1.66）。

    用户：「把拍摄项目保存信息的位置留下入口，方便用户寻找或者另外找个地方保存，
    如果用户重装电脑也不会丢失项目信息……换一台电脑，项目信息保存的文件夹直接
    拷贝出去能直接读取了」。

    三张卡对应三件事：
      ① **保存在哪**：显示真实路径、「打开文件夹」、搬到别处、改回默认；
      ② **备份与恢复**：整份复制到 U 盘 / 网盘，或从备份覆盖回来；
      ③ **素材位置变了**：换电脑后盘符/目录变了，把旧前缀一次换成新的。

    数据层面的动作全部在 `project_model.datadir`（搬家/备份/恢复都不碰 Qt）；
    本类只负责选目录、问一句、把结果说清楚。
    """

    _W_LABEL = 64

    def __init__(self, parent=None):
        super().__init__(parent)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(M.CARD_GAP)
        v.addWidget(self._build_location())
        v.addWidget(self._build_backup())
        v.addWidget(self._build_relocate())
        self.reload()

    # ---------------- 建卡的小工具 ---------------- #
    def _card(self, title, note):
        card = CardWidget(self)
        card.setMaximumWidth(ScreenPresetCard.CARD_MAX_W)
        v = QVBoxLayout(card)
        v.setContentsMargins(*M.PAD_CARD)
        v.setSpacing(M.ROW_GAP)
        v.addWidget(Lbl(StrongBodyLabel, title, card))
        cap = Lbl(CaptionLabel, note, card)
        cap.setWordWrap(True)
        cap.setStyleSheet("color:%s;" % _HINT)
        v.addWidget(cap)
        v.addSpacing(M.GAP_XS)
        return card, v

    def _btn(self, text, slot, parent, primary=False):
        b = PBtn(text, primary=primary, parent=parent)
        b.setFixedHeight(M.CTRL_H)
        # 这些按钮不是「设置项」：别让未保存改动提示把它们算进去（v3.1.66）
        b.setProperty("no_dirty", True)
        b.clicked.connect(slot)
        return b

    def _row(self, parent, label):
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(M.GAP_SM)
        if label:
            lb = Lbl(BodyLabel, label, parent)
            lb.setFixedWidth(self._W_LABEL)
            row.addWidget(lb)
        return row

    def _edit(self, parent, read_only=False):
        e = LineEdit(parent)
        e.setFixedHeight(M.CTRL_H)
        e.setReadOnly(read_only)
        e.setProperty("no_dirty", True)
        e.setMinimumWidth(220)
        return e

    def _say(self, lb, text, ok=True):
        lb.setStyleSheet("color:%s;background:transparent;"
                         % (_HINT if ok else _ERR))
        lb.setText(text)

    # ---------------- ① 保存在哪 ---------------- #
    def _build_location(self):
        card, v = self._card(
            t("项目信息保存在哪"),
            t("所有拍摄项目、封面缩略图和全局设置都在这一个文件夹里。"
            "把它放到别的盘（或放进网盘同步目录），重装系统时就不会跟着 C 盘一起没了；"
            "换电脑时把整个文件夹复制过去，再在这里指过去即可。"))
        row = self._row(card, t("当前位置"))
        self.path_edit = self._edit(card, read_only=True)
        self.path_edit.setToolTip(t("这个文件夹里有 projects.json（项目库）、"
                                  "project_covers（封面）与各项设置"))
        row.addWidget(self.path_edit, 1)
        row.addWidget(self._btn(t("打开文件夹"), self._open_dir, card))
        v.addLayout(row)

        self.lb_loc = Lbl(CaptionLabel, "", card)
        self.lb_loc.setWordWrap(True)
        self.lb_loc.setContentsMargins(self._W_LABEL + M.GAP_SM, 0, 0, 0)
        v.addWidget(self.lb_loc)

        bar = QHBoxLayout()
        bar.setContentsMargins(0, 0, 0, 0)
        bar.setSpacing(M.GAP_SM)
        self.b_move = self._btn(t("更改位置…"), self._move, card, primary=True)
        self.b_default = self._btn(t("改回默认位置"), self._to_default, card)
        bar.addWidget(self.b_move)
        bar.addWidget(self.b_default)
        bar.addStretch(1)
        v.addLayout(bar)

        tip = Lbl(CaptionLabel,
                  t("搬家是复制：旧位置的文件不会删掉，确认新位置正常后可以自己清理。"),
                  card)
        tip.setWordWrap(True)
        tip.setStyleSheet("color:%s;" % _HINT)
        v.addWidget(tip)
        return card

    # ---------------- ② 备份与恢复 ---------------- #
    def _build_backup(self):
        card, v = self._card(
            t("备份与恢复"),
            t("备份只复制项目库、封面和设置（不含素材原图），几十 MB，拷进 U 盘或网盘即可。"
            "恢复会覆盖当前数据，覆盖前会自动把现有数据另存一份。"))
        row = self._row(card, t("操作"))
        row.addWidget(self._btn(t("备份到…"), self._backup, card))
        row.addWidget(self._btn(t("从备份恢复…"), self._restore, card))
        row.addStretch(1)
        v.addLayout(row)

        self.lb_bk = Lbl(CaptionLabel, "", card)
        self.lb_bk.setWordWrap(True)
        self.lb_bk.setContentsMargins(self._W_LABEL + M.GAP_SM, 0, 0, 0)
        v.addWidget(self.lb_bk)
        return card

    # ---------------- ③ 素材位置变了 ---------------- #
    def _build_relocate(self):
        card, v = self._card(
            t("素材位置变了？"),
            t("项目库里记的是素材的绝对路径，换电脑或素材搬家后这些路径会失效。"
            "把旧位置换成新位置，一次改完所有项目，不用逐个重新扫描。"
            "只改记录，不移动任何文件。"))
        row = self._row(card, t("旧位置"))
        self.ed_old = self._edit(card)
        self.ed_old.setToolTip(t("项目里现在记录的那个位置，例如 K:\\seestar"))
        row.addWidget(self.ed_old, 1)
        row.addWidget(self._btn(t("选择…"), lambda: self._pick(self.ed_old), card))
        v.addLayout(row)

        row2 = self._row(card, t("新位置"))
        self.ed_new = self._edit(card)
        self.ed_new.setToolTip(t("素材现在实际在的位置，例如 D:\\星空\\seestar"))
        row2.addWidget(self.ed_new, 1)
        row2.addWidget(self._btn(t("选择…"), lambda: self._pick(self.ed_new), card))
        v.addLayout(row2)

        bar = QHBoxLayout()
        bar.setContentsMargins(0, 0, 0, 0)
        bar.setSpacing(M.GAP_SM)
        bar.addWidget(self._btn(t("自动填旧位置"), self._autofill, card))
        bar.addWidget(self._btn(t("预览影响"), self._preview_clicked, card))
        bar.addWidget(self._btn(t("执行替换"), self._apply, card, primary=True))
        bar.addStretch(1)
        v.addLayout(bar)

        self.lb_mv = Lbl(CaptionLabel, "", card)
        self.lb_mv.setWordWrap(True)
        self.lb_mv.setContentsMargins(self._W_LABEL + M.GAP_SM, 0, 0, 0)
        v.addWidget(self.lb_mv)
        return card

    # ---------------- 数据刷新 ---------------- #
    def reload(self):
        # ⚠️ 显示的必须是**程序真正在用的目录**（`config_dir()`），不能拿
        # `data_dir_state()` 的路径当显示值 —— 环境变量隔离运行时（自检、
        # 绿色启动）两者不同，显示默认位置会误导人。
        st, _p = pm.data_dir_state()
        cur = pm.config_dir()
        self.path_edit.setText(cur)
        self.path_edit.setCursorPosition(0)
        try:
            n, size = pm.dir_usage()
            usage = t("共 %d 个文件，%s") % (n, pm.fmt_size(size))
        except Exception:
            usage = ""

        if os.environ.get("ASTRO_FILTER_CONFIG_DIR"):
            # 环境变量优先级最高：这时「搬到别处 / 改回默认」都不会生效
            self.b_move.setEnabled(False)
            self.b_default.setEnabled(False)
            self._say(self.lb_loc,
                      t("临时指定位置（环境变量 ASTRO_FILTER_CONFIG_DIR）· %s") % usage,
                      ok=True)
            return
        self.b_move.setEnabled(True)
        self.b_default.setEnabled(st != "default")
        if st == "missing":
            self._say(self.lb_loc,
                      t("⚠ 你设定的位置现在打不开（%s）——移动硬盘没插，或文件夹被删/改名。"
                      "程序暂时用默认位置：%s。插回那块盘之前，对项目的改动会写进"
                      "默认位置、与盘里那份分开，建议先插回硬盘再操作。")
                      % (pm.custom_data_dir(), cur), ok=False)
        elif st == "custom":
            self._say(self.lb_loc, t("自定义位置 · %s") % usage, ok=True)
        else:
            self._say(self.lb_loc, t("默认位置 · %s") % usage, ok=True)

    # ---------------- ① 的动作 ---------------- #
    def _open_dir(self):
        d = pm.config_dir()
        try:
            os.makedirs(d, exist_ok=True)
        except OSError:
            pass
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(d)):
            err(t("打不开文件夹"), t("系统没能打开这个文件夹：\n%s") % d, self)

    def _pick(self, edit):
        start = edit.text().strip() or os.path.dirname(pm.config_dir())
        d = QFileDialog.getExistingDirectory(self, t("选择文件夹"), start)
        if d:
            edit.setText(os.path.normpath(d))

    def _blocked_by_tasks(self):
        """有后台任务在跑就不让复制 / 覆盖数据目录。

        搬家与恢复都是「读一份、写一份」：一键执行 / 批量识别 / 叠加正在写项目库
        时复制，拿到的可能是上一秒的状态；覆盖类操作更会把对方刚写的改动冲掉。
        向主窗口要一份正在跑的任务清单（`MainWindow._busy_tasks()`，v3.1.65 加的口）。
        """
        w = self.window()
        fn = getattr(w, "_busy_tasks", None)
        if not callable(fn):
            return False
        try:
            tasks = fn()
        except Exception:
            return False
        if not tasks:
            return False
        warn(t("还有任务在跑"),
             t("请等这些任务结束再操作，否则可能复制到一半的数据：\n\n· ")
             + "\n· ".join(str(t) for t in tasks), self)
        return True

    def _move(self):
        start = os.path.dirname(pm.config_dir())
        d = QFileDialog.getExistingDirectory(
            self, t("选择新的数据目录（建议用一个空文件夹）"), start)
        if not d:
            return
        d = os.path.normpath(d)
        if self._blocked_by_tasks():
            return
        if os.path.isfile(os.path.join(d, "projects.json")):
            if not ask(t("目标文件夹里已经有项目库"),
                       t("「%s」里已经有 projects.json，继续会被当前数据覆盖。\n\n"
                       "确定继续吗？") % d, self):
                return
        if not ask(t("确认搬家"),
                   t("把整个数据目录搬到这里？\n\n从：%s\n到：%s\n\n"
                   "· 旧位置的文件不会删除\n"
                   "· 搬完需要重启程序才完全生效")
                   % (pm.config_dir(), d), self):
            return
        ok, msg = pm.migrate_data_dir(d)
        if ok:
            info(t("已搬家"), msg + t("\n\n请关闭程序再重新打开。"), self)
        else:
            err(t("没有搬成"), msg, self)
        self.reload()

    def _to_default(self):
        st, _p = pm.data_dir_state()
        d = pm.default_config_dir()
        if st == "missing":
            if not ask(t("自定义目录现在连不上"),
                       t("改回默认位置后，程序会使用默认位置里那份数据"
                       "（可能是搬走之前的旧库）。\n\n还有一个办法：把移动硬盘插回来，"
                       "或者用「更改位置…」重新指到数据实际所在的文件夹。\n\n"
                       "确定要改回默认位置吗？"), self):
                return
            ok, msg = pm.set_data_dir("")
            (info(t("已改回默认位置"), msg + t("\n\n请重启程序。"), self) if ok
             else err(t("没有改成"), msg, self))
            self.reload()
            return
        if pm.config_dir() == d:
            return
        if self._blocked_by_tasks():
            return
        if not ask(t("改回默认位置"),
                   t("把当前数据搬回默认位置？\n\n%s\n\n旧位置的文件不会删除。") % d, self):
            return
        ok, msg = pm.migrate_data_dir(d)
        if ok:
            info(t("已改回默认位置"), msg + t("\n\n请关闭程序再重新打开。"), self)
        else:
            err(t("没有改成"), msg, self)
        self.reload()

    # ---------------- ② 的动作 ---------------- #
    def _backup(self):
        d = QFileDialog.getExistingDirectory(
            self, t("备份到哪个文件夹"), os.path.expanduser("~"))
        if not d:
            return
        d = os.path.normpath(d)
        if self._blocked_by_tasks():
            return
        if os.path.isfile(os.path.join(d, "projects.json")):
            if not ask(t("这个文件夹里已经有备份"),
                       t("继续会覆盖里面的同名文件（原有内容不保留）。\n\n确定继续吗？"),
                       self):
                return
        ok, msg = pm.backup_to(d)
        if ok:
            self._say(self.lb_bk, msg.split("\n")[0], ok=True)
            info(t("备份完成"), msg, self)
        else:
            self._say(self.lb_bk, msg, ok=False)
            err(t("没有备份成"), msg, self)
        self.reload()

    def _restore(self):
        d = QFileDialog.getExistingDirectory(
            self, t("选择备份文件夹（里面有 projects.json）"), os.path.expanduser("~"))
        if not d:
            return
        d = os.path.normpath(d)
        if self._blocked_by_tasks():
            return
        if not ask(t("确认恢复"),
                   t("用这个备份覆盖当前数据？\n\n备份：%s\n当前：%s\n\n"
                   "现有数据会先自动另存一份到当前目录下的 backup_<时间>。")
                   % (d, pm.config_dir()), self):
            return
        ok, msg = pm.restore_from(d)
        if ok:
            self._say(self.lb_bk, t("已从备份恢复，请重启程序"), ok=True)
            info(t("恢复完成"), msg, self)
        else:
            self._say(self.lb_bk, msg, ok=False)
            err(t("没有恢复成"), msg, self)
        self.reload()

    # ---------------- ③ 的动作 ---------------- #
    def _autofill(self):
        r = pm.suggest_old_root()
        if r:
            self.ed_old.setText(os.path.normpath(r))
            self._say(self.lb_mv, t("已填：%s（不对可以直接改）") % r, ok=True)
        else:
            self._say(self.lb_mv,
                      t("从项目里猜不出旧位置（可能各项目原本就不在同一个目录），"
                      "请手动选一个。"), ok=False)

    def _roots(self):
        return self.ed_old.text().strip(), self.ed_new.text().strip()

    def _preview_clicked(self):
        self._preview()

    def _preview(self):
        old, new = self._roots()
        if not old or not new:
            self._say(self.lb_mv, t("旧位置、新位置都要填。"), ok=False)
            return 0
        n_proj, n_path, m = pm.rewrite_prefix(old, new, apply=False)
        if m:
            self._say(self.lb_mv, m, ok=False)
            return 0
        if not n_path:
            self._say(self.lb_mv,
                      t("没有哪个项目用到这个旧位置，检查一下路径对不对。"), ok=False)
            return 0
        self._say(self.lb_mv, t("将影响 %d 个项目、%d 条路径。") % (n_proj, n_path),
                  ok=True)
        return n_path

    def _apply(self):
        old, new = self._roots()
        if not self._preview():
            return
        if not ask(t("确认替换路径"),
                   t("把这些路径的开头\n\n%s\n\n换成\n\n%s\n\n"
                   "只改项目库里的记录，不移动、不删除任何文件。") % (old, new), self):
            return
        n_proj, n_path, m = pm.rewrite_prefix(old, new, apply=True)
        if m:
            self._say(self.lb_mv, m, ok=False)
            err(t("没有替换成"), m, self)
            return
        self._say(self.lb_mv, t("已改 %d 个项目、%d 条路径。") % (n_proj, n_path), ok=True)
        info(t("已替换"),
             t("已改 %d 个项目、%d 条路径。\n\n重新打开项目（或重启程序）即可看到生效。")
             % (n_proj, n_path), self)
        self.reload()
