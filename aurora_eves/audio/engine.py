"""High-level audio engine coordinating capture, silence heartbeat, reconnects, and DSP."""

from __future__ import annotations

import threading
import time

import numpy as np

from aurora_eves.audio.analyzer import AudioAnalyzer, AudioMetrics
from aurora_eves.audio.capture import (
    AudioCaptureBackend,
    AudioDeviceInfo,
    NullAudioBackend,
    create_audio_backend,
)
from aurora_eves.config.settings import AudioSettings


class AudioEngine:
    """Manages background loopback audio capture and produces frame-synced AudioMetrics."""

    def __init__(self, backend: AudioCaptureBackend | None = None) -> None:
        self._backend = backend or create_audio_backend()
        self._analyzer = AudioAnalyzer()
        self._lock = threading.Lock()
        self._enabled = False
        self._device_id = "default"
        self._last_packet_monotonic = 0.0
        self._last_reconnect_attempt = 0.0
        self._last_metrics = AudioMetrics()

    @property
    def backend_name(self) -> str:
        return self._backend.name

    @property
    def is_capturing(self) -> bool:
        return self._enabled and self._backend.is_running

    @property
    def active_device_name(self) -> str:
        if not self._enabled:
            return "Audio reactivity disabled"
        return self._backend.active_device_name

    @property
    def last_metrics(self) -> AudioMetrics:
        return self._last_metrics

    def list_devices(self) -> list[AudioDeviceInfo]:
        return self._backend.list_devices()

    def _on_samples(self, mono_samples: np.ndarray, sample_rate: int) -> None:
        self._analyzer.set_sample_rate(sample_rate)
        self._analyzer.push_samples(mono_samples)
        self._last_packet_monotonic = time.monotonic()

    def start(self, device_id: str = "default") -> bool:
        with self._lock:
            self._enabled = True
            self._device_id = device_id or "default"
            self._last_reconnect_attempt = time.monotonic()
            if isinstance(self._backend, NullAudioBackend):
                return False
            ok = self._backend.start(self._device_id, self._on_samples)
            self._last_packet_monotonic = time.monotonic() if ok else 0.0
            return ok

    def stop(self) -> None:
        with self._lock:
            self._enabled = False
            self._backend.stop()
            self._analyzer.reset()
            self._last_metrics = AudioMetrics()

    def apply_settings(self, settings: AudioSettings) -> None:
        """Apply updated audio enablement or device selection cleanly."""
        target_dev = settings.device or "default"
        if not settings.enabled:
            if self._enabled:
                self.stop()
            return
        if not self._enabled or target_dev != self._device_id:
            self.start(target_dev)

    def get_metrics(self, dt: float, settings: AudioSettings) -> AudioMetrics:
        """Advance DSP analysis for the current frame; decays smoothly during silence."""
        if not settings.enabled:
            if self._enabled:
                self.stop()
            self._last_metrics = AudioMetrics()
            return self._last_metrics

        now = time.monotonic()
        if self._enabled and not self._backend.is_running and not isinstance(self._backend, NullAudioBackend):
            if now - self._last_reconnect_attempt >= 2.0:
                self._last_reconnect_attempt = now
                self._backend.start(self._device_id, self._on_samples)

        # Silence heartbeat: WASAPI loopback stops firing callbacks when no audio is playing.
        if self._last_packet_monotonic <= 0.0 or (now - self._last_packet_monotonic) > 0.12:
            self._analyzer.push_silence(1024)

        self._last_metrics = self._analyzer.process(dt, settings)
        return self._last_metrics
