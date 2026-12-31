"""
RØDECaster Linux Companion - JUCE Binary Stream & Variant Serialization.
Clean-room implementation of JUCE binary primitives, compressed integers, and juce::var variants.
MIT License - No JUCE C++ library code or copyleft dependencies.
"""

from __future__ import annotations

import enum
import struct
from typing import Any, Optional, Union


class VarType(enum.IntEnum):
    """JUCE var variant type tags as used on the wire."""
    VOID = 0x00
    INT32 = 0x01
    BOOL_TRUE = 0x02
    BOOL_FALSE = 0x03
    FLOAT64 = 0x04
    STRING = 0x05
    MEMORY_BLOCK = 0x06
    INT64 = 0x07


class JuceBinaryReader:
    """
    Deserializer for JUCE binary data streams.
    Decodes compressed integers, null-terminated strings, and typed variants.
    """

    __slots__ = ("_data", "_pos")

    def __init__(self, data: Union[bytes, bytearray, memoryview], pos: int = 0) -> None:
        self._data = memoryview(data)
        self._pos = pos

    @property
    def pos(self) -> int:
        return self._pos

    @property
    def remaining(self) -> int:
        return len(self._data) - self._pos

    @property
    def is_eof(self) -> bool:
        return self._pos >= len(self._data)

    def read_byte(self) -> int:
        if self._pos >= len(self._data):
            raise EOFError("Unexpected end of JUCE binary stream")
        val = self._data[self._pos]
        self._pos += 1
        return val

    def read_bytes(self, n: int) -> bytes:
        if self._pos + n > len(self._data):
            raise EOFError(
                f"Requested {n} bytes, only {self.remaining} available at offset {self._pos}"
            )
        out = bytes(self._data[self._pos : self._pos + n])
        self._pos += n
        return out

    def read_cstring(self) -> str:
        """Read a null-terminated UTF-8 string."""
        end = self._pos
        limit = len(self._data)
        while end < limit and self._data[end] != 0:
            end += 1
        raw = bytes(self._data[self._pos : end])
        self._pos = min(end + 1, limit)
        return raw.decode("utf-8", errors="replace")

    def read_compressed_int(self) -> int:
        """
        Read a JUCE compressedInt.
        Byte 0 contains the number of bytes that follow (0..4),
        which encode an unsigned little-endian integer.
        """
        num_bytes = self.read_byte()
        if num_bytes == 0:
            return 0
        if num_bytes > 4:
            raise ValueError(f"Invalid compressedInt byte count: {num_bytes}")
        raw = self.read_bytes(num_bytes)
        return int.from_bytes(raw, byteorder="little", signed=False)

    def read_var(self) -> tuple[int, Any]:
        """
        Read a typed juce::var value.
        Returns a tuple of (type_tag, python_value).
        """
        total_size = self.read_compressed_int()
        if total_size <= 0:
            return (VarType.VOID, None)

        type_tag = self.read_byte()
        payload_len = total_size - 1

        if type_tag == VarType.VOID:
            if payload_len > 0:
                self.read_bytes(payload_len)
            return (type_tag, None)

        if type_tag == VarType.INT32:
            return (type_tag, struct.unpack("<i", self.read_bytes(4))[0])

        if type_tag == VarType.BOOL_TRUE:
            return (type_tag, True)

        if type_tag == VarType.BOOL_FALSE:
            return (type_tag, False)

        if type_tag == VarType.FLOAT64:
            return (type_tag, struct.unpack("<d", self.read_bytes(8))[0])

        if type_tag == VarType.STRING:
            raw = self.read_bytes(payload_len)
            return (type_tag, raw.rstrip(b"\x00").decode("utf-8", errors="replace"))

        if type_tag == VarType.MEMORY_BLOCK:
            return (type_tag, self.read_bytes(payload_len))

        if type_tag == VarType.INT64:
            return (type_tag, struct.unpack("<q", self.read_bytes(8))[0])

        # Vendor extensions / future type tags fallback
        return (type_tag, self.read_bytes(payload_len))


class JuceBinaryWriter:
    """
    Serializer for JUCE binary data streams.
    Encodes compressed integers, null-terminated strings, and typed variants.
    """

    def __init__(self) -> None:
        self._buf = bytearray()

    def __len__(self) -> int:
        return len(self._buf)

    def write_byte(self, val: int) -> None:
        self._buf.append(val & 0xFF)

    def write_bytes(self, data: Union[bytes, bytearray, memoryview]) -> None:
        self._buf.extend(data)

    def write_cstring(self, text: str) -> None:
        """Write a null-terminated UTF-8 string."""
        self._buf.extend(text.encode("utf-8"))
        self._buf.append(0x00)

    def write_compressed_int(self, val: int) -> None:
        """
        Encode an integer as a JUCE compressedInt.
        Matches JUCE OutputStream::writeCompressedInt.
        """
        if val == 0:
            self._buf.append(0x00)
            return

        if val < 0:
            # Negative numbers encoded as 4 bytes signed
            self._buf.append(4)
            self._buf.extend(struct.pack("<i", val))
            return

        if val <= 0xFF:
            self._buf.append(1)
            self._buf.append(val)
        elif val <= 0xFFFF:
            self._buf.append(2)
            self._buf.extend(val.to_bytes(2, "little"))
        elif val <= 0xFFFFFF:
            self._buf.append(3)
            self._buf.extend(val.to_bytes(3, "little"))
        elif val <= 0xFFFFFFFF:
            self._buf.append(4)
            self._buf.extend(val.to_bytes(4, "little"))
        else:
            raise ValueError(f"compressedInt exceeds 32-bit unsigned range: {val}")

    def write_var(self, val: Any, explicit_tag: Optional[int] = None) -> None:
        """
        Encode a python value into a typed juce::var binary sequence.
        """
        if val is None or explicit_tag == VarType.VOID:
            self.write_compressed_int(1)
            self.write_byte(VarType.VOID)

        elif explicit_tag == VarType.INT32 or (
            explicit_tag is None and isinstance(val, int) and not isinstance(val, bool)
        ):
            if explicit_tag == VarType.INT64 or not (-2147483648 <= val <= 2147483647):
                self.write_compressed_int(9)
                self.write_byte(VarType.INT64)
                self.write_bytes(struct.pack("<q", int(val)))
            else:
                self.write_compressed_int(5)
                self.write_byte(VarType.INT32)
                self.write_bytes(struct.pack("<i", int(val)))

        elif isinstance(val, bool) or explicit_tag in (VarType.BOOL_TRUE, VarType.BOOL_FALSE):
            self.write_compressed_int(1)
            self.write_byte(VarType.BOOL_TRUE if val else VarType.BOOL_FALSE)

        elif isinstance(val, float) or explicit_tag == VarType.FLOAT64:
            self.write_compressed_int(9)
            self.write_byte(VarType.FLOAT64)
            self.write_bytes(struct.pack("<d", float(val)))

        elif isinstance(val, str) or explicit_tag == VarType.STRING:
            encoded = str(val).encode("utf-8") + b"\x00"
            self.write_compressed_int(1 + len(encoded))
            self.write_byte(VarType.STRING)
            self.write_bytes(encoded)

        elif isinstance(val, (bytes, bytearray)) or explicit_tag == VarType.MEMORY_BLOCK:
            raw = bytes(val)
            self.write_compressed_int(1 + len(raw))
            self.write_byte(VarType.MEMORY_BLOCK)
            self.write_bytes(raw)

        else:
            raise TypeError(f"Unsupported JUCE var value: {val!r} (tag={explicit_tag})")

    def to_bytes(self) -> bytes:
        return bytes(self._buf)
