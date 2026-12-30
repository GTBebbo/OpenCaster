"""
RØDECaster Linux Companion - Curses SMART Pad Configuration Tool.
Terminal interface for browsing pad banks, tweaking gain/colors/play modes,
triggering pads, and managing audio files on eMMC storage.
MIT License.
"""

from __future__ import annotations

import curses
import time
from pathlib import Path
from typing import Optional

from rodecaster.core.binary import VarType
from rodecaster.core.client import RodecasterClient
from rodecaster.core.schema import PAD_COLOR_PALETTE, PAD_TYPES, PLAY_MODES, PathResolver
from rodecaster.core.storage import TransferMountManager, prepare_wav_48k


def pad_color_str(idx: int) -> str:
    if 0 <= idx < len(PAD_COLOR_PALETTE):
        return str(PAD_COLOR_PALETTE[idx]["name"])
    return f"Col {idx}"


def run_pads_tui(client: Optional[RodecasterClient] = None) -> None:
    """Launch curses SMART pad editor."""
    close_on_exit = False
    if client is None:
        client = RodecasterClient()
        client.connect(timeout=3.0)
        close_on_exit = True

    try:
        mount_mgr = TransferMountManager(client)
        curses.wrapper(lambda scr: _pads_tui_main(scr, client, mount_mgr))
    finally:
        if close_on_exit:
            client.close()


def _pads_tui_main(stdscr: curses.window, client: RodecasterClient, mount_mgr: TransferMountManager) -> None:
    curses.curs_set(0)
    stdscr.timeout(100)
    curses.start_color()
    curses.use_default_colors()
    curses.init_pair(1, curses.COLOR_CYAN, -1)
    curses.init_pair(2, curses.COLOR_GREEN, -1)
    curses.init_pair(3, curses.COLOR_YELLOW, -1)
    curses.init_pair(4, curses.COLOR_RED, -1)

    cur_bank = 0
    cur_slot = 0
    status_msg = "Ready. Use arrows to navigate, [Space] to trigger, [e] to edit, [q] to quit."

    while True:
        stdscr.erase()
        h, w = stdscr.getmaxyx()

        prof = client.profile
        pads_per_bank = prof.pads_per_bank

        with client.lock:
            root = client.root
            if not root:
                stdscr.addstr(0, 0, "Waiting for RØDECaster...", curses.A_BOLD)
                stdscr.refresh()
                time.sleep(0.1)
                continue

            pads_path = PathResolver.resolve_path(root, "SOUNDPADS")
            pads_root = root.resolve_path(pads_path) if pads_path else None
            all_pads = [c for c in pads_root.children if c.type_name == "PAD"] if pads_root else []

        pads_by_idx = {int(p.props.get("padIdx", -1)): p for p in all_pads}

        # Header
        header = f" RØDECASTER SMART PADS  |  Bank {cur_bank + 1}/{prof.max_user_banks}  |  {client.system_name} "
        stdscr.addstr(0, 0, header.center(w)[:w], curses.A_REVERSE | curses.color_pair(1))

        # Pad matrix
        row = 3
        stdscr.addstr(row, 2, f"PADS IN BANK {cur_bank + 1}:", curses.A_BOLD | curses.color_pair(1))
        row += 2

        for slot in range(pads_per_bank):
            pad_idx = cur_bank * pads_per_bank + slot
            pnode = pads_by_idx.get(pad_idx)

            is_sel = (slot == cur_slot)
            sel_prefix = "► " if is_sel else "  "

            if pnode is None:
                line = f"{sel_prefix}[Slot {slot + 1}]  (Empty)"
                stdscr.addstr(row, 2, line[: w - 4], curses.A_REVERSE if is_sel else curses.A_NORMAL)
            else:
                pname = str(pnode.props.get("padName", "Unnamed"))
                ptype = PAD_TYPES.get(int(pnode.props.get("padType", 1)), "Pad")
                pcol = pad_color_str(int(pnode.props.get("padColourIndex", 0)))
                gain = float(pnode.props.get("padGain", 0.0))
                pactive = bool(pnode.props.get("padActive", False))
                prog = float(pnode.props.get("padProgress", 0.0) or 0.0)

                act_str = f" [PLAYING {int(prog*100)}%]" if (pactive or prog > 0) else ""
                line = f"{sel_prefix}[Slot {slot + 1}]  {pname:<16}  Type: {ptype:<12}  Color: {pcol:<10}  Gain: {gain:+.1f}dB{act_str}"
                color = curses.color_pair(2) if pactive else (curses.A_REVERSE if is_sel else curses.A_NORMAL)
                stdscr.addstr(row, 2, line[: w - 4], color)

            row += 1

        # Selected Pad Inspector Details
        row += 2
        pad_idx = cur_bank * pads_per_bank + cur_slot
        pnode = pads_by_idx.get(pad_idx)
        if row < h - 6 and pnode:
            stdscr.addstr(row, 2, f"DETAILS FOR SLOT {cur_slot + 1} (PAD IDX {pad_idx}):", curses.A_UNDERLINE)
            row += 1
            fpath = str(pnode.props.get("padFilePath", "(none)"))
            pmode = PLAY_MODES.get(int(pnode.props.get("padPlayMode", 0)), "One-Shot")
            stdscr.addstr(row, 4, f"File: {fpath} | Mode: {pmode}")
            row += 1

        # Status and navigation help
        stdscr.addstr(h - 3, 2, status_msg[: w - 4], curses.color_pair(3))
        stdscr.addstr(h - 1, 2, "↑/↓: Select Pad  |  ←/→: Change Bank  |  [Space]: Trigger  |  [q]: Exit")
        stdscr.refresh()

        key = stdscr.getch()
        if key in (ord("q"), ord("Q"), 27):
            break
        elif key in (curses.KEY_UP, ord("k")):
            cur_slot = (cur_slot - 1) % pads_per_bank
        elif key in (curses.KEY_DOWN, ord("j")):
            cur_slot = (cur_slot + 1) % pads_per_bank
        elif key in (curses.KEY_LEFT, ord("h")):
            if cur_bank > 0:
                cur_bank -= 1
                client.set_selected_bank(cur_bank)
        elif key in (curses.KEY_RIGHT, ord("l")):
            if cur_bank < prof.max_user_banks - 1:
                cur_bank += 1
                client.set_selected_bank(cur_bank)
        elif key == ord(" "):
            # Trigger selected pad
            client.trigger_pad_button(cur_slot)
            status_msg = f"Triggered Pad #{cur_slot + 1} on hardware."
