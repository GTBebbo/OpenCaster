"""
RØDECaster Linux Companion - USB HID Framing & Transport Layer.
Handles device enumeration, 256-byte chunked streaming (Reports 0x03 / 0x04),
system command channel (Reports 0x01 / 0x02), and handshake magic negotiation.
MIT License.
"""

from __future__ import annotations

import struct
import threading
import time
from typing import Any, Callable, Optional
import hid

from rodecaster.core.schema import HANDSHAKE_MAGIC, RODE_KNOWN_PIDS, RODE_VID, VENDOR_USAGE_PAGE


class HidTransportError(Exception):
    """Raised when USB HID communication fails."""
    pass


class HidDeviceNotFoundError(HidTransportError):
    """Raised when RØDECaster cannot be detected on USB."""
    pass


def discover_rodecaster() -> dict[str, Any]:
    """
    Search connected USB devices for a RØDECaster vendor HID interface.
    Prioritizes known RØDECaster PIDs (Duo, Pro II, Pro 0x0030) and Usage Page 0xFF00,
    falling back to interface number 9.
    """
    devices = hid.enumerate(RODE_VID)
    if not devices:
        raise HidDeviceNotFoundError("No RØDE USB devices detected. Check connection and power.")

    # 1. First priority: Known RØDECaster PID + VENDOR_USAGE_PAGE (0xFF00)
    for info in devices:
        if info.get("product_id") in RODE_KNOWN_PIDS and info.get("usage_page") == VENDOR_USAGE_PAGE:
            return info

    # 2. Second priority: Any RØDE device with VENDOR_USAGE_PAGE (0xFF00)
    for info in devices:
        if info.get("usage_page") == VENDOR_USAGE_PAGE:
            return info

    # 3. Third priority: Known RØDECaster PID + interface number 9
    for info in devices:
        if info.get("product_id") in RODE_KNOWN_PIDS and info.get("interface_number") == 9:
            return info

    # 4. Fallback: Any RØDE device with interface number 9
    for info in devices:
        if info.get("interface_number") == 9:
            return info

    raise HidDeviceNotFoundError(
        "Found RØDE device, but no vendor control HID endpoint was available. "
        "Ensure udev rules are installed and USB 1 is connected."
    )


class HidTransport:
    """
    Manages low-level framing and asynchronous reads over the RØDECaster HID interface.
    """

    def __init__(self, device_info: Optional[dict[str, Any]] = None) -> None:
        self.device_info = device_info
        self._dev: Optional[hid.Device] = None
        self._lock = threading.RLock()
        self._running = False
        self._read_thread: Optional[threading.Thread] = None

        self._on_sync_message: Optional[Callable[[bytes], None]] = None
        self._on_system_reply: Optional[Callable[[bytes], None]] = None
        self._on_disconnect: Optional[Callable[[], None]] = None

        self._packet_count = 0

    @property
    def is_connected(self) -> bool:
        return self._running and self._dev is not None

    @property
    def packet_count(self) -> int:
        return self._packet_count

    def open(
        self,
        on_sync_message: Callable[[bytes], None],
        on_system_reply: Optional[Callable[[bytes], None]] = None,
        on_disconnect: Optional[Callable[[], None]] = None,
    ) -> None:
        """Connect to device and start the background packet reassembly thread."""
        with self._lock:
            if self._running or self._dev:
                self.close()

            if self.device_info is None:
                self.device_info = discover_rodecaster()

            self._on_sync_message = on_sync_message
            self._on_system_reply = on_system_reply
            self._on_disconnect = on_disconnect

            try:
                self._dev = hid.Device(path=self.device_info["path"])
            except Exception as exc:
                self.device_info = None
                raise HidTransportError(f"Failed to open HID device: {exc}") from exc

            self._running = True
            self._read_thread = threading.Thread(target=self._reader_loop, daemon=True, name="rc-hid-reader")
            self._read_thread.start()

            # Transmit unlock magic to trigger initial fullSync dump
            self.send_sync_payload(HANDSHAKE_MAGIC)

    def close(self) -> None:
        """Cleanly terminate background thread and close HID handle."""
        self._running = False
        if self._read_thread and self._read_thread.is_alive():
            self._read_thread.join(timeout=0.5)
        self._read_thread = None

        with self._lock:
            if self._dev:
                try:
                    self._dev.close()
                except Exception:
                    pass
                self._dev = None
            self.device_info = None

    def send_system_command(self, ascii_cmd: str) -> None:
        """
        Send a 64-byte Report ID 0x01 system command.
        Command character in byte 1, zero-padded to 64 bytes.
        """
        with self._lock:
            if not self._dev:
                raise HidTransportError("Device is not connected")
            pkt = bytes([0x01, ord(ascii_cmd[0])]) + bytes(62)
            self._dev.write(pkt)

    def send_sync_payload(self, payload: bytes) -> None:
        """
        Send a chunked ValueTree synchronization payload over Report ID 0x03.
        Prefixes with uint32_le total payload length, then fragments into 256-byte reports.
        """
        stream = struct.pack("<I", len(payload)) + payload
        with self._lock:
            if not self._dev:
                raise HidTransportError("Device is not connected")

            offset = 0
            while offset < len(stream):
                chunk = stream[offset : offset + 255]
                pkt = bytes([0x03]) + chunk + bytes(255 - len(chunk))
                self._dev.write(pkt)
                offset += 255

    def _reader_loop(self) -> None:
        """
        Continuously read packets from USB HID and reassemble multi-packet messages.
        """
        rx_buf = bytearray()
        expected_len: Optional[int] = None

        while self._running and self._dev:
            try:
                pkt = self._dev.read(256, timeout=20)
            except Exception:
                break

            if not pkt:
                continue

            rid = pkt[0]
            if rid == 0x02:
                # System command reply
                if self._on_system_reply:
                    self._on_system_reply(bytes(pkt[1:64]))
                continue

            if rid != 0x04:
                continue

            # State synchronization packet (ValueTreeSynchroniser stream)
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
                self._packet_count += 1
                if self._on_sync_message:
                    try:
                        self._on_sync_message(msg)
                    except Exception:
                        pass

        # Handle disconnect cleanup
        was_running = self._running
        self._running = False
        if was_running and self._on_disconnect:
            try:
                self._on_disconnect()
            except Exception:
                pass
