"""
Unit tests for SMART Pad operations, property schema, and renaming.
"""

from __future__ import annotations

import unittest
from rodecaster.core.client import RodecasterClient
from rodecaster.core.tree import ValueTree
from rodecaster.core.binary import VarType


class DummyTransport:
    def __init__(self) -> None:
        self.sent_payloads: list[bytes] = []

    def send_sync_payload(self, data: bytes) -> bool:
        self.sent_payloads.append(data)
        return True


class TestSmartPads(unittest.TestCase):
    def setUp(self) -> None:
        self.client = RodecasterClient()
        self.client.transport = DummyTransport()
        # Initialize root tree with SOUNDPADS
        self.client.root = ValueTree(
            type_name="ROOT",
            children=[
                ValueTree(
                    type_name="SOUNDPADS",
                    children=[],
                )
            ],
        )

    def test_add_pad_node_has_full_schema(self) -> None:
        pos = self.client.add_pad_node(5, "Intro Jingle", "/path/to/jingle.wav", pad_type=1)
        self.assertEqual(pos, 0)
        pad_path = self.client.get_pad_path(5)
        self.assertIsNotNone(pad_path)

        pad_node = self.client.root.resolve_path(pad_path)
        self.assertIsNotNone(pad_node)
        self.assertEqual(pad_node.props["padName"], "Intro Jingle")
        self.assertEqual(pad_node.props["padIdx"], 5)
        self.assertEqual(pad_node.props["padFilePath"], "/path/to/jingle.wav")
        self.assertEqual(pad_node.props["padTriggerControl"], 5)
        self.assertEqual(pad_node.props["padTriggerChannel"], 1)
        self.assertEqual(pad_node.props["padTriggerOn"], 127)
        self.assertIn("padMixerBackChannelMic2", pad_node.props)
        self.assertIn("padMixerCensorCustom", pad_node.props)
        self.assertIn("padSIPPhoneBookEntry", pad_node.props)

        # Verify prop types
        self.assertEqual(pad_node.prop_types["padName"], VarType.STRING)
        self.assertEqual(pad_node.prop_types["padTriggerControl"], VarType.INT32)

    def test_rename_existing_pad(self) -> None:
        self.client.add_pad_node(2, "Old Name")
        self.client.rename_pad(2, "New Name")
        pad_path = self.client.get_pad_path(2)
        node = self.client.root.resolve_path(pad_path)
        self.assertEqual(node.props["padName"], "New Name")

    def test_rename_new_unassigned_pad_creates_node(self) -> None:
        self.assertIsNone(self.client.get_pad_path(8))
        self.client.rename_pad(8, "Brand New Pad")
        pad_path = self.client.get_pad_path(8)
        self.assertIsNotNone(pad_path)
        node = self.client.root.resolve_path(pad_path)
        self.assertEqual(node.props["padName"], "Brand New Pad")
        self.assertEqual(node.props["padIdx"], 8)

    def test_board_type_and_profile(self) -> None:
        self.assertEqual(self.client.board_type, 1)
        self.assertEqual(self.client.profile.model_name, "RØDECaster Duo")
        self.assertEqual(self.client.profile.pad_cols, 2)
        self.assertEqual(self.client.profile.pad_rows, 3)

    def test_remove_pad_node(self) -> None:
        self.client.add_pad_node(3, "To Delete")
        self.assertIsNotNone(self.client.get_pad_path(3))
        deleted = self.client.remove_pad_node(3)
        self.assertTrue(deleted)
        self.assertIsNone(self.client.get_pad_path(3))


if __name__ == "__main__":
    unittest.main()
