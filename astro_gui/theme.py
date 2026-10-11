# -*- coding: utf-8 -*-
"""astro_gui.theme —— 深色主题落地、提示样式与分段控件几何修正。

（自原单文件 `astro_filter_gui_qt.py` 拆分而来；对外接口由包 `__init__` 再导出。）
"""
import traceback

from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication
from qfluentwidgets import Theme, setTheme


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
