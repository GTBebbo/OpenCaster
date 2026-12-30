# RØDECaster Linux Companion

A professional Linux control, mixing, and configuration companion application for the **RØDECaster Duo** and **RØDECaster Pro II**.

Provides a full desktop GUI, terminal dashboard (TUI), scriptable CLI tools, and a real-time event streaming interface for stream automation (OBS, Stream Deck, Home Assistant).

100% Open Source under the **MIT License**.

---

## Features

* **Desktop Studio GUI:**
  * **Mixer Console:** Real-time physical and virtual channel strips, vertical fader controls (0..127 with percentage & dB readouts), Solo `[S]` and Mute `[M]` toggles, Submix selector, Emergency Master Mute, and rotary dials for Headphone/Monitor levels.
  * **SMART Pad Manager:** Interactive tactile pad matrix laid out in exact hardware geometry (2×3 on Duo, 4×2 on Pro II) across all user banks, complete with exact 12-color LED swatches, active playback progress animations, and one-click hardware trigger.
  * **Pad Inspector & Voice Effects DSP:** Edit pad names, play modes (One-shot, Momentary, Toggle/Loop), loop/retrigger flags, gain offset (-30 dB to +12 dB), and full real-time Voice Effects DSP parameters (Pitch Shift, Robot, Megaphone/Distortion, Reverb, Echo/Delay).
  * **One-Click Audio Upload:** Drag-and-drop audio files or click upload. Automatically switches to eMMC Transfer Mode, prepares 48 kHz 16-bit stereo WAV audio via ffmpeg, writes to `/pads/{slot}/`, updates the console's state tree, and cleanly unmounts.
  * **System & Storage Diagnostics:** Instant USB transfer mode switching (Normal / SD / eMMC), microSD card status, soft reboot command, and an interactive live **SyncTree Inspector** to browse or export the full JUCE `ValueTree` hierarchy to JSON.
* **Unified Single Entrypoint (`rodecaster`):**
  * Launches the GUI by default from desktop app menus or the command line.
  * Built-in terminal subcommands: `gui`, `tui`, `pads`, `status`, `trigger`, `mode`, `dump`, `listen`, `install-rules`.
* **Automation & OBS Integration:**
  * `rodecaster trigger <slot>` triggers pads instantly from Stream Deck, shortcuts, or external scripts.
  * `rodecaster listen` outputs newline-delimited JSON events whenever buttons are pressed, faders are moved, or pads are triggered on the physical hardware.
* **Extensible & Clean Architecture:**
  * Clean-room wire implementation of the RØDECaster's internal binary synchronization protocol (`juce::ValueTreeSynchroniser`) with zero copyleft dependencies.
  * Dynamic node resolution to withstand future firmware layout updates ("cat-and-mouse" resilience).

---

## One-Step Installation

### Automatic User Install

Run the included installer script from this repository:

```bash
git clone https://github.com/Bebbo/RodeCasterLinux.git
cd RodeCasterLinux
./install.sh
```

This will:
1. Install the `rodecaster` package locally in editable mode.
2. Install the desktop launcher (`rodecaster.desktop`) and application icon (`rodecaster.svg`) so it appears in your desktop application menu (GNOME, KDE, XFCE).
3. Set up udev rules in `/etc/udev/rules.d/70-rodecaster.rules` so you can communicate with the RØDECaster over USB without needing `sudo`.

---

## Usage

### Desktop GUI (Default)

Launch from your desktop application launcher or terminal:

```bash
rodecaster
# or explicitly:
rodecaster gui
```

### Terminal Mixer Dashboard (TUI)

If you're over SSH or prefer a terminal view:

```bash
rodecaster tui
```

* Displays channel strips, fader levels, stereo meters, solo/mute badges, and headphone pot levels.
* Updates live as you move physical faders on the hardware console.
* Press `q` or `ESC` to exit.

### Terminal SMART Pad Editor

```bash
rodecaster pads
```

* Arrow keys to navigate pads, `1`–`8` to switch banks, `Space` to trigger a pad on hardware.

### Quick Command-Line Tools

```bash
# Query mixer status, fader levels, and configured pads:
rodecaster status

# Trigger SMART Pad #1:
rodecaster trigger 1

# Switch USB transfer mode (0 = Normal, 1 = SD Card, 2 = eMMC):
rodecaster mode emmc
rodecaster mode normal

# Export a complete JSON snapshot of the console's state tree:
rodecaster dump -o rodecaster_state.json

# Stream live hardware events for OBS / automation:
rodecaster listen
```

---

## OBS & Stream Automation Hook

The `rodecaster listen` command streams real-time JSON events whenever physical controls are manipulated:

```json
{"timestamp": 1735594000.12, "event": "pad_pressed", "data": {"slot": 0, "pressed": true}}
{"timestamp": 1735594002.45, "event": "fader_moved", "data": {"channel": 0, "level": 114}}
{"timestamp": 1735594004.89, "event": "mute_toggled", "data": {"channel": 1, "muted": true}}
```

You can pipe this into any script, WebSocket gateway, or Node.js/Python listener to trigger OBS scene changes, mute mics in Discord, or toggle streaming overlays.

---

## Architecture & Code Structure

```
RodeCasterLinux/
├── desktop/
│   ├── rodecaster.desktop      # Desktop application entry
│   └── rodecaster.svg          # Application icon
├── udev/
│   └── 70-rodecaster.rules     # Non-root USB access rules
├── src/rodecaster/
│   ├── __init__.py
│   ├── __main__.py             # Entrypoint for python -m rodecaster
│   ├── cli.py                  # Unified CLI dispatcher
│   ├── core/
│   │   ├── binary.py           # Clean-room JUCE binary stream serializer & var reader
│   │   ├── tree.py             # ValueTree hierarchy & opcodes
│   │   ├── schema.py           # Device profiles (Duo vs Pro II), 12-color palette, inputs
│   │   ├── transport.py        # USB HID framing, 256-byte chunking, handshake negotiation
│   │   ├── client.py           # Thread-safe, reactive state engine & OBS event dispatch
│   │   └── storage.py          # eMMC / SD Mass Storage mount manager & 48kHz WAV converter
│   ├── gui/
│   │   ├── app.py              # PySide6 application launcher
│   │   ├── theme.py            # Dark studio palette & styling
│   │   ├── main_window.py      # Main window & tabbed container
│   │   ├── widgets/
│   │   │   ├── fader.py        # Channel strip fader, solo [S], mute [M]
│   │   │   ├── pad_button.py   # Silicone SMART pad with RGB glow & progress ring
│   │   │   ├── pot_knob.py     # Rotary knob for headphones/monitors
│   │   │   └── fx_editor.py    # Voice Effects DSP inspector
│   │   └── views/
│   │       ├── mixer_view.py   # Console mixer tab
│   │       ├── pads_view.py    # SMART pad grid & audio uploader tab
│   │       └── system_view.py  # System info & live SyncTree inspector tab
│   └── tui/
│       ├── mixer_tui.py        # Curses mixer dashboard
│       └── pads_tui.py         # Curses pad manager
├── tests/
│   ├── test_binary.py          # Binary stream & compressedInt unit tests
│   └── test_tree.py            # ValueTree roundtrip & path locator tests
├── install.sh                  # One-step installer
├── pyproject.toml              # Modern Python packaging configuration
└── PROTOCOL.md                 # Reverse engineering specification & wire formats
```

---

## License

This project is licensed under the **MIT License**.

No proprietary RØDE code or copyleft libraries are included. The USB protocol implementation is an independent, clean-room parser of the wire framing format. All GUI components use strictly LGPLv3 core desktop modules (`QtCore`, `QtGui`, `QtWidgets`) loaded dynamically.
