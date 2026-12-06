"""Unit tests for AppSettings validation, atomic persistence, and ThemeManager."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from aurora_eves.config.settings import (
    AppSettings,
    hex_to_rgb_float,
    load_settings,
    normalize_hex_color,
    save_settings,
)
from aurora_eves.config.themes import BUILTIN_THEMES, ThemeManager


def test_hex_color_normalization_and_rgb() -> None:
    assert normalize_hex_color("1EF2CF", "#000000") == "#1ef2cf"
    assert normalize_hex_color("#abc", "#000000") == "#aabbcc"
    assert normalize_hex_color("not-a-color", "#123456") == "#123456"
    r, g, b = hex_to_rgb_float("#ff8000")
    assert r == pytest.approx(1.0)
    assert g == pytest.approx(128.0 / 255.0)
    assert b == pytest.approx(0.0)


def test_settings_clamping_and_malformed_recovery(tmp_path: Path) -> None:
    bad_payload = {
        "colors": {"aurora_hem": "invalid_hex", "sky_zenith": "#04123a"},
        "animation": {"speed": 999.0, "brightness": -5.0, "unknown_key": 123},
        "visual": {"retro_style": "hologram", "horizon_ratio": 0.99, "pixel_size": 0.1},
        "audio": {"smoothing": 9.0, "noise_gate_db": 10.0},
        "display": {"mode": "invalid_mode", "fps_limit": 5000},
    }
    cfg = AppSettings.from_dict(bad_payload)
    assert cfg.colors.aurora_hem == "#1ef2cf"
    assert cfg.colors.sky_zenith == "#04123a"
    assert cfg.animation.speed == 3.0
    assert cfg.animation.brightness == 0.3
    assert cfg.visual.retro_style == "pixel"
    assert cfg.visual.horizon_ratio == 0.58
    assert cfg.visual.pixel_size == 1.0
    assert cfg.audio.smoothing == 0.95
    assert cfg.audio.noise_gate_db == -25.0
    assert cfg.display.mode == "wallpaper"
    assert cfg.display.fps_limit == 240

    # Round-trip save & load
    settings_path = tmp_path / "settings.json"
    cfg.animation.glow = 1.75
    cfg.visual.village_window_lights = 0.4
    save_settings(cfg, settings_path)
    loaded = load_settings(settings_path)
    assert loaded.animation.glow == pytest.approx(1.75)
    assert loaded.visual.village_window_lights == pytest.approx(0.4)

    # Corrupt file falls back cleanly to defaults
    settings_path.write_text("{corrupt json", encoding="utf-8")
    fallback = load_settings(settings_path)
    assert fallback.display.active_theme == "arctic_reference"


def test_builtin_themes_and_custom_theme_crud(tmp_path: Path) -> None:
    themes_dir = tmp_path / "themes"
    mgr = ThemeManager(themes_dir=themes_dir)
    all_themes = mgr.list_themes()
    assert len(all_themes) == len(BUILTIN_THEMES) == 8
    assert {t.id for t in all_themes} >= {"arctic_reference", "tromso_classic", "solar_substorm", "christmas_eve"}

    # Built-in themes cannot be deleted
    with pytest.raises(ValueError):
        mgr.delete_custom_theme("arctic_reference")

    # Create custom theme from tweaked settings
    cfg = AppSettings()
    cfg.colors.aurora_hem = "#55ffaa"
    cfg.animation.glow = 1.6
    custom = mgr.create_from_settings("Nordic Emerald!", cfg, "Custom test theme")
    assert not custom.builtin
    assert custom.id == "nordic_emerald"
    assert any(t.id == "nordic_emerald" for t in mgr.list_themes())

    # Export and re-import
    export_file = tmp_path / "exported.json"
    mgr.export_theme(custom, export_file)
    exported_data = json.loads(export_file.read_text(encoding="utf-8"))
    assert exported_data["colors"]["aurora_hem"] == "#55ffaa"

    imported = mgr.import_theme(export_file)
    assert imported.id.startswith("nordic_emerald")
    assert imported.colors.aurora_hem == "#55ffaa"

    assert mgr.delete_custom_theme(custom.id) is True
    assert mgr.delete_custom_theme(imported.id) is True
