"""Tạm dừng / chạy tiếp cả cây tiến trình (Windows, không cần psutil)."""
import ctypes
import os
from ctypes import wintypes

_TH32CS_SNAPPROCESS = 0x2
_PROCESS_SUSPEND_RESUME = 0x0800


class _PE(ctypes.Structure):
    _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD),
                ("th32DefaultHeapID", ctypes.c_void_p), ("th32ModuleID", wintypes.DWORD),
                ("cntThreads", wintypes.DWORD), ("th32ParentProcessID", wintypes.DWORD),
                ("pcPriClassBase", ctypes.c_long), ("dwFlags", wintypes.DWORD), ("szExeFile", ctypes.c_char * 260)]


def tree(pid: int) -> list[int]:
    """pid và mọi tiến trình con cháu."""
    if os.name != "nt":
        return [pid]
    k = ctypes.windll.kernel32
    k.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    snap = k.CreateToolhelp32Snapshot(_TH32CS_SNAPPROCESS, 0)
    children: dict[int, list[int]] = {}
    try:
        e = _PE()
        e.dwSize = ctypes.sizeof(_PE)
        ok = k.Process32First(snap, ctypes.byref(e))
        while ok:
            children.setdefault(e.th32ParentProcessID, []).append(e.th32ProcessID)
            ok = k.Process32Next(snap, ctypes.byref(e))
    finally:
        k.CloseHandle(snap)
    out, todo = [], [pid]
    while todo:
        p = todo.pop()
        if p in out:
            continue
        out.append(p)
        todo += children.get(p, [])
    return out


def _each(pid: int, fn_name: str) -> None:
    if os.name != "nt":
        import signal
        for p in tree(pid):
            try:
                os.kill(p, signal.SIGSTOP if fn_name == "NtSuspendProcess" else signal.SIGCONT)
            except OSError:
                pass
        return
    k, nt = ctypes.windll.kernel32, ctypes.windll.ntdll
    k.OpenProcess.restype = wintypes.HANDLE
    for p in tree(pid):
        h = k.OpenProcess(_PROCESS_SUSPEND_RESUME, False, p)
        if h:
            getattr(nt, fn_name)(wintypes.HANDLE(h))
            k.CloseHandle(h)


def suspend(pid: int) -> None:
    _each(pid, "NtSuspendProcess")


def resume(pid: int) -> None:
    _each(pid, "NtResumeProcess")
