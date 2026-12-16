# -*- coding: utf-8 -*-
"""astro_gui.trash —— 跨平台「移到回收站 / 废纸篓」实现。

（自原单文件 `astro_filter_gui_qt.py` 拆分而来；对外接口由包 `__init__` 再导出。）
"""
from i18n import t  # i18n
import os
import subprocess
import sys
import unicodedata

from .config import _write_error_log


TRASH_NAME = {"win32": t("回收站"), "darwin": t("废纸篓")}.get(sys.platform, t("回收站"))

SHFILE_ERR = {
    0x71: t("源与目标是同一个文件"), 0x72: t("源与目标的映射关系不合法"),
    0x73: t("源与目标不在同一目录"), 0x74: t("源目录为根目录"), 0x75: t("操作被中断"),
    0x76: t("目标位于源目录树内"), 0x78: t("拒绝访问（只读 / 被其他程序占用 / 权限不足）"),
    0x79: t("路径层级过深"), 0x7A: t("目标多于一个"), 0x7C: t("文件名无效（含非法字符）"),
    0x7D: t("目标与源是同一目录树"), 0x7E: t("目标中的目录与文件重名"),
    0x80: t("源与目标类型不匹配"), 0x81: t("文件名过长"), 0x85: t("文件超过可删除体积上限"),
    0x88: t("系统内部错误"), 0xB7: t("安全性错误（权限不足）"), 0xB8: t("未链接错误（卷不支持）"),
    0x402: t("文件被其他程序占用（共享冲突）"),
}


def path_key(path):
    """路径比较键：realpath 归一 + macOS NFD→NFC + Windows 大小写/分隔符归一"""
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
    """目标位置是否支持「可还原删除」，返回 (是否可用, 位置说明)"""
    plat = plat or sys.platform
    if plat == "win32":
        try:
            import ctypes
            drive = os.path.splitdrive(os.path.abspath(path))[0]
            if not drive:
                return False, t("UNC 网络路径")
            dtype = ctypes.windll.kernel32.GetDriveTypeW(drive + "\\")
        except Exception:
            return True, ""
        if dtype == 2:
            return False, t("可移动磁盘")
        if dtype == 4:
            return False, t("网络位置")
        if dtype == 5:
            return False, t("光盘")
        if dtype == 6:
            return False, t("内存盘")
        return True, ""
    try:
        folder = os.path.dirname(os.path.abspath(path)) or "."
        if not os.access(folder, os.W_OK):
            return False, t("所在目录不可写")
    except Exception:
        pass
    return True, ""


def _trash_windows(path):
    """Windows：SHFileOperationW 移入回收站"""
    import ctypes
    from ctypes import wintypes

    class SHFILEOPSTRUCTW(ctypes.Structure):
        _fields_ = [
            ("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT),
            ("pFrom", wintypes.LPCWSTR), ("pTo", wintypes.LPCWSTR),
            ("fFlags", ctypes.c_ushort), ("fAnyOperationsAborted", wintypes.BOOL),
            ("hNameMappings", ctypes.c_void_p), ("lpszProgressTitle", wintypes.LPCWSTR),
        ]

    FO_DELETE = 3
    FOF_SILENT = 0x0004
    FOF_NOCONFIRMATION = 0x0010
    FOF_ALLOWUNDO = 0x0040
    FOF_NOERRORUI = 0x0400

    src = os.path.abspath(path)
    if len(src) >= 260 and not src.startswith("\\\\?\\"):
        src = "\\\\?\\" + src
    op = SHFILEOPSTRUCTW(None, FO_DELETE, src + "\0\0", None,
                         FOF_ALLOWUNDO | FOF_NOCONFIRMATION | FOF_SILENT | FOF_NOERRORUI,
                         False, None, None)
    res = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
    if res == 0 and not op.fAnyOperationsAborted:
        return True, ""
    if op.fAnyOperationsAborted:
        return False, t("操作被中断（可能已移入回收站，请确认后再试）")
    return False, t("系统回收站接口返回 0x%X —— %s") % (res, SHFILE_ERR.get(res, t("未知错误码")))


def _trash_macos(path):
    """macOS：send2trash → 废纸篓；未安装时回退 Finder(osascript)"""
    try:
        from send2trash import send2trash as _s2t
    except Exception:
        _s2t = None
    if _s2t is not None:
        try:
            _s2t(path)
            return True, ""
        except Exception as e:
            return False, t("移入废纸篓失败：%s") % e
    try:
        esc = path.replace("\\", "\\\\").replace('"', '\\"')
        script = 'tell application "Finder" to delete (POSIX file "%s" as alias)' % esc
        r = subprocess.run(["osascript", "-e", script],
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)
        if r.returncode == 0:
            return True, ""
        err = (r.stderr or b"").decode("utf-8", "replace").strip().splitlines()
        return False, t("Finder 删除失败：%s") % (err[-1] if err else t("退出码 %d") % r.returncode)
    except Exception as e:
        return False, t("无法调用废纸篓（建议执行 pip install send2trash 后重试）：%s") % e


def _trash_generic(path):
    """其它平台：send2trash（Linux 为 freedesktop 回收站）"""
    try:
        from send2trash import send2trash as _s2t
    except Exception:
        return False, t("当前系统未安装 send2trash，无法移入回收站（pip install send2trash）")
    try:
        _s2t(path)
        return True, ""
    except Exception as e:
        return False, t("移入回收站失败：%s") % e


def send_to_trash(path, plat=None):
    """把单个文件移入回收站 / 废纸篓。返回 (ok, 失败原因)，不抛异常。"""
    plat = plat or sys.platform
    base = os.path.basename(path)
    if not os.path.lexists(path):
        return False, t("文件不存在（可能已被外部移动或删除）")
    if os.path.isdir(path):
        return False, t("是目录，本工具只删除图片文件")
    if not os.path.isfile(path):
        return False, t("不是普通文件（软链接 / 特殊文件），已跳过")
    if plat == "darwin" and base.startswith("."):
        return False, t("macOS 隐藏文件（. 或 ._ 开头），已跳过")
    try:
        if plat == "win32":
            ok, why = _trash_windows(path)
        elif plat == "darwin":
            ok, why = _trash_macos(path)
        else:
            ok, why = _trash_generic(path)
    except Exception as e:
        _write_error_log(t("删除失败"), sys.exc_info())
        return False, t("调用系统接口异常：%s") % e
    if not ok and is_readonly(path):
        why += t("；该文件为只读属性，本工具不会自动改属性，请去除只读后重试")
    return ok, why
