# -*- coding: utf-8 -*-
"""astro_gui.styles —— 参数表结构、表格列定义、结果判定配色与委托绘制。

（自原单文件 `astro_filter_gui_qt.py` 拆分而来；对外接口由包 `__init__` 再导出。）
"""
from i18n import t  # i18n
from PySide6.QtCore import QRect, QSize, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QStyledItemDelegate
from qfluentwidgets import isDarkTheme

import os

from ._optional import pm


INT_PARAM_KEYS = ("min_stars", "min_star_area", "max_star_area",
                  "trail_downsample", "trail_votes", "trail_max_gap",
                  "fwhm_top_n")


def _preset_key_of(judge):
    """识别页的判据名 → 三档参数表里的键名。

    两者只差一对历史别名：识别页的「拉线检出 / 轨迹检出」在参数表里就叫
    elong / trail（不带 enable_ 前缀），另外五个都是 enable_ + 判据名。
    """
    eng = "enable_" + str(judge)
    if pm is not None and eng in pm.SCREEN_PARAM_KEYS:
        return eng
    return str(judge)


PARAM_GROUPS = [
    (t("星点检测"), [
        dict(judge="min_stars", switch=True, pkey="min_stars",
             label=t("最少星点数量"), default=30),
        dict(judge="fwhm_min", switch=True, pkey="fwhm_min",
             label=t("FWHM 下限 (px)"), default=1.5),
        dict(judge="fwhm_max", switch=True, pkey="fwhm_max",
             label=t("FWHM 上限 (px)"), default=6.0),
        # v2.12.0（引擎）：亮星口径的星点大小 —— 最亮 N 颗的 FWHM 中位，按**本批
        # 中位数 × 系数**判。全帧平均会被「检出了哪些星」带偏（噪声高→阈值高→
        # 只剩亮星），跨帧不可比；这一项与噪声的相关只有 −0.50，可比。
        # v2.14.0：亮星口径的**绝对上限**（默认这条为准）。
        # 相对口径的问题：中位由多数帧决定 —— 一组里多数是烂帧时，中位跟着烂，
        # 烂帧全按 1.0 倍「不算差」被放过，好帧反被牵连。
        # 绝对线是逐帧判：组里有几帧烂的、别的夜晚多糊，都与这一帧无关。
        dict(judge="fwhm_top_abs", switch=True, pkey="fwhm_top_abs",
             label=t("亮星 FWHM 绝对上限"), default=6.0,
             tip=t("取最亮的若干颗星算 FWHM 中位；超过这条绝对线就判这一帧 BAD。"
                 "逐帧判断，不受同组其他帧影响，各夜晚互不牵连。"
                 "⚠️ 绝对像素与像元尺度绑定，换设备/换像元要重新标这条线")),
        dict(judge="fwhm_top", switch=True, pkey="fwhm_top_factor",
             label=t("亮星 FWHM 倍数上限"), default=1.25,
             tip=t("相对口径：超过本批中位数的这个倍数就判 BAD。"
                 "默认关闭 —— 它的基准会被组里多数帧左右，差帧容易拖累好帧")),
        dict(pkey="fwhm_top_n", label=t("亮星取样数"), default=200,
             tip=t("上面那一项取最亮的多少颗星来算中位。星少的目标（<这个数）按实有颗数算")),
        # v3.1.110：这几项的默认值与「三档共用」口径见 pm.SCREEN_GLOBAL_DEFAULTS
        # （灵敏度 1.3 / 背景分位 99）。它们不分档位，改一次就对所有档位生效。
        dict(pkey="star_sigma", label=t("检出灵敏度 (σ)"), default=1.3, global_=True),
        dict(pkey="star_percentile", label=t("背景百分位"), default=99.0, global_=True),
        dict(pkey="min_star_area", label=t("最小面积"), default=6, global_=True),
        dict(pkey="max_star_area", label=t("最大面积"), default=2000, global_=True),
        # v3.1.145：星点重影占比上限，同样**不分档**（改一次全档生效）。
        dict(pkey="max_ghost_ratio", label=t("星点重影占比上限"), default=0.12,
             global_=True,
             tip=t("成对星点（一颗星多出一个拷贝）占总星点数的比例上限，超过即判 BAD。"
                 "正常帧实测 0~1.6%，整幅重影帧约 24%")),
    ]),
    (t("曝光与拉线"), [
        dict(pkey="sat_level", label=t("饱和判定线"), default=0.95),
        dict(judge="sat", switch=True, pkey="max_sat_ratio",
             label=t("过曝占比上限"), default=0.0005),
        dict(pkey="elongated_ratio", label=t("拉线形状比"), default=2.2),
        dict(pkey="small_elongated_ratio", label=t("小星点拉线形状比"), default=1.6),
        # v3.1.146（引擎 v2.11.3）：大星的圆形光晕会稀释拖尾，形状比随面积系统性
        # 下降，所以面积>=100 的大星单独用更低的门槛，否则中等偏大的拖尾星全漏判。
        dict(pkey="big_elongated_ratio", label=t("大星拉线形状比"), default=1.8),
        dict(judge="elong", switch=True, pkey="max_elongated_ratio",
             label=t("拉线占比上限"), default=0.05),
    ]),
    (t("轨迹与天光"), [
        dict(judge="trail", switch=True, label=t("轨迹检出（卫星/流星/飞机线）")),
        dict(judge="trail", pkey="trail_pix_sigma", label=t("轨迹选点阈值 (σ)"), default=2.5),
        dict(judge="trail", pkey="trail_min_line_frac",
             label=t("轨迹最短长度"), default=0.35,
             # v3.1.65：原标签「轨迹最短长度(对角比)」宽 130px，是参数栏里最长的
             # 带输入框标签；左侧栏目测净可用约 268px，148 + 130 就超了 → 括号里的
             # 解释改挂悬停，标签本身收短，输入框不再被压。
             tip=t("相对画面对角线的长度比：0.35 ＝ 轨迹至少要跨过对角线的 35%")),
        dict(judge="trail", pkey="trail_sig_frac", label=t("轨迹显著占比下限"), default=0.50),
        dict(judge="trail", pkey="trail_sig_mean", label=t("轨迹沿线均值(σ)"), default=1.2),
        dict(judge="trail", pkey="trail_downsample", label=t("轨迹降采样倍数"), default=2),
        dict(judge="trail", pkey="trail_votes", label=t("轨迹 Hough 票数"), default=100),
        dict(judge="trail", pkey="trail_max_gap", label=t("轨迹最大断裂 (px)"), default=60),
        dict(judge="sky", switch=True, pkey="max_sky_bg", label=t("背景天光上限"), default=0.30),
    ]),
    # v3.1.25：背景光害三判据。水位 / 坡度是「相对本批全体帧中位数的倍数」，方向性
    # 是绝对值（越大越杂乱，且仅当坡度也超标时才参与判定）。
    (t("背景光害"), [
        dict(judge="water", switch=True, pkey="max_water",
             label=t("水位倍数上限"), default=1.60),
        dict(judge="grad", switch=True, pkey="max_grad",
             label=t("坡度倍数上限"), default=1.50),
        dict(judge="lin", switch=True, pkey="max_lin",
             label=t("方向性上限"), default=0.22),
    ]),
]

def _worker_choices():
    """并行进程下拉项：`自动` + 1..逻辑核数（按本机核数生成）。

    v3.1.167（用户反馈：24 / 36 核的机器也只有 12 个进程可选）：原先写死
    `("自动","1","2","3","4","6","8","12")`，大机器的手动档直接被 12 封顶。
    改成按本机逻辑核数生成，本机几核就能选到几。
    """
    try:
        n = max(1, int(os.cpu_count() or 1))
    except Exception:
        n = 1
    return (t("自动"),) + tuple(str(i) for i in range(1, n + 1))


WORKER_VALUES = _worker_choices()
TABLE_COLS = ("file", "verdict", "n_stars", "fwhm", "fwhm_top", "elong", "sat",
              "satellite", "airplane", "sky", "water", "grad", "lin", "issues")
HEADERS = {"file": t("文件"), "verdict": t("判定"), "n_stars": t("星点数"), "fwhm": "FWHM",
           "fwhm_top": t("亮星FWHM"),
           "elong": t("拉线数"), "sat": t("过曝%"), "satellite": t("卫星"), "airplane": t("飞机"),
           "sky": t("天光"), "water": t("水位"), "grad": t("不均衡"), "lin": t("方向性"),
           "issues": t("原因")}

# v3.1.25：列 → 管它的判据开关（参数表键名；拉线 / 轨迹在表里就叫 elong / trail）。
# 用于「未启用的判据不显示那一列」——筛选页的表格列太多，全显示会挤到看不清。
# 常显列（文件 / 判定 / 原因）不在此表：它们没有开关可挂。
# 一个列可由多个开关共同决定（FWHM 上下限任一开着就显示；卫星 / 飞机同属轨迹）。
COL_JUDGE_KEYS = {
    "n_stars": ("enable_min_stars",),
    "fwhm": ("enable_fwhm_min", "enable_fwhm_max"),
    # v2.12.0：亮星口径单独一列（它跟平均/中位不是一个量级，不能混在同一列）
    "fwhm_top": ("enable_fwhm_top_abs", "enable_fwhm_top"),
    "elong": ("elong",),
    "sat": ("enable_sat",),
    "satellite": ("trail",),
    "airplane": ("trail",),
    "sky": ("enable_sky",),
    "water": ("enable_water",),
    "grad": ("enable_grad",),
    "lin": ("enable_lin",),
}

# 左对齐的列（文件名 / 原因这类文本列）；其余列居中。
# v3.1.25：以前是按写死的列号判（`c not in (0, 9)`），中间插一列就错位 —— 现按列名。
LEFT_ALIGN_COLS = frozenset(("file", "issues"))

# v3.1.25：筛选页左栏宽度的合理区间 —— **存与取都钳到这里**。
# 缘由：此前存/取只判「> 100」，而窗口被挤窄时左栏恰好被压到它的最小宽度（旧版
# 135px，比它自己的参数标签还窄），那个坏值被写进 config，"下次启动又按 136 摆"
# → 左栏永远宽不起来的死循环（用户实测到的 sash=136）。
FILTER_SASH_MIN = 240
FILTER_SASH_MAX = 560


def col_widths():
    return {"file": 300, "issues": 220, "verdict": 60, "n_stars": 70, "fwhm": 76,
            "fwhm_top": 88,
            "elong": 70, "sat": 70, "satellite": 58, "airplane": 58, "sky": 58,
            "water": 64, "grad": 66, "lin": 66}


# ====================================================================== #
# 判定徽章配色（v3.0.9）
#   行底一律中性深灰（与 Fluent 深色同系），把视觉重心全部让给 BAD：
#   BAD = 全表唯一的「实心红块 + 白字」，OK / ERROR 只描边不铺底。
#   色值取自 Fluent 官方语义色 common/color.py FluentSystemColor 的深色档
#   （成功 #6ccb5f / 危险 #ff99a4 / 实心危险 #c42b1c），与整体风格同源。
# ====================================================================== #
BADGE_BAD_BG = "#c42b1c"     # BAD 徽章实心底（与行底对比度 2.36）
BADGE_BAD_TX = "#ffffff"     # 徽章白字（对比度 5.66）
BADGE_OK_TX = "#6ccb5f"      # OK 描边 + 文字同色（对比度 6.60）
BADGE_ERR_TX = "#b0b0b0"
BADGE_ERR_BD = "#8a8a8a"
BAD_ROW_TX = "#ff99a4"       # BAD 行文件名文字色，便于横向扫视定位废帧
ZEBRA_ODD = ("#2b2b2b", "#ffffff")    # (深色, 浅色) 斑马纹 —— 去掉旧版深蓝调
ZEBRA_EVEN = ("#2f2f2f", "#f5f7fb")
TEXT_NORMAL = ("#d5d5d5", "#1b1b1b")


def verdict_tint(kind):
    """判定 → (徽章底色, 文字色, 描边色)。底色为 None 表示只描边、不铺底。"""
    k = str(kind or "").strip().upper()
    if k == "OK":
        return (None, BADGE_OK_TX, BADGE_OK_TX)
    if k == "BAD":
        return (BADGE_BAD_BG, BADGE_BAD_TX, None)
    if k == "ERROR":
        return (None, BADGE_ERR_TX, BADGE_ERR_BD)
    return (None, TEXT_NORMAL[0] if isDarkTheme() else TEXT_NORMAL[1], None)


class VerdictDelegate(QStyledItemDelegate):
    """判定列徽章：BAD 实心红块 + 白字加粗，OK / ERROR 描边 + 同色字。

    v3.0.9：旧实现只给判定格 setBackground，BAD 底色与深蓝斑马纹的对比度仅
    1.13，且其余 9 列不染色，横向扫视时几乎看不出废帧；而斑马纹沿用的是 Tk
    老版的深蓝色板（#13233c / #182c49），放在 Fluent 中性深灰界面里发蓝、不搭。
    改为中性行底 + 徽章后，BAD 的块面对比度 2.36（约 2 倍），配色也与主题同源。
    """

    def paint(self, painter, option, index):
        txt = str(index.data(Qt.DisplayRole) or "").strip().upper()
        bg, fg, border = verdict_tint(txt)
        r = option.rect
        bw = max(24, min(46, r.width() - 8))
        bh = max(14, min(20, r.height() - 8))
        rect = QRect(r.left() + (r.width() - bw) // 2,
                     r.top() + (r.height() - bh) // 2, bw, bh)
        p = painter
        p.save()
        p.setRenderHint(QPainter.Antialiasing, True)
        if bg:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(bg))
            p.drawRoundedRect(rect, bh / 2.0, bh / 2.0)
        elif border:
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(border), 1))
            p.drawRoundedRect(rect, bh / 2.0, bh / 2.0)
        f = QFont(option.font)
        f.setBold(bool(bg))          # 只有实心徽章（BAD）加粗
        p.setFont(f)
        p.setPen(QColor(fg))
        p.drawText(rect, Qt.AlignCenter, txt)
        p.restore()

    def sizeHint(self, option, index):
        return QSize(46, 26)
