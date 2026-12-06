"""Platform backend selection and exports."""

from __future__ import annotations

import sys

from aurora_eves.platform.base import AttachResult, CursorState, MonitorInfo, PlatformBackend
from aurora_eves.platform.linux_common import detect_linux_session


def create_platform_backend() -> PlatformBackend:
    """Instantiate the appropriate OS/compositor platform backend."""
    if sys.platform == "win32":
        from aurora_eves.platform.windows import WindowsBackend

        return WindowsBackend()

    session = detect_linux_session()
    if session.display_server == "wayland":
        from aurora_eves.platform.linux_wayland import LinuxWaylandBackend

        return LinuxWaylandBackend(session)

    from aurora_eves.platform.linux_x11 import LinuxX11Backend

    return LinuxX11Backend()


__all__ = [
    "AttachResult",
    "CursorState",
    "MonitorInfo",
    "PlatformBackend",
    "create_platform_backend",
    "detect_linux_session",
]
