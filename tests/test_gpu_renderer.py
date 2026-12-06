"""Headless OpenGL 3.3 Core shader & multi-pass renderer verification tests."""

from __future__ import annotations

import numpy as np
import pytest

from aurora_eves.config.settings import AppSettings
from aurora_eves.config.themes import ThemeManager
from aurora_eves.render.headless import render_frame_array


def test_renderer_resolutions_and_retro_styles() -> None:
    for w, h in ((640, 360), (720, 864), (1920, 1080), (2560, 1080)):
        arr = render_frame_array(width=w, height=h, time_sec=4.0, audio_preset="silent")
        assert arr.shape == (h, w, 4)
        assert arr.dtype == np.uint8
        assert arr[:, :, :3].max() > 80  # Visible bright aurora/stars
        assert arr[:, :, :3].mean() > 5.0

    for style in ("pixel", "ascii_stipple", "crt_soft", "smooth"):
        cfg = AppSettings()
        cfg.visual.retro_style = style
        arr = render_frame_array(width=640, height=360, time_sec=4.0, settings=cfg)
        assert arr.shape == (360, 640, 4)
        assert arr[:, :, :3].max() > 60


def test_all_builtin_themes_render_cleanly() -> None:
    tm = ThemeManager()
    for theme in tm.list_themes():
        cfg = tm.apply_theme(theme, AppSettings())
        arr = render_frame_array(width=480, height=270, time_sec=8.0, settings=cfg, audio_preset="calm")
        assert arr.shape == (270, 480, 4)
        assert float(arr[:, :, :3].mean()) > 4.0


def test_horizon_silhouette_and_water_audio_reactivity() -> None:
    cfg = AppSettings()
    arr_silent = render_frame_array(width=640, height=360, time_sec=13.0, settings=cfg, audio_preset="silent")
    arr_peak = render_frame_array(width=640, height=360, time_sec=13.0, settings=cfg, audio_preset="peak")

    # Top-down image row for horizon (horizon_ratio=0.42 bottom-up -> row ~0.58 * 360 = 208)
    # Near landscape silhouette band sits just above horizon: rows ~196..206
    sil_band = arr_silent[198:207, :, :3].astype(np.float32)
    sky_band = arr_silent[40:150, :, :3].astype(np.float32)
    water_silent = arr_silent[220:350, :, :3].astype(np.float32)
    water_peak = arr_peak[220:350, :, :3].astype(np.float32)

    assert sil_band.mean() < sky_band.mean()
    # Peak audio brightens aurora & reflects noticeably in the water
    assert water_peak.mean() > water_silent.mean() * 1.05


def test_temporal_animation_and_mouse_water_ripple() -> None:
    cfg = AppSettings()
    f1 = render_frame_array(width=640, height=360, time_sec=1.0, settings=cfg)
    f4 = render_frame_array(width=640, height=360, time_sec=4.0, settings=cfg)
    diff_time = np.abs(f1[:, :, :3].astype(np.int16) - f4[:, :, :3].astype(np.int16)).mean()
    assert diff_time > 3.0

    # Mouse water ripple at (0.5, 0.20) modifies water pixels
    base = render_frame_array(width=640, height=360, time_sec=4.0, settings=cfg)
    rippled = render_frame_array(
        width=640, height=360, time_sec=4.0, settings=cfg, ripple_point=(0.5, 0.20)
    )
    water_diff = np.abs(base[220:, :, :3].astype(np.int16) - rippled[220:, :, :3].astype(np.int16)).max()
    assert water_diff > 5
