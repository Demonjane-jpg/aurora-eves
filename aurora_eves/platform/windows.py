"""Windows 10 & Windows 11 (including 24H2/25H2 raised Progman/WorkerW) wallpaper backend."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import sys
from typing import Any

from aurora_eves.platform.base import AttachResult, CursorState, MonitorInfo, PlatformBackend

# Win32 constants
GWL_STYLE = -16
GWL_EXSTYLE = -20
WS_CHILD = 0x40000000
WS_POPUP = 0x80000000
WS_VISIBLE = 0x10000000
WS_CLIPSIBLINGS = 0x04000000
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_TRANSPARENT = 0x00000020
WS_EX_LAYERED = 0x00080000
WS_EX_NOACTIVATE = 0x08000000
LWA_ALPHA = 0x00000002

SWP_NOACTIVATE = 0x0010
SWP_SHOWWINDOW = 0x0040
SWP_FRAMECHANGED = 0x0020
HWND_BOTTOM = wintypes.HWND(1)

SMTO_NORMAL = 0x0000
VK_LBUTTON = 0x01

SPI_GETDESKWALLPAPER = 0x0073
SPI_SETDESKWALLPAPER = 0x0014
SPIF_SENDCHANGE = 0x0002

DWMWA_EXTENDED_FRAME_BOUNDS = 9
DWMWA_CLOAKED = 14

QUNS_BUSY = 2
QUNS_RUNNING_D3D_FULL_SCREEN = 3
QUNS_PRESENTATION_MODE = 4

MONITORINFOF_PRIMARY = 0x00000001
CCHDEVICENAME = 32

RUN_KEY_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_VALUE_NAME = "AuroraEves"

_SHELL_IGNORE_CLASSES = {
    "Progman",
    "WorkerW",
    "Shell_TrayWnd",
    "Shell_SecondaryTrayWnd",
    "Windows.UI.Core.CoreWindow",
    "DV2ControlHost",
}
_DESKTOP_CURSOR_CLASSES = {"SysListView32", "SHELLDLL_DefView", "WorkerW", "Progman"}


class _RECT(ctypes.Structure):
    _fields_ = [
        ("left", wintypes.LONG),
        ("top", wintypes.LONG),
        ("right", wintypes.LONG),
        ("bottom", wintypes.LONG),
    ]


class _MONITORINFOEXW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", _RECT),
        ("rcWork", _RECT),
        ("dwFlags", wintypes.DWORD),
        ("szDevice", wintypes.WCHAR * CCHDEVICENAME),
    ]


class _SYSTEM_POWER_STATUS(ctypes.Structure):
    _fields_ = [
        ("ACLineStatus", ctypes.c_ubyte),
        ("BatteryFlag", ctypes.c_ubyte),
        ("BatteryLifePercent", ctypes.c_ubyte),
        ("SystemStatusFlag", ctypes.c_ubyte),
        ("BatteryLifeTime", wintypes.DWORD),
        ("BatteryFullLifeTime", wintypes.DWORD),
    ]


def _setup_win32():
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    # Strict 64-bit prototypes prevent HWND/pointer truncation
    user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
    user32.FindWindowW.restype = wintypes.HWND

    user32.FindWindowExW.argtypes = [wintypes.HWND, wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR]
    user32.FindWindowExW.restype = wintypes.HWND

    user32.SendMessageTimeoutW.argtypes = [
        wintypes.HWND,
        wintypes.UINT,
        wintypes.WPARAM,
        wintypes.LPARAM,
        wintypes.UINT,
        wintypes.UINT,
        ctypes.POINTER(ctypes.c_size_t),
    ]
    user32.SendMessageTimeoutW.restype = ctypes.c_ssize_t

    user32.SetParent.argtypes = [wintypes.HWND, wintypes.HWND]
    user32.SetParent.restype = wintypes.HWND

    user32.GetParent.argtypes = [wintypes.HWND]
    user32.GetParent.restype = wintypes.HWND

    user32.SetWindowPos.argtypes = [
        wintypes.HWND,
        wintypes.HWND,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        wintypes.UINT,
    ]
    user32.SetWindowPos.restype = wintypes.BOOL

    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(_RECT)]
    user32.GetWindowRect.restype = wintypes.BOOL

    user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetClassNameW.restype = ctypes.c_int

    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.IsWindowVisible.restype = wintypes.BOOL

    user32.IsIconic.argtypes = [wintypes.HWND]
    user32.IsIconic.restype = wintypes.BOOL

    user32.GetForegroundWindow.argtypes = []
    user32.GetForegroundWindow.restype = wintypes.HWND

    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD

    user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
    user32.GetCursorPos.restype = wintypes.BOOL

    user32.WindowFromPoint.argtypes = [wintypes.POINT]
    user32.WindowFromPoint.restype = wintypes.HWND

    user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
    user32.GetAsyncKeyState.restype = ctypes.c_short

    user32.SystemParametersInfoW.argtypes = [wintypes.UINT, wintypes.UINT, ctypes.c_void_p, wintypes.UINT]
    user32.SystemParametersInfoW.restype = wintypes.BOOL

    user32.SetLayeredWindowAttributes.argtypes = [
        wintypes.HWND,
        wintypes.DWORD,
        ctypes.c_ubyte,
        wintypes.DWORD,
    ]
    user32.SetLayeredWindowAttributes.restype = wintypes.BOOL

    if hasattr(user32, "GetWindowLongPtrW"):
        user32.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
        user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
        user32.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
        user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
    else:
        user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
        user32.GetWindowLongW.restype = ctypes.c_long
        user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]
        user32.SetWindowLongW.restype = ctypes.c_long

    enum_mon_proc = ctypes.WINFUNCTYPE(
        wintypes.BOOL, wintypes.HMONITOR, wintypes.HDC, ctypes.POINTER(_RECT), wintypes.LPARAM
    )
    user32.EnumDisplayMonitors.argtypes = [wintypes.HDC, ctypes.POINTER(_RECT), enum_mon_proc, wintypes.LPARAM]
    user32.EnumDisplayMonitors.restype = wintypes.BOOL

    user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(_MONITORINFOEXW)]
    user32.GetMonitorInfoW.restype = wintypes.BOOL

    enum_win_proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.EnumWindows.argtypes = [enum_win_proc, wintypes.LPARAM]
    user32.EnumWindows.restype = wintypes.BOOL

    kernel32.GetSystemPowerStatus.argtypes = [ctypes.POINTER(_SYSTEM_POWER_STATUS)]
    kernel32.GetSystemPowerStatus.restype = wintypes.BOOL

    return user32, kernel32, enum_mon_proc, enum_win_proc


class WindowsBackend(PlatformBackend):
    """Windows 10/11 desktop wallpaper and system integration backend."""

    name = "windows"

    def __init__(self) -> None:
        self._u32, self._k32, self._enum_mon_cb, self._enum_win_cb = _setup_win32()
        try:
            self._dwmapi = ctypes.WinDLL("dwmapi", use_last_error=True)
            self._dwmapi.DwmGetWindowAttribute.argtypes = [
                wintypes.HWND,
                wintypes.DWORD,
                ctypes.c_void_p,
                wintypes.DWORD,
            ]
            self._dwmapi.DwmGetWindowAttribute.restype = ctypes.c_long
        except Exception:
            self._dwmapi = None

        try:
            self._shell32 = ctypes.WinDLL("shell32", use_last_error=True)
            self._shell32.SHQueryUserNotificationState.argtypes = [ctypes.POINTER(ctypes.c_int)]
            self._shell32.SHQueryUserNotificationState.restype = ctypes.c_long
        except Exception:
            self._shell32 = None

        self._saved_styles: dict[int, tuple[int, int]] = {}
        self._last_attach_mode: str = "unattached"

    def _get_long(self, hwnd: int, idx: int) -> int:
        if hasattr(self._u32, "GetWindowLongPtrW"):
            return int(self._u32.GetWindowLongPtrW(wintypes.HWND(hwnd), idx))
        return int(self._u32.GetWindowLongW(wintypes.HWND(hwnd), idx))

    def _set_long(self, hwnd: int, idx: int, val: int) -> None:
        if hasattr(self._u32, "SetWindowLongPtrW"):
            self._u32.SetWindowLongPtrW(wintypes.HWND(hwnd), idx, val)
        else:
            self._u32.SetWindowLongW(wintypes.HWND(hwnd), idx, val)

    def _class_name(self, hwnd: int) -> str:
        if not hwnd:
            return ""
        buf = ctypes.create_unicode_buffer(128)
        n = self._u32.GetClassNameW(wintypes.HWND(hwnd), buf, 128)
        return buf.value[:n] if n > 0 else ""

    def init_process_dpi(self) -> None:
        try:
            # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 == (HANDLE)-4
            self._u32.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
            self._u32.SetProcessDpiAwarenessContext.restype = wintypes.BOOL
            if self._u32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
                return
        except Exception:
            pass
        try:
            shcore = ctypes.WinDLL("shcore", use_last_error=True)
            shcore.SetProcessDpiAwareness.argtypes = [ctypes.c_int]
            shcore.SetProcessDpiAwareness.restype = ctypes.c_long
            shcore.SetProcessDpiAwareness(2)
            return
        except Exception:
            pass
        try:
            self._u32.SetProcessDPIAware()
        except Exception:
            pass

    def list_monitors(self) -> list[MonitorInfo]:
        monitors: list[MonitorInfo] = []

        def _cb(hmon, hdc, lprc, lparam):
            info = _MONITORINFOEXW()
            info.cbSize = ctypes.sizeof(_MONITORINFOEXW)
            if self._u32.GetMonitorInfoW(hmon, ctypes.byref(info)):
                r = info.rcMonitor
                name = info.szDevice or f"DISPLAY_{len(monitors) + 1}"
                monitors.append(
                    MonitorInfo(
                        id=name,
                        name=name,
                        x=int(r.left),
                        y=int(r.top),
                        width=int(r.right - r.left),
                        height=int(r.bottom - r.top),
                        primary=bool(info.dwFlags & MONITORINFOF_PRIMARY),
                        scale=1.0,
                    )
                )
            return True

        cb_inst = self._enum_mon_cb(_cb)
        self._u32.EnumDisplayMonitors(None, None, cb_inst, 0)
        return monitors

    def _spawn_workerw(self, progman: int) -> None:
        res = ctypes.c_size_t(0)
        # Win11 24H2/25H2 & Win10 WorkerW spawn message
        self._u32.SendMessageTimeoutW(
            wintypes.HWND(progman), 0x052C, 0x0D, 0x01, SMTO_NORMAL, 1000, ctypes.byref(res)
        )
        self._u32.SendMessageTimeoutW(
            wintypes.HWND(progman), 0x052C, 0x0, 0x0, SMTO_NORMAL, 1000, ctypes.byref(res)
        )

    def _find_wallpaper_host(self) -> tuple[int, int, str]:
        """Return (parent_hwnd, insert_after_hwnd_or_0, layout_name)."""
        progman = int(self._u32.FindWindowW("Progman", None) or 0)
        if not progman:
            return (0, 0, "none")

        self._spawn_workerw(progman)

        # 1) Check Windows 11 24H2/25H2+ raised Progman layout:
        #    SHELLDLL_DefView and/or WorkerW are direct children of Progman.
        defview_in_progman = int(self._u32.FindWindowExW(wintypes.HWND(progman), None, "SHELLDLL_DefView", None) or 0)
        if defview_in_progman:
            child_worker = int(
                self._u32.FindWindowExW(wintypes.HWND(progman), wintypes.HWND(defview_in_progman), "WorkerW", None)
                or self._u32.FindWindowExW(wintypes.HWND(progman), None, "WorkerW", None)
                or 0
            )
            if child_worker:
                # Attach directly to Progman's child WorkerW or behind SHELLDLL_DefView
                return (progman, defview_in_progman, "win11_progman_raised")
            return (progman, defview_in_progman, "win11_progman_behind_defview")

        # 2) Classic Windows 10 / Windows 11 <=23H2 layout:
        #    A top-level WorkerW hosts SHELLDLL_DefView, and the next sibling WorkerW is behind it.
        worker_holder: list[int] = []

        def _enum_cb(hwnd, lparam):
            defview = int(self._u32.FindWindowExW(hwnd, None, "SHELLDLL_DefView", None) or 0)
            if defview:
                next_worker = int(self._u32.FindWindowExW(None, hwnd, "WorkerW", None) or 0)
                if next_worker:
                    worker_holder.append(next_worker)
                    return False
            return True

        cb_inst = self._enum_win_cb(_enum_cb)
        self._u32.EnumWindows(cb_inst, 0)
        if worker_holder:
            return (worker_holder[0], 0, "win10_workerw")

        return (0, 0, "unavailable")

    def attach_wallpaper(
        self,
        win_id: int,
        monitor_rect: tuple[int, int, int, int],
        all_bounds: tuple[int, int, int, int],
    ) -> AttachResult:
        hwnd = int(win_id)
        if not hwnd:
            return AttachResult(False, "invalid", "Invalid window handle.")

        parent_hwnd, insert_after, layout = self._find_wallpaper_host()
        if not parent_hwnd:
            self._last_attach_mode = "fallback_desktop_unavailable"
            return AttachResult(
                False,
                "fallback",
                "Could not locate Windows Progman/WorkerW desktop host; using fallback window mode.",
            )

        if hwnd not in self._saved_styles:
            self._saved_styles[hwnd] = (self._get_long(hwnd, GWL_STYLE), self._get_long(hwnd, GWL_EXSTYLE))

        style = self._get_long(hwnd, GWL_STYLE)
        ex_style = self._get_long(hwnd, GWL_EXSTYLE)

        new_style = (style & ~WS_POPUP) | WS_CHILD | WS_VISIBLE | WS_CLIPSIBLINGS
        new_ex = ex_style | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW | WS_EX_TRANSPARENT

        if layout.startswith("win11_progman"):
            # Windows 11 24H2/25H2 (Build 26100+): Progman uses WS_EX_NOREDIRECTIONBITMAP
            # and SHELLDLL_DefView is a layered child; our child must also be WS_EX_LAYERED
            # with full alpha so DWM composites it visibly instead of rendering black.
            new_ex |= WS_EX_LAYERED
            self._set_long(hwnd, GWL_EXSTYLE, new_ex)
            self._u32.SetLayeredWindowAttributes(wintypes.HWND(hwnd), 0, 255, LWA_ALPHA)

        self._u32.SetParent(wintypes.HWND(hwnd), wintypes.HWND(parent_hwnd))
        self._set_long(hwnd, GWL_STYLE, new_style)
        self._set_long(hwnd, GWL_EXSTYLE, new_ex)
        if layout.startswith("win11_progman"):
            self._u32.SetLayeredWindowAttributes(wintypes.HWND(hwnd), 0, 255, LWA_ALPHA)

        # Compute coordinates relative to parent window's screen rect
        p_rect = _RECT()
        if self._u32.GetWindowRect(wintypes.HWND(parent_hwnd), ctypes.byref(p_rect)):
            rel_x = monitor_rect[0] - int(p_rect.left)
            rel_y = monitor_rect[1] - int(p_rect.top)
        else:
            rel_x = monitor_rect[0] - all_bounds[0]
            rel_y = monitor_rect[1] - all_bounds[1]

        z_after = wintypes.HWND(insert_after) if insert_after else HWND_BOTTOM
        self._u32.SetWindowPos(
            wintypes.HWND(hwnd),
            z_after,
            int(rel_x),
            int(rel_y),
            int(monitor_rect[2]),
            int(monitor_rect[3]),
            SWP_NOACTIVATE | SWP_SHOWWINDOW | SWP_FRAMECHANGED,
        )
        self._last_attach_mode = layout
        return AttachResult(True, layout, f"Attached to desktop ({layout})")

    def detach_wallpaper(self, win_id: int) -> None:
        hwnd = int(win_id)
        if not hwnd:
            return
        try:
            self._u32.SetParent(wintypes.HWND(hwnd), None)
            if hwnd in self._saved_styles:
                old_style, old_ex = self._saved_styles.pop(hwnd)
                self._set_long(hwnd, GWL_STYLE, old_style)
                self._set_long(hwnd, GWL_EXSTYLE, old_ex)
        except Exception:
            pass
        # Trigger Windows to repaint the static wallpaper cleanly so no ghost pixels remain
        try:
            buf = ctypes.create_unicode_buffer(512)
            if self._u32.SystemParametersInfoW(SPI_GETDESKWALLPAPER, 512, buf, 0) and buf.value:
                self._u32.SystemParametersInfoW(SPI_SETDESKWALLPAPER, 0, buf, SPIF_SENDCHANGE)
        except Exception:
            pass

    def get_desktop_cursor(self, own_pid: int) -> CursorState | None:
        pt = wintypes.POINT()
        if not self._u32.GetCursorPos(ctypes.byref(pt)):
            return None
        hwnd_under = int(self._u32.WindowFromPoint(pt) or 0)
        over_desktop = False
        if hwnd_under:
            pid = wintypes.DWORD(0)
            self._u32.GetWindowThreadProcessId(wintypes.HWND(hwnd_under), ctypes.byref(pid))
            if int(pid.value) == own_pid or self._class_name(hwnd_under) in _DESKTOP_CURSOR_CLASSES:
                over_desktop = True
        left_down = bool(self._u32.GetAsyncKeyState(VK_LBUTTON) & 0x8000)
        return CursorState(x=int(pt.x), y=int(pt.y), left_pressed=left_down, over_desktop=over_desktop)

    def is_fullscreen_app_running(
        self,
        own_pid: int,
        monitor_rect: tuple[int, int, int, int] | None = None,
    ) -> bool:
        if self._shell32 is not None:
            try:
                state = ctypes.c_int(0)
                if self._shell32.SHQueryUserNotificationState(ctypes.byref(state)) == 0:
                    if state.value in (QUNS_BUSY, QUNS_RUNNING_D3D_FULL_SCREEN, QUNS_PRESENTATION_MODE):
                        return True
            except Exception:
                pass

        fg = int(self._u32.GetForegroundWindow() or 0)
        if not fg or not self._u32.IsWindowVisible(wintypes.HWND(fg)) or self._u32.IsIconic(wintypes.HWND(fg)):
            return False

        pid = wintypes.DWORD(0)
        self._u32.GetWindowThreadProcessId(wintypes.HWND(fg), ctypes.byref(pid))
        if int(pid.value) == own_pid:
            return False

        if self._class_name(fg) in _SHELL_IGNORE_CLASSES:
            return False

        if self._dwmapi is not None:
            try:
                cloaked = wintypes.DWORD(0)
                hr = self._dwmapi.DwmGetWindowAttribute(
                    wintypes.HWND(fg), DWMWA_CLOAKED, ctypes.byref(cloaked), ctypes.sizeof(cloaked)
                )
                if hr == 0 and cloaked.value != 0:
                    return False
            except Exception:
                pass

        rect = _RECT()
        got_rect = False
        if self._dwmapi is not None:
            try:
                hr = self._dwmapi.DwmGetWindowAttribute(
                    wintypes.HWND(fg), DWMWA_EXTENDED_FRAME_BOUNDS, ctypes.byref(rect), ctypes.sizeof(rect)
                )
                got_rect = (hr == 0)
            except Exception:
                got_rect = False
        if not got_rect:
            got_rect = bool(self._u32.GetWindowRect(wintypes.HWND(fg), ctypes.byref(rect)))
        if not got_rect:
            return False

        win_w = int(rect.right - rect.left)
        win_h = int(rect.bottom - rect.top)
        if win_w <= 0 or win_h <= 0:
            return False

        monitors = [monitor_rect] if monitor_rect else [m.rect for m in self.list_monitors()]
        for mx, my, mw, mh in monitors:
            if (
                rect.left <= mx + 2
                and rect.top <= my + 2
                and rect.right >= mx + mw - 2
                and rect.bottom >= my + mh - 2
            ):
                return True
        return False

    def is_on_battery(self) -> bool:
        status = _SYSTEM_POWER_STATUS()
        if not self._k32.GetSystemPowerStatus(ctypes.byref(status)):
            return False
        # ACLineStatus == 0 means offline / on battery; 255 means unknown
        return status.ACLineStatus == 0

    @staticmethod
    def _build_startup_command(command_args: list[str] | None = None) -> str:
        exe = Path(sys.executable)
        pythonw = exe.with_name("pythonw.exe")
        runner = str(pythonw if pythonw.exists() else exe)
        args = command_args if command_args is not None else ["-m", "aurora_eves", "--tray"]
        quoted = " ".join(f'"{a}"' if " " in a else a for a in args)
        return f'"{runner}" {quoted}'

    def get_startup_enabled(self) -> bool:
        import winreg

        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY_PATH, 0, winreg.KEY_READ) as key:
                val, _ = winreg.QueryValueEx(key, RUN_VALUE_NAME)
                return bool(val)
        except OSError:
            return False

    def set_startup_enabled(self, enabled: bool, command_args: list[str] | None = None) -> bool:
        import winreg

        try:
            with winreg.CreateKeyEx(
                winreg.HKEY_CURRENT_USER, RUN_KEY_PATH, 0, winreg.KEY_SET_VALUE
            ) as key:
                if enabled:
                    cmd = self._build_startup_command(command_args)
                    winreg.SetValueEx(key, RUN_VALUE_NAME, 0, winreg.REG_SZ, cmd)
                else:
                    try:
                        winreg.DeleteValue(key, RUN_VALUE_NAME)
                    except FileNotFoundError:
                        pass
            return True
        except OSError:
            return False

    def backend_summary(self) -> str:
        ver = sys.getwindowsversion()
        build = getattr(ver, "build", 0)
        return f"Windows (Build {build}) · {self._last_attach_mode}"
