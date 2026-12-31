"""
RØDECaster Linux Companion - Curses SMART Pad Configuration Tool.
Terminal interface for browsing pad banks, tweaking gain/colors/play modes,
triggering pads, and managing audio files on eMMC storage.
MIT License.
"""

from __future__ import annotations

import curses
from typing import Optional

from rodecaster.core.client import RodecasterClient
from rodecaster.tui.mixer_tui import run_pad_editor


def run_pads_tui(client: Optional[RodecasterClient] = None) -> None:
    """Launch curses SMART pad editor."""
    close_on_exit = False
    if client is None:
        client = RodecasterClient()
        client.connect(timeout=3.0)
        close_on_exit = True

    try:
        curses.wrapper(lambda scr: run_pad_editor(scr, client))
    finally:
        if close_on_exit:
            client.close()
