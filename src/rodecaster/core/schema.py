"""
RØDECaster Linux Companion - Hardware Schema & Device Profiles.
Defines hardware profiles (Duo vs Pro II), channel input sources,
12-color LED palette with RGB values, SMART pad geometries, and dynamic path locators.
MIT License - Extensible design to accommodate firmware changes.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from rodecaster.core.tree import ValueTree

# USB Identifiers
RODE_VID = 0x19F7
RODE_PID_PRO = 0x0030            # RØDECaster Pro / Pro II USB mode
RODE_PID_PRO_II = 0x005C         # RØDECaster Pro II (Default mode)
RODE_PID_PRO_II_ALT = 0x005D     # RØDECaster Pro II (Alternate routing mode)
RODE_PID_DUO = 0x0079            # RØDECaster Duo (Extend Stereo)
RODE_PID_DUO_STEREO = 0x0050     # RØDECaster Duo (Stereo mode)
RODE_PID_DUO_MULTI = 0x0093      # RØDECaster Duo (Multitrack mode)
RODE_PID_DUO_EXT_MULTI = 0x0095  # RØDECaster Duo (Extend Multi mode)
RODE_PID_SYNC = 0x008E           # RØDECaster Sync
RODE_PID_SD_STORAGE = 0x004F     # RØDECaster Mass Storage Mode

# Set of all known RØDECaster Product IDs
RODE_KNOWN_PIDS: set[int] = {
    RODE_PID_PRO,
    RODE_PID_PRO_II,
    RODE_PID_PRO_II_ALT,
    RODE_PID_DUO,
    RODE_PID_DUO_STEREO,
    RODE_PID_DUO_MULTI,
    RODE_PID_DUO_EXT_MULTI,
    RODE_PID_SYNC,
    RODE_PID_SD_STORAGE,
}

VENDOR_USAGE_PAGE = 0xFF00
HANDSHAKE_MAGIC = bytes([0xAD, 0x10, 0xA7, 0xB0])

# Input Sources (channelInputSource)
INPUT_SOURCE_NAMES: dict[int, str] = {
    0: "MIC 1",
    1: "MIC 2 (Pro II)",
    2: "MIC 2",
    3: "MIC 3",
    4: "MIC 4",
    7: "USB 1",
    8: "CHAT",
    9: "USB 2",
    10: "BT",
    11: "PADS",
    -1: "UNASSIGNED",
}

# 12-Color LED Palette (padColourIndex 0..11) with exact Hex and RGB tuples
PAD_COLOR_PALETTE: list[dict[str, str | int | tuple[int, int, int]]] = [
    {"index": 0, "name": "Red", "hex": "#FF2A2A", "rgb": (255, 42, 42)},
    {"index": 1, "name": "Orange", "hex": "#FF7A00", "rgb": (255, 122, 0)},
    {"index": 2, "name": "Amber", "hex": "#FFAA00", "rgb": (255, 170, 0)},
    {"index": 3, "name": "Yellow", "hex": "#FFD700", "rgb": (255, 215, 0)},
    {"index": 4, "name": "Chartreuse", "hex": "#7FFF00", "rgb": (127, 255, 0)},
    {"index": 5, "name": "Green", "hex": "#00E64D", "rgb": (0, 230, 77)},
    {"index": 6, "name": "Cyan", "hex": "#00E5FF", "rgb": (0, 229, 255)},
    {"index": 7, "name": "Blue", "hex": "#1E88E5", "rgb": (30, 136, 229)},
    {"index": 8, "name": "Indigo", "hex": "#3F51B5", "rgb": (63, 81, 181)},
    {"index": 9, "name": "Purple", "hex": "#8E24AA", "rgb": (142, 36, 170)},
    {"index": 10, "name": "Lilac", "hex": "#BA68C8", "rgb": (186, 104, 200)},
    {"index": 11, "name": "Magenta", "hex": "#FF007F", "rgb": (255, 0, 127)},
]

PAD_TYPES: dict[int, str] = {
    1: "Sound Pad",
    2: "Voice Effect",
    3: "Mixer / Censor",
    6: "MIDI / Control",
}

PLAY_MODES: dict[int, str] = {
    0: "One-Shot",
    1: "Momentary (Hold)",
    2: "Toggle / Loop",
}

TRANSFER_MODES: dict[int, str] = {
    0: "Normal Mode (Live Control + Audio)",
    1: "SD Card Transfer Mode",
    2: "eMMC Pad Transfer Mode",
}


@dataclass(frozen=True)
class DeviceProfile:
    """Hardware layout and pad geometry profile."""
    board_type: int
    model_name: str
    physical_faders: int
    virtual_faders: int
    headphone_pots: int
    pad_cols: int
    pad_rows: int
    pads_per_bank: int
    default_visible_banks: int
    max_user_banks: int
    max_user_pad_idx: int

    def pad_slot_to_coords(self, slot: int) -> tuple[int, int]:
        """Convert a 0-based pad slot index in a bank to (row, col)."""
        if self.board_type == 1:
            # Duo: column-major 2 cols x 3 rows (slot = col * 3 + row)
            col = slot // self.pad_rows
            row = slot % self.pad_rows
            return (row, col)
        else:
            # Pro II: row-major 4 cols x 2 rows (slot = row * 4 + col)
            row = slot // self.pad_cols
            col = slot % self.pad_cols
            return (row, col)

    def coords_to_pad_slot(self, row: int, col: int) -> int:
        """Convert (row, col) back to 0-based pad slot index."""
        if self.board_type == 1:
            return col * self.pad_rows + row
        else:
            return row * self.pad_cols + col


PROFILE_DUO = DeviceProfile(
    board_type=1,
    model_name="RØDECaster Duo",
    physical_faders=4,
    virtual_faders=3,
    headphone_pots=2,
    pad_cols=2,
    pad_rows=3,
    pads_per_bank=6,
    default_visible_banks=5,
    max_user_banks=7,
    max_user_pad_idx=41,  # 0..41 are user pads (42..47 reserved for video switcher)
)

PROFILE_PRO_II = DeviceProfile(
    board_type=0,
    model_name="RØDECaster Pro II",
    physical_faders=6,
    virtual_faders=3,
    headphone_pots=4,
    pad_cols=4,
    pad_rows=2,
    pads_per_bank=8,
    default_visible_banks=5,
    max_user_banks=8,
    max_user_pad_idx=63,
)


def get_profile(board_type: int) -> DeviceProfile:
    """Return device profile based on boardType (1=Duo, 0=Pro II / Pro)."""
    return PROFILE_DUO if board_type == 1 else PROFILE_PRO_II


def get_profile_by_pid(product_id: int) -> DeviceProfile:
    """Return device profile inferred from USB Product ID."""
    if product_id in (RODE_PID_PRO, RODE_PID_PRO_II, RODE_PID_PRO_II_ALT):
        return PROFILE_PRO_II
    return PROFILE_DUO


class PathResolver:
    """
    Resolves SyncTree node paths using standard well-known indices with dynamic
    fallback search to withstand firmware updates that re-index nodes.
    """

    WELL_KNOWN = {
        "PHYSICALINTERFACE": [0],
        "EMERGENCYMUTE": [1],
        "GUI": [7],
        "OUTPUT": [10],
        "MASTERCHANNEL": [14],
        "SYSTEM": [15],
        "SOUNDPADS": [666],
        "PADEFFECTS": [669],
    }

    @classmethod
    def resolve_path(cls, root: ValueTree, type_name: str) -> Optional[list[int]]:
        """
        Locate path to a subsystem by type_name. Checks well-known index first,
        then performs recursive search if firmware layout shifted.
        """
        well_known_path = cls.WELL_KNOWN.get(type_name)
        if well_known_path is not None:
            node = root.resolve_path(well_known_path)
            if node is not None and node.type_name == type_name:
                return well_known_path

        match = root.find_first(type_name)
        if match is not None:
            return match[0]
        return None
