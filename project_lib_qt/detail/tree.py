# -*- coding: utf-8 -*-
"""project_lib_qt.detail.tree —— 帧组树（分组行）的填充、右键菜单与交互。

一行 = 一个分组（v3.0.58 起不展开逐帧明细）。含列内容填充、目录相对化显示、
高度同步、选中移除、右键「打开文件夹 / 按坐标拆分到文件夹」、滤镜快捷追加。

（自 `project_lib_qt/detail.py` 拆分而来；对外接口由包 `__init__` 统一再导出。）
"""
from i18n import t  # i18n
import csv
import os
import subprocess
import sys
import threading
import time
import traceback

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import QTreeWidgetItem
from qfluentwidgets import Action, InfoBar, InfoBarPosition, RoundMenu

import project_model as pm
from qt_ui_kit import ask

from ..style import FORM_BTN_W_SCAN
from .summary import (ProjectSummaryDialog, summary_head, summary_line,
                      summary_people, summary_tooltip)

# v3.1.42：帧数是**扫描那一刻**登记的数量，素材被移走后不会自己变。进详情页时
# 顺手核对一遍盘面：缺帧的组在「帧数」列显示 `2191（缺 160）`，「扫描」按钮自动
# 变成「重新扫描」，卡尾也报一句。
_MISS_COLOR = "#e5a14a"      # 缺帧提示（深色主题下的暖橙，不与选中蓝撞色）
_SCAN_W_ALERT = 96           # 「重新扫描」四字要的宽度（8pt 栅格 12×8）
# v3.1.74：「这一组有变化、下次只做有变化的会被重做」—— 整行淡红底（用户
# 2026-10-22 定：「整行改个颜色最醒目，比如淡红色」）。深色主题下的淡红：
# 比页面底 #202020 亮一档、明显偏红，又不至于压掉文字（文字仍是常规亮灰）。
_NEW_MAT_BG = "#3a2224"
# v3.1.201：备注列的「堆栈失败」用暗红 —— 与缺帧的暖橙（`_MISS_COLOR`）分开，
# 一眼能认出"这组跑挂了"而不是"盘上少了几帧"。
_FAIL_COLOR = "#e06c75"


def _summary_stamp(proj):
    """项目摘要缓存戳：成品目录 + 堆栈记录文件的修改时间（v3.1.237）。

    为什么不能只拿「输出目录」的 mtime：v3.1.151 起成品写进
    `32bit_out / 16bit_out / png_out` 子目录，往子目录里新增文件**不会**改变
    父目录的修改时间 —— 只盯根目录的话，跑完堆栈这个时间一动不动，「详细」
    窗口就一直吃跑之前的旧缓存（用户 2026-12-15：全部跑完，最后一片的堆栈
    信息在「详细」里总没有，过程目录的日志文件里却有）。

    返回值全是整数（纳秒时间戳 / 计数），可直接进缓存键比较。
    """
    proj = proj if isinstance(proj, dict) else {}
    out = str((proj.get("output") or {}).get("dir") or "")
    stamp = []
    dirs = []
    if out:
        try:
            dirs = list(pm.product_dirs(out) or [])
        except Exception:
            traceback.print_exc()
            dirs = [out] if os.path.isdir(out) else []
    for d in dirs:
        try:
            stamp.append(int(os.stat(d).st_mtime_ns))
        except OSError:
            stamp.append(0)
    try:
        sr = pm.stack_result_path(proj)
        stamp.append(int(os.stat(sr).st_mtime_ns)
                     if sr and os.path.isfile(sr) else 0)
    except Exception:
        stamp.append(0)
    return tuple(stamp)


class _MissReader(QObject):
    """后台核对的回调口：信号跨线程 → 槽在主线程执行。"""
    done = Signal(list)


def _count_missing(sessions):
    """每个分组里「文件已不在原目录」的帧数 → `[缺帧数, ...]`（v3.1.42）。

    按目录 `scandir` 一次拿到全部文件名再比，**不逐帧 stat**：6109 帧只分布在
    十来个文件夹里，列目录比 6109 次 `isfile` 快一个量级。目录不存在或列不出来
    → 该目录的帧全部算缺（这正是用户看到的真实情况）。
    """
    cache = {}
    out = []
    for s in (sessions or []):
        miss = 0
        for f in ((s or {}).get("frames") or []):
            p = f.get("path") if isinstance(f, dict) else None
            if not p:
                continue
            d = os.path.dirname(os.path.abspath(p))
            key = os.path.normcase(d)
            names = cache.get(key)
            if names is None:
                try:
                    names = {os.path.normcase(e.name) for e in os.scandir(d)
                             if e.is_file()}
                except OSError:
                    names = set()
                cache[key] = names
            if os.path.normcase(os.path.basename(p)) not in names:
                miss += 1
        out.append(miss)
    return out


class _TreeMixin:
    """帧组树：填充 / 高度 / 目录显示 / 右键菜单 / 移除与过滤。"""

    def _fill_sessions(self, sessions=None):
        """帧组树 = 分组行 + 「拍摄日期 × 文件夹」子行（v3.1.17）。

        v3.0.58 去掉的是**逐帧明细**（文件名 / 单帧曝光等，信息量低还撑树）；
        v3.1.9 挂回来的是**文件夹**子行；v3.1.14 单天区按天区归并之后，同一片天区
        的多个拍摄批次并成了一片 —— 117 帧横跨三天却只在一行里显示日期区间
        （`2026-10-05~2026-10-07`），看不出每天各多少帧。用户 2026-10-12 要求
        「表格树展开能显示日期分组」，故子行改为「某天 + 某文件夹」一行：

            · 同一天只用了一个文件夹 → 一天一行（最常见的形态）；
            · 同一天跨了多个文件夹 → 自动按文件夹细分，日期与文件夹都不丢。

        `_collect_sessions()` 仍从**数据源**取 frames、**只读顶层行**，
        所以子行纯显示，不影响保存到项目的帧数据。
        """
        if sessions is None:
            sessions = (self.proj or {}).get("sessions", [])
        # v3.1.63：**每次建表都按当前行序重写备注**。合并 / 拆分 / 移除分组之后
        # 备注里的「第几片 / 共几片」若不跟着走，就会和漂移图报的组号对不上
        #（用户 2026-10-18 实测：备注写着「共 11 片」，图上已经是「第4片」）。
        # 幂等、纯字符串，改完不额外落盘（下次保存自然带上）。
        # v3.1.65：扫描完传进来的是**显式** sessions（还没写回 proj），这条也要编号，
        # 所以不再放在 `if sessions is None` 里。
        try:
            sessions = pm.renumber_sessions(sessions)
            if self.proj is not None:
                self.proj["sessions"] = sessions
        except Exception:
            traceback.print_exc()
        # v3.1.42：核对结果是按**分组下标**对位的 —— 分组换了对象（扫描 / 重新
        # 分组 / 移除）就整份作废，否则「组2 缺 160」会挂到别的组头上。
        key = getattr(self, "_verify_key", None)
        if not key or key[0] != id(sessions) or key[1] != len(sessions):
            self._miss_by_gi = []
        self.tree.clear()
        # v3.1.74：先算出「哪几组有变化」再逐行画 —— 标红与「只做有变化的」
        # 按钮读的是同一份判断（`pipeline_runner.plan_groups`）。
        # v3.1.234：外来堆栈成品**不进表**（用户 2026-12-13「不留成品组」）。
        # 新扫描已把它移出 sessions（折算量记在 proj["foreign_stats"]），这里是给
        # 「还没重扫的老项目」兜底 —— 它们的 sessions 里仍带着成品组。
        # ⚠️ 必须**先过滤再建行**：行下标与 `_group_flags` / `_group_seq` 的 gi
        #    是同一套编号，跳过某行会让后面所有 gi 错位一格。
        sessions = [s for s in (sessions or [])
                    if not (isinstance(s, dict) and s.get("foreign_stack"))]
        self._refresh_group_flags(sessions)
        for gi, s in enumerate(sessions):
            top = QTreeWidgetItem(self.tree)
            self._set_group_item(top, s, gi)
            for day, folder, n in self._group_days(s):
                kid = QTreeWidgetItem(top)
                self._set_day_item(kid, day, folder, n)
        # v3.1.48：**默认全部收拢**（用户 2026-10-17：「这个表格树默认不展开，全部
        # 收拢，一般不会去展开看的，每次进项目详情页或者重新扫描分组都是展开的」）。
        # 此前这里是 `top.setExpanded(True)`，一进页面就摊开「日期 × 文件夹」子行，
        # 几十行把树撑到上限、要滚动。新建的 QTreeWidgetItem 本来就是收起态，
        # 再显式 collapseAll 一次兜住「清空后复用」的情况。
        self.tree.collapseAll()
        self._sync_tree_height()
        # v3.1.42：重建树时顺手把「扫描 / 重新扫描」按钮对齐（扫描完、重新分组
        # 之后缺口会变，按钮不能停在旧文字上）。
        self._sync_scan_btn(sum(int(x or 0)
                                for x in (getattr(self, "_miss_by_gi", None) or [])))
        # v3.1.44：分组一变，漂移图里的坐标 / 组号 / 每帧数就全过期了 —— 这里统一
        # 触发重算（用户 2026-10-17：重新分组后视框要实时更新）。指纹含组号：
        # 分组变了自动后台重读帧头，没变就直接命中缓存（秒回）。
        # 扫描 / 重新分组 / 按坐标拆分 三条路都经过本函数，所以只此一处即可。
        try:
            self._groupmap_start()
        except Exception:
            traceback.print_exc()

    def _group_days(self, s):
        """分组 → 按「拍摄日期 × 文件夹」拆分 `[(日期, 文件夹, 帧数), ...]`（v3.1.17）。

        从分组自带的帧清单现算（每帧都带 `path` 与 `date`），**不改数据、不改存档
        格式**，所以老项目（存档里没有日期字段的）照样能显示 —— 那种帧会归到
        「日期为空」的那一行。排序：日期升序（无日期的排最后）→ 帧数降序 → 路径，
        保证同一份素材每次显示的顺序一致。
        """
        counts = {}
        for f in (s or {}).get("frames") or []:
            fr = f if isinstance(f, dict) else {"path": f}
            d = os.path.dirname(str(fr.get("path") or ""))
            day = str(fr.get("date") or "").strip()
            if not d and not day:
                continue
            key = (day, d)
            counts[key] = counts.get(key, 0) + 1
        if counts:
            return sorted(((day, d, n) for (day, d), n in counts.items()),
                          key=lambda x: (x[0] == "", x[0], -x[2], x[1].lower()))
        # 极老的存档可能没有逐帧清单 → 退回分组自己的目录 / 日期字段
        d = str((s or {}).get("open_dir") or (s or {}).get("dir") or "").strip()
        if d and t(" 等 ") not in d:
            day = str((s or {}).get("date") or "").split("~")[0].strip()
            return [(day, d, int((s or {}).get("count") or 0))]
        return []

    def _set_day_item(self, item, day, folder, n):
        """填一个「日期 × 文件夹」子行（v3.1.17）：帧数 + 拍摄日期 + 目录。

        只填这三列 —— 画幅 / 滤镜 / 曝光 / 增益 / 温度是整组共有的属性，逐天重复
        只会把这几列挤满（与 v3.1.9 文件夹子行同一口径）。`_child_dir` 这个键沿用：
        右键菜单与「删除选取」都靠它认「这是子行、不能单独删」。
        """
        for c in range(self.tree.columnCount()):
            item.setText(c, "")
        item.setText(4, str(int(n or 0)))
        item.setText(7, str(day or ""))
        shown = folder if t(" 等 ") in str(folder) else self._dir_display(folder)
        item.setText(8, shown)
        item.setToolTip(7, str(day or ""))
        item.setToolTip(8, folder)     # 列里是短写法，完整路径进悬停提示
        item.setData(0, Qt.UserRole, {"_child_dir": folder,
                                      "date": str(day or ""),
                                      "count": int(n or 0)})

    def _visible_rows(self, item):
        """某个节点当前**看得见**的行数（自己 + 展开后的子树），v3.1.48。"""
        n = 1
        if item is not None and item.isExpanded():
            for j in range(item.childCount()):
                n += self._visible_rows(item.child(j))
        return n

    def _sync_tree_height(self):
        """按当前**可见行数**调整帧组树高度（v3.0.58；v3.1.48 起算收拢后的行数）。

        分组 + 子行（v3.1.48 起默认全收拢）<=3 → 3 行；再多逐行长高，**封顶 6 行**
        （v3.1.27：用户 2026-10-15 定案，原为 12 行，为下栏腾高度），
        超出由树内滚动，整页不被撑高。子行层级以后若再加一层，这里不用改
        （写成递归而不是「顶层 + 一层」）。

        ⚠️ 只数**展开着的**子行：默认收拢时若还按全部子行折算，一棵只有 2 组的
        树也会顶到 6 行封顶，白占 84px 高度（v3.1.48 之前的实际表现）。
        """
        try:
            n = sum(self._visible_rows(self.tree.topLevelItem(i))
                    for i in range(self.tree.topLevelItemCount()))
            h = self._tree_height_for(n)
            # v3.1.65：横向滚动条会吃掉最下面一行的一半。素材文件夹名长的时候
            # 树是出横条的（列宽被内容撑开），原来高度只按行数算，结果第 5 行
            # 被压在横条底下露不出来。横条在的时候把它的高度补进框高。
            try:
                sb = self.tree.horizontalScrollBar()
                if sb is not None and not sb.isHidden():
                    h += max(0, int(sb.sizeHint().height()))
            except Exception:
                pass
            self.tree.setFixedHeight(h)
        except Exception:
            traceback.print_exc()

    def _size_text_of(self, s):
        """一行（分组 / 单帧）的画幅文字 → `2160×3840` / `2 种尺寸` / `""`（v3.1.0）。

        取值优先级：
          ① 分组行已填好的 `size_text`（`split_sessions_by_pointing` 三级分组时写入）；
          ② 逐帧读 `NAXIS1/NAXIS2` 统计 —— 只有一种尺寸就显示它，多种显示
             `N 种尺寸`（这种行说明它是旧数据 / 未按三级重分组的组）；
          ③ 都读不到 → 空串。
        """
        txt = str((s or {}).get("size_text") or "").strip()
        if txt:
            return txt
        # 单帧 dict 可能自带 w/h；否则退回读头
        frames = (s or {}).get("frames")
        targets = frames if isinstance(frames, list) else [s]
        sizes = []
        for f in targets:
            if not isinstance(f, dict):
                continue
            w = int(f.get("naxis1") or f.get("width") or 0)
            h = int(f.get("naxis2") or f.get("height") or 0)
            if w <= 0 or h <= 0:
                p = f.get("path")
                if p:
                    try:
                        c = pm.read_fits_cards(p)
                        w = int(float((c.get("NAXIS1") or "0").split("/")[0]))
                        h = int(float((c.get("NAXIS2") or "0").split("/")[0]))
                    except (TypeError, ValueError):
                        w = h = 0
            if w > 0 and h > 0:
                k = "%d×%d" % (w, h)
                if k not in sizes:
                    sizes.append(k)
        if len(sizes) == 1:
            return sizes[0]
        if len(sizes) > 1:
            return t("%d 种尺寸") % len(sizes)
        return ""

    def _refresh_group_flags(self, sessions=None):
        """算出每行「有没有变化」→ `{行下标: (True/False, 原因)}`（v3.1.74）。

        判断本身在 `pipeline_runner.plan_groups()` 里 —— 与底部「只做有变化的」
        按钮、右键「执行这一组」用的是**同一个函数**。两处各写一套判据迟早对不上，
        用户就会看到「标红了却没跑」或者「没标红却跑了」。

        对不上的行（没参与分组的组、`_nc` 未分组…）不标红，也不报错。
        """
        flags = {}
        self._group_flags = flags
        self._group_seq = {}            # 行下标 → 一键执行里的组号（seq）
        try:
            import pipeline_runner as plr
            pack = plr.plan_groups(self.proj or {})
        except Exception:
            # 只影响「标红」这个提示，不该连带把树建不起来
            traceback.print_exc()
            return
        by_sig = {}
        for it in (pack.get("plan") or []):
            g = it.get("group") or {}
            sig = frozenset(pm._frame_key(p) for p in (g.get("frames") or []))
            if sig:
                by_sig[sig] = (bool(it.get("changed")), it.get("why") or "",
                               int(g.get("seq") or 0), str(it.get("state") or ""))
        for gi, s in enumerate(sessions or []):
            sig = frozenset(
                pm._frame_key(f.get("path") if isinstance(f, dict) else f)
                for f in (s.get("frames") or []))
            got = by_sig.get(sig)
            if got:
                flags[gi] = (got[0], got[1], got[3])
                if got[2]:
                    self._group_seq[gi] = got[2]

    def _set_group_item(self, item, s, gi=None):
        # v3.1.233：**外来堆栈成品**别再顶着「Light」冒充原始素材（用户 2026-12-13：
        # 「g2 里的堆栈成品怎么被识别为原始素材列在表格里了」）。这类组的 kind 仍是
        # light（为了让统计链路照常走），但它是**一个整文件**、帧数来自成品头里的
        # NCOMBINE，必须一眼能看出来。
        if s.get("foreign_stack"):
            item.setText(0, t("成品"))
            item.setToolTip(0, t("外来堆栈成品：单个整文件，不是逐帧原始素材；"
                               "这里显示的帧数按成品头里的 NCOMBINE 折算"))
        else:
            item.setText(0, pm.FRAME_KINDS.get(s.get("kind"),
                                               s.get("kind") or "light"))
        # v3.1.0：第 1 列「画幅」= 三级分组的**第一级**。分组行直接取
        # `size_text`（split_sessions_by_pointing 填好）；老数据 / 未分组行
        # 没有这个字段 → 退回逐帧尺寸统计（同尺寸显示 `2160×3840`，
        # 多尺寸显示 `N 种尺寸`），保证任何行都不会空着。
        item.setText(1, self._size_text_of(s))
        item.setText(2, str(s.get("filter") or ""))
        item.setText(3, str(s.get("exposure") or 0))
        # v3.1.42：登记数 → 缺帧时显示 `盘上实际（缺 N）`，见 `_count_text`
        n_frames = int(s.get("count") or len(s.get("frames", [])))
        item.setText(4, self._count_text(gi, n_frames))
        if self._miss_of(gi):
            miss = self._miss_of(gi)
            item.setForeground(4, QBrush(QColor(_MISS_COLOR)))
            item.setToolTip(4, t("登记的 %d 帧里有 %d 帧已不在原目录。\n"
                               "盘上实际可用 %d 帧；分组仍是上次扫描的结果，\n"
                               "点「重新扫描」可按当前素材重算。")
                            % (n_frames, miss, n_frames - miss))
        item.setText(5, str(s.get("gain") or 0))
        item.setText(6, str(s.get("temp") or 0))
        item.setText(7, str(s.get("date") or ""))
        # v3.0.59：目录列显示相对「原始素材目录」的短写法
        #（根目录本身 = `..\`，子文件夹 = `..\名字`），不再铺一长串绝对路径把
        #  后面的列全挤掉。完整路径仍存在 UserRole 里，右键「打开文件夹」用它。
        # v3.0.62：按天区重组的组跨多个文件夹时，`dir` 是「xx 等 N 个文件夹」
        #  概览串 —— 那种情况不做相对化（它不是真路径，rel_dir_display 也认不出）。
        dirv = s.get("dir") or ""
        if t(" 等 ") in dirv:
            shown = dirv
        else:
            shown = self._dir_display(dirv)
        item.setText(8, shown)
        item.setText(9, self._note_text(s, gi))
        item.setData(0, Qt.UserRole, dict(s))
        # v3.1.74：这一组有变化（新增/减少帧、参数改了、成品不在了）→ 整行淡红。
        self._paint_row(item, gi)

    def _stack_state(self, gi):
        """这一组现在走到哪一步 → `"已堆栈"` / `"堆栈失败"` / `"已手动筛选"` /
        `"未堆栈"` / `""`（v3.1.200 起；v3.1.201 扩成三步）。

        判据不在这里另写一套：`_group_flags` 的第 3 项就是
        `pipeline_runner.plan_groups()` 算出的 `state`（与「只做有变化的」
        同一个来源），优先级也在那边定死 ——

          · 台账最后一次失败 → 堆栈失败（哪怕更早成功过，用户现在关心"这组坏了"）；
          · 有成品且文件还在 → 已堆栈；
          · 手动筛过但没堆 → 已手动筛选；
          · 其余 → 未堆栈。

        对不上计划的行（没参与分组的杂项、空组）留空，不瞎标。
        """
        flag = (getattr(self, "_group_flags", None) or {}).get(gi)
        if not flag:
            # v3.1.232：**单天区**项目没有分组，`plan_groups()` 返回空 plan →
            # 没有组级台账，备注列只剩「单天区」三个字（用户 2026-12-13 截图：
            # 「未堆栈 / 已堆栈的标记怎么没有了」）。这里退回项目级判据。
            if gi == 0 and self.tree.topLevelItemCount() <= 1:
                return self._project_stack_state()
            return ""
        state = flag[2] if len(flag) > 2 else ""
        return {"ok": t("已堆栈"), "failed": t("堆栈失败"),
                "manual": t("已手动筛选")}.get(str(state or ""), t("未堆栈"))

    def _project_stack_state(self):
        """单天区项目的堆栈状态 → `"已堆栈"` / `"未堆栈"`（v3.1.232）。

        判据：本程序堆过（`stack_result.json` 有记录）**或**输出目录里有成品。
        先看记录（快），没有再扫成品目录（几十毫秒）。
        """
        proj = self.proj or {}
        try:
            if pm.load_stack_result(proj):
                return t("已堆栈")
        except Exception:
            pass
        try:
            prods, _n, _s = pm.scan_stack_products(proj)
            if prods:
                return t("已堆栈")
        except Exception:
            traceback.print_exc()
        return t("未堆栈")

    def _note_text(self, s, gi):
        """备注列文字 = 「第几片 / 共几片」+「是否堆栈过」（v3.1.200）。

        编号由 `pm.renumber_sessions()` 写进 `note`，堆栈状态在**显示时**拼上 ——
        状态会随每次运行变化，写进存档只会过期（老项目还带着旧状态）。
        """
        note = str((s or {}).get("note") or "")
        st = self._stack_state(gi)
        if note and st:
            return "%s · %s" % (note, st)
        return note or st

    def _paint_row(self, item, gi):
        """给一行上 / 清「有变化」底色（v3.1.74）。

        每列都要单独设：QTreeWidgetItem 没有「整行背景」这种 API，只设第 0 列
        会变成「只有第一格红」。子行（日期×文件夹）不上色，免得看着是一整块。
        """
        flag = (getattr(self, "_group_flags", None) or {}).get(gi)
        on = bool(flag and flag[0])
        br = QBrush(QColor(_NEW_MAT_BG)) if on else QBrush()
        for c in range(self.tree.columnCount()):
            item.setBackground(c, br)
        # v3.1.201：失败的组，备注那一格用暗红 —— 底色已经被「有变化」占了，
        # 文字色是唯一还能区分「跑挂了」的信号。
        try:
            bad = bool(flag and len(flag) > 2 and str(flag[2]) == "failed")
            if bad:
                item.setForeground(9, QBrush(QColor(_FAIL_COLOR)))
            else:
                # ⚠️ 清成 None，不要传空 QBrush()：空刷子在某些 Qt 版本里会被当成
                #    「黑色实心」，深色主题下备注直接看不见。
                item.setData(9, Qt.ForegroundRole, None)
        except Exception:
            traceback.print_exc()
        if on:
            item.setToolTip(9, t("%s\n\n这一组有变化：%s\n点底部「只做有变化的」会重做它，"
                               "或在右键菜单里「执行这一组」。")
                            % (item.text(9), flag[1] or t("内容变了")))
        else:
            # v3.1.200：备注列现在是「第N片 / 共M片 · 已堆栈」，提示直接用同一串
            item.setToolTip(9, item.text(9))

    def _paint_group_flags(self):
        """跑完之后按新的 `_group_flags` 重刷顶层行（底色 + 备注列的堆栈状态）。

        v3.1.200：堆栈状态是显示时拼的，跑完一组就必须连文字一起重写 ——
        只刷底色的话，刚堆完的那行还挂着「未堆栈」。
        """
        n = self.tree.topLevelItemCount()
        for gi in range(n):
            it = self.tree.topLevelItem(gi)
            if it is None:
                continue
            s = it.data(0, Qt.UserRole) or {}
            if isinstance(s, dict):
                it.setText(9, self._note_text(s, gi))
            self._paint_row(it, gi)

    def _miss_of(self, gi):
        """分组下标 → 该组缺帧数（核对结果还没到 / 下标越界 → 0）。"""
        try:
            return int((getattr(self, "_miss_by_gi", None) or [])[gi])
        except (IndexError, TypeError, ValueError):
            return 0

    def _added_of(self, gi):
        """分组下标 → 本轮扫描新增帧数（v3.1.179；没标记 / 越界 → 0）。

        标记存在 `proj["scan_added"]`，键是 `pm.session_key`（目录+日期+类型）。
        扫描时写入，**堆栈完这一组就删掉**（用户 2026-12-02：堆过的组不该再挂着
        「新增」）；手动合并 / 拆分后键对不上，自然不再显示。
        """
        try:
            book = (self.proj or {}).get("scan_added") or {}
            s = ((self.proj or {}).get("sessions") or [])[gi]
            if not isinstance(book, dict) or not isinstance(s, dict):
                return 0
            return int(book.get(pm.session_key(s), 0) or 0)
        except (IndexError, TypeError, ValueError, AttributeError):
            return 0

    def _count_text(self, gi, n):
        """「帧数」列文字 —— 缺帧 / 本轮新增（v3.1.42 / v3.1.179）。

        缺帧时前面那个数是**盘上实际可用**（`n - 缺`），与 v3.1.42 一致。
        两种标记可能同时出现（既有文件被移走、又加了新帧），这时写成
        `盘上实际（缺 3、新增 120）`。
        """
        n = int(n or 0)
        miss = self._miss_of(gi)
        add = self._added_of(gi)
        bits = []
        if miss:
            bits.append(t("缺 %d") % miss)
        if add:
            bits.append(t("新增 %d") % add)
        if not bits:
            return str(n)
        return "%d（%s）" % (n - miss if miss else n, "、".join(bits))

    def _source_root(self):
        """当前「原始素材目录」（帧组卡目录框里的值）——目录列短写法的基准。"""
        try:
            return (self.raw_dir_edit.text() or "").strip()
        except Exception:
            return ""

    def _dir_display(self, folder):
        """分组目录 → 界面短写法（v3.0.59）。"""
        return pm.rel_dir_display(folder, self._source_root())

    def _set_frame_item(self, item, fr):
        item.setText(0, pm.FRAME_KINDS.get(fr.get("kind"), fr.get("kind") or "light"))
        item.setText(1, self._size_text_of(fr))
        item.setText(2, str(fr.get("filter") or ""))
        item.setText(3, str(fr.get("exposure") or 0))
        item.setText(4, "")
        item.setText(5, str(fr.get("gain") or 0))
        item.setText(6, str(fr.get("temp") or 0))
        item.setText(7, str(fr.get("date") or ""))
        item.setText(8, str(fr.get("name") or ""))
        item.setText(9, "")
        item.setData(0, Qt.UserRole, dict(fr))

    def _collect_sessions(self):
        """从帧组树回读分组清单（v3.0.58 改从数据源取 frames）。

        树自 v3.0.58 起只列分组、不再挂逐帧子节点，所以**不能**再从子节点收
        frames——否则每组都会被收成空帧、`count` 归零，项目里的帧数据就丢了。
        frames 与 count 一律沿用分组行 `Qt.UserRole` 里存的那份原始 dict
        （由 `_set_group_item` 写入，来自扫描结果 / 项目存档，始终是完整的）。
        """
        out = []
        for i in range(self.tree.topLevelItemCount()):
            top = self.tree.topLevelItem(i)
            s = dict(top.data(0, Qt.UserRole) or {})
            frames = s.get("frames") or []
            if not isinstance(frames, list):
                frames = []
            s["frames"] = frames
            s["count"] = len(frames) or int(s.get("count") or 0)
            out.append(s)
        return out

    def _delete_selected(self):
        """移除选中的分组（v3.0.58）。

        **只从项目的帧组清单里移除，不碰硬盘上的任何文件**（用户明确要求：
        「删除的是原始帧数据库包含的范围，不要删除硬盘文件」）。移除后重扫
        一次素材目录即可恢复。

        旧版这里是「删除选中」并**连带清理磁盘文件**，风险高且与用户预期不符，
        本轮一并改掉（树也只列分组，不再有可单独删除的单帧）。
        """
        items = self.tree.selectedItems()
        if not items:
            return
        removed = 0
        # v3.1.9：树多了子行，选中子行时按它所属的分组处理
        #（子行本身不可单独移除——一天 / 一个文件夹不是一片天区）。
        # v3.1.17：子行层级不再固定，逐级上溯到顶层行，别只取一层父。
        seen = set()
        tops = []
        for it in items:
            top = it
            while top.parent() is not None:
                top = top.parent()
            if id(top) in seen:
                continue
            seen.add(id(top))
            tops.append(top)
        # v3.1.65：先问一句再移除。这是**不可撤销**的操作 —— 接口说明里写的
        # 「重扫即可恢复」只对按坐标分出来的组成立，手动合并 / 拆分的组重扫后
        # 回来的是原样分组，用户白做一遍。
        if not tops:
            return
        _names = []
        for _it in tops[:4]:
            _names.append(_it.text(0))
        _more = t("\n… 等共 %d 个分组") % len(tops) if len(tops) > 4 else ""
        if not ask(t("移除分组"),
                   t("要从本项目的帧组清单里移除这 %d 个分组吗？\n\n%s%s\n\n"
                   "硬盘上的原始帧不会被删；但手动合并 / 拆分出来的分组，"
                   "重新扫描也不会按现在这样回来，需要重新做一遍。")
                   % (len(tops), "\n".join(_names), _more), self):
            return
        for top in tops:
            idx = self.tree.indexOfTopLevelItem(top)
            if idx >= 0:
                self.tree.takeTopLevelItem(idx)
                removed += 1
        self._sync_tree_height()
        if self.proj is not None:
            # 保留被移除分组的 frames 数据，供「按分组删除」后再扫回来
            self.proj["sessions"] = pm.renumber_sessions(self._collect_sessions())
            # v3.1.60：移除分组也是手动划分 → 一键执行要照剩下的组出图，
            # 不能再按坐标重算（否则被移除的那几组又会被算进来）。
            self.proj["sessions_manual"] = True
            self._refresh_stat()
            self._refresh_inherit_hint()
            # v3.1.44：移除分组 = 分组变了 → 漂移图跟着重算（这条路径不重建树，
            # 所以得自己触发；指纹含组号，会自动后台重读）
            try:
                self._groupmap_start()
            except Exception:
                traceback.print_exc()
        if removed:
            try:
                InfoBar.success(
                    t("已移除 %d 个分组") % removed,
                    t("仅从项目清单移除，硬盘上的原始文件未改动；"
                    "需要恢复可重新点「扫描」。"),
                    duration=3000, position=InfoBarPosition.TOP, parent=self)
            except Exception:
                pass

    def _refresh_stat(self):
        w = self._w
        if self.proj is None or w.get("stat") is None:
            return
        st = pm.project_stats(self.proj)
        # v3.0.27：统计在页头（概览卡省一行）——单行省略 + 全文 tooltip
        self._set_elided(w["stat"],
                         t("亮帧 %d · 积分 %.2fh · %s · 创建 %s · 修改 %s")
                         % (st.get("light_frames", 0), st.get("light_hours", 0.0),
                            "/".join(st.get("filters", [])) or "—",
                            self.proj.get("created") or "—",
                            self.proj.get("modified") or "—"), 560)

    # ---------------- 素材在位核对（v3.1.42） ---------------- #
    def _verify_start(self, force=False):
        """进详情页 / 扫描完 → 后台核对「登记的帧还在不在盘上」。

        为什么必须核对：帧组表的帧数是**上次扫描时**写进项目的登记值，素材被
        移走 / 删掉不会自己变。用户 2026-10-17 看到「组1 2351 帧」而漂移图只有
        2191 点，就是这么来的。核对只列目录、不读帧头，十来个文件夹 <0.1s，
        所以每次进页面查一遍，不必做缓存。

        结果按**分组下标**对位 → 核对期间分组被换过就整份丢弃重查
        （见 `_verify_on_done`），免得「缺 160」挂错组。
        """
        sessions = (self.proj or {}).get("sessions") or []
        self._miss_by_gi = []
        if not sessions:
            self._apply_miss()
            return
        self._verify_key = (id(sessions), len(sessions))
        reader = _MissReader()
        reader.done.connect(self._verify_on_done)
        self._verify_reader = reader        # 持引用，别让 GC 收掉

        def _work():
            try:
                out = _count_missing(sessions)
            except Exception:
                traceback.print_exc()
                out = []
            try:
                reader.done.emit(out)
            except RuntimeError:
                pass                        # 页面已销毁：静默丢弃

        threading.Thread(target=_work, name="detail-verify",
                         daemon=True).start()

    def _verify_on_done(self, miss):
        """核对结果回到主线程 → 校验对位是否还有效 → 刷界面。"""
        sessions = (self.proj or {}).get("sessions") or []
        if getattr(self, "_verify_key", None) != (id(sessions), len(sessions)):
            self._verify_start(force=True)   # 期间扫描 / 重新分组过：重查
            return
        self._miss_by_gi = [int(x or 0) for x in (miss or [])]
        self._apply_miss()

    def _clear_scan_added(self, seq):
        """去掉这一组的「本轮新增」标记（v3.1.179）。

        用户 2026-12-02：标记要留到下一次扫描，但**已经堆出来图的组不该再挂着**
        「新增」—— 否则下次进来还以为它没处理。

        Args:
            seq: 组序号（`pipeline_runner.plan_groups` 给的 1 起始、与表行序一致）。
                 越界时静默返回（比如中途重新分组过，这一片的序号已经不存在了）。
        """
        proj = self.proj or {}
        book = proj.get("scan_added")
        if not isinstance(book, dict) or not book:
            return
        ss = proj.get("sessions") or []
        try:
            idx = int(seq) - 1
        except (TypeError, ValueError):
            return
        if not (0 <= idx < len(ss)):
            return
        key = pm.session_key(ss[idx])
        if key and key in book:
            book.pop(key, None)
            try:
                self._apply_miss()      # 只重画帧数列，不动树的展开状态
            except Exception:
                traceback.print_exc()

    def _apply_miss(self):
        """缺帧结果刷到界面：帧数列 + 「扫描」按钮 + 卡尾提示（v3.1.42）。"""
        miss = getattr(self, "_miss_by_gi", None) or []
        total = sum(int(x or 0) for x in miss)
        try:
            for i in range(self.tree.topLevelItemCount()):
                it = self.tree.topLevelItem(i)
                s = it.data(0, Qt.UserRole) or {}
                n = int(s.get("count") or len(s.get("frames") or []))
                m = self._miss_of(i)
                it.setText(4, self._count_text(i, n))
                if m:
                    it.setForeground(4, QBrush(QColor(_MISS_COLOR)))
                    it.setToolTip(4, t("登记的 %d 帧里有 %d 帧已不在原目录。\n"
                                     "盘上实际可用 %d 帧；分组仍是上次扫描的结果，\n"
                                     "点「重新扫描」可按当前素材重算。")
                                  % (n, m, n - m))
                else:
                    # 清掉前景色 → 回归树自身的文字色（别留个死橙色）
                    it.setData(4, Qt.ForegroundRole, None)
                    it.setToolTip(4, "")
        except Exception:
            traceback.print_exc()
        self._sync_scan_btn(total)
        self._refresh_inherit_hint()

    def _sync_scan_btn(self, total):
        """缺帧总数 → 「扫描」按钮的文字与提示（v3.1.42）。

        单拉一个出口：核对结果、扫描完成、重新分组三处都要对齐这个按钮，
        散着写必然有一处漏掉（实测就是「扫描后按钮停在重新扫描」）。
        """
        b = getattr(self, "scan_btn", None)
        if b is None:
            return
        try:
            if int(total or 0) > 0:
                b.setText(t("重新扫描"))
                # v3.1.218：96 是「四个字大约 13px」的估算，实测 qfw 按钮带图标要
                # 106px（左右内边距比估算大）—— 差这 10px 就把「扫」字裁掉了。
                # 改成按控件自己的 sizeHint 兜底，换字体/缩放也不裁。
                try:
                    _want = int(b.sizeHint().width())
                except Exception:
                    _want = 0
                b.setFixedWidth(max(_SCAN_W_ALERT, _want))
                b.setToolTip(t("有 %d 帧素材已不在原目录 —— 按当前素材重新扫描并分组")
                             % int(total))
            else:
                b.setText(t("扫描"))
                b.setFixedWidth(FORM_BTN_W_SCAN)
                b.setToolTip(t("递归读 FITS 头并按拍摄信息分组"))
        except Exception:
            traceback.print_exc()

    def _refresh_inherit_hint(self):
        """帧组卡尾部：**项目信息摘要**（v3.1.77；v3.1.78 拆两行）。

        用户 2026-10-22：「红圈圈出来的是不是帧组扫描的信息摘要？…我要重新调整一下
        这些信息摘要」—— 旧文案的「目录级继承，处理按此分组」在 v3.0.24 改成后台
        执行器之后已经不成立，目录信息在帧组表里本来就有，所以整段换成项目累计。

        第一行（`summary_head`）：素材累计 ｜ 堆栈累计 ｜ N 片天区 + 右侧「详细」按钮。
        第二行（`inherit_hint`）：**全部拍摄者**（用户：「『等 8 人』不行，要所有的
        拍摄者」），宽度不够自动换行；有帧丢失时这一行改报缺帧（比累计数更急），
        摘要退进 tooltip。

        数据一律来自 `pm.project_summary()`（摘要行与「详细」窗口同一份，不各算一套）。
        """
        head = self._w.get("summary_head")
        lbl = self._w.get("inherit_hint")
        if head is None or lbl is None:
            return
        data = self._summary_data()
        head.setText(summary_head(data) or t("尚未在「帧组」扫描到亮帧，素材与堆栈累计暂无数据。"))
        head.setToolTip(summary_tooltip(data))

        miss = getattr(self, "_miss_by_gi", None) or []
        total = sum(int(x or 0) for x in miss)
        if total:
            reg = sum(int((s or {}).get("count") or 0)
                      for s in ((self.proj or {}).get("sessions") or []))
            lbl.setText(t("⚠ %d 帧素材已不在原目录（登记 %d 帧，盘上可用 %d 帧）"
                        "—— 点「重新扫描」按当前素材更新") % (total, reg, reg - total))
            detail = [t("各组缺口：") + "、".join(
                t("组%d 缺 %d") % (i + 1, m) for i, m in enumerate(miss) if m)]
            line = summary_line(data)
            if line:
                detail.append(line)
            lbl.setToolTip("\n".join(detail))
            lbl.setVisible(True)
            return
        ppl = summary_people(data)
        lbl.setText(ppl)
        lbl.setToolTip(summary_tooltip(data) if ppl else "")
        # 没有可推的拍摄者时整行收起，不留半行空白（IC 1396 那种素材直接摊在
        # `lights/` 下的项目就是空的）
        lbl.setVisible(bool(ppl))

    def _summary_data(self, fresh=False):
        """算一次项目摘要并缓存（v3.1.77；v3.1.237 缓存键补上成品目录 / 堆栈记录）。

        缓存的意义：这个方法被 8 处调用（扫描 / 重新分组 / 合并 / 拆分 / 删组 / 保存后），
        每次都要遍历全部帧路径去推拍摄者 —— 5000 帧约 20ms，连点几下按钮就能感到拖。

        缓存键＝「组数 + 亮帧数 + 工程修改时间 + 外来成品帧数 + 成品目录与堆栈记录
        的修改时间」。⚠️ v3.1.237：旧键只看输出**根目录** mtime，而成品从 v3.1.151
        起写进 `32bit_out / 16bit_out / png_out` 子目录（新增文件不改父目录 mtime）
        → 跑完堆栈键恒定，摘要与「详细」窗口一直返回旧数据，最后跑完的那片永远
        不出现。现在任一成品新增 / 归档 / 重写都会换键。

        Args:
            fresh: True = 不看缓存，强制重算（「详细」窗口打开时用）。
        """
        try:
            proj = self.proj or {}
            _fs = proj.get("foreign_stats") or {}
            key = (len(proj.get("sessions") or []),
                   int((proj.get("stats") or {}).get("light_frames") or 0),
                   str(proj.get("modified") or ""),
                   int(_fs.get("frames") or 0) if isinstance(_fs, dict) else 0,
                   _summary_stamp(proj))
            if (not fresh and getattr(self, "_summary_key", None) == key
                    and getattr(self, "_summary_cache", None) is not None):
                return self._summary_cache
            data = pm.project_summary(proj)
            self._summary_key = key
            self._summary_cache = data
            return data
        except Exception:
            traceback.print_exc()
            return {}

    def _open_summary_detail(self):
        """打开「详细」窗口（v3.1.77）—— 每个天区的素材/堆栈时长 + 拍摄者帧数。

        v3.1.237：点开时**强制重算**（`fresh=True`）—— 弹窗是用户主动查看的那一刻，
        必须反映盘上现状，不能受摘要行缓存影响。
        """
        try:
            data = self._summary_data(fresh=True)
            if not data or not int((data.get("material") or {}).get("frames") or 0):
                self._info(t("暂无数据"), t("还没有扫描到亮帧素材。"), 2500)
                return
            dlg = ProjectSummaryDialog(data, self.window())
            dlg.exec()
        except Exception:
            traceback.print_exc()

    def _tree_menu(self, pos):
        """帧组树右键菜单（v3.0.59）。

        在某一行上右键 → 先把该行选中（只选它，避免和左键多选混在一起），
        再弹菜单。「打开文件夹」用资源管理器定位到**该分组自己的目录**
        （不是统一的根目录），选多行时取第一行那一组。
        """
        item = self.tree.itemAt(pos)
        if item is None:
            return
        # v3.1.74：多选后右键**不要**把选中改成一行 —— `setCurrentItem()` 会清掉
        # 其余选中项，那样「执行选中的 N 组」永远只能拿到 1 组。
        if item not in self.tree.selectedItems():
            self.tree.setCurrentItem(item)
        s = item.data(0, Qt.UserRole) or {}
        # v3.1.9：文件夹子行 → 菜单只留「打开文件夹」，定位到该文件夹本身
        #（「按坐标拆分」对单个文件夹没有意义，不给入口）。
        if isinstance(s, dict) and s.get("_child_dir"):
            folder = s["_child_dir"]
            menu = RoundMenu(parent=self)
            menu.addAction(Action(t("打开文件夹"),
                                  triggered=lambda: self._open_folder(folder)))
            try:
                menu.exec(self.tree.viewport().mapToGlobal(pos))
            except Exception:
                traceback.print_exc()
            return
        # v3.0.62：按天区重组后的组可能跨多个文件夹，`dir` 是「xx 等 N 个文件夹」
        # 这种概览串（不是真路径）；真实路径优先取 `open_dir`。
        folder = ""
        if isinstance(s, dict):
            folder = (s.get("open_dir") or s.get("dir") or "").strip()
        if not folder:
            # 目录列显示的是短写法，反查完整路径仍以数据里的 dir 为准
            return
        menu = RoundMenu(parent=self)
        # v3.1.74：执行这一组 / 执行选中的 N 组 —— **无条件执行**（不看有没有变化），
        # 用户点了就是想做。组号取自 `_group_seq`（`_refresh_group_flags` 里记的），
        # 与「只做有变化的」「表里标红」同一份来源。
        try:
            rows = self._selected_group_rows()
            seqs = [self._group_seq.get(gi) for gi in rows]
            seqs = [int(x) for x in seqs if x]
            if seqs:
                _txt = (t("执行选中的 %d 组（筛选→对齐→堆栈）") % len(seqs)
                        if len(seqs) > 1 else t("执行这一组（筛选→对齐→堆栈）"))
                # ⚠️ v3.1.84 修：原来写的是 `lambda _s=list(seqs): ...` —— Qt 的
                # `triggered(bool)` 会把**勾选状态当第一个位置参数**塞进来，`_s`
                # 变成 False → `list(False)` 抛 TypeError → 被外层 except 吞掉
                # （pythonw 下 stdout 看不见），于是「点了没反应、日志也没信息」。
                # 勾选位必须显式接成 `_checked`，真正的组号走 `_s` 默认值。
                menu.addAction(Action(
                    _txt,
                    triggered=lambda _checked=False, _s=list(seqs):
                    self._run_groups_only(_s)))
            else:
                menu.addAction(Action(
                    t("执行这一组（筛选→对齐→堆栈）"),
                    triggered=self._hint_need_scan))
            menu.addSeparator()
        except Exception:
            traceback.print_exc()
        # v3.1.86：手动筛选 —— 把这一组（或选中的几组合并）的素材送到
        # 「② 筛选识别」页，由用户自己在那一页看指标 / 看大图 / 人工判 OK·BAD。
        # 只负责**送素材并把页面切过去**，不自动开跑（用户 2026-10-23 定的 B 案）；
        # 跑完由筛选页把结论**合并**写回项目（只改这批帧，别的组不动）。
        try:
            _rows = self._selected_group_rows()
            _fr, _seen = [], set()
            _sess = (self.proj or {}).get("sessions") or []
            for _gi in _rows:
                if not (0 <= _gi < len(_sess)):
                    continue
                for _f in (_sess[_gi].get("frames") or []):
                    _p = _f.get("path") if isinstance(_f, dict) else _f
                    if _p and _p not in _seen:
                        _seen.add(_p)
                        _fr.append(_p)
            if _fr:
                _name = str((self.proj or {}).get("name") or "").strip()
                if len(_rows) > 1:
                    _where = t("选中的 %d 组") % len(_rows)
                else:
                    _seq = self._group_seq.get(_rows[0]) if _rows else None
                    _where = (t("第%d片") % _seq) if _seq else t("该组")
                _label = t("%s · %s · %d 帧") % (_name or t("当前项目"), _where, len(_fr))
                menu.addAction(Action(
                    t("手动筛选（%d 帧 → 筛选识别页）") % len(_fr),
                    triggered=lambda _c=False, _f=list(_fr), _l=_label,
                    _g=list(_rows): self._manual_screen(_f, _l, _g)))
        except Exception:
            traceback.print_exc()
        menu.addAction(Action(t("打开文件夹"),
                              triggered=lambda: self._open_folder(folder)))
        # v3.0.61：右键「按坐标拆分到文件夹」——只在真的会分成多组时给入口，
        # 免得单组的分组也看到一条点了没反应的菜单。
        # v3.1.2：判据改走三级统一口径（尺寸 → 滤镜 → 位移），文案按实际原因写。
        if isinstance(s, dict):
            try:
                rep = pm.detect_pointing_split(s.get("frames") or [],
                                               tol_pct=self._tol_pct())
            except Exception:
                rep = {}
            if rep.get("has_split"):
                _why = {"size": t("尺寸不同"), "filter": t("滤镜不同"),
                        "pointing": t("位移超门槛")}.get(
                            rep.get("split_reason") or "", "")
                menu.addAction(Action(
                    t("按坐标拆分到文件夹（%d 组%s）")
                    % (rep.get("n_clusters", 0),
                       "，" + _why if _why else ""),
                    triggered=lambda: self._split_on_disk(s)))
        # ★ v3.1.138：**项目级**动作 —— 把每个天区的素材移进它所在目录下的 g1…gN。
        #   与上面那条「按坐标拆分」不同：那条是对**单个组**再往细拆（pointing_N），
        #   这条是把**全部分组**各自落地成目录（用户 2026-10-27 定的方案）。
        try:
            _ss = [x for x in (self.proj.get("sessions") or []) if isinstance(x, dict)]
            _nfr = sum(len(x.get("frames") or []) for x in _ss)
            if _ss and _nfr:
                menu.addAction(Action(
                    t("全部天区整理到硬盘（%d 组 / %d 帧）") % (len(_ss), _nfr),
                    triggered=self._move_sessions_to_folders))
        except Exception:
            traceback.print_exc()
        try:
            menu.exec(self.tree.viewport().mapToGlobal(pos))
        except Exception:
            traceback.print_exc()

    def _move_sessions_to_folders(self):
        """把每个天区的素材移进它**所在目录**下的 `g1…gN` 子文件夹（v3.1.138）。

        用户方案（2026-10-27）：`1 葛\\lights\\xxx.fit` → `1 葛\\lights\\g1\\xxx.fit`。
        落在 `lights` 下面（不是素材根下面），所以：
          · 拍摄者＝相对素材根的第一级目录 → 仍是「葛」，不受影响；
          · 帧类型 light/dark 只看文件名与 FITS 头 → 也不受影响。

        移动后**同步把 `scan_manifest` 换成新路径**，于是项目内部自洽、**不用重新扫描**；
        用户以后主动点「扫描」也是同一批帧、同一套坐标，分出来还是这几组。
        """
        if self.proj is None:
            return
        ss = [x for x in (self.proj.get("sessions") or []) if isinstance(x, dict)]
        nfr = sum(len(x.get("frames") or []) for x in ss)
        if not ss or not nfr:
            try:
                InfoBar.info(t("还没有分组"), t("先扫描并按门槛分好天区，再来整理"),
                             duration=2600, position=InfoBarPosition.TOP, parent=self)
            except Exception:
                pass
            return
        # ★★ v3.1.140：先算「还有多少帧没整理」——
        #   ① 全都已经在各自 g<N> 里了 → 不用再弹框（否则示例会显示成 `g1\g1\xxx.fit`，
        #      看着像要再套一层，用户 2026-10-27 第二次运行时截的正是这个）；
        #   ② 示例的基准目录取「第一个还没整理的帧」所在目录，不能拿已经整理过的那帧算，
        #      否则同样会出现 `g1\g1` 的错觉。
        _todo = 0
        _base_dir = ""
        for _gi, _s in enumerate(ss, 1):
            _tag = "g%d" % _gi
            for _f in (_s.get("frames") or []):
                _p = str((_f or {}).get("path") or "")
                if not _p:
                    continue
                _d = os.path.dirname(_p)
                if os.path.basename(_d.rstrip("\\/")).lower() == _tag:
                    continue                      # 这帧已经在自己的 g<N> 里
                _todo += 1
                if not _base_dir:
                    _base_dir = _d
        if _todo == 0:
            # ★★ v3.1.142：就算一帧都不用搬，也要让数据层跑一遍 —— 它会顺手把每组的
            #   `dir` / `open_dir` 按帧的实际位置重算。整理过后这两个字段还是扫描时的
            #   旧值，表里「目录」那列就会显示旧目录（用户 2026-10-27 实测：硬盘已经是
            #   g1/g2/g3，表里却两个 g1、一个 g2）。
            _old_dirs = [str((x or {}).get("dir") or "") for x in ss]
            try:
                _m, _fixed, _r, _e = pm.move_sessions_into_folders(ss)
            except Exception:
                traceback.print_exc()
                _m, _fixed = 0, ss
            _new_dirs = [str((x or {}).get("dir") or "") for x in _fixed]
            if _new_dirs != _old_dirs:
                self.proj["sessions"] = _fixed
                self._fill_sessions(_fixed)
                self._refresh_stat()
                try:
                    InfoBar.success(
                        t("已校正帧组的目录记录"),
                        t("硬盘上早已整理好，这里只是把表里「目录」那列更新成 g1…g%d")
                        % len(_fixed),
                        duration=4000, position=InfoBarPosition.TOP, parent=self)
                except Exception:
                    pass
            else:
                try:
                    InfoBar.info(t("已经是整理好的状态"),
                                 t("这 %d 个天区的帧都在各自的 g1、g2… 子文件夹里了")
                                 % len(ss),
                                 duration=3000,
                                 position=InfoBarPosition.TOP, parent=self)
                except Exception:
                    pass
            return
        # 示例改成跟着项目走（v3.1.139）：取真实目录、算相对素材根；`ask()` 不认 Markdown，
        # 所以文案里不要写 `**`。
        _root = str(self.proj.get("raw_dir") or "").strip()
        _rel = ""
        if _base_dir:
            try:
                _rel = os.path.relpath(_base_dir, _root) if _root else _base_dir
                if _rel.startswith(".."):
                    _rel = _base_dir
            except Exception:
                _rel = _base_dir
        if _rel in (".", ""):
            _rel = ""          # 帧就摊在素材根下 → 别显示成 "./xxx.fit"

        def _demo(sub, fname):
            return (os.path.join(_rel, sub, fname) if _rel else
                    os.path.join(sub, fname) if sub else fname)

        _d0, _d1, _d2 = _demo("", "xxx.fit"), _demo("g1", "xxx.fit"), _demo("g2", "yyy.fit")
        if not ask(t("全部天区整理到硬盘"),
                   t("将把 %d 个天区的 %d 帧分别移进它们所在目录下的 g1、g2… 子文件夹，"
                   "例如：\n\n"
                   "　　%s\n"
                   "　→ %s\n"
                   "　→ %s　……\n\n"
                   "· 这是移动，不可撤销；文件不会被删，只是换位置\n"
                   "· 移动后项目会自动跟着更新，不用重新扫描\n"
                   "· 目标里已有同名文件时自动加 _2、_3 后缀，绝不覆盖\n"
                   "· 会写一份「按天区整理_时间戳.csv」到过程目录，可据此查回每一帧\n\n"
                   "确定开始吗？") % (len(ss), _todo, _d0, _d1, _d2), self):
            return
        moved, new, rows, err = pm.move_sessions_into_folders(ss)
        # ★ v3.1.141：收尾删掉**变空的** g<N> 目录（含之前套出来的那几层）。
        #   只删「名字是 g+数字」且「里面一个条目都没有」的目录；非空一律不动，
        #   所以不会碰到任何还有素材的目录。
        pruned = 0
        try:
            pruned = self._prune_empty_g_dirs()
        except Exception:
            traceback.print_exc()
        # ⚠️ 无论成功还是中断，都要把「已移动的那些新路径」写回项目，
        #    否则盘上文件已经挪走、项目里还记着旧路径（死记录）。
        self.proj["sessions"] = new
        try:
            self.proj["scan_manifest"] = pm.scan_manifest(new)
        except Exception:
            traceback.print_exc()
        csv_name = ""
        if rows:
            try:
                d = pm.process_dir_of(self.proj) or ""
                if d:
                    os.makedirs(d, exist_ok=True)
                    csv_name = t("按天区整理_%s.csv") % time.strftime("%Y%m%d_%H%M%S")
                    p = os.path.join(d, csv_name)
                    with open(p, "w", encoding="utf-8-sig", newline="") as fh:
                        w = csv.writer(fh)
                        w.writerow([t("天区"), t("原路径"), t("新路径")])
                        w.writerows(rows)
            except Exception:
                traceback.print_exc()
                csv_name = ""
        self._fill_sessions(new)
        self._refresh_stat()
        self._refresh_inherit_hint()
        try:
            self._groupmap_start()
        except Exception:
            traceback.print_exc()
        try:
            if err:
                InfoBar.error(t("整理中断"), t("%s（已移动 %d 帧%s）") % (
                    err, moved, t("，清单见过程目录") if csv_name else ""),
                    duration=6000, position=InfoBarPosition.TOP, parent=self)
            else:
                InfoBar.success(
                    t("已按天区整理到硬盘"),
                    t("移动 %d 帧到 g1…g%d%s%s") % (
                        moved, len(ss),
                        (t("；清掉 %d 个空目录") % pruned) if pruned else "",
                        (t("；清单：") + csv_name) if csv_name else ""),
                    duration=4200, position=InfoBarPosition.TOP, parent=self)
        except Exception:
            pass

    def _prune_empty_g_dirs(self):
        """删掉素材目录下**所有空的** `g<数字>` 目录（含嵌套），返回删掉几个。

        为什么需要：重新分组后组号会变，整理时可能把帧从 `g1\\g2` 搬回 `g1`，
        留下一串空壳。只删「名字匹配 g+数字」且「os.listdir 为空」的目录 ——
        非空目录一个都不动，所以不会碰到还有素材的地方。
        """
        root = str((self.proj or {}).get("raw_dir") or "").strip()
        if not root or not os.path.isdir(root):
            return 0
        n = 0
        for _ in range(8):                 # 最多回扫 8 轮，够清掉任意层嵌套
            found = 0
            for dp, dn, _fn in os.walk(root):
                for d in list(dn):
                    if not re.match(r"^g\d+$", d, re.I):
                        continue
                    p = os.path.join(dp, d)
                    try:
                        if not os.listdir(p):
                            os.rmdir(p)
                            found += 1
                            n += 1
                    except OSError:
                        pass
            if not found:
                break
        return n

    def _selected_group_rows(self):
        """当前选中的**顶层分组行**下标（子行折算成它的父行）→ 升序列表（v3.1.74）。"""
        rows = set()
        try:
            for it in self.tree.selectedItems():
                s = it.data(0, Qt.UserRole) or {}
                if isinstance(s, dict) and s.get("_child_dir"):
                    it = it.parent() or it
                idx = self.tree.indexOfTopLevelItem(it)
                if idx >= 0:
                    rows.add(idx)
        except Exception:
            traceback.print_exc()
        return sorted(rows)

    def _manual_screen(self, files, label, groups):
        """右键「手动筛选」的落点（v3.1.86）。

        Args:
            files : 该组（或多组合并后）的帧文件完整路径列表。
            label : 摘要文案，由右键菜单按「项目名 · 第N片 · M 帧」拼好。
            groups: 归属组号，仅用于筛选页写回后的提示。

        只做三件事：交给主窗口 → 主窗口把素材填进筛选页 → 切到那一页。
        **不自动开始识别**，用户自己确认档位后点「开始」。
        写回项目由筛选页在跑完后做（`pm.merge_screen_cache`，只动这批帧）。
        """
        try:
            # 与 v3.1.84 同一个坑：Qt 的 triggered 会把勾选位当第一个位置参数塞进来
            if isinstance(files, bool) or not isinstance(files, (list, tuple)):
                return
            paths = [str(p) for p in files if p]
            if not paths:
                return
            win = self.window()
            fn = getattr(win, "open_manual_screen", None)
            if not callable(fn):
                InfoBar.warning(
                    t("打不开筛选页"),
                    t("当前窗口没有「筛选识别」页（可能被裁掉了）。"),
                    duration=4000, position=InfoBarPosition.TOP, parent=self)
                return
            n = fn(paths, label, proj=self.proj, groups=list(groups or []))
            if not n:
                InfoBar.warning(
                    t("筛选页正在跑"),
                    t("识别任务还没结束，等这一批跑完再点「手动筛选」。"),
                    duration=4000, position=InfoBarPosition.TOP, parent=self)
        except Exception:
            traceback.print_exc()
            try:
                InfoBar.error(t("无法打开手动筛选"),
                              t("把素材送进筛选页时出错了，详情见日志文件"),
                              duration=4000, position=InfoBarPosition.TOP,
                              parent=self)
            except Exception:
                pass

    def _hint_need_scan(self):
        """这行还没参与分组（没扫过 / 只有一片天区）→ 单独执行给不出组号。"""
        try:
            InfoBar.info(t("还不能单独执行"),
                         t("这一组还没有参与分组。先点「扫描」让程序按坐标分好片，"
                         "之后就能在这里单独执行。\n"
                         "（如果刚升级过版本，先点一次「重新分组」，让分组按新规则算一遍）"),
                         duration=4500, position=InfoBarPosition.TOP, parent=self)
        except Exception:
            pass

    def _run_groups_only(self, seqs):
        """右键菜单「执行这一组」的落点（v3.1.74）—— 走和「一键执行」同一条队列。

        v3.1.84 加固：① 只接受真正的组号序列（万一又被信号参数顶掉，退回空表而不是
        抛 TypeError）；② 出错不再只 print —— 弹 InfoBar 说清楚，别再让用户看到
        「点了没反应」。
        """
        try:
            if isinstance(seqs, bool) or not isinstance(seqs, (list, tuple, set)):
                return
            only = [int(x) for x in seqs if x]
            if not only:
                return
            self._run_project(mode="only", only=only)
        except Exception:
            traceback.print_exc()
            try:
                InfoBar.error(t("无法单独执行"),
                              t("把这一组提交到后台队列时出错了，详情见日志文件"),
                              duration=4000, position=InfoBarPosition.TOP, parent=self)
            except Exception:
                pass

    def _open_folder(self, folder):
        """用系统文件管理器打开目录（v3.0.59）。目录不存在时给人话提示。"""
        folder = (folder or "").strip()
        if not folder:
            return
        if not os.path.isdir(folder):
            try:
                InfoBar.warning(t("目录不存在"),
                                t("这个分组的目录已经找不到了：\n%s") % folder,
                                duration=3000,
                                position=InfoBarPosition.TOP, parent=self)
            except Exception:
                pass
            return
        try:
            if sys.platform.startswith("win"):
                os.startfile(folder)          # noqa: S606 —— Windows 资源管理器
            elif sys.platform == "darwin":
                subprocess.Popen(["open", folder])
            else:
                subprocess.Popen(["xdg-open", folder])
        except Exception:
            traceback.print_exc()
            try:
                InfoBar.warning(t("打开失败"), t("无法打开目录：\n%s") % folder,
                                duration=3000,
                                position=InfoBarPosition.TOP, parent=self)
            except Exception:
                pass

    def _pop_filters(self, btn):
        """「添加」按钮：弹出常用滤镜菜单，点一项就追加到「已用滤镜」（v3.0.30）。

        v3.0.30 前是「下拉框 + 添加按钮」两个控件占一行；并入处理卡后一行要放
        Binning + 已用滤镜两组字段，空间不够，改成按钮直接弹菜单——少一个常驻
        控件，动作反而更短（点按钮 → 点滤镜名，两步）。
        """
        menu = RoundMenu(parent=self)
        for f in pm.FILTER_PRESETS:
            menu.addAction(Action(f, triggered=(
                lambda _checked=False, name=f: self._add_filter(name))))
        try:
            menu.exec(btn.mapToGlobal(btn.rect().bottomLeft()))
        except Exception:
            traceback.print_exc()

    def _add_filter(self, name=None):
        """把滤镜追加到「已用滤镜」输入框（去重，逗号分隔）。"""
        e = self._w.get("filters")
        name = (name or "").strip()
        if not name or e is None:
            return
        cur = [x.strip() for x in e.text().split(",") if x.strip()]
        if name not in cur:
            cur.append(name)
            e.setText(", ".join(cur))

    def _table_to_sessions(self):
        # v3.0.14：已由 _collect_sessions() 取代（读取分组树而非表格）。
        return self._collect_sessions()
