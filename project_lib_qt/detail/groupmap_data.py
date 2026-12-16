# -*- coding: utf-8 -*-
"""project_lib_qt.detail.groupmap_data —— 漂移图的数据读取、缓存与表格联动。

（v3.1.132 自 `groupmap.py` 拆出；对外仍从 `groupmap` 导入。）

两件事：

1. **后台读帧头**：`_MapReader`（结果回传口）+ `_AlignWorker`（天区校准线程）。
2. **`_GroupMapMixin`**：给 `ProjectDetailView` 用的 36 个方法 —— 取点、算指纹、
   读写 `group_map.json` 缓存、与帧组表双向联动、拼接模式的偏移存取。

绘制本身不在这里（见 `groupmap_view`），数据折算见 `groupmap_base`。
"""
from i18n import t  # i18n
import hashlib
import json
import os
import threading
import time
import traceback

from PySide6.QtCore import QObject, Signal

import project_model as pm
from qt_ui_kit import warn

from . import galign
from .groupmap_base import (_CACHE_NAME, _CACHE_V, _MOSAIC_UI_KEY, _PROD_UI_KEY,
                            _project_points, apply_align_points, groupmap_items,
                            groupmap_products)
from .groupmap_view import GroupMapView

class _MapReader(QObject):
    """后台读帧头的结果回传口（emit 在子线程，Qt 会自动排队到主线程）。"""

    done = Signal(object)       # [(ra, dec, night, fx, fy, 组号, 滤镜), ...]


class _AlignWorker(QObject):
    """后台做「按画面校准」（v3.1.97）：读图提星点 + 两两匹配，约 7~12 秒。

    用 `threading.Thread` 而不是 `QThread`：活儿纯 numpy，不碰 QWidget；
    结果通过信号回主线程（QImageReader 在非 GUI 线程读图是安全的，QPixmap 才不行）。
    """

    done = Signal(str, object, object)      # (项目 id, items, {gi: {...}})

    def __init__(self, items, pid, parent=None):
        super().__init__(parent)
        self._items = list(items)
        self._pid = str(pid)

    def start(self):
        threading.Thread(target=self._run, name="galign", daemon=True).start()

    def _run(self):
        try:
            res = galign.compute(self._items)
        except Exception:
            traceback.print_exc()
            res = {}
        try:
            self.done.emit(self._pid, self._items, res)
        except RuntimeError:
            pass                # 页面已销毁：静默丢弃


class _GroupMapMixin:
    """漂移图的数据准备：缓存读写 + 后台读帧头 + 与门槛框 / 画幅档联动。"""

    # ---------------- 帧清单 / 缓存 ---------------- #
    def _groupmap_rows(self):
        """项目里所有可用帧 → [(path, 夜标签, 组号, 滤镜, ra, dec, fov_x, fov_y)]。

        夜标签取所属拍摄批次的日期；组号＝`sessions` 的下标（分组结果就是它）；
        滤镜＝该组的 `filter` 字段（三级分组保证同组内一致，v3.1.41 用它定框色）。

        ★★ v3.1.104：后四位是**扫描时已经存进帧记录**的指向与视场。以前只传前四位，
          漂移图拿到路径后又逐帧开了一遍文件 —— 2372 帧要等十几秒，其实纯属白读
          （用户 2026-10-24：「每次进项目漂移框里都要全部读一遍原始帧吗？」）。
          帧记录缺 `fov_x` 的老项目退回该组的 `fov_x`，再缺就留 0（走读文件的兜底）。
        """
        rows = []
        # v3.1.234：成品不进漂移图（用户 2026-12-13「不留成品组」）。与帧组表
        # 用同一过滤，否则两边的组下标会错位一格（表里第 2 行 ≠ 图上第 2 片）。
        _all = (self.proj or {}).get("sessions") or []
        _sess = [s for s in _all
                 if not (isinstance(s, dict) and s.get("foreign_stack"))]
        for gi, s in enumerate(_sess):
            if not isinstance(s, dict):
                continue
            night = str(s.get("date") or "")
            filt = str(s.get("filter") or "")
            s_fx = s.get("fov_x") or 0.0
            s_fy = s.get("fov_y") or 0.0
            for f in (s.get("frames") or []):
                if not isinstance(f, dict):
                    continue
                p = f.get("path")
                if not p:
                    continue
                rows.append((p, night, gi, filt,
                             f.get("ra"), f.get("dec"),
                             f.get("fov_x") or s_fx or 0.0,
                             f.get("fov_y") or s_fy or 0.0))
        return rows

    @staticmethod
    def _groupmap_fp(rows):
        """帧清单指纹 —— 素材增删 / 换夜 / **重新分组** / **换滤镜** / **坐标或视场变了** 即失效。

        ★★ v3.1.108：后四位（ra / dec / fov_x / fov_y）也必须进指纹。
        以前只认「路径 + 夜 + 组号 + 滤镜」，于是「坐标被共模偏移修正过」
        （v3.1.107 的 `coord_fix`）与「坐标没变」会算出**同一个指纹** ——
        漂移图继续命中老缓存，用户重新扫描一遍，图上纹丝不动，完全看不出为什么
        （2026-10-25 用户实测报的就是这个）。
        """
        h = hashlib.md5()
        for r in rows:
            p, n, gi, ft = r[0], r[1], r[2], r[3]
            h.update(p.encode("utf-8", "ignore"))
            h.update(b"\0")
            h.update((n or "").encode("utf-8", "ignore"))
            h.update(b"\1")
            h.update(str(gi).encode("ascii", "ignore"))
            h.update(b"\2")
            h.update((ft or "").encode("utf-8", "ignore"))
            h.update(b"\3")
            # 坐标 / 视场：None 与脏值都要有稳定表示（否则同一份数据两次算出
            # 不同指纹，缓存永远命不中，白算一遍）
            for i, sep in ((4, b"\4"), (5, b"\5"), (6, b"\6"), (7, b"\7")):
                v = r[i] if len(r) > i else None
                try:
                    t = "" if v is None else repr(float(v))
                except (TypeError, ValueError):
                    t = ""
                h.update(t.encode("ascii", "ignore"))
                h.update(sep)
        return h.hexdigest()

    def _groupmap_cache_path(self):
        try:
            d = pm.process_dir_of(self.proj)
        except Exception:
            d = ""
        return os.path.join(d, _CACHE_NAME) if d else ""

    def _groupmap_read_cache(self, fp):
        p = self._groupmap_cache_path()
        if not p or not os.path.isfile(p):
            return None
        try:
            with open(p, encoding="utf-8") as fh:
                d = json.load(fh)
        except Exception:
            return None
        if not isinstance(d, dict) or d.get("v") != _CACHE_V or d.get("fp") != fp:
            return None
        pts = d.get("pts")
        nights = d.get("nights")
        filters = d.get("filters")
        if (not isinstance(pts, list) or not isinstance(nights, list)
                or not isinstance(filters, list)):
            return None
        try:
            # ⚠️ v3.1.105：这里**不能**先写 `pts = []` 再 `for _p in pts` ——
            #    那样遍历的是刚清空的列表，缓存明明有几千个点，读出来永远是 0 个，
            #    漂移图于是显示「还没有帧组 —— 先扫描素材」，重扫也没用（只要指纹
            #    对得上就一直命中这个空结果）。v3.1.103 就是这么写坏了的。
            pts = [(float(p[0]), float(p[1]), int(p[2]), int(p[3]), int(p[4]),
                    float(p[5]) if len(p) > 5 else 0.0,
                    float(p[6]) if len(p) > 6 else 0.0)
                   for p in pts]
        except (TypeError, ValueError, IndexError):
            return None
        if not pts:                      # 空缓存 = 坏缓存，当作没有，让上层重算
            return None
        return {"pts": pts, "nights": [str(x) for x in nights],
                "filters": [str(x) for x in filters],
                "fx": float(d.get("fx") or 0.0), "fy": float(d.get("fy") or 0.0)}

    def _groupmap_write_cache(self, fp, pts, nights, filters, fx, fy, keys=None):
        p = self._groupmap_cache_path()
        if not p:
            return
        try:
            os.makedirs(os.path.dirname(p), exist_ok=True)
            tmp = p + ".tmp"
            _pp = []
            for _p in pts:                 # v3.1.103：连每帧视场一起落盘
                _pp.append([round(float(_p[0]), 5), round(float(_p[1]), 5),
                            int(_p[2]), int(_p[3]), int(_p[4]),
                            round(float(_p[5]) if len(_p) > 5 else 0.0, 5),
                            round(float(_p[6]) if len(_p) > 6 else 0.0, 5)])
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump({"v": _CACHE_V, "fp": fp, "fx": fx, "fy": fy,
                           "nights": nights, "filters": filters,
                           "keys": list(keys or []), "pts": _pp},
                          fh)
            os.replace(tmp, p)          # 先 .tmp 再替换（与 pm.save_stack_result 同规矩）
        except Exception:
            pass                        # 缓存写不进不算错：下次重读而已

    @staticmethod
    def _gmap_key(path):
        """帧路径 → 12 位短键（只是「这帧是谁」的标记，不进指纹）。"""
        try:
            k = os.path.normcase(os.path.abspath(str(path))).encode("utf-8", "ignore")
        except Exception:
            return ""
        return hashlib.md5(k).hexdigest()[:12]

    def _groupmap_reuse(self, rows, fp=None):
        """分组变了但**帧没变** → 用旧坐标配新组号，不读盘（v3.1.44）。

        用户 2026-10-17：重新分组后漂移图的视框要「实时更新」。重读 8822 个帧头
        要 10 秒，而重新分组只改了「哪帧归哪组」—— 坐标一个都不用重算。缓存 v4
        里每个点都带路径短键，于是这里按路径把旧坐标接上新的组号 / 夜序号 /
        滤镜序号，实测 200ms 内出新图。

        只在**帧集合完全一致**时复用；扫描增删了帧就返回 None，老老实实重读。

        v3.1.108：加 `fp` 参数（帧清单指纹）。指纹不符 → 说明坐标/视场也变了
        （典型：项目设了共模偏移修正后重新扫描），此时旧坐标不能再复用。
        """
        p = self._groupmap_cache_path()
        if not p or not os.path.isfile(p):
            return None
        try:
            with open(p, encoding="utf-8") as fh:
                d = json.load(fh)
        except Exception:
            return None
        if not isinstance(d, dict) or d.get("v") != _CACHE_V:
            return None
        # v3.1.108：缓存必须还是**这一份坐标**存的。坐标被修正过（coord_fix）
        # 时指纹会变，这里直接退回重算 —— 否则复用出去的还是老坐标的点。
        if fp is not None and d.get("fp") != fp:
            return None
        keys, pts = d.get("keys"), d.get("pts")
        if (not isinstance(keys, list) or not isinstance(pts, list)
                or len(keys) != len(pts)):
            return None
        old_nights = [str(x) for x in (d.get("nights") or [])]
        old_filters = [str(x) for x in (d.get("filters") or [])]
        table = {}
        try:
            for k, pt in zip(keys, pts):
                table[str(k)] = (float(pt[0]), float(pt[1]), int(pt[2]), int(pt[4]),
                                 float(pt[5]) if len(pt) > 5 else 0.0,
                                 float(pt[6]) if len(pt) > 6 else 0.0)
        except (TypeError, ValueError, IndexError):
            return None
        nights = sorted({r[1] for r in rows})
        filters = sorted({r[3] for r in rows})
        ni = {n: i for i, n in enumerate(nights)}
        fi = {n: i for i, n in enumerate(filters)}
        out = []
        miss = 0
        for r in rows:
            path, gi = r[0], r[2]
            hit = table.get(self._gmap_key(path))
            if hit is None:              # 这帧上次就读不到头（或新加的）→ 跳过
                miss += 1
                continue
            x, y, oni, ofi, pfx, pfy = hit
            onight = old_nights[oni] if 0 <= oni < len(old_nights) else ""
            ofilt = old_filters[ofi] if 0 <= ofi < len(old_filters) else ""
            out.append((x, y, ni.get(onight, 0), int(gi), fi.get(ofilt, 0),
                        pfx, pfy))
        # 缺得太多（> 2% 且 > 5 帧）说明素材真的变了，别拿旧坐标凑
        if not out or miss > max(5, len(rows) * 0.02):
            return None
        return {"pts": out, "nights": nights, "filters": filters,
                "fx": float(d.get("fx") or 0.0), "fy": float(d.get("fy") or 0.0)}

    # ---------------- 装配 / 启动 ---------------- #
    def _groupmap_start(self):
        """进详情页时调用：有缓存直接画，没有就后台读帧头。"""
        view = getattr(self, "gmap", None)
        if view is None:
            return
        self._groupmap_wire_canvas()
        self._groupmap_wire_selection()      # v3.1.58：表 ↔ 图选中 + 合并/拆分按钮
        self._groupmap_wire_products()       # v3.1.93：成品图开关 + 点图跳大图
        rows = self._groupmap_rows()
        if not rows:
            view.set_empty(t("还没有帧组 —— 先扫描素材"))
            return
        fp = self._groupmap_fp(rows)
        cached = self._groupmap_read_cache(fp)
        if cached:
            self._groupmap_show(cached)
            return
        # v3.1.44：分组变了但帧没变 → 复用旧坐标（200ms 出新图，不读 8822 个帧头）
        reuse = self._groupmap_reuse(rows, fp)
        if reuse:
            self._groupmap_show(reuse)
            self._groupmap_write_cache(fp, reuse["pts"], reuse["nights"],
                                       reuse["filters"], reuse["fx"], reuse["fy"],
                                       keys=[self._gmap_key(r[0]) for r in rows])
            return
        # ★★ v3.1.104：帧记录里**坐标和视场都齐**就直接用，一次都不碰磁盘。
        #    以前这里必走 `_groupmap_read_async` 逐帧开文件 —— 2372 帧要等十几秒，
        #    而那些数在扫描素材时早就读进项目里了。
        if self._groupmap_all_ready(rows):
            self._groupmap_on_read(self._groupmap_build(rows), fp)
            return
        view.set_loading(t("正在读取帧头…（约 %d 帧）") % len(rows))
        self._groupmap_read_async(rows, fp)

    @staticmethod
    def _groupmap_all_ready(rows):
        """每一帧的 ra / dec / fov 都在帧记录里？（缺一个就走读文件的兜底）"""
        if not rows:
            return False
        for r in rows:
            try:
                if r[4] is None or r[5] is None:
                    return False
                if len(r) < 8 or float(r[6] or 0.0) <= 0 or float(r[7] or 0.0) <= 0:
                    return False
            except (TypeError, ValueError, IndexError):
                return False
        return True

    def _groupmap_build(self, rows):
        """行 → `_groupmap_on_read` 要的 `(raw, keys)`（纯内存，不开文件）。

        口径与 `_groupmap_read_async._work()` 完全一致，区别只是数据来源从「读帧头」
        换成「帧记录里已经存好的那份」。两者一旦不一致，图的点位就会跟读文件时对不上。
        """
        out, keys = [], []
        for r in rows:
            night, gi, ft = r[1], r[2], r[3]
            try:
                ra, dec = float(r[4]), float(r[5])
                fx, fy = float(r[6] or 0.0), float(r[7] or 0.0)
            except (TypeError, ValueError, IndexError):
                continue
            out.append((ra, dec, night, fx, fy, gi, ft))
            keys.append(self._gmap_key(r[0]))
        return (out, keys)

    # ---------------- 帧组表 ↔ 漂移图：双向选中 + 合并/拆分（v3.1.58） ---------------- #
    #
    # 用户 2026-10-18 定的口径（三条追问逐条确认）：
    #   ① 点组 → 图上对应框亮、**其余降到 50%**；表里多选 → 图上多个亮；
    #   ② 图上点框 → 表里同步选中；
    #   ③ 图上右上角两个小按钮：合并（多选 ≥2）、拆分（单选 1 个、选拆成几组）；
    #      拆分按**坐标聚簇**；画幅或滤镜不同时**合并按钮置灰**；
    #      改完立即同步表，但「重新扫描 / 重新分组」会按坐标重算（操作后提示一句）。
    #
    # ⚠️ 防打环：两个方向共用 `_gsync_busy`。表 → 图用 `set_selected()`（不发信号）；
    #    图 → 表用 `tree.blockSignals(True)`。缺任何一边都会反复互相触发（选中抖动）。
    def _groupmap_wire_selection(self):
        """把表的选中、图的选中、两个按钮接起来（幂等，可重复调）。"""
        if getattr(self, "_gsync_wired", False):
            return
        view = getattr(self, "gmap", None)
        tree = getattr(self, "tree", None)
        if view is None or tree is None:
            return
        try:
            tree.itemSelectionChanged.connect(self._gsync_from_tree)
            view.selectionChanged.connect(self._gsync_from_map)
            view.mergeRequested.connect(self._gsync_merge)
            view.splitRequested.connect(self._gsync_split)
            self._gsync_wired = True
        except Exception:
            traceback.print_exc()

    def _gsync_tree_gis(self):
        """帧组表当前选中的**顶层行**组号（选中子行时上溯到父行），升序。"""
        out, seen = [], set()
        tree = getattr(self, "tree", None)
        if tree is None:
            return out
        for it in tree.selectedItems():
            top = it
            while top.parent() is not None:
                top = top.parent()
            gi = tree.indexOfTopLevelItem(top)
            if gi >= 0 and gi not in seen:
                seen.add(gi)
                out.append(gi)
        return sorted(out)

    def _gsync_from_tree(self):
        """表里改了选中 → 灌给图（**不发信号**，避免打环）。"""
        if getattr(self, "_gsync_busy", False):
            return
        view = getattr(self, "gmap", None)
        if view is None:
            return
        gis = self._gsync_tree_gis()
        self._gsync_busy = True
        try:
            view.set_selected(gis)
            self._gsync_block_merge(gis)
        finally:
            self._gsync_busy = False
        # ★★ v3.1.116：把**键盘焦点**交给画布 —— 用户 2026-10-26：
        #    「鼠标在帧组表选择好天区之后，键盘的方向键直接移动贴图」。
        #    以前焦点还在表格里，方向键是在切换表格行，必须回图上点一下才能微调。
        #    放在这里而不是 `set_selected()` 里，是因为「点的是已经选中的那一行」时
        #    选中集没变化、`set_selected()` 会提前 return，那种情况下照样要能拿焦点。
        #    条件限定「拼接开 + 铺着图 + 只选一片 + 可见」，免得线框视图或页面初始化
        #    把焦点从别的输入框抢走。
        if (getattr(view, "_mosaic_on", False) and getattr(view, "_prod_on", False)
                and len(gis) == 1 and view.isVisible()):
            view.setFocus()

    def _gsync_from_map(self, gis):
        """图上改了选中 → 选中表里对应的顶层行（挡掉信号，避免打环）。"""
        if getattr(self, "_gsync_busy", False):
            return
        tree = getattr(self, "tree", None)
        if tree is None:
            return
        want = set()
        for g in (gis or []):
            try:
                want.add(int(g))
            except (TypeError, ValueError):
                pass
        self._gsync_busy = True
        try:
            tree.blockSignals(True)
            try:
                tree.clearSelection()
                for i in range(tree.topLevelItemCount()):
                    if i in want:
                        tree.topLevelItem(i).setSelected(True)
                if want:
                    tree.scrollToItem(tree.topLevelItem(min(want)))
            finally:
                tree.blockSignals(False)
            self._gsync_block_merge(sorted(want))
        finally:
            self._gsync_busy = False

    def _gsync_gkey(self, gi):
        """分组的画幅 / 滤镜键（`(宽, 高, 滤镜)`）—— 合并校验用，带缓存。

        老项目里 session 没存 `size_text` / `size_key`，只能读每组第一帧的头；
        缓存键含帧数与首帧路径，分组一变（合并 / 拆分 / 重扫）自动失效。
        """
        sess = (self.proj or {}).get("sessions") or []
        if not (0 <= gi < len(sess)) or not isinstance(sess[gi], dict):
            return (0, 0, "")
        fr = sess[gi].get("frames") or []
        ck = (gi, len(fr), (fr[0] or {}).get("path") if fr else "")
        cache = getattr(self, "_gsync_gkey_cache", None)
        if cache is None:
            cache = self._gsync_gkey_cache = {}
        if ck in cache:
            return cache[ck]
        try:
            key = pm.group_key_of_frame(fr[0]) if fr else (0, 0, "")
        except Exception:
            key = (0, 0, "")
        cache[ck] = key
        return key

    def _gsync_block_merge(self, gis):
        """选中 ≥2 组时先校验画幅 / 滤镜，不合格就把「合并」置灰并写清原因。"""
        view = getattr(self, "gmap", None)
        if view is None:
            return
        if len(gis) < 2:
            view.set_merge_blocked("")
            return
        keys = [self._gsync_gkey(int(g)) for g in gis]
        sizes = sorted({"%d×%d" % (k[0], k[1]) for k in keys if k[0] and k[1]})
        filts = sorted({str(k[2] or "").strip() for k in keys})
        if len(sizes) > 1:
            view.set_merge_blocked(t("画幅不同（%s）—— 合到一起叠，画布会取并集、"
                                   "成品边缘会有黑边") % " / ".join(sizes))
        elif len(filts) > 1:
            view.set_merge_blocked(t("滤镜不同（%s）—— 合到一起会把两种滤镜的帧"
                                   "混着叠") % " / ".join(f or t("未标注") for f in filts))
        else:
            view.set_merge_blocked("")

    def _gsync_merge(self):
        """图上点了「合并」→ 把选中的几组并成一组。"""
        view = getattr(self, "gmap", None)
        if view is None or not self.proj:
            return
        gis = view.selected_groups()
        if len(gis) < 2:
            return
        new, err = pm.merge_sessions(self.proj.get("sessions") or [], gis)
        if err:
            warn(t("不能合并"), err, self)
            return
        self._gsync_apply(new, t("已合并 %d 组") % len(gis))

    def _gsync_split(self, n):
        """图上点了「拆分」并选了组数 → 把选中的那一组按坐标拆成 n 组。"""
        view = getattr(self, "gmap", None)
        if view is None or not self.proj:
            return
        gis = view.selected_groups()
        if len(gis) != 1:
            return
        gi = gis[0]
        sess = self.proj.get("sessions") or []
        if not (0 <= gi < len(sess)):
            return
        pct = self.proj.get("pointing_tol_pct") or self.proj.get("group_tol_pct")
        out, err = pm.split_session_into(sess[gi], n, tol_pct=pct)
        if err:
            warn(t("拆不开"), err, self)
            return
        new = list(sess[:gi]) + list(out) + list(sess[gi + 1:])
        self._gsync_apply(new, t("已拆成 %d 组") % len(out))

    def _gsync_apply(self, new_sessions, title):
        """合并 / 拆分统一收尾：写回项目、打手动标记、落盘、重建表、重算图、提示一句。"""
        if self.proj is None:
            return
        self.proj["sessions"] = new_sessions
        # ★ v3.1.60：打上「手动划分过」的标记 —— 一键执行据此**不再按坐标重算**
        # 分组（见 `pipeline_runner.stackable_groups`），直接照这一份出图。
        # 没有它，用户在图上刚合并 / 拆完，一键执行又按旧坐标聚一遍，等于白改。
        self.proj["sessions_manual"] = True
        self.proj["modified"] = time.strftime("%Y-%m-%d %H:%M")
        # 组号整体变了 → 旧选中指向的是别的组，必须先清掉再重建（否则会亮错）
        self._gsync_busy = True
        try:
            tree = getattr(self, "tree", None)
            if tree is not None:
                tree.clearSelection()
            view = getattr(self, "gmap", None)
            if view is not None:
                view.set_selected([])
                view.set_merge_blocked("")
        finally:
            self._gsync_busy = False
        self._gsync_gkey_cache = {}
        self._fill_sessions(new_sessions)     # 内部 refresh_stat + 漂移图重算（坐标复用，秒出）
        self._refresh_stat()
        self._refresh_inherit_hint()
        # 立刻写进项目库 —— 不然关掉程序这次划分就没了（只有点「保存」才落盘）。
        # 静默保存：本操作已有提示，不再叠一个「已保存」/「保存失败」的弹框。
        saved = True
        fn = getattr(self, "save_quiet", None)
        if callable(fn):
            saved = bool(fn())
        n_frames = sum(len(s.get("frames") or []) for s in new_sessions
                       if isinstance(s, dict))
        self._success(title,
                      t("现在共 %d 组、%d 帧；一键执行会照这个划分出图。"
                      "点「扫描」或「重新分组」才会按坐标重算并覆盖它。%s")
                      % (len(new_sessions), n_frames,
                         "" if saved else t("（⚠️ 写库失败，本次只存在于内存）")), 6000)

    def _groupmap_wire_canvas(self):
        """把「画幅」下拉接到图上 —— 切一档，分组框大小立刻跟着变（幂等）。"""
        if getattr(self, "_groupmap_canvas_wired", False):
            return
        cb = (getattr(self, "_w", {}) or {}).get("canvas")
        if cb is None:
            return
        try:
            cb.currentTextChanged.connect(lambda _t: self._groupmap_sync_canvas())
            self._groupmap_canvas_wired = True
        except Exception:
            pass

    def _groupmap_read_async(self, rows, fp):
        reader = _MapReader()
        # 信号跨线程 → 默认队列连接，槽在主线程执行
        reader.done.connect(lambda res, f=fp: self._groupmap_on_read(res, f))
        self._groupmap_reader = reader        # 持引用，别让 GC 收掉

        def _work():
            out, keys, paths = [], [], []
            for r in rows:
                path, night, gi, ft = r[0], r[1], r[2], r[3]
                # v3.1.104：帧记录里已有坐标就用它，只有缺的才开文件 —— 这样即使
                # 个别老帧缺字段，也不会把整个项目都重读一遍。
                ra = r[4] if len(r) > 4 else None
                dec = r[5] if len(r) > 5 else None
                fx = r[6] if len(r) > 6 else 0.0
                fy = r[7] if len(r) > 7 else 0.0
                if ra is None or dec is None or not fx or not fy:
                    try:
                        ra, dec, fx, fy = pm.frame_pointing(path)
                    except Exception:
                        continue
                    if ra is None or dec is None:
                        continue
                    # v3.1.61：读到的坐标顺手登记进 pm 的坐标记忆 —— 之后点「重新分组」
                    # 直接复用，不必再逐帧开文件（用户实测：7898 帧重读帧头 78 秒）。
                    try:
                        pm.cache_pointing(path, ra, dec, fx, fy)
                    except Exception:
                        pass
                out.append((float(ra), float(dec), night,
                            float(fx or 0.0), float(fy or 0.0), gi, ft))
                keys.append(self._gmap_key(path))     # v3.1.44：坐标↔帧的对应表
                paths.append(path)
            # v3.1.208：有「上次对齐结果」就按真实位移摆点 —— Seestar 的帧头写的是
            # 计划指向，同一批几十帧几乎重合（SH2-273 实测帧头 40px / 实际 737px），
            # 不换的话漂移图上永远看不出哪几帧跑偏。分组不受影响（仍按帧头）。
            try:
                out = apply_align_points(out, paths, pm.process_dir_of(self.proj))
            except Exception:
                traceback.print_exc()
            try:
                reader.done.emit((out, keys))
            except RuntimeError:
                pass                          # 页面已销毁：静默丢弃

        threading.Thread(target=_work, name="groupmap-read",
                         daemon=True).start()

    def _groupmap_on_read(self, res, fp):
        """子线程读完 → 投影 → 画 + 落缓存（都在主线程做，量很小）。"""
        # v3.1.44：信号载荷从「点列表」变成「(点列表, 路径短键)」，兼容旧形状
        if isinstance(res, tuple) and len(res) == 2:
            raw, keys = res
        else:
            raw, keys = res, None
        view = getattr(self, "gmap", None)
        if view is None or not raw:
            if view is not None and not raw:
                view.set_empty(t("读不到帧头里的指向坐标（RA/DEC）"))
            return
        data = _project_points(raw)
        if data is None:
            view.set_empty(t("帧头里没有可用的视场信息"))
            return
        pts, nights, filters, fx, fy = data
        self._groupmap_last = {"pts": pts, "nights": nights,
                               "filters": filters, "fx": fx, "fy": fy}
        self._groupmap_write_cache(fp, pts, nights, filters, fx, fy, keys=keys)
        self._groupmap_show(self._groupmap_last)

    # ---------------- 成品图铺底（v3.1.93） ---------------- #
    def refresh_groupmap_products(self, quiet=True):
        """重新扫描输出目录的成品 → 漂移图贴图立刻更新（v3.1.136）。

        ★ 用户 2026-10-26：堆栈跑完新出的成品不能及时出现在贴图预览里 —— 因为贴图
        清单是「进页面那一刻」算好的，之后不重扫。本方法只做**成品重扫**：
        不重读帧坐标、不重新分组，所以是秒级；也不碰手动拼接的偏移
        （`_groupmap_products()` 本身就会把 `mosaic_manual.json` 叠回去）。

        Args:
            quiet: True = 静默（自动刷新用，不弹提示）；False = 用户手点按钮，给一句反馈。

        Returns:
            这次扫到的成品片数。
        """
        view = getattr(self, "gmap", None)
        if view is None or getattr(self, "proj", None) is None:
            return 0
        # ① 先清「成品读头」缓存：重跑堆栈会覆盖同名文件，单靠 mtime 有时压不住
        try:
            pm.clear_product_cache()
        except Exception:
            traceback.print_exc()
        # ② 重算（与进页面同一份逻辑，含手动偏移的继承）
        try:
            prods = self._groupmap_products()
        except Exception:
            traceback.print_exc()
            return 0
        n = len(prods or {})
        # ③ 强制灌入 + 作废已解码的位图（`set_products` 默认「数据一样就早退」，
        #    同名同尺寸的新图会被它跳过去，必须 force）
        try:
            view.set_products(prods or {}, force=True)
            view.refresh_pixmaps()
        except Exception:
            traceback.print_exc()
        if not quiet:
            try:
                if n:
                    self._info(t("已刷新成品"), t("输出目录里现共 %d 片成品，贴图已更新") % n, 2600)
                else:
                    self._info(t("还没找到成品"), t("输出目录里还没有可用的成品文件"), 3000)
            except Exception:
                traceback.print_exc()
        return n

    def _groupmap_products(self):
        """组号 → 成品位图记录（逻辑在模块级 `groupmap_products()`，便于单独验）。

        v3.1.109：在这里把**手动拼接偏移**叠上去（`process_files/mosaic_manual.json`）。
        键＝成品位图基名；键不见了但**参考帧名**对得上（重跑堆栈后文件名变了），
        旧偏移继承到新键上，并把盘上的旧键删掉 —— 用户拼好的位置不白丢。
        """
        prods = groupmap_products(self.proj)
        if not prods:
            return prods
        try:
            data = pm.load_mosaic_manual(self.proj)
        except Exception:
            data = {}
        if not isinstance(data, dict):
            data = {}
        by_ref = {}
        for k, v in data.items():
            r = str((v or {}).get("ref") or "")
            if r and r not in by_ref:
                by_ref[r] = str(k)
        keys, refs, changed = {}, {}, False
        for gi, rec in prods.items():
            key = str(rec.get("base") or "")
            ref = str(rec.get("ref") or "")
            if not key:
                continue
            keys[gi] = key
            if ref:
                refs[gi] = ref
            it = data.get(key)
            if it is None and ref:
                # 重跑堆栈 / 重新分组后文件名变了：按参考帧继承，顺手把旧键挪成新键
                src_k = by_ref.get(ref)
                if src_k and src_k != key:
                    src = data.get(src_k) or {}
                    try:
                        it = {"dx": float(src.get("dx") or 0.0),
                              "dy": float(src.get("dy") or 0.0), "ref": ref}
                    except (TypeError, ValueError):
                        it = None
                    if it is not None:
                        data.pop(src_k, None)
                        data[key] = it
                        changed = True
            if it:
                try:
                    rec["mdx"] = float(it.get("dx") or 0.0)
                    rec["mdy"] = float(it.get("dy") or 0.0)
                except (TypeError, ValueError):
                    pass
        self._mosaic_manual = data
        self._mosaic_keys = keys
        self._mosaic_refs = refs
        if changed:
            try:
                pm.save_mosaic_manual(self.proj, data)
            except Exception:
                pass
        return prods

    def _mosaic_touch(self, gi, dx, dy):
        """某片偏移变了（拖动 / 方向键）→ 立刻写小文件（崩了不丢，不等项目保存）。"""
        try:
            gi = int(gi)
        except (TypeError, ValueError):
            return
        key = (getattr(self, "_mosaic_keys", None) or {}).get(gi)
        if not key:
            return
        data = getattr(self, "_mosaic_manual", None)
        if not isinstance(data, dict):
            data = {}
        try:
            item = {"dx": round(float(dx), 6), "dy": round(float(dy), 6),
                    "ref": str((getattr(self, "_mosaic_refs", None) or {}).get(gi) or "")}
        except (TypeError, ValueError):
            return
        data[key] = item
        self._mosaic_manual = data
        try:
            pm.save_mosaic_manual(self.proj, data)
        except Exception:
            pass

    def _mosaic_reset_keys(self, gis):
        """右键重置：删掉这几片在盘上的偏移记录（视图内部已清零、已重画）。"""
        keys = getattr(self, "_mosaic_keys", None) or {}
        data = getattr(self, "_mosaic_manual", None)
        if not isinstance(data, dict):
            data = {}
        hit = False
        for g in (gis or []):
            try:
                k = keys.get(int(g))
            except (TypeError, ValueError):
                k = None
            if k and k in data:
                data.pop(k, None)
                hit = True
        self._mosaic_manual = data
        if hit:
            try:
                pm.save_mosaic_manual(self.proj, data)
            except Exception:
                pass

    def _prod_byid_key(self):
        """过程目录写不进去时（素材盘不在了）的兜底键：设置里按项目 id 分开记。"""
        pid = str((self.proj or {}).get("id") or "") if isinstance(self.proj, dict) else ""
        return (_PROD_UI_KEY + ".byid." + pid) if pid else ""

    def _groupmap_prod_state(self):
        """读**当前项目**的贴图开关（v3.1.166：不再所有项目共用一个值）。

        顺序：项目自己的小文件 → 过程目录写不进去时按 id 记的那份 → 出厂默认开。
        ★ 老的那个全局 `ui.groupmap_products` **不再读**：它本来就是「所有项目
        串在一起」留下的产物（此刻是 False），拿它当每个项目的初值等于把毛病
        原样固化；改成按项目记之后，没点过开关的项目一律回到出厂默认「贴图」。
        """
        try:
            ui = pm.load_groupmap_ui(self.proj)
            if "products" in ui:
                return bool(ui["products"])
        except Exception:
            pass
        byid = self._prod_byid_key()
        if byid:
            v = pm.get_ui_state(byid, None)
            if v is not None:
                return bool(v)
        return True

    def _groupmap_restore_prod(self):
        """换项目时把按钮恢复到**这个项目**上次的样子，且不回写。

        `set_products_on()` 里对按钮 `blockSignals`，所以恢复不会触发
        `toggled` → 不会把上一个项目的状态误写进新项目。
        """
        view = getattr(self, "gmap", None)
        if view is None:
            return
        try:
            view.set_products_on(self._groupmap_prod_state())
        except Exception:
            pass

    def _groupmap_save_mosaic(self, on):
        """拼接开关仍存全局设置（所有项目共用，本次不改它）。"""
        try:
            pm.set_ui_state(_MOSAIC_UI_KEY, bool(on))
        except Exception:
            pass

    def _groupmap_wire_products(self):
        """成品图开关：初始状态读**当前项目**、切换只写回**当前项目**；点图跳成品预览。

        v3.1.166 起不再是所有项目共用一个值；v3.1.109 起同时接「拼接模式」：
        开关初始态 / 状态写回 / 偏移写盘 / 重置删记录。
        """
        view = getattr(self, "gmap", None)
        if view is None or getattr(self, "_prod_wired", False):
            return
        self._prod_wired = True
        try:
            view.set_products_on(self._groupmap_prod_state())
        except Exception:
            pass
        view.btn_prod.toggled.connect(self._groupmap_save_prod)
        view.productClicked.connect(self._groupmap_open_product)
        # —— v3.1.109 拼接模式 ——
        try:
            view.set_mosaic_on(bool(pm.get_ui_state(_MOSAIC_UI_KEY, False)))
        except Exception:
            pass
        view.btn_mosaic.toggled.connect(self._groupmap_save_mosaic)
        view.mosaicAdjusted.connect(self._mosaic_touch)
        view.mosaicReset.connect(self._mosaic_reset_keys)
        # ★ v3.1.136：右下角「刷新成品」→ 重扫输出目录再灌回来（静默=False，手点的给反馈）
        try:
            view.productsRefreshRequested.connect(
                lambda: self.refresh_groupmap_products(quiet=False))
        except Exception:
            traceback.print_exc()
        # ★★ v3.1.102：**停用**画面校准（`galign`）。
        #    实测它会把高度重叠的马赛克片「串」到隔壁面板上，给出 1.4°~1.7° 的假位移，
        #    反而把本来对得上的图拼乱（NGC 6960 校准后同一段面纱弧线出现在两个位置，
        #    头坐标版只有一条）。根因：这类片的星场本身高度相似，「重合星点多」证明不了
        #    匹配对——头坐标本来就是准的（强边实测只差 0.003°~0.26°）。
        #    `galign.py` 保留作研究代码，但界面不再调用、`groupmap_products()` 默认不应用。
        # 原调用：self._galign_wire()

    # ---------------- 按画面校准（v3.1.97） ---------------- #
    def _galign_wire(self):
        """第一次进漂移图：缓存没有 / 过期就后台算一遍，算完自动重铺。

        为什么放后台：19 片要读图提星点、两两匹配，约 7~12 秒，同步做会把界面卡住。
        算的期间照常显示（按头坐标），算完再整体换成校准后的位置。
        """
        if getattr(self, "_galign_busy", False):
            return
        proj = self.proj
        if not isinstance(proj, dict) or not proj.get("id"):
            return
        try:
            items = groupmap_items(proj)
        except Exception:
            return
        if len(items) < 2:
            return                    # 只有一片，没什么可对
        pid = str(proj.get("id"))
        try:
            if galign.cache_load(pid, items):
                return                # 已经算过且没过期
        except Exception:
            pass
        fp = galign.fingerprint(items)
        tried = getattr(self, "_galign_tried", None)
        if tried is None:
            tried = set()
            self._galign_tried = tried
        if fp in tried:
            return                    # 这一轮已经试过（失败的不反复重算）
        tried.add(fp)
        self._galign_busy = True
        worker = _AlignWorker(items, pid)
        worker.done.connect(self._galign_done)
        self._galign_worker = worker          # 持引用，别让 GC 收掉
        worker.start()

    def _galign_done(self, pid, items, res):
        """后台算完（主线程执行）：写缓存 + 重铺成品图。"""
        self._galign_busy = False
        try:
            if res:
                galign.cache_save(pid, items, res)
        except Exception:
            traceback.print_exc()
        cur = (self.proj or {}).get("id") if isinstance(self.proj, dict) else None
        if str(cur or "") != str(pid):
            return                    # 算的过程中换了项目，结果作废
        view = getattr(self, "gmap", None)
        if view is None or not res:
            return
        try:
            view.set_products(groupmap_products(self.proj))
        except Exception:
            traceback.print_exc()
        view.update()

    def _groupmap_save_prod(self, on):
        """点「贴图 / 线框」→ 只记到**当前项目**名下（v3.1.166）。

        项目详情没有自动保存，所以点一下就原子写项目自己的过程目录小文件；
        过程目录写不进去（素材盘被拔了之类）才退到设置里按 id 记的那份，
        绝不回填老的那个全局开关 —— 否则又会串到别的项目。
        """
        on = bool(on)
        try:
            ui = pm.load_groupmap_ui(self.proj)
            ui["products"] = on
            if pm.save_groupmap_ui(self.proj, ui):
                return
        except Exception:
            pass
        key = self._prod_byid_key()
        if key:
            try:
                pm.set_ui_state(key, on)
            except Exception:
                pass

    def _groupmap_open_product(self, gi):
        """点某一片的成品图 → 切到「成品图预览」页并显示那一张。"""
        view = getattr(self, "gmap", None)
        rec = (getattr(view, "_prod", {}) or {}).get(int(gi)) if view else None
        path = GroupMapView._prod_path(rec) if view else ""
        if not path:
            return
        try:
            items = self._scan_products()      # 刚堆完的可能还没进列表
            if items:
                self._pv_items = items
        except Exception:
            pass
        items = list(getattr(self, "_pv_items", []) or [])
        idx = -1
        key = os.path.normcase(os.path.abspath(path))
        for i, it in enumerate(items):
            try:
                if os.path.normcase(os.path.abspath(it[0])) == key:
                    idx = i
                    break
            except (TypeError, IndexError, ValueError):
                continue
        # 先切到「成品图预览」页，再 show —— 顺序反了的话 show_preview 会作用在
        # 隐藏页上，切过来还得再刷一次（用户看到的是「点了没反应」）。
        # v3.1.96：必须走 `_pv_switch("product")`，不能只 `setCurrentWidget` ——
        # 那样只换了页，卡片头（`_pv_head`）还停在「漂移图预览」，用户看到的
        # 是「图已经是成品了，头顶上还亮着漂移图」（2026-10-24 报）。
        pg = getattr(self, "_pv_page", None)
        st = getattr(self, "_pv_stack", None)
        switched = False
        if st is not None:
            try:
                self._pv_switch("product")     # 换页 + 重建卡片头，一次做完
                switched = True
            except Exception:
                traceback.print_exc()
        if not switched and pg is not None and st is not None:
            try:
                st.setCurrentWidget(pg)        # 兜底：老路径，头可能不同步
            except Exception:
                pass
        if idx >= 0:
            try:
                self.show_preview(idx, reset_view=True)
            except Exception:
                pass

    def _groupmap_show(self, data):
        """把投影结果画到图上；门槛框用框里当前的值、分组框用画幅档当前的值。

        ⚠️ 必须在这里留一份 `self._groupmap_last` —— 门槛 / 画幅联动都要用它。
        **缓存命中的路径也会走到这**（不经过 `_groupmap_on_read`），漏了这一步就会
        出现「读盘进页面时改门槛、框不动」。
        """
        view = getattr(self, "gmap", None)
        if view is None or not data:
            return
        self._groupmap_last = data
        # 成品图要在 `set_points()` 之前灌 —— 那边末尾会 update()，先设好就能
        # 让第一帧绘制直接带上成品图，不用等下一次重画。
        try:
            view.set_products(self._groupmap_products())
        except Exception:
            traceback.print_exc()
        fx, fy = float(data.get("fx") or 0.0), float(data.get("fy") or 0.0)
        pct = self._groupmap_tol_pct()
        view.set_points(data["pts"], data["nights"], fx, fy, pct,
                        self._groupmap_canvas_mode(),
                        filters=data.get("filters") or [])

    def _groupmap_tol_pct(self):
        """门槛框里的当前值（读不到就用项目存的值，再不行用默认）。"""
        try:
            t = (self.tol_edit.text() or "").strip()
            if t:
                return pm.normalize_pointing_tol(float(t))
        except Exception:
            pass
        try:
            return pm.normalize_pointing_tol((self.proj or {}).get("pointing_tol_pct"))
        except Exception:
            return pm.DEFAULT_POINTING_TOL_PCT

    def _groupmap_canvas_mode(self):
        """处理卡里的画幅档（min / cog / max）；读不到按默认「最大化」。"""
        try:
            txt = (self._w["canvas"].currentText() or "").strip()
            for k, v in pm.CANVAS_VALUES.items():
                if v == txt:
                    return k
        except Exception:
            pass
        return "max"

    def _groupmap_sync_tol(self):
        """门槛框数字变了 → 只改门槛框（纯内存）。缓存没读过时什么都不做。"""
        view = getattr(self, "gmap", None)
        data = getattr(self, "_groupmap_last", None)
        if view is None or not data:
            return
        try:
            view.set_tol(self._groupmap_tol_pct())
        except Exception:
            pass

    def _groupmap_sync_canvas(self):
        """画幅档变了 → 只重算分组框大小（纯内存）。"""
        view = getattr(self, "gmap", None)
        if view is None:
            return
        try:
            view.set_canvas_mode(self._groupmap_canvas_mode())
        except Exception:
            pass


