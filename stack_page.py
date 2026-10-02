# -*- coding: utf-8 -*-
"""AstroImageFilter · ② 对齐堆栈 页（GUI 子模块）

把 astro_stack 引擎接到 GUI：抽帧 -> 星点对齐 -> Kappa-Sigma 堆栈 -> 出成品。

设计约束（按机主要求）：
1. 成品默认只写 1 个 FITS，且直接落在「源帧所在文件夹」，不新建 STACKED 子目录；
2. PNG 预览 / 对齐报告 CSV 默认不写盘（勾选后才写），避免额外占用硬盘；
3. 对齐与堆栈所需的像素全部按需只读源 FITS，不写临时文件，也不留残余；
4. 帧来源默认取 ① 页识别结果的 OK 帧；③ 叠加策略里分段可选
   只堆最大段（默认）/ 逐段全部输出 / 指定段号 / 不分段（全部帧一起叠加）；
   画幅策略可选 最小化（全体帧公共交集，默认）/ 最大化（并集，可设最低覆盖帧数）；
   分段判据＝相邻帧能否对齐 ＋ 段内公共交集门限（seg_min_frac，默认 0.5，0=关闭）；
5. 全部参数记进 config.json 的 "stack" 节，下次启动自动恢复；
6. （v2.9.0）左栏改为「参数区可滚动 + 运行区钉底」，窗口偏矮时不再把
   「开始对齐堆栈」按钮挤出视口；右栏拆成「预览 + 帧列表」两列：帧列表逐帧
   显示星点数与星点质量（FWHM），单击行＝左栏切该帧预览，双击行＝把该帧设为
   参考帧（自动切到「手动指定」并填入整批 1-based 序号，与引擎 REFIDX 一致）。
7. （v2.9.4）④ 输出新增「过程文件目录」与「运行结束后清理过程文件」：过程文件
   （星点缓存 / 对齐数据 CSV / 对齐报告 CSV）默认落「源帧文件夹\process_files」，
   也可指定任意目录（留空即默认）；勾选清理后，本次运行写出的过程文件在整批
   结束后自动删除（成品 FITS / PNG 保留），同时「对齐报告 CSV」置灰并取消勾选
   （写完即删没有意义）。
8. （v2.9.5）成品预览改为直接对「堆栈好的成品 FITS」预览：堆栈跑完顺手回读成品
   （自动降采样到 1800px 内），预览区下方新增 亮度 EV / 白点 / asinh 三个滑块，
   拖动即时重拉伸、只动屏幕像素，不写任何 PNG，也不改动成品 FITS；默认口径为
   白点 99.5% ＋ 黑点 0.25%（引擎 v1.14 默认，黑点固定不动）。
9. （v2.10.0）成品预览默认口径改为「方案 D」：黑点＝各通道中位 - 2.8σ（自动，
   边缘压框暗区保留不剔除），白点 99.0%、asinh 10、亮度 0EV；滑块保留做微调，
   新增「自动」按钮一键回到该口径，「打开 FITS」按钮可载入磁盘上任意成品 FITS
   在成品预览区显示（只读，不写盘、不改文件）。对应引擎 astro_stack v1.15.0。
10. （v2.10.1）进度与完成摘要口径修正（对应引擎 astro_stack v1.15.1，纯显示层，
   算法与像素零改动）：堆栈阶段的进度文案改为同时给出「参与叠加 N 帧 ｜ 内存分带
   x/y」两个维度，不再出现裸 x/y —— 此前 639 帧 OK 帧被内存预算切成 240 带，进度条
   旁「堆栈 12/240」被误读成「只有 240 帧」；堆栈完成摘要补齐为「参与叠加 N 帧 ｜
   剔除 M 帧 ｜ 分带 T ｜ 画幅 W×H」，并单独一行给出剔除原因分布（对齐失败 /
   读取失败分开计数，读取失败不再重复计入对齐失败）；无剔除时不打印原因行，
   drop_failed=False 时改为注明「对齐失败帧已按原位参与堆栈（未剔除）」。
11. （v2.11.0）性能自适应（对应引擎 astro_stack v1.16.0）：③ 叠加策略组新增「并行档位」
   （省电=单进程 / 均衡=物理核-1，默认 / 激进=逻辑核-1）与「GPU 加速」下拉，并在其下
   显示本机实际探测到的自动推荐值（物理核 / 逻辑核 / 可用内存 / 自动内存预算估算）；
   内存预算改由引擎按可用物理内存自动推算（预留 2GB、取 60%），界面不再写死 512MB。
   档位 / GPU / 预算随 collect_config 持久化到 config.json。
12. （v2.12.0）对齐档位 + 悬停风险提示（对应引擎 astro_stack v1.17.0）：③ 叠加策略组
   新增「对齐模式」下拉（链式=默认，逐帧依赖上一成功帧，结果与历史逐位一致，只能串行 /
   并行=每帧独立对同一参考帧解算，帧间零依赖可多进程，大位移或星点稀少时精度可能略降），
   档位随 collect_config 持久化；并为「对齐模式」与配套的「并行档位」两个下拉实装鼠标
   悬停风险提示浮层（纯 Tk 无边框置顶 Toplevel，延时弹出、移开即收），提示内容说明并行
   对齐会解除逐帧链式约束、追求与链式完全一致的像素结果请保持链式。纯界面层，未改动
   任何堆栈算法与像素路径。

对外接口（供 astro_filter_gui 调用）：
    StackPage(app, frame, notebook)   构造即完成布局
    .collect_config() -> dict         取当前设置写入 config.json
    .apply_config(dict)               启动时回填设置
"""

import os
import queue
import threading
import traceback

import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from PIL import Image, ImageTk

try:
    import astro_stack as ast
except Exception:                                            # 引擎缺失不致命
    ast = None

__version__ = "2.12.0"


# ---- 主题：跟随主界面常量，取不到则用兜底色（允许本模块独立运行） ---- #
def _theme(name, default):
    try:
        import astro_filter_gui as g
        return getattr(g, name, default)
    except Exception:
        return default


SRC_OK = "识别结果 OK 帧"
SRC_ALL = "输入目录全部帧"
SRC_DIR = "指定目录"
SEG_LARGEST = "只堆最大段（推荐）"
SEG_ALL = "逐段全部输出"
SEG_ONE = "指定段号"
SEG_OFF = "不分段：全部帧一起叠加"
SEG_VALUES = [SEG_LARGEST, SEG_ALL, SEG_ONE, SEG_OFF]
CANVAS_ITEM = {"最小化：全体帧公共交集（推荐）": "min",
               "重心：对准数据重心并避开未覆盖角（画幅更大）": "cog",
               "最大化：全体帧并集（画幅最大）": "max"}
CANVAS_ITEM_R = {v: k for k, v in CANVAS_ITEM.items()}
ALIGN_ITEM = {"相似变换（平移+旋转+缩放）": "similarity", "纯平移": "translation"}
ALIGN_ITEM_R = {v: k for k, v in ALIGN_ITEM.items()}
STACK_ITEM = {"Kappa-Sigma（推荐）": "kappa", "均值": "mean", "中位数": "median"}
STACK_ITEM_R = {v: k for k, v in STACK_ITEM.items()}
# 参考帧选择（v2.8.0 新增；引擎对应 ref_mode / ref_frame）
REF_ITEM = {"星点最多（推荐）": "best",
            "覆盖优先：帧数最多的段内取": "cover",
            "首帧": "first",
            "中间帧": "middle",
            "手动指定（填序号或文件名）": "manual"}
REF_ITEM_R = {v: k for k, v in REF_ITEM.items()}
# 性能自适应（v2.11.0）：引擎对应 parallel_level / gpu_accel / mem_budget_mb（0=自动）
PAR_ITEM = {"省电：单进程（占用最低）": "eco",
            "均衡：物理核-1（推荐）": "balanced",
            "激进：逻辑核-1（最快，占用最高）": "aggressive"}
PAR_ITEM_R = {v: k for k, v in PAR_ITEM.items()}
GPU_ITEM = {"自动：有 CUDA 设备才用，否则回退 CPU（推荐）": "auto",
            "强制：允许 OpenCL 旁路": "force",
            "关闭：只用 CPU": "off"}
GPU_ITEM_R = {v: k for k, v in GPU_ITEM.items()}
# 对齐档位（v2.12.0）：引擎对应 align_strategy —— 链式（默认，逐帧依赖上一成功帧，
# 结果与历史逐位一致）与并行（每帧独立对同一参考帧解算，帧间零依赖，可多进程全并行）
ALIGN_STRGY_ITEM = {"链式（默认）：逐帧依赖上一帧，结果与历史逐位一致": "chain",
                    "并行：每帧独立对参考帧解算（可多进程，速度快）": "parallel"}
ALIGN_STRGY_ITEM_R = {v: k for k, v in ALIGN_STRGY_ITEM.items()}

# 悬停风险提示文案（v2.12.0）：鼠标停在下拉上 0.35 秒弹出，移开 / 点击即收
TIP_ALIGN_STRGY = (
    "风险提示：并行对齐会解除逐帧链式约束，在大位移或星点稀少时可能引入对齐偏差。\n"
    "追求与链式完全一致的像素结果，请保持「链式」（默认）。\n"
    "链式：每帧先直接对参考帧解算，失败则链式对齐上一成功帧，可救回大位移帧，只能串行。\n"
    "并行：每帧独立对同一参考帧解算，帧间零依赖、可多进程并行，速度快。")
TIP_PARALLEL = (
    "并行档位：控制多进程并发的规模（星点检测 / 对齐全并行 / 分带叠加共用本档位）。\n"
    "省电=单进程；均衡=物理核-1（默认）；激进=逻辑核-1（最快，内存占用最高）。\n"
    "注意：仅在「对齐模式」选「并行」时，本档位才会影响对齐阶段的耗时；\n"
    "选「链式」时对齐阶段逐帧链式依赖，保持串行，本档位只作用于星点检测与分带叠加。")


class HoverTip(object):
    """鼠标悬停提示浮层（v2.12.0，纯 Tk 实现，不依赖第三方库）。

    用法：HoverTip(widget, "提示文字")，把返回对象挂到实例属性上防被回收。
    行为：鼠标进入控件后 delay 毫秒弹出无边框置顶浮层（默认显示在控件正下方，
    越界自动上翻 / 收进屏幕内）；移开、点击或控件销毁即关闭。
    另提供 show_now() / hide()，便于脚本化验证与截图留证（无需真的移动鼠标）。
    """

    def __init__(self, widget, text, delay=350, wraplength=430,
                 font=("Microsoft YaHei", 9), bg="#FFF8E1", fg="#7A4B00",
                 border="#E0A800"):
        self.widget = widget
        self.text = str(text)
        self.delay = int(delay)
        self.wraplength = int(wraplength)
        self.font = font
        self.bg, self.fg, self.border = bg, fg, border
        self._job = None
        self._tip = None
        widget.bind("<Enter>", self._on_enter, add="+")
        widget.bind("<Leave>", self._on_leave, add="+")
        widget.bind("<ButtonPress>", self._on_leave, add="+")
        widget.bind("<Destroy>", self._on_leave, add="+")

    # ---------------- 事件 ---------------- #
    def _on_enter(self, _e=None):
        self._cancel()
        try:
            self._job = self.widget.after(self.delay, self._show)
        except Exception:
            self._job = None

    def _on_leave(self, _e=None):
        self._cancel()
        self.hide()

    def _cancel(self):
        if self._job is not None:
            try:
                self.widget.after_cancel(self._job)
            except Exception:
                pass
            self._job = None

    # ---------------- 浮层 ---------------- #
    def show_now(self):
        """立即弹出（不等延时）——供自动化验证 / 截图使用。"""
        self._cancel()
        self._show()

    def _show(self):
        self._job = None
        if self._tip is not None:
            return
        try:
            if not self.widget.winfo_ismapped():
                return
            wx, wy = self.widget.winfo_rootx(), self.widget.winfo_rooty()
            wh = self.widget.winfo_height()
            tip = tk.Toplevel(self.widget)
            tip.wm_overrideredirect(True)
            try:
                tip.attributes("-topmost", True)
            except Exception:
                pass
            outer = tk.Frame(tip, background=self.border, bd=0,
                             highlightthickness=0)
            outer.pack(fill="both", expand=True)
            tk.Label(outer, text=self.text, justify="left", anchor="w",
                     background=self.bg, foreground=self.fg,
                     wraplength=self.wraplength, padx=10, pady=7,
                     font=self.font, bd=0).pack(padx=2, pady=2)
            tip.update_idletasks()
            tw, th = tip.winfo_reqwidth(), tip.winfo_reqheight()
            sw, sh = tip.winfo_screenwidth(), tip.winfo_screenheight()
            x = wx
            y = wy + wh + 6                      # 默认贴控件下方
            if y + th > sh - 6:                  # 下边界外 → 上翻到控件上方
                y = max(6, wy - th - 6)
            if x + tw > sw - 6:                  # 右边界外 → 向左收
                x = max(6, sw - tw - 6)
            if x < 6:
                x = 6
            tip.wm_geometry("+%d+%d" % (int(x), int(y)))
            self._tip = tip
        except Exception:
            self._tip = None

    def hide(self):
        if self._tip is not None:
            try:
                self._tip.destroy()
            except Exception:
                pass
            self._tip = None


class StackPage(object):
    """② 对齐堆栈 页：参数面板 + 进度日志 + 成品预览。"""

    def __init__(self, app, frame, notebook):
        self.app = app
        self.frame = frame
        self.notebook = notebook

        self._running = False          # 是否正在堆栈
        self._stop = False             # 中止标志（供引擎轮询）
        self._preview_pil = None       # 当前预览图（PIL）
        self._stack_pil = None         # 最近一次堆栈成品预览（PIL，内存，不写盘）
        # v2.9.5：成品预览源＝堆栈写出的成品 FITS 回读（已降采样）；滑块只对其重拉伸
        self._stack_src = None         # float32 (H,W,C) 预览源数据；None＝无成品可预览
        self._stack_src_note = ""      # 数据源说明（成品文件名 / 降采样倍数）
        self._pv_job = None            # 滑块连续拖动的合并任务 id（60ms 节流）
        self.pv_widgets = []           # 无成品数据时置灰的滑块控件
        self.pv_val_lb = {}            # key -> (标签控件, 格式化函数)
        self._pv_ev_var = tk.DoubleVar(value=0.0)       # 亮度 EV（gain = 2^EV）
        self._pv_hi_var = tk.DoubleVar(value=99.0)      # 白点分位 %（v2.10.0 方案 D）
        self._pv_asinh_var = tk.DoubleVar(value=10.0)   # asinh 强度
        self._preview_mode = "stack"   # "stack"=看成品 / "frame"=看单帧
        self._list_files = []          # 帧列表当前帧（顺序＝引擎整批 1-based 序号）
        self._photo = None             # 防 GC
        self._zoom = 1.0
        self._results = []             # 本次堆栈结果列表
        self._q = queue.Queue()        # 工作线程 -> 主线程的 UI 消息队列

        self._bg = _theme("C_BG", "#0d1b2e")
        self._card = _theme("C_CARD", "#13233b")
        self._txt = _theme("C_TEXT", "#e6eefc")
        self._sub = _theme("C_HEADER_SUB", "#93a8c6")
        self._font = _theme("UI_FONT", "Microsoft YaHei")

        self._build()
        try:
            notebook.bind("<<NotebookTabChanged>>", self._on_tab, add="+")
        except Exception:
            pass

    # ================================================================== #
    # 布局
    # ================================================================== #
    def _build(self):
        f = self.frame
        tk.Label(f, text="对齐堆栈 · 抽 OK 帧 → 星点对齐 → 叠加出图（成品默认落在源帧文件夹）",
                 bg=self._bg, fg=self._sub, font=(self._font, 9)).pack(
            anchor="w", padx=14, pady=(8, 2))

        paned = ttk.Panedwindow(f, orient="horizontal")
        paned.pack(fill="both", expand=True, padx=12, pady=(2, 10))

        left = ttk.Frame(paned)
        right = ttk.Frame(paned)
        paned.add(left, weight=0)
        paned.add(right, weight=6)

        self._build_left(left)
        self._build_right(right)

    def _build_left(self, parent):
        pad = {"padx": 6, "pady": 3}

        # ---- 运行区：先建、钉在左栏底部（v2.9.0 修复按钮被挤出）---- #
        # 历史问题：①~④ 总高超过窗口可用高度时，「开始对齐堆栈」被压成 1px。
        # 现在运行区固定钉底，参数区放进可滚动容器，窗口再矮也点得到按钮。
        runbar = ttk.Frame(parent)
        runbar.pack(side="bottom", fill="x", **pad)
        self._runbar = runbar

        # ---- 参数区滚动容器 ---- #
        wrap = ttk.Frame(parent)
        wrap.pack(side="top", fill="both", expand=True)
        self.scroll_cv = tk.Canvas(wrap, bg=self._bg, highlightthickness=0, bd=0,
                                   yscrollincrement=24)
        self.scroll_vsb = ttk.Scrollbar(wrap, orient="vertical",
                                        command=self.scroll_cv.yview)
        self.scroll_cv.configure(yscrollcommand=self.scroll_vsb.set)
        self.scroll_cv.pack(side="left", fill="both", expand=True)
        self.scroll_vsb.pack(side="right", fill="y")
        inner = ttk.Frame(self.scroll_cv)
        self.scroll_inner = inner
        self._scroll_win = self.scroll_cv.create_window((0, 0), window=inner,
                                                        anchor="nw")
        inner.bind("<Configure>", self._on_scroll_inner)
        # 关键：画布尺寸变化必须主动把内层 frame 撑到画布宽。
        # 只靠内层 <Configure> 是不够的——画布尚未映射时宽为 1，内层被设成 1px 后
        # 画布再变宽也不会触发内层 Configure，参数区会永久停在 1px 宽（表现为左栏空白）。
        # v2.9.2 修复。
        self.scroll_cv.bind("<Configure>", self._on_scroll_canvas)
        parent = inner                     # ①~④ 全部挂进滚动区

        # ---- ① 帧来源 ---- #
        g1 = ttk.LabelFrame(parent, text="① 帧来源", style="Card.TLabelframe")
        g1.pack(fill="x", **pad)

        self.src_var = tk.StringVar(value=SRC_OK)
        box = ttk.Combobox(g1, textvariable=self.src_var, state="readonly",
                           values=[SRC_OK, SRC_ALL, SRC_DIR], width=22)
        box.pack(fill="x", padx=4, pady=(2, 2))
        box.bind("<<ComboboxSelected>>", lambda e: self._sync_src_state())

        row = ttk.Frame(g1, style="Card.TFrame")
        row.pack(fill="x", padx=4, pady=2)
        self.src_dir_var = tk.StringVar(value="")
        self.src_dir_entry = ttk.Entry(row, textvariable=self.src_dir_var)
        self.src_dir_entry.pack(side="left", fill="x", expand=True)
        self.btn_src_dir = ttk.Button(row, text="浏览", width=6,
                                      command=self._pick_src_dir)
        self.btn_src_dir.pack(side="left", padx=(4, 0))

        self.src_info_var = tk.StringVar(value="可用帧：0")
        ttk.Label(g1, textvariable=self.src_info_var, style="Grp.TLabel").pack(
            anchor="w", padx=4, pady=(2, 0))
        ttk.Button(g1, text="刷新帧统计", command=self._refresh_src_info).pack(
            fill="x", padx=4, pady=(4, 4))

        # ---- ② 对齐与堆栈 ---- #
        g2 = ttk.LabelFrame(parent, text="② 对齐与堆栈", style="Card.TLabelframe")
        g2.pack(fill="x", **pad)

        ttk.Label(g2, text="对齐模式", style="Grp.TLabel").grid(
            row=0, column=0, sticky="w", padx=4, pady=2)
        self.align_var = tk.StringVar(value=ALIGN_ITEM_R["similarity"])
        ttk.Combobox(g2, textvariable=self.align_var, state="readonly",
                     values=list(ALIGN_ITEM.keys()), width=22).grid(
            row=0, column=1, sticky="we", padx=4, pady=2)

        ttk.Label(g2, text="堆栈模式", style="Grp.TLabel").grid(
            row=1, column=0, sticky="w", padx=4, pady=2)
        self.stack_var = tk.StringVar(value=STACK_ITEM_R["kappa"])
        ttk.Combobox(g2, textvariable=self.stack_var, state="readonly",
                     values=list(STACK_ITEM.keys()), width=22).grid(
            row=1, column=1, sticky="we", padx=4, pady=2)

        ttk.Label(g2, text="Kappa 倍数", style="Grp.TLabel").grid(
            row=2, column=0, sticky="w", padx=4, pady=2)
        self.kappa_var = tk.StringVar(value="3.0")
        ttk.Entry(g2, textvariable=self.kappa_var, width=8).grid(
            row=2, column=1, sticky="w", padx=4, pady=2)

        ttk.Label(g2, text="迭代轮数", style="Grp.TLabel").grid(
            row=3, column=0, sticky="w", padx=4, pady=2)
        self.kiter_var = tk.StringVar(value="2")
        ttk.Entry(g2, textvariable=self.kiter_var, width=8).grid(
            row=3, column=1, sticky="w", padx=4, pady=2)
        g2.columnconfigure(1, weight=1)

        # ---- ③ 叠加策略（分段 + 画幅合并为一块，压缩左栏高度）---- #
        g3 = ttk.LabelFrame(parent, text="③ 叠加策略（分段 / 画幅）",
                            style="Card.TLabelframe")
        g3.pack(fill="x", **pad)
        self.seg_var = tk.StringVar(value=SEG_LARGEST)
        segbox = ttk.Combobox(g3, textvariable=self.seg_var, state="readonly",
                              values=SEG_VALUES, width=24)
        segbox.pack(fill="x", padx=4, pady=(2, 2))
        segbox.bind("<<ComboboxSelected>>", lambda e: self._sync_seg_state())

        row3r = ttk.Frame(g3, style="Card.TFrame")
        row3r.pack(fill="x", padx=4, pady=(0, 2))
        ttk.Label(row3r, text="参考帧", style="Grp.TLabel").pack(side="left")
        self.ref_var = tk.StringVar(value=REF_ITEM_R["best"])
        self.ref_box = ttk.Combobox(row3r, textvariable=self.ref_var, state="readonly",
                                    values=list(REF_ITEM), width=22)
        self.ref_box.pack(side="left", padx=(4, 4))
        self.ref_box.bind("<<ComboboxSelected>>", lambda e: self._sync_ref_state())
        self.ref_frame_var = tk.StringVar(value="")
        self.ref_frame_box = ttk.Entry(row3r, textvariable=self.ref_frame_var, width=10)
        self.ref_frame_box.pack(side="left", fill="x", expand=True)

        row3 = ttk.Frame(g3, style="Card.TFrame")
        row3.pack(fill="x", padx=4, pady=(0, 2))
        ttk.Label(row3, text="段号", style="Grp.TLabel").pack(side="left")
        self.segno_var = tk.StringVar(value="1")
        self.segno_box = ttk.Spinbox(row3, from_=1, to=99, width=5,
                                     textvariable=self.segno_var)
        self.segno_box.pack(side="left", padx=(4, 8))
        ttk.Label(row3, text="段内交集门限", style="Grp.TLabel").pack(side="left")
        self.segminf_var = tk.StringVar(value="0.5")
        # 可下拉预设，也可直接键入任意 0~0.95 的数值，由用户自行决定松紧
        self.segminf_box = ttk.Combobox(row3, textvariable=self.segminf_var,
                                        values=["0", "0.35", "0.5", "0.7", "0.9"],
                                        width=5)
        self.segminf_box.pack(side="left", padx=(4, 0))
        ttk.Label(row3, text="×原图", style="Grp.TLabel").pack(side="left", padx=(3, 0))

        row3c = ttk.Frame(g3, style="Card.TFrame")
        row3c.pack(fill="x", padx=4, pady=(0, 2))
        ttk.Label(row3c, text="画幅", style="Grp.TLabel").pack(side="left")
        self.canvas_var = tk.StringVar(value=CANVAS_ITEM_R["min"])
        cbox = ttk.Combobox(row3c, textvariable=self.canvas_var, state="readonly",
                            values=[CANVAS_ITEM_R["min"], CANVAS_ITEM_R["cog"],
                                    CANVAS_ITEM_R["max"]],
                            width=26)
        cbox.pack(side="left", fill="x", expand=True, padx=(4, 0))
        cbox.bind("<<ComboboxSelected>>", lambda e: self._sync_canvas_state())

        rowc = ttk.Frame(g3, style="Card.TFrame")
        rowc.pack(fill="x", padx=4, pady=(0, 2))
        ttk.Label(rowc, text="最低覆盖帧数", style="Grp.TLabel").pack(side="left")
        self.mincover_var = tk.StringVar(value="1")
        self.mincover_box = ttk.Spinbox(rowc, from_=1, to=99999, width=5,
                                        textvariable=self.mincover_var)
        self.mincover_box.pack(side="left", padx=(4, 0))
        ttk.Label(rowc, text="（仅最大化时用）", style="Grp.TLabel").pack(
            side="left", padx=(4, 0))

        # 对齐档位（v2.12.0）：链式（默认）/ 并行；鼠标悬停弹出风险提示浮层
        row3e = ttk.Frame(g3, style="Card.TFrame")
        row3e.pack(fill="x", padx=4, pady=(2, 0))
        ttk.Label(row3e, text="对齐模式", style="Grp.TLabel").pack(side="left")
        self.astrgy_var = tk.StringVar(value=ALIGN_STRGY_ITEM_R["chain"])
        self.astrgy_box = ttk.Combobox(
            row3e, textvariable=self.astrgy_var, state="readonly",
            values=[ALIGN_STRGY_ITEM_R["chain"], ALIGN_STRGY_ITEM_R["parallel"]],
            width=17)
        self.astrgy_box.pack(side="left", fill="x", expand=True, padx=(4, 8))
        # 「链式 ↔ 并行」切换时同步性能提示（并行档位才会影响对齐阶段耗时）
        self.astrgy_box.bind("<<ComboboxSelected>>", lambda e: self._on_astrgy_changed())
        self.astrgy_tip = HoverTip(self.astrgy_box, TIP_ALIGN_STRGY)

        # 性能自适应（v2.11.0）：并行档位 + GPU 旁路，默认均衡（=物理核-1）
        row3d = ttk.Frame(g3, style="Card.TFrame")
        row3d.pack(fill="x", padx=4, pady=(2, 0))
        ttk.Label(row3d, text="并行档位", style="Grp.TLabel").pack(side="left")
        self.par_var = tk.StringVar(value=PAR_ITEM_R["balanced"])
        self.par_box = ttk.Combobox(row3d, textvariable=self.par_var, state="readonly",
                                    values=[PAR_ITEM_R["eco"], PAR_ITEM_R["balanced"],
                                            PAR_ITEM_R["aggressive"]],
                                    width=17)
        self.par_box.pack(side="left", padx=(4, 8))
        # v2.12.0：并行档位同样加悬停提示（说明档位在链式 / 并行对齐下的作用范围）
        self.par_tip = HoverTip(self.par_box, TIP_PARALLEL)
        ttk.Label(row3d, text="GPU", style="Grp.TLabel").pack(side="left")
        self.gpu_var = tk.StringVar(value=GPU_ITEM_R["auto"])
        self.gpu_box = ttk.Combobox(row3d, textvariable=self.gpu_var, state="readonly",
                                    values=[GPU_ITEM_R["auto"], GPU_ITEM_R["force"],
                                            GPU_ITEM_R["off"]],
                                    width=13)
        self.gpu_box.pack(side="left", padx=(4, 0))
        # 自动推荐值：直接读引擎的只读探测结果（探测失败则留一行说明）
        self.perf_lb = tk.Label(g3, text=self._perf_hint() or "本机性能探测不可用，"
                                "将按档位默认值执行（均衡=物理核-1）",
                                bg=self._card, fg=self._sub, font=(self._font, 8),
                                justify="left", wraplength=330)
        self.perf_lb.pack(anchor="w", padx=4, pady=(2, 0))

        tk.Label(g3, text="门限 0＝关闭该约束；不分段＝全部帧一起叠加\n"
                          "参考帧「覆盖优先」按帧数最多的段挑；「手动指定」填整批序号或文件名",
                 bg=self._card, fg=self._sub, font=(self._font, 8),
                 justify="left").pack(anchor="w", padx=4, pady=(0, 4))

        # ---- ④ 输出 ---- #
        g4 = ttk.LabelFrame(parent, text="④ 输出", style="Card.TLabelframe")
        g4.pack(fill="x", **pad)

        self.out_custom_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(g4, text="自定义输出目录（默认：源帧所在文件夹）",
                        variable=self.out_custom_var,
                        command=self._sync_out_state).pack(anchor="w", padx=4, pady=(2, 2))
        row4 = ttk.Frame(g4, style="Card.TFrame")
        row4.pack(fill="x", padx=4, pady=2)
        self.out_dir_var = tk.StringVar(value="")
        self.out_entry = ttk.Entry(row4, textvariable=self.out_dir_var)
        self.out_entry.pack(side="left", fill="x", expand=True)
        self.btn_out_dir = ttk.Button(row4, text="浏览", width=6,
                                      command=self._pick_out_dir)
        self.btn_out_dir.pack(side="left", padx=(4, 0))

        self.save_fits_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(g4, text="堆栈成品 FITS（默认只写这 1 个文件）",
                        variable=self.save_fits_var).pack(anchor="w", padx=4, pady=(4, 0))
        self.save_png_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(g4, text="PNG 预览（默认不写盘，界面内可直接看）",
                        variable=self.save_png_var).pack(anchor="w", padx=4, pady=(1, 0))
        self.save_rep_var = tk.BooleanVar(value=False)
        self.chk_save_rep = ttk.Checkbutton(
            g4, text="对齐报告 CSV（默认不写盘，落在过程文件目录）",
            variable=self.save_rep_var)
        self.chk_save_rep.pack(anchor="w", padx=4, pady=(1, 0))

        # 过程文件（v2.9.4）：星点缓存 / 对齐数据 / 对齐报告的落点与运行后清理
        row4b = ttk.Frame(g4, style="Card.TFrame")
        row4b.pack(fill="x", padx=4, pady=(4, 2))
        ttk.Label(row4b, text="过程文件目录", style="Grp.TLabel").pack(side="left")
        self.proc_dir_var = tk.StringVar(value="")
        self.proc_entry = ttk.Entry(row4b, textvariable=self.proc_dir_var)
        self.proc_entry.pack(side="left", fill="x", expand=True, padx=(4, 0))
        self.btn_proc_dir = ttk.Button(row4b, text="浏览", width=6,
                                       command=self._pick_proc_dir)
        self.btn_proc_dir.pack(side="left", padx=(4, 0))
        self.btn_proc_reset = ttk.Button(row4b, text="默认", width=6,
                                         command=self._reset_proc_dir)
        self.btn_proc_reset.pack(side="left", padx=(4, 0))

        self.clean_proc_var = tk.BooleanVar(value=False)
        self.chk_clean_proc = ttk.Checkbutton(
            g4, text="运行结束后清理过程文件（星点缓存 / 对齐数据 / 对齐报告）",
            variable=self.clean_proc_var, command=self._sync_proc_state)
        self.chk_clean_proc.pack(anchor="w", padx=4, pady=(1, 0))
        tk.Label(g4, text="留空＝源帧文件夹\\process_files；清理只删本次生成的过程文件，"
                          "成品 FITS / PNG 不受影响",
                 bg=self._card, fg=self._sub, font=(self._font, 8),
                 justify="left").pack(anchor="w", padx=4, pady=(0, 4))

        # ---- ⑤ 运行（钉在左栏底部，不参与滚动；v2.9.0）---- #
        g5 = ttk.Frame(runbar)
        g5.pack(fill="x")
        self.btn_run = ttk.Button(g5, text="开始对齐堆栈", style="Accent.TButton",
                                  command=self.start)
        self.btn_run.pack(fill="x")
        self.btn_stop = ttk.Button(g5, text="中止", command=self.stop)
        self.btn_stop.pack(fill="x", pady=(4, 0))
        self.btn_stop.state(["disabled"])

        self.prog = ttk.Progressbar(runbar, mode="determinate")
        self.prog.pack(fill="x", pady=(6, 2))
        self.ptext = tk.StringVar(value="就绪")
        tk.Label(runbar, textvariable=self.ptext, bg=self._bg, fg=self._sub,
                 font=(self._font, 9), anchor="w", justify="left",
                 wraplength=300).pack(fill="x")

        self._sync_src_state()
        self._sync_seg_state()
        self._sync_ref_state()
        self._sync_canvas_state()
        self._sync_out_state()
        self._sync_proc_state()
        # 滚轮：Tk 的 MouseWheel 不会冒泡，需绑定到滚动区全部后代
        self._bind_wheel_all(self.scroll_cv)

    def _build_right(self, parent):
        holder = ttk.Frame(parent)
        holder.pack(fill="both", expand=True)

        # 日志：钉在右栏底部，横跨预览与帧列表
        logf = ttk.LabelFrame(holder, text="运行日志", style="Card.TLabelframe")
        logf.pack(side="bottom", fill="x", padx=6, pady=(2, 6))
        self.log_text = tk.Text(logf, height=7, bg="#0a1424", fg=self._txt,
                                insertbackground=self._txt, relief="flat",
                                font=("Consolas", 9), wrap="word")
        self.log_text.pack(fill="both", expand=True, padx=2, pady=2)
        self.log_text.configure(state="disabled")

        # 右列：帧列表（v2.9.0，选参考帧用；序号＝引擎整批 1-based 序号）
        listcol = ttk.Frame(holder, width=330)
        listcol.pack(side="right", fill="y", padx=(0, 6), pady=3)
        listcol.pack_propagate(False)
        self._build_frame_list(listcol)

        # 左列：预览（成品预览 / 单帧预览共用同一画布）
        prevcol = ttk.Frame(holder)
        prevcol.pack(side="left", fill="both", expand=True)
        self.prev_group = ttk.LabelFrame(
            prevcol, text="成品预览（滚轮缩放 / 拖拽平移）",
            style="Card.TLabelframe")
        self.prev_group.pack(fill="both", expand=True, padx=(6, 0), pady=3)

        bar = ttk.Frame(self.prev_group)
        bar.pack(fill="x", padx=2, pady=(2, 0))
        self.prev_hint_var = tk.StringVar(value="尚无成品；点右侧列表可先看单帧")
        ttk.Label(bar, textvariable=self.prev_hint_var, style="Grp.TLabel").pack(
            side="left")
        self.btn_back_stack = ttk.Button(bar, text="回成品预览", width=10,
                                         command=self._show_stack_preview)
        self.btn_back_stack.pack(side="right")
        self.btn_back_stack.state(["disabled"])

        self.canvas = tk.Canvas(self.prev_group, bg="#0a1424", highlightthickness=0)
        self.canvas.pack(fill="both", expand=True, padx=2, pady=2)
        self.canvas.bind("<MouseWheel>", self._on_wheel)
        self.canvas.bind("<ButtonPress-1>", self._on_press)
        self.canvas.bind("<B1-Motion>", self._on_drag)
        self.canvas.bind("<Configure>", lambda e: self._render())

        # v2.9.5：成品预览参数滑块（亮度 / 白点 / asinh），只重拉伸成品数据
        self._build_pv_sliders(self.prev_group)
        self._sync_pv_state()

        self._reload_frame_list()

    # ---- 成品预览滑块（v2.9.5）---- #
    def _pv_var(self, key):
        """滑块 -> 变量：ev=亮度(EV) / hi=白点分位 / asinh=强度。"""
        return {"ev": self._pv_ev_var, "hi": self._pv_hi_var,
                "asinh": self._pv_asinh_var}[key]

    def _build_pv_sliders(self, parent):
        """成品预览参数滑块：亮度 EV / 白点 / asinh（黑点固定 0.25%，按要求不动）。

        拖动只对「成品 FITS 回读数据」重拉伸，画面即时更新；不写任何 PNG 文件，
        也不改动磁盘上的成品 FITS。
        """
        box = ttk.Frame(parent)
        box.pack(fill="x", padx=2, pady=(2, 0))
        box.columnconfigure(1, weight=1)
        specs = (
            ("ev", "亮度", -3.0, 4.0, lambda v: "%+.1f EV" % v),
            ("hi", "白点", 95.0, 99.99, lambda v: "%.2f%%" % v),
            ("asinh", "asinh", 0.0, 30.0, lambda v: "%.1f" % v),
        )
        for row, (key, text, lo, hi, fmt) in enumerate(specs):
            ttk.Label(box, text=text, style="Grp.TLabel", width=6).grid(
                row=row, column=0, sticky="w")
            var = self._pv_var(key)
            s = ttk.Scale(box, from_=lo, to=hi, orient="horizontal", variable=var,
                          command=lambda _v, k=key: self._on_pv_slider(k))
            s.grid(row=row, column=1, sticky="ew", padx=(2, 4))
            lb = ttk.Label(box, text=fmt(float(var.get())), style="Grp.TLabel",
                           width=8, anchor="e")
            lb.grid(row=row, column=2, sticky="e")
            self.pv_widgets.append(s)
            self.pv_val_lb[key] = (lb, fmt)
        bar2 = ttk.Frame(box)
        bar2.grid(row=len(specs), column=0, columnspan=4, sticky="ew", pady=(4, 0))
        btn_auto = ttk.Button(bar2, text="自动", width=8,
                              command=self._auto_pv_sliders)
        btn_auto.pack(side="left")
        btn_open = ttk.Button(bar2, text="打开 FITS", width=10,
                              command=self._open_fits_preview)
        btn_open.pack(side="left", padx=(4, 0))
        self.pv_widgets.extend([btn_auto, btn_open])
        tk.Label(parent, text="滑块只改屏幕预览（对成品 FITS 现场重拉伸），"
                              "不写 PNG、不改成品；黑点自动＝各通道中位-2.8σ（含边缘暗区）",
                 bg=self._card, fg=self._sub, font=(self._font, 8),
                 justify="left").pack(anchor="w", padx=4, pady=(0, 2))

    def _pv_values(self):
        """当前滑块值（按步长取整）→ (gain, 白点%, asinh, EV, 黑点口径, σ 倍数)。

        v2.10.0：黑点不再用固定分位，改为引擎默认的自动口径（各通道中位 - 2.8σ），
        统计含边缘压框暗区；口径与 σ 倍数直接取引擎 DEFAULTS，界面不开放调整。
        """
        ev = round(float(self._pv_ev_var.get()) / 0.1) * 0.1
        hi = round(float(self._pv_hi_var.get()) / 0.05) * 0.05
        k = round(float(self._pv_asinh_var.get()) / 0.5) * 0.5
        d = ast.DEFAULTS if ast is not None else {}
        lo_mode = str(d.get("png_lo_mode", "auto_sigma"))
        try:
            lo_sigma = float(d.get("png_lo_sigma", 2.8))
        except Exception:
            lo_sigma = 2.8
        return 2.0 ** ev, hi, k, ev, lo_mode, lo_sigma

    def _sync_pv_state(self):
        """没有成品数据可预览时，滑块置灰（避免误以为能调出东西）。"""
        state = "normal" if self._stack_src is not None else "disabled"
        for w in self.pv_widgets:
            try:
                w.configure(state=state)
            except Exception:
                pass

    def _on_pv_slider(self, key):
        """滑块变化：先刷新数值标签，再合并节流后重拉伸（拖动不打满 CPU）。"""
        try:
            lb, fmt = self.pv_val_lb[key]
            lb.configure(text=fmt(float(self._pv_var(key).get())))
        except Exception:
            pass
        self._pv_schedule()

    def _pv_schedule(self):
        """拖动节流：60ms 内的连续回调只保留最后一次。"""
        if self._stack_src is None or ast is None:
            return
        if self._pv_job is not None:
            try:
                self.frame.after_cancel(self._pv_job)
            except Exception:
                pass
        try:
            self._pv_job = self.frame.after(60, self._pv_refresh_now)
        except Exception:
            self._pv_job = None

    def _pv_refresh_now(self):
        """按当前滑块参数，从成品数据现场重拉伸出预览图（纯内存，不写盘）。"""
        if self._pv_job is not None:
            try:
                self.frame.after_cancel(self._pv_job)
            except Exception:
                pass
            self._pv_job = None
        src = self._stack_src
        if src is None or ast is None:
            return
        gain, hi, k, ev, lo_mode, lo_sigma = self._pv_values()
        try:
            img8 = ast.stretch_to_8bit(src, 0.25, hi, k, neutralize=True, gain=gain,
                                       lo_mode=lo_mode, lo_sigma=lo_sigma)
            arr = img8
            pil = Image.fromarray(arr if getattr(arr, "ndim", 2) == 2
                                  else arr[:, :, :3])
        except Exception as exc:
            self._append_log("成品预览重拉伸失败：%s: %s" % (type(exc).__name__, exc))
            self._stack_src = None
            self._sync_pv_state()
            return
        self._stack_pil = pil
        if self._preview_mode == "stack":
            self._preview_pil = pil
            self._render()
        try:
            self.prev_hint_var.set(
                "成品预览 ｜ %s ｜ 白点 %.2f%% ｜ 黑点 自动(中位-%.1fσ) ｜ 亮度 %+.1fEV ｜ asinh %.1f"
                % (self._stack_src_note or "成品数据", hi, lo_sigma, ev, k))
            if self._preview_mode == "stack":
                self.btn_back_stack.state(["disabled"])
        except Exception:
            pass

    def _auto_pv_sliders(self):
        """「自动」：一键回到方案 D 默认口径（黑点自动中位-2.8σ / 白点 99.0% /
        asinh 10 / 亮度 0EV），随后按该口径重拉伸一次。"""
        d = ast.DEFAULTS if ast is not None else {}
        self._pv_ev_var.set(0.0)
        try:
            self._pv_hi_var.set(float(d.get("png_hi_pct", 99.0)))
            self._pv_asinh_var.set(float(d.get("png_asinh", 10.0)))
        except Exception:
            self._pv_hi_var.set(99.0)
            self._pv_asinh_var.set(10.0)
        for key in ("ev", "hi", "asinh"):
            self._on_pv_slider(key)
        self._pv_schedule()

    def _open_fits_preview(self):
        """「打开 FITS」：选磁盘上任意成品 FITS，载入成品预览区现场拉伸显示。

        只读文件：读到数组后按最长边 1800px 降采样，交给与成品预览同一套滑块口径
        （黑点自动 / 白点 / asinh / 亮度），不写盘、不改原文件。
        """
        if ast is None:
            messagebox.showwarning("打开 FITS", "astro_stack 引擎不可用，无法预览。")
            return
        init = (self.out_dir_var.get().strip() or self.src_dir_var.get().strip() or "")
        try:
            path = filedialog.askopenfilename(
                title="打开成品 FITS 预览",
                initialdir=init or None,
                filetypes=[("FITS 成品", "*.fits *.fit *.fts"),
                           ("所有文件", "*.*")])
        except Exception:
            path = ""
        if not path:
            return
        try:
            hwc = ast.read_stack_hwc(path)
            src = ast.downsample_hwc(hwc, 1800)
            sc = int(max(1, round(float(max(hwc.shape[0], hwc.shape[1])) /
                                  float(max(src.shape[0], src.shape[1])))))
        except Exception as exc:
            self._append_log("打开 FITS 失败：%s: %s" % (type(exc).__name__, exc))
            messagebox.showerror("打开 FITS", "读取失败：%s: %s"
                                 % (type(exc).__name__, exc))
            return
        self._stack_src = src
        self._stack_src_note = "%s%s" % (os.path.basename(path),
                                         "（1/%d 降采样）" % sc if sc > 1 else "")
        self._preview_mode = "stack"
        self._zoom = 1.0
        self._sync_pv_state()
        self._pv_refresh_now()
        self._append_log("已载入成品预览：%s" % path)

    def _build_frame_list(self, holder):
        """右列帧列表：逐帧显示星点数 / 星点质量（FWHM）/ 判定。"""
        lf = ttk.LabelFrame(holder, text="帧列表（单击预览 / 双击设参考帧）",
                            style="Card.TLabelframe")
        lf.pack(fill="both", expand=True)
        cols = (("idx", "#", 34), ("name", "文件名", 114), ("stars", "星点数", 56),
                ("fwhm", "FWHM", 64), ("verdict", "判定", 44))
        box = ttk.Frame(lf)
        box.pack(fill="both", expand=True, padx=2, pady=2)
        self.frame_list = ttk.Treeview(box, columns=[c[0] for c in cols],
                                       show="headings", selectmode="browse")
        for key, title, w in cols:
            self.frame_list.heading(key, text=title)
            self.frame_list.column(key, width=w, minwidth=w,
                                   anchor=("w" if key == "name" else "center"),
                                   stretch=(key == "name"))
        vsb = ttk.Scrollbar(box, orient="vertical", command=self.frame_list.yview)
        self.frame_list.configure(yscrollcommand=vsb.set)
        self.frame_list.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")
        self.frame_list.tag_configure("ok", foreground="#7ee787")
        self.frame_list.tag_configure("bad", foreground="#8b98ab")
        self.frame_list.tag_configure("ref", background="#1d3a5c")
        self.frame_list.bind("<<TreeviewSelect>>", self._on_list_select)
        self.frame_list.bind("<Double-1>", self._on_list_double)

        self.list_info_var = tk.StringVar(value="")
        ttk.Label(lf, textvariable=self.list_info_var, style="Grp.TLabel",
                  wraplength=300, justify="left").pack(anchor="w", padx=4, pady=(0, 3))

    # ================================================================== #
    # 联动状态
    # ================================================================== #
    def _sync_src_state(self):
        need_dir = self.src_var.get() == SRC_DIR
        state = "normal" if need_dir else "disabled"
        try:
            self.src_dir_entry.configure(state=state)
            self.btn_src_dir.configure(state=state)
        except Exception:
            pass
        if not self._running:
            self._refresh_src_info()

    def _sync_seg_state(self):
        """段号只在「指定段号」时可填；「不分段」时门限也无意义，一并禁用。"""
        try:
            seg = self.seg_var.get()
            self.segno_box.configure(state="normal" if seg == SEG_ONE else "disabled")
            self.segminf_box.configure(state="disabled" if seg == SEG_OFF else "normal")
        except Exception:
            pass

    def _sync_ref_state(self):
        """手动参考帧输入框：只有「手动指定」时可填；顺带刷新列表里的参考帧高亮。"""
        try:
            mode = REF_ITEM.get(self.ref_var.get(), "best")
            self.ref_frame_box.configure(
                state="normal" if mode == "manual" else "disabled")
        except Exception:
            pass
        self._mark_ref_row()

    def _sync_canvas_state(self):
        try:
            need = CANVAS_ITEM.get(self.canvas_var.get(), "min") == "max"
            self.mincover_box.configure(state="normal" if need else "disabled")
        except Exception:
            pass

    def _on_astrgy_changed(self):
        """对齐档位切换（v2.12.0）：刷新性能提示行，说明并行档位是否作用于对齐阶段。"""
        try:
            self.perf_lb.configure(
                text=self._perf_hint() or "本机性能探测不可用，将按档位默认值执行"
                                          "（均衡=物理核-1）")
        except Exception:
            pass

    def _sync_out_state(self):
        state = "normal" if self.out_custom_var.get() else "disabled"
        try:
            self.out_entry.configure(state=state)
            self.btn_out_dir.configure(state=state)
        except Exception:
            pass

    def _sync_proc_state(self):
        """过程文件联动（v2.9.4）：

        勾了「运行结束后清理过程文件」时，「对齐报告 CSV」写完就会被删、没有意义，
        因此置灰并取消勾选；取消清理后恢复可勾选。过程文件目录留空＝默认落
        「源帧文件夹\\process_files」，无需置灰（填与不填都合法）。
        """
        clean = bool(self.clean_proc_var.get())
        try:
            if clean and self.save_rep_var.get():
                self.save_rep_var.set(False)
            self.chk_save_rep.configure(state="disabled" if clean else "normal")
        except Exception:
            pass

    def _on_tab(self, _evt=None):
        try:
            cur = self.notebook.index("current")
        except Exception:
            return
        if cur == 1:                      # 切到本页时刷新帧统计
            self._refresh_src_info()

    def _pick_src_dir(self):
        path = filedialog.askdirectory(title="选择亮场目录", parent=self.app.root)
        if path:
            self.src_dir_var.set(path)
            self._refresh_src_info()

    def _pick_out_dir(self):
        path = filedialog.askdirectory(title="选择输出目录", parent=self.app.root)
        if path:
            self.out_dir_var.set(path)

    def _pick_proc_dir(self):
        """选过程文件目录；选完若与「源帧文件夹」默认值相同，则等价于恢复默认。"""
        path = filedialog.askdirectory(title="选择过程文件目录", parent=self.app.root)
        if path:
            self.proc_dir_var.set(path)

    def _reset_proc_dir(self):
        """清空＝回默认：源帧文件夹\\process_files"""
        self.proc_dir_var.set("")

    # ================================================================== #
    # 帧收集
    # ================================================================== #
    def _ok_frames(self):
        rows = getattr(self.app, "rows", None) or []
        out = []
        for r in rows:
            try:
                if r.get("verdict") == "OK" and r.get("path"):
                    out.append(r["path"])
            except Exception:
                continue
        return out

    def _all_frames(self):
        try:
            # quiet=True：仅取列表，静默返回，避免在布局/刷新阶段弹出模态框
            files = self.app.collect_files(quiet=True)   # 已按「跳过堆栈成品」开关过滤
            return list(files or [])
        except Exception:
            return []

    def _dir_frames(self):
        d = self.src_dir_var.get().strip()
        if not d or not os.path.isdir(d):
            return []
        if ast is not None:
            return ast._collect(d)
        exts = (".fits", ".fit", ".fts", ".tif", ".tiff", ".png", ".jpg", ".jpeg",
                ".cr2", ".nef", ".arw", ".raf", ".dng")
        out = []
        for root, _dirs, names in os.walk(d):
            for nm in sorted(names):
                if nm.lower().endswith(exts):
                    out.append(os.path.join(root, nm))
        return sorted(out)

    def _gather_files(self, quiet=False):
        mode = self.src_var.get()
        if mode == SRC_OK:
            files = self._ok_frames()
            if not files and not quiet:
                messagebox.showwarning(
                    "暂无 OK 帧",
                    "① 页还没有识别结果。请先到「筛选识别」页跑一次识别，\n"
                    "或把帧来源改成「输入目录全部帧」。", parent=self.app.root)
            return files
        if mode == SRC_ALL:
            files = self._all_frames()
            if not files and not quiet:
                messagebox.showwarning("无可用帧", "输入目录里没找到支持的图像文件。",
                                       parent=self.app.root)
            return files
        files = self._dir_frames()
        if not files and not quiet:
            messagebox.showwarning("无可用帧", "指定目录不存在或没有支持的图像文件。",
                                   parent=self.app.root)
        return files

    def _refresh_src_info(self):
        """刷新「可用帧」统计，同时重建右侧帧列表（一次收集，避免重复扫盘）。"""
        mode = self.src_var.get()
        try:
            files = list(self._gather_files(quiet=True))
        except Exception:
            files = []
        if mode == SRC_OK:
            txt = "可用帧：%d（① 页识别 OK 帧）" % len(files)
        elif mode == SRC_ALL:
            txt = "可用帧：%d（输入目录全部帧）" % len(files)
        else:
            txt = "可用帧：%d（指定目录全部帧）" % len(files)
        try:
            self.src_info_var.set(txt)
        except Exception:
            pass
        self._fill_frame_list(files)

    def refresh_source_info(self):
        """供主界面在配置回填完成后调用：静默刷新帧统计文本（不弹任何对话框）。"""
        self._refresh_src_info()

    # ================================================================== #
    # 帧列表（v2.9.0）：单击＝左栏切该帧预览，双击＝设为参考帧
    # ================================================================== #
    @staticmethod
    def _norm_path(path):
        try:
            return os.path.normcase(os.path.abspath(path))
        except Exception:
            return str(path)

    def _row_map(self):
        """① 页识别结果：绝对路径 -> 结果行（含星点数、FWHM、判定）。"""
        out = {}
        for r in (getattr(self.app, "rows", None) or []):
            if not isinstance(r, dict):
                continue
            p = r.get("path")
            if p:
                out[self._norm_path(p)] = r
        return out

    @staticmethod
    def _fmt_num(v, nd):
        if v is None or v == "":
            return "-"
        try:
            f = float(v)
        except (TypeError, ValueError):
            return str(v)
        if nd <= 0:
            return str(int(round(f)))
        return ("%%.%df" % nd) % f

    def _fill_frame_list(self, files):
        tv = getattr(self, "frame_list", None)
        if tv is None:                 # 布局还没走到右栏，稍后 _reload_frame_list 兜底
            return
        self._list_files = list(files or [])
        try:
            tv.delete(*tv.get_children())
        except Exception:
            pass
        rows = self._row_map()
        n_known = 0
        for i, path in enumerate(self._list_files, 1):
            r = rows.get(self._norm_path(path)) or {}
            if r:
                n_known += 1
            verdict = str(r.get("verdict") or "-")
            try:
                tv.insert("", "end", iid=str(i),
                          values=(i, os.path.basename(path),
                                  self._fmt_num(r.get("n_stars"), 0),
                                  self._fmt_num(r.get("mean_fwhm"), 2),
                                  verdict),
                          tags=("ok" if verdict == "OK" else "bad",))
            except Exception:
                continue
        self._mark_ref_row()
        var = getattr(self, "list_info_var", None)
        if var is not None:
            var.set("共 %d 帧（%d 帧带①页星点数据）；FWHM 越小星点越锐，"
                    "序号＝引擎整批 1-based 序号"
                    % (len(self._list_files), n_known))

    def _reload_frame_list(self, files=None):
        if files is None:
            try:
                files = self._gather_files(quiet=True)
            except Exception:
                files = []
        self._fill_frame_list(files)

    def _ref_target_iid(self):
        """按「参考帧」设置解析列表中应高亮的行（仅手动指定时有效）。"""
        rv = getattr(self, "ref_var", None)
        fv = getattr(self, "ref_frame_var", None)
        if rv is None or fv is None:       # 左栏尚未构建完毕
            return None
        spec = (fv.get() or "").strip()
        mode = REF_ITEM.get(rv.get(), "best")
        files = getattr(self, "_list_files", [])
        if mode != "manual" or not spec:
            return None
        if spec.lstrip("#").isdigit():
            idx = int(spec.lstrip("#"))
            return str(idx) if 1 <= idx <= len(files) else None
        low = spec.lower()
        for i, f in enumerate(files, 1):
            if low in os.path.basename(f).lower():
                return str(i)
        return None

    def _mark_ref_row(self):
        tv = getattr(self, "frame_list", None)
        if tv is None:
            return
        target = self._ref_target_iid()
        for i in range(1, len(getattr(self, "_list_files", [])) + 1):
            iid = str(i)
            try:
                vals = tv.item(iid, "values")
                verdict = str(vals[4]) if len(vals) > 4 else "-"
                tags = ["ok" if verdict == "OK" else "bad"]
                if iid == target:
                    tags.append("ref")      # 高亮当前参考帧
                tv.item(iid, tags=tuple(tags))
            except Exception:
                continue
        if target:
            try:
                tv.see(target)
            except Exception:
                pass

    def _on_list_select(self, _evt=None):
        tv = getattr(self, "frame_list", None)
        if tv is None:
            return
        sel = tv.selection()
        if not sel:
            return
        try:
            idx = int(sel[0])
        except Exception:
            return
        self._preview_frame(idx)

    def _on_list_double(self, _evt=None):
        """双击某行＝设为参考帧：自动切「手动指定」并填该帧 1-based 序号。"""
        tv = getattr(self, "frame_list", None)
        if tv is None:
            return
        sel = tv.selection()
        if not sel:
            return
        try:
            idx = int(sel[0])
        except Exception:
            return
        files = getattr(self, "_list_files", [])
        if not (1 <= idx <= len(files)):
            return
        self.ref_var.set(REF_ITEM_R["manual"])
        self.ref_frame_var.set(str(idx))
        self._sync_ref_state()
        self._mark_ref_row()
        self._append_log("参考帧 → 第 %d 帧：%s（已切到「手动指定」）"
                         % (idx, os.path.basename(files[idx - 1])))

    def _preview_frame(self, idx):
        """读单帧并拉伸成 8bit 显示在左栏预览区（只读，不写盘）。"""
        files = getattr(self, "_list_files", [])
        if ast is None or not (1 <= idx <= len(files)):
            return
        path = files[idx - 1]
        try:
            p = ast.default_params()
            res = ast.read_frame_hwc(path, p)
            hwc = res[0] if isinstance(res, tuple) else res
            img8 = ast.stretch_to_8bit(hwc, p["png_lo_pct"], p["png_hi_pct"],
                                       p["png_asinh"], lo_mode=p["png_lo_mode"],
                                       lo_sigma=p["png_lo_sigma"])
            arr = img8
            pil = Image.fromarray(arr if getattr(arr, "ndim", 2) == 2
                                  else arr[:, :, :3])
        except Exception as exc:
            self._append_log("预览第 %d 帧失败：%s: %s"
                             % (idx, type(exc).__name__, exc))
            if self._preview_pil is None:      # 尚无任何预览内容时给出明显提示
                try:
                    self.prev_hint_var.set("第 %d 帧读取失败：%s（详见下方日志）"
                                           % (idx, os.path.basename(path)))
                except Exception:
                    pass
            return
        self._preview_mode = "frame"
        self._preview_pil = pil
        self._zoom = 1.0
        self._render()
        try:
            self.prev_hint_var.set("单帧预览 #%d ｜ %s（双击该行可设为参考帧）"
                                   % (idx, os.path.basename(path)))
            self.btn_back_stack.state(["!disabled"] if self._stack_pil is not None
                                      else ["disabled"])
        except Exception:
            pass

    def _show_stack_preview(self):
        """从单帧预览切回最近一次成品预览。"""
        if self._stack_pil is None:
            return
        self._preview_mode = "stack"
        self._preview_pil = self._stack_pil
        self._zoom = 1.0
        self._render()
        try:
            self.prev_hint_var.set("成品预览（滚轮缩放 / 拖拽平移）")
            self.btn_back_stack.state(["disabled"])
        except Exception:
            pass

    # ---- 左栏参数区滚动（v2.9.0；宽度同步 v2.9.2 修复）---- #
    def _on_scroll_canvas(self, event=None):
        """画布尺寸变化 → 内层 frame 宽度随之撑满画布"""
        try:
            w = event.width if event is not None else self.scroll_cv.winfo_width()
            if w > 1:
                self.scroll_cv.itemconfigure(self._scroll_win, width=w)
            self.scroll_cv.configure(scrollregion=self.scroll_cv.bbox("all"))
        except Exception:
            pass

    def _on_scroll_inner(self, _evt=None):
        try:
            w = self.scroll_cv.winfo_width()
            if w > 1:                      # 画布未映射时宽为 1，此时不可回写，否则永久 1px
                self.scroll_cv.itemconfigure(self._scroll_win, width=w)
            self.scroll_cv.configure(scrollregion=self.scroll_cv.bbox("all"))
        except Exception:
            pass

    def _on_scroll_wheel(self, event):
        try:
            self.scroll_cv.yview_scroll(int(-event.delta / 120), "units")
        except Exception:
            return
        return "break"

    def _bind_wheel_all(self, widget):
        """滚轮绑到滚动区全部后代：Tk 的 MouseWheel 不会冒泡到父容器。"""
        try:
            widget.bind("<MouseWheel>", self._on_scroll_wheel, add="+")
        except Exception:
            pass
        for ch in widget.winfo_children():
            self._bind_wheel_all(ch)

    # ================================================================== #
    # 参数
    # ================================================================== #
    def _perf_hint(self):
        """本机性能自动推荐值（v2.11.0）：只读探测，失败返回空串。

        v2.12.0：尾部追加对齐档位口径说明 —— 只有「并行」对齐时并行档位才作用于对齐阶段。
        """
        if ast is None:
            return ""
        try:
            cores = int(ast.physical_core_count())
            lg = int(ast.logical_core_count())
            mem = ast.available_memory_mb()
            budget = int(ast.auto_mem_budget_mb())
        except Exception:
            return ""
        mem_txt = ("%.1f GB" % (mem / 1024.0)) if mem else "未知"
        txt = ("自动推荐：均衡 %d 进程 ｜ 激进 %d 进程 ｜ 内存预算自动 ≈ %d MB（本机物理核 "
               "%d / 逻辑核 %d，当前可用内存 %s）"
               % (max(1, cores - 1), max(1, lg - 1), budget, cores, lg, mem_txt))
        try:
            if ALIGN_STRGY_ITEM.get(self.astrgy_var.get(), "chain") == "parallel":
                txt += "　｜　对齐模式＝并行（对齐阶段可 %d 进程）" % max(1, cores - 1)
            else:
                txt += ("　｜　对齐模式＝链式（对齐阶段串行，并行档位只作用于星点检测与"
                        "分带叠加）")
        except Exception:
            pass
        return txt

    def _build_params(self):
        if ast is None:
            messagebox.showerror("引擎缺失",
                                 "未找到 astro_stack.py，无法执行对齐堆栈。",
                                 parent=self.app.root)
            return None
        p = ast.default_params()
        p["align_mode"] = ALIGN_ITEM.get(self.align_var.get(), "similarity")
        # 对齐档位（v2.12.0）：链式（默认）/ 并行；缺省与非法值一律回落链式
        p["align_strategy"] = ALIGN_STRGY_ITEM.get(self.astrgy_var.get(), "chain")
        p["stack_mode"] = STACK_ITEM.get(self.stack_var.get(), "kappa")
        try:
            p["kappa"] = float(self.kappa_var.get())
            p["kappa_iters"] = int(float(self.kiter_var.get()))
        except ValueError:
            messagebox.showerror("参数错误", "Kappa 倍数 / 迭代轮数必须是数字。",
                                 parent=self.app.root)
            return None

        # 参考帧（③ 叠加策略）：星点最多 / 覆盖优先 / 首帧 / 中间帧 / 手动指定
        # 手动填整批 1-based 序号（如 37）或文件名片段；允许指向不参与叠加的帧作锚点。
        p["ref_mode"] = REF_ITEM.get(self.ref_var.get(), "best")
        p["ref_frame"] = self.ref_frame_var.get().strip()
        if p["ref_mode"] == "manual" and not p["ref_frame"]:
            messagebox.showerror(
                "参数错误",
                "参考帧选了「手动指定」，请填整批序号（如 37）或文件名片段。",
                parent=self.app.root)
            return None

        # 分段（③ 叠加策略）
        # · SEG_ALL（逐段全部输出）由 run_stack_all_segments 内部逐段处理，这里传
        #   "largest"（=启用分段），段号由引擎逐段显式下发；
        # · SEG_OFF（不分段）走 segment_mode="off"：全部帧对同一参考帧一起叠加，
        #   段号与段内交集门限均不参与。
        seg = self.seg_var.get()
        if seg == SEG_OFF:
            p["segment_mode"] = "off"
            p["seg_index"] = 0
        elif seg == SEG_ONE:
            try:
                p["seg_index"] = int(float(self.segno_var.get()))
            except ValueError:
                p["seg_index"] = 1
            p["segment_mode"] = "largest"
        else:
            p["seg_index"] = 0
            p["segment_mode"] = "largest"

        # 画幅策略（最小化=公共交集 / 最大化=并集）
        p["canvas_mode"] = CANVAS_ITEM.get(self.canvas_var.get(), "min")
        try:
            p["min_cover"] = max(1, int(float(self.mincover_var.get())))
        except ValueError:
            self.mincover_var.set("1")
            p["min_cover"] = 1
        # 段内交集门限（0=关闭；0.5=段内公共交集不足原图一半就切开）
        # 不分段模式下该门限不参与计算，直接传 0，避免 FITS 头里留下误导值
        if seg == SEG_OFF:
            p["seg_min_frac"] = 0.0
        else:
            try:
                frac = float(self.segminf_var.get())
                if not (0.0 <= frac <= 0.95):
                    raise ValueError
                p["seg_min_frac"] = frac
            except ValueError:
                messagebox.showerror(
                    "参数错误",
                    "段内交集门限需填 0~0.95 之间的数字（0 = 关闭该约束）。",
                    parent=self.app.root)
                return None

        # 输出：默认空 => 引擎写到源帧所在文件夹
        if self.out_custom_var.get():
            d = self.out_dir_var.get().strip()
            if not d:
                messagebox.showwarning("输出目录为空",
                                       "勾了自定义输出目录但没填路径。", parent=self.app.root)
                return None
            p["out_dir"] = d
        else:
            p["out_dir"] = ""

        p["save_fits"] = bool(self.save_fits_var.get())
        p["save_png"] = bool(self.save_png_var.get())
        p["save_report"] = bool(self.save_rep_var.get())
        # 性能自适应（v2.11.0）：并行档位 / GPU 旁路 / 内存预算（0=引擎按本机可用内存自动推算）
        p["parallel_level"] = PAR_ITEM.get(self.par_var.get(), "balanced")
        p["parallel_workers"] = 0            # 0=按档位自动（引擎口径：均衡=物理核-1）
        p["gpu_accel"] = GPU_ITEM.get(self.gpu_var.get(), "auto")
        p["mem_budget_mb"] = 0               # 0=自动（预留 2GB、取可用 60%，夹到 64..8192）
        # 过程文件（v2.9.4）：留空 = 源帧文件夹\process_files；勾清理 = 整批跑完自动删
        p["process_dir"] = self.proc_dir_var.get().strip()
        p["clean_process"] = bool(self.clean_proc_var.get())
        if p["clean_process"]:
            p["save_report"] = False        # 写完即删，不给引擎留无效报告
        if not p["save_fits"] and not p["save_png"] and not p["save_report"]:
            if not messagebox.askyesno(
                    "不写任何文件",
                    "三个输出都未勾选，堆栈结果将只显示在界面里、不落盘。\n是否继续？",
                    parent=self.app.root):
                return None
        return p

    # ================================================================== #
    # 运行
    # ================================================================== #
    def start(self):
        if self._running:
            return
        if ast is None:
            messagebox.showerror("引擎缺失", "未找到 astro_stack.py，无法执行对齐堆栈。",
                                 parent=self.app.root)
            return
        files = self._gather_files()
        if not files:
            return
        p = self._build_params()
        if p is None:
            return

        self._running = True
        self._stop = False
        self._results = []
        self._preview_pil = None
        self._preview_mode = "stack"
        self._zoom = 1.0
        try:
            self.prev_hint_var.set("堆栈进行中…完成后在此预览")
            self.btn_back_stack.state(["disabled"])
        except Exception:
            pass
        self.canvas.delete("all")
        self._clear_log()
        self.prog.configure(value=0, maximum=max(1, len(files)))
        self.ptext.set("准备中…")
        # v2.10.1：提前点明「分带 ≠ 帧数」，避免堆栈阶段出现两组计数时被误读
        self._append_log("共 %d 帧，开始对齐堆栈（大画幅会按内存预算自动分带，带数与帧数无关）"
                         % len(files))
        self._append_log("输出位置：%s" % (p["out_dir"] or "源帧所在文件夹（不新建子目录）"))
        self._append_log("过程文件位置：%s" % (
            p["process_dir"] or "源帧所在文件夹\\process_files（默认）"))
        if p.get("clean_process"):
            self._append_log("过程文件：运行结束后自动清理（成品 FITS / PNG 保留）")
        try:
            self.btn_run.state(["disabled"])
            self.btn_stop.state(["!disabled"])
            self.app.status_var.set("堆栈中…")
        except Exception:
            pass
        self._save_config()

        # 分段模式在主线程读好后再交给工作线程（工作线程禁止访问 Tk 变量）
        seg_all = (self.seg_var.get() == SEG_ALL)
        threading.Thread(target=self._worker, args=(files, p, seg_all),
                         daemon=True).start()
        self._pump()          # 启动主线程消息轮询

    def stop(self):
        if self._running:
            self._stop = True
            self.ptext.set("正在中止…（等当前帧处理完）")

    def _worker(self, files, p, seg_all=False):
        """工作线程：只跑引擎，所有 UI 更新一律经队列回主线程，不触碰 Tk。"""

        def log(msg):
            self._q.put(("log", str(msg)))

        def on_step(kind, i, total, text=""):
            self._q.put(("step", kind, i, total, text))

        def stop_flag():
            return self._stop

        try:
            if seg_all:
                results = ast.run_stack_all_segments(files, p, on_step=on_step,
                                                     stop_flag=stop_flag, log=log)
            else:
                results = [ast.run_stack(files, p, on_step=on_step,
                                         stop_flag=stop_flag, log=log)]
        except Exception as exc:
            self._q.put(("error", "%s: %s" % (type(exc).__name__, exc),
                         traceback.format_exc()))
            return
        self._q.put(("done", results))

    def _pump(self):
        """主线程轮询队列并刷新界面（工作线程不得直接操作 Tk）。"""
        try:
            while True:
                msg = self._q.get_nowait()
                kind = msg[0]
                if kind == "log":
                    self._append_log(msg[1])
                elif kind == "step":
                    self._on_step_ui(msg[1], msg[2], msg[3], msg[4])
                elif kind == "error":
                    self._on_error(msg[1], msg[2])
                elif kind == "done":
                    self._on_done(msg[1])
        except queue.Empty:
            pass
        if self._running:
            try:
                self.app.root.after(100, self._pump)
            except Exception:
                pass

    def _on_step_ui(self, kind, i, total, text):
        names = {"load": "加载", "align": "对齐", "stack": "堆栈", "out": "输出"}
        nm = names.get(kind, str(kind))
        if total:
            try:
                self.prog.configure(maximum=max(1, int(total)), value=int(i))
            except Exception:
                pass
        # v2.10.1：堆栈阶段的 text 已自带「参与叠加 N 帧 ｜ 内存分带 x/y」两个维度，
        # 而进度条的 i/total 只是分带进度；再前置「堆栈 i/total」会让同一行出现两组
        # 计数，带数又容易被当成帧位（639 帧 / 240 带的历史误读点），故直接显示 text。
        if kind == "stack" and text:
            self.ptext.set(text)
        else:
            self.ptext.set("%s %d/%d %s" % (nm, i, total, text or ""))

    def _on_error(self, msg, tb):
        self._running = False
        self._append_log("堆栈失败：%s" % msg)
        try:
            self.btn_run.state(["!disabled"])
            self.btn_stop.state(["disabled"])
            self.app.status_var.set("堆栈失败")
        except Exception:
            pass
        self.ptext.set("失败：%s" % msg)
        messagebox.showerror("堆栈失败", msg, parent=self.app.root)

    def _on_done(self, results):
        self._running = False
        self._results = results or []
        try:
            self.btn_run.state(["!disabled"])
            self.btn_stop.state(["disabled"])
        except Exception:
            pass

        ok = [r for r in self._results if r and r.get("ok")]
        stopped = any(r and r.get("stopped") for r in self._results)
        for r in self._results:
            if not r:
                continue
            if r.get("ok"):
                n_seg_r = int(r.get("n_seg", 1) or 1)
                seg_prefix = ("第 %d/%d 段 ｜ " % (r.get("seg_no", 1), n_seg_r)
                              if n_seg_r > 1 else "")
                self._append_log("✔ %s%s"
                                 % (seg_prefix,
                                    os.path.basename(r.get("out_fits") or r.get("out_png")
                                                     or r.get("out_reg") or "?")))
                # v2.10.1：完成摘要补齐显示口径 —— 参与帧数 / 剔除帧数 / 内存分带数 /
                # 成品画幅四项一次给全（此前只给「%d 帧」，分带数无处体现，容易被误读）
                shape = tuple(r.get("shape") or (0, 0))          # (H, W)
                try:
                    _w, _h = int(shape[1]), int(shape[0])
                except Exception:
                    _w = _h = 0
                _n_used = int(r.get("used", 0) or 0)
                _n_drop = int(r.get("n_dropped", 0) or 0)
                _n_drop_a = int(r.get("n_drop_align", 0) or 0)
                _n_drop_r = int(r.get("n_drop_read", 0) or 0)
                _n_kept = int(r.get("n_drop_kept", 0) or 0)
                _n_bands = int(r.get("bands", 0) or 0)
                _n_lf = int(r.get("n_load_fail", 0) or 0)
                self._append_log("  参与叠加 %d 帧 ｜ 剔除 %d 帧 ｜ 分带 %s ｜ 画幅 %d×%d"
                                 % (_n_used, _n_drop,
                                    ("%d" % _n_bands) if _n_bands else "-", _w, _h))
                if _n_drop:
                    self._append_log("  剔除原因：对齐失败 %d 帧 ｜ 读取失败 %d 帧"
                                     % (_n_drop_a, _n_drop_r))
                elif _n_kept:
                    self._append_log("  对齐失败 %d 帧已按原位参与堆栈（未剔除）" % _n_kept)
                if _n_lf > _n_drop_r:
                    self._append_log("  另有 %d 帧读取失败但不属本段（未参与本次叠加）"
                                     % (_n_lf - _n_drop_r))
                if r.get("out_fits"):
                    self._append_log("  成品：%s" % r["out_fits"])
                # load_fail 是「读取失败帧」的列表，不能直接塞进 %d（历史崩溃点）
                n_lf = len(r.get("load_fail") or [])
                # v2.12.0：把本次实际生效的对齐档位写进摘要（链式串行 / 并行 N 进程）
                _as = str(r.get("align_strategy") or "chain")
                _aw = int(r.get("align_workers", 1) or 1)
                self._append_log("  对齐档位：%s"
                                 % (("并行（%d 进程）" % _aw) if _as == "parallel"
                                    else "链式（串行）"))
                rmode = r.get("ref_mode") or ""
                rmode_txt = REF_ITEM_R.get(rmode, rmode)
                self._append_log("  参考帧 %s%s ｜ 耗时 %.1fs%s"
                                 % (r.get("ref", "?"),
                                    ("（%s）" % rmode_txt) if rmode_txt else "",
                                    r.get("elapsed", 0.0),
                                    " ｜ 读取失败 %d 帧（全批）" % n_lf if n_lf else ""))
            else:
                self._append_log("✘ 未出图：%s" % (r.get("error") or "未知原因"))

        if not ok:
            self.ptext.set("未生成堆栈成品")
            try:
                self.app.status_var.set("堆栈未完成")
            except Exception:
                pass
            return

        if stopped:
            self._append_log("已中止：已完成 %d 段" % len(ok))
        # v2.9.5：预览第一段成功结果——优先用「成品 FITS 回读」的数据（滑块可现场
        # 重拉伸）；引擎没回读到时退回内存预览图（此时滑块置灰）。两种都不写盘。
        first = ok[0]
        self._stack_src = first.get("preview_src")
        self._stack_src_note = ""
        if self._stack_src is not None:
            sc = int(first.get("preview_src_scale") or 1)
            self._stack_src_note = "%s%s" % (
                os.path.basename(first.get("out_fits") or "成品"),
                "（1/%d 降采样）" % sc if sc > 1 else "")
        self._preview_mode = "stack"
        self._zoom = 1.0
        self._sync_pv_state()
        if self._stack_src is not None:
            self._pv_refresh_now()
        img8 = first.get("preview8")
        if img8 is not None and self._stack_src is None:
            try:
                arr = img8
                if getattr(arr, "ndim", 2) == 2:
                    self._stack_pil = Image.fromarray(arr)
                else:
                    self._stack_pil = Image.fromarray(arr[:, :, :3])
                self._preview_pil = self._stack_pil
                self._render()
                try:
                    self.prev_hint_var.set(
                        "成品预览 ｜ %s"
                        % os.path.basename(first.get("out_fits") or "内存预览（未落盘）"))
                    self.btn_back_stack.state(["disabled"])
                except Exception:
                    pass
            except Exception:
                traceback.print_exc()
        # v2.10.1：完成行同样给全口径（参与 / 剔除 / 段数 / 耗时），不再只报段数
        _tot_used = sum(int(r.get("used", 0) or 0) for r in ok)
        _tot_drop = sum(int(r.get("n_dropped", 0) or 0) for r in ok)
        self.ptext.set("完成：%d 段成品 ｜ 参与叠加 %d 帧 ｜ 剔除 %d 帧 ｜ 总耗时 %.1fs"
                       % (len(ok), _tot_used, _tot_drop,
                          sum(r.get("elapsed", 0.0) for r in ok)))
        try:
            self.app.status_var.set("堆栈完成 %d 段" % len(ok))
        except Exception:
            pass

    # ================================================================== #
    # 预览渲染
    # ================================================================== #
    def _render(self):
        cv = self.canvas
        cv.delete("all")
        if self._preview_pil is None:
            if getattr(self, "_preview_mode", "stack") == "frame":
                hint = "点右侧列表中的某一帧，可在此预览该帧（只读，不写盘）"
            else:
                hint = "堆栈完成后在此预览；也可点右侧列表先看图（均不写盘）"
            cv.create_text(max(80, cv.winfo_width()) // 2 or 300,
                           max(80, cv.winfo_height()) // 2 or 200,
                           text=hint, fill="#5a7396")
            return
        cw = max(80, cv.winfo_width())
        ch = max(80, cv.winfo_height())
        base = min(cw / self._preview_pil.width, ch / self._preview_pil.height)
        z = max(0.02, base * self._zoom)
        nw = max(1, int(self._preview_pil.width * z))
        nh = max(1, int(self._preview_pil.height * z))
        resample = Image.LANCZOS if z < 1 else Image.NEAREST
        disp = self._preview_pil.resize((nw, nh), resample)
        self._photo = ImageTk.PhotoImage(disp)
        self._origin = ((cw - nw) // 2, (ch - nh) // 2)
        cv.create_image(self._origin[0], self._origin[1], anchor="nw", image=self._photo)

    def _on_wheel(self, event):
        self._zoom *= 1.25 if event.delta > 0 else 0.8
        self._zoom = max(0.05, min(40.0, self._zoom))
        self._render()

    def _on_press(self, event):
        self._drag = (event.x, event.y)

    def _on_drag(self, event):
        if self._preview_pil is None or getattr(self, "_origin", None) is None:
            return
        dx = event.x - self._drag[0]
        dy = event.y - self._drag[1]
        self._drag = (event.x, event.y)
        self.canvas.move("all", dx, dy)
        self._origin = (self._origin[0] + dx, self._origin[1] + dy)

    # ================================================================== #
    # 日志
    # ================================================================== #
    def _append_log(self, msg):
        try:
            self.log_text.configure(state="normal")
            self.log_text.insert("end", msg + "\n")
            self.log_text.see("end")
            self.log_text.configure(state="disabled")
        except Exception:
            pass

    def _clear_log(self):
        try:
            self.log_text.configure(state="normal")
            self.log_text.delete("1.0", "end")
            self.log_text.configure(state="disabled")
        except Exception:
            pass

    # ================================================================== #
    # 配置读写（与主界面共用一个 config.json，存 "stack" 节）
    # ================================================================== #
    def collect_config(self):
        try:
            seg_no = int(float(self.segno_var.get()))
        except Exception:
            seg_no = 1
        return {
            "src_mode": self.src_var.get(),
            "src_dir": self.src_dir_var.get().strip(),
            "align": ALIGN_ITEM.get(self.align_var.get(), "similarity"),
            # v2.12.0 对齐档位：chain=链式（默认）/ parallel=对齐全并行
            "align_strategy": ALIGN_STRGY_ITEM.get(self.astrgy_var.get(), "chain"),
            "stack": STACK_ITEM.get(self.stack_var.get(), "kappa"),
            "ref": REF_ITEM.get(self.ref_var.get(), "best"),
            "ref_frame": self.ref_frame_var.get().strip(),
            "kappa": self.kappa_var.get().strip(),
            "kappa_iters": self.kiter_var.get().strip(),
            "seg": self.seg_var.get(),
            "seg_no": max(1, min(999, seg_no)),
            "seg_min_frac": self.segminf_var.get().strip(),
            "canvas": self.canvas_var.get(),
            "min_cover": self.mincover_var.get().strip(),
            # v2.11.0 性能自适应：并行档位 / GPU 旁路（内存预算恒为自动，不入配置）
            "parallel": self.par_var.get(),
            "gpu": self.gpu_var.get(),
            "out_custom": bool(self.out_custom_var.get()),
            "out_dir": self.out_dir_var.get().strip(),
            "save_fits": bool(self.save_fits_var.get()),
            "save_png": bool(self.save_png_var.get()),
            "save_report": bool(self.save_rep_var.get()),
            "process_dir": self.proc_dir_var.get().strip(),
            "clean_process": bool(self.clean_proc_var.get()),
            # v2.9.5：成品预览滑块口径（下次启动沿用；只影响屏幕预览，不写盘）
            "pv_ev": round(float(self._pv_ev_var.get()), 2),
            "pv_hi": round(float(self._pv_hi_var.get()), 3),
            "pv_asinh": round(float(self._pv_asinh_var.get()), 2),
        }

    def apply_config(self, d):
        if not isinstance(d, dict):
            return
        try:
            v = d.get("src_mode")
            if v in (SRC_OK, SRC_ALL, SRC_DIR):
                self.src_var.set(v)
            v = d.get("src_dir")
            if isinstance(v, str):
                self.src_dir_var.set(v)
            v = d.get("align")
            if v in ALIGN_ITEM_R:
                self.align_var.set(ALIGN_ITEM_R[v])
            # v2.12.0 对齐档位：回填后同步性能提示行（老配置无此键 → 保持默认链式）
            v = d.get("align_strategy")
            if v in ALIGN_STRGY_ITEM_R:
                self.astrgy_var.set(ALIGN_STRGY_ITEM_R[v])
                self._on_astrgy_changed()
            v = d.get("stack")
            if v in STACK_ITEM_R:
                self.stack_var.set(STACK_ITEM_R[v])
            v = d.get("ref")
            if v in REF_ITEM_R:
                self.ref_var.set(REF_ITEM_R[v])
            v = d.get("ref_frame")
            if isinstance(v, str):
                self.ref_frame_var.set(v)
            v = d.get("kappa")
            if isinstance(v, str) and v.strip():
                self.kappa_var.set(v)
            v = d.get("kappa_iters")
            if isinstance(v, str) and v.strip():
                self.kiter_var.set(v)
            v = d.get("seg")
            if v in SEG_VALUES:
                self.seg_var.set(v)
            v = d.get("seg_no")
            if isinstance(v, int) and v > 0:
                self.segno_var.set(str(v))
            v = d.get("seg_min_frac")
            if isinstance(v, str) and v.strip():
                try:
                    if 0.0 <= float(v) <= 0.95:
                        self.segminf_var.set(v.strip())
                except ValueError:
                    pass
            v = d.get("canvas")
            if v in CANVAS_ITEM:
                self.canvas_var.set(v)
            v = d.get("min_cover")
            if isinstance(v, str) and v.strip():
                try:
                    if int(float(v)) >= 1:
                        self.mincover_var.set(v.strip())
                except ValueError:
                    pass
            # v2.11.0 性能自适应：并行档位 / GPU 旁路（非法值忽略，回落到默认）
            v = d.get("parallel")
            if v in PAR_ITEM_R:
                self.par_var.set(PAR_ITEM_R[v])
            v = d.get("gpu")
            if v in GPU_ITEM_R:
                self.gpu_var.set(GPU_ITEM_R[v])
            v = d.get("out_custom")
            if isinstance(v, bool):
                self.out_custom_var.set(v)
            v = d.get("out_dir")
            if isinstance(v, str):
                self.out_dir_var.set(v)
            for key, var in (("save_fits", self.save_fits_var),
                             ("save_png", self.save_png_var),
                             ("save_report", self.save_rep_var)):
                v = d.get(key)
                if isinstance(v, bool):
                    var.set(v)
            v = d.get("process_dir")
            if isinstance(v, str):
                self.proc_dir_var.set(v)
            v = d.get("clean_process")
            if isinstance(v, bool):
                self.clean_proc_var.set(v)
            # v2.9.5：成品预览滑块回填（越界的值一律忽略，保住可用区间）
            for key, var, lo, hi in (("pv_ev", self._pv_ev_var, -3.0, 4.0),
                                     ("pv_hi", self._pv_hi_var, 95.0, 99.99),
                                     ("pv_asinh", self._pv_asinh_var, 0.0, 30.0)):
                v = d.get(key)
                if isinstance(v, (int, float)) and lo <= float(v) <= hi:
                    var.set(float(v))
        except Exception:
            traceback.print_exc()
        self._sync_src_state()
        self._sync_seg_state()
        self._sync_ref_state()
        self._sync_canvas_state()
        self._sync_out_state()
        self._sync_proc_state()
        for key in ("ev", "hi", "asinh"):      # v2.9.5：同步滑块数值标签
            self._on_pv_slider(key)
        self._reload_frame_list()      # v2.9.0：配置回填后刷新帧列表与参考帧高亮

    def _save_config(self):
        """把本页设置并回主界面的配置写盘（不覆盖其它节）"""
        try:
            self.app._save_config()
        except Exception:
            traceback.print_exc()
