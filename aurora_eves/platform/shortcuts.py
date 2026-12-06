"""Cross-platform no-console shortcut creation for Windows (.lnk) and Linux (.desktop)."""

from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys

from aurora_eves.ui.icons import save_aurora_ico


def get_project_root() -> Path:
    return Path(__file__).resolve().parents[2]


def ensure_icon_file() -> Path:
    """Ensure the AuroraEves .ico file exists and return its path."""
    icon_path = get_project_root() / "aurora_eves" / "assets" / "aurora_eves.ico"
    if not icon_path.exists():
        save_aurora_ico(icon_path)
    return icon_path


def create_windows_shortcut(
    lnk_path: Path,
    args: str = "-m aurora_eves --settings",
    icon_path: Path | None = None,
) -> Path:
    """Create a Windows .lnk shortcut launching AuroraEves via pythonw.exe (no terminal window)."""
    exe = Path(sys.executable)
    pythonw = exe.with_name("pythonw.exe")
    target = str(pythonw if pythonw.exists() else exe)
    workdir = str(get_project_root())
    ico = str(icon_path or ensure_icon_file())
    lnk_path.parent.mkdir(parents=True, exist_ok=True)

    def _ps_quote(s: str) -> str:
        return "'" + s.replace("'", "''") + "'"

    ps_script = (
        "$ws = New-Object -ComObject WScript.Shell; "
        f"$s = $ws.CreateShortcut({_ps_quote(str(lnk_path))}); "
        f"$s.TargetPath = {_ps_quote(target)}; "
        f"$s.Arguments = {_ps_quote(args)}; "
        f"$s.WorkingDirectory = {_ps_quote(workdir)}; "
        "$s.Description = 'AuroraEves Audio-Reactive Live Wallpaper'; "
        f"$s.IconLocation = {_ps_quote(ico + ',0')}; "
        "$s.Save()"
    )
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    subprocess.check_call(
        ["powershell.exe", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps_script],
        creationflags=creationflags,
    )
    return lnk_path


def install_user_shortcuts() -> list[Path]:
    """Install Desktop and Start Menu / Application Launcher shortcuts for the current user."""
    created: list[Path] = []
    if sys.platform == "win32":
        icon_path = ensure_icon_file()
        desktop = Path.home() / "Desktop"
        if desktop.exists():
            created.append(create_windows_shortcut(desktop / "AuroraEves.lnk", icon_path=icon_path))
        appdata = os.environ.get("APPDATA")
        if appdata:
            start_menu = Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs"
            if start_menu.exists():
                created.append(create_windows_shortcut(start_menu / "AuroraEves.lnk", icon_path=icon_path))
        return created

    # Linux XDG application & Desktop .desktop files
    apps_dir = Path(os.environ.get("XDG_DATA_HOME") or (Path.home() / ".local" / "share")) / "applications"
    entry = (
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Name=AuroraEves\n"
        "Comment=Audio-reactive northern lights live wallpaper\n"
        f'Exec="{sys.executable}" -m aurora_eves --settings\n'
        "Terminal=false\n"
        "Categories=Utility;AudioVideo;\n"
    )
    apps_dir.mkdir(parents=True, exist_ok=True)
    app_file = apps_dir / "aurora-eves.desktop"
    app_file.write_text(entry, encoding="utf-8")
    created.append(app_file)

    desktop = Path.home() / "Desktop"
    if desktop.exists():
        desk_file = desktop / "AuroraEves.desktop"
        desk_file.write_text(entry, encoding="utf-8")
        try:
            desk_file.chmod(0o755)
        except OSError:
            pass
        created.append(desk_file)
    return created
