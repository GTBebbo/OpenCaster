"""
RØDECaster Linux Companion - SMART Pad Button Component.
Custom square tactile silicone pad widget with illuminated RGB LED borders,
progress animations, single-click triggering, and edit mode toggling.
MIT License - PySide6 LGPLv3 core only.
"""

from __future__ import annotations

from typing import Optional
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QMouseEvent,
    QPaintEvent,
    QPainter,
    QPen,
)
from PySide6.QtWidgets import QWidget

from rodecaster.core.schema import PAD_COLOR_PALETTE, PAD_TYPES
from rodecaster.gui.theme import (
    ACCENT_CYAN,
    BG_DARKEST,
    BG_INPUT,
    BG_SURFACE,
    BORDER_FOCUS,
    BORDER_SUBTLE,
    TEXT_MUTED,
    TEXT_PRIMARY,
)


class SmartPadButton(QWidget):
    """
    Square SMART Pad widget with illuminated LED glow, playback progress ring,
    and responsive click-to-trigger / click-to-edit behavior.
    """

    pad_triggered = Signal(int)       # (slot_in_bank)
    pad_selected = Signal(int, int)   # (pad_idx, slot_in_bank)
    pad_delete_requested = Signal(int)  # (pad_idx)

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
        self.is_selected = False
        self.is_occupied = False
        self.edit_mode = False
        self._is_pressed = False

        # Strictly square dimension
        self.setFixedSize(86, 86)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_edit_mode(self, edit_mode: bool) -> None:
        self.edit_mode = edit_mode
        self.update()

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
        is_occupied: bool = True,
    ) -> None:
        changed = (
            self.pad_name != pad_name
            or self.pad_type != pad_type
            or self.color_index != color_index
            or self.is_active != is_active
            or abs(self.progress - progress) > 0.02
            or self.play_mode != play_mode
            or self.is_occupied != is_occupied
        )
        if changed:
            self.pad_name = pad_name
            self.pad_type = pad_type
            self.color_index = color_index
            self.is_active = is_active
            self.progress = max(0.0, min(1.0, progress))
            self.play_mode = play_mode
            self.is_occupied = is_occupied
            self.update()

    def _get_pad_color(self) -> QColor:
        if 0 <= self.color_index < len(PAD_COLOR_PALETTE):
            return QColor(PAD_COLOR_PALETTE[self.color_index]["hex"])
        return QColor(ACCENT_CYAN)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._is_pressed = True
            self.update()

            if not self.edit_mode:
                # Normal Mode: Single click triggers the pad immediately!
                self.pad_triggered.emit(self.slot_in_bank)
            else:
                # Edit Mode: Single click selects the pad for editing!
                self.pad_selected.emit(self.pad_idx, self.slot_in_bank)

        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._is_pressed = False
            self.update()
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            # In Edit Mode, double-click triggers pad playback
            self.pad_triggered.emit(self.slot_in_bank)
        super().mouseDoubleClickEvent(event)

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        rect = QRectF(4.0, 4.0, self.width() - 8.0, self.height() - 8.0)
        radius = 10.0

        led_color = self._get_pad_color()

        # 1. Base Pad Surface
        if not self.is_occupied:
            bg = QColor(BG_INPUT)
            painter.setBrush(QBrush(bg))
            painter.setPen(QPen(QColor(BORDER_SUBTLE), 1.5, Qt.PenStyle.DashLine))
            painter.drawRoundedRect(rect, radius, radius)

            # Slot number center
            painter.setPen(QColor(TEXT_MUTED))
            painter.setFont(QFont("Arial", 12, QFont.Weight.Bold))
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, f"{self.slot_in_bank + 1}")
            return

        # Occupied Pad
        if self._is_pressed or self.is_active:
            bg = led_color.darker(160)
        else:
            bg = QColor(BG_SURFACE)

        painter.setBrush(QBrush(bg))

        # 2. Illuminated LED Border
        border_width = 3.0 if (self.is_active or self._is_pressed) else 2.0
        border_color = led_color if (self.is_active or self._is_pressed) else led_color.darker(120)
        painter.setPen(QPen(border_color, border_width))
        painter.drawRoundedRect(rect, radius, radius)

        # 3. Selection Focus Ring (in Edit Mode)
        if self.is_selected:
            sel_rect = rect.adjusted(-2.0, -2.0, 2.0, 2.0)
            painter.setPen(QPen(QColor(BORDER_FOCUS), 2.0))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(sel_rect, radius + 2.0, radius + 2.0)

        # 4. Playback Progress Ring
        if self.progress > 0.0:
            prog_pen = QPen(led_color.lighter(130), 3.0)
            painter.setPen(prog_pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            start_angle = 90.0 * 16
            span_angle = -360.0 * self.progress * 16
            painter.drawArc(rect.adjusted(3, 3, -3, -3), int(start_angle), int(span_angle))

        # 5. Slot Number (Top-Left corner)
        painter.setFont(QFont("Arial", 8, QFont.Weight.Bold))
        painter.setPen(QColor(TEXT_MUTED))
        painter.drawText(QRectF(rect.x() + 6, rect.y() + 4, 18, 14), Qt.AlignmentFlag.AlignLeft, str(self.slot_in_bank + 1))

        # 6. Pad Type Icon / Badge (Top-Right corner)
        type_str = "FX" if self.pad_type == 2 else ("MIX" if self.pad_type == 3 else "SND")
        painter.setFont(QFont("Arial", 7, QFont.Weight.Bold))
        painter.setPen(led_color)
        painter.drawText(QRectF(rect.right() - 28, rect.y() + 4, 22, 14), Qt.AlignmentFlag.AlignRight, type_str)

        # 7. Pad Name (Centered)
        painter.setFont(QFont("Arial", 9, QFont.Weight.Bold))
        painter.setPen(QColor(TEXT_PRIMARY))
        name_rect = QRectF(rect.x() + 4, rect.y() + 22, rect.width() - 8, rect.height() - 30)
        painter.drawText(name_rect, Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap, self.pad_name)
