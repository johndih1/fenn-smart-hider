"""Win32 through ctypes (no packages): find Fenn's notch window, find app
windows under it, and hide / show the notch.

On anything other than Windows every function is a harmless stand-in, so the
plugin still starts (and Fenn's plugin checker can run it).
"""

import sys
import time
from collections import namedtuple

IS_WINDOWS = sys.platform == "win32"

# Fenn's executable (Nook was its old name).
FENN_EXES = {"fenn.exe", "nook.exe"}

# Shell windows that are never "a window under the notch".
SHELL_CLASSES = {
    "Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd",
    "Windows.UI.Core.CoreWindow", "XamlExplorerHostIslandWindow",
    "NotifyIconOverflowWindow", "TopLevelWindowForOverflowXamlIsland",
}

Rect = namedtuple("Rect", "left top right bottom")
Win = namedtuple("Win", "hwnd pid exe cls rect")
Notch = namedtuple("Notch", "hwnd rect monitor scale")


def intersects(a, b):
    return a.left < b.right and a.right > b.left and a.top < b.bottom and a.bottom > b.top


def contains(r, x, y):
    return r.left <= x < r.right and r.top <= y < r.bottom


if IS_WINDOWS:
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    dwmapi = ctypes.WinDLL("dwmapi")

    # Real pixels on every monitor, the same units Fenn's window uses.
    try:
        user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))  # per-monitor v2
    except (AttributeError, OSError):
        pass

    class MONITORINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                    ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]

    WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    user32.EnumWindows.argtypes = [WNDENUMPROC, wintypes.LPARAM]
    user32.IsWindow.argtypes = [wintypes.HWND]
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.IsIconic.argtypes = [wintypes.HWND]
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.GetWindowLongW.restype = ctypes.c_long
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
    user32.MonitorFromWindow.restype = wintypes.HANDLE
    user32.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.POINTER(MONITORINFO)]
    user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
    user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    user32.GetAncestor.restype = wintypes.HWND
    try:
        user32.GetDpiForWindow.argtypes = [wintypes.HWND]
        user32.GetDpiForWindow.restype = wintypes.UINT
    except AttributeError:
        pass
    dwmapi.DwmGetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                                    ctypes.POINTER(wintypes.DWORD)]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]

    GWL_EXSTYLE = -20
    WS_EX_TRANSPARENT = 0x20
    WS_EX_TOOLWINDOW = 0x80
    WS_EX_NOACTIVATE = 0x08000000
    DWMWA_EXTENDED_FRAME_BOUNDS = 9
    DWMWA_CLOAKED = 14
    MONITOR_DEFAULTTONEAREST = 2
    GA_ROOT = 2
    SW_HIDE = 0
    SW_SHOWNOACTIVATE = 4
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000

    _exe_cache = {}
    _exe_cache_time = 0.0

    def exe_name(pid):
        """File name of a process, cached (cleared every minute for reused PIDs)."""
        global _exe_cache_time
        now = time.monotonic()
        if now - _exe_cache_time > 60:
            _exe_cache.clear()
            _exe_cache_time = now
        if pid in _exe_cache:
            return _exe_cache[pid]
        name = ""
        h = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if h:
            buf = ctypes.create_unicode_buffer(1024)
            size = wintypes.DWORD(len(buf))
            if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
                name = buf.value.rsplit("\\", 1)[-1].lower()
            kernel32.CloseHandle(h)
        _exe_cache[pid] = name
        return name

    def _rect(r):
        return Rect(r.left, r.top, r.right, r.bottom)

    def window_rect(hwnd):
        """The visible bounds (without the invisible resize borders)."""
        r = wintypes.RECT()
        if dwmapi.DwmGetWindowAttribute(hwnd, DWMWA_EXTENDED_FRAME_BOUNDS, ctypes.byref(r), ctypes.sizeof(r)) != 0:
            if not user32.GetWindowRect(hwnd, ctypes.byref(r)):
                return None
        return _rect(r)

    def _cloaked(hwnd):
        v = wintypes.DWORD()
        ok = dwmapi.DwmGetWindowAttribute(hwnd, DWMWA_CLOAKED, ctypes.byref(v), ctypes.sizeof(v)) == 0
        return ok and v.value != 0

    def _class(hwnd):
        buf = ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(hwnd, buf, 256)
        return buf.value

    def title(hwnd):
        buf = ctypes.create_unicode_buffer(256)
        user32.GetWindowTextW(hwnd, buf, 256)
        return buf.value

    def monitor_of(hwnd):
        info = MONITORINFO()
        info.cbSize = ctypes.sizeof(MONITORINFO)
        mon = user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST)
        if not mon or not user32.GetMonitorInfoW(mon, ctypes.byref(info)):
            return None
        return _rect(info.rcMonitor)

    def scale_of(hwnd):
        try:
            dpi = user32.GetDpiForWindow(hwnd)
        except AttributeError:
            dpi = 96
        return (dpi or 96) / 96.0

    def snapshot():
        """Every visible, on-screen top-level window, front to back."""
        wins = []

        def visit(hwnd, _):
            if not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
                return True
            ex = user32.GetWindowLongW(hwnd, GWL_EXSTYLE) & 0xFFFFFFFF
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            exe = exe_name(pid.value)
            # Fenn's own windows are tool windows too: keep them, they are the notch.
            if exe not in FENN_EXES and ex & (WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE | WS_EX_TRANSPARENT):
                return True
            if _cloaked(hwnd):
                return True
            r = window_rect(hwnd)
            if r is None or r.right - r.left < 2 or r.bottom - r.top < 2:
                return True
            wins.append(Win(hwnd, pid.value, exe, _class(hwnd), r))
            return True

        user32.EnumWindows(WNDENUMPROC(visit), 0)
        return wins

    def find_notches(wins):
        """Fenn windows sitting at the top centre of a monitor: the notch."""
        out = []
        for w in wins:
            if w.exe not in FENN_EXES:
                continue
            mon = monitor_of(w.hwnd)
            if mon is None:
                continue
            s = scale_of(w.hwnd)
            mw, mh = mon.right - mon.left, mon.bottom - mon.top
            width, height = w.rect.right - w.rect.left, w.rect.bottom - w.rect.top
            centre = (w.rect.left + w.rect.right) / 2
            near_top = w.rect.top - mon.top <= 48 * s
            centred = abs(centre - (mon.left + mon.right) / 2) <= mw * 0.25
            if near_top and centred and width <= mw * 0.95 and height <= mh * 0.9:
                out.append(Notch(w.hwnd, w.rect, mon, s))
        return out

    def foreground_root():
        fg = user32.GetForegroundWindow()
        return user32.GetAncestor(fg, GA_ROOT) if fg else None

    def cursor():
        p = wintypes.POINT()
        return (p.x, p.y) if user32.GetCursorPos(ctypes.byref(p)) else None

    def is_window(hwnd):
        return bool(user32.IsWindow(hwnd))

    def is_visible(hwnd):
        return bool(user32.IsWindowVisible(hwnd))

    def hide(hwnd):
        user32.ShowWindow(hwnd, SW_HIDE)

    def show(hwnd):
        # Without taking focus from whatever the user is doing.
        user32.ShowWindow(hwnd, SW_SHOWNOACTIVATE)

else:  # Not Windows: nothing to watch.

    def snapshot():
        return []

    def find_notches(wins):
        return []

    def foreground_root():
        return None

    def cursor():
        return None

    def title(hwnd):
        return ""

    def window_rect(hwnd):
        return None

    def is_window(hwnd):
        return False

    def is_visible(hwnd):
        return False

    def hide(hwnd):
        pass

    def show(hwnd):
        pass


def is_shell(w):
    return w.cls in SHELL_CLASSES
