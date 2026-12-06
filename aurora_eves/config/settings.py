"""Configuration schema, validation, and atomic JSON persistence."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from typing import Any

_HEX_COLOR_RE = re.compile(r"^#?([0-9a-fA-F]{6}|[0-9a-fA-F]{3})$")

RETRO_STYLES = ("pixel", "ascii_stipple", "crt_soft", "smooth")
APP_MODES = ("wallpaper", "fullscreen", "windowed")
MONITOR_MODES = ("all", "primary", "span", "selected")


def get_config_dir() -> Path:
    """Return the cross-platform configuration directory for AuroraEves."""
    if sys.platform == "win32":
        appdata = os.environ.get("APPDATA")
        base = Path(appdata) if appdata else Path.home() / "AppData" / "Roaming"
        return base / "AuroraEves"
    xdg_config = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg_config) if xdg_config else Path.home() / ".config"
    return base / "aurora-eves"


def get_settings_path() -> Path:
    """Return the default settings JSON file path."""
    return get_config_dir() / "settings.json"


def get_themes_dir() -> Path:
    """Return the custom themes directory path."""
    return get_config_dir() / "themes"


def normalize_hex_color(value: Any, fallback: str) -> str:
    """Validate and normalize a hex color string to '#rrggbb', returning fallback if invalid."""
    if not isinstance(value, str):
        return fallback
    match = _HEX_COLOR_RE.match(value.strip())
    if not match:
        return fallback
    digits = match.group(1)
    if len(digits) == 3:
        digits = "".join(ch * 2 for ch in digits)
    return f"#{digits.lower()}"


def hex_to_rgb_float(hex_str: str, fallback: str = "#ffffff") -> tuple[float, float, float]:
    """Convert a '#rrggbb' hex string into normalized (r, g, b) floats in [0.0, 1.0]."""
    norm = normalize_hex_color(hex_str, fallback)
    r = int(norm[1:3], 16) / 255.0
    g = int(norm[3:5], 16) / 255.0
    b = int(norm[5:7], 16) / 255.0
    return (r, g, b)


def _clamp_float(value: Any, lo: float, hi: float, default: float) -> float:
    try:
        num = float(value)
    except (TypeError, ValueError):
        return default
    if num != num:  # NaN check
        return default
    return max(lo, min(hi, num))


def _clamp_int(value: Any, lo: int, hi: int, default: int) -> int:
    try:
        num = int(round(float(value)))
    except (TypeError, ValueError):
        return default
    return max(lo, min(hi, num))


def _as_bool(value: Any, default: bool) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        low = value.strip().lower()
        if low in ("true", "1", "yes", "on"):
            return True
        if low in ("false", "0", "no", "off"):
            return False
    return default


@dataclass
class ThemeColors:
    """Palette colors calibrated to the Arctic northern lights reference video."""

    aurora_hem: str = "#1ef2cf"
    aurora_hem_alt: str = "#24e8ff"
    aurora_body: str = "#18d8a8"
    aurora_violet: str = "#a976f5"
    aurora_crimson: str = "#d64286"
    aurora_surge_white: str = "#e8ffff"
    aurora_surge_pink: str = "#ff88d1"
    aurora_surge_blue: str = "#4da6ff"
    sky_zenith: str = "#04123a"
    sky_horizon: str = "#0e2d52"
    sky_mist: str = "#173e62"
    star_primary: str = "#dceaff"
    star_secondary: str = "#9cc6ff"
    shooting_star: str = "#f2ffff"
    landscape_near: str = "#050c1a"
    landscape_far: str = "#0d2036"
    shoreline: str = "#152d44"
    water_deep: str = "#041126"
    water_shallow: str = "#0e3452"
    water_highlight: str = "#8ae8f2"

    def validate(self) -> None:
        defaults = ThemeColors()
        for field_name in self.__dataclass_fields__:
            default_val = getattr(defaults, field_name)
            setattr(self, field_name, normalize_hex_color(getattr(self, field_name), default_val))


@dataclass
class AnimationSettings:
    """Aurora motion, glow, curtain geometry, and brightness controls."""

    speed: float = 1.0
    brightness: float = 1.05
    glow: float = 1.0
    aurora_intensity: float = 1.05
    curtain_height: float = 1.0
    curtain_folds: float = 1.0
    ray_sharpness: float = 1.0
    ambient_surge_rate: float = 1.0
    color_shift: float = 0.0

    def validate(self) -> None:
        self.speed = _clamp_float(self.speed, 0.1, 3.0, 1.0)
        self.brightness = _clamp_float(self.brightness, 0.3, 2.0, 1.05)
        self.glow = _clamp_float(self.glow, 0.0, 2.5, 1.0)
        self.aurora_intensity = _clamp_float(self.aurora_intensity, 0.2, 2.5, 1.05)
        self.curtain_height = _clamp_float(self.curtain_height, 0.4, 2.0, 1.0)
        self.curtain_folds = _clamp_float(self.curtain_folds, 0.4, 2.0, 1.0)
        self.ray_sharpness = _clamp_float(self.ray_sharpness, 0.2, 2.2, 1.0)
        self.ambient_surge_rate = _clamp_float(self.ambient_surge_rate, 0.0, 2.5, 1.0)
        self.color_shift = _clamp_float(self.color_shift, -1.0, 1.0, 0.0)


@dataclass
class VisualSettings:
    """Environment, sky, stars, water, landscape, and retro display controls."""

    horizon_ratio: float = 0.42
    star_density: float = 1.0
    star_twinkle: float = 1.0
    shooting_star_frequency: float = 1.0
    snowfall: float = 0.0
    water_reflection: float = 1.0
    water_ripple_intensity: float = 1.0
    water_ripple_speed: float = 1.0
    water_glints: float = 1.0
    water_striation: float = 0.75
    village_enabled: bool = True
    village_density: float = 1.0
    village_window_lights: float = 0.0
    retro_style: str = "pixel"
    pixel_size: float = 2.5
    dither_strength: float = 0.45
    vignette: float = 0.22

    def validate(self) -> None:
        self.horizon_ratio = _clamp_float(self.horizon_ratio, 0.25, 0.58, 0.42)
        self.star_density = _clamp_float(self.star_density, 0.0, 2.5, 1.0)
        self.star_twinkle = _clamp_float(self.star_twinkle, 0.0, 2.5, 1.0)
        self.shooting_star_frequency = _clamp_float(self.shooting_star_frequency, 0.0, 3.0, 1.0)
        self.snowfall = _clamp_float(self.snowfall, 0.0, 2.0, 0.0)
        self.water_reflection = _clamp_float(self.water_reflection, 0.0, 1.6, 1.0)
        self.water_ripple_intensity = _clamp_float(self.water_ripple_intensity, 0.0, 2.5, 1.0)
        self.water_ripple_speed = _clamp_float(self.water_ripple_speed, 0.1, 3.0, 1.0)
        self.water_glints = _clamp_float(self.water_glints, 0.0, 2.5, 1.0)
        self.water_striation = _clamp_float(self.water_striation, 0.0, 1.5, 0.75)
        self.village_enabled = _as_bool(self.village_enabled, True)
        self.village_density = _clamp_float(self.village_density, 0.0, 2.0, 1.0)
        self.village_window_lights = _clamp_float(self.village_window_lights, 0.0, 1.0, 0.0)
        if self.retro_style not in RETRO_STYLES:
            self.retro_style = "pixel"
        self.pixel_size = _clamp_float(self.pixel_size, 1.0, 8.0, 2.5)
        self.dither_strength = _clamp_float(self.dither_strength, 0.0, 1.0, 0.45)
        self.vignette = _clamp_float(self.vignette, 0.0, 1.0, 0.22)


@dataclass
class AudioSettings:
    """System audio loopback capture and frequency reactivity controls."""

    enabled: bool = True
    device: str = "default"
    sensitivity: float = 1.0
    bass_gain: float = 1.0
    mid_gain: float = 1.0
    treble_gain: float = 1.0
    beat_gain: float = 1.0
    smoothing: float = 0.55
    agc_enabled: bool = True
    noise_gate_db: float = -62.0

    def validate(self) -> None:
        self.enabled = _as_bool(self.enabled, True)
        if not isinstance(self.device, str) or not self.device.strip():
            self.device = "default"
        self.sensitivity = _clamp_float(self.sensitivity, 0.1, 3.0, 1.0)
        self.bass_gain = _clamp_float(self.bass_gain, 0.0, 2.5, 1.0)
        self.mid_gain = _clamp_float(self.mid_gain, 0.0, 2.5, 1.0)
        self.treble_gain = _clamp_float(self.treble_gain, 0.0, 2.5, 1.0)
        self.beat_gain = _clamp_float(self.beat_gain, 0.0, 2.5, 1.0)
        self.smoothing = _clamp_float(self.smoothing, 0.05, 0.95, 0.55)
        self.agc_enabled = _as_bool(self.agc_enabled, True)
        self.noise_gate_db = _clamp_float(self.noise_gate_db, -90.0, -25.0, -62.0)


@dataclass
class MouseSettings:
    """Interactive mouse disturbance and water ripple controls."""

    enabled: bool = True
    water_ripples: bool = True
    water_ripple_strength: float = 1.0
    aurora_disturbance: bool = True
    aurora_disturbance_strength: float = 0.8
    desktop_tracking: bool = True

    def validate(self) -> None:
        self.enabled = _as_bool(self.enabled, True)
        self.water_ripples = _as_bool(self.water_ripples, True)
        self.water_ripple_strength = _clamp_float(self.water_ripple_strength, 0.0, 2.5, 1.0)
        self.aurora_disturbance = _as_bool(self.aurora_disturbance, True)
        self.aurora_disturbance_strength = _clamp_float(
            self.aurora_disturbance_strength, 0.0, 2.5, 0.8
        )
        self.desktop_tracking = _as_bool(self.desktop_tracking, True)


@dataclass
class DisplaySettings:
    """Wallpaper, monitor layout, performance, and OS integration controls."""

    mode: str = "wallpaper"
    monitor_mode: str = "all"
    selected_monitors: list[str] = field(default_factory=list)
    fps_limit: int = 60
    pause_on_fullscreen: bool = True
    pause_on_battery: bool = False
    launch_at_startup: bool = False
    start_minimized_to_tray: bool = True
    active_theme: str = "arctic_reference"

    def validate(self) -> None:
        if self.mode not in APP_MODES:
            self.mode = "wallpaper"
        if self.monitor_mode not in MONITOR_MODES:
            self.monitor_mode = "all"
        if not isinstance(self.selected_monitors, list):
            self.selected_monitors = []
        else:
            self.selected_monitors = [str(item) for item in self.selected_monitors if item]
        self.fps_limit = _clamp_int(self.fps_limit, 15, 240, 60)
        self.pause_on_fullscreen = _as_bool(self.pause_on_fullscreen, True)
        self.pause_on_battery = _as_bool(self.pause_on_battery, False)
        self.launch_at_startup = _as_bool(self.launch_at_startup, False)
        self.start_minimized_to_tray = _as_bool(self.start_minimized_to_tray, True)
        if not isinstance(self.active_theme, str) or not self.active_theme.strip():
            self.active_theme = "arctic_reference"


@dataclass
class AppSettings:
    """Root settings structure persisted as JSON."""

    colors: ThemeColors = field(default_factory=ThemeColors)
    animation: AnimationSettings = field(default_factory=AnimationSettings)
    visual: VisualSettings = field(default_factory=VisualSettings)
    audio: AudioSettings = field(default_factory=AudioSettings)
    mouse: MouseSettings = field(default_factory=MouseSettings)
    display: DisplaySettings = field(default_factory=DisplaySettings)

    def validate(self) -> "AppSettings":
        self.colors.validate()
        self.animation.validate()
        self.visual.validate()
        self.audio.validate()
        self.mouse.validate()
        self.display.validate()
        return self

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> "AppSettings":
        if not isinstance(data, dict):
            return cls().validate()

        def _build(dc_cls, section_data):
            if not isinstance(section_data, dict):
                return dc_cls()
            valid_keys = dc_cls.__dataclass_fields__.keys()
            filtered = {k: v for k, v in section_data.items() if k in valid_keys}
            return dc_cls(**filtered)

        instance = cls(
            colors=_build(ThemeColors, data.get("colors")),
            animation=_build(AnimationSettings, data.get("animation")),
            visual=_build(VisualSettings, data.get("visual")),
            audio=_build(AudioSettings, data.get("audio")),
            mouse=_build(MouseSettings, data.get("mouse")),
            display=_build(DisplaySettings, data.get("display")),
        )
        return instance.validate()


def atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    """Atomically write JSON data to disk using a temporary file and os.replace."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.stem}_", suffix=".tmp", dir=str(path.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=2, ensure_ascii=False)
            fh.write("\n")
        os.replace(tmp_path, path)
    except Exception:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def load_settings(path: Path | None = None) -> AppSettings:
    """Load settings from JSON, falling back cleanly to defaults if missing or corrupt."""
    target = path or get_settings_path()
    if not target.exists():
        return AppSettings().validate()
    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, ValueError):
        return AppSettings().validate()
    return AppSettings.from_dict(raw)


def save_settings(settings: AppSettings, path: Path | None = None) -> Path:
    """Validate and atomically persist settings to JSON."""
    settings.validate()
    target = path or get_settings_path()
    atomic_write_json(target, settings.to_dict())
    return target
