# -*- coding: utf-8 -*-
"""project_lib_qt.coverflow —— 封面流视图（CoverFlowView）：环形排布、动画与绘画。

（自原单文件 `project_lib_qt.py` 拆分而来；对外接口由包 `__init__` 统一再导出。）
"""
from i18n import t  # i18n
import math
import time

from PySide6.QtCore import QPointF, QRectF, QTimer, Qt, Signal
from PySide6.QtGui import (QColor, QCursor, QFont, QFontMetricsF, QLinearGradient,
                           QPainter, QPainterPath, QPen, QPixmap, QPolygonF, QTransform)
from PySide6.QtWidgets import QSizePolicy, QWidget
from qfluentwidgets import isDarkTheme
from qt_ui_kit import accent_text_color

import project_model as pm

from .cover import (_COVER_VIEWS, _cover_note, cover_pixmap_cached, cover_placeholder,
                    cover_prefetch, cover_request, cover_round_path)
from .style import (ANIM_DUR_FAR, ANIM_DUR_NEAR, CARD_META_COLOR, CARD_NAME_COLOR,
                    COVER_H, COVER_W, FLOW_EDGE, FLOW_OVERLAP_MAX, FLOW_OVERLAP_MIN,
                    FLOW_OVERLAP_RAMP, FLOW_OVERLAP_SCALE, FLOW_OVERLAP_SCALE_HI,
                    FLOW_OVERLAP_SCALE_LO, FLOW_OVERLAP_SCALE_STEP, FLOW_SC_DECAY,
                    FLOW_SEAM, OV_HUD_SEC, OV_SCALE_KEY, REFLECT_ALPHA, REFLECT_DRAW,
                    REFLECT_H, STATS_BAND_H, TITLE_BAND_H)

class CoverFlowView(QWidget):
    """iPod Cover Flow：中间封面正面放大，两侧按距离缩小 + 暗化 + 倒影。

    交互：点击封面选中（再点中间项 = 打开详情）、滚轮翻页、左右方向键翻页、
    鼠标左右拖动。翻页用定时器插值 `_offset`（浮点索引）做缓动动画。
    """

    itemActivated = Signal(int)      # 双击 / 点中间项 → 打开详情
    currentChanged = Signal(int)     # 当前项变化
    contextRequested = Signal(int)   # v3.1.10：右键某张卡 → 索引（<0 表示空白处）
    skyRequested = Signal(int)       # v3.1.195：点中卡右下角圆钮 → 在星图里看

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(COVER_H + REFLECT_H + 90)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setFocusPolicy(Qt.StrongFocus)
        self._items = []             # list[dict] 项目
        self._offset = 0.0           # 当前中心项（浮点，动画插值）
        self._target = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(16)
        self._timer.timeout.connect(self._tick)
        self._hover = -1
        self._covers = {}            # id -> QPixmap 缓存
        # v3.0.91：间距累积表 / 倒影位图缓存（都不跨帧重算）
        self._xtab = {}
        self._refl_cache = {}
        # v3.0.80：封面摘要要用的「堆栈累计时间」表（{项目 id: 小时}）——
        # 由库页刷新 / 封面重建时预取（绘制路径**不读盘**），set_stack_hours 收下
        self._stack_hours = {}
        # v3.0.42：登记到封面后台生成的通知名单（弱引用，视图销毁自动摘除）
        try:
            _COVER_VIEWS.add(self)
        except Exception:
            pass
        # 动画状态（v3.0.17：固定时长 + 缓动曲线，翻转动画明显）
        self._anim_from = 0.0
        self._anim_t0 = 0.0
        self._anim_dur = 0.34
        self.setMouseTracking(True)
        # v3.0.94：遮盖强度（Ctrl+滚轮实时可调）。
        #   None = 跟随模块常量 FLOW_OVERLAP_SCALE —— 这样「patch 模块常量」
        #   的老写法（_dev/ 下的探针脚本）仍然有效，不受本字段影响。
        self._ov_scale = self._load_ov_scale()
        self._ov_acc = 0.0        # 滚轮累积量（触控板给小增量，攒够一格才动）
        self._ov_hud_until = 0.0  # 数值浮标显示到什么时候（perf_counter）
        # 两个一次性定时器都挂在 self 下：视图销毁时自动断开，不会回调到死对象
        self._ov_hud_timer = QTimer(self)
        self._ov_hud_timer.setSingleShot(True)
        self._ov_hud_timer.timeout.connect(self.update)
        self._ov_save_timer = QTimer(self)      # 停手 0.5s 才写盘
        self._ov_save_timer.setSingleShot(True)
        self._ov_save_timer.timeout.connect(self._save_ov_scale)

    # ---------------- 遮盖强度（v3.0.94） ---------------- #
    def _load_ov_scale(self):
        """从配置读回上次调过的强度（读不到 / 读坏 → None，即用默认）。"""
        try:
            v = pm.get_ui_state(OV_SCALE_KEY, None)
            if v is None:
                return None
            return max(FLOW_OVERLAP_SCALE_LO,
                       min(FLOW_OVERLAP_SCALE_HI, float(v)))
        except Exception:
            return None

    def _save_ov_scale(self):
        """把当前强度写进配置；等于默认值就删掉该键（不留垃圾键）。"""
        try:
            v = self._ov_scale
            keep = None if v is None else round(float(v), 3)
            if keep is not None and abs(keep - FLOW_OVERLAP_SCALE) < 1e-9:
                keep = None
            pm.set_ui_state(OV_SCALE_KEY, keep)
        except Exception:
            pass

    def overlap_scale(self):
        """当前遮盖强度（`None` → 默认值）。"""
        s = self._ov_scale
        return FLOW_OVERLAP_SCALE if s is None else float(s)

    def set_overlap_scale(self, scale, save=True):
        """设置遮盖强度并立即重排（v3.0.94）。

        Args:
            scale: 0.0~1.5 的强度；传 `None` 表示恢复默认。超出区间的值会被
                夹到边界（不报错、不回弹）。
            save: 是否安排写盘。滚轮途中保持 True 即可——写盘自带 0.5s 节流，
                不会每格都擦一次配置。
        """
        if scale is None:
            self._ov_scale = None
        else:
            self._ov_scale = max(FLOW_OVERLAP_SCALE_LO,
                                 min(FLOW_OVERLAP_SCALE_HI, float(scale)))
        # 位置累积表按「环数 + 缝」做键、不含强度 → 必须显式清掉，否则画面不动
        self._xtab.clear()
        self._ov_hud_until = time.perf_counter() + OV_HUD_SEC
        self._ov_hud_timer.start(int(OV_HUD_SEC * 1000) + 120)
        if save:
            self._ov_save_timer.start(500)
        self.update()

    def _wheel_overlap(self, dy):
        """Ctrl+滚轮改强度：按**累积量**走（触控板的小增量攒够一格才算），上滚减弱。"""
        self._ov_acc += float(dy)
        steps = int(self._ov_acc / 120.0)          # 一格 = 120；int() 向零取整
        if steps == 0:
            return
        self._ov_acc -= steps * 120.0
        self.set_overlap_scale(
            self.overlap_scale() - FLOW_OVERLAP_SCALE_STEP * steps)

    # ---------------- 数据 ---------------- #
    def set_stack_hours(self, hours):
        """收到「堆栈累计时间」表并重画（v3.0.80，见模块级 `_cover_note`）。

        单独一个入口是为了「只刷新时间、不换项目列表」的场景（封面重建完
        顺手更新那一项），免得为了一个数把整排封面重建一遍。
        """
        self._stack_hours = dict(hours or {})
        self.update()

    def set_projects(self, projects):
        self._items = list(projects or [])
        # v3.0.31：不再整体清空封面缓存。旧版每次 set_projects 都清空 → refresh
        # 后所有封面重新生成（每个项目扫一遍输出目录），项目一多「返回项目库」
        # 就卡住。现在按 (id, modified) 自然失效，没改过的项目直接命中缓存。
        if self._items:
            # v3.0.17：offset 连续（可超出 [0,n)），仅把当前位置映射回有效索引
            self._offset = float(int(round(self._offset)) % len(self._items))
        self._target = self._offset
        self.update()

    def projects(self):
        return self._items

    def current_index(self):
        n = len(self._items)
        if n == 0:
            return 0
        return int(round(self._offset)) % n

    def current_project(self):
        i = self.current_index()
        return self._items[i] if 0 <= i < len(self._items) else None

    def _nearest(self, i):
        """把目标索引 i 映射成与当前 _offset 最近的等价值（支持环绕，走最短路径）。"""
        n = len(self._items)
        if n <= 1:
            return float(i)
        k = round((self._offset - i) / n)
        return float(i + k * n)

    def set_current_index(self, i, animate=True, dur=None):
        """v3.0.56：`dur` 可指定本次动画时长（秒），None 即用默认 `ANIM_DUR_FAR`。

        点击侧卡时按距离传 `ANIM_DUR_NEAR`(0.15) / `ANIM_DUR_FAR`(0.34)，
        紧邻跟手、远处仍看得清过程。
        """
        n = len(self._items)
        if n == 0:
            return
        i = float(i)
        if animate:
            self._target = self._nearest(i)
            self._anim_from = self._offset
            self._anim_t0 = time.perf_counter()
            self._anim_dur = float(dur) if dur else ANIM_DUR_FAR
            if not self._timer.isActive():
                self._timer.start()
        else:
            self._offset = i % n
            self._target = self._offset
            # v3.0.56：无动画切换同样要按鼠标真实位置重算 hover（索引已换人）
            self._refresh_hover()
            self.update()
            self.currentChanged.emit(self.current_index())

    # ---------------- 几何 ---------------- #
    # v3.0.36：真 3D 透视焦距 = COVER_W × 该倍数（探针 _probe_flow3d.py 实测
    # 2.4 的梯形张角最接近 iPod 实机观感；越小透视越猛）
    _FOCAL_MUL = 2.4
    # v3.0.40：侧卡最大倾角 60°→68°；v3.0.91 提成常量，测量与布局共用
    _MAX_TILT = 1.19

    def _max_ad(self):
        """可见环数——项目多时放宽（4.2 → 至多 7.0），但**还要装得进窗宽**。

        ≤9 张维持 4.2（旧观感）；更多时允许到 (n-1)//2 环（**v3.0.92 起不再封顶 7.0**）。
        v3.0.91 两条：① 上限同时受「环绕后能**对称**露出的环数」(n-1)//2 约束
        ——旧版 `_gap()` 按 (n-1)//2、`_max_ad()` 按固定 4.2，两处口径不同，
        项目数为偶数时最外那环只出现在一侧、整排会整体偏右；② 间距改「净空隙
        恒定」后不再靠压缩间距去强塞——窗宽装不下就少露几张（卡片尺寸优先）。
        """
        n = len(self._items)
        if n <= 0:
            return 4.2
        nd = max(1, (n - 1) // 2)          # 环绕后能**对称**露出的最大环数
        # v3.0.92：不再硬封顶 7 环 —— 衰减回到 0.13 后外侧卡只有 ~56px，只露 7 环
        #   （15 张）仅占 ~77% 窗宽，「两边留白」就是这么来的。环数改由下面
        #   「装得进窗宽」的循环决定：项目多就一路排到窗边（最外那张会被窗口
        #   裁掉一角，即经典 Cover Flow 的样子）；项目少时仍受 (n-1)//2 限制，
        #   那时才是真的「项目少、填不满」。
        amax = 4.2 if n <= 9 else float(nd)
        limit = max(1, min(int(math.floor(amax)), nd))
        k = self._k()
        avail = self._avail_half()
        tab = self._x_table(limit + 1, FLOW_SEAM, k)
        d = 0
        while d < limit:
            if tab[d + 1] + self._ring_proj_w(d + 1, k) / 2.0 > avail:
                break
            d += 1
        if d >= limit and limit >= int(math.floor(amax)):
            return amax                    # 宽度装得下全部环 → 保持原口径
        return float(d)

    def _avail_half(self):
        """整排可用的半宽（两侧各留 FLOW_EDGE×窗宽 + 6px 边距，卡片不贴窗口边）。"""
        return self.width() * (0.5 - FLOW_EDGE) - 6.0

    def _ring_geom(self, ad, k=None):
        """第 `ad` 环的（宽, 高, 倾角, 方向符号）—— 布局与测量共用同一份几何。"""
        kk = self._k() if k is None else float(k)
        ang = min(ad, 1.0) * self._MAX_TILT
        sc = max(0.45, 1.0 - FLOW_SC_DECAY * min(ad, 3.5))
        return COVER_W * sc * kk, COVER_H * sc * kk, ang, (1.0 if ad > 0 else 0.0)

    def _ring_proj_w(self, ad, k=None):
        """第 `ad` 环卡片在屏幕上的**投影宽度**（透视后的水平包围宽）。

        v3.0.91：间距改「净空隙恒定」后，位置必须由卡片实际宽度推出来，
        所以投影宽提成一个独立出口——与 `_layout_rects` 共用 `_ring_geom`，
        两处不会再各算一份。
        """
        W, H, ang, d = self._ring_geom(ad, k)
        return self._persp_quad(0.0, 0.0, W, H, ang, d).boundingRect().width()

    def _overlap(self, ad):
        """第 `ad` 环被**紧邻内侧那张**压住的比例（v3.0.93）。

        「越往外压得越多」：第 2 环 20% → 第 3 环 ~33% → 第 4 环 ~43% →
        第 5 环 ~48% → 再往外 50%（到顶）。曲线取 ease-out（起点变化快、
        末段收敛）：外侧立刻看得出层次，再往外几环挤成一片。
        第 1 环与中卡之间**不压**——那是 `FLOW_SEAM` 那道缝，中卡要独立站着。

        v3.0.94：上面那串比例是**强度 1.0（默认）**下的值；实际再乘当前强度
        （`overlap_scale()`，Ctrl+滚轮实时可调，0~1.5）。曲线形状不变，
        只整体浓淡——强度 1.0 时逐位等于旧行为。
        """
        t = min(1.0, max(0.0, (float(ad) - 2.0) / float(FLOW_OVERLAP_RAMP)))
        s = self.overlap_scale()
        lo, hi = FLOW_OVERLAP_MIN * s, FLOW_OVERLAP_MAX * s
        return lo + (hi - lo) * (1.0 - (1.0 - t) ** 2)

    def _x_table(self, upto, seam, k=None):
        """累积表：`tab[i]` = 第 i 环卡片中心相对中线的偏移。

        v3.0.93 分两段——
        ① **中卡 ↔ 第 1 环**：留 `seam`（`FLOW_SEAM` 16px）的**净空隙**，
           中卡独立站着（iTunes 的口径：中间那张谁也不碰它）；
        ② **第 1 环往外**：不再留缝，改由 `_overlap()` 决定外侧卡被内侧卡
           **压住**多少（越往外越多），整排从「排开」变成「叠起来」。
        """
        kk = self._k() if k is None else float(k)
        key = (round(kk, 3), int(upto), round(float(seam), 2))
        tab = self._xtab.get(key)
        if tab is None:
            tab = [0.0]
            for i in range(1, int(upto) + 1):
                step = 0.5 * (self._ring_proj_w(i - 1, kk)
                              + self._ring_proj_w(i, kk))
                if i == 1:
                    step += float(seam)                    # 中卡两侧：留缝
                else:
                    step -= self._ring_proj_w(i, kk) * self._overlap(i)
                tab.append(tab[-1] + step)
            if len(self._xtab) > 64:
                self._xtab.clear()
            self._xtab[key] = tab
        return tab

    def _seam(self):
        """中卡两侧的净空隙（v3.0.93：**定死** `FLOW_SEAM`）。

        旧版把窗宽富余摊到每一道缝上（实测被撑到 17~19px），那是「铺满」的
        手段；v3.0.93 起铺满改由**多露几张**（`_max_ad`）承担，缝只管中卡那一道。
        """
        return FLOW_SEAM

    def _pos_at(self, ad, k=None):
        """第 `ad` 环（可为小数，翻页动画中间态）中心相对中线的偏移。"""
        ad = abs(float(ad))
        if ad <= 1e-9:
            return 0.0
        n = int(math.floor(ad))
        frac = ad - n
        tab = self._x_table(n + 1, self._seam(), k)
        return tab[n] + (tab[n + 1] - tab[n]) * frac

    def _step_to(self, ad):
        """紧邻第 `ad` 环与前一环之间的**中心距**（标题槽宽按它定）。

        v3.0.93：改为读 `_x_table` 的实际落点——加了遮盖后中心距不再是
        「两个半宽 + 缝」，外侧几环会明显小于内侧（标题槽跟着变窄）。
        """
        i = max(1, int(round(abs(float(ad)))))
        tab = self._x_table(i, FLOW_SEAM)
        return abs(tab[i] - tab[i - 1])

    def _gap(self):
        """紧邻两卡的中心距（v3.0.91：旧版是「宽度预算反解的基础间距」，
        现在只是 `_step_to(1)` 的别名，供既有检查脚本继续量同一个量）。"""
        return self._step_to(1.0)

    def _x_for_delta(self, d):
        """封面中心相对中线的水平偏移（v3.0.91：净空隙恒定，见 `_x_table`）。"""
        return (1.0 if d >= 0 else -1.0) * self._pos_at(abs(d))

    def _k(self):
        """v3.0.44：整块等比缩放系数——封面随视图高度放大，不再写死 240×320。

        用户最大化后反馈「flow 封面有点小」。基准取 560（默认/探针高度，k=1.0
        时与 v3.0.40~42 逐像素一致，自检断言不受影响），h=693（本机最大化）时
        k≈1.24，4K 全屏封顶 2.0。
        """
        return min(2.0, max(1.0, self.height() / 560.0))

    def _block_top(self):
        """v3.0.40：整块（卡带 + 地面线 + 倒影带 + 标题带）垂直居中的顶边。"""
        k = self._k()
        total = (COVER_H + REFLECT_DRAW) * k + TITLE_BAND_H + STATS_BAND_H
        return max(8.0, (self.height() - total) / 2.0)

    def _floor_y(self):
        """v3.0.40：地面线——所有卡的最低点（朝外侧的下角）都落在这条线上。

        旧版卡片按 cy 垂直居中，各卡底缘随梯形/缩放各走各的，倒影像悬空的脏块。
        经典 Cover Flow 是「卡立在地上、倒影长在地上、标题坐在地上」。
        """
        return self._block_top() + COVER_H * self._k()

    def _title_y(self):
        """v3.0.40：统一标题带基线——与卡片自身的梯形下缘无关，全排同一条线。"""
        return self._floor_y() + REFLECT_DRAW * self._k() + 6

    def _persp_quad(self, x, cy, W, H, ang, d):
        """v3.0.40：卡片绕竖轴旋转 ang 后经透视投影的四角屏幕坐标（TL,TR,BR,BL）。

        经典 Cover Flow 的方向：侧卡**外侧**那条边离观察者更近（更高），朝中缝
        那条边转向纵深、更矮——于是侧卡永远顶不穿中卡的天际线，中卡是唯一主角。
        v3.0.36 把方向做反了（内边被透视放大成 330px > 中卡 320px，上下轮廓呈
        锯齿，用户已指出）；v3.0.40 翻转方向，并钳制 k≤1：**透视只缩不放**，
        任何一边都不会高过中卡。ang=0（中心卡）退化为矩形。
        """
        if ang <= 1e-6:
            return QPolygonF(QRectF(x - W / 2.0, cy - H / 2.0, W, H))
        focal = COVER_W * self._k() * self._FOCAL_MUL
        c, s = math.cos(ang), math.sin(ang)
        dirn = -1.0 if d >= 0 else 1.0       # 外侧边朝观察者（负 z = 更近）
        pts = []
        for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            lx = sx * W / 2.0
            z = dirn * s * lx                 # 绕竖轴旋转后的深度
            k = min(1.0, focal / (focal + z))  # 钳制：透视只缩不放
            pts.append(QPointF(x + lx * c * k, cy + sy * H / 2.0 * k))
        return QPolygonF(pts)

    def _layout_rects(self):
        """返回 [(i, x, cy, quad, W, H, ad, d)]，按 |d| 从大到小（先画远的）。

        v3.0.36：侧封从「宽 × cos 倾角的平面横向压缩（矩形）」升级为真 3D 透视
        （`_persp_quad`：绕竖轴旋转 + 透视除法 → 梯形），与 iPod Cover Flow 一致。
        间距由 `_seam()` + `_overlap()` + `_x_table()` 给出（v3.0.93）：中卡两侧
        留 `FLOW_SEAM` 的缝，第 1 环往外逐环加重遮盖（20% → 50%）。
        """
        n = len(self._items)
        if n == 0:
            return []
        cx = self.width() / 2.0
        cy = self._block_top() + COVER_H * self._k() / 2.0   # v3.0.40：卡带垂直居中
        # v3.0.40：倾角 60°→68°，侧卡更侧立（经典观感）；实际取值见 `_ring_geom()`
        floor = self._floor_y()
        out = []
        for i in range(n):
            d = i - self._offset
            # 环绕到最近（-n/2, n/2]
            while d > n / 2.0:
                d -= n
            while d < -n / 2.0:
                d += n
            ad = abs(d)
            if ad > self._max_ad():       # v3.0.41：可见环数随项目数放宽
                continue
            # v3.0.91：环宽 / 环角与 `_ring_proj_w` 共用 `_ring_geom`（唯一出处）
            W, H, ang, _dirn = self._ring_geom(ad)
            x = cx + self._x_for_delta(d)
            quad = self._persp_quad(x, cy, W, H, ang, d)
            # v3.0.40：底缘共地线——整卡下移，使最低的下角落在地面线上
            dy = floor - max(quad[2].y(), quad[3].y())
            if abs(dy) > 1e-9:
                quad = QPolygonF([QPointF(pt.x(), pt.y() + dy) for pt in quad])
            out.append((i, x, cy, quad, W, H, ad, d))
        out.sort(key=lambda t: -abs(t[6]))        # 远的先画
        return out

    def _hit_test(self, pos):
        best, bd = -1, 1e9
        for i, x, cy, quad, W, H, ad, d in self._layout_rects():
            # v3.0.36：侧卡是梯形，命中测试从矩形改为四点多边形包含判断
            if quad.containsPoint(pos, Qt.OddEvenFill):
                if abs(d) < bd:
                    bd, best = abs(d), i
        return best

    # ---------------- 星图圆钮（v3.1.195） ---------------- #
    SKY_BTN = 26                     # 圆钮直径（封面流的卡比平铺大，钮也放大一档）
    SKY_INSET = 12                   # 圆钮离封面右下角的内缩距离

    def _sky_btn_rect(self, quad):
        """中卡右下角的圆钮矩形。quad 的四角顺序是 TL/TR/BR/BL，取 BR。"""
        br = quad[2]
        d = self.SKY_BTN
        return QRectF(br.x() - self.SKY_INSET - d, br.y() - self.SKY_INSET - d, d, d)

    def _paint_sky_btn(self, p, quad):
        """深色圆底 + 一颗四角星。和平铺视图同一个造型，不依赖图标资源。"""
        r = self._sky_btn_rect(quad)
        p.save()
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setPen(QPen(QColor(255, 255, 255, 80), 1.2))
        p.setBrush(QColor(14, 16, 22, 210))
        p.drawEllipse(r)
        cx, cy = r.center().x(), r.center().y()
        rad = r.width() * 0.30
        path = QPainterPath()
        path.moveTo(cx, cy - rad)
        path.quadTo(cx, cy, cx + rad, cy)
        path.quadTo(cx, cy, cx, cy + rad)
        path.quadTo(cx, cy, cx - rad, cy)
        path.quadTo(cx, cy, cx, cy - rad)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(150, 205, 255, 240))
        p.drawPath(path)
        p.restore()

    # ---------------- 绘制 ---------------- #
    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        dark = isDarkTheme()
        bg_top = QColor(24, 24, 24) if dark else QColor(246, 247, 249)
        bg_bot = QColor(16, 16, 16) if dark else QColor(232, 235, 240)
        g = QLinearGradient(0, 0, 0, self.height())
        g.setColorAt(0.0, bg_top)
        g.setColorAt(1.0, bg_bot)
        p.fillRect(self.rect(), g)

        if not self._items:
            p.setPen(QColor(150, 150, 150) if dark else QColor(110, 110, 110))
            f = QFont()
            f.setPointSize(11)
            p.setFont(f)
            p.drawText(self.rect(), Qt.AlignCenter, t("还没有项目\n点「新建项目」开始"))
            p.end()
            return

        # v3.1.164：屏幕外（环形焦点前后）的封面提前排队，翻过去就直接有图。
        # 每次重画调一次很便宜：已在队列 / 已生成的 cover_request 直接返回。
        cover_prefetch(self._items, self.current_index(), wrap=True)

        accent = QColor(accent_text_color())
        for i, x, cy, quad, W, H, ad, d in self._layout_rects():
            proj = self._items[i]
            # 封面图
            # v3.0.31：缓存键带上 modified——项目改过（保存/扫描/换封面）就自然失效，
            # 否则会一直显示旧封面
            pid = (proj.get("id") or proj.get("name"), proj.get("modified") or "")
            pix = self._covers.get(pid)
            if pix is None:
                # v3.0.42：绘制路径里**绝不**触发同步解码。25 张封面冷生成实测
                # 7.8 s，全卡在 paintEvent 里就是「主界面先空白好几秒才出内容」。
                # 命中缓存直接用；未命中先顶上占位块并交给后台线程，它生成完会
                # update() 回来重画。占位块**不**写进 self._covers，否则这一格
                # 就再也不会去取真封面了。
                pix = cover_pixmap_cached(proj)
                if pix is None:
                    cover_request(proj)
                    pix = cover_placeholder()
                else:
                    self._covers[pid] = pix
            # v3.0.36：真 3D 透视——把封面图整张投到四边形 quad 上（中心卡 quad
            # 就是矩形，走同一条路）。暗化渐变在**变换空间**里画：贴着卡片面，
            # 近边（亮）到远边（暗），随梯形一起被透视。
            p.save()
            p.setOpacity(max(0.3, 1.0 - 0.20 * min(ad, 3.0)))
            _xf = QTransform()
            rpath_dev = None
            if QTransform.quadToQuad(QRectF(pix.rect()), quad, _xf):
                p.setTransform(_xf, False)
                # v3.0.88：封面**自己被裁成圆角**，而不是给外框画圆角 —— 这是
                #   「框圆了、图没圆」的根治办法（Apple 的做法：图片从不自己定
                #   圆角，而是被容器裁掉）。路径建在源图坐标系、跟着同一个 t 走，
                #   所以侧卡的圆角是「斜着看一张圆角卡片」，不会被拉变形。
                rpath = cover_round_path(pix)
                rpath_dev = _xf.map(rpath)
                p.setClipPath(rpath)
                p.drawPixmap(0, 0, pix)
                if ad >= 0.5:
                    pw, ph = pix.width(), pix.height()
                    # v3.0.40：透视方向翻转后，近边 = **外侧**边——d>0 卡在右侧，
                    # 近边是源右缘；d<0 卡在左侧，近边是源左缘（渐变从近边起亮）
                    if d >= 0:
                        grad = QLinearGradient(float(pw), 0.0, 0.0, 0.0)
                    else:
                        grad = QLinearGradient(0.0, 0.0, pw, 0.0)
                    grad.setColorAt(0.0, QColor(0, 0, 0, 0))
                    # v3.0.40：暗化加强（65→115 / 40→90）——经典 Cover Flow 的侧卡
                    # 是几乎看不清内容的「暗斜板」，注意力全锁在中卡上
                    alpha_max = 115 if dark else 90
                    grad.setColorAt(1.0, QColor(0, 0, 0, int(alpha_max * min(ad, 1.6))))
                    p.setBrush(grad)
                    p.setPen(Qt.NoPen)
                    p.drawRect(0, 0, pw, ph)
            p.restore()
            # 边框：**与裁切共用同一条圆角路径**（一份几何、两处用途）——
            #   「框和图不一致」从根上不可能再发生，而不是靠两处数值手工对齐。
            # v3.0.46：中卡不再常驻 3px 亮蓝（#60cdff）硬描边——用户「太突兀」。
            #   改为**悬停**才显形，且降为 1.5px、accent 透明度 35%（alpha 90）的淡细边。
            # v3.0.55：删掉「翻转动画进行中中卡也显形」——`_timer` 是翻页动画的
            #   16ms 定时器，滚动 / 翻页的 0.34s 里 `isActive()` 恒为真，等于一滚
            #   中心卡就无条件亮框，与鼠标位置无关。现规则：**动画期间一律不画**，
            #   停下才按鼠标真实位置画（位置由 `_tick` 结束时 `_refresh_hover()` 重算）。
            # v3.0.88：**删掉侧卡那圈 1px 中灰描边**（用户「像线框」）—— 侧卡的层次
            #   改由已有的暗化渐变 + 倒影表达（经典 Cover Flow 本就无描边）。描边用
            #   `t.map()` 投到设备空间再描：线宽不被透视缩放，侧卡缩得再小也还是 1.5px。
            hot = (i == self._hover) and not self._timer.isActive()
            if rpath_dev is not None and hot:
                edge = QColor(accent)
                edge.setAlpha(90)
                p.setPen(QPen(edge, 1.5))
                p.setBrush(Qt.NoBrush)
                p.drawPath(rpath_dev)

            # 悬停中卡：右下角浮出「在星图里看」圆钮（v3.1.195）。
            # 只给中间那张画 —— 侧卡是透视梯形，圆钮贴上去会跟着变形（见 _sky_btn_rect）。
            if ad < 0.5 and hot:
                self._paint_sky_btn(p, quad)

            # 倒影（v3.0.40：只画中卡与紧邻，远处的倒影会连成一片暗 smear）
            if ad < 1.5:
                self._draw_reflection(p, pix, quad)

            # 标题（v3.0.40：统一标题带，全排共用一条基线）
            # v3.0.41：「现代极简细字」重设计（用户：「标题一点设计感也没有」）——
            #   去粗体；中卡 12pt + 2px 字距（呼吸感）；统计改全大写小字宽字距的
            #   「标注」风格且更淡；侧卡 9pt 细字、不透明度降到 0.30 随距离衰减。
            # v3.0.42：标题只画中卡与紧邻（ad<1.5，与倒影同界）——密排后 d=±2
            # 的淡标题会与 d=±1 互相叠字，且远端淡字本就是噪音。
            # v3.0.91：名字与摘要一起画到 ±2（旧版名字只到 ±1、摘要只有中卡），
            #   渐隐按**水平距离**连续衰减——用户「越靠近边缘文字越淡」
            if ad < 2.5:
                p.save()
                p.setOpacity(1.0 if ad < 0.5 else max(0.34, 1.0 - 0.34 * ad))
                f = QFont()
                # v3.0.44：字号随 k 温和放大（封顶 1.35，避免字比卡涨得还快）
                fk = min(self._k(), 1.35)
                f.setPointSize(int(round((12 if ad < 0.5 else 9) * fk)))
                f.setBold(False)                     # 极简风：一律不用粗体
                f.setLetterSpacing(QFont.AbsoluteSpacing, 2.0 if ad < 0.5 else 1.0)
                p.setFont(f)
                p.setPen(QColor(CARD_NAME_COLOR) if dark else QColor(28, 28, 30))
                name = proj.get("name") or t("未命名")
                tgt = (proj.get("target", {}) or {}).get("name") or ""
                txt = name if not tgt else "%s · %s" % (name, tgt)
                brct = quad.boundingRect()
                # v3.0.42：标题槽位——侧卡钳到相邻间距内（密排后卡距 ~105px，
                # 旧的 brct+40=280px 会让相邻标题互相叠字）
                # v3.0.91：侧卡槽宽按**相邻中心距**定（紧邻那张给到 ~190px，
                #   摘要能整行放下；再往外随中心距收窄，超出即省略号）
                if ad < 0.5:
                    slot = brct.width() + 40
                else:
                    # v3.0.92：槽宽不得超过**与更近那个邻居**的距离 —— 只按「到
                    #   内侧邻」定宽时，±1 的槽会伸进 ±2 的槽里，两行摘要互相
                    #   压住（用户截图里 `0/10.9h` 后面直接接了 `51 帧`）。
                    d_near = min(self._step_to(ad), self._step_to(ad + 1.0))
                    slot = min(brct.width() + 96, d_near * 0.96)
                tr = QRectF(brct.center().x() - slot / 2.0, self._title_y(),
                            slot, TITLE_BAND_H)
                # v3.0.42：超长目标名（如 GAIA J7948…）单行省略号截断，
                # 不再折行压到相邻标题（TextWordWrap 会折成两行）
                fm = QFontMetricsF(f)
                txt = fm.elidedText(txt, Qt.ElideRight, tr.width() * 0.96)
                p.drawText(tr, Qt.AlignHCenter | Qt.AlignTop | Qt.TextSingleLine, txt)
                st = proj.get("stats", {}) or {}
                if st:                         # v3.0.91：侧卡也画摘要
                    # 统计行：v3.0.88 起与平铺共用同一套颜色令牌 —— 不再额外压
                    #   不透明度（这档颜色本身就是「三级」），也不再 `.upper()`：
                    #   原来封面流显示 `0/32.5H`、平铺显示 `0/32.5h`，同一份数据两个
                    #   大小写。1.5px 字距的「标注」风格保留（那是封面流的特色）。
                    
                    f2 = QFont()
                    f2.setPointSize(max(8, int(round(8 * min(self._k(), 1.35)))))
                    f2.setBold(False)
                    f2.setLetterSpacing(QFont.AbsoluteSpacing, 1.5)
                    p.setFont(f2)
                    p.setPen(QColor(CARD_META_COLOR) if dark else QColor(110, 110, 115))
                    # v3.0.80：文案走 `_cover_note`（与平铺同一出口）——堆栈过的
                    # 项目多一项「堆栈 x.xh」，没堆栈的保持老样子
                    # v3.0.91：侧卡摘要不带滤镜后缀（槽窄，去掉「· LP」正好整行
                    #   放下）；槽宽与名字同一份 `tr`，两行天然对齐
                    sub = _cover_note(
                        proj, self._stack_hours.get(proj.get("id") or ""),
                        ad < 0.5)
                    # v3.0.92：摘要也要按槽宽省略 —— 侧卡槽比摘要窄时，居中绘制
                    #   会溢出到邻居（用户截图里 `0/4.96h` 后面直接接了 `961 帧`）。
                    sub = QFontMetricsF(f2).elidedText(
                        sub, Qt.ElideRight, tr.width() * 0.96)
                    p.drawText(QRectF(tr.left(), tr.bottom() + 2,
                                      tr.width(), STATS_BAND_H),
                               Qt.AlignHCenter | Qt.AlignTop, sub)
                p.restore()
        self._draw_ov_hud(p)      # v3.0.94：遮盖强度浮标（OV_HUD_SEC 后自行消失）
        p.end()

    def _draw_ov_hud(self, p):
        """右下角的遮盖强度浮标（v3.0.94）。

        只在刚调过的那几秒显示——没有它，用户滚了半天不知道调到了多少。
        纯自绘、不新增控件；配色写死深色值（本项目只保留深色主题）。
        """
        if time.perf_counter() >= self._ov_hud_until:
            return
        txt = t("遮盖 %d%%") % int(round(self.overlap_scale() * 100))
        f = QFont()
        f.setPointSize(11)
        fm = QFontMetricsF(f)
        bw = fm.horizontalAdvance(txt) + 30.0
        bh = 34.0
        x = self.width() - bw - 18.0
        y = self.height() - bh - 16.0
        p.save()
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, 180))
        p.drawRoundedRect(QRectF(x, y, bw, bh), bh / 2.0, bh / 2.0)
        p.setPen(QColor(240, 240, 245))
        p.setFont(f)
        p.drawText(QRectF(x, y, bw, bh), Qt.AlignCenter, txt)
        p.restore()

    def _draw_reflection(self, p, pix, quad):
        """封面下方倒影（v3.0.91：**连续渐隐**，不再分段）。

        旧版把倒影切成 3 段、每段一个固定不透明度（0.20/0.14/0.08），段与段之间
        是硬边界——用户看到的那几条横带（「阶梯感 / 分层 / 色带」）就是它。
        现在：翻转封面 → 裁出倒影带 → 缩到 1/3 再放大（自然虚化，倒影本就不该
        和封面一样清楚）→ 用一条 `DestinationIn` 的线性 alpha 渐变整体罩一次
        （贴着卡片处 `REFLECT_ALPHA`，到倒影末端 0）→ 一次性投影贴出。
        渐变是连续的，阶梯从原理上不可能再出现。

        倒影四角仍由卡片梯形镜像而来：上缘 = 卡片下缘（随梯形倾斜），每侧向下
        延伸该侧边高的 35%、封顶 `REFLECT_DRAW`；裁切仍复用
        `cover_round_path(pix)`（四角对称，上下镜像通用）。
        """
        tl, trc, brc, bl = quad[0], quad[1], quad[2], quad[3]
        e_l = bl.y() - tl.y()          # 左侧边高（屏幕像素）
        e_r = brc.y() - trc.y()        # 右侧边高
        if e_l <= 1 or e_r <= 1:
            return
        rk = self._k()                 # v3.0.44：倒影上限随缩放走
        h_l = min(REFLECT_DRAW * rk, e_l * 0.35)
        h_r = min(REFLECT_DRAW * rk, e_r * 0.35)
        top_l = QPointF(bl.x(), bl.y() + 2)
        top_r = QPointF(brc.x(), brc.y() + 2)
        bot_l = QPointF(bl.x(), bl.y() + 2 + h_l)
        bot_r = QPointF(brc.x(), brc.y() + 2 + h_r)
        fw, fh = pix.width(), pix.height()
        band_h = max(1, min(fh, int(round((h_l / e_l) * fh))))
        ref = self._reflection_bitmap(pix, band_h)
        if ref is None:
            return
        t = QTransform()
        src = QRectF(0.0, 0.0, float(fw), float(band_h))
        if not QTransform.quadToQuad(
                src, QPolygonF([top_l, top_r, bot_r, bot_l]), t):
            return
        p.save()
        p.setTransform(t, False)
        # 倒影跟着封面圆角（同一条路径 —— 四角对称，上下镜像通用）
        p.setClipPath(cover_round_path(pix))
        p.drawPixmap(0, 0, ref)
        p.restore()

    def _reflection_bitmap(self, pix, band_h):
        """倒影位图：翻转 + 虚化 + 连续渐隐（按 (封面, 带高) 缓存，不跨帧重算）。"""
        key = (pix.cacheKey(), int(band_h))
        ref = self._refl_cache.get(key)
        if ref is not None:
            return ref
        fw = pix.width()
        flip = pix.transformed(QTransform().scale(1, -1))
        band = flip.copy(0, 0, fw, int(band_h))
        fuzz = band.scaled(max(1, int(fw / 3.0)), max(1, int(band.height() / 3.0)),
                           Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
        fuzz = fuzz.scaled(fw, band.height(),
                           Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
        ref = QPixmap(fw, band.height())
        ref.fill(Qt.transparent)
        pr = QPainter(ref)
        pr.setRenderHint(QPainter.SmoothPixmapTransform, True)
        pr.drawPixmap(0, 0, fuzz)
        pr.setCompositionMode(QPainter.CompositionMode_DestinationIn)
        g = QLinearGradient(0.0, 0.0, 0.0, float(ref.height()))
        g.setColorAt(0.0, QColor(255, 255, 255, int(round(255 * REFLECT_ALPHA))))
        g.setColorAt(1.0, QColor(255, 255, 255, 0))
        pr.fillRect(ref.rect(), g)
        pr.end()
        if len(self._refl_cache) > 24:
            self._refl_cache.clear()
        self._refl_cache[key] = ref
        return ref

    # ---------------- 交互 ---------------- #
    def _tick(self):
        """v3.0.17：固定时长（_anim_dur）的 easeOutCubic 缓动，翻转动画清晰可见。"""
        t = (time.perf_counter() - self._anim_t0) / self._anim_dur
        if t >= 1.0:
            self._offset = self._target
            self._timer.stop()
            # v3.0.55：翻页后索引已换人，按鼠标**真实位置**重算 hover，避免淡蓝框串位
            self._refresh_hover()
            self.update()
            self.currentChanged.emit(self.current_index())
            return
        e = 1.0 - (1.0 - t) ** 3            # easeOutCubic
        self._offset = self._anim_from + (self._target - self._anim_from) * e
        self.update()

    def wheelEvent(self, ev):
        dy = ev.angleDelta().y()
        if dy == 0:
            return
        # v3.0.94：Ctrl + 滚轮 = 实时调遮盖强度（普通滚轮仍是翻页，一个字不变）
        if ev.modifiers() & Qt.ControlModifier:
            self._wheel_overlap(dy)
            return
        step = 1 if dy < 0 else -1
        # v3.0.56：一次只翻相邻一页 → 用短时长（跟手）
        self.set_current_index(int(round(self._target)) + step,
                               dur=ANIM_DUR_NEAR)

    def keyPressEvent(self, ev):
        # v3.0.94：Ctrl+0 → 遮盖强度恢复默认
        if ev.key() == Qt.Key_0 and (ev.modifiers() & Qt.ControlModifier):
            self.set_overlap_scale(None)
            return
        if ev.key() == Qt.Key_Left:
            self.set_current_index(int(round(self._target)) - 1,
                                   dur=ANIM_DUR_NEAR)
        elif ev.key() == Qt.Key_Right:
            self.set_current_index(int(round(self._target)) + 1,
                                   dur=ANIM_DUR_NEAR)
        elif ev.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.itemActivated.emit(self.current_index())
        else:
            super().keyPressEvent(ev)

    def mousePressEvent(self, ev):
        # 先看是不是点了中卡右下角的星图圆钮（v3.1.195）：它是卡上的一个热区，
        # 命中就跳星图，不再走「点卡片翻页」的老逻辑。
        for i, x, cy, quad, W, H, ad, d in self._layout_rects():
            if ad < 0.5 and self._sky_btn_rect(quad).contains(ev.pos()):
                self.skyRequested.emit(i)
                return
        i = self._hit_test(ev.pos())
        if i >= 0:
            # v3.0.56：单击**只负责翻页**（含中卡：已在中间就什么都不做），
            #   打开详情改为**双击**（`mouseDoubleClickEvent`）——单击中卡直接进
            #   详情页太容易误触（翻页时手指/鼠标常常正好落在中卡上）。
            cur = self.current_index()
            if i == cur:
                return
            # v3.0.56：动画时长按**环形距离**给——紧邻 0.15s（跟手），
            #   远处 0.34s（距离大，翻快了等于瞬移、看不清过程）。
            n = len(self._items)
            d = abs(i - cur) if n else 0
            d = min(d, n - d) if n else 0
            self.set_current_index(
                i, dur=(ANIM_DUR_NEAR if d <= 1 else ANIM_DUR_FAR))
            return
        # v3.0.15：点击封面流左 / 右空白区域 → 循环翻页（v3.0.17 起带动画）
        n = len(self._items)
        if n <= 1:
            return
        cx = self.width() / 2.0
        if ev.pos().x() < cx - self.width() * 0.18:
            self._step_cyclic(-1)
        elif ev.pos().x() > cx + self.width() * 0.18:
            self._step_cyclic(1)

    def _step_cyclic(self, d):
        """循环翻页：到头绕回，带动画（v3.0.17）。d=-1 上一页，+1 下一页。

        直接在当前 offset 基础上 ±1（offset 连续、按 n 环绕），因此循环翻页只转一步、
        不再长距离扫过全部封面；动画交给 set_current_index 的 easeOutCubic。
        """
        n = len(self._items)
        if n <= 1:
            return
        self.set_current_index(self._offset + d, animate=True)

    def mouseDoubleClickEvent(self, ev):
        # v3.0.56：双击是**唯一**的「打开详情」入口（单击已改为只翻页）。
        #   先无动画把该卡切到中间（避免详情页打开的项目和眼前看到的不一致），
        #   再发 itemActivated。
        i = self._hit_test(ev.pos())
        if i >= 0:
            self.set_current_index(i, animate=False)
            self.itemActivated.emit(i)

    def contextMenuEvent(self, ev):
        """右键某张封面 → `contextRequested(索引)`（v3.1.10）。

        本控件是自绘 QWidget，没有 Qt 现成的右键菜单通道；菜单内容由项目库页
        决定（只有它知道索引对应哪个项目），这里只负责「命中哪张卡」并把它切到
        中间 + 选中；空白处右键不发信号。
        """
        i = self._hit_test(ev.pos())
        if i < 0:
            return
        self.set_current_index(i, animate=False)
        self.contextRequested.emit(i)

    def leaveEvent(self, ev):
        self._hover = -1
        self.update()

    def mouseMoveEvent(self, ev):
        """v3.0.46：补上 hover 跟踪——`_hover` 之前只有初始化和 leaveEvent 会写，
        从未在移动时更新过，所以「悬停才显形」的中卡边框其实永远不显形。"""
        i = self._hit_test(ev.pos())
        if i != self._hover:
            self._hover = i
            self.setCursor(Qt.PointingHandCursor if i >= 0 else Qt.ArrowCursor)
            self.update()

    def _refresh_hover(self):
        """v3.0.55：按**鼠标当前真实位置**重算 `_hover`。

        `_hover` 存的是**索引**而不是项目 id——鼠标不动、只滚滚轮翻页时
        `mouseMoveEvent` 根本不会触发，翻页后这个老索引会落到另一张卡上，
        淡蓝框就「串位」到鼠标底下的别的卡上。翻页动画结束时调一次本方法，
        用 `QCursor` 的真实坐标重新命中测试，框就能精确落在鼠标底下那张卡；
        鼠标已移出控件则置 -1（不画）。
        """
        pos = self.mapFromGlobal(QCursor.pos())
        if not self.rect().contains(pos):
            i = -1
        else:
            i = self._hit_test(pos)
        if i != self._hover:
            self._hover = i
            self.setCursor(Qt.PointingHandCursor if i >= 0 else Qt.ArrowCursor)
