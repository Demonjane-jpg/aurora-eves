"""Real-time FFT audio analysis, frequency band separation, AGC, and beat detection."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import math
import threading

import numpy as np

from aurora_eves.config.settings import AudioSettings


@dataclass
class AudioMetrics:
    """Normalized, smoothed audio features consumed by the simulation and GPU shaders."""

    bass: float = 0.0
    mids: float = 0.0
    treble: float = 0.0
    beat: float = 0.0
    beat_triggered: bool = False
    energy: float = 0.0
    presence: float = 0.0
    rms_db: float = -96.0
    peak_freq_hz: float = 0.0


def preset_metrics(name: str) -> AudioMetrics:
    """Return deterministic synthetic metrics for headless rendering and testing."""
    key = (name or "silent").strip().lower()
    if key == "calm":
        return AudioMetrics(
            bass=0.22,
            mids=0.18,
            treble=0.12,
            beat=0.05,
            beat_triggered=False,
            energy=0.19,
            presence=0.45,
            rms_db=-28.0,
            peak_freq_hz=220.0,
        )
    if key == "peak":
        return AudioMetrics(
            bass=0.82,
            mids=0.74,
            treble=0.68,
            beat=0.58,
            beat_triggered=False,
            energy=0.78,
            presence=1.0,
            rms_db=-10.0,
            peak_freq_hz=110.0,
        )
    if key == "beat":
        return AudioMetrics(
            bass=0.92,
            mids=0.65,
            treble=0.55,
            beat=0.96,
            beat_triggered=True,
            energy=0.86,
            presence=1.0,
            rms_db=-7.5,
            peak_freq_hz=64.0,
        )
    return AudioMetrics()


class AudioAnalyzer:
    """Thread-safe FFT spectrum analyzer producing smooth, flash-free visual bands."""

    def __init__(self, sample_rate: int = 48000, fft_size: int = 2048) -> None:
        self.sample_rate = max(8000, int(sample_rate))
        self.fft_size = int(fft_size)
        self._lock = threading.Lock()

        self._ring = np.zeros(self.fft_size, dtype=np.float32)
        self._window = np.hanning(self.fft_size).astype(np.float32)
        self._window_norm = float(np.sum(self._window)) * 0.5
        self._prev_mag: np.ndarray | None = None
        self._flux_history: deque[float] = deque(maxlen=48)
        self._bass_history: deque[float] = deque(maxlen=48)

        self._build_frequency_masks()

        # Envelope & AGC state
        self._agc_peak = 0.08
        self._agc_min_floor = 0.015
        self._bass_smooth = 0.0
        self._mid_smooth = 0.0
        self._treble_smooth = 0.0
        self._energy_smooth = 0.0
        self._beat_env = 0.0
        self._presence = 0.0
        self._beat_cooldown = 0.0
        self._last_rms_db = -96.0
        self._last_peak_hz = 0.0

    def set_sample_rate(self, sample_rate: int) -> None:
        sr = max(8000, int(sample_rate))
        with self._lock:
            if sr != self.sample_rate:
                self.sample_rate = sr
                self._build_frequency_masks()
                self._prev_mag = None

    def _build_frequency_masks(self) -> None:
        freqs = np.fft.rfftfreq(self.fft_size, d=1.0 / self.sample_rate)
        self._freqs = freqs
        self._bass_mask = (freqs >= 20.0) & (freqs < 250.0)
        self._mid_mask = (freqs >= 250.0) & (freqs < 2000.0)
        self._treble_mask = (freqs >= 2000.0) & (freqs <= min(14000.0, self.sample_rate * 0.48))
        self._flux_mask = (freqs >= 30.0) & (freqs <= 4000.0)

    def push_samples(self, mono_samples: np.ndarray) -> None:
        """Append mono float32 PCM samples into the rolling FFT ring buffer."""
        if mono_samples.size == 0:
            return
        arr = np.asarray(mono_samples, dtype=np.float32).ravel()
        n = arr.shape[0]
        with self._lock:
            if n >= self.fft_size:
                self._ring[:] = arr[-self.fft_size :]
            else:
                self._ring[:-n] = self._ring[n:]
                self._ring[-n:] = arr

    def push_silence(self, num_samples: int = 1024) -> None:
        """Feed silence into the ring buffer so stale buffers decay naturally."""
        if num_samples <= 0:
            return
        with self._lock:
            n = min(num_samples, self.fft_size)
            if n >= self.fft_size:
                self._ring.fill(0.0)
            else:
                self._ring[:-n] = self._ring[n:]
                self._ring[-n:] = 0.0

    def reset(self) -> None:
        """Clear ring buffer and envelope states."""
        with self._lock:
            self._ring.fill(0.0)
            self._prev_mag = None
            self._flux_history.clear()
            self._bass_history.clear()
            self._agc_peak = 0.08
            self._bass_smooth = 0.0
            self._mid_smooth = 0.0
            self._treble_smooth = 0.0
            self._energy_smooth = 0.0
            self._beat_env = 0.0
            self._presence = 0.0
            self._beat_cooldown = 0.0
            self._last_rms_db = -96.0
            self._last_peak_hz = 0.0

    @staticmethod
    def _asym_ema(current: float, target: float, dt: float, tau_up: float, tau_down: float) -> float:
        tau = tau_up if target >= current else tau_down
        alpha = 1.0 - math.exp(-dt / max(tau, 1e-4))
        return current + (target - current) * alpha

    def process(self, dt: float, settings: AudioSettings | None = None) -> AudioMetrics:
        """Compute smoothed bands, AGC normalization, presence, and beat pulse for frame delta dt."""
        dt = max(1e-4, min(0.25, float(dt)))
        cfg = settings or AudioSettings()

        with self._lock:
            samples = self._ring.copy()

        # Remove DC offset to keep lowest bass bins clean
        samples = samples - float(np.mean(samples))
        rms = float(np.sqrt(np.mean(samples * samples) + 1e-12))
        rms_db = max(-96.0, 20.0 * math.log10(max(rms, 1e-6)))

        # FFT magnitude spectrum
        windowed = samples * self._window
        spectrum = np.abs(np.fft.rfft(windowed)) / max(self._window_norm, 1.0)

        # Peak frequency for telemetry/diagnostics
        if spectrum.size > 1 and rms_db > cfg.noise_gate_db:
            peak_idx = int(np.argmax(spectrum[1:])) + 1
            peak_hz = float(self._freqs[peak_idx])
        else:
            peak_hz = 0.0

        # Band RMS magnitudes (log-energy perception weighting)
        def _band_energy(mask: np.ndarray, scale: float) -> float:
            if not np.any(mask):
                return 0.0
            vals = spectrum[mask]
            # Blend RMS and peak so punchy narrow tones and dense mixes both register cleanly
            band_rms = float(np.sqrt(np.mean(vals * vals)))
            band_peak = float(np.max(vals))
            return (0.65 * band_rms + 0.35 * band_peak) * scale

        raw_bass = _band_energy(self._bass_mask, 1.35)
        raw_mid = _band_energy(self._mid_mask, 2.20)
        raw_treble = _band_energy(self._treble_mask, 4.00)
        raw_total = 0.45 * raw_bass + 0.35 * raw_mid + 0.20 * raw_treble

        gate_active = rms_db > cfg.noise_gate_db

        # Adaptive Automatic Gain Control (AGC)
        if cfg.agc_enabled and gate_active:
            target_peak = max(raw_bass, raw_mid, raw_treble, raw_total, self._agc_min_floor)
            self._agc_peak = self._asym_ema(self._agc_peak, target_peak, dt, tau_up=0.18, tau_down=8.0)
        else:
            # Slowly relax back toward baseline floor during silence
            self._agc_peak = self._asym_ema(self._agc_peak, 0.08, dt, tau_up=0.5, tau_down=10.0)

        ref_level = max(self._agc_peak, self._agc_min_floor) if cfg.agc_enabled else 0.16

        if not gate_active:
            norm_bass = 0.0
            norm_mid = 0.0
            norm_treble = 0.0
            flux = 0.0
        else:
            sens = cfg.sensitivity
            # Soft log/tanh compression prevents harsh saturation flashes
            norm_bass = math.tanh(math.log1p(2.4 * (raw_bass / ref_level) * sens * cfg.bass_gain) * 0.85)
            norm_mid = math.tanh(math.log1p(2.4 * (raw_mid / ref_level) * sens * cfg.mid_gain) * 0.85)
            norm_treble = math.tanh(math.log1p(2.6 * (raw_treble / ref_level) * sens * cfg.treble_gain) * 0.85)

            if self._prev_mag is not None and self._prev_mag.shape == spectrum.shape:
                diff = spectrum[self._flux_mask] - self._prev_mag[self._flux_mask]
                flux = float(np.sum(np.maximum(diff, 0.0)))
            else:
                flux = 0.0
        self._prev_mag = spectrum

        # Beat detection: spectral flux + low-frequency surge against short rolling average
        self._flux_history.append(flux)
        self._bass_history.append(norm_bass)
        self._beat_cooldown = max(0.0, self._beat_cooldown - dt)

        beat_triggered = False
        if gate_active and len(self._flux_history) >= 6:
            mean_flux = sum(self._flux_history) / len(self._flux_history)
            mean_bass = sum(self._bass_history) / len(self._bass_history)
            flux_thresh = max(0.025, mean_flux * 1.55)
            bass_surge = norm_bass > max(0.20, mean_bass * 1.18)
            if self._beat_cooldown <= 0.0 and ((flux > flux_thresh and norm_bass > 0.14) or (bass_surge and norm_bass > 0.42)):
                beat_triggered = True
                self._beat_cooldown = 0.21
                beat_strength = min(1.0, (0.55 + 0.45 * norm_bass) * cfg.beat_gain)
                self._beat_env = max(self._beat_env, beat_strength)

        # Asymmetric frame-rate-independent smoothing
        smooth_factor = max(0.05, min(0.95, cfg.smoothing))
        tau_attack = 0.025 + 0.085 * smooth_factor
        tau_release = 0.14 + 0.58 * smooth_factor

        self._bass_smooth = self._asym_ema(self._bass_smooth, norm_bass, dt, tau_attack, tau_release)
        self._mid_smooth = self._asym_ema(self._mid_smooth, norm_mid, dt, tau_attack, tau_release)
        self._treble_smooth = self._asym_ema(self._treble_smooth, norm_treble, dt, tau_attack * 0.85, tau_release * 0.9)

        raw_energy = min(1.0, 0.44 * self._bass_smooth + 0.36 * self._mid_smooth + 0.20 * self._treble_smooth)
        self._energy_smooth = self._asym_ema(self._energy_smooth, raw_energy, dt, tau_attack, tau_release * 1.2)
        self._beat_env = self._asym_ema(self._beat_env, 0.0, dt, tau_up=0.04, tau_down=0.42)

        # Smooth crossfade between ambient mode (0.0) and active music mode (1.0)
        presence_target = 1.0 if (gate_active and raw_energy > 0.03) else 0.0
        self._presence = self._asym_ema(self._presence, presence_target, dt, tau_up=1.1, tau_down=2.8)

        self._last_rms_db = rms_db
        self._last_peak_hz = peak_hz

        return AudioMetrics(
            bass=max(0.0, min(1.0, self._bass_smooth)),
            mids=max(0.0, min(1.0, self._mid_smooth)),
            treble=max(0.0, min(1.0, self._treble_smooth)),
            beat=max(0.0, min(1.0, self._beat_env)),
            beat_triggered=beat_triggered,
            energy=max(0.0, min(1.0, self._energy_smooth)),
            presence=max(0.0, min(1.0, self._presence)),
            rms_db=rms_db,
            peak_freq_hz=peak_hz,
        )
