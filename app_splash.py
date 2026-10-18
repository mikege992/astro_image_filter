# -*- coding: utf-8 -*-
"""app_splash —— 启动瞬间的**原生**提示小窗（v3.1.55）。

为什么不用 Qt 做这件事：从双击到窗口出现，慢的正是 `import PySide6` +
`import qfluentwidgets` 那约 1.5 秒（实测：python 启动 0.41s → +PySide6 0.61s
→ +qfluentwidgets 1.35s），而 Qt 窗口只能在导入完成之后才存在。所以这里用一个
**只用标准库 ctypes** 画的 Win32 小窗，导入成本接近 0，能在界面库加载之前先把
窗口摆出来，让用户知道「程序已经起来了，正在准备」。

设计约束（改的时候别破坏）：
  · **只用标准库** —— 本文件被入口脚本在最顶部 import，一旦它自己引入重库就白做了；
  · **纯尽力而为** —— 非 Windows、注册窗口类失败、任何异常，一律静默返回 False，
    绝不抛到调用方、也绝不阻塞启动；
  · 窗口不跑消息循环（主线程正忙着导入），靠 `UpdateWindow` 同步绘制。撑死显示
    两三秒，不到 Windows 判定「未响应」的 5 秒阈值，因此不会变灰。

踩过的坑（都在这版修掉了）：
  · `DefWindowProcW` **必须声明 argtypes/restype**，否则 LPARAM 一旦超出 c_int
    范围就抛 `OverflowError: int too long to convert`，而回调里的异常进不了
    我们的 try —— 只在控制台刷一屏红字，窗口看着正常但消息处理已废；
  · STATIC 控件的底色**不走窗口背景刷**，它的白底来自 `WM_CTLCOLORSTATIC`
    的默认返回（COLOR_WINDOW＝白）→ 必须在窗口过程里接这条消息，把背景设成
    透明（`SetBkMode(hdc, TRANSPARENT)`）并指定文字色；
  · `CreateSolidBrush` / `CreateFontW` / `CreateRoundRectRgn` / `CreateWindowExW`
    的 restype 默认是 `c_int`，句柄被截断后传给系统是未定义行为，全部显式声明。
"""
import os
import sys

_HWND = None
_LABELS = []              # [标题 label, 副标题 label]
_brush = None             # 窗口底刷（WM_CTLCOLORSTATIC 要把它还回去）
_CLASS = "AstroImageFilterSplashWnd"
_proc_ref = None          # ⚠️ 必须留住 WNDPROC 引用，否则回收后窗口回调是野指针 → 崩
_fonts = []

WM_CTLCOLORSTATIC = 0x0138
CS_DROPSHADOW = 0x00020000


def _rgb(r, g, b):
    return r | (g << 8) | (b << 16)


def start(title="AstroImageFilter", text="正在准备界面，请稍候…"):
    """弹出启动提示窗。返回 True = 已经显示（之后要调 `stop()`）。"""
    global _HWND, _proc_ref, _brush
    if _HWND is not None or not sys.platform.startswith("win"):
        return False
    # 离屏冒烟（dev.py smoke）也走这条 import 路径，但它是纯 Win32 窗口、
    # 不受 QT_QPA_PLATFORM 管 —— 这里自己让开，别在自动化里闪一下窗口
    if os.environ.get("QT_QPA_PLATFORM", "").strip().lower() in ("offscreen", "minimal"):
        return False
    try:
        import ctypes
        from ctypes import wintypes as w

        u = ctypes.windll.user32
        g = ctypes.windll.gdi32
        k = ctypes.windll.kernel32

        WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, w.HWND, w.UINT,
                                     w.WPARAM, w.LPARAM)

        class WNDCLASSEXW(ctypes.Structure):
            _fields_ = [("cbSize", w.UINT), ("style", w.UINT),
                        ("lpfnWndProc", WNDPROC),
                        ("cbClsExtra", ctypes.c_int),
                        ("cbWndExtra", ctypes.c_int),
                        ("hInstance", w.HINSTANCE), ("hIcon", w.HICON),
                        ("hCursor", w.HANDLE), ("hbrBackground", w.HBRUSH),
                        ("lpszMenuName", w.LPCWSTR), ("lpszClassName", w.LPCWSTR),
                        ("hIconSm", w.HICON)]

        # ---- 函数签名（句柄不许被截成 c_int）---- #
        u.DefWindowProcW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
        u.DefWindowProcW.restype = ctypes.c_ssize_t
        u.CreateWindowExW.restype = w.HWND
        u.CreateWindowExW.argtypes = [w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD,
                                      ctypes.c_int, ctypes.c_int,
                                      ctypes.c_int, ctypes.c_int,
                                      w.HWND, w.HMENU, w.HINSTANCE, w.LPVOID]
        g.CreateSolidBrush.argtypes = [w.COLORREF]
        g.CreateSolidBrush.restype = w.HBRUSH
        g.CreateFontW.restype = w.HFONT
        g.CreateRoundRectRgn.argtypes = [ctypes.c_int] * 6
        g.CreateRoundRectRgn.restype = w.HRGN
        g.SetBkMode.argtypes = [w.HDC, ctypes.c_int]
        g.SetTextColor.argtypes = [w.HDC, w.COLORREF]
        # 凡是「把句柄当参数传回去」的都必须声明 argtypes —— 句柄是 c_void_p，
        # 默认按 c_int 转换，一超范围就 OverflowError（WM_SETFONT 踩过）
        u.SendMessageW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
        u.SendMessageW.restype = ctypes.c_ssize_t
        u.SetWindowTextW.argtypes = [w.HWND, w.LPCWSTR]
        u.SetWindowRgn.argtypes = [w.HWND, w.HRGN, w.BOOL]
        u.ShowWindow.argtypes = [w.HWND, ctypes.c_int]
        u.UpdateWindow.argtypes = [w.HWND]
        u.DestroyWindow.argtypes = [w.HWND]

        brush = g.CreateSolidBrush(_rgb(32, 32, 34))
        _brush = brush

        @WNDPROC
        def _wndproc(hwnd, msg, wp, lp):
            # STATIC 的白底就在这里挡掉：背景透明 + 指定文字色
            if msg == WM_CTLCOLORSTATIC:
                try:
                    g.SetBkMode(wp, 1)                    # 1 = TRANSPARENT
                    g.SetTextColor(wp, _rgb(236, 236, 240))
                    return _brush
                except Exception:
                    pass
            return u.DefWindowProcW(hwnd, msg, wp, lp)
        _proc_ref = _wndproc

        hinst = k.GetModuleHandleW(None)
        wc = WNDCLASSEXW()
        wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
        wc.style = CS_DROPSHADOW                          # 自带一圈投影，不然像贴纸
        wc.lpfnWndProc = _wndproc
        wc.hInstance = hinst
        wc.hbrBackground = brush
        wc.lpszClassName = _CLASS
        if not u.RegisterClassExW(ctypes.byref(wc)):
            return False

        W, H = 360, 116
        cx = (u.GetSystemMetrics(0) - W) // 2
        cy = (u.GetSystemMetrics(1) - H) // 2
        WS_POPUP, WS_VISIBLE, WS_CHILD = 0x80000000, 0x10000000, 0x40000000
        WS_EX_TOPMOST, WS_EX_TOOLWINDOW = 0x00000008, 0x00000080
        hwnd = u.CreateWindowExW(WS_EX_TOPMOST | WS_EX_TOOLWINDOW, _CLASS, title,
                                 WS_POPUP | WS_VISIBLE, cx, cy, W, H,
                                 None, None, hinst, None)
        if not hwnd:
            return False
        # 圆角（半径 12px）：CreateRoundRectRgn 的右下要 +1，否则右/下边被切 1px
        rgn = g.CreateRoundRectRgn(0, 0, W + 1, H + 1, 24, 24)
        u.SetWindowRgn(hwnd, rgn, True)

        SS_CENTER, SW_SHOW = 0x00000001, 5
        f_big = g.CreateFontW(-21, 0, 0, 0, 600, 0, 0, 0, 1, 0, 0, 0, 0,
                              "Microsoft YaHei UI")
        f_sml = g.CreateFontW(-14, 0, 0, 0, 400, 0, 0, 0, 1, 0, 0, 0, 0,
                              "Microsoft YaHei UI")
        _fonts.extend([f_big, f_sml])
        _LABELS.clear()
        for txt, font, top, hgt in ((title, f_big, 28, 32),
                                    (text, f_sml, 68, 24)):
            lb = u.CreateWindowExW(0, "STATIC", txt,
                                   WS_CHILD | WS_VISIBLE | SS_CENTER,
                                   16, top, W - 32, hgt, hwnd, None, hinst, None)
            u.SendMessageW(lb, 0x0030, font, 1)           # WM_SETFONT
            _LABELS.append(lb)

        u.ShowWindow(hwnd, SW_SHOW)
        u.UpdateWindow(hwnd)                              # 立刻把第一帧画出来
        _HWND = hwnd
        return True
    except Exception:
        return False


def set_text(text):
    """换掉第二行文字（留给「正在读取项目…」这类阶段提示）。失败返回 False。"""
    if _HWND is None or len(_LABELS) < 2:
        return False
    try:
        import ctypes
        ctypes.windll.user32.SetWindowTextW(_LABELS[1], str(text))
        ctypes.windll.user32.UpdateWindow(_HWND)
        return True
    except Exception:
        return False


def stop():
    """关掉提示窗。任何失败都吞掉 —— 关不掉也不能影响启动。可重复调用。"""
    global _HWND
    if _HWND is None:
        return
    try:
        import ctypes
        u = ctypes.windll.user32
        u.ShowWindow(_HWND, 0)                            # SW_HIDE：先藏，视觉上立刻消失
        u.DestroyWindow(_HWND)
    except Exception:
        pass
    _HWND = None
    _LABELS.clear()
