"""Undo an interrupted freeze left by an older Smart Hider version."""
import sys


def unfreeze(hwnd):
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes
        api = ctypes.WinDLL("dwmapi")
        api.DwmSetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD,
                                            ctypes.c_void_p, wintypes.DWORD]
        value = ctypes.c_int(0)
        api.DwmSetWindowAttribute(hwnd, 15, ctypes.byref(value), 4)

