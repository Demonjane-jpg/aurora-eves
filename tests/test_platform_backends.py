"""Tests for Windows & Linux platform backends (using mocks for registry/filesystem writes)."""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from aurora_eves.platform import create_platform_backend
from aurora_eves.platform.linux_common import (
    detect_linux_session,
    get_linux_autostart_enabled,
    is_linux_on_battery,
    set_linux_autostart_enabled,
)
from aurora_eves.platform.linux_wayland import LinuxWaylandBackend
from aurora_eves.platform.linux_x11 import LinuxX11Backend


def test_linux_session_detection_variants() -> None:
    s_hypr = detect_linux_session({"XDG_SESSION_TYPE": "wayland", "HYPRLAND_INSTANCE_SIGNATURE": "abc"})
    assert s_hypr.display_server == "wayland" and s_hypr.compositor == "hyprland"

    s_sway = detect_linux_session({"WAYLAND_DISPLAY": "wayland-1", "SWAYSOCK": "/run/user/1000/sway.sock"})
    assert s_sway.display_server == "wayland" and s_sway.compositor == "sway"

    s_kde = detect_linux_session({"XDG_SESSION_TYPE": "wayland", "XDG_CURRENT_DESKTOP": "KDE"})
    assert s_kde.display_server == "wayland" and s_kde.compositor == "kde"

    s_gnome = detect_linux_session({"XDG_SESSION_TYPE": "wayland", "XDG_CURRENT_DESKTOP": "GNOME"})
    assert s_gnome.display_server == "wayland" and s_gnome.compositor == "gnome"

    s_x11 = detect_linux_session({"XDG_SESSION_TYPE": "x11", "DISPLAY": ":0"})
    assert s_x11.display_server == "x11" and s_x11.compositor == "x11"


def test_linux_autostart_and_battery_with_tmp_paths(tmp_path: Path) -> None:
    cfg_home = tmp_path / "xdg_config"
    assert get_linux_autostart_enabled(cfg_home) is False
    assert set_linux_autostart_enabled(True, ["-m", "aurora_eves", "--tray"], config_home=cfg_home) is True
    assert get_linux_autostart_enabled(cfg_home) is True
    desktop_text = (cfg_home / "autostart" / "aurora-eves.desktop").read_text(encoding="utf-8")
    assert "Name=AuroraEves" in desktop_text
    assert "--tray" in desktop_text

    assert set_linux_autostart_enabled(False, config_home=cfg_home) is True
    assert get_linux_autostart_enabled(cfg_home) is False

    # Simulated sysfs power_supply
    psu = tmp_path / "power_supply"
    bat = psu / "BAT0"
    bat.mkdir(parents=True)
    (bat / "type").write_text("Battery\n", encoding="utf-8")
    (bat / "status").write_text("Discharging\n", encoding="utf-8")
    assert is_linux_on_battery(psu) is True

    ac = psu / "AC"
    ac.mkdir(parents=True)
    (ac / "type").write_text("Mains\n", encoding="utf-8")
    (ac / "online").write_text("1\n", encoding="utf-8")
    assert is_linux_on_battery(psu) is False


def test_linux_backends_safe_without_x11_or_wayland() -> None:
    gnome_wl = LinuxWaylandBackend(detect_linux_session({"XDG_SESSION_TYPE": "wayland", "XDG_CURRENT_DESKTOP": "GNOME"}))
    res = gnome_wl.attach_wallpaper(1234, (0, 0, 1920, 1080), (0, 0, 1920, 1080))
    assert res.ok is False
    assert "GNOME Wayland" in res.message

    x11 = LinuxX11Backend()
    assert isinstance(x11.backend_summary(), str)


@pytest.mark.skipif(sys.platform != "win32", reason="Windows-only Win32 backend tests")
def test_windows_backend_queries_and_mocked_layouts(monkeypatch: pytest.MonkeyPatch) -> None:
    backend = create_platform_backend()
    backend.init_process_dpi()
    monitors = backend.list_monitors()
    assert len(monitors) >= 1
    assert any(m.primary for m in monitors)
    assert all(m.width > 0 and m.height > 0 for m in monitors)
    assert isinstance(backend.is_on_battery(), bool)

    # Test mocked startup registry without touching real HKCU Run key
    fake_reg: dict[str, str] = {}

    class _FakeKey:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    import winreg

    monkeypatch.setattr(winreg, "OpenKey", lambda *_a, **_kw: _FakeKey())
    monkeypatch.setattr(winreg, "CreateKeyEx", lambda *_a, **_kw: _FakeKey())
    monkeypatch.setattr(winreg, "QueryValueEx", lambda _k, name: (fake_reg[name], winreg.REG_SZ) if name in fake_reg else (_ for _ in ()).throw(FileNotFoundError()))
    monkeypatch.setattr(winreg, "SetValueEx", lambda _k, name, _r, _t, val: fake_reg.__setitem__(name, val))
    monkeypatch.setattr(winreg, "DeleteValue", lambda _k, name: fake_reg.pop(name, None))

    assert backend.get_startup_enabled() is False
    assert backend.set_startup_enabled(True) is True
    assert backend.get_startup_enabled() is True
    assert backend.set_startup_enabled(False) is True
    assert backend.get_startup_enabled() is False

    # Verify Win11 24H2+ raised Progman detection branch
    monkeypatch.setattr(backend, "_spawn_workerw", lambda _p: None)
    monkeypatch.setattr(backend._u32, "FindWindowW", lambda cls, _t: 0x1000 if cls == "Progman" else 0)

    def _fake_find_ex(parent, after, cls, _t):
        pval = getattr(parent, "value", parent)
        if pval == 0x1000:
            if cls == "SHELLDLL_DefView":
                return 0x2000
            if cls == "WorkerW":
                return 0x3000
        return 0

    monkeypatch.setattr(backend._u32, "FindWindowExW", _fake_find_ex)
    parent, insert_after, layout = backend._find_wallpaper_host()
    assert parent == 0x1000
    assert insert_after == 0x2000
    assert layout == "win11_progman_raised"

    # Verify attach_wallpaper applies WS_EX_LAYERED + SetLayeredWindowAttributes on Win11 24H2/25H2
    from aurora_eves.platform.windows import GWL_EXSTYLE, LWA_ALPHA, WS_EX_LAYERED

    recorded_ex: list[int] = []
    layered_calls: list[tuple[int, int, int]] = []
    monkeypatch.setattr(backend, "_get_long", lambda _h, _i: 0)
    monkeypatch.setattr(backend, "_set_long", lambda _h, idx, val: recorded_ex.append(val) if idx == GWL_EXSTYLE else None)
    monkeypatch.setattr(backend._u32, "SetParent", lambda _h, _p: 0x1000)
    monkeypatch.setattr(backend._u32, "GetWindowRect", lambda _h, _r: False)
    monkeypatch.setattr(backend._u32, "SetWindowPos", lambda *_a: True)
    monkeypatch.setattr(
        backend._u32,
        "SetLayeredWindowAttributes",
        lambda _h, key, alpha, flags: layered_calls.append((key, alpha, flags)) or True,
    )
    res = backend.attach_wallpaper(0x4000, (0, 0, 1920, 1080), (0, 0, 1920, 1080))
    assert res.ok is True
    assert res.mode_used == "win11_progman_raised"
    assert any(ex & WS_EX_LAYERED for ex in recorded_ex)
    assert any(alpha == 255 and flags == LWA_ALPHA for _k, alpha, flags in layered_calls)
