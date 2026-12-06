"""Unit tests for FFT frequency band separation, beat detection, AGC, and silence decay."""

from __future__ import annotations

import numpy as np

from aurora_eves.audio.analyzer import AudioAnalyzer
from aurora_eves.config.settings import AudioSettings


def _sine_wave(freq_hz: float, duration_s: float = 0.25, sr: int = 48000, amp: float = 0.5) -> np.ndarray:
    t = np.arange(int(sr * duration_s), dtype=np.float32) / float(sr)
    return (amp * np.sin(2.0 * np.pi * freq_hz * t)).astype(np.float32)


def _feed_and_process(analyzer: AudioAnalyzer, samples: np.ndarray, cfg: AudioSettings, steps: int = 12):
    chunk = max(256, len(samples) // steps)
    metrics = None
    for i in range(steps):
        sl = samples[i * chunk : (i + 1) * chunk]
        if sl.size > 0:
            analyzer.push_samples(sl)
        metrics = analyzer.process(1.0 / 60.0, cfg)
    return metrics


def test_frequency_band_separation() -> None:
    cfg = AudioSettings(smoothing=0.25, agc_enabled=False, sensitivity=1.2)

    # 80 Hz -> Bass dominates
    a_bass = AudioAnalyzer(sample_rate=48000, fft_size=2048)
    m_bass = _feed_and_process(a_bass, _sine_wave(80.0, duration_s=0.4), cfg, steps=20)
    assert m_bass.bass > m_bass.mids * 2.0
    assert m_bass.bass > m_bass.treble * 2.0

    # 900 Hz -> Mids dominate
    a_mid = AudioAnalyzer(sample_rate=48000, fft_size=2048)
    m_mid = _feed_and_process(a_mid, _sine_wave(900.0, duration_s=0.4), cfg, steps=20)
    assert m_mid.mids > m_mid.bass * 2.0
    assert m_mid.mids > m_mid.treble * 2.0

    # 6000 Hz -> Treble dominates
    a_treb = AudioAnalyzer(sample_rate=48000, fft_size=2048)
    m_treb = _feed_and_process(a_treb, _sine_wave(6000.0, duration_s=0.4), cfg, steps=20)
    assert m_treb.treble > m_treb.bass * 2.0
    assert m_treb.treble > m_treb.mids * 2.0


def test_beat_detection_and_debounce() -> None:
    cfg = AudioSettings(smoothing=0.2, agc_enabled=False, sensitivity=1.3, beat_gain=1.2)
    analyzer = AudioAnalyzer(sample_rate=48000, fft_size=2048)

    # Prime history with quiet signal
    quiet = _sine_wave(200.0, duration_s=0.2, amp=0.02)
    _feed_and_process(analyzer, quiet, cfg, steps=12)

    # Sudden strong kick transient
    kick = _sine_wave(65.0, duration_s=0.12, amp=0.85)
    triggers = 0
    peak_beat = 0.0
    for i in range(10):
        analyzer.push_samples(kick[i * 480 : (i + 1) * 480])
        m = analyzer.process(1.0 / 60.0, cfg)
        if m.beat_triggered:
            triggers += 1
        peak_beat = max(peak_beat, m.beat)

    assert triggers == 1  # Debounced so a single kick triggers once (no harsh flashing)
    assert peak_beat > 0.35


def test_silence_decay_and_agc() -> None:
    cfg_agc = AudioSettings(smoothing=0.35, agc_enabled=True, sensitivity=1.0)
    analyzer = AudioAnalyzer(sample_rate=48000, fft_size=2048)

    # Very quiet music should still drive noticeable response under AGC
    quiet_music = _sine_wave(120.0, duration_s=0.5, amp=0.03)
    m_active = _feed_and_process(analyzer, quiet_music, cfg_agc, steps=30)
    assert m_active.bass > 0.25
    assert m_active.presence > 0.15

    # Feed pure silence for several seconds -> smooth decay to ambient
    m_end = m_active
    for _ in range(180):
        analyzer.push_silence(1024)
        m_end = analyzer.process(1.0 / 20.0, cfg_agc)

    assert m_end.energy < 0.01
    assert m_end.presence < 0.02
    assert m_end.bass < 0.01
