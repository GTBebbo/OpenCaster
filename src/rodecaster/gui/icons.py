"""
RØDECaster Linux Companion - Vector Icon Generator.
Generates clean, scalable audio studio icons (Ear for Solo, Speaker with Slash for Mute,
Pencil for Edit, Speaker for Audio) using pure QPainter vector paths.
MIT License - PySide6 LGPLv3 core only.
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QIcon,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)


def draw_ear_path(painter: QPainter, rect: QRectF, color: QColor) -> None:
    """Draw a clean, professional stylized ear outline inside rect."""
    w = rect.width()
    h = rect.height()
    x = rect.x()
    y = rect.y()

    pen = QPen(color, max(1.8, w * 0.09))
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)

    # Outer ear curve
    path = QPainterPath()
    path.moveTo(x + w * 0.35, y + h * 0.85)
    # Lobe up to helix
    path.cubicTo(
        x + w * 0.70, y + h * 0.85,
        x + w * 0.85, y + h * 0.55,
        x + w * 0.80, y + h * 0.30
    )
    # Helix curve over the top
    path.cubicTo(
        x + w * 0.75, y + h * 0.12,
        x + w * 0.40, y + h * 0.10,
        x + w * 0.28, y + h * 0.25
    )
    # Inward to antihelix
    path.cubicTo(
        x + w * 0.22, y + h * 0.35,
        x + w * 0.35, y + h * 0.45,
        x + w * 0.45, y + h * 0.45
    )
    painter.drawPath(path)

    # Inner concha fold
    inner = QPainterPath()
    inner.moveTo(x + w * 0.52, y + h * 0.38)
    inner.cubicTo(
        x + w * 0.62, y + h * 0.45,
        x + w * 0.55, y + h * 0.65,
        x + w * 0.42, y + h * 0.68
    )
    painter.drawPath(inner)


def draw_speaker_mute_path(painter: QPainter, rect: QRectF, color: QColor) -> None:
    """Draw a clean speaker with a crisp diagonal slash."""
    w = rect.width()
    h = rect.height()
    x = rect.x()
    y = rect.y()

    painter.setRenderHint(QPainter.RenderHint.Antialiasing)

    # Speaker box + cone
    body = QPainterPath()
    # Rear rectangle
    body.moveTo(x + w * 0.18, y + h * 0.38)
    body.lineTo(x + w * 0.32, y + h * 0.38)
    # Cone widening
    body.lineTo(x + w * 0.54, y + h * 0.20)
    body.lineTo(x + w * 0.54, y + h * 0.80)
    body.lineTo(x + w * 0.32, y + h * 0.62)
    body.lineTo(x + w * 0.18, y + h * 0.62)
    body.closeSubpath()

    painter.setBrush(QBrush(color))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.drawPath(body)

    # Diagonal slash line through speaker
    pen_slash = QPen(color, max(2.0, w * 0.11))
    pen_slash.setCapStyle(Qt.PenCapStyle.RoundCap)
    painter.setPen(pen_slash)
    painter.drawLine(
        QPointF(x + w * 0.20, y + h * 0.82),
        QPointF(x + w * 0.80, y + h * 0.18)
    )


def draw_edit_pencil_path(painter: QPainter, rect: QRectF, color: QColor) -> None:
    """Draw a clean pencil edit icon inside rect."""
    w = rect.width()
    h = rect.height()
    x = rect.x()
    y = rect.y()

    pen = QPen(color, max(1.6, w * 0.09))
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)

    # Pencil shaft
    path = QPainterPath()
    path.moveTo(x + w * 0.68, y + h * 0.18)
    path.lineTo(x + w * 0.82, y + h * 0.32)
    path.lineTo(x + w * 0.38, y + h * 0.76)
    path.lineTo(x + w * 0.22, y + h * 0.78)
    path.lineTo(x + w * 0.24, y + h * 0.62)
    path.closeSubpath()
    painter.drawPath(path)

    # Tip line
    painter.drawLine(
        QPointF(x + w * 0.29, y + h * 0.67),
        QPointF(x + w * 0.33, y + h * 0.71)
    )


def make_solo_icon(normal_color: QColor, active_color: QColor, size: int = 32) -> QIcon:
    """Generate stateful QIcon for Solo button."""
    icon = QIcon()

    # Normal / Off state
    pix_off = QPixmap(size, size)
    pix_off.fill(Qt.GlobalColor.transparent)
    p_off = QPainter(pix_off)
    p_off.setRenderHint(QPainter.RenderHint.Antialiasing)
    draw_ear_path(p_off, QRectF(4, 4, size - 8, size - 8), normal_color)
    p_off.end()
    icon.addPixmap(pix_off, QIcon.Mode.Normal, QIcon.State.Off)

    # Active / Checked state
    pix_on = QPixmap(size, size)
    pix_on.fill(Qt.GlobalColor.transparent)
    p_on = QPainter(pix_on)
    p_on.setRenderHint(QPainter.RenderHint.Antialiasing)
    draw_ear_path(p_on, QRectF(4, 4, size - 8, size - 8), active_color)
    p_on.end()
    icon.addPixmap(pix_on, QIcon.Mode.Normal, QIcon.State.On)

    return icon


def make_mute_icon(normal_color: QColor, active_color: QColor, size: int = 32) -> QIcon:
    """Generate stateful QIcon for Mute button."""
    icon = QIcon()

    # Normal / Off state
    pix_off = QPixmap(size, size)
    pix_off.fill(Qt.GlobalColor.transparent)
    p_off = QPainter(pix_off)
    p_off.setRenderHint(QPainter.RenderHint.Antialiasing)
    draw_speaker_mute_path(p_off, QRectF(4, 4, size - 8, size - 8), normal_color)
    p_off.end()
    icon.addPixmap(pix_off, QIcon.Mode.Normal, QIcon.State.Off)

    # Active / Checked state
    pix_on = QPixmap(size, size)
    pix_on.fill(Qt.GlobalColor.transparent)
    p_on = QPainter(pix_on)
    p_on.setRenderHint(QPainter.RenderHint.Antialiasing)
    draw_speaker_mute_path(p_on, QRectF(4, 4, size - 8, size - 8), active_color)
    p_on.end()
    icon.addPixmap(pix_on, QIcon.Mode.Normal, QIcon.State.On)

    return icon


def make_edit_icon(color: QColor, size: int = 24) -> QIcon:
    """Generate QIcon for pad edit button."""
    pix = QPixmap(size, size)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    draw_edit_pencil_path(p, QRectF(3, 3, size - 6, size - 6), color)
    p.end()
    return QIcon(pix)
