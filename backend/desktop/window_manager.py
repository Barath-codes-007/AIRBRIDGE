from __future__ import annotations

import ctypes
import os
import shutil
import subprocess
from typing import Optional

if os.name == "nt":
    from ctypes import wintypes

    _user32 = ctypes.windll.user32
    _kernel32 = ctypes.windll.kernel32
    _SW_RESTORE = 9
    _SW_SHOW = 5
else:
    _user32 = None
    _kernel32 = None


_EXCLUDED_OVERLAY_TITLES = ("AIRBRIDGE Notification", "AIRBRIDGE Air Cursor")


class DesktopWindowManager:
    """
    Inspects and restores the AIRBRIDGE desktop/browser window on Windows 11
    without confusing it with native overlay windows.
    """

    def __init__(self, port: int = 8765) -> None:
        self.port = port
        self._frontend_reported_hidden: Optional[bool] = None
        self._last_known_hwnd: Optional[int] = None

    def set_frontend_visibility(self, hidden: bool) -> None:
        self._frontend_reported_hidden = hidden

    def get_primary_screen_size(self) -> tuple[int, int]:
        if os.name == "nt" and _user32 is not None:
            try:
                w = int(_user32.GetSystemMetrics(0))
                h = int(_user32.GetSystemMetrics(1))
                if w > 0 and h > 0:
                    return w, h
            except Exception:
                pass
        return 1920, 1080

    def find_main_window_hwnd(self) -> Optional[int]:
        if os.name != "nt" or _user32 is None:
            return None

        matches: list[int] = []
        enum_proc = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)

        def callback(hwnd: int, _lparam: int) -> bool:
            if not _user32.IsWindow(hwnd):
                return True
            length = _user32.GetWindowTextLengthW(hwnd)
            if length <= 0:
                return True
            buf = ctypes.create_unicode_buffer(length + 1)
            _user32.GetWindowTextW(hwnd, buf, length + 1)
            title = buf.value
            if not title or "AIRBRIDGE" not in title:
                return True
            if any(ex in title for ex in _EXCLUDED_OVERLAY_TITLES):
                return True
            if _user32.IsWindowVisible(hwnd) or _user32.IsIconic(hwnd):
                matches.append(int(hwnd))
            return True

        try:
            _user32.EnumWindows(enum_proc(callback), 0)
        except Exception:
            return self._last_known_hwnd

        if matches:
            self._last_known_hwnd = matches[0]
            return matches[0]
        return None

    def is_main_window_minimized(self) -> bool:
        if os.name != "nt" or _user32 is None:
            return bool(self._frontend_reported_hidden)

        hwnd = self.find_main_window_hwnd()
        if hwnd is not None:
            if bool(_user32.IsIconic(hwnd)):
                return True
            if self._frontend_reported_hidden is True:
                return True
            return False
        # No visible AIRBRIDGE window open (closed to background or headless)
        return True

    def is_main_window_foreground(self) -> bool:
        if os.name != "nt" or _user32 is None:
            return not bool(self._frontend_reported_hidden)
        hwnd = self.find_main_window_hwnd()
        if hwnd is None or _user32.IsIconic(hwnd):
            return False
        fg = int(_user32.GetForegroundWindow())
        return fg == hwnd

    def is_minimized_or_background(self) -> bool:
        return self.is_main_window_minimized() or not self.is_main_window_foreground()

    def restore_main_window(self) -> bool:
        """Restore a minimized AIRBRIDGE window or bring it to foreground."""
        if os.name != "nt" or _user32 is None:
            return False

        hwnd = self.find_main_window_hwnd()
        if hwnd is None:
            return self._launch_app_window()

        try:
            if _user32.IsIconic(hwnd):
                _user32.ShowWindow(hwnd, _SW_RESTORE)
            else:
                _user32.ShowWindow(hwnd, _SW_SHOW)

            fg_hwnd = int(_user32.GetForegroundWindow())
            if fg_hwnd != hwnd and _kernel32 is not None:
                cur_tid = int(_kernel32.GetCurrentThreadId())
                fg_tid = int(_user32.GetWindowThreadProcessId(fg_hwnd, None)) if fg_hwnd else 0
                target_tid = int(_user32.GetWindowThreadProcessId(hwnd, None))
                attached_fg = False
                attached_target = False
                try:
                    if fg_tid and fg_tid != cur_tid:
                        attached_fg = bool(_user32.AttachThreadInput(cur_tid, fg_tid, True))
                    if target_tid and target_tid != cur_tid:
                        attached_target = bool(_user32.AttachThreadInput(cur_tid, target_tid, True))
                    _user32.BringWindowToTop(hwnd)
                    _user32.SetForegroundWindow(hwnd)
                finally:
                    if attached_fg:
                        _user32.AttachThreadInput(cur_tid, fg_tid, False)
                    if attached_target:
                        _user32.AttachThreadInput(cur_tid, target_tid, False)
            else:
                _user32.SetForegroundWindow(hwnd)
            self._frontend_reported_hidden = False
            return True
        except Exception:
            return False

    def _launch_app_window(self) -> bool:
        url = f"http://127.0.0.1:{self.port}"
        edge_candidates = [
            shutil.which("msedge"),
            r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        ]
        for exe in edge_candidates:
            if exe and os.path.exists(exe):
                try:
                    subprocess.Popen([exe, f"--app={url}", "--window-size=1360,860"])
                    return True
                except Exception:
                    pass
        return False
