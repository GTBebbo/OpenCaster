"""
RØDECaster Linux Companion - Curses Live Mixer Dashboard & Pad Configurator.
Terminal dashboard displaying vertical fader sliders, VU peak meters, mute/solo flags,
pots, and SMART pads grid directly underneath. Press 'e' to edit SMART pads.
MIT License.
"""

from __future__ import annotations

import curses
import json
import os
import sys
import time
from pathlib import Path
from typing import Any, Optional

from rodecaster.core.binary import VarType
from rodecaster.core.client import RodecasterClient
from rodecaster.core.schema import (
    INPUT_SOURCE_NAMES,
    PAD_COLOR_PALETTE,
    PAD_TYPES,
    PLAY_MODES,
    PathResolver,
)
from rodecaster.core.storage import TransferMountManager, prepare_wav_48k


PAD_TYPE_OPTIONS: list[tuple[int, str]] = [
    (1, "Sound Pad"),
    (2, "Voice Effect"),
    (3, "Mixer / Censor"),
    (6, "MIDI / Control"),
]
PAD_TYPE_NAMES = dict(PAD_TYPE_OPTIONS)

PLAY_MODE_OPTIONS: list[tuple[int, str]] = [
    (0, "One-Shot"),
    (1, "Momentary (Hold)"),
    (2, "Toggle / Loop"),
]
PLAY_MODE_NAMES = dict(PLAY_MODE_OPTIONS)

PAD_COLOUR_DEFS: list[tuple[int, str]] = [
    (0, "Red"),
    (1, "Orange"),
    (2, "Amber"),
    (3, "Yellow"),
    (4, "Chartreuse"),
    (5, "Green"),
    (6, "Cyan"),
    (7, "Blue"),
    (8, "Indigo"),
    (9, "Purple"),
    (10, "Lilac"),
    (11, "Magenta"),
]


def parse_level(val: Any, min_v: float = 0.0, max_v: float = 1.0) -> float:
    """Parse numeric level or anchor string into a 0.0-1.0 normalized float."""
    if val is None:
        return 0.0
    if isinstance(val, str):
        if "|" in val:
            val = val.split("|", 1)[0]
        try:
            num = float(val)
        except ValueError:
            return 0.0
    elif isinstance(val, (int, float)):
        num = float(val)
    else:
        return 0.0

    if num < 0.0:
        return 0.0
    if max_v > min_v:
        return max(0.0, min(1.0, (num - min_v) / (max_v - min_v)))
    return max(0.0, min(1.0, num))


def render_vbar(height: int, ratio: float, fill_char: str = "█", empty_char: str = "│") -> list[str]:
    """Generate vertical bar characters from top to bottom."""
    filled = int(round(max(0.0, min(1.0, ratio)) * height))
    return [fill_char if (height - 1 - row) < filled else empty_char for row in range(height)]


def render_hbar(width: int, ratio: float, fill_char: str = "█", empty_char: str = "░") -> str:
    """Generate horizontal bar string."""
    filled = int(round(max(0.0, min(1.0, ratio)) * width))
    return fill_char * filled + empty_char * (width - filled)


def safe_addstr(win: curses.window, y: int, x: int, text: str, attr: int = 0) -> None:
    """Safely write string to curses window without raising out-of-bounds error."""
    max_y, max_x = win.getmaxyx()
    if y < 0 or y >= max_y or x >= max_x:
        return
    clipped = text[: max(0, max_x - x - 1)]
    if clipped:
        try:
            win.addstr(y, x, clipped, attr)
        except curses.error:
            pass


def prompt_string(stdscr: curses.window, prompt: str, initial: str = "") -> Optional[str]:
    """Display an inline text prompt bar at the bottom of the terminal."""
    max_y, max_x = stdscr.getmaxyx()
    curses.curs_set(1)
    stdscr.nodelay(False)
    buf = list(initial)
    try:
        while True:
            safe_addstr(stdscr, max_y - 2, 0, " " * (max_x - 1), curses.A_REVERSE)
            display = f" {prompt}: {''.join(buf)}"
            safe_addstr(stdscr, max_y - 2, 0, display, curses.A_REVERSE)
            stdscr.move(max_y - 2, min(max_x - 2, len(display)))
            stdscr.refresh()

            ch = stdscr.getch()
            if ch == 27:
                return None
            if ch in (10, 13):
                return "".join(buf).strip()
            if ch in (curses.KEY_BACKSPACE, 127, 8):
                if buf:
                    buf.pop()
            elif 32 <= ch <= 126:
                buf.append(chr(ch))
    finally:
        curses.curs_set(0)
        stdscr.nodelay(True)


# --- Pad Configuration Editor View ---

def run_pad_editor(stdscr: curses.window, client: RodecasterClient) -> None:
    """Interactive curses SMART Pad configuration dashboard (matching proof of concept)."""
    mount_mgr = TransferMountManager(client)
    selected_slot = 0
    selected_bank = 0
    status_msg = "Use Arrow Keys to select pad, [N] Rename, [C] Color, [T] Type, [M] Mode, [U] Upload, [Q/ESC] Back"

    while True:
        stdscr.erase()
        max_y, max_x = stdscr.getmaxyx()

        prof = client.profile
        board_type = client.profile.board_type
        slots_per_bank = prof.pads_per_bank
        total_banks = prof.max_user_banks
        cols = prof.pad_cols
        rows = prof.pad_rows

        with client.lock:
            root = client.root
            if not root:
                time.sleep(0.05)
                continue
            pads_path = PathResolver.resolve_path(root, "SOUNDPADS") or [666]
            pads_root = root.resolve_path(pads_path)
            all_pads = [c for c in pads_root.children if c.type_name == "PAD"] if pads_root else []

            gui_path = PathResolver.resolve_path(root, "GUI") or [7]
            gui_node = root.resolve_path(gui_path)
            if gui_node:
                selected_bank = int(gui_node.props.get("selectedBank", selected_bank))

        pads_by_idx = {int(p.props.get("padIdx", -1)): p for p in all_pads}
        cur_pad_idx = selected_bank * slots_per_bank + selected_slot
        cur_node = pads_by_idx.get(cur_pad_idx)

        c_title = curses.color_pair(1) | curses.A_BOLD
        c_green = curses.color_pair(2)
        c_warn = curses.color_pair(3)
        c_red = curses.color_pair(4) | curses.A_BOLD
        c_pad = curses.color_pair(5) | curses.A_BOLD
        c_solid_green = curses.color_pair(6) | curses.A_BOLD

        # Header
        header = f" RØDECASTER SMART PAD CONFIGURATOR  |  Bank {selected_bank + 1}/{total_banks}  |  [ESC/Q] Back to Mixer "
        safe_addstr(stdscr, 0, 0, "=" * (max_x - 1), c_title)
        safe_addstr(stdscr, 1, 1, header, c_title)
        safe_addstr(stdscr, 2, 0, "=" * (max_x - 1), c_title)

        # Left Column: Pad Matrix
        tile_w = 22
        safe_addstr(stdscr, 4, 2, f"PADS (BANK {selected_bank + 1}):", c_title)

        for r_off in range(rows):
            for c_off in range(cols):
                slot = (c_off * rows + r_off) if board_type == 1 else (r_off * cols + c_off)
                disp_num = r_off * cols + c_off + 1
                y = 6 + r_off * 4
                x = 2 + c_off * (tile_w + 2)
                p_idx = selected_bank * slots_per_bank + slot
                pnode = pads_by_idx.get(p_idx)
                is_selected = (slot == selected_slot)

                if pnode is None:
                    prefix = "▶ " if is_selected else "  "
                    label = f"{prefix}{disp_num}: (Empty)"
                    attr = curses.A_REVERSE if is_selected else curses.A_DIM
                    safe_addstr(stdscr, y, x, f"{label:<{tile_w}}", attr)
                    safe_addstr(stdscr, y + 1, x, f"  [Slot #{p_idx + 1}]", attr)
                else:
                    pname = str(pnode.props.get("padName") or f"Pad {disp_num}")[: tile_w - 6]
                    ptype = int(pnode.props.get("padType", 1))
                    active = bool(pnode.props.get("padActive", False))
                    prefix = "▶ " if is_selected else "  "
                    label = f"{prefix}{disp_num}: {pname}"
                    sub = f"  [{PAD_TYPE_NAMES.get(ptype, 'Pad')}]"
                    attr = curses.A_REVERSE if is_selected else (c_solid_green if active else c_pad)
                    safe_addstr(stdscr, y, x, f"{label:<{tile_w}}", attr)
                    safe_addstr(stdscr, y + 1, x, f"{sub:<{tile_w}}", attr)

        # Right Column: Selected Pad Configuration Inspector
        ix = 2 + cols * (tile_w + 2) + 4
        if ix + 35 < max_x:
            safe_addstr(stdscr, 4, ix, f"PAD SETTINGS (SLOT #{cur_pad_idx + 1}):", c_title)
            iy = 6

            if cur_node is None:
                safe_addstr(stdscr, iy, ix, "Pad is currently UNASSIGNED.", curses.A_DIM)
                safe_addstr(stdscr, iy + 2, ix, "Press [N] or [Enter] to create and assign this pad.", c_warn)
                safe_addstr(stdscr, iy + 4, ix, "Press [U] to upload an audio WAV file.", c_title)
            else:
                pname = str(cur_node.props.get("padName") or f"Pad #{cur_pad_idx + 1}")
                ptype = int(cur_node.props.get("padType", 1))
                pcol = int(cur_node.props.get("padColourIndex", 0)) % 12
                pmode = int(cur_node.props.get("padPlayMode", 0))
                pgain = float(cur_node.props.get("padGain", 0.0))
                ploop = bool(cur_node.props.get("padLoop", False))
                preplay = bool(cur_node.props.get("padReplay", True))
                pfile = str(cur_node.props.get("padFilePath", "") or "None")

                col_name = PAD_COLOUR_DEFS[pcol][1] if 0 <= pcol < len(PAD_COLOUR_DEFS) else f"Color {pcol}"

                safe_addstr(stdscr, iy, ix, f"[N] Name:      {pname}")
                safe_addstr(stdscr, iy + 2, ix, f"[T] Type:      {PAD_TYPE_NAMES.get(ptype, 'Pad')}")
                safe_addstr(stdscr, iy + 4, ix, f"[C] Color:     {col_name}")
                safe_addstr(stdscr, iy + 6, ix, f"[M] Mode:      {PLAY_MODE_NAMES.get(pmode, 'One-Shot')}")
                safe_addstr(stdscr, iy + 8, ix, f"[+/-] Gain:    {pgain:+.1f} dB")
                safe_addstr(stdscr, iy + 10, ix, f"[L] Loop:      {'YES' if ploop else 'NO'}")
                safe_addstr(stdscr, iy + 12, ix, f"[R] Replay:    {'YES' if preplay else 'NO'}")
                safe_addstr(stdscr, iy + 14, ix, f"    File:      {Path(pfile).name if pfile else 'None'}", curses.A_DIM)
                safe_addstr(stdscr, iy + 16, ix, "[U] Upload Audio File  |  [D] Clear Pad", c_title)
                safe_addstr(stdscr, iy + 18, ix, "[Space] Trigger Pad Playback", c_green)

        # Status Bar
        safe_addstr(stdscr, max_y - 2, 2, status_msg[: max_x - 4], c_warn)
        stdscr.refresh()

        key = stdscr.getch()
        if key in (ord("q"), ord("Q"), 27):
            break

        # Navigation
        if key == curses.KEY_UP:
            selected_slot = max(0, selected_slot - 1)
        elif key == curses.KEY_DOWN:
            selected_slot = min(slots_per_bank - 1, selected_slot + 1)
        elif key == curses.KEY_LEFT:
            selected_bank = max(0, selected_bank - 1)
            client.set_selected_bank(selected_bank)
        elif key == curses.KEY_RIGHT:
            selected_bank = min(total_banks - 1, selected_bank + 1)
            client.set_selected_bank(selected_bank)
        elif ord("1") <= key <= ord("9"):
            target_b = key - ord("1")
            if target_b < total_banks:
                selected_bank = target_b
                client.set_selected_bank(selected_bank)

        # Trigger
        elif key == ord(" "):
            client.trigger_pad_button(selected_slot)
            status_msg = f"Triggered Pad slot #{selected_slot + 1}"

        # Rename
        elif key in (ord("n"), ord("N"), 10, 13):
            init_val = str(cur_node.props.get("padName", "")) if cur_node else f"Pad #{selected_slot + 1}"
            val = prompt_string(stdscr, "Pad Name", init_val)
            if val:
                client.rename_pad(cur_pad_idx, val)
                status_msg = f"Updated Pad Name -> {val}"

        # Cycle Color
        elif key in (ord("c"), ord("C")):
            path = client.get_pad_path(cur_pad_idx)
            if path:
                cur_c = int(cur_node.props.get("padColourIndex", 0)) if cur_node else 0
                new_c = (cur_c + 1) % len(PAD_COLOUR_DEFS)
                client.set_property(path, "padColourIndex", new_c, type_tag=VarType.INT32)
                status_msg = f"Pad Color -> {PAD_COLOUR_DEFS[new_c][1]}"
            else:
                client.add_pad_node(cur_pad_idx, f"Pad #{selected_slot + 1}")

        # Cycle Type
        elif key in (ord("t"), ord("T")):
            path = client.get_pad_path(cur_pad_idx)
            if path:
                cur_t = int(cur_node.props.get("padType", 1)) if cur_node else 1
                t_keys = [t[0] for t in PAD_TYPE_OPTIONS]
                idx = (t_keys.index(cur_t) + 1) % len(t_keys) if cur_t in t_keys else 0
                new_t = t_keys[idx]
                client.set_property(path, "padType", new_t, type_tag=VarType.INT32)
                status_msg = f"Pad Type -> {PAD_TYPE_NAMES.get(new_t, 'Pad')}"

        # Cycle Play Mode
        elif key in (ord("m"), ord("M")):
            path = client.get_pad_path(cur_pad_idx)
            if path:
                cur_m = int(cur_node.props.get("padPlayMode", 0)) if cur_node else 0
                new_m = (cur_m + 1) % 3
                client.set_property(path, "padPlayMode", new_m, type_tag=VarType.INT32)
                status_msg = f"Play Mode -> {PLAY_MODE_NAMES.get(new_m, 'One-Shot')}"

        # Adjust Gain
        elif key in (ord("+"), ord("=")):
            path = client.get_pad_path(cur_pad_idx)
            if path and cur_node:
                cur_g = float(cur_node.props.get("padGain", 0.0))
                new_g = min(12.0, cur_g + 1.0)
                client.set_property(path, "padGain", new_g, type_tag=VarType.FLOAT64)
                status_msg = f"Pad Gain -> {new_g:+.1f} dB"
        elif key in (ord("-"), ord("_")):
            path = client.get_pad_path(cur_pad_idx)
            if path and cur_node:
                cur_g = float(cur_node.props.get("padGain", 0.0))
                new_g = max(-24.0, cur_g - 1.0)
                client.set_property(path, "padGain", new_g, type_tag=VarType.FLOAT64)
                status_msg = f"Pad Gain -> {new_g:+.1f} dB"

        # Toggle Loop
        elif key in (ord("l"), ord("L")):
            path = client.get_pad_path(cur_pad_idx)
            if path and cur_node:
                cur_l = not bool(cur_node.props.get("padLoop", False))
                client.set_property(path, "padLoop", cur_l, type_tag=VarType.BOOL_TRUE if cur_l else VarType.BOOL_FALSE)
                status_msg = f"Pad Loop -> {'ENABLED' if cur_l else 'DISABLED'}"

        # Toggle Replay
        elif key in (ord("r"), ord("R")):
            path = client.get_pad_path(cur_pad_idx)
            if path and cur_node:
                cur_r = not bool(cur_node.props.get("padReplay", True))
                client.set_property(path, "padReplay", cur_r, type_tag=VarType.BOOL_TRUE if cur_r else VarType.BOOL_FALSE)
                status_msg = f"Pad Replay -> {'ENABLED' if cur_r else 'DISABLED'}"

        # Clear / Delete Pad
        elif key in (ord("d"), ord("D")):
            if client.get_pad_path(cur_pad_idx):
                client.remove_pad_node(cur_pad_idx)
                status_msg = f"Deleted Pad #{cur_pad_idx + 1}"

        # Upload Audio
        elif key in (ord("u"), ord("U")):
            path_str = prompt_string(stdscr, "Local Audio File Path")
            if path_str:
                local_path = Path(path_str).expanduser().resolve()
                if not local_path.is_file():
                    status_msg = f"Error: File not found ({path_str})"
                else:
                    safe_addstr(stdscr, max_y - 2, 2, "Uploading audio to RØDECaster eMMC... Please wait...", c_title)
                    stdscr.refresh()
                    try:
                        dest_file, safe_stem = mount_mgr.upload_pad_audio(cur_pad_idx, local_path)
                        p_path = client.get_pad_path(cur_pad_idx)
                        if p_path:
                            client.set_property(p_path, "padFilePath", dest_file, type_tag=VarType.STRING)
                            client.set_property(p_path, "padName", safe_stem, type_tag=VarType.STRING)
                            client.set_property(p_path, "padType", 1, type_tag=VarType.INT32)
                        else:
                            client.add_pad_node(cur_pad_idx, safe_stem, dest_file, pad_type=1)
                        status_msg = f"Successfully uploaded {local_path.name} to pad #{cur_pad_idx + 1}!"
                    except Exception as exc:
                        status_msg = f"Upload failed: {exc}"


# --- Main Live Dashboard View ---

def draw_dashboard(stdscr: curses.window, client: RodecasterClient) -> None:
    curses.curs_set(0)
    stdscr.nodelay(True)

    if curses.has_colors():
        curses.start_color()
        curses.use_default_colors()
        curses.init_pair(1, curses.COLOR_CYAN, -1)
        curses.init_pair(2, curses.COLOR_GREEN, -1)
        curses.init_pair(3, curses.COLOR_YELLOW, -1)
        curses.init_pair(4, curses.COLOR_RED, -1)
        curses.init_pair(5, curses.COLOR_MAGENTA, -1)
        curses.init_pair(6, curses.COLOR_BLACK, curses.COLOR_GREEN)   # Solid active toggle pad & SOLO
        curses.init_pair(7, curses.COLOR_BLACK, curses.COLOR_CYAN)    # Progressive playing fill
        curses.init_pair(8, curses.COLOR_BLACK, curses.COLOR_RED)     # Momentary / Mute active

    c_title = curses.color_pair(1) | curses.A_BOLD
    c_green = curses.color_pair(2)
    c_warn = curses.color_pair(3)
    c_red = curses.color_pair(4) | curses.A_BOLD
    c_pad = curses.color_pair(5) | curses.A_BOLD
    c_solid_green = curses.color_pair(6) | curses.A_BOLD
    c_pad_prog = curses.color_pair(7) | curses.A_BOLD
    c_momentary = curses.color_pair(8) | curses.A_BOLD

    selected_bank = 0

    while True:
        ch = stdscr.getch()
        if ch in (ord("q"), ord("Q"), 27):
            break
        if ch in (ord("e"), ord("E")):
            run_pad_editor(stdscr, client)
            continue
        if ch in (ord("s"), ord("S")):
            with client.lock:
                if client.root:
                    with open("sync_tree_dump.json", "w", encoding="utf-8") as f:
                        json.dump(client.root.to_dict(), f, indent=2)
        if ord("1") <= ch <= ord("9"):
            target_b = ch - ord("1")
            if target_b < client.profile.max_user_banks:
                client.set_selected_bank(target_b)

        stdscr.erase()
        max_y, max_x = stdscr.getmaxyx()

        with client.lock:
            root = client.root
            if root is None:
                safe_addstr(stdscr, 1, 2, "Waiting for RØDECaster synchronization...", c_warn)
                stdscr.refresh()
                time.sleep(0.05)
                continue

            phys_node = root.resolve_path([0])
            sys_node = client.get_system_node()
            gui_node = root.resolve_path([7])
            pads_path = PathResolver.resolve_path(root, "SOUNDPADS") or [666]
            pads_root = root.resolve_path(pads_path)

            model_name = client.system_name
            fw_ver = client.firmware_version
            serial = client.serial_number
            board_type = client.profile.board_type
            selected_mix = int(sys_node.props.get("systemMixSelected", 13)) if sys_node else 13
            if gui_node:
                selected_bank = int(gui_node.props.get("selectedBank", selected_bank))

            emerg_path = PathResolver.resolve_path(root, "EMERGENCYMUTE")
            emerg_node = root.resolve_path(emerg_path) if emerg_path else None
            emerg_mute = bool(emerg_node.props.get("emergencyMuteActive", False)) if emerg_node else False

            channels = [c for c in root.children if c.type_name == "CHANNEL"]
            mixes = [c for c in root.children if c.type_name == "MIX"]
            meters = [c for c in phys_node.children if c.type_name == "METER"] if phys_node else []
            pots = [c for c in phys_node.children if c.type_name in ("POT", "YPOT")] if phys_node else []

        # Header
        header = f" {model_name} (FW {fw_ver} | SN {serial}) | [E] Edit SMART Pads  [1-9] Bank  [S] Save Dump  [Q] Quit "
        safe_addstr(stdscr, 0, 0, "=" * (max_x - 1), c_title)
        safe_addstr(stdscr, 1, 1, header, c_red if emerg_mute else c_title)
        safe_addstr(stdscr, 2, 0, "=" * (max_x - 1), c_title)

        if emerg_mute:
            safe_addstr(stdscr, 3, 2, "*** EMERGENCY MASTER MUTE IS ACTIVE ***", c_red)

        # --- Section 1: Active Channels, Live Mix Levels, Solo & Mute (Proof-of-Concept Layout) ---
        num_mixes = 13
        mix_col = 1 if selected_mix == 13 else max(0, min(selected_mix, num_mixes - 1))

        row = 4 if not emerg_mute else 5
        mix_label = "MAIN MIX" if mix_col == 1 else f"SUBMIX {mix_col}"
        safe_addstr(stdscr, row, 2, f"MIXER CHANNELS ({mix_label})", c_title)
        row += 1
        bar_h = 10
        col_w = 10

        seen_sources: set[int] = set()
        active_strips: list[tuple[int, Any]] = []
        for ch_idx, ch_node in enumerate(channels):
            src_id = int(ch_node.props.get("channelInputSource", -1))
            if src_id != -1 and src_id not in seen_sources:
                seen_sources.add(src_id)
                active_strips.append((ch_idx, ch_node))

        phys_count = client.profile.physical_faders

        for disp_idx, (ch_idx, ch_node) in enumerate(active_strips):
            x = 2 + disp_idx * col_w + (2 if disp_idx >= phys_count else 0)
            if x + col_w >= max_x:
                break

            src_id = int(ch_node.props.get("channelInputSource", -1))
            label = INPUT_SOURCE_NAMES.get(src_id, f"IN {src_id}")

            mix_idx = src_id * num_mixes + mix_col
            mix_node = mixes[mix_idx] if 0 <= mix_idx < len(mixes) else None

            level_ratio = 0.0
            muted = bool(ch_node.props.get("channelOutputMute", False)) or emerg_mute
            soloed = bool(ch_node.props.get("channelCueEnable", False))

            if mix_node is not None:
                level_ratio = parse_level(mix_node.props.get("mixLevelWithAnchor", 0.0), 0.0, 1.0)
                if not bool(mix_node.props.get("mixDisabled", False)):
                    muted = muted or bool(mix_node.props.get("mixMute", False))

            m_ratio = 0.0
            if ch_idx < len(meters):
                mprops = meters[ch_idx].props
                m_ratio = max(
                    parse_level(mprops.get("meterLevelL", 0.0), 0.0, 1.0),
                    parse_level(mprops.get("meterLevelR", 0.0), 0.0, 1.0),
                )

            f_col = render_vbar(bar_h, level_ratio, "█", "│")
            m_col = render_vbar(bar_h, m_ratio, "▒", " ")

            strip_attr = c_red if muted else (c_green if soloed else c_title)
            safe_addstr(stdscr, row, x, f"{label:^8}", strip_attr)
            for r in range(bar_h):
                bar_attr = c_red if (bar_h - 1 - r) >= bar_h - 2 else c_green
                safe_addstr(stdscr, row + 1 + r, x + 2, f_col[r] * 2, c_warn if muted else c_title)
                safe_addstr(stdscr, row + 1 + r, x + 5, m_col[r], bar_attr)

            pct_str = f"{int(round(level_ratio * 100)):3d}%"
            safe_addstr(stdscr, row + bar_h + 1, x + 2, f"{pct_str:^5}", c_warn if muted else 0)

            # [S] Solo (Green) and [M] Mute (Red)
            safe_addstr(stdscr, row + bar_h + 2, x + 1, "[S]", c_solid_green if soloed else curses.A_DIM)
            safe_addstr(stdscr, row + bar_h + 2, x + 5, "[M]", c_red if muted else curses.A_DIM)

        # --- Section 2: Encoders / Pots ---
        pot_row = row + bar_h + 4
        if pots and pot_row + 2 < max_y:
            safe_addstr(stdscr, pot_row, 2, "HEADPHONE / MONITOR POTS", c_title)
            for idx, pnode in enumerate(pots[:5]):
                px = 2 + idx * 21
                if px + 19 >= max_x:
                    break
                p_ratio = parse_level(
                    pnode.props.get("potLevel", 0),
                    float(pnode.props.get("potMin", 0)),
                    float(pnode.props.get("potMax", 127)),
                )
                tag = "ENC" if pnode.type_name == "YPOT" else f"HP{idx + 1}"
                safe_addstr(stdscr, pot_row + 1, px, f"{tag:<4}[{render_hbar(10, p_ratio)}]", c_green)

        # --- Section 3: SMART Pads Underneath (Bank Tiles with Progress Bars) ---
        pad_row = pot_row + 3
        all_pads = [c for c in pads_root.children if c.type_name == "PAD"] if pads_root else []
        if pad_row + 2 < max_y:
            pads_by_idx = {int(p.props.get("padIdx", -1)): p for p in all_pads}
            prof = client.profile
            slots_per_bank = prof.pads_per_bank
            cols = prof.pad_cols
            rows = prof.pad_rows

            bank_label = f"SMART PADS (BANK {selected_bank + 1}/{prof.max_user_banks})"
            safe_addstr(stdscr, pad_row, 2, bank_label, c_title)

            tile_w = 20
            for r_off in range(rows):
                for c_off in range(cols):
                    slot = (c_off * rows + r_off) if board_type == 1 else (r_off * cols + c_off)
                    disp_num = r_off * cols + c_off + 1
                    y = pad_row + 1 + r_off * 3
                    x = 2 + c_off * (tile_w + 2)
                    if y + 1 >= max_y - 1 or x + tile_w >= max_x:
                        continue

                    target_pad_idx = selected_bank * slots_per_bank + slot
                    pnode = pads_by_idx.get(target_pad_idx)
                    inner_w = tile_w - 2

                    if pnode is None:
                        safe_addstr(stdscr, y, x, f" {disp_num}: {'(Empty)':<{tile_w - 5}} ", curses.A_DIM)
                        safe_addstr(stdscr, y + 1, x, f"[{'·' * inner_w}]", curses.A_DIM)
                        continue

                    pname = str(pnode.props.get("padName") or f"Pad {disp_num}")[: tile_w - 6]
                    active = bool(pnode.props.get("padActive", False))
                    play_mode = int(pnode.props.get("padPlayMode", 0))
                    pad_type = int(pnode.props.get("padType", 1))
                    progress = max(0.0, min(1.0, float(pnode.props.get("padProgress", 0.0) or 0.0)))

                    title_line = f" {disp_num}: {pname:<{tile_w - 5}} "

                    if progress > 0.001:
                        fill_cols = int(round(progress * inner_w))
                        bar_text = f"[{render_hbar(inner_w, progress)}]"
                        safe_addstr(stdscr, y, x, title_line, c_pad_prog)
                        safe_addstr(stdscr, y + 1, x, "[", c_title)
                        safe_addstr(stdscr, y + 1, x + 1, bar_text[1 : 1 + fill_cols], c_pad_prog)
                        safe_addstr(stdscr, y + 1, x + 1 + fill_cols, bar_text[1 + fill_cols : -1], c_pad)
                        safe_addstr(stdscr, y + 1, x + tile_w - 1, "]", c_title)
                    elif active:
                        if pad_type == 3 or play_mode == 1:
                            badge = f"[{' HELD ':^{inner_w}}]"
                            safe_addstr(stdscr, y, x, title_line, c_momentary)
                            safe_addstr(stdscr, y + 1, x, badge, c_momentary)
                        else:
                            badge = f"[{' ACTIVE ':^{inner_w}}]"
                            safe_addstr(stdscr, y, x, title_line, c_solid_green)
                            safe_addstr(stdscr, y + 1, x, badge, c_solid_green)
                    else:
                        idle_bar = f"[{'·' * inner_w}]"
                        safe_addstr(stdscr, y, x, title_line, c_pad)
                        safe_addstr(stdscr, y + 1, x, idle_bar, c_pad)

        stdscr.refresh()
        time.sleep(0.03)


def run_mixer_tui(client: Optional[RodecasterClient] = None) -> None:
    """Launch live curses mixer dashboard with integrated SMART pad editor."""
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
