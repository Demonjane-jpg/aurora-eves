"""CLI and GUI entry point for AuroraEves."""

from __future__ import annotations

import argparse
from pathlib import Path
import signal
import sys

from aurora_eves.audio.capture import create_audio_backend
from aurora_eves.config.settings import AppSettings, load_settings
from aurora_eves.config.themes import ThemeManager
from aurora_eves.platform import create_platform_backend


def _parse_size(size_str: str) -> tuple[int, int]:
    parts = size_str.lower().replace("×", "x").split("x")
    if len(parts) != 2:
        raise argparse.ArgumentTypeError(f"Invalid size '{size_str}'; expected WIDTHxHEIGHT (e.g. 1920x1080).")
    try:
        w, h = int(parts[0]), int(parts[1])
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"Invalid size '{size_str}'.") from exc
    if w < 64 or h < 64:
        raise argparse.ArgumentTypeError("Render dimensions must be at least 64x64.")
    return w, h


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="aurora-eves",
        description="AuroraEves — Cross-platform GPU-accelerated audio-reactive northern lights wallpaper",
    )
    parser.add_argument(
        "--mode",
        choices=("wallpaper", "fullscreen", "windowed"),
        help="Presentation mode override",
    )
    parser.add_argument("--settings", action="store_true", help="Open settings window on startup")
    parser.add_argument("--tray", action="store_true", help="Start minimized to system tray")
    parser.add_argument("--theme", type=str, help="Apply built-in or custom theme ID")
    parser.add_argument("--fps", type=int, help="Override frame rate limit (15..240)")
    parser.add_argument(
        "--monitor",
        choices=("all", "primary", "span", "selected"),
        help="Override monitor layout mode",
    )
    parser.add_argument("--no-audio", action="store_true", help="Disable system audio reactivity")
    parser.add_argument("--list-audio-devices", action="store_true", help="List detected loopback audio devices and exit")
    parser.add_argument("--list-themes", action="store_true", help="List available themes and exit")

    # Headless GPU frame export (for visual verification & thumbnails)
    parser.add_argument("--render-frame", type=Path, help="Render a single deterministic GPU frame to PNG and exit")
    parser.add_argument("--size", type=_parse_size, default=(1920, 1080), help="Render size WIDTHxHEIGHT (default 1920x1080)")
    parser.add_argument("--time", type=float, default=4.0, help="Simulation timestamp in seconds for --render-frame")
    parser.add_argument(
        "--audio-preset",
        choices=("silent", "calm", "peak", "beat"),
        default="silent",
        help="Synthetic audio metrics preset for --render-frame",
    )
    parser.add_argument(
        "--retro-style",
        choices=("pixel", "ascii_stipple", "crt_soft", "smooth"),
        help="Override retro aesthetic style",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.list_themes:
        tm = ThemeManager()
        for t in tm.list_themes():
            tag = "built-in" if t.builtin else "custom"
            print(f"{t.id:20s} [{tag}] - {t.name}")
        return 0

    if args.list_audio_devices:
        backend = create_audio_backend()
        print(f"Audio backend: {backend.name}")
        devices = backend.list_devices()
        if not devices:
            print("No loopback devices found.")
        else:
            for d in devices:
                def_tag = " *DEFAULT*" if d.is_default else ""
                print(f"  {d.id:14s} | {d.sample_rate} Hz | {d.channels}ch | {d.name}{def_tag}")
        return 0

    settings = load_settings()
    tm = ThemeManager()
    if args.theme:
        theme = tm.get_theme(args.theme)
        if theme is None:
            print(f"Warning: unknown theme '{args.theme}', keeping '{settings.display.active_theme}'.", file=sys.stderr)
        else:
            tm.apply_theme(theme, settings)

    if args.mode:
        settings.display.mode = args.mode
    if args.fps is not None:
        settings.display.fps_limit = args.fps
    if args.monitor:
        settings.display.monitor_mode = args.monitor
    if args.no_audio:
        settings.audio.enabled = False
    if args.retro_style:
        settings.visual.retro_style = args.retro_style
    settings.validate()

    # Headless GPU frame export mode
    if args.render_frame is not None:
        from aurora_eves.render.headless import render_frame_to_png

        w, h = args.size
        out_path = render_frame_to_png(
            output_path=args.render_frame,
            width=w,
            height=h,
            time_sec=args.time,
            settings=settings,
            audio_preset=args.audio_preset,
        )
        print(f"Rendered {w}x{h} frame at t={args.time:.2f}s ({args.audio_preset}) -> {out_path}")
        return 0

    # Initialize platform DPI awareness BEFORE constructing QApplication
    platform_backend = create_platform_backend()
    platform_backend.init_process_dpi()

    from PySide6.QtCore import QTimer
    from PySide6.QtGui import QSurfaceFormat
    from PySide6.QtWidgets import QApplication

    fmt = QSurfaceFormat()
    fmt.setVersion(3, 3)
    fmt.setProfile(QSurfaceFormat.OpenGLContextProfile.CoreProfile)
    fmt.setSwapBehavior(QSurfaceFormat.SwapBehavior.DoubleBuffer)
    fmt.setSwapInterval(0)
    QSurfaceFormat.setDefaultFormat(fmt)

    qt_app = QApplication(sys.argv if argv is None else ["aurora-eves", *argv])
    qt_app.setApplicationName("AuroraEves")
    qt_app.setQuitOnLastWindowClosed(False)

    from aurora_eves.app import AuroraApp

    # Single-instance check: focus running instance settings instead of spawning duplicate wallpaper
    if AuroraApp.notify_existing_instance("SHOW_SETTINGS"):
        return 0

    # Open the graphical Settings window by default on launch unless --tray is explicitly passed
    open_settings = not bool(args.tray)
    if args.settings:
        open_settings = True

    controller = AuroraApp(
        qt_app=qt_app,
        platform_backend=platform_backend,
        settings=settings,
        open_settings=open_settings,
    )

    # Allow clean Ctrl+C shutdown from terminal
    def _handle_sigint(_sig, _frame) -> None:
        controller.shutdown_and_quit()

    try:
        signal.signal(signal.SIGINT, _handle_sigint)
    except Exception:
        pass

    # Periodic empty tick allows Python signal handlers to fire under Qt event loop
    sig_timer = QTimer()
    sig_timer.start(250)
    sig_timer.timeout.connect(lambda: None)

    return qt_app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
