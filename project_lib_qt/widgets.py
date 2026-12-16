# -*- coding: utf-8 -*-
"""project_lib_qt.widgets —— 通用控件与表单骨架。

含：`_ScanWorker`（目录扫描线程）、`TileItemDelegate`（平铺卡片绘制）、
`FormGrid`/`_FoldBox`/`_FoldHeader`/`_BtnRow` 等表单组件与 `_icon()`。

（自原单文件 `project_lib_qt.py` 拆分而来；对外接口由包 `__init__` 统一再导出。）
"""
from i18n import t  # i18n
from PySide6.QtCore import (QEvent, QPointF, QRectF, QSize, QThread, Qt, Signal)
from PySide6.QtGui import (QColor, QFont, QFontMetricsF, QIcon, QPainter, QPainterPath,
                           QPen, QPixmap)
from PySide6.QtWidgets import (QApplication, QFrame, QGridLayout, QHBoxLayout,
                               QSizePolicy, QStyle, QStyleOptionViewItem,
                               QStyledItemDelegate, QVBoxLayout, QWidget)
from qfluentwidgets import (BodyLabel, CaptionLabel, FluentIcon, LineEdit,
                            MessageBoxBase, SubtitleLabel, SwitchButton)
from qt_ui_kit import Lbl, accent_text_color

import project_model as pm
import ui_metrics as M

from .style import (CARD_META_COLOR, CARD_NAME_COLOR, CARD_SUB_COLOR, DIVIDER_COLOR,
                    FORM_CELL_MIN_W, FORM_COL_GAP, FORM_CTRL_H, FORM_FIELD_MIN_W,
                    FORM_LABEL_W, FORM_ROW_GAP, FORM_SECTION_H, TILE_CARD_FILL,
                    TILE_NAME_PX, TILE_SEL_EDGE, TILE_SEL_FILL, TILE_SMALL_PX)

class _ScanWorker(QThread):
    """帧组扫描后台线程：包一层 pm.scan_frames，避免大目录卡界面（v3.0.14）。

    v3.0.61：加进度信号——扫描时界面显示进度条，不再「静默扫描」。
    `progress(已看帧数, 当前文件)` 由 pm.scan_frames 的 on_progress 回调转发。
    """

    finished = Signal(list)
    progress = Signal(int, str)      # (已扫描文件数, 当前文件名) —— v3.0.61

    def __init__(self, root, coord_fix=None):
        super().__init__()
        self.root = root
        # v3.1.107：项目的坐标共模偏移修正（None = 不修正）
        self.coord_fix = coord_fix
        # v3.1.242：扫描时被判为重复、没收进分组的副本（界面扫描完弹提示用）
        self.dups = []

    def run(self):
        def _on_prog(n, name):
            try:
                self.progress.emit(int(n), str(name))
            except Exception:
                pass
        try:
            res = pm.scan_frames(self.root, on_progress=_on_prog,
                                 coord_fix=self.coord_fix, dups=self.dups)
        except Exception:
            res = []
        self.finished.emit(res)
class TileItemDelegate(QStyledItemDelegate):
    """平铺格子的**全部**外观（v3.0.90 定稿）：卡片表面 + 圆角封面 + 三档文字。

    这里是平铺卡片样式的唯一出口 —— 卡片底、圆角、封面裁切、三行文字的字号/
    字重/颜色全在里面；`_apply_tiles_theme` 只管**页面**底色与悬停，不再碰任何形状。

    v3.0.90（方案 A，用户拍板）：**每一格都画卡片底**，选中只是把它提亮一档。
      v3.0.87~89 只有选中那格画底板 → 选中时「凭空多出一圈亮框」套在封面四周
      （封面内缩 4px，那圈提亮露在照片外面），用户读作「高亮把封面遮住了」。
      改成常态有底之后，选中不再生成新的一圈东西，只是同一张卡变亮。

    v3.0.88 按用户反馈改三件事（方案经用户拍板）：

    ① **圆角统一成同心**（原来一个格子上有三个值：封面 0、悬停 6、选中底板 10）——
       封面圆角 `M.TILE_COVER_RADIUS`(3)，卡片圆角 `M.TILE_CARD_RADIUS`(7)
       = 3 + 内边距 4，严格同心。封面**四个角都圆**（v3.0.89；v3.0.88 那版只圆
       上方两角）：封面本就四边各内缩 4px 才到卡缘，四角全圆才是「相框里的
       一张照片」，也和封面流那边（同样四角全圆）同一个口径。
    ② **去掉文字外的虚线焦点框**：那是 Qt 原生给「当前项 + 视图有焦点」画的
       `PE_FrameFocusRect`；选中已经由底板提亮表达，再套一道虚线是重复信号。
    ③ **三行文字建立层级**：原生委托一次只认一个字体，所以文字改由这里自绘 ——
       项目名 13px/中等/主色，目标名与摘要 11px/常规/次级色。顺带修掉「目标名为空
       时仍占一行」留下的空档（卡片高度不变，三行一律顶部对齐）。

    ⚠️ 仍要摘掉 `State_Selected`：Qt 画选中项的图标时会按选中态重绘（一张纯色
    封面被掺进约六成中灰，(192,96,48) → (148,109,93)），那同样是「盖住封面」。
    """

    PAD = M.TILE_PAD                #  4  封面与卡缘的间距（也是封面的同心偏移量）
    COVER_GAP = 4                   #  4  封面下缘 ↔ 文字首行
    LINE_GAP = 3                    #  3  行距
    RADIUS = M.TILE_CARD_RADIUS     #  7  卡片圆角（常态卡片底 / 悬停 / 选中，三处同值）
    EDGE_W = 1.0                    # 1px 选中底板的高光边
    SKY_BTN = 22                    # 22 封面右下角「在星图里看」圆钮直径（v3.1.195）
    SKY_INSET = 8                   #  8 圆钮离封面右下角的内缩距离

    # 点了圆钮 → 项目索引（与 QListWidget 的 UserRole 同一口径）
    skyRequested = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._cache = {}            # 圆角封面缓存（paint 是热路径）
        self._f_name = QFont()
        self._f_name.setPixelSize(TILE_NAME_PX)
        self._f_name.setWeight(QFont.Weight.Medium)
        self._f_small = QFont()
        self._f_small.setPixelSize(TILE_SMALL_PX)

    # ---------------- 尺寸 ---------------- #
    def _icon_size(self):
        """封面显示尺寸 = 视图的 iconSize（唯一出处，不由本类另立一套）。"""
        sz = self.parent().iconSize() if self.parent() is not None else QSize()
        return sz if sz.isValid() else QSize(150, 200)

    def _text_block_h(self):
        return int(round(QFontMetricsF(self._f_name).height()
                         + QFontMetricsF(self._f_small).height() * 2
                         + self.LINE_GAP * 2))

    def sizeHint(self, option, index):
        """卡片尺寸由这里定 —— 不再依赖原生按字体度量算出来的高度。"""
        iw, ih = self._icon_size().toTuple()
        return QSize(iw + self.PAD * 2,
                     ih + self.PAD * 2 + self.COVER_GAP + self._text_block_h())

    # ---------------- 绘制 ---------------- #
    def initStyleOption(self, option, index):
        """摘掉两个状态标志 + 清掉原生要画的图标与文字（这两样改由本类画）。"""
        super().initStyleOption(option, index)
        option.state &= ~(QStyle.State_Selected | QStyle.State_HasFocus)
        option.icon = QIcon()
        option.text = ""

    def _rounded_cover(self, icon, w, h):
        """封面裁成四角圆角，结果按图标缓存（paint 是热路径）。"""
        key = (icon.cacheKey(), w, h)
        got = self._cache.get(key)
        if got is not None:
            return got
        src = icon.pixmap(QSize(w, h))
        if src.isNull():
            src = QPixmap(w, h)
            src.fill(QColor(40, 40, 40))
        elif src.size() != QSize(w, h):
            src = src.scaled(w, h, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
        out = QPixmap(w, h)
        out.fill(Qt.transparent)
        r = M.TILE_COVER_RADIUS
        path = QPainterPath()
        path.addRoundedRect(QRectF(0, 0, w, h), r, r)     # 四角全圆（与封面流同口径）
        pt = QPainter(out)
        pt.setRenderHint(QPainter.Antialiasing, True)
        pt.setClipPath(path)
        pt.drawPixmap(0, 0, src)
        pt.end()
        if len(self._cache) > 256:      # 换一批项目后键本就会变，别让字典无限长
            self._cache.clear()
        self._cache[key] = out
        return out

    def paint(self, painter, option, index):
        rect = option.rect
        sel = bool(option.state & QStyle.State_Selected)

        # ① 卡片表面：**每一格都画**（v3.0.90 方案 A），画在原生内容**之下** ——
        #    是「托着」内容，不是「盖着」内容。
        #    旧版只在选中时才画这一层，于是选中看着像「凭空多出一圈亮框」套在封面
        #    四周（封面内缩 4px，那圈提亮就露在照片外面）。现在常态就有底、选中只
        #    提亮一档：选中 = 同一张卡变亮，不生成新的一圈东西。
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, True)
        r = QRectF(rect).adjusted(0.5, 0.5, -0.5, -0.5)   # 1px 笔迹压在格子边缘内侧
        if sel:
            painter.setPen(QPen(QColor(TILE_SEL_EDGE), self.EDGE_W))
            painter.setBrush(QColor(TILE_SEL_FILL))
        else:
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(TILE_CARD_FILL))
        painter.drawRoundedRect(r, self.RADIUS, self.RADIUS)
        painter.restore()

        # ② 原生：只剩「格子面板」（悬停底色由样式表给；图标与文字已在
        #    initStyleOption 里清空，原生不会再画）
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        super().paint(painter, opt, index)

        iw, ih = self._icon_size().toTuple()
        x = rect.left() + self.PAD
        y = rect.top() + self.PAD

        # ③ 封面（四角同心圆角）
        ic = index.data(Qt.DecorationRole)
        if isinstance(ic, QIcon):
            painter.drawPixmap(QPointF(x, y), self._rounded_cover(ic, iw, ih))

        # ④ 三行文字：项目名 / 目标名（可无）/ 摘要。空行直接跳过，不再留空档。
        raw = index.data(Qt.DisplayRole) or ""
        parts = [s.strip() for s in str(raw).split("\n")]
        while len(parts) < 3:
            parts.append("")
        lines = ((parts[0], self._f_name, CARD_NAME_COLOR),
                 (parts[1], self._f_small, CARD_SUB_COLOR),
                 (parts[2], self._f_small, CARD_META_COLOR))
        fms = {}
        ty = y + ih + self.COVER_GAP
        painter.save()
        for txt, font, color in lines:
            if not txt:
                continue
            fm = fms.get(font.pixelSize())
            if fm is None:
                fm = QFontMetricsF(font)
                fms[font.pixelSize()] = fm
            h = int(round(fm.height()))
            painter.setFont(font)
            painter.setPen(QColor(color))
            painter.drawText(QRectF(x, ty, iw, h),
                             Qt.AlignHCenter | Qt.AlignTop,
                             fm.elidedText(txt, Qt.ElideRight, iw))
            ty += h + self.LINE_GAP
        painter.restore()

        # ⑤ 悬停时封面右下角浮出「在星图里看」（v3.1.195）。
        #    平时不画，鼠标移到格子上才出现 —— 封面是用户最想看清的东西，
        #    常驻一个圆钮等于在每张照片上贴标记。
        if option.state & QStyle.State_MouseOver:
            self._paint_sky_btn(painter, self.sky_btn_rect(rect))

    # ---------------- 星图圆钮 ---------------- #
    def sky_btn_rect(self, rect):
        """圆钮矩形（绘制与点击判定共用同一份几何，避免两处数值对不上）。"""
        iw, ih = self._icon_size().toTuple()
        d = self.SKY_BTN
        right = rect.left() + self.PAD + iw - self.SKY_INSET
        bottom = rect.top() + self.PAD + ih - self.SKY_INSET
        return QRectF(right - d, bottom - d, d, d)

    def _paint_sky_btn(self, p, r):
        """深色圆底 + 一颗四角星。自绘而不引图标资源：图标在不同版本里名字会变。"""
        p.save()
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setPen(QPen(QColor(255, 255, 255, 70), 1.0))
        p.setBrush(QColor(14, 16, 22, 205))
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
        p.setBrush(QColor(150, 205, 255, 235))
        p.drawPath(path)
        p.restore()

    def editorEvent(self, event, model, option, index):
        """圆钮上的左键抬起 → 发索引；吃掉事件，别让视图当成选中/激活。"""
        if (event.type() == QEvent.MouseButtonRelease
                and event.button() == Qt.LeftButton
                and self.sky_btn_rect(option.rect).contains(event.pos())):
            try:
                self.skyRequested.emit(int(index.data(Qt.UserRole)))
            except (TypeError, ValueError):
                pass
            return True
        return super().editorEvent(event, model, option, index)

def _icon(name):
    """取 FluentIcon 成员，取不到返回 None（不同版本图标名可能不同，不硬崩）。"""
    return getattr(FluentIcon, name, None)


class _NameInputDialog(MessageBoxBase):
    """「改项目名」用的单行输入弹窗（v3.1.10）。

    项目名在 v3.0.30 改版后只剩只读显示，全程序没有任何改名入口；本弹窗是
    详情页页头铅笔按钮与项目库右键「重命名」的共同落点，两处弹的是同一个框。

    用 qfluentwidgets 的 `MessageBoxBase`（与项目里其它弹窗同一套观感）——
    「禁止裸 MessageBox」的一致性约定只管 `MessageBox` 本身，不涉及这里。
    名字为空时「确定」按钮置灰，点不下去，省得再弹一次「不能为空」。
    """

    def __init__(self, title, text="", placeholder=t("项目名称"), parent=None):
        # qfluentwidgets 的 MessageBoxBase 在 parent=None 时会直接 `parent.width()`
        # 崩掉（1.11.3 实测）——所以必须给它一个父控件：先用当前活动窗口，
        # 还没有就临时造一个 1×1 的隐藏控件兜底（保住引用，别被回收）。
        if parent is None:
            try:
                parent = QApplication.activeWindow()
            except Exception:
                parent = None
        self._orphan_parent = None
        if parent is None:
            try:
                parent = QWidget()
                parent.resize(1, 1)
                self._orphan_parent = parent
            except Exception:
                parent = None
        super().__init__(parent)
        self.name_edit = LineEdit(self)
        self.name_edit.setPlaceholderText(placeholder)
        self.name_edit.setText(text or "")
        self.name_edit.setClearButtonEnabled(True)
        self.viewLayout.addWidget(SubtitleLabel(title, self))
        self.viewLayout.addWidget(self.name_edit)
        self.yesButton.setText(t("确定"))
        self.cancelButton.setText(t("取消"))
        try:
            self.widget.setMinimumWidth(380)
        except Exception:
            pass
        # 空名字 / 只有空格 → 确定不可点（唯一判据就是这里的 value()）
        self.name_edit.textChanged.connect(
            lambda _t: self.yesButton.setEnabled(bool(self.value())))
        self.yesButton.setEnabled(bool(self.value()))
        try:
            self.name_edit.setFocus()
            self.name_edit.selectAll()
        except Exception:
            pass

    def value(self):
        """输入框里的名字（首尾空格已去）。"""
        return (self.name_edit.text() or "").strip()


def ask_name(parent=None, current="", title=t("修改项目名称")):
    """弹输入框问一个新名字 → str；取消或没填 → None。

    项目名 / 后续任何「改个名字」的场景都走这里，别各写一个弹窗。
    """
    dlg = _NameInputDialog(title, current, parent=parent)
    if not dlg.exec():
        return None
    return dlg.value() or None


class FormGrid:
    """表单栅格（v3.0.27）：把「标签 + 控件」成列对齐地铺进 QGridLayout。

    列结构 = [标签列][控件列] × pairs：
      · 标签列：定宽 FORM_LABEL_W、右对齐——同行/同卡所有标签右缘齐平；
      · 控件列：stretch=1 等分卡片剩余宽度——控件按列对齐，宽度自适应窗口，
        既不会被拉成长条（旧版按最大宽 + stretch 拉伸的病根），也不会溢出卡片；
      · 行内按钮（识别 / 添加 / 扫描…）一律固定宽度、垂直居中，不参与拉伸。

    同一张卡里所有行共用这个栅格实例，因此三类对齐（标签右缘、控件左缘、
    控件右缘）都是布局系统保证的，不依赖任何人工宽度常量。
    """

    def __init__(self, grid, parent, pairs=1):
        self.g = grid
        self.parent = parent
        self.pairs = max(1, int(pairs))
        self.r = 0
        # v3.1.26：行号 → 该行铺进去的控件（供 set_row_visible 整行显隐）。
        # QGridLayout 会跳过隐藏控件，所以整行控件都隐藏时行高自动收起、不留空行。
        self._rows = {}
        for c in range(self.pairs * 2):
            if c % 2 == 0:
                self.g.setColumnMinimumWidth(c, FORM_LABEL_W)
            else:
                self.g.setColumnStretch(c, 1)

    # ---- 内部 ---- #
    def _track(self, w):
        self._rows.setdefault(self.r, []).append(w)

    def _label(self, text, col):
        lb = Lbl(BodyLabel, text, self.parent)
        lb.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        # 定宽：所有卡片、所有行的标签列都落在同一宽度上（不随文字长短漂移）
        lb.setFixedSize(FORM_LABEL_W, FORM_CTRL_H)
        self.g.addWidget(lb, self.r, col)
        self._track(lb)
        return lb

    def _fit(self, w, col, span):
        """把控件放进控件列：统一行高；开关单独固定尺寸 + 左对齐。"""
        self._track(w)
        if isinstance(w, SwitchButton):
            # v3.0.32：text / onText / offText 是**三套独立属性**——只清 text 时，
            # 胶囊内仍在绘制 qfluentwidgets 的默认值「On」「Off」，40×24 的宽度
            # 装不下，右缘被切掉半个字（单开关特写里肉眼可见）。三处一并清空。
            w.setText("")
            w.setOnText("")
            w.setOffText("")
            # v3.0.33：宽度由 40 改回 44。v3.0.29 为凑 8pt 整格设 40，但
            # SwitchButton 内部 Indicator 是**硬编码 42×22**、另有 hBox 左边距 2，
            # 至少需要 44px——设 40 会从右侧裁掉 4px，胶囊右端圆角被切平、开启态
            # 圆点右边距从设计值 4px 压到 1px（贴边）。高度 24 保持（内部轨道仍为
            # 20，外层 2px 是留白，不影响比例）。
            w.setFixedSize(M.SW_W, M.GAP_XL)
            # v3.0.31：右对齐——开关右缘与同列输入框 / 下拉框的右缘落在同一条
            # 竖线上。旧版左对齐时开关右侧固定空出 179px（列宽 219 的 82%），
            # 一列里控件右缘在 359 / 180 之间来回跳，肉眼就是「参差不齐」。
            self.g.addWidget(w, self.r, col, 1, span,
                             Qt.AlignRight | Qt.AlignVCenter)
            return w
        try:
            w.setFixedHeight(FORM_CTRL_H)
        except Exception:
            pass
        # 忽略控件自身的 sizeHint（否则长文案的下拉会把所在列撑宽，同卡两列就不等宽了），
        # 列宽完全由栅格的 stretch 均分；最小宽度兜住可用性。
        try:
            w.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            w.setMinimumWidth(FORM_FIELD_MIN_W)
        except Exception:
            pass
        self.g.addWidget(w, self.r, col, 1, span)
        return w

    # ---- 对外 ---- #
    def row(self, fields):
        """铺一行：fields = [(label, widget, weight)]，1 ~ pairs 个字段。

        末字段自动占满该行剩余列宽（所以单字段行会横跨整卡宽度）。
        """
        total = self.pairs * 2
        col = 0
        last = len(fields) - 1
        for i, (text, w, weight) in enumerate(fields):
            if text:
                self._label(text, col)
            col += 1
            span = (total - col) if i == last else 1
            self._fit(w, col, span)
            col += span
        self.r += 1
        return self

    def set_row_visible(self, row, visible):
        """v3.1.26：整行显隐 —— 行内所有控件一起 setVisible。

        QGridLayout 跳过隐藏控件，故整行隐藏时该行高度自动收起（不留空行）。行号 =
        调用 `row()` **之前**读到的 `fg.r`，例如：
            _r0 = fg.r
            fg.row([("天光方式", box, 1)])
            fg.set_row_visible(_r0, 条件)
        调用方拿不到行号时（老代码）静默忽略，不影响原有布局。
        """
        for w in self._rows.get(int(row), ()):
            try:
                w.setVisible(bool(visible))
            except Exception:
                pass
        return self

    def set_row_stretch(self, row, factor=1):
        """v3.1.54：让某一**行吸收卡片的剩余高度**（配合 `_card(..., fill=True)`）。

        用途：运行进度卡的日志区要「窗口有多大就显示多少行」。默认卡片余量补在
        卡尾（`_card` 里的 `addStretch(1)`），栅格行自身不长大；把放日志的那一行
        设上 stretch 之后，卡片变高时多余高度才会落到该行里。
        """
        self.g.setRowStretch(int(row), int(factor))
        return self

    def set_cell_visible(self, row, index, visible):
        """v3.1.52：行内**第 index 组**（0 起）的「标签 + 控件」一起显隐。

        为什么需要它：`set_row_visible` 只能整行开关，而 v3.1.52 把「归一化方式」
        和「帧内阶数」并到同一行（都属天光处理的细节）之后，天光档位只启用其中
        一项时要单独藏掉另一格 —— 整行藏会把用得着的那项也藏了。

        `index` 按 `row()` 里字段的先后顺序（0 = 第一个字段）。两组都隐藏时行高
        同样自动收起（与 `set_row_visible(False)` 等价）。越界静默忽略。
        """
        ws = self._rows.get(int(row), ())
        for w in ws[int(index) * 2:int(index) * 2 + 2]:
            try:
                w.setVisible(bool(visible))
            except Exception:
                pass
        return self

    def caption(self, widget, height=18):
        """卡片尾注（无标签，控件列内）——封面来源 / 继承帧组等只读小字。"""
        try:
            widget.setFixedHeight(int(height))
        except Exception:
            pass
        self.g.addWidget(widget, self.r, 1, 1, self.pairs * 2 - 1)
        self.r += 1
        return self

    def full(self, widget):
        """整行铺满（含标签列）——给帧组树这类非表单内容用。"""
        self.g.addWidget(widget, self.r, 0, 1, self.pairs * 2)
        self.r += 1
        return self

    def param(self, items, ncols=3):
        """数值参数行：items = [(小标签, widget), ...] 按 ncols 列等分。

        v3.0.32：**直接铺进主栅格**，不再套独立的子栅格。小标签占主栅格的标签列
        （定宽 FORM_LABEL_W、右对齐），控件占控件列——于是标签右缘 / 控件左缘与
        同卡所有常规行落在同一条竖线上，竖着看是一条列。

        旧实现把参数行整体包进一个 QWidget 再塞到控件列里，子栅格的标签列只有
        FORM_CELL_LABEL_W(44)，于是「温度±℃」标签右缘落在 200、控件左缘落在
        212，比上一行的 144 / 156 整体右移 56px（= 44 + 列距 12），肉眼就是
        「没和上面对齐」。控件仍保底 FORM_CELL_MIN_W，数值不会被截断。
        """
        ncols = max(1, int(ncols))
        for i, (text, w) in enumerate(items):
            c = (i % ncols) * 2
            lb = Lbl(CaptionLabel, text, self.parent)
            lb.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            lb.setFixedSize(FORM_LABEL_W, FORM_CTRL_H)
            self.g.addWidget(lb, self.r, c)
            try:
                w.setFixedHeight(FORM_CTRL_H)
                w.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
                w.setMinimumWidth(FORM_CELL_MIN_W)
            except Exception:
                pass
            self.g.addWidget(w, self.r, c + 1)
            if i % ncols == ncols - 1:
                self.r += 1
        if len(items) % ncols:      # 尾行没放满也要占掉一行
            self.r += 1
        return self

    def section(self, text=""):
        """区块分割线（v3.0.30）：处理卡「堆栈参数 / 器材匹配 / 校准」三段的分界。

        一行 = 小标题 + 一条横线，整行跨满卡片（含标签列）。行高取
        FORM_SECTION_H(28)，与行距 4 相加恰好是行节距 32 —— 分割线占的也是
        「一行」，所以整卡的纵向节奏不被它打断（3029 的行节距断言仍成立）。
        1px 的横线是线条不是留白，不走 4pt 尺寸规则。
        """
        box = QWidget(self.parent)
        box.setObjectName("formSection")
        h = QHBoxLayout(box)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(M.GAP_SM)
        if text:
            h.addWidget(Lbl(CaptionLabel, text, box))
        ln = QFrame(box)
        ln.setObjectName("formDivider")
        ln.setFixedHeight(1)
        ln.setStyleSheet("QFrame#formDivider{background:%s;border:none;}"
                         % DIVIDER_COLOR)
        h.addWidget(ln, 1)
        box.setFixedHeight(FORM_SECTION_H)
        self.full(box)
        return self


class _FoldHeader(QWidget):
    """折叠区块标题行（v3.0.57）：整行可点，右侧给「展开 / 收起」。

    沿用 `FormGrid.section()` 的观感（小标题 + 一条横线，占一整行节距），
    objectName 也仍是 `formSection`——既有排版护栏按它数「处理卡三段分割线」。
    标题 / 横线 / 提示文字都是普通子控件，点它们时鼠标事件会冒泡到本行，
    所以点行内任何位置都能展开 / 收起。
    """

    def __init__(self, parent, text=""):
        super().__init__(parent)
        self._fold = parent
        self.setObjectName("formSection")
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(M.GAP_SM)
        if text:
            h.addWidget(Lbl(CaptionLabel, text, self))
        ln = QFrame(self)
        ln.setObjectName("formDivider")
        ln.setFixedHeight(1)
        ln.setStyleSheet("QFrame#formDivider{background:%s;border:none;}"
                         % DIVIDER_COLOR)
        h.addWidget(ln, 1)
        self.summary = Lbl(CaptionLabel, "", self)
        h.addWidget(self.summary)
        self.hint = Lbl(CaptionLabel, t("展开"), self)
        self.hint.setStyleSheet("color:%s;" % accent_text_color())
        h.addWidget(self.hint)
        self.setFixedHeight(FORM_SECTION_H)
        self.setCursor(Qt.PointingHandCursor)

    def mousePressEvent(self, e):
        self._fold.toggle()
        super().mousePressEvent(e)


class _FoldBox(QWidget):
    """可折叠表单区块（v3.0.57）：点标题行展开 / 收起，**默认收起**（校准段用）。

    内容区是一份**与外层同构**的 QGridLayout（pairs*2 列、偶数列定宽
    FORM_LABEL_W、奇数列 stretch=1、外边距 0、列距行距与外层一致），因此展开后
    标签右缘 / 控件左缘与外层常规行严格落在同一条竖线上——若另起一个带内边距的
    子容器，整块会右移，肉眼就是「没和上面对齐」（v3.0.32 修的正是这个）。

    收起用 `setVisible(False)`：布局不给隐藏件分配几何，所以折叠时内容区的
    坐标 / 宽高**不可测**——既有排版护栏要量校准段控件，须先 `set_collapsed(False)`。
    """

    def __init__(self, parent, text="", pairs=1, collapsed=True):
        super().__init__(parent)
        self.setObjectName("formFold")
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.head = _FoldHeader(self, text)
        v.addWidget(self.head)
        self.body = QWidget(self)
        g = QGridLayout(self.body)
        g.setContentsMargins(0, 0, 0, 0)
        g.setHorizontalSpacing(FORM_COL_GAP)
        g.setVerticalSpacing(FORM_ROW_GAP)
        v.addWidget(self.body)
        self.form = FormGrid(g, parent, pairs=pairs)
        self._collapsed = None
        self.set_collapsed(bool(collapsed))

    def set_collapsed(self, on):
        """收起 / 展开：收起时内容区隐藏（不留白、不占位）。"""
        on = bool(on)
        self._collapsed = on
        self.body.setVisible(not on)
        try:
            self.head.hint.setText(t("展开") if on else t("收起"))
        except Exception:
            pass

    def is_collapsed(self):
        return bool(self._collapsed)

    def toggle(self):
        self.set_collapsed(not self._collapsed)

    def set_summary(self, text):
        """标题行右侧的只读摘要（如「暗平 关」）——折叠时也看得见关键状态。"""
        try:
            self.head.summary.setText(text or "")
        except Exception:
            pass


class _BtnRow(QWidget):
    """行内「控件 + 固定宽按钮」组合（天体名 + 识别 / 目录 + 浏览）。

    组合体整体占满控件列，内部输入框自适应、按钮固定宽度——按钮再也不会
    被布局抻成长条（旧版「扫描 / 删除选中」被拉成巨型条的根因）。
    """

    def __init__(self, parent, field, buttons, gap=M.INLINE_GAP):
        super().__init__(parent)
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(gap)
        h.addWidget(field, 1)
        for b in buttons:
            h.addWidget(b, 0)
        self.field = field
