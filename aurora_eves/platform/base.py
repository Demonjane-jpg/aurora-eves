"""Platform backend abstractions for multi-monitor wallpaper attachment, cursor, power, and startup."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass(frozen=True)
class MonitorInfo:
    """Physical display geometry and identity."""

    id: str
    name: str
    x: int
    y: int
    width: int
    height: int
    primary: bool = False
    scale: float = 1.0

    @property
    def rect(self) -> tuple[int, int, int, int]:
        return (self.x, self.y, self.width, self.height)


@dataclass(frozen=True)
class AttachResult:
    """Result of attempting to attach a window behind desktop icons."""

    ok: bool
    mode_used: str
    message: str


@dataclass(frozen=True)
class CursorState:
    """Global desktop pointer state for mouse-interactive wallpapers."""

    x: int
    y: int
    left_pressed: bool
    over_desktop: bool


class PlatformBackend(ABC):
    """OS-specific integration interface (Windows 10/11, Linux X11, Linux Wayland)."""

    name: str = "generic"

    @abstractmethod
    def init_process_dpi(self) -> None:
        """Configure process DPI awareness before creating GUI windows."""

    @abstractmethod
    def list_monitors(self) -> list[MonitorInfo]:
        """Return physical monitor rectangles in virtual screen coordinates."""

    @abstractmethod
    def attach_wallpaper(
        self,
        win_id: int,
        monitor_rect: tuple[int, int, int, int],
        all_bounds: tuple[int, int, int, int],
    ) -> AttachResult:
        """Attach window behind desktop icons covering monitor_rect."""

    @abstractmethod
    def detach_wallpaper(self, win_id: int) -> None:
        """Detach window from desktop wallpaper layer and clean up desktop state."""

    @abstractmethod
    def get_desktop_cursor(self, own_pid: int) -> CursorState | None:
        """Return global cursor state if over desktop or our own window."""

    @abstractmethod
    def is_fullscreen_app_running(
        self,
        own_pid: int,
        monitor_rect: tuple[int, int, int, int] | None = None,
    ) -> bool:
        """Return True if another application is running fullscreen."""

    @abstractmethod
    def is_on_battery(self) -> bool:
        """Return True if system is running on battery power (not AC)."""

    @abstractmethod
    def get_startup_enabled(self) -> bool:
        """Return True if launch-at-startup is configured."""

    @abstractmethod
    def set_startup_enabled(self, enabled: bool, command_args: list[str] | None = None) -> bool:
        """Enable or disable launch-at-startup for the current user."""

    @abstractmethod
    def backend_summary(self) -> str:
        """Human-readable description of active desktop/wallpaper integration."""
