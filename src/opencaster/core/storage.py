"""
RØDECaster Linux Companion - Storage & eMMC Transfer Mode Management.
Handles USB Mass Storage gadget mounting (udisks2 / udevadm), audio conversion
to 48 kHz 16-bit stereo PCM WAV via ffmpeg, and pad file management on eMMC.
MIT License.
"""

from __future__ import annotations

import json
import os
import pwd
import shutil
import subprocess
import tempfile
import time
import wave
from pathlib import Path
from typing import TYPE_CHECKING, Optional

if TYPE_CHECKING:
    from opencaster.core.client import RodecasterClient


def desktop_user_prefix() -> tuple[list[str], dict[str, str]]:
    """
    Ensure commands run as the desktop user when invoked under sudo,
    avoiding root-owned desktop mounts or missing DBUS runtime variables.
    """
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
    """Inspect /proc/mounts to locate an active RØDECaster FAT filesystem."""
    try:
        with open("/proc/mounts", "r", encoding="utf-8") as f:
            for line in f:
                parts = line.split()
                if len(parts) >= 3 and parts[2] in ("vfat", "exfat", "msdos"):
                    mp = Path(parts[1].replace("\\040", " "))
                    if (
                        (mp / "pads").is_dir()
                        or (mp / "tx1Compressed.dat").exists()
                        or (mp / "RODECaster").is_dir()
                        or "RODE" in mp.name.upper()
                    ):
                        return mp
    except OSError:
        pass
    return None


def find_rodecaster_block_dev() -> Optional[str]:
    """Query lsblk to locate the USB block device node for RØDECaster storage."""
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
                if str(dev.get("size") or "0B") == "0B":
                    continue
                children = dev.get("children") or []
                if children:
                    return f"/dev/{children[0]['name']}"
                return f"/dev/{dev['name']}"
    except Exception:
        pass
    return None


def prepare_wav_48k(src_path: Path, dst_path: Path) -> str:
    """
    Ensure the audio file is converted to 48 kHz, 16-bit stereo PCM WAV.
    Copies natively if already compliant; converts via ffmpeg for all other audio formats.
    """
    needs_convert = True
    if src_path.suffix.lower() == ".wav":
        try:
            with wave.open(str(src_path), "rb") as wf:
                if (
                    wf.getframerate() == 48000
                    and wf.getnchannels() in (1, 2)
                    and wf.getsampwidth() in (2, 3)
                    and wf.getcomptype() == "NONE"
                ):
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

    raise RuntimeError("Non-WAV audio files require ffmpeg installed for conversion.")


class TransferMountManager:
    """
    Manages the lifecycle of mounting and unmounting the RØDECaster's internal
    eMMC partition (/dev/mmcblk1p4) or microSD storage over USB Mass Storage.
    """

    def __init__(self, client: RodecasterClient) -> None:
        self.client = client
        self.managed_temp_mount: Optional[Path] = None
        self.last_blk_dev: Optional[str] = None

    def active_mount_path(self) -> Optional[Path]:
        """Return path of current mount point if accessible."""
        if self.managed_temp_mount and self.managed_temp_mount.is_mount():
            return self.managed_temp_mount
        return find_mounted_rodecaster_media()

    def enter_emmc_and_mount(self, timeout_sec: float = 12.0) -> Path:
        """
        Request eMMC Transfer Mode (transferModeType = 2) on the console,
        wait for the USB block device to appear, and mount the FAT32 volume.
        """
        existing = self.active_mount_path()
        if existing is not None:
            return existing

        # Signal console to expose internal eMMC storage LUN
        self.client.set_transfer_mode(2)

        blk_dev: Optional[str] = None
        steps = max(1, int(timeout_sec / 0.25))
        for _ in range(steps):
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
            raise TimeoutError("Timed out waiting for RØDECaster eMMC block device to enumerate.")

        self.last_blk_dev = blk_dev
        subprocess.run(["udevadm", "settle", "--timeout=3"], check=False)

        existing = find_mounted_rodecaster_media()
        if existing is not None:
            return existing

        # Attempt user-space desktop mount via udisksctl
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

        # Root fallback mount
        if os.geteuid() == 0:
            mp = Path(tempfile.mkdtemp(prefix="rodecaster_emmc_"))
            uid = int(os.environ.get("SUDO_UID", "0"))
            gid = int(os.environ.get("SUDO_GID", "0"))
            opts = f"uid={uid},gid={gid},umask=0022" if uid > 0 else "umask=0000"
            last_err = ""
            for _ in range(6):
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

        raise RuntimeError(f"Could not automatically mount block device {blk_dev}. Check udisks2 permissions.")

    def unmount_and_exit(self) -> None:
        """
        Flush filesystem buffers, unmount volume cleanly, and return console
        to Normal Mode (transferModeType = 0) so audio buffers reload.
        """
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

        # Return console to normal operating mode
        self.client.set_transfer_mode(0)
        time.sleep(0.5)

    def upload_pad_audio(self, pad_idx: int, local_audio: Path) -> tuple[str, str]:
        """
        Mount eMMC storage, convert/copy audio file to pads/<slot_num>/<target_filename>,
        unmount cleanly, and return (dev_path, safe_stem).
        """
        was_in_emmc = (self.client.transfer_mode == 2)
        mp = self.enter_emmc_and_mount()
        safe_stem = "".join(c if (c.isalnum() or c in "-_") else "_" for c in local_audio.stem).strip("_") or f"pad_{pad_idx + 1}"
        target_filename = f"{safe_stem}.wav"
        slot_num = pad_idx + 1
        slot_dir = mp / "pads" / str(slot_num)
        slot_dir.mkdir(parents=True, exist_ok=True)

        for old in slot_dir.glob("*"):
            if old.is_file():
                try:
                    old.unlink()
                except OSError:
                    pass

        dst_wav = slot_dir / target_filename
        prepare_wav_48k(local_audio, dst_wav)
        subprocess.run(["sync"], check=False)

        if not was_in_emmc:
            self.unmount_and_exit()

        dev_path = f"/Application/emmc-data/pads/{slot_num}/{target_filename}"
        return dev_path, safe_stem

