"""
Unit tests for ValueTree serialization, deserialization, path resolution, and traversal.
"""

import unittest
from rodecaster.core.binary import JuceBinaryReader, JuceBinaryWriter, VarType
from rodecaster.core.tree import ValueTree


class TestValueTree(unittest.TestCase):
    def test_tree_roundtrip(self):
        root = ValueTree(
            type_name="Rodecaster",
            props={"version": "1.7.3", "boardType": 1},
            prop_types={"version": VarType.STRING, "boardType": VarType.INT32},
            children=[
                ValueTree(
                    type_name="PHYSICALINTERFACE",
                    props={"active": True},
                    prop_types={"active": VarType.BOOL_TRUE},
                    children=[
                        ValueTree(
                            type_name="PADBUTTON",
                            props={"padButtonPressed": False},
                            prop_types={"padButtonPressed": VarType.BOOL_FALSE},
                        )
                    ],
                ),
                ValueTree(
                    type_name="SOUNDPADS",
                    children=[
                        ValueTree(
                            type_name="PAD",
                            props={"padIdx": 0, "padName": "Intro_Music", "padGain": -6.0},
                            prop_types={"padIdx": VarType.INT32, "padName": VarType.STRING, "padGain": VarType.FLOAT64},
                        )
                    ],
                ),
            ],
        )

        writer = JuceBinaryWriter()
        root.write_to(writer)
        data = writer.to_bytes()

        reader = JuceBinaryReader(data)
        decoded = ValueTree.from_reader(reader)

        self.assertEqual(decoded.type_name, "Rodecaster")
        self.assertEqual(decoded.props["version"], "1.7.3")
        self.assertEqual(decoded.props["boardType"], 1)
        self.assertEqual(len(decoded.children), 2)

        # Check nested child
        pad_button = decoded.resolve_path([0, 0])
        self.assertIsNotNone(pad_button)
        self.assertEqual(pad_button.type_name, "PADBUTTON")
        self.assertEqual(pad_button.props["padButtonPressed"], False)

        # Check sound pad
        pad = decoded.resolve_path([1, 0])
        self.assertIsNotNone(pad)
        self.assertEqual(pad.type_name, "PAD")
        self.assertEqual(pad.props["padName"], "Intro_Music")
        self.assertAlmostEqual(pad.props["padGain"], -6.0)

    def test_find_all_and_find_first(self):
        root = ValueTree(
            type_name="Rodecaster",
            children=[
                ValueTree(
                    type_name="GROUP_A",
                    children=[
                        ValueTree(type_name="TARGET", props={"id": 1}),
                        ValueTree(type_name="OTHER"),
                    ],
                ),
                ValueTree(
                    type_name="GROUP_B",
                    children=[
                        ValueTree(type_name="TARGET", props={"id": 2}),
                    ],
                ),
            ],
        )

        first = root.find_first("TARGET")
        self.assertIsNotNone(first)
        self.assertEqual(first[0], [0, 0])
        self.assertEqual(first[1].props["id"], 1)

        all_targets = root.find_all("TARGET")
        self.assertEqual(len(all_targets), 2)
        self.assertEqual(all_targets[0][0], [0, 0])
        self.assertEqual(all_targets[1][0], [1, 0])


if __name__ == "__main__":
    unittest.main()
