"""Small Windows-only helpers (ctypes, no extra deps). Every function is a no-op elsewhere."""
import ctypes
import sys

IS_WIN = sys.platform == "win32"
APP_USER_MODEL_ID = "Bentar.BigspyAIVoiceStudio"
_mutex = None


def set_app_id():
    """Group the taskbar button under our own icon instead of python.exe's."""
    if IS_WIN:
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_USER_MODEL_ID)
        except Exception:
            pass


def single_instance(window_title: str) -> bool:
    """True if we are the first instance. Otherwise bring the running window forward and return False."""
    global _mutex
    if not IS_WIN:
        return True
    k32, u32 = ctypes.windll.kernel32, ctypes.windll.user32
    _mutex = k32.CreateMutexW(None, False, "Local\\BigspyAIVoiceStudio")
    if k32.GetLastError() != 183:  # ERROR_ALREADY_EXISTS
        return True
    hwnd = u32.FindWindowW(None, window_title)
    if hwnd:
        u32.ShowWindow(hwnd, 9)  # SW_RESTORE
        u32.SetForegroundWindow(hwnd)
    return False


def style_window(window_title: str, icon_path: str = None):
    """Dark title bar (Windows 10 2004+/11) and our .ico on the window/taskbar."""
    if not IS_WIN:
        return
    u32 = ctypes.windll.user32
    hwnd = u32.FindWindowW(None, window_title)
    if not hwnd:
        return
    try:
        on = ctypes.c_int(1)
        for attr in (20, 19):  # DWMWA_USE_IMMERSIVE_DARK_MODE (new id, then pre-20H1 id)
            if ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(on), ctypes.sizeof(on)) == 0:
                break
        # Caption colour matching the app background (Windows 11 only; ignored on 10).
        color = ctypes.c_int(0x00140D0B)  # COLORREF 0x00BBGGRR for #0b0d14
        ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 35, ctypes.byref(color), ctypes.sizeof(color))
    except Exception:
        pass
    if icon_path:
        try:
            u32.LoadImageW.restype = ctypes.c_void_p
            for size, which in ((32, 0), (256, 1)):  # ICON_SMALL, ICON_BIG
                h = u32.LoadImageW(None, icon_path, 1, size, size, 0x10)  # IMAGE_ICON, LR_LOADFROMFILE
                if h:
                    u32.SendMessageW(hwnd, 0x80, which, ctypes.c_void_p(h))  # WM_SETICON
        except Exception:
            pass
    # Nudge a repaint so the dark caption applies immediately.
    try:
        u32.SetWindowPos(hwnd, None, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0004 | 0x0020)
    except Exception:
        pass


def point_on_screen(x, y) -> bool:
    """True when (x, y) lies on a connected monitor (False e.g. after unplugging a second screen)."""
    if not IS_WIN:
        return True
    try:
        class POINT(ctypes.Structure):
            _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]

        u32 = ctypes.windll.user32
        u32.MonitorFromPoint.restype = ctypes.c_void_p
        return bool(u32.MonitorFromPoint(POINT(int(x), int(y)), 0))  # MONITOR_DEFAULTTONULL
    except Exception:
        return True
