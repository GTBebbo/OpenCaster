"""
rodecaster_configure_pads.py
Interactive curses TUI to browse, configure (including custom Voice Effects),
preview, delete, and upload audio files to SMART Pads on the RØDECaster Duo / Pro II.
"""

from __future__ import annotations

import curses
import json
import os
import pwd
import shutil
import subprocess
import tempfile
import threading
import time
import wave
from pathlib import Path
from typing import Any, Optional

from rodecaster_sync import JuceBinaryWriter, RodecasterSyncClient, ValueTree

PAD_TYPE_OPTIONS: list[tuple[int, str]] = [
    (1, "Sound Pad"),
    (2, "Voice Effect"),
    (3, "Mixer / Censor"),
    (6, "MIDI / Control"),
]
PAD_TYPE_NAMES = dict(PAD_TYPE_OPTIONS)

PLAY_MODE_OPTIONS: list[tuple[int, str]] = [
    (0, "One-Shot"),
    (1, "Momentary (Hold)"),
    (2, "Toggle / Loop"),
]
PLAY_MODE_NAMES = dict(PLAY_MODE_OPTIONS)

# Complete 12-colour RØDECaster SMART Pad LED palette (padColourIndex 0..11)
PAD_COLOUR_DEFS: list[tuple[int, str]] = [
    (0, "Red"),
    (1, "Orange"),
    (2, "Amber"),
    (3, "Yellow"),
    (4, "Chartreuse"),
    (5, "Green"),
    (6, "Cyan"),
    (7, "Blue"),
    (8, "Indigo"),
    (9, "Purple"),
    (10, "Lilac"),
    (11, "Magenta"),
]

def safe_addstr(win: curses.window, y: int, x: int, text: str, attr: int = 0) -> None:
    max_y, max_x = win.getmaxyx()
    if y < 0 or y >= max_y or x >= max_x:
        return
    clipped = text[: max(0, max_x - x - 1)]
    if clipped:
        try:
            win.addstr(y, x, clipped, attr)
        except curses.error:
            pass

def prompt_string(stdscr: curses.window, prompt: str, initial: str = "") -> Optional[str]:
    max_y, max_x = stdscr.getmaxyx()
    curses.curs_set(1)
    stdscr.nodelay(False)
    buf = list(initial)
    try:
        while True:
            safe_addstr(stdscr, max_y - 2, 0, " " * (max_x - 1), curses.A_REVERSE)
            display = f" {prompt}: {''.join(buf)}"
            safe_addstr(stdscr, max_y - 2, 0, display, curses.A_REVERSE)
            stdscr.move(max_y - 2, min(max_x - 2, len(display)))
            stdscr.refresh()

            ch = stdscr.getch()
            if ch == 27:
                return None
            if ch in (10, 13):
                return "".join(buf).strip()
            if ch in (curses.KEY_BACKSPACE, 127, 8):
                if buf:
                    buf.pop()
            elif 32 <= ch <= 126:
                buf.append(chr(ch))
    finally:
        curses.curs_set(0)
        stdscr.nodelay(True)

def prompt_confirm(stdscr: curses.window, prompt: str) -> bool:
    max_y, max_x = stdscr.getmaxyx()
    stdscr.nodelay(False)
    try:
        safe_addstr(stdscr, max_y - 2, 0, " " * (max_x - 1), curses.A_REVERSE)
        safe_addstr(stdscr, max_y - 2, 0, f" {prompt} [y/N]: ", curses.A_REVERSE | curses.A_BOLD)
        stdscr.refresh()
        ch = stdscr.getch()
        return ch in (ord("y"), ord("Y"))
    finally:
        stdscr.nodelay(True)

def prompt_dropdown(
    stdscr: curses.window,
    y: int,
    x: int,
    title: str,
    options: list[tuple[Any, str, int, int]],
    current_val: Any,
) -> Optional[Any]:
    """
    Interactive high-contrast dropdown menu.
    options: list of (value, display_label, normal_attr, highlighted_attr)
    """
    stdscr.nodelay(False)
    max_y, max_x = stdscr.getmaxyx()
    sel = 0
    for idx, (val, _, _, _) in enumerate(options):
        if val == current_val:
            sel = idx
            break

    box_w = max(len(title) + 4, max((len(lbl) + 6 for _, lbl, _, _ in options), default=20))
    y = max(3, min(y, max_y - len(options) - 5))
    x = max(2, min(x, max_x - box_w - 2))

    try:
        while True:
            safe_addstr(stdscr, y, x, f"┌─ {title:<{box_w - 4}}─┐", curses.A_BOLD)
            for idx, (_, lbl, norm_attr, hi_attr) in enumerate(options):
                row_y = y + 1 + idx
                if idx == sel:
                    safe_addstr(stdscr, row_y, x, "│ ", curses.A_BOLD)
                    safe_addstr(stdscr, row_y, x + 2, f"▶ {lbl:<{box_w - 4}}", hi_attr)
                    safe_addstr(stdscr, row_y, x + box_w - 1, "│", curses.A_BOLD)
                else:
                    safe_addstr(stdscr, row_y, x, "│   ", curses.A_BOLD)
                    safe_addstr(stdscr, row_y, x + 4, f"{lbl:<{box_w - 5}}", norm_attr)
                    safe_addstr(stdscr, row_y, x + box_w - 1, "│", curses.A_BOLD)
            safe_addstr(stdscr, y + 1 + len(options), x, f"└{'─' * (box_w - 2)}┘", curses.A_BOLD)
            stdscr.refresh()

            ch = stdscr.getch()
            if ch == 27:
                return None
            if ch == curses.KEY_UP:
                sel = (sel - 1) % len(options)
            elif ch == curses.KEY_DOWN:
                sel = (sel + 1) % len(options)
            elif ch in (10, 13, ord(" ")):
                return options[sel][0]
    finally:
        stdscr.nodelay(True)

def desktop_user_prefix() -> tuple[list[str], dict[str, str]]:
    sudo_user = os.environ.get("SUDO_USER")
    sudo_uid = os.environ.get("SUDO_UID")
    env = os.environ.copy()
    prefix: list[str] = []
    if sudo_user and sudo_uid and os.geteuid() == 0:
        runtime_dir = f"/run/user/{sudo_uid}"
        if os.path.isdir(runtime_dir):
            env["XDG_RUNTIME_DIR"] = runtime_dir
            env["PULSE_RUNTIME_PATH"] = f"{runtime_dir}/pulse"
            env["DBUS_SESSION_BUS_ADDRESS"] = f"unix:path={runtime_dir}/bus"
            try:
                env["HOME"] = pwd.getpwnam(sudo_user).pw_dir
            except KeyError:
                pass
            prefix = ["sudo", "-E", "-u", sudo_user]
    return prefix, env

def find_mounted_rodecaster_media() -> Optional[Path]:
    try:
        with open("/proc/mounts", "r", encoding="utf-8") as f:
            for line in f:
                parts = line.split()
                if len(parts) >= 3 and parts[2] in ("vfat", "exfat", "msdos"):
                    mp = Path(parts[1].replace("\\040", " "))
                    if (mp / "pads").is_dir() or (mp / "tx1Compressed.dat").exists():
                        return mp
    except OSError:
        pass
    return None

def find_rodecaster_block_dev() -> Optional[str]:
    try:
        res = subprocess.run(
            ["lsblk", "-J", "-o", "NAME,TRAN,TYPE,SIZE,MOUNTPOINT,VENDOR,MODEL"],
            capture_output=True,
            text=True,
            check=False,
        )
        if res.returncode != 0:
            return None
        data = json.loads(res.stdout)
        for dev in data.get("blockdevices", []):
            tran = (dev.get("tran") or "").lower()
            vendor = (dev.get("vendor") or "").upper()
            model = (dev.get("model") or "").upper()
            if tran == "usb" or "RODE" in vendor or "RODE" in model:
                size_str = str(dev.get("size") or "0B")
                if size_str == "0B":
                    continue
                children = dev.get("children") or []
                if children:
                    return f"/dev/{children[0]['name']}"
                return f"/dev/{dev['name']}"
    except Exception:
        pass
    return None

class TransferMountManager:
    """Handles clean udisks2 / mount lifecycle for RØDECaster eMMC Transfer Mode."""

    def __init__(self, client: RodecasterSyncClient):
        self.client = client
        self.managed_temp_mount: Optional[Path] = None
        self.last_blk_dev: Optional[str] = None

    def active_mount_path(self) -> Optional[Path]:
        if self.managed_temp_mount and self.managed_temp_mount.is_mount():
            return self.managed_temp_mount
        return find_mounted_rodecaster_media()

    def enter_and_mount(self) -> Path:
        existing = self.active_mount_path()
        if existing is not None:
            return existing

        self.client.set_property([15], "transferModeType", 2, type_tag=0x01)

        blk_dev: Optional[str] = None
        for _ in range(40):
            time.sleep(0.25)
            existing = find_mounted_rodecaster_media()
            if existing is not None:
                return existing
            blk_dev = find_rodecaster_block_dev()
            if blk_dev:
                break

        if not blk_dev:
            existing = find_mounted_rodecaster_media()
            if existing is not None:
                return existing
            raise RuntimeError("Timed out waiting for RØDECaster eMMC block device.")

        self.last_blk_dev = blk_dev
        subprocess.run(["udevadm", "settle", "--timeout=3"], check=False)

        existing = find_mounted_rodecaster_media()
        if existing is not None:
            return existing

        udisks = shutil.which("udisksctl")
        if udisks:
            prefix, env = desktop_user_prefix()
            res = subprocess.run(
                prefix + [udisks, "mount", "-b", blk_dev, "--no-user-interaction"],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            if res.returncode == 0:
                existing = find_mounted_rodecaster_media()
                if existing is not None:
                    return existing

        mp = Path(tempfile.mkdtemp(prefix="rodecaster_emmc_"))
        uid = int(os.environ.get("SUDO_UID", "0"))
        gid = int(os.environ.get("SUDO_GID", "0"))
        opts = f"uid={uid},gid={gid},umask=0022" if uid > 0 else "umask=0000"
        last_err = ""
        for _ in range(8):
            existing = find_mounted_rodecaster_media()
            if existing is not None:
                try:
                    mp.rmdir()
                except OSError:
                    pass
                return existing

            res = subprocess.run(
                ["mount", "-t", "vfat", "-o", opts, blk_dev, str(mp)],
                capture_output=True,
                text=True,
                check=False,
            )
            if res.returncode == 0:
                self.managed_temp_mount = mp
                return mp
            last_err = res.stderr.strip()
            time.sleep(0.3)

        try:
            mp.rmdir()
        except OSError:
            pass
        raise RuntimeError(f"Failed to mount {blk_dev}: {last_err}")

    def unmount_and_exit(self) -> None:
        subprocess.run(["sync"], check=False)

        blk_dev = self.last_blk_dev or find_rodecaster_block_dev()
        auto_mp = find_mounted_rodecaster_media()

        udisks = shutil.which("udisksctl")
        if udisks and blk_dev and auto_mp and str(auto_mp).startswith("/run/media"):
            prefix, env = desktop_user_prefix()
            subprocess.run(
                prefix + [udisks, "unmount", "-b", blk_dev, "--no-user-interaction"],
                env=env,
                capture_output=True,
                check=False,
            )

        targets: list[Path] = []
        if self.managed_temp_mount is not None:
            targets.append(self.managed_temp_mount)
        still_mounted = find_mounted_rodecaster_media()
        if still_mounted is not None and still_mounted not in targets:
            targets.append(still_mounted)

        for mp in targets:
            subprocess.run(["umount", "-l", str(mp)], check=False)
            if mp == self.managed_temp_mount:
                try:
                    mp.rmdir()
                except OSError:
                    pass
        self.managed_temp_mount = None

        self.client.set_property([15], "transferModeType", 0, type_tag=0x01)
        time.sleep(0.6)

def prepare_wav_48k(src_path: Path, dst_path: Path) -> str:
    needs_convert = True
    if src_path.suffix.lower() == ".wav":
        try:
            with wave.open(str(src_path), "rb") as wf:
                if wf.getframerate() == 48000 and wf.getsampwidth() in (2, 3) and wf.getcomptype() == "NONE":
                    needs_convert = False
        except wave.Error:
            needs_convert = True

    if not needs_convert:
        shutil.copy2(src_path, dst_path)
        return "Copied native 48kHz PCM WAV"

    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg:
        cmd = [
            ffmpeg,
            "-y",
            "-i",
            str(src_path),
            "-ar",
            "48000",
            "-ac",
            "2",
            "-sample_fmt",
            "s16",
            str(dst_path),
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if res.returncode != 0:
            raise RuntimeError(f"ffmpeg conversion failed: {res.stderr.strip()[-120:]}")
        return "Converted to 48kHz 16-bit stereo WAV via ffmpeg"

    if src_path.suffix.lower() == ".wav":
        shutil.copy2(src_path, dst_path)
        return "Copied WAV (install ffmpeg for automatic 48kHz resampling)"
    raise RuntimeError("Non-WAV file requires ffmpeg installed for conversion")

def play_local_audio(wav_path: Path) -> str:
    prefix, env = desktop_user_prefix()
    players: list[tuple[str, list[str]]] = [
        ("pw-play", [str(wav_path)]),
        ("paplay", [str(wav_path)]),
        ("ffplay", ["-nodisp", "-autoexit", "-loglevel", "error", str(wav_path)]),
        ("aplay", ["-q", str(wav_path)]),
    ]
    for name, args in players:
        exe = shutil.which(name)
        if exe:
            proc = subprocess.Popen(
                prefix + [exe] + args,
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                text=True,
            )
            time.sleep(0.15)
            rc = proc.poll()
            if rc is not None and rc != 0:
                continue
            return f"Playing locally via {name}: {wav_path.name}"
    return "No working audio output found (check desktop output device)"

def trigger_hardware_pad_button(client: RodecasterSyncClient, slot_idx: int) -> bool:
    with client.lock:
        if client.root is None:
            return False
        phys = client.root.resolve_path([0])
        if phys is None:
            return False
        pad_btn_indices = [i for i, c in enumerate(phys.children) if c.type_name == "PADBUTTON"]
        if slot_idx < 0 or slot_idx >= len(pad_btn_indices):
            return False
        btn_path = [0, pad_btn_indices[slot_idx]]

    client.set_property(btn_path, "padButtonPressed", True, type_tag=0x02)

    def _release() -> None:
        time.sleep(0.06)
        try:
            client.set_property(btn_path, "padButtonPressed", False, type_tag=0x03)
        except Exception:
            pass

    threading.Thread(target=_release, daemon=True).start()
    return True

def ensure_pad_effect_node(client: RodecasterSyncClient, pad_idx: int) -> Optional[int]:
    with client.lock:
        if client.root is None:
            return None
        fx_root = client.root.resolve_path([669])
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
                "effectsIdx": 0x01,
                "padIdx": 0x01,
                "reverbOn": 0x03,
                "reverbMix": 0x04,
                "reverbLowCut": 0x04,
                "reverbHighCut": 0x04,
                "reverbModel": 0x01,
                "echoOn": 0x03,
                "echoLowCut": 0x04,
                "echoHighCut": 0x04,
                "echoDelay": 0x04,
                "echoMix": 0x04,
                "echoDecay": 0x04,
                "pitchShiftOn": 0x02,
                "pitchShiftSemitones": 0x04,
                "distortionOn": 0x03,
                "distortionIntensity": 0x04,
                "robotOn": 0x03,
                "robotMix": 0x04,
                "robotLevel": 0x04,
                "voiceDisguiseOn": 0x03,
            },
        )
        fx_root.children.insert(insert_idx, fx_node)

        writer = JuceBinaryWriter()
        writer.write_byte(0x03)
        writer.write_compressed_int(1)
        writer.write_compressed_int(669)
        writer.write_compressed_int(insert_idx)
        fx_node.write_to(writer)

    client.send_sync_payload(writer.to_bytes())
    return insert_idx

def add_new_pad_node(client: RodecasterSyncClient, pad_idx: int, name: str, file_path: str = "", pad_type: int = 1) -> int:
    with client.lock:
        assert client.root is not None
        pads_root = client.root.resolve_path([666])
        assert pads_root is not None
        insert_idx = len(pads_root.children)

        new_node = ValueTree(
            type_name="PAD",
            props={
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
            },
            prop_types={
                "padColourIndex": 0x01,
                "padActive": 0x03,
                "padLoop": 0x03,
                "padReplay": 0x02,
                "padType": 0x01,
                "padName": 0x05,
                "padProgress": 0x04,
                "padFilePath": 0x05,
                "padPlayMode": 0x01,
                "padEnvStart": 0x04,
                "padEnvFadeIn": 0x04,
                "padEnvFadeOut": 0x04,
                "padEnvStop": 0x04,
                "padMixerMode": 0x01,
                "padMixerTriggerMode": 0x01,
                "padMixerCensorCustom": 0x03,
                "padMixerCensorFilePath": 0x05,
                "padMixerFadeInSeconds": 0x04,
                "padMixerFadeOutSeconds": 0x04,
                "padMixerFadeExcludeHost": 0x03,
                "padMixerBackChannelMic2": 0x03,
                "padMixerBackChannelMic3": 0x03,
                "padMixerBackChannelMic4": 0x03,
                "padMixerBackChannelUsb1Comms": 0x03,
                "padMixerBackChannelUsb2Main": 0x03,
                "padMixerBackChannelBluetooth": 0x03,
                "padMixerBackChannelCallMe1": 0x03,
                "padMixerBackChannelCallMe2": 0x03,
                "padMixerBackChannelCallMe3": 0x03,
                "padRCVSyncPadType": 0x01,
                "padEffectInput": 0x01,
                "padEffectTriggerMode": 0x01,
                "padSIPPhoneBookEntry": 0x01,
                "padSIPCallSlot": 0x01,
                "padSIPFlashState": 0x01,
                "padSIPQdLock": 0x03,
                "padTriggerMode": 0x01,
                "padTriggerSend": 0x01,
                "padTriggerType": 0x01,
                "padTriggerCustom": 0x03,
                "padTriggerControl": 0x01,
                "padTriggerChannel": 0x01,
                "padTriggerOn": 0x01,
                "padTriggerOff": 0x01,
                "padIsInternal": 0x03,
                "padGain": 0x04,
                "padIdx": 0x01,
            },
        )
        pads_root.children.insert(insert_idx, new_node)

        writer = JuceBinaryWriter()
        writer.write_byte(0x03)
        writer.write_compressed_int(1)
        writer.write_compressed_int(666)
        writer.write_compressed_int(insert_idx)
        new_node.write_to(writer)

    client.send_sync_payload(writer.to_bytes())
    if pad_type == 2:
        ensure_pad_effect_node(client, pad_idx)
    return insert_idx

def delete_pad_node(
    client: RodecasterSyncClient,
    pad_idx: int,
    child_pos: int,
    mount_root: Optional[Path] = None,
) -> str:
    with client.lock:
        assert client.root is not None
        pads_root = client.root.resolve_path([666])
        assert pads_root is not None
        if 0 <= child_pos < len(pads_root.children):
            pads_root.children.pop(child_pos)

        writer = JuceBinaryWriter()
        writer.write_byte(0x04)
        writer.write_compressed_int(1)
        writer.write_compressed_int(666)
        writer.write_compressed_int(child_pos)

    client.send_sync_payload(writer.to_bytes())

    with client.lock:
        fx_root = client.root.resolve_path([669]) if client.root else None
        if fx_root is not None:
            for fx_pos, fx_node in enumerate(fx_root.children):
                if int(fx_node.props.get("padIdx", fx_node.props.get("effectsIdx", -1))) == pad_idx:
                    fx_root.children.pop(fx_pos)
                    fx_writer = JuceBinaryWriter()
                    fx_writer.write_byte(0x04)
                    fx_writer.write_compressed_int(1)
                    fx_writer.write_compressed_int(669)
                    fx_writer.write_compressed_int(fx_pos)
                    client.send_sync_payload(fx_writer.to_bytes())
                    break

    if mount_root is not None:
        slot_dir = mount_root / "pads" / str(pad_idx + 1)
        if slot_dir.is_dir():
            shutil.rmtree(slot_dir, ignore_errors=True)
            subprocess.run(["sync"], check=False)
            return f"Deleted Pad Slot #{pad_idx + 1} and removed pads/{pad_idx + 1}/ from eMMC."

    return f"Deleted Pad Slot #{pad_idx + 1} from SyncTree."

def upload_audio_to_mounted_pad(
    client: RodecasterSyncClient,
    mount_root: Path,
    pad_idx: int,
    child_pos: Optional[int],
    local_audio_path: Path,
    custom_name: Optional[str] = None,
) -> str:
    if not local_audio_path.is_file():
        raise FileNotFoundError(f"File not found: {local_audio_path}")

    safe_stem = "".join(c if (c.isalnum() or c in "-_") else "_" for c in local_audio_path.stem).strip("_") or f"pad_{pad_idx + 1}"
    target_filename = f"{safe_stem}.wav"
    pad_name = custom_name or safe_stem
    slot_dir_num = pad_idx + 1
    device_file_path = f"/Application/emmc-data/pads/{slot_dir_num}/{target_filename}"

    slot_dir = mount_root / "pads" / str(slot_dir_num)
    slot_dir.mkdir(parents=True, exist_ok=True)
    for existing in slot_dir.glob("*"):
        if existing.is_file():
            existing.unlink()

    dst_wav = slot_dir / target_filename
    conv_msg = prepare_wav_48k(local_audio_path, dst_wav)
    subprocess.run(["sync"], check=False)

    if child_pos is None:
        add_new_pad_node(client, pad_idx, pad_name, device_file_path, pad_type=1)
    else:
        path = [666, child_pos]
        client.set_property(path, "padType", 1, type_tag=0x01)
        client.set_property(path, "padName", pad_name, type_tag=0x05)
        client.set_property(path, "padFilePath", device_file_path, type_tag=0x05)

    return f"Uploaded {target_filename} -> {slot_dir}/ ({conv_msg}). Press [T] when ready to apply!"

def compute_visible_banks(pads_by_idx: dict[int, tuple[int, ValueTree]], slots_per_bank: int, max_user_banks: int) -> int:
    max_user_slot = max_user_banks * slots_per_bank - 1
    occupied_banks = [
        idx // slots_per_bank
        for idx, (_, node) in pads_by_idx.items()
        if 0 <= idx <= max_user_slot and int(node.props.get("padColourIndex", 0)) >= 0
    ]
    highest_bank = max(occupied_banks, default=0)
    return max(5, min(max_user_banks, highest_bank + 2))

def run_pad_configurator(stdscr: curses.window, client: RodecasterSyncClient, mount_mgr: TransferMountManager) -> None:
    curses.curs_set(0)
    stdscr.nodelay(True)
    stdscr.keypad(True)

    colour_fg_attrs: dict[int, int] = {}
    colour_hi_attrs: dict[int, int] = {}
    if curses.has_colors():
        curses.start_color()
        curses.use_default_colors()
        curses.init_pair(1, curses.COLOR_CYAN, -1)
        curses.init_pair(2, curses.COLOR_GREEN, -1)
        curses.init_pair(3, curses.COLOR_YELLOW, -1)
        curses.init_pair(4, curses.COLOR_RED, -1)
        curses.init_pair(5, curses.COLOR_MAGENTA, -1)
        curses.init_pair(7, curses.COLOR_BLACK, curses.COLOR_GREEN)
        curses.init_pair(8, curses.COLOR_BLUE, -1)

        # High-contrast 256-color palette (bright foregrounds + solid dark-charcoal highlight bg 236)
        has_256 = getattr(curses, "COLORS", 8) >= 256
        hi_bg = 236 if has_256 else curses.COLOR_BLACK

        red_fg = 203 if has_256 else curses.COLOR_RED
        orange_fg = 208 if has_256 else curses.COLOR_YELLOW
        amber_fg = 214 if has_256 else curses.COLOR_YELLOW
        yellow_fg = 226 if has_256 else curses.COLOR_YELLOW
        lime_fg = 154 if has_256 else curses.COLOR_GREEN
        green_fg = 46 if has_256 else curses.COLOR_GREEN
        cyan_fg = 51 if has_256 else curses.COLOR_CYAN
        blue_fg = 39 if has_256 else curses.COLOR_BLUE
        indigo_fg = 99 if has_256 else curses.COLOR_BLUE
        purple_fg = 135 if has_256 else curses.COLOR_MAGENTA
        lilac_fg = 183 if has_256 else curses.COLOR_MAGENTA
        pink_fg = 205 if has_256 else curses.COLOR_MAGENTA

        # Normal foreground pairs (on default terminal background)
        curses.init_pair(20, red_fg, -1)
        curses.init_pair(21, orange_fg, -1)
        curses.init_pair(22, amber_fg, -1)
        curses.init_pair(23, yellow_fg, -1)
        curses.init_pair(24, lime_fg, -1)
        curses.init_pair(25, green_fg, -1)
        curses.init_pair(26, cyan_fg, -1)
        curses.init_pair(27, blue_fg, -1)
        curses.init_pair(28, indigo_fg, -1)
        curses.init_pair(29, purple_fg, -1)
        curses.init_pair(30, lilac_fg, -1)
        curses.init_pair(31, pink_fg, -1)

        # Highlighted pairs: bright LED text on solid dark-charcoal background (NO A_REVERSE muddy wash)
        curses.init_pair(40, red_fg, hi_bg)
        curses.init_pair(41, orange_fg, hi_bg)
        curses.init_pair(42, amber_fg, hi_bg)
        curses.init_pair(43, yellow_fg, hi_bg)
        curses.init_pair(44, lime_fg, hi_bg)
        curses.init_pair(45, green_fg, hi_bg)
        curses.init_pair(46, cyan_fg, hi_bg)
        curses.init_pair(47, blue_fg, hi_bg)
        curses.init_pair(48, indigo_fg, hi_bg)
        curses.init_pair(49, purple_fg, hi_bg)
        curses.init_pair(50, lilac_fg, hi_bg)
        curses.init_pair(51, pink_fg, hi_bg)
        curses.init_pair(52, curses.COLOR_WHITE, hi_bg)

        for idx in range(12):
            colour_fg_attrs[idx] = curses.color_pair(20 + idx) | curses.A_BOLD
            colour_hi_attrs[idx] = curses.color_pair(40 + idx) | curses.A_BOLD

    c_title = curses.color_pair(1) | curses.A_BOLD
    c_green = curses.color_pair(2)
    c_warn = curses.color_pair(3)
    c_pad = curses.color_pair(5)
    c_neutral_sel = curses.color_pair(52) | curses.A_BOLD
    c_neutral_hdr = curses.A_BOLD
    c_active = curses.color_pair(7) | curses.A_BOLD
    c_unassigned_hi = curses.color_pair(52) | curses.A_BOLD

    focus_pane = "GRID"
    grid_row = 0
    grid_col = 0
    selected_slot = 0
    selected_field = 0
    local_bank_idx: Optional[int] = None
    status_msg = "Arrows + Enter/Space to select pad or bank | Keys 1-8 jump to bank | [D] Delete pad."

    while True:
        with client.lock:
            root = client.root
            if root is None:
                stdscr.erase()
                safe_addstr(stdscr, 1, 2, "Waiting for SyncTree...", c_warn)
                stdscr.refresh()
                time.sleep(0.03)
                continue

            sys_node = root.resolve_path([15])
            gui_node = root.resolve_path([7])
            pads_root = root.resolve_path([666])
            pad_fx_root = root.resolve_path([669])

            board_type = int(sys_node.props.get("boardType", 1)) if sys_node else 1
            transfer_mode = int(sys_node.props.get("transferModeType", 0)) if sys_node else 0
            hw_bank_idx = int(gui_node.props.get("selectedBank", 0)) if gui_node else 0
            if local_bank_idx is None:
                local_bank_idx = hw_bank_idx

            if board_type == 1:
                slots_per_bank, max_user_banks, cols, rows = 6, 7, 2, 3
            else:
                slots_per_bank, max_user_banks, cols, rows = 8, 8, 4, 2

            all_pads = list(pads_root.children) if pads_root else []
            pads_by_idx: dict[int, tuple[int, ValueTree]] = {}
            for pos, pnode in enumerate(all_pads):
                if pnode.type_name == "PAD":
                    pads_by_idx[int(pnode.props.get("padIdx", -1))] = (pos, pnode)

            num_banks = compute_visible_banks(pads_by_idx, slots_per_bank, max_user_banks)
            bank_idx = max(0, min(local_bank_idx, num_banks - 1))
            grid_row = max(0, min(grid_row, rows))
            grid_col = max(0, min(grid_col, cols - 1))

            if grid_row < rows:
                selected_slot = (grid_col * rows + grid_row) if board_type == 1 else (grid_row * cols + grid_col)

            pad_fx_by_idx: dict[int, tuple[int, ValueTree]] = {}
            if pad_fx_root:
                for fx_pos, fx_node in enumerate(pad_fx_root.children):
                    key_idx = int(fx_node.props.get("padIdx", fx_node.props.get("effectsIdx", fx_pos)))
                    pad_fx_by_idx[key_idx] = (fx_pos, fx_node)

            cur_pad_idx = bank_idx * slots_per_bank + selected_slot
            cur_entry = pads_by_idx.get(cur_pad_idx)
            cur_child_pos = cur_entry[0] if cur_entry else None
            cur_node = cur_entry[1] if cur_entry else None
            cur_fx_entry = pad_fx_by_idx.get(cur_pad_idx)

            fields: list[tuple[list[int], str, str, Any, int]] = []
            if cur_node is not None and cur_child_pos is not None:
                p = cur_node.props
                p_path = [666, cur_child_pos]
                ptype = int(p.get("padType", 1))
                raw_col = int(p.get("padColourIndex", 0))
                col_idx = raw_col % 12 if raw_col >= 0 else 0
                col_label = next((lbl for i, lbl in PAD_COLOUR_DEFS if i == col_idx), f"Colour {col_idx}")

                fields = [
                    (p_path, "padName", "Pad Name", p.get("padName", ""), 0),
                    (p_path, "padType", "Pad Type", PAD_TYPE_NAMES.get(ptype, f"Type {ptype}"), c_neutral_hdr),
                    (p_path, "padColourIndex", "LED Colour", f"{col_idx}: {col_label}", colour_fg_attrs.get(col_idx, 0)),
                ]
                if ptype == 1:
                    pmode = int(p.get("padPlayMode", 0))
                    fields.extend([
                        (p_path, "padFilePath", "Audio File", p.get("padFilePath", "(None)"), 0),
                        (p_path, "padPlayMode", "Play Mode", PLAY_MODE_NAMES.get(pmode, str(pmode)), 0),
                        (p_path, "padLoop", "Loop Playback", bool(p.get("padLoop", False)), 0),
                        (p_path, "padReplay", "Retrigger / Replay", bool(p.get("padReplay", True)), 0),
                        (p_path, "padGain", "Pad Gain (dB)", f"{float(p.get('padGain', 0.0)):+.1f} dB", 0),
                        (p_path, "padEnvFadeIn", "Fade In (0.0-1.0)", f"{float(p.get('padEnvFadeIn', 0.0)):.2f}", 0),
                        (p_path, "padEnvFadeOut", "Fade Out (0.0-1.0)", f"{float(p.get('padEnvFadeOut', 1.0)):.2f}", 0),
                    ])
                elif ptype == 2:
                    fields.extend([
                        (p_path, "padEffectInput", "Effect Input Channel", int(p.get("padEffectInput", 0)), 0),
                        (p_path, "padEffectTriggerMode", "Trigger Mode (0=Tog/1=Hold)", int(p.get("padEffectTriggerMode", 0)), 0),
                    ])
                    if cur_fx_entry is not None:
                        fx_pos, fx_node = cur_fx_entry
                        fx_path = [669, fx_pos]
                        fxp = fx_node.props
                        for fx_key, fx_lbl in [
                            ("pitchShiftOn", "FX: Pitch Shift Enabled"),
                            ("pitchShiftSemitones", "FX: Pitch Semitones (-12..12)"),
                            ("robotOn", "FX: Robot Enabled"),
                            ("robotMix", "FX: Robot Mix (0.0-1.0)"),
                            ("distortionOn", "FX: Megaphone/Distortion On"),
                            ("distortionIntensity", "FX: Distortion Intensity"),
                            ("reverbOn", "FX: Reverb Enabled"),
                            ("reverbMix", "FX: Reverb Mix (0.0-1.0)"),
                            ("echoOn", "FX: Echo Enabled"),
                            ("echoMix", "FX: Echo Mix (0.0-1.0)"),
                            ("voiceDisguiseOn", "FX: Voice Disguise Enabled"),
                        ]:
                            if fx_key in fxp:
                                fields.append((fx_path, fx_key, fx_lbl, fxp[fx_key], c_green))
                elif ptype == 3:
                    fields.extend([
                        (p_path, "padMixerMode", "Mixer Action Mode", int(p.get("padMixerMode", 0)), 0),
                        (p_path, "padMixerTriggerMode", "Trigger Mode (0=Tog/1=Hold)", int(p.get("padMixerTriggerMode", 0)), 0),
                        (p_path, "padMixerFadeInSeconds", "Fade In (sec)", f"{float(p.get('padMixerFadeInSeconds', 0.0)):.2f}s", 0),
                        (p_path, "padMixerFadeOutSeconds", "Fade Out (sec)", f"{float(p.get('padMixerFadeOutSeconds', 0.0)):.2f}s", 0),
                    ])
                elif ptype == 6:
                    fields.extend([
                        (p_path, "padTriggerChannel", "MIDI Channel", int(p.get("padTriggerChannel", 1)), 0),
                        (p_path, "padTriggerControl", "MIDI Note / CC", int(p.get("padTriggerControl", 0)), 0),
                        (p_path, "padTriggerOn", "MIDI On Value", int(p.get("padTriggerOn", 127)), 0),
                        (p_path, "padTriggerOff", "MIDI Off Value", int(p.get("padTriggerOff", 0)), 0),
                    ])
            else:
                fields = [
                    ([], "_create", "Action", "Press [Enter] to create pad (or [T] -> [U] to upload WAV)", c_warn),
                ]

            selected_field = max(0, min(selected_field, len(fields) - 1))

            # --- Render UI ---
            stdscr.erase()
            max_y, max_x = stdscr.getmaxyx()

            mp = mount_mgr.active_mount_path()
            if mp is not None:
                mode_badge = f"TRANSFER MODE: MOUNTED ({mp})"
            elif transfer_mode == 2:
                mode_badge = "TRANSFER MODE: MOUNTING..."
            else:
                mode_badge = "NORMAL MODE"

            header = f" RØDECaster SMART Pad Configurator | {mode_badge} "
            safe_addstr(stdscr, 0, 0, "=" * (max_x - 1), c_title)
            safe_addstr(stdscr, 1, 1, header, c_warn if (transfer_mode or mp) else c_title)
            safe_addstr(stdscr, 2, 0, "=" * (max_x - 1), c_title)

            # Left Pane: Pad Grid (no pad highlighted when cursor is on [< Prev Bank] / [Next Bank >])
            on_bank_arrows = focus_pane == "GRID" and grid_row == rows
            grid_hdr_attr = c_neutral_sel if focus_pane == "GRID" else c_neutral_hdr
            safe_addstr(stdscr, 4, 2, " [1] PAD GRID ", grid_hdr_attr)
            tile_w = 24
            for r_off in range(rows):
                for c_off in range(cols):
                    slot = (c_off * rows + r_off) if board_type == 1 else (r_off * cols + c_off)
                    disp_num = r_off * cols + c_off + 1
                    y = 6 + r_off * 4
                    x = 2 + c_off * (tile_w + 2)
                    p_idx = bank_idx * slots_per_bank + slot
                    entry = pads_by_idx.get(p_idx)
                    is_cursor = focus_pane == "GRID" and grid_row == r_off and grid_col == c_off
                    is_active_pad = (not on_bank_arrows) and (slot == selected_slot)

                    if entry is None:
                        prefix = "▶" if (is_cursor or is_active_pad) else " "
                        label = f"{prefix}{disp_num}: (Unassigned)"
                        sub = f"  [Slot #{p_idx + 1}]"
                        attr = c_unassigned_hi if (is_cursor or is_active_pad) else curses.A_DIM
                    else:
                        _, pnode = entry
                        pname = str(pnode.props.get("padName") or f"Pad {disp_num}")[: tile_w - 6]
                        ptype = int(pnode.props.get("padType", 1))
                        raw_ci = int(pnode.props.get("padColourIndex", 0))
                        col_i = raw_ci % 12 if raw_ci >= 0 else 0
                        active = bool(pnode.props.get("padActive", False))
                        prog = float(pnode.props.get("padProgress", 0.0) or 0.0)
                        prefix = "▶" if (is_cursor or is_active_pad) else " "
                        label = f"{prefix}{disp_num}: {pname}"
                        sub = f"  [{PAD_TYPE_NAMES.get(ptype, 'Pad')}]"
                        if is_cursor or is_active_pad:
                            attr = colour_hi_attrs.get(col_i, c_unassigned_hi)
                        elif active or prog > 0.001:
                            attr = c_active
                        else:
                            attr = colour_fg_attrs.get(col_i, c_pad)

                    safe_addstr(stdscr, y, x, f"{label:<{tile_w}}", attr)
                    safe_addstr(stdscr, y + 1, x, f"{sub:<{tile_w}}", attr)

            # Neutral [< Prev Bank] and [Next Bank >] row + Neutral Bank Indicator Bar [1]..[N]
            nav_y = 6 + rows * 4
            prev_selected = focus_pane == "GRID" and grid_row == rows and grid_col == 0
            next_selected = focus_pane == "GRID" and grid_row == rows and grid_col >= 1
            safe_addstr(stdscr, nav_y, 2, f"{'  < Prev Bank  ':^{tile_w}}", c_neutral_sel if prev_selected else c_neutral_hdr)
            safe_addstr(stdscr, nav_y, 2 + (tile_w + 2), f"{'  Next Bank >  ':^{tile_w}}", c_neutral_sel if next_selected else c_neutral_hdr)

            bank_bar_y = nav_y + 2
            safe_addstr(stdscr, bank_bar_y, 2, "Bank:", c_neutral_hdr)
            bx = 8
            for b_i in range(num_banks):
                b_txt = f" [{b_i + 1}] "
                safe_addstr(stdscr, bank_bar_y, bx, b_txt, c_neutral_sel if b_i == bank_idx else curses.A_DIM)
                bx += len(b_txt) + 1

            # Right Pane: Selected Pad Settings
            right_x = 2 + cols * (tile_w + 2) + 3
            if right_x + 25 < max_x:
                set_hdr_attr = c_neutral_sel if focus_pane == "SETTINGS" else c_neutral_hdr
                safe_addstr(
                    stdscr,
                    4,
                    right_x,
                    f" [2] PAD {selected_slot + 1} SETTINGS (Slot #{cur_pad_idx + 1}) ",
                    set_hdr_attr,
                )
                for f_idx, (_, _, flabel, fval, fval_attr) in enumerate(fields):
                    fy = 6 + f_idx * 2
                    if fy >= max_y - 4:
                        break
                    is_f_sel = focus_pane == "SETTINGS" and f_idx == selected_field
                    prefix = "▶ " if is_f_sel else "  "
                    if is_f_sel:
                        safe_addstr(stdscr, fy, right_x, f"{prefix}{flabel:<26}: {fval}", c_neutral_sel)
                    else:
                        safe_addstr(stdscr, fy, right_x, f"{prefix}{flabel:<26}: ", 0)
                        safe_addstr(stdscr, fy, right_x + 30, str(fval), fval_attr)

            # Footer
            safe_addstr(stdscr, max_y - 3, 0, "-" * (max_x - 1), c_title)
            safe_addstr(stdscr, max_y - 2, 1, status_msg, c_green)
            if focus_pane == "GRID":
                help_bar = f"[Arrows] Move  [Enter/Space] Settings / Bank  [1-{num_banks}] Bank  [T] Transfer  [U] Upload  [D] Delete  [P] Play  [Q] Quit"
            else:
                help_bar = f"[Up/Down] Setting  [Enter/Space] Edit / Dropdown  [Esc/Left] Back to Grid  [1-{num_banks}] Bank  [D] Delete  [Q] Quit"
            safe_addstr(stdscr, max_y - 1, 1, help_bar, c_title)

        stdscr.refresh()
        ch = stdscr.getch()
        if ch == -1:
            time.sleep(0.03)
            continue

        if ch in (ord("q"), ord("Q")):
            if mount_mgr.active_mount_path() is not None or transfer_mode != 0:
                status_msg = "Unmounting & exiting Transfer Mode before quit..."
                safe_addstr(stdscr, max_y - 2, 1, status_msg, c_warn)
                stdscr.refresh()
                mount_mgr.unmount_and_exit()
            break

        # Direct Bank Selection Keys 1..num_banks
        elif ord("1") <= ch <= ord(str(num_banks)):
            new_bank = ch - ord("1")
            local_bank_idx = new_bank
            client.set_property([7], "selectedBank", new_bank, type_tag=0x01)
            selected_field = 0
            status_msg = f"Switched to Bank {new_bank + 1}"

        # Delete / Remove Selected Pad (D or Delete key)
        elif ch in (ord("d"), ord("D"), curses.KEY_DC):
            if cur_node is None or cur_child_pos is None:
                status_msg = f"Slot #{cur_pad_idx + 1} is already unassigned."
            else:
                pname = str(cur_node.props.get("padName") or f"Slot #{cur_pad_idx + 1}")
                if prompt_confirm(stdscr, f"Delete pad '{pname}' (Slot #{cur_pad_idx + 1})?"):
                    mp = mount_mgr.active_mount_path()
                    status_msg = delete_pad_node(client, cur_pad_idx, cur_child_pos, mp)
                    focus_pane = "GRID"
                    selected_field = 0
                else:
                    status_msg = "Delete cancelled."

        # Toggle Transfer Mode with automatic udisks2 / vfat mount & unmount (T)
        elif ch in (ord("t"), ord("T")):
            try:
                if transfer_mode == 0 and mount_mgr.active_mount_path() is None:
                    status_msg = "Entering Pad Transfer Mode & mounting eMMC..."
                    safe_addstr(stdscr, max_y - 2, 1, status_msg, c_warn)
                    stdscr.refresh()
                    mp = mount_mgr.enter_and_mount()
                    status_msg = f"Transfer Mode ON — mounted at {mp} (press [U] to upload WAV)"
                else:
                    status_msg = "Unmounting & exiting Transfer Mode..."
                    safe_addstr(stdscr, max_y - 2, 1, status_msg, c_warn)
                    stdscr.refresh()
                    mount_mgr.unmount_and_exit()
                    status_msg = "Transfer Mode OFF — unmounted & returned to Normal Mode"
            except Exception as exc:
                status_msg = f"Transfer Mode error: {exc}"

        # Upload WAV file (requires Transfer Mode mounted first!) (U)
        elif ch in (ord("u"), ord("U")):
            mp = mount_mgr.active_mount_path()
            if mp is None:
                status_msg = "Not in Transfer Mode! Press [T] first to enter Transfer Mode & mount the eMMC drive."
                continue

            wav_in = prompt_string(stdscr, "Path to audio file (.wav/.mp3/.ogg)")
            if wav_in:
                src_file = Path(os.path.expanduser(wav_in))
                default_title = src_file.stem[:18]
                pad_title = prompt_string(stdscr, "Pad display name", default_title)
                if pad_title is not None:
                    try:
                        status_msg = "Converting & writing WAV to mounted eMMC..."
                        safe_addstr(stdscr, max_y - 2, 1, status_msg, c_warn)
                        stdscr.refresh()
                        status_msg = upload_audio_to_mounted_pad(
                            client,
                            mp,
                            cur_pad_idx,
                            cur_child_pos,
                            src_file,
                            pad_title or default_title,
                        )
                    except Exception as exc:
                        status_msg = f"Upload error: {exc}"

        # Play / Preview Pad Audio (P)
        elif ch in (ord("p"), ord("P")):
            if cur_node is None:
                status_msg = "Pad is unassigned — press [T] then [U] to upload audio first."
            else:
                mp = mount_mgr.active_mount_path()
                fp = str(cur_node.props.get("padFilePath", ""))
                if (transfer_mode == 2 or mp is not None) and fp:
                    if mp is None:
                        status_msg = "Transfer Mode active but drive not mounted — press [T] to mount."
                        continue
                    rel = fp.replace("/Application/emmc-data/", "").lstrip("/")
                    local_wav = mp / rel
                    if local_wav.is_file():
                        status_msg = play_local_audio(local_wav)
                    else:
                        status_msg = f"File not found on mounted eMMC: {local_wav}"
                else:
                    if trigger_hardware_pad_button(client, selected_slot):
                        status_msg = f"Triggered Pad {selected_slot + 1} (Slot #{cur_pad_idx + 1}) on RØDECaster"
                    else:
                        status_msg = f"Could not trigger PADBUTTON for slot {selected_slot + 1}"

        # GRID navigation & selection
        elif focus_pane == "GRID":
            if ch == curses.KEY_UP:
                grid_row = (grid_row - 1) % (rows + 1)
            elif ch == curses.KEY_DOWN:
                grid_row = (grid_row + 1) % (rows + 1)
            elif ch == curses.KEY_LEFT:
                grid_col = (grid_col - 1) % cols
            elif ch == curses.KEY_RIGHT:
                grid_col = (grid_col + 1) % cols
            elif ch in (10, 13, ord(" ")):
                if grid_row == rows:
                    delta = -1 if grid_col == 0 else 1
                    new_bank = (bank_idx + delta) % num_banks
                    local_bank_idx = new_bank
                    client.set_property([7], "selectedBank", new_bank, type_tag=0x01)
                    status_msg = f"Switched to Bank {new_bank + 1}"
                else:
                    focus_pane = "SETTINGS"
                    selected_field = 0
                    status_msg = f"Editing Pad {selected_slot + 1} settings — [Esc] or [Left] returns to Grid"

        # SETTINGS navigation & dropdown/value editing
        elif focus_pane == "SETTINGS":
            if ch in (27, curses.KEY_LEFT):
                focus_pane = "GRID"
                status_msg = "Returned focus to Pad Grid"
            elif ch == curses.KEY_UP:
                selected_field = (selected_field - 1) % len(fields)
            elif ch == curses.KEY_DOWN:
                selected_field = (selected_field + 1) % len(fields)
            elif ch in (10, 13, ord(" ")):
                if cur_node is None or cur_child_pos is None:
                    new_name = prompt_string(stdscr, "New Pad Name", f"Pad {cur_pad_idx + 1}")
                    if new_name:
                        add_new_pad_node(client, cur_pad_idx, new_name)
                        status_msg = f"Created pad #{cur_pad_idx + 1}: {new_name}"
                    continue

                target_path, fkey, flabel, _, _ = fields[selected_field]
                target_node = client.root.resolve_path(target_path) if client.root else None
                props = target_node.props if target_node else {}
                drop_y = 6 + selected_field * 2
                drop_x = right_x + 28

                if fkey == "padName":
                    val = prompt_string(stdscr, "Pad Name", str(props.get("padName", "")))
                    if val is not None:
                        client.set_property(target_path, "padName", val, type_tag=0x05)
                        status_msg = f"Updated padName -> {val}"

                elif fkey == "padType":
                    opts = [(v, lbl, c_neutral_hdr, c_neutral_sel) for v, lbl in PAD_TYPE_OPTIONS]
                    chosen = prompt_dropdown(stdscr, drop_y, drop_x, "Select Pad Type", opts, int(props.get("padType", 1)))
                    if chosen is not None:
                        client.set_property(target_path, "padType", chosen, type_tag=0x01)
                        if chosen == 2:
                            ensure_pad_effect_node(client, cur_pad_idx)
                        status_msg = f"Updated padType -> {PAD_TYPE_NAMES[chosen]}"

                elif fkey == "padColourIndex":
                    opts = [
                        (idx, f"{idx:2d}: {lbl}", colour_fg_attrs.get(idx, 0), colour_hi_attrs.get(idx, 0))
                        for idx, lbl in PAD_COLOUR_DEFS
                    ]
                    chosen = prompt_dropdown(
                        stdscr,
                        drop_y,
                        drop_x,
                        "Select LED Colour",
                        opts,
                        int(props.get("padColourIndex", 0)) % 12,
                    )
                    if chosen is not None:
                        client.set_property(target_path, "padColourIndex", chosen, type_tag=0x01)
                        status_msg = f"Updated LED Colour -> {PAD_COLOUR_DEFS[chosen][1]}"

                elif fkey == "padPlayMode":
                    opts = [(v, lbl, c_neutral_hdr, c_neutral_sel) for v, lbl in PLAY_MODE_OPTIONS]
                    chosen = prompt_dropdown(stdscr, drop_y, drop_x, "Select Play Mode", opts, int(props.get("padPlayMode", 0)))
                    if chosen is not None:
                        client.set_property(target_path, "padPlayMode", chosen, type_tag=0x01)
                        status_msg = f"Updated padPlayMode -> {PLAY_MODE_NAMES[chosen]}"

                elif fkey == "padFilePath":
                    val = prompt_string(stdscr, "Device File Path", str(props.get("padFilePath", "")))
                    if val is not None:
                        client.set_property(target_path, "padFilePath", val, type_tag=0x05)
                        status_msg = f"Updated padFilePath -> {val}"

                elif isinstance(props.get(fkey), bool):
                    nxt_b = not bool(props.get(fkey, False))
                    client.set_property(target_path, fkey, nxt_b)
                    status_msg = f"Updated {fkey} -> {nxt_b}"

                elif isinstance(props.get(fkey), float):
                    val = prompt_string(stdscr, flabel, f"{float(props.get(fkey, 0.0)):.2f}")
                    if val is not None:
                        try:
                            fval = float(val)
                            if fkey == "padGain":
                                fval = max(-30.0, min(12.0, fval))
                            elif fkey == "pitchShiftSemitones":
                                fval = max(-12.0, min(12.0, fval))
                            client.set_property(target_path, fkey, fval, type_tag=0x04)
                            status_msg = f"Updated {fkey} -> {fval:.2f}"
                        except ValueError:
                            status_msg = f"Invalid float for {fkey}"
                elif isinstance(props.get(fkey), int):
                    val = prompt_string(stdscr, flabel, str(int(props.get(fkey, 0))))
                    if val is not None:
                        try:
                            ival = int(val)
                            client.set_property(target_path, fkey, ival, type_tag=0x01)
                            status_msg = f"Updated {fkey} -> {ival}"
                        except ValueError:
                            status_msg = f"Invalid integer for {fkey}"

def main() -> None:
    client = RodecasterSyncClient()
    client.connect()
    mount_mgr = TransferMountManager(client)
    try:
        curses.wrapper(run_pad_configurator, client, mount_mgr)
    finally:
        if mount_mgr.active_mount_path() is not None:
            mount_mgr.unmount_and_exit()
        client.close()

if __name__ == "__main__":
    main()
