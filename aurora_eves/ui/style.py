"""Dark Arctic Qt stylesheet for the AuroraEves settings interface."""

ARCTIC_STYLESHEET = """
QMainWindow, QDialog, QWidget#RootPanel {
    background-color: #0b1322;
    color: #dce9f8;
    font-family: "Segoe UI", "Inter", "Noto Sans", sans-serif;
    font-size: 10pt;
}

QTabWidget::pane {
    border: 1px solid #1b2b47;
    background-color: #0f192d;
    border-radius: 8px;
    top: -1px;
}

QTabBar::tab {
    background-color: #0b1322;
    color: #89a5c7;
    border: 1px solid #17253f;
    border-bottom: none;
    padding: 8px 16px;
    margin-right: 4px;
    border-top-left-radius: 7px;
    border-top-right-radius: 7px;
    font-weight: 600;
}

QTabBar::tab:selected {
    background-color: #0f192d;
    color: #1ef2cf;
    border-color: #1b2b47;
}

QTabBar::tab:hover:!selected {
    color: #dce9f8;
    background-color: #111d33;
}

QGroupBox {
    background-color: #111c30;
    border: 1px solid #1b2b47;
    border-radius: 8px;
    margin-top: 12px;
    padding: 14px 12px 10px 12px;
    font-weight: 600;
    color: #79d8f5;
}

QGroupBox::title {
    subcontrol-origin: margin;
    subcontrol-position: top left;
    left: 12px;
    padding: 0 6px;
    background-color: #0f192d;
    border-radius: 4px;
}

QScrollArea {
    border: none;
    background: transparent;
}

QScrollArea > QWidget > QWidget {
    background: transparent;
}

QLabel {
    color: #cfe0f5;
    background: transparent;
}

QLabel#MutedLabel {
    color: #7f98b8;
    font-size: 9pt;
}

QLabel#StatusBadge {
    background-color: #13233d;
    border: 1px solid #20375d;
    border-radius: 6px;
    padding: 6px 10px;
    color: #8fe8dd;
    font-size: 9pt;
}

QPushButton {
    background-color: #162642;
    color: #dce9f8;
    border: 1px solid #233b63;
    border-radius: 6px;
    padding: 6px 13px;
    font-weight: 600;
}

QPushButton:hover {
    background-color: #1c3154;
    border-color: #38d9f5;
}

QPushButton:pressed {
    background-color: #112038;
}

QPushButton#AccentButton {
    background-color: #103d47;
    border: 1px solid #1ef2cf;
    color: #dffef9;
}

QPushButton#AccentButton:hover {
    background-color: #14505d;
}

QPushButton#DangerButton {
    background-color: #38182b;
    border: 1px solid #8a3562;
    color: #ffd7ea;
}

QPushButton#DangerButton:hover {
    background-color: #4d203a;
    border-color: #d64286;
}

QComboBox, QLineEdit, QSpinBox {
    background-color: #0d1628;
    color: #e4effc;
    border: 1px solid #223659;
    border-radius: 6px;
    padding: 5px 9px;
    min-height: 22px;
}

QComboBox:hover, QLineEdit:hover, QSpinBox:hover {
    border-color: #38d9f5;
}

QComboBox QAbstractItemView {
    background-color: #0f1a2e;
    color: #e4effc;
    selection-background-color: #193b56;
    border: 1px solid #253d66;
}

QCheckBox {
    spacing: 8px;
    color: #d6e4f5;
    background: transparent;
}

QCheckBox::indicator {
    width: 17px;
    height: 17px;
    border-radius: 4px;
    border: 1px solid #2b4570;
    background-color: #0d1628;
}

QCheckBox::indicator:checked {
    background-color: #1ef2cf;
    border-color: #1ef2cf;
}

QSlider::groove:horizontal {
    height: 6px;
    background: #172742;
    border-radius: 3px;
}

QSlider::sub-page:horizontal {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #18d8a8, stop:1 #38d9f5);
    border-radius: 3px;
}

QSlider::handle:horizontal {
    background: #e8ffff;
    border: 2px solid #1ef2cf;
    width: 14px;
    height: 14px;
    margin: -5px 0;
    border-radius: 8px;
}

QSlider::handle:horizontal:hover {
    background: #ffffff;
    border-color: #a976f5;
}

QScrollBar:vertical {
    background: #0b1322;
    width: 9px;
    border-radius: 4px;
}

QScrollBar::handle:vertical {
    background: #23385c;
    border-radius: 4px;
    min-height: 24px;
}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}
"""
