# -*- coding: utf-8 -*-
"""app_splash —— 启动提示小窗（原生 Win32，只用标准库 ctypes；v3.1.59 改）。

它一个窗干两件事
----------------
  · **阶段一（加载中）**：入口脚本一进来就摆出来，360×116，两行居中文字。
    那 1.5 秒正卡在 `import PySide6` + `import qfluentwidgets` 上（实测：
    pass 0.41s → +PySide6 0.61s → +qfluentwidgets 1.35s），这时 Qt 窗口根本
    还不存在，所以这里用 **纯 ctypes 画 Win32 窗**，导入成本接近 0。
  · **阶段二（本版更新）**：主窗口摆上桌面后，同一个窗口原地撑大、换成
    「产品名 + 版本号 + 最近更新 + 署名 + 开始使用」——点一下就走。

v3.1.59 为什么把 Qt 那张信息卡并进来（用户：「小提示框为什么会自动弹出来？
还卡死了，版本更新的那个悬浮框不要了，合并到那个小提示框里」）
------------------------------------------------------------
旧的 `astro_gui/info_panel.py` 是个 `ApplicationModal` 的 `QDialog`：代码不等它，
但它**挡死主窗口的一切点击**。只要它没被关掉（点偏了、按钮没响应、或者它自己
被那张 `WS_EX_TOPMOST` 的小窗压在下面），用户看到的就是「界面卡死」。
现在只有这一个小窗，没有模态、没有第二张卡，也就没有能被卡住的东西。

设计约束（改的时候别破坏）
--------------------------
  · **只用标准库** —— 本文件被入口脚本在最顶部 import，自己引重库就白做了；
  · **纯尽力而为** —— 非 Windows、注册窗口类失败、任何异常一律静默返回 False，
    绝不抛给调用方、绝不阻塞启动；
  · 阶段一在主线程忙着导入，**没有消息循环**，靠 `UpdateWindow` 同步画第一帧。
    这段时间不响应点击很正常（撑死 1~2 秒）；`app.exec()` 一起来，Qt 的
    Windows 事件派发器就会把本线程的消息 Dispatch 到我们的窗口过程，按钮/ESC/
    点击就都能用了 —— 不需要另起线程或消息循环。

踩过的坑（都在这版修掉了）
--------------------------
  · `DefWindowProcW` **必须声明 argtypes/restype**，否则 LPARAM 一旦超出 c_int
    范围就抛 `OverflowError: int too long to convert`，回调里的异常进不了我们的
    try —— 结果只在控制台刷一屏红字，窗口看着正常但消息处理已经废了；
  · 凡是「把句柄当参数传回去」的都要声明 argtypes（句柄是 c_void_p，默认按
    c_int 转换，一超范围就 OverflowError，`WM_SETFONT` / `SetWindowRgn` 踩过）；
  · `CreateSolidBrush` / `CreateFontW` / `CreateRoundRectRgn` / `CreateWindowExW`
    的 restype 默认是 c_int，句柄被截断后交给系统是未定义行为，全部显式声明；
  · 自己接管重绘就别再让 `WM_ERASEBKGND` 走默认（会闪），返回 1 并在
    `WM_PAINT` 里自己填底；`BeginPaint`/`EndPaint` 成对，否则重绘死循环。
"""
import os
import sys
import time

_HWND = None
_PHASE = 0                 # 0 未启动 / 1 加载中 / 2 本版更新
_OPS = []                  # 阶段二的绘制指令（show_release 时量一次，重绘只管照着画）
_SIZE = (0, 0)             # 当前窗口尺寸
_BTN = (0, 0, 0, 0)        # 「开始使用」按钮矩形
_ARMED = 0                 # 允许响应点击的最早时刻（GetTickCount）
_PAINTED = 0               # 「真的画到屏幕上」的帧计数（首帧会因窗口未映射被丢掉）
_REL = {}                  # 阶段二文字内容
_CLASS = "AstroImageFilterSplashWnd"
_proc_ref = None           # ⚠️ 必须留住 WNDPROC 引用，否则回收后回调是野指针 → 崩
_fonts = {}
_brushes = {}

# ---- 配色（与主界面深色口径一致：底 #202022 / 正文 #dcdce0 / 次要 #9a9a9a）---- #
_C_BG = (32, 32, 34)
_C_MAIN = (245, 245, 247)
_C_BODY = (220, 220, 224)
_C_SUB = (154, 154, 154)
_C_LINE = (74, 74, 74)
_C_ACCENT = (76, 194, 255)
_C_BTN = (0, 120, 212)
_C_BTN_TXT = (255, 255, 255)

_W_LOAD, _H_LOAD = 360, 116
_W_REL = 460
_PAD = 24
_BTN_W, _BTN_H = 92, 30

WM_PAINT = 0x000F
WM_ERASEBKGND = 0x0014
WM_CLOSE = 0x0010
WM_ACTIVATE = 0x0006
WM_KEYDOWN = 0x0100
WM_LBUTTONUP = 0x0202
WM_TIMER = 0x0113
CS_DROPSHADOW = 0x00020000

DT_LEFT, DT_RIGHT, DT_CENTER = 0x0000, 0x0002, 0x0001
DT_VCENTER, DT_SINGLELINE = 0x0004, 0x0020
DT_WORDBREAK, DT_CALCRECT, DT_NOPREFIX = 0x0010, 0x0400, 0x0800

_FACE = "Microsoft YaHei UI"


def _rgb(t):
    return t[0] | (t[1] << 8) | (t[2] << 16)


# ============================ 对外接口 ============================ #

def start(title="AstroImageFilter", text="正在准备界面，请稍候…"):
    """阶段一：弹出加载小窗。返回 True = 已显示（之后由 `show_release`/`stop` 收）。"""
    global _HWND, _proc_ref, _PHASE, _SIZE, _REL, _PAINTED
    if _HWND is not None or not sys.platform.startswith("win"):
        return False
    # 离屏冒烟（dev.py smoke）也走这条 import 路径，但它是纯 Win32 窗口、不受
    # QT_QPA_PLATFORM 管 —— 这里自己让开，别在自动化里闪一下窗口
    if os.environ.get("QT_QPA_PLATFORM", "").strip().lower() in ("offscreen", "minimal"):
        return False
    # 多进程 worker（spawn 出来的子进程）一律不弹：它们会把主入口模块重新导入一遍，
    # 谁都不想在堆栈时看到屏幕上多出一排不会动的启动框。父进程里此刻还没 import
    # multiprocessing，所以这段检查在正常启动路径上不花时间。
    if "multiprocessing" in sys.modules:
        try:
            import multiprocessing as _mp
            if _mp.parent_process() is not None:
                return False
        except Exception:
            pass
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

        class PAINTSTRUCT(ctypes.Structure):
            _fields_ = [("hdc", w.HDC), ("fErase", w.BOOL), ("rcPaint", w.RECT),
                        ("fRestore", w.BOOL), ("fIncUpdate", w.BOOL),
                        ("rgbReserved", ctypes.c_byte * 32)]

        _winapi(u, g, w, ctypes, PAINTSTRUCT)

        # ---- 字体 / 画刷（一次建好，整窗复用）---- #
        _brushes["bg"] = g.CreateSolidBrush(_rgb(_C_BG))
        _brushes["line"] = g.CreateSolidBrush(_rgb(_C_LINE))
        _brushes["btn"] = g.CreateSolidBrush(_rgb(_C_BTN))
        for key, px, weight in (("big", -19, 600), ("sml", -12, 400),
                                ("body", -13, 400), ("sec", -12, 600),
                                ("btn", -12, 600)):
            _fonts[key] = g.CreateFontW(px, 0, 0, 0, weight, 0, 0, 0,
                                        1, 0, 0, 0, 0, _FACE)

        brush = _brushes["bg"]

        @WNDPROC
        def _wndproc(hwnd, msg, wp, lp):
            global _PAINTED
            try:
                if msg == WM_PAINT:
                    ps = PAINTSTRUCT()
                    hdc = u.BeginPaint(hwnd, ctypes.byref(ps))
                    try:
                        if ps.rcPaint.right > ps.rcPaint.left:
                            _paint(hdc)
                            _PAINTED += 1          # 首帧是否真的落屏，start() 靠它判
                    finally:
                        u.EndPaint(hwnd, ctypes.byref(ps))
                    return 0
                if msg == WM_ERASEBKGND:
                    return 1                      # 底自己填，别让系统再刷一遍（防闪）
                if msg == WM_ACTIVATE:
                    # 用户点到别的窗口（主界面）就当「知道了」——小窗自己走开。
                    # 加 350ms 宽限：刚 SetForegroundWindow 那一刻系统可能先发一条
                    # WA_INACTIVE 过来，别让它在用户还没看见内容时就自我了断。
                    if (wp & 0xFFFF) == 0 and _PHASE == 2:
                        try:
                            if ctypes.windll.kernel32.GetTickCount() >= _ARMED:
                                _close()
                        except Exception:
                            _close()
                    return 0
                if msg == WM_LBUTTONUP and _PHASE == 2:
                    if ctypes.windll.kernel32.GetTickCount() >= _ARMED:
                        _close()
                    return 0
                if msg == WM_KEYDOWN and wp == 0x1B:      # ESC
                    if _PHASE == 2:
                        _close()
                    return 0
                if msg == WM_TIMER and _PHASE == 2:
                    _close()                  # 兜底：没人理它也自己收，不长期占着屏幕
                    return 0
                if msg == WM_CLOSE:
                    _close()
                    return 0
            except Exception:
                # 回调里的异常绝不能冒出去（会打断消息处理）；排查时开
                # APP_SPLASH_DEBUG 看真实堆栈，正常启动不开这个开关。
                if os.environ.get("APP_SPLASH_DEBUG"):
                    import traceback
                    traceback.print_exc()
            return u.DefWindowProcW(hwnd, msg, wp, lp)
        _proc_ref = _wndproc

        hinst = k.GetModuleHandleW(None)
        wc = WNDCLASSEXW()
        wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
        wc.style = CS_DROPSHADOW                       # 自带一圈投影，不然像贴纸
        wc.lpfnWndProc = _wndproc
        wc.hInstance = hinst
        wc.hCursor = u.LoadCursorW(None, 32512)        # IDC_ARROW
        wc.hbrBackground = brush
        wc.lpszClassName = _CLASS
        if not u.RegisterClassExW(ctypes.byref(wc)):
            return False

        W, H = _W_LOAD, _H_LOAD
        cx = (u.GetSystemMetrics(0) - W) // 2
        cy = (u.GetSystemMetrics(1) - H) // 2
        WS_POPUP, WS_VISIBLE = 0x80000000, 0x10000000
        WS_EX_TOPMOST, WS_EX_TOOLWINDOW = 0x00000008, 0x00000080
        hwnd = u.CreateWindowExW(WS_EX_TOPMOST | WS_EX_TOOLWINDOW, _CLASS, title,
                                 WS_POPUP | WS_VISIBLE, cx, cy, W, H,
                                 None, None, hinst, None)
        if not hwnd:
            return False
        _HWND = hwnd
        _PHASE = 1
        _PAINTED = 0
        _SIZE = (W, H)
        _REL = {"title": title, "text": text}
        _round(hwnd, W, H)

        u.ShowWindow(hwnd, 5)                         # SW_SHOW
        # ⚠️ 这一步不能省：创建完窗口，「真正可见」是系统**异步**完成的，而推进
        # 它只有靠本线程**取消息**。不抽消息的话窗口会一直没映射——BeginPaint 拿到
        # 的 rcPaint 是空的（0,0,0,0），WM_PAINT 来了也什么都画不出来，屏幕上就是
        # 一个纯黑框，而且要等到后面 app.exec() 起来才「突然出现」。v3.1.55 那张
        # 小窗就是这样晚了一拍，正好压在主界面和更新卡上，看着像卡死。
        # 这里自己抽一小段消息（此刻全进程只有我们这一个窗口，抢不到别人的）。
        _pump_until_painted(u, w, ctypes, 0.40)
        if not _PAINTED:                              # 兜底：万一没抽到，至少标脏重画
            u.InvalidateRect(hwnd, None, True)
            u.UpdateWindow(hwnd)
        return True
    except Exception:
        if os.environ.get("APP_SPLASH_DEBUG"):     # 排查用：正常启动不开这个开关
            import traceback
            traceback.print_exc()
        _HWND, _PHASE = None, 0
        return False


def show_release(version="", items=None, author="", product="",
                 subtitle="", section="", title=None):
    """阶段二：把同一个窗口换成「版本 + 本版更新 + 署名」。

    在 `app.exec()` **之前**调用；之后 Qt 的事件循环会把点击/按键派发进来。
    任何异常都吞掉 —— 一个提示窗弹不出来，绝不能把启动带崩。
    """
    global _PHASE, _OPS, _SIZE, _ARMED
    if _HWND is None:
        return False
    try:
        import ctypes
        from ctypes import wintypes as w

        u = ctypes.windll.user32
        g = ctypes.windll.gdi32

        rel = {"product": product or _REL.get("title") or "AstroImageFilter",
               "version": ("v" + str(version)) if version else "",
               "subtitle": subtitle or "",
               "section": section or "本版更新",
               "items": [str(t) for t in (items or [])],
               "author": author or ""}

        hdc = u.GetDC(_HWND)
        try:
            ops, total_h = _build(hdc, ctypes, w, u, g, rel)
        finally:
            u.ReleaseDC(_HWND, hdc)

        W = _W_REL
        cx = (u.GetSystemMetrics(0) - W) // 2
        cy = (u.GetSystemMetrics(1) - total_h) // 2
        u.SetWindowPos(_HWND, -1, cx, cy, W, total_h, 0x0040)   # HWND_TOPMOST|SWP_SHOWWINDOW
        _round(_HWND, W, total_h)
        _OPS = ops
        _SIZE = (W, total_h)
        _PHASE = 2
        _REL = rel
        # 给 350ms 的宽限：加载期排队的点击别一进事件循环就把窗关了
        try:
            _ARMED = ctypes.windll.kernel32.GetTickCount() + 350
        except Exception:
            _ARMED = 0
        u.InvalidateRect(_HWND, None, True)
        u.RedrawWindow(_HWND, None, None, 0x0001 | 0x0004 | 0x0100)
        u.UpdateWindow(_HWND)
        try:
            u.SetForegroundWindow(_HWND)
            u.SetTimer(_HWND, 1, 120000, None)      # 2 分钟兜底自动收
        except Exception:
            pass
        return True
    except Exception:
        if os.environ.get("APP_SPLASH_DEBUG"):
            import traceback
            traceback.print_exc()
        return False


def set_text(text):
    """阶段一换第二行文字（失败/已进阶段二都返回 False）。"""
    if _HWND is None or _PHASE != 1:
        return False
    try:
        import ctypes
        _REL["text"] = str(text)
        u = ctypes.windll.user32
        u.InvalidateRect(_HWND, None, False)
        u.UpdateWindow(_HWND)
        return True
    except Exception:
        if os.environ.get("APP_SPLASH_DEBUG"):
            import traceback
            traceback.print_exc()
        return False


def stop():
    """关掉小窗。任何失败都吞掉 —— 关不掉也不能影响启动。可重复调用。"""
    _close()


# ============================ 内部实现 ============================ #

def _winapi(u, g, w, ctypes, PAINTSTRUCT):
    """集中声明签名：句柄一律显式声明，别让 ctypes 按 c_int 截断。"""
    u.DefWindowProcW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
    u.DefWindowProcW.restype = ctypes.c_ssize_t
    u.CreateWindowExW.restype = w.HWND
    u.CreateWindowExW.argtypes = [w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD,
                                  ctypes.c_int, ctypes.c_int,
                                  ctypes.c_int, ctypes.c_int,
                                  w.HWND, w.HMENU, w.HINSTANCE, w.LPVOID]
    u.SendMessageW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
    u.SendMessageW.restype = ctypes.c_ssize_t
    u.SetWindowTextW.argtypes = [w.HWND, w.LPCWSTR]
    u.SetWindowRgn.argtypes = [w.HWND, w.HRGN, w.BOOL]
    u.ShowWindow.argtypes = [w.HWND, ctypes.c_int]
    u.DestroyWindow.argtypes = [w.HWND]
    u.UpdateWindow.argtypes = [w.HWND]
    u.InvalidateRect.argtypes = [w.HWND, ctypes.c_void_p, w.BOOL]
    u.PeekMessageW.argtypes = [ctypes.POINTER(w.MSG), w.HWND, w.UINT, w.UINT, w.UINT]
    u.PeekMessageW.restype = w.BOOL
    u.TranslateMessage.argtypes = [ctypes.POINTER(w.MSG)]
    u.DispatchMessageW.argtypes = [ctypes.POINTER(w.MSG)]
    u.DispatchMessageW.restype = ctypes.c_ssize_t
    u.RedrawWindow.argtypes = [w.HWND, ctypes.c_void_p, w.HRGN, w.UINT]
    u.GetDC.argtypes = [w.HWND]
    u.GetDC.restype = w.HDC
    u.ReleaseDC.argtypes = [w.HWND, w.HDC]
    u.SetWindowPos.argtypes = [w.HWND, w.HWND, ctypes.c_int, ctypes.c_int,
                               ctypes.c_int, ctypes.c_int, w.UINT]
    u.SetForegroundWindow.argtypes = [w.HWND]
    u.SetTimer.argtypes = [w.HWND, ctypes.c_size_t, w.UINT, ctypes.c_void_p]
    u.KillTimer.argtypes = [w.HWND, ctypes.c_size_t]
    u.BeginPaint.argtypes = [w.HWND, ctypes.POINTER(PAINTSTRUCT)]
    u.BeginPaint.restype = w.HDC
    u.EndPaint.argtypes = [w.HWND, ctypes.POINTER(PAINTSTRUCT)]
    u.FillRect.argtypes = [w.HDC, ctypes.POINTER(w.RECT), w.HBRUSH]
    u.DrawTextW.argtypes = [w.HDC, w.LPCWSTR, ctypes.c_int,
                            ctypes.POINTER(w.RECT), w.UINT]
    u.DrawTextW.restype = ctypes.c_int
    g.RoundRect.argtypes = [w.HDC, ctypes.c_int, ctypes.c_int,
                            ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int]
    g.RoundRect.restype = w.BOOL
    u.LoadCursorW.argtypes = [w.HINSTANCE, ctypes.c_void_p]
    u.LoadCursorW.restype = w.HANDLE
    g.CreateSolidBrush.argtypes = [w.COLORREF]
    g.CreateSolidBrush.restype = w.HBRUSH
    g.CreateRoundRectRgn.argtypes = [ctypes.c_int] * 6
    g.CreateRoundRectRgn.restype = w.HRGN
    g.CreateFontW.argtypes = [ctypes.c_int] * 13 + [w.LPCWSTR]
    g.CreateFontW.restype = w.HFONT
    g.SelectObject.argtypes = [w.HDC, w.HANDLE]
    g.SelectObject.restype = w.HANDLE
    g.SetBkMode.argtypes = [w.HDC, ctypes.c_int]
    g.SetTextColor.argtypes = [w.HDC, w.COLORREF]


def _pump_until_painted(u, w, ctypes, budget):
    """抽一小段消息，直到真的画上一帧（或超出时间预算）。

    没有消息循环的小窗必须靠这一步把自己「顶」出来：窗口的映射是系统异步做的，
    只有本线程取消息时才会推进；`WM_PAINT` 同样要派发出去才会执行。
    """
    msg = w.MSG()
    end = time.time() + budget
    while time.time() < end:
        if u.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):   # 1 = PM_REMOVE
            u.TranslateMessage(ctypes.byref(msg))
            u.DispatchMessageW(ctypes.byref(msg))
        else:
            time.sleep(0.004)
        if _PAINTED:
            return True
    return bool(_PAINTED)


def _round(hwnd, W, H):
    """圆角（半径 12px）。右下要 +1，否则右/下边被切掉 1px。"""
    try:
        import ctypes
        g = ctypes.windll.gdi32
        rgn = g.CreateRoundRectRgn(0, 0, W + 1, H + 1, 24, 24)
        ctypes.windll.user32.SetWindowRgn(hwnd, rgn, True)
    except Exception:
        pass


def _close():
    global _HWND, _PHASE, _OPS
    hwnd = _HWND
    if hwnd is None:
        return
    _HWND = None
    _PHASE = 0
    _OPS = []
    try:
        import ctypes
        u = ctypes.windll.user32
        u.KillTimer(hwnd, 1)
        u.ShowWindow(hwnd, 0)                 # SW_HIDE：先藏，视觉上立刻消失
        u.DestroyWindow(hwnd)
    except Exception:
        pass


def _paint(hdc):
    import ctypes
    from ctypes import wintypes as w
    u = ctypes.windll.user32
    g = ctypes.windll.gdi32
    W, H = _SIZE
    rc = w.RECT(0, 0, W, H)
    u.FillRect(hdc, ctypes.byref(rc), _brushes["bg"])
    g.SetBkMode(hdc, 1)                       # TRANSPARENT
    if _PHASE == 1:
        _paint_loading(hdc, ctypes, w, u, g, W, H)
    elif _PHASE == 2:
        _paint_ops(hdc, ctypes, w, u, g)


def _paint_loading(hdc, ctypes, w, u, g, W, H):
    g.SelectObject(hdc, _fonts["big"])
    g.SetTextColor(hdc, _rgb(_C_MAIN))
    rc = w.RECT(16, 26, W - 16, 60)
    u.DrawTextW(hdc, str(_REL.get("title") or "AstroImageFilter"), -1,
                ctypes.byref(rc), DT_CENTER | DT_SINGLELINE | DT_VCENTER | DT_NOPREFIX)
    g.SelectObject(hdc, _fonts["body"])
    g.SetTextColor(hdc, _rgb(_C_SUB))
    rc = w.RECT(16, 64, W - 16, 90)
    u.DrawTextW(hdc, str(_REL.get("text") or ""), -1,
                ctypes.byref(rc), DT_CENTER | DT_SINGLELINE | DT_VCENTER | DT_NOPREFIX)


def _paint_ops(hdc, ctypes, w, u, g):
    for op in _OPS:
        kind = op[0]
        if kind == "text":
            _, fkey, color, l, t, r, b, flags, txt = op
            g.SelectObject(hdc, _fonts[fkey])
            g.SetTextColor(hdc, _rgb(color))
            rc = w.RECT(int(l), int(t), int(r), int(b))
            u.DrawTextW(hdc, txt, -1, ctypes.byref(rc), flags)
        elif kind == "fill":
            _, bkey, l, t, r, b = op
            rc = w.RECT(int(l), int(t), int(r), int(b))
            u.FillRect(hdc, ctypes.byref(rc), _brushes[bkey])
        elif kind == "round":
            _, bkey, l, t, r, b, radius = op
            g.SelectObject(hdc, _brushes[bkey])
            g.RoundRect(hdc, int(l), int(t), int(r), int(b), radius, radius)


def _measure(hdc, ctypes, w, u, g, fkey, txt, width):
    """按给定宽度折行量高度（DT_CALCRECT）。"""
    g.SelectObject(hdc, _fonts[fkey])
    rc = w.RECT(0, 0, int(width), 0)
    u.DrawTextW(hdc, txt, -1, ctypes.byref(rc),
                DT_LEFT | DT_WORDBREAK | DT_CALCRECT | DT_NOPREFIX)
    return max(12, int(rc.bottom - rc.top))


def _build(hdc, ctypes, w, u, g, rel):
    """量一次、生成绘制指令 + 总高。之后每次重绘照着画，保证前后一致。"""
    global _BTN
    ops = []
    W = _W_REL
    inner = W - _PAD * 2
    y = _PAD

    # ---- 标题行：产品名（左）+ 版本号（右，主色）---- #
    right = W - _PAD
    ops.append(("text", "big", _C_MAIN, _PAD, y, right, y + 28,
                DT_LEFT | DT_SINGLELINE | DT_VCENTER | DT_NOPREFIX, rel["product"]))
    if rel["version"]:
        ops.append(("text", "sml", _C_ACCENT, right - 96, y + 4, right, y + 28,
                    DT_RIGHT | DT_SINGLELINE | DT_VCENTER | DT_NOPREFIX, rel["version"]))
    y += 28
    if rel["subtitle"]:
        y += 2
        ops.append(("text", "sml", _C_SUB, _PAD, y, W - _PAD, y + 18,
                    DT_LEFT | DT_SINGLELINE | DT_VCENTER | DT_NOPREFIX, rel["subtitle"]))
        y += 18
    y += 12
    ops.append(("fill", "line", _PAD, y, W - _PAD, y + 1))
    y += 1 + 12

    # ---- 本版更新 ----
    ops.append(("text", "sec", _C_ACCENT, _PAD, y, W - _PAD, y + 18,
                DT_LEFT | DT_SINGLELINE | DT_VCENTER | DT_NOPREFIX, rel["section"]))
    y += 18 + 8

    items = rel["items"] or ["本版无更新说明"]
    for txt in items:
        line = "· " + txt
        hh = _measure(hdc, ctypes, w, u, g, "body", line, inner)
        ops.append(("text", "body", _C_BODY, _PAD, y, W - _PAD, y + hh,
                    DT_LEFT | DT_WORDBREAK | DT_NOPREFIX, line))
        y += hh + 8
    y += 4
    ops.append(("fill", "line", _PAD, y, W - _PAD, y + 1))
    y += 1 + 14

    # ---- 底栏：署名（左）+ 开始使用（右）---- #
    sign = ("作者：" + rel["author"]) if rel["author"] else rel["product"]
    ops.append(("text", "sml", _C_SUB, _PAD, y + 6, W - _PAD - _BTN_W - 12, y + 24,
                DT_LEFT | DT_SINGLELINE | DT_VCENTER | DT_NOPREFIX, sign))
    bl, bt = W - _PAD - _BTN_W, y
    ops.append(("round", "btn", bl, bt, bl + _BTN_W, bt + _BTN_H, 6))
    ops.append(("text", "btn", _C_BTN_TXT, bl, bt, bl + _BTN_W, bt + _BTN_H,
                DT_CENTER | DT_SINGLELINE | DT_VCENTER | DT_NOPREFIX, "开始使用"))
    _BTN = (bl, bt, bl + _BTN_W, bt + _BTN_H)
    y += _BTN_H + _PAD

    return ops, int(y)
