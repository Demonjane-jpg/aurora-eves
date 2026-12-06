"""Linux Wayland wallpaper backend (wlroots layer-shell-qt, Hyprland, Sway, KDE, GNOME)."""

from __future__ import annotations

import json
import shutil
import subprocess

from aurora_eves.platform.base import AttachResult, CursorState, MonitorInfo, PlatformBackend
from aurora_eves.platform.linux_common import (
    LinuxSessionInfo,
    detect_linux_session,
    get_linux_autostart_enabled,
    is_linux_on_battery,
    set_linux_autostart_enabled,
)


class LinuxWaylandBackend(PlatformBackend):
    """Wayland compositor integration supporting wlroots layer-shell-qt & honest DE reporting."""

    name = "linux_wayland"

    def __init__(self, session_info: LinuxSessionInfo | None = None) -> None:
        self.session = session_info or detect_linux_session()
        self._last_mode = f"wayland_{self.session.compositor}"

    def init_process_dpi(self) -> None:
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
                            id=scr.name() or f"WL_{idx}",
                            name=scr.name() or f"Wayland Output {idx + 1}",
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
        return [MonitorInfo(id="default", name="Wayland Display", x=0, y=0, width=1920, height=1080, primary=True)]

    def attach_wallpaper(
        self,
        win_id: int,
        monitor_rect: tuple[int, int, int, int],
        all_bounds: tuple[int, int, int, int],
    ) -> AttachResult:
        comp = self.session.compositor
        if comp == "gnome":
            self._last_mode = "gnome_wayland_windowed_fallback"
            return AttachResult(
                False,
                self._last_mode,
                "GNOME Wayland restricts third-party wlr-layer-shell background surfaces; running in borderless/fullscreen mode.",
            )

        # Try layer-shell-qt if installed (Arch package: layer-shell-qt + qt6-wayland)
        try:
            import LayerShellQt  # type: ignore[import-not-found]
            from PySide6.QtGui import QGuiApplication

            for win in QGuiApplication.allWindows():
                if int(win.winId()) == int(win_id):
                    ls = LayerShellQt.Window.get(win)
                    ls.setLayer(LayerShellQt.Window.LayerBackground)
                    ls.setExclusiveZone(-1)
                    ls.setKeyboardInteractivity(LayerShellQt.Window.KeyboardInteractivityNone)
                    self._last_mode = f"layer_shell_qt_{comp}"
                    return AttachResult(True, self._last_mode, f"Attached via LayerShellQt ({comp})")
        except Exception:
            pass

        if comp in ("hyprland", "sway", "wlroots"):
            self._last_mode = f"wlroots_{comp}_qt_wayland"
            return AttachResult(
                False,
                self._last_mode,
                f"Detected {comp} Wayland. Install 'layer-shell-qt' & 'qt6-wayland' for native background layer attachment; using borderless window.",
            )

        if comp == "kde":
            self._last_mode = "kde_wayland_fallback"
            return AttachResult(
                False,
                self._last_mode,
                "KDE Plasma Wayland desktop layer requires 'layer-shell-qt' bindings or XWayland; using borderless/fullscreen mode.",
            )

        return AttachResult(
            False,
            "wayland_fallback",
            f"Wayland compositor '{comp}' does not expose desktop background attachment; using borderless mode.",
        )

    def detach_wallpaper(self, win_id: int) -> None:
        pass

    def get_desktop_cursor(self, own_pid: int) -> CursorState | None:
        if self.session.compositor == "hyprland" and shutil.which("hyprctl"):
            try:
                out = subprocess.check_output(
                    ["hyprctl", "cursorpos", "-j"], text=True, stderr=subprocess.DEVNULL, timeout=0.4
                )
                data = json.loads(out)
                return CursorState(
                    x=int(data.get("x", 0)),
                    y=int(data.get("y", 0)),
                    left_pressed=False,
                    over_desktop=True,
                )
            except Exception:
                return None
        return None

    def is_fullscreen_app_running(
        self,
        own_pid: int,
        monitor_rect: tuple[int, int, int, int] | None = None,
    ) -> bool:
        if self.session.compositor == "hyprland" and shutil.which("hyprctl"):
            try:
                out = subprocess.check_output(
                    ["hyprctl", "activewindow", "-j"], text=True, stderr=subprocess.DEVNULL, timeout=0.5
                )
                data = json.loads(out)
                if data and int(data.get("pid", 0)) != own_pid:
                    return bool(data.get("fullscreen", 0))
            except Exception:
                return False
        elif self.session.compositor == "sway" and shutil.which("swaymsg"):
            try:
                out = subprocess.check_output(
                    ["swaymsg", "-t", "get_tree"], text=True, stderr=subprocess.DEVNULL, timeout=0.6
                )
                tree = json.loads(out)

                def _has_fs(node) -> bool:
                    if node.get("focused") and node.get("pid") != own_pid and node.get("fullscreen_mode", 0) > 0:
                        return True
                    for child in node.get("nodes", []) + node.get("floating_nodes", []):
                        if _has_fs(child):
                            return True
                    return False

                return _has_fs(tree)
            except Exception:
                return False
        return False

    def is_on_battery(self) -> bool:
        return is_linux_on_battery()

    def get_startup_enabled(self) -> bool:
        return get_linux_autostart_enabled()

    def set_startup_enabled(self, enabled: bool, command_args: list[str] | None = None) -> bool:
        return set_linux_autostart_enabled(enabled, command_args)

    def backend_summary(self) -> str:
        return f"Linux Wayland ({self.session.compositor}) · {self._last_mode}"
