"""
RØDECaster Linux Companion - Core Client & High-Level State Controller.
Thread-safe client exposing high-level mixer controls, SMART pad management,
bidirectional hardware event subscriptions (for OBS / stream integration),
and automatic reconnection.
MIT License.
"""

from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Any, Callable, Optional

from rodecaster.core.binary import JuceBinaryReader, JuceBinaryWriter, VarType
from rodecaster.core.schema import (
    DeviceProfile,
    PathResolver,
    RODE_KNOWN_PIDS,
    RODE_VID,
    VENDOR_USAGE_PAGE,
    get_profile,
    get_profile_by_pid,
)
from rodecaster.core.transport import HidTransport
from rodecaster.core.tree import SyncOpcode, ValueTree


class RodecasterClient:
    """
    High-level, thread-safe interface to the RØDECaster Duo / Pro II.
    Maintains a live in-memory ValueTree synchronized with console hardware.
    """

    def __init__(self, transport: Optional[HidTransport] = None) -> None:
        self.transport = transport or HidTransport()
        self.root: Optional[ValueTree] = None
        self.lock = threading.RLock()

        # Callbacks & observers
        self._on_tree_ready: list[Callable[[ValueTree], None]] = []
        self._on_property_changed: list[Callable[[list[int], str, Any], None]] = []
        self._on_tree_modified: list[Callable[[SyncOpcode, list[int]], None]] = []
        self._on_disconnect: list[Callable[[], None]] = []

        # High-level hardware event hooks (for OBS / external automation)
        self._hardware_event_listeners: list[Callable[[str, dict[str, Any]], None]] = []

        self.last_system_reply: Optional[bytes] = None
        self._pressed_pad_buttons: set[int] = set()
        self._last_pad_triggered_time: float = 0.0

    @property
    def is_connected(self) -> bool:
        return self.transport.is_connected and self.root is not None

    @property
    def profile(self) -> DeviceProfile:
        with self.lock:
            if self.root:
                sys_node = self.get_system_node()
                if sys_node and "boardType" in sys_node.props:
                    return get_profile(int(sys_node.props["boardType"]))
            device_info = getattr(self.transport, "device_info", None)
            if device_info:
                pid = device_info.get("product_id")
                if pid is not None:
                    return get_profile_by_pid(pid)
            return get_profile(1)

    @property
    def board_type(self) -> int:
        return self.profile.board_type

    def connect(self, timeout: float = 5.0) -> bool:
        """Connect to console and block until initial SyncTree fullSync arrives."""
        self.close()

        try:
            self.transport.open(
                on_sync_message=self._handle_sync_payload,
                on_system_reply=self._handle_system_reply,
                on_disconnect=self._handle_disconnect,
            )

            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                with self.lock:
                    if self.root is not None:
                        return True
                time.sleep(0.05)

            self.close()
            raise TimeoutError("Timed out waiting for initial ValueTree synchronization from RØDECaster.")
        except Exception:
            self.close()
            raise

    def is_any_pad_playing(self) -> bool:
        """Return True if any pad currently has padActive=True or padProgress > 0."""
        with self.lock:
            if not self.root:
                return False
            pads_path = PathResolver.resolve_path(self.root, "SOUNDPADS")
            pads_root = self.root.resolve_path(pads_path) if pads_path else None
            if not pads_root:
                return False
            for pad in pads_root.children:
                if pad.props.get("padActive") is True:
                    return True
                try:
                    prog = float(pad.props.get("padProgress", 0.0) or 0.0)
                    if prog > 0.0:
                        return True
                except (ValueError, TypeError):
                    pass
            return False

    def close(self, drain_if_playing: bool = True) -> None:
        """Disconnect and release USB handles."""
        # Safety: Release any held pad buttons before severing transport
        with self.lock:
            if self._pressed_pad_buttons and self.root and self.transport.is_connected:
                phys_path = PathResolver.resolve_path(self.root, "PHYSICALINTERFACE") or [0]
                phys = self.root.resolve_path(phys_path)
                if phys:
                    pad_btn_indices = [i for i, c in enumerate(phys.children) if c.type_name == "PADBUTTON"]
                    for slot_idx in list(self._pressed_pad_buttons):
                        if 0 <= slot_idx < len(pad_btn_indices):
                            btn_path = phys_path + [pad_btn_indices[slot_idx]]
                            try:
                                self.set_property(btn_path, "padButtonPressed", False, type_tag=VarType.BOOL_FALSE)
                            except Exception:
                                pass
                    self._pressed_pad_buttons.clear()
                    time.sleep(0.05)

        # Check if we should spawn background drain to prevent hardware gadget freeze
        should_drain = False
        if drain_if_playing and self.transport.is_connected:
            recently_triggered = (time.monotonic() - self._last_pad_triggered_time) < 1.5
            if recently_triggered or self.is_any_pad_playing():
                should_drain = True

        if should_drain:
            spawn_background_drain()

        self.transport.close()
        with self.lock:
            self.root = None

    # --- Event Subscriptions ---

    def on_tree_ready(self, callback: Callable[[ValueTree], None]) -> None:
        """Registered callback fires once initial fullSync tree is populated."""
        self._on_tree_ready.append(callback)

    def on_property_changed(self, callback: Callable[[list[int], str, Any], None]) -> None:
        """Registered callback fires whenever any property in the tree changes."""
        self._on_property_changed.append(callback)

    def on_tree_modified(self, callback: Callable[[SyncOpcode, list[int]], None]) -> None:
        """Registered callback fires on any tree opcode (property, child add/remove)."""
        self._on_tree_modified.append(callback)

    def on_disconnect(self, callback: Callable[[], None]) -> None:
        """Registered callback fires if the USB connection drops."""
        self._on_disconnect.append(callback)

    def subscribe_hardware_events(self, callback: Callable[[str, dict[str, Any]], None]) -> None:
        """
        Subscribe to high-level hardware events (pad presses, fader movements, mute/solo toggles).
        Designed for external automation (OBS, Stream Deck, Home Assistant).
        Event signatures:
          - "pad_pressed": {"slot": int, "pressed": bool}
          - "fader_moved": {"channel": int, "level": int}
          - "mute_toggled": {"channel": int, "muted": bool}
          - "solo_toggled": {"channel": int, "soloed": bool}
          - "emergency_mute": {"active": bool}
        """
        self._hardware_event_listeners.append(callback)

    def _dispatch_hardware_event(self, event_type: str, data: dict[str, Any]) -> None:
        for listener in self._hardware_event_listeners:
            try:
                listener(event_type, data)
            except Exception:
                pass

    # --- System Information Helpers ---

    def get_system_node(self) -> Optional[ValueTree]:
        with self.lock:
            if not self.root:
                return None
            path = PathResolver.resolve_path(self.root, "SYSTEM")
            return self.root.resolve_path(path) if path else None

    @property
    def system_name(self) -> str:
        node = self.get_system_node()
        return (node.props.get("systemName") if node else None) or self.profile.model_name

    @property
    def firmware_version(self) -> str:
        node = self.get_system_node()
        return (node.props.get("systemFirmwareVersion") if node else None) or "Unknown"

    @property
    def serial_number(self) -> str:
        node = self.get_system_node()
        return (node.props.get("systemSerialNumber") if node else None) or "Unknown"

    @property
    def transfer_mode(self) -> int:
        node = self.get_system_node()
        return int(node.props.get("transferModeType", 0)) if node else 0

    # --- Low-Level ValueTree Mutation ---

    def set_property(
        self,
        path: list[int],
        prop_name: str,
        value: Any,
        type_tag: Optional[int] = None,
    ) -> None:
        """
        Update a property locally and transmit Opcode 0x01 (propertyChanged) to hardware.
        """
        writer = JuceBinaryWriter()
        writer.write_byte(SyncOpcode.PROPERTY_CHANGED)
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
        self.transport.send_sync_payload(writer.to_bytes())

    # --- High-Level Mixer Controls ---

    def set_channel_fader(self, channel_idx: int, level: int) -> None:
        """Set physical or virtual fader level (0..127)."""
        clamped = max(0, min(127, int(level)))
        path = [0, channel_idx]
        self.set_property(path, "faderLevel", clamped, type_tag=VarType.INT32)

    def set_channel_mute(self, channel_child_idx: int, muted: bool) -> None:
        """Toggle channel mute state."""
        channel_path = [channel_child_idx]
        self.set_property(channel_path, "channelOutputMute", bool(muted), type_tag=VarType.BOOL_TRUE if muted else VarType.BOOL_FALSE)

    def set_channel_solo(self, channel_child_idx: int, soloed: bool) -> None:
        """Toggle channel cue/solo state."""
        channel_path = [channel_child_idx]
        self.set_property(channel_path, "channelCueEnable", bool(soloed), type_tag=VarType.BOOL_TRUE if soloed else VarType.BOOL_FALSE)

    def set_emergency_mute(self, active: bool) -> None:
        """Toggle emergency master mute."""
        with self.lock:
            if not self.root:
                return
            path = PathResolver.resolve_path(self.root, "EMERGENCYMUTE") or [1]
        self.set_property(path, "emergencyMuteActive", bool(active), type_tag=VarType.BOOL_TRUE if active else VarType.BOOL_FALSE)

    def set_selected_bank(self, bank_idx: int) -> None:
        """Change active SMART pad bank displayed on console touchscreen."""
        with self.lock:
            if not self.root:
                return
            path = PathResolver.resolve_path(self.root, "GUI") or [7]
        self.set_property(path, "selectedBank", int(bank_idx), type_tag=VarType.INT32)

    def set_transfer_mode(self, mode: int) -> None:
        """Set USB Transfer Mode: 0=Normal, 1=SD Card, 2=eMMC."""
        with self.lock:
            if not self.root:
                return
            path = PathResolver.resolve_path(self.root, "SYSTEM") or [15]
        self.set_property(path, "transferModeType", int(mode), type_tag=VarType.INT32)

    # --- High-Level SMART Pad Controls ---

    def trigger_pad_button(self, slot_idx: int, sync: bool = False) -> bool:
        """
        Trigger hardware SMART pad playback by pulsing padButtonPressed = True -> False (60ms)
        on the corresponding PADBUTTON child under PHYSICALINTERFACE.
        If sync=True, blocks until key-up has been dispatched and processed.
        """
        with self.lock:
            if self.root is None:
                return False
            phys_path = PathResolver.resolve_path(self.root, "PHYSICALINTERFACE") or [0]
            phys = self.root.resolve_path(phys_path)
            if phys is None:
                return False

            pad_btn_indices = [i for i, c in enumerate(phys.children) if c.type_name == "PADBUTTON"]
            if slot_idx < 0 or slot_idx >= len(pad_btn_indices):
                return False
            btn_path = phys_path + [pad_btn_indices[slot_idx]]
            self._pressed_pad_buttons.add(slot_idx)

        self._last_pad_triggered_time = time.monotonic()
        self.set_property(btn_path, "padButtonPressed", True, type_tag=VarType.BOOL_TRUE)

        def _do_release() -> None:
            time.sleep(0.06)
            try:
                self.set_property(btn_path, "padButtonPressed", False, type_tag=VarType.BOOL_FALSE)
            except Exception:
                pass
            finally:
                with self.lock:
                    self._pressed_pad_buttons.discard(slot_idx)
            time.sleep(0.05)

        if sync:
            _do_release()
        else:
            threading.Thread(target=_do_release, daemon=True, name="pad-btn-pulse").start()
        return True

    def trigger_pad(self, pad_idx: int, sync: bool = False) -> bool:
        """
        Trigger SMART pad playback for a specific pad index across any bank.
        Synchronizes the console's active bank and triggers accurate playback.
        If sync=True, blocks until the pad release has been sent and acknowledged.
        """
        self._last_pad_triggered_time = time.monotonic()
        with self.lock:
            if self.root is None:
                return False

            gui_path = PathResolver.resolve_path(self.root, "GUI") or [7]
            gui_node = self.root.resolve_path(gui_path)
            current_bank = int(gui_node.props.get("selectedBank", 0)) if gui_node else 0

        target_bank = pad_idx // self.profile.pads_per_bank
        target_slot = pad_idx % self.profile.pads_per_bank

        # 1. Align console hardware bank if needed
        if current_bank != target_bank:
            self.set_selected_bank(target_bank)
            time.sleep(0.04)

        # 2. Pulse physical PADBUTTON for hardware engine & FX state
        return self.trigger_pad_button(target_slot, sync=sync)

    def ensure_pad_effect_node(self, pad_idx: int) -> Optional[int]:
        """
        Ensure an EFFECTS_PARAMETERS node exists under PADEFFECTS for this padIdx.
        Returns the child index under PADEFFECTS.
        """
        with self.lock:
            if self.root is None:
                return None
            fx_path = PathResolver.resolve_path(self.root, "PADEFFECTS") or [669]
            fx_root = self.root.resolve_path(fx_path)
            if fx_root is None:
                return None

            for pos, node in enumerate(fx_root.children):
                if int(node.props.get("padIdx", node.props.get("effectsIdx", -1))) == pad_idx:
                    return pos

            insert_idx = len(fx_root.children)
            fx_node = ValueTree(
                type_name="EFFECTS_PARAMETERS",
                props={
                    "effectsIdx": pad_idx,
                    "padIdx": pad_idx,
                    "reverbOn": False,
                    "reverbMix": 0.3,
                    "reverbLowCut": 120.0,
                    "reverbHighCut": 8000.0,
                    "reverbModel": 0,
                    "echoOn": False,
                    "echoLowCut": 150.0,
                    "echoHighCut": 6000.0,
                    "echoDelay": 0.25,
                    "echoMix": 0.3,
                    "echoDecay": 0.4,
                    "pitchShiftOn": True,
                    "pitchShiftSemitones": 0.0,
                    "distortionOn": False,
                    "distortionIntensity": 0.3,
                    "robotOn": False,
                    "robotMix": 0.5,
                    "robotLevel": 0.5,
                    "voiceDisguiseOn": False,
                },
                prop_types={
                    "effectsIdx": VarType.INT32,
                    "padIdx": VarType.INT32,
                    "reverbOn": VarType.BOOL_FALSE,
                    "reverbMix": VarType.FLOAT64,
                    "reverbLowCut": VarType.FLOAT64,
                    "reverbHighCut": VarType.FLOAT64,
                    "reverbModel": VarType.INT32,
                    "echoOn": VarType.BOOL_FALSE,
                    "echoLowCut": VarType.FLOAT64,
                    "echoHighCut": VarType.FLOAT64,
                    "echoDelay": VarType.FLOAT64,
                    "echoMix": VarType.FLOAT64,
                    "echoDecay": VarType.FLOAT64,
                    "pitchShiftOn": VarType.BOOL_TRUE,
                    "pitchShiftSemitones": VarType.FLOAT64,
                    "distortionOn": VarType.BOOL_FALSE,
                    "distortionIntensity": VarType.FLOAT64,
                    "robotOn": VarType.BOOL_FALSE,
                    "robotMix": VarType.FLOAT64,
                    "robotLevel": VarType.FLOAT64,
                    "voiceDisguiseOn": VarType.BOOL_FALSE,
                },
            )
            fx_root.children.insert(insert_idx, fx_node)

            writer = JuceBinaryWriter()
            writer.write_byte(SyncOpcode.CHILD_ADDED)
            writer.write_compressed_int(len(fx_path))
            for p in fx_path:
                writer.write_compressed_int(p)
            writer.write_compressed_int(insert_idx)
            fx_node.write_to(writer)

        self.transport.send_sync_payload(writer.to_bytes())
        return insert_idx

    def get_pad_path(self, pad_idx: int) -> Optional[list[int]]:
        """Resolve the SyncTree path [SOUNDPADS, child_index] for a given padIdx."""
        with self.lock:
            if not self.root:
                return None
            pads_path = PathResolver.resolve_path(self.root, "SOUNDPADS") or [666]
            pads_root = self.root.resolve_path(pads_path)
            if not pads_root:
                return None
            for pos, p in enumerate(pads_root.children):
                if int(p.props.get("padIdx", -1)) == pad_idx:
                    return pads_path + [pos]
        return None

    def rename_pad(self, pad_idx: int, new_name: str) -> None:
        """Rename a pad, creating it if it does not already exist."""
        path = self.get_pad_path(pad_idx)
        if path:
            self.set_property(path, "padName", new_name, type_tag=VarType.STRING)
        else:
            self.add_pad_node(pad_idx, new_name)

    def add_pad_node(self, pad_idx: int, name: str, file_path: str = "", pad_type: int = 1) -> int:
        """Create and register a new SMART Pad node in SyncTree (Opcode 0x03)."""
        with self.lock:
            assert self.root is not None
            pads_path = PathResolver.resolve_path(self.root, "SOUNDPADS") or [666]
            pads_root = self.root.resolve_path(pads_path)
            assert pads_root is not None

            # If node already exists, update properties in-place
            for pos, p in enumerate(pads_root.children):
                if int(p.props.get("padIdx", -1)) == pad_idx:
                    path = pads_path + [pos]
                    self.set_property(path, "padName", name, type_tag=VarType.STRING)
                    if file_path:
                        self.set_property(path, "padFilePath", file_path, type_tag=VarType.STRING)
                    self.set_property(path, "padType", pad_type, type_tag=VarType.INT32)
                    if pad_type == 2:
                        self.ensure_pad_effect_node(pad_idx)
                    return pos

            insert_idx = len(pads_root.children)

            # Complete set of 42 properties ensuring firmware runtime recognizes and allows mutations
            props = {
                "padColourIndex": pad_idx % 12,
                "padActive": False,
                "padLoop": False,
                "padReplay": True,
                "padType": pad_type,
                "padName": name,
                "padProgress": 0.0,
                "padFilePath": file_path,
                "padPlayMode": 0,
                "padEnvStart": 0.0,
                "padEnvFadeIn": 0.0,
                "padEnvFadeOut": 1.0,
                "padEnvStop": 1.0,
                "padMixerMode": 0,
                "padMixerTriggerMode": 0,
                "padMixerCensorCustom": False,
                "padMixerCensorFilePath": "",
                "padMixerFadeInSeconds": 0.0,
                "padMixerFadeOutSeconds": 0.0,
                "padMixerFadeExcludeHost": False,
                "padMixerBackChannelMic2": False,
                "padMixerBackChannelMic3": False,
                "padMixerBackChannelMic4": False,
                "padMixerBackChannelUsb1Comms": False,
                "padMixerBackChannelUsb2Main": False,
                "padMixerBackChannelBluetooth": False,
                "padMixerBackChannelCallMe1": False,
                "padMixerBackChannelCallMe2": False,
                "padMixerBackChannelCallMe3": False,
                "padRCVSyncPadType": 0,
                "padEffectInput": 0,
                "padEffectTriggerMode": 0,
                "padSIPPhoneBookEntry": 0,
                "padSIPCallSlot": 0,
                "padSIPFlashState": 0,
                "padSIPQdLock": False,
                "padTriggerMode": 1,
                "padTriggerSend": 2,
                "padTriggerType": 0,
                "padTriggerCustom": False,
                "padTriggerControl": pad_idx,
                "padTriggerChannel": 1,
                "padTriggerOn": 127,
                "padTriggerOff": 0,
                "padIsInternal": False,
                "padGain": 0.0,
                "padIdx": pad_idx,
            }
            prop_types = {
                "padColourIndex": VarType.INT32,
                "padActive": VarType.BOOL_FALSE,
                "padLoop": VarType.BOOL_FALSE,
                "padReplay": VarType.BOOL_TRUE,
                "padType": VarType.INT32,
                "padName": VarType.STRING,
                "padProgress": VarType.FLOAT64,
                "padFilePath": VarType.STRING,
                "padPlayMode": VarType.INT32,
                "padEnvStart": VarType.FLOAT64,
                "padEnvFadeIn": VarType.FLOAT64,
                "padEnvFadeOut": VarType.FLOAT64,
                "padEnvStop": VarType.FLOAT64,
                "padMixerMode": VarType.INT32,
                "padMixerTriggerMode": VarType.INT32,
                "padMixerCensorCustom": VarType.BOOL_FALSE,
                "padMixerCensorFilePath": VarType.STRING,
                "padMixerFadeInSeconds": VarType.FLOAT64,
                "padMixerFadeOutSeconds": VarType.FLOAT64,
                "padMixerFadeExcludeHost": VarType.BOOL_FALSE,
                "padMixerBackChannelMic2": VarType.BOOL_FALSE,
                "padMixerBackChannelMic3": VarType.BOOL_FALSE,
                "padMixerBackChannelMic4": VarType.BOOL_FALSE,
                "padMixerBackChannelUsb1Comms": VarType.BOOL_FALSE,
                "padMixerBackChannelUsb2Main": VarType.BOOL_FALSE,
                "padMixerBackChannelBluetooth": VarType.BOOL_FALSE,
                "padMixerBackChannelCallMe1": VarType.BOOL_FALSE,
                "padMixerBackChannelCallMe2": VarType.BOOL_FALSE,
                "padMixerBackChannelCallMe3": VarType.BOOL_FALSE,
                "padRCVSyncPadType": VarType.INT32,
                "padEffectInput": VarType.INT32,
                "padEffectTriggerMode": VarType.INT32,
                "padSIPPhoneBookEntry": VarType.INT32,
                "padSIPCallSlot": VarType.INT32,
                "padSIPFlashState": VarType.INT32,
                "padSIPQdLock": VarType.BOOL_FALSE,
                "padTriggerMode": VarType.INT32,
                "padTriggerSend": VarType.INT32,
                "padTriggerType": VarType.INT32,
                "padTriggerCustom": VarType.BOOL_FALSE,
                "padTriggerControl": VarType.INT32,
                "padTriggerChannel": VarType.INT32,
                "padTriggerOn": VarType.INT32,
                "padTriggerOff": VarType.INT32,
                "padIsInternal": VarType.BOOL_FALSE,
                "padGain": VarType.FLOAT64,
                "padIdx": VarType.INT32,
            }

            new_node = ValueTree(
                type_name="PAD",
                props=props,
                prop_types=prop_types,
            )
            pads_root.children.insert(insert_idx, new_node)

            writer = JuceBinaryWriter()
            writer.write_byte(SyncOpcode.CHILD_ADDED)
            writer.write_compressed_int(len(pads_path))
            for p in pads_path:
                writer.write_compressed_int(p)
            writer.write_compressed_int(insert_idx)
            new_node.write_to(writer)

        self.transport.send_sync_payload(writer.to_bytes())
        if pad_type == 2:
            self.ensure_pad_effect_node(pad_idx)
        return insert_idx

    def delete_pad_node(
        self,
        pad_idx: int,
        child_pos: int,
        mount_root: Optional[Path] = None,
    ) -> str:
        """
        Remove PAD child from SOUNDPADS (Opcode 0x04), remove accompanying voice effect
        from PADEFFECTS if present, and delete pad audio folder on eMMC if mounted.
        """
        with self.lock:
            assert self.root is not None
            pads_path = PathResolver.resolve_path(self.root, "SOUNDPADS") or [666]
            pads_root = self.root.resolve_path(pads_path)
            assert pads_root is not None
            if 0 <= child_pos < len(pads_root.children):
                pads_root.children.pop(child_pos)

            writer = JuceBinaryWriter()
            writer.write_byte(SyncOpcode.CHILD_REMOVED)
            writer.write_compressed_int(len(pads_path))
            for p in pads_path:
                writer.write_compressed_int(p)
            writer.write_compressed_int(child_pos)

        self.transport.send_sync_payload(writer.to_bytes())

        # Clean matching voice effect node
        with self.lock:
            fx_path = PathResolver.resolve_path(self.root, "PADEFFECTS") or [669]
            fx_root = self.root.resolve_path(fx_path)
            if fx_root is not None:
                for fx_pos, fx_node in enumerate(fx_root.children):
                    if int(fx_node.props.get("padIdx", fx_node.props.get("effectsIdx", -1))) == pad_idx:
                        fx_root.children.pop(fx_pos)
                        fx_writer = JuceBinaryWriter()
                        fx_writer.write_byte(SyncOpcode.CHILD_REMOVED)
                        fx_writer.write_compressed_int(len(fx_path))
                        for p in fx_path:
                            fx_writer.write_compressed_int(p)
                        fx_writer.write_compressed_int(fx_pos)
                        self.transport.send_sync_payload(fx_writer.to_bytes())
                        break

        # Remove audio files on eMMC if filesystem is currently mounted
        if mount_root is not None:
            import shutil
            import subprocess

            slot_dir = mount_root / "pads" / str(pad_idx + 1)
            if slot_dir.is_dir():
                shutil.rmtree(slot_dir, ignore_errors=True)
                subprocess.run(["sync"], check=False)
                return f"Deleted Pad #{pad_idx + 1} and removed audio from eMMC."

        return f"Deleted Pad #{pad_idx + 1} from SyncTree."

    def remove_pad_node(self, pad_idx: int, mount_root: Optional[Path] = None) -> bool:
        """Find the pad by pad_idx and delete it using delete_pad_node."""
        with self.lock:
            if not self.root:
                return False
            pads_path = PathResolver.resolve_path(self.root, "SOUNDPADS") or [666]
            pads_root = self.root.resolve_path(pads_path)
            if not pads_root:
                return False
            target_pos = None
            for pos, p in enumerate(pads_root.children):
                if int(p.props.get("padIdx", -1)) == pad_idx:
                    target_pos = pos
                    break
        if target_pos is not None:
            self.delete_pad_node(pad_idx, target_pos, mount_root=mount_root)
            return True
        return False

    # --- Internal Packet Processing ---

    def _handle_sync_payload(self, msg: bytes) -> None:
        if not msg:
            return
        reader = JuceBinaryReader(msg)
        opcode = reader.read_byte()
        changed_path: list[int] = []

        with self.lock:
            if opcode == SyncOpcode.FULL_SYNC:
                self.root = ValueTree.from_reader(reader)
                for cb in self._on_tree_ready:
                    try:
                        cb(self.root)
                    except Exception:
                        pass
                return

            if self.root is None:
                return

            depth = reader.read_compressed_int()
            changed_path = [reader.read_compressed_int() for _ in range(depth)]
            target = self.root.resolve_path(changed_path)

            if target is not None:
                if opcode == SyncOpcode.PROPERTY_CHANGED:
                    prop_name = reader.read_cstring()
                    tag, val = reader.read_var()
                    target.props[prop_name] = val
                    target.prop_types[prop_name] = tag

                    # Check for hardware interaction events
                    self._check_hardware_event(changed_path, target, prop_name, val)

                    for cb in self._on_property_changed:
                        try:
                            cb(changed_path, prop_name, val)
                        except Exception:
                            pass

                elif opcode == SyncOpcode.CHILD_ADDED:
                    insert_idx = reader.read_compressed_int()
                    new_child = ValueTree.from_reader(reader)

                    # Deduplicate: if child with matching ID already exists, update in-place
                    duplicate_pos = None
                    if new_child.type_name == "PAD":
                        new_pidx = int(new_child.props.get("padIdx", -1))
                        for i, ch in enumerate(target.children):
                            if ch.type_name == "PAD" and int(ch.props.get("padIdx", -2)) == new_pidx:
                                duplicate_pos = i
                                break
                    elif new_child.type_name == "EFFECTS_PARAMETERS":
                        new_fidx = int(new_child.props.get("padIdx", new_child.props.get("effectsIdx", -1)))
                        for i, ch in enumerate(target.children):
                            if ch.type_name == "EFFECTS_PARAMETERS" and int(ch.props.get("padIdx", ch.props.get("effectsIdx", -2))) == new_fidx:
                                duplicate_pos = i
                                break

                    if duplicate_pos is not None:
                        target.children[duplicate_pos].props.update(new_child.props)
                        target.children[duplicate_pos].prop_types.update(new_child.prop_types)
                        target.children[duplicate_pos].children = new_child.children
                    else:
                        insert_idx = max(0, min(insert_idx, len(target.children)))
                        target.children.insert(insert_idx, new_child)

                elif opcode == SyncOpcode.CHILD_REMOVED:
                    rem_idx = reader.read_compressed_int()
                    if 0 <= rem_idx < len(target.children):
                        target.children.pop(rem_idx)

                elif opcode == SyncOpcode.CHILD_ORDER_CHANGED:
                    old_idx = reader.read_compressed_int()
                    new_idx = reader.read_compressed_int()
                    if 0 <= old_idx < len(target.children) and 0 <= new_idx < len(target.children):
                        item = target.children.pop(old_idx)
                        target.children.insert(new_idx, item)

                elif opcode == SyncOpcode.PROPERTY_REMOVED:
                    prop_name = reader.read_cstring()
                    target.props.pop(prop_name, None)
                    target.prop_types.pop(prop_name, None)

        for cb in self._on_tree_modified:
            try:
                cb(SyncOpcode(opcode), changed_path)
            except Exception:
                pass

    def _check_hardware_event(self, path: list[int], target: ValueTree, prop_name: str, val: Any) -> None:
        """Translate raw property updates into high-level events (for OBS/API)."""
        if target.type_name == "PADBUTTON" and prop_name == "padButtonPressed":
            # Slot is child index under PHYSICALINTERFACE
            slot = path[-1] if path else 0
            self._dispatch_hardware_event("pad_pressed", {"slot": slot, "pressed": bool(val)})

        elif target.type_name == "FADER" and prop_name == "faderLevel":
            ch = path[-1] if path else 0
            self._dispatch_hardware_event("fader_moved", {"channel": ch, "level": int(val)})

        elif target.type_name == "CHANNEL":
            ch = path[-1] if path else 0
            if prop_name == "channelOutputMute":
                self._dispatch_hardware_event("mute_toggled", {"channel": ch, "muted": bool(val)})
            elif prop_name == "channelCueEnable":
                self._dispatch_hardware_event("solo_toggled", {"channel": ch, "soloed": bool(val)})

        elif target.type_name == "EMERGENCYMUTE" and prop_name == "emergencyMuteActive":
            self._dispatch_hardware_event("emergency_mute", {"active": bool(val)})

    def _handle_system_reply(self, reply: bytes) -> None:
        self.last_system_reply = reply

    def _handle_disconnect(self) -> None:
        with self.lock:
            self.root = None
        for cb in self._on_disconnect:
            try:
                cb()
            except Exception:
                pass


def drain_hid_endpoint(idle_timeout: float = 1.2, max_duration: float = 300.0) -> None:
    """
    Keep reading from the RØDECaster's HID endpoint until no packets have been
    received for `idle_timeout` seconds or `max_duration` is exceeded.

    This prevents the console firmware's USB gadget write buffer from blocking
    when pads are playing on Linux if the main GUI/CLI application closes.
    """
    import hid
    from rodecaster.core.schema import RODE_VID, VENDOR_USAGE_PAGE

    dev_info = None
    try:
        devices = hid.enumerate(RODE_VID)
        # Prioritize known RØDECaster models (Duo, Pro II, Pro 0x0030)
        for d in devices:
            if d.get("product_id") in RODE_KNOWN_PIDS and (
                d.get("usage_page") == VENDOR_USAGE_PAGE or d.get("interface_number") == 9
            ):
                dev_info = d
                break
        if not dev_info:
            for d in devices:
                if d.get("usage_page") == VENDOR_USAGE_PAGE or d.get("interface_number") == 9:
                    dev_info = d
                    break
    except Exception:
        return

    if not dev_info:
        return

    try:
        dev = hid.Device(path=dev_info["path"])
    except Exception:
        return

    start_time = time.monotonic()
    last_pkt = time.monotonic()
    timeout_ms = int(idle_timeout * 1000)
    try:
        while True:
            pkt = dev.read(256, timeout=timeout_ms)
            now = time.monotonic()
            if pkt:
                last_pkt = now
            else:
                if now - last_pkt >= idle_timeout:
                    break
            if now - start_time >= max_duration:
                break
    except Exception:
        pass
    finally:
        try:
            dev.close()
        except Exception:
            pass


def spawn_background_drain(timeout: float = 300.0) -> None:
    """Spawn a detached background process to drain HID packets until the device is idle."""
    import subprocess
    import sys
    try:
        subprocess.Popen(
            [sys.executable, "-m", "rodecaster", "_drain", "--timeout", str(int(timeout))],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    except Exception:
        pass
