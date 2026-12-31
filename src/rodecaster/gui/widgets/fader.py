"""
RØDECaster Linux Companion - Channel Strip Fader Widget.
Custom vertical fader with dynamic channel color badges, vector Solo (Ear) & Mute (Speaker Slash)
icons, level readout, and selection support for the bottom inspector.
MIT License - PySide6 LGPLv3 core only.
"""

from __future__ import annotations

from typing import Optional
from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QMouseEvent
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from rodecaster.gui.icons import make_mute_icon, make_solo_icon
from rodecaster.gui.theme import (
    ACCENT_CYAN,
    ACCENT_GREEN,
    ACCENT_RED,
    BG_DARKEST,
    BG_HOVER,
    BG_INPUT,
    BG_PANEL,
    BORDER_FOCUS,
    BORDER_SUBTLE,
    TEXT_MUTED,
    TEXT_PRIMARY,
)


class ChannelStripWidget(QFrame):
    """
    Channel strip widget representing a physical or virtual fader channel.
    Displays dynamic channel color badge, level slider, percentage, and vector solo/mute buttons.
    """

    fader_changed = Signal(int, int)  # (channel_idx, level_0_to_127)
    mute_toggled = Signal(int, bool)   # (channel_idx, is_muted)
    solo_toggled = Signal(int, bool)   # (channel_idx, is_soloed)
    strip_selected = Signal(int)       # (channel_idx)

    def __init__(
        self,
        channel_idx: int,
        source_id: int,
        source_name: str,
        color_hex: str = "#00E5FF",
        is_physical: bool = True,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.channel_idx = channel_idx
        self.source_id = source_id
        self.source_name = source_name
        self.color_hex = color_hex
        self.is_physical = is_physical
        self.is_selected = False

        self._updating = False
        self.setFixedWidth(84)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        self._setup_ui()
        self._update_style()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 8, 6, 8)
        layout.setSpacing(6)
        layout.setAlignment(Qt.AlignmentFlag.AlignHCenter)

        # 1. Source Header Badge with custom channel color
        self.lbl_source = QLabel(self.source_name)
        self.lbl_source.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_source.setFixedHeight(22)
        self.lbl_source.setFont(QFont("Arial", 9, QFont.Weight.Bold))
        layout.addWidget(self.lbl_source)

        # Physical / Virtual subtitle tag
        tag_text = "PHYSICAL" if self.is_physical else "VIRTUAL"
        lbl_tag = QLabel(tag_text)
        lbl_tag.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl_tag.setStyleSheet(f"color: {TEXT_MUTED}; font-size: 8px; font-weight: 700; letter-spacing: 0.5px;")
        layout.addWidget(lbl_tag)

        # 2. Percentage Level Readout
        self.lbl_level = QLabel("0%")
        self.lbl_level.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_level.setStyleSheet(f"color: {TEXT_PRIMARY}; font-size: 11px; font-weight: 700;")
        layout.addWidget(self.lbl_level)

        # 3. Vertical Slider
        self.slider = QSlider(Qt.Orientation.Vertical)
        self.slider.setRange(0, 127)
        self.slider.setValue(0)
        self.slider.setTickPosition(QSlider.TickPosition.TicksBothSides)
        self.slider.setTickInterval(16)
        self.slider.setFixedHeight(180)
        self.slider.valueChanged.connect(self._on_slider_changed)
        layout.addWidget(self.slider, 1, Qt.AlignmentFlag.AlignHCenter)

        # 4. Solo (Ear) & Mute (Speaker Slash) Icon Buttons
        btn_box = QHBoxLayout()
        btn_box.setSpacing(4)

        # Solo Button with clean vector Ear icon
        self.btn_solo = QPushButton()
        self.btn_solo.setCheckable(True)
        self.btn_solo.setFixedSize(32, 28)
        self.btn_solo.setIconSize(QSize(18, 18))
        self.btn_solo.setIcon(
            make_solo_icon(QColor(TEXT_MUTED), QColor(BG_DARKEST))
        )
        self.btn_solo.setToolTip("Solo Channel (Cue / Ear Monitoring)")
        self.btn_solo.setStyleSheet(
            f"""
            QPushButton {{
                background-color: {BG_INPUT};
                border: 1px solid {BORDER_SUBTLE};
                border-radius: 4px;
            }}
            QPushButton:hover {{
                border-color: {ACCENT_GREEN};
            }}
            QPushButton:checked {{
                background-color: {ACCENT_GREEN};
                border: 1px solid {ACCENT_GREEN};
            }}
            """
        )
        self.btn_solo.toggled.connect(self._on_solo_toggled)
        btn_box.addWidget(self.btn_solo)

        # Mute Button with clean vector Speaker Slash icon
        self.btn_mute = QPushButton()
        self.btn_mute.setCheckable(True)
        self.btn_mute.setFixedSize(32, 28)
        self.btn_mute.setIconSize(QSize(18, 18))
        self.btn_mute.setIcon(
            make_mute_icon(QColor(TEXT_MUTED), QColor("#FFFFFF"))
        )
        self.btn_mute.setToolTip("Mute Channel (Mute Output)")
        self.btn_mute.setStyleSheet(
            f"""
            QPushButton {{
                background-color: {BG_INPUT};
                border: 1px solid {BORDER_SUBTLE};
                border-radius: 4px;
            }}
            QPushButton:hover {{
                border-color: {ACCENT_RED};
            }}
            QPushButton:checked {{
                background-color: {ACCENT_RED};
                border: 1px solid {ACCENT_RED};
            }}
            """
        )
        self.btn_mute.toggled.connect(self._on_mute_toggled)
        btn_box.addWidget(self.btn_mute)

        layout.addLayout(btn_box)

    def _update_style(self) -> None:
        border_col = BORDER_FOCUS if self.is_selected else BORDER_SUBTLE
        bg_col = BG_HOVER if self.is_selected else BG_PANEL

        self.setStyleSheet(
            f"""
            ChannelStripWidget {{
                background-color: {bg_col};
                border: 2px solid {border_col};
                border-radius: 8px;
            }}
            """
        )

        # Apply custom channel color to badge
        self.lbl_source.setStyleSheet(
            f"""
            background-color: {self.color_hex};
            color: #FFFFFF;
            border-radius: 4px;
            padding: 2px 4px;
            font-weight: 800;
            """
        )

        # Apply custom channel color groove to vertical slider
        self.slider.setStyleSheet(
            f"""
            QSlider::groove:vertical {{
                background: {BG_INPUT};
                width: 6px;
                border-radius: 3px;
            }}
            QSlider::sub-page:vertical {{
                background: {BG_INPUT};
                border-radius: 3px;
            }}
            QSlider::add-page:vertical {{
                background: {self.color_hex};
                border-radius: 3px;
            }}
            QSlider::handle:vertical {{
                background: #DCE0E8;
                border: 2px solid {self.color_hex};
                height: 20px;
                margin: 0 -8px;
                border-radius: 4px;
            }}
            QSlider::handle:vertical:hover {{
                background: #FFFFFF;
                border-color: #FFFFFF;
            }}
            """
        )

    def set_color(self, hex_color: str) -> None:
        if hex_color and self.color_hex != hex_color:
            self.color_hex = hex_color
            self._update_style()

    def set_selected(self, selected: bool) -> None:
        if self.is_selected != selected:
            self.is_selected = selected
            self._update_style()

    def set_level(self, level: int) -> None:
        clamped = max(0, min(127, int(level)))
        if self.slider.value() != clamped and not self.slider.isSliderDown():
            self._updating = True
            try:
                self.slider.setValue(clamped)
                pct = int(round((clamped / 127.0) * 100))
                self.lbl_level.setText(f"{pct}%")
            finally:
                self._updating = False

    def set_mute(self, muted: bool) -> None:
        if self.btn_mute.isChecked() != bool(muted):
            self.btn_mute.blockSignals(True)
            self.btn_mute.setChecked(bool(muted))
            self.btn_mute.blockSignals(False)

    def set_solo(self, soloed: bool) -> None:
        if self.btn_solo.isChecked() != bool(soloed):
            self.btn_solo.blockSignals(True)
            self.btn_solo.setChecked(bool(soloed))
            self.btn_solo.blockSignals(False)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        self.strip_selected.emit(self.channel_idx)
        super().mousePressEvent(event)

    def _on_slider_changed(self, value: int) -> None:
        pct = int(round((value / 127.0) * 100))
        self.lbl_level.setText(f"{pct}%")
        if not self._updating:
            self.fader_changed.emit(self.channel_idx, value)

    def _on_solo_toggled(self, checked: bool) -> None:
        self.solo_toggled.emit(self.channel_idx, checked)

    def _on_mute_toggled(self, checked: bool) -> None:
        self.mute_toggled.emit(self.channel_idx, checked)
