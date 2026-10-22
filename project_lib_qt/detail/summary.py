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
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QAbstractItemView, QHeaderView

from qfluentwidgets import (BodyLabel, CaptionLabel, MessageBoxBase,
                            SubtitleLabel, TableWidget)

# 详细窗口两张表：先按当前天区分组，再按拍摄者
_GROUP_COLS = ("天区", "素材帧数", "素材时长", "堆栈帧数", "堆栈时长", "滤镜", "拍摄日期")
_PERSON_COLS = ("拍摄者", "帧数", "素材时长")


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
        "素材累计：%d 帧 · %s" % (int(mat.get("frames") or 0),
                                  fmt_span(mat.get("seconds"))),
        "堆栈累计：%d 帧 · %s" % (int(st.get("frames") or 0),
                                  fmt_span(st.get("seconds"))),
        "%d 片天区" % int(d.get("groups") or 0),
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
    return "拍摄者：" + " | ".join(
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
        lines.append("拍摄者（%d 人，按帧数排序）：" % len(ppl))
        lines.extend("  %s  %d 帧 · %s" % (p.get("name"), int(p.get("frames") or 0),
                                          fmt_span(p.get("seconds")))
                     for p in ppl)
    src = st.get("source")
    if src == "record":
        lines.append("")
        lines.append("堆栈累计取自过程目录的堆栈记录（stack_result.json）；"
                     "输出目录里当前没有成品文件。")
    elif src == "products":
        lines.append("")
        lines.append("堆栈累计按输出目录里的成品统计：每个天区取最新一份，"
                     "读成品头的帧数 × 单帧曝光。")
    elif src == "foreign":
        lines.append("")
        lines.append("堆栈累计取自帧组里的外来堆栈成品（别人交来的整文件成品，"
                     "帧数 × 单帧曝光按成品头算）；本程序还没在这个项目里堆过。")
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
        self.viewLayout.setSpacing(8)
        self.viewLayout.addWidget(SubtitleLabel("项目信息摘要", self))

        mat = d.get("material") or {}
        st = d.get("stack") or {}
        head = BodyLabel(
            "素材累计：%d 帧 · %s　｜　堆栈累计：%d 帧 · %s　｜　%d 片天区"
            % (int(mat.get("frames") or 0), fmt_span(mat.get("seconds")),
               int(st.get("frames") or 0), fmt_span(st.get("seconds")),
               int(d.get("groups") or 0)), self)
        head.setWordWrap(True)
        self.viewLayout.addWidget(head)

        self.viewLayout.addWidget(
            CaptionLabel("按当前天区分组（堆栈列靠成品的参考帧对位，没对上的显示「—」；"
                         "「外来」= 别人交来的整文件成品）：",
                         self))
        self.group_table = self._make_table(
            _GROUP_COLS, self._group_rows(d.get("per_group") or []))
        self.viewLayout.addWidget(self.group_table)

        ppl = list(d.get("contributors") or [])
        if ppl:
            self.viewLayout.addWidget(CaptionLabel(
                "按拍摄者（取自素材文件夹名；外来成品文件夹没名字时取文件名代号）：", self))
            self.viewLayout.addWidget(self._make_table(
                _PERSON_COLS,
                [["%s" % p.get("name"), "%d" % int(p.get("frames") or 0),
                  fmt_span(p.get("seconds"))] for p in ppl]))

        txt_note = ""
        if st.get("source") == "record":
            txt_note = ("堆栈累计取自过程目录里的堆栈记录（成品文件当前不在输出目录里，"
                        "所以「堆栈帧数」这一列对不上具体天区）。")
        elif st.get("source") == "foreign":
            txt_note = ("堆栈累计取自帧组里的外来堆栈成品（别人交来的整文件成品）。")
        elif st.get("source") == "none":
            txt_note = "还没有跑过堆栈，堆栈累计为空。"
        if txt_note:
            note = CaptionLabel(txt_note, self)
            note.setWordWrap(True)
            self.viewLayout.addWidget(note)

        self.yesButton.setText("关闭")
        self.cancelButton.hide()
        # 宽度定死：概述是自动换行的长文本，QLabel 的 sizeHint 按「一行」算，
        # 不设上限会把弹窗撑到整屏宽（`_SplitReportDialog` 踩过同样的坑）。
        try:
            self.widget.setFixedWidth(760)
        except Exception:
            pass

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
    def _group_rows(per_group):
        rows = []
        for r in per_group:
            rows.append([
                ("第 %d 片" % int(r.get("idx") or 0))
                + ("（外来）" if r.get("foreign") else ""),
                "%d" % int(r.get("frames") or 0),
                fmt_span(r.get("seconds")),
                ("%d" % int(r.get("stack_frames") or 0)
                 if int(r.get("stack_frames") or 0) else "—"),
                fmt_span(r.get("stack_seconds")),
                str(r.get("filter") or "—"),
                str(r.get("date") or "—"),
            ])
        return rows


def _cell(text):
    """表格单元（左对齐、垂直居中）。"""
    from PySide6.QtWidgets import QTableWidgetItem
    it = QTableWidgetItem(str(text))
    it.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
    it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
    return it
