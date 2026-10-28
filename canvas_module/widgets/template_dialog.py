# -*- coding: utf-8 -*-
"""画布模块 · 模板相关的小弹框（起名 / 重命名 / 删除确认 / 同名覆盖询问）。

职责（只做一件事）
------------------
给「流程模板」功能提供四个一问一答的小框：存模板时起名、重命名、删除前确认、
存模板撞名时问「覆盖还是换个名字」。
**不碰画布、不碰存盘逻辑**——那些在 `data/workflow_serializer.py`。

为什么单独一个文件
------------------
这四个框共用的东西很多（深色配色、按钮样式、回车/ Esc 行为、焦点顺序），
放一处只需要维护一份。散在 `toolbox_panel.py` 里会让那个文件既管树又管弹框，
两种生命周期的东西缠在一起。

为什么用 `QDialog` 而 `ImageDialog` 用 `QWidget`
------------------------------------------------
`ImageDialog` 是**非模态**的看图窗口（用户要一边看图一边摆节点），
所以用 `Qt.Window` + 手动置顶；这四个框是**模态**的一问一答，
`QDialog.exec()` 正是为此而生——它会自己抢焦点、屏蔽父窗口、按 Esc 取消。
配色照旧自己写死（`ui/theme.py` 的色板），不依赖系统对话框
（`QInputDialog` / `QMessageBox` 在深色主题下是浅色的，很突兀）。

深色约定
--------
全部色值取自 `ui/theme.py`（**唯一出处**，本文件不另写一份数字）。
"""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QLabel,                               # noqa: F401
                               QLineEdit, QPushButton, QVBoxLayout, QWidget)

from ..ui.theme import (ACCENT, BUTTON, DISABLED, PARAM_DIM,                                # noqa: F401
                        PARAM_EDIT_BG, PARAM_EDIT_BORDER, TEXT, WINDOW)

# 弹框尺寸（8pt 栅格：宽 360 = 45×8，按钮高 28 = CTRL_H）
DLG_W = 360
BTN_H = 28
ROW_H = 28


def _label(text, parent):
    lb = QLabel(text, parent)
    lb.setStyleSheet("color:%s;" % PARAM_DIM)
    return lb


def _line_edit(parent, placeholder=""):
    ed = QLineEdit(parent)
    ed.setPlaceholderText(placeholder)
    ed.setFixedHeight(ROW_H)
    ed.setStyleSheet(
        "QLineEdit { background:%s; color:%s; border:1px solid %s;"
        " border-radius:4px; padding:0 8px; }"
        "QLineEdit:focus { border:1px solid %s; }"
        % (PARAM_EDIT_BG, TEXT, PARAM_EDIT_BORDER, ACCENT))
    return ed


def _button(parent, text, primary=False):
    btn = QPushButton(text, parent)
    btn.setFixedHeight(BTN_H)
    btn.setCursor(Qt.PointingHandCursor)
    if primary:
        btn.setStyleSheet(
            "QPushButton { background:%s; color:#ffffff; border:none;"
            " border-radius:4px; padding:0 16px; }"
            "QPushButton:hover { background:#5fb0ff; }"
            "QPushButton:disabled { background:%s; color:%s; }"
            % (ACCENT, BUTTON, DISABLED))
    else:
        btn.setStyleSheet(
            "QPushButton { background:%s; color:%s; border:1px solid %s;"
            " border-radius:4px; padding:0 16px; }"
            "QPushButton:hover { background:#383838; }"
            % (BUTTON, TEXT, PARAM_EDIT_BORDER))
    return btn


class TemplateNameDialog(QDialog):
    """起名框：**名字必填**，备注可选。

    存模板与重命名共用它（重命名时备注行藏起来——改个名而已，
    没必要逼用户再读一遍备注）。

    用法::

        dlg = TemplateNameDialog(self, title="存为流程模板")
        if dlg.exec():
            name, note = dlg.values()
    """

    def __init__(self, parent=None, title="存为流程模板", name="", note="",
                 with_note=True, hint=""):
        super().__init__(parent)
        self.setObjectName("templateNameDialog")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet("QDialog#templateNameDialog { background:%s; }"
                           % WINDOW)
        self.setWindowTitle(title)
        self.setFixedWidth(DLG_W)
        # 模态：弹出来就专心回答这一个问题（与 ImageDialog 的非模态相反）
        self.setWindowModality(Qt.WindowModal)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(10)

        head = QLabel(title, self)
        head.setStyleSheet("color:%s; font-weight:bold;" % TEXT)
        lay.addWidget(head)

        if hint:
            hb = QLabel(hint, self)
            hb.setWordWrap(True)
            hb.setStyleSheet("color:%s;" % PARAM_DIM)
            lay.addWidget(hb)

        lay.addWidget(_label("名字", self))
        self.name_edit = _line_edit(self, "比如「窄带 HOO 三件套」")
        self.name_edit.setText(str(name or ""))
        lay.addWidget(self.name_edit)

        self.note_edit = None
        if with_note:
            lay.addWidget(_label("备注（可选）", self))
            self.note_edit = _line_edit(self, "这一套是干什么用的")
            self.note_edit.setText(str(note or ""))
            lay.addWidget(self.note_edit)

        # 按钮行：取消在左、主行动在右（确定的那一格最顺手）
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addStretch(1)
        btn_cancel = _button(self, "取消")
        self.btn_ok = _button(self, "确定", primary=True)
        row.addWidget(btn_cancel, 0)
        row.addWidget(self.btn_ok, 0)
        lay.addLayout(row)

        btn_cancel.clicked.connect(self.reject)
        self.btn_ok.clicked.connect(self._on_ok)
        # 名字框每改一个字都要重算「能不能确定」。
        # ⚠️ 曾经漏了这一行（只在 __init__ 末尾算过一次）：存模板时名字框是空的，
        # 算出 False 之后就再没变过 → 用户打了名字「确定」还是灰的、点不动。
        self.name_edit.textChanged.connect(self._sync_ok)
        # 回车 = 确定（名字框里回车最自然的期待就是"填完了"）
        self.name_edit.returnPressed.connect(self._on_ok)
        if self.note_edit is not None:
            self.note_edit.returnPressed.connect(self._on_ok)

        self._sync_ok()

    def _sync_ok(self):
        """名字空着就不让确定——存一个没名字的模板，列表里没法指认。"""
        self.btn_ok.setEnabled(bool(self.name_edit.text().strip()))

    def _on_ok(self):
        if not self.name_edit.text().strip():
            self.name_edit.setFocus()
            return
        self.accept()

    def values(self):
        """(名字, 备注)。备注行藏起来时返回空串。"""
        note = self.note_edit.text().strip() if self.note_edit is not None else ""
        return self.name_edit.text().strip(), note


class ConfirmDialog(QDialog):
    """一按钮确认框（删除模板用）。

    为什么不用 `QMessageBox`：它在深色主题下是系统浅色配色的，
    在一整片深色界面里像贴了一块白补丁。自己画一个两行字 + 两个按钮的框
    比给它套 QSS 省事，也比 `QMessageBox` 的可控。
    """

    def __init__(self, parent=None, title="确认", text="", ok_text="删除",
                 danger=True):
        super().__init__(parent)
        self.setObjectName("templateConfirmDialog")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet("QDialog#templateConfirmDialog { background:%s; }"
                           % WINDOW)
        self.setWindowTitle(title)
        self.setFixedWidth(DLG_W)
        self.setWindowModality(Qt.WindowModal)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(12)

        head = QLabel(text, self)
        head.setWordWrap(True)
        head.setStyleSheet("color:%s;" % TEXT)
        lay.addWidget(head)

        row = QHBoxLayout()
        row.setSpacing(8)
        row.addStretch(1)
        btn_no = _button(self, "取消")
        btn_yes = _button(self, ok_text, primary=True)
        if danger:
            # 破坏性行动用红色，不用强调蓝——"看着就像不该随便点"
            btn_yes.setStyleSheet(
                "QPushButton { background:#c0504d; color:#ffffff; border:none;"
                " border-radius:4px; padding:0 16px; }"
                "QPushButton:hover { background:#d0605d; }")
        row.addWidget(btn_no, 0)
        row.addWidget(btn_yes, 0)
        lay.addLayout(row)

        btn_no.clicked.connect(self.reject)
        btn_yes.clicked.connect(self.accept)


def ask_name(parent=None, title="存为流程模板", name="", note="",
             with_note=True, hint=""):
    """弹起名框。返回 (名字, 备注)；取消返回 ("", "")。"""
    dlg = TemplateNameDialog(parent, title=title, name=name, note=note,
                             with_note=with_note, hint=hint)
    if dlg.exec():
        return dlg.values()
    return "", ""


class OverwriteDialog(QDialog):
    """存模板撞名时的询问框：**覆盖 / 换个名字 / 取消**（v0.9.45）。

    为什么单开一个类、不给 `ConfirmDialog` 加个按钮：中间那个按钮不是
    "取消"，而是"我改个名字再来"——它要带回**第三种**结果，
    `accept()` / `reject()` 两态表达不了（reject 会把"取消"和"改名"混成一件）。

    为什么覆盖用红色、且不设默认按钮：覆盖会把用户上一版的流程换掉，
    和删除同属不可逆（画布没有撤销，模板文件也没有备份）。Enter 回车
    不该顺手把它点下去，所以焦点给"换个名字"那一格。
    """

    def __init__(self, parent=None, name=""):
        super().__init__(parent)
        self.setObjectName("templateOverwriteDialog")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet("QDialog#templateOverwriteDialog { background:%s; }"
                           % WINDOW)
        self.setWindowTitle("同名模板")
        self.setFixedWidth(DLG_W)
        self.setWindowModality(Qt.WindowModal)
        self.choice = ""            # "replace" / "rename" / ""（取消）

        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(10)

        head = QLabel("已经有叫「%s」的模板了。" % str(name or ""), self)
        head.setWordWrap(True)
        head.setStyleSheet("color:%s; font-weight:bold;" % TEXT)
        lay.addWidget(head)

        body = _label("覆盖 = 把原来那一条换成现在画布上的这一套（旧内容没了）；\n"
                      "换个名字 = 两条都留着。", self)
        body.setWordWrap(True)
        lay.addWidget(body)

        row = QHBoxLayout()
        row.setSpacing(8)
        row.addStretch(1)
        btn_cancel = _button(self, "取消")
        btn_rename = _button(self, "换个名字")
        btn_replace = _button(self, "覆盖", primary=True)
        # 破坏性行动用红色，不用强调蓝——"看着就像不该随便点"
        btn_replace.setStyleSheet(
            "QPushButton { background:#c0504d; color:#ffffff; border:none;"
            " border-radius:4px; padding:0 16px; }"
            "QPushButton:hover { background:#d0605d; }")
        for b in (btn_cancel, btn_rename, btn_replace):
            b.setAutoDefault(False)     # 回车不许顺手点中任何一个
            row.addWidget(b, 0)
        lay.addLayout(row)

        btn_cancel.clicked.connect(self.reject)
        btn_rename.clicked.connect(lambda: self._pick("rename"))
        btn_replace.clicked.connect(lambda: self._pick("replace"))
        btn_rename.setFocus()

    def _pick(self, choice):
        self.choice = choice
        self.accept()


def ask_overwrite(parent=None, name=""):
    """问用户「同名模板要覆盖吗」。

    Returns:
        "replace" 覆盖 / "rename" 换个名字 / "" 取消

    注意 `exec()` 的返回值**不能**直接当结果用：覆盖与改名都算 accept，
    真正选了什么看 `dlg.choice`。
    """
    dlg = OverwriteDialog(parent, name=name)
    dlg.exec()
    return dlg.choice


def ask_confirm(parent=None, title="确认", text="", ok_text="删除"):
    """弹确认框。返回 True 表示用户点了确定。"""
    dlg = ConfirmDialog(parent, title=title, text=text, ok_text=ok_text)
    return bool(dlg.exec())
