# -*- coding: utf-8 -*-
"""project_lib_qt.detail.summary —— 帧组卡尾部的「项目信息摘要」与「详细」窗口（v3.1.77）。

用户口径（2026-10-22）：「我想这个位置提供用户一段项目信息摘要：素材累计：帧数 X
曝光时间 | 堆栈累计：帧数 X 曝光时间 | 几组天区    拍摄者：***（帧数）| ***（帧数）」，
另外「再添加一个『详细』按钮，把更加详细的信息放在里面显示，比如每个天区有多少时间
素材，堆栈后每个天区堆栈了多少时间」。

数据全在 `pm.project_summary()` 里算（本模块只负责排版），所以摘要行与详细窗口
**永远不会各算一套**。

（自 `project_lib_qt/detail.py` 拆分后的新模块；对外接口由包 `__init__` 统一再导出。）
"""
from i18n import t  # i18n
import traceback

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QHeaderView)

from qfluentwidgets import (BodyLabel, CaptionLabel, MessageBoxBase,
                            SubtitleLabel, TableWidget)

# 详细窗口两张表：先按当前天区分组，再按拍摄者
_GROUP_COLS = (t("天区"), t("素材帧数"), t("素材时长"), t("堆栈帧数"), t("堆栈时长"), t("滤镜"), t("拍摄日期"))
_PERSON_COLS = (t("拍摄者"), t("帧数"), t("素材时长"))


def fmt_span(seconds):
    """秒 → 「47h48m」/「3m20s」/「—」（0 或负值）。

    Args:
        seconds: 秒数（int / float / None）。

    Returns:
        str: 人类可读的时长；无数据时是「—」而不是「0s」，避免误读成「跑过了但 0 秒」。
    """
    try:
        s = int(round(float(seconds or 0)))
    except (TypeError, ValueError):
        return "—"
    if s <= 0:
        return "—"
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    if h:
        return "%dh%02dm" % (h, m)
    if m:
        return "%dm%02ds" % (m, sec)
    return "%ds" % sec


def summary_head(data):
    """摘要**第一行**：素材累计 ｜ 堆栈累计 ｜ 几片天区（v3.1.77）。

    Args:
        data: `pm.project_summary()` 的返回值。

    Returns:
        str: 一行文本；没有任何素材时返回空串。
    """
    d = data or {}
    mat = d.get("material") or {}
    st = d.get("stack") or {}
    if not int(mat.get("frames") or 0):
        return ""
    return " ｜ ".join([
        t("素材累计：%d 帧 · %s") % (int(mat.get("frames") or 0),
                                  fmt_span(mat.get("seconds"))),
        t("堆栈累计：%d 帧 · %s") % (int(st.get("frames") or 0),
                                  fmt_span(st.get("seconds"))),
        t("%d 片天区") % int(d.get("groups") or 0),
    ])


def summary_people(data):
    """摘要**第二行**：全部拍摄者，一个不省（v3.1.77）。

    用户 2026-10-22：「『等 8 人』不行，要所有的拍摄者」—— 所以这里**不截断**，
    靠调用方把标签设成 `setWordWrap(True)`，宽度不够就换行。

    Args:
        data: `pm.project_summary()` 的返回值。

    Returns:
        str: ``拍摄者：葛(832) | 等潮(704) | …``；无拍摄者信息时返回空串。
    """
    ppl = list((data or {}).get("contributors") or [])
    if not ppl:
        return ""
    return t("拍摄者：") + " | ".join(
        "%s(%d)" % (p.get("name"), int(p.get("frames") or 0)) for p in ppl)


def summary_line(data):
    """整段摘要压成一行（悬停提示 / 无第二行位置时用）。"""
    head = summary_head(data)
    ppl = summary_people(data)
    if not head:
        return ""
    return head + ("　　" + ppl if ppl else "")


def summary_tooltip(data):
    """摘要行的悬停提示——完整版（拍摄者全列 + 堆栈口径说明）。"""
    d = data or {}
    st = d.get("stack") or {}
    lines = []
    ppl = list(d.get("contributors") or [])
    if ppl:
        lines.append(t("拍摄者（%d 人，按帧数排序）：") % len(ppl))
        lines.extend(t("  %s  %d 帧 · %s") % (p.get("name"), int(p.get("frames") or 0),
                                          fmt_span(p.get("seconds")))
                     for p in ppl)
    src = st.get("source")
    if src == "record":
        lines.append("")
        # v3.1.222：记录现在是**优先**来源（不再只是「成品没了」的兜底），
        # 所以不能再写「输出目录里没有成品」。
        lines.append(t("堆栈累计取自过程目录的堆栈记录（stack_result.json），"
                     "按实际参与堆栈的帧数 × 单帧曝光累计；同一画面的重复副本只算一次。"))
    elif src == "products":
        lines.append("")
        lines.append(t("堆栈累计按输出目录里的成品统计：每个天区取最新一份，"
                     "读成品头的帧数 × 单帧曝光。"))
    elif src == "foreign":
        lines.append("")
        lines.append(t("堆栈累计取自帧组里的外来堆栈成品（别人交来的整文件成品，"
                     "帧数 × 单帧曝光按成品头算）；本程序还没在这个项目里堆过。"))
    return "\n".join(lines)


class ProjectSummaryDialog(MessageBoxBase):
    """「详细」窗口：每个天区的素材/堆栈时长 + 每个拍摄者的帧数（v3.1.77）。

    Args:
        data: `pm.project_summary()` 的返回值。
        parent: 父窗口（⚠️ MessageBoxBase 传 None 会直接崩，必须给）。
    """

    def __init__(self, data, parent=None):
        super().__init__(parent)
        d = data or {}
        self._data = d              # v3.1.203：「复制」按钮用，别再算一遍
        self.viewLayout.setSpacing(8)
        self.viewLayout.addWidget(SubtitleLabel(t("项目信息摘要"), self))

        mat = d.get("material") or {}
        st = d.get("stack") or {}
        head = BodyLabel(
            t("素材累计：%d 帧 · %s　｜　堆栈累计：%d 帧 · %s　｜　%d 片天区")
            % (int(mat.get("frames") or 0), fmt_span(mat.get("seconds")),
               int(st.get("frames") or 0), fmt_span(st.get("seconds")),
               int(d.get("groups") or 0)), self)
        head.setWordWrap(True)
        # v3.1.203：总览这一行允许鼠标拖蓝选中 —— 用户只要一两个数时不用整份复制
        head.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.viewLayout.addWidget(head)

        self.viewLayout.addWidget(
            CaptionLabel(t("按当前天区分组（堆栈列靠成品的参考帧对位，没对上的显示「—」；"
                         "「外来」= 别人交来的整文件成品）："),
                         self))
        self.group_table = self._make_table(
            _GROUP_COLS, self._group_rows(d.get("per_group") or [],
                                          d.get("stack_unassigned")))
        self.viewLayout.addWidget(self.group_table)

        ppl = list(d.get("contributors") or [])
        if ppl:
            self.viewLayout.addWidget(CaptionLabel(
                t("按拍摄者（取自素材文件夹名；外来成品文件夹没名字时取文件名代号）："), self))
            self.viewLayout.addWidget(self._make_table(
                _PERSON_COLS,
                [["%s" % p.get("name"), "%d" % int(p.get("frames") or 0),
                  fmt_span(p.get("seconds"))] for p in ppl]))

        txt_note = ""
        if st.get("source") == "record":
            # v3.1.222：记录优先（见 `pm.project_summary`）—— 成品在不在都用它
            txt_note = (t("堆栈累计取自过程目录里的堆栈记录（stack_result.json），"
                        "按实际参与帧数 × 单帧曝光累计。"))
        elif st.get("source") == "foreign":
            txt_note = (t("堆栈累计取自帧组里的外来堆栈成品（别人交来的整文件成品）。"))
        elif st.get("source") == "none":
            txt_note = t("还没有跑过堆栈，堆栈累计为空。")
        if txt_note:
            note = CaptionLabel(txt_note, self)
            note.setWordWrap(True)
            self.viewLayout.addWidget(note)

        self.yesButton.setText(t("关闭"))
        # v3.1.203：「复制」按钮（用户 2026-12-03：弹窗里的字是程序画的、选不中，
        # 要能把拍摄者 / 帧数 / 素材时长 / 堆栈时长拷出来）。
        # ⚠️ 不新建按钮再 insert 到 `buttonLayout`：`MessageBoxBase` 初始化时会把
        #    buttonGroup 的布局重建一遍，外来控件实测被带走（`already deleted`）。
        #    直接复用自带那个「取消」按钮 —— 断开它原本的 reject，改连复制。
        try:
            self.copyButton = self.cancelButton
            self.copyButton.setText(t("复制"))
            self.copyButton.show()
            try:
                self.copyButton.clicked.disconnect()
            except Exception:
                pass
            self.copyButton.clicked.connect(self._copy_all)
        except Exception:
            traceback.print_exc()
        # 宽度定死：概述是自动换行的长文本，QLabel 的 sizeHint 按「一行」算，
        # 不设上限会把弹窗撑到整屏宽（`_SplitReportDialog` 踩过同样的坑）。
        try:
            self.widget.setFixedWidth(760)
        except Exception:
            pass

    def _copy_all(self):
        """把整份摘要复制到剪贴板（制表符分隔）→ 按钮闪一下「已复制」（v3.1.203）。

        为什么是制表符而不是纯文字：用户要拿这些数去核对 / 发人，粘 Excel 能直接
        分列，粘微信或 Word 也是一行一行的整齐文字，一份内容两种用途都够。
        """
        try:
            QApplication.clipboard().setText(summary_export_text(self._data))
        except Exception:
            traceback.print_exc()
            return
        btn = getattr(self, "copyButton", None)
        if btn is None:
            return
        try:
            btn.setText(t("已复制"))
            QTimer.singleShot(1500, lambda: btn.setText(t("复制")))
        except Exception:
            traceback.print_exc()

    # ---- 表格 ---- #
    @staticmethod
    def _make_table(cols, rows):
        """只读表格：行高 28、末列拉伸、不可编辑不可多选。"""
        t = TableWidget()
        t.setColumnCount(len(cols))
        t.setHorizontalHeaderLabels(list(cols))
        t.verticalHeader().setVisible(False)
        t.setBorderVisible(True)
        t.setBorderRadius(8)
        t.setWordWrap(False)
        t.setEditTriggers(QAbstractItemView.NoEditTriggers)
        t.setSelectionBehavior(QAbstractItemView.SelectRows)
        t.setSelectionMode(QAbstractItemView.SingleSelection)
        t.setRowCount(len(rows))
        for i, row in enumerate(rows):
            t.setRowHeight(i, 28)
            for j, v in enumerate(row):
                t.setItem(i, j, _cell(v))
        hh = t.horizontalHeader()
        hh.setSectionResizeMode(QHeaderView.ResizeToContents)
        if cols:
            hh.setSectionResizeMode(len(cols) - 1, QHeaderView.Stretch)
        # 高度按行数收（最多 10 行），别让表格把弹窗撑到屏幕外
        try:
            t.setFixedHeight(min(len(rows), 10) * 28 + 40)
        except Exception:
            pass
        return t

    @staticmethod
    def _group_rows(per_group, unassigned=None):
        rows = []
        for r in per_group:
            rows.append([
                (t("第 %d 片") % int(r.get("idx") or 0))
                + (t("（外来）") if r.get("foreign") else ""),
                "%d" % int(r.get("frames") or 0),
                fmt_span(r.get("seconds")),
                ("%d" % int(r.get("stack_frames") or 0)
                 if int(r.get("stack_frames") or 0) else "—"),
                fmt_span(r.get("stack_seconds")),
                str(r.get("filter") or "—"),
                str(r.get("date") or "—"),
            ])
        # v3.1.244：多天区里参考帧已不在任何分组的旧成品 → 单列一行，使按片合计
        # = 「堆栈累计」总数（用户 2026-12-16 同意加这行）
        _uf = int((unassigned or {}).get("frames") or 0)
        if _uf > 0:
            rows.append([t("未归属旧成品"), "—", "—", "%d" % _uf,
                         fmt_span((unassigned or {}).get("seconds")), "—", "—"])
        return rows


def _cell(text):
    """表格单元（左对齐、垂直居中）。"""
    from PySide6.QtWidgets import QTableWidgetItem
    it = QTableWidgetItem(str(text))
    it.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
    it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
    return it


def summary_export_text(data):
    """整份摘要 → **制表符分隔**的纯文本（v3.1.203）。

    用户 2026-12-03：「这个位置的信息无法选择文字拷贝，我需要复制出拍摄者、帧数、
    素材时长、堆栈时长等项目信息」。弹窗里的字是 QLabel 画的、表格又只能整行单选，
    所以给一个一键复制的整份文本。

    格式（三段，空行分隔）：

    ```
    素材累计：9557 帧 · 159h17m<TAB>堆栈累计：7480 帧 · 101h45m<TAB>7 片天区

    天区<TAB>素材帧数<TAB>素材时长<TAB>堆栈帧数<TAB>堆栈时长<TAB>滤镜<TAB>拍摄日期
    第 1 片<TAB>1886<TAB>31h26m<TAB>1518<TAB>25h18m<TAB>LP<TAB>2026-11-17~2026-11-30

    拍摄者<TAB>帧数<TAB>素材时长
    葛<TAB>2792<TAB>45h32m
    ```

    为什么用制表符：粘到 Excel 自动分列（用户常拿这些数去核对），粘到微信 / Word
    也只是一行一行的整齐文字 —— 同一份内容兼顾两种用途。

    Args:
        data: `pm.project_summary()` 的返回值。

    Returns:
        str: 可直接写进剪贴板的文本；没有任何素材时只有一行「素材累计：0 帧 · —」。
    """
    d = data or {}
    mat = d.get("material") or {}
    st = d.get("stack") or {}
    out = ["\t".join([
        t("素材累计：%d 帧 · %s") % (int(mat.get("frames") or 0),
                                  fmt_span(mat.get("seconds"))),
        t("堆栈累计：%d 帧 · %s") % (int(st.get("frames") or 0),
                                  fmt_span(st.get("seconds"))),
        t("%d 片天区") % int(d.get("groups") or 0),
    ])]
    out.append("")
    out.append("\t".join(_GROUP_COLS))
    for row in ProjectSummaryDialog._group_rows(d.get("per_group") or [],
                                                d.get("stack_unassigned")):
        out.append("\t".join(str(x) for x in row))
    ppl = list(d.get("contributors") or [])
    if ppl:
        out.append("")
        out.append("\t".join(_PERSON_COLS))
        for p in ppl:
            out.append("\t".join([
                str(p.get("name") or ""),
                "%d" % int(p.get("frames") or 0),
                fmt_span(p.get("seconds")),
            ]))
    return "\n".join(out)
