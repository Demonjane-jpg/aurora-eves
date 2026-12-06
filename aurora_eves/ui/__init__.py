"""UI components: settings window, system tray, custom widgets, and icon."""

from aurora_eves.ui.icons import create_aurora_icon
from aurora_eves.ui.settings_window import SettingsWindow
from aurora_eves.ui.tray import TrayController

__all__ = ["SettingsWindow", "TrayController", "create_aurora_icon"]
