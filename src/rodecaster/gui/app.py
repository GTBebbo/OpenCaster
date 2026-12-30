"""
RØDECaster Linux Companion - GUI Application Entrypoint.
MIT License - PySide6 LGPLv3 core only.
"""

from __future__ import annotations

import os
import sys
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from rodecaster.core.client import RodecasterClient
from rodecaster.gui.main_window import MainWindow


def launch_gui(client: Optional[RodecasterClient] = None) -> int:
    """Launch the PySide6 desktop companion application."""
    if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        print(
            "Error: No graphical display server detected (DISPLAY or WAYLAND_DISPLAY not set).\n"
            "To run in the terminal, use: rodecaster tui  or  rodecaster pads",
            file=sys.stderr,
        )
        return 1

    app = QApplication.instance()
    if app is None:
        app = QApplication(sys.argv)

    app.setApplicationName("RØDECaster Companion")
    app.setOrganizationName("RodeCasterLinux")

    if client is None:
        client = RodecasterClient()
        try:
            client.connect(timeout=2.0)
        except Exception:
            # Client will show offline banner in GUI and allow reconnecting
            pass

    window = MainWindow(client)
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(launch_gui())
