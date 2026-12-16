# -*- coding: utf-8 -*-
"""settings_cards.param —— 参数类卡片：隔离尺寸上限 + 处理默认值 + 性能。

（v3.1.133 自 `settings_page_qt.py` 拆出；正文逐行搬运，逻辑未改。）
"""
from i18n import t  # i18n
from PySide6.QtGui import QIntValidator, QDoubleValidator
from PySide6.QtWidgets import QVBoxLayout, QHBoxLayout

from qfluentwidgets import (CardWidget, StrongBodyLabel, BodyLabel, CaptionLabel,
                            LineEdit, SwitchButton, ComboBox, SpinBox)

import project_model as pm
from qt_ui_kit import PBtn, Lbl
import ui_metrics as M

from ._common import _ERR, _HINT
from .screen import ScreenPresetCard

# 「性能」卡的内存预算提示要显示本机当前可用内存 → 只读借用引擎的探测口。
# 引擎缺失不致命（提示留白、档位照常可存），照 stack_page_qt 的惯例 try/except 兜住。
try:
    import astro_stack as ast
except Exception:
    ast = None

class IsolatedSizeCard(CardWidget):
    """「素材与分组」分类的内容：**孤立尺寸剔除**（v3.0.106）。

    一条数值项：同尺寸出现次数上限。原始素材总是成批的（同尺寸几十上百帧），
    而外挂软件（Siril 等）逐帧裁出来的中间文件同尺寸只出现 1 次 —— 出现次数
    ≤ 上限即视为加工产物，分组前剔掉，免得混叠时画布取并集、成品边缘出黑条。

    默认值 1（同尺寸只出现 1 次就剔），可选 1~3。读取 / 写入都走
    `project_model` 的唯一出口，本页不自己解析配置。
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMaximumWidth(ScreenPresetCard.CARD_MAX_W)
        self._w_label = 132
        v = QVBoxLayout(self)
        v.setContentsMargins(*M.PAD_CARD)
        v.setSpacing(M.ROW_GAP)      # 段内行距 4；段与段之间靠 addSpacing 再补（见下）
        v.addWidget(Lbl(StrongBodyLabel, t("孤立尺寸剔除"), self))

        note = Lbl(CaptionLabel,
                   t("外挂软件（Siril / PixInsight 等）逐帧裁出来的中间文件，画幅尺寸"
                   "往往独一份；与原始素材混在一起叠加会让画布取并集、成品边缘出现"
                   "黑条。这里按「画幅尺寸出现次数」把它们挡在分组之外。"), self)
        note.setWordWrap(True)
        note.setStyleSheet("color:%s;" % _HINT)
        v.addWidget(note)

        # 段间分级（v3.1.57）：说明 → 首个输入行 8（= 行距 4 + 额外 4）
        v.addSpacing(M.GAP_XS)

        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(M.GAP_SM)
        lb = Lbl(BodyLabel, t("同尺寸出现次数上限"), self)
        lb.setFixedWidth(self._w_label)
        row.addWidget(lb)
        self.edit = LineEdit(self)
        self.edit.setFixedWidth(90)
        self.edit.setFixedHeight(M.CTRL_H)
        self.edit.setValidator(QIntValidator(int(pm.ISOLATED_SIZE_MAX_N_MIN),
                                             int(pm.ISOLATED_SIZE_MAX_N_MAX), self))
        self.edit.setToolTip(t("出现次数 ≤ 此值的画幅，视为加工产物剔除。"
                             "默认 %d，可选 %d~%d")
                             % (pm.DEFAULT_ISOLATED_SIZE_MAX_N,
                                pm.ISOLATED_SIZE_MAX_N_MIN,
                                pm.ISOLATED_SIZE_MAX_N_MAX))
        row.addWidget(self.edit)
        hint = Lbl(CaptionLabel,
                   t("默认 %d；可选 %d~%d（数值越大剔得越狠）")
                   % (pm.DEFAULT_ISOLATED_SIZE_MAX_N,
                      pm.ISOLATED_SIZE_MAX_N_MIN, pm.ISOLATED_SIZE_MAX_N_MAX), self)
        hint.setStyleSheet("color:%s;" % _HINT)
        row.addWidget(hint)
        row.addStretch(1)
        v.addLayout(row)

        # 段间分级（v3.1.57）：配置区 → 操作区（按钮行）12（= 行距 4 + 额外 8）
        v.addSpacing(M.GAP_SM)

        bar = QHBoxLayout()
        bar.setContentsMargins(0, 0, 0, 0)
        bar.setSpacing(M.GAP_SM)
        self.lb_err = Lbl(CaptionLabel, "", self)
        self.b_reset = PBtn(t("恢复默认"), parent=self)
        self.b_reset.setFixedHeight(M.CTRL_H)
        self.b_reset.clicked.connect(self._restore)
        self.b_save = PBtn(t("保存"), primary=True, parent=self)
        self.b_save.setFixedHeight(M.CTRL_H)
        self.b_save.clicked.connect(self._save)
        bar.addWidget(self.lb_err)
        bar.addStretch(1)
        bar.addWidget(self.b_reset)
        bar.addWidget(self.b_save)
        v.addLayout(bar)

        self.reload()

    def reload(self):
        self.edit.setText(str(pm.isolated_size_max_n()))

    def _restore(self):
        self.edit.setText(str(pm.DEFAULT_ISOLATED_SIZE_MAX_N))
        self._say(t("已填回默认值，点「保存」后生效"), ok=True)

    def _say(self, text, ok=False):
        self.lb_err.setStyleSheet("color:%s;background:transparent;"
                                  % (_HINT if ok else _ERR))
        self.lb_err.setText(text)

    def _save(self):
        txt = self.edit.text().strip()
        try:
            n = int(txt)
        except ValueError:
            self._say(t("请填整数（%d~%d）")
                      % (pm.ISOLATED_SIZE_MAX_N_MIN,
                         pm.ISOLATED_SIZE_MAX_N_MAX))
            return
        if not (pm.ISOLATED_SIZE_MAX_N_MIN <= n <= pm.ISOLATED_SIZE_MAX_N_MAX):
            self._say(t("超出范围：应在 %d ~ %d 之间")
                      % (pm.ISOLATED_SIZE_MAX_N_MIN,
                         pm.ISOLATED_SIZE_MAX_N_MAX))
            return
        if not pm.set_isolated_size_max_n(n):
            self._say(t("写入配置失败——配置目录不可写？"))
            return
        self.reload()
        self._say(t("已保存，所有项目共用（重新分组时生效）"), ok=True)


class AlignCard(CardWidget):
    """「处理默认值」分类的内容：**堆栈对齐参数**（v3.1.59）。

    五项全局共用（所有项目）：旋转上限 / 星点数上限 / 残差场局部修正 /
    对齐质量筛选 / 迭代精修。读取 / 写入都走 `project_model.screen` 的唯一出口
    （`pm.align_settings()` / `pm.set_align_settings()`），本页不自己解析配置。

    背景（LBN 576 实测）：旧默认「旋转上限 8°」对跨夜长焦距场旋不够（超限帧回退
    纯平移＝没校旋转）；「星点数 150」偏少、亮星分布不均时拟合有偏；全局相似
    变换校不掉「场旋在天区不同位置偏移不同」的位置相关残差（星点被抹开）。
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMaximumWidth(ScreenPresetCard.CARD_MAX_W)
        self._w_label = 132
        v = QVBoxLayout(self)
        v.setContentsMargins(*M.PAD_CARD)
        v.setSpacing(M.ROW_GAP)
        v.addWidget(Lbl(StrongBodyLabel, t("堆栈对齐参数"), self))

        note = Lbl(CaptionLabel,
                   t("对齐阶段怎么把每一帧对准参考帧。与具体项目无关，所有项目共用；"
                   "一键执行与堆栈页都按这里的设置运行。"), self)
        note.setWordWrap(True)
        note.setStyleSheet("color:%s;" % _HINT)
        v.addWidget(note)

        # 段间分级（v3.1.57）：说明 → 首个输入行 8（= 行距 4 + 额外 4）
        v.addSpacing(M.GAP_XS)

        # ---- 旋转上限（小数，LineEdit + QDoubleValidator，同 IsolatedSizeCard 模式）----
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(M.GAP_SM)
        lb = Lbl(BodyLabel, t("旋转上限"), self)
        lb.setFixedWidth(self._w_label)
        row.addWidget(lb)
        self.rot_edit = LineEdit(self)
        self.rot_edit.setFixedWidth(90)
        self.rot_edit.setFixedHeight(M.CTRL_H)
        _dv = QDoubleValidator(pm.ALIGN_MAX_ROT_MIN, pm.ALIGN_MAX_ROT_MAX, 1, self)
        _dv.setNotation(QDoubleValidator.StandardNotation)
        self.rot_edit.setValidator(_dv)
        self.rot_edit.setToolTip(t("单帧旋转超过这个角度就判「旋转异常」、回退纯平移。"
                                 "跨夜长焦距场旋大，默认 %g°；给到 %g° 以内容许更大的场旋。")
                                 % (pm.ALIGN_DEFAULTS["max_rot_deg"],
                                    pm.ALIGN_MAX_ROT_MAX))
        row.addWidget(self.rot_edit)
        hint = Lbl(CaptionLabel,
                   t("默认 %g°；可选 %g~%g°（越大越能校住大场旋，过大会把误匹配也当旋转接受）")
                   % (pm.ALIGN_DEFAULTS["max_rot_deg"],
                      pm.ALIGN_MAX_ROT_MIN, pm.ALIGN_MAX_ROT_MAX), self)
        hint.setStyleSheet("color:%s;" % _HINT)
        row.addWidget(hint)
        row.addStretch(1)
        v.addLayout(row)

        # ---- 星点数上限（整数 SpinBox）----
        self.lb_stars, self.stars_spin = self._spin_row(
            v, t("星点数上限"),
            t("每帧最多取多少颗最亮的星参与对齐。默认 %d；给得越多、星点在图上分布越均匀，"
            "拟合出的变换在边缘也越准（亮星集中在一侧时小值会有偏）。")
            % pm.ALIGN_DEFAULTS["max_stars"])
        self.stars_spin.setRange(int(pm.ALIGN_MAX_STARS_MIN),
                                 int(pm.ALIGN_MAX_STARS_MAX))
        hint2 = Lbl(CaptionLabel,
                    t("默认 %d；可选 %d~%d（越多越准也越慢）")
                    % (pm.ALIGN_DEFAULTS["max_stars"],
                       pm.ALIGN_MAX_STARS_MIN, pm.ALIGN_MAX_STARS_MAX), self)
        hint2.setStyleSheet("color:%s;" % _HINT)
        hint2.setContentsMargins(self._w_label + M.GAP_SM, 0, 0, 0)
        v.addWidget(hint2)

        # ---- 三个开关 ----
        self.sw_local = self._switch_row(
            v, t("残差场局部修正"),
            t("全局变换拟合后，用内点星的残差建一张位移图，对每一帧做局部微调。"
            "治「场旋在天区不同位置偏移不同」——星点不再被抹开（LBN 576 实测星点"
            "胖 18%% 的主因）。默认开。"))
        self.sw_quality = self._switch_row(
            v, t("对齐质量筛选"),
            t("堆栈前按对齐残差挑帧：残差明显大于中位水平的帧不进堆栈，"
            "避免个别脏帧把星点拖花。默认开。"))
        self.sw_refine = self._switch_row(
            v, t("迭代精修"),
            t("第一次拟合后再用内点星迭代一轮。引擎内部本就有精修，这一轮增益很小、"
            "每帧多花几毫秒；默认关，需要时再开。"))

        # ---- 成像质量两项（v3.1.66）：星点发胖的两个真凶 ----
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(M.GAP_SM)
        lb = Lbl(BodyLabel, t("重采样插值"), self)
        lb.setFixedWidth(self._w_label)
        row.addWidget(lb)
        self.warp_box = ComboBox(self)
        self.warp_box.setFixedWidth(160)
        self.warp_box.addItem(t("双线性（平滑，默认）"), userData="linear")
        self.warp_box.addItem(t("Lanczos4（锐，略慢）"), userData="lanczos4")
        self.warp_box.setToolTip(
            t("对齐时每帧都要重采样一次。双线性平滑、不会在亮星边缘锐出过冲暗点，"
            "但帧带一点旋转时会把星点固定加宽 0.19~0.21px；Lanczos4 更锐、几乎不加宽，"
            "代价是粗采样（每像素 >3″）时亮星边缘会出现黑点式过冲。"))
        row.addWidget(self.warp_box)
        hint_w = Lbl(CaptionLabel, t("默认双线性（星点边缘更干净）；嫌星点胖可切 Lanczos4"), self)
        hint_w.setStyleSheet("color:%s;" % _HINT)
        row.addWidget(hint_w)
        row.addStretch(1)
        v.addLayout(row)

        self.sw_debayer = self._switch_row(
            v, t("高质量去马赛克"),
            t("单通道拜耳原始帧转彩色时的插值算法。关闭＝OpenCV 双线性（平滑）：星点边缘"
            "不会出现黑点，代价是亮度星点被撑宽约 0.48px，R/B 比 G 还胖"
            "（LBN 576 实测 R 3.66 / G 3.18 / B 3.52）。"
            "开启＝Malvar-He-Cutler 5x5 核（更锐）：亮度只多 0.14px、三通道齐平，"
            "但在每像素 3~4 角秒的粗采样上会把亮星边缘叠出黑点。"
            "默认关；开启后每帧多约 0.3 秒。"))
        hint_d = Lbl(CaptionLabel,
                     t("默认关（平滑，星点边缘更干净）；星点偏胖时才开"), self)
        hint_d.setStyleSheet("color:%s;" % _HINT)
        hint_d.setContentsMargins(self._w_label + M.GAP_SM, 0, 0, 0)
        v.addWidget(hint_d)

        # 段间分级（v3.1.57）：配置区 → 操作区（按钮行）12（= 行距 4 + 额外 8）
        v.addSpacing(M.GAP_SM)

        bar = QHBoxLayout()
        bar.setContentsMargins(0, 0, 0, 0)
        bar.setSpacing(M.GAP_SM)
        self.lb_err = Lbl(CaptionLabel, "", self)
        self.b_reset = PBtn(t("恢复默认"), parent=self)
        self.b_reset.setFixedHeight(M.CTRL_H)
        self.b_reset.clicked.connect(self._restore)
        self.b_save = PBtn(t("保存"), primary=True, parent=self)
        self.b_save.setFixedHeight(M.CTRL_H)
        self.b_save.clicked.connect(self._save)
        bar.addWidget(self.lb_err)
        bar.addStretch(1)
        bar.addWidget(self.b_reset)
        bar.addWidget(self.b_save)
        v.addLayout(bar)

        self.reload()

    def _spin_row(self, parent_layout, label, tip):
        """整数输入行。返回 `(label, SpinBox)`。"""
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(M.GAP_SM)
        lb = Lbl(BodyLabel, label, self)
        lb.setFixedWidth(self._w_label)
        row.addWidget(lb)
        sp = SpinBox(self)
        sp.setFixedWidth(110)
        sp.setFixedHeight(M.CTRL_H)
        sp.setToolTip(tip)
        row.addWidget(sp)
        row.addStretch(1)
        parent_layout.addLayout(row)
        return lb, sp

    def _switch_row(self, parent_layout, label, tip):
        """开关行：标签 + SwitchButton（三处文本清空，同 ScreenPresetCard 老规矩）。"""
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(M.GAP_SM)
        lb = Lbl(BodyLabel, label, self)
        lb.setFixedWidth(self._w_label)
        row.addWidget(lb)
        sw = SwitchButton(self)
        sw.setText("")
        sw.setOnText("")
        sw.setOffText("")
        sw.setFixedSize(M.SW_W, M.GAP_XL)
        sw.setToolTip(tip)
        row.addWidget(sw)
        row.addStretch(1)
        parent_layout.addLayout(row)
        return sw

    def _set_warp_box(self, val):
        """按 userData 选中（v3.1.168 起选项顺序变了，不能再按下标写死）。"""
        idx = 0
        for i in range(self.warp_box.count()):
            if str(self.warp_box.itemData(i) or "") == str(val or ""):
                idx = i
                break
        self.warp_box.setCurrentIndex(idx)

    def reload(self):
        a = pm.align_settings()
        self.rot_edit.setText(("%g" % a["max_rot_deg"]))
        self.stars_spin.setValue(int(a["max_stars"]))
        self.sw_local.setChecked(bool(a["local_warp"]))
        self.sw_quality.setChecked(bool(a["quality_filter"]))
        self.sw_refine.setChecked(bool(a["refine"]))
        self.sw_debayer.setChecked(bool(a["demosaic_quality"]))
        self._set_warp_box(a["warp_interp"])

    def _restore(self):
        self.rot_edit.setText("%g" % pm.ALIGN_DEFAULTS["max_rot_deg"])
        self.stars_spin.setValue(int(pm.ALIGN_DEFAULTS["max_stars"]))
        self.sw_local.setChecked(bool(pm.ALIGN_DEFAULTS["local_warp"]))
        self.sw_quality.setChecked(bool(pm.ALIGN_DEFAULTS["quality_filter"]))
        self.sw_refine.setChecked(bool(pm.ALIGN_DEFAULTS["refine"]))
        self.sw_debayer.setChecked(bool(pm.ALIGN_DEFAULTS["demosaic_quality"]))
        self._set_warp_box(pm.ALIGN_DEFAULTS["warp_interp"])
        self._say(t("已填回默认值，点「保存」后生效"), ok=True)

    def _say(self, text, ok=False):
        self.lb_err.setStyleSheet("color:%s;background:transparent;"
                                  % (_HINT if ok else _ERR))
        self.lb_err.setText(text)

    def _save(self):
        txt = self.rot_edit.text().strip()
        try:
            rot = float(txt)
        except ValueError:
            self._say(t("旋转上限请填数字（%g~%g）")
                      % (pm.ALIGN_MAX_ROT_MIN, pm.ALIGN_MAX_ROT_MAX))
            return
        if not (pm.ALIGN_MAX_ROT_MIN <= rot <= pm.ALIGN_MAX_ROT_MAX):
            self._say(t("旋转上限超出范围：应在 %g ~ %g 之间")
                      % (pm.ALIGN_MAX_ROT_MIN, pm.ALIGN_MAX_ROT_MAX))
            return
        if not pm.set_align_settings(
                max_rot_deg=rot,
                max_stars=int(self.stars_spin.value()),
                local_warp=bool(self.sw_local.isChecked()),
                quality_filter=bool(self.sw_quality.isChecked()),
                refine=bool(self.sw_refine.isChecked()),
                demosaic_quality=bool(self.sw_debayer.isChecked()),
                warp_interp=str(self.warp_box.currentData()
                                or pm.ALIGN_DEFAULTS["warp_interp"])):
            self._say(t("写入配置失败——配置目录不可写？"))
            return
        self.reload()
        self._say(t("已保存，所有项目共用（下次堆栈生效）"), ok=True)


class PerfCard(CardWidget):
    """「性能」分类的内容：**并行档位 / 内存预算 / GPU 加速**（v3.1.11，v3.1.24 扩）。

    这几项原先长在「项目详情 → 处理」卡里（按项目存），但它们跟「哪颗星、哪几帧」
    毫无关系，只跟本机算力有关 —— 于是每建一个项目都要重设一遍，③堆栈页还有一份
    同名控件，同一件事三处存在。v3.1.11 起统一到这里：**所有项目共用**，一键执行
    也只读这一份（`project_model.screen.perf_settings()` 是唯一出口，本页不自己
    解析配置文件）。

    v3.1.24：新增「内存预算」档位（引擎口径「可用物理内存 − 预留 2048MB」再乘百分比，
    每次开跑时实时探测；v3.1.30 起默认 90%，上限按本机物理内存动态算、不再写死）与
    并行档位的「自定义进程数」第 4 档。
    内存预算直接影响叠加时分几条带跑 —— 带数少一半，堆栈那一段耗时差不多也少一半。
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMaximumWidth(ScreenPresetCard.CARD_MAX_W)
        self._w_label = 132
        v = QVBoxLayout(self)
        v.setContentsMargins(*M.PAD_CARD)
        v.setSpacing(M.ROW_GAP)
        v.addWidget(Lbl(StrongBodyLabel, t("性能"), self))

        note = Lbl(CaptionLabel,
                   t("堆栈时的并行档位、内存预算与 GPU 加速。这几项与具体项目无关，"
                   "所有项目共用；一键执行按这里的设置运行。"), self)
        note.setWordWrap(True)
        note.setStyleSheet("color:%s;" % _HINT)
        v.addWidget(note)

        # 段间分级（v3.1.57）：说明 → 首个设置行 8（= 行距 4 + 额外 4）
        v.addSpacing(M.GAP_XS)

        self.par_box = self._row(v, t("并行档位"), list(pm.PAR_VALUES.values()),
                                 t("每帧的读图与对齐解算怎么并行："
                                 "省电＝单进程；均衡＝物理核-1（推荐）；"
                                 "激进＝逻辑核-1（最快，占满 CPU）；"
                                 "自定义＝用下面一行填的进程数"))[1]
        # v3.1.24：第 4 档「自定义」——进程数自己填。引擎的 parallel_workers 一直支持，
        # 只是界面此前把它写死成 0（＝按档位自动）。只在选中该档时显示这一行。
        self.lb_workers, self.worker_spin = self._spin_row(
            v, t("进程数"), t("并行档位选「自定义」时生效：星点检测 / 对齐 / 分带叠加各起"
                         "多少个进程。留一两个核给系统更稳；超过逻辑核数没有意义。"))
        self.par_box.currentTextChanged.connect(lambda _t: self._sync_workers_row())

        self.mem_box = self._row(v, t("内存预算"), list(pm.MEM_PCT_VALUES.values()),
                                 t("叠加时分几条带跑，由「当前可用物理内存 − 预留 2GB」"
                                 "乘这个百分比决定。带数越少速度越快，代价是运行时占用"
                                 "的内存更多（每次开始堆栈时重新探测，不写死数值）。"))[1]
        self.mem_box.currentTextChanged.connect(lambda _t: self._sync_mem_note())
        self.lb_mem_note = Lbl(CaptionLabel, "", self)
        self.lb_mem_note.setWordWrap(True)
        self.lb_mem_note.setStyleSheet("color:%s;" % _HINT)
        self.lb_mem_note.setContentsMargins(self._w_label + M.GAP_SM, 0, 0, 0)
        v.addWidget(self.lb_mem_note)

        self.gpu_box = self._row(v, t("GPU 加速"), list(pm.GPU_VALUES.values()),
                                 t("CUDA 加速尚未开发：本程序当前没有一处计算跑在 GPU 上"
                                 "（与显卡型号无关），「自动」与「关闭」眼下效果相同；"
                                 "待到 CUDA 支持落地，选「自动」即会启用。"))[1]

        # 段间分级（v3.1.57）：配置区 → 操作区（按钮行）12（= 行距 4 + 额外 8）
        v.addSpacing(M.GAP_SM)

        bar = QHBoxLayout()
        bar.setContentsMargins(0, 0, 0, 0)
        bar.setSpacing(M.GAP_SM)
        self.lb_err = Lbl(CaptionLabel, "", self)
        self.b_reset = PBtn(t("恢复默认"), parent=self)
        self.b_reset.setFixedHeight(M.CTRL_H)
        self.b_reset.clicked.connect(self._restore)
        self.b_save = PBtn(t("保存"), primary=True, parent=self)
        self.b_save.setFixedHeight(M.CTRL_H)
        self.b_save.clicked.connect(self._save)
        bar.addWidget(self.lb_err)
        bar.addStretch(1)
        bar.addWidget(self.b_reset)
        bar.addWidget(self.b_save)
        v.addLayout(bar)

        self.reload()

    def _row(self, parent_layout, label, values, tip):
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(M.GAP_SM)
        lb = Lbl(BodyLabel, label, self)
        lb.setFixedWidth(self._w_label)
        row.addWidget(lb)
        box = ComboBox(self)
        box.addItems(list(values))
        box.setFixedWidth(220)
        box.setFixedHeight(M.CTRL_H)
        box.setToolTip(tip)
        row.addWidget(box)
        row.addStretch(1)
        parent_layout.addLayout(row)
        return lb, box

    def _spin_row(self, parent_layout, label, tip):
        """整数输入行（1..逻辑核）。返回 `(label, SpinBox)` 供联动显隐。"""
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(M.GAP_SM)
        lb = Lbl(BodyLabel, label, self)
        lb.setFixedWidth(self._w_label)
        row.addWidget(lb)
        sp = SpinBox(self)
        sp.setFixedWidth(220)
        sp.setFixedHeight(M.CTRL_H)
        sp.setToolTip(tip)
        row.addWidget(sp)
        row.addStretch(1)
        parent_layout.addLayout(row)
        return lb, sp

    # ------------------------------------------------------------------ #
    # 联动与提示
    # ------------------------------------------------------------------ #
    def _par_value(self):
        return {v: k for k, v in pm.PAR_VALUES.items()}.get(
            self.par_box.currentText(), pm.DEFAULT_PERF_PARALLEL)

    def _logical_cores(self):
        """逻辑核数（作为自定义进程数的上限）；引擎不可用时给 1。"""
        if ast is None:
            return 1
        try:
            return max(1, int(ast.logical_core_count()))
        except Exception:
            return 1

    def _default_workers(self):
        """「自定义」档的默认填值：物理核-1（= 均衡档的口径）。"""
        if ast is None:
            return max(1, self._logical_cores() - 1)
        try:
            return max(1, int(ast.physical_core_count()) - 1)
        except Exception:
            return max(1, self._logical_cores() - 1)

    def _sync_workers_row(self):
        """只有选中「自定义」档才显示进程数那一行；顺带把上限对到逻辑核数。"""
        lg = self._logical_cores()
        self.worker_spin.setRange(1, max(1, lg))
        custom = self._par_value() == "custom"
        self.lb_workers.setVisible(custom)
        self.worker_spin.setVisible(custom)

    def _sync_mem_note(self):
        """内存预算那一行下面：本机当前可用内存 → 该档位下的预计预算（只读探测）。"""
        pct = {v: k for k, v in pm.MEM_PCT_VALUES.items()}.get(
            self.mem_box.currentText(), pm.DEFAULT_PERF_MEM)
        frac = pm.mem_frac_of(pct)
        if ast is None:
            self.lb_mem_note.setText("")
            return
        try:
            avail = ast.available_memory_mb()
            budget = ast.auto_mem_budget_mb(avail_mb=avail, frac=frac)
        except Exception:
            self.lb_mem_note.setText("")
            return
        if not avail:
            self.lb_mem_note.setText(t("本机可用内存探测失败 —— 运行时自动回退保守值"))
            return
        pct_txt = ("%.0f%%" % (frac * 100)) if frac else (
            "%.0f%%" % (ast.MEM_AUTO_FRAC * 100))
        tail = ""
        try:
            _ceil = int(ast.mem_ceiling_mb())      # v1.31.0：上限按本机物理内存动态算
        except Exception:
            _ceil = budget
        if budget >= _ceil:
            tail = t("（已到本机上限）")
        self.lb_mem_note.setText(
            t("本机当前可用 %.1f GB，预留 %.1f GB 给系统 → 本次预算约 %.1f GB（取 %s）%s")
            % (avail / 1024.0, ast.MEM_RESERVE_MB / 1024.0, budget / 1024.0,
               pct_txt, tail))

    def reload(self):
        par, workers, mem, gpu = pm.perf_settings()
        self.par_box.setCurrentText(pm.PAR_VALUES[par])
        self.mem_box.setCurrentText(pm.MEM_PCT_VALUES[mem])
        self.gpu_box.setCurrentText(pm.GPU_VALUES[gpu])
        self.worker_spin.setValue(workers if workers > 0 else self._default_workers())
        self._sync_workers_row()
        self._sync_mem_note()

    def _restore(self):
        self.par_box.setCurrentText(pm.PAR_VALUES[pm.DEFAULT_PERF_PARALLEL])
        self.mem_box.setCurrentText(pm.MEM_PCT_VALUES[pm.DEFAULT_PERF_MEM])
        self.gpu_box.setCurrentText(pm.GPU_VALUES[pm.DEFAULT_PERF_GPU])
        self.worker_spin.setValue(self._default_workers())
        self._sync_workers_row()
        self._sync_mem_note()
        self._say(t("已填回默认值，点「保存」后生效"), ok=True)

    def _say(self, text, ok=False):
        self.lb_err.setStyleSheet("color:%s;background:transparent;"
                                  % (_HINT if ok else _ERR))
        self.lb_err.setText(text)

    def _save(self):
        par = self._par_value()
        workers = int(self.worker_spin.value()) if par == "custom" else 0
        mem = {v: k for k, v in pm.MEM_PCT_VALUES.items()}.get(
            self.mem_box.currentText(), pm.DEFAULT_PERF_MEM)
        gpu = {v: k for k, v in pm.GPU_VALUES.items()}.get(
            self.gpu_box.currentText(), pm.DEFAULT_PERF_GPU)
        if not pm.set_perf_settings(par, workers, mem, gpu):
            self._say(t("写入配置失败——配置目录不可写？"))
            return
        self.reload()
        self._say(t("已保存，所有项目共用（下次运行生效）"), ok=True)
