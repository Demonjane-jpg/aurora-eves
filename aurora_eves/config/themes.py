"""Built-in presets and custom theme management (create, save, import, export)."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import json
from pathlib import Path
import re
from typing import Any

from aurora_eves.config.settings import (
    AnimationSettings,
    AppSettings,
    ThemeColors,
    VisualSettings,
    atomic_write_json,
    get_themes_dir,
)

_SLUG_RE = re.compile(r"[^a-z0-9_-]+")


def slugify_theme_id(name: str) -> str:
    """Convert an arbitrary theme name into a safe lowercase filename/id slug."""
    slug = _SLUG_RE.sub("_", name.strip().lower()).strip("_-")
    return slug or "custom_theme"


@dataclass
class Theme:
    """Named visual theme bundling palette colors and optional animation/visual overrides."""

    id: str
    name: str
    description: str = ""
    builtin: bool = False
    colors: ThemeColors = field(default_factory=ThemeColors)
    animation_overrides: dict[str, Any] = field(default_factory=dict)
    visual_overrides: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "builtin": self.builtin,
            "colors": asdict(self.colors),
            "animation_overrides": dict(self.animation_overrides),
            "visual_overrides": dict(self.visual_overrides),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any], builtin: bool = False) -> "Theme":
        if not isinstance(data, dict):
            raise ValueError("Theme JSON must be an object.")
        name = str(data.get("name") or "").strip()
        if not name:
            raise ValueError("Theme JSON must include a non-empty 'name'.")
        raw_id = str(data.get("id") or slugify_theme_id(name)).strip()
        theme_id = slugify_theme_id(raw_id)

        raw_colors = data.get("colors")
        if not isinstance(raw_colors, dict):
            raise ValueError("Theme JSON must include a 'colors' object.")
        valid_color_keys = ThemeColors.__dataclass_fields__.keys()
        colors = ThemeColors(**{k: v for k, v in raw_colors.items() if k in valid_color_keys})
        colors.validate()

        raw_anim = data.get("animation_overrides") or {}
        if not isinstance(raw_anim, dict):
            raw_anim = {}
        valid_anim_keys = AnimationSettings.__dataclass_fields__.keys()
        anim_overrides = {k: v for k, v in raw_anim.items() if k in valid_anim_keys}

        raw_vis = data.get("visual_overrides") or {}
        if not isinstance(raw_vis, dict):
            raw_vis = {}
        valid_vis_keys = VisualSettings.__dataclass_fields__.keys()
        vis_overrides = {k: v for k, v in raw_vis.items() if k in valid_vis_keys}

        return cls(
            id=theme_id,
            name=name,
            description=str(data.get("description") or ""),
            builtin=builtin,
            colors=colors,
            animation_overrides=anim_overrides,
            visual_overrides=vis_overrides,
        )


def _build_builtin_themes() -> list[Theme]:
    return [
        Theme(
            id="arctic_reference",
            name="Arctic Reference",
            description="Faithful deep-blue night sky, luminous cyan-emerald curtains, violet-crimson crowns, and retro pixel shimmer.",
            builtin=True,
            colors=ThemeColors(),
            visual_overrides={"retro_style": "pixel", "village_window_lights": 0.0},
        ),
        Theme(
            id="tromso_classic",
            name="Tromsø Classic",
            description="Vivid polar emerald curtains over crisp midnight fjord water.",
            builtin=True,
            colors=ThemeColors(
                aurora_hem="#20ff9c",
                aurora_hem_alt="#3cffd2",
                aurora_body="#15d67f",
                aurora_violet="#8f6cf7",
                aurora_crimson="#cf438a",
                aurora_surge_white="#ebfff7",
                aurora_surge_pink="#ff7bc8",
                aurora_surge_blue="#46b6ff",
                sky_zenith="#03102e",
                sky_horizon="#0b2848",
                sky_mist="#123a5a",
                water_deep="#030f22",
                water_shallow="#0c324a",
                water_highlight="#7cf4ca",
            ),
        ),
        Theme(
            id="solar_substorm",
            name="Solar Substorm",
            description="High-energy geomagnetic storm with prominent crimson, magenta, and violet upper rays.",
            builtin=True,
            colors=ThemeColors(
                aurora_hem="#25f2d8",
                aurora_hem_alt="#53d6ff",
                aurora_body="#23caa8",
                aurora_violet="#b86bff",
                aurora_crimson="#f03d8e",
                aurora_surge_white="#fff3ff",
                aurora_surge_pink="#ff66c4",
                aurora_surge_blue="#5c9eff",
                sky_zenith="#070d2e",
                sky_horizon="#15244c",
                sky_mist="#22315c",
                water_deep="#050b20",
                water_shallow="#152b4f",
                water_highlight="#c594ff",
            ),
            animation_overrides={"ambient_surge_rate": 1.45, "aurora_intensity": 1.2},
        ),
        Theme(
            id="glacier_cyan",
            name="Glacier Cyan",
            description="Icy turquoise and sapphire curtains over crystalline Arctic ice.",
            builtin=True,
            colors=ThemeColors(
                aurora_hem="#3cf5ff",
                aurora_hem_alt="#76ecff",
                aurora_body="#20b8e8",
                aurora_violet="#6688ff",
                aurora_crimson="#8a6eff",
                aurora_surge_white="#f2ffff",
                aurora_surge_pink="#8be3ff",
                aurora_surge_blue="#3b82ff",
                sky_zenith="#021132",
                sky_horizon="#0b2d56",
                sky_mist="#16446e",
                water_deep="#031129",
                water_shallow="#0d395e",
                water_highlight="#9ef4ff",
            ),
        ),
        Theme(
            id="synthwave_fjord",
            name="Synthwave Fjord",
            description="Electric neon cyan, ultraviolet, and hot magenta curtains with soft CRT glow.",
            builtin=True,
            colors=ThemeColors(
                aurora_hem="#1cf7e5",
                aurora_hem_alt="#4de8ff",
                aurora_body="#5698ff",
                aurora_violet="#bd5bff",
                aurora_crimson="#ff47a3",
                aurora_surge_white="#fff6ff",
                aurora_surge_pink="#ff6fd8",
                aurora_surge_blue="#489dff",
                sky_zenith="#0a0a2e",
                sky_horizon="#1a1c4e",
                sky_mist="#272963",
                water_deep="#080922",
                water_shallow="#1a2152",
                water_highlight="#82e6ff",
            ),
            visual_overrides={"retro_style": "crt_soft"},
        ),
        Theme(
            id="midnight_amber",
            name="Midnight Amber",
            description="Teal-gold northern lights over a quiet village with warm cottage windows.",
            builtin=True,
            colors=ThemeColors(
                aurora_hem="#2ee8b5",
                aurora_hem_alt="#8ef59d",
                aurora_body="#38d49c",
                aurora_violet="#e8a75d",
                aurora_crimson="#e06562",
                aurora_surge_white="#fffbe6",
                aurora_surge_pink="#ffb974",
                aurora_surge_blue="#5ec2ff",
                sky_zenith="#051029",
                sky_horizon="#102845",
                sky_mist="#1b3857",
                water_deep="#040e20",
                water_shallow="#102f49",
                water_highlight="#9ae8d2",
            ),
            visual_overrides={"village_window_lights": 0.35},
        ),
        Theme(
            id="ascii_terminal",
            name="ASCII Stipple",
            description="Reference Arctic palette rendered through a crisp monochrome micro-stipple glyph lattice.",
            builtin=True,
            colors=ThemeColors(),
            visual_overrides={"retro_style": "ascii_stipple", "pixel_size": 2.8},
        ),
        Theme(
            id="christmas_eve",
            name="Christmas Eve",
            description="Festive evergreen, crimson, and warm-gold northern lights with gentle snowfall and cozy glowing village windows.",
            builtin=True,
            colors=ThemeColors(
                aurora_hem="#20f078",
                aurora_hem_alt="#52ffa0",
                aurora_body="#17c462",
                aurora_violet="#ffd266",
                aurora_crimson="#f52f4c",
                aurora_surge_white="#fffaf0",
                aurora_surge_pink="#ff425e",
                aurora_surge_blue="#ffcb57",
                sky_zenith="#051029",
                sky_horizon="#12274a",
                sky_mist="#21385c",
                star_primary="#fff5e0",
                star_secondary="#cde8ff",
                shooting_star="#fff6d6",
                landscape_near="#06101e",
                landscape_far="#122238",
                shoreline="#6c89a8",
                water_deep="#041024",
                water_shallow="#11314d",
                water_highlight="#ffe4a3",
            ),
            animation_overrides={"ambient_surge_rate": 1.25, "aurora_intensity": 1.12},
            visual_overrides={
                "retro_style": "pixel",
                "village_enabled": True,
                "village_density": 1.25,
                "village_window_lights": 0.78,
                "snowfall": 0.85,
            },
        ),
    ]


BUILTIN_THEMES: tuple[Theme, ...] = tuple(_build_builtin_themes())


class ThemeManager:
    """Loads built-in and user custom themes and supports import/export."""

    def __init__(self, themes_dir: Path | None = None) -> None:
        self.themes_dir = themes_dir or get_themes_dir()
        self._builtin_map: dict[str, Theme] = {t.id: t for t in BUILTIN_THEMES}

    def list_themes(self) -> list[Theme]:
        """Return all built-in themes followed by custom themes sorted by name."""
        themes: list[Theme] = [
            Theme(
                id=t.id,
                name=t.name,
                description=t.description,
                builtin=True,
                colors=ThemeColors(**asdict(t.colors)),
                animation_overrides=dict(t.animation_overrides),
                visual_overrides=dict(t.visual_overrides),
            )
            for t in BUILTIN_THEMES
        ]
        if self.themes_dir.exists():
            custom: list[Theme] = []
            for file_path in sorted(self.themes_dir.glob("*.json")):
                try:
                    raw = json.loads(file_path.read_text(encoding="utf-8"))
                    theme = Theme.from_dict(raw, builtin=False)
                    if theme.id in self._builtin_map:
                        theme.id = f"custom_{theme.id}"
                    custom.append(theme)
                except Exception:
                    continue
            custom.sort(key=lambda t: t.name.lower())
            themes.extend(custom)
        return themes

    def get_theme(self, theme_id: str) -> Theme | None:
        for theme in self.list_themes():
            if theme.id == theme_id:
                return theme
        return None

    def apply_theme(self, theme: Theme, settings: AppSettings) -> AppSettings:
        """Apply theme palette and optional overrides onto an AppSettings instance."""
        settings.colors = ThemeColors(**asdict(theme.colors))
        # Reset theme-specific seasonal/atmospheric accents before applying the target theme overrides
        settings.visual.snowfall = 0.0
        settings.visual.village_window_lights = 0.0
        for k, v in theme.animation_overrides.items():
            if hasattr(settings.animation, k):
                setattr(settings.animation, k, v)
        for k, v in theme.visual_overrides.items():
            if hasattr(settings.visual, k):
                setattr(settings.visual, k, v)
        settings.display.active_theme = theme.id
        settings.validate()
        return settings

    def create_from_settings(
        self, name: str, settings: AppSettings, description: str = ""
    ) -> Theme:
        """Create and save a custom theme capturing the user's current settings."""
        clean_name = name.strip()
        if not clean_name:
            raise ValueError("Theme name cannot be empty.")
        base_id = slugify_theme_id(clean_name)
        theme_id = base_id
        if theme_id in self._builtin_map:
            theme_id = f"custom_{base_id}"

        theme = Theme(
            id=theme_id,
            name=clean_name,
            description=description.strip() or "Custom user theme",
            builtin=False,
            colors=ThemeColors(**asdict(settings.colors)),
            animation_overrides={
                "speed": settings.animation.speed,
                "brightness": settings.animation.brightness,
                "glow": settings.animation.glow,
                "aurora_intensity": settings.animation.aurora_intensity,
                "curtain_height": settings.animation.curtain_height,
                "curtain_folds": settings.animation.curtain_folds,
                "ray_sharpness": settings.animation.ray_sharpness,
                "ambient_surge_rate": settings.animation.ambient_surge_rate,
                "color_shift": settings.animation.color_shift,
            },
            visual_overrides={
                "retro_style": settings.visual.retro_style,
                "pixel_size": settings.visual.pixel_size,
                "dither_strength": settings.visual.dither_strength,
                "village_window_lights": settings.visual.village_window_lights,
                "snowfall": settings.visual.snowfall,
            },
        )
        self.save_custom_theme(theme)
        return theme

    def save_custom_theme(self, theme: Theme) -> Path:
        """Persist a custom theme JSON file to the themes directory."""
        if theme.builtin or theme.id in self._builtin_map:
            raise ValueError("Cannot overwrite a built-in theme.")
        self.themes_dir.mkdir(parents=True, exist_ok=True)
        payload = theme.to_dict()
        payload["builtin"] = False
        target = self.themes_dir / f"{slugify_theme_id(theme.id)}.json"
        atomic_write_json(target, payload)
        return target

    def delete_custom_theme(self, theme_id: str) -> bool:
        """Delete a custom theme. Raises ValueError if attempting to delete a built-in theme."""
        if theme_id in self._builtin_map:
            raise ValueError("Built-in themes cannot be deleted.")
        target = self.themes_dir / f"{slugify_theme_id(theme_id)}.json"
        if target.exists():
            target.unlink()
            return True
        return False

    def export_theme(self, theme: Theme, dest_path: Path) -> Path:
        """Export any theme to an arbitrary JSON file path."""
        payload = theme.to_dict()
        payload["builtin"] = False
        atomic_write_json(dest_path, payload)
        return dest_path

    def import_theme(self, src_path: Path) -> Theme:
        """Validate, import, and save a theme JSON file into the custom themes directory."""
        raw = json.loads(src_path.read_text(encoding="utf-8"))
        theme = Theme.from_dict(raw, builtin=False)
        if theme.id in self._builtin_map:
            theme.id = f"custom_{theme.id}"
        # Avoid overwriting an unrelated existing custom theme silently by preserving unique id
        existing = self.themes_dir / f"{theme.id}.json"
        if existing.exists():
            idx = 2
            while (self.themes_dir / f"{theme.id}_{idx}.json").exists():
                idx += 1
            theme.id = f"{theme.id}_{idx}"
        self.save_custom_theme(theme)
        return theme
