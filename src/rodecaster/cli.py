"""
RØDECaster Linux Companion - Unified CLI & Application Entrypoint.
MIT License.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Optional

from rodecaster import __version__
from rodecaster.core.client import RodecasterClient
from rodecaster.core.schema import INPUT_SOURCE_NAMES, PathResolver, TRANSFER_MODES


def cmd_gui(args: argparse.Namespace) -> int:
    """Launch the PySide6 desktop companion application."""
    from rodecaster.gui.app import launch_gui
    return launch_gui()


def cmd_tui(args: argparse.Namespace) -> int:
    """Launch curses live mixer dashboard."""
    from rodecaster.tui.mixer_tui import run_mixer_tui
    run_mixer_tui()
    return 0


def cmd_pads(args: argparse.Namespace) -> int:
    """Launch curses SMART pad editor."""
    from rodecaster.tui.pads_tui import run_pads_tui
    run_pads_tui()
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    """Query and print hardware console status."""
    client = RodecasterClient()
    try:
        client.connect(timeout=3.0)
    except Exception as exc:
        print(f"Error connecting to RØDECaster: {exc}", file=sys.stderr)
        return 1

    try:
        print("=" * 60)
        print(f"RØDECaster Linux Companion v{__version__}")
        print("=" * 60)
        print(f"Model:            {client.system_name}")
        print(f"Firmware Version: {client.firmware_version}")
        print(f"Serial Number:    {client.serial_number}")
        mode = client.transfer_mode
        print(f"Transfer Mode:    {mode} ({TRANSFER_MODES.get(mode, 'Unknown')})")

        with client.lock:
            root = client.root
            if not root:
                return 0

            phys = root.resolve_path([0])
            channels = [c for c in root.children if c.type_name == "CHANNEL"]
            mixes = [c for c in root.children if c.type_name == "MIX"]
            pads_path = PathResolver.resolve_path(root, "SOUNDPADS")
            pads_root = root.resolve_path(pads_path) if pads_path else None
            pads = [c for c in pads_root.children if c.type_name == "PAD"] if pads_root else []

        print("\n--- Channels & Faders (Main Mix) ---")
        seen_sources: set[int] = set()
        active_idx = 0
        phys_count = client.profile.physical_faders

        for idx, ch in enumerate(channels):
            src_id = int(ch.props.get("channelInputSource", -1))
            if src_id == -1 or src_id in seen_sources:
                continue
            seen_sources.add(src_id)
            active_idx += 1

            src_name = INPUT_SOURCE_NAMES.get(src_id, f"SRC {src_id}")
            muted = bool(ch.props.get("channelOutputMute", False))
            soloed = bool(ch.props.get("channelCueEnable", False))

            # Mix level (Submix 13 / Main Mix uses column 1)
            mix_idx = src_id * 13 + 1
            mix_node = mixes[mix_idx] if 0 <= mix_idx < len(mixes) else None
            ratio = 0.0
            if mix_node:
                raw_level = mix_node.props.get("mixLevelWithAnchor", 0.0)
                if isinstance(raw_level, str) and "|" in raw_level:
                    raw_level = raw_level.split("|", 1)[0]
                try:
                    ratio = float(raw_level)
                except ValueError:
                    ratio = 0.0
            lvl_127 = int(round(ratio * 127.0))
            pct = int(round(ratio * 100))
            fader_type = "PHYS" if (active_idx <= phys_count) else "VIRT"
            print(f"  [{fader_type}] CH {active_idx:02d} | {src_name:<10} | Level: {lvl_127:>3} ({pct:>3}%) | Mute: {'YES' if muted else ' NO'} | Solo: {'YES' if soloed else ' NO'}")

        print(f"\n--- SMART Pads ({len(pads)} configured) ---")
        for p in pads:
            pidx = int(p.props.get("padIdx", -1))
            pname = p.props.get("padName", "")
            gain = float(p.props.get("padGain", 0.0))
            print(f"  Pad #{pidx + 1:02d}: {pname:<16} (Gain: {gain:+.1f} dB)")
        print("=" * 60)
        return 0
    finally:
        client.close()


def cmd_trigger(args: argparse.Namespace) -> int:
    """Trigger SMART pad playback from command line / scripts."""
    slot = args.slot
    # If 1-indexed (1..6 or 1..8), convert to 0-based
    if slot > 0:
        slot -= 1

    client = RodecasterClient()
    try:
        client.connect(timeout=3.0)
        # Determine target bank: user specified or console's active bank
        if getattr(args, "bank", None) is not None and args.bank > 0:
            target_bank = args.bank - 1
        else:
            gui_path = PathResolver.resolve_path(client.root, "GUI") or [7]
            gui_node = client.root.resolve_path(gui_path) if client.root else None
            target_bank = int(gui_node.props.get("selectedBank", 0)) if gui_node else 0

        pad_idx = target_bank * client.profile.pads_per_bank + slot
        ok = client.trigger_pad(pad_idx, sync=True)
        if ok:
            print(f"Triggered SMART Pad #{slot + 1} (Bank {target_bank + 1}) successfully.")
            return 0
        else:
            print(f"Error: Invalid pad slot #{slot + 1}.", file=sys.stderr)
            return 1
    finally:
        client.close()


def cmd_mode(args: argparse.Namespace) -> int:
    """Switch USB transfer mode."""
    mode_arg = str(args.mode).lower()
    mode_map = {"0": 0, "normal": 0, "1": 1, "sd": 1, "2": 2, "emmc": 2}
    if mode_arg not in mode_map:
        print(f"Error: Invalid mode '{args.mode}'. Choose 0 (normal), 1 (sd), or 2 (emmc).", file=sys.stderr)
        return 1

    target = mode_map[mode_arg]
    client = RodecasterClient()
    try:
        client.connect(timeout=3.0)
        client.set_transfer_mode(target)
        print(f"Set transferModeType = {target} ({TRANSFER_MODES.get(target, 'Unknown')}).")
        time.sleep(0.5)
        return 0
    finally:
        client.close()


def cmd_dump(args: argparse.Namespace) -> int:
    """Dump the entire in-memory SyncTree as JSON snapshot."""
    client = RodecasterClient()
    try:
        client.connect(timeout=4.0)
        with client.lock:
            if not client.root:
                print("Error: No SyncTree received from console.", file=sys.stderr)
                return 1
            data = client.root.to_dict()

        out_path = Path(args.output)
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        print(f"Saved full SyncTree snapshot ({len(json.dumps(data))} bytes) to: {out_path}")
        return 0
    finally:
        client.close()


def cmd_listen(args: argparse.Namespace) -> int:
    """
    Stream live hardware events to stdout as newline-delimited JSON.
    Ideal for external automation (OBS, Stream Deck, Home Assistant).
    """
    client = RodecasterClient()
    try:
        client.connect(timeout=4.0)
        print(f"# Listening to hardware events from {client.system_name}... (Press Ctrl+C to stop)", file=sys.stderr)

        def _on_event(event_type: str, data: dict) -> None:
            msg = {"timestamp": time.time(), "event": event_type, "data": data}
            print(json.dumps(msg), flush=True)

        client.subscribe_hardware_events(_on_event)
        while True:
            time.sleep(0.5)
    except KeyboardInterrupt:
        return 0
    finally:
        client.close()


def cmd_install_rules(args: argparse.Namespace) -> int:
    """Install udev rules to allow non-root access to RØDECaster HID endpoints."""
    rule_src = Path(__file__).resolve().parent.parent.parent / "udev" / "70-rodecaster.rules"
    rule_dst = Path("/etc/udev/rules.d/70-rodecaster.rules")

    if not rule_src.is_file():
        # Fallback inline rule
        content = (
            '# RØDECaster Duo, Pro II, and Pro vendor HID interface rules (VID: 0x19F7)\n'
            'SUBSYSTEM=="hidraw", ATTRS{idVendor}=="19f7", MODE="0666", TAG+="uaccess"\n'
            'SUBSYSTEM=="usb", ATTRS{idVendor}=="19f7", MODE="0666", TAG+="uaccess"\n'
        )
    else:
        content = rule_src.read_text(encoding="utf-8")

    if os.geteuid() != 0:
        print("Root privileges required to install udev rules. Running with sudo...")
        res = subprocess.run(["sudo", "tee", str(rule_dst)], input=content, text=True, check=False)
        if res.returncode != 0:
            return 1
        subprocess.run(["sudo", "udevadm", "control", "--reload-rules"], check=False)
        subprocess.run(["sudo", "udevadm", "trigger"], check=False)
    else:
        rule_dst.write_text(content, encoding="utf-8")
        subprocess.run(["udevadm", "control", "--reload-rules"], check=False)
        subprocess.run(["udevadm", "trigger"], check=False)

    print(f"Successfully installed udev rules to {rule_dst} and reloaded.")
    return 0


def cmd_drain(args: argparse.Namespace) -> int:
    """Internal helper: keeps HID endpoint polled until device is idle."""
    from rodecaster.core.client import drain_hid_endpoint
    drain_hid_endpoint(idle_timeout=1.2, max_duration=getattr(args, "timeout", 300.0))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="rodecaster",
        description="RØDECaster Linux Companion - GUI, TUI, and Scripting Tools for RØDECaster Duo & Pro II.",
    )
    parser.add_argument("-v", "--version", action="version", version=f"%(prog)s {__version__}")

    subparsers = parser.add_subparsers(dest="command", help="Available subcommands")

    # GUI
    p_gui = subparsers.add_parser("gui", help="Launch desktop GUI application (Default)")
    p_gui.set_defaults(func=cmd_gui)

    # TUI
    p_tui = subparsers.add_parser("tui", help="Launch curses live mixer dashboard in terminal")
    p_tui.set_defaults(func=cmd_tui)

    # Pads
    p_pads = subparsers.add_parser("pads", help="Launch curses SMART pad configurator in terminal")
    p_pads.set_defaults(func=cmd_pads)

    # Status
    p_status = subparsers.add_parser("status", help="Print mixer faders, mute/solo, and pad status")
    p_status.set_defaults(func=cmd_status)

    # Trigger
    p_trig = subparsers.add_parser("trigger", help="Trigger SMART pad playback")
    p_trig.add_argument("slot", type=int, help="SMART pad number (1..6 on Duo, 1..8 on Pro II)")
    p_trig.add_argument("-b", "--bank", type=int, default=None, help="Target bank number (1..8, default: current active bank)")
    p_trig.set_defaults(func=cmd_trigger)

    # Mode
    p_mode = subparsers.add_parser("mode", help="Switch USB transfer mode")
    p_mode.add_argument("mode", help="Target mode: 0/normal, 1/sd, or 2/emmc")
    p_mode.set_defaults(func=cmd_mode)

    # Dump
    p_dump = subparsers.add_parser("dump", help="Export in-memory SyncTree snapshot to JSON")
    p_dump.add_argument("-o", "--output", default="sync_tree_dump.json", help="Output file path (default: sync_tree_dump.json)")
    p_dump.set_defaults(func=cmd_dump)

    # Listen
    p_listen = subparsers.add_parser("listen", help="Stream hardware events as JSON (for OBS/scripts)")
    p_listen.set_defaults(func=cmd_listen)

    # Install Rules
    p_rules = subparsers.add_parser("install-rules", help="Install udev permissions rules for RØDECaster")
    p_rules.set_defaults(func=cmd_install_rules)

    # Internal drain helper
    p_drain = subparsers.add_parser("_drain", help=argparse.SUPPRESS)
    p_drain.add_argument("--timeout", type=float, default=300.0)
    p_drain.set_defaults(func=cmd_drain)

    args = parser.parse_args()

    if args.command is None:
        # Default behavior: launch GUI if graphical display exists, otherwise show status
        if os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"):
            return cmd_gui(args)
        else:
            return cmd_status(args)

    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
