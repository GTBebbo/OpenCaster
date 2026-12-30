"""
rodecaster_sync.py
JUCE ValueTreeSynchroniser & HID transport client for RØDECaster Duo / Pro II.
"""

from __future__ import annotations

import struct
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Optional
import hid

RODE_VID = 0x19F7
VENDOR_USAGE_PAGE = 0xFF00
HANDSHAKE_MAGIC = bytes([0xAD, 0x10, 0xA7, 0xB0])

class JuceBinaryReader:
    def __init__(self, data: bytes | bytearray | memoryview, pos: int = 0):
        self.data = memoryview(data)
        self.pos = pos

    @property
    def remaining(self) -> int:
        return len(self.data) - self.pos

    def read_byte(self) -> int:
        if self.pos >= len(self.data):
            raise EOFError("Unexpected end of JUCE binary stream")
        val = self.data[self.pos]
        self.pos += 1
        return val

    def read_bytes(self, n: int) -> bytes:
        if self.pos + n > len(self.data):
            raise EOFError(f"Requested {n} bytes, only {self.remaining} available")
        out = bytes(self.data[self.pos : self.pos + n])
        self.pos += n
        return out

    def read_cstring(self) -> str:
        end = self.pos
        limit = len(self.data)
        while end < limit and self.data[end] != 0:
            end += 1
        raw = bytes(self.data[self.pos : end])
        self.pos = min(end + 1, limit)
        return raw.decode("utf-8", errors="replace")

    def read_compressed_int(self) -> int:
        num_bytes = self.read_byte()
        if num_bytes == 0:
            return 0
        raw = self.read_bytes(num_bytes)
        return int.from_bytes(raw, byteorder="little", signed=False)

    def read_var(self) -> tuple[int, Any]:
        total_size = self.read_compressed_int()
        if total_size <= 0:
            return (0x00, None)

        type_tag = self.read_byte()
        payload_len = total_size - 1

        if type_tag == 0x00:
            if payload_len > 0:
                self.read_bytes(payload_len)
            return (type_tag, None)
        if type_tag == 0x01:
            return (type_tag, struct.unpack("<i", self.read_bytes(4))[0])
        if type_tag == 0x02:
            return (type_tag, True)
        if type_tag == 0x03:
            return (type_tag, False)
        if type_tag == 0x04:
            return (type_tag, struct.unpack("<d", self.read_bytes(8))[0])
        if type_tag == 0x05:
            raw = self.read_bytes(payload_len)
            return (type_tag, raw.rstrip(b"\x00").decode("utf-8", errors="replace"))
        if type_tag == 0x06:
            return (type_tag, self.read_bytes(payload_len))
        if type_tag == 0x07:
            return (type_tag, struct.unpack("<q", self.read_bytes(8))[0])

        return (type_tag, self.read_bytes(payload_len))

class JuceBinaryWriter:
    def __init__(self):
        self.buf = bytearray()

    def write_byte(self, val: int) -> None:
        self.buf.append(val & 0xFF)

    def write_bytes(self, data: bytes | bytearray) -> None:
        self.buf.extend(data)

    def write_cstring(self, text: str) -> None:
        self.buf.extend(text.encode("utf-8"))
        self.buf.append(0x00)

    def write_compressed_int(self, val: int) -> None:
        if val == 0:
            self.buf.append(0x00)
            return
        for length in (1, 2, 3, 4):
            min_val = -(1 << (length * 8 - 1))
            max_val = (1 << (length * 8 - 1)) - 1
            if min_val <= val <= max_val:
                self.buf.append(length)
                self.buf.extend(val.to_bytes(length, byteorder="little", signed=True))
                return
        raise ValueError(f"compressedInt out of 32-bit range: {val}")

    def write_var(self, val: Any, explicit_tag: Optional[int] = None) -> None:
        if val is None or explicit_tag == 0x00:
            self.write_compressed_int(1)
            self.write_byte(0x00)
        elif explicit_tag == 0x01 or (explicit_tag is None and isinstance(val, int) and not isinstance(val, bool)):
            if explicit_tag == 0x07 or not (-2147483648 <= val <= 2147483647):
                self.write_compressed_int(9)
                self.write_byte(0x07)
                self.write_bytes(struct.pack("<q", int(val)))
            else:
                self.write_compressed_int(5)
                self.write_byte(0x01)
                self.write_bytes(struct.pack("<i", int(val)))
        elif isinstance(val, bool) or explicit_tag in (0x02, 0x03):
            self.write_compressed_int(1)
            self.write_byte(0x02 if val else 0x03)
        elif isinstance(val, float) or explicit_tag == 0x04:
            self.write_compressed_int(9)
            self.write_byte(0x04)
            self.write_bytes(struct.pack("<d", float(val)))
        elif isinstance(val, str) or explicit_tag == 0x05:
            encoded = str(val).encode("utf-8") + b"\x00"
            self.write_compressed_int(1 + len(encoded))
            self.write_byte(0x05)
            self.write_bytes(encoded)
        elif isinstance(val, (bytes, bytearray)) or explicit_tag == 0x06:
            raw = bytes(val)
            self.write_compressed_int(1 + len(raw))
            self.write_byte(0x06)
            self.write_bytes(raw)
        else:
            raise TypeError(f"Unsupported JUCE var value: {val!r} (tag={explicit_tag})")

    def to_bytes(self) -> bytes:
        return bytes(self.buf)

@dataclass
class ValueTree:
    type_name: str
    props: dict[str, Any] = field(default_factory=dict)
    prop_types: dict[str, int] = field(default_factory=dict)
    children: list["ValueTree"] = field(default_factory=list)

    @classmethod
    def from_reader(cls, reader: JuceBinaryReader) -> "ValueTree":
        type_name = reader.read_cstring()
        num_props = reader.read_compressed_int()
        props: dict[str, Any] = {}
        prop_types: dict[str, int] = {}
        for _ in range(num_props):
            key = reader.read_cstring()
            tag, val = reader.read_var()
            props[key] = val
            prop_types[key] = tag

        num_children = reader.read_compressed_int()
        children = [cls.from_reader(reader) for _ in range(num_children)]
        return cls(type_name=type_name, props=props, prop_types=prop_types, children=children)

    def write_to(self, writer: JuceBinaryWriter) -> None:
        writer.write_cstring(self.type_name)
        writer.write_compressed_int(len(self.props))
        for key, val in self.props.items():
            writer.write_cstring(key)
            writer.write_var(val, self.prop_types.get(key))
        writer.write_compressed_int(len(self.children))
        for child in self.children:
            child.write_to(writer)

    def resolve_path(self, path: list[int]) -> Optional["ValueTree"]:
        node: ValueTree = self
        for idx in path:
            if idx < 0 or idx >= len(node.children):
                return None
            node = node.children[idx]
        return node

    def find_all(self, type_name: str, _path: Optional[list[int]] = None) -> list[tuple[list[int], "ValueTree"]]:
        cur_path = [] if _path is None else _path
        matches: list[tuple[list[int], ValueTree]] = []
        if self.type_name == type_name:
            matches.append((cur_path, self))
        for idx, child in enumerate(self.children):
            matches.extend(child.find_all(type_name, cur_path + [idx]))
        return matches

def discover_rodecaster() -> dict[str, Any]:
    devices = hid.enumerate(RODE_VID)
    for info in devices:
        if info.get("usage_page") == VENDOR_USAGE_PAGE:
            return info
    for info in devices:
        if info.get("interface_number") == 9:
            return info
    raise RuntimeError("No RØDECaster vendor HID interface found (check USB 1 connection & udev rules).")

class RodecasterSyncClient:
    def __init__(self, device_info: Optional[dict[str, Any]] = None):
        self.info = device_info or discover_rodecaster()
        self.dev: Optional[hid.Device] = None
        self.root: Optional[ValueTree] = None
        self.lock = threading.RLock()
        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._on_change: Optional[Callable[[int, list[int]], None]] = None
        self.last_sys_reply: Optional[bytes] = None
        self.packet_count = 0

    def connect(self, on_change: Optional[Callable[[int, list[int]], None]] = None, timeout: float = 5.0) -> None:
        self._on_change = on_change
        self.dev = hid.Device(path=self.info["path"])
        self._running = True
        self._thread = threading.Thread(target=self._read_loop, daemon=True)
        self._thread.start()

        self.send_sync_payload(HANDSHAKE_MAGIC)

        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            with self.lock:
                if self.root is not None:
                    return
            time.sleep(0.02)
        raise TimeoutError("Timed out waiting for initial SyncTree fullSync (0x02) from RØDECaster.")

    def close(self) -> None:
        self._running = False
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.0)
        if self.dev:
            self.dev.close()
            self.dev = None

    def send_system_command(self, ascii_cmd: str) -> None:
        if not self.dev:
            raise RuntimeError("Device not connected")
        pkt = bytes([0x01, ord(ascii_cmd[0])]) + bytes(62)
        with self.lock:
            self.dev.write(pkt)

    def send_sync_payload(self, payload: bytes) -> None:
        if not self.dev:
            raise RuntimeError("Device not connected")
        stream = struct.pack("<I", len(payload)) + payload
        with self.lock:
            offset = 0
            while offset < len(stream):
                chunk = stream[offset : offset + 255]
                pkt = bytes([0x03]) + chunk + bytes(255 - len(chunk))
                self.dev.write(pkt)
                offset += 255

    def set_property(self, path: list[int], prop_name: str, value: Any, type_tag: Optional[int] = None) -> None:
        writer = JuceBinaryWriter()
        writer.write_byte(0x01)
        writer.write_compressed_int(len(path))
        for idx in path:
            writer.write_compressed_int(idx)
        writer.write_cstring(prop_name)

        with self.lock:
            if self.root:
                node = self.root.resolve_path(path)
                if node:
                    if type_tag is None:
                        type_tag = node.prop_types.get(prop_name)
                    node.props[prop_name] = value
                    if type_tag is not None:
                        node.prop_types[prop_name] = type_tag

        writer.write_var(value, type_tag)
        self.send_sync_payload(writer.to_bytes())

    def _read_loop(self) -> None:
        rx_buf = bytearray()
        expected_len: Optional[int] = None

        while self._running and self.dev:
            try:
                pkt = self.dev.read(256, timeout=10)
            except Exception:
                break
            if not pkt:
                continue

            rid = pkt[0]
            if rid == 0x02:
                self.last_sys_reply = bytes(pkt[1:64])
                continue
            if rid != 0x04:
                continue

            body = bytes(pkt[1:256])
            if expected_len is None:
                expected_len = struct.unpack("<I", body[:4])[0]
                rx_buf.clear()
                rx_buf.extend(body[4 : 4 + expected_len])
            else:
                remaining = expected_len - len(rx_buf)
                rx_buf.extend(body[:remaining])

            if len(rx_buf) >= expected_len:
                msg = bytes(rx_buf[:expected_len])
                expected_len = None
                rx_buf.clear()
                self._apply_sync_message(msg)

    def _apply_sync_message(self, msg: bytes) -> None:
        if not msg:
            return
        reader = JuceBinaryReader(msg)
        opcode = reader.read_byte()
        self.packet_count += 1
        changed_path: list[int] = []

        with self.lock:
            if opcode == 0x02:
                self.root = ValueTree.from_reader(reader)
            elif self.root is not None:
                depth = reader.read_compressed_int()
                changed_path = [reader.read_compressed_int() for _ in range(depth)]
                target = self.root.resolve_path(changed_path)

                if target is not None:
                    if opcode == 0x01:
                        prop_name = reader.read_cstring()
                        tag, val = reader.read_var()
                        target.props[prop_name] = val
                        target.prop_types[prop_name] = tag
                    elif opcode == 0x03:
                        insert_idx = reader.read_compressed_int()
                        new_child = ValueTree.from_reader(reader)
                        insert_idx = max(0, min(insert_idx, len(target.children)))
                        target.children.insert(insert_idx, new_child)
                    elif opcode == 0x04:
                        rem_idx = reader.read_compressed_int()
                        if 0 <= rem_idx < len(target.children):
                            target.children.pop(rem_idx)
                    elif opcode == 0x05:
                        old_idx = reader.read_compressed_int()
                        new_idx = reader.read_compressed_int()
                        if 0 <= old_idx < len(target.children) and 0 <= new_idx < len(target.children):
                            item = target.children.pop(old_idx)
                            target.children.insert(new_idx, item)
                    elif opcode == 0x06:
                        prop_name = reader.read_cstring()
                        target.props.pop(prop_name, None)
                        target.prop_types.pop(prop_name, None)

        if self._on_change:
            self._on_change(opcode, changed_path)

