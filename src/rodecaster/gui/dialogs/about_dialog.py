"""
RØDECaster Linux Companion - About & License Dialog.
Displays application metadata, connected hardware info, and MIT License terms.
MIT License - PySide6 LGPLv3 core only.
"""

from __future__ import annotations

from typing import Optional
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from rodecaster import __version__
from rodecaster.core.client import RodecasterClient
from rodecaster.gui.theme import (
    ACCENT_CYAN,
    BG_DARKEST,
    BG_INPUT,
    BG_PANEL,
    BORDER_SUBTLE,
    TEXT_MUTED,
    TEXT_PRIMARY,
)

MIT_LICENSE_TEXT = """MIT License

Copyright (c) 2026 Sam Bebbington <sam@bebbingtons.co.uk>

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
"""


class AboutDialog(QDialog):
    """
    Modal dialog displaying application summary, connected console info, and license.
    """

    def __init__(self, client: RodecasterClient, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.client = client

        self.setWindowTitle("About RØDECaster Companion")
        self.setFixedSize(540, 480)
        self.setStyleSheet(
            f"""
            QDialog {{
                background-color: {BG_DARKEST};
                color: {TEXT_PRIMARY};
            }}
            """
        )

        self._setup_ui()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(14)

        # Header Title
        lbl_title = QLabel("RØDECaster Linux Companion")
        lbl_title.setStyleSheet(f"font-size: 18px; font-weight: 800; color: {ACCENT_CYAN};")
        layout.addWidget(lbl_title)

        lbl_ver = QLabel(f"Version {__version__} • Clean-Room Open Source Implementation")
        lbl_ver.setStyleSheet(f"color: {TEXT_MUTED}; font-size: 11px;")
        layout.addWidget(lbl_ver)

        # Hardware Info Card
        card = QFrame()
        card.setStyleSheet(
            f"background-color: {BG_PANEL}; border: 1px solid {BORDER_SUBTLE}; border-radius: 8px; padding: 10px;"
        )
        lay_card = QVBoxLayout(card)
        lay_card.setSpacing(4)

        model = self.client.system_name if self.client.is_connected else "Disconnected"
        fw = self.client.firmware_version if self.client.is_connected else "N/A"
        sn = self.client.serial_number if self.client.is_connected else "N/A"

        lay_card.addWidget(QLabel(f"<b>Connected Device:</b> {model}"))
        lay_card.addWidget(QLabel(f"<b>Firmware Version:</b> {fw}"))
        lay_card.addWidget(QLabel(f"<b>Serial Number:</b> {sn}"))
        layout.addWidget(card)

        # Description
        lbl_desc = QLabel(
            "An open-source desktop audio companion, mixer console, and SMART Pad manager "
            "for RØDECaster Duo and Pro II consoles on Linux.\n\n"
            "This software is developed independently and is licensed under the permissive MIT License."
        )
        lbl_desc.setWordWrap(True)
        lbl_desc.setStyleSheet(f"color: {TEXT_PRIMARY}; font-size: 12px;")
        layout.addWidget(lbl_desc)

        # MIT License Text Box
        txt_lic = QTextEdit()
        txt_lic.setReadOnly(True)
        txt_lic.setText(MIT_LICENSE_TEXT)
        txt_lic.setStyleSheet(
            f"""
            QTextEdit {{
                background-color: {BG_INPUT};
                color: {TEXT_MUTED};
                border: 1px solid {BORDER_SUBTLE};
                border-radius: 6px;
                font-family: monospace;
                font-size: 10px;
            }}
            """
        )
        layout.addWidget(txt_lic, 1)

        # Bottom Close Button
        btn_close = QPushButton("Close")
        btn_close.setFixedHeight(32)
        btn_close.setStyleSheet(
            f"background-color: {ACCENT_CYAN}; color: {BG_DARKEST}; font-weight: 800; border-radius: 6px;"
        )
        btn_close.clicked.connect(self.accept)
        layout.addWidget(btn_close)
