"""
Unit tests for JUCE binary stream serialization, compressed integers, and juce::var variants.
"""

import unittest
from opencaster.core.binary import JuceBinaryReader, JuceBinaryWriter, VarType


class TestBinarySerialization(unittest.TestCase):
    def test_compressed_int_zero(self):
        writer = JuceBinaryWriter()
        writer.write_compressed_int(0)
        data = writer.to_bytes()
        self.assertEqual(data, b"\x00")

        reader = JuceBinaryReader(data)
        self.assertEqual(reader.read_compressed_int(), 0)

    def test_compressed_int_ranges(self):
        test_values = [
            1, 42, 127, 128, 167, 255,   # 1-byte
            256, 666, 669, 1024, 65535,   # 2-byte
            65536, 16777215,              # 3-byte
            16777216, 2147483647          # 4-byte
        ]
        for val in test_values:
            with self.subTest(val=val):
                writer = JuceBinaryWriter()
                writer.write_compressed_int(val)
                data = writer.to_bytes()

                reader = JuceBinaryReader(data)
                decoded = reader.read_compressed_int()
                self.assertEqual(decoded, val)
                self.assertTrue(reader.is_eof)

    def test_cstring(self):
        writer = JuceBinaryWriter()
        writer.write_cstring("Rodecaster")
        writer.write_cstring("SOUNDPADS")
        data = writer.to_bytes()

        reader = JuceBinaryReader(data)
        self.assertEqual(reader.read_cstring(), "Rodecaster")
        self.assertEqual(reader.read_cstring(), "SOUNDPADS")
        self.assertTrue(reader.is_eof)

    def test_var_types_roundtrip(self):
        cases = [
            (None, VarType.VOID, None),
            (42, VarType.INT32, 42),
            (-12345, VarType.INT32, -12345),
            (True, VarType.BOOL_TRUE, True),
            (False, VarType.BOOL_FALSE, False),
            (3.14159, VarType.FLOAT64, 3.14159),
            ("Music_Bed", VarType.STRING, "Music_Bed"),
            (b"\x01\x02\x03\x04", VarType.MEMORY_BLOCK, b"\x01\x02\x03\x04"),
            (9876543210, VarType.INT64, 9876543210),
        ]
        for val, expected_tag, expected_val in cases:
            with self.subTest(val=val):
                writer = JuceBinaryWriter()
                writer.write_var(val)
                data = writer.to_bytes()

                reader = JuceBinaryReader(data)
                tag, decoded = reader.read_var()
                self.assertEqual(tag, expected_tag)
                if isinstance(val, float):
                    self.assertAlmostEqual(decoded, expected_val, places=5)
                else:
                    self.assertEqual(decoded, expected_val)


if __name__ == "__main__":
    unittest.main()
