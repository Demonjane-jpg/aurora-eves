"""Qt QOpenGLWindow hosting a dedicated ModernGL renderer per monitor/window."""

from __future__ import annotations

from typing import Callable

import moderngl
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QKeyEvent, QMouseEvent
from PySide6.QtOpenGL import QOpenGLWindow

from aurora_eves.audio.analyzer import AudioMetrics
from aurora_eves.config.settings import AppSettings
from aurora_eves.render.renderer import AuroraRenderer
from aurora_eves.render.simulation import SceneSimulation


class AuroraGLWindow(QOpenGLWindow):
    """Hardware-accelerated OpenGL 3.3 Core window rendering the live aurora wallpaper."""

    openSettingsRequested = Signal()
    togglePauseRequested = Signal()
    toggleAudioRequested = Signal()
    cycleThemeRequested = Signal()
    toggleModeRequested = Signal()
    exitFullscreenRequested = Signal()

    def __init__(
        self,
        monitor_id: str,
        get_state_cb: Callable[[], tuple[AppSettings, SceneSimulation, AudioMetrics]],
        span_slice: tuple[float, float] = (0.0, 1.0),
        parent=None,
    ) -> None:
        super().__init__(QOpenGLWindow.UpdateBehavior.NoPartialUpdate, parent)
        self.monitor_id = monitor_id
        self._get_state_cb = get_state_cb
        self.span_slice = span_slice
        self._ctx: moderngl.Context | None = None
        self._renderer: AuroraRenderer | None = None
        self._cleaned_up = False
        self.init_error: str | None = None

    def initializeGL(self) -> None:
        try:
            self._ctx = moderngl.create_context(require=330)
            self._renderer = AuroraRenderer(self._ctx)
        except Exception as exc:
            self.init_error = str(exc)
            self._ctx = None
            self._renderer = None

    def paintGL(self) -> None:
        if self._ctx is None or self._renderer is None:
            return
        dpr = max(1.0, float(self.devicePixelRatio()))
        fbo = self._ctx.detect_framebuffer(int(self.defaultFramebufferObject()))
        fbo_w, fbo_h = fbo.size
        if fbo_w >= 16 and fbo_h >= 16:
            phys_w, phys_h = int(fbo_w), int(fbo_h)
        else:
            phys_w = max(16, int(round(self.width() * dpr)))
            phys_h = max(16, int(round(self.height() * dpr)))
        settings, sim, audio = self._get_state_cb()
        self._renderer.render(
            target_fbo=fbo,
            phys_w=phys_w,
            phys_h=phys_h,
            settings=settings,
            sim=sim,
            audio=audio,
            span_slice=self.span_slice,
        )

    def _forward_mouse(self, event: QMouseEvent, pressed: bool) -> None:
        w = max(1.0, float(self.width()))
        h = max(1.0, float(self.height()))
        pos = event.position()
        nx = max(0.0, min(1.0, pos.x() / w))
        ny_gl = max(0.0, min(1.0, 1.0 - (pos.y() / h)))
        settings, sim, _ = self._get_state_cb()
        sim.update_mouse(nx, ny_gl, pressed=pressed, active=True, settings=settings, dt=1.0 / 60.0)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        pressed = bool(event.buttons() & Qt.MouseButton.LeftButton)
        self._forward_mouse(event, pressed=pressed)
        super().mouseMoveEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._forward_mouse(event, pressed=True)
        super().mousePressEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        key = event.key()
        if key in (Qt.Key.Key_Escape, Qt.Key.Key_F11):
            self.exitFullscreenRequested.emit()
        elif key == Qt.Key.Key_S:
            self.openSettingsRequested.emit()
        elif key == Qt.Key.Key_Space:
            self.togglePauseRequested.emit()
        elif key == Qt.Key.Key_M:
            self.toggleAudioRequested.emit()
        elif key == Qt.Key.Key_T:
            self.cycleThemeRequested.emit()
        elif key == Qt.Key.Key_R:
            _, sim, _ = self._get_state_cb()
            sim.trigger_shooting_star(brightness=1.2)
            sim.trigger_surge(intensity=1.25, white_bias=0.75, crimson_bias=0.85)
        else:
            super().keyPressEvent(event)

    def cleanup(self) -> None:
        if self._cleaned_up:
            return
        self._cleaned_up = True
        if self._renderer is not None and self.context() is not None:
            try:
                self.makeCurrent()
                self._renderer.release()
                self.doneCurrent()
            except Exception:
                pass
            self._renderer = None
        if self._ctx is not None:
            try:
                self._ctx.release()
            except Exception:
                pass
            self._ctx = None
