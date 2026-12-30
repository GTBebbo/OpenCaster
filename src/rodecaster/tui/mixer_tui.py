"""
RØDECaster Linux Companion - Curses Live Mixer Dashboard.
Terminal dashboard displaying live faders, stereo meters, mute/solo flags,
and encoder levels.
MIT License.
"""

from __future__ import annotations

import curses
import time
from typing import Optional

from rodecaster.core.client import RodecasterClient
from rodecaster.core.schema import INPUT_SOURCE_NAMES, PathResolver


def db_to_bar(level: float, max_chars: int = 14) -> str:
    """Format an audio level into a visual ASCII bar."""
    if level <= -60.0:
        return " " * max_chars
    ratio = max(0.0, min(1.0, (level + 60.0) / 60.0))
    filled = int(round(ratio * max_chars))
    return "█" * filled + "░" * (max_chars - filled)


def draw_dashboard(stdscr: curses.window, client: RodecasterClient) -> None:
    curses.curs_set(0)
    stdscr.nodelay(True)
    stdscr.timeout(50)

    curses.start_color()
    curses.use_default_colors()
    curses.init_pair(1, curses.COLOR_CYAN, -1)
    curses.init_pair(2, curses.COLOR_GREEN, -1)
    curses.init_pair(3, curses.COLOR_YELLOW, -1)
    curses.init_pair(4, curses.COLOR_RED, -1)
    curses.init_pair(5, curses.COLOR_WHITE, curses.COLOR_RED)

    while True:
        key = stdscr.getch()
        if key in (ord("q"), ord("Q"), 27):
            break

        stdscr.erase()
        h, w = stdscr.getmaxyx()

        with client.lock:
            root = client.root
            if not root:
                stdscr.addstr(0, 0, "Waiting for RØDECaster synchronization...", curses.A_BOLD)
                stdscr.refresh()
                time.sleep(0.1)
                continue

            phys_node = root.resolve_path([0])
            sys_node = client.get_system_node()

            model = client.system_name
            fw = client.firmware_version
            sn = client.serial_number

            faders = [c for c in phys_node.children if c.type_name == "FADER"] if phys_node else []
            pots = [c for c in phys_node.children if c.type_name in ("POT", "YPOT")] if phys_node else []
            meters = [c for c in phys_node.children if c.type_name == "METER"] if phys_node else []
            channels = [c for c in root.children if c.type_name == "CHANNEL"]

            emerg_path = PathResolver.resolve_path(root, "EMERGENCYMUTE")
            emerg_node = root.resolve_path(emerg_path) if emerg_path else None
            emerg_active = bool(emerg_node.props.get("emergencyMuteActive", False)) if emerg_node else False

        # Header
        header = f" RØDECASTER LINUX COMPANION  |  {model}  |  FW {fw}  |  SN {sn} "
        stdscr.addstr(0, 0, header.center(w)[:w], curses.A_REVERSE | curses.color_pair(1))

        if emerg_active:
            alert = " *** EMERGENCY MASTER MUTE ACTIVE *** "
            stdscr.addstr(1, 0, alert.center(w)[:w], curses.A_BOLD | curses.color_pair(5))

        row = 3
        stdscr.addstr(row, 2, "MIXER CHANNELS & FADERS", curses.A_BOLD | curses.color_pair(1))
        row += 1
        stdscr.addstr(
            row,
            2,
            f"{'CH':<4} {'SOURCE':<14} {'FADER':<8} {'SOLO':<6} {'MUTE':<6} {'STEREO LEVEL':<30}",
            curses.A_UNDERLINE,
        )
        row += 1

        for idx, ch in enumerate(channels):
            src_id = int(ch.props.get("channelInputSource", -1))
            if src_id == -1:
                continue

            src_name = INPUT_SOURCE_NAMES.get(src_id, f"SRC {src_id}")
            muted = bool(ch.props.get("channelOutputMute", False))
            soloed = bool(ch.props.get("channelCueEnable", False))

            fader_lvl = faders[idx].props.get("faderLevel", 0) if idx < len(faders) else 0

            # Meters
            l_val = -60.0
            r_val = -60.0
            if idx < len(meters):
                l_val = float(meters[idx].props.get("meterLevelL", -60.0) or -60.0)
                r_val = float(meters[idx].props.get("meterLevelR", -60.0) or -60.0)

            l_bar = db_to_bar(l_val, 12)
            r_bar = db_to_bar(r_val, 12)
            meter_str = f"L:[{l_bar}] R:[{r_bar}]"

            solo_str = "[S]" if soloed else " . "
            mute_str = "[M]" if muted else " . "

            color = curses.color_pair(4) if muted else (curses.color_pair(2) if soloed else curses.A_NORMAL)
            line = f"{idx+1:<4} {src_name:<14} {fader_lvl:<8} {solo_str:<6} {mute_str:<6} {meter_str}"
            if row < h - 4:
                stdscr.addstr(row, 2, line[: w - 4], color)
                row += 1

        # Encoders & Pots
        row += 2
        if row < h - 2:
            stdscr.addstr(row, 2, "HEADPHONE & MONITOR POTS", curses.A_BOLD | curses.color_pair(1))
            row += 1
            pot_strs = [f"POT {i+1}: {p.props.get('potLevel', 0)}" for i, p in enumerate(pots)]
            stdscr.addstr(row, 2, "   ".join(pot_strs)[: w - 4])

        # Footer
        stdscr.addstr(h - 1, 2, "Press 'q' or ESC to exit dashboard", curses.color_pair(3))
        stdscr.refresh()


def run_mixer_tui(client: Optional[RodecasterClient] = None) -> None:
    """Launch live curses mixer dashboard."""
    close_on_exit = False
    if client is None:
        client = RodecasterClient()
        client.connect(timeout=3.0)
        close_on_exit = True

    try:
        curses.wrapper(lambda scr: draw_dashboard(scr, client))
    finally:
        if close_on_exit:
            client.close()
