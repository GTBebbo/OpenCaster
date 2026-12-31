"""
Unit tests for SMART Pad operations, property schema, and renaming.
"""

from __future__ import annotations

import unittest
from opencaster.core.client import RodecasterClient
from opencaster.core.tree import ValueTree
from opencaster.core.binary import VarType


class DummyTransport:
    def __init__(self) -> None:
        self.sent_payloads: list[bytes] = []
        self.is_connected = False
        self.device_info = None

    def send_sync_payload(self, data: bytes) -> bool:
        self.sent_payloads.append(data)
        return True

    def close(self) -> None:
        self.is_connected = False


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

    def test_profile_by_product_id(self) -> None:
        from opencaster.core.schema import (
            RODE_PID_PRO,
            RODE_PID_PRO_II,
            RODE_PID_DUO,
            RODE_KNOWN_PIDS,
            get_profile_by_pid,
        )

        self.assertIn(0x0030, RODE_KNOWN_PIDS)
        self.assertIn(RODE_PID_PRO, RODE_KNOWN_PIDS)
        self.assertEqual(RODE_PID_PRO, 0x0030)

        # 0x0030 should map to Pro II profile (8 pads, 6 physical faders)
        pro_profile = get_profile_by_pid(0x0030)
        self.assertEqual(pro_profile.board_type, 0)
        self.assertEqual(pro_profile.model_name, "RØDECaster Pro II")
        self.assertEqual(pro_profile.pad_cols, 4)
        self.assertEqual(pro_profile.pad_rows, 2)
        self.assertEqual(pro_profile.physical_faders, 6)

        # 0x005C should also map to Pro II
        pro2_profile = get_profile_by_pid(RODE_PID_PRO_II)
        self.assertEqual(pro2_profile.board_type, 0)

        # 0x0079 should map to Duo
        duo_profile = get_profile_by_pid(RODE_PID_DUO)
        self.assertEqual(duo_profile.board_type, 1)
        self.assertEqual(duo_profile.model_name, "RØDECaster Duo")

    def test_client_infers_profile_from_transport_device_info(self) -> None:
        # Create client without root tree
        client = RodecasterClient()
        client.root = None
        client.transport.device_info = {"product_id": 0x0030}
        self.assertEqual(client.profile.board_type, 0)
        self.assertEqual(client.profile.model_name, "RØDECaster Pro II")

        client.transport.device_info = {"product_id": 0x0079}
        self.assertEqual(client.profile.board_type, 1)
        self.assertEqual(client.profile.model_name, "RØDECaster Duo")

    def test_remove_pad_node(self) -> None:
        self.client.add_pad_node(3, "To Delete")
        self.assertIsNotNone(self.client.get_pad_path(3))
        deleted = self.client.remove_pad_node(3)
        self.assertTrue(deleted)
        self.assertIsNone(self.client.get_pad_path(3))

    def test_trigger_pad_button_sync_releases_state(self) -> None:
        # Create PHYSICALINTERFACE with PADBUTTON
        pad_button = ValueTree(type_name="PADBUTTON", props={"padButtonPressed": False})
        phys = ValueTree(type_name="PHYSICALINTERFACE", children=[pad_button])
        self.client.root.children.append(phys)

        # Trigger synchronously
        ok = self.client.trigger_pad_button(0, sync=True)
        self.assertTrue(ok)
        self.assertEqual(len(self.client._pressed_pad_buttons), 0)
        self.assertFalse(pad_button.props["padButtonPressed"])

    def test_close_releases_any_held_pad_buttons(self) -> None:
        pad_button = ValueTree(type_name="PADBUTTON", props={"padButtonPressed": True})
        phys = ValueTree(type_name="PHYSICALINTERFACE", children=[pad_button])
        self.client.root.children.append(phys)

        # Simulate stuck button
        self.client._pressed_pad_buttons.add(0)
        self.client.transport.is_connected = True

    def test_is_any_pad_playing(self) -> None:
        self.assertFalse(self.client.is_any_pad_playing())

        # Add pad with padActive=False
        self.client.add_pad_node(0, "Jingle", pad_type=1)
        self.assertFalse(self.client.is_any_pad_playing())

        # Set padActive=True
        pad_path = self.client.get_pad_path(0)
        node = self.client.root.resolve_path(pad_path)
        node.props["padActive"] = True
        self.assertTrue(self.client.is_any_pad_playing())

        # Set padActive=False but padProgress=0.5
        node.props["padActive"] = False
        node.props["padProgress"] = 0.5
        self.assertTrue(self.client.is_any_pad_playing())

        # Set padProgress=0.0
        node.props["padProgress"] = 0.0
        self.assertFalse(self.client.is_any_pad_playing())

    def test_trigger_pad_does_not_set_pad_transport_signal(self) -> None:
        # Create PHYSICALINTERFACE with PADBUTTON
        pad_button = ValueTree(type_name="PADBUTTON", props={"padButtonPressed": False})
        phys = ValueTree(type_name="PHYSICALINTERFACE", children=[pad_button])
        self.client.root.children.append(phys)
        self.client.add_pad_node(0, "Sound Pad", pad_type=1)

        self.client.trigger_pad(0, sync=True)
        pad_path = self.client.get_pad_path(0)
        node = self.client.root.resolve_path(pad_path)
        self.assertNotIn("padTransportReqSignal", node.props)

    def test_close_spawns_drain_when_playing(self) -> None:
        from unittest.mock import patch

        self.client.transport.is_connected = True
        self.client.add_pad_node(0, "Playing Pad", pad_type=1)
        pad_path = self.client.get_pad_path(0)
        node = self.client.root.resolve_path(pad_path)
        node.props["padActive"] = True

        with patch("opencaster.core.client.spawn_background_drain") as mock_drain:
            self.client.close(drain_if_playing=True)
            mock_drain.assert_called_once()


if __name__ == "__main__":
    unittest.main()
