"""
rodecaster_tui.py
Live ASCII terminal dashboard for RØDECaster Duo / Pro II via SyncTree.
"""

from __future__ import annotations

import curses
import json
import sys
import time
from typing import Any
from rodecaster_sync import RodecasterSyncClient, ValueTree

INPUT_SOURCE_NAMES = {
    -1: "NONE",
    0: "MIC 1",
    1: "MIC 2",
    2: "MIC 2",
    3: "MIC 4",
    4: "INST 1",
    5: "INST 2",
    6: "LINE",
    7: "USB 1",
    8: "CHAT",
    9: "USB 2",
    10: "BT",
    11: "PADS",
    12: "WRLS 1",
    13: "WRLS 2",
}

def tree_to_dict(node: ValueTree, path: list[int] | None = None) -> dict[str, Any]:
    cur_path = [] if path is None else path
    return {
        "path": cur_path,
        "type": node.type_name,
        "props": {
            k: (v.hex() if isinstance(v, (bytes, bytearray)) else v)
            for k, v in node.props.items()
        },
        "children": [tree_to_dict(c, cur_path + [i]) for i, c in enumerate(node.children)],
    }

def parse_level(val: Any, min_v: float = 0.0, max_v: float = 1.0) -> float:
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
    filled = int(round(max(0.0, min(1.0, ratio)) * height))
    return [fill_char if (height - 1 - row) < filled else empty_char for row in range(height)]

def render_hbar(width: int, ratio: float, fill_char: str = "█", empty_char: str = "░") -> str:
    filled = int(round(max(0.0, min(1.0, ratio)) * width))
    return fill_char * filled + empty_char * (width - filled)

def safe_addstr(win: curses.window, y: int, x: int, text: str, attr: int = 0) -> None:
    max_y, max_x = win.getmaxyx()
    if y < 0 or y >= max_y or x >= max_x:
        return
    clipped = text[: max(0, max_x - x - 1)]
    if clipped:
        try:
            win.addstr(y, x, clipped, attr)
        except curses.error:
            pass

def draw_dashboard(stdscr: curses.window, client: RodecasterSyncClient) -> None:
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
        curses.init_pair(8, curses.COLOR_BLACK, curses.COLOR_RED)     # Momentary Censor / Ducking active

    c_title = curses.color_pair(1) | curses.A_BOLD
    c_green = curses.color_pair(2)
    c_warn = curses.color_pair(3)
    c_red = curses.color_pair(4) | curses.A_BOLD
    c_pad = curses.color_pair(5) | curses.A_BOLD
    c_solid_green = curses.color_pair(6) | curses.A_BOLD
    c_pad_prog = curses.color_pair(7) | curses.A_BOLD
    c_momentary = curses.color_pair(8) | curses.A_BOLD

    while True:
        ch = stdscr.getch()
        if ch in (ord("q"), ord("Q"), 27):
            break
        if ch in (ord("s"), ord("S")):
            with client.lock:
                if client.root:
                    with open("sync_tree_dump.json", "w", encoding="utf-8") as f:
                        json.dump(tree_to_dict(client.root), f, indent=2)

        stdscr.erase()
        max_y, max_x = stdscr.getmaxyx()

        with client.lock:
            root = client.root
            if root is None:
                safe_addstr(stdscr, 1, 2, "Waiting for SyncTree...", c_warn)
                stdscr.refresh()
                time.sleep(0.02)
                continue

            sys_node = root.resolve_path([15])
            gui_node = root.resolve_path([7])
            phys_node = root.resolve_path([0])
            pads_root = root.resolve_path([666])

            model_name = (sys_node.props.get("systemName") if sys_node else None) or client.info.get("product_string", "RØDECaster")
            fw_ver = sys_node.props.get("systemFirmwareVersion", "") if sys_node else ""
            serial = (sys_node.props.get("systemSerialNumber") if sys_node else None) or client.info.get("serial_number", "")
            board_type = int(sys_node.props.get("boardType", 1)) if sys_node else 1
            selected_mix = int(sys_node.props.get("systemMixSelected", 13)) if sys_node else 13
            selected_bank = int(gui_node.props.get("selectedBank", 0)) if gui_node else 0
            emerg_mute = bool(root.resolve_path([5]).props.get("emergencyMuteActive", False)) if root.resolve_path([5]) else False

            header = f" {model_name} (FW {fw_ver} | SN {serial}) | Pkts: {client.packet_count} | [S] Save JSON  [Q] Quit "
            safe_addstr(stdscr, 0, 0, "=" * (max_x - 1), c_title)
            safe_addstr(stdscr, 1, 1, header, c_red if emerg_mute else c_title)
            safe_addstr(stdscr, 2, 0, "=" * (max_x - 1), c_title)

            channels = [c for c in root.children if c.type_name == "CHANNEL"]
            mixes = [c for c in root.children if c.type_name == "MIX"]
            meters = [c for c in phys_node.children if c.type_name == "METER"] if phys_node else []
            pots = [c for c in phys_node.children if c.type_name in ("POT", "YPOT")] if phys_node else []

            # --- Section 1: Active Channels, Live Mix Levels, Solo & Mute ---
            num_mixes = 13
            mix_col = 1 if selected_mix == 13 else max(0, min(selected_mix, num_mixes - 1))

            row = 4
            mix_label = "MAIN MIX" if mix_col == 1 else f"SUBMIX {mix_col}"
            safe_addstr(stdscr, row, 2, f"MIXER CHANNELS ({mix_label})", c_title)
            row += 1
            bar_h = 10
            col_w = 10

            seen_sources: set[int] = set()
            active_strips: list[tuple[int, ValueTree]] = []
            for ch_idx, ch_node in enumerate(channels):
                src_id = int(ch_node.props.get("channelInputSource", -1))
                if src_id != -1 and src_id not in seen_sources:
                    seen_sources.add(src_id)
                    active_strips.append((ch_idx, ch_node))

            phys_count = 4 if board_type == 1 else 6

            for disp_idx, (ch_idx, ch_node) in enumerate(active_strips):
                # Extra 2-char gap separating physical faders from virtual faders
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

                # [S] Solo (Green, Left) and [M] Mute (Red, Right)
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
                    tag = "ENC" if pnode.type_name == "YPOT" else f"HP{idx}"
                    safe_addstr(stdscr, pot_row + 1, px, f"{tag:<4}[{render_hbar(10, p_ratio)}]", c_green)

            # --- Section 3: SMART Pads ---
            pad_row = pot_row + 3
            all_pads = [c for c in pads_root.children if c.type_name == "PAD"] if pads_root else []
            if all_pads and pad_row + 2 < max_y:
                pads_by_idx = {int(p.props.get("padIdx", -1)): p for p in all_pads}
                if board_type == 1:
                    slots_per_bank = 6
                    num_banks = 5
                    cols, rows = 2, 3
                else:
                    slots_per_bank = 8
                    num_banks = 8
                    cols, rows = 4, 2

                bank_idx = max(0, min(selected_bank, num_banks - 1))
                safe_addstr(
                    stdscr,
                    pad_row,
                    2,
                    f"SMART PADS — BANK {bank_idx + 1}/{num_banks}",
                    c_title,
                )

                tile_w = 26
                for r_off in range(rows):
                    for c_off in range(cols):
                        slot = (c_off * rows + r_off) if board_type == 1 else (r_off * cols + c_off)
                        disp_num = r_off * cols + c_off + 1
                        y = pad_row + 1 + r_off * 3
                        x = 2 + c_off * (tile_w + 2)
                        if y + 1 >= max_y - 1 or x + tile_w >= max_x:
                            continue

                        target_pad_idx = bank_idx * slots_per_bank + slot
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
        time.sleep(0.02)

def main() -> None:
    client = RodecasterSyncClient()
    client.connect()
    try:
        if "--dump-tree" in sys.argv:
            with client.lock:
                assert client.root is not None
                with open("sync_tree_dump.json", "w", encoding="utf-8") as f:
                    json.dump(tree_to_dict(client.root), f, indent=2)
            print("Saved complete SyncTree to sync_tree_dump.json")
            return

        curses.wrapper(draw_dashboard, client)
    finally:
        client.close()

if __name__ == "__main__":
    main()

