"""Native Windows file drag-and-drop for a Tk window, no extra packages.

Subclasses the toplevel's window procedure to receive WM_DROPFILES.
On non-Windows platforms `enable` is a no-op that returns False.
"""

from __future__ import annotations

import queue
import sys
from typing import Callable

WM_DROPFILES = 0x0233
GWLP_WNDPROC = -4


def enable(widget, on_drop: Callable[[list[str]], None]) -> bool:
    if sys.platform != "win32":
        return False
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    shell32 = ctypes.windll.shell32

    LRESULT = ctypes.c_ssize_t
    WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT,
                                 wintypes.WPARAM, wintypes.LPARAM)

    user32.GetParent.argtypes = [wintypes.HWND]
    user32.GetParent.restype = wintypes.HWND
    user32.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_void_p]
    user32.SetWindowLongPtrW.restype = ctypes.c_void_p
    user32.CallWindowProcW.argtypes = [ctypes.c_void_p, wintypes.HWND, wintypes.UINT,
                                       wintypes.WPARAM, wintypes.LPARAM]
    user32.CallWindowProcW.restype = LRESULT
    shell32.DragAcceptFiles.argtypes = [wintypes.HWND, wintypes.BOOL]
    shell32.DragQueryFileW.argtypes = [wintypes.HANDLE, wintypes.UINT,
                                       wintypes.LPWSTR, wintypes.UINT]
    shell32.DragQueryFileW.restype = wintypes.UINT
    shell32.DragFinish.argtypes = [wintypes.HANDLE]

    # Tk's winfo_id is the client area; the real toplevel frame is its parent.
    hwnd = user32.GetParent(widget.winfo_id()) or widget.winfo_id()

    def proc(h, msg, wparam, lparam):
        if msg == WM_DROPFILES:
            hdrop = wparam
            count = shell32.DragQueryFileW(hdrop, 0xFFFFFFFF, None, 0)
            paths = []
            for i in range(count):
                n = shell32.DragQueryFileW(hdrop, i, None, 0)
                buf = ctypes.create_unicode_buffer(n + 1)
                shell32.DragQueryFileW(hdrop, i, buf, n + 1)
                paths.append(buf.value)
            shell32.DragFinish(hdrop)
            # Never call Tk from inside the window procedure: Tk is already
            # mid-dispatch, and a nested Tk call corrupts tkinter's thread
            # state (fatal "GIL is released" error). Hand off to a poller.
            dropped.put(paths)
            return 0
        return user32.CallWindowProcW(old, h, msg, wparam, lparam)

    dropped: queue.Queue = queue.Queue()

    def poll():
        while not dropped.empty():
            on_drop(dropped.get())
        widget.after(150, poll)

    new_proc = WNDPROC(proc)
    old = user32.SetWindowLongPtrW(hwnd, GWLP_WNDPROC,
                                   ctypes.cast(new_proc, ctypes.c_void_p))
    shell32.DragAcceptFiles(hwnd, True)
    widget._ffmini_dnd_proc = new_proc  # keep the callback alive
    poll()
    return True
