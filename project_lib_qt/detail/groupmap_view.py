# -*- coding: utf-8 -*-
"""project_lib_qt.detail.groupmap_view —— 漂移图控件 `GroupMapView`（自绘）。

（v3.1.132 自 `groupmap.py` 拆出；对外仍从 `groupmap` 导入。）

一个 QWidget，全靠 `paintEvent` 画：底色 → 成品贴图 → 组框 → 画幅框 →
组号 → 门槛圆 → 读数 → 图例。交互（拖动 / 方向键 / 右键菜单 / 悬停 / 多选）
都在本类内；数据从 `groupmap_base` 的纯函数来。

坐标口径见 `groupmap.py` 顶部说明与 `rect_of()` 内的注释（★ 屏幕 x 轴＝东在左）。
"""
from i18n import t  # i18n
import bisect
import math
import threading

import numpy as np

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (QBrush, QColor, QFont, QImage, QImageReader, QPainter,
                           QPainterPath, QPen, QPixmap, QPolygonF)
from PySide6.QtWidgets import QSizePolicy, QWidget

from qfluentwidgets import Action, RoundMenu

from qt_ui_kit import PBtn

from .groupmap_base import (
    GROUPMAP_H,
    _FILTER_COLORS, _NO_GROUP_COLOR, _TOL_COLOR,
    _FILL_ALPHA, _STROKE_ALPHA, _CANVAS_ALPHA, _CANVAS_W, _CANVAS_W_HOT,
    _CANVAS_ALPHA_PROD, _FILL_ALPHA_PROD, _STROKE_ALPHA_PROD,
    _DIM_IDLE, _DIM_OTHER, _FILL_ALPHA_HOT, _STROKE_W, _STROKE_W_HOT,
    _MOSAIC_OP_IDLE, _MOSAIC_OP_DRAG,
    _MOSAIC_HOT_W, _MOSAIC_DRAG_PX, _TEXT_DIM,
    _canvas_extent, _canvas_label, _filter_color_map)

# —— 成品贴图的解码尺寸（v3.1.175）——
# 目标像素尺寸**向上对齐到 1.5 倍一档**再当缓存键。理由：缓存键原来带精确像素，
# 滚轮每滚一格（1.15×）尺寸就变，可见的十几张图全部重新解码（每张 PNG 15~23MB，
# 0.3~0.8 秒），滚动时贴图一片片消失再冒出来 —— 用户 2026-11-19 报的「重新加载」。
# 1.5 倍一档：1.15³ ≈ 1.52 > 1.5，即最多滚 3 格才跨一档，其余全部命中缓存。
_PROD_PX_STEP = 1.5     # 档位间隔
_PROD_PX_BASE = 64.0    # 第一档（再小的框本来也不画）
_PROD_PX_CAP = 2800.0   # 封顶：成品 PNG 最大边约 2642，再大只是把原图插值放大
_PROD_PX_KEEP = 3       # 每个组最多留几档（缩放来回走别把内存撑爆）

class GroupMapView(QWidget):
    """天区门槛漂移图：每组一个组色块（淡）+ 每个分组的成品画幅框（按**滤镜**上色）。

    v3.1.58 起它还是一个**可交互的选择器**（用户 2026-10-18 定）：
      · 点组框 → 选中该组（Ctrl 点加选 / Shift 点范围选 / 点空白清空）；
      · 选中集合与帧组表**双向同步**（本控件发 `selectionChanged`，外部调
        `set_selected()` 回灌，回灌时**不再发信号**，避免来回打环）；
      · 右上角两个小按钮「合并」「拆分」，发 `mergeRequested` / `splitRequested`；
      · 选中组保持原亮度，**其余组整体降到 50%**（`_DIM_OTHER`）。

    v3.1.93 起还有一层「成品图铺底」（用户 2026-10-24 定）：
      · 每个画幅框的范围内铺该组的成品位图，**图在框下面**（先画图、后画框线），
        于是图铺满框却不会把框遮住；
      · 右上角多一个「成品图」开关（默认开），关掉就是原来的纯线框视图；
      · 点有成品的那一片 → 发 `productClicked(组号)`，由外部跳到「成品图预览」看大图。
        ⚠️ Ctrl / Shift 点击**只做多选**（合并 / 拆分要用），不跳页。

    v3.1.109 起还有「拼接模式」（用户 2026-10-25 定）：
      · 成品图改按**成品文件头里的坐标**平铺（不再与跨度中点同心）；
      · 右上角多一个「拼接」开关：贴图半透明 45%，选中那片不透明 + 滤镜色粗边，
        其余压暗；帧组表选组 → 同组贴图高亮（复用已有的选中联动）；
      · 贴图可拖动（挪过 4px 才算拖），方向键微调（1px / Shift 10px），
        点贴图只选中、**不跳大图**；每只角上标「第N片」；右键「重置这一片 /
        重置全部」；
      · 手动偏移不进可视范围计算（否则一拖全图缩放就抖），由外部写进
        `process_files/mosaic_manual.json`。
    """

    #: 选中集合变了 → 组号列表（升序）
    selectionChanged = Signal(list)
    #: 点了「合并」（选中的组由外部去拿，本控件只报事件）
    mergeRequested = Signal()
    #: 点了「拆分」并选了组数 → int
    splitRequested = Signal(int)
    #: 点了某一片的成品图 → 组号（外部据此跳到成品预览看大图）
    productClicked = Signal(int)
    #: v3.1.109：某片的手动偏移变了（拖动 / 方向键）→ (组号, dx, dy)（度）。外部写盘
    mosaicAdjusted = Signal(int, float, float)
    #: v3.1.109：右键重置了哪几片 → 组号列表（外部据此删盘上记录；视图内部已清零）
    mosaicReset = Signal(list)
    # ★ v3.1.136：点了右下角「刷新成品」—— 由 mixin 重扫输出目录后灌回来
    #   （本控件不认识项目，也不该去读盘）
    productsRefreshRequested = Signal()
    #: 成品图后台读完一张 → (组号, (目标宽, 目标高), 图像)。跨线程，队列连接回主线程
    _prodReady = Signal(int, int, QImage)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("groupMapView")
        self.setMinimumHeight(GROUPMAP_H)
        # v3.1.38：竖直方向**可拉伸** —— 切到「漂移图预览」时它就是预览卡的主体，
        # 铺满整块区域（原先 `setFixedHeight` 把它钉在 200 高，多出来的高度全白）。
        # 水平方向仍忽略 sizeHint —— 宽度纯由卡片分，防内容撑宽（v3.1.33 的教训）。
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Expanding)
        self._pts = []          # [(x_deg, y_deg, 夜序号, 组号, 滤镜序号)]，相对质心
        self._nights = []       # ["2026-09-12", ...]
        self._filters = []      # ["LP", "IRCUT", ...]（按名字排序，序号即下标）
        self._fcolor = {}       # 滤镜名 → 荧光色
        self._areas = []        # [(cx, cy, 宽, 高, 组号, 帧数, 滤镜序号)] —— 小框（漂移范围）
        self._gboxes = []       # [(cx, cy, 宽, 高, 组号, 帧数, 滤镜序号)] —— 大框（画幅三档）
        # ★★ v3.1.103 / v3.1.106：大框与成品图是**两个框**，但**同心** ——
        #    大框永远按「项目当前」的帧、分组、画幅档算；成品图**位置**取同一片的
        #    漂移中点（＝大框中心），**尺寸**取成品文件里的真实画幅。
        #    为什么位置不用成品头：那儿的中心 = 参考帧报数 + 裁切偏移，而参考帧取
        #    「星点最多的那一帧」，跟位置无关（实测差中位 0.06°、最大 0.40°）。
        self._pboxes = []       # 成品图框（只含"有成品"的组）
        self._below = None      # 未分组帧的覆盖框 (cx, cy, 宽, 高)，没有就是 None
        # 交互（提示词第二档）：默认整体压暗，鼠标所在组提亮，点击锁定。
        # 没有这两步的话，十几个框仍是「一样重」的，眼睛不知道先看哪儿。
        self.setMouseTracking(True)
        self._hover_gi = -1     # 鼠标所在的组号（-1 = 不在任何组里）
        # v3.1.58：点选从「单个 `_sel_gi`」改为**集合** —— 帧组表能多选，图上也得能。
        self._sel_gis = set()
        self._anchor_gi = None  # Shift 范围选的锚点（上一次点的是哪个组）
        self._hit = []          # [(QRectF, 组号, 帧数)] —— paint 时刷新，供命中判定用
        self._merge_block_tip = ""   # 非空 = 合并按钮置灰并显示这个原因
        self._fx = self._fy = 0.0      # 一整幅视场（逐帧框的边长）
        self._hx = self._hy = 0.0      # 视场 × 门槛%（只用来定可视范围）
        self._r_thr = 0.0              # ★ v3.1.83：门槛圆的**直径** ＝ min(hx, hy)
        self._tol_pct = 0.0
        self._canvas_mode = "max"      # 画幅档：min / cog / max
        self._state = "empty"   # empty / loading / ready
        self._msg = ""
        # —— v3.1.93 成品图铺底 ——
        self._prod = {}         # 组号 → 成品位图路径（外部算好灌进来，本控件不认路径规则）
        self._prod_on = True    # 开关（默认开，用户 2026-10-24 选）
        self._pm = {}           # (组号, 宽, 高) → QPixmap | None（None＝读不出来，别反复重试）
        self._pm_req = set()    # 正在后台读的键，防同一张被重复排进队列
        # v3.1.175：每个组已缓存过哪些尺寸 —— ① 缩放时拿它们顶替（图不消失）；
        # ② 每组只留 _PROD_PX_KEEP 档，缩放来回走不会无限膨胀。
        self._pm_by_gi = {}     # 组号 → [(宽, 高), ...]
        self._pm_use = {}       # (组号, 宽, 高) → 最近使用序号（同组超档数时淘汰最久未用）
        self._pm_seq = 0
        self._prod_hit = []     # [(QRectF, 组号)] —— paint 时刷新，供点击跳大图判定
        self._prod_want = []    # 最近一次绘制缺的图，由 `_prod_timer` 统一排队
        # v3.1.93：拖窗口时框尺寸连续变，每帧都会算出新的目标宽高 → 每帧排 22 张，
        # 拖一下能排几千次。用一个单次定时器防抖：停止变化一会儿才真正去读图。
        self._prod_timer = QTimer(self)
        self._prod_timer.setSingleShot(True)
        self._prod_timer.timeout.connect(self._flush_products)
        self._prodReady.connect(self._on_prod_ready)
        # —— v3.1.109 拼接模式（人工拼马赛克） ——
        self._mosaic_on = False        # 开关（默认关，状态存全局设置）
        self._pbox_base = {}           # 组号 → 成品图**布局中心**（不含手动偏移）——
                                        # 可视范围用它算，拖动时才不会全图抖动
        self._s = 1.0                  # 当前缩放（度→px），拖动 / 微调换算用
        # v3.1.173：滚轮缩放 + 中键平移（用户 2026-11-18 定）。
        # `_fit_zoom` 是「适应窗口」那一档，滚轮在它基础上乘系数；平移是屏幕像素。
        # 为什么必须配套平移：放大后不挪就看不了边角，等于把图砍掉一半。
        self._zoom = 1.0
        self._pan_x = 0.0
        self._pan_y = 0.0
        self._pan_drag = None          # 中键拖动：(按下 x, y, 当时 pan_x, pan_y)
        self._drag_gi = -1             # 正在拖的片（-1 = 没拖）
        self._mosaic_last_gi = -1      # v3.1.113：最后挪过的那片 → 绘制时置顶
        self._dist_on = False          # v3.1.117：「堆栈分布」网格开关
        self._dist_cache = None        # v3.1.117：网格帧数缓存（点集变了才重算）
        self._drag_pos = None          # 按下时的屏幕位置（QPointF）
        self._drag_mx = self._drag_my = 0.0   # 按下时该片已有的偏移（度）
        self._moved = False            # 这次按压是否已变成拖动
        # 方向键微调要先能拿到键盘焦点（QWidget 默认不收焦点）
        self.setFocusPolicy(Qt.StrongFocus)
        self._mk_buttons()

    # ---------------- 右上角两个小按钮（v3.1.58） ---------------- #
    def _mk_buttons(self):
        """「合并」「拆分」—— 贴在图的右上角，选中态由 `_sync_btns()` 管。

        为什么做成图内的子控件而不是卡片上的工具栏：这两个动作的**作用对象就是
        图里框住的那些组**，跟着图走，眼睛不用在图上和卡头之间来回找。
        """
        self.btn_merge = PBtn(t("合并"), parent=self)
        self.btn_merge.setToolTip(t("把选中的几个分组并成一组"))
        self.btn_split = PBtn(t("拆分"), parent=self)
        self.btn_split.setToolTip(t("把选中的那一组按坐标拆成几组"))
        self.btn_merge.clicked.connect(lambda: self.mergeRequested.emit())
        self.btn_split.clicked.connect(self._pop_split_menu)
        # v3.1.93：成品图开关。默认开（用户 2026-10-24 选「默认开」）—— 进漂移图就能
        # 看到各片拼起来的样子；关掉回到纯线框视图。状态由外部存进项目，下次沿用。
        # v3.1.95：文字改成**点一下会发生什么**（用户 2026-10-24 定）：「成品图」
        # 三个字既看不出当前状态、也看不出按了会怎样，而且在窄按钮里被挤成一团。
        self.btn_prod = PBtn("", parent=self)
        self.btn_prod.setCheckable(True)
        self.btn_prod.setChecked(bool(self._prod_on))
        self.btn_prod.toggled.connect(self.set_products_on)
        self._sync_prod_btn()      # 填文字（线框 / 贴图）+ tooltip + 排位
        # v3.1.109：拼接模式开关。默认关（用户 2026-10-25 选「默认关」）——
        # 进漂移图看到的行为跟以前完全一样；要人工拼马赛克时才打开。
        self.btn_mosaic = PBtn("", parent=self)
        self.btn_mosaic.setCheckable(True)
        self.btn_mosaic.setChecked(bool(self._mosaic_on))
        self.btn_mosaic.toggled.connect(self.set_mosaic_on)
        self._sync_mosaic_btn()    # 填文字（拼接 / 完成）+ tooltip + 排位
        # v3.1.117：堆栈分布网格。默认关（用户 2026-10-26 要的「按需叠加」）；
        # 按钮贴在**左下角**（截图里圈出来的位置），不与右上角那排挤在一起。
        self.btn_dist = PBtn("", parent=self)
        self.btn_dist.setCheckable(True)
        self.btn_dist.setChecked(bool(self._dist_on))
        self.btn_dist.toggled.connect(self.set_stack_dist_on)
        self._sync_dist_btn()      # 填文字（堆栈分布 / 隐藏网格）+ tooltip + 排位
        # ★ v3.1.136：右下角「刷新成品」—— 堆栈跑完的成品不能及时出现在贴图预览里，
        #   因为贴图清单是「进页面那一刻」算好的，之后不会自己重扫（用户 2026-10-26）。
        #   图标按钮，一直显示；点了由外部（mixin）重扫输出目录再灌回来。
        # ★ v3.1.137：右下角「刷新成品」**不做成按钮** —— qfw 的 PushButton 在这里
        #   会画出边框和底色、图标还被挤成一小团（用户 2026-10-27 截图：「按钮显示有
        #   问题，有没有刷新图标来代替，不要使用按钮实现」）。改成画布上**自绘一个
        #   刷新箭头**：命中矩形记在 `_refresh_rect`，见 `_paint_refresh_icon()`。
        self._refresh_rect = QRectF()
        self._refresh_hot = False
        self._place_btns()
        self._sync_btns()

    def _sync_mosaic_btn(self):
        """拼接开关的按钮文字 / 提示（v3.1.109；文案口径同 `_sync_prod_btn`：
        写的是**按一下会发生什么**）。"""
        on = bool(self._mosaic_on)
        self.btn_mosaic.setText(t("完成") if on else t("拼接"))
        self.btn_mosaic.setToolTip(
            t("退出拼接模式（当前：贴图半透明，选中后拖动 / 方向键微调 / 右键重置）")
            if on else
            t("进入拼接模式：成品图半透明铺开，选中某一片后按住拖动，或按方向键微调"
            "（Shift 加大步长），右键可重置；挪动不影响画面缩放"))
        self._place_btns()

    def set_mosaic_on(self, on):
        """开关拼接模式（按钮 toggled 走这里；外部直接调不会回发按钮信号）。"""
        on = bool(on)
        if on == self._mosaic_on:
            return
        self._mosaic_on = on
        if on and not self._prod_on:
            # 拼接离不开成品图：连带铺上。**不写全局状态** —— 退出拼接不收回，
            # 下次进项目仍按成品图开关自己的记录恢复。
            self.set_products_on(True)
        if self.btn_mosaic.isChecked() != on:
            self.btn_mosaic.blockSignals(True)
            self.btn_mosaic.setChecked(on)
            self.btn_mosaic.blockSignals(False)
        self._sync_mosaic_btn()
        self.update()

    def mosaic_on(self):
        return bool(self._mosaic_on)

    # ---------------- v3.1.117：堆栈分布网格 ---------------- #
    def _sync_dist_btn(self):
        """「堆栈分布」按钮的文字 / 提示 / 位置。

        文案口径同 `_sync_prod_btn`：写**按一下会发生什么**，不写当前状态。
        """
        on = bool(self._dist_on)
        self.btn_dist.setText(t("隐藏网格") if on else t("堆栈分布"))
        self.btn_dist.setToolTip(
            t("收起堆栈分布网格（当前：每格显示该区域累计堆了多少帧）") if on else
            t("在线框 / 贴图之上叠一层网格：按画幅自动划分，每格标出该区域"
            "累计堆了多少帧（＝有多少帧拍到了这里）"))
        self._place_btns()

    def set_stack_dist_on(self, on):
        """开关堆栈分布网格（按钮 toggled 走这里）。"""
        on = bool(on)
        if on == self._dist_on:
            return
        self._dist_on = on
        if self.btn_dist.isChecked() != on:
            self.btn_dist.blockSignals(True)
            self.btn_dist.setChecked(on)
            self.btn_dist.blockSignals(False)
        if on:
            self._dist_cache = None      # 开的时候现算一份
        self._sync_dist_btn()
        self.update()

    def stack_dist_on(self):
        return bool(self._dist_on)

    def _stack_dist_counts(self):
        """按**画幅框的覆盖关系**把整片切成互不重叠的区域（v3.1.173）。

        用户 2026-11-17 定的口径：
          1 片 → 1 块；2 片 → 3 块（各自独占 + 中间重叠）；
          3 片交叉 → 7 块（3 独占 + 3 两两 + 1 三重）；以此类推。

        旧实现是「长边 ÷ 8」的等距网格，与视场毫无关系，项目越大格子越大 ——
        巴纳德环实测一格 **2.94° × 3.14°**，比单片视场 2.24° × 3.99° 还宽，
        一格子盖掉一整片，什么都看不出来。

        算法＝矩形集合的**原子划分**：把每片画幅框的 x / y 边界收集起来排序去重，
        切成小格 → 每格记「覆盖它的片」（位图）→ 覆盖集相同且相邻的格就是同一块。

        ⚠️ 几十个框的边界两两不同，直接切会有上万格（巴纳德环 11380 格），
        画出来全是碎线。故先把挨得极近的边界并成一条（容差 `tol_deg`，约 1/200
        视场 ≈ 1~2 屏幕像素），格数降到千级，视觉上等价。

        Returns:
            `{"cells": [(i, j, x0, y0, x1, y1, mask, count)], "nx", "ny",
              "max", "lo", "hi", "nbox"}`；没有数据时 `None`。
            `mask` 是覆盖该格的片在位图里的位（0＝不在任何画幅框内），
            `count` 是**取景矩形与该格相交的帧数**（重叠区会把两边都算上）。
            `lo` / `hi` 是热力深浅的映射端点（非零格的 5%/95% 分位，见下）。
        """
        boxes = [b for b in (self._gboxes or []) if b[2] > 0 and b[3] > 0]
        pts = self._pts or []
        if not boxes or not pts:
            return None

        rects = []
        xs_raw, ys_raw = [], []
        for gx, gy, bw, bh, _gi, _n, _fi in boxes:
            x0, x1 = gx - bw / 2.0, gx + bw / 2.0
            y0, y1 = gy - bh / 2.0, gy + bh / 2.0
            rects.append((x0, y0, x1, y1))
            xs_raw += [x0, x1]
            ys_raw += [y0, y1]

        def _merge(vals, tol):
            """把间距 ≤ tol 的边界并成一条（取均值），避免切出上万条碎线。"""
            vals = sorted(vals)
            out, grp = [], [vals[0]]
            for v in vals[1:]:
                if v - grp[-1] <= tol:
                    grp.append(v)
                else:
                    out.append(sum(grp) / len(grp))
                    grp = [v]
            out.append(sum(grp) / len(grp))
            return out

        fx = float(self._fx or 0.0) or 1e-6
        fy = float(self._fy or 0.0) or 1e-6
        tol = max(1e-6, min(fx, fy) / 200.0)
        xs = _merge(xs_raw, tol)
        ys = _merge(ys_raw, tol)
        nx, ny = len(xs) - 1, len(ys) - 1
        if nx < 1 or ny < 1:
            return None

        # ① 每格覆盖集：取格中心判断落在哪些画幅框里（格数×框数，千级×几十，够快）
        mask = [[0] * nx for _ in range(ny)]
        for j in range(ny):
            cy = (ys[j] + ys[j + 1]) / 2.0
            row = mask[j]
            for i in range(nx):
                cx = (xs[i] + xs[i + 1]) / 2.0
                m = 0
                for bi, (x0, y0, x1, y1) in enumerate(rects):
                    if x0 <= cx <= x1 and y0 <= cy <= y1:
                        m |= (1 << bi)
                row[i] = m

        # ② 每格帧数：帧的取景矩形与该格相交即算（与旧口径一致）
        acc = [[0] * (nx + 1) for _ in range(ny + 1)]
        for pt in pts:
            cx, cy = float(pt[0]), float(pt[1])
            fpx = float(pt[5]) if len(pt) > 5 and pt[5] else fx
            fpy = float(pt[6]) if len(pt) > 6 and pt[6] else fy
            i0 = bisect.bisect_right(xs, cx - fpx / 2.0) - 1
            i1 = bisect.bisect_left(xs, cx + fpx / 2.0) - 1
            j0 = bisect.bisect_right(ys, cy - fpy / 2.0) - 1
            j1 = bisect.bisect_left(ys, cy + fpy / 2.0) - 1
            i0 = max(0, min(nx - 1, i0))
            i1 = max(0, min(nx - 1, i1))
            j0 = max(0, min(ny - 1, j0))
            j1 = max(0, min(ny - 1, j1))
            if i1 < i0 or j1 < j0:
                continue
            acc[j0][i0] += 1
            acc[j0][i1 + 1] -= 1
            acc[j1 + 1][i0] -= 1
            acc[j1 + 1][i1 + 1] += 1

        counts = [[0] * nx for _ in range(ny)]
        for j in range(ny):                  # 先横向前缀和
            run = 0
            for i in range(nx):
                run += acc[j][i]
                counts[j][i] = run
        for i in range(nx):                  # 再纵向
            run = 0
            for j in range(ny):
                run += counts[j][i]
                counts[j][i] = run

        cells = []
        mx = 0
        vals = []
        for j in range(ny):
            for i in range(nx):
                m = mask[j][i]
                c = counts[j][i]
                if m == 0 and c <= 0:
                    continue
                cells.append((i, j, xs[i], ys[j], xs[i + 1], ys[j + 1], m, c))
                if c > 0:
                    vals.append(c)
                    if c > mx:
                        mx = c
        # ★ 热力深浅的**对照区间**（v3.1.174）：取非零格的 5%~95% 分位，不再拿
        #   「0 ~ 最大值」来映射。原因：几十片的马赛克里各格帧数都挤在 500~1100，
        #   除以最大值只能用到色阶的 43%~100%，最淡那端永远用不上，整片糊成一块
        #   暗红（用户 2026-11-18 报「看不出层次」）。
        #   ⚠️ 只改映射区间，**颜色公式仍是原来的淡红→深红**（用户同一条要求：
        #   「颜色只要红色和原方案一样」）。低于 lo 的格＝最淡，高于 hi 的＝最深。
        if vals:
            vals.sort()
            lo = float(vals[int(len(vals) * 0.05)])
            hi = float(vals[min(len(vals) - 1, int(len(vals) * 0.95))])
        else:
            lo, hi = 0.0, 0.0
        if hi <= lo:
            hi = lo + 1.0
        self._dist_gen = int(getattr(self, "_dist_gen", 0)) + 1
        return {"cells": cells, "nx": nx, "ny": ny, "max": mx,
                "lo": lo, "hi": hi,
                "nbox": len(boxes), "gen": self._dist_gen}


    def _paint_refresh_icon(self, p):
        """在右下角画一个「刷新」箭头（v3.1.137）。

        为什么自己画、不做成按钮：qfw 的 PushButton 在这一格会画出边框和底色，图标
        还会被挤成一小团（用户 2026-10-27 截图报的正是这个）。自绘只花十几行，
        而且颜色 / 粗细 / 悬停反馈全在自己手上。

        图形＝一段圆弧（留 80° 缺口）+ 缺口一端的箭头，颜色：常态灰、悬停品牌蓝。
        """
        r = getattr(self, "_refresh_rect", None)
        if r is None or r.isEmpty():
            return
        c = r.center()
        rad = min(r.width(), r.height()) * 0.30
        hot = bool(getattr(self, "_refresh_hot", False))
        col = QColor(96, 205, 255) if hot else QColor(150, 150, 150)
        pen = QPen(col, 1.7)
        pen.setCapStyle(Qt.RoundCap)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        box = QRectF(c.x() - rad, c.y() - rad, rad * 2.0, rad * 2.0)
        # Qt 角度：0° = 3 点钟方向，逆时针为正，单位 1/16 度
        p.drawArc(box, 40 * 16, 280 * 16)
        # 缺口那一端（40°）接一个**实心三角箭头**，指向切线方向。
        # ⚠️ 一开始画的是两段短线当箭头，实测两条翼几乎重合、看不出是箭头（离屏渲染
        #    放大后才发现的），改用多边形一笔画完整。
        a = math.radians(40.0)
        px = c.x() + rad * math.cos(a)
        py = c.y() - rad * math.sin(a)
        tx, ty = -math.sin(a), -math.cos(a)      # 逆时针切线（屏幕 y 向下）
        nx, ny = -ty, tx                         # 切线的法向
        tipx, tipy = px + tx * rad * 1.05, py + ty * rad * 1.05
        w = rad * 0.55
        poly = QPolygonF([QPointF(px + nx * w, py + ny * w),
                          QPointF(tipx, tipy),
                          QPointF(px - nx * w, py - ny * w)])
        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(col))
        p.drawPolygon(poly)
        p.setBrush(Qt.NoBrush)

    def _paint_stack_dist(self, p, rect_of):
        """把区域划分画在**所有图层之上**（paintEvent 末尾调）。

        v3.1.173：从「等距热力网格」改成「按画幅框覆盖关系的区域划分」。
        填充按帧数走热力（淡红 → 深红），边界只画在覆盖集不同的地方 ——
        1 片独占的块与 2 片重叠的块天然被一条线隔开，一眼能数出重叠结构。
        v3.1.174：深浅按「非零格的 5%~95% 分位」映射（原来 0~最大值只能用到
        色阶一半，整片糊成暗红）；**配色仍是原来的淡红→深红**，没换成别的颜色。

        ⚠️ 为什么先铺 numpy 再一次性 drawImage，而不是逐格 drawRect：巴纳德环
        实测 4788 个非空格，逐格画矩形 + 逐边画线要 **78ms/次**（13fps），拖动和
        滚轮缩放会明显发滞。改成在 RGBA 缓冲里按矩形切片赋值、边界也写像素，
        同样的画面降到几毫秒；缓冲按「尺寸 + 缩放 + 平移」缓存，静止时连重建都省。
        """
        d = self._dist_cache
        if d is None:
            d = self._stack_dist_counts()
            self._dist_cache = d
        if not d or d["max"] <= 0:
            return
        # 深浅映射区间＝非零格的 5%~95% 分位（见 _stack_dist_counts 的说明）。
        # 老缓存没有这两个键时退回「0 ~ 最大值」，行为与 v3.1.173 一致。
        lo = float(d.get("lo", 0.0))
        hi = float(d.get("hi", 0.0))
        if hi <= lo:
            lo, hi = 0.0, max(1.0, float(d["max"]))
        span = hi - lo
        w, h = max(1, self.width()), max(1, self.height())

        def _px(cell):
            """cell → 屏幕像素范围 (x0, y0, x1, y1)，已裁到画布内。"""
            r = rect_of((cell[2] + cell[4]) / 2.0, (cell[3] + cell[5]) / 2.0,
                        cell[4] - cell[2], cell[5] - cell[3])
            x0 = max(0, int(math.floor(r.left())))
            y0 = max(0, int(math.floor(r.top())))
            x1 = min(w, int(math.ceil(r.right())) + 1)
            y1 = min(h, int(math.ceil(r.bottom())) + 1)
            return x0, y0, x1, y1

        key = (w, h, round(self._zoom, 4),
               round(self._pan_x, 2), round(self._pan_y, 2), d.get("gen"))
        buf = getattr(self, "_dist_buf", None)
        if buf is None or getattr(self, "_dist_key", None) != key:
            buf = np.zeros((h, w, 4), np.uint8)
            for cell in d["cells"]:
                c = cell[7]
                if c <= 0:
                    continue
                x0, y0, x1, y1 = _px(cell)
                if x1 <= x0 or y1 <= y0:
                    continue
                _f = min(1.0, max(0.0, (c - lo) / span))
                buf[y0:y1, x0:x1] = (int(215 - 30 * _f), int(130 - 90 * _f),
                                     int(125 - 90 * _f), int(55 + 100 * _f))
            grid = {(cc[0], cc[1]): cc for cc in d["cells"]}
            white = (255, 255, 255, 92)
            for (i, j), cell in grid.items():
                m = cell[6]
                x0, y0, x1, y1 = _px(cell)
                if x1 <= x0 or y1 <= y0:
                    continue
                nb = grid.get((i + 1, j))
                if nb is None or nb[6] != m:
                    buf[y0:y1, x1 - 1:x1] = white
                nb = grid.get((i, j + 1))
                if nb is None or nb[6] != m:
                    buf[y1 - 1:y1, x0:x1] = white
                if i == 0:
                    buf[y0:y1, x0:x0 + 1] = white
                if j == 0:
                    buf[y0:y0 + 1, x0:x1] = white
            self._dist_buf = buf
            self._dist_key = key

        data = buf.tobytes()
        img = QImage(data, w, h, w * 4, QImage.Format_RGBA8888)
        p.drawImage(0, 0, img)

        # 每块写「534帧」—— 格子太窄就不写（写了也是糊成一片）
        p.setPen(QPen(QColor(245, 245, 245, 225)))
        for cell in d["cells"]:
            c = cell[7]
            if c <= 0:
                continue
            r = rect_of((cell[2] + cell[4]) / 2.0, (cell[3] + cell[5]) / 2.0,
                        cell[4] - cell[2], cell[5] - cell[3])
            if r.width() < 34.0 or r.height() < 13.0:
                continue
            p.drawText(r, Qt.AlignCenter, t("%d帧") % c)

    def _sync_prod_btn(self):
        """成品开关的按钮文字 / 提示 / 位置（v3.1.95）。

        文字写的是**按一下会做什么**，不是当前状态 —— 用户 2026-10-24 的原话是
        「只显示线框的时候按钮应该是贴图，载入成品图的时候按钮应该显示线框」。
        字数变了宽度就会变，所以末尾必须重排一次，否则会挤到旁边的「合并」上。
        """
        on = bool(self._prod_on)
        self.btn_prod.setText(t("线框") if on else t("贴图"))
        self.btn_prod.setToolTip(
            t("收起成品图，只看线框和分组（当前：已铺成品图，点图可看大图）") if on
            else t("把每片的成品图铺进画幅框，点图可看大图（当前：只有线框）"))
        self._place_btns()

    def _place_btns(self):
        """把四个小按钮按「成品开关 | 拼接 | 合并 | 拆分」贴在图的右上角。

        宽度按每个按钮自己需要的来（文字宽 + 左右留白），不写死 —— v3.1.94 及
        之前直接用 `sizeHint()`，换成比两字更长的文字时就会被挤成两行。
        v3.1.109：加了「拼接」，仍按各自 sizeHint 横排，窄了整体左移。
        """
        try:
            gap = 8
            btns = (self.btn_prod, self.btn_mosaic, self.btn_merge, self.btn_split)
            h = max(b.sizeHint().height() for b in btns)
            ws = [self._btn_w(b) for b in btns]
            x = max(8, self.width() - 10 - sum(ws) - gap * 3)
            for i, b in enumerate(btns):
                b.setGeometry(x, 10, ws[i], h)
                x += ws[i] + gap
            # ★ v3.1.117：「堆栈分布」单独贴在**左下角**（用户 2026-10-26 截图指定的位置），
            #    放在左下角那行图例（`ly = h − 12`）之上，别压住图例也别挤右上角那排。
            bd = getattr(self, "btn_dist", None)
            if bd is not None:
                bd.setGeometry(12, max(10, self.height() - h - 34),
                               self._btn_w(bd), h)
            # ★ v3.1.137：「刷新成品」是**画布上自绘的图标**（不是控件）—— 这里只算
            #    它的命中矩形：右下角，放在那行读数（`h − 22`）**之上**，别压住读数。
            side = 22.0
            self._refresh_rect = QRectF(
                max(8.0, self.width() - 14.0 - side),
                max(10.0, self.height() - 22.0 - 10.0 - side), side, side)
        except Exception:
            pass

    @staticmethod
    def _btn_w(btn):
        """按钮宽度：文字宽 + 左右留白，且不小于 sizeHint（qfw 自带内边距）。

        写死数字会在换字体 / 换缩放的机器上被挤；这里只兜一个下限，
        多出来的部分由 sizeHint 决定，视觉上和别的按钮一致。
        """
        try:
            need = btn.fontMetrics().horizontalAdvance(btn.text()) + 26
        except Exception:
            need = 0
        return max(int(btn.sizeHint().width()), int(need))

    def _sync_btns(self):
        n = len(self._sel_gis)
        if n >= 2:
            self.btn_merge.setEnabled(not self._merge_block_tip)
            self.btn_merge.setToolTip(self._merge_block_tip
                                      or t("把选中的 %d 个分组并成一组") % n)
        else:
            self.btn_merge.setEnabled(False)
            self.btn_merge.setToolTip(t("选中 2 个以上分组后可合并"))
        self.btn_split.setEnabled(n == 1)
        self.btn_split.setToolTip(t("把选中的那一组按坐标拆成几组")
                                  if n == 1 else t("选中 1 个分组后可拆分"))

    def set_merge_blocked(self, tip=""):
        """外部校验（画幅 / 滤镜不同）→ 置灰「合并」并给出原因。"""
        if (tip or "") != self._merge_block_tip:
            self._merge_block_tip = tip or ""
            self._sync_btns()

    def _pop_split_menu(self):
        """点「拆分」→ 就地弹出「拆成 N 组」，N 受该组帧数限制。"""
        n_frames = 0
        for _cx, _cy, _w, _h, gi, n, _fi in self._areas:
            if gi in self._sel_gis:
                n_frames = max(n_frames, int(n))
        # 最多列到 8 组（再多列表就顶出图外，而且人工划分也不会细到这个程度）
        top = min(8, max(2, n_frames))
        if top < 2:
            return
        menu = RoundMenu(parent=self)
        for k in range(2, top + 1):
            act = Action(t("拆成 %d 组") % k, parent=menu)
            act.triggered.connect(lambda _c=False, kk=k: self.splitRequested.emit(kk))
            menu.addAction(act)
        menu.exec(self.btn_split.mapToGlobal(self.btn_split.rect().bottomLeft()))

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        # 右上角三个按钮：距右 / 上各 10px，并排（成品开关 | 合并 | 拆分）。
        # v3.1.93：原先只有「合并」「拆分」两个；成品图开关也贴在图里，理由同上 ——
        # 它作用的对象就是图里的画幅框，眼睛不用在图和卡头之间来回找。
        # v3.1.95：几何算法收进 `_place_btns()`，换文字后那边也能重排。
        self._place_btns()
        # v3.1.175：窗口尺寸变化**不再整批作废**成品缓存 ——
        # 尺寸已量化到 1.5 倍档位（_quant_long），窗口变一点多半命中同一档；
        # 真跨档了，绘制时用已有档顶替、后台只补缺的那几张。原来这里一清就是
        # 二十几张 PNG 全部重解码，拖一下窗口就卡一阵。
        if self._prod_on and self._prod:
            self._prod_timer.start(280)      # 拖动中一直往后延，停手才去读

    # ---------------- 选中态（双向同步的唯一进出口） ---------------- #
    def selected_groups(self):
        return sorted(self._sel_gis)

    def set_selected(self, gis, notify=False):
        """外部（帧组表）灌入选中的组号。

        `notify=False` 是默认 —— **外部灌入时绝不能再发 `selectionChanged`**，
        否则「表 → 图 → 表」会来回打环（Qt 里表现为选中项抖动 / 递归）。
        """
        try:
            new = {int(g) for g in (gis or [])}
        except (TypeError, ValueError):
            new = set()
        new = {g for g in new if g >= 0}
        if new == self._sel_gis:
            return
        self._sel_gis = new
        self._sync_btns()
        self.update()
        if notify:
            self.selectionChanged.emit(sorted(new))

    # ---------------- 数据入口 ---------------- #
    def set_loading(self, msg=t("正在读取帧头…")):
        self._state = "loading"
        self._msg = msg
        self._pts = []
        self._filters = []
        self._areas = []
        self._gboxes = []
        self._pboxes = []
        self._pbox_base = {}
        self._below = None
        self._hover_gi = -1
        self._sel_gis = set()
        self._anchor_gi = None
        self._drag_gi = -1
        self._mosaic_last_gi = -1
        self._dist_cache = None
        self._moved = False
        self._sync_btns()
        self._hit = []
        self.update()

    def set_empty(self, msg):
        self._state = "empty"
        self._msg = msg
        self._pts = []
        self._filters = []
        self._areas = []
        self._gboxes = []
        self._pboxes = []
        self._pbox_base = {}
        self._below = None
        self._hover_gi = -1
        self._sel_gis = set()
        self._anchor_gi = None
        self._drag_gi = -1
        self._mosaic_last_gi = -1
        self._dist_cache = None
        self._moved = False
        self._sync_btns()
        self._hit = []
        self.update()

    def set_points(self, pts, nights, fx, fy, tol_pct=0.0, canvas_mode="max",
                   filters=None):
        """灌入投影后的点。`pts` ＝ [(x_deg, y_deg, 夜序号, 组号, 滤镜序号,
        该帧视场宽, 该帧视场高)]，已相对质心。

        v3.1.103：点末尾可带**这一帧自己的视场**（度）。大框（画幅三档）按组取它算，
        不再用下面那两个全项目统一的 `fx/fy` —— 项目里混着整幅与半幅的组时，
        统一值会让半幅组被画成整幅大小。老数据短元组也认（退回统一值）。

        `fx` / `fy` 是**全项目通用的一整幅视场**（度）—— 门槛圆由它乘门槛% 派生，
        所以改门槛时只调 `set_tol` 就够，不必重灌数据。
        `filters` 是滤镜名列表（序号对应 `pts` 第 5 位），决定画幅框的颜色。
        """
        self._pts = list(pts)
        self._dist_cache = None      # v3.1.117：点集变了，网格要重算
        self._nights = list(nights)
        self._filters = list(filters or [])
        self._fcolor = _filter_color_map(self._filters)
        self._fx, self._fy = float(fx), float(fy)
        self._tol_pct = float(tol_pct)
        self._hx = self._fx * self._tol_pct / 100.0
        self._hy = self._fy * self._tol_pct / 100.0
        self._r_thr = min(self._hx, self._hy)     # 门槛圆直径（短边 × 门槛%）
        self._canvas_mode = canvas_mode or "max"
        self._rebuild_boxes()
        self._hover_gi = -1
        self._sel_gis = set()
        self._anchor_gi = None
        self._sync_btns()
        self._state = "ready"
        self._msg = ""
        self.update()

    def set_tol(self, tol_pct):
        """门槛改了 → 只换门槛圆尺寸并重画（纯内存，不重读素材）。"""
        pct = float(tol_pct)
        hx, hy = self._fx * pct / 100.0, self._fy * pct / 100.0
        if (abs(hx - self._hx) < 1e-9 and abs(hy - self._hy) < 1e-9
                and abs(pct - self._tol_pct) < 1e-12):
            return
        self._hx, self._hy = hx, hy
        self._r_thr = min(hx, hy)
        self._tol_pct = pct
        if self._state == "ready":
            self.update()

    def set_canvas_mode(self, mode):
        """处理卡里的画幅档变了 → 只重算分组框，不动门槛（纯内存）。"""
        mode = mode or "max"
        if mode == self._canvas_mode:
            return
        self._canvas_mode = mode
        self._rebuild_boxes()
        if self._state == "ready":
            self.update()

    # ---------------- 成品图铺底（v3.1.93） ---------------- #
    #
    # 用户 2026-10-24：「可不可以在漂移预览图里面把每个对应的成品预览照片放进去。
    # 画框不动成品的预览图全部放在画框的下面，不要把画框遮住了」「加一个按钮就是让
    # 用户可以开关成品预览」——「放在下面」指的是**图层**：图先画、框线后画，图铺满
    # 框但框线压在上面，所以框一点没被遮住。
    # 配套三件：右上角「成品图」开关（默认开）、点图跳大图（`productClicked`）、
    # 后台按目标尺寸解码（成品 PNG 单张十几 MB，整张读回来再缩会把界面冻住）。

    def set_products(self, mapping, force=False):
        """灌入「组号 → 成品」—— 每项可以是位图路径，也可以是
        `{path, x, y, w, h}`（v3.1.94：带画布真值就用真值，不带走估算）。

        映射由外部算（`_GroupMapMixin._groupmap_products()`）—— 本控件不认识
        `_g<N>` 这个命名：那是历史序号，跟当前第几片对不上（见 `project_model`
        模块头那条警告）。

        Args:
            force: True 时**即使数据与现有完全一样也照样作废旧位图**（v3.1.136）。
                刷新成品要用它 —— 堆栈重跑可能覆盖内容、却因为路径/尺寸没变而
                被下面的「一样就早退」跳过去，图就一直显示旧的那张。
        """
        new = {}
        for k, v in (mapping or {}).items():
            if not v:
                continue
            try:
                gi = int(k)
            except (TypeError, ValueError):
                continue
            if isinstance(v, dict):
                path = str(v.get("path") or "")
                if not path:
                    continue
                rec = {"path": path}
                try:
                    rec["x"] = float(v["x"])
                    rec["y"] = float(v["y"])
                    rec["w"] = float(v["w"])
                    rec["h"] = float(v["h"])
                    # v3.1.101：画面校准的修正量，组框要用（见 `_rebuild_boxes`）
                    if v.get("ddx") is not None:
                        rec["ddx"] = float(v["ddx"])
                        rec["ddy"] = float(v["ddy"])
                    # v3.1.109：手拼偏移（度）—— 摆放＝成品头坐标 + 它
                    if v.get("mdx") is not None:
                        rec["mdx"] = float(v["mdx"])
                    if v.get("mdy") is not None:
                        rec["mdy"] = float(v["mdy"])
                    if rec["w"] <= 0 or rec["h"] <= 0:
                        for kk in ("x", "y", "w", "h"):
                            rec.pop(kk, None)
                except (KeyError, TypeError, ValueError):
                    pass                # 老成品没几何 → 退回估算
                new[gi] = rec
            else:
                new[gi] = {"path": str(v)}
        if new == self._prod and not force:
            return
        self._prod = new
        self._clear_pixmaps()     # 路径和框尺寸都可能变，旧位图一律作废
        self._rebuild_boxes()     # 画布真值进了框尺寸 → 必须重算框
        self.update()

    def refresh_pixmaps(self):
        """作废已解码的成品位图缓存并重画（v3.1.136）。

        刷新成品时必须单独调一次：`set_products(force=True)` 已经清过一轮，但如果
        外部只换了文件内容、`_prod` 数据一模一样，就靠这个方法把内存里那张旧图踢掉。
        """
        try:
            self._clear_pixmaps()
            self.update()
        except Exception:
            traceback.print_exc()

    @staticmethod
    def _prod_path(rec):
        """成品记录 → 位图路径（兼容老形状：直接给字符串）。"""
        if isinstance(rec, dict):
            return str(rec.get("path") or "")
        return str(rec or "")

    def set_products_on(self, on):
        """开关成品图（按钮 toggled 走这里；外部也可以直接调，不会回发按钮信号）。"""
        on = bool(on)
        if on == self._prod_on:
            return
        self._prod_on = on
        if self.btn_prod.isChecked() != on:
            self.btn_prod.blockSignals(True)
            self.btn_prod.setChecked(on)
            self.btn_prod.blockSignals(False)
        # 文字即动作：写「按一下会变成什么」。按钮的勾选态只在悬停 / 按下时换底，
        # 常态几乎看不出来，单靠 checked 判断不了「现在开还是关」，所以让文字自己说话。
        self._sync_prod_btn()
        self.update()

    def products_on(self):
        return bool(self._prod_on)

    def _clear_pixmaps(self):
        """作废全部成品位图缓存（v3.1.175 收口）。

        原先三处各自写 `_pm.clear() + _pm_req.clear()`，加了「每组的尺寸登记表」
        后必须一起清，否则登记表里留着已经不存在的键，`_pm_nearest()` 会取到空。
        """
        self._pm.clear()
        self._pm_req.clear()
        self._pm_by_gi.clear()
        self._pm_use.clear()

    @staticmethod
    def _quant_long(long_side):
        """把长边像素**向上**对齐到 1.5 倍一档，返回该档的长边值（v3.1.175）。

        只按**长边一维**定档，另一维由原图比例在解码时算 —— 因为宽高分别取整会
        抖动（同一档算出 119 和 120 两个键，缓存就白存了，第一版实测 15 格跨 9 次）。

        为什么取「所在区间的上界」而不是「不小于目标的最小档」：后者会把目标压
        在档位边界上，滚一格（1.15×）就跨过去。取上界后一档覆盖 1~1.5 倍范围，
        而 1.15³ ≈ 1.52 > 1.5 → 最多滚 3 格才跨一次。

        Args:
            long_side: 目标显示尺寸的长边（屏幕像素，整数或浮点）。

        Returns:
            档位长边（int），落在 `_PROD_PX_BASE × _PROD_PX_STEP**k` 上，封顶 2800。
        """
        v = float(max(4, int(long_side)))
        if v >= _PROD_PX_CAP:
            return int(_PROD_PX_CAP)
        k = int(math.floor(math.log(v / _PROD_PX_BASE) / math.log(_PROD_PX_STEP)))
        k = max(0, k)
        return int(min(_PROD_PX_CAP, _PROD_PX_BASE * (_PROD_PX_STEP ** (k + 1))))

    def _pm_nearest(self, gi, q):
        """该组**已缓存**的、档位最接近 q 的那张（缩放时顶替用）。

        没这一步的话，滚轮每动一格目标尺寸就变、缓存必落空，而落空的分支是
        `continue`（这一帧不画）—— 缩放时贴图会一片片消失，等后台解码完才回来。
        顶替的图由 `drawPixmap` 平滑缩放到目标矩形，所以只是「暂时略糊」，
        不会闪、不会空。

        Args:
            gi: 组号。
            q: 目标档位长边。

        Returns:
            QPixmap | None。同组完全没缓存时返回 None（该片这一帧确实没东西可画）。
        """
        gi = int(gi)
        best, best_key = None, None
        for q2 in self._pm_by_gi.get(gi, ()):
            pm = self._pm.get((gi, q2))
            if pm is None:                       # None＝读不出来的那次，跳过
                continue
            # 距离相同时优先**大的**：放大方向宁可清晰一点，别用更小的图硬撑
            key = (abs(q2 - q), -q2)
            if best_key is None or key < best_key:
                best, best_key = pm, key
        return best

    def _on_prod_ready(self, gi, q, img):
        """后台读完一张（队列连接 → 主线程执行）：转 QPixmap 缓存并重画。

        `q` 是**档位长边**（不是解码后的实际像素）—— 缓存键只用它，
        这样同一档内框尺寸抖几个像素也不会换键、不会重解码。
        """
        gi, q = int(gi), int(q)
        key = (gi, q)
        self._pm_req.discard(key)
        # QPixmap 只能在 GUI 线程建：解码放子线程（QImage），转 QPixmap 留在这里。
        if img is None or img.isNull():
            self._pm[key] = None          # 记成读不出来，别每次重画都再排一遍队
        else:
            self._pm[key] = QPixmap.fromImage(img)
            # 登记该档，并保证每组最多留 _PROD_PX_KEEP 档（淘汰最久未用）
            lst = self._pm_by_gi.setdefault(gi, [])
            if q not in lst:
                lst.append(q)
            self._pm_seq += 1
            self._pm_use[key] = self._pm_seq
            while len(lst) > _PROD_PX_KEEP:
                lst.sort(key=lambda v: self._pm_use.get((gi, v), 0))
                old = lst.pop(0)
                self._pm.pop((gi, old), None)
                self._pm_use.pop((gi, old), None)
        self.update()

    def _flush_products(self):
        """防抖到点：把这一轮缺的图排进后台队列。"""
        want = list(self._prod_want or [])
        if want:
            self._ensure_pixmaps(want)

    def _ensure_pixmaps(self, want):
        """缺哪张就后台读哪张。

        `want` ＝ [(组号, 路径, 档位长边 q)]。用 `QImageReader.setScaledSize()`
        让 Qt **在解码阶段就缩到目标尺寸** —— 成品 PNG 动辄 2000×3700、单张十几 MB，
        先整张读进来再缩会在主线程卡好几秒，十几张一起能把窗口冻住。

        ★ v3.1.175：`want` 里只有**档位长边**，另一维在这里按原图比例算 ——
        这样缓存键 `(组号, q)` 与框的像素抖动无关，同一档永远不会重解码。
        """
        todo = []
        for gi, path, q in want:
            q = int(q)
            if q < 4:
                continue
            key = (int(gi), q)
            if key in self._pm or key in self._pm_req:
                continue
            self._pm_req.add(key)
            todo.append((int(gi), str(path), q))
        if not todo:
            return

        def _work():
            for gi, path, q in todo:
                img = QImage()
                try:
                    rd = QImageReader(path)
                    rd.setAutoTransform(True)
                    sz = rd.size()
                    if sz.isValid() and sz.width() > 0 and sz.height() > 0:
                        # 长边对齐到档位 q，短边按原图比例（不直接按屏幕矩形，
                        # 避免框的像素抖动把同一档拆成两个缓存键）
                        if sz.width() >= sz.height():
                            w = q
                            h = max(1, int(round(q * sz.height() / float(sz.width()))))
                        else:
                            h = q
                            w = max(1, int(round(q * sz.width() / float(sz.height()))))
                        rd.setScaledSize(QSize(max(1, w), max(1, h)))
                    img = rd.read()
                except Exception:
                    img = QImage()
                try:
                    self._prodReady.emit(gi, q, img)
                except RuntimeError:
                    return            # 页面已销毁：静默丢弃

        try:
            threading.Thread(target=_work, name="groupmap-products",
                             daemon=True).start()
        except Exception:
            for gi, _p, q in todo:
                self._pm_req.discard((gi, q))

    # ---------------- 内部：分组框 ---------------- #
    def _rebuild_boxes(self):
        """按组号聚合帧点 → 每组两个框。

        · **组框**（`_areas`）＝ 该组所有帧指向的包围框（只算跨度、不加视场），
          表达「这一组拍在哪儿、内部漂了多远」；
        · **大框**（`_gboxes`）＝ 按画幅档折算**堆栈会得到的画幅大小**（`min` 交集 /
          `cog` 重心 / `max` 并集）。★ v3.1.103 起**永远**用项目当前的分组与画幅档算，
          不再被成品头真值顶掉；视场用**这一组自己的**，不用全项目统一值。
        · **成品框**（`_pboxes`）＝ 成品图的摆放框。★★ v3.1.109（用户 2026-10-25
          拍板改「乙」）：**中心取成品文件头里的原始坐标**（`groupmap_products()`
          算好的 `rec["x"]/["y"]`）**加手动偏移**，**边长仍取成品文件里的真实
          画幅**。为什么不再用跨度中点：原始帧坐标算不准是共识，成品头坐标是
          引擎堆栈时按参考帧写下的**同一套口径**，至少各片之间彼此一致；剩下拼不齐
          的零头由「拼接模式」让用户拿画面内容手工调（偏移存盘、不进可视范围）。
          手动偏移只挪图、不挪组框 —— 框表达的还是帧头的指向。
        · 未分组帧（组号 < 0）只出一个灰色虚线的组框（`_below`）。

        两个框都带**滤镜序号** —— 颜色按滤镜取，不再按组号循环（见模块 docstring）。
        """
        acc = {}
        gfov = {}                    # 组号 → 该组自己的视场（取组内最大的一幅）
        by_gi = {}                   # v3.1.208：组号 → [(x, y, 滤镜序号)]（画单帧点用）
        for pt in self._pts:
            x, y, _ni, gi, fi = pt[0], pt[1], pt[2], pt[3], pt[4]
            by_gi.setdefault(gi, []).append((x, y, fi))
            if len(pt) > 6:
                _pfx, _pfy = float(pt[5] or 0.0), float(pt[6] or 0.0)
                if _pfx > 0.0 and _pfy > 0.0:
                    _o = gfov.get(gi)
                    gfov[gi] = ((_pfx, _pfy) if _o is None
                                else (max(_o[0], _pfx), max(_o[1], _pfy)))
            a = acc.get(gi)
            if a is None:
                acc[gi] = [x, x, y, y, 1, fi]
            else:
                a[4] += 1               # 该组帧数（点击标签要显示）
                if x < a[0]:
                    a[0] = x
                elif x > a[1]:
                    a[1] = x
                if y < a[2]:
                    a[2] = y
                elif y > a[3]:
                    a[3] = y
        boxes, areas, below, pboxes = [], [], None, []
        pbase = {}                   # 组号 → 成品图布局中心（不含手动偏移，v3.1.109）
        for gi in sorted(acc):
            x0, x1, y0, y1, n, fi = acc[gi]
            cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
            span_x, span_y = x1 - x0, y1 - y0
            # 组框：**组内帧中心的包围框**（只含跨度，不再加一整幅视场）。
            # ★ 为什么不加视场：门槛判据就是「组内中心点距离 < 短边×门槛%」，画中心
            #   跨度才能直接跟门槛圆比大小；加了视场后 9 个框几乎完全重合（实测重叠
            #   87%+），无论怎么配色都只会叠成一团（v3.1.40 首版就是这么糊的）。
            # 极小尺寸兜底：跨度可能只有视场的百分之一二，给个 5% 视场的下限才看得见。
            aw = max(span_x, self._fx * 0.05)
            ah = max(span_y, self._fy * 0.05)
            if gi < 0:
                below = (cx, cy, aw, ah)
                continue
            # ★★ v3.1.101：这一片若做过画面校准，组框要**跟着挪同一个量**。
            #    组框本身是用帧头 RA/DEC 算的包围框 —— 帧头不准，框就跟着不准；
            #    以前只挪了贴图和画幅框，于是「图对了、框留在原处」，实测差到 1.9°。
            rec = self._prod.get(gi) or {}
            ddx = float(rec.get("ddx") or 0.0)
            ddy = float(rec.get("ddy") or 0.0)
            areas.append((cx + ddx, cy + ddy, aw, ah, gi, n, fi))
            # ★★ v3.1.109（用户 2026-10-25 拍板「乙」）：成品图位置＝**成品文件头
            #    里的原始坐标**（`groupmap_products()` 算好的 `rec["x"]/["y"]`，
            #    不套坐标共模修正）**加手动偏移**（拼接模式拖出来的，`mdx/mdy`）。
            #    边长仍用成品文件里的真实画幅。布局中心另存 `_pbox_base` ——
            #    可视范围只认它，于是拖动贴图不会让全图缩放抖动。
            #    ⚠️ 不动堆栈与参考帧选择（归处理卡控件管）；`rec["x"]/["y"]` 同时
            #    仍供成品预览与校准指纹使用。
            if "x" in rec:
                bx, by = float(rec["x"]), float(rec["y"])
                mx = float(rec.get("mdx") or 0.0)
                my = float(rec.get("mdy") or 0.0)
                pboxes.append((bx + mx, by + my,
                               float(rec["w"]), float(rec["h"]), gi, n, fi))
                pbase[gi] = (bx, by)
            # ★★ v3.1.103：大框**一律由画幅三档算出来**，不再被成品头真值顶掉。
            #    用户 2026-10-24 定调：「漂移预览是前置工作，框是主、图是客」——
            #    大框 = 这一组按当前画幅档出片时的画幅大小，用来表达组与组的
            #    位置关系。以前有成品就换成成品头真值（v3.1.94），于是切画幅档
            #    对已有成品的那些组毫无反应，大框也就不是「画幅」了。
            bfx, bfy = gfov.get(gi) or (self._fx, self._fy)
            bw, bh = _canvas_extent(self._canvas_mode, span_x, span_y, bfx, bfy)
            if bw <= 0 or bh <= 0:          # 最小化档被压没了：这一组画不出大框
                continue                    # 但成品框已经进了 `pboxes`，贴图照旧
            boxes.append((cx, cy, bw, bh, gi, n, fi))
        # 提示词第一档：**大框先画、小框后画**（面积降序）—— 小框压在大框上，
        # 否则小框的边会被大框的半透明填充盖住，看着发灰。
        areas.sort(key=lambda b: b[2] * b[3], reverse=True)
        boxes.sort(key=lambda b: b[2] * b[3], reverse=True)
        pboxes.sort(key=lambda b: b[2] * b[3], reverse=True)
        self._areas = areas
        # v3.1.173：画幅框一变，堆栈分布的划分就得重算。但不能无脑清 —— 拼接模式
        # 拖动贴图时每个 mousemove 都会走这里，而贴图偏移不影响画幅框，无脑清等于
        # 每帧白算一次划分（千级格子，几十毫秒，拖起来明显发滞）。故按几何签名
        # 比一下，只有真的变了才让缓存失效。
        _sig = tuple((round(b[0], 4), round(b[1], 4), round(b[2], 4),
                      round(b[3], 4), b[4]) for b in boxes)
        if _sig != getattr(self, "_gbox_sig", None):
            self._gbox_sig = _sig
            self._dist_cache = None
        self._gboxes = boxes
        self._pboxes = pboxes
        self._pbox_base = pbase
        self._below = below
        self._pt_marks = self._outlier_marks(by_gi)

    @staticmethod
    def _outlier_marks(by_gi):
        """每帧一个标记 → `[(x, y, gi, fi, 是否离群), ...]`（v3.1.208）。

        为什么需要它：组框只表达「这一组拍在哪儿、范围多大」，框里哪几帧跑偏了
        完全看不出来。用户 2026-12-06 就是靠这个找离群帧的（SH2-273 有 3 帧偏了
        370px，把最小化画幅从 1990 压到 1409）。

        离群判据：按到**本组质心**的距离排序，只把最远的 `max(3, 1%)` 帧标红。
        为什么不用「95% 分位」：792 帧里那是 39 帧，密集区边缘全被标红，图上糊成
        一片，反而看不出真正跑偏的那几帧。固定取最远的极少数，永远可辨认。
        组内帧数太少（<20）时不标 —— 十几帧里「偏得远」没有统计意义。

        Args:
            by_gi: `{组号: [(x, y, 滤镜序号), ...]}`。

        Returns:
            list：可直接按屏幕坐标画的点标记。
        """
        marks = []
        for gi, items in (by_gi or {}).items():
            n = len(items)
            if n < 20:
                marks.extend((x, y, gi, fi, False) for x, y, fi in items)
                continue
            cx = sum(p[0] for p in items) / float(n)
            cy = sum(p[1] for p in items) / float(n)
            ds = [math.hypot(p[0] - cx, p[1] - cy) for p in items]
            k = max(3, int(n * 0.01))
            hot = set(sorted(range(n), key=lambda i: -ds[i])[:k])
            for i, (x, y, fi) in enumerate(items):
                marks.append((x, y, gi, fi, i in hot))
        return marks

    # ---------------- 绘制 ---------------- #
    def _fcol(self, fi):
        """滤镜序号 → 荧光色（越界退回中性灰白，不抛异常）。"""
        try:
            nm = self._filters[int(fi)]
        except (IndexError, TypeError, ValueError):
            return QColor(_FILTER_COLORS[""])
        return QColor(self._fcolor.get(nm) or _FILTER_COLORS[""])

    def _fname(self, fi):
        """滤镜序号 → 显示名（空名说「未标注」）。"""
        try:
            return str(self._filters[int(fi)] or "") or t("未标注")
        except (IndexError, TypeError, ValueError):
            return t("未标注")

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        w, h = max(1, self.width()), max(1, self.height())
        # 底：比卡片再深一档的圆角块（内嵌区的观感），边框与卡片同色系
        p.setPen(QPen(QColor("#3a3a3a"), 1))
        p.setBrush(QBrush(QColor("#232323")))
        p.drawRoundedRect(QRectF(0.5, 0.5, w - 1.0, h - 1.0), 6.0, 6.0)

        f = QFont(self.font())
        f.setPixelSize(11)
        p.setFont(f)

        if self._state != "ready" or not self._pts:
            p.setPen(QPen(QColor(_TEXT_DIM)))
            p.drawText(self.rect(), Qt.AlignCenter,
                       self._msg or (t("正在读取帧头…") if self._state == "loading"
                                     else t("还没有帧组 —— 先扫描素材")))
            return

        # 选中集合：贴图层也要用（拼接模式的透明度/高亮），提前算好。
        # 表→图联动走 `set_selected()`， hover 只作无选中时的临时提示。
        hots = set(self._sel_gis)
        if not hots and self._hover_gi >= 0:
            hots = {self._hover_gi}

        # 可视范围：至少要容得下一整幅视场 —— 成品画幅框就是「视场 + 跨度」，
        # 若只按组中心框取范围，那些框会一路超出画布被裁掉。
        max_x = max([abs(cx) + bw / 2.0
                     for cx, _cy, bw, _bh, _g, _n, _f in self._areas]
                    + [self._hx / 2.0, self._fx / 2.0, 1e-6])
        max_y = max([abs(cy) + bh / 2.0
                     for _cx, cy, _bw, bh, _g, _n, _f in self._areas]
                    + [self._hy / 2.0, self._fy / 2.0, 1e-6])
        # v3.1.103：成品框（堆栈时的参数）与项目当前设置不一致时可能伸到外面，
        # 可视范围要把它一起算进来，否则图会被画布裁掉一半。
        for gx, gy, bw, bh, _g, _n, _f in self._gboxes:
            max_x = max(max_x, abs(gx) + bw / 2.0)
            max_y = max(max_y, abs(gy) + bh / 2.0)
        # ★★ v3.1.109：成品图算可视范围只用**布局中心**（`_pbox_base`，不含手动
        #    偏移）—— 否则拼接模式里拖一下贴图，范围就变、缩放 s 就变，整张图
        #    跟着抖，根本没法精细对位。
        for gx, gy, bw, bh, gi, _n, _f in self._pboxes:
            b = self._pbox_base.get(gi)
            if b is not None:
                gx, gy = b
            max_x = max(max_x, abs(gx) + bw / 2.0)
            max_y = max(max_y, abs(gy) + bh / 2.0)
        if self._below is not None:
            bx, by, bw, bh = self._below
            max_x = max(max_x, abs(bx) + bw / 2.0)
            max_y = max(max_y, abs(by) + bh / 2.0)
        pad = 18.0
        # 每方向留 12% 余量，框不至于贴着边框
        s = min((w - 2 * pad) / (2.0 * max_x * 1.12),
                (h - 2 * pad) / (2.0 * max_y * 1.12))
        # v3.1.173：滚轮缩放叠在「适应窗口」这一档上；平移按屏幕像素偏移。
        s *= self._zoom
        # v3.1.109：记下当前缩放 —— 拖动 / 方向键微调要把「像素」换算成「度」
        self._s = s if s > 1e-6 else 1.0
        cx0, cy0 = w / 2.0 + self._pan_x, h / 2.0 + self._pan_y

        def rect_of(x, y, bw, bh):
            """(中心, 宽, 高) → 屏幕矩形。

            ★★ v3.1.112：**屏幕 x 向西为正**（原来向东为正）。
            坐标 x 是**东向**（`rec["x"]＝(ra−ra0)·cosδ + dx`，RA 大 = 东 = x 大），
            图像内容却是「北在上、东在左」（FITS 列号增大 = 赤经减小，
            CD1_1<0 在 98/98 个解算帧上实测成立）。两者原本对着干 —— 贴图铺上去
            就是左右镜像的。这里把 x 反过来，于是屏幕左 = 东，与图像内容一致；
            贴图不用翻转、`dx` 的负号也保持（两者配套才对得齐）。
            顺带：屏幕左 = 东、上 = 北，正好是天图的标准朝向。
            屏幕 y 向下，故上下取反。
            """
            x1, x2 = cx0 - (x + bw / 2.0) * s, cx0 - (x - bw / 2.0) * s
            y1, y2 = cy0 - (y + bh / 2.0) * s, cy0 - (y - bh / 2.0) * s
            # 取 min/max 兜住方向反转后 x1 > x2 的情况（QRectF 负宽会画不出来）
            return QRectF(QPointF(min(x1, x2), min(y1, y2)),
                          QPointF(max(x1, x2), max(y1, y2)))

        # ⓿ 成品图：铺在画幅框**里面**，且画在所有框**之前**（z 序在下层）。
        #    用户 2026-10-24：「成品的预览图全部放在画框的下面，不要把画框遮住了」。
        #    没有成品的那一片留空、只显示框 —— 正好一眼看出「哪几片还没堆」。
        self._prod_hit = []
        if self._prod_on and self._prod:
            want = []
            p.setRenderHint(QPainter.SmoothPixmapTransform, True)
            # ★★ v3.1.103：成品图贴**它自己那个框**（`_pboxes`，成品头里堆栈时的
            #    中心与边长），不是大框。大框跟项目当前设置走，成品图跟它自己
            #    堆栈时的设置走 —— 两边一致时两者重合，改了画幅档/分组时才分开，
            #    而且分开是**对的**：图本来就不是按现在这套参数堆出来的。
            #    老成品头没有几何的组退回它的「估出来」的大框（`_gboxes`），
            #    总比不显示强。
            _pgeo = {b[4]: b for b in self._pboxes}
            _order = list(self._pboxes) + [b for b in self._gboxes
                                           if b[4] not in _pgeo]
            # ★★ v3.1.113：正在拖的那片 / 最后挪过的那片**排到末尾**（最后画＝压在
            #    最上面）。QPainter 没有 z-order，绘制顺序就是层级 —— 不置顶的话，
            #    半透明的被拖片会被旁边的不透明片盖住，根本看不见自己在挪什么。
            # ★★ v3.1.115：优先级定成「正在拖的 > 只选中一片时的那片 > 最后挪过的」。
            #    用户在**帧组表**里点某一片，漂移图里它就立刻浮到最上层（表→图走
            #    `set_selected()`，那边已经 `update()`，所以是即时的）。
            #    用 `_sel_gis` 而不是 `hots` —— `hots` 含鼠标悬停，划过去就换层会跳。
            _top = self._drag_gi if self._drag_gi >= 0 else -1
            if _top < 0 and len(self._sel_gis) == 1:
                _top = next(iter(self._sel_gis))
            if _top < 0:
                _top = self._mosaic_last_gi
            if _top >= 0:
                _order.sort(key=lambda b: 1 if b[4] == _top else 0)
            for gx, gy, bw, bh, gi, _n, _fi in _order:
                path = self._prod_path(self._prod.get(gi))
                if not path:
                    continue
                r = rect_of(gx, gy, bw, bh)
                self._prod_hit.append((r, gi))
                iw, ih = int(round(r.width())), int(round(r.height()))
                if iw < 4 or ih < 4:
                    continue
                # ★★ v3.1.175：缓存键只用**档位长边**，不再带精确像素。
                #    原来键里带 (宽, 高)，滚轮每滚一格（1.15×）尺寸就变，可见的
                #    十几张图全部重新解码（每张 PNG 15~23MB）—— 这就是「缩放时
                #    重新加载」。按 1.5 倍一档后最多 3 格才跨一档，其余命中缓存。
                q = self._quant_long(max(iw, ih))
                key = (gi, q)
                pmx = self._pm.get(key)
                if pmx is None:
                    if key not in self._pm:              # None＝确定读不出来，别再排
                        want.append((gi, path, q))
                    # ★★ 这一帧先拿该组**已有的**档顶着（drawPixmap 会平滑缩放到
                    #    目标矩形）。原来未命中的分支直接 continue＝这一帧不画，
                    #    于是缩放时贴图一片片消失再冒出来，看着就像在重新加载。
                    pmx = self._pm_nearest(gi, q)
                    if pmx is None:
                        continue
                # ★★ v3.1.114：拼接模式只分两种状态，口径统一成
                #    「**要动的那片半透明、其余一律不透明**」：
                #      · 选中某片（静止）→ 那一片半透明、其余不透明
                #      · 拖动中 → 被拖那片半透明、其余不透明
                #      · 一片都没选 → 全部常态半透明（浏览用）
                #    为什么是「要动的透明」而不是「要动的清晰」：挪的那片必须能透出
                #    底下那张参照图，才看得见两边的星点对没对上。用户 2026-10-26 两次强调。
                op = 1.0
                if self._mosaic_on:
                    if self._drag_gi >= 0:
                        op = (_MOSAIC_OP_DRAG if gi == self._drag_gi else 1.0)
                    elif hots:
                        op = (_MOSAIC_OP_DRAG if gi in hots else 1.0)
                    else:
                        op = _MOSAIC_OP_IDLE
                if op < 0.999:
                    p.setOpacity(op)
                p.drawPixmap(r, pmx, QRectF(0.0, 0.0, float(pmx.width()),
                                            float(pmx.height())))
                if op < 0.999:
                    p.setOpacity(1.0)
                # 选中那片：滤镜色粗边 —— 拼接时「哪片是当前选中的」要一眼看出
                if self._mosaic_on and gi in hots:
                    col = self._fcol(_fi)
                    col.setAlpha(235)
                    p.setPen(QPen(col, _MOSAIC_HOT_W))
                    p.setBrush(Qt.NoBrush)
                    p.drawRect(r)
                # 每只角上标「第N片」（拼接时框线不画了，图自己就是框，
                # 编号跟着图走；太小的一片不写，写了也是糊成一团）
                if self._mosaic_on and r.width() > 46.0 and r.height() > 26.0:
                    p.setPen(QPen(QColor(255, 255, 255, 215)))
                    p.setBrush(Qt.NoBrush)
                    p.drawText(QRectF(r.left() + 5.0, r.top() + 3.0, 56.0, 13.0),
                               Qt.AlignLeft | Qt.AlignVCenter, t("第%d片") % (gi + 1))
            self._prod_want = want
            if want and not self._prod_timer.isActive():
                # 不在 paintEvent 里直接起线程（槽里 update() 等于绘制中重入），
                # 也不立刻排队 —— 交给防抖定时器，拖窗口时才不会排几千次。
                self._prod_timer.start(150)

        # ① 组框：每组一个（同色半透明填充 + 1px 同色描边），颜色＝**该组的滤镜色**。
        #    v3.1.40：原先是「每帧一个取景框」—— 5888 帧 × 4 条边 ≈ 2.3 万条线叠在
        #    同一小块区域，必然糊成彩色密网。改成并集外轮廓后线数＝组数×2。
        # v3.1.58：选中是**集合**；没选中时退化成「鼠标所在的那一组」（悬停仍作临时提示）
        # （`hots` 在绘制开头算好，贴图层也要用）
        hit = []
        # v3.1.98：铺着成品图 → 框线/色块整体压到 20%（选中 / 悬停的不压）
        prod = bool(self._prod_on and self._prod)
        a_fill = _FILL_ALPHA_PROD if prod else _FILL_ALPHA
        a_stroke = _STROKE_ALPHA_PROD if prod else _STROKE_ALPHA
        a_canvas = _CANVAS_ALPHA_PROD if prod else _CANVAS_ALPHA
        for cx, cy, bw, bh, gi, n, fi in self._areas:
            r = rect_of(cx, cy, bw, bh)
            hit.append((r, gi, n))
            dim = _DIM_IDLE if not hots else (1.0 if gi in hots else _DIM_OTHER)
            col = self._fcol(fi)
            col.setAlpha(int((_FILL_ALPHA_HOT if gi in hots
                              else a_fill) * dim))
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(col))
            p.drawRect(r)
        # 描边单独走一遍：先把所有色块填完再描边，免得后画的块盖掉前一块的边
        p.setBrush(Qt.NoBrush)
        for cx, cy, bw, bh, gi, _n, fi in self._areas:
            dim = _DIM_IDLE if not hots else (1.0 if gi in hots else _DIM_OTHER)
            col = self._fcol(fi)
            col.setAlpha(int((_STROKE_ALPHA if gi in hots else a_stroke) * dim))
            p.setPen(QPen(col, _STROKE_W_HOT if gi in hots
                          else _STROKE_W))
            p.drawRect(rect_of(cx, cy, bw, bh))
        self._hit = hit

        # ①b 单帧位置：**v3.1.220 起默认不画**（用户 2026-12-08：「漂移框里的点，
        #     不要绘制」）。v3.1.208 曾画过每帧一个小点、最远的 1% 标红，用来找离群帧；
        #     后来坐标改成真实位移、组框已经能把「拍在哪儿、范围多大」说清楚，点反而
        #     把框内糊成一片。`_pt_marks` 仍在算（几十微秒），要恢复只需把下面这段
        #     放出来：
        #
        #     marks = getattr(self, "_pt_marks", None) or []
        #     if marks:
        #         path_n, path_o = QPainterPath(), QPainterPath()
        #         for x, y, _gi, _fi, bad in marks:
        #             sx, sy = cx0 - x * s, cy0 - y * s
        #             (bad → path_o 3.2px 红 / 否则 path_n 1.4px 灰)
        #         p.setPen(Qt.NoPen)
        #         p.setBrush(QColor(236, 236, 236, 85)); p.drawPath(path_n)
        #         p.setBrush(QColor("#e06c75"));        p.drawPath(path_o)

        # ② 成品画幅框：**每个分组都画**（v3.1.41，用户 2026-10-17 定）。
        #    边长＝按处理卡「画幅」档折算的成品大小；颜色＝该组的滤镜色 ——
        #    切一档画幅就能直接看到「这一片最终出片多大」。
        #    只描边不填色：`max` 档下这些框本身就有好几个组那么大，填色会把底下全糊掉。
        #    未锁定时全部按满强度画（不再「悬停才显示」）；悬停 / 锁定的那一组加粗。
        # ★★ v3.1.109：拼接模式**不画成品框描边**（用户定「图即框」）—— 半透明的
        #    图上再压一圈荧光边只会干扰对位；要看画幅档关系就退出拼接。
        #    ★ v3.1.229：判据从「贴图开关」改成「真有成品」。原来只看 `_prod_on`：
        #    开着拼接、按着「线框」(贴图) 开关但项目里**一片成品都没有**时，图没有、
        #    框也被藏，画幅信息全丢（2026-12-11 漂移预览就是这个现象）。改成看 `prod`
        #    —— 真铺着成品图才让位给「图即框」，没成品时画幅框照常画。
        p.setBrush(Qt.NoBrush)
        # v3.1.93 曾为「框线压在亮星云上看不见」在下面垫一圈深色宽线。v3.1.98 起铺图时
        # 框线只有 20%，那圈 2.6px 的黑线反而变成最抢眼的东西（用户：「线框挡住视线了」）
        # —— 铺图时**不垫底**；纯线框视图本来压在深灰底上，也用不着。
        if not (self._mosaic_on and prod):
            if not prod and self._prod_hit:
                p.setPen(QPen(QColor(8, 8, 8, 160), _CANVAS_W + 1.6))
                for gx, gy, bw, bh, _gi, _n, _fi in self._gboxes:
                    p.drawRect(rect_of(gx, gy, bw, bh))
            for gx, gy, bw, bh, gi, _n, fi in self._gboxes:
                dim = _DIM_IDLE if not hots else (1.0 if gi in hots else _DIM_OTHER)
                col = self._fcol(fi)
                col.setAlpha(int((_CANVAS_ALPHA if gi in hots else a_canvas) * dim))
                p.setPen(QPen(col, _CANVAS_W_HOT if gi in hots
                              else _CANVAS_W))
                p.drawRect(rect_of(gx, gy, bw, bh))

        # ②b 组号：小框**左上角**写数字（原先写正中 —— 几组几乎同一位置时数字会
        #     叠成乱码）。框小于 12px 不写；两个号会互相压住时，后画的那个跳过
        #     （写上去只会糊成一团，不如留白）。
        fm = p.fontMetrics()
        placed = []
        for cx, cy, bw, bh, gi, _n, fi in self._areas:
            r = rect_of(cx, cy, bw, bh)
            if r.width() < 12.0 or r.height() < 12.0:
                continue
            num = str(gi + 1)
            tr = QRectF(r.left() + 3.0, r.top() + 1.0,
                        fm.horizontalAdvance(num) + 2.0, 13.0)
            if any(tr.intersects(q) for q in placed):
                continue
            placed.append(tr)
            dim = _DIM_IDLE if not hots else (1.0 if gi in hots else _DIM_OTHER)
            col = self._fcol(fi).lighter(155)
            col.setAlpha(int(255 * dim))
            p.setPen(QPen(col))
            p.setBrush(Qt.NoBrush)
            p.drawText(tr, Qt.AlignLeft | Qt.AlignVCenter, num)
        # 未分组帧：灰色虚线的组框（它们不会参与出片）
        if self._below is not None:
            bx, by, bw, bh = self._below
            p.setPen(QPen(QColor(_NO_GROUP_COLOR), 1.0, Qt.DashLine))
            p.drawRect(rect_of(bx, by, bw, bh))

        # ②c v3.1.109：拼接模式顶部提示条（左上角，避开右上的按钮排）。
        #    玩法就三句，写在图上比藏在 tooltip 里好找。
        if self._mosaic_on and self._prod_on:
            tip = t("拼接模式：按住拖动调位置 ｜ 选中后方向键微调（Shift 加大）｜ 右键重置")
            tw = p.fontMetrics().horizontalAdvance(tip)
            tx = 8.0
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(QColor(18, 18, 18, 205)))
            p.drawRoundedRect(QRectF(tx, 6.0, tw + 14.0, 20.0), 4.0, 4.0)
            p.setPen(QPen(QColor(232, 232, 232)))
            p.drawText(QPointF(tx + 7.0, 20.0), tip)

        # ③ 门槛尺子（v3.1.83 改**圆**）：直径 ＝ 短边视场 × 门槛%，以质心为锚。
        #    判据是「组内任意两帧中心距离 < 直径」，所以画圆才对得上 —— 原来画的是
        #    边长＝视场×门槛% 的矩形（X/Y 各判一次），规则换成圆形后矩形会骗人。
        #    ★ v3.1.99：**铺着成品图时不画**（用户 2026-10-24：「贴图的时候，中间虚线
        #    圆圈，隐藏掉」）—— 它正好压在画面正中，跟「看拼接结果」这件事没关系；
        #    切回纯线框视图（调门槛的时候）照常显示。
        if self._r_thr > 0 and not prod:
            p.setPen(QPen(QColor(_TOL_COLOR), 1.2, Qt.DashLine))
            p.setBrush(Qt.NoBrush)
            rr = rect_of(0.0, 0.0, self._r_thr, self._r_thr)
            p.drawEllipse(rr)

        # ④ 右下角：读数
        p.setPen(QPen(QColor("#cfcfcf")))
        txt = (t("门槛 %g%%（中心距≤%.2f°）｜ 视场 %.2f°×%.2f° ｜ %d 片 / %d 滤镜"
               "（画幅%s）｜ %d 帧 / %d 夜") % (
                   self._tol_pct, self._r_thr, self._fx, self._fy,
                   len(self._gboxes), max(1, len(self._filters)),
                   _canvas_label(self._canvas_mode),
                   len(self._pts), len(self._nights)))
        p.drawText(QRectF(8, h - 22, w - 16, 16), Qt.AlignRight | Qt.AlignVCenter, txt)

        # ⑤ 左下角：图例。**颜色＝滤镜**（v3.1.41），所以图例逐个列出本项目实际
        #    出现的滤镜色；再补一条「门槛」。组号 / 画幅在悬停标签里给。
        lx, ly = 10.0, h - 12.0
        for nm in (self._filters or [""]):
            col = QColor(self._fcolor.get(nm) or _FILTER_COLORS[""])
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(col))
            p.drawRect(QRectF(lx, ly - 8.0, 8.0, 8.0))
            p.setPen(QPen(QColor(_TEXT_DIM)))
            tag = t("滤镜 %s") % (str(nm or "") or t("未标注"))
            p.drawText(QPointF(lx + 12.0, ly), tag)
            lx += 12.0 + 11.0 * len(tag) + 14.0
        p.setPen(QPen(QColor(_TOL_COLOR), 1.0, Qt.DashLine))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(QRectF(lx, ly - 8.0, 8.0, 8.0))
        p.setPen(QPen(QColor(_TEXT_DIM)))
        p.drawText(QPointF(lx + 12.0, ly), t("门槛圆"))

        # ⑤b v3.1.117：堆栈分布网格 —— 画在所有框和贴图**之上**（用户 2026-10-26 定）；
        #     关着的时候一次都不算，开了才现算一份（`set_points()` 会清缓存）。
        if self._dist_on:
            self._paint_stack_dist(p, rect_of)

        # ⑤c v3.1.137：右下角「刷新成品」箭头（自绘，不是控件 —— 见 `_mk_buttons`）
        self._paint_refresh_icon(p)

        # ⑥ 悬停 / 点选：在框右上角标「第几片 ｜ 滤镜 ｜ 画幅 ｜ 帧数」
        # 标签跟着**鼠标**走：多选时给每个选中组都挂标签会叠成一团，只在悬停时报一个；
        # 没有悬停时，单选就报那一组，多选就不报（组号数字本身已经在框上了）。
        # v3.1.63：叫法统一成「第N片」—— 帧组表备注里的编号也是这个序（同一个
        # `sessions` 下标），此前图上写「组4」、备注写「第7片」，用户看着像两回事。
        label_gi = self._hover_gi if self._hover_gi >= 0 else (
            next(iter(hots)) if len(hots) == 1 else -1)
        if label_gi >= 0:
            gb = {b[4]: b for b in self._gboxes}      # 组号 → 画幅框
            for cx, cy, bw, bh, gi, n, fi in self._areas:
                if gi != label_gi:
                    continue
                r = rect_of(cx, cy, bw, bh)
                b = gb.get(gi)
                if b is not None:
                    label = t("第%d片 ｜ %s ｜ 画幅 %.2f° × %.2f° ｜ %d 帧") % (
                        gi + 1, self._fname(fi), b[2], b[3], n)
                else:                       # 最小化档被压没了：报组内跨度
                    label = t("第%d片 ｜ %s ｜ 组内跨度 %.2f° × %.2f° ｜ %d 帧") % (
                        gi + 1, self._fname(fi), bw, bh, n)
                tw = p.fontMetrics().horizontalAdvance(label)
                tx = min(max(8.0, r.right() - tw - 6.0), max(8.0, w - tw - 8.0))
                ty = max(14.0, min(r.top() - 6.0, h - 26.0))
                p.setPen(Qt.NoPen)
                p.setBrush(QBrush(QColor(18, 18, 18, 215)))
                p.drawRoundedRect(QRectF(tx - 5.0, ty - 13.0, tw + 10.0, 18.0),
                                  3.0, 3.0)
                p.setPen(QPen(self._fcol(fi).lighter(135)))
                p.drawText(QPointF(tx, ty), label)
                break

    # ---------------- 交互（提示词第二档） ---------------- #
    def _group_at(self, pos):
        """屏幕坐标命中的组号：取**面积最小**的那个框（小框压在大框上）。"""
        best, best_a = -1, None
        for r, gi, _n in self._hit:
            if not r.contains(QPointF(pos)):
                continue
            a = r.width() * r.height()
            if best_a is None or a < best_a:
                best, best_a = gi, a
        return best

    def _prod_at(self, pos):
        """屏幕坐标命中的成品图组号（拼接模式的拖动/微调都从它开始）。"""
        for r, hgi in self._prod_hit:
            if r.contains(QPointF(pos)):
                return hgi
        return -1

    def mouseMoveEvent(self, ev):
        pos = ev.position()
        # ★ v3.1.173：中键拖动＝平移画面。先于一切判断 —— 平移中不该触发悬停、
        #   也不该碰 `_drag_gi`（那是挪贴图）。
        if self._pan_drag is not None:
            x0, y0, px, py = self._pan_drag
            self._pan_x = px + (pos.x() - x0)
            self._pan_y = py + (pos.y() - y0)
            self.update()
            ev.accept()
            return
        # ★ v3.1.137：右下角刷新箭头是自绘的（不是控件），悬停变亮 + 手形得自己管。
        #   放在最前面：拖动中也照常更新，不影响下面的拖动逻辑。
        _hot = self._refresh_rect.contains(pos)
        if _hot != self._refresh_hot:
            self._refresh_hot = _hot
            self.setCursor(Qt.PointingHandCursor if _hot else Qt.ArrowCursor)
            self.update()
        # v3.1.109：拼接模式拖动中 —— 只挪这一片，不动别的（可视范围不含偏移，
        # 缩放 s 稳定，所以拖多少是多少，不会越拖越缩放）。
        if self._drag_gi >= 0:
            if not self._moved:
                d = pos - self._drag_pos
                if abs(d.x()) > _MOSAIC_DRAG_PX or abs(d.y()) > _MOSAIC_DRAG_PX:
                    self._moved = True
                    self.setCursor(Qt.ClosedHandCursor)
            if self._moved:
                d = pos - self._drag_pos
                s = self._s if self._s > 1e-6 else 1.0
                rec = self._prod.get(self._drag_gi)
                if rec is not None:
                    # 屏幕 x 向东为正、y 向北为正；屏幕坐标 y 向下，取反
                    # ★ v3.1.112：屏幕 **x 向西**为正了（见 `rect_of`），故 x 也取反
                    rec["mdx"] = self._drag_mx - d.x() / s
                    rec["mdy"] = self._drag_my - d.y() / s
                    self._rebuild_boxes()
                    self.update()
            return
        gi = self._group_at(pos)
        if gi != self._hover_gi:
            self._hover_gi = gi
            self.update()
        # 拼接模式：手放在贴图上换「抓手」光标，提示这里可以拖
        if self._mosaic_on and self._prod_on:
            self.setCursor(Qt.OpenHandCursor if self._prod_at(pos) >= 0
                           else Qt.ArrowCursor)
        super().mouseMoveEvent(ev)

    def leaveEvent(self, ev):
        if self._hover_gi != -1:
            self._hover_gi = -1
            self.update()
        # v3.1.137：鼠标离开 → 刷新箭头的悬停态也要灭掉
        if getattr(self, "_refresh_hot", False):
            self._refresh_hot = False
            self.update()
        if self._mosaic_on and self._prod_on:
            self.unsetCursor()
        super().leaveEvent(ev)

    def mousePressEvent(self, ev):
        """点组框选中；Ctrl 加选 / Shift 范围选 / 点空白清空（v3.1.58）。

        操作习惯与帧组表（ExtendedSelection）保持一致 —— 用户在表上怎么选，在图上
        就怎么选。选中变化后发 `selectionChanged` 让表跟上；反方向是外部调
        `set_selected()`，**那边不发信号**，所以不会来回打环。

        v3.1.109 拼接模式：点贴图**只选中、不起跳**（挪图时顺手点一下不该把页面
        切走），同时记住「从哪片开始拖」；Ctrl / Shift 仍走多选语义。
        """
        # ★ v3.1.173：中键＝平移画面（用户 2026-11-18 定）。用中键是因为左键已被
        #   「选片 / 拖贴图」占着、右键是拼接菜单、方向键是微调贴图，只有中键空着。
        if ev.button() == Qt.MiddleButton:
            self._pan_drag = (ev.position().x(), ev.position().y(),
                              self._pan_x, self._pan_y)
            self.setCursor(Qt.ClosedHandCursor)
            ev.accept()
            return
        # ★ v3.1.137：右下角「刷新成品」是自绘图标 —— 先判它，命中就只发刷新信号，
        #   不再往下走「选中 / 起拖 / 跳大图」那一串（否则点刷新会顺带选中一片）。
        if (ev.button() == Qt.LeftButton
                and self._refresh_rect.contains(ev.position())):
            try:
                self.productsRefreshRequested.emit()
            except Exception:
                traceback.print_exc()
            ev.accept()
            return
        if ev.button() == Qt.LeftButton:
            pos = ev.position()
            mods = ev.modifiers()
            # v3.1.93：成品图上的点击**也算点中该组** —— 画幅框比组框大一圈，
            # 对着铺好的成品图点，命中点很可能落在组框外面。
            # Ctrl / Shift 点击只做多选、不跳页（合并 / 拆分要停在图上看）。
            # v3.1.109：拼接模式下任何修饰键都认贴图命中（要起拖），只是不跳页。
            prod_gi = -1
            if self._prod_on and (self._mosaic_on
                                  or not (mods & (Qt.ControlModifier | Qt.ShiftModifier))):
                prod_gi = self._prod_at(pos)
            gi = self._group_at(pos)
            if gi < 0 and prod_gi >= 0:
                gi = prod_gi
            if gi < 0:
                # 点空白：不带修饰键才清空（Ctrl / Shift 点空白保留当前选择）
                if not (mods & (Qt.ControlModifier | Qt.ShiftModifier)):
                    self._sel_gis = set()
                    self._anchor_gi = None
            elif mods & Qt.ControlModifier:
                if gi in self._sel_gis:
                    self._sel_gis.discard(gi)
                else:
                    self._sel_gis.add(gi)
                self._anchor_gi = gi
            elif mods & Qt.ShiftModifier and self._anchor_gi is not None:
                lo, hi = sorted((self._anchor_gi, gi))
                exist = {b[4] for b in self._areas}
                self._sel_gis = {g for g in range(lo, hi + 1) if g in exist}
            else:
                self._sel_gis = {gi}
                self._anchor_gi = gi
            self._hover_gi = gi
            self._sync_btns()
            self.update()
            self.selectionChanged.emit(sorted(self._sel_gis))
            if prod_gi >= 0 and not self._mosaic_on:
                # 选中先照常发出（表要跟上），再报「看这一片的大图」
                self.productClicked.emit(prod_gi)
            if prod_gi >= 0 and self._mosaic_on:
                # 记住拖动起点（含该片已有偏移）；挪过 4px 才算拖（见 mouseMoveEvent）
                self._drag_gi = prod_gi
                self._drag_pos = pos
                rec = self._prod.get(prod_gi) or {}
                self._drag_mx = float(rec.get("mdx") or 0.0)
                self._drag_my = float(rec.get("mdy") or 0.0)
                self._moved = False
                self.setFocus()      # 方向键微调要作用于刚选中的这片
        super().mousePressEvent(ev)

    def mouseReleaseEvent(self, ev):
        """v3.1.109：松手收尾 —— 真拖过的才报偏移（点击在 press 里已处理完）。"""
        if self._pan_drag is not None and ev.button() == Qt.MiddleButton:
            self._pan_drag = None
            self.unsetCursor()
            ev.accept()
            return
        if self._drag_gi >= 0 and ev.button() == Qt.LeftButton:
            gi, moved = self._drag_gi, self._moved
            self._drag_gi = -1
            self._moved = False
            self.unsetCursor()
            if moved:
                # v3.1.113：刚挪好的这片记住 → 绘制时置顶（用户 2026-10-26 定）
                self._mosaic_last_gi = gi
                rec = self._prod.get(gi) or {}
                try:
                    self.mosaicAdjusted.emit(
                        gi, float(rec.get("mdx") or 0.0),
                        float(rec.get("mdy") or 0.0))
                except (TypeError, ValueError):
                    pass
            return
        super().mouseReleaseEvent(ev)

    def wheelEvent(self, ev):
        """滚轮缩放（v3.1.173）—— 以**鼠标所指的位置**为锚点。

        只按画布中心缩放的话，想放大看角落就得「放大 → 拖 → 再放大」反复折腾。
        锚点：设缩放前屏幕偏移 `pan`、本次倍数 k，要让光标下的那一点不动，
        新偏移 = pan·k + (光标 − 画布中心)·(1 − k)。
        范围 0.4×～8×：再小看不清结构，再大只剩几个像素。
        """
        d = ev.angleDelta().y()
        if not d:
            ev.ignore()
            return
        old = self._zoom
        new = max(0.4, min(8.0, old * (1.15 if d > 0 else 1.0 / 1.15)))
        if abs(new - old) < 1e-9:
            ev.accept()
            return
        k = new / old
        px = ev.position().x() - self.width() / 2.0
        py = ev.position().y() - self.height() / 2.0
        self._pan_x = self._pan_x * k + px * (1.0 - k)
        self._pan_y = self._pan_y * k + py * (1.0 - k)
        self._zoom = new
        self.update()
        ev.accept()

    def mouseDoubleClickEvent(self, ev):
        """双击＝回到「适应窗口」（v3.1.173）—— 放大 / 平移之后迷路就双击复位。"""
        if ev.button() == Qt.LeftButton:
            self._zoom = 1.0
            self._pan_x = 0.0
            self._pan_y = 0.0
            self.update()
            ev.accept()
            return
        super().mouseDoubleClickEvent(ev)

    def keyPressEvent(self, ev):
        """v3.1.109：拼接模式 + 只选中一片 → 方向键微调（1px，Shift 10px）。"""
        if self._mosaic_on and len(self._sel_gis) == 1:
            step = 10 if (ev.modifiers() & Qt.ShiftModifier) else 1
            dx = dy = 0
            # ★ v3.1.112：屏幕 x 向西为正（`rect_of`），左键＝屏幕左＝东＝x 增大
            if ev.key() == Qt.Key_Left:
                dx = step
            elif ev.key() == Qt.Key_Right:
                dx = -step
            elif ev.key() == Qt.Key_Up:
                dy = step              # 屏幕 y 向下，图坐标 y 向北
            elif ev.key() == Qt.Key_Down:
                dy = -step
            else:
                super().keyPressEvent(ev)
                return
            ev.accept()
            gi = next(iter(self._sel_gis))
            rec = self._prod.get(gi)
            if rec is None:
                return
            s = self._s if self._s > 1e-6 else 1.0
            rec["mdx"] = float(rec.get("mdx") or 0.0) + dx / s
            rec["mdy"] = float(rec.get("mdy") or 0.0) + dy / s
            self._mosaic_last_gi = gi          # v3.1.113：微调过也置顶
            self._rebuild_boxes()
            self.update()
            try:
                self.mosaicAdjusted.emit(gi, float(rec.get("mdx") or 0.0),
                                         float(rec.get("mdy") or 0.0))
            except (TypeError, ValueError):
                pass
            return
        super().keyPressEvent(ev)

    def contextMenuEvent(self, ev):
        """v3.1.109：拼接模式右键贴图 → 「重置这一片 / 重置全部」。

        重置＝把手动偏移清零，回到成品头坐标平铺的位置；盘上的记录由外部删
        （`mosaicReset`）。
        """
        if not (self._mosaic_on and self._prod_on):
            super().contextMenuEvent(ev)
            return
        gi = self._prod_at(ev.position())
        if gi < 0:
            super().contextMenuEvent(ev)
            return
        menu = RoundMenu(parent=self)
        act1 = Action(t("重置这一片"), parent=menu)
        act1.triggered.connect(lambda _c=False, g=gi: self._mosaic_reset([g]))
        act2 = Action(t("重置全部"), parent=menu)
        act2.triggered.connect(lambda _c=False: self._mosaic_reset(None))
        menu.addAction(act1)
        menu.addAction(act2)
        try:
            menu.exec(ev.globalPos())
        except Exception:
            pass

    def _mosaic_reset(self, gis):
        """清零偏移（`gis=None` 表示全部）→ 重算框 + 报外部写盘。"""
        if gis is None:
            touched = [int(g) for g in self._prod]
        else:
            touched = [int(g) for g in gis]
        for g in touched:
            rec = self._prod.get(g)
            if rec is not None:
                rec.pop("mdx", None)
                rec.pop("mdy", None)
        self._rebuild_boxes()
        self.update()
        if touched:
            try:
                self.mosaicReset.emit(sorted(set(touched)))
            except (TypeError, ValueError):
                pass


