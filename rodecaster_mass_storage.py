"""
rodecaster_mass_storage.py
Interactive & CLI utility to inspect the RØDECaster's current USB Transfer Mode
and switch safely between:
  0: Normal Mode (Audio + SyncTree HID)
  1: SD Card Transfer Mode (Exports inserted microSD card over USB Mass Storage)
  2: eMMC Pad Transfer Mode (Exports internal SMART Pad storage over USB Mass Storage)
"""

from __future__ import annotations

import argparse
import json
import os
import pwd
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Optional

from rodecaster_sync import RodecasterSyncClient, ValueTree

MODE_LABELS = {
    0: "Normal Mode (Audio + Live Control)",
    1: "SD Card Transfer Mode (microSD Storage)",
    2: "eMMC Pad Transfer Mode (Internal SMART Pad Storage)",
}

MODE_ALIASES = {
    "0": 0,
    "normal": 0,
    "1": 1,
    "sd": 1,
    "sdcard": 1,
    "2": 2,
    "emmc": 2,
    "pads": 2,
}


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


def find_storage_volume_path(root: ValueTree) -> Optional[list[int]]:
    """Locate the STORAGEVOLUME child path in SyncTree (holds storageVolumeTransfer)."""
    for idx, child in enumerate(root.children):
        if child.type_name == "STORAGEVOLUME":
            return [idx]
        for sub_idx, sub in enumerate(child.children):
            if sub.type_name == "STORAGEVOLUME":
                return [idx, sub_idx]
    return None


def find_mounted_rodecaster_media() -> Optional[Path]:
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


def auto_mount_rodecaster_drive(timeout_sec: float = 10.0) -> Optional[Path]:
    existing = find_mounted_rodecaster_media()
    if existing is not None:
        return existing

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
        return find_mounted_rodecaster_media()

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

    if os.geteuid() == 0:
        mp = Path(tempfile.mkdtemp(prefix="rodecaster_usb_"))
        uid = int(os.environ.get("SUDO_UID", "0"))
        gid = int(os.environ.get("SUDO_GID", "0"))
        opts = f"uid={uid},gid={gid},umask=0022" if uid > 0 else "umask=0000"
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
                return mp
            time.sleep(0.3)
        try:
            mp.rmdir()
        except OSError:
            pass

    return None


def safe_unmount_rodecaster_drive() -> None:
    subprocess.run(["sync"], check=False)

    blk_dev = find_rodecaster_block_dev()
    mount_point = find_mounted_rodecaster_media()
    if mount_point is None:
        return

    udisks = shutil.which("udisksctl")
    if udisks and blk_dev:
        prefix, env = desktop_user_prefix()
        subprocess.run(
            prefix + [udisks, "unmount", "-b", blk_dev, "--no-user-interaction"],
            env=env,
            capture_output=True,
            check=False,
        )

    still_mounted = find_mounted_rodecaster_media()
    if still_mounted is not None and os.geteuid() == 0:
        subprocess.run(["umount", "-l", str(still_mounted)], check=False)
        if still_mounted.name.startswith("rodecaster_usb_"):
            try:
                still_mounted.rmdir()
            except OSError:
                pass


def prompt_mode_selection(current_mode: int) -> Optional[int]:
    print("\nSelect target USB mode:")
    for mode_id in (0, 1, 2):
        marker = " [CURRENT]" if mode_id == current_mode else ""
        print(f"  [{mode_id}] {MODE_LABELS[mode_id]}{marker}")
    print("  [q] Cancel / Quit\n")

    while True:
        try:
            choice = input("Enter mode [0, 1, 2, or q]: ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            print()
            return None

        if choice in ("q", "quit", "exit", ""):
            return None
        if choice in MODE_ALIASES:
            return MODE_ALIASES[choice]
        print("Invalid selection. Please enter 0 (Normal), 1 (SD Card), 2 (eMMC), or q.")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Inspect and switch RØDECaster Duo / Pro II USB Transfer Mode (Normal, SD Card, or eMMC)."
    )
    parser.add_argument(
        "mode",
        nargs="?",
        default=None,
        choices=("0", "1", "2", "normal", "sd", "emmc", "status"),
        help="Optional target mode (0/normal, 1/sd, 2/emmc) or 'status'. Omit for interactive prompt.",
    )
    parser.add_argument(
        "--no-mount",
        action="store_true",
        help="Switch transferModeType without automatically mounting the USB drive",
    )
    args = parser.parse_args()

    client = RodecasterSyncClient()
    client.connect()
    try:
        assert client.root is not None
        sys_node = client.root.resolve_path([15])
        current_mode = int(sys_node.props.get("transferModeType", 0)) if sys_node else 0
        sv_path = find_storage_volume_path(client.root)
        sv_node = client.root.resolve_path(sv_path) if sv_path else None
        sd_inserted = bool(sv_node.props.get("storageVolumeInserted", False)) if sv_node else None

        mp = find_mounted_rodecaster_media()
        blk = find_rodecaster_block_dev()

        print(f"Current Mode  : [{current_mode}] {MODE_LABELS.get(current_mode, f'Unknown ({current_mode})')}")
        if sd_inserted is not None:
            print(f"SD Card       : {'Inserted' if sd_inserted else 'Not inserted'}")
        print(f"Block Device  : {blk or 'Not attached'}")
        print(f"Mount Point   : {mp or 'Not mounted'}")

        if args.mode == "status":
            return

        if args.mode is not None:
            target_mode = MODE_ALIASES[args.mode]
        else:
            selected = prompt_mode_selection(current_mode)
            if selected is None:
                print("No changes made.")
                return
            target_mode = selected

        if target_mode == current_mode:
            print(f"Already in {MODE_LABELS[target_mode]}.")
            if target_mode in (1, 2) and not args.no_mount and find_mounted_rodecaster_media() is None:
                mounted = auto_mount_rodecaster_drive()
                if mounted:
                    print(f"Mounted at: {mounted}")
            return

        if target_mode == 1 and sd_inserted is False:
            print("Cannot switch to SD Card Transfer Mode: no microSD card is inserted in the RØDECaster.")
            return

        if find_mounted_rodecaster_media() is not None:
            print("Syncing and unmounting active RØDECaster volume...")
            safe_unmount_rodecaster_drive()

        # Return to 0 first when switching between 1 and 2 so the firmware cleanly unbinds the previous LUN
        if current_mode != 0 and target_mode != 0:
            if sv_path is not None:
                client.set_property(sv_path, "storageVolumeTransfer", False, type_tag=0x03)
            client.set_property([15], "transferModeType", 0, type_tag=0x01)
            time.sleep(0.6)

        print(f"Switching to {MODE_LABELS[target_mode]}...")
        if target_mode == 0:
            if sv_path is not None:
                client.set_property(sv_path, "storageVolumeTransfer", False, type_tag=0x03)
            client.set_property([15], "transferModeType", 0, type_tag=0x01)
            time.sleep(0.6)
            print("Returned to Normal Mode (SMART pads reloaded).")
            return

        if target_mode == 1 and sv_path is not None:
            client.set_property(sv_path, "storageVolumeTransfer", True, type_tag=0x02)
        client.set_property([15], "transferModeType", target_mode, type_tag=0x01)

        if not args.no_mount:
            print("Waiting for USB Mass Storage device and mounting...")
            mounted = auto_mount_rodecaster_drive(timeout_sec=10.0)
            if mounted:
                print(f"Mounted at: {mounted}")
            else:
                blk = find_rodecaster_block_dev()
                print(f"Block device: {blk or 'not detected'}")

    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)
    finally:
        client.close()


if __name__ == "__main__":
    main()

