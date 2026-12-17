# -*- coding: utf-8 -*-
"""project_lib_qt.detail.preview —— 详情页「原始帧预览」（v3.1.38）。

用户 2026-10-16 定案：右列预览卡改成「**一张卡、三个头**」——原始帧预览 /
漂移图预览 / 成品图预览**叠在同一位置**，顶部一排卡片头切换。此前是三块竖着
堆（成品画布 + 漂移图 + 成品切换卡条），卡片又高又挤，漂移图还被压成 200 高。

原始帧这一块**跟着帧组表的选中行走**（用户 2026-10-16 选定的口径）：左列帧组表
点哪一行，这里就显示那一组的第一张原始帧；点的是子行（日期 × 文件夹）则显示
那个文件夹里的第一张。进页面默认停在「成品图预览」，**不会偷偷改树的选中状态**；
只有用户主动切到「原始帧预览」且树上还没有选中行时，才自动选第一行。

读帧走堆栈引擎的读帧链路（`read_frame_hwc` + `stretch_to_8bit`，与封面
`project_lib_qt/cover.py` 同一口径 —— Bayer 原始帧也能正常出图，不会全黑）。
单帧 16.6MB，**扔后台线程**读、回主线程才灌画布；直接读会把界面卡住约 0.3s。

（本模块是 `project_lib_qt/detail/` 的第六个 mixin，由 `page.ProjectDetailView` 组装。）
"""
from i18n import t  # i18n
import os
import threading
import traceback
from collections import OrderedDict

from PySide6.QtCore import QObject, Qt, Signal
from qt_ui_kit import PBtn

from ..style import FORM_CTRL_H

# 卡片头按钮**定宽**（8pt 栅格，13×8）。三个中文标签最长 5 字（约 65px），104 够；
# 定宽是硬要求 —— v3.1.33 的教训：卡片里「横排 + 不限宽」的控件会反向把整页顶宽。
PV_HEAD_W = 104
# 原始帧预览的内存缓存张数。每张 2160×3840 RGB ≈ 25MB，3 张 ≈ 75MB，够来回切，
# 又不至于像存一大批帧那样把内存吃掉（大项目动辄几千帧）。
_RAW_CACHE_MAX = 3


def _frame_pil(path):
    """单帧 → RGB PIL（去马赛克 + 百分位/asinh 拉伸），**不裁切**。

    与 `project_lib_qt/cover.py::_fits_image` 同一口径，区别只在于封面要裁成
    卡片比例、这里要保留整幅画面（预览要能滚轮放大看星点）。引擎只调用不修改。
    """
    import numpy as np
    from PIL import Image
    import astro_stack as astack
    hwc, _layout = astack.read_frame_hwc(path, {"debayer": True,
                                               "bayer_pattern": "auto"})
    img8 = astack.stretch_to_8bit(hwc, 0.5, 99.6, 2.5)
    if img8.ndim == 2:                       # 灰度 → RGB（画布按 RGB 显示）
        img8 = np.repeat(img8[:, :, None], 3, axis=2)
    return Image.fromarray(img8)


class _RawReader(QObject):
    """后台读原始帧的结果回传口（emit 在子线程 → Qt 排队回主线程）。"""

    done = Signal(object)       # (请求号, 路径, PIL 或 None, 错误文本)


class _FramePreviewMixin:
    """预览卡三视图切换 + 原始帧预览的取帧 / 后台读 / 缓存。"""

    # (键, 卡片头文字) —— 顺序即 QStackedWidget 的页序，`_pv_switch` 按它算下标
    PV_HEADS = (("raw", t("原始帧预览")),
                ("map", t("漂移图预览")),
                ("product", t("成品图预览")))
    PV_HEAD_TIP = {
        "raw": t("显示原始素材帧：跟着左边「帧组」表的选中行走"
               "（选中哪个分组，就看那一组的第一张）"),
        "map": t("天区门槛漂移图：每个分组一个带编号的淡色框＝该组帧的指向范围；"
               "外面那个彩色框＝该组按「画幅」档算出的成品范围（颜色按滤镜分）；"
               "灰白虚线框 = 当前门槛范围"),
        "product": t("堆栈成品：滚轮缩放 / 拖拽平移，底部卡条切换不同成品"),
    }

    # ---------------- 卡片头 ---------------- #
    def _rebuild_pv_heads(self):
        """重建卡片头条（当前视图用主色胶囊，其余普通胶囊）。

        用「重建整排」而不是「改按钮状态」：qfluentwidgets 的主按钮 / 普通按钮是
        **两个类**（`PrimaryPushButton` / `PushButton`），构造后换不了 ——
        成品切换卡条（`_rebuild_preview_bar`）也是同一套做法，3 个按钮重建代价可忽略。
        """
        bar = getattr(self, "_pv_head_bar", None)
        if bar is None:
            return
        while bar.count():                    # 先清空（takeAt 会递减 count）
            it = bar.takeAt(0)
            w = it.widget()
            if w is not None:
                w.deleteLater()
        cur = getattr(self, "_pv_head", "product")
        for key, text in self.PV_HEADS:
            b = PBtn(text, None, primary=(key == cur), parent=self._pv_head_host)
            b.setFixedSize(PV_HEAD_W, FORM_CTRL_H)
            b.setToolTip(self.PV_HEAD_TIP.get(key, ""))
            b.setObjectName("pvHead_" + key)          # 供自检定位
            b.clicked.connect(lambda _c=False, k=key: self._pv_switch(k))
            bar.addWidget(b)
        bar.addStretch(1)

    def _pv_switch(self, key):
        """切到某个视图：换页 + 重建卡片头 + （原始帧）按选中行取图。"""
        keys = [k for k, _t in self.PV_HEADS]
        if key not in keys:
            return
        self._pv_head = key
        self._rebuild_pv_heads()
        try:
            self._pv_stack.setCurrentIndex(keys.index(key))
        except Exception:
            traceback.print_exc()
        if key == "raw":
            self._raw_ensure_selected()
            self._raw_show_current()

    # ---------------- 原始帧：取帧 ---------------- #
    def _raw_ensure_selected(self):
        """树上还没有选中行时，替用户选第一行（只在**主动切到**原始帧页时做）。"""
        t = getattr(self, "tree", None)
        if t is None or t.topLevelItemCount() == 0:
            return
        if t.currentItem() is None:
            t.setCurrentItem(t.topLevelItem(0))

    def _raw_row_info(self, item):
        """帧组表的一行 → (第一帧路径, 说明文字)。

        分组行：`Qt.UserRole` 存的是整组 dict（含 frames），取第一张。
        子行（v3.1.17 的「日期 × 文件夹」行）：自己只存 `_child_dir`，帧清单要
        回到父组里按文件夹过滤 —— 取那个文件夹的第一张。

        ⚠️ **不能无脑取 `frames[0]`**：素材被搬走 / 清理过之后，项目记录里会留着
        已经不存在的路径（实测 NGC 1499 马赛克 6109 帧里有 221 帧不在盘上，第一张
        正好是其中之一 → 直接读就弹「No such file」）。这里**往后找第一张还在盘上
        的帧**；一张都没有才报「都不在盘上」，比抛一个文件系统错误好懂。
        `os.path.isfile` 只查元数据，几千帧扫一遍也是毫秒级。
        """
        try:
            d = item.data(0, Qt.UserRole)
        except Exception:
            d = None
        d = d if isinstance(d, dict) else {}
        folder = d.get("_child_dir")
        if folder:                                  # 子行：回父组按文件夹过滤
            par = item.parent()
            s = par.data(0, Qt.UserRole) if par is not None else None
            s = s if isinstance(s, dict) else {}
            frames = [f for f in (s.get("frames") or [])
                      if os.path.dirname(str(f.get("path") if isinstance(f, dict)
                                             else f)) == folder]
        else:
            frames = list(d.get("frames") or [])
        total = len(frames)
        for f in frames:
            fp = f.get("path") if isinstance(f, dict) else f
            if fp and os.path.isfile(str(fp)):
                return str(fp), t("%s · 该行共 %d 帧") % (os.path.basename(str(fp)), total)
        if total:
            return "", t("这一行的 %d 个帧文件都不在盘上了（素材可能被移动 / 清理过）") % total
        return "", t("这一行没有逐帧清单（老存档可能没记路径）")

    def _raw_set_caption(self, text):
        try:
            self.lb_raw.setText(str(text or ""))
        except Exception:
            pass

    def _raw_cache_ref(self):
        c = getattr(self, "_raw_cache", None)
        if c is None:
            c = OrderedDict()
            self._raw_cache = c
        return c

    # ---------------- 原始帧：显示 ---------------- #
    def _raw_on_current(self, _cur, _prev=None):
        """帧组表当前行变了。只在正停在「原始帧预览」页面时才跟着换图。"""
        if getattr(self, "_pv_head", "") != "raw":
            return
        self._raw_show_current()

    def _raw_show_current(self):
        """把当前选中行对应的原始帧显示出来（缓存命中直接出）。"""
        _tree = getattr(self, "tree", None)
        item = _tree.currentItem() if _tree is not None else None
        pv = getattr(self, "pv_raw", None)
        if item is None:
            self._raw_set_caption("")
            if pv is not None:
                pv.clear(t("在左边「帧组」表里点一行，这里显示那一组的原始帧"))
            return
        path, caption = self._raw_row_info(item)
        self._raw_set_caption(caption if path else "")
        if not path:
            if pv is not None:
                pv.clear(caption or t("这一行没有可读的帧"))
            return
        cache = self._raw_cache_ref()
        hit = cache.get(path)
        if hit is not None:
            cache.move_to_end(path)           # LRU：用过的挪到队尾
            if pv is not None:
                pv.set_pil(hit, reset_view=True)
            return
        self._raw_load(path)

    # ---------------- 原始帧：后台读 ---------------- #
    def _raw_load(self, path):
        """后台读一帧 → 回来灌画布。请求号递增，后点的行生效（防竞态）。

        v3.1.65：一次只让**一个**读盘在跑。原始帧单个 16MB 起，按着方向键连翻
        二三十行时原来会同时起二三十个线程，各自读一遍盘——用户想看的只是最后
        那一帧。现在在跑的期间只记下「最新想要的那一帧」，等前一个读完再补读。
        """
        self._raw_req = getattr(self, "_raw_req", 0) + 1
        req = self._raw_req
        if getattr(self, "_raw_inflight", None):
            # 已有读盘在跑：记下最新目标，由它的收尾去补读（同路径不重复排）
            if path != getattr(self, "_raw_want", None):
                self._raw_want = path
            return
        self._raw_want = None
        self._raw_inflight = path
        reader = getattr(self, "_raw_reader", None)
        if reader is None:
            reader = _RawReader()
            reader.done.connect(self._raw_on_read)
            self._raw_reader = reader            # 持引用，别让 GC 收掉
        pv = getattr(self, "pv_raw", None)
        if pv is not None:
            pv.clear(t("正在读取原始帧…"))

        def _work():
            try:
                pil, err = _frame_pil(path), ""
            except Exception as exc:              # 坏帧不该把页面搞崩
                pil, err = None, str(exc)
            try:
                reader.done.emit((req, path, pil, err))
            except RuntimeError:
                pass                              # 页面已销毁：静默丢弃

        threading.Thread(target=_work, name="raw-frame", daemon=True).start()

    def _raw_on_read(self, pack):
        """子线程读完 → 主线程灌画布 + 进缓存。"""
        try:
            req, path, pil, err = pack
        except (TypeError, ValueError):
            return
        if self._raw_inflight == path:
            self._raw_inflight = None                 # 让下一个请求能进
        nxt = getattr(self, "_raw_want", None)
        self._raw_want = None
        if req != getattr(self, "_raw_req", 0):
            # 又点了别的行 → 这次作废，但要把最新那一帧补上（v3.1.65）
            if nxt:
                self._raw_load(nxt)
            return
        pv = getattr(self, "pv_raw", None)
        if pil is None:
            if pv is not None:
                pv.clear(t("原始帧读取失败：%s") % (err or t("未知原因")))
            if nxt:
                self._raw_load(nxt)
            return
        cache = self._raw_cache_ref()
        cache[path] = pil
        cache.move_to_end(path)
        while len(cache) > _RAW_CACHE_MAX:
            cache.popitem(last=False)             # 丢最久没用的那张
        if pv is not None:
            pv.set_pil(pil, reset_view=True)
        if nxt and nxt != path:
            self._raw_load(nxt)

    # ---------------- 换项目 ---------------- #
    def _raw_reset(self):
        """载入新项目时清场：作废在途请求、清缓存与说明行。"""
        self._raw_req = getattr(self, "_raw_req", 0) + 1
        # v3.1.65：换项目时把「在跑 / 想读」也清掉 —— 否则上一项目那一帧的读盘
        # 还在跑，新项目点第一行会被当成「排队中」而一直不读（. 只在收尾时补）。
        self._raw_inflight = None
        self._raw_want = None
        try:
            self._raw_cache_ref().clear()
        except Exception:
            pass
        self._raw_set_caption("")
        pv = getattr(self, "pv_raw", None)
        if pv is not None:
            pv.clear(t("在左边「帧组」表里点一行，这里显示那一组的原始帧"))
