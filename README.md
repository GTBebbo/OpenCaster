# RØDECaster Linux Companion

A professional Linux control, mixing, and configuration companion application for the **RØDECaster Duo** and **RØDECaster Pro II**.

Provides a unified desktop GUI replicating the physical console surface, a curses terminal dashboard (TUI), scriptable CLI tools, configuration preset save/load, and a real-time event streaming interface for stream automation (OBS, Stream Deck, Home Assistant).

100% Open Source under the **MIT License**.

> [!NOTE]
> **Hardware Status:** This application is developed and verified live on physical **RØDECaster Duo** hardware (Firmware 1.7.3). Support for the **RØDECaster Pro II** profile (6 physical faders, 8-pad bank geometry, 4 headphone pots) is fully implemented according to the reverse-engineered specification. If you have a Pro II or other firmware revisions, we would love your feedback! See the [Contributing & Hardware Feedback](#contributing--hardware-feedback) section below.

---

## Features

* **Unified Desktop Studio GUI:**
  * **Mixer Console:** Real-time physical and virtual channel strips, vertical faders (0..127 with percentage readouts), dynamic input source color coding matching the console's touchscreen, vector Solo (Ear) and Mute (Speaker Slash) icon buttons, and submix selector.
  * **Top Bar Controls:** Clean vector Master Mute killswitch, plus rotary Headphone & Monitor pots (2 on Duo, 4 on Pro II) positioned directly in the top bar.
  * **Large SMART Pad Matrix:** Big, tactile 160×160 square pads with illuminated LED glow, playback progress ring, two-tier bank pagination (`< Prev` / `Next >` and numerical bank buttons), and an individual Edit icon button on each pad.
  * **Bank & Hardware Synchronization:** Two-way live synchronization ensures the GUI and physical console touchscreen always stay on the same bank. Clicking any pad triggers the exact sound on the hardware engine.
  * **Contextual Bottom Inspector:** Clicking any fader or pad opens a contextual editing drawer:
    * **Fader Inspector:** Channel source name, 12-color palette picker (instantly changes the channel's label color on the physical console screen), Solo, Mute, Pan balance slider (-100% to +100%), and a 0 dB Unity reset button.
    * **Pad Inspector:** Pad name, type (Sound, Voice FX, Mixer/Censor, MIDI), 12-color LED palette, play modes (One-shot, Momentary, Toggle/Loop), loop/retrigger flags, gain offset (-30 dB to +12 dB), embedded Voice Effects DSP editor (Pitch, Robot, Megaphone, Reverb, Echo), and one-click audio uploader.
  * **Configuration Preset Manager:** Save and restore complete console profiles (all pad configurations, gains, DSP settings, custom channel colors, and monitor pot levels) to/from JSON `.rodepreset` files via `File -> Save/Load Preset...`.
  * **One-Click Audio Upload:** Drag-and-drop audio files or click upload. Automatically switches to eMMC Transfer Mode, prepares 48 kHz 16-bit stereo WAV audio via ffmpeg, writes to `/pads/{slot}/`, updates the console's state tree, and cleanly unmounts.
* **Unified Single Entrypoint (`rodecaster`):**
  * Launches the desktop companion GUI by default from application menus or terminal.
  * Terminal subcommands: `gui`, `tui`, `pads`, `status`, `trigger`, `mode`, `dump`, `listen`, `install-rules`.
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
1. Install the `rodecaster` package locally in editable user mode (`pip install -e .`).
2. Install the desktop launcher (`rodecaster.desktop`) and application icon (`rodecaster.svg`) so it appears in your desktop application menu (GNOME, KDE, XFCE).
3. Set up and verify udev rules in `/etc/udev/rules.d/70-rodecaster.rules` so you can communicate with the RØDECaster over USB without needing `sudo`.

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

## Contributing & Hardware Feedback

We actively welcome testing and feedback from the community!

### Tested Hardware
* **RØDECaster Duo**: Fully tested and verified (Firmware `v1.7.3`).

### Calling All RØDECaster Pro II Users!
The software includes full support for the **RØDECaster Pro II** (6 physical faders, 4×2 pad layout, 4 headphone knobs). If you have a Pro II:
1. Run `rodecaster status` and `rodecaster dump` to verify communication.
2. Launch `rodecaster` to test faders, rotary pots, and pad triggering.
3. Open an issue or discussion on GitHub to share your results, report firmware variations, or suggest enhancements!

---

## Architecture & Code Structure

```
RodeCasterLinux/
├── desktop/
│   ├── rodecaster.desktop      # Desktop application launcher
│   └── rodecaster.svg          # Application vector icon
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
│   │   ├── presets.py          # Configuration preset manager (JSON export/import)
│   │   ├── transport.py        # USB HID framing, 256-byte chunking, handshake negotiation
│   │   ├── client.py           # Thread-safe, reactive state engine & OBS event dispatch
│   │   └── storage.py          # eMMC / SD Mass Storage mount manager & 48kHz WAV converter
│   ├── gui/
│   │   ├── app.py              # PySide6 application launcher
│   │   ├── theme.py            # Dark studio palette & styling
│   │   ├── icons.py            # Clean vector icons (Ear for Solo, Speaker Slash for Mute)
│   │   ├── main_window.py      # Unified hardware-matched studio console window
│   │   ├── dialogs/
│   │   │   └── about_dialog.py # About modal dialog with MIT License
│   │   └── widgets/
│   │       ├── fader.py        # Dynamic colored channel strip with vector solo/mute
│   │       ├── pad_button.py   # Large square (160×160) SMART pad with edit button
│   │       ├── pot_knob.py     # Compact rotary knob for headphones/monitors
│   │       ├── inspector.py    # Bottom contextual editing drawer for faders & pads
│   │       └── fx_editor.py    # Voice Effects DSP inspector
│   └── tui/
│       ├── mixer_tui.py        # Curses mixer dashboard
│       └── pads_tui.py         # Curses pad manager
├── tests/
│   ├── test_binary.py          # Binary stream & compressedInt unit tests
│   ├── test_presets.py         # Preset export/import unit tests
│   └── test_tree.py            # ValueTree roundtrip & path locator tests
├── install.sh                  # One-step installer
├── pyproject.toml              # Modern Python packaging configuration
└── PROTOCOL.md                 # Reverse engineering specification & wire formats
```

---

## License

This project is licensed under the **MIT License**.

Copyright © 2026 Sam Bebbington <sam@bebbingtons.co.uk>

No proprietary RØDE code or copyleft libraries are included. The USB protocol implementation is an independent, clean-room parser of the wire framing format. All GUI components use strictly LGPLv3 core desktop modules (`QtCore`, `QtGui`, `QtWidgets`) loaded dynamically.
