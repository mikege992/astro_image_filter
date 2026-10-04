# -*- coding: utf-8 -*-
"""无限画布（ComfyUI 风格）后期处理模块 —— 入口。

两种用法
--------
1) **被主程序集成为第四个导航页**（正式使用）::

       from canvas_module.main import CanvasPage
       page = CanvasPage(parent)
       nav.addItem(page, "后期处理")

   此时本文件只提供 `CanvasPage`，不启窗口。

2) **独立运行**（开发调试，不必开主程序）::

       python canvas_module/main.py            # 正常启动
       python canvas_module/main.py --isolated # 用临时配置目录，不污染真实配置

   此时 `CanvasMainWindow` 会以 `CanvasPage` 为内容开一个独立窗口。

当前阶段范围（阶段二）
----------------------
阶段一：空白画布 + 缩放平移 + 网格背景（已完成）。
阶段二：节点图元 —— 节点框、端口、折叠展开、拖拽选中（本阶段）。
仍**不做**：连线（阶段三）、参数控件真身、执行引擎。

演示节点由 `CanvasView.add_demo_nodes()` 硬编码摆出，仅为肉眼验证；
阶段三「工具箱拖入」完成后会移除这条硬编码路径。
"""

import os
import sys

# --------------------------------------------------------------------------- #
# 父目录补丁：独立运行时需要能 import 到项目根目录的 ui_metrics / qt_ui_kit
# --------------------------------------------------------------------------- #
# 放在模块最前面（且在 Qt import 之前）——因为没有它，下面的 import 会失败。
# 集成进主程序时，项目根目录本来就在 sys.path 上，这里只是重复添加，无副作用。
_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

import argparse                                                          # noqa: E402

from PySide6.QtCore import Qt                                           # noqa: E402
from PySide6.QtWidgets import QHBoxLayout, QWidget                        # noqa: E402

from canvas_module.ui.canvas_view import CanvasView                      # noqa: E402
from canvas_module.ui.toolbox_panel import ToolboxPanel                  # noqa: E402

# 模块版本（与主程序版本号解耦：本模块独立演进，接入主程序时再统一）
__version__ = "0.6.0"


class CanvasPage(QWidget):
    """第四个导航页：后期处理画布。

    主程序只需要实例化本类并挂到导航上，不需要知道内部结构。

    作为页面（而非 QMainWindow）实现，是为了被主程序直接 addWidget 进页面栈；
    独立运行时由 `CanvasMainWindow` 包一层窗口。
    """

    def __init__(self, parent=None, isolated_config=False):
        super().__init__(parent)
        self.setObjectName("canvasPage")

        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        # 左：工具箱（固定宽 240，不参与拉伸）
        self.toolbox = ToolboxPanel(self)
        lay.addWidget(self.toolbox, 0)

        # 中：画布（吃掉剩余宽度）
        self.view = CanvasView(self)
        lay.addWidget(self.view, 1)

        # 工具箱 → 画布：拖拽出货的唯一连线。
        # 用信号而不是让工具箱直接持有画布，是为了两边可以各自单独测。
        self.toolbox.spec_dropped.connect(self.view.handle_spec_drop)

        # 记住隔离配置开关，后续阶段（TempManager / 配置读写）会用到；
        # 本阶段暂无落盘行为，只作为状态保留。
        self.isolated_config = bool(isolated_config)

        # 阶段三起画布默认是空的——节点由用户从工具箱拖进来。
        # 这里只把视角对准原点，保证第一个拖进来的节点落在视野中央附近。
        self.view.center_on_origin()

    # ---------------- 供主程序调用 ---------------- #
    def on_page_enter(self):
        """页面被切到前台时由主程序调用：把焦点给画布，键盘快捷键立即生效。"""
        try:
            self.view.setFocus()
        except Exception:
            pass

    def reset_view(self):
        """重置视图（供主程序工具栏 / 菜单调用）。"""
        self.view.reset_view()

    def fit_view(self):
        """适应视图（供主程序工具栏 / 菜单调用）。"""
        self.view.fit_view()


# --------------------------------------------------------------------------- #
# 独立运行入口
# --------------------------------------------------------------------------- #
def _main(argv=None):
    """独立运行：开一个窗口显示本页。"""
    parser = argparse.ArgumentParser(description="无限画布 · 后期处理模块（开发预览）")
    parser.add_argument("--isolated", action="store_true",
                        help="使用临时配置目录，不污染真实配置")
    args = parser.parse_args(argv)

    # 隔离配置：放在 Qt 之前设置才有效
    if args.isolated:
        import tempfile
        os.environ["ASTRO_FILTER_CONFIG_DIR"] = tempfile.mkdtemp(prefix="canvas_iso_")

    from PySide6.QtWidgets import QApplication
    from qfluentwidgets import setTheme, Theme

    app = QApplication(sys.argv if argv is None else [sys.argv[0]])
    # 本应用只保留深色主题（与主程序一致），不做浅色分支
    setTheme(Theme.DARK)

    # 复用独立窗口外壳（含底部操作提示）；页面本体是 CanvasPage
    from canvas_module.ui.main_window import CanvasMainWindow
    win = CanvasMainWindow()
    win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(_main())
