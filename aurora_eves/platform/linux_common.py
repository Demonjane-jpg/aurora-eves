"""Shared Linux utilities: session detection, XDG autostart .desktop, and sysfs battery check."""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import sys


@dataclass(frozen=True)
class LinuxSessionInfo:
    """Detected Linux display server and compositor/desktop environment."""

    display_server: str  # "wayland" | "x11" | "unknown"
    compositor: str      # "hyprland" | "sway" | "wlroots" | "kde" | "gnome" | "x11" | "unknown"
    desktop_raw: str


def detect_linux_session(env: dict[str, str] | None = None) -> LinuxSessionInfo:
    """Inspect environment variables to determine X11 vs Wayland and compositor family."""
    e = os.environ if env is None else env
    xdg_session = e.get("XDG_SESSION_TYPE", "").strip().lower()
    wayland_disp = e.get("WAYLAND_DISPLAY", "").strip()
    x11_disp = e.get("DISPLAY", "").strip()
    desktop_raw = e.get("XDG_CURRENT_DESKTOP", "") or e.get("DESKTOP_SESSION", "")
    desktop_low = desktop_raw.lower()

    if xdg_session == "wayland" or wayland_disp:
        if e.get("HYPRLAND_INSTANCE_SIGNATURE") or "hyprland" in desktop_low:
            comp = "hyprland"
        elif e.get("SWAYSOCK") or "sway" in desktop_low:
            comp = "sway"
        elif any(k in desktop_low for k in ("river", "wayfire", "labwc", "niri", "wlroots")):
            comp = "wlroots"
        elif "kde" in desktop_low or "plasma" in desktop_low:
            comp = "kde"
        elif "gnome" in desktop_low:
            comp = "gnome"
        else:
            comp = "wlroots" if wayland_disp else "unknown"
        return LinuxSessionInfo("wayland", comp, desktop_raw)

    if xdg_session == "x11" or x11_disp:
        return LinuxSessionInfo("x11", "x11", desktop_raw)

    return LinuxSessionInfo("unknown", "unknown", desktop_raw)


def get_xdg_autostart_path(config_home: Path | None = None) -> Path:
    """Return ~/.config/autostart/aurora-eves.desktop (respecting XDG_CONFIG_HOME)."""
    if config_home is not None:
        base = config_home
    else:
        xdg = os.environ.get("XDG_CONFIG_HOME")
        base = Path(xdg) if xdg else Path.home() / ".config"
    return base / "autostart" / "aurora-eves.desktop"


def get_linux_autostart_enabled(config_home: Path | None = None) -> bool:
    return get_xdg_autostart_path(config_home).exists()


def set_linux_autostart_enabled(
    enabled: bool,
    command_args: list[str] | None = None,
    config_home: Path | None = None,
) -> bool:
    path = get_xdg_autostart_path(config_home)
    try:
        if not enabled:
            path.unlink(missing_ok=True)
            return True
        path.parent.mkdir(parents=True, exist_ok=True)
        args = command_args if command_args is not None else ["-m", "aurora_eves", "--tray"]
        exec_line = f'"{sys.executable}" ' + " ".join(f'"{a}"' if " " in a else a for a in args)
        desktop_entry = (
            "[Desktop Entry]\n"
            "Type=Application\n"
            "Name=AuroraEves\n"
            "Comment=Audio-reactive northern lights live wallpaper\n"
            f"Exec={exec_line}\n"
            "Terminal=false\n"
            "X-GNOME-Autostart-enabled=true\n"
        )
        path.write_text(desktop_entry, encoding="utf-8")
        return True
    except OSError:
        return False


def is_linux_on_battery(power_supply_dir: Path | None = None) -> bool:
    """Inspect /sys/class/power_supply to determine whether the system is discharging on battery."""
    root = power_supply_dir or Path("/sys/class/power_supply")
    if not root.exists():
        return False
    try:
        for entry in root.iterdir():
            type_file = entry / "type"
            if not type_file.exists():
                continue
            ptype = type_file.read_text(encoding="utf-8").strip().lower()
            if ptype == "mains":
                online = entry / "online"
                if online.exists() and online.read_text(encoding="utf-8").strip() == "1":
                    return False
        for entry in root.iterdir():
            status_file = entry / "status"
            if status_file.exists():
                status = status_file.read_text(encoding="utf-8").strip().lower()
                if status == "discharging":
                    return True
    except OSError:
        return False
    return False
