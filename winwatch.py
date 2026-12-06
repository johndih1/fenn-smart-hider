"""Win32 through ctypes (no packages): find Fenn's notch window, find app
windows under it, and hide / show the notch.

On anything other than Windows every function is a harmless stand-in, so the
plugin still starts (and Fenn's plugin checker can run it).
"""

import os
import sys
import time
from collections import namedtuple

IS_WINDOWS = sys.platform == "win32"

# Fenn's executable (Nook was its old name).
FENN_EXES = {"fenn.exe", "nook.exe"}

# Programs that can start the plugin but are never Fenn (dev runs, the checker).
NOT_FENN = ("python", "py.exe", "pyw.exe", "cmd.exe", "conhost.exe", "openconsole.exe", "powershell.exe",
            "pwsh.exe", "windowsterminal.exe", "wt.exe", "explorer.exe", "code.exe", "bash.exe", "node.exe")

# Shell windows that are never "a window under the notch".
SHELL_CLASSES = {
    "Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd",
    "Windows.UI.Core.CoreWindow", "XamlExplorerHostIslandWindow",
    "NotifyIconOverflowWindow", "TopLevelWindowForOverflowXamlIsland",
}

Rect = namedtuple("Rect", "left top right bottom")
Win = namedtuple("Win", "hwnd pid exe cls rect")
Notch = namedtuple("Notch", "hwnd rect monitor scale")

# Process ids of Fenn itself. Fenn starts this plugin, so Fenn is our parent
# (or grandparent, when a Python launcher sits in between). Filled in at start.
FENN_PIDS = set()

# SetWindowPos failures (e.g. 5 = access denied when Fenn runs as administrator).
MOVE_ERRORS = {"count": 0, "last": 0}


def pick_fenn(chain):
    """Which ancestor [(pid, exe)], nearest first, is Fenn? None if none is.

    Best: one named like Fenn (or Nook). Otherwise the first that isn't a
    Python launcher, shell or terminal. Never one of those: run from a
    terminal, that would make the terminal's windows count as "the notch"."""
    for pid, exe in chain:
        if "fenn" in exe or "nook" in exe:
            return pid
    for pid, exe in chain:
        if not exe.startswith(NOT_FENN):
            return pid
    return None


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
    gdi32 = ctypes.WinDLL("gdi32")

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
    user32.WindowFromPoint.argtypes = [wintypes.POINT]
    user32.WindowFromPoint.restype = wintypes.HWND
    user32.SendMessageTimeoutW.argtypes = [wintypes.HWND, wintypes.UINT,
        wintypes.WPARAM, wintypes.LPARAM, wintypes.UINT, wintypes.UINT,
        ctypes.POINTER(ctypes.c_size_t)]
    user32.SendMessageTimeoutW.restype = ctypes.c_ssize_t
    user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
    user32.GetAsyncKeyState.restype = ctypes.c_short
    user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                                    ctypes.c_int, ctypes.c_int, wintypes.UINT]
    user32.SetWindowRgn.argtypes = [wintypes.HWND, wintypes.HANDLE, wintypes.BOOL]
    user32.BeginDeferWindowPos.argtypes = [ctypes.c_int]
    user32.BeginDeferWindowPos.restype = wintypes.HANDLE
    user32.DeferWindowPos.argtypes = [wintypes.HANDLE, wintypes.HWND, wintypes.HWND,
        ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT]
    user32.DeferWindowPos.restype = wintypes.HANDLE
    user32.EndDeferWindowPos.argtypes = [wintypes.HANDLE]
    user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]
    user32.SetWindowLongW.restype = ctypes.c_long
    user32.SetLayeredWindowAttributes.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_ubyte, wintypes.DWORD]
    gdi32.CreateRectRgn.argtypes = [ctypes.c_int] * 4
    gdi32.CreateRectRgn.restype = wintypes.HANDLE
    gdi32.DeleteObject.argtypes = [wintypes.HANDLE]
    user32.MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
    user32.MonitorFromPoint.restype = wintypes.HANDLE
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    user32.GetAncestor.restype = wintypes.HWND
    try:
        user32.GetDpiForWindow.argtypes = [wintypes.HWND]
        user32.GetDpiForWindow.restype = wintypes.UINT
    except AttributeError:
        pass
    dwmapi.DwmGetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
    dwmapi.DwmFlush.argtypes = []
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                                    ctypes.POINTER(wintypes.DWORD)]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]

    class PROCESSENTRY32W(ctypes.Structure):
        _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD),
                    ("th32ProcessID", wintypes.DWORD), ("th32DefaultHeapID", ctypes.c_size_t),
                    ("th32ModuleID", wintypes.DWORD), ("cntThreads", wintypes.DWORD),
                    ("th32ParentProcessID", wintypes.DWORD), ("pcPriClassBase", ctypes.c_long),
                    ("dwFlags", wintypes.DWORD), ("szExeFile", ctypes.c_wchar * 260)]

    kernel32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    kernel32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
    kernel32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]

    GWL_EXSTYLE = -20
    WS_EX_TRANSPARENT = 0x20
    WS_EX_TOOLWINDOW = 0x80
    WS_EX_NOACTIVATE = 0x08000000
    WS_EX_LAYERED = 0x00080000
    LWA_ALPHA = 0x2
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

    def find_fenn():
        """Walk up from this process to the program that started it: Fenn.
        Returns [(pid, exe)] of the ancestors, nearest first."""
        procs = {}
        snap = kernel32.CreateToolhelp32Snapshot(2, 0)  # TH32CS_SNAPPROCESS
        if snap and snap != wintypes.HANDLE(-1).value:
            entry = PROCESSENTRY32W()
            entry.dwSize = ctypes.sizeof(PROCESSENTRY32W)
            ok = kernel32.Process32FirstW(snap, ctypes.byref(entry))
            while ok:
                procs[entry.th32ProcessID] = (entry.th32ParentProcessID, entry.szExeFile.lower())
                ok = kernel32.Process32NextW(snap, ctypes.byref(entry))
            kernel32.CloseHandle(snap)
        chain = []
        pid = os.getpid()
        for _ in range(5):
            parent = procs.get(pid, (0, ""))[0]
            if not parent or parent not in procs or parent == pid:
                break
            chain.append((parent, procs[parent][1]))
            pid = parent
        pid = pick_fenn(chain)
        FENN_PIDS.clear()
        if pid is not None:
            FENN_PIDS.add(pid)
            FENN_EXES.add(dict(chain)[pid])
        return chain

    def is_fenn(w):
        return w.pid in FENN_PIDS or w.exe in FENN_EXES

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
            fenn_owned = pid.value in FENN_PIDS or exe in FENN_EXES
            if not fenn_owned and ex & (WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE | WS_EX_TRANSPARENT):
                return True
            if _cloaked(hwnd):  # invisible (another desktop, or hidden by its app)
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
            if not is_fenn(w):
                continue
            mon = monitor_of(w.hwnd)
            if mon is None:
                continue
            s = scale_of(w.hwnd)
            mw, mh = mon.right - mon.left, mon.bottom - mon.top
            height = w.rect.bottom - w.rect.top
            centre = (w.rect.left + w.rect.right) / 2
            near_top = w.rect.top - mon.top <= 48 * s
            centred = abs(centre - (mon.left + mon.right) / 2) <= mw * 0.25
            # No width limit: Fenn may use a wide, mostly transparent window.
            if near_top and centred and height <= mh * 0.9:
                out.append(Notch(w.hwnd, w.rect, mon, s))
        return out

    def foreground_root():
        fg = user32.GetForegroundWindow()
        return user32.GetAncestor(fg, GA_ROOT) if fg else None

    def cursor():
        p = wintypes.POINT()
        return (p.x, p.y) if user32.GetCursorPos(ctypes.byref(p)) else None

    def pointer_on_fenn(x, y, homes):
        """Use the window actually receiving the pointer, including child controls.

        A transparent host's full bounding rectangle is not a hover region.
        Return None only when Windows cannot identify a target.
        """
        hwnd = user32.WindowFromPoint(wintypes.POINT(x, y))
        if not hwnd:
            return None
        root = user32.GetAncestor(hwnd, GA_ROOT) or hwnd
        cls = _class(root)
        if cls in ("FennBackdrop", "Winit Thread Event Target"):
            return False
        ex = user32.GetWindowLongW(root, GWL_EXSTYLE) & 0xFFFFFFFF
        if ex & WS_EX_TRANSPARENT:
            return False
        pid = window_pid(root)
        if root not in homes and pid not in FENN_PIDS and exe_name(pid) not in FENN_EXES:
            return False
        # Ask Fenn whether this pixel accepts input; its transparent host can
        # cover a much larger rectangle than the visible panel. Never wait
        # indefinitely for another process's UI thread.
        hit = ctypes.c_size_t()
        point = ((y & 0xFFFF) << 16) | (x & 0xFFFF)
        ok = user32.SendMessageTimeoutW(root, 0x84, 0, point, 0x3, 15, ctypes.byref(hit))
        if not ok:
            return None
        return ctypes.c_ssize_t(hit.value).value > 0

    def capture_keys():
        """Only the three modifiers/keys needed for Win+Shift+S; high bits only."""
        down = lambda key: bool(user32.GetAsyncKeyState(key) & 0x8000)
        chord = (down(0x5B) or down(0x5C)) and down(0x10)
        return chord, chord and down(0x53)

    def snipping_overlay():
        """Find capture surfaces even when the floating snip toolbar has focus."""
        found = []
        def visit(hwnd, _):
            if not is_visible(hwnd) or _cloaked(hwnd):
                return True
            # Persistent Snipping Tool editor windows have a normal caption.
            style = user32.GetWindowLongW(hwnd, -16) & 0xFFFFFFFF
            if style & 0x00C00000:
                return True
            r, m = window_rect(hwnd), monitor_of(hwnd)
            if not (r and m and (r.right-r.left) >= (m.right-m.left)*0.9
                    and (r.bottom-r.top) >= (m.bottom-m.top)*0.9):
                return True
            if exe_name(window_pid(hwnd)) in ("screenclippinghost.exe", "snippingtool.exe"):
                found.append(hwnd)
                return False
            return True
        user32.EnumWindows(WNDENUMPROC(visit), 0)
        return bool(found)

    def is_window(hwnd):
        return bool(user32.IsWindow(hwnd))

    def window_pid(hwnd):
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return pid.value

    def is_visible(hwnd):
        return bool(user32.IsWindowVisible(hwnd))

    def hide(hwnd):
        user32.ShowWindow(hwnd, SW_HIDE)

    def is_backdrop(hwnd):
        return _class(hwnd) == "FennBackdrop"

    def can_fade(hwnd):
        # Changing the layered style on an acrylic backdrop can remove its
        # material immediately. Never combine that with a separate pill wipe.
        return not is_backdrop(hwnd) and (hwnd in _orig_ex or not (exstyle(hwnd) & WS_EX_LAYERED))

    def hide_group(hwnds):
        """Commit the visibility of all top-level notch layers together."""
        hwnds = list(hwnds)
        batch = user32.BeginDeferWindowPos(len(hwnds)) if hwnds else None
        if batch:
            flags = 0x0001 | 0x0002 | 0x0004 | 0x0010 | 0x0200 | 0x0080
            for hwnd in hwnds:
                batch = user32.DeferWindowPos(batch, hwnd, None, 0, 0, 0, 0, flags)
                if not batch:
                    break
            if batch and user32.EndDeferWindowPos(batch):
                return
        # If batching is unavailable, remove content before acrylic. This
        # avoids a frame of text floating over an already transparent pill.
        for hwnd in sorted(hwnds, key=is_backdrop):
            hide(hwnd)

    def show(hwnd):
        # Without taking focus from whatever the user is doing.
        user32.ShowWindow(hwnd, SW_SHOWNOACTIVATE)

    # Moving instead of hiding: Fenn's window stays "visible", so Fenn doesn't
    # react to it (hiding made Fenn re-lay-out and fight back).
    SWP_FLAGS = (0x0001      # NOSIZE
                 | 0x0004    # NOZORDER
                 | 0x0010    # NOACTIVATE
                 | 0x0200    # NOOWNERZORDER
                 | 0x0400    # NOSENDCHANGING: Fenn isn't asked to veto the move
                 | 0x4000)   # ASYNCWINDOWPOS: never wait on Fenn's UI thread

    def raw_rect(hwnd):
        """The rectangle SetWindowPos works with."""
        r = wintypes.RECT()
        return _rect(r) if user32.GetWindowRect(hwnd, ctypes.byref(r)) else None

    def move(hwnd, x, y):
        ok = user32.SetWindowPos(hwnd, None, int(x), int(y), 0, 0, SWP_FLAGS)
        if not ok:
            MOVE_ERRORS["count"] += 1
            MOVE_ERRORS["last"] = ctypes.get_last_error()
        return bool(ok)

    def show_at(hwnd, r):
        """Show a hidden window at exactly this rectangle, without focus, so it
        reappears where it was instead of wherever Windows last had it."""
        flags = 0x0004 | 0x0010 | 0x0200 | 0x0040  # NOZORDER NOACTIVATE NOOWNERZORDER SHOWWINDOW
        user32.SetWindowPos(hwnd, None, r.left, r.top, r.right - r.left, r.bottom - r.top, flags)

    # Animating in place (when Fenn won't let its notch move) ----------------

    _clip_sizes = {}  # skip duplicate pixel regions during eased animation

    def clip(hwnd, width, height):
        """Show only the top `height` px of the window (a wipe). Fenn's window
        doesn't move or resize, so Fenn has nothing to react to."""
        size = (int(width), max(0, int(height)))
        if _clip_sizes.get(hwnd) == size:
            return True
        rgn = gdi32.CreateRectRgn(0, 0, *size)
        if not rgn:
            return False
        # Let DWM compose the changed region without asking Fenn to repaint
        # both large transparent windows synchronously on every frame.
        if user32.SetWindowRgn(hwnd, rgn, False):
            _clip_sizes[hwnd] = size
            return True
        else:
            gdi32.DeleteObject(rgn)  # ownership transfers only on success
            return False

    def is_clipped(hwnd):
        return hwnd in _clip_sizes

    def unclip(hwnd):
        _clip_sizes.pop(hwnd, None)
        user32.SetWindowRgn(hwnd, None, True)

    _orig_ex = {}  # hwnd -> extended style before we made it layered

    def exstyle(hwnd):
        return user32.GetWindowLongW(hwnd, GWL_EXSTYLE) & 0xFFFFFFFF

    def set_alpha(hwnd, alpha):
        """Fade the whole window. False if it can't be faded this way (it already
        draws its own transparency), so the caller can wipe it instead."""
        if hwnd not in _orig_ex:
            ex = exstyle(hwnd)
            if ex & WS_EX_LAYERED:
                return False
            _orig_ex[hwnd] = ex
            user32.SetWindowLongW(hwnd, GWL_EXSTYLE, ctypes.c_long(ex | WS_EX_LAYERED).value)
        return bool(user32.SetLayeredWindowAttributes(
            hwnd, 0, max(0, min(255, int(alpha))), LWA_ALPHA))

    def unfade(hwnd):
        ex = _orig_ex.pop(hwnd, None)
        if ex is not None:
            user32.SetWindowLongW(hwnd, GWL_EXSTYLE, ctypes.c_long(ex).value)

    def faded_style(hwnd):
        """The original style of a window we made layered (saved for crash recovery)."""
        return _orig_ex.get(hwnd)

    def restore_style(hwnd, ex):
        user32.SetWindowLongW(hwnd, GWL_EXSTYLE, ctypes.c_long(ex).value)

    def vsync():
        """Wait for the screen's next refresh, so every animation frame lands on
        one (smooth, evenly spaced, at the monitor's own refresh rate)."""
        if dwmapi.DwmFlush() != 0:
            time.sleep(1 / 120)  # composition unavailable: just pace roughly

    def monitor_above(mon):
        """True if another monitor sits directly above this one."""
        p = wintypes.POINT((mon.left + mon.right) // 2, mon.top - 2)
        return bool(user32.MonitorFromPoint(p, 0))  # MONITOR_DEFAULTTONULL

    def describe_fenn(wins):
        """Every Fenn window we can see, for the diagnostics on the page."""
        out = []
        for w in wins:
            if is_fenn(w):
                mon = monitor_of(w.hwnd)
                top = w.rect.top - mon.top if mon else w.rect.top
                out.append(f"{w.cls or '?'}  {w.rect.right - w.rect.left}×{w.rect.bottom - w.rect.top}"
                           f"  {top}px from top  ({w.exe})")
        return out

else:  # Not Windows: nothing to watch.

    def find_fenn():
        return []

    def is_fenn(w):
        return w.pid in FENN_PIDS or w.exe in FENN_EXES

    def describe_fenn(wins):
        return []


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

    def pointer_on_fenn(x, y, homes):
        return None

    def capture_keys():
        return False, False

    def snipping_overlay():
        return False

    def is_window(hwnd):
        return False

    def window_pid(hwnd):
        return 0

    def is_visible(hwnd):
        return False

    def hide(hwnd):
        pass

    def is_backdrop(hwnd):
        return False

    def can_fade(hwnd):
        return False

    def hide_group(hwnds):
        for hwnd in hwnds:
            hide(hwnd)

    def show(hwnd):
        pass

    def raw_rect(hwnd):
        return None

    def move(hwnd, x, y):
        pass

    def show_at(hwnd, r):
        pass

    def clip(hwnd, width, height):
        pass

    def is_clipped(hwnd):
        return False

    def unclip(hwnd):
        pass

    def set_alpha(hwnd, alpha):
        return False

    def unfade(hwnd):
        pass

    def faded_style(hwnd):
        return None

    def restore_style(hwnd, ex):
        pass

    def vsync():
        pass  # nothing animates off Windows

    def monitor_above(mon):
        return False


def is_shell(w):
    return w.cls in SHELL_CLASSES
