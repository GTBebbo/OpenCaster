# RØDECaster Linux Companion

A professional Linux control, mixing, and configuration companion application for the **RØDECaster Duo** and **RØDECaster Pro II**.

Provides a unified desktop studio GUI replicating the physical console surface, a curses terminal dashboard (TUI), scriptable CLI tools, configuration preset save/load, and a real-time event streaming interface for stream automation (OBS Studio, Stream Deck, Home Assistant).

> [!WARNING]
> **Disclaimer:** This is an independent, community-driven open-source project and is **not affiliated with, maintained by, authorized by, or endorsed by RØDE or Freedman Electronics Pty Ltd.** RØDECaster, RØDE, and their respective logos are registered trademarks of Freedman Electronics Pty Ltd.

---

## Screenshot

![RØDECaster Linux Companion Desktop GUI](docs/screenshots/gui_overview_2.png)

---

## Features

* **Unified Desktop Studio GUI (PySide6 / Qt):**
  * **Mixer Console:** Real-time physical and virtual channel strips, vertical faders (0..127 with dB and percentage readouts), dynamic input source color coding matching the console's touchscreen, and vector Solo (Ear) and Mute (Speaker Slash) icon buttons.
  * **Top Bar Controls:** Clean vector Master Emergency Mute killswitch, plus rotary Headphone & Monitor pots (2 on Duo, 4 on Pro II) positioned directly in the top bar.
  * **Offline Handling & Re-check:** When the console is disconnected or powered off, the UI marks the device as offline, cleanly greys out editable controls, and offers a one-click **"Re-check Device"** button to reconnect without restarting the application.
  * **Large SMART Pad Matrix:** Tactile 160×160 square pads with illuminated LED glow, playback progress ring, two-tier bank pagination (`< Prev` / `Next >` with numerical bank buttons), and an individual Edit icon button on each pad.
  * **Bank & Hardware Synchronization:** Two-way live synchronization ensures the GUI and physical console touchscreen always stay on the same bank. Clicking any pad triggers the exact sound on the hardware engine.
  * **Contextual Bottom Inspector:** Clicking any fader or pad opens a contextual editing drawer:
    * **Fader Inspector:** Channel source name, 12-color palette picker (instantly changes the channel's label color on the physical console screen), Solo, Mute, and a 0 dB Unity reset button.
    * **Pad Inspector:** Pad name, type (Sound, Voice FX, Mixer/Censor, MIDI), 12-color LED palette, play modes (One-shot, Momentary, Toggle/Loop), loop/retrigger flags, gain offset (-30 dB to +12 dB), embedded Voice Effects DSP editor (Pitch, Robot, Megaphone, Reverb, Echo), and one-click audio uploader.
  * **Configuration Preset Manager:** Save and restore complete console profiles (all pad configurations, gains, DSP settings, custom channel colors, and monitor pot levels) to/from JSON `.rodepreset` files via `File -> Save Configuration Preset...` and `File -> Load Configuration Preset...`.
  * **One-Click Audio Upload:** Drag-and-drop audio files or click upload. Automatically mounts eMMC Transfer Mode, prepares 48 kHz 16-bit stereo WAV audio via `ffmpeg`, writes to `/pads/{slot}/`, updates the console's state tree, and cleanly unmounts (or preserves eMMC mode if already enabled).
* **Terminal Mixer Dashboard (TUI):**
  * Live ASCII terminal dashboard (`rodecaster tui`) displaying vertical fader bars, dual-channel VU meters, percentage readouts, `[S]` Solo and `[M]` Mute status, rotary headphone pots, and live SMART pad grid underneath.
  * Press `e` in the TUI to enter the interactive curses SMART Pad editor with live renaming, color cycling, playback mode toggling, gain adjustments, and direct audio file uploading.
* **Unified Single Entrypoint (`rodecaster`):**
  * Launches the desktop companion GUI by default from application menus or terminal.
  * Terminal subcommands: `gui`, `tui`, `pads`, `status`, `trigger`, `mode`, `dump`, `listen`, `install-rules`.
* **Automation & OBS Integration:**
  * `rodecaster trigger <slot>` triggers pads instantly from Stream Deck, keyboard shortcuts, or external scripts.
  * `rodecaster listen` outputs newline-delimited JSON events whenever buttons are pressed, faders are moved, or pads are triggered on the physical hardware.
* **Extensible & Clean Architecture:**
  * Clean-room wire implementation of the RØDECaster's internal binary synchronization protocol (`juce::ValueTreeSynchroniser`) with zero copyleft dependencies.
  * Dynamic node resolution to withstand future firmware layout updates ("cat-and-mouse" resilience).
  * 100% open source under the **MIT License**.

---

## Tested Hardware & Device Matrix

| Device | USB Product ID (PID) | Status | Faders (Phys / Virt) | Pads Layout | Headphone Pots |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **RØDECaster Duo** | `0x0079`, `0x0050`, `0x0093`, `0x0095` | **Verified & Fully Tested** | 4 Physical + 3 Virtual | 2 × 3 (6 per bank, up to 7 banks) | 2 Rotary Pots |
| **RØDECaster Pro II** | `0x0030`, `0x005C`, `0x005D` | **Profile Supported** (Needs feedback!) | 6 Physical + 3 Virtual | 4 × 2 (8 per bank, up to 8 banks) | 4 Rotary Pots |
| **RØDECaster Pro** (Original) | `0x0030` | **Experimental** (Detection Supported) | Hardware Dependent | 8 Pads | Hardware Dependent |

> [!NOTE]
> If you have a **RØDECaster Pro II** or original **RØDECaster Pro** (`0x0030`), please test the application and let us know your results! See [Contributing & Feedback](#contributing--feedback).

---

## Installation & Setup

### Prerequisites

* Linux (Kernel >= 5.15 recommended)
* Python 3.10 or higher
* `ffmpeg` (required for converting audio files during SMART Pad uploads)
* `libusb` and `udev`

On Debian / Ubuntu:
```bash
sudo apt update
sudo apt install python3 python3-pip python3-venv ffmpeg
```

On Fedora:
```bash
sudo dnf install python3 python3-pip ffmpeg
```

On Arch Linux:
```bash
sudo pacman -S python python-pip ffmpeg
```

---

### Method 1: Automatic Installation (Recommended)

Clone the repository and run the automated installer:

```bash
git clone -b feature/companion-app https://github.com/GTBebbo/RodeCasterLinux.git
cd RodeCasterLinux
./install.sh
```

The installer script automatically:
1. Installs the Python package in editable mode (`pip install -e .`).
2. Configures udev rules in `/etc/udev/rules.d/70-rodecaster.rules` and reloads `udevadm`.
3. Installs the desktop application launcher (`rodecaster.desktop`) and icon (`rodecaster.svg`) so it appears in your desktop application launcher (GNOME, KDE, XFCE).

---

### Method 2: Manual Installation

1. **Clone the repository:**
   ```bash
   git clone -b feature/companion-app https://github.com/GTBebbo/RodeCasterLinux.git
   cd RodeCasterLinux
   ```

2. **Install Python package:**
   ```bash
   pip install --user -e .
   ```

3. **Install udev rules (for non-root USB access):**
   ```bash
   sudo cp udev/70-rodecaster.rules /etc/udev/rules.d/
   sudo udevadm control --reload-rules
   sudo udevadm trigger
   ```
   *Note: If you are not in the `plugdev` group, add yourself or ensure your distribution grants console permissions via `uaccess`.*

4. **Install desktop launcher (optional):**
   ```bash
   mkdir -p ~/.local/share/applications ~/.local/share/icons/hicolor/scalable/apps
   cp desktop/rodecaster.desktop ~/.local/share/applications/
   cp desktop/rodecaster.svg ~/.local/share/icons/hicolor/scalable/apps/
   update-desktop-database ~/.local/share/applications/ 2>/dev/null || true
   ```

---

## Usage Guide

### 1. Desktop Studio GUI

Launch from your desktop application menu or run:
```bash
rodecaster
# or explicitly:
rodecaster gui
```

* **Mixer Strips:** Drag sliders or use mouse wheel to adjust channel fader volume. Click **Solo (Ear)** or **Mute (Speaker Slash)** buttons.
* **Inspect & Edit:** Click the label or cog icon of any channel fader to change its name, assign custom colors to the physical console screen, or reset unity gain.
* **SMART Pads:** Click any pad to trigger playback immediately. Click the edit icon on any pad to modify its name, type, color, trigger modes, or upload new WAV audio.
* **Presets:** Use `File -> Save Configuration Preset...` (`Ctrl+S`) to back up your setup, and `File -> Load Configuration Preset...` (`Ctrl+O`) to restore it.
* **Reconnection:** If the device is disconnected or powered on after launching, click **"Re-check Device"** in the top bar to reconnect instantly.

---

### 2. Terminal Mixer Dashboard (TUI)

For lightweight monitoring or SSH sessions:
```bash
rodecaster tui
```

* **Live ASCII Faders:** Real-time dual-column meters showing peak level and fader position.
* **Pots & Status:** Displays rotary headphone pots (HP1, HP2) and active submix name.
* **SMART Pads Underneath:** Displays the current bank's pad tiles with live progress bars and active/held indicators.
* **Keyboard Shortcuts:**
  * `e` / `E`: Switch to the interactive SMART Pad configurator.
  * `1`–`9`: Switch active pad bank.
  * `s` / `S`: Save a raw SyncTree JSON dump (`sync_tree_dump.json`).
  * `q` / `Q` or `ESC`: Exit.

---

### 3. Terminal SMART Pad Configurator

Launch the pad configurator directly in terminal mode:
```bash
rodecaster pads
```

* **Navigation:** Arrow keys (`Up` / `Down` to navigate pad slots, `Left` / `Right` to change bank).
* `Space`: Trigger the highlighted pad on the console.
* `n`: Rename pad.
* `c`: Cycle pad LED color.
* `t`: Cycle pad type (Sound Pad, Voice Effect, Mixer / Censor, MIDI).
* `m`: Cycle play mode (One-Shot, Momentary, Loop).
* `+` / `-`: Adjust pad gain (-24 dB to +12 dB).
* `u`: Prompt for a local audio file and upload to eMMC storage.
* `d`: Clear / delete pad from SyncTree.
* `q` or `ESC`: Exit.

---

### 4. CLI Utilities & Stream Automation

Query status, export data, and integrate with OBS or Stream Deck:

```bash
# Display console connection status, firmware, active faders, and configured pads:
rodecaster status

# Trigger SMART Pad #1 on the current bank:
rodecaster trigger 1

# Manually switch USB transfer mode (normal, sd, emmc):
rodecaster mode emmc
rodecaster mode normal

# Export full SyncTree state tree as formatted JSON:
rodecaster dump -o rodecaster_backup.json

# Stream live console events as newline-delimited JSON (perfect for OBS / node / bash scripts):
rodecaster listen
```

#### Example OBS / Automation Script

```bash
#!/usr/bin/env bash
# Trigger an action whenever a pad is pressed on the RØDECaster
rodecaster listen | while IFS= read -r event; do
    echo "Console Event: $event"
    # Example: Check if pad 1 was activated
    if echo "$event" | grep -q '"padIdx":0.*"active":true'; then
        echo "Pad 1 pressed! Switching OBS scene..."
        # obs-cli scene switch "Talking Head"
    fi
done
```

---

## Contributing & Feedback

Contributions, bug reports, and testing feedback are warmly welcomed!

### Tested Hardware
* **RØDECaster Duo**: Verified and tested with physical hardware (Firmware `1.7.3`).

### RØDECaster Pro II Users Needed!
The companion application implements the full 6-fader, 8-pad layout for the **RØDECaster Pro II**. If you have access to a Pro II:
1. Run `rodecaster status` and `rodecaster dump` to verify hardware handshaking.
2. Launch `rodecaster gui` and test channel faders, pots, and pad triggering.
3. Submit an issue or PR on GitHub with your console model, firmware version, and feedback.

### Running Tests

Run the test suite locally with Python's built-in `unittest`:
```bash
python3 -m unittest discover tests
```

---

## License

This project is licensed under the **MIT License**.

Copyright © 2026 Sam Bebbington <sam@bebbingtons.co.uk>

No proprietary RØDE code, binaries, or copyleft-licensed libraries are included. The USB protocol implementation is an independent, clean-room parser of the wire framing format. All GUI components use strictly LGPLv3-compatible core desktop modules (`QtCore`, `QtGui`, `QtWidgets`) loaded dynamically.
