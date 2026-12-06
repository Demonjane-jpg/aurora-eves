"""Procedural Arctic northern lights QIcon generator (no external image assets needed)."""

from __future__ import annotations

import math

from pathlib import Path

from PySide6.QtCore import QBuffer, QIODevice, Qt
from PySide6.QtGui import QColor, QIcon, QLinearGradient, QPainter, QPainterPath, QPixmap


def _render_icon_pixmap(size: int) -> QPixmap:
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    # Rounded badge background with deep Arctic sky gradient
    radius = size * 0.22
    clip_path = QPainterPath()
    clip_path.addRoundedRect(0, 0, size, size, radius, radius)
    p.setClipPath(clip_path)

    sky_grad = QLinearGradient(0, 0, 0, size)
    sky_grad.setColorAt(0.0, QColor("#04123a"))
    sky_grad.setColorAt(0.56, QColor("#0e2d52"))
    sky_grad.setColorAt(0.58, QColor("#050c1a"))
    sky_grad.setColorAt(1.0, QColor("#041126"))
    p.fillRect(0, 0, size, size, sky_grad)

    # Stylized flowing aurora curtain ribbons
    aurora_grad = QLinearGradient(0, size * 0.10, 0, size * 0.56)
    aurora_grad.setColorAt(0.0, QColor(214, 66, 134, 40))
    aurora_grad.setColorAt(0.35, QColor(169, 118, 245, 165))
    aurora_grad.setColorAt(0.75, QColor(30, 242, 207, 235))
    aurora_grad.setColorAt(1.0, QColor(36, 232, 255, 255))

    ribbon = QPainterPath()
    ribbon.moveTo(0, size * 0.50)
    steps = 16
    for i in range(steps + 1):
        u = i / steps
        x = u * size
        y = size * (0.38 - 0.14 * math.sin(u * math.pi * 1.4) + 0.04 * math.cos(u * math.pi * 3.0))
        ribbon.lineTo(x, y)
    for i in range(steps, -1, -1):
        u = i / steps
        x = u * size
        y = size * (0.20 - 0.08 * math.sin(u * math.pi * 1.6))
        ribbon.lineTo(x, y)
    ribbon.closeSubpath()
    p.fillPath(ribbon, aurora_grad)

    # Water reflection glow bands
    refl_grad = QLinearGradient(0, size * 0.62, 0, size)
    refl_grad.setColorAt(0.0, QColor(30, 242, 207, 135))
    refl_grad.setColorAt(0.55, QColor(36, 180, 220, 80))
    refl_grad.setColorAt(1.0, QColor(4, 17, 38, 20))
    p.fillRect(int(size * 0.12), int(size * 0.62), int(size * 0.76), int(size * 0.36), refl_grad)

    # Pine silhouette bar at horizon
    p.fillRect(0, int(size * 0.55), size, max(2, int(size * 0.055)), QColor("#050c1a"))

    # Crisp subtle border
    p.setClipping(False)
    p.setPen(QColor(56, 217, 245, 90))
    p.drawRoundedRect(1, 1, size - 2, size - 2, radius, radius)
    p.end()
    return pm


def create_aurora_icon() -> QIcon:
    """Create a multi-resolution QIcon for window titlebar and system tray."""
    icon = QIcon()
    for sz in (32, 64, 128, 256):
        icon.addPixmap(_render_icon_pixmap(sz))
    return icon


def save_aurora_ico(dest_path: Path) -> Path:
    """Render and save a multi-resolution Windows .ico file for desktop/Start Menu shortcuts."""
    import io

    from PIL import Image

    dest_path.parent.mkdir(parents=True, exist_ok=True)
    pm = _render_icon_pixmap(256)
    buf = QBuffer()
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    pm.save(buf, "PNG")
    img = Image.open(io.BytesIO(bytes(buf.data()))).convert("RGBA")
    img.save(dest_path, format="ICO", sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    return dest_path
