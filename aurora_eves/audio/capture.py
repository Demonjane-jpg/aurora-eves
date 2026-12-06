"""Cross-platform system audio loopback capture backends (Windows WASAPI & Linux PipeWire/PulseAudio)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
import json
import shutil
import subprocess
import sys
import threading
from typing import Callable

import numpy as np

SampleCallback = Callable[[np.ndarray, int], None]


@dataclass(frozen=True)
class AudioDeviceInfo:
    """Metadata describing an audio output/loopback capture source."""

    id: str
    name: str
    is_default: bool = False
    sample_rate: int = 48000
    channels: int = 2
    backend: str = "none"


class AudioCaptureBackend(ABC):
    """Abstract interface for system audio loopback capture."""

    name: str = "none"

    @abstractmethod
    def list_devices(self) -> list[AudioDeviceInfo]:
        """Return available loopback capture devices."""

    @abstractmethod
    def start(self, device_id: str, callback: SampleCallback) -> bool:
        """Start streaming mono float32 PCM chunks to callback(samples, sample_rate)."""

    @abstractmethod
    def stop(self) -> None:
        """Stop capturing audio and free underlying stream resources."""

    @property
    @abstractmethod
    def is_running(self) -> bool:
        """Return True while audio stream is open and active."""

    @property
    @abstractmethod
    def active_device_name(self) -> str:
        """Human-readable name of the active device (or status)."""


class NullAudioBackend(AudioCaptureBackend):
    """Fallback no-op audio backend when audio reactivity is disabled or unavailable."""

    name = "null"

    def __init__(self, reason: str = "No system audio loopback backend available") -> None:
        self._reason = reason
        self._running = False

    def list_devices(self) -> list[AudioDeviceInfo]:
        return []

    def start(self, device_id: str, callback: SampleCallback) -> bool:
        self._running = False
        return False

    def stop(self) -> None:
        self._running = False

    @property
    def is_running(self) -> bool:
        return self._running

    @property
    def active_device_name(self) -> str:
        return self._reason


class WasapiLoopbackBackend(AudioCaptureBackend):
    """Windows 10/11 system audio capture via PyAudioWPatch WASAPI loopback."""

    name = "wasapi_loopback"

    def __init__(self) -> None:
        self._pa = None
        self._stream = None
        self._running = False
        self._active_name = "Default Output (WASAPI)"
        self._callback: SampleCallback | None = None
        self._channels = 2
        self._sample_rate = 48000
        self._lock = threading.Lock()

    def _ensure_pa(self):
        import pyaudiowpatch as pyaudio  # type: ignore[import-not-found]

        if self._pa is None:
            self._pa = pyaudio.PyAudio()
        return pyaudio, self._pa

    def _default_wasapi_loopback(self, pyaudio, pa) -> dict | None:
        try:
            wasapi_info = pa.get_host_api_info_by_type(pyaudio.paWASAPI)
        except Exception:
            return None
        default_out_idx = wasapi_info.get("defaultOutputDevice", -1)
        if default_out_idx >= 0:
            default_out = pa.get_device_info_by_index(default_out_idx)
            if default_out.get("isLoopbackDevice", False):
                return default_out
            out_name = default_out.get("name", "")
            for idx in range(pa.get_device_count()):
                dev = pa.get_device_info_by_index(idx)
                if dev.get("isLoopbackDevice", False) and dev.get("name", "").startswith(out_name):
                    return dev
        # Fallback: first WASAPI loopback device
        for idx in range(pa.get_device_count()):
            dev = pa.get_device_info_by_index(idx)
            if dev.get("isLoopbackDevice", False):
                return dev
        return None

    def list_devices(self) -> list[AudioDeviceInfo]:
        try:
            pyaudio, pa = self._ensure_pa()
        except Exception:
            return []

        devices: list[AudioDeviceInfo] = []
        default_dev = self._default_wasapi_loopback(pyaudio, pa)
        default_idx = default_dev.get("index", -1) if default_dev else -1

        for idx in range(pa.get_device_count()):
            try:
                dev = pa.get_device_info_by_index(idx)
            except Exception:
                continue
            if not dev.get("isLoopbackDevice", False):
                continue
            name = str(dev.get("name", f"Loopback #{idx}"))
            sr = int(dev.get("defaultSampleRate", 48000) or 48000)
            ch = max(1, int(dev.get("maxInputChannels", 2) or 2))
            devices.append(
                AudioDeviceInfo(
                    id=f"wasapi:{idx}",
                    name=name,
                    is_default=(idx == default_idx),
                    sample_rate=sr,
                    channels=ch,
                    backend=self.name,
                )
            )
        return devices

    def _resolve_device(self, device_id: str):
        pyaudio, pa = self._ensure_pa()
        if device_id and device_id != "default":
            if device_id.startswith("wasapi:"):
                try:
                    idx = int(device_id.split(":", 1)[1])
                    dev = pa.get_device_info_by_index(idx)
                    if dev.get("isLoopbackDevice", False):
                        return pyaudio, pa, dev
                except Exception:
                    pass
            for idx in range(pa.get_device_count()):
                try:
                    dev = pa.get_device_info_by_index(idx)
                except Exception:
                    continue
                if dev.get("isLoopbackDevice", False) and dev.get("name") == device_id:
                    return pyaudio, pa, dev
        dev = self._default_wasapi_loopback(pyaudio, pa)
        return pyaudio, pa, dev

    def start(self, device_id: str, callback: SampleCallback) -> bool:
        self.stop()
        with self._lock:
            try:
                pyaudio, pa, dev = self._resolve_device(device_id)
                if dev is None:
                    self._active_name = "No WASAPI loopback device found"
                    return False

                channels = max(1, int(dev.get("maxInputChannels", 2) or 2))
                sample_rate = max(8000, int(dev.get("defaultSampleRate", 48000) or 48000))
                self._channels = channels
                self._sample_rate = sample_rate
                self._callback = callback
                self._active_name = str(dev.get("name", "WASAPI Loopback"))

                def _stream_cb(in_data, frame_count, time_info, status_flags):
                    if self._callback is not None and in_data:
                        pcm = np.frombuffer(in_data, dtype=np.float32)
                        if self._channels > 1 and pcm.size >= self._channels:
                            frames = pcm.size // self._channels
                            mono = pcm[: frames * self._channels].reshape(frames, self._channels).mean(axis=1)
                        else:
                            mono = pcm
                        self._callback(mono, self._sample_rate)
                    return (None, pyaudio.paContinue)

                self._stream = pa.open(
                    format=pyaudio.paFloat32,
                    channels=channels,
                    rate=sample_rate,
                    input=True,
                    input_device_index=int(dev["index"]),
                    frames_per_buffer=1024,
                    stream_callback=_stream_cb,
                )
                self._stream.start_stream()
                self._running = True
                return True
            except Exception as exc:
                self._active_name = f"WASAPI error: {exc}"
                self._running = False
                self._close_stream_only()
                return False

    def _close_stream_only(self) -> None:
        if self._stream is not None:
            try:
                if self._stream.is_active():
                    self._stream.stop_stream()
            except Exception:
                pass
            try:
                self._stream.close()
            except Exception:
                pass
            self._stream = None

    def stop(self) -> None:
        with self._lock:
            self._running = False
            self._callback = None
            self._close_stream_only()
            if self._pa is not None:
                try:
                    self._pa.terminate()
                except Exception:
                    pass
                self._pa = None

    @property
    def is_running(self) -> bool:
        return self._running and self._stream is not None

    @property
    def active_device_name(self) -> str:
        return self._active_name


class LinuxLoopbackBackend(AudioCaptureBackend):
    """Linux/Arch system audio capture via PipeWire (pw-record / parec) or PulseAudio."""

    name = "linux_loopback"

    def __init__(self) -> None:
        self._proc: subprocess.Popen[bytes] | None = None
        self._thread: threading.Thread | None = None
        self._running = False
        self._stop_event = threading.Event()
        self._active_name = "Default Sink Monitor"
        self._sample_rate = 48000
        self._channels = 2

    @staticmethod
    def _has_cmd(cmd: str) -> bool:
        return shutil.which(cmd) is not None

    def list_devices(self) -> list[AudioDeviceInfo]:
        devices: list[AudioDeviceInfo] = []
        if self._has_cmd("pactl"):
            try:
                default_sink = subprocess.check_output(
                    ["pactl", "get-default-sink"], text=True, stderr=subprocess.DEVNULL, timeout=1.5
                ).strip()
            except Exception:
                default_sink = ""
            try:
                out = subprocess.check_output(
                    ["pactl", "-f", "json", "list", "sinks"],
                    text=True,
                    stderr=subprocess.DEVNULL,
                    timeout=2.0,
                )
                sinks = json.loads(out)
                for sink in sinks:
                    name = str(sink.get("name", ""))
                    desc = str(sink.get("description") or name)
                    if not name:
                        continue
                    devices.append(
                        AudioDeviceInfo(
                            id=f"pulse:{name}.monitor",
                            name=f"{desc} (Monitor)",
                            is_default=(name == default_sink),
                            sample_rate=48000,
                            channels=2,
                            backend="pulse_parec",
                        )
                    )
            except Exception:
                pass
        if not devices and self._has_cmd("pw-record"):
            devices.append(
                AudioDeviceInfo(
                    id="pw:default",
                    name="PipeWire Default Sink Loopback",
                    is_default=True,
                    sample_rate=48000,
                    channels=2,
                    backend="pipewire",
                )
            )
        return devices

    def start(self, device_id: str, callback: SampleCallback) -> bool:
        self.stop()
        self._stop_event.clear()

        cmd: list[str] | None = None
        if self._has_cmd("parec"):
            target = None
            if device_id and device_id.startswith("pulse:"):
                target = device_id.split(":", 1)[1]
            elif self._has_cmd("pactl"):
                try:
                    default_sink = subprocess.check_output(
                        ["pactl", "get-default-sink"],
                        text=True,
                        stderr=subprocess.DEVNULL,
                        timeout=1.5,
                    ).strip()
                    if default_sink:
                        target = f"{default_sink}.monitor"
                except Exception:
                    target = None
            cmd = [
                "parec",
                "--format=float32le",
                f"--rate={self._sample_rate}",
                f"--channels={self._channels}",
                "--latency-msec=20",
            ]
            if target:
                cmd.extend(["--device", target])
                self._active_name = target
            else:
                self._active_name = "Pulse/PipeWire Default Monitor"
        elif self._has_cmd("pw-record"):
            cmd = [
                "pw-record",
                "--raw",
                "--format=f32",
                f"--rate={self._sample_rate}",
                f"--channels={self._channels}",
                "-P",
                "stream.capture.sink=true",
                "-",
            ]
            self._active_name = "PipeWire Sink Loopback"

        if cmd is None:
            self._active_name = "Install pipewire-pulse (parec) or pipewire (pw-record)"
            return False

        try:
            self._proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                bufsize=0,
            )
        except Exception as exc:
            self._active_name = f"Audio process error: {exc}"
            self._proc = None
            return False

        self._running = True
        chunk_bytes = 1024 * self._channels * 4  # 1024 float32 stereo frames (~21 ms)

        def _reader() -> None:
            assert self._proc is not None and self._proc.stdout is not None
            stdout = self._proc.stdout
            try:
                while not self._stop_event.is_set():
                    data = stdout.read(chunk_bytes)
                    if not data:
                        break
                    usable = len(data) - (len(data) % (4 * self._channels))
                    if usable <= 0:
                        continue
                    pcm = np.frombuffer(data[:usable], dtype="<f4")
                    frames = pcm.size // self._channels
                    mono = pcm[: frames * self._channels].reshape(frames, self._channels).mean(axis=1)
                    callback(mono, self._sample_rate)
            finally:
                self._running = False

        self._thread = threading.Thread(target=_reader, name="AuroraAudioLinux", daemon=True)
        self._thread.start()
        return True

    def stop(self) -> None:
        self._stop_event.set()
        self._running = False
        proc = self._proc
        self._proc = None
        if proc is not None:
            try:
                proc.terminate()
                proc.wait(timeout=1.0)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=1.0)
        self._thread = None

    @property
    def is_running(self) -> bool:
        return self._running and self._proc is not None and self._proc.poll() is None

    @property
    def active_device_name(self) -> str:
        return self._active_name


class SoundDeviceBackend(AudioCaptureBackend):
    """Optional fallback audio capture via python-sounddevice."""

    name = "sounddevice"

    def __init__(self) -> None:
        self._stream = None
        self._running = False
        self._active_name = "Default Input"

    def list_devices(self) -> list[AudioDeviceInfo]:
        try:
            import sounddevice as sd  # type: ignore[import-not-found]
        except Exception:
            return []
        devices: list[AudioDeviceInfo] = []
        default_in = sd.default.device[0] if isinstance(sd.default.device, (list, tuple)) else -1
        for idx, dev in enumerate(sd.query_devices()):
            if int(dev.get("max_input_channels", 0)) <= 0:
                continue
            name = str(dev.get("name", f"Device #{idx}"))
            if "monitor" in name.lower() or "loopback" in name.lower() or "stereo mix" in name.lower():
                devices.append(
                    AudioDeviceInfo(
                        id=f"sd:{idx}",
                        name=name,
                        is_default=(idx == default_in),
                        sample_rate=int(dev.get("default_samplerate", 48000) or 48000),
                        channels=min(2, int(dev.get("max_input_channels", 1))),
                        backend=self.name,
                    )
                )
        return devices

    def start(self, device_id: str, callback: SampleCallback) -> bool:
        self.stop()
        try:
            import sounddevice as sd  # type: ignore[import-not-found]

            dev_idx = None
            if device_id.startswith("sd:"):
                dev_idx = int(device_id.split(":", 1)[1])
            else:
                devs = self.list_devices()
                if devs:
                    dev_idx = int(devs[0].id.split(":", 1)[1])
            if dev_idx is None:
                return False
            info = sd.query_devices(dev_idx)
            sr = int(info.get("default_samplerate", 48000) or 48000)
            ch = max(1, min(2, int(info.get("max_input_channels", 2))))
            self._active_name = str(info.get("name", "SoundDevice"))

            def _cb(indata, frames, time_info, status):
                mono = np.mean(indata, axis=1).astype(np.float32)
                callback(mono, sr)

            self._stream = sd.InputStream(
                device=dev_idx,
                channels=ch,
                samplerate=sr,
                blocksize=1024,
                dtype="float32",
                callback=_cb,
            )
            self._stream.start()
            self._running = True
            return True
        except Exception as exc:
            self._active_name = f"SoundDevice error: {exc}"
            self._running = False
            return False

    def stop(self) -> None:
        self._running = False
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception:
                pass
            self._stream = None

    @property
    def is_running(self) -> bool:
        return self._running

    @property
    def active_device_name(self) -> str:
        return self._active_name


def create_audio_backend() -> AudioCaptureBackend:
    """Select the best available platform system-audio loopback backend."""
    if sys.platform == "win32":
        try:
            import pyaudiowpatch  # noqa: F401

            return WasapiLoopbackBackend()
        except Exception:
            pass
    elif sys.platform.startswith("linux"):
        if shutil.which("parec") or shutil.which("pw-record"):
            return LinuxLoopbackBackend()

    try:
        import sounddevice  # noqa: F401

        return SoundDeviceBackend()
    except Exception:
        return NullAudioBackend()
