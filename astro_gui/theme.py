# -*- coding: utf-8 -*-
"""astro_gui.theme —— 深色主题落地、提示样式与分段控件几何修正。

（自原单文件 `astro_filter_gui_qt.py` 拆分而来；对外接口由包 `__init__` 再导出。）
"""
import traceback

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPalette
from PySide6.QtWidgets import QApplication, QWidget
from qfluentwidgets import SegmentedWidget, Theme, setTheme
from qfluentwidgets.common.color import autoFallbackThemeColor


class FlatSegmented(SegmentedWidget):
    """没有圆角底框的分段导航（v3.1.162，用户 2026-11-08：「这个框不好看」）。

    库自带的视觉有两层，叠起来就是截图里那个「把 ①②③ 整个圈起来」的框：

    ① QSS `SegmentedWidget { background: rgba(0,0,0,.1); border: 1px solid
       rgba(255,255,255,.08); border-radius: 6px }` —— 整块容器的底与边；
    ② `paintEvent` 里再给**当前项**画一块白色 15/255 的圆角高亮。

    两样都不要，只留文字 + 底部 16px 的青色指示条（用户认的就是那根线）。
    做法：追加一条同名选择器规则盖掉容器的底与边（同优先级、后出现 → 生效），
    再重写 `paintEvent` 只画指示条。**不整体替换 QSS**，子项（PivotItem）的
    间距 / 悬停 / 按下配色仍按库里的来。
    """

    _FLAT_QSS = ("SegmentedWidget, SegmentedToolWidget {\n"
                 "    background-color: transparent;\n"
                 "    border: none;\n"
                 "}\n")

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setStyleSheet(self.styleSheet() + self._FLAT_QSS)

    def paintEvent(self, e):
        QWidget.paintEvent(self, e)
        item = self.currentItem()
        if item is None:
            return
        painter = QPainter(self)
        painter.setRenderHints(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        painter.setBrush(autoFallbackThemeColor(self.lightIndicatorColor,
                                                self.darkIndicatorColor))
        # 与库里的算法一致（`slideAni.value()` 就是当前项的 x），只是不画那块底
        x = int(self.slideAni.value() + item.width() / 2 - 8)
        painter.drawRoundedRect(QRectF(x, self.height() - 3.5, 16, 3), 1.5, 1.5)


def _seg_clear(seg):
    """取消一个 SegmentedWidget 的选中高亮（v3.0.82）。

    qfluentwidgets 的 Pivot / SegmentedWidget **没有**公开的「取消选中」接口 ——
    setCurrentItem() 只接受 items 里已有的 key，传别的值直接 return。但它的
    paintEvent 第一句就是 `if not self.currentItem(): return`：**没有当前项就不画
    高亮**。于是把 `_currentRouteKey` 置空、再把每一项 setSelected(False)，视觉上
    就是「这段导航不高亮」。设置页独立成段后，靠它做两段互斥。
    """
    try:
        for _k, item in getattr(seg, "items", {}).items():
            item.setSelected(False)
        seg._currentRouteKey = None
        seg.update()
    except Exception:
        traceback.print_exc()


# ====================================================================== #
# 主窗口
# ====================================================================== #
def _dark_palette():
    """深色调色板（v3.0.97：**唯一出处**）。

    启动前预热（`prime_dark_theme`）与运行时刷新（`_apply_app_palette`）共用同一份
    取值，避免两处各写一套颜色后走偏。
    """
    pal = QPalette()
    window = QColor(32, 32, 32)
    text = QColor(240, 240, 240)
    pal.setColor(QPalette.Window, window)
    pal.setColor(QPalette.WindowText, text)
    pal.setColor(QPalette.Base, QColor(32, 32, 32))
    pal.setColor(QPalette.AlternateBase, window)
    pal.setColor(QPalette.Text, text)
    pal.setColor(QPalette.Button, QColor(45, 45, 45))
    pal.setColor(QPalette.ButtonText, text)
    pal.setColor(QPalette.ToolTipBase, QColor(32, 32, 32))
    pal.setColor(QPalette.ToolTipText, text)
    return pal


def _apply_tooltip_style(app, dark=True):
    """应用级 QToolTip 配色（v3.0.58 的实现，v3.0.97 抽到模块级以便启动前复用）。

    在 Windows 上 QToolTip 的底色由**系统主题**决定（实测 #ffffe1 淡黄），
    `QApplication.setPalette` 里设的 ToolTipBase 并不会被它采纳——于是深色界面里
    到处弹淡黄 / 白色的框。这里用应用级样式表一次性根治：所有 `setToolTip` 的控件
    都跟主题。**只设 QToolTip 这一个选择器**，不碰任何 Fluent 控件。
    """
    try:
        tip_bg = "#2b2b2b" if dark else "#fbfbfb"
        tip_fg = "#e6e6e6" if dark else "#1a1a1a"
        tip_bd = "#4e4e4e" if dark else "#c8c8c8"
        rule = ("QToolTip{background-color:%s;color:%s;"
                "border:1px solid %s;border-radius:4px;"
                "padding:5px 8px;}" % (tip_bg, tip_fg, tip_bd))
        # 幂等：可能被多次调用，先摘掉旧规则再挂新的，
        # 否则样式表里会逐次堆积同样的 QToolTip 段（实测重复 3 次）。
        old = app.styleSheet() or ""
        # ★★ v3.1.216：内容没变就**别调 setStyleSheet** —— 主窗口建好之后调一次，
        #    Qt 要把几千个控件重新 polish 一遍，实测单次 5 秒、启动时被调 2 次就是
        #    10 秒。启动前 `prime_dark_theme()` 已经设过同一条规则，这里直接跳过。
        if rule in old:
            return
        keep = "".join(
            seg + "}" for seg in old.split("}")
            if seg.strip() and "QToolTip{" not in seg)
        app.setStyleSheet(keep + rule)
    except Exception:
        traceback.print_exc()


def prime_dark_theme():
    """v3.0.97：在**造窗口之前**就把深色落地。

    这套控件库的出厂默认主题是**浅色**（不跟随系统）。此前我们是在 MainWindow
    把所有页面都造完之后才 `setTheme(DARK)`，于是：

    1. 所有控件先按浅色被 polish / 上样式表，之后才被改回来；
    2. Windows 11 上 `FluentWindow` 构造时按当时的 `isDarkTheme()`（＝浅色）调用
       `setMicaEffect()`，把窗口玻璃底设成**浅色**；而 mica 生效时窗口自己
       **不画底**（`_normalBackgroundColor()` 返回全透明），整块背景交给系统合成
       ——启动瞬间露出的就是那片浅色毛玻璃。

    在 QApplication 建好、任何 QWidget 存在之前先 `setTheme`，上面两条一次消掉：
    控件从第一帧起就是深色，mica 的首次落地也直接是深色。幂等，可重复调用。
    """
    try:
        setTheme(Theme.DARK)
    except Exception:
        traceback.print_exc()
    app = QApplication.instance()
    if app is None:
        return
    try:
        app.setPalette(_dark_palette())
    except Exception:
        traceback.print_exc()
    _apply_tooltip_style(app, True)
