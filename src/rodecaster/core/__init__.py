"""
RØDECaster Linux Companion - Core Engine Package.
"""

from rodecaster.core.binary import JuceBinaryReader, JuceBinaryWriter, VarType
from rodecaster.core.client import RodecasterClient
from rodecaster.core.schema import (
    DeviceProfile,
    INPUT_SOURCE_NAMES,
    PAD_COLOR_PALETTE,
    PAD_TYPES,
    PLAY_MODES,
    TRANSFER_MODES,
    get_profile,
)
from rodecaster.core.storage import TransferMountManager
from rodecaster.core.transport import HidDeviceNotFoundError, HidTransport, discover_rodecaster
from rodecaster.core.tree import SyncOpcode, ValueTree

__all__ = [
    "DeviceProfile",
    "HidDeviceNotFoundError",
    "HidTransport",
    "INPUT_SOURCE_NAMES",
    "JuceBinaryReader",
    "JuceBinaryWriter",
    "PAD_COLOR_PALETTE",
    "PAD_TYPES",
    "PLAY_MODES",
    "RodecasterClient",
    "SyncOpcode",
    "TRANSFER_MODES",
    "TransferMountManager",
    "ValueTree",
    "VarType",
    "discover_rodecaster",
    "get_profile",
]
