"""
RØDECaster Linux Companion - Configuration Preset Manager.
Save and restore complete console configurations (SMART pads, custom colors,
fader mixes, and headphone monitoring levels) to/from JSON presets.
MIT License.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from opencaster import __version__
from opencaster.core.binary import VarType
from opencaster.core.client import RodecasterClient
from opencaster.core.schema import PathResolver


def export_preset(client: RodecasterClient, file_path: Path) -> dict[str, Any]:
    """Export the current console configuration to a JSON preset file."""
    with client.lock:
        root = client.root
        if not root:
            raise RuntimeError("No SyncTree loaded from RØDECaster.")

        preset: dict[str, Any] = {
            "version": __version__,
            "timestamp": time.time(),
            "model": client.system_name,
            "firmware": client.firmware_version,
            "serial": client.serial_number,
            "pads": [],
            "input_colors": {},
            "channels": [],
            "pots": [],
        }

        # 1. SMART Pads
        pads_path = PathResolver.resolve_path(root, "SOUNDPADS")
        pads_root = root.resolve_path(pads_path) if pads_path else None
        if pads_root:
            for p in pads_root.children:
                pad_data = {
                    "padIdx": p.props.get("padIdx"),
                    "padName": p.props.get("padName"),
                    "padType": p.props.get("padType"),
                    "padColourIndex": p.props.get("padColourIndex"),
                    "padPlayMode": p.props.get("padPlayMode"),
                    "padLoop": p.props.get("padLoop"),
                    "padReplay": p.props.get("padReplay"),
                    "padGain": p.props.get("padGain"),
                    "padFilePath": p.props.get("padFilePath"),
                }
                preset["pads"].append(pad_data)

        # 2. Input Colors
        for path, node in root.find_all("INPUTSOURCE"):
            src_id = int(node.props.get("inputId", -1))
            col = str(node.props.get("inputColour", ""))
            if src_id != -1 and col:
                preset["input_colors"][str(src_id)] = col

        # 3. Channels (Mute, Solo, Pan)
        channels = [c for c in root.children if c.type_name == "CHANNEL"]
        for idx, ch in enumerate(channels):
            src_id = int(ch.props.get("channelInputSource", -1))
            if src_id != -1:
                preset["channels"].append({
                    "channelIdx": idx,
                    "inputSource": src_id,
                    "mute": bool(ch.props.get("channelOutputMute", False)),
                    "solo": bool(ch.props.get("channelCueEnable", False)),
                    "pan": float(ch.props.get("channelPan", 0.5)),
                })

        # 4. Pots
        phys = root.resolve_path([0])
        if phys:
            pots = [c for c in phys.children if c.type_name in ("POT", "YPOT")]
            for idx, p in enumerate(pots):
                preset["pots"].append({
                    "potIdx": idx,
                    "level": int(p.props.get("potLevel", 0)),
                })

    with open(file_path, "w", encoding="utf-8") as f:
        json.dump(preset, f, indent=2)

    return preset


def import_preset(client: RodecasterClient, file_path: Path) -> dict[str, Any]:
    """Load and apply a saved JSON preset configuration to the console."""
    with open(file_path, "r", encoding="utf-8") as f:
        preset: dict[str, Any] = json.load(f)

    # 1. Apply Input Colors
    input_colors = preset.get("input_colors", {})
    with client.lock:
        root = client.root
        if not root:
            raise RuntimeError("No SyncTree loaded from RØDECaster.")

        for path, node in root.find_all("INPUTSOURCE"):
            src_id = str(node.props.get("inputId", -1))
            if src_id in input_colors:
                client.set_property(path, "inputColour", input_colors[src_id], type_tag=VarType.STRING)

    # 2. Apply Channel Mute, Solo, and Pan
    for ch in preset.get("channels", []):
        ch_idx = ch.get("channelIdx")
        if ch_idx is not None:
            with client.lock:
                root = client.root
                channels = [c for c in root.children if c.type_name == "CHANNEL"] if root else []
                if ch_idx < len(channels):
                    for c_pos, child in enumerate(root.children):
                        if child is channels[ch_idx]:
                            if "mute" in ch:
                                client.set_channel_mute(c_pos, ch["mute"])
                            if "solo" in ch:
                                client.set_channel_solo(c_pos, ch["solo"])
                            if "pan" in ch:
                                client.set_property([c_pos], "channelPan", float(ch["pan"]), type_tag=VarType.FLOAT64)
                            break

    # 3. Apply Pots
    for p in preset.get("pots", []):
        pot_idx = p.get("potIdx")
        level = p.get("level")
        if pot_idx is not None and level is not None:
            with client.lock:
                root = client.root
                phys = root.resolve_path([0]) if root else None
                if phys:
                    pot_children = [i for i, c in enumerate(phys.children) if c.type_name in ("POT", "YPOT")]
                    if pot_idx < len(pot_children):
                        path = [0, pot_children[pot_idx]]
                        client.set_property(path, "potLevel", int(level), type_tag=VarType.INT32)

    # 4. Apply SMART Pads
    with client.lock:
        root = client.root
        pads_path = PathResolver.resolve_path(root, "SOUNDPADS") if root else None
        pads_root = root.resolve_path(pads_path) if (root and pads_path) else None
        existing_pads = {int(p.props.get("padIdx", -1)): pos for pos, p in enumerate(pads_root.children)} if pads_root else {}

    for pad_data in preset.get("pads", []):
        pidx = pad_data.get("padIdx")
        if pidx is None:
            continue

        if pidx in existing_pads:
            child_pos = existing_pads[pidx]
        else:
            child_pos = client.add_pad_node(pidx, pad_data.get("padName", ""))

        target_path = pads_path + [child_pos]
        if "padName" in pad_data:
            client.set_property(target_path, "padName", str(pad_data["padName"]), type_tag=VarType.STRING)
        if "padType" in pad_data:
            client.set_property(target_path, "padType", int(pad_data["padType"]), type_tag=VarType.INT32)
        if "padColourIndex" in pad_data:
            client.set_property(target_path, "padColourIndex", int(pad_data["padColourIndex"]), type_tag=VarType.INT32)
        if "padPlayMode" in pad_data:
            client.set_property(target_path, "padPlayMode", int(pad_data["padPlayMode"]), type_tag=VarType.INT32)
        if "padLoop" in pad_data:
            v = bool(pad_data["padLoop"])
            client.set_property(target_path, "padLoop", v, type_tag=VarType.BOOL_TRUE if v else VarType.BOOL_FALSE)
        if "padReplay" in pad_data:
            v = bool(pad_data["padReplay"])
            client.set_property(target_path, "padReplay", v, type_tag=VarType.BOOL_TRUE if v else VarType.BOOL_FALSE)
        if "padGain" in pad_data:
            client.set_property(target_path, "padGain", float(pad_data["padGain"]), type_tag=VarType.FLOAT64)

    return preset
