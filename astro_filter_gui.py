#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
AstroImageFilter GUI —— 天文摄影照片识别工具（可视化界面）
============================================================
基于 astro_image_filter 的图形化操作界面：
    - 选择输入目录 / 单张图片
    - 可视化调节全部识别阈值参数（按类别分组）
    - 批量识别（后台线程，进度实时显示）
    - 结果表格（每帧全部指标 + 识别结果，斑马纹）
    - 点击表格行预览该帧：灰度拉伸显示 + 星点标记（绿=正常，红=拉线）

依赖：numpy, opencv-python, pillow（tkinter 为 Python 自带）
用法：python astro_filter_gui.py
平台：Windows / macOS / Linux 通用（配置目录与界面字体按平台自动适配）

macOS 使用：见同目录《macOS 使用说明.md》。双击「启动_GUI.command」即可运行；
            如需生成 AstroImageFilter.app，在 Mac 上执行 ./build_mac.sh

界面修订记录：
    v2.10.1 2026-09-24  「① 筛选识别」页左栏的「控制」区（开始识别 / 暂停识别 /
                        停止识别 / 并行进程 / 跳过堆栈成品 / 恢复默认参数）从滚动区
                        移出、钉在左栏底部，不随参数滚动；参数区（任务设置 + 识别
                        参数 + 图例）仍可独立垂直滚动。修复窗口高度不足时控制按钮被
                        挤出可视区（实测 btn_run 落在 y=1454、而窗口高仅 1017）的
                        问题；做法与「② 对齐堆栈」页运行区（runbar）钉底一致。
                        纯界面布局改动，识别算法与判定逻辑零改动。
"""

import os
import sys
import math
import traceback
import threading
import json
import re
import datetime
import time
import multiprocessing
import subprocess
import unicodedata

import numpy as np
import cv2

# 优先使用同目录/已安装的识别引擎
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import astro_image_filter as af

try:                      # 对齐堆栈页面（缺失时不影响筛选识别功能）
    import stack_page
except Exception:         # pragma: no cover
    stack_page = None

import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from PIL import Image, ImageTk

# ---------------------------------------------------------------- #
# 配色常量
# ---------------------------------------------------------------- #
C_BG         = "#0d1a2d"   # 窗口背景（深蓝黑）
C_CARD       = "#13233c"   # 卡片背景（深蓝）
C_BORDER     = "#24405f"   # 卡片边框（蓝灰）
C_BRAND      = "#3d8bfd"   # 品牌亮蓝
C_BRAND_DK   = "#2b6fd4"   # 品牌深蓝
C_HEADER_BG  = "#0a1424"   # 顶部标题栏背景（最深沉）
C_HEADER_TX  = "#eaf2ff"
C_HEADER_SUB = "#7d9cc9"
C_TEXT       = "#dbe7f7"
C_LABEL      = "#a9c1de"
C_GRP_TITLE  = "#6ea8ff"
C_OK_BG      = "#123c26"
C_OK_TX      = "#5fe39a"
C_BAD_BG     = "#3d1520"
C_BAD_TX     = "#ff8f9d"
C_ERR_BG     = "#1c2636"
C_ERR_TX     = "#9aa7b8"
C_ROW_ODD    = "#13233c"
C_ROW_EVEN   = "#182c49"
C_HEAD_ROW   = "#1d3a63"
C_HEAD_TX    = "#eaf2ff"
C_SEL_BG     = "#2b5a9e"
C_STATUS     = "#6ea8ff"
C_INPUT_BG   = "#0f1e36"
C_INPUT_TX   = "#e6eefb"

# ---------------------------------------------------------------- #
# 界面字体：按平台选择（Windows 微软雅黑 / macOS 苹方 / 其它 DejaVu Sans）
#   直接硬编码 "Microsoft YaHei UI" 在 macOS 与 Linux 上无此字体，中文会退化为方框
# ---------------------------------------------------------------- #
UI_FONT = {
    "win32":  "Microsoft YaHei UI",
    "darwin": "PingFang SC",
}.get(sys.platform, "DejaVu Sans")

# ---------------------------------------------------------------- #
# 配置持久化：记住上次的参数与界面状态，下次启动自动恢复
#   - 位置（按平台定位；不写程序目录，避免免安装目录只读或被整包替换时丢失配置）：
#       Windows：%APPDATA%\AstroImageFilter\config.json
#       macOS  ：~/Library/Application Support/AstroImageFilter/config.json
#       其它   ：~/.config/AstroImageFilter/config.json（异常场景回退用户主目录）
#   - 读取：启动时与内置默认值逐项合并，缺失 / 损坏 / 非法项自动回退默认值
#   - 写入：关窗时 + 点击「开始识别」时各写一次，原子写避免半截文件
#   - 删除该文件即可一键回到出厂状态（界面亦有「恢复默认参数」按钮）
# ---------------------------------------------------------------- #
CONFIG_SCHEMA = 1            # 配置结构版本，便于日后迁移
CONFIG_DIRNAME = "AstroImageFilter"
CONFIG_FILENAME = "config.json"


def config_dir():
    """配置目录：按平台定位；环境变量缺失时回退用户主目录下的标准路径"""
    if sys.platform == "darwin":
        base = os.path.join(os.path.expanduser("~"), "Library", "Application Support")
    elif sys.platform == "win32":
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
    else:
        base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(
            os.path.expanduser("~"), ".config")
    if not base:
        base = os.path.expanduser("~")
    return os.path.join(base, CONFIG_DIRNAME)


def config_path():
    return os.path.join(config_dir(), CONFIG_FILENAME)


def load_config():
    """读取配置文件；文件不存在 / 内容损坏 / 类型不符时返回 {}（全走默认值）

    用 utf-8-sig 读取：兼容记事本等编辑器写入的 UTF-8 BOM 头。
    """
    try:
        with open(config_path(), "r", encoding="utf-8-sig") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_config(data):
    """原子写入配置（先写 .tmp 再替换）；失败仅记日志，绝不影响识别主流程"""
    try:
        os.makedirs(config_dir(), exist_ok=True)
        path = config_path()
        tmp = path + ".tmp"
        payload = dict(data)
        payload["schema_version"] = CONFIG_SCHEMA
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
        return True
    except Exception:
        _write_error_log("配置写入失败", sys.exc_info())
        return False


def parse_geometry(geo):
    """解析窗口几何串 'WxH+X+Y'（支持负坐标）-> (w, h, x, y)，解析失败返回 None"""
    if not isinstance(geo, str):
        return None
    m = re.match(r"^(\d+)x(\d+)", geo.strip())
    if not m:
        return None
    w, h = int(m.group(1)), int(m.group(2))
    nums = re.findall(r"-?\d+", geo[m.end():])
    if len(nums) >= 2:
        return w, h, int(nums[0]), int(nums[1])
    return w, h, None, None


# ---------------------------------------------------------------- #
# 跨平台删除：把文件移入系统「回收站 / 废纸篓」（可还原）
#   背景：旧实现只调用 Windows 的 SHFileOperationW，macOS 上 ctypes 没有
#         windll 属性，点击删除会抛 AttributeError 并被 Tk 回调兜底吞掉，
#         表现为「点了没反应」。此处按平台分发，并把失败原因原样带回界面。
#     Windows ：SHFileOperationW(FO_DELETE | FOF_ALLOWUNDO) —— 回收站
#     macOS   ：优先 send2trash（NSFileManager → 废纸篓）；缺失时回退 Finder
#               AppleScript（osascript），同样进废纸篓可还原
#     其它     ：send2trash（Linux 走 freedesktop 回收站）
#   约定：本模块内所有删除函数都不抛异常，统一返回 (ok, 失败原因)；
#         不做任何静默的 chmod / 改属性、不做永久删除。
# ---------------------------------------------------------------- #
TRASH_NAME = {"win32": "回收站", "darwin": "废纸篓"}.get(sys.platform, "回收站")

# SHFileOperationW 返回码（0x7x / 0xBx 为 Windows 的 DE_* 系列）
SHFILE_ERR = {
    0x71: "源与目标是同一个文件",
    0x72: "源与目标的映射关系不合法",
    0x73: "源与目标不在同一目录",
    0x74: "源目录为根目录",
    0x75: "操作被中断",
    0x76: "目标位于源目录树内",
    0x78: "拒绝访问（只读 / 被其他程序占用 / 权限不足）",
    0x79: "路径层级过深",
    0x7A: "目标多于一个",
    0x7C: "文件名无效（含非法字符）",
    0x7D: "目标与源是同一目录树",
    0x7E: "目标中的目录与文件重名",
    0x80: "源与目标类型不匹配",
    0x81: "文件名过长",
    0x85: "文件超过可删除体积上限",
    0x88: "系统内部错误",
    0xB7: "安全性错误（权限不足）",
    0xB8: "未链接错误（卷不支持）",
    0x402: "文件被其他程序占用（共享冲突）",
}


def path_key(path):
    """路径比较键：realpath 归一 + macOS NFD→NFC + Windows 大小写/分隔符归一。

    macOS（APFS/HFS+）与 Windows 均大小写不敏感、且 macOS 文件名可能以 NFD
    形式落盘，界面里的字符串与磁盘上的字符串未必逐字符相同；直接用原字符串
    做集合比较会出现「文件确实删掉了、表格里那行却还在」。
    """
    try:
        p = os.path.realpath(path)
    except Exception:
        p = os.path.abspath(path)
    try:
        p = unicodedata.normalize("NFC", p)
    except Exception:
        pass
    return os.path.normcase(p)


def is_readonly(path):
    """只读检查：Windows 看只读属性位，POSIX 看是否可写（失败视为不可判定）"""
    try:
        if sys.platform == "win32":
            import stat as _stat
            return not (os.stat(path).st_mode & _stat.S_IWRITE)
        return not os.access(path, os.W_OK)
    except Exception:
        return False


def trash_target_ok(path, plat=None):
    """目标位置是否支持「可还原删除」，返回 (是否可用, 位置说明)。

    Windows：仅固定磁盘有回收站；网络位置、U 盘、光驱等由系统直接永久删除，
              调用方必须先告知用户「无法还原」再决定是否继续。
    """
    plat = plat or sys.platform
    if plat == "win32":
        try:
            import ctypes
            drive = os.path.splitdrive(os.path.abspath(path))[0]
            if not drive:
                return False, "UNC 网络路径"
            dtype = ctypes.windll.kernel32.GetDriveTypeW(drive + "\\")
        except Exception:
            return True, ""
        if dtype == 2:
            return False, "可移动磁盘"
        if dtype == 4:
            return False, "网络位置"
        if dtype == 5:
            return False, "光盘"
        if dtype == 6:
            return False, "内存盘"
        return True, ""
    try:
        folder = os.path.dirname(os.path.abspath(path)) or "."
        if not os.access(folder, os.W_OK):
            return False, "所在目录不可写"
    except Exception:
        pass
    return True, ""


def _trash_windows(path):
    """Windows：SHFileOperationW 移入回收站（失败返回系统错误码释义）"""
    import ctypes
    from ctypes import wintypes

    class SHFILEOPSTRUCTW(ctypes.Structure):
        _fields_ = [
            ("hwnd", wintypes.HWND),
            ("wFunc", wintypes.UINT),
            ("pFrom", wintypes.LPCWSTR),
            ("pTo", wintypes.LPCWSTR),
            ("fFlags", ctypes.c_ushort),
            ("fAnyOperationsAborted", wintypes.BOOL),
            ("hNameMappings", ctypes.c_void_p),
            ("lpszProgressTitle", wintypes.LPCWSTR),
        ]

    FO_DELETE = 3
    FOF_SILENT = 0x0004
    FOF_NOCONFIRMATION = 0x0010
    FOF_ALLOWUNDO = 0x0040
    FOF_NOERRORUI = 0x0400

    src = os.path.abspath(path)
    # 超过 MAX_PATH 的路径必须先加 \\?\ 前缀，否则 SHFileOperation 直接失败
    if len(src) >= 260 and not src.startswith("\\\\?\\"):
        src = "\\\\?\\" + src
    op = SHFILEOPSTRUCTW(None, FO_DELETE, src + "\0\0", None,
                         FOF_ALLOWUNDO | FOF_NOCONFIRMATION | FOF_SILENT | FOF_NOERRORUI,
                         False, None, None)
    res = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
    if res == 0 and not op.fAnyOperationsAborted:
        return True, ""
    if op.fAnyOperationsAborted:
        return False, "操作被中断（可能已移入回收站，请确认后再试）"
    return False, "系统回收站接口返回 0x%X —— %s" % (
        res, SHFILE_ERR.get(res, "未知错误码"))


def _trash_macos(path):
    """macOS：send2trash → 废纸篓；未安装 send2trash 时回退 Finder(osascript)"""
    try:
        from send2trash import send2trash as _s2t
    except Exception:
        _s2t = None
    if _s2t is not None:
        try:
            _s2t(path)
            return True, ""
        except Exception as e:
            return False, "移入废纸篓失败：%s" % e
    try:
        esc = path.replace("\\", "\\\\").replace('"', '\\"')
        script = 'tell application "Finder" to delete (POSIX file "%s" as alias)' % esc
        r = subprocess.run(["osascript", "-e", script],
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)
        if r.returncode == 0:
            return True, ""
        err = (r.stderr or b"").decode("utf-8", "replace").strip().splitlines()
        return False, "Finder 删除失败：%s" % (err[-1] if err else "退出码 %d" % r.returncode)
    except Exception as e:
        return False, "无法调用废纸篓（建议执行 pip install send2trash 后重试）：%s" % e


def _trash_generic(path):
    """其它平台：send2trash（Linux 为 freedesktop 回收站）"""
    try:
        from send2trash import send2trash as _s2t
    except Exception:
        return False, "当前系统未安装 send2trash，无法移入回收站（pip install send2trash）"
    try:
        _s2t(path)
        return True, ""
    except Exception as e:
        return False, "移入回收站失败：%s" % e


def send_to_trash(path, plat=None):
    """把单个文件移入回收站 / 废纸篓。返回 (ok: bool, 失败原因: str)，不抛异常。

    plat 参数仅用于测试注入（默认取 sys.platform）。
    """
    plat = plat or sys.platform
    base = os.path.basename(path)
    if not os.path.lexists(path):
        return False, "文件不存在（可能已被外部移动或删除）"
    if os.path.isdir(path):
        return False, "是目录，本工具只删除图片文件"
    if not os.path.isfile(path):
        return False, "不是普通文件（软链接 / 特殊文件），已跳过"
    if plat == "darwin" and base.startswith("."):
        return False, "macOS 隐藏文件（. 或 ._ 开头），已跳过"

    try:
        if plat == "win32":
            ok, why = _trash_windows(path)
        elif plat == "darwin":
            ok, why = _trash_macos(path)
        else:
            ok, why = _trash_generic(path)
    except Exception as e:                       # 任何后端异常都不得穿透到界面
        _write_error_log("删除失败", sys.exc_info())
        return False, "调用系统接口异常：%s" % e

    if not ok and is_readonly(path):
        why += "；该文件为只读属性，本工具不会自动改属性，请去除只读后重试"
    return ok, why



# ---------------------------------------------------------------- #
# 横向滑动开关（自绘 Canvas，替代勾选框）
# ---------------------------------------------------------------- #
class ToggleSwitch(tk.Canvas):
    """横向滑动开关：点击后圆形滑块左右平移，开启=品牌蓝，关闭=暗灰。

    对外接口与 Checkbutton 类似：get() 取值、set(bool) 赋值、var 绑定变量。
    """

    W = 40
    H = 20
    PAD = 3
    STEPS = 6

    def __init__(self, master, value=True, command=None, bg=C_CARD):
        tk.Canvas.__init__(self, master, width=self.W, height=self.H, bg=bg,
                           highlightthickness=0, bd=0, cursor="hand2")
        self.var = tk.BooleanVar(value=bool(value))
        self.command = command
        self._on_color = C_BRAND
        self._off_color = "#3d4d66"
        self._knob_color = "#eaf2ff"
        self._d = float(self.H - 2 * self.PAD)
        self._x_off = self.PAD + self._d / 2.0
        self._x_on = self.W - self.PAD - self._d / 2.0
        self._after_id = None
        # 轨道：圆头胶囊（粗线 + round cap）
        self._track = self.create_line(self.H / 2.0, self.H / 2.0,
                                       self.W - self.H / 2.0, self.H / 2.0,
                                       width=self.H, capstyle="round",
                                       fill=self._off_color)
        self._knob = self.create_oval(0, 0, 0, 0, fill=self._knob_color, outline="")
        self._knob_x = self._x_on if self.var.get() else self._x_off
        self._paint()
        self.bind("<Button-1>", self._on_click)

    def _paint(self):
        r = self._d / 2.0
        cy = self.H / 2.0
        self.coords(self._knob, self._knob_x - r, cy - r, self._knob_x + r, cy + r)
        self.itemconfig(self._track,
                        fill=self._on_color if self.var.get() else self._off_color)

    def _on_click(self, _event=None):
        self.set(not self.var.get(), animate=True, notify=True)

    def get(self):
        return bool(self.var.get())

    def set(self, value, animate=True, notify=False):
        on = bool(value)
        self.var.set(on)
        target = self._x_on if on else self._x_off
        start = self._knob_x
        if self._after_id is not None:
            try:
                self.after_cancel(self._after_id)
            except Exception:
                pass
            self._after_id = None
        self.itemconfig(self._track, fill=self._on_color if on else self._off_color)
        if (not animate) or abs(target - start) < 0.5:
            self._knob_x = target
            self._paint()
            if notify and self.command:
                self.command()
            return

        def step(i=1):
            t = i / float(self.STEPS)
            self._knob_x = start + (target - start) * t
            self._paint()
            if i < self.STEPS:
                self._after_id = self.after(12, step, i + 1)
            else:
                self._after_id = None
                self._knob_x = target
                self._paint()
                if notify and self.command:
                    self.command()

        self._after_id = self.after(12, step, 1)


class AstroFilterGUI:
    def __init__(self, root):
        self.root = root
        root.title("AstroImageFilter - 天文摄影照片识别工具 v%s" % af.__version__)
        root.geometry("1280x840")
        root.minsize(1120, 720)
        root.configure(bg=C_BG)

        self.files = []
        self.rows = []
        self.running = False
        self.paused = False
        self.stop_requested = False
        self.current_photo = None
        self._workers = None          # None = 自动（按物理核数 / 内存自适应）
        self._reserved = 1            # GUI 预留 1 核，保证界面流畅
        self._preview_pil = None
        self._preview_pil_plain = None
        self._preview_pil_marked = None
        self._preview_info = ""
        self._zoom = 1.0
        self._fit_zoom = 1.0
        self._show_marks = True
        self._preview_path = None
        self._ctx_idx = -1
        self._sort_col = None
        self._sort_rev = False

        self._apply_style()
        self._build_layout()
        self._load_defaults()
        # 配置回填完成后再刷新堆栈页帧统计（构造时输入目录尚未恢复，避免显示 0）
        if self._stack_page is not None:
            try:
                self._stack_page.refresh_source_info()
            except Exception:
                pass
        # 关窗时保存配置（参数 / 目录 / 窗口状态），下次启动自动恢复
        root.protocol("WM_DELETE_WINDOW", self.on_close)

    # ------------------------------------------------------------------ #
    # 主题样式
    # ------------------------------------------------------------------ #
    def _apply_style(self):
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure(".", font=(UI_FONT, 10))
        style.configure("TFrame", background=C_BG)
        style.configure("Card.TFrame", background=C_CARD)

        # 卡片容器
        style.configure("Card.TLabelframe", background=C_CARD, bordercolor=C_BORDER,
                        lightcolor=C_BORDER, darkcolor=C_BORDER,
                        relief="solid", borderwidth=1, padding=10)
        style.configure("Card.TLabelframe.Label", background=C_CARD, foreground=C_GRP_TITLE,
                        font=(UI_FONT, 10, "bold"))

        # 标签 / 输入框
        style.configure("TLabel", background=C_BG, foreground=C_TEXT)
        style.configure("Card.TLabel", background=C_CARD, foreground=C_LABEL)
        style.configure("Grp.TLabel", background=C_CARD, foreground=C_LABEL, font=(UI_FONT, 9))
        style.configure("TEntry", fieldbackground=C_INPUT_BG, foreground=C_INPUT_TX,
                        insertcolor=C_INPUT_TX, bordercolor=C_BORDER,
                        lightcolor=C_BORDER, darkcolor=C_BORDER, padding=4)

        # 按钮
        style.configure("TButton", background="#1d3352", foreground=C_TEXT,
                        bordercolor=C_BORDER, lightcolor="#1d3352", darkcolor="#1d3352",
                        padding=(12, 5), relief="flat", focuscolor=C_BRAND)
        style.map("TButton",
                  background=[("pressed", "#152a45"), ("active", "#28476e")])
        style.configure("Accent.TButton", background=C_BRAND, foreground="#ffffff",
                        bordercolor=C_BRAND, lightcolor=C_BRAND, darkcolor=C_BRAND,
                        padding=(18, 6), font=(UI_FONT, 10, "bold"))
        style.map("Accent.TButton",
                  background=[("pressed", C_BRAND_DK), ("active", "#5b9bf5"),
                              ("disabled", "#23466f")],
                  foreground=[("disabled", "#7c9cc4")])

        # 进度条
        style.configure("TProgressbar", background=C_BRAND, troughcolor="#1c304f",
                        bordercolor=C_BG, lightcolor=C_BRAND, darkcolor=C_BRAND)

        # 表格（边框色也须显式给，否则 clam 会留 1px 默认浅灰描边，v2.9.1 修复）
        style.configure("Treeview", background=C_ROW_ODD, fieldbackground=C_ROW_ODD,
                        foreground=C_TEXT, rowheight=28, borderwidth=0,
                        bordercolor=C_BORDER, lightcolor=C_BORDER, darkcolor=C_BORDER,
                        font=(UI_FONT, 9))
        style.map("Treeview", background=[("selected", C_SEL_BG)],
                  foreground=[("selected", "#ffffff")])
        style.configure("Treeview.Heading", background=C_HEAD_ROW, foreground=C_HEAD_TX,
                        relief="flat", padding=(6, 6), font=(UI_FONT, 9, "bold"),
                        bordercolor=C_HEAD_ROW, lightcolor=C_HEAD_ROW,
                        darkcolor=C_HEAD_ROW)
        style.map("Treeview.Heading", background=[("active", "#2b5a9e")])

        # 页签（Notebook）：clam 默认浅灰底 + 深色字，是此前漏配项（v2.9.1 修复）
        style.configure("TNotebook", background=C_BG, bordercolor=C_BORDER,
                        lightcolor=C_BG, darkcolor=C_BG, tabmargins=(2, 6, 2, 0))
        style.configure("TNotebook.Tab", background=C_CARD, foreground=C_LABEL,
                        bordercolor=C_BORDER, lightcolor=C_CARD, darkcolor=C_CARD,
                        padding=(14, 7), font=(UI_FONT, 10))
        style.map("TNotebook.Tab",
                  # 关键：clam 的 Tab padding 本身带 selected/!selected 映射，
                  # 不显式固定会出现「选中后页签变窄」的尺寸跳动（v2.9.2 修复）
                  padding=[("selected", (14, 7)), ("active", (14, 7)),
                           ("!selected", (14, 7))],
                  background=[("selected", C_HEAD_ROW), ("active", "#1d3a63")],
                  foreground=[("selected", "#ffffff"), ("active", "#ffffff")],
                  lightcolor=[("selected", C_BRAND)],
                  darkcolor=[("selected", C_BRAND)],
                  bordercolor=[("selected", C_BRAND)])

        # 下拉框 / 数值框：同属 clam 默认浅色控件（v2.9.1 补齐）
        style.configure("TCombobox", fieldbackground=C_INPUT_BG, background="#1d3352",
                        foreground=C_INPUT_TX, arrowcolor=C_LABEL,
                        bordercolor=C_BORDER, lightcolor=C_BORDER, darkcolor=C_BORDER,
                        padding=3)
        style.map("TCombobox",
                  fieldbackground=[("readonly", C_INPUT_BG), ("disabled", "#16233a")],
                  foreground=[("readonly", C_INPUT_TX), ("disabled", "#5d7290")],
                  background=[("readonly", "#1d3352"), ("active", "#28476e")],
                  arrowcolor=[("readonly", C_LABEL), ("disabled", "#5d7290")])
        # 下拉弹窗是 Tk Listbox，不受 ttk.Style 管辖，只能走 option 数据库
        self.root.option_add("*TCombobox*Listbox.background", C_INPUT_BG)
        self.root.option_add("*TCombobox*Listbox.foreground", C_INPUT_TX)
        self.root.option_add("*TCombobox*Listbox.selectBackground", C_BRAND)
        self.root.option_add("*TCombobox*Listbox.selectForeground", "#ffffff")
        self.root.option_add("*TCombobox*Listbox.borderWidth", 0)

        style.configure("TSpinbox", fieldbackground=C_INPUT_BG, foreground=C_INPUT_TX,
                        insertcolor=C_INPUT_TX, background="#1d3352", arrowcolor=C_LABEL,
                        bordercolor=C_BORDER, lightcolor=C_BORDER, darkcolor=C_BORDER,
                        padding=3)
        style.map("TSpinbox", arrowcolor=[("disabled", "#5d7290")])

        # 复选 / 单选：clam 默认白底指示器（v2.9.1 补齐）
        style.configure("TCheckbutton", background=C_CARD, foreground=C_TEXT,
                        focuscolor=C_CARD, indicatorbackground=C_INPUT_BG,
                        indicatorforeground="#ffffff",
                        upperbordercolor=C_BORDER, lowerbordercolor=C_BORDER)
        style.map("TCheckbutton",
                  background=[("active", C_CARD)],
                  foreground=[("disabled", "#5d7290")],
                  indicatorbackground=[("selected", C_BRAND), ("disabled", "#16233a")])
        style.configure("TRadiobutton", background=C_CARD, foreground=C_TEXT,
                        focuscolor=C_CARD, indicatorbackground=C_INPUT_BG,
                        indicatorforeground=C_BRAND,
                        upperbordercolor=C_BORDER, lowerbordercolor=C_BORDER)
        style.map("TRadiobutton",
                  background=[("active", C_CARD)],
                  indicatorbackground=[("selected", C_BRAND)])

        # 滚动条：clam 的 trough/thumb 立体边用 lightcolor/darkcolor 渲染，
        # 不显式给值会留 1~2px 默认浅灰描边（v2.9.1 修复：trough/thumb 边色 = 自身底色）
        sb_common = dict(background="#2b4a6f", troughcolor="#0f1e33",
                         bordercolor="#0f1e33", lightcolor="#2b4a6f",
                         darkcolor="#1a3050", arrowcolor="#8ba6c7", relief="flat")
        style.configure("TScrollbar", **sb_common)
        style.map("TScrollbar",
                  background=[("active", "#3a5f8c")],
                  arrowcolor=[("active", "#eaf2ff")])
        # stack_page 里未指定 style 的滚动条也会命中上面这条基础样式
        style.configure("Vertical.TScrollbar", **sb_common)
        style.map("Vertical.TScrollbar",
                  background=[("active", "#3a5f8c")],
                  arrowcolor=[("active", "#eaf2ff")])
        style.configure("Horizontal.TScrollbar", **sb_common)
        style.map("Horizontal.TScrollbar",
                  background=[("active", "#3a5f8c")],
                  arrowcolor=[("active", "#eaf2ff")])
        # 分隔条（表格/预览可拖动调宽）
        style.configure("TPanedwindow", background=C_BG, sashwidth=6, sashrelief="flat")
        style.map("TPanedwindow", background=[("active", C_BORDER)])

    # ------------------------------------------------------------------ #
    # 布局
    # ------------------------------------------------------------------ #
    def _build_layout(self):
        pad = {"padx": 6, "pady": 4}

        # ---- 顶部标题栏 ----
        header = tk.Frame(self.root, bg=C_HEADER_BG, height=64)
        header.pack(fill="x")
        header.pack_propagate(False)
        tk.Label(header, text="AstroImageFilter", bg=C_HEADER_BG, fg=C_HEADER_TX,
                 font=(UI_FONT, 16, "bold")).pack(side="left", padx=(18, 8), pady=10)
        tk.Label(header, text="天文摄影照片识别 · 堆栈前逐帧提取指标", bg=C_HEADER_BG,
                 fg=C_HEADER_SUB, font=(UI_FONT, 9)).pack(side="left", pady=12)
        self.status_var = tk.StringVar(value="就绪")
        tk.Label(header, textvariable=self.status_var, bg=C_HEADER_BG, fg="#8ee69b",
                 font=(UI_FONT, 10, "bold")).pack(side="right", padx=18, pady=12)

        # ---- 页签容器：① 筛选识别（原界面） ② 对齐堆栈（新增） ----
        self.notebook = ttk.Notebook(self.root)
        self.notebook.pack(fill="both", expand=True, padx=8, pady=(6, 0))
        self._page_filter = ttk.Frame(self.notebook)
        self._page_stack = ttk.Frame(self.notebook)
        self.notebook.add(self._page_filter, text="① 筛选识别")
        self.notebook.add(self._page_stack, text="② 对齐堆栈")

        # ---- 中部：参数面板 + 结果 ----
        mid = ttk.Frame(self._page_filter)
        mid.pack(fill="both", expand=True, padx=12, pady=(8, 4))

        # ---- 左侧列：控制区钉底（不参与滚动）+ 参数区可滚动 ----
        #   v2.10.1 修复：原先「控制」卡片（开始识别 / 暂停识别 / 停止识别 /
        #   并行进程 / 跳过堆栈成品 / 恢复默认参数）也挂在滚动区内，当「任务设置 +
        #   识别参数 + 图例」总高超过窗口可用高度时，控制按钮被挤到滚动区下方屏幕外
        #   （实测 btn_run y=1454，而窗口高仅 1017，完全点不到）。
        #   现参照「② 对齐堆栈」页运行区（runbar）的钉底做法：控制卡片先
        #   pack(side="bottom")，参数滚动容器再 pack(side="top", expand=True)，
        #   任何窗口高度下「开始识别」都留在左栏底部可视区内；参数区仍可垂直滚动。
        left_col = ttk.Frame(mid)
        left_col.pack(side="left", fill="y", padx=(0, 10))

        # 控制按钮区（钉在左栏底部，不随参数滚动）
        ctrl_grp = ttk.LabelFrame(left_col, text="控制", style="Card.TLabelframe")
        ctrl_grp.pack(side="bottom", fill="x", pady=(8, 0))
        self.btn_run = ttk.Button(ctrl_grp, text="开始识别", style="Accent.TButton", command=self.start_batch)
        self.btn_run.pack(fill="x", padx=2, pady=2)
        self.btn_pause = ttk.Button(ctrl_grp, text="暂停识别", command=self.toggle_pause, state="disabled")
        self.btn_pause.pack(fill="x", padx=2, pady=2)
        self.btn_stop = ttk.Button(ctrl_grp, text="停止识别", command=self.request_stop, state="disabled")
        self.btn_stop.pack(fill="x", padx=2, pady=2)

        # 并行进程数：自动 = 按物理核数/内存自适应（GUI 预留 1 核）
        wrow = ttk.Frame(ctrl_grp)
        wrow.pack(fill="x", padx=2, pady=(6, 2))
        ttk.Label(wrow, text="并行进程", style="Grp.TLabel").pack(side="left")
        self.worker_var = tk.StringVar(value="自动")
        self.worker_box = ttk.Combobox(wrow, textvariable=self.worker_var, width=6,
                                       state="readonly",
                                       values=("自动", "1", "2", "3", "4", "6", "8", "12"))
        self.worker_box.pack(side="right")

        # 识别时跳过本工具生成的堆栈成品（STACK_ 前缀），避免把成品当源帧再识别
        self.skip_stack_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(ctrl_grp, text="跳过堆栈成品（STACK_ 前缀）",
                        variable=self.skip_stack_var).pack(anchor="w", padx=2, pady=(4, 0))

        # 恢复默认参数（仅重置判据开关与阈值，不动输入目录与并行设置）
        self.btn_reset = ttk.Button(ctrl_grp, text="恢复默认参数", command=self._reset_params)
        self.btn_reset.pack(fill="x", padx=2, pady=(6, 2))

        # 参数区滚动容器（任务设置 + 识别参数 + 图例）：占左栏剩余高度，可独立滚动
        left_scroll = ttk.Frame(left_col)
        left_scroll.pack(side="top", fill="both", expand=True)
        self._left_canvas = tk.Canvas(left_scroll, width=400, bg=C_CARD, highlightthickness=0)
        self._left_canvas.pack(side="left", fill="y")
        left_vsb = ttk.Scrollbar(left_scroll, orient="vertical",
                                 style="Vertical.TScrollbar", command=self._left_canvas.yview)
        left_vsb.pack(side="left", fill="y")
        self._left_canvas.configure(yscrollcommand=left_vsb.set)
        left = ttk.Frame(self._left_canvas, style="Card.TFrame")
        _left_win = self._left_canvas.create_window((0, 0), window=left, anchor="nw")
        left.bind("<Configure>", lambda e: self._left_canvas.configure(scrollregion=self._left_canvas.bbox("all")))
        self._left_canvas.bind("<Configure>", lambda e: self._left_canvas.itemconfigure(_left_win, width=e.width))
        self._left_canvas.bind("<Enter>", lambda e: self._left_canvas.bind_all("<MouseWheel>", self._on_left_wheel))
        self._left_canvas.bind("<Leave>", lambda e: self._left_canvas.unbind_all("<MouseWheel>"))

        # 任务设置卡片（输入目录，收进左侧列）
        top = ttk.LabelFrame(left, text="任务设置", style="Card.TLabelframe")
        top.pack(fill="x", pady=(0, 8))

        row1 = ttk.Frame(top, style="Card.TFrame")
        row1.pack(fill="x", **pad)
        ttk.Label(row1, text="输入目录/文件:", style="Card.TLabel").pack(anchor="w")
        self.input_var = tk.StringVar()
        ttk.Entry(row1, textvariable=self.input_var).pack(fill="x", pady=2)
        ttk.Button(row1, text="浏览...", command=self.browse_input).pack(anchor="w")

        # 识别参数（按判据分组）：每条判据一个横向滑动开关
        #   开关打开 = 该判据参与判定、参数可见；
        #   开关关闭 = 折叠其参数（轨迹组整块折叠），且引擎不调用该判据。
        params_frame = ttk.LabelFrame(left, text="识别参数（开关可启停判据）", style="Card.TLabelframe")
        params_frame.pack(fill="x", pady=(0, 8))

        self.params_vars = {}      # 参数名 -> StringVar
        self.judge_switches = {}   # 判据名 -> ToggleSwitch
        self._group_rows = {}      # 组名 -> [行 Frame]（按显示顺序，用于折叠后重排）

        groups = [
            ("星点检测", [
                dict(judge="min_stars", switch=True, pkey="min_stars",
                     label="最少星点数量", default=30),
                dict(judge="fwhm_min", switch=True, pkey="fwhm_min",
                     label="FWHM 下限 (px)", default=1.5),
                dict(judge="fwhm_max", switch=True, pkey="fwhm_max",
                     label="FWHM 上限 (px)", default=6.0),
                dict(pkey="star_sigma", label="检出灵敏度 (σ)", default=5.0),
                dict(pkey="star_percentile", label="背景百分位", default=99.0),
                dict(pkey="min_star_area", label="最小面积", default=6),
                dict(pkey="max_star_area", label="最大面积", default=2000),
            ]),
            ("曝光与拉线", [
                dict(pkey="sat_level", label="饱和判定线", default=0.95),
                dict(judge="sat", switch=True, pkey="max_sat_ratio",
                     label="过曝占比上限", default=0.0005),
                dict(pkey="elongated_ratio", label="拉线形状比", default=2.2),
                dict(pkey="small_elongated_ratio", label="小星点拉线形状比", default=1.6),
                dict(judge="elong", switch=True, pkey="max_elongated_ratio",
                     label="拉线占比上限", default=0.05),
            ]),
            ("轨迹与天光", [
                dict(judge="trail", switch=True,
                     label="轨迹检出（卫星/流星/飞机线）"),
                dict(judge="trail", pkey="trail_pix_sigma",
                     label="轨迹选点阈值 (σ)", default=2.5),
                dict(judge="trail", pkey="trail_min_line_frac",
                     label="轨迹最短长度(对角比)", default=0.35),
                dict(judge="trail", pkey="trail_sig_frac",
                     label="轨迹显著占比下限", default=0.50),
                dict(judge="trail", pkey="trail_sig_mean",
                     label="轨迹沿线均值(σ)", default=1.2),
                dict(judge="trail", pkey="trail_downsample",
                     label="轨迹降采样倍数", default=2),
                dict(judge="trail", pkey="trail_votes",
                     label="轨迹 Hough 票数", default=100),
                dict(judge="trail", pkey="trail_max_gap",
                     label="轨迹最大断裂 (px)", default=60),
                dict(judge="sky", switch=True, pkey="max_sky_bg",
                     label="背景天光上限", default=0.30),
            ]),
        ]

        self._param_groups = groups      # 参数定义表：供配置恢复 / 恢复默认使用
        SW_W = 46  # 开关列宽（开关 40 + 间距 6），用于标签对齐
        for grp_name, spec_rows in groups:
            grp = ttk.LabelFrame(params_frame, text=grp_name, style="Card.TLabelframe")
            grp.pack(fill="x", pady=(2, 8))
            self._group_rows[grp_name] = []
            for spec in spec_rows:
                judge = spec.get("judge")
                is_switch_row = bool(spec.get("switch"))
                fr = ttk.Frame(grp, style="Card.TFrame")
                fr.pack(fill="x", padx=2, pady=2)
                fr._judge_key = judge
                fr._switch_row = is_switch_row
                fr._entry_widget = None
                fr._pkey = spec.get("pkey")
                if is_switch_row:
                    sw = ToggleSwitch(fr, value=True, command=self._apply_fold)
                    sw.pack(side="left", padx=(0, 6))
                    self.judge_switches[judge] = sw
                    lbl = ttk.Label(fr, text=spec["label"], style="Grp.TLabel",
                                    width=18, anchor="w", foreground=C_LABEL)
                else:
                    # 非判据行：检测参数保持常显；轨迹组的子参数随开关折叠
                    padx = (SW_W + (12 if judge else 0), 0)
                    lbl = ttk.Label(fr, text=spec["label"], style="Grp.TLabel",
                                    width=18, anchor="w",
                                    foreground="#8fa8c8" if judge else C_LABEL)
                    lbl.pack(side="left", padx=padx)
                if is_switch_row:
                    lbl.pack(side="left")
                fr._label_widget = lbl
                if spec.get("pkey"):
                    var = tk.StringVar(value=str(spec["default"]))
                    ent = ttk.Entry(fr, textvariable=var, width=8)
                    ent.pack(side="left", padx=(0, 4))
                    self.params_vars[spec["pkey"]] = var
                    fr._entry_widget = ent
                self._group_rows[grp_name].append(fr)
            if grp_name == "曝光与拉线":
                ttk.Label(grp, text="拉线形状比：1=正圆，>1即拉线，\n数值越大要求拉线越明显",
                          style="Grp.TLabel", foreground=C_LABEL).pack(anchor="w", padx=6, pady=(0, 3))

        # 初始化一次折叠状态（保证行顺序正确）
        self._apply_fold()

        # 图例说明
        legend = ttk.LabelFrame(params_frame, text="图例", style="Card.TLabelframe")
        legend.pack(fill="x")
        p0 = self.get_params() or {}
        er = p0.get("elongated_ratio", 2.2)
        ser = p0.get("small_elongated_ratio", 1.6)
        mer = p0.get("max_elongated_ratio", 0.05)
        ttk.Label(legend, text=(
            "● 绿圈 = 正常星点（形状比接近1=正圆）\n"
            "● 红圈 = 拉线星点（小星点面积6-9 形状比≥%.1f；\n"
            "        大星点面积≥10 形状比≥%.1f；非双星粘连）\n"
            "形状比=长轴/短轴：1=正圆，>1拉长，越大拉线越明显\n"
            "自动判定 OK/BAD：任一启用中的判据异常即判 BAD\n"
            "滑块开关 = 启停对应判据（关闭即折叠参数且不参与判定）\n"
            "双击表格行可手动切换 OK/BAD"
        ) % (ser, er),
            style="Grp.TLabel", foreground=C_OK_TX).pack(anchor="w", padx=6, pady=4)

        # 可调分隔区：表格（左）| 预览（右）
        paned = ttk.Panedwindow(mid, orient="horizontal")
        self._paned = paned
        paned.pack(side="left", fill="both", expand=True)

        # 中部表格：结果表格（放入 Panedwindow 左窗格）
        table_frame = ttk.LabelFrame(paned, text="识别结果（点击行预览）", style="Card.TLabelframe")
        cols = ("file", "verdict", "n_stars", "fwhm", "elong", "sat", "satellite", "airplane", "sky", "issues")
        self.tree = ttk.Treeview(table_frame, columns=cols, show="headings", height=8)
        headers = {
            "file": "文件", "verdict": "判定", "n_stars": "星点数",
            "fwhm": "FWHM", "elong": "拉线数", "sat": "过曝%",
            "satellite": "卫星", "airplane": "飞机", "sky": "天光", "issues": "原因",
        }
        self._headers = headers
        # 列宽：仅「原因」列弹性伸缩；「文件」列固定宽度起步（可手动拖动边界调宽，不随窗口自动缩放），其余列固定
        widths = {"file": 300, "issues": 220,
                  "verdict": 60, "n_stars": 70, "fwhm": 76, "elong": 70,
                  "sat": 70, "satellite": 58, "airplane": 58, "sky": 58}
        flex_cols = ("issues",)
        min_widths = dict(widths)
        min_widths["file"] = 120
        for c in cols:
            self.tree.heading(c, text=headers[c], command=lambda col=c: self.sort_by(col))
            self.tree.column(c, width=widths[c], minwidth=min_widths[c],
                             stretch=(c in flex_cols),
                             anchor="w" if c in ("file", "issues") else "center")
        self.tree.tag_configure("OK", background=C_OK_BG, foreground=C_OK_TX)
        self.tree.tag_configure("BAD", background=C_BAD_BG, foreground=C_BAD_TX)
        self.tree.tag_configure("ERROR", background=C_ERR_BG, foreground=C_ERR_TX)
        self.tree.tag_configure("odd", background=C_ROW_ODD)
        self.tree.tag_configure("even", background=C_ROW_EVEN)
        vsb = ttk.Scrollbar(table_frame, orient="vertical", style="Vertical.TScrollbar",
                            command=self.tree.yview)
        hsb = ttk.Scrollbar(table_frame, orient="horizontal", style="Horizontal.TScrollbar",
                            command=self.tree.xview)
        self.tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)
        # 实时统计条：进度 / 已用 / 单帧均 / 预计剩余（结果表上方常驻）
        self.stat_var = tk.StringVar(value="进度 0/0 ｜ 已用 0.0s ｜ 单帧均 - ｜ 预计剩余 -")
        stat_lbl = tk.Label(table_frame, textvariable=self.stat_var, bg=C_CARD,
                            fg="#8ecbff", font=(UI_FONT, 9), anchor="w")
        stat_lbl.grid(row=0, column=0, columnspan=2, sticky="ew", padx=6, pady=(2, 3))
        self.tree.grid(row=1, column=0, sticky="nsew")
        vsb.grid(row=1, column=1, sticky="ns")
        hsb.grid(row=2, column=0, sticky="ew")
        table_frame.rowconfigure(1, weight=1)
        table_frame.columnconfigure(0, weight=1)

        # 右键菜单：删除图片（移入回收站，可还原），支持多选
        self.tree_menu = tk.Menu(self.root, tearoff=0)
        self.tree_menu.add_command(label="删除选中的图片（移入%s）" % TRASH_NAME,
                                   command=self.delete_selected_images)
        self.tree.bind("<Button-3>", self.show_tree_menu)
        self.tree.bind("<Control-Button-1>", self.show_tree_menu)   # macOS 触控板右键
        self.tree.bind("<Delete>", lambda e: self.delete_selected_images())
        self.tree.bind("<BackSpace>", lambda e: self.delete_selected_images())  # macOS Delete 键
        self.tree.bind("<<TreeviewSelect>>", self.on_select)
        self.tree.bind("<Double-1>", self.on_double_click)
        paned.add(table_frame, weight=3)

        # 预览（整个右侧大区域，支持缩放 + 拖拽平移）
        preview_frame = ttk.LabelFrame(paned, text="单帧预览（滚轮缩放 / 鼠标拖拽平移）", style="Card.TLabelframe")

        ctrl = ttk.Frame(preview_frame, style="Card.TFrame")
        ctrl.pack(fill="x", padx=4, pady=(2, 2))
        ttk.Button(ctrl, text="－ 缩小", command=lambda: self.zoom_preview(0.8)).pack(side="left", padx=2)
        ttk.Button(ctrl, text="＋ 放大", command=lambda: self.zoom_preview(1.25)).pack(side="left", padx=2)
        ttk.Button(ctrl, text="适应窗口", command=self.fit_preview).pack(side="left", padx=2)
        self.marks_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(ctrl, text="显示标记", variable=self.marks_var,
                        command=self.toggle_marks).pack(side="left", padx=8)
        self.zoom_var = tk.StringVar(value="100%")
        ttk.Label(ctrl, textvariable=self.zoom_var, style="Card.TLabel",
                  width=8, anchor="center").pack(side="left", padx=6)

        self.preview_canvas = tk.Canvas(preview_frame, bg="#0a1424", highlightthickness=0, cursor="fleur")
        self.preview_canvas.pack(fill="both", expand=True, pady=2, padx=2)
        self.preview_canvas.bind("<MouseWheel>", self.on_wheel_zoom)
        self.preview_canvas.bind("<ButtonPress-1>", self.on_pan_start)
        self.preview_canvas.bind("<B1-Motion>", self.on_pan_move)
        self._pan_x = 0
        self._pan_y = 0
        self._canvas_item = None
        paned.add(preview_frame, weight=4)

        # 底部进度条
        bottom = ttk.Frame(self._page_filter)
        bottom.pack(fill="x", padx=12, pady=(4, 10))
        self.progress = ttk.Progressbar(bottom, mode="determinate")
        self.progress.pack(fill="x")

        # ---- ② 对齐堆栈页（引擎缺失时跳过，不影响筛选识别） ----
        self._stack_page = None
        if stack_page is not None:
            try:
                self._stack_page = stack_page.StackPage(self, self._page_stack, self.notebook)
            except Exception:
                traceback.print_exc()

    def _on_left_wheel(self, event):
        """左侧列滚轮滚动（仅鼠标悬停在左侧时生效）"""
        try:
            self._left_canvas.yview_scroll(-int(event.delta / 120), "units")
        except Exception:
            pass

    # ------------------------------------------------------------------ #
    # 配置记忆：启动恢复 / 关窗与开始识别时保存 / 一键恢复默认
    # ------------------------------------------------------------------ #
    def _param_defaults(self):
        """从参数定义表提取 {参数名: 内置默认值}（默认值始终由代码管控）"""
        defaults = {}
        for _grp, specs in self._param_groups:
            for spec in specs:
                if spec.get("pkey") and "default" in spec:
                    defaults[spec["pkey"]] = spec["default"]
        return defaults

    def _load_defaults(self):
        """启动时读取上次配置并逐项回填；缺失/损坏/非法项自动回退内置默认值"""
        cfg = load_config()

        # 0) ② 对齐堆栈页设置（缺失/损坏则保持内置默认）
        if self._stack_page is not None:
            try:
                self._stack_page.apply_config(cfg.get("stack") if cfg else None)
            except Exception:
                traceback.print_exc()

        if not cfg:
            return

        # 1) 阈值参数与判据开关
        saved_params = cfg.get("params")
        if isinstance(saved_params, dict):
            for key, var in self.params_vars.items():
                if key not in saved_params:
                    continue                      # 版本升级新增的参数：用内置默认值
                try:
                    var.set(str(float(saved_params[key])))
                except (TypeError, ValueError):
                    pass                          # 非法值：保持默认
        saved_judges = cfg.get("judges")
        if isinstance(saved_judges, dict):
            for key, sw in self.judge_switches.items():
                if key in saved_judges:
                    try:
                        sw.set(bool(saved_judges[key]), animate=False)
                    except Exception:
                        pass
        self._apply_fold()

        # 2) 任务设置与并行进程数
        saved_input = cfg.get("input_dir")
        if isinstance(saved_input, str) and saved_input.strip():
            self.input_var.set(saved_input)
        try:
            allowed = [str(v) for v in self.worker_box.cget("values")]
        except Exception:
            allowed = []
        saved_workers = cfg.get("workers")
        if isinstance(saved_workers, str) and saved_workers in allowed:
            self.worker_var.set(saved_workers)

        # 3) 窗口尺寸/位置（位置越界则只取尺寸，避免窗口跑到屏幕外看不见）
        parsed = parse_geometry(cfg.get("geometry"))
        if parsed:
            w, h, x, y = parsed
            sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
            if w >= 900 and h >= 600:
                if (x is not None and y is not None
                        and -w + 200 < x < sw - 200 and -h + 200 < y < sh - 200):
                    self.root.geometry("%dx%d+%d+%d" % (w, h, x, y))
                else:
                    self.root.geometry("%dx%d" % (w, h))

        # 4) 表格列宽（含手动拖宽的「文件」列）
        saved_cols = cfg.get("columns")
        if isinstance(saved_cols, dict):
            cols = self.tree["columns"]
            for col, width in saved_cols.items():
                try:
                    width = int(width)
                except (TypeError, ValueError):
                    continue
                if col in cols and 40 <= width <= 3000:
                    self.tree.column(col, width=width)

        # 5) 表格/预览分栏位置（须等布局完成后再设，否则不生效）
        try:
            saved_sash = int(cfg.get("sash"))
        except (TypeError, ValueError):
            saved_sash = 0
        if saved_sash > 0:
            # 等布局完成后再设，否则不生效（窗口未绘制时 sashpos 会读回 0）
            self.root.after(300, lambda: self._paned.sashpos(0, saved_sash))

    def _collect_config(self):
        """收集当前界面状态，生成待写盘的配置字典"""
        params = {}
        for key, var in self.params_vars.items():
            try:
                params[key] = float(var.get())
            except ValueError:
                continue                          # 非法输入不写盘，保留上次有效值
        cfg = {
            "params": params,
            "judges": {k: bool(sw.get()) for k, sw in self.judge_switches.items()},
            "input_dir": self.input_var.get().strip(),
            "workers": self.worker_var.get(),
            "geometry": self.root.winfo_geometry(),
            "columns": {c: int(self.tree.column(c, "width")) for c in self.tree["columns"]},
        }
        try:
            sash = int(self._paned.sashpos(0))
            if sash > 0:                  # 布局未完成时会读到 0，读不到就不记
                cfg["sash"] = sash
        except Exception:
            pass
        # ② 对齐堆栈页设置（同存 config.json，独立 "stack" 节）
        if self._stack_page is not None:
            try:
                cfg["stack"] = self._stack_page.collect_config()
            except Exception:
                traceback.print_exc()
        return cfg

    def _save_config(self):
        """写盘保存当前配置（关窗 / 开始识别时调用）"""
        save_config(self._collect_config())

    def _reset_params(self):
        """恢复默认参数：仅重置判据开关与阈值，不动输入目录与并行设置"""
        if not messagebox.askyesno("恢复默认参数",
                                   "将把全部识别参数与判据开关恢复为出厂默认值，\n"
                                   "当前的调整将丢失，是否继续？", parent=self.root):
            return
        defaults = self._param_defaults()
        for key, var in self.params_vars.items():
            if key in defaults:
                var.set(str(defaults[key]))
        for sw in self.judge_switches.values():
            sw.set(True, animate=False)
        self._apply_fold()
        self._save_config()
        self.status_var.set("已恢复默认参数")

    def on_close(self):
        """关窗：先把当前配置写盘，再退出（保证下次启动恢复现场）"""
        try:
            self._save_config()
        finally:
            self.root.destroy()

    # ------------------------------------------------------------------ #
    # 文件选择
    # ------------------------------------------------------------------ #
    def browse_input(self):
        path = filedialog.askdirectory(title="选择亮场目录")
        if not path:
            path = filedialog.askopenfilename(title="或选择单张图片",
                                              filetypes=[("天文图像", "*.fit *.fits *.tif *.tiff *.png *.jpg *.cr2 *.nef *.arw *.dng"),
                                                         ("所有文件", "*.*")])
        if path:
            self.input_var.set(path)

    # ------------------------------------------------------------------ #
    # 参数与运行
    # ------------------------------------------------------------------ #
    def get_params(self):
        params = {}
        for key, var in self.params_vars.items():
            try:
                params[key] = float(var.get())
            except ValueError:
                messagebox.showerror("参数错误", "参数 %s 不是有效数字: %s" % (key, var.get()))
                return None
        # 整数参数取整
        for key in ("min_stars", "min_star_area", "max_star_area"):
            params[key] = int(params[key])
        # 判据开关：关闭的判据不参与判定（参数值照常传递，便于重新打开后恢复）
        for key, sw in self.judge_switches.items():
            params["enable_" + key] = bool(sw.get())
        return params

    def collect_files(self, quiet=False):
        inp = self.input_var.get().strip()
        if not inp:
            if not quiet:
                messagebox.showwarning("提示", "请先选择输入目录或文件")
            return None
        if not os.path.exists(inp):
            if not quiet:
                messagebox.showerror("错误", "输入路径不存在: %s" % inp)
            return None
        files = af.collect_files(inp, af.SUPPORTED_EXTS)
        # 默认跳过本工具生成的堆栈成品（STACK_ 前缀），避免把成品当源帧再识别
        if getattr(self, "skip_stack_var", None) is not None and self.skip_stack_var.get():
            files = [f for f in files
                     if not os.path.basename(f).upper().startswith("STACK_")]
        if not files:
            if not quiet:
                messagebox.showwarning("提示", "未找到支持的图像文件")
            return None
        return files

    def start_batch(self):
        if self.running:
            return
        params = self.get_params()
        if params is None:
            return
        files = self.collect_files()
        if files is None:
            return

        self.files = files
        self.rows = []
        self._save_config()      # 开始识别即落盘，防止异常退出丢失参数
        for item in self.tree.get_children():
            self.tree.delete(item)
        self._preview_pil = None
        self._canvas_item = None
        self.preview_canvas.delete("all")
        self.preview_canvas.create_text(self.preview_canvas.winfo_width() // 2 or 300,
                                        self.preview_canvas.winfo_height() // 2 or 200,
                                        text="点击上方表格行，查看该帧星点检测结果",
                                        fill="#5f7ea8", font=(UI_FONT, 10))
        self.progress.configure(maximum=len(files), value=0)
        self._t0 = time.time()
        self.stat_var.set("进度 0/%d ｜ 已用 0.0s ｜ 单帧均 - ｜ 预计剩余 -" % len(files))
        self.btn_run.config(state="disabled")
        self.btn_pause.config(state="normal", text="暂停识别")
        self.btn_stop.config(state="normal")
        self.running = True
        self.paused = False
        self.stop_requested = False
        sel = self.worker_var.get() if getattr(self, "worker_var", None) is not None else "自动"
        if sel == "自动":
            self._workers = None      # 引擎自适应
            self._reserved = 1        # GUI 预留 1 核
        else:
            self._workers = max(1, int(sel))
            self._reserved = 0
        if self._workers is None:
            mode_txt = "自动"
        elif self._workers > 1:
            mode_txt = "%d 进程" % self._workers
        else:
            mode_txt = "串行"
        self.worker_box.config(state="disabled")
        self.status_var.set("识别 %d 个文件...（处理模式：%s）" % (len(files), mode_txt))

        thread = threading.Thread(target=self.run_batch, args=(files, params), daemon=True)
        thread.start()

    def run_batch(self, files, params):
        """工作线程：交给引擎 analyze_batch 调度（自适应多进程，异常自动回退串行）。"""
        def on_row(idx, row, total):
            self.rows.append(row)
            self.root.after(0, self.add_row, row, idx, total)
            self.root.after(0, self.progress.configure, {"value": idx})

        try:
            _rows, n_ok, n_bad, n_err, stopped, used = af.analyze_batch(
                files, params, workers=self._workers, use_parallel=True,
                reserved_cores=self._reserved, on_row=on_row,
                should_stop=lambda: self.stop_requested,
                should_pause=lambda: self.paused)
        except Exception as e:
            self.rows.append({"file": "(批量分析)", "path": "", "n_stars": 0,
                              "mean_fwhm": 0.0, "median_fwhm": 0.0,
                              "sat_ratio": 0.0, "n_sat_stars": 0, "n_elongated": 0,
                              "satellite": False, "airplane": False, "trail_info": "",
                              "trail_on": True, "sky_bg": 0.0, "verdict": "ERROR",
                              "issues": "批量分析失败: %s" % e})
            n_err, stopped, used = 1, True, 0
            total = 0
        else:
            total = len(self.rows) if stopped else len(files)

        self.root.after(0, self.finish_batch, n_ok, n_bad, n_err, total, stopped, used)

    # ------------------------------------------------------------------ #
    # 判据开关：折叠 / 展开参数行
    # ------------------------------------------------------------------ #
    def _apply_fold(self):
        """按各判据开关状态折叠参数：整组先解包再按原顺序重排，保证顺序不乱。"""
        for _grp_name, rows in self._group_rows.items():
            for fr in rows:
                fr.pack_forget()
            for fr in rows:
                judge = getattr(fr, "_judge_key", None)
                is_switch_row = getattr(fr, "_switch_row", False)
                on = True
                if judge:
                    sw = self.judge_switches.get(judge)
                    on = sw.get() if sw is not None else True
                # 判据行本身始终可见（关闭后仍要能再打开）；其子参数行随开关折叠
                if judge and not is_switch_row and not on:
                    continue
                fr.pack(fill="x", padx=2, pady=2)
                ent = getattr(fr, "_entry_widget", None)
                if ent is not None:
                    ent.pack_forget()
                    if on:
                        ent.pack(side="left", padx=(0, 4))
                lbl = getattr(fr, "_label_widget", None)
                if lbl is not None and is_switch_row:
                    lbl.configure(foreground=C_LABEL if on else "#5d7290")

    def _row_values(self, row):
        """表格行取值：轨迹判据关闭时，卫星/飞机列显示 "-"（该帧未做轨迹检测）"""
        trail_on = row.get("trail_on", True)
        sat_txt = ("是" if row["satellite"] else "否") if trail_on else "-"
        plane_txt = ("是" if row["airplane"] else "否") if trail_on else "-"
        return (os.path.basename(row["path"]), row["verdict"], row["n_stars"],
                row["mean_fwhm"], row["n_elongated"],
                "%.4f" % (row["sat_ratio"] * 100),
                sat_txt, plane_txt, "%.4f" % row["sky_bg"], row["issues"])

    def add_row(self, row, i, total):
        tag = row["verdict"]
        zebra = "even" if (len(self.tree.get_children()) % 2 == 0) else "odd"
        self.tree.insert("", "end", values=self._row_values(row), tags=(tag, zebra))
        self.status_var.set("处理中 %d/%d | OK:%d BAD:%d 错误:%d" % (i, total, sum(1 for r in self.rows if r["verdict"] == "OK"), sum(1 for r in self.rows if r["verdict"] == "BAD"), sum(1 for r in self.rows if r["verdict"] == "ERROR")))
        self._update_stat(i, total)

    @staticmethod
    def _fmt_dur(sec):
        """秒 -> 易读时长文本（45s / 3分05s / 1时02分）"""
        sec = max(0.0, float(sec))
        if sec < 60:
            return "%.0fs" % sec
        m, s = divmod(int(round(sec)), 60)
        if m < 60:
            return "%d分%02ds" % (m, s)
        h, m = divmod(m, 60)
        return "%d时%02d分" % (h, m)

    def _update_stat(self, i, total):
        """刷新实时统计条：已用 / 单帧均（墙钟口径）/ 预计剩余"""
        if not getattr(self, "_t0", None):
            return
        elapsed = time.time() - self._t0
        per = elapsed / i if i else 0.0
        eta = max(0.0, (total - i) * per)
        self.stat_var.set("进度 %d/%d ｜ 已用 %.1fs ｜ 单帧均 %.2fs ｜ 预计剩余 %s"
                          % (i, total, elapsed, per, self._fmt_dur(eta)))

    def _account_text(self):
        """结束时的总账文本：总用时 / 单帧均（墙钟）/ 等效串行均 / 加速比"""
        rows = self.rows
        done = len(rows)
        wall = (time.time() - self._t0) if getattr(self, "_t0", None) else 0.0
        cpu_sum = sum(float(r.get("elapsed") or 0.0) for r in rows)
        txt = " ｜ 总用时 %.1fs" % wall
        if done:
            txt += " ｜ 单帧均 %.2fs" % (wall / done)
        if done and cpu_sum > 0:
            txt += " ｜ 等效串行均 %.2fs" % (cpu_sum / done)
            if wall > 0 and cpu_sum / wall >= 1.05:
                txt += " ｜ 加速 %.1fx" % (cpu_sum / wall)
        return txt

    def toggle_pause(self):
        """暂停/继续识别"""
        if not self.running:
            return
        self.paused = not self.paused
        self.btn_pause.config(text="继续识别" if self.paused else "暂停识别")
        if self.paused:
            self.status_var.set("已暂停：%d/%d" % (len(self.rows), len(self.files)))
        else:
            self.status_var.set("继续识别...")

    def request_stop(self):
        """请求停止识别（当前帧完成后停止）"""
        if not self.running:
            return
        self.stop_requested = True
        self.btn_stop.config(state="disabled")
        self.btn_pause.config(state="disabled")
        self.status_var.set("正在停止...")

    def finish_batch(self, n_ok, n_bad, n_err, total, stopped=False, workers=0):
        self.running = False
        self.paused = False
        self.stop_requested = False
        self.btn_run.config(state="normal")
        self.btn_pause.config(state="disabled", text="暂停识别")
        self.btn_stop.config(state="disabled")
        try:
            self.worker_box.config(state="readonly")
        except Exception:
            pass
        if workers <= 0:
            mode = ""
        elif workers > 1:
            mode = "（%d 进程）" % workers
        else:
            mode = "（串行）"
        account = self._account_text()
        if stopped:
            self.status_var.set("已停止%s：处理 %d | OK %d | BAD %d | 错误 %d%s"
                                % (mode, total, n_ok, n_bad, n_err, account))
        else:
            self.status_var.set("完成%s：共 %d | OK %d | BAD %d | 错误 %d%s"
                                % (mode, total, n_ok, n_bad, n_err, account))
        done = len(self.rows)
        if stopped:
            self.stat_var.set("已停止 ｜ 已处理 %d 帧%s" % (done, account))
        else:
            self.stat_var.set("进度 %d/%d ｜ 已结束%s" % (done, done, account))

    # ------------------------------------------------------------------ #
    # 排序
    # ------------------------------------------------------------------ #
    def sort_by(self, col):
        """点击表头排序：首次点击升序（从低到高），再次点击切换降序"""
        if self._sort_col == col:
            self._sort_rev = not self._sort_rev
        else:
            self._sort_col = col
            self._sort_rev = False
        self.rows.sort(key=self._sort_key(col), reverse=self._sort_rev)
        # 表头标注当前排序方向
        for c in self._headers:
            suffix = ""
            if c == self._sort_col:
                suffix = " ▼" if self._sort_rev else " ▲"
            self.tree.heading(c, text=self._headers[c] + suffix,
                              command=lambda cc=c: self.sort_by(cc))
        self.refresh_table()

    def _sort_key(self, col):
        if col == "file":
            return lambda r: os.path.basename(r["path"]).lower()
        if col == "verdict":
            order = {"OK": 0, "BAD": 1, "ERROR": 2}
            return lambda r: order.get(r["verdict"], 9)
        if col == "n_stars":
            return lambda r: r["n_stars"]
        if col == "fwhm":
            return lambda r: r["mean_fwhm"]
        if col == "elong":
            return lambda r: r["n_elongated"]
        if col == "sat":
            return lambda r: r["sat_ratio"] * 100
        if col == "satellite":
            return lambda r: 0 if r["satellite"] else 1
        if col == "airplane":
            return lambda r: 0 if r["airplane"] else 1
        if col == "sky":
            return lambda r: r["sky_bg"]
        return lambda r: str(r["issues"])

    def refresh_table(self):
        """按 self.rows 当前顺序整体重建表格"""
        for item in self.tree.get_children():
            self.tree.delete(item)
        for idx, row in enumerate(self.rows):
            tag = row["verdict"]
            zebra = "even" if idx % 2 == 0 else "odd"
            self.tree.insert("", "end", values=self._row_values(row), tags=(tag, zebra))

    # ------------------------------------------------------------------ #
    # 手动判定（双击切换 OK/BAD）
    # ------------------------------------------------------------------ #
    def on_double_click(self, event):
        """双击表格行切换 OK/BAD（ERROR 帧为数据无效，不可手动标记）"""
        item = self.tree.identify_row(event.y)
        if not item:
            return
        idx = self.tree.index(item)
        if idx >= len(self.rows):
            return
        row = self.rows[idx]
        if row["verdict"] == "ERROR":
            messagebox.showwarning("无法修改", "该帧分析失败（ERROR），无法手动标记 OK/BAD。", parent=self.root)
            return
        row["verdict"] = "BAD" if row["verdict"] == "OK" else "OK"
        zebra = "even" if idx % 2 == 0 else "odd"
        self.tree.item(item, values=self._row_values(row), tags=(row["verdict"], zebra))
        n_ok = sum(1 for r in self.rows if r["verdict"] == "OK")
        n_bad = sum(1 for r in self.rows if r["verdict"] == "BAD")
        n_err = sum(1 for r in self.rows if r["verdict"] == "ERROR")
        self.status_var.set("OK:%d BAD:%d 错误:%d 共 %d（双击行可手动切换）" % (n_ok, n_bad, n_err, len(self.rows)))
        # 若正在预览该行，同步刷新预览信息中的判定
        if self._preview_path == row["path"] and self._preview_info:
            old_v = "BAD" if row["verdict"] == "OK" else "OK"
            self._preview_info = self._preview_info.replace("判定=" + old_v, "判定=" + row["verdict"], 1)
            self._render_preview_now()

    # ------------------------------------------------------------------ #
    # 右键删除
    # ------------------------------------------------------------------ #
    def show_tree_menu(self, event):
        """右键弹出菜单：若右键行未被选中则只选中它，否则保留多选"""
        item = self.tree.identify_row(event.y)
        if not item:
            return
        if item not in self.tree.selection():
            self.tree.selection_set(item)
        self.tree_menu.tk_popup(event.x_root, event.y_root)
        self.tree_menu.grab_release()

    def delete_selected_images(self):
        """删除选中的一张或多张图片：移入回收站 / 废纸篓（可还原），刷新表格与预览。

        跨平台：实际删除动作交给模块级 send_to_trash（Windows 回收站 /
        macOS 废纸篓），本方法只负责确认、汇总与界面刷新；任何单文件失败都
        只记录原因并继续处理其余文件，不再因异常中断而「看起来没反应」。
        """
        sel = self.tree.selection()
        if not sel:
            return
        idxs = sorted((self.tree.index(i) for i in sel), reverse=True)
        rows = [self.rows[i] for i in idxs if 0 <= i < len(self.rows)]
        if not rows:
            return
        paths = [r["path"] for r in rows]
        names = "\n".join(os.path.basename(p) for p in paths[:5])
        if len(paths) > 5:
            names += "\n... 等共 %d 张" % len(paths)

        # ---- 预检：只读属性 / 该位置是否有回收站（透明披露，不静默处理）----
        readonly = [p for p in paths if is_readonly(p)]
        norecycle = []
        for p in paths:
            ok_pos, why_pos = trash_target_ok(p)
            if not ok_pos:
                norecycle.append((p, why_pos))
        tip = ""
        if readonly:
            tip += "\n\n注意：其中 %d 张为只读文件（本工具不会自动修改文件属性，若失败请先去除只读）。" % len(readonly)

        if not messagebox.askyesno(
                "删除确认",
                "确定删除选中的 %d 张图片并移入%s？\n%s%s" % (len(paths), TRASH_NAME, names, tip),
                icon="warning", parent=self.root):
            return

        if norecycle:
            detail = "\n".join("- %s（%s）" % (os.path.basename(p), why) for p, why in norecycle[:8])
            if len(norecycle) > 8:
                detail += "\n... 等共 %d 张" % len(norecycle)
            if not messagebox.askyesno(
                    "该位置没有%s，将永久删除" % TRASH_NAME,
                    "以下 %d 张位于没有%s的位置，删除后无法还原（永久删除）：\n%s\n\n仍要继续吗？"
                    % (len(norecycle), TRASH_NAME, detail),
                    icon="warning", default="no", parent=self.root):
                return

        # ---- 执行：逐个文件，失败带原因，绝不中断整批 ----
        self.root.config(cursor="watch")
        self.status_var.set("正在删除 %d 张图片…" % len(paths))
        self.root.update_idletasks()
        removed_keys = set()
        failed = []          # [(path, 原因)]
        missing = []         # 删除前已不在磁盘上
        try:
            for p in paths:
                try:
                    if not os.path.lexists(p):
                        missing.append(p)
                        removed_keys.add(path_key(p))
                        continue
                    ok_one, why = send_to_trash(p)
                except Exception as e:                       # 双保险：兜底不穿透
                    _write_error_log("删除失败", sys.exc_info())
                    ok_one, why = False, "未知异常：%s" % e
                if ok_one:
                    removed_keys.add(path_key(p))
                else:
                    failed.append((p, why))
        finally:
            self.root.config(cursor="")

        # ---- 刷新表格：仅对本次选中行做判定，路径按 path_key 归一比较 ----
        sel_keys = {path_key(p) for p in paths}
        keep = []
        for r in self.rows:
            k = path_key(r["path"])
            if k in sel_keys and (k in removed_keys or not os.path.lexists(r["path"])):
                continue
            keep.append(r)
        self.rows = keep
        self.refresh_table()

        if self._preview_path is not None and path_key(self._preview_path) in removed_keys:
            self._preview_pil = None
            self._preview_pil_plain = None
            self._preview_pil_marked = None
            self._preview_path = None
            self._preview_info = ""
            self.preview_canvas.delete("all")

        n_done = len(removed_keys)
        self.status_var.set("已删除 %d 张（移入%s），剩余 %d 张" % (n_done, TRASH_NAME, len(self.rows)))

        if failed:
            detail = "\n".join("- %s：%s" % (os.path.basename(p), why) for p, why in failed[:10])
            if len(failed) > 10:
                detail += "\n... 其余 %d 张：%s" % (len(failed) - 10, failed[10][1])
            extra = ""
            if missing:
                extra = "\n另有 %d 张在删除前已不在磁盘上，已按删除处理。" % len(missing)
            head = ("已移入%s %d 张，%d 张失败：" % (TRASH_NAME, n_done, len(failed))) if n_done \
                else ("%d 张全部删除失败：" % len(failed))
            (messagebox.showwarning if n_done else messagebox.showerror)(
                "部分删除失败" if n_done else "删除失败",
                head + "\n" + detail + extra, parent=self.root)
        elif missing:
            messagebox.showinfo("删除完成",
                                "已删除 %d 张；另有 %d 张在删除前已不在磁盘上。"
                                % (n_done, len(missing)), parent=self.root)

    # ------------------------------------------------------------------ #
    # 预览
    # ------------------------------------------------------------------ #
    def on_select(self, event):
        sel = self.tree.selection()
        if not sel:
            return
        idx = self.tree.index(sel[0])
        if idx >= len(self.rows):
            return
        row = self.rows[idx]
        threading.Thread(target=self.render_preview, args=(row,), daemon=True).start()

    def render_preview(self, row):
        path = row["path"]
        try:
            gray = af.load_image(path)
        except Exception as e:
            self.root.after(0, lambda: self._show_preview_error("预览失败: %s" % e))
            return
        if gray is None:
            self.root.after(0, lambda: self._show_preview_error("无法读取图像"))
            return

        h, w = gray.shape
        # 拉伸显示：2%~98% 截断
        lo, hi = np.percentile(gray, 2), np.percentile(gray, 98)
        disp = np.clip((gray - lo) / max(hi - lo, 1e-6), 0, 1)
        disp = (disp * 255).astype(np.uint8)
        rgb = cv2.cvtColor(disp, cv2.COLOR_GRAY2BGR)

        # 星点检测并标记
        params = self.get_params()
        if params:
            gray_u8 = np.clip(gray * 255.0, 0, 255).astype(np.uint8)
            scale = 4
            small = cv2.resize(gray_u8, (max(2, w // scale), max(2, h // scale)), interpolation=cv2.INTER_AREA)
            small_bg = cv2.medianBlur(small, 31)
            bg_u8 = cv2.resize(small_bg, (w, h), interpolation=cv2.INTER_LINEAR)
            bg = bg_u8.astype(np.float32) / 255.0
            sub = gray - bg
            stars = af.detect_stars(sub, params)
            # 无标记原图（先复制再画圈）
            plain_bgr = rgb.copy()
            for s in stars:
                cx, cy = int(s["cx"]), int(s["cy"])
                r = max(6, int(s["fwhm"] * 1.5))
                color = (0, 0, 255) if af._is_elongated(s, params) else (0, 255, 0)
                cv2.circle(rgb, (cx, cy), r, color, 2)
            if params.get("enable_trail", True):
                trail = af.detect_trails(gray, bg, stars, params)
                mark_txt = " | 卫星/流星: %s | 飞机线: %s" % (
                    "是" if trail["satellite"] else "否",
                    "是" if trail["airplane"] else "否")
            else:
                mark_txt = " | 轨迹检测: 已关闭"
        else:
            mark_txt = ""
            plain_bgr = rgb

        # 保存原始尺寸图像（用于缩放），显示时按适配比例
        self._preview_pil_plain = Image.fromarray(cv2.cvtColor(plain_bgr, cv2.COLOR_BGR2RGB))
        self._preview_pil_marked = Image.fromarray(cv2.cvtColor(rgb, cv2.COLOR_BGR2RGB))
        self._preview_pil = self._preview_pil_marked if self._show_marks else self._preview_pil_plain
        self._preview_path = path
        elong_pct = (row["n_elongated"] / row["n_stars"] * 100) if row["n_stars"] else 0.0
        self._preview_info = "%s\n判定=%s 星点=%d FWHM=%.2f 拉线=%d/%d(%.1f%%) 过曝=%.4f%%%s" % (
            os.path.basename(path), row["verdict"], row["n_stars"], row["mean_fwhm"],
            row["n_elongated"], row["n_stars"], elong_pct, row["sat_ratio"] * 100, mark_txt)
        self.root.after(0, self._render_preview_now)

    def _show_preview_error(self, msg):
        self.preview_canvas.delete("all")
        self.preview_canvas.create_text(self.preview_canvas.winfo_width() // 2 or 300,
                                        self.preview_canvas.winfo_height() // 2 or 200,
                                        text=msg, fill=C_ERR_TX, font=(UI_FONT, 10))

    def _render_preview_now(self):
        """主线程中按当前缩放比例渲染预览（适配窗口时自动计算，居中显示）"""
        if self._preview_pil is None:
            return
        cw = max(80, self.preview_canvas.winfo_width())
        ch = max(80, self.preview_canvas.winfo_height())
        # 适配窗口：按预览区域可用尺寸计算基础缩放
        avail_w = max(80, cw - 12)
        avail_h = max(80, ch - 12)
        base = min(avail_w / self._preview_pil.width, avail_h / self._preview_pil.height)
        self._fit_zoom = base
        z = self._zoom * base
        nw = max(1, int(self._preview_pil.width * z))
        nh = max(1, int(self._preview_pil.height * z))
        disp = self._preview_pil.resize((nw, nh), Image.LANCZOS)
        self.current_photo = ImageTk.PhotoImage(disp)
        self.preview_canvas.delete("all")
        # 居中放置（图片大于画布时可拖拽查看，居中也保证首屏看到中部）
        cx = (cw - nw) // 2
        cy = (ch - nh) // 2
        self._canvas_item = self.preview_canvas.create_image(cx, cy, anchor="nw", image=self.current_photo)
        info = self._preview_info or ""
        self.preview_canvas.create_text(cx, cy + nh + 10, anchor="nw", text=info,
                                        fill=C_TEXT, font=(UI_FONT, 9))
        self.preview_canvas.config(scrollregion=(min(0, cx), min(0, cy),
                                                 max(cw, cx + nw), max(ch, cy + nh + 60)))
        self.zoom_var.set("%d%%" % int(self._zoom * 100))

    def toggle_marks(self):
        """切换预览星点标记显示"""
        self._show_marks = self.marks_var.get()
        if self._preview_pil_plain is not None and self._preview_pil_marked is not None:
            self._preview_pil = self._preview_pil_marked if self._show_marks else self._preview_pil_plain
            self._render_preview_now()

    def on_pan_start(self, event):
        self._pan_x = event.x
        self._pan_y = event.y

    def on_pan_move(self, event):
        if self._canvas_item is None:
            return
        dx = event.x - self._pan_x
        dy = event.y - self._pan_y
        self._pan_x = event.x
        self._pan_y = event.y
        self.preview_canvas.move(self._canvas_item, dx, dy)

    def zoom_preview(self, factor):
        self._zoom = max(0.1, min(20.0, self._zoom * factor))
        self._render_preview_now()

    def fit_preview(self):
        self._zoom = 1.0
        self._render_preview_now()

    def on_wheel_zoom(self, event):
        if self._preview_pil is None:
            return
        factor = 1.1 if event.delta > 0 else 0.9
        self.zoom_preview(factor)



# ---------------------------------------------------------------- #
# 全局异常兜底：任何未捕获异常都写入 gui_error.log，避免 pythonw 静默退出
#   - 日志位置：优先程序目录；目录不可写（如安装到只读位置）时回退配置目录
#   - 界面回调异常额外弹一次提示框，避免「点了没反应」被当成功能坏了
# ---------------------------------------------------------------- #
_ERR_NOTIFIED = set()


def error_log_path():
    """错误日志路径：程序目录可用则用程序目录，否则回退用户配置目录"""
    primary = os.path.join(os.path.dirname(os.path.abspath(__file__)), "gui_error.log")
    try:
        folder = os.path.dirname(primary)
        if os.path.isdir(folder) and os.access(folder, os.W_OK):
            return primary
    except Exception:
        pass
    try:
        os.makedirs(config_dir(), exist_ok=True)
        return os.path.join(config_dir(), "gui_error.log")
    except Exception:
        return primary


def _write_error_log(kind, exc_info, notify=False):
    try:
        with open(error_log_path(), "a", encoding="utf-8") as f:
            f.write("\n[%s] %s\n" % (datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), kind))
            f.write("".join(traceback.format_exception(*exc_info)))
    except Exception:
        pass
    if notify:
        _notify_error_once(kind, exc_info)


def _notify_error_once(kind, exc_info):
    """同一种异常本次会话只弹一次，防止连续弹窗；弹窗本身失败也不影响主流程"""
    if kind in _ERR_NOTIFIED:
        return
    _ERR_NOTIFIED.add(kind)
    try:
        brief = "".join(traceback.format_exception_only(exc_info[0], exc_info[1])).strip()
        tk.messagebox.showerror(
            "操作未完成",
            "%s：%s\n\n该操作可能没有生效，详细信息见日志：\n%s" % (kind, brief, error_log_path()))
    except Exception:
        pass


def install_error_handlers():
    def _hook_exc(etype, value, tb):
        _write_error_log("主线程未捕获异常", (etype, value, tb))

    sys.excepthook = _hook_exc

    def _hook_thread(args):
        _write_error_log("工作线程异常", (args.exc_type, args.exc_value, args.exc_traceback))

    if hasattr(threading, "excepthook"):
        threading.excepthook = _hook_thread

    # Tk 回调异常（Tkinter 默认只打印到 stderr，pythonw / .app 下不可见）
    # —— 历史 macOS 删除 bug 就是在这条通道上被完全吞掉的，故额外弹一次提示
    try:
        tk.Tk.report_callback_exception = lambda self, etype, value, tb: _write_error_log(
            "界面回调异常", (etype, value, tb), notify=True)
    except Exception:
        pass


def main():
    install_error_handlers()
    root = tk.Tk()
    app = AstroFilterGUI(root)
    root.mainloop()


if __name__ == "__main__":
    multiprocessing.freeze_support()   # PyInstaller 打包后多进程必需，须在派发前调用
    main()
