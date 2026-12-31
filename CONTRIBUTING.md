# Contributing to RØDECaster Linux Companion

Thank you for your interest in contributing to the **RØDECaster Linux Companion**! This project aims to bring native, professional, open-source Linux support to RØDECaster hardware.

> [!NOTE]
> **Trademark Notice & Disclaimer:** This project is independent and is not affiliated with, sponsored by, or endorsed by RØDE or Freedman Electronics Pty Ltd.

---

## How You Can Help

1. **Hardware Testing (Especially RØDECaster Pro II):**
   * The application was developed and tested against the **RØDECaster Duo** running Firmware `1.7.3`.
   * We actively need testers with a **RØDECaster Pro II** or different firmware revisions to confirm fader counts, pad grid layouts, and encoder behavior.
   * If you have hardware to test, run `rodecaster status`, `rodecaster dump`, and test the desktop GUI (`rodecaster gui`), then report your findings in GitHub Discussions or Issues.

2. **Feature Suggestions & Bug Reports:**
   * Open an issue describing the expected vs. actual behavior.
   * Include your Linux distribution, kernel version (`uname -r`), Python version (`python3 --version`), and RØDECaster model / firmware version.

3. **Code Contributions:**
   * Fix bugs, improve UI performance, enhance protocol documentation, or expand integrations (OBS, Stream Deck, MIDI).

---

## Development Setup

1. **Clone the repository:**
   ```bash
   git clone -b feature/companion-app https://github.com/GTBebbo/RodeCasterLinux.git
   cd RodeCasterLinux
   ```

2. **Install in editable mode:**
   ```bash
   pip install --user -e .
   ```

3. **Install udev rules for non-root USB access:**
   ```bash
   sudo cp udev/70-rodecaster.rules /etc/udev/rules.d/
   sudo udevadm control --reload-rules
   sudo udevadm trigger
   ```

4. **Run the test suite:**
   ```bash
   python3 -m unittest discover tests
   ```

---

## Guidelines & Legal Integrity

* **License:** All contributions must be compatible with the **MIT License**.
* **Zero Copyleft / Strict LGPL Compliance:** To prevent licensing taint, we avoid GPL-only dependencies. GUI components rely strictly on LGPLv3 dynamic PySide6 / Qt modules (`QtCore`, `QtGui`, `QtWidgets`).
* **Clean-Room Protocol:** Do not decompile or reverse-engineer proprietary RØDE software or include proprietary binaries. All wire communications are based on clean-room inspection of USB HID packet framing.
