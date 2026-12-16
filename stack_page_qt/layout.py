# -*- coding: utf-8 -*-
"""stack_page_qt.layout —— 左栏文字映射、尺寸常量与左栏最小宽度策略。

（自原单文件 `stack_page_qt.py` 拆分而来；对外接口由包 `__init__` 再导出。）
"""
from i18n import t  # i18n
from PySide6.QtWidgets import QSizePolicy


OUT_SW_TEXT = t("自定义输出目录")
FITS_SW_TEXT = t("堆栈成品 FITS（32 + 16 位）")
PNG_SW_TEXT = t("PNG 预览（界面内可看）")
REP_SW_TEXT = t("对齐报告 CSV")
CLEAN_SW_TEXT = t("运行结束后清理过程文件")

# ====================================================================== #
# v3.0.5：左栏（参数区）宽度策略
# ====================================================================== #
# 统一口径：一行 = [标签（左对齐固定宽）] + [控件（紧随其后）] + [行尾留白]。
# 控件宽度一律按「字体宽度 x 字符数」与「左栏当前可用宽度」推算，不硬编码像素：
# 下拉框 / 短输入框按内容所需定宽（不拉满整栏、不顶到最右），路径输入框在同行剩余
# 空间内自适应并封顶；左栏被拖窄时同步收缩，放不下的文字靠悬停提示看全。
LEFT_CONTENT_PAD = 56      # 左栏可用内容宽度的固定损耗（滚动条 + 承载件 + 卡片边距 + 余量）
VIEW_CONTENT_PAD = 40      # 滚动视口内可用内容宽度的固定损耗（承载件 + 卡片边距 + 余量）
LABEL_W_MIN = 68           # 标签列宽下限
LABEL_W_CAP = 132          # 标签列宽上限（超出部分靠悬停提示看全）
CTRL_GAP = 8               # 标签与控件、行内控件之间的水平间距
ROW_GAP = 8                # 同行其它控件的占位间距（与布局 spacing 一致）
TEXT_PAD = 44              # 下拉 / 输入框内容两侧留白（下拉箭头 + 内边距）
CTRL_W_MIN = 64            # 控件宽度下限
FLEX_W_MIN = 24            # 伸缩控件（路径输入框）可收缩到的下限


def _left_min_panel_width(fm):
    """左栏最小宽度：按字体推算（分栏手柄拖到最窄也放得下「标签 + 控件」）。"""
    return int(LEFT_CONTENT_PAD + LABEL_W_CAP + CTRL_GAP +
               fm.horizontalAdvance("0") * 16)


class _LeftWidthPolicy:
    """左栏参数区宽度策略（v3.0.5）：按字体与左栏可用宽度推算控件宽度上限。

    label() 登记标签，统一为「左对齐固定宽」，使各行标签对齐；
    fit()   登记定宽控件（下拉框 / 短输入框），按内容定宽并随左栏收缩；
    flex()  登记伸缩控件（路径输入框），在同行剩余空间内自适应并封顶；
    apply(avail) 在左栏可用内容宽度变化时（首建 / 分栏拖动 / 窗口缩放）重新推算。
    """

    def __init__(self):
        self._labels = []
        self._items = []
        self.label_w = LABEL_W_MIN

    # ---- 登记 ---- #
    def label(self, lb):
        self._labels.append(lb)
        return lb

    def fit(self, widget, texts=None, chars=None, ratio=0.9, label=None, reserve=()):
        self._items.append({"w": widget, "texts": texts, "chars": chars,
                            "ratio": float(ratio), "label": label,
                            "reserve": list(reserve), "flex": False})
        return widget

    def flex(self, widget, chars=16, ratio=0.8, label=None, reserve=()):
        self._items.append({"w": widget, "texts": None, "chars": chars,
                            "ratio": float(ratio), "label": label,
                            "reserve": list(reserve), "flex": True})
        widget.setSizePolicy(QSizePolicy.Expanding, widget.sizePolicy().verticalPolicy())
        widget.setMinimumWidth(FLEX_W_MIN)
        return widget

    # ---- 应用 ---- #
    def apply(self, avail):
        """按左栏可用内容宽度重算标签列宽与各控件宽度上限。"""
        avail = max(180, int(avail))
        # 1) 标签列：取最长标签所需宽度并封顶，全页统一宽度（左对齐、各行标签对齐）
        need = LABEL_W_MIN
        for lb in self._labels:
            try:
                need = max(need, int(lb.sizeHint().width()))
            except Exception:
                continue
        self.label_w = int(min(LABEL_W_CAP, max(LABEL_W_MIN, need)))
        for lb in self._labels:
            lb.setFixedWidth(self.label_w)
            try:
                text_w = lb.fontMetrics().horizontalAdvance(lb.text())
            except Exception:
                text_w = 0
            # 标签被限宽后可能显示不全：悬停给出完整文字
            lb.setToolTip(lb.text() if text_w > self.label_w - 4 else "")
        # 2) 各控件：先扣掉标签列与同行其它控件，再按内容所需与宽度比例封顶
        for it in self._items:
            w = it["w"]
            try:
                fm = w.fontMetrics()
                cw = max(1, fm.horizontalAdvance("0"))
                base = avail - (self.label_w + CTRL_GAP if it["label"] is not None else 0)
                for other in it["reserve"]:
                    base -= other.sizeHint().width() + ROW_GAP
                base = max(0, int(base))
                if it["texts"]:
                    need_w = max(fm.horizontalAdvance(str(t)) for t in it["texts"]) + TEXT_PAD
                elif it["chars"]:
                    need_w = cw * int(it["chars"]) + TEXT_PAD
                else:
                    need_w = cw * 16 + TEXT_PAD
                cap = max(CTRL_W_MIN, min(int(need_w), int(avail * it["ratio"])))
                if it["flex"]:
                    # 伸缩控件：只设上限（宽度由布局在剩余空间内分配），窄栏时允许收缩
                    limit = min(cap, base) if base >= CTRL_W_MIN else cap
                    w.setMaximumWidth(int(max(CTRL_W_MIN, limit)))
                else:
                    # 定宽控件：宽度 = 内容所需与可用宽度较小值，紧随标签之后
                    w.setFixedWidth(int(max(CTRL_W_MIN, min(cap, base))))
            except Exception:
                continue
