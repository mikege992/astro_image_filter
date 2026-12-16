# -*- coding: utf-8 -*-
"""app_splash —— 启动提示小窗（原生 Win32，只用标准库 ctypes；v3.1.62 改）。

一张卡，从头到尾不变
--------------------
  · 入口脚本一进来就摆出来，**第一帧就是完整内容**：产品名 + 版本号 + 本版更新
    + 署名，尺寸一次到位；之后不再变大、不再换位置，也不会再冒出第二张卡。
  · 那 1.5 秒正卡在 `import PySide6` + `import qfluentwidgets` 上（实测：
    pass 0.41s → +PySide6 0.61s → +qfluentwidgets 1.35s），这时 Qt 窗口根本
    还不存在，所以这里用 **纯 ctypes 画 Win32 窗**，导入成本接近 0。
  · 底部那行在加载期是「正在准备界面，请稍候…」；`set_ready()` 把它**原地**
    换成「开始使用」按钮（行高相同，所以窗口尺寸不变）。点一下或按 ESC 就走。

为什么只有一张卡
----------------
  v3.1.59 之前是两张：一张原生小窗 + 一张 `ApplicationModal` 的 `QDialog`
  （`astro_gui/info_panel.py`）。后者代码不等它，却**挡死主窗口的一切点击**，
  只要没被关掉，用户看到的就是「界面卡死」——所以那张卡直接删了。
  v3.1.59 把它们并成「一个小窗、两个阶段」，但阶段二仍会**撑大换内容**，看着
  还是「又弹出一张版本卡」；v3.1.62 起取消阶段二：内容从一开始就在卡里，
  变化的只有底部那一行。没有模态、没有第二张卡，也就没有能被卡住的东西。

设计约束（改的时候别破坏）
--------------------------
  · **只用标准库** —— 本文件被入口脚本在最顶部 import，自己引重库就白做了；
  · **纯尽力而为** —— 非 Windows、注册窗口类失败、任何异常一律静默返回 False，
    绝不抛给调用方、绝不阻塞启动；
  · v3.1.238：窗口建在**独立线程**里，自己跑 `GetMessage` 循环 —— 主线程忙着
    导入/建界面时，这张卡的滚动条、滚轮、拖动、关闭也一直有响应（此前没有消息
    循环，加载期间整张卡是死的）。`set_ready()` / `stop()` 从主线程分别用
    `SendMessageW` / `PostMessageW` 把动作交给窗口线程执行。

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
from i18n import t  # i18n
import ctypes
import importlib.util
import os
import sys
import threading

_HWND = None
_PHASE = 0                 # 0 未启动 / 1 已显示（加载中，还不收点击）/ 2 已就绪（点一下就走）
_OPS = []                  # 绘制指令（显示前量一次，重绘只管照着画）
_SIZE = (0, 0)             # 当前窗口尺寸
_BTN = (0, 0, 0, 0)        # 「开始使用」按钮矩形
_ARMED = 0                 # 允许响应点击的最早时刻（GetTickCount）
_START_EV = threading.Event()   # 窗口线程已 ShowWindow（成功或失败都 set，给 start() 解阻塞）
_PAINT_EV = threading.Event()   # 首帧真的画到屏幕上
_START_OK = False
_SPAWNED = False
_REL = {}                  # 卡面文字内容（产品名/版本/更新条目/署名/底部状态）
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
WM_VSCROLL = 0x0115
WM_MOUSEWHEEL = 0x020A
WM_APP = 0x8000
WM_APP_CLOSE = WM_APP + 1   # 主线程 → 窗口线程：收起小窗
WM_APP_READY = WM_APP + 2   # 主线程 → 窗口线程：原地换成「开始使用」
CS_DROPSHADOW = 0x00020000

# ---- v3.1.144：内容超高时的滚动（用户 2026-10-27：「启动卡可以缩掉一些高度，用滑块」）---- #
_SCROLL_Y = 0        # 当前滚动位置（0 = 顶部）
_SCROLL_MAX = 0      # 最大滚动量；0 表示不需要滚动
_CONTENT_H = 0       # 分界标记的 y（可滚内容区的高度）
_WIN_H = 0           # 窗口实际高度（可能比内容矮）
_TOTAL_H = 0         # 内容总高（与窗口高无关）
_MAX_H_REL = 620     # 窗口高度上限：超过这个就出现竖向滚动条

DT_LEFT, DT_RIGHT, DT_CENTER = 0x0000, 0x0002, 0x0001
DT_VCENTER, DT_SINGLELINE = 0x0004, 0x0020
DT_WORDBREAK, DT_CALCRECT, DT_NOPREFIX = 0x0010, 0x0400, 0x0800

_FACE = "Microsoft YaHei UI"


def _rgb(t):
    return t[0] | (t[1] << 8) | (t[2] << 16)


# ============================ 对外接口 ============================ #

def start(status=t("正在准备界面，请稍候…")):
    """摆出唯一的提示卡：第一帧就是完整内容（版本 / 本版更新 / 署名）。

    v3.1.238：窗口与消息循环跑在独立线程里（`splash-ui`）——主线程加载 PySide6、
    建主界面期间，这张卡的滚动条、滚轮、拖动都一直有响应。

    Args:
        status: 底部左栏在加载期显示的文字；`set_ready()` 之后换成「开始使用」。

    Returns:
        True = 已显示（之后由 `set_ready` / `stop` 收）；已经显示过、非 Windows、
        离屏冒烟、多进程 worker 一律 False。
    """
    global _SPAWNED, _START_OK
    if _SPAWNED or _HWND is not None or not sys.platform.startswith("win"):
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
    _SPAWNED = True
    _START_OK = False
    _START_EV.clear()
    _PAINT_EV.clear()
    try:
        t = threading.Thread(target=_ui_thread, args=(status,),
                             name="splash-ui", daemon=True)
        t.start()
    except Exception:
        _SPAWNED = False
        return False
    # 等窗口真的摆上桌面（和旧版一样，先把小窗顶出来再让主线程去导入重库）
    _START_EV.wait(1.0)
    if _START_OK:
        _PAINT_EV.wait(0.25)
    return bool(_START_OK)


def _ui_thread(status):
    """窗口线程：建窗 → 画第一帧 → 跑自己的 GetMessage 循环直到被要求收起。"""
    global _HWND, _PHASE, _OPS, _REL, _SIZE, _START_OK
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

        # ---- 字体 / 画刷（一次建好，整窗复用；都归本线程）---- #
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
            try:
                if msg == WM_PAINT:
                    ps = PAINTSTRUCT()
                    hdc = u.BeginPaint(hwnd, ctypes.byref(ps))
                    try:
                        if ps.rcPaint.right > ps.rcPaint.left:
                            _paint(hdc)
                            _PAINT_EV.set()        # 首帧真的落到屏幕上了
                    finally:
                        u.EndPaint(hwnd, ctypes.byref(ps))
                    return 0
                if msg == WM_ERASEBKGND:
                    return 1                      # 底自己填，别让系统再刷一遍（防闪）
                if msg == WM_APP_READY:
                    return _do_ready(ctypes, w, u, g, hwnd)
                if msg in (WM_VSCROLL, WM_MOUSEWHEEL):
                    # v3.1.144：滚轮 / 滚动条 —— 只滚内容区，底栏钉住不动
                    _on_scroll_msg(u, ctypes, msg, wp, lp)
                    return 0
                if msg == WM_ACTIVATE:
                    # 用户点到别的窗口（主界面）就当「知道了」——小窗自己走开。
                    # 加 350ms 宽限：刚 SetForegroundWindow 那一刻系统可能先发一条
                    # WA_INACTIVE 过来，别让它在用户还没看见内容时就自我了断。
                    if (wp & 0xFFFF) == 0 and _PHASE == 2:
                        try:
                            if k.GetTickCount() >= _ARMED:
                                _close()
                        except Exception:
                            _close()
                    return 0
                if msg == WM_LBUTTONUP and _PHASE == 2:
                    if k.GetTickCount() >= _ARMED:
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
            return

        # ---- 量版式：窗口一出生就是最终尺寸，之后不再变大 ----
        rel = _read_text(status=status)
        hdc = u.GetDC(None)                           # 还没有窗口，借屏幕 DC 量字宽
        try:
            ops, total_h, content_h = _build(hdc, ctypes, w, u, g, rel, ready=False)
        finally:
            u.ReleaseDC(None, hdc)

        # ★ v3.1.144：窗口高度封顶（`_MAX_H_REL`，且不超过屏幕可用高的 3/4）——
        #   内容比它高就出现竖向滚动条，底栏仍钉在窗口底部。
        _set_geom(total_h, content_h, u.GetSystemMetrics(1))
        W, H = _win_w(), _WIN_H
        cx = (u.GetSystemMetrics(0) - W) // 2
        cy = (u.GetSystemMetrics(1) - H) // 2
        WS_POPUP, WS_VISIBLE = 0x80000000, 0x10000000
        WS_VSCROLL = 0x00200000
        WS_EX_TOPMOST, WS_EX_TOOLWINDOW = 0x00000008, 0x00000080
        style = WS_POPUP | WS_VISIBLE | (WS_VSCROLL if _SCROLL_MAX > 0 else 0)
        hwnd = u.CreateWindowExW(WS_EX_TOPMOST | WS_EX_TOOLWINDOW, _CLASS,
                                 rel["product"],
                                 style, cx, cy, W, H,
                                 None, None, hinst, None)
        if not hwnd:
            return
        # ⚠️ 这几个全局必须在 ShowWindow **之前**就位：WM_PAINT 一到就要照着画
        _HWND = hwnd
        _OPS = ops
        _REL = rel
        _PHASE = 1
        _SIZE = (W, H)
        _round(hwnd, W, H)
        _apply_scrollbar(u, ctypes)

        u.ShowWindow(hwnd, 5)                         # SW_SHOW
        _START_OK = True
        _START_EV.set()

        # ★ v3.1.238：自己跑消息循环。主线程此刻正在导入 PySide6 / 建主界面，
        #   这里必须一直取消息，WM_PAINT / WM_VSCROLL / WM_MOUSEWHEEL / 滚动条
        #   拖动才会被及时派发 —— 否则整张卡就像死了一样。
        msg = w.MSG()
        while True:
            r = u.GetMessageW(ctypes.byref(msg), None, 0, 0)
            if r <= 0:
                break
            if msg.message == WM_APP_CLOSE:
                break
            u.TranslateMessage(ctypes.byref(msg))
            u.DispatchMessageW(ctypes.byref(msg))
        # 退出循环：收起并销毁窗口（必须由创建它的线程来做）
        try:
            u.KillTimer(hwnd, 1)
            if u.IsWindow(hwnd):
                u.DestroyWindow(hwnd)
        except Exception:
            pass
        _HWND = None
        _PHASE = 0
    except Exception:
        if os.environ.get("APP_SPLASH_DEBUG"):     # 排查用：正常启动不开这个开关
            import traceback
            traceback.print_exc()
        _HWND, _PHASE = None, 0
    finally:
        _START_EV.set()


def _do_ready(ctypes, w, u, g, hwnd):
    """（窗口线程里执行）主界面就绪：原地换底栏、必要时重排尺寸并刷新。"""
    global _OPS, _SIZE, _PHASE, _ARMED
    try:
        hdc = u.GetDC(hwnd)
        try:
            ops, total_h, content_h = _build(hdc, ctypes, w, u, g, _REL, ready=True)
        finally:
            u.ReleaseDC(hwnd, hdc)

        _OPS = ops
        # v3.1.144：高度仍按「封顶 + 滚动」的规则算。正常情况两版底栏同高、尺寸不变；
        # 若文案换行把内容撑高了，就按新高度重排（该长高就长高，该出滚动条就出）。
        _set_geom(total_h, content_h, u.GetSystemMetrics(1))
        if _WIN_H != _SIZE[1]:
            W = _win_w()
            cx = (u.GetSystemMetrics(0) - W) // 2
            cy = (u.GetSystemMetrics(1) - _WIN_H) // 2
            WS_VSCROLL = 0x00200000
            u.SetWindowPos(hwnd, -1, cx, cy, W, _WIN_H,
                           0x0040 | (0x0002 if _SCROLL_MAX > 0 else 0))
            _round(hwnd, W, _WIN_H)
            _SIZE = (W, _WIN_H)
            _apply_scrollbar(u, ctypes)
        _PHASE = 2
        # 给 350ms 的宽限：加载期排队的点击别一进事件循环就把窗关了
        try:
            _ARMED = ctypes.windll.kernel32.GetTickCount() + 350
        except Exception:
            _ARMED = 0
        u.InvalidateRect(hwnd, None, True)
        u.RedrawWindow(hwnd, None, None, 0x0001 | 0x0004 | 0x0100)
        u.UpdateWindow(hwnd)
        try:
            u.SetForegroundWindow(hwnd)
            u.SetTimer(hwnd, 1, 120000, None)      # 2 分钟兜底自动收
        except Exception:
            pass
        return 1
    except Exception:
        if os.environ.get("APP_SPLASH_DEBUG"):
            import traceback
            traceback.print_exc()
        return 0


def set_ready():
    """主界面已就绪：把底部那行**原地**换成「开始使用」（窗口尺寸不变）。

    v3.1.238：真正的重排/重画交给窗口线程（`WM_APP_READY`），这里同步等它做完。
    任何异常都吞掉 —— 一个提示窗收不了尾，绝不能把启动带崩。
    """
    hwnd = _HWND
    if hwnd is None:
        return False
    try:
        import ctypes
        from ctypes import wintypes as w

        u = ctypes.windll.user32
        u.SendMessageW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
        u.SendMessageW.restype = ctypes.c_ssize_t
        return bool(u.SendMessageW(hwnd, WM_APP_READY, 0, 0))
    except Exception:
        if os.environ.get("APP_SPLASH_DEBUG"):
            import traceback
            traceback.print_exc()
        return False


def _read_text(status=""):
    """从 `astro_gui/version.py` 与 `astro_gui/whatsnew.py` 取卡面文字。

    这两个模块只有纯文字、不 import 任何东西，所以**按文件路径直接执行**，不经过
    包 `astro_gui`——它的 `__init__` 会拖进 PySide6，而本文件存在的意义就是抢在
    那 1.5 秒之前把画布摆上屏幕。任何一步失败都退回兜底文案，绝不抛。

    Returns:
        dict: product / version / subtitle / section / items / author / status。
    """
    rel = {"product": "AstroImageFilter", "version": "", "subtitle": "",
           "section": t("本版更新"), "items": [], "author": "", "status": status}
    here = os.path.dirname(os.path.abspath(__file__))
    for name in ("version", "whatsnew"):
        try:
            path = os.path.join(here, "astro_gui", name + ".py")
            spec = importlib.util.spec_from_file_location("_splash_" + name, path)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
        except Exception:
            continue
        if name == "version":
            v = str(getattr(mod, "__version__", "") or "")
            rel["version"] = ("v" + v) if v else ""
        else:
            rel["product"] = str(getattr(mod, "PRODUCT", "") or rel["product"])
            rel["subtitle"] = str(getattr(mod, "SUBTITLE", "") or "")
            rel["section"] = str(getattr(mod, "LATEST_TITLE", "") or rel["section"])
            rel["author"] = str(getattr(mod, "AUTHOR", "") or "")
            rel["items"] = [str(t) for t in (getattr(mod, "LATEST", []) or [])]
    return rel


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
    u.GetMessageW.argtypes = [ctypes.POINTER(w.MSG), w.HWND, w.UINT, w.UINT]
    u.GetMessageW.restype = ctypes.c_int
    u.PostMessageW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
    u.PostMessageW.restype = w.BOOL
    u.IsWindow.argtypes = [w.HWND]
    u.IsWindow.restype = w.BOOL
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


def _round(hwnd, W, H):
    """圆角（半径 12px）。右下要 +1，否则右/下边被切掉 1px。"""
    try:
        import ctypes
        g = ctypes.windll.gdi32
        rgn = g.CreateRoundRectRgn(0, 0, W + 1, H + 1, 24, 24)
        ctypes.windll.user32.SetWindowRgn(hwnd, rgn, True)
    except Exception:
        pass


# --------------------------------------------------------------------------- #
# v3.1.144：滚动（内容超高时）
#   用户 2026-10-27：「启动卡可以缩掉一些高度，用滑块」。
#   做法＝Win32 原生竖滚动条（`WS_VSCROLL` + `SCROLLINFO`），底栏不跟着滚。
# --------------------------------------------------------------------------- #
class _SCROLLINFO(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_uint), ("fMask", ctypes.c_uint),
                ("nMin", ctypes.c_int), ("nMax", ctypes.c_int),
                ("nPage", ctypes.c_uint), ("nPos", ctypes.c_int),
                ("nTrackPos", ctypes.c_int)]


def _set_geom(total_h, content_h, screen_h):
    """算窗口高与可滚量（v3.1.144）。

    窗口高 = min(内容总高, 上限)；上限取 `_MAX_H_REL` 与「屏幕可用高的 3/4」里更小的，
    小屏笔记本上不至于把整块屏幕糊住。
    """
    global _TOTAL_H, _CONTENT_H, _WIN_H, _SCROLL_MAX, _SCROLL_Y
    _TOTAL_H = int(total_h)
    _CONTENT_H = int(content_h)
    cap = min(_MAX_H_REL, max(320, int(max(0, screen_h) * 0.75)))
    _WIN_H = min(_TOTAL_H, cap)
    _SCROLL_MAX = max(0, _TOTAL_H - _WIN_H)
    if _SCROLL_Y > _SCROLL_MAX:
        _SCROLL_Y = _SCROLL_MAX


def _win_w():
    """窗口宽度：有滚动条时多留 17px，保证内容区仍是 `_W_REL`（滚动条占右侧）。"""
    return _W_REL + (17 if _SCROLL_MAX > 0 else 0)


def _apply_scrollbar(u, ctypes):
    """把范围告诉系统滚动条（失败就当没有，不影响主流程）。"""
    if not _HWND:
        return
    try:
        si = _SCROLLINFO()
        si.cbSize = ctypes.sizeof(_SCROLLINFO)
        # SIF_RANGE | SIF_PAGE | SIF_POS | SIF_DISABLENOSCROLL
        si.fMask = 0x0001 | 0x0002 | 0x0004 | 0x0010
        si.nMin = 0
        si.nMax = max(0, _TOTAL_H - 1)
        si.nPage = _WIN_H
        si.nPos = _SCROLL_Y
        u.SetScrollInfo(_HWND, 1, ctypes.byref(si), True)      # SB_VERT = 1
    except Exception:
        pass


def _scroll_to(y, u):
    """滚到指定位置并按需重画。"""
    global _SCROLL_Y
    if _SCROLL_MAX <= 0:
        return
    new = max(0, min(_SCROLL_MAX, int(y)))
    if new == _SCROLL_Y:
        return
    _SCROLL_Y = new
    try:
        u.SetScrollPos(_HWND, 1, new, True)
    except Exception:
        pass
    try:
        u.InvalidateRect(_HWND, None, False)
    except Exception:
        pass


def _on_scroll_msg(u, ctypes, msg, wp, lp):
    """处理 WM_VSCROLL / WM_MOUSEWHEEL。"""
    if _SCROLL_MAX <= 0:
        return
    if msg == WM_MOUSEWHEEL:
        d = int(wp >> 16)
        if d >= 0x8000:
            d -= 0x10000
        _scroll_to(_SCROLL_Y - (d // 120) * 48, u)
        return
    code = int(wp) & 0xFFFF
    pos = int(lp)
    if pos >= 0x8000:
        pos -= 0x10000
    if code == 0:                      # SB_LINEUP
        _scroll_to(_SCROLL_Y - 32, u)
    elif code == 1:                    # SB_LINEDOWN
        _scroll_to(_SCROLL_Y + 32, u)
    elif code == 2:                    # SB_PAGEUP
        _scroll_to(_SCROLL_Y - max(32, _WIN_H // 2), u)
    elif code == 3:                    # SB_PAGEDOWN
        _scroll_to(_SCROLL_Y + max(32, _WIN_H // 2), u)
    elif code == 4:                    # SB_THUMBPOSITION
        _scroll_to(pos, u)
    elif code == 5:                    # SB_THUMBTRACK
        _scroll_to(pos, u)
    elif code == 6:                    # SB_TOP
        _scroll_to(0, u)
    elif code == 7:                    # SB_BOTTOM
        _scroll_to(_SCROLL_MAX, u)


def _close():
    """收起小窗：通知窗口线程退出消息循环，由它在自己线程里销毁窗口。

    v3.1.238：窗口建在 `splash-ui` 线程，Win32 要求 DestroyWindow 必须由创建
    窗口的线程调用，所以这里只投一条 `WM_APP_CLOSE`（非阻塞，任何线程都能调）。
    """
    global _HWND, _PHASE
    hwnd = _HWND
    if hwnd is None:
        return
    _HWND = None
    _PHASE = 0
    try:
        import ctypes
        from ctypes import wintypes as w
        u = ctypes.windll.user32
        u.PostMessageW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
        u.PostMessageW.restype = w.BOOL
        u.PostMessageW(hwnd, WM_APP_CLOSE, 0, 0)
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
    if _PHASE in (1, 2):                      # 只有一种版式，就绪只换底栏那一行
        _paint_ops(hdc, ctypes, w, u, g)


def _paint_ops(hdc, ctypes, w, u, g):
    """按 ops 绘制（v3.1.144：内容区可滚动、底栏固定）。

    分两段：`("mark",)` 之前的按 `-_SCROLL_Y` 上移（滚动），之后的按
    `_WIN_H - _TOTAL_H` 下移（让它贴住窗口底部）。不做额外裁剪 ——
    内容滚出窗口后由窗口边界自然裁掉，底栏后画且整块填底，会盖住内容。
    """
    dy = -_SCROLL_Y
    dy_fixed = (_WIN_H - _TOTAL_H) if (_WIN_H and _TOTAL_H) else 0
    # ★ v3.1.190：内容区底边（＝底栏上沿）。越过去的一行整行不画 ——
    #   否则会被底栏切掉半行字，看着像排版坏了。滚到底时最后一行正好露全。
    clip_b = (_WIN_H - max(0, _TOTAL_H - _CONTENT_H)) if _WIN_H else 0
    scrolling = True
    for op in _OPS:
        kind = op[0]
        if kind == "mark":
            dy = dy_fixed
            scrolling = False
            continue
        if kind == "text":
            _, fkey, color, l, t, r, b, flags, txt = op
            if scrolling and clip_b and (b + dy) > clip_b:
                continue
            g.SelectObject(hdc, _fonts[fkey])
            g.SetTextColor(hdc, _rgb(color))
            rc = w.RECT(int(l), int(t + dy), int(r), int(b + dy))
            u.DrawTextW(hdc, txt, -1, ctypes.byref(rc), flags)
        elif kind == "fill":
            _, bkey, l, t, r, b = op
            rc = w.RECT(int(l), int(t + dy), int(r), int(b + dy))
            u.FillRect(hdc, ctypes.byref(rc), _brushes[bkey])
        elif kind == "round":
            _, bkey, l, t, r, b, radius = op
            g.SelectObject(hdc, _brushes[bkey])
            g.RoundRect(hdc, int(l), int(t + dy), int(r), int(b + dy), radius, radius)


def _measure(hdc, ctypes, w, u, g, fkey, txt, width):
    """按给定宽度折行量高度（DT_CALCRECT）。"""
    g.SelectObject(hdc, _fonts[fkey])
    rc = w.RECT(0, 0, int(width), 0)
    u.DrawTextW(hdc, txt, -1, ctypes.byref(rc),
                DT_LEFT | DT_WORDBREAK | DT_CALCRECT | DT_NOPREFIX)
    return max(12, int(rc.bottom - rc.top))


def _build(hdc, ctypes, w, u, g, rel, ready=False):
    """生成绘制指令 + 总高（显示前量一次，之后重绘照着画，保证前后一致）。

    Args:
        ready: False = 加载期，底栏左栏显示「正在准备界面…」、不放按钮；
               True  = 主界面已就绪，底栏左栏换成署名、右侧出现「开始使用」。
               两种情况底栏同高（都按 `_BTN_H` 算），所以窗口尺寸不会变。
    """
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

    items = rel["items"] or [t("本版无更新说明")]
    for txt in items:
        if txt.startswith("# "):
            # ★ v3.1.143：**主题分组标题**（`whatsnew.HIGHLIGHTS` 用 `# ` 前缀标记）。
            #   比正文小一号、用强调色，上方留一点空 —— 让「画幅尺寸 / 漂移图 / …」
            #   这些分段在视觉上分开，而不是和条目一样都是「·」开头。
            y += 4
            ops.append(("text", "sml", _C_ACCENT, _PAD, y, W - _PAD, y + 18,
                        DT_LEFT | DT_SINGLELINE | DT_VCENTER | DT_NOPREFIX,
                        txt[2:]))
            y += 18 + 4
            continue
        line = "· " + txt
        hh = _measure(hdc, ctypes, w, u, g, "body", line, inner)
        ops.append(("text", "body", _C_BODY, _PAD, y, W - _PAD, y + hh,
                    DT_LEFT | DT_WORDBREAK | DT_NOPREFIX, line))
        y += hh + 8
    y += 4
    ops.append(("fill", "line", _PAD, y, W - _PAD, y + 1))
    y += 1 + 14

    # ★ v3.1.144：**分界标记** —— 这之前的都进「可滚动内容区」，之后的（底栏）固定不动。
    #   窗口比内容矮时，内容可以上下滚，底栏永远贴在窗口底部。
    ops.append(("mark",))
    # ★ v3.1.190：底栏自己填一块底色。内容一旦超高出现滚动，正文会从「作者 / 开始使用」
    #   底下透出来（v3.1.189 起卡上条目变长，这个问题才第一次露出来）。
    ops.append(("fill", "bg", 0, y, W, y + _BTN_H + _PAD))
    content_h = int(y)

    # ---- 底栏：加载期＝状态文字；就绪后＝署名（左）+ 开始使用（右）---- #
    left_r = W - _PAD - _BTN_W - 12
    if ready:
        sign = (t("作者：") + rel["author"]) if rel["author"] else rel["product"]
        ops.append(("text", "sml", _C_SUB, _PAD, y + 6, left_r, y + 24,
                    DT_LEFT | DT_SINGLELINE | DT_VCENTER | DT_NOPREFIX, sign))
        bl, bt = W - _PAD - _BTN_W, y
        ops.append(("round", "btn", bl, bt, bl + _BTN_W, bt + _BTN_H, 6))
        ops.append(("text", "btn", _C_BTN_TXT, bl, bt, bl + _BTN_W, bt + _BTN_H,
                    DT_CENTER | DT_SINGLELINE | DT_VCENTER | DT_NOPREFIX, t("开始使用")))
        _BTN = (bl, bt, bl + _BTN_W, bt + _BTN_H)
    else:
        # 加载期没有按钮，状态文字占满整行；署名等就绪后再出现（不提前挤成两截）
        ops.append(("text", "sml", _C_SUB, _PAD, y + 6, W - _PAD, y + 24,
                    DT_LEFT | DT_SINGLELINE | DT_VCENTER | DT_NOPREFIX,
                    str(rel.get("status") or "")))
        _BTN = (0, 0, 0, 0)
    y += _BTN_H + _PAD

    return ops, int(y), content_h
