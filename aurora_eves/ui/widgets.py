"""Custom reusable widgets for the AuroraEves settings UI."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, Qt, Signal
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPaintEvent
from PySide6.QtWidgets import (
    QColorDialog,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from aurora_eves.audio.analyzer import AudioMetrics
from aurora_eves.config.settings import ThemeColors, normalize_hex_color
from aurora_eves.config.themes import Theme


class NoWheelSlider(QSlider):
    """QSlider that ignores mouse-wheel events so scrolling moves the page instead of sliders."""

    def __init__(self, orientation: Qt.Orientation, parent: QWidget | None = None) -> None:
        super().__init__(orientation, parent)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def wheelEvent(self, event) -> None:
        event.ignore()


class NoWheelComboBox(QComboBox):
    """QComboBox that ignores mouse-wheel events so scrolling never flips dropdowns accidentally."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def wheelEvent(self, event) -> None:
        event.ignore()


class IgnoreWheelFilter(QObject):
    """Event filter that blocks mouse-wheel interaction on widgets like QTabBar."""

    def eventFilter(self, obj, event) -> bool:
        if event.type() == QEvent.Type.Wheel:
            event.ignore()
            return True
        return super().eventFilter(obj, event)


class LabeledSlider(QWidget):
    """Horizontal float/int slider with live numeric readout and double-click reset."""

    valueChanged = Signal(float)

    def __init__(
        self,
        label: str,
        minimum: float,
        maximum: float,
        step: float,
        default: float,
        decimals: int = 2,
        suffix: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._min = float(minimum)
        self._max = float(maximum)
        self._step = max(1e-4, float(step))
        self._default = float(default)
        self._decimals = int(decimals)
        self._suffix = suffix
        self._steps_count = max(1, int(round((self._max - self._min) / self._step)))

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 2, 0, 2)
        layout.setSpacing(10)

        self._title = QLabel(label)
        self._title.setMinimumWidth(165)

        self._slider = NoWheelSlider(Qt.Orientation.Horizontal)
        self._slider.setRange(0, self._steps_count)
        self._slider.valueChanged.connect(self._on_int_changed)
        self._slider.installEventFilter(self)

        self._readout = QLabel()
        self._readout.setMinimumWidth(62)
        self._readout.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        layout.addWidget(self._title)
        layout.addWidget(self._slider, stretch=1)
        layout.addWidget(self._readout)

        self.set_value(default, emit=False)

    def eventFilter(self, obj, event) -> bool:
        if obj is self._slider and event.type() == event.Type.MouseButtonDblClick:
            self.set_value(self._default, emit=True)
            return True
        return super().eventFilter(obj, event)

    def _format_val(self, val: float) -> str:
        if self._decimals == 0:
            return f"{int(round(val))}{self._suffix}"
        return f"{val:.{self._decimals}f}{self._suffix}"

    def value(self) -> float:
        idx = self._slider.value()
        return min(self._max, max(self._min, self._min + idx * self._step))

    def set_value(self, val: float, emit: bool = False) -> None:
        clamped = min(self._max, max(self._min, float(val)))
        idx = int(round((clamped - self._min) / self._step))
        if not emit:
            self._slider.blockSignals(True)
        self._slider.setValue(idx)
        self._readout.setText(self._format_val(clamped))
        if not emit:
            self._slider.blockSignals(False)

    def _on_int_changed(self, _idx: int) -> None:
        val = self.value()
        self._readout.setText(self._format_val(val))
        self.valueChanged.emit(val)


class ColorSwatchButton(QWidget):
    """Label + interactive hex color swatch opening QColorDialog."""

    colorChanged = Signal(str)

    def __init__(self, label: str, initial_hex: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._hex = normalize_hex_color(initial_hex, "#ffffff")

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 2, 0, 2)
        layout.setSpacing(8)

        self._label = QLabel(label)
        self._btn = QPushButton(self._hex.upper())
        self._btn.setMinimumWidth(98)
        self._btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn.clicked.connect(self._pick_color)

        layout.addWidget(self._label, stretch=1)
        layout.addWidget(self._btn)
        self._apply_swatch_style()

    def color_hex(self) -> str:
        return self._hex

    def set_color_hex(self, hex_str: str, emit: bool = False) -> None:
        self._hex = normalize_hex_color(hex_str, self._hex)
        self._btn.setText(self._hex.upper())
        self._apply_swatch_style()
        if emit:
            self.colorChanged.emit(self._hex)

    def _apply_swatch_style(self) -> None:
        c = QColor(self._hex)
        luma = 0.299 * c.red() + 0.587 * c.green() + 0.114 * c.blue()
        text_col = "#06101c" if luma > 140 else "#f0f7ff"
        self._btn.setStyleSheet(
            f"QPushButton {{ background-color: {self._hex}; color: {text_col}; "
            f"border: 1px solid #35507d; border-radius: 6px; padding: 4px 10px; font-weight: 700; }}"
            f"QPushButton:hover {{ border-color: #ffffff; }}"
        )

    def _pick_color(self) -> None:
        chosen = QColorDialog.getColor(QColor(self._hex), self, f"Choose {self._label.text()}")
        if chosen.isValid():
            self.set_color_hex(chosen.name(QColor.NameFormat.HexRgb), emit=True)


class AuroraGradientBar(QWidget):
    """Live horizontal gradient preview of the active aurora & sky palette."""

    def __init__(self, colors: ThemeColors | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._colors = colors or ThemeColors()
        self.setMinimumHeight(26)
        self.setMaximumHeight(28)

    def set_colors(self, colors: ThemeColors) -> None:
        self._colors = colors
        self.update()

    def paintEvent(self, _event: QPaintEvent) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = self.rect().adjusted(1, 1, -1, -1)
        grad = QLinearGradient(r.left(), r.top(), r.right(), r.top())
        grad.setColorAt(0.00, QColor(self._colors.sky_zenith))
        grad.setColorAt(0.18, QColor(self._colors.aurora_hem))
        grad.setColorAt(0.36, QColor(self._colors.aurora_hem_alt))
        grad.setColorAt(0.52, QColor(self._colors.aurora_body))
        grad.setColorAt(0.70, QColor(self._colors.aurora_violet))
        grad.setColorAt(0.86, QColor(self._colors.aurora_crimson))
        grad.setColorAt(1.00, QColor(self._colors.water_shallow))
        p.setBrush(grad)
        p.setPen(QColor("#243d63"))
        p.drawRoundedRect(r, 6, 6)
        p.end()


class AudioMeterWidget(QWidget):
    """Live animated band meters for Bass, Mids, Treble, Beat, and Ambient/Active presence."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._metrics = AudioMetrics()
        self.setMinimumHeight(112)

    def update_metrics(self, metrics: AudioMetrics) -> None:
        self._metrics = metrics
        self.update()

    def paintEvent(self, _event: QPaintEvent) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w = self.width()
        h = self.height()

        p.setBrush(QColor("#0d1628"))
        p.setPen(QColor("#1d3050"))
        p.drawRoundedRect(0, 0, w - 1, h - 1, 7, 7)

        bars = [
            ("Bass", self._metrics.bass, "#1ef2cf", "#24e8ff"),
            ("Mids", self._metrics.mids, "#18d8a8", "#a976f5"),
            ("Treble", self._metrics.treble, "#a976f5", "#d64286"),
            ("Beat", self._metrics.beat, "#4da6ff", "#ff88d1"),
            ("Presence", self._metrics.presence, "#38d9f5", "#e8ffff"),
        ]

        row_h = max(14, (h - 24) // len(bars))
        left_pad = 72
        right_pad = 58
        bar_w = max(20, w - left_pad - right_pad)

        for idx, (name, val, c0, c1) in enumerate(bars):
            y = 10 + idx * row_h
            p.setPen(QColor("#a8c2e0"))
            p.drawText(10, y, left_pad - 12, row_h, Qt.AlignmentFlag.AlignVCenter, name)

            track_y = y + (row_h - 8) // 2
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#172742"))
            p.drawRoundedRect(left_pad, track_y, bar_w, 8, 4, 4)

            fill_w = int(round(bar_w * max(0.0, min(1.0, val))))
            if fill_w > 0:
                grad = QLinearGradient(left_pad, track_y, left_pad + bar_w, track_y)
                grad.setColorAt(0.0, QColor(c0))
                grad.setColorAt(1.0, QColor(c1))
                p.setBrush(grad)
                p.drawRoundedRect(left_pad, track_y, fill_w, 8, 4, 4)

            p.setPen(QColor("#8aa6c9"))
            p.drawText(
                left_pad + bar_w + 6,
                y,
                right_pad - 10,
                row_h,
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight,
                f"{int(round(val * 100)):3d}%",
            )
        p.end()


class ThemeCard(QFrame):
    """Clickable theme preset card displaying gradient strip, title, and tag."""

    clicked = Signal(str)

    def __init__(self, theme: Theme, active: bool = False, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.theme_id = theme.id
        self._active = active
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 9, 10, 9)
        layout.setSpacing(6)

        bar = AuroraGradientBar(theme.colors)
        bar.setMaximumHeight(16)
        bar.setMinimumHeight(16)

        title = QLabel(theme.name + ("" if theme.builtin else " ★"))
        title.setStyleSheet("font-weight: 700; color: #e8f3ff;")

        desc = QLabel(theme.description or ("Built-in preset" if theme.builtin else "Custom theme"))
        desc.setWordWrap(True)
        desc.setObjectName("MutedLabel")

        layout.addWidget(bar)
        layout.addWidget(title)
        layout.addWidget(desc)

        self.set_active(active)

    def set_active(self, active: bool) -> None:
        self._active = active
        border = "#1ef2cf" if active else "#1f3252"
        bg = "#152845" if active else "#101b2f"
        self.setStyleSheet(
            f"ThemeCard {{ background-color: {bg}; border: 2px solid {border}; border-radius: 8px; }}"
            f"ThemeCard:hover {{ border-color: #38d9f5; }}"
        )

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.theme_id)
        super().mousePressEvent(event)
