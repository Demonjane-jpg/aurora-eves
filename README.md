# AuroraEves

Cross-platform, GPU-accelerated, audio-reactive northern lights live wallpaper written in Python with ModernGL (`OpenGL 3.3 Core`) and PySide6.

## Features

- **Faithful Dynamic GPU Rendering**: Deep-blue starry night sky, real-time ambient aurora scatter, occasional diagonal shooting stars, 5 depth-layered instanced aurora curtains with vertical light rays, luminous cyan-emerald hems, violet-crimson crowns, traveling surge waves, dual-scale Gaussian bloom, Nordic conifer & lakeside village silhouettes, and perspective reflective Arctic water with striated waves and glints.
- **Retro Pixel Aesthetic**: Native support for 1080p, 1440p, 4K, and ultrawide displays while preserving crisp retro pixelation (`pixel`, `ascii_stipple`, `crt_soft`, or `smooth`) and 4×4 Bayer ordered dithering.
- **Direct System Audio Loopback**:
  - **Windows 10/11**: Non-blocking WASAPI loopback via `PyAudioWPatch` (captures Spotify, YouTube, games, etc. with no microphone).
  - **Linux / Arch Linux**: PipeWire / PulseAudio monitor capture via `parec` + `pactl` or `pw-record` (with optional `sounddevice` fallback).
  - Smooth bass, mids, treble, and spectral-flux beat separation with adaptive AGC, noise gate, and graceful decay to ambient mode during silence.
- **Interactive Customization & Themes**: Live 5-tab settings window (with one-click **Set as Desktop Wallpaper**, **Windowed Preview**, **Fullscreen**, **Pause**, and **Add Desktop Shortcut** controls), system tray controls, 8 built-in themes (including **Arctic Reference** and **Christmas Eve** with gentle falling snow and glowing cottage windows), custom theme creation/import/export, mouse water ripples & aurora disturbance, multi-monitor support (`all`, `primary`, `span`, `selected`), configurable FPS, startup launching, and auto-pause on fullscreen apps or battery.
- **Platform Wallpaper Integration**:
  - **Windows 10 & Windows 11 (including 24H2/25H2 raised `Progman`/`WorkerW`)**: Attaches behind desktop icons with Per-Monitor DPI Awareness v2.
  - **Linux X11**: EWMH `_NET_WM_WINDOW_TYPE_DESKTOP` + `XShape` click-through.
  - **Linux Wayland**: Supports wlroots (`Hyprland`, `Sway`, etc.) via `layer-shell-qt` when installed, with clean borderless/fullscreen fallback on compositors like GNOME Wayland that disallow third-party background layers.

## Installation

### Windows 10 / 11 (using `uv`)

```powershell
uv venv --python 3.12 .venv
uv pip install --python .venv\Scripts\python.exe -e .
```

After setup, double-click **`Launch_AuroraEves.vbs`** to launch with **no terminal window**, or click **Add Desktop Shortcut** inside the Settings window to add Desktop & Start Menu shortcuts.

### Arch Linux

```bash
./scripts/install_arch.sh
.venv/bin/aurora-eves --settings
```

## CLI Options

```text
--mode {wallpaper,fullscreen,windowed}
--settings                 Open settings window on startup
--tray                     Start minimized to system tray
--theme THEME_ID           Apply built-in or custom theme
--fps FPS                  Target frame rate (15..240)
--monitor {all,primary,span,selected}
--no-audio                 Disable system audio reactivity
--list-audio-devices       Print detected loopback capture devices
--list-themes              Print available themes
--render-frame PATH        Render a deterministic GPU frame to PNG and exit
--size WIDTHxHEIGHT        Output dimensions for --render-frame
--time SECONDS             Simulation time for --render-frame
--audio-preset {silent,calm,peak,beat}
--retro-style {pixel,ascii_stipple,crt_soft,smooth}
```

## Keyboard Shortcuts (Windowed / Fullscreen)

- `S`: Open Settings
- `Space`: Pause / Resume
- `M`: Toggle Audio Reactivity
- `T`: Cycle Themes
- `R`: Trigger Aurora Surge & Shooting Star
- `Esc` / `F11`: Exit Fullscreen to Windowed

## Custom Theme JSON Format

Custom themes are stored in `%APPDATA%\AuroraEves\themes` (Windows) or `~/.config/aurora-eves/themes` (Linux) and can be imported/exported directly from the **Themes & Colors** tab.
