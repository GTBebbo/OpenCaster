"""
RØDECaster Linux Companion - Rotary Pot Dial Widget.
Custom QPainter rotary knob for Headphone & Monitor encoder levels.
MIT License - PySide6 LGPLv3 core only.
"""

from __future__ import annotations

import math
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

from rodecaster.gui.theme import (
    ACCENT_CYAN,
    BG_DARKEST,
    BG_INPUT,
    BG_SURFACE,
    BORDER_SUBTLE,
    TEXT_MUTED,
    TEXT_PRIMARY,
)


class PotKnobWidget(QWidget):
    """
    Rotary potentiometer knob widget with smooth angular sweep.
    """

    pot_changed = Signal(int, int)  # (pot_idx, level_0_to_127)

    def __init__(
        self,
        pot_idx: int,
        label: str = "HP",
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.pot_idx = pot_idx
        self.label = label
        self.level = 0  # 0..127
        self._is_dragging = False
        self._last_y = 0

        self.setFixedSize(72, 86)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_level(self, level: int) -> None:
        clamped = max(0, min(127, int(level)))
        if self.level != clamped:
            self.level = clamped
            self.update()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._is_dragging = True
            self._last_y = event.position().y()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._is_dragging:
            dy = self._last_y - event.position().y()
            self._last_y = event.position().y()
            new_level = max(0, min(127, int(self.level + dy * 1.5)))
            if new_level != self.level:
                self.level = new_level
                self.update()
                self.pot_changed.emit(self.pot_idx, self.level)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._is_dragging = False
        super().mouseReleaseEvent(event)

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        w = self.width()
        diameter = 44.0
        x = (w - diameter) / 2.0
        y = 6.0
        rect = QRectF(x, y, diameter, diameter)

        # Background Arc Track (-135 to +135 deg -> 270 deg span)
        start_angle = 225.0 * 16
        span_angle = -270.0 * 16

        track_pen = QPen(QColor(BORDER_SUBTLE), 4.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        painter.setPen(track_pen)
        painter.drawArc(rect, int(start_angle), int(span_angle))

        # Active Level Arc
        ratio = self.level / 127.0
        active_span = -270.0 * ratio * 16
        active_pen = QPen(QColor(ACCENT_CYAN), 4.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        painter.setPen(active_pen)
        painter.drawArc(rect, int(start_angle), int(active_span))

        # Knob Center Dial
        inner_margin = 5.0
        inner_rect = QRectF(x + inner_margin, y + inner_margin, diameter - 2 * inner_margin, diameter - 2 * inner_margin)
        painter.setPen(QPen(QColor(BORDER_SUBTLE), 1.0))
        painter.setBrush(QBrush(QColor(BG_SURFACE)))
        painter.drawEllipse(inner_rect)

        # Pointer Indicator Notch
        angle_rad = math.radians(225.0 - 270.0 * ratio)
        cx = rect.center().x()
        cy = rect.center().y()
        r1 = (diameter / 2.0) - 12.0
        r2 = (diameter / 2.0) - 5.0

        p1 = QPointF(cx + r1 * math.cos(angle_rad), cy - r1 * math.sin(angle_rad))
        p2 = QPointF(cx + r2 * math.cos(angle_rad), cy - r2 * math.sin(angle_rad))

        pointer_pen = QPen(QColor(ACCENT_CYAN), 2.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        painter.setPen(pointer_pen)
        painter.drawLine(p1, p2)

        # Label (under knob)
        painter.setPen(QColor(TEXT_PRIMARY))
        font = QFont("Arial", 9, QFont.Weight.Bold)
        painter.setFont(font)
        painter.drawText(QRectF(0, y + diameter + 4, w, 16), Qt.AlignmentFlag.AlignCenter, self.label)

        # Percentage
        pct_font = QFont("Arial", 8, QFont.Weight.Normal)
        painter.setFont(pct_font)
        painter.setPen(QColor(TEXT_MUTED))
        pct = int(round(ratio * 100))
        painter.drawText(QRectF(0, y + diameter + 18, w, 14), Qt.AlignmentFlag.AlignCenter, f"{pct}%")
