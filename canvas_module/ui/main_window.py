# -*- coding: utf-8 -*-
"""无限画布 —— 独立运行时的窗口外壳（开发调试用）。

职责（只做一件事）
------------------
提供一个能单独打开的窗口，把 `CanvasPage`（工具箱 + 画布）放进中心，
底部显示操作提示。

这个文件**只在独立运行 `python canvas_module/main.py` 时用到**；被主程序集成
成第四个导航页时走的是 `main.py` 里的 `CanvasPage`，与本文件无关。
保留它的价值：开发画布功能时不必每次启动主程序、点三次导航才看到效果。

与其它文件的关系
----------------
- 被 `main.py` 的 `_main()` 导入；
- 内部创建 `canvas_module.main.CanvasPage`（因此工具箱与画布都在里面）。
"""

from PySide6.QtWidgets import QLabel, QMainWindow, QStatusBar

# 底部提示条配色（深色，与画布 / 执行条一致）。
# ⚠️ 状态栏**必须**自己上深色：`QStatusBar` 是原生控件，深色主题下 Windows 给的
# 默认底色仍是浅色（实测 `#f0f0f0`），会在窗口最底部露出**一整条白边**
# ——这正是 v0.9.0 用户截图里最明显的那道白。
STATUS_BG = "#2a2a2a"
STATUS_TEXT = "#9a9a9a"

HINT_TEXT = ("工具箱拖节点到画布 ｜ 从**输出端口**拖到输入端口连线 ｜ "
             "点连线选中、Delete 删除 ｜ 滚轮缩放 ｜ 右键 / 中键 / 空格+左键平移 ｜ "
             "F 适应视图 ｜ 0 重置视图 ｜ Esc 取消拉线")


class CanvasMainWindow(QMainWindow):
    """独立运行窗口：标题栏 + 画布页 + 底部提示条。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("无限画布 · 后期处理（开发预览）")
        self.resize(1280, 800)
        # 窗口本身也铺深色：页面与服务栏之间万一有缝，透出来的也是深色不是白。
        self.setStyleSheet("QMainWindow { background: %s; }" % STATUS_BG)

        # 延迟导入：CanvasPage 会反向 import canvas_module.main，
        # 放在模块顶层会形成循环导入。
        from canvas_module.main import CanvasPage
        self.page = CanvasPage(self)
        self.setCentralWidget(self.page)

        bar = QStatusBar(self)
        bar.setObjectName("canvasStatusBar")
        bar.setStyleSheet(
            "QStatusBar#canvasStatusBar { background: %s; color: %s; }"
            "QStatusBar#canvasStatusBar::item { border: none; }"
            % (STATUS_BG, STATUS_TEXT))
        lb = QLabel(HINT_TEXT, bar)
        lb.setStyleSheet("color:%s;" % STATUS_TEXT)
        bar.addWidget(lb)
        self.setStatusBar(bar)

        self.page.on_page_enter()

