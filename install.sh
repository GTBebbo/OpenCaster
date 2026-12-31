#!/usr/bin/env bash
# ==============================================================================
# RØDECaster Linux Companion - One-Step User Installer
# Sets up desktop application launcher, icon, udev permissions, and CLI command.
# ==============================================================================

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

echo "============================================================"
echo "    Installing RØDECaster Linux Companion"
echo "============================================================"

# 1. Install Python package in editable / user mode
echo "[1/4] Installing Python package..."
if command -v pip &>/dev/null; then
    pip install -e . --no-build-isolation --break-system-packages 2>/dev/null || pip install -e .
else
    python3 -m pip install -e .
fi

# Ensure ~/.local/bin is in PATH for user
if [[ ":$PATH:" != *":$HOME/.local/bin:"* ]]; then
    export PATH="$HOME/.local/bin:$PATH"
fi

# 2. Install Desktop Icon
echo "[2/4] Installing application icon..."
ICON_DIR="$HOME/.local/share/icons/hicolor/scalable/apps"
mkdir -p "$ICON_DIR"
cp "$SCRIPT_DIR/desktop/rodecaster.svg" "$ICON_DIR/rodecaster.svg"

# 3. Install Desktop Application Launcher (.desktop file)
echo "[3/4] Installing desktop application launcher..."
APPS_DIR="$HOME/.local/share/applications"
mkdir -p "$APPS_DIR"

# Ensure Exec line points to installed rodecaster binary or python module
RODECASTER_BIN="$(command -v rodecaster 2>/dev/null || echo "$HOME/.local/bin/rodecaster")"
if [[ ! -x "$RODECASTER_BIN" ]]; then
    RODECASTER_EXEC="python3 -m rodecaster gui"
else
    RODECASTER_EXEC="$RODECASTER_BIN gui"
fi

sed "s|^Exec=.*|Exec=$RODECASTER_EXEC|" "$SCRIPT_DIR/desktop/rodecaster.desktop" > "$APPS_DIR/rodecaster.desktop"
chmod +x "$APPS_DIR/rodecaster.desktop"

if command -v update-desktop-database &>/dev/null; then
    update-desktop-database "$APPS_DIR" 2>/dev/null || true
fi

# 4. Install udev rules for non-root USB device access
echo "[4/4] Checking USB udev permissions rules..."
UDEV_RULE_DST="/etc/udev/rules.d/70-rodecaster.rules"
if [[ ! -f "$UDEV_RULE_DST" ]] || ! cmp -s "$SCRIPT_DIR/udev/70-rodecaster.rules" "$UDEV_RULE_DST"; then
    echo "  Installing/updating udev rules requires administrator privileges (sudo)."
    if command -v sudo &>/dev/null; then
        sudo cp "$SCRIPT_DIR/udev/70-rodecaster.rules" "$UDEV_RULE_DST"
        sudo udevadm control --reload-rules
        sudo udevadm trigger
        echo "  udev rules installed/updated successfully at $UDEV_RULE_DST."
    else
        echo "  Note: Run 'sudo cp udev/70-rodecaster.rules /etc/udev/rules.d/' to enable non-root USB access."
    fi
else
    echo "  udev rules already up to date at $UDEV_RULE_DST."
fi

echo ""
echo "============================================================"
echo "  Installation Complete!"
echo "  You can now launch 'RØDECaster Companion' directly from"
echo "  your desktop application menu or by running:"
echo "    rodecaster"
echo "============================================================"
