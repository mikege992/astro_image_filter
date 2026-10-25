# -*- coding: utf-8 -*-
"""画布模块的配色唯一出处 —— 深色调色板 + 浮层（右键菜单）样式。

为什么需要这个文件（v0.9.36）
----------------------------
v0.9.35 加的两个右键菜单**忘了上色**，深色画布上弹出来的是系统默认的浅色菜单。
根因不是"漏写了一句 QSS"，而是画布模块一直没有**调色板出口**：色值散落在
`node_item.py` / `run_bar.py` / `toolbox_panel.py` / `param_widgets.py` 各自的
文件顶部，新加一个弹层时没有"唯一该抄的那一份"，于是走了 Windows 的默认浅色。

主程序早就解决了这件事（`astro_gui/theme.py` 的 `_dark_palette()` +
`_apply_tooltip_style()`）；画布**独立运行**时没接这套，所以只有画布里的原生
弹层是亮的。本文件把这套搬过来，并且只此一份。

三件事
------
    dark_palette()        深色调色板（取值与主程序 `_dark_palette()` 逐项一致）
    apply_dark_palette()  装到 QApplication（幂等）+ 应用级 QToolTip
    style_menu(menu)      给右键菜单上样式 —— **所有 QMenu 都必须过这一道**

为什么菜单要"调色板 + QSS"两件套
--------------------------------
QMenu 在 Qt 里是**原生绘制**的：勾选标记、子菜单小三角都由 QStyle 画，
颜色取自 `QPalette.WindowText`。只写 QSS 而不改调色板，勾和三角会按**浅色**
调色板取到深色 → 深底上看不见（这正是 `toolbox_panel.py` 里 `::branch` 踩过的坑）。
所以本文件**不碰 `QMenu::indicator` / `::right-arrow`**，把它们交给 QStyle，
由深色调色板决定颜色；QSS 只管底、边、圆角、行高、悬停色。

与其它文件的关系
----------------
- `ui/canvas_view.py` 的两个右键菜单调 `style_menu()`；
- `main.py::_main()` 独立运行时调 `apply_dark_palette()`；
- 将来任何新弹层（下拉、提示框）一律从这里取色，**别再各写一份常量**。
"""

import traceback

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

# --------------------------------------------------------------------------- #
# 色板 —— 与主程序 `astro_gui/theme.py::_dark_palette()` 逐项一致
# --------------------------------------------------------------------------- #
WINDOW = "#202020"        # 窗口 / 弹层底（主程序同值）
TEXT = "#f0f0f0"          # 主文字（主程序同值）
BUTTON = "#2d2d2d"        # 按钮面（主程序同值）
DISABLED = "#6a6a6a"      # 禁用态（与 node_item.TEXT_FAINT 同口径）
PLACEHOLDER = "#6a6a6a"

# --------------------------------------------------------------------------- #
# 浮层（右键菜单）专用色 —— 都在项目既有色板里挑，不新造颜色
# --------------------------------------------------------------------------- #
MENU_BG = "#2b2b2b"       # 菜单底：比窗口(#202020)亮一档，浮起来才看得出是浮层
                          # （与主程序 QToolTip 的 #2b2b2b 同值 —— 同为浮层）
MENU_BORDER = "#4a4a4a"   # 边框：与节点边框同值
MENU_TEXT = "#e6e6e6"     # 文字：与 param_widgets.TEXT_COLOR 同值
MENU_DIM = "#9a9a9a"      # 次要文字（菜单顶部标题行）
MENU_SEP = "#3a3a3a"      # 分隔线：与 run_bar.BORDER 同值
MENU_HOVER = "rgba(255, 255, 255, 0.07)"     # 悬停：与 toolbox.TREE_HOVER 同值
MENU_PRESSED = "rgba(96, 205, 255, 0.22)"    # 按下/强调：与 toolbox.TREE_SEL 同值
ACCENT = "#4a9eff"        # 强调（勾、高亮兜底）：全项目同一个蓝
WHITE = "#ffffff"

# --------------------------------------------------------------------------- #
# 参数控件色 —— `widgets/param_widgets.py` 与 `widgets/curve_editor.py` 共用
# （原先两处各写一份，现在收到这里；改色只改这一块）
# --------------------------------------------------------------------------- #
PARAM_TEXT = "#e6e6e6"         # 参数值文字
PARAM_DIM = "#9a9a9a"          # 参数标签 / 次要文字
PARAM_EDIT_BG = "#2f2f2f"      # 输入控件底
PARAM_EDIT_BORDER = "#3f3f3f"  # 输入控件边框

# 8pt 栅格口径（与 run_bar 的 GAP_* / param_widgets 的 ROW_H 同源）
MENU_RADIUS = 4           # 圆角：与控件同口径（节点是 8，浮层用小一号）
MENU_PAD = 4              # 菜单内边距
ITEM_H = 28               # 菜单行高（与执行条按钮 CTRL_H 同值）
ITEM_PAD_L = 24           # 左侧图标/勾位（24 = 3×8）
ITEM_PAD_R = 20           # 右侧小三角的让位


def dark_palette():
    """深色调色板（**唯一出处**）。

    前七个取值与主程序 `_dark_palette()` 字节级一致；后面几条是主程序那份没设、
    但**原生菜单需要**的（菜单悬停/勾选用 Highlight，禁用项要压暗）。
    """
    pal = QPalette()
    window = QColor(WINDOW)
    text = QColor(TEXT)

    pal.setColor(QPalette.Window, window)
    pal.setColor(QPalette.WindowText, text)
    pal.setColor(QPalette.Base, window)
    pal.setColor(QPalette.AlternateBase, window)
    pal.setColor(QPalette.Text, text)
    pal.setColor(QPalette.Button, QColor(BUTTON))
    pal.setColor(QPalette.ButtonText, text)

    # 菜单的选中/勾选用 Highlight —— 主程序那份没设，深色下会回落到系统默认浅蓝
    pal.setColor(QPalette.Highlight, QColor(ACCENT))
    pal.setColor(QPalette.HighlightedText, QColor(WHITE))
    pal.setColor(QPalette.Link, QColor(ACCENT))
    pal.setColor(QPalette.PlaceholderText, QColor(PLACEHOLDER))

    # 禁用态：下拉项的灰字、不可点的菜单项都走这里
    dim = QColor(DISABLED)
    for role in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText):
        pal.setColor(QPalette.Disabled, role, dim)
    return pal


def _apply_tooltip_style(app):
    """应用级 QToolTip 配色（与主程序 `_apply_tooltip_style` 同规则）。

    为什么要绕开调色板：Windows 上 QToolTip 的底色由**系统主题**决定
    （实测 #ffffe1 淡黄），`setPalette` 里的 ToolTipBase 不被采纳 —— 深色界面里
    到处弹淡黄框。只能用应用级样式表钉死。
    """
    rule = ("QToolTip{background-color:%s;color:%s;"
            "border:1px solid %s;border-radius:4px;"
            "padding:5px 8px;}"
            % (MENU_BG, MENU_TEXT, "#4e4e4e"))
    # 幂等：可能被多次调用。摘掉旧的 QToolTip 段再挂新的，其余应用级规则原样保留
    # （画布被主程序集成时，主程序也往应用级样式表里写东西，不能整段冲掉）。
    old = app.styleSheet() or ""
    keep = "".join(seg + "}" for seg in old.split("}") if "QToolTip{" not in seg)
    app.setStyleSheet(keep + rule)


def apply_dark_palette(app=None):
    """把深色落地到 QApplication（幂等）。独立运行画布时在造窗口前调一次。

    ⚠️ 只该由 `canvas_module/main.py::_main()`（独立运行）调用。被主程序集成时
    调色板由主程序管（`MainWindow._apply_app_palette`），不要再抢。
    """
    app = app or QApplication.instance()
    if app is None:
        return None
    try:
        app.setPalette(dark_palette())
        _apply_tooltip_style(app)
    except Exception:
        traceback.print_exc()
    return app


# --------------------------------------------------------------------------- #
# 浮层（右键菜单）样式
# --------------------------------------------------------------------------- #
# ⚠️ **故意不写 `QMenu::indicator` 与 `QMenu::right-arrow`**：
#    这两个子控件一旦在 QSS 里出现（哪怕只写尺寸、不写 image），Qt 就改用
#    "样式表模式"绘制 —— 没给图片就是一片空白，勾选标记和子菜单小三角会**消失**
#    （`toolbox_panel.py` 的 `::branch` 踩过一模一样的坑）。
#    交给 QStyle 画、颜色由上面的深色调色板决定，深底上一样清楚。
MENU_QSS = """
QMenu {
    background-color: %(bg)s;
    border: 1px solid %(bd)s;
    border-radius: %(r)dpx;
    padding: %(pad)dpx;
    color: %(text)s;
}
QMenu::item {
    background-color: transparent;
    color: %(text)s;
    padding: 0px %(pr)dpx 0px %(pl)dpx;
    min-height: %(h)dpx;
    border-radius: 3px;
}
QMenu::item:selected {
    background-color: %(hover)s;
    color: %(text)s;
}
QMenu::item:pressed {
    background-color: %(press)s;
    color: %(text)s;
}
/* 禁用项 + 菜单顶部那一行标题（标题就是一个 disabled 的普通 action）
   ⚠️ 必须**重写一遍** padding / min-height：QSS 里 `:disabled` 是独立选择器，
   不继承上面 `QMenu::item` 的取值 —— 只写 color 的话标题会比正常项左移 10px
   （v0.9.36 实测：标题从 x=14 起，正文从 x=24 起，一眼就看出没对齐）。 */
QMenu::item:disabled {
    color: %(dim)s;
    background-color: transparent;
    padding: 0px %(pr)dpx 0px %(pl)dpx;
    min-height: %(h)dpx;
}
QMenu::separator {
    height: 1px;
    background-color: %(sep)s;
    margin: %(pad)dpx 8px;
}
""" % {"bg": MENU_BG, "bd": MENU_BORDER, "text": MENU_TEXT, "dim": MENU_DIM,
       "sep": MENU_SEP, "hover": MENU_HOVER, "press": MENU_PRESSED,
       "r": MENU_RADIUS, "pad": MENU_PAD, "h": ITEM_H,
       "pl": ITEM_PAD_L, "pr": ITEM_PAD_R}

# ⚠️ **别用 `QMenu.addSection()` 做标题行**：Qt 内部把它造成一个
#    `setSeparator(True)` 的 action，于是被上面 `QMenu::separator` 这条 1px 规则
#    接管 —— 文字整行消失，只剩一条几乎看不见的细线（v0.9.36 实测踩到）。
#    要"标题"就用一个 `setEnabled(False)` 的普通 action，走 `::item:disabled`
#    的暗色，长得正是标题的样子（`canvas_view._show_node_menu` 就是这么做的）。


def style_menu(menu, _depth=0):
    """给一个 QMenu 上统一配色。**所有菜单在 `exec()` 之前必须调一次**。

    会顺带处理已经挂上去的子菜单：颜色（QSS）本来就会沿控件树传下去，但
    `WA_TranslucentBackground` 是**每个窗口各自**的属性，不传 —— 只设父菜单的话
    二级菜单的四角会露出黑直角。所以这里递归一遍。

    调用时机：整棵菜单树造完之后（`addMenu` / `_fill_insert_menu` 都做完）、
    `exec()` 之前。
    """
    if menu is None or _depth > 8:
        return None
    menu.setStyleSheet(MENU_QSS)
    # QMenu 是顶层 popup 窗口，圆角要靠它自己画透明底才圆得出来；
    # 不设这一项的话四角会露出背后窗口的直角（Windows 上呈黑色小方角）。
    menu.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
    for act in menu.actions():
        sub = act.menu()
        if sub is not None:
            style_menu(sub, _depth + 1)
    return menu
