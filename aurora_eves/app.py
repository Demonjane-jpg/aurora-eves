"""Main application controller coordinating multi-monitor GL windows, audio, tray, and settings."""

from __future__ import annotations

import os
from pathlib import Path
import time

from PySide6.QtCore import QObject, QTimer, Qt
from PySide6.QtGui import QGuiApplication, QScreen
from PySide6.QtNetwork import QLocalServer, QLocalSocket

from aurora_eves.audio.analyzer import AudioMetrics
from aurora_eves.audio.engine import AudioEngine
from aurora_eves.config.settings import (
    AppSettings,
    load_settings,
    save_settings,
)
from aurora_eves.config.themes import ThemeManager
from aurora_eves.platform.base import AttachResult, MonitorInfo, PlatformBackend
from aurora_eves.render.gl_window import AuroraGLWindow
from aurora_eves.render.simulation import SceneSimulation
from aurora_eves.ui.icons import create_aurora_icon
from aurora_eves.ui.settings_window import SettingsWindow
from aurora_eves.ui.tray import TrayController

SINGLE_INSTANCE_KEY = "aurora_eves_single_instance_v1"


class AuroraApp(QObject):
    """Owns the shared simulation, audio engine, monitor windows, settings UI, and tray."""

    def __init__(
        self,
        qt_app: QGuiApplication,
        platform_backend: PlatformBackend,
        settings: AppSettings,
        open_settings: bool = False,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.qt_app = qt_app
        self.platform = platform_backend
        self.settings = settings.validate()
        self.theme_manager = ThemeManager()
        self.sim = SceneSimulation(seed=1805)
        self.audio = AudioEngine()

        self._windows: list[tuple[AuroraGLWindow, MonitorInfo]] = []
        self._attached_hwnds: set[int] = set()
        self._last_attach_results: list[AttachResult] = []
        self._own_pid = os.getpid()
        self._manual_pause = False
        self._auto_pause_reason = ""
        self._paused = False
        self._prev_left_down = False
        self._last_tick_time = time.monotonic()

        # Debounced settings persistence
        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(400)
        self._save_timer.timeout.connect(self._flush_save)

        # Render / simulation loop timer
        self._frame_timer = QTimer(self)
        self._frame_timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._frame_timer.timeout.connect(self._on_frame_tick)

        # Low-frequency system state monitor (fullscreen app & battery)
        self._system_timer = QTimer(self)
        self._system_timer.setInterval(1000)
        self._system_timer.timeout.connect(self._on_system_check)

        # Single-instance IPC server
        self._ipc_server = QLocalServer(self)
        self._start_ipc_server()

        # UI: Tray & Settings
        self.tray = TrayController(self)
        self.tray.openSettingsRequested.connect(self.show_settings)
        self.tray.togglePauseRequested.connect(self.toggle_manual_pause)
        self.tray.modeSelected.connect(self.set_mode)
        self.tray.monitorModeSelected.connect(self.set_monitor_mode)
        self.tray.singleMonitorSelected.connect(self.select_single_monitor)
        self.tray.themeSelected.connect(self.select_theme)
        self.tray.toggleAudioRequested.connect(self.toggle_audio)
        self.tray.reattachRequested.connect(self.reattach_wallpaper)
        self.tray.quitRequested.connect(self.shutdown_and_quit)

        self.settings_win = SettingsWindow(
            settings=self.settings,
            theme_manager=self.theme_manager,
            monitors_provider=self._get_monitors,
            devices_provider=self.audio.list_devices,
            backend_status_provider=self._backend_status_text,
        )
        self.settings_win.set_metrics_getter(self._get_ui_metrics)
        self.settings_win.settingsChanged.connect(self._on_settings_updated)
        self.settings_win.displayConfigChanged.connect(self._on_display_config_updated)
        self.settings_win.startupToggled.connect(self._on_startup_toggled)
        self.settings_win.reattachRequested.connect(self.reattach_wallpaper)
        self.settings_win.refreshDevicesRequested.connect(self._refresh_audio_devices)
        self.settings_win.resetRequested.connect(self._on_reset_requested)
        self.settings_win.quickModeRequested.connect(self._on_quick_mode_requested)
        self.settings_win.togglePauseRequested.connect(self.toggle_manual_pause)
        self.settings_win.createShortcutRequested.connect(self._on_create_shortcuts)
        self.settings_win.quitRequested.connect(self.shutdown_and_quit)

        # Watch screen topology changes
        self.qt_app.screenAdded.connect(lambda _s: self._rebuild_windows())
        self.qt_app.screenRemoved.connect(lambda _s: self._rebuild_windows())
        self.qt_app.aboutToQuit.connect(self.cleanup)

        # Initialize audio, windows, and timers
        self.audio.apply_settings(self.settings.audio)
        self._rebuild_windows()
        self._update_frame_timer()
        self._system_timer.start()
        self.tray.show()
        self._sync_tray()

        if open_settings or (not self.settings.display.start_minimized_to_tray and not self.tray.is_available):
            self.show_settings()

    @staticmethod
    def notify_existing_instance(command: str = "SHOW_SETTINGS") -> bool:
        """If another AuroraEves instance is running, signal it and return True."""
        sock = QLocalSocket()
        sock.connectToServer(SINGLE_INSTANCE_KEY)
        if sock.waitForConnected(250):
            sock.write(command.encode("utf-8"))
            sock.flush()
            sock.waitForBytesWritten(250)
            sock.disconnectFromServer()
            return True
        return False

    def _start_ipc_server(self) -> None:
        QLocalServer.removeServer(SINGLE_INSTANCE_KEY)
        if self._ipc_server.listen(SINGLE_INSTANCE_KEY):
            self._ipc_server.newConnection.connect(self._on_ipc_connection)

    def _on_ipc_connection(self) -> None:
        while self._ipc_server.hasPendingConnections():
            sock = self._ipc_server.nextPendingConnection()
            if sock is None:
                continue
            if sock.waitForReadyRead(200):
                msg = bytes(sock.readAll()).decode("utf-8", errors="ignore").strip()
                if msg == "SHOW_SETTINGS":
                    self.show_settings()
                elif msg == "TOGGLE_PAUSE":
                    self.toggle_manual_pause()
            sock.disconnectFromServer()
            sock.deleteLater()

    def _match_qscreen(self, mon: MonitorInfo) -> QScreen | None:
        screens = self.qt_app.screens()
        if not screens:
            return None
        for scr in screens:
            if scr.name() == mon.id:
                return scr
        # On Qt6 Windows, QScreen.geometry().topLeft() is already in native desktop coordinates
        for scr in screens:
            g = scr.geometry()
            if abs(g.x() - mon.x) < 16 and abs(g.y() - mon.y) < 16:
                return scr
        for scr in screens:
            g = scr.geometry()
            dpr = float(scr.devicePixelRatio())
            if abs(g.x() * dpr - mon.x) < 16 and abs(g.y() * dpr - mon.y) < 16:
                return scr
        for scr in screens:
            g = scr.geometry()
            dpr = float(scr.devicePixelRatio())
            if abs(round(g.width() * dpr) - mon.width) < 16 and abs(round(g.height() * dpr) - mon.height) < 16:
                return scr
        return self.qt_app.primaryScreen()

    def _get_monitors(self) -> list[MonitorInfo]:
        mons = self.platform.list_monitors()
        if mons:
            enriched: list[MonitorInfo] = []
            for m in mons:
                qscr = self._match_qscreen(m)
                friendly = qscr.name().strip() if qscr is not None and qscr.name() else ""
                if friendly and friendly != m.name:
                    disp_name = f"{friendly} ({m.name})"
                else:
                    disp_name = m.name
                scale = float(qscr.devicePixelRatio()) if qscr is not None else m.scale
                enriched.append(
                    MonitorInfo(
                        id=m.id,
                        name=disp_name,
                        x=m.x,
                        y=m.y,
                        width=m.width,
                        height=m.height,
                        primary=m.primary,
                        scale=scale,
                    )
                )
            return enriched
        out: list[MonitorInfo] = []
        primary = self.qt_app.primaryScreen()
        for idx, scr in enumerate(self.qt_app.screens()):
            g = scr.geometry()
            dpr = float(scr.devicePixelRatio())
            out.append(
                MonitorInfo(
                    id=scr.name() or f"SCREEN_{idx}",
                    name=scr.name() or f"Display {idx + 1}",
                    x=int(g.x()),
                    y=int(g.y()),
                    width=int(round(g.width() * dpr)),
                    height=int(round(g.height() * dpr)),
                    primary=(scr == primary),
                    scale=dpr,
                )
            )
        return out

    def _select_target_monitors(self, monitors: list[MonitorInfo]) -> list[MonitorInfo]:
        if not monitors:
            return []
        mm = self.settings.display.monitor_mode
        if mm == "primary":
            prim = [m for m in monitors if m.primary]
            return prim or monitors[:1]
        if mm == "selected":
            sel = set(self.settings.display.selected_monitors)
            chosen = [m for m in monitors if m.id in sel]
            return chosen or monitors[:1]
        return monitors

    def _destroy_windows(self) -> None:
        for win, _mon in self._windows:
            try:
                wid = int(win.winId())
                if wid in self._attached_hwnds:
                    self._attached_hwnds.discard(wid)
                    self.platform.detach_wallpaper(wid)
            except Exception:
                pass
            try:
                win.cleanup()
                win.close()
                win.deleteLater()
            except Exception:
                pass
        self._windows.clear()
        self._last_attach_results.clear()

    def _get_render_state(self) -> tuple[AppSettings, SceneSimulation, AudioMetrics]:
        return (self.settings, self.sim, self.audio.last_metrics)

    def _connect_window_signals(self, win: AuroraGLWindow) -> None:
        win.openSettingsRequested.connect(self.show_settings)
        win.togglePauseRequested.connect(self.toggle_manual_pause)
        win.toggleAudioRequested.connect(self.toggle_audio)
        win.cycleThemeRequested.connect(self.cycle_theme)
        win.exitFullscreenRequested.connect(self._exit_fullscreen_to_windowed)

    def _rebuild_windows(self) -> None:
        self._destroy_windows()

        monitors = self._get_monitors()
        if not monitors:
            return
        targets = self._select_target_monitors(monitors)
        mode = self.settings.display.mode

        if mode == "windowed":
            target_mon = targets[0] if targets else next((m for m in monitors if m.primary), monitors[0])
            win = AuroraGLWindow(
                monitor_id=target_mon.id,
                get_state_cb=self._get_render_state,
                span_slice=(0.0, 1.0),
            )
            qscr = self._match_qscreen(target_mon)
            if qscr is not None:
                win.setScreen(qscr)
            win.setTitle("AuroraEves — Live Northern Lights")
            win.setIcon(create_aurora_icon())
            win.resize(1280, 720)
            if qscr is not None:
                g = qscr.availableGeometry()
                win.setPosition(
                    g.x() + max(0, (g.width() - 1280) // 2),
                    g.y() + max(0, (g.height() - 720) // 2),
                )
            self._connect_window_signals(win)
            win.show()
            self._windows.append((win, target_mon))
            self.settings_win.refresh_status_badge()
            return

        # Compute global virtual bounds for span mode
        min_x = min(m.x for m in monitors)
        min_y = min(m.y for m in monitors)
        max_x = max(m.x + m.width for m in monitors)
        max_y = max(m.y + m.height for m in monitors)
        all_bounds = (min_x, min_y, max(1, max_x - min_x), max(1, max_y - min_y))
        is_span = self.settings.display.monitor_mode == "span"

        for mon in targets:
            if is_span:
                slice_off = (mon.x - min_x) / float(all_bounds[2])
                slice_scale = mon.width / float(all_bounds[2])
                span_slice = (slice_off, max(0.01, slice_scale))
            else:
                span_slice = (0.0, 1.0)

            win = AuroraGLWindow(
                monitor_id=mon.id,
                get_state_cb=self._get_render_state,
                span_slice=span_slice,
            )
            qscr = self._match_qscreen(mon)
            if qscr is not None:
                win.setScreen(qscr)
            self._connect_window_signals(win)

            if mode == "fullscreen":
                win.setFlags(Qt.WindowType.FramelessWindowHint)
                if qscr is not None:
                    win.setGeometry(qscr.geometry())
                win.showFullScreen()
            else:
                win.setFlags(
                    Qt.WindowType.FramelessWindowHint
                    | Qt.WindowType.WindowDoesNotAcceptFocus
                    | Qt.WindowType.Tool
                )
                if qscr is not None:
                    win.setGeometry(qscr.geometry())
                win.show()
                wid = int(win.winId())
                res = self.platform.attach_wallpaper(wid, mon.rect, all_bounds)
                if res.ok:
                    self._attached_hwnds.add(wid)
                self._last_attach_results.append(res)

            self._windows.append((win, mon))

        self.settings_win.refresh_status_badge()

    def _update_frame_timer(self) -> None:
        if self._paused:
            self._frame_timer.stop()
            return
        fps = max(15, min(240, int(self.settings.display.fps_limit)))
        interval_ms = max(4, int(round(1000.0 / fps)))
        self._frame_timer.start(interval_ms)

    def _on_frame_tick(self) -> None:
        if self._paused:
            return
        now = time.monotonic()
        dt = max(0.001, min(0.1, now - self._last_tick_time))
        self._last_tick_time = now

        # Poll global desktop pointer when in wallpaper mode so mouse ripples & disturbance work behind icons
        if (
            self.settings.display.mode == "wallpaper"
            and self.settings.mouse.enabled
            and self.settings.mouse.desktop_tracking
        ):
            cursor = self.platform.get_desktop_cursor(self._own_pid)
            if cursor is not None and cursor.over_desktop and self._windows:
                clicked = cursor.left_pressed and not self._prev_left_down
                self._prev_left_down = cursor.left_pressed
                matched = False
                for _win, mon in self._windows:
                    if mon.x <= cursor.x < mon.x + mon.width and mon.y <= cursor.y < mon.y + mon.height:
                        nx = (cursor.x - mon.x) / max(1.0, float(mon.width))
                        ny_gl = 1.0 - ((cursor.y - mon.y) / max(1.0, float(mon.height)))
                        self.sim.update_mouse(
                            nx, ny_gl, pressed=clicked or cursor.left_pressed, active=True, settings=self.settings, dt=dt
                        )
                        matched = True
                        break
                if not matched:
                    self.sim.update_mouse(0.5, 0.5, pressed=False, active=False, settings=self.settings, dt=dt)
            else:
                self._prev_left_down = False
                self.sim.update_mouse(0.5, 0.5, pressed=False, active=False, settings=self.settings, dt=dt)

        metrics = self.audio.get_metrics(dt, self.settings.audio)
        self.sim.step(dt, self.settings, metrics)

        for win, _mon in self._windows:
            if win.isVisible():
                win.requestUpdate()

    def _on_system_check(self) -> None:
        reason = ""
        if self._manual_pause:
            reason = "Manual"
        elif self.settings.display.pause_on_battery and self.platform.is_on_battery():
            reason = "On Battery"
        elif (
            self.settings.display.pause_on_fullscreen
            and self.settings.display.mode == "wallpaper"
            and self.platform.is_fullscreen_app_running(self._own_pid)
        ):
            reason = "Fullscreen App"

        should_pause = bool(reason)
        if should_pause != self._paused or reason != self._auto_pause_reason:
            self._paused = should_pause
            self._auto_pause_reason = reason
            self._last_tick_time = time.monotonic()
            self._update_frame_timer()
            self._sync_tray()

    def _backend_status_text(self) -> str:
        summary = self.platform.backend_summary()
        if self._last_attach_results:
            failed = [r for r in self._last_attach_results if not r.ok]
            if failed:
                return f"{summary} · Fallback: {failed[0].mode_used}"
        return summary

    def _get_ui_metrics(self) -> tuple[AudioMetrics, str]:
        return (self.audio.last_metrics, self.audio.active_device_name)

    def _sync_tray(self) -> None:
        self.tray.update_state(
            settings=self.settings,
            themes=self.theme_manager.list_themes(),
            monitors=self._get_monitors(),
            paused=self._paused,
            pause_reason=self._auto_pause_reason,
            audio_status=self.audio.active_device_name,
        )
        self.settings_win.set_paused_state(self._paused)

    def _schedule_save(self) -> None:
        self._save_timer.start()

    def _flush_save(self) -> None:
        try:
            save_settings(self.settings)
        except Exception:
            pass

    def _on_settings_updated(self, new_settings: AppSettings) -> None:
        self.settings = AppSettings.from_dict(new_settings.to_dict())
        self.audio.apply_settings(self.settings.audio)
        self._sync_tray()
        self._schedule_save()

    def _on_display_config_updated(self, new_settings: AppSettings) -> None:
        prev_mode = self.settings.display.mode
        prev_mon_mode = self.settings.display.monitor_mode
        prev_sel = list(self.settings.display.selected_monitors)

        self.settings = AppSettings.from_dict(new_settings.to_dict())
        if (
            self.settings.display.mode != prev_mode
            or self.settings.display.monitor_mode != prev_mon_mode
            or self.settings.display.selected_monitors != prev_sel
        ):
            self._rebuild_windows()
        self._update_frame_timer()
        self._sync_tray()
        self._schedule_save()

    def _on_startup_toggled(self, enabled: bool) -> None:
        self.platform.set_startup_enabled(enabled)

    def _refresh_audio_devices(self) -> None:
        self.audio.list_devices()

    def _on_reset_requested(self) -> None:
        defaults = AppSettings().validate()
        # Preserve display/startup choice unless user wants pure visual reference reset
        defaults.display.launch_at_startup = self.settings.display.launch_at_startup
        self.settings = defaults
        self.settings_win.load_from_settings(self.settings)
        self.audio.apply_settings(self.settings.audio)
        self._rebuild_windows()
        self._update_frame_timer()
        self._sync_tray()
        self._schedule_save()

    def show_settings(self) -> None:
        self.settings_win.load_from_settings(self.settings)
        self.settings_win.show()
        self.settings_win.raise_()
        self.settings_win.activateWindow()

    def toggle_manual_pause(self) -> None:
        self._manual_pause = not self._manual_pause
        self._on_system_check()

    def _on_quick_mode_requested(self, mode: str) -> None:
        if mode == "wallpaper" and self.settings.display.mode == "wallpaper":
            self.reattach_wallpaper()
        else:
            self.set_mode(mode)

    def _on_create_shortcuts(self) -> None:
        from PySide6.QtWidgets import QMessageBox

        from aurora_eves.platform.shortcuts import install_user_shortcuts

        try:
            paths = install_user_shortcuts()
            if paths:
                listed = "\n".join(f"• {p}" for p in paths)
                QMessageBox.information(
                    self.settings_win,
                    "Shortcuts Created",
                    f"Created no-terminal AuroraEves shortcuts:\n\n{listed}",
                )
            else:
                QMessageBox.information(
                    self.settings_win,
                    "Shortcuts",
                    "No desktop or launcher folder was found to create shortcuts.",
                )
        except Exception as exc:
            QMessageBox.warning(self.settings_win, "Shortcut Error", f"Could not create shortcuts:\n{exc}")

    def set_monitor_mode(self, monitor_mode: str) -> None:
        if monitor_mode not in ("all", "primary", "span", "selected"):
            return
        self.settings.display.monitor_mode = monitor_mode
        self.settings.validate()
        self.settings_win.load_from_settings(self.settings)
        self._rebuild_windows()
        self._sync_tray()
        self._schedule_save()

    def select_single_monitor(self, monitor_id: str) -> None:
        self.settings.display.monitor_mode = "selected"
        self.settings.display.selected_monitors = [monitor_id]
        self.settings.validate()
        self.settings_win.load_from_settings(self.settings)
        self._rebuild_windows()
        self._sync_tray()
        self._schedule_save()

    def set_mode(self, mode: str) -> None:
        if mode not in ("wallpaper", "fullscreen", "windowed"):
            return
        if self.settings.display.mode == mode:
            return
        self.settings.display.mode = mode
        self.settings.validate()
        self.settings_win.load_from_settings(self.settings)
        self._rebuild_windows()
        self._sync_tray()
        self._schedule_save()

    def _exit_fullscreen_to_windowed(self) -> None:
        if self.settings.display.mode == "fullscreen":
            self.set_mode("windowed")

    def select_theme(self, theme_id: str) -> None:
        theme = self.theme_manager.get_theme(theme_id)
        if theme is None:
            return
        self.theme_manager.apply_theme(theme, self.settings)
        self.settings_win.load_from_settings(self.settings)
        self._sync_tray()
        self._schedule_save()

    def cycle_theme(self) -> None:
        themes = self.theme_manager.list_themes()
        if not themes:
            return
        ids = [t.id for t in themes]
        cur = self.settings.display.active_theme
        next_idx = (ids.index(cur) + 1) % len(ids) if cur in ids else 0
        self.select_theme(ids[next_idx])

    def toggle_audio(self) -> None:
        self.settings.audio.enabled = not self.settings.audio.enabled
        self.audio.apply_settings(self.settings.audio)
        self.settings_win.load_from_settings(self.settings)
        self._sync_tray()
        self._schedule_save()

    def reattach_wallpaper(self) -> None:
        if self.settings.display.mode != "wallpaper":
            self.settings.display.mode = "wallpaper"
        self._rebuild_windows()
        self._sync_tray()

    def cleanup(self) -> None:
        self._frame_timer.stop()
        self._system_timer.stop()
        if self._save_timer.isActive():
            self._save_timer.stop()
            self._flush_save()
        self.audio.stop()
        self._destroy_windows()
        self.tray.hide()
        try:
            self._ipc_server.close()
        except Exception:
            pass

    def shutdown_and_quit(self) -> None:
        self.cleanup()
        self.qt_app.quit()
