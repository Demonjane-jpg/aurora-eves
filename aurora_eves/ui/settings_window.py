"""Clean 5-tab customization interface for AuroraEves."""

from __future__ import annotations

from dataclasses import asdict
from pathlib import Path
from typing import Callable

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from aurora_eves.audio.analyzer import AudioMetrics
from aurora_eves.audio.capture import AudioDeviceInfo
from aurora_eves.config.settings import (
    APP_MODES,
    MONITOR_MODES,
    RETRO_STYLES,
    AppSettings,
    ThemeColors,
)
from aurora_eves.config.themes import ThemeManager
from aurora_eves.platform.base import MonitorInfo
from aurora_eves.ui.icons import create_aurora_icon
from aurora_eves.ui.style import ARCTIC_STYLESHEET
from aurora_eves.ui.widgets import (
    AudioMeterWidget,
    AuroraGradientBar,
    ColorSwatchButton,
    IgnoreWheelFilter,
    LabeledSlider,
    NoWheelComboBox,
    ThemeCard,
)

_RETRO_LABELS = [
    ("pixel", "Retro Pixelated (Reference)"),
    ("ascii_stipple", "ASCII Stipple Shimmer"),
    ("crt_soft", "Soft CRT Glow"),
    ("smooth", "Native Smooth"),
]

_MODE_LABELS = [
    ("wallpaper", "Interactive Desktop Wallpaper"),
    ("fullscreen", "Standalone Fullscreen"),
    ("windowed", "Standalone Windowed"),
]

_MONITOR_MODE_LABELS = [
    ("all", "All Monitors (Independent)"),
    ("primary", "Primary Monitor Only"),
    ("span", "Span Across All Monitors"),
    ("selected", "Selected Monitors"),
]


class SettingsWindow(QMainWindow):
    """5-tab live customization window with instant shader preview and debounced auto-save."""

    settingsChanged = Signal(object)       # AppSettings
    displayConfigChanged = Signal(object)  # AppSettings (triggers monitor/mode/fps rebuild)
    startupToggled = Signal(bool)
    reattachRequested = Signal()
    refreshDevicesRequested = Signal()
    resetRequested = Signal()
    quickModeRequested = Signal(str)
    togglePauseRequested = Signal()
    createShortcutRequested = Signal()
    quitRequested = Signal()

    def __init__(
        self,
        settings: AppSettings,
        theme_manager: ThemeManager,
        monitors_provider: Callable[[], list[MonitorInfo]],
        devices_provider: Callable[[], list[AudioDeviceInfo]],
        backend_status_provider: Callable[[], str],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._settings = AppSettings.from_dict(settings.to_dict())
        self._theme_manager = theme_manager
        self._monitors_provider = monitors_provider
        self._devices_provider = devices_provider
        self._backend_status_provider = backend_status_provider
        self._syncing = False

        self.setWindowTitle("AuroraEves — Live Wallpaper Settings")
        self.setWindowIcon(create_aurora_icon())
        self.resize(840, 700)
        self.setMinimumSize(700, 560)
        self.setStyleSheet(ARCTIC_STYLESHEET)

        self._color_swatches: dict[str, ColorSwatchButton] = {}
        self._theme_cards: dict[str, ThemeCard] = {}
        self._monitor_checks: dict[str, QCheckBox] = {}

        root = QWidget()
        root.setObjectName("RootPanel")
        self.setCentralWidget(root)
        main_layout = QVBoxLayout(root)
        main_layout.setContentsMargins(14, 12, 14, 12)
        main_layout.setSpacing(10)

        # Header
        header = QHBoxLayout()
        title_box = QVBoxLayout()
        title_lbl = QLabel("AuroraEves")
        title_lbl.setStyleSheet("font-size: 16pt; font-weight: 700; color: #e8ffff;")
        sub_lbl = QLabel("Audio-reactive Arctic northern lights & reflective water live wallpaper")
        sub_lbl.setObjectName("MutedLabel")
        title_box.addWidget(title_lbl)
        title_box.addWidget(sub_lbl)
        header.addLayout(title_box, stretch=1)

        self._status_badge = QLabel(self._backend_status_provider())
        self._status_badge.setObjectName("StatusBadge")
        header.addWidget(self._status_badge)
        main_layout.addLayout(header)

        # One-click quick control bar (no terminal/PowerShell needed to set or preview wallpaper)
        quick_bar = QHBoxLayout()
        quick_bar.setSpacing(8)
        self._btn_set_wallpaper = QPushButton("Set as Desktop Wallpaper")
        self._btn_set_wallpaper.clicked.connect(lambda: self.quickModeRequested.emit("wallpaper"))
        self._btn_preview_win = QPushButton("Windowed Preview")
        self._btn_preview_win.clicked.connect(lambda: self.quickModeRequested.emit("windowed"))
        self._btn_fullscreen = QPushButton("Fullscreen")
        self._btn_fullscreen.clicked.connect(lambda: self.quickModeRequested.emit("fullscreen"))
        self._btn_pause_quick = QPushButton("Pause")
        self._btn_pause_quick.clicked.connect(self.togglePauseRequested.emit)
        self._btn_shortcut = QPushButton("Add Desktop Shortcut")
        self._btn_shortcut.clicked.connect(self.createShortcutRequested.emit)

        quick_bar.addWidget(self._btn_set_wallpaper)
        quick_bar.addWidget(self._btn_preview_win)
        quick_bar.addWidget(self._btn_fullscreen)
        quick_bar.addStretch(1)
        quick_bar.addWidget(self._btn_pause_quick)
        quick_bar.addWidget(self._btn_shortcut)
        main_layout.addLayout(quick_bar)

        # Tabs
        self._tabs = QTabWidget()
        self._tab_wheel_filter = IgnoreWheelFilter(self._tabs)
        self._tabs.tabBar().installEventFilter(self._tab_wheel_filter)
        self._tabs.addTab(self._build_themes_tab(), "Themes & Colors")
        self._tabs.addTab(self._build_visuals_tab(), "Visuals & Retro")
        self._tabs.addTab(self._build_audio_tab(), "Audio Reactivity")
        self._tabs.addTab(self._build_mouse_tab(), "Mouse Interaction")
        self._tabs.addTab(self._build_display_tab(), "Display & System")
        main_layout.addWidget(self._tabs, stretch=1)

        # Footer
        footer = QHBoxLayout()
        self._btn_reset = QPushButton("Reset to Reference")
        self._btn_reset.clicked.connect(self._on_reset_clicked)
        self._btn_quit = QPushButton("Quit App")
        self._btn_quit.setObjectName("DangerButton")
        self._btn_quit.clicked.connect(self.quitRequested.emit)
        self._btn_hide = QPushButton("Hide to Tray")
        self._btn_hide.setObjectName("AccentButton")
        self._btn_hide.clicked.connect(self.hide)
        footer.addWidget(self._btn_reset)
        footer.addStretch(1)
        footer.addWidget(self._btn_quit)
        footer.addWidget(self._btn_hide)
        main_layout.addLayout(footer)

        # Live UI meter poll timer (only ticks while settings window is visible)
        self._meter_timer = QTimer(self)
        self._meter_timer.setInterval(45)
        self._meter_timer.timeout.connect(self._on_meter_tick)
        self._metrics_getter: Callable[[], tuple[AudioMetrics, str]] | None = None

        self.load_from_settings(self._settings)

    def set_metrics_getter(self, getter: Callable[[], tuple[AudioMetrics, str]]) -> None:
        self._metrics_getter = getter

    def showEvent(self, event) -> None:
        self.refresh_monitors()
        self.refresh_audio_devices()
        self.refresh_status_badge()
        self._meter_timer.start()
        super().showEvent(event)

    def hideEvent(self, event) -> None:
        self._meter_timer.stop()
        super().hideEvent(event)

    def closeEvent(self, event) -> None:
        # Closing the settings window hides to tray cleanly rather than killing the wallpaper
        event.ignore()
        self.hide()

    def _wrap_scroll(self, inner: QWidget) -> QScrollArea:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(inner)
        return scroll

    # ------------------------------------------------------------------ Tab 1: Themes & Colors
    def _build_themes_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setSpacing(10)

        # Theme actions bar
        bar = QHBoxLayout()
        self._btn_new_theme = QPushButton("Save As Custom Theme")
        self._btn_new_theme.setObjectName("AccentButton")
        self._btn_new_theme.clicked.connect(self._on_save_custom_theme)

        self._btn_del_theme = QPushButton("Delete Custom")
        self._btn_del_theme.setObjectName("DangerButton")
        self._btn_del_theme.clicked.connect(self._on_delete_custom_theme)

        self._btn_import_theme = QPushButton("Import JSON...")
        self._btn_import_theme.clicked.connect(self._on_import_theme)

        self._btn_export_theme = QPushButton("Export JSON...")
        self._btn_export_theme.clicked.connect(self._on_export_theme)

        bar.addWidget(self._btn_new_theme)
        bar.addWidget(self._btn_del_theme)
        bar.addStretch(1)
        bar.addWidget(self._btn_import_theme)
        bar.addWidget(self._btn_export_theme)
        layout.addLayout(bar)

        # Preset grid
        presets_box = QGroupBox("Presets & Custom Themes")
        self._themes_grid = QGridLayout(presets_box)
        self._themes_grid.setSpacing(8)
        layout.addWidget(presets_box)
        self._rebuild_theme_cards()

        # Live gradient bar
        grad_box = QGroupBox("Active Palette Gradient")
        grad_l = QVBoxLayout(grad_box)
        self._gradient_bar = AuroraGradientBar(self._settings.colors)
        grad_l.addWidget(self._gradient_bar)
        layout.addWidget(grad_box)

        # Color pickers grouped cleanly
        color_groups = [
            (
                "Aurora Curtains & Surges",
                [
                    ("aurora_hem", "Lower Hem"),
                    ("aurora_hem_alt", "Lower Hem Alt"),
                    ("aurora_body", "Main Body"),
                    ("aurora_violet", "Violet Crown"),
                    ("aurora_crimson", "Crimson Tips"),
                    ("aurora_surge_white", "Surge White"),
                    ("aurora_surge_pink", "Surge Pink"),
                    ("aurora_surge_blue", "Surge Blue"),
                ],
            ),
            (
                "Night Sky & Stars",
                [
                    ("sky_zenith", "Sky Zenith"),
                    ("sky_horizon", "Sky Horizon"),
                    ("sky_mist", "Horizon Mist"),
                    ("star_primary", "Primary Stars"),
                    ("star_secondary", "Secondary Stars"),
                    ("shooting_star", "Shooting Stars"),
                ],
            ),
            (
                "Landscape & Reflective Water",
                [
                    ("landscape_near", "Near Treeline/Village"),
                    ("landscape_far", "Far Ridge"),
                    ("shoreline", "Shoreline Rim"),
                    ("water_deep", "Water Deep"),
                    ("water_shallow", "Water Shallow"),
                    ("water_highlight", "Water Glints"),
                ],
            ),
        ]

        for group_title, fields in color_groups:
            box = QGroupBox(group_title)
            grid = QGridLayout(box)
            grid.setHorizontalSpacing(18)
            grid.setVerticalSpacing(6)
            for idx, (field_name, label) in enumerate(fields):
                swatch = ColorSwatchButton(label, getattr(self._settings.colors, field_name))
                swatch.colorChanged.connect(lambda hex_val, fn=field_name: self._on_color_changed(fn, hex_val))
                self._color_swatches[field_name] = swatch
                grid.addWidget(swatch, idx // 2, idx % 2)
            layout.addWidget(box)

        layout.addStretch(1)
        return self._wrap_scroll(page)

    def _rebuild_theme_cards(self) -> None:
        while self._themes_grid.count():
            item = self._themes_grid.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        self._theme_cards.clear()

        themes = self._theme_manager.list_themes()
        cols = 3
        for idx, theme in enumerate(themes):
            card = ThemeCard(theme, active=(theme.id == self._settings.display.active_theme))
            card.clicked.connect(self._on_theme_selected)
            self._theme_cards[theme.id] = card
            self._themes_grid.addWidget(card, idx // cols, idx % cols)

    # ------------------------------------------------------------------ Tab 2: Visuals & Retro
    def _build_visuals_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setSpacing(10)

        aurora_box = QGroupBox("Aurora Animation & Geometry")
        al = QVBoxLayout(aurora_box)
        self._sl_speed = LabeledSlider("Animation Speed", 0.1, 3.0, 0.05, 1.0, suffix="x")
        self._sl_brightness = LabeledSlider("Overall Brightness", 0.3, 2.0, 0.05, 1.05)
        self._sl_glow = LabeledSlider("Atmospheric Glow", 0.0, 2.5, 0.05, 1.0)
        self._sl_intensity = LabeledSlider("Aurora Intensity", 0.2, 2.5, 0.05, 1.05)
        self._sl_height = LabeledSlider("Curtain Height", 0.4, 2.0, 0.05, 1.0)
        self._sl_folds = LabeledSlider("Curtain Folds", 0.4, 2.0, 0.05, 1.0)
        self._sl_rays = LabeledSlider("Vertical Ray Sharpness", 0.2, 2.2, 0.05, 1.0)
        self._sl_surge_rate = LabeledSlider("Ambient Surge Rate", 0.0, 2.5, 0.05, 1.0)
        self._sl_hue_shift = LabeledSlider("Hue Color Shift", -1.0, 1.0, 0.02, 0.0)
        for s in (
            self._sl_speed,
            self._sl_brightness,
            self._sl_glow,
            self._sl_intensity,
            self._sl_height,
            self._sl_folds,
            self._sl_rays,
            self._sl_surge_rate,
            self._sl_hue_shift,
        ):
            s.valueChanged.connect(self._on_visual_or_anim_changed)
            al.addWidget(s)
        layout.addWidget(aurora_box)

        sky_box = QGroupBox("Stars, Shooting Stars & Horizon")
        sl = QVBoxLayout(sky_box)
        self._sl_horizon = LabeledSlider("Horizon Height", 0.25, 0.58, 0.01, 0.42)
        self._sl_star_density = LabeledSlider("Star Density", 0.0, 2.5, 0.05, 1.0)
        self._sl_star_twinkle = LabeledSlider("Star Twinkle", 0.0, 2.5, 0.05, 1.0)
        self._sl_shooting_freq = LabeledSlider("Shooting Star Frequency", 0.0, 3.0, 0.05, 1.0)
        self._sl_snowfall = LabeledSlider("Gentle Snowfall", 0.0, 2.0, 0.05, 0.0)
        for s in (
            self._sl_horizon,
            self._sl_star_density,
            self._sl_star_twinkle,
            self._sl_shooting_freq,
            self._sl_snowfall,
        ):
            s.valueChanged.connect(self._on_visual_or_anim_changed)
            sl.addWidget(s)
        layout.addWidget(sky_box)

        water_box = QGroupBox("Reflective Water & Ripples")
        wl = QVBoxLayout(water_box)
        self._sl_water_refl = LabeledSlider("Reflection Strength", 0.0, 1.6, 0.05, 1.0)
        self._sl_ripple_int = LabeledSlider("Wave Ripple Intensity", 0.0, 2.5, 0.05, 1.0)
        self._sl_ripple_spd = LabeledSlider("Wave Drift Speed", 0.1, 3.0, 0.05, 1.0)
        self._sl_water_glints = LabeledSlider("Surface Glints", 0.0, 2.5, 0.05, 1.0)
        self._sl_water_striation = LabeledSlider("Wave Band Striation", 0.0, 1.5, 0.05, 0.75)
        for s in (
            self._sl_water_refl,
            self._sl_ripple_int,
            self._sl_ripple_spd,
            self._sl_water_glints,
            self._sl_water_striation,
        ):
            s.valueChanged.connect(self._on_visual_or_anim_changed)
            wl.addWidget(s)
        layout.addWidget(water_box)

        land_box = QGroupBox("Silhouetted Landscape & Retro Aesthetic")
        ll = QVBoxLayout(land_box)
        self._chk_village = QCheckBox("Include Nordic Lakeside Village Silhouettes")
        self._chk_village.stateChanged.connect(self._on_visual_or_anim_changed)
        ll.addWidget(self._chk_village)

        self._sl_village_density = LabeledSlider("Village Density", 0.0, 2.0, 0.05, 1.0)
        self._sl_window_lights = LabeledSlider("Warm Cottage Windows", 0.0, 1.0, 0.05, 0.0)
        self._sl_village_density.valueChanged.connect(self._on_visual_or_anim_changed)
        self._sl_window_lights.valueChanged.connect(self._on_visual_or_anim_changed)
        ll.addWidget(self._sl_village_density)
        ll.addWidget(self._sl_window_lights)

        style_row = QHBoxLayout()
        style_row.addWidget(QLabel("Retro Aesthetic Style"))
        self._cmb_retro = NoWheelComboBox()
        for key, label in _RETRO_LABELS:
            self._cmb_retro.addItem(label, key)
        self._cmb_retro.currentIndexChanged.connect(self._on_visual_or_anim_changed)
        style_row.addWidget(self._cmb_retro, stretch=1)
        ll.addLayout(style_row)

        self._sl_pixel_size = LabeledSlider("Retro Pixel Scale", 1.0, 8.0, 0.1, 2.5, decimals=1, suffix="px")
        self._sl_dither = LabeledSlider("Bayer Dithering", 0.0, 1.0, 0.05, 0.45)
        self._sl_vignette = LabeledSlider("Atmospheric Vignette", 0.0, 1.0, 0.05, 0.22)
        for s in (self._sl_pixel_size, self._sl_dither, self._sl_vignette):
            s.valueChanged.connect(self._on_visual_or_anim_changed)
            ll.addWidget(s)
        layout.addWidget(land_box)

        layout.addStretch(1)
        return self._wrap_scroll(page)

    # ------------------------------------------------------------------ Tab 3: Audio
    def _build_audio_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setSpacing(10)

        cap_box = QGroupBox("System Audio Loopback Capture")
        cl = QVBoxLayout(cap_box)

        self._chk_audio_enabled = QCheckBox("Enable Direct System Audio Reactivity (No Microphone Needed)")
        self._chk_audio_enabled.stateChanged.connect(self._on_audio_changed)
        cl.addWidget(self._chk_audio_enabled)

        dev_row = QHBoxLayout()
        dev_row.addWidget(QLabel("Loopback Device"))
        self._cmb_audio_device = NoWheelComboBox()
        self._cmb_audio_device.currentIndexChanged.connect(self._on_audio_changed)
        self._btn_refresh_audio = QPushButton("Refresh")
        self._btn_refresh_audio.clicked.connect(self._on_refresh_audio_clicked)
        dev_row.addWidget(self._cmb_audio_device, stretch=1)
        dev_row.addWidget(self._btn_refresh_audio)
        cl.addLayout(dev_row)

        self._audio_status_lbl = QLabel("Capture status: Idle")
        self._audio_status_lbl.setObjectName("MutedLabel")
        cl.addWidget(self._audio_status_lbl)

        self._audio_meter = AudioMeterWidget()
        cl.addWidget(self._audio_meter)
        layout.addWidget(cap_box)

        dsp_box = QGroupBox("Frequency Bands & Beat Responsiveness")
        dl = QVBoxLayout(dsp_box)
        self._sl_audio_sens = LabeledSlider("Overall Sensitivity", 0.1, 3.0, 0.05, 1.0)
        self._sl_bass_gain = LabeledSlider("Bass (20–250 Hz)", 0.0, 2.5, 0.05, 1.0)
        self._sl_mid_gain = LabeledSlider("Mids (250–2k Hz)", 0.0, 2.5, 0.05, 1.0)
        self._sl_treble_gain = LabeledSlider("Treble (2k–14k Hz)", 0.0, 2.5, 0.05, 1.0)
        self._sl_beat_gain = LabeledSlider("Beat Surge Impact", 0.0, 2.5, 0.05, 1.0)
        self._sl_smoothing = LabeledSlider("Transition Smoothing", 0.05, 0.95, 0.05, 0.55)
        self._sl_gate_db = LabeledSlider("Silence Noise Gate", -90.0, -25.0, 1.0, -62.0, decimals=0, suffix=" dB")
        self._chk_agc = QCheckBox("Adaptive Auto Gain Control (AGC — smooth across quiet & loud tracks)")
        self._chk_agc.stateChanged.connect(self._on_audio_changed)

        for s in (
            self._sl_audio_sens,
            self._sl_bass_gain,
            self._sl_mid_gain,
            self._sl_treble_gain,
            self._sl_beat_gain,
            self._sl_smoothing,
            self._sl_gate_db,
        ):
            s.valueChanged.connect(self._on_audio_changed)
            dl.addWidget(s)
        dl.addWidget(self._chk_agc)
        layout.addWidget(dsp_box)

        layout.addStretch(1)
        return self._wrap_scroll(page)

    # ------------------------------------------------------------------ Tab 4: Mouse Interaction
    def _build_mouse_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setSpacing(10)

        box = QGroupBox("Interactive Pointer Effects")
        ml = QVBoxLayout(box)

        self._chk_mouse_enabled = QCheckBox("Enable Mouse Interaction")
        self._chk_mouse_water = QCheckBox("Spawn Water Ripples When Moving/Clicking Over Lake")
        self._chk_mouse_aurora = QCheckBox("Gently Disturb & Brighten Nearby Aurora Curtains")
        self._chk_mouse_desktop = QCheckBox("Track Desktop Cursor Behind Icons in Wallpaper Mode")

        self._sl_mouse_water = LabeledSlider("Water Ripple Strength", 0.0, 2.5, 0.05, 1.0)
        self._sl_mouse_aurora = LabeledSlider("Aurora Disturbance Strength", 0.0, 2.5, 0.05, 0.8)

        for chk in (
            self._chk_mouse_enabled,
            self._chk_mouse_water,
            self._chk_mouse_aurora,
            self._chk_mouse_desktop,
        ):
            chk.stateChanged.connect(self._on_mouse_changed)
            ml.addWidget(chk)

        ml.addWidget(self._sl_mouse_water)
        ml.addWidget(self._sl_mouse_aurora)
        self._sl_mouse_water.valueChanged.connect(self._on_mouse_changed)
        self._sl_mouse_aurora.valueChanged.connect(self._on_mouse_changed)

        hint = QLabel(
            "Shortcuts in Standalone/Fullscreen Window: [S] Settings · [Space] Pause · "
            "[M] Mute Audio · [T] Cycle Theme · [R] Trigger Surge & Shooting Star · [Esc/F11] Exit Fullscreen"
        )
        hint.setWordWrap(True)
        hint.setObjectName("MutedLabel")
        ml.addWidget(hint)

        layout.addWidget(box)
        layout.addStretch(1)
        return self._wrap_scroll(page)

    # ------------------------------------------------------------------ Tab 5: Display & System
    def _build_display_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setSpacing(10)

        disp_box = QGroupBox("Wallpaper & Multi-Monitor Layout")
        dl = QVBoxLayout(disp_box)

        mode_row = QHBoxLayout()
        mode_row.addWidget(QLabel("Presentation Mode"))
        self._cmb_mode = NoWheelComboBox()
        for key, label in _MODE_LABELS:
            self._cmb_mode.addItem(label, key)
        self._cmb_mode.currentIndexChanged.connect(self._on_display_changed)
        mode_row.addWidget(self._cmb_mode, stretch=1)
        dl.addLayout(mode_row)

        mon_row = QHBoxLayout()
        mon_row.addWidget(QLabel("Monitor Layout"))
        self._cmb_mon_mode = NoWheelComboBox()
        for key, label in _MONITOR_MODE_LABELS:
            self._cmb_mon_mode.addItem(label, key)
        self._cmb_mon_mode.currentIndexChanged.connect(self._on_display_changed)
        mon_row.addWidget(self._cmb_mon_mode, stretch=1)
        dl.addLayout(mon_row)

        self._monitors_container = QGroupBox("Detected Monitors (click a checkbox or 'Only This' to switch)")
        self._monitors_layout = QVBoxLayout(self._monitors_container)
        dl.addWidget(self._monitors_container)

        reattach_row = QHBoxLayout()
        self._btn_reattach = QPushButton("Reattach Desktop Wallpaper")
        self._btn_reattach.clicked.connect(self.reattachRequested.emit)
        reattach_row.addWidget(self._btn_reattach)
        reattach_row.addStretch(1)
        dl.addLayout(reattach_row)
        layout.addWidget(disp_box)

        perf_box = QGroupBox("Performance, Power & Startup")
        pl = QVBoxLayout(perf_box)

        fps_row = QHBoxLayout()
        fps_row.addWidget(QLabel("Frame Rate Presets"))
        for fps_val in (24, 30, 60, 120, 144):
            btn = QPushButton(f"{fps_val} FPS")
            btn.clicked.connect(lambda _=False, v=fps_val: self._sl_fps.set_value(v, emit=True))
            fps_row.addWidget(btn)
        fps_row.addStretch(1)
        pl.addLayout(fps_row)

        self._sl_fps = LabeledSlider("Target Frame Rate", 15, 240, 1, 60, decimals=0, suffix=" FPS")
        self._sl_fps.valueChanged.connect(self._on_display_changed)
        pl.addWidget(self._sl_fps)

        self._chk_pause_fs = QCheckBox("Automatically Pause When Fullscreen Applications Are Running")
        self._chk_pause_bat = QCheckBox("Automatically Pause When Running On Battery Power")
        self._chk_startup = QCheckBox("Launch Automatically at System Startup")
        self._chk_start_tray = QCheckBox("Start Minimized to System Tray")

        self._chk_pause_fs.stateChanged.connect(self._on_display_changed)
        self._chk_pause_bat.stateChanged.connect(self._on_display_changed)
        self._chk_start_tray.stateChanged.connect(self._on_display_changed)
        self._chk_startup.stateChanged.connect(self._on_startup_checkbox)

        for chk in (self._chk_pause_fs, self._chk_pause_bat, self._chk_startup, self._chk_start_tray):
            pl.addWidget(chk)

        layout.addWidget(perf_box)
        layout.addStretch(1)
        return self._wrap_scroll(page)

    # ------------------------------------------------------------------ Data sync
    def refresh_status_badge(self) -> None:
        self._status_badge.setText(self._backend_status_provider())

    def refresh_monitors(self) -> None:
        self._syncing = True
        try:
            while self._monitors_layout.count():
                item = self._monitors_layout.takeAt(0)
                if item.widget() is not None:
                    item.widget().deleteLater()
            self._monitor_checks.clear()

            monitors = self._monitors_provider()
            mon_mode = self._settings.display.monitor_mode
            selected = set(self._settings.display.selected_monitors)
            for m in monitors:
                row_w = QWidget()
                row_l = QHBoxLayout(row_w)
                row_l.setContentsMargins(0, 1, 0, 1)
                row_l.setSpacing(8)

                tag = " (Primary)" if m.primary else ""
                chk = QCheckBox(f"{m.name}{tag} — {m.width}×{m.height} at ({m.x}, {m.y})")
                if mon_mode in ("all", "span"):
                    checked = True
                elif mon_mode == "primary":
                    checked = m.primary or (len(monitors) == 1)
                else:
                    checked = (m.id in selected) or (not selected and m.primary)
                chk.setChecked(checked)
                chk.stateChanged.connect(lambda _state, mid=m.id: self._on_monitor_checkbox_toggled(mid))
                self._monitor_checks[m.id] = chk

                btn_only = QPushButton("Only This")
                btn_only.setMaximumWidth(90)
                btn_only.clicked.connect(lambda _=False, mid=m.id: self._on_only_monitor_clicked(mid))

                row_l.addWidget(chk, stretch=1)
                row_l.addWidget(btn_only)
                self._monitors_layout.addWidget(row_w)

            # Always keep monitor selectors enabled so switching monitors never requires changing a dropdown first
            self._monitors_container.setEnabled(True)
        finally:
            self._syncing = False

    def refresh_audio_devices(self) -> None:
        self._syncing = True
        try:
            current_dev = self._settings.audio.device
            self._cmb_audio_device.clear()
            self._cmb_audio_device.addItem("System Default Output (Loopback)", "default")
            devices = self._devices_provider()
            for dev in devices:
                suffix = " [Default]" if dev.is_default else ""
                self._cmb_audio_device.addItem(f"{dev.name}{suffix}", dev.id)
            idx = self._cmb_audio_device.findData(current_dev)
            self._cmb_audio_device.setCurrentIndex(max(0, idx))
        finally:
            self._syncing = False

    def load_from_settings(self, settings: AppSettings) -> None:
        """Populate every UI widget from an AppSettings instance without triggering feedback loops."""
        self._syncing = True
        try:
            self._settings = AppSettings.from_dict(settings.to_dict())
            c = self._settings.colors
            for field_name, swatch in self._color_swatches.items():
                swatch.set_color_hex(getattr(c, field_name), emit=False)
            self._gradient_bar.set_colors(c)

            for tid, card in self._theme_cards.items():
                card.set_active(tid == self._settings.display.active_theme)

            a = self._settings.animation
            self._sl_speed.set_value(a.speed)
            self._sl_brightness.set_value(a.brightness)
            self._sl_glow.set_value(a.glow)
            self._sl_intensity.set_value(a.aurora_intensity)
            self._sl_height.set_value(a.curtain_height)
            self._sl_folds.set_value(a.curtain_folds)
            self._sl_rays.set_value(a.ray_sharpness)
            self._sl_surge_rate.set_value(a.ambient_surge_rate)
            self._sl_hue_shift.set_value(a.color_shift)

            v = self._settings.visual
            self._sl_horizon.set_value(v.horizon_ratio)
            self._sl_star_density.set_value(v.star_density)
            self._sl_star_twinkle.set_value(v.star_twinkle)
            self._sl_shooting_freq.set_value(v.shooting_star_frequency)
            self._sl_snowfall.set_value(v.snowfall)
            self._sl_water_refl.set_value(v.water_reflection)
            self._sl_ripple_int.set_value(v.water_ripple_intensity)
            self._sl_ripple_spd.set_value(v.water_ripple_speed)
            self._sl_water_glints.set_value(v.water_glints)
            self._sl_water_striation.set_value(v.water_striation)
            self._chk_village.setChecked(v.village_enabled)
            self._sl_village_density.set_value(v.village_density)
            self._sl_window_lights.set_value(v.village_window_lights)
            r_idx = max(0, self._cmb_retro.findData(v.retro_style))
            self._cmb_retro.setCurrentIndex(r_idx)
            self._sl_pixel_size.set_value(v.pixel_size)
            self._sl_dither.set_value(v.dither_strength)
            self._sl_vignette.set_value(v.vignette)

            au = self._settings.audio
            self._chk_audio_enabled.setChecked(au.enabled)
            self._sl_audio_sens.set_value(au.sensitivity)
            self._sl_bass_gain.set_value(au.bass_gain)
            self._sl_mid_gain.set_value(au.mid_gain)
            self._sl_treble_gain.set_value(au.treble_gain)
            self._sl_beat_gain.set_value(au.beat_gain)
            self._sl_smoothing.set_value(au.smoothing)
            self._sl_gate_db.set_value(au.noise_gate_db)
            self._chk_agc.setChecked(au.agc_enabled)

            m = self._settings.mouse
            self._chk_mouse_enabled.setChecked(m.enabled)
            self._chk_mouse_water.setChecked(m.water_ripples)
            self._chk_mouse_aurora.setChecked(m.aurora_disturbance)
            self._chk_mouse_desktop.setChecked(m.desktop_tracking)
            self._sl_mouse_water.set_value(m.water_ripple_strength)
            self._sl_mouse_aurora.set_value(m.aurora_disturbance_strength)

            d = self._settings.display
            self._cmb_mode.setCurrentIndex(max(0, self._cmb_mode.findData(d.mode)))
            self._cmb_mon_mode.setCurrentIndex(max(0, self._cmb_mon_mode.findData(d.monitor_mode)))
            self._sl_fps.set_value(d.fps_limit)
            self._chk_pause_fs.setChecked(d.pause_on_fullscreen)
            self._chk_pause_bat.setChecked(d.pause_on_battery)
            self._chk_startup.setChecked(d.launch_at_startup)
            self._chk_start_tray.setChecked(d.start_minimized_to_tray)
            self._update_quick_mode_buttons(d.mode)
        finally:
            self._syncing = False
        self.refresh_audio_devices()
        self.refresh_monitors()

    def _update_quick_mode_buttons(self, mode: str) -> None:
        mapping = {
            "wallpaper": self._btn_set_wallpaper,
            "windowed": self._btn_preview_win,
            "fullscreen": self._btn_fullscreen,
        }
        for key, btn in mapping.items():
            btn.setObjectName("AccentButton" if key == mode else "")
            btn.style().unpolish(btn)
            btn.style().polish(btn)

    def set_paused_state(self, paused: bool) -> None:
        self._btn_pause_quick.setText("Resume" if paused else "Pause")

    # ------------------------------------------------------------------ Handlers
    def _on_meter_tick(self) -> None:
        if self._metrics_getter is None:
            return
        metrics, dev_status = self._metrics_getter()
        self._audio_meter.update_metrics(metrics)
        mode_tag = "Ambient" if metrics.presence < 0.12 else "Audio Active"
        self._audio_status_lbl.setText(
            f"Source: {dev_status} · State: {mode_tag} · Level: {metrics.rms_db:.1f} dB"
        )

    def _on_color_changed(self, field_name: str, hex_val: str) -> None:
        if self._syncing:
            return
        setattr(self._settings.colors, field_name, hex_val)
        self._settings.colors.validate()
        self._gradient_bar.set_colors(self._settings.colors)
        self.settingsChanged.emit(self._settings)

    def _on_theme_selected(self, theme_id: str) -> None:
        theme = self._theme_manager.get_theme(theme_id)
        if theme is None:
            return
        self._theme_manager.apply_theme(theme, self._settings)
        self.load_from_settings(self._settings)
        self.settingsChanged.emit(self._settings)

    def _on_save_custom_theme(self) -> None:
        name, ok = QInputDialog.getText(self, "Save Custom Theme", "Theme Name:")
        if not ok or not name.strip():
            return
        try:
            theme = self._theme_manager.create_from_settings(name.strip(), self._settings)
            self._settings.display.active_theme = theme.id
            self._rebuild_theme_cards()
            self.load_from_settings(self._settings)
            self.settingsChanged.emit(self._settings)
        except Exception as exc:
            QMessageBox.warning(self, "Save Theme Failed", str(exc))

    def _on_delete_custom_theme(self) -> None:
        cur_id = self._settings.display.active_theme
        try:
            deleted = self._theme_manager.delete_custom_theme(cur_id)
            if not deleted:
                QMessageBox.information(self, "Delete Theme", "Select a saved custom theme (★) to delete.")
                return
            self._settings.display.active_theme = "arctic_reference"
            self._rebuild_theme_cards()
            self._on_theme_selected("arctic_reference")
        except ValueError as exc:
            QMessageBox.information(self, "Built-in Theme", str(exc))

    def _on_import_theme(self) -> None:
        path_str, _ = QFileDialog.getOpenFileName(
            self, "Import Theme JSON", "", "Theme JSON (*.json);;All Files (*)"
        )
        if not path_str:
            return
        try:
            theme = self._theme_manager.import_theme(Path(path_str))
            self._rebuild_theme_cards()
            self._on_theme_selected(theme.id)
        except Exception as exc:
            QMessageBox.warning(self, "Import Theme Failed", f"Could not import theme:\n{exc}")

    def _on_export_theme(self) -> None:
        cur = self._theme_manager.get_theme(self._settings.display.active_theme)
        export_theme = cur or self._theme_manager.list_themes()[0]
        # Snapshot current colors onto exported copy so live tweaks are included
        export_copy = type(export_theme)(
            id=export_theme.id,
            name=export_theme.name,
            description=export_theme.description,
            builtin=False,
            colors=ThemeColors(**asdict(self._settings.colors)),
            animation_overrides={"speed": self._settings.animation.speed, "glow": self._settings.animation.glow},
            visual_overrides={"retro_style": self._settings.visual.retro_style},
        )
        default_name = f"{export_copy.id}.json"
        path_str, _ = QFileDialog.getSaveFileName(
            self, "Export Theme JSON", default_name, "Theme JSON (*.json)"
        )
        if not path_str:
            return
        try:
            self._theme_manager.export_theme(export_copy, Path(path_str))
        except Exception as exc:
            QMessageBox.warning(self, "Export Theme Failed", str(exc))

    def _on_visual_or_anim_changed(self, *_args) -> None:
        if self._syncing:
            return
        a = self._settings.animation
        a.speed = self._sl_speed.value()
        a.brightness = self._sl_brightness.value()
        a.glow = self._sl_glow.value()
        a.aurora_intensity = self._sl_intensity.value()
        a.curtain_height = self._sl_height.value()
        a.curtain_folds = self._sl_folds.value()
        a.ray_sharpness = self._sl_rays.value()
        a.ambient_surge_rate = self._sl_surge_rate.value()
        a.color_shift = self._sl_hue_shift.value()

        v = self._settings.visual
        v.horizon_ratio = self._sl_horizon.value()
        v.star_density = self._sl_star_density.value()
        v.star_twinkle = self._sl_star_twinkle.value()
        v.shooting_star_frequency = self._sl_shooting_freq.value()
        v.snowfall = self._sl_snowfall.value()
        v.water_reflection = self._sl_water_refl.value()
        v.water_ripple_intensity = self._sl_ripple_int.value()
        v.water_ripple_speed = self._sl_ripple_spd.value()
        v.water_glints = self._sl_water_glints.value()
        v.water_striation = self._sl_water_striation.value()
        v.village_enabled = self._chk_village.isChecked()
        v.village_density = self._sl_village_density.value()
        v.village_window_lights = self._sl_window_lights.value()
        retro_data = self._cmb_retro.currentData()
        if retro_data in RETRO_STYLES:
            v.retro_style = retro_data
        v.pixel_size = self._sl_pixel_size.value()
        v.dither_strength = self._sl_dither.value()
        v.vignette = self._sl_vignette.value()

        self._settings.validate()
        self.settingsChanged.emit(self._settings)

    def _on_audio_changed(self, *_args) -> None:
        if self._syncing:
            return
        au = self._settings.audio
        au.enabled = self._chk_audio_enabled.isChecked()
        dev_data = self._cmb_audio_device.currentData()
        au.device = str(dev_data or "default")
        au.sensitivity = self._sl_audio_sens.value()
        au.bass_gain = self._sl_bass_gain.value()
        au.mid_gain = self._sl_mid_gain.value()
        au.treble_gain = self._sl_treble_gain.value()
        au.beat_gain = self._sl_beat_gain.value()
        au.smoothing = self._sl_smoothing.value()
        au.noise_gate_db = self._sl_gate_db.value()
        au.agc_enabled = self._chk_agc.isChecked()
        self._settings.validate()
        self.settingsChanged.emit(self._settings)

    def _on_refresh_audio_clicked(self) -> None:
        self.refreshDevicesRequested.emit()
        self.refresh_audio_devices()

    def _on_mouse_changed(self, *_args) -> None:
        if self._syncing:
            return
        m = self._settings.mouse
        m.enabled = self._chk_mouse_enabled.isChecked()
        m.water_ripples = self._chk_mouse_water.isChecked()
        m.aurora_disturbance = self._chk_mouse_aurora.isChecked()
        m.desktop_tracking = self._chk_mouse_desktop.isChecked()
        m.water_ripple_strength = self._sl_mouse_water.value()
        m.aurora_disturbance_strength = self._sl_mouse_aurora.value()
        self._settings.validate()
        self.settingsChanged.emit(self._settings)

    def _on_only_monitor_clicked(self, monitor_id: str) -> None:
        self._syncing = True
        try:
            idx = self._cmb_mon_mode.findData("selected")
            if idx >= 0:
                self._cmb_mon_mode.setCurrentIndex(idx)
            for mid, chk in self._monitor_checks.items():
                chk.setChecked(mid == monitor_id)
        finally:
            self._syncing = False
        self._on_display_changed()

    def _on_monitor_checkbox_toggled(self, monitor_id: str) -> None:
        if self._syncing:
            return
        checked_ids = [mid for mid, chk in self._monitor_checks.items() if chk.isChecked()]
        if not checked_ids and monitor_id in self._monitor_checks:
            # Keep at least one monitor selected
            self._syncing = True
            self._monitor_checks[monitor_id].setChecked(True)
            self._syncing = False
            return
        self._syncing = True
        try:
            idx = self._cmb_mon_mode.findData("selected")
            if idx >= 0:
                self._cmb_mon_mode.setCurrentIndex(idx)
        finally:
            self._syncing = False
        self._on_display_changed()

    def _on_display_changed(self, *_args) -> None:
        if self._syncing:
            return
        d = self._settings.display
        mode_data = self._cmb_mode.currentData()
        if mode_data in APP_MODES:
            d.mode = mode_data
            self._update_quick_mode_buttons(d.mode)
        mon_data = self._cmb_mon_mode.currentData()
        prev_mon_mode = d.monitor_mode
        if mon_data in MONITOR_MODES:
            d.monitor_mode = mon_data
        d.selected_monitors = [mid for mid, chk in self._monitor_checks.items() if chk.isChecked()]
        if d.monitor_mode != prev_mon_mode and d.monitor_mode in ("all", "span", "primary"):
            self.refresh_monitors()
        d.fps_limit = int(round(self._sl_fps.value()))
        d.pause_on_fullscreen = self._chk_pause_fs.isChecked()
        d.pause_on_battery = self._chk_pause_bat.isChecked()
        d.start_minimized_to_tray = self._chk_start_tray.isChecked()
        self._settings.validate()
        self.displayConfigChanged.emit(self._settings)

    def _on_startup_checkbox(self, _state: int) -> None:
        if self._syncing:
            return
        enabled = self._chk_startup.isChecked()
        self._settings.display.launch_at_startup = enabled
        self.startupToggled.emit(enabled)
        self.settingsChanged.emit(self._settings)

    def _on_reset_clicked(self) -> None:
        self.resetRequested.emit()
