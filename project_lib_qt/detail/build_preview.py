# -*- coding: utf-8 -*-
"""project_lib_qt.detail.build_preview —— 详情页右栏的「预览」卡（三个头切换）。

（v3.1.134 自 `build.py` 拆出；正文逐行搬运，逻辑未改。）

三个头：原始帧预览 / 漂移图预览 / 成品图预览。原始帧与成品图复用堆栈页的
`PvView`（缺包时退化为一行提示），漂移图是 `GroupMapView`。
本文件的 `_PreviewMixin` 由 `page.ProjectDetailView` 组装。
"""
from i18n import t  # i18n
import os
import traceback

from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QHBoxLayout, QStackedWidget, QVBoxLayout, QWidget

from qfluentwidgets import Action, CaptionLabel, CardWidget, RoundMenu

from qt_ui_kit import Lbl, PBtn

import project_model as pm
import ui_metrics as M

from .build import (PREVIEW_MIN_H, PV_BTN_W, PV_MAX_BTNS, _PvBarHost,
                    _pv_short_label)
from .groupmap import GroupMapView
from ..style import FORM_CTRL_H

# 真缺包时（PvView is None）退化为一行文字提示，不让整页挂掉。
try:
    from stack_page_qt.pvview import PvView
except Exception:                       # pragma: no cover - 仅包缺失时走
    PvView = None


class _PreviewMixin:
    """预览卡：三个头切换、成品按钮条、漂移图嵌入。"""

    # ---------------- 预览卡（v3.1.27；v3.1.38 改成三个头切换） ---------------- #

    def _preview_card(self):
        """预览卡（v3.1.27 引入；v3.1.37 并入漂移图；**v3.1.38 改「一张卡三个头」**）。

        用户 2026-10-16 定案：「原始帧预览、漂移图预览、成品图预览 三张卡片叠在
        一起，在上部设置卡片头切换」。所以本卡**没有文字标题** —— 顶上那排卡片头
        就是标题行，结构只有两段：

          ① 卡片头：三个胶囊按钮（当前视图用主色），由 `_rebuild_pv_heads()` 重建；
             ⚠️ 卡片头定宽（`preview.PV_HEAD_W`），别改成跟文字自适应 —— v3.1.33
             就是「横排 + 不限宽」把整页顶宽的。
          ② QStackedWidget 三页，顺序与 `_FramePreviewMixin.PV_HEADS` **一一对应**：
               raw     = 原始帧画布 + 一行文件名说明（跟着帧组表选中走）
               map     = 天区门槛漂移图（v3.1.37；切过来吃满整块，不再定高 200）
               product = 成品画布 + 成品切换卡条

        进页面默认停在 `product`（与 v3.1.37 看到的完全一样，不改变老习惯）。
        三页的数据分别由 `detail/preview.py`（原始帧）与 `detail/groupmap.py`
        （漂移图）两个 mixin 备好。
        """
        card = CardWidget(self)
        card.setObjectName("cardPreview")     # 本卡没有文字标题，自检靠这个认它
        v = QVBoxLayout(card)
        v.setContentsMargins(*M.PAD_CARD)
        v.setSpacing(M.TITLE_GAP)

        # ---- ① 卡片头（三个视图的切换按钮） ---- #
        head_host = QWidget(card)
        hh = QHBoxLayout(head_host)
        hh.setContentsMargins(0, 0, 0, 0)
        hh.setSpacing(M.GAP_SM)
        self._pv_head_bar = hh                # 布局对象：_rebuild_pv_heads 往里塞按钮
        self._pv_head_host = head_host
        self._pv_head = "product"             # 默认视图（见 docstring）
        v.addWidget(head_host)

        # ---- ② 三页叠放 ---- #
        stack = QStackedWidget(card)
        stack.setObjectName("previewStack")   # 供自检定位
        self._pv_stack = stack

        # 页 0：原始帧预览 —— 画布吃满 + 一行「文件名 · 该行共 N 帧」
        pg_raw = QWidget(stack)
        l0 = QVBoxLayout(pg_raw)
        l0.setContentsMargins(0, 0, 0, 0)
        l0.setSpacing(M.TITLE_GAP)
        if PvView is None:                    # pragma: no cover - 仅包缺失时走
            self.pv_raw = None
            l0.addWidget(Lbl(CaptionLabel, t("预览控件不可用（堆栈页模块未加载）"),
                             pg_raw), 1)
        else:
            self.pv_raw = PvView(pg_raw)
            self.pv_raw.setMinimumHeight(PREVIEW_MIN_H)
            self.pv_raw.clear(t("在左边「帧组」表里点一行，这里显示那一组的原始帧"))
            l0.addWidget(self.pv_raw, 1)
        self.lb_raw = Lbl(CaptionLabel, "", pg_raw)
        self.lb_raw.setObjectName("rawFrameCaption")
        l0.addWidget(self.lb_raw)
        stack.addWidget(pg_raw)

        # 页 1：漂移图预览 —— 图自己吃满（GroupMapView 竖直 Expanding）
        pg_map = QWidget(stack)
        l1 = QVBoxLayout(pg_map)
        l1.setContentsMargins(0, 0, 0, 0)
        l1.setSpacing(0)
        self.gmap = GroupMapView(pg_map)
        l1.addWidget(self.gmap, 1)
        stack.addWidget(pg_map)

        # 页 2：成品图预览 —— 画布吃满 + 卡条（只有一个成品时整条隐藏）
        pg_pv = QWidget(stack)
        l2 = QVBoxLayout(pg_pv)
        l2.setContentsMargins(0, 0, 0, 0)
        l2.setSpacing(M.TITLE_GAP)
        if PvView is None:                    # pragma: no cover - 仅包缺失时走
            self.pv = None
            l2.addWidget(Lbl(CaptionLabel, t("预览控件不可用（堆栈页模块未加载）"),
                             pg_pv), 1)
        else:
            self.pv = PvView(pg_pv)
            self.pv.setMinimumHeight(PREVIEW_MIN_H)
            l2.addWidget(self.pv, 1)
        bar_host = _PvBarHost(pg_pv, self)
        bar = QHBoxLayout(bar_host)
        bar.setContentsMargins(0, 0, 0, 0)
        bar.setSpacing(M.GAP_SM)
        bar.addStretch(1)
        self._pv_bar = bar
        self._pv_bar_host = bar_host
        self._pv_items = []          # [(完整路径, 短标签), ...]，最新的在前
        self._pv_index = -1
        self._pv_fit = 0             # 上次布局时「这一行能摆几个」（v3.1.51）
        l2.addWidget(bar_host)
        # v3.1.93：漂移图里点成品图要能切回这一页（`_groupmap_open_product`）
        self._pv_page = pg_pv
        stack.addWidget(pg_pv)

        v.addWidget(stack, 1)
        self._rebuild_pv_heads()      # 先画一次卡片头（否则要等第一次点击才出现）
        # ⚠️ **必须把栈同步到默认视图**：QStackedWidget 刚建好停在 index 0（原始帧页），
        # 而卡片头默认高亮的是 product —— 漏了这一步就会出现「头说成品、下面显示
        # 原始帧」的错位（v3.1.38 自测抓到）。索引从 PV_HEADS 推，别写死数字。
        stack.setCurrentIndex([k for k, _t in self.PV_HEADS].index(self._pv_head))
        # 卡片头(28) + 画布下限(288) + 页内说明行/卡条(48) —— 窗口矮时也不至于只剩一条缝
        card.setMinimumHeight(PREVIEW_MIN_H + FORM_CTRL_H + 2 * M.GAP_XL)

        # 原始帧预览跟着帧组表的选中行走（v3.1.38）。树在左列**先**建好，故这里能接。
        if hasattr(self, "tree"):
            self.tree.currentItemChanged.connect(self._raw_on_current)
        return card

    def _scan_products(self):
        """列出输出目录里的堆栈成品位图（最新的在前）→ [(路径, 短标签), ...]。

        与封面自动更新同一口径：只认引擎命名规则（`is_stack_product_file`）且
        扩展名是可看的位图，不含 FITS。目录未设 / 不存在 / 没有成品 → `[]`。
        """
        out = []
        try:
            d = pm.stack_product_dir(self.proj)
            if not d or not os.path.isdir(d):
                return out
            # v3.1.151：成品分三类落到子目录，根目录也照扫（旧成品还在根下）
            for _dir in pm.product_dirs(d):
              for fn in os.listdir(_dir):
                if os.path.splitext(fn)[1].lower() not in pm.COVER_BITMAP_EXTS:
                    continue
                if not pm.is_stack_product_file(fn):
                    continue
                fp = os.path.join(_dir, fn)
                if not os.path.isfile(fp):
                    continue
                try:
                    mt = os.path.getmtime(fp)
                except OSError:
                    mt = 0.0
                out.append((mt, fp, os.path.splitext(fn)[0]))
        except Exception:
            traceback.print_exc()
            return []
        out.sort(key=lambda t: -t[0])
        return [(fp, label) for _mt, fp, label in out]

    def refresh_preview(self, reset_view=True):
        """按输出目录的成品刷新预览框与切换卡条（载入项目后调用）。

        默认显示**最新**那张成品；一张都没有时预览框显示提示文案，不报错。
        """
        if not hasattr(self, "_pv_bar"):
            return
        self._pv_items = self._scan_products()
        self.show_preview(0 if self._pv_items else -1, reset_view=reset_view)

    def show_preview(self, index, reset_view=True):
        """切到第 `index` 张成品（-1 = 没有成品），并重建下方卡条的高亮。"""
        items = getattr(self, "_pv_items", [])
        if not items:
            self._pv_index = -1
            if getattr(self, "pv", None) is not None:
                self.pv.clear(t("还没有成品。跑一次「一键执行本项目」，"
                              "成品会出现在这里（滚轮缩放 / 拖拽平移）。"))
            self._rebuild_preview_bar()
            return
        index = max(0, min(int(index), len(items) - 1))
        self._pv_index = index
        path = items[index][0]
        if getattr(self, "pv", None) is not None:
            try:
                from PIL import Image
                with Image.open(path) as im:
                    pil = im.convert("RGB")
                self.pv.set_pil(pil, reset_view=reset_view)
            except Exception as exc:
                traceback.print_exc()
                self.pv.clear(t("成品读取失败：%s") % exc)
                try:                                    # 失败也要看得见原因
                    self._info(t("成品预览"), t("读取失败：%s") % exc)
                except Exception:
                    pass
        self._rebuild_preview_bar()

    # ---------------- 成品切换卡条（v3.1.51 重做排布） ---------------- #

    def _pv_fit_of(self, width):
        """这一行能摆几个按钮（按容器实际宽度算，至少 1 个）。

        一个按钮占 `PV_BTN_W`，相邻再吃 `GAP_SM`：n 个按钮需要
        `n*PV_BTN_W + (n-1)*GAP_SM` ≤ width。宽度还没定（0）时先按 1 算，
        等第一次 resize 再重排。
        """
        gap = M.GAP_SM
        if width <= 0:                 # 还没上屏：先按上限摆，第一次 resize 会重排
            return PV_MAX_BTNS
        return max(1, (int(width) + gap) // (PV_BTN_W + gap))

    def _pv_bar_resized(self, width):
        """卡条容器宽度变了：能摆的个数变了才重建（拖动分隔条 / 缩放窗口都会来）。

        `_pv_busy` 是防重入闸 —— 重建过程里加 / 删按钮本身会让容器改尺寸，
        再回调到这里就无限递归了（和 v3.1.47 分隔器 `_busy` 同一个坑）。
        """
        if getattr(self, "_pv_busy", False):
            return
        n = self._pv_fit_of(width)
        if n != getattr(self, "_pv_fit", 0):
            self._rebuild_preview_bar()

    def _rebuild_preview_bar(self):
        """重建成品切换卡条；只有一张成品时整条隐藏（不留空行）。

        v3.1.51（用户 2026-10-17：「成品预览下面的按钮怎么弄成这样了」）：
        以前**成品有几张就摆几个**，9 张时 784px 硬塞进 589px 的卡里，Qt 不换行
        也不滚动，而是把按钮压得互相重叠 14px（后一个盖住前一个的字、最右一个
        跑出卡片）。现在改成：

        * 这一行最多 `PV_MAX_BTNS`（6）个，且不超过**放得下的个数**；
        * 放不下的收进「更多 N」按钮，点开是下拉菜单（当前选中的那条标「当前」）；
        * 选中的成品若被收起来了，「更多」按钮本身变主色 —— 一眼知道正在看的那张
          不在按钮里，而是藏在菜单里。
        """
        if getattr(self, "_pv_bar", None) is None:
            return
        self._pv_busy = True
        try:
            self._pv_rebuild_impl()
        finally:
            self._pv_busy = False

    def _pv_rebuild_impl(self):
        """真正的重建（外面 `_rebuild_preview_bar` 只管防重入闸）。"""
        bar = self._pv_bar
        while bar.count():                    # 先清空（takeAt 会递减 count）
            it = bar.takeAt(0)
            w = it.widget()
            if w is not None:
                w.deleteLater()
        self._pv_more_btn = None
        items = getattr(self, "_pv_items", [])
        if len(items) < 2:
            self._pv_fit = self._pv_fit_of(self._pv_bar_host.width())
            self._pv_bar_host.setVisible(False)
            return
        self._pv_bar_host.setVisible(True)

        fit = self._pv_fit_of(self._pv_bar_host.width())
        self._pv_fit = fit
        # 「最多 6 张成品」+ 一个「更多」= 上限 7 个按钮，但**不能超过放得下的个数**
        # （卡片 589px 时只放得下 6 个 → 5 张 + 更多）。
        room = min(fit, PV_MAX_BTNS + 1)
        show_n = len(items) if len(items) <= room else max(1, room - 1)
        self._pv_show_n = show_n
        cur = getattr(self, "_pv_index", 0)

        for i, (path, label) in enumerate(items[:show_n]):
            # v3.1.33：定宽 + 短名（见模块顶部 PV_BTN_W / _pv_short_label）——
            # 按钮宽度不再随成品名字长度变化，卡条总宽因此可预测。
            b = PBtn(_pv_short_label(label), None, primary=(i == cur),
                     parent=self._pv_bar_host)
            b.setFixedSize(PV_BTN_W, FORM_CTRL_H)
            b.setToolTip(path)
            b.clicked.connect(lambda _c=False, k=i: self.show_preview(k))
            bar.addWidget(b)

        if show_n < len(items):
            rest = len(items) - show_n
            more = PBtn(t("更多 %d") % rest, None, primary=(cur >= show_n),
                        parent=self._pv_bar_host)
            more.setFixedSize(PV_BTN_W, FORM_CTRL_H)
            more.setToolTip(t("还有 %d 张成品没摆下，点这里选") % rest)
            more.clicked.connect(self._pv_more_menu)
            bar.addWidget(more)
            self._pv_more_btn = more
        bar.addStretch(1)

    def _pv_more_menu(self):
        """「更多 N」下拉：列出被收起的成品，当前那张标「（当前）」。"""
        btn = getattr(self, "_pv_more_btn", None)
        items = getattr(self, "_pv_items", [])
        start = int(getattr(self, "_pv_show_n", 0))
        if btn is None or start >= len(items):
            return
        cur = getattr(self, "_pv_index", -1)
        menu = RoundMenu(parent=btn)
        for i in range(start, len(items)):
            path, label = items[i]
            txt = _pv_short_label(label)
            if i == cur:
                txt += t("（当前）")
            menu.addAction(Action(txt, triggered=(
                lambda _c=False, k=i: self.show_preview(k))))
        menu.exec(btn.mapToGlobal(QPoint(0, btn.height() + 4)))
