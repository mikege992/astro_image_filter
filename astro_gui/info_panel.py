# -*- coding: utf-8 -*-
"""astro_gui.info_panel —— 启动信息卡（v3.1.55）。

双击启动后看到的第一样东西是 `app_splash` 的原生小窗（那时界面库还没加载完），
主窗口一摆上桌面，小窗收起、这张卡接上：**版本号 + 最近更新 + 署名**，
点「开始使用」才进主界面（用户定：每次启动都弹，不带「不再提示」）。

为什么自己画卡片、不用 Fluent 的弹窗基类
----------------------------------------
`MessageBoxBase` 在 parent=None 时会直接 `parent.width()` 崩（见
`project_lib_qt/widgets.py` 的注释）；而且这里要的是一张定宽、深底、圆角、
无标题栏的卡，自己用 QFrame + QSS 最省事，也不受全局样式表牵连。

约束（改的时候别破坏）
----------------------
  · **非模态 + ApplicationModal**：代码不等它（`show()` 立刻返回，`app.exec()`
    照常跑），但用户不关它就别想点主窗口；
  · 内容全部来自 `astro_gui/whatsnew.py`，本文件只管排版，别把更新说明写进来；
  · 任何异常一律吞掉——一个启动提示弹不出来，绝不能把程序带崩。
"""
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QApplication, QDialog, QFrame, QGraphicsDropShadowEffect,
                               QHBoxLayout, QLabel, QVBoxLayout)

from qt_ui_kit import PBtn, accent_text_color

import ui_metrics as M          # 间距一律走 8pt 令牌（_selftest_3029_grid 静态把关）

from . import whatsnew

# 卡片配色（与 project_lib_qt/style.py 的浮层口径一致：底 #2b2b2b / 描边 #4a4a4a）
CARD_BG = "#2b2b2b"
CARD_BORDER = "#4a4a4a"
TEXT_MAIN = "#f5f5f7"      # 第一档：产品名
TEXT_BODY = "#dcdce0"      # 第二档：更新条目
TEXT_SUB = "#9a9a9a"       # 第三档：副标题 / 署名 / 版本号

_PAD_L, _PAD_T, _PAD_R, _PAD_B = M.GAP_XL, M.GAP_XL, M.GAP_XL, M.GAP_LG


class InfoPanel(QDialog):
    """启动信息卡。用 `show_info_panel()` 创建，别直接 new。"""

    CARD_W = 460           # 卡片宽（定宽，换了宽度条目要重新折行）

    def __init__(self, parent=None, version="", items=None, author="",
                 title="", subtitle="", section=""):
        super().__init__(parent)
        items = list(items if items is not None else whatsnew.LATEST)
        author = (author if author is not None else whatsnew.AUTHOR) or ""
        title = title or whatsnew.PRODUCT
        subtitle = subtitle or whatsnew.SUBTITLE
        section = section or whatsnew.LATEST_TITLE

        self._drag_from = None
        self.setWindowTitle(title)
        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint
                            | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setModal(False)                       # 不阻塞 main()
        self.setWindowModality(Qt.ApplicationModal)  # 但挡住主窗口的输入

        card = QFrame(self)
        card.setObjectName("infoCard")
        card.setFixedWidth(self.CARD_W)
        card.setStyleSheet(
            "QFrame#infoCard{background:%s;border:1px solid %s;border-radius:10px;}"
            % (CARD_BG, CARD_BORDER))
        # 投影：无边框卡片没有系统阴影，自己补一层，否则贴在桌面上像块贴纸
        sh = QGraphicsDropShadowEffect(card)
        sh.setBlurRadius(30)
        sh.setColor(QColor(0, 0, 0, 180))
        sh.setOffset(0, 6)
        card.setGraphicsEffect(sh)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(M.GAP_LG, M.GAP_LG, M.GAP_LG, M.GAP_LG)  # 给投影留的余量
        outer.addWidget(card)

        v = QVBoxLayout(card)
        v.setContentsMargins(_PAD_L, _PAD_T, _PAD_R, _PAD_B)
        v.setSpacing(0)

        # ---- 标题行：产品名 + 版本号 ---- #
        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 0, 0)
        head.setSpacing(M.GAP_SM)
        head.addWidget(self._label(title, 17, TEXT_MAIN, bold=True))
        if version:
            lb_ver = self._label("v" + str(version), 12, accent_text_color())
            head.addSpacing(M.GAP_XS)
            head.addWidget(lb_ver, 0, Qt.AlignBottom)
        head.addStretch(1)
        v.addLayout(head)

        v.addSpacing(M.GAP_XS)
        v.addWidget(self._label(subtitle, 12, TEXT_SUB))
        v.addSpacing(M.GAP_MD)
        v.addWidget(self._divider(card))
        v.addSpacing(M.GAP_MD)

        # ---- 最近更新 ---- #
        v.addWidget(self._label(section, 12, accent_text_color(), bold=True))
        v.addSpacing(M.GAP_SM)
        inner = self.CARD_W - _PAD_L - _PAD_R
        for txt in items:
            lb = self._label("· " + str(txt), 13, TEXT_BODY)
            lb.setWordWrap(True)
            lb.setFixedWidth(inner)      # 定宽折行，高度随行数长
            v.addWidget(lb)
            v.addSpacing(M.GAP_SM)
        if not items:
            v.addWidget(self._label("· 本版无更新说明", 13, TEXT_SUB))

        # ---- 底栏：署名 + 开始使用 ---- #
        v.addSpacing(M.GAP_SM)
        v.addWidget(self._divider(card))
        v.addSpacing(M.GAP_MD)
        foot = QHBoxLayout()
        foot.setContentsMargins(0, 0, 0, 0)
        foot.setSpacing(M.GAP_SM)
        sign = ("作者：" + author) if author else title
        foot.addWidget(self._label(sign, 12, TEXT_SUB))
        foot.addStretch(1)
        self.btn_ok = PBtn("开始使用", primary=True, parent=card)
        self.btn_ok.setMinimumWidth(96)
        self.btn_ok.setFixedHeight(30)
        self.btn_ok.setDefault(True)
        self.btn_ok.clicked.connect(self.close)
        foot.addWidget(self.btn_ok)
        v.addLayout(foot)

        self.adjustSize()

    # ---------------- 小工具 ---------------- #
    @staticmethod
    def _label(text, size, color, bold=False):
        lb = QLabel(str(text))
        lb.setStyleSheet(
            "color:%s;font-size:%dpx;font-weight:%d;background:transparent;"
            "border:none;" % (color, size, 600 if bold else 400))
        return lb

    @staticmethod
    def _divider(parent):
        ln = QFrame(parent)
        ln.setFixedHeight(1)
        ln.setStyleSheet("background:%s;border:none;" % CARD_BORDER)
        return ln

    # ---------------- 摆放 / 拖动 ---------------- #
    def _center_on(self, ref):
        """在 ref 窗口（或屏幕）正中显示。"""
        try:
            geo = ref.frameGeometry() if ref is not None else None
            if geo is None or not geo.isValid():
                scr = QApplication.primaryScreen()
                geo = scr.availableGeometry() if scr is not None else None
            if geo is not None:
                self.move(geo.center().x() - self.width() // 2,
                          geo.center().y() - self.height() // 2)
        except Exception:
            pass

    def mousePressEvent(self, ev):
        if ev.button() == Qt.LeftButton:
            self._drag_from = (ev.globalPosition().toPoint()
                               - self.frameGeometry().topLeft())
        super().mousePressEvent(ev)

    def mouseMoveEvent(self, ev):
        if self._drag_from is not None and ev.buttons() & Qt.LeftButton:
            self.move(ev.globalPosition().toPoint() - self._drag_from)
        super().mouseMoveEvent(ev)

    def mouseReleaseEvent(self, ev):
        self._drag_from = None
        super().mouseReleaseEvent(ev)

    def keyPressEvent(self, ev):
        if ev.key() == Qt.Key_Escape:      # 和点按钮一个结果，都算「手动关闭」
            self.close()
            return
        super().keyPressEvent(ev)


def show_info_panel(parent=None, version="", items=None, author=None):
    """弹出启动信息卡（非模态，不挡代码）。返回对话框对象，失败返回 None。"""
    try:
        dlg = InfoPanel(parent, version=version, items=items, author=author)
        dlg._center_on(parent)
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()
        try:
            dlg.btn_ok.setFocus(Qt.OtherFocusReason)
        except Exception:
            pass
        return dlg
    except Exception:
        return None
