# -*- coding: utf-8 -*-
"""project_lib_qt.newproject —— 新建项目对话框（NewProjectDialog）。

（自原单文件 `project_lib_qt.py` 拆分而来；对外接口由包 `__init__` 统一再导出。）
"""
from i18n import t  # i18n
import os

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFileDialog, QGridLayout, QHBoxLayout, QLabel, QVBoxLayout
from qfluentwidgets import MaskDialogBase, StrongBodyLabel
from qt_ui_kit import Edit, Lbl, PBtn, TTBtn

import project_model as pm
import ui_metrics as M

from .style import (ERR_COLOR, FORM_COL_GAP, FORM_CTRL_H, FORM_ICON_W, FORM_ROW_GAP,
                    PANEL_BG, PANEL_BORDER)
from .widgets import FormGrid, _BtnRow, _icon

class NewProjectDialog(MaskDialogBase):
    """新建项目悬浮卡片（v3.0.30）。

    屏幕正中弹出：半透明遮罩 + 居中圆角卡片 + 投影 + 淡入（MaskDialogBase 自带），
    卡内只问三件核心信息——**素材存放位置 / 项目名称 / 拍摄设备名称**（v3.0.38
    起素材位置排第一），其中名称与素材位置必填，素材目录必须真实存在。
    点「创建」后由调用方写库、进入详情页并自动扫描。

    v3.0.38 自动带出
    ----------------
    选好（或手敲）素材目录后立即做两件事，且都遵守「**不覆盖手填**」——
    当前为空、或内容仍是上次自动填的值时才改写，用户手动改过就不再动：
      · 项目名称 ← 文件夹名（`os.path.basename`）；
      · 拍摄设备名称 ← 目录里**第一个 FITS** 的头，按 INSTRUME → TELESCOP →
        CAMERA 取第一个非空值（见 pm.probe_device_name，只读头块不读像素）。
    探不到设备型号就留空——**该字段已取消必填**，留空照样能创建。

    用法：
        dlg = NewProjectDialog(self)
        if dlg.exec() == QDialog.Accepted:
            d = dlg.data      # {"name": str, "telescope": str, "raw_dir": str}
    """

    CARD_W = 480        # 卡片宽（4pt 半格）

    def __init__(self, parent=None):
        super().__init__(parent)
        self.data = None
        # v3.0.38：记录「上一次自动填进去的值」，用于实现「不覆盖手填」——
        # 只有格子为空、或内容仍等于上次自动值时才改写，用户手动改过就不再动
        self._auto_name = ""
        self._auto_dev = ""
        self._build()

    # ---------------- 界面 ---------------- #
    def _build(self):
        # 卡片底板：id 选择器只命中卡片本体（centerWidget），不波及卡内的 Fluent
        # 控件——避免 v3.0.12 那个「父级 setStyleSheet 污染整棵子树」的老坑。
        self.widget.setObjectName("centerWidget")
        self.widget.setFixedWidth(self.CARD_W)
        self.widget.setStyleSheet(
            "QFrame#centerWidget{background-color:%s;border:1px solid %s;"
            "border-radius:10px;}" % (PANEL_BG, PANEL_BORDER))
        try:
            # MaskDialogBase 只 addWidget 未给对齐，定宽卡片会贴左，这里强制居中
            self._hBoxLayout.setAlignment(self.widget, Qt.AlignCenter)
        except Exception:
            pass

        v = QVBoxLayout(self.widget)
        v.setContentsMargins(*M.PAD_CARD)
        v.setSpacing(M.ROW_GAP)
        v.addWidget(Lbl(StrongBodyLabel, t("新建项目"), self.widget))

        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(FORM_COL_GAP)
        grid.setVerticalSpacing(FORM_ROW_GAP)
        v.addLayout(grid)
        fg = FormGrid(grid, self.widget, pairs=1)

        # v3.0.38：**素材存放位置提到第一行**——选完目录会自动带出项目名与
        # 设备名，所以它必须是第一个填的东西，否则「自动填」根本没机会触发。
        self.e_dir = Edit("", self.widget,
                          placeholder=t("放原始帧的文件夹（创建后自动扫描）"))
        # 素材位置在 _BtnRow 里（不在栅格直接子件上），高度要自己统一
        self.e_dir.setFixedHeight(FORM_CTRL_H)
        b_pick = TTBtn(_icon("FOLDER"), parent=self.widget)
        b_pick.setObjectName("formIconBtn")
        b_pick.setFixedSize(FORM_ICON_W, FORM_CTRL_H)
        b_pick.setToolTip(t("选择素材存放位置（自动带出项目名与设备名）"))
        b_pick.clicked.connect(self._pick_dir)
        # 手敲 / 粘贴路径也要自动带出，不能只认「点按钮」那一条路
        self.e_dir.editingFinished.connect(self._apply_dir_from_text)
        fg.row([(t("素材存放位置 *"), _BtnRow(self.widget, self.e_dir, [b_pick]), 1)])

        self.e_name = Edit("", self.widget, placeholder=t("如 M42 窄带 SHO"))
        fg.row([(t("项目名称 *"), self.e_name, 1)])

        # v3.0.38：**拍摄设备名称取消必填**（标签去掉星号）。选目录时会自动从
        # 素材里第一个 FITS 的头探 INSTRUME/TELESCOP/CAMERA；探不到就留空，
        # 用户可手填，也可以就空着创建。
        self.e_dev = Edit("", self.widget,
                          placeholder=t("如 ZWO Seestar S30 Pro（可留空）"))
        fg.row([(t("拍摄设备名称"), self.e_dev, 1)])

        # 校验提示：用原生 QLabel + QSS（Fluent 的 Label 会被全局样式表夺走颜色）
        self.lb_err = QLabel("", self.widget)
        self.lb_err.setFixedHeight(M.GAP_XL)      # 24：常驻占位，出错时卡片高度不跳
        self.lb_err.setStyleSheet("color:%s;background:transparent;" % ERR_COLOR)
        v.addWidget(self.lb_err)

        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(M.GAP_SM)
        row.addStretch(1)
        b_cancel = PBtn(t("取消"), parent=self.widget)
        b_cancel.setFixedHeight(M.CTRL_H)
        b_cancel.clicked.connect(self.reject)
        b_ok = PBtn(t("创建"), _icon("ACCEPT"), primary=True, parent=self.widget)
        b_ok.setObjectName("btnNewProjectOk")     # 供自检定位
        b_ok.setFixedHeight(M.CTRL_H)
        b_ok.setToolTip(t("创建项目并进入配置详情（自动扫描素材目录）"))
        b_ok.clicked.connect(self._accept)
        row.addWidget(b_cancel)
        row.addWidget(b_ok)
        v.addLayout(row)
        self.b_ok = b_ok
        self.setClosableOnMaskClicked(True)
        try:
            self.e_dir.setFocus()      # v3.0.38：第一行是素材位置，光标落这里
        except Exception:
            pass

    # ---------------- 自动带出（v3.0.38） ---------------- #
    def _apply_dir_from_text(self):
        """手敲 / 粘贴路径时也自动带出（只有确实是有效目录才探，避免误触发）。"""
        d = self.e_dir.text().strip()
        if d and os.path.isdir(d):
            self._apply_dir(d)

    def _apply_dir(self, d):
        """选好素材目录后：项目名取文件夹名，设备名从第一个 FITS 的头里探。

        两个名字都会先剥掉 `_sub` 这类尾巴（v3.0.39，`pm.strip_name_suffix`），
        但只剥**已知后缀**且只剥最后一段——`M42_窄带_SHO`、`ASI2600MM_Pro`
        这类不会被误砍。

        两个格子都遵守「**不覆盖手填**」：当前为空、或内容仍是上次自动填的值时
        才改写；用户一旦手动改过，换目录也不再动它——否则会冲掉已有的输入。
        设备名探不到就什么都不做（留空），不报错。
        """
        # v3.0.39：剥掉 _sub 这类帧类型尾巴（只认已知后缀，M42_窄带_SHO 不受影响）
        base = pm.strip_name_suffix(os.path.basename(os.path.normpath(d)))
        if base:
            cur = self.e_name.text().strip()
            if not cur or cur == self._auto_name:
                self.e_name.setText(base)
                self._auto_name = base
        dev = pm.probe_device_name(d)
        if dev:
            cur = self.e_dev.text().strip()
            if not cur or cur == self._auto_dev:
                self.e_dev.setText(dev)
                self._auto_dev = dev

    # ---------------- 动作 ---------------- #
    def _pick_dir(self):
        d = QFileDialog.getExistingDirectory(self, t("选择素材存放位置"),
                                             self.e_dir.text().strip())
        if d:
            self.e_dir.setText(d)
            self.lb_err.setText("")
            self._apply_dir(d)

    def _warn(self, msg):
        self.lb_err.setText(msg)
        return None

    def _accept(self):
        """校验通过后收下数据并关闭卡片（校验不过不关闭）。

        v3.0.38：**拍摄设备名称不再是必填项**——探不到型号时留空也能创建，
        详情页页头那行就显示空。仍然必填的只剩项目名称与素材存放位置。
        """
        name = self.e_name.text().strip()
        dev = self.e_dev.text().strip()
        raw = self.e_dir.text().strip()
        if not name:
            return self._warn(t("请填写项目名称"))
        if not raw:
            return self._warn(t("请填写素材存放位置"))
        if not os.path.isdir(raw):
            return self._warn(t("素材存放位置不是有效目录：%s") % raw)
        self.data = {"name": name, "telescope": dev, "raw_dir": raw}
        self.accept()
