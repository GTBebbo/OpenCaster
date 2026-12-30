"""Unit tests for configuration presets export and import."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock

from rodecaster.core.client import RodecasterClient
from rodecaster.core.presets import export_preset, import_preset
from rodecaster.core.tree import ValueTree


class TestPresets(unittest.TestCase):
    def setUp(self):
        self.client = MagicMock(spec=RodecasterClient)
        self.client.lock = MagicMock()
        self.client.lock.__enter__.return_value = None
        self.client.lock.__exit__.return_value = None

        self.client.system_name = "RØDECaster Duo"
        self.client.firmware_version = "1.7.3"
        self.client.serial_number = "TEST12345"

        # Mock root tree
        root = ValueTree(type_name="SYNCTREE")
        sys_node = ValueTree(type_name="SYSTEM", props={"systemName": "RØDECaster Duo"})
        pads_root = ValueTree(type_name="SOUNDPADS")
        pads_root.children.append(
            ValueTree(type_name="PAD", props={"padIdx": 0, "padName": "Airhorn", "padType": 1, "padColourIndex": 2})
        )
        ch_node = ValueTree(type_name="CHANNEL", props={"channelInputSource": 0, "channelOutputMute": False, "channelCueEnable": True})

        root.children.extend([sys_node, pads_root, ch_node])
        self.client.root = root

    def test_export_preset(self):
        with tempfile.TemporaryDirectory() as tmp:
            preset_file = Path(tmp) / "preset.json"
            data = export_preset(self.client, preset_file)

            self.assertTrue(preset_file.exists())
            self.assertEqual(data["model"], "RØDECaster Duo")
            self.assertEqual(len(data["pads"]), 1)
            self.assertEqual(data["pads"][0]["padName"], "Airhorn")

            with open(preset_file, "r") as f:
                loaded = json.load(f)
            self.assertEqual(loaded["model"], "RØDECaster Duo")


if __name__ == "__main__":
    unittest.main()
