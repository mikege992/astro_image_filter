# -*- coding: utf-8 -*-
"""astro_gui.filterpage.page —— 筛选识别页骨架与组装。

`_FilterPageBase` 承载三样东西：
  ① 页面状态初值与 `__init__`（末尾触发 `_build()`）；
  ② 主题相关刷新（`refresh_theme_colors`）与参数卡容器工厂（`_card`）；
  ③ 轻提示转发（`_win` / `_ask` / `_warn` / `_err` / `_info`，实现已收进 qt_ui_kit）。

`FilterPageQt` 由六个职责 mixin + 本基类组装而成，方法集合与拆分前一致；
各 mixin 的职责见其所在模块的 docstring。

（自 `astro_gui/filterpage.py` 拆分而来；对外接口由包 `__init__` 统一再导出。）
"""
from i18n import t  # i18n
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QVBoxLayout, QWidget
import traceback
from qfluentwidgets import CardWidget, StrongBodyLabel
from qt_ui_kit import (Lbl, accent_text_color, apply_splitter_style,
                       ask as ask_box, err as err_box, info as info_box,
                       warn as warn_box)

import ui_metrics as M

from .._optional import pm
from ..styles import PARAM_GROUPS
from .build import _BuildMixin
from .cfg import _ConfigMixin
from .level import _LevelMixin
from .run import _RunMixin
from .table import _TableMixin
from .viewer import _PreviewMixin


class _FilterPageBase(QWidget):
    """骨架基类：状态初值 / 主题刷新 / 参数卡容器 / 提示框转发。"""

    def __init__(self, app, parent=None):
        super().__init__(parent)
        self.app = app
        self.rows = []
        self.files = []
        # v3.1.156：手动改动（双击改判定 / 删帧）是否还没写回项目
        self._manual_dirty = False
        self.running = False
        self.paused = False
        self.stop_requested = False
        self._workers = None
        self._reserved = 1
        self._t0 = None
        self._worker = None
        self._pv_worker = None
        self._runlog = None          # v3.0.70：本次筛选的运行流水（见 applog）
        self._preview_path = None
        self._preview_plain = None
        self._preview_marked = None
        self._preview_info = ""
        # v3.0.8：彩色预览（同一帧缓存黑白 / 彩色两份，切换不重读盘）
        self._preview_plain_c = None
        self._preview_marked_c = None
        self._preview_has_color = False
        self._color_mode = False     # 当前这一帧**实际**显示的模式（无彩色信息时为 False）
        # v3.1.153：用户选的模式要「记住」，不能因删帧/清空预览被抹掉。
        #   `_color_pref`＝偏好（跨帧、跨批次保持），`_color_mode`＝本帧生效值。
        #   有彩色的帧自动套偏好；无彩色的帧临时按黑白画，但偏好不动。
        self._color_pref = False     # False=黑白（默认，与历史行为一致）
        self._sort_col = None
        self._sort_rev = False
        self._test_limit = 0        # 自检用：>0 时只取前 N 个文件（正常使用恒为 0）
        self._param_groups = PARAM_GROUPS
        self.params_vars = {}
        self.judge_switches = {}
        self._group_rows = {}
        self._accent_labels = []    # v3.0.1：随主题取色的强调色标题
        # v3.0.77：识别页直接调用全局三档参数 —— 页面上的值 = 该档全局值 + 本页微调。
        self._screen_level = "balanced"   # 首次打开默认「适中」，之后记住上次选的
        self._screen_overlay = {}         # 只放「与该档全局值不同」的项（含 enable_*）
        self._row_by_key = {}             # 参数表键名 → (行控件, 标签)，画微调标记用
        self._specs = (dict((s[0], s) for s in pm.SCREEN_PARAM_SPECS)
                       if pm is not None else {})
        self._filling = False             # 回填期间置位：别让 textChanged 白刷标记
        # v3.1.86：来自「项目 → 帧组 → 右键 手动筛选」的素材清单。
        #   非 None 时本页**不走目录扫描**，直接用这份文件列表（一个帧组的素材
        #   常常横跨好几个文件夹，填目录根本表达不了）；跑完把结论合并写回项目。
        self._list_files = None           # None / [路径…]
        self._list_label = ""             # 摘要文案（状态栏与输入框占位用）
        self._list_proj = None            # 归属项目（写回筛选缓存用）
        self._list_groups = []            # 归属组号（写回后给用户的提示用）
        self._list_missing = 0            # 清单里有几个文件已不在盘上
        self._batch_params = None         # 本批真正用的筛选参数（写回算指纹用）
        self._build()
        # v3.1.225：Ctrl+Enter 开始识别，只在筛选页有焦点时触发（不抢输入框的回车）。
        try:
            from PySide6.QtGui import QKeySequence, QShortcut
            _sc = QShortcut(QKeySequence("Ctrl+Return"), self)
            _sc.setContext(Qt.WidgetWithChildrenShortcut)
            _sc.activated.connect(self.start_batch)
        except Exception:
            pass

    # ---- 主题相关刷新（v3.0.1） ---- #
    def refresh_theme_colors(self):
        """主题切换后刷新页面内「随主题取色」的样式（强调色标题 / 分栏手柄 / 预览）。"""
        css = "color:%s;" % accent_text_color()
        for lb in getattr(self, "_accent_labels", []):
            try:
                lb.setStyleSheet(css)
            except Exception:
                pass
        apply_splitter_style(getattr(self, "_splitter", None))
        try:
            self.view.update()
        except Exception:
            pass

    # ---- 素材清单（v3.1.86：项目 → 帧组 → 右键「手动筛选」） ---- #
    def set_file_list(self, paths, label="", proj=None, groups=None):
        """把一份**指定文件清单**交给本页识别（不再按目录扫描）。

        Args:
            paths: 帧文件的完整路径列表（一个帧组的全部素材）。
            label: 摘要文案，例如「NGC7000 MOSCI · 第5片 · 74 帧」。
            proj : 归属项目 dict；跑完把结论合并写回它的筛选缓存。
            groups: 归属组号列表（只用于写回后的提示文案）。

        Returns:
            真正收下的文件数；`paths` 为空 / 本页正在跑 → 返回 0（不做任何改动）。

        为什么要单开一个入口：帧组的素材常常横跨多个文件夹（NGC 7000 就分在
        「1 葛 / 2 波粒二象性 / 3 等潮 / 4 肌肉教授」里），而输入框只认「一个
        目录」或「一张图」，填目录表达不了「只要这一组」。
        """
        if self.running:
            return 0
        files = [str(p) for p in (paths or []) if p]
        if not files:
            self.clear_file_list()
            return 0
        self._list_files = files
        self._list_label = str(label or "")
        self._list_proj = proj if isinstance(proj, dict) else None
        self._list_groups = [int(g) for g in (groups or []) if g]
        # 把项目记录的筛选口径（档位 + 微调）搬上本页：写回缓存时两边的「参数
        # 指纹」必须逐键相同，否则别的组的结论会被判成「参数变了」而作废。
        if self._list_proj is not None:
            try:
                self.apply_project_screen_params(
                    self._list_proj.get("process") or {})
            except Exception:
                traceback.print_exc()
        # 输入框留空、改由占位文字说明来源：文本一旦非空就会被 `input_path()`
        # 当成真路径（日志落点、流水头都读它），一串 74 个路径会写出畸形目录。
        try:
            self._filling = True
            self.input_edit.clear()
            self.input_edit.setReadOnly(True)
            self.input_edit.setPlaceholderText(
                t("来自帧组：%s —— 共 %d 个文件（点「浏览」改回按目录扫描）")
                % (self._list_label or t("未命名"), len(files)))
        except Exception:
            traceback.print_exc()
        finally:
            self._filling = False
        # 上一批的结果不能留着，否则会跟这批混在一起看
        try:
            self.table.setRowCount(0)
        except Exception:
            pass
        try:
            self.rows = []
            self.files = []
            self._manual_dirty = False      # v3.1.156：换了素材，旧的改动不再待写回
            self.progress.setRange(0, max(1, len(files)))
            self.progress.setValue(0)
            self.stat_lb.setText(t("已载入 %d 个文件，点「开始识别」即可筛选") % len(files))
            self.status_lb.setText(t("素材来源：%s") % (self._list_label or ""))
            # ★ v3.1.125：这批是从项目「手动筛选」来的 → 露出「返回项目详情」按钮
            btn = getattr(self, "btn_back_proj", None)
            if btn is not None:
                btn.setVisible(self._list_proj is not None)
        except Exception:
            pass
        return len(files)

    def _back_to_project(self):
        """「返回项目详情」按钮：切回这个项目的详情页（v3.1.125）。

        走主窗口 `_switch_page("library")` —— `open_manual_screen()` 已经记下
        `_manual_return_pid`，那条分支会直接把页面切回详情页（不问「是否保存离开」、
        也不退回项目清单）。标记用完即清，再点一次就是回清单。
        """
        app = getattr(self, "app", None)
        fn = getattr(app, "_switch_page", None)
        if not callable(fn):
            return
        try:
            fn("library")
        except Exception:
            traceback.print_exc()

    def clear_file_list(self):
        """丢掉素材清单，退回「按输入框里的目录 / 文件扫描」的常规行为。"""
        had = self._list_files is not None
        self._list_files = None
        self._list_label = ""
        self._list_proj = None
        self._list_groups = []
        self._list_missing = 0
        try:
            self.input_edit.setReadOnly(False)
            self.input_edit.setPlaceholderText(t("选择亮场目录，或单张图片"))
        except Exception:
            pass
        # v3.1.125：清单丢了就没有「回这个项目详情」的意义了，把按钮收起来
        btn = getattr(self, "btn_back_proj", None)
        if btn is not None:
            btn.setVisible(False)
        return had

    def has_file_list(self):
        """本页当前是否由「帧组素材清单」驱动。"""
        return self._list_files is not None

    def _card(self, parent, title):
        """参数卡容器：PAD_CARD 内边距 + ROW_GAP 行距。
        v3.0.29：行距取 ROW_GAP(4)，与行高 28 合起来节距 32 = 8×4；
        参数行数量最多（识别参数 30+ 行），节距对齐栅格的效果在这里最明显。
        """
        card = CardWidget()
        v = QVBoxLayout(card)
        v.setContentsMargins(*M.PAD_CARD)
        v.setSpacing(M.ROW_GAP)
        v.addWidget(Lbl(StrongBodyLabel, title))
        parent.addWidget(card)
        return v

    # ------------------------------------------------------------------ #
    # 提示框（v3.0.66：实现已收进 qt_ui_kit，这里只做转发，取父窗口统一走 _win）
    # ------------------------------------------------------------------ #
    def _win(self):
        try:
            return self.window()
        except Exception:
            return None

    def _ask(self, title, text):
        return ask_box(title, text, self._win())

    def _warn(self, title, text):
        warn_box(title, text, self._win())

    def _err(self, title, text):
        err_box(title, text, self._win())

    def _info(self, title, text):
        info_box(title, text, self._win())


class FilterPageQt(_BuildMixin, _LevelMixin, _RunMixin, _TableMixin,
                   _PreviewMixin, _ConfigMixin, _FilterPageBase):
    """① 筛选识别页（Qt / Fluent 版，v3.0.0）。"""
