# -*- coding: utf-8 -*-
"""project_lib_qt.detail.tree —— 帧组树（分组行）的填充、右键菜单与交互。

一行 = 一个分组（v3.0.58 起不展开逐帧明细）。含列内容填充、目录相对化显示、
高度同步、选中移除、右键「打开文件夹 / 按坐标拆分到文件夹」、滤镜快捷追加。

（自 `project_lib_qt/detail.py` 拆分而来；对外接口由包 `__init__` 统一再导出。）
"""
import os
import subprocess
import sys
import traceback

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QTreeWidgetItem
from qfluentwidgets import Action, InfoBar, InfoBarPosition, RoundMenu

import project_model as pm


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
        self.tree.clear()
        for s in sessions:
            top = QTreeWidgetItem(self.tree)
            self._set_group_item(top, s)
            for day, folder, n in self._group_days(s):
                kid = QTreeWidgetItem(top)
                self._set_day_item(kid, day, folder, n)
            top.setExpanded(True)      # 默认展开，直接看到日期层
        self._sync_tree_height()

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
        if d and " 等 " not in d:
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
        shown = folder if " 等 " in str(folder) else self._dir_display(folder)
        item.setText(8, shown)
        item.setToolTip(7, str(day or ""))
        item.setToolTip(8, folder)     # 列里是短写法，完整路径进悬停提示
        item.setData(0, Qt.UserRole, {"_child_dir": folder,
                                      "date": str(day or ""),
                                      "count": int(n or 0)})

    def _sync_tree_height(self):
        """按当前**可见行数**调整帧组树高度（v3.0.58；v3.1.17 递归计数）。

        分组 + 子行（默认全展开）<=3 → 3 行；再多逐行长高，**封顶 6 行**
        （v3.1.27：用户 2026-10-15 定案，原为 12 行，为下栏腾高度），
        超出由树内滚动，整页不被撑高。子行层级以后若再加一层，这里不用改
        （写成递归而不是「顶层 + 一层」）。
        """
        try:
            stack = [self.tree.topLevelItem(i)
                     for i in range(self.tree.topLevelItemCount())]
            n = 0
            while stack:
                it = stack.pop()
                n += 1
                stack.extend(it.child(j) for j in range(it.childCount()))
            self.tree.setFixedHeight(self._tree_height_for(n))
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
            return "%d 种尺寸" % len(sizes)
        return ""

    def _set_group_item(self, item, s):
        item.setText(0, pm.FRAME_KINDS.get(s.get("kind"), s.get("kind") or "light"))
        # v3.1.0：第 1 列「画幅」= 三级分组的**第一级**。分组行直接取
        # `size_text`（split_sessions_by_pointing 填好）；老数据 / 未分组行
        # 没有这个字段 → 退回逐帧尺寸统计（同尺寸显示 `2160×3840`，
        # 多尺寸显示 `N 种尺寸`），保证任何行都不会空着。
        item.setText(1, self._size_text_of(s))
        item.setText(2, str(s.get("filter") or ""))
        item.setText(3, str(s.get("exposure") or 0))
        item.setText(4, str(s.get("count") or len(s.get("frames", []))))
        item.setText(5, str(s.get("gain") or 0))
        item.setText(6, str(s.get("temp") or 0))
        item.setText(7, str(s.get("date") or ""))
        # v3.0.59：目录列显示相对「原始素材目录」的短写法
        #（根目录本身 = `..\`，子文件夹 = `..\名字`），不再铺一长串绝对路径把
        #  后面的列全挤掉。完整路径仍存在 UserRole 里，右键「打开文件夹」用它。
        # v3.0.62：按天区重组的组跨多个文件夹时，`dir` 是「xx 等 N 个文件夹」
        #  概览串 —— 那种情况不做相对化（它不是真路径，rel_dir_display 也认不出）。
        dirv = s.get("dir") or ""
        if " 等 " in dirv:
            shown = dirv
        else:
            shown = self._dir_display(dirv)
        item.setText(8, shown)
        item.setText(9, str(s.get("note") or ""))
        item.setData(0, Qt.UserRole, dict(s))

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
        for top in tops:
            idx = self.tree.indexOfTopLevelItem(top)
            if idx >= 0:
                self.tree.takeTopLevelItem(idx)
                removed += 1
        self._sync_tree_height()
        if self.proj is not None:
            # 保留被移除分组的 frames 数据，供「按分组删除」后再扫回来
            self.proj["sessions"] = self._collect_sessions()
            self._refresh_stat()
            self._refresh_inherit_hint()
        if removed:
            try:
                InfoBar.success(
                    "已移除 %d 个分组" % removed,
                    "仅从项目清单移除，硬盘上的原始文件未改动；"
                    "需要恢复可重新点「扫描」。",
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
                         "亮帧 %d · 积分 %.2fh · %s · 创建 %s · 修改 %s"
                         % (st.get("light_frames", 0), st.get("light_hours", 0.0),
                            "/".join(st.get("filters", [])) or "—",
                            self.proj.get("created") or "—",
                            self.proj.get("modified") or "—"), 560)

    def _refresh_inherit_hint(self):
        """帧组卡「已接入亮帧组」摘要（目录级继承，v3.0.14；v3.0.27 由处理卡移来）。

        卡尾注只有一行高度：单行省略 + 全文进 tooltip，不撑高卡片。
        """
        lbl = self._w.get("inherit_hint")
        if lbl is None:
            return
        light_dirs = []
        for s in (self.proj or {}).get("sessions", []):
            if s.get("kind") == "light" and (s.get("dir") or "").strip():
                light_dirs.append(s["dir"].strip())
        dirs = sorted(set(light_dirs))
        if dirs:
            self._set_elided(lbl, "已接入 %d 个亮帧组目录（目录级继承，处理按此分组）：%s"
                                  % (len(dirs), "；".join(dirs)), 1100)
            lbl.setToolTip("已接入 %d 个亮帧组目录（目录级继承）：\n%s"
                           % (len(dirs), "\n".join(dirs)))
        else:
            lbl.setText("尚未在「帧组」扫描到亮帧目录，处理暂无可继承的帧。")
            lbl.setToolTip("")

    def _tree_menu(self, pos):
        """帧组树右键菜单（v3.0.59）。

        在某一行上右键 → 先把该行选中（只选它，避免和左键多选混在一起），
        再弹菜单。「打开文件夹」用资源管理器定位到**该分组自己的目录**
        （不是统一的根目录），选多行时取第一行那一组。
        """
        item = self.tree.itemAt(pos)
        if item is None:
            return
        self.tree.setCurrentItem(item)
        s = item.data(0, Qt.UserRole) or {}
        # v3.1.9：文件夹子行 → 菜单只留「打开文件夹」，定位到该文件夹本身
        #（「按坐标拆分」对单个文件夹没有意义，不给入口）。
        if isinstance(s, dict) and s.get("_child_dir"):
            folder = s["_child_dir"]
            menu = RoundMenu(parent=self)
            menu.addAction(Action("打开文件夹",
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
        menu.addAction(Action("打开文件夹",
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
                _why = {"size": "尺寸不同", "filter": "滤镜不同",
                        "pointing": "位移超门槛"}.get(
                            rep.get("split_reason") or "", "")
                menu.addAction(Action(
                    "按坐标拆分到文件夹（%d 组%s）"
                    % (rep.get("n_clusters", 0),
                       "，" + _why if _why else ""),
                    triggered=lambda: self._split_on_disk(s)))
        try:
            menu.exec(self.tree.viewport().mapToGlobal(pos))
        except Exception:
            traceback.print_exc()

    def _open_folder(self, folder):
        """用系统文件管理器打开目录（v3.0.59）。目录不存在时给人话提示。"""
        folder = (folder or "").strip()
        if not folder:
            return
        if not os.path.isdir(folder):
            try:
                InfoBar.warning("目录不存在",
                                "这个分组的目录已经找不到了：\n%s" % folder,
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
                InfoBar.warning("打开失败", "无法打开目录：\n%s" % folder,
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
