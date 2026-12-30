"""
RØDECaster Linux Companion - Studio Theme & Styles.
Dark matte audio hardware aesthetic using strictly LGPLv3 QtCore/QtGui/QtWidgets.
MIT License.
"""

from __future__ import annotations

# Color Palette
BG_DARKEST = "#101216"     # Deepest window background
BG_PANEL = "#181B20"       # Channel strip / panel background
BG_SURFACE = "#22262E"     # Card / button surface
BG_INPUT = "#14161B"       # Text input / recessed wells
BG_HOVER = "#2D333D"       # Hover states
BG_ACTIVE = "#383E4A"      # Pressed states

BORDER_SUBTLE = "#2A2E38"  # Subtle borders
BORDER_FOCUS = "#00B4D8"   # Focus / highlight border

TEXT_PRIMARY = "#FFFFFF"   # High contrast headers and values
TEXT_SECONDARY = "#A0A8B5" # Labels and secondary text
TEXT_MUTED = "#606875"     # Disabled or hints

# Studio Accent Colors
ACCENT_CYAN = "#00E5FF"
ACCENT_GREEN = "#00E64D"
ACCENT_RED = "#FF2A2A"
ACCENT_YELLOW = "#FFD700"
ACCENT_ORANGE = "#FF7A00"

STUDIO_STYLESHEET = f"""
QMainWindow, QDialog {{
    background-color: {BG_DARKEST};
    color: {TEXT_PRIMARY};
}}

QWidget {{
    font-family: 'Inter', 'Segoe UI', 'DejaVu Sans', sans-serif;
    font-size: 13px;
    color: {TEXT_PRIMARY};
}}

QTabWidget::pane {{
    border: 1px solid {BORDER_SUBTLE};
    background-color: {BG_PANEL};
    border-radius: 6px;
    top: -1px;
}}

QTabBar::tab {{
    background-color: {BG_DARKEST};
    color: {TEXT_SECONDARY};
    padding: 10px 24px;
    margin-right: 4px;
    border-top-left-radius: 6px;
    border-top-right-radius: 6px;
    border: 1px solid {BORDER_SUBTLE};
    border-bottom: none;
    font-weight: 600;
}}

QTabBar::tab:selected {{
    background-color: {BG_PANEL};
    color: {TEXT_PRIMARY};
    border-top: 2px solid {ACCENT_CYAN};
}}

QTabBar::tab:hover:!selected {{
    background-color: {BG_SURFACE};
    color: {TEXT_PRIMARY};
}}

QGroupBox {{
    background-color: {BG_PANEL};
    border: 1px solid {BORDER_SUBTLE};
    border-radius: 8px;
    margin-top: 24px;
    padding-top: 18px;
    font-weight: bold;
}}

QGroupBox::title {{
    subcontrol-origin: margin;
    subcontrol-position: top left;
    padding: 2px 10px;
    color: {ACCENT_CYAN};
    font-size: 13px;
    letter-spacing: 0.5px;
}}

QPushButton {{
    background-color: {BG_SURFACE};
    color: {TEXT_PRIMARY};
    border: 1px solid {BORDER_SUBTLE};
    border-radius: 6px;
    padding: 8px 16px;
    font-weight: 600;
}}

QPushButton:hover {{
    background-color: {BG_HOVER};
    border-color: {BORDER_FOCUS};
}}

QPushButton:pressed {{
    background-color: {BG_ACTIVE};
}}

QPushButton:disabled {{
    background-color: {BG_DARKEST};
    color: {TEXT_MUTED};
    border-color: {BORDER_SUBTLE};
}}

QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {{
    background-color: {BG_INPUT};
    color: {TEXT_PRIMARY};
    border: 1px solid {BORDER_SUBTLE};
    border-radius: 6px;
    padding: 6px 10px;
    selection-background-color: {ACCENT_CYAN};
    selection-color: {BG_DARKEST};
}}

QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {{
    border-color: {BORDER_FOCUS};
}}

QComboBox::drop-down {{
    border: none;
    width: 24px;
}}

QComboBox QAbstractItemView {{
    background-color: {BG_PANEL};
    border: 1px solid {BORDER_SUBTLE};
    color: {TEXT_PRIMARY};
    selection-background-color: {BG_HOVER};
    selection-color: {ACCENT_CYAN};
}}

QSlider::groove:vertical {{
    background: {BG_INPUT};
    width: 8px;
    border-radius: 4px;
    border: 1px solid {BORDER_SUBTLE};
}}

QSlider::handle:vertical {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #4E5666, stop:1 #2E333D);
    border: 1px solid #758199;
    height: 28px;
    margin: 0 -10px;
    border-radius: 4px;
}}

QSlider::handle:vertical:hover {{
    border: 1px solid {ACCENT_CYAN};
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #5E677B, stop:1 #3B424F);
}}

QSlider::groove:horizontal {{
    background: {BG_INPUT};
    height: 6px;
    border-radius: 3px;
    border: 1px solid {BORDER_SUBTLE};
}}

QSlider::handle:horizontal {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #5E677B, stop:1 #3B424F);
    border: 1px solid #758199;
    width: 20px;
    margin: -7px 0;
    border-radius: 4px;
}}

QSlider::handle:horizontal:hover {{
    border-color: {ACCENT_CYAN};
}}

QScrollBar:vertical {{
    background: {BG_DARKEST};
    width: 10px;
    margin: 0;
    border-radius: 5px;
}}

QScrollBar::handle:vertical {{
    background: {BG_SURFACE};
    min-height: 24px;
    border-radius: 5px;
}}

QScrollBar::handle:vertical:hover {{
    background: {BG_HOVER};
}}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0;
}}

QScrollBar:horizontal {{
    background: {BG_DARKEST};
    height: 12px;
    margin: 2px 0;
    border-radius: 6px;
}}

QScrollBar::handle:horizontal {{
    background: {BG_SURFACE};
    min-width: 36px;
    border-radius: 5px;
    border: 1px solid {BORDER_SUBTLE};
}}

QScrollBar::handle:horizontal:hover {{
    background: {BG_HOVER};
    border-color: {ACCENT_CYAN};
}}

QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
    width: 0;
}}

QTreeWidget {{
    background-color: {BG_INPUT};
    border: 1px solid {BORDER_SUBTLE};
    border-radius: 6px;
    color: {TEXT_PRIMARY};
    padding: 6px;
}}

QTreeWidget::item:hover {{
    background-color: {BG_HOVER};
}}

QTreeWidget::item:selected {{
    background-color: {BG_SURFACE};
    color: {ACCENT_CYAN};
}}

QHeaderView::section {{
    background-color: {BG_PANEL};
    color: {TEXT_SECONDARY};
    padding: 6px;
    border: 1px solid {BORDER_SUBTLE};
    font-weight: bold;
}}
"""
