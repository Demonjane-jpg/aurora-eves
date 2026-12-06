"""System tray icon and context menu for AuroraEves."""

from __future__ import annotations

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QAction, QActionGroup
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from aurora_eves.config.settings import AppSettings
from aurora_eves.config.themes import Theme
from aurora_eves.platform.base import MonitorInfo
from aurora_eves.ui.icons import create_aurora_icon


class TrayController(QObject):
    """Manages the QSystemTrayIcon and quick-access menu."""

    openSettingsRequested = Signal()
    togglePauseRequested = Signal()
    modeSelected = Signal(str)
    monitorModeSelected = Signal(str)
    singleMonitorSelected = Signal(str)
    themeSelected = Signal(str)
    toggleAudioRequested = Signal()
    reattachRequested = Signal()
    quitRequested = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._tray = QSystemTrayIcon(create_aurora_icon(), self)
        self._tray.setToolTip("AuroraEves — Live Wallpaper")
        self._tray.activated.connect(self._on_activated)

        self._menu = QMenu()
        self._act_open = self._menu.addAction("Open Settings")
        self._act_open.triggered.connect(self.openSettingsRequested.emit)

        self._act_pause = self._menu.addAction("Pause Wallpaper")
        self._act_pause.triggered.connect(self.togglePauseRequested.emit)

        self._menu.addSeparator()

        # Mode submenu
        self._mode_menu = self._menu.addMenu("Mode")
        self._mode_group = QActionGroup(self)
        self._mode_group.setExclusive(True)
        self._mode_actions: dict[str, QAction] = {}
        for mode_id, label in (
            ("wallpaper", "Desktop Wallpaper"),
            ("fullscreen", "Fullscreen"),
            ("windowed", "Windowed"),
        ):
            act = QAction(label, self._mode_group, checkable=True)
            act.triggered.connect(lambda _=False, m=mode_id: self.modeSelected.emit(m))
            self._mode_menu.addAction(act)
            self._mode_actions[mode_id] = act

        # Monitor submenu
        self._monitor_menu = self._menu.addMenu("Monitor")
        self._monitor_group = QActionGroup(self)
        self._monitor_group.setExclusive(True)
        self._monitor_actions: dict[str, QAction] = {}
        self._monitor_ids_sig: list[str] = []

        # Quick theme submenu
        self._theme_menu = self._menu.addMenu("Theme")
        self._theme_group = QActionGroup(self)
        self._theme_group.setExclusive(True)
        self._theme_actions: dict[str, QAction] = {}

        self._menu.addSeparator()

        self._act_audio = self._menu.addAction("Audio Reactivity")
        self._act_audio.setCheckable(True)
        self._act_audio.triggered.connect(self.toggleAudioRequested.emit)

        self._act_audio_status = self._menu.addAction("Audio: Idle")
        self._act_audio_status.setEnabled(False)

        self._act_reattach = self._menu.addAction("Reattach Wallpaper")
        self._act_reattach.triggered.connect(self.reattachRequested.emit)

        self._menu.addSeparator()
        self._act_quit = self._menu.addAction("Quit AuroraEves")
        self._act_quit.triggered.connect(self.quitRequested.emit)

        self._tray.setContextMenu(self._menu)

    @property
    def is_available(self) -> bool:
        return QSystemTrayIcon.isSystemTrayAvailable()

    def show(self) -> None:
        if self.is_available:
            self._tray.show()

    def hide(self) -> None:
        self._tray.hide()

    def update_state(
        self,
        settings: AppSettings,
        themes: list[Theme],
        monitors: list[MonitorInfo],
        paused: bool,
        pause_reason: str,
        audio_status: str,
    ) -> None:
        if paused:
            label = f"Resume Wallpaper ({pause_reason})" if pause_reason else "Resume Wallpaper"
        else:
            label = "Pause Wallpaper"
        self._act_pause.setText(label)

        for mid, act in self._mode_actions.items():
            act.setChecked(mid == settings.display.mode)

        # Rebuild Monitor submenu cleanly if display list changes
        mon_sig = [f"{m.id}:{m.name}" for m in monitors]
        if mon_sig != self._monitor_ids_sig:
            self._monitor_ids_sig = mon_sig
            self._monitor_menu.clear()
            for act in list(self._monitor_actions.values()):
                self._monitor_group.removeAction(act)
            self._monitor_actions.clear()

            for key, label in (
                ("mode:all", "All Monitors"),
                ("mode:span", "Span Across All Monitors"),
                ("mode:primary", "Primary Monitor Only"),
            ):
                act = QAction(label, self._monitor_group, checkable=True)
                mode_val = key.split(":", 1)[1]
                act.triggered.connect(lambda _=False, mv=mode_val: self.monitorModeSelected.emit(mv))
                self._monitor_menu.addAction(act)
                self._monitor_actions[key] = act

            if monitors:
                self._monitor_menu.addSeparator()
                for m in monitors:
                    key = f"only:{m.id}"
                    act = QAction(f"Only {m.name} ({m.width}×{m.height})", self._monitor_group, checkable=True)
                    act.triggered.connect(lambda _=False, mid=m.id: self.singleMonitorSelected.emit(mid))
                    self._monitor_menu.addAction(act)
                    self._monitor_actions[key] = act

        # Mark active monitor selection
        mm = settings.display.monitor_mode
        if mm == "selected" and len(settings.display.selected_monitors) == 1:
            active_mon_act = self._monitor_actions.get(f"only:{settings.display.selected_monitors[0]}")
        else:
            active_mon_act = self._monitor_actions.get(f"mode:{mm}")
        if active_mon_act is not None:
            active_mon_act.setChecked(True)

        self._act_audio.setChecked(settings.audio.enabled)
        self._act_audio_status.setText(f"Audio: {audio_status}")
        self._tray.setToolTip(f"AuroraEves — {'Paused' if paused else 'Running'} ({settings.display.mode})")

        # Rebuild theme list cleanly when theme count/ids change
        theme_ids = [t.id for t in themes]
        if list(self._theme_actions.keys()) != theme_ids:
            self._theme_menu.clear()
            for act in list(self._theme_actions.values()):
                self._theme_group.removeAction(act)
            self._theme_actions.clear()
            for theme in themes:
                act = QAction(theme.name, self._theme_group, checkable=True)
                act.triggered.connect(lambda _=False, tid=theme.id: self.themeSelected.emit(tid))
                self._theme_menu.addAction(act)
                self._theme_actions[theme.id] = act

        active_act = self._theme_actions.get(settings.display.active_theme)
        if active_act is not None:
            active_act.setChecked(True)

    def _on_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self.openSettingsRequested.emit()
