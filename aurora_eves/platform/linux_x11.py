"""Linux X11 desktop wallpaper backend using EWMH atoms & XShape via ctypes."""

from __future__ import annotations

import ctypes
import ctypes.util
import os

from aurora_eves.platform.base import AttachResult, CursorState, MonitorInfo, PlatformBackend
from aurora_eves.platform.linux_common import (
    get_linux_autostart_enabled,
    is_linux_on_battery,
    set_linux_autostart_enabled,
)

_XA_ATOM = 4
_XA_CARDINAL = 6
_PROP_MODE_REPLACE = 0
_SUBSTRUCTURE_NOTIFY = 1 << 19
_SUBSTRUCTURE_REDIRECT = 1 << 20
_SHAPE_INPUT = 2
_SHAPE_SET = 0


class _XRectangle(ctypes.Structure):
    _fields_ = [
        ("x", ctypes.c_short),
        ("y", ctypes.c_short),
        ("width", ctypes.c_ushort),
        ("height", ctypes.c_ushort),
    ]


class _XClientMessageData(ctypes.Union):
    _fields_ = [("l", ctypes.c_long * 5)]


class _XClientMessageEvent(ctypes.Structure):
    _fields_ = [
        ("type", ctypes.c_int),
        ("serial", ctypes.c_ulong),
        ("send_event", ctypes.c_int),
        ("display", ctypes.c_void_p),
        ("window", ctypes.c_ulong),
        ("message_type", ctypes.c_ulong),
        ("format", ctypes.c_int),
        ("data", _XClientMessageData),
    ]


class LinuxX11Backend(PlatformBackend):
    """X11 EWMH _NET_WM_WINDOW_TYPE_DESKTOP wallpaper backend (works on Arch/KDE/XFCE/i3/etc.)."""

    name = "linux_x11"

    def __init__(self) -> None:
        self._x11 = None
        self._xext = None
        self._display = None
        self._init_x11()

    def _init_x11(self) -> None:
        lib_name = ctypes.util.find_library("X11") or "libX11.so.6"
        try:
            x11 = ctypes.CDLL(lib_name)
        except OSError:
            return

        x11.XOpenDisplay.argtypes = [ctypes.c_char_p]
        x11.XOpenDisplay.restype = ctypes.c_void_p
        x11.XCloseDisplay.argtypes = [ctypes.c_void_p]
        x11.XCloseDisplay.restype = ctypes.c_int
        x11.XDefaultRootWindow.argtypes = [ctypes.c_void_p]
        x11.XDefaultRootWindow.restype = ctypes.c_ulong
        x11.XInternAtom.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int]
        x11.XInternAtom.restype = ctypes.c_ulong
        x11.XChangeProperty.argtypes = [
            ctypes.c_void_p,
            ctypes.c_ulong,
            ctypes.c_ulong,
            ctypes.c_ulong,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_void_p,
            ctypes.c_int,
        ]
        x11.XChangeProperty.restype = ctypes.c_int
        x11.XLowerWindow.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
        x11.XLowerWindow.restype = ctypes.c_int
        x11.XFlush.argtypes = [ctypes.c_void_p]
        x11.XFlush.restype = ctypes.c_int
        x11.XQueryPointer.argtypes = [
            ctypes.c_void_p,
            ctypes.c_ulong,
            ctypes.POINTER(ctypes.c_ulong),
            ctypes.POINTER(ctypes.c_ulong),
            ctypes.POINTER(ctypes.c_int),
            ctypes.POINTER(ctypes.c_int),
            ctypes.POINTER(ctypes.c_int),
            ctypes.POINTER(ctypes.c_int),
            ctypes.POINTER(ctypes.c_uint),
        ]
        x11.XQueryPointer.restype = ctypes.c_int
        x11.XGetWindowProperty.argtypes = [
            ctypes.c_void_p,
            ctypes.c_ulong,
            ctypes.c_ulong,
            ctypes.c_long,
            ctypes.c_long,
            ctypes.c_int,
            ctypes.c_ulong,
            ctypes.POINTER(ctypes.c_ulong),
            ctypes.POINTER(ctypes.c_int),
            ctypes.POINTER(ctypes.c_ulong),
            ctypes.POINTER(ctypes.c_ulong),
            ctypes.POINTER(ctypes.c_void_p),
        ]
        x11.XGetWindowProperty.restype = ctypes.c_int
        x11.XFree.argtypes = [ctypes.c_void_p]
        x11.XFree.restype = ctypes.c_int

        self._x11 = x11
        disp_env = os.environ.get("DISPLAY")
        self._display = x11.XOpenDisplay(disp_env.encode("utf-8") if disp_env else None)

        xext_name = ctypes.util.find_library("Xext") or "libXext.so.6"
        try:
            xext = ctypes.CDLL(xext_name)
            xext.XShapeCombineRectangles.argtypes = [
                ctypes.c_void_p,
                ctypes.c_ulong,
                ctypes.c_int,
                ctypes.c_int,
                ctypes.c_int,
                ctypes.POINTER(_XRectangle),
                ctypes.c_int,
                ctypes.c_int,
                ctypes.c_int,
            ]
            self._xext = xext
        except OSError:
            self._xext = None

    def init_process_dpi(self) -> None:
        # Qt handles X11/Xft scaling natively when QT_ENABLE_HIGHDPI_SCALING is left enabled.
        pass

    def list_monitors(self) -> list[MonitorInfo]:
        try:
            from PySide6.QtGui import QGuiApplication

            app = QGuiApplication.instance()
            if app is not None:
                primary = app.primaryScreen()
                out: list[MonitorInfo] = []
                for idx, scr in enumerate(app.screens()):
                    g = scr.geometry()
                    dpr = float(scr.devicePixelRatio())
                    out.append(
                        MonitorInfo(
                            id=scr.name() or f"X11_{idx}",
                            name=scr.name() or f"Display {idx + 1}",
                            x=int(round(g.x() * dpr)),
                            y=int(round(g.y() * dpr)),
                            width=int(round(g.width() * dpr)),
                            height=int(round(g.height() * dpr)),
                            primary=(scr == primary),
                            scale=dpr,
                        )
                    )
                if out:
                    return out
        except Exception:
            pass
        return [MonitorInfo(id="default", name="Default X11 Display", x=0, y=0, width=1920, height=1080, primary=True)]

    def attach_wallpaper(
        self,
        win_id: int,
        monitor_rect: tuple[int, int, int, int],
        all_bounds: tuple[int, int, int, int],
    ) -> AttachResult:
        if self._x11 is None or not self._display:
            return AttachResult(False, "x11_unavailable", "X11 display connection unavailable.")

        x11 = self._x11
        d = self._display
        wid = ctypes.c_ulong(int(win_id))

        atom_type = x11.XInternAtom(d, b"_NET_WM_WINDOW_TYPE", 0)
        atom_desktop = x11.XInternAtom(d, b"_NET_WM_WINDOW_TYPE_DESKTOP", 0)
        type_arr = (ctypes.c_ulong * 1)(atom_desktop)
        x11.XChangeProperty(d, wid, atom_type, _XA_ATOM, 32, _PROP_MODE_REPLACE, type_arr, 1)

        atom_state = x11.XInternAtom(d, b"_NET_WM_STATE", 0)
        states = [
            x11.XInternAtom(d, b"_NET_WM_STATE_BELOW", 0),
            x11.XInternAtom(d, b"_NET_WM_STATE_STICKY", 0),
            x11.XInternAtom(d, b"_NET_WM_STATE_SKIP_TASKBAR", 0),
            x11.XInternAtom(d, b"_NET_WM_STATE_SKIP_PAGER", 0),
        ]
        state_arr = (ctypes.c_ulong * len(states))(*states)
        x11.XChangeProperty(d, wid, atom_state, _XA_ATOM, 32, _PROP_MODE_REPLACE, state_arr, len(states))

        # Show on all virtual desktops (0xFFFFFFFF)
        atom_desk = x11.XInternAtom(d, b"_NET_WM_DESKTOP", 0)
        all_desk = (ctypes.c_ulong * 1)(0xFFFFFFFF)
        x11.XChangeProperty(d, wid, atom_desk, _XA_CARDINAL, 32, _PROP_MODE_REPLACE, all_desk, 1)

        # Input click-through so desktop icons and right-click menu remain interactive
        if self._xext is not None:
            empty_rect = _XRectangle(0, 0, 0, 0)
            self._xext.XShapeCombineRectangles(
                d, wid, _SHAPE_INPUT, 0, 0, ctypes.byref(empty_rect), 0, _SHAPE_SET, 0
            )

        x11.XLowerWindow(d, wid)
        x11.XFlush(d)
        return AttachResult(True, "x11_ewmh_desktop", "Attached to X11 desktop layer (_NET_WM_WINDOW_TYPE_DESKTOP)")

    def detach_wallpaper(self, win_id: int) -> None:
        if self._x11 is None or not self._display:
            return
        try:
            self._x11.XFlush(self._display)
        except Exception:
            pass

    def get_desktop_cursor(self, own_pid: int) -> CursorState | None:
        if self._x11 is None or not self._display:
            return None
        d = self._display
        root = self._x11.XDefaultRootWindow(d)
        root_ret = ctypes.c_ulong(0)
        child_ret = ctypes.c_ulong(0)
        rx = ctypes.c_int(0)
        ry = ctypes.c_int(0)
        wx = ctypes.c_int(0)
        wy = ctypes.c_int(0)
        mask = ctypes.c_uint(0)
        ok = self._x11.XQueryPointer(
            d,
            root,
            ctypes.byref(root_ret),
            ctypes.byref(child_ret),
            ctypes.byref(rx),
            ctypes.byref(ry),
            ctypes.byref(wx),
            ctypes.byref(wy),
            ctypes.byref(mask),
        )
        if not ok:
            return None
        left_pressed = bool(mask.value & (1 << 8))
        return CursorState(x=int(rx.value), y=int(ry.value), left_pressed=left_pressed, over_desktop=True)

    def is_fullscreen_app_running(
        self,
        own_pid: int,
        monitor_rect: tuple[int, int, int, int] | None = None,
    ) -> bool:
        if self._x11 is None or not self._display:
            return False
        d = self._display
        root = self._x11.XDefaultRootWindow(d)
        atom_active = self._x11.XInternAtom(d, b"_NET_ACTIVE_WINDOW", 0)
        actual_type = ctypes.c_ulong(0)
        actual_fmt = ctypes.c_int(0)
        nitems = ctypes.c_ulong(0)
        bytes_after = ctypes.c_ulong(0)
        prop_ptr = ctypes.c_void_p(0)

        rc = self._x11.XGetWindowProperty(
            d,
            root,
            atom_active,
            0,
            1,
            0,
            0,
            ctypes.byref(actual_type),
            ctypes.byref(actual_fmt),
            ctypes.byref(nitems),
            ctypes.byref(bytes_after),
            ctypes.byref(prop_ptr),
        )
        if rc != 0 or not prop_ptr or nitems.value == 0:
            return False

        try:
            active_wid = ctypes.cast(prop_ptr, ctypes.POINTER(ctypes.c_ulong)).contents.value
        finally:
            self._x11.XFree(prop_ptr)

        if not active_wid:
            return False

        atom_state = self._x11.XInternAtom(d, b"_NET_WM_STATE", 0)
        atom_fs = self._x11.XInternAtom(d, b"_NET_WM_STATE_FULLSCREEN", 0)
        rc2 = self._x11.XGetWindowProperty(
            d,
            ctypes.c_ulong(active_wid),
            atom_state,
            0,
            16,
            0,
            _XA_ATOM,
            ctypes.byref(actual_type),
            ctypes.byref(actual_fmt),
            ctypes.byref(nitems),
            ctypes.byref(bytes_after),
            ctypes.byref(prop_ptr),
        )
        if rc2 != 0 or not prop_ptr or nitems.value == 0:
            return False

        try:
            atoms = ctypes.cast(prop_ptr, ctypes.POINTER(ctypes.c_ulong))
            for idx in range(int(nitems.value)):
                if atoms[idx] == atom_fs:
                    return True
        finally:
            self._x11.XFree(prop_ptr)
        return False

    def is_on_battery(self) -> bool:
        return is_linux_on_battery()

    def get_startup_enabled(self) -> bool:
        return get_linux_autostart_enabled()

    def set_startup_enabled(self, enabled: bool, command_args: list[str] | None = None) -> bool:
        return set_linux_autostart_enabled(enabled, command_args)

    def backend_summary(self) -> str:
        xshape = "XShape" if self._xext is not None else "no-XShape"
        return f"Linux X11 (EWMH desktop layer, {xshape})"
