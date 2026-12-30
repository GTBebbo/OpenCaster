"""
RØDECaster Linux Companion - SMART Pad Button Component.
Large square tactile silicone pad widget with illuminated RGB LED borders,
progress animations, single-click triggering, per-pad Edit icon button,
and one-click creation on empty pad slots.
MIT License - PySide6 LGPLv3 core only.
"""

from __future__ import annotations

from typing import Optional
from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QMouseEvent,
    QPaintEvent,
    QPainter,
    QPen,
)
from PySide6.QtWidgets import QPushButton, QSizePolicy, QWidget

from rodecaster.core.schema import PAD_COLOR_PALETTE
from rodecaster.gui.icons import make_edit_icon
from rodecaster.gui.theme import (
    ACCENT_CYAN,
    BG_DARKEST,
    BG_HOVER,
    BG_INPUT,
    BG_SURFACE,
    BORDER_FOCUS,
    BORDER_SUBTLE,
    TEXT_MUTED,
    TEXT_PRIMARY,
)


class SmartPadButton(QWidget):
    """
    Large square SMART Pad widget with illuminated LED glow, playback progress ring,
    instant single-click playback trigger, a per-pad edit button, and click-to-create on empty slots.
    """

    pad_triggered = Signal(int)              # (pad_idx)
    pad_selected = Signal(int, int)          # (pad_idx, slot_in_bank)
    pad_create_requested = Signal(int, int)  # (pad_idx, slot_in_bank)

    def __init__(
        self,
        slot_in_bank: int,
        pad_idx: int,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.slot_in_bank = slot_in_bank
        self.pad_idx = pad_idx

        self.pad_name = f"Pad #{slot_in_bank + 1}"
        self.pad_type = 1
        self.color_index = 0
        self.is_active = False
        self.progress = 0.0
        self.play_mode = 0
        self.gain_db = 0.0
        self.is_selected = False
        self.is_occupied = False
        self._is_pressed = False

        # Strictly enforce 160x160 fixed dimensions so pads never compress or overlap
        self.setFixedSize(160, 160)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        self._setup_ui()

    def _setup_ui(self) -> None:
        # Dedicated Edit Icon Button placed in the top-right corner
        self.btn_edit = QPushButton(self)
        self.btn_edit.setFixedSize(26, 26)
        self.btn_edit.setIcon(make_edit_icon(QColor(TEXT_MUTED), size=18))
        self.btn_edit.setIconSize(QSize(14, 14))
        self.btn_edit.setToolTip(f"Edit SMART Pad #{self.slot_in_bank + 1}")
        self.btn_edit.setStyleSheet(
            f"""
            QPushButton {{
                background-color: rgba(30, 34, 42, 200);
                border: 1px solid {BORDER_SUBTLE};
                border-radius: 4px;
            }}
            QPushButton:hover {{
                background-color: {BG_HOVER};
                border-color: {ACCENT_CYAN};
            }}
            """
        )
        self.btn_edit.clicked.connect(self._on_edit_clicked)
        self._position_edit_button()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._position_edit_button()

    def _position_edit_button(self) -> None:
        self.btn_edit.move(self.width() - 36, 10)

    def _on_edit_clicked(self) -> None:
        self.pad_selected.emit(self.pad_idx, self.slot_in_bank)

    def set_selected(self, selected: bool) -> None:
        if self.is_selected != selected:
            self.is_selected = selected
            self.update()

    def update_state(
        self,
        pad_name: str,
        pad_type: int,
        color_index: int,
        is_active: bool,
        progress: float = 0.0,
        play_mode: int = 0,
        gain_db: float = 0.0,
        is_occupied: bool = True,
    ) -> None:
        changed = (
            self.pad_name != pad_name
            or self.pad_type != pad_type
            or self.color_index != color_index
            or self.is_active != is_active
            or abs(self.progress - progress) > 0.02
            or self.play_mode != play_mode
            or abs(self.gain_db - gain_db) > 0.1
            or self.is_occupied != is_occupied
        )
        if changed:
            self.pad_name = pad_name
            self.pad_type = pad_type
            self.color_index = color_index
            self.is_active = is_active
            self.progress = max(0.0, min(1.0, progress))
            self.play_mode = play_mode
            self.gain_db = gain_db
            self.is_occupied = is_occupied

            led_color = self._get_pad_color()
            self.btn_edit.setIcon(make_edit_icon(led_color.lighter(120), size=18))
            self.btn_edit.setVisible(self.is_occupied)
            self.update()

    def _get_pad_color(self) -> QColor:
        if 0 <= self.color_index < len(PAD_COLOR_PALETTE):
            return QColor(PAD_COLOR_PALETTE[self.color_index]["hex"])
        return QColor(ACCENT_CYAN)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._is_pressed = True
            self.update()
            if not self.is_occupied:
                # Clicking an empty pad creates a new pad!
                self.pad_create_requested.emit(self.pad_idx, self.slot_in_bank)
            else:
                # Clicking an occupied pad body triggers playback!
                self.pad_triggered.emit(self.pad_idx)
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._is_pressed = False
            self.update()
        super().mouseReleaseEvent(event)

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        rect = QRectF(6.0, 6.0, self.width() - 12.0, self.height() - 12.0)
        radius = 12.0

        # --- 1. Empty Pad Slot ---
        if not self.is_occupied:
            bg = QColor(BG_INPUT)
            painter.setBrush(QBrush(bg))
            painter.setPen(QPen(QColor(BORDER_SUBTLE), 1.5, Qt.PenStyle.DashLine))
            painter.drawRoundedRect(rect, radius, radius)

            # Plus icon in center
            painter.setPen(QPen(QColor(ACCENT_CYAN), 2.0))
            cx = rect.center().x()
            cy = rect.center().y() - 10
            painter.drawLine(QPointF(cx - 12, cy), QPointF(cx + 12, cy))
            painter.drawLine(QPointF(cx, cy - 12), QPointF(cx, cy + 12))

            # "Create Pad" label
            painter.setPen(QColor(TEXT_PRIMARY))
            painter.setFont(QFont("Arial", 10, QFont.Weight.Bold))
            painter.drawText(QRectF(rect.x() + 4, cy + 18, rect.width() - 8, 20), Qt.AlignmentFlag.AlignCenter, f"Pad #{self.slot_in_bank + 1}")

            painter.setPen(QColor(TEXT_MUTED))
            painter.setFont(QFont("Arial", 8, QFont.Weight.Normal))
            painter.drawText(QRectF(rect.x() + 4, cy + 38, rect.width() - 8, 16), Qt.AlignmentFlag.AlignCenter, "Click to Create")
            return

        # --- 2. Occupied Pad ---
        led_color = self._get_pad_color()

        if self._is_pressed or self.is_active:
            bg = led_color.darker(170)
        else:
            bg = QColor(BG_SURFACE)

        painter.setBrush(QBrush(bg))

        # Illuminated LED Border
        border_width = 3.5 if (self.is_active or self._is_pressed) else 2.5
        border_color = led_color if (self.is_active or self._is_pressed) else led_color.darker(115)
        painter.setPen(QPen(border_color, border_width))
        painter.drawRoundedRect(rect, radius, radius)

        # Selection Focus Ring (When selected in inspector)
        if self.is_selected:
            sel_rect = rect.adjusted(-3.0, -3.0, 3.0, 3.0)
            painter.setPen(QPen(QColor(BORDER_FOCUS), 2.5))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(sel_rect, radius + 3.0, radius + 3.0)

        # Playback Progress Ring
        if self.progress > 0.0:
            prog_pen = QPen(led_color.lighter(130), 4.0)
            painter.setPen(prog_pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            start_angle = 90.0 * 16
            span_angle = -360.0 * self.progress * 16
            painter.drawArc(rect.adjusted(4, 4, -4, -4), int(start_angle), int(span_angle))

        # Slot Number Badge (Top-Left corner)
        painter.setFont(QFont("Arial", 11, QFont.Weight.Bold))
        painter.setPen(QColor(TEXT_MUTED))
        painter.drawText(QRectF(rect.x() + 10, rect.y() + 8, 24, 20), Qt.AlignmentFlag.AlignLeft, str(self.slot_in_bank + 1))

        # Pad Type Badge (Top-Center)
        type_str = "VOICE FX" if self.pad_type == 2 else ("MIX/CENSOR" if self.pad_type == 3 else "SOUND")
        painter.setFont(QFont("Arial", 8, QFont.Weight.Bold))
        painter.setPen(led_color)
        painter.drawText(QRectF(rect.x() + 36, rect.y() + 9, rect.width() - 76, 18), Qt.AlignmentFlag.AlignCenter, type_str)

        # Pad Name (Bold, Center)
        painter.setFont(QFont("Arial", 11, QFont.Weight.Bold))
        painter.setPen(QColor(TEXT_PRIMARY))
        name_rect = QRectF(rect.x() + 8, rect.y() + 40, rect.width() - 16, rect.height() - 74)
        painter.drawText(name_rect, Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap, self.pad_name)

        # Footer (Play Mode & Gain)
        mode_str = "HOLD" if self.play_mode == 1 else ("LOOP" if self.play_mode == 2 else "ONE-SHOT")
        footer_text = f"{mode_str} • {self.gain_db:+.0f}dB"
        painter.setFont(QFont("Arial", 8, QFont.Weight.Normal))
        painter.setPen(QColor(TEXT_MUTED))
        painter.drawText(QRectF(rect.x() + 8, rect.bottom() - 22, rect.width() - 16, 16), Qt.AlignmentFlag.AlignCenter, footer_text)
