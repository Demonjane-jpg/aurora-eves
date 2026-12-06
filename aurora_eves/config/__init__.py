"""Configuration and theme management exports."""

from aurora_eves.config.settings import (
    AnimationSettings,
    AppSettings,
    AudioSettings,
    DisplaySettings,
    MouseSettings,
    ThemeColors,
    VisualSettings,
    get_config_dir,
    get_settings_path,
    get_themes_dir,
    hex_to_rgb_float,
    load_settings,
    normalize_hex_color,
    save_settings,
)
from aurora_eves.config.themes import BUILTIN_THEMES, Theme, ThemeManager

__all__ = [
    "AnimationSettings",
    "AppSettings",
    "AudioSettings",
    "BUILTIN_THEMES",
    "DisplaySettings",
    "MouseSettings",
    "Theme",
    "ThemeColors",
    "ThemeManager",
    "VisualSettings",
    "get_config_dir",
    "get_settings_path",
    "get_themes_dir",
    "hex_to_rgb_float",
    "load_settings",
    "normalize_hex_color",
    "save_settings",
]
