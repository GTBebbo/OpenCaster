"""
RØDECaster Linux Companion - Unified Studio Main Window.
Unified hardware-matched console interface:
- Left: Physical & Virtual Channel Faders (colored by input source)
- Top Right: Headphone & Monitor rotary pots (2 on Duo, 4 on Pro II)
- Bottom Right: Square SMART Pad Matrix with single-click trigger & Edit Mode toggle
- Bottom: Contextual Editor Panel for the selected Fader or Pad
MIT License - PySide6 LGPLv3 core only.
"""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QAction, QColor, QFont, QIcon
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from rodecaster.core.binary import VarType
from rodecaster.core.client import RodecasterClient
from rodecaster.core.presets import export_preset, import_preset
from rodecaster.core.schema import INPUT_SOURCE_NAMES, PathResolver
from rodecaster.core.storage import TransferMountManager
from rodecaster.core.tree import ValueTree
from rodecaster.gui.dialogs.about_dialog import AboutDialog
from rodecaster.gui.theme import (
    ACCENT_CYAN,
    ACCENT_GREEN,
    ACCENT_ORANGE,
    ACCENT_RED,
    BG_DARKEST,
    BG_HOVER,
    BG_INPUT,
    BG_PANEL,
    BORDER_SUBTLE,
    STUDIO_STYLESHEET,
    TEXT_MUTED,
    TEXT_PRIMARY,
)
from rodecaster.gui.widgets.fader import ChannelStripWidget
from rodecaster.gui.widgets.inspector import ContextualInspector
from rodecaster.gui.widgets.pad_button import SmartPadButton
from rodecaster.gui.widgets.pot_knob import PotKnobWidget


SUBMIX_OPTIONS = [
    (13, "Main Mix (Stereo Master)"),
    (0, "Submix 0 (Headphones 1)"),
    (1, "Submix 1 (Main Mix Direct)"),
    (2, "Submix 2 (Headphones 2)"),
    (3, "Submix 3 (Headphones 3)"),
    (4, "Submix 4 (Headphones 4)"),
    (7, "Submix 7 (USB 1 Secondary)"),
    (8, "Submix 8 (Chat Mix)"),
    (9, "Submix 9 (USB 2)"),
    (10, "Submix 10 (Bluetooth Mix)"),
]


def parse_mix_level(val: object) -> float:
    """Parse mixLevelWithAnchor (e.g. '0.716535|0.716535' or float) to 0.0..1.0."""
    if val is None:
        return 0.0
    if isinstance(val, str):
        if "|" in val:
            val = val.split("|", 1)[0]
        try:
            return max(0.0, min(1.0, float(val)))
        except ValueError:
            return 0.0
    if isinstance(val, (int, float)):
        return max(0.0, min(1.0, float(val)))
    return 0.0


class MainWindow(QMainWindow):
    """
    Main console desktop window replicating the physical RØDECaster control surface.
    """

    def __init__(self, client: RodecasterClient) -> None:
        super().__init__()
        self.client = client
        self.mount_mgr = TransferMountManager(client)

        self.setWindowTitle("RØDECaster Companion")
        self.resize(1180, 840)
        self.setMinimumSize(960, 680)
        self.setStyleSheet(STUDIO_STYLESHEET)

        # State tracking
        self.current_bank = 0
        self.edit_mode = False
        self.visible_banks = 5
        self.selected_strip_idx: Optional[int] = None
        self.selected_pad_idx: Optional[int] = None

        self.strips: list[ChannelStripWidget] = []
        self.pad_buttons: list[SmartPadButton] = []
        self.pots: list[PotKnobWidget] = []

        self._setup_ui()

        # Smooth 30fps refresh from live ValueTree
        self.poll_timer = QTimer(self)
        self.poll_timer.setInterval(33)
        self.poll_timer.timeout.connect(self._on_tick)
        self.poll_timer.start()

    def _setup_ui(self) -> None:
        central = QWidget(self)
        self.setCentralWidget(central)
        main_layout = QVBoxLayout(central)
        main_layout.setContentsMargins(12, 10, 12, 10)
        main_layout.setSpacing(8)

        # 1. Top Header Bar
        header = self._create_header_bar()
        main_layout.addWidget(header)

        # 2. Main Studio Workspace (Left = Mixer, Right = Pots & Pads)
        studio_splitter = QSplitter(Qt.Orientation.Horizontal)
        studio_splitter.setStyleSheet("QSplitter::handle { background-color: #2A2E38; width: 2px; }")

        # --- LEFT: MIXER CONSOLE ---
        mixer_container = self._create_mixer_container()
        studio_splitter.addWidget(mixer_container)

        # --- RIGHT: POTS & SMART PADS ---
        right_container = self._create_right_container()
        studio_splitter.addWidget(right_container)

        studio_splitter.setStretchFactor(0, 5)
        studio_splitter.setStretchFactor(1, 4)
        main_layout.addWidget(studio_splitter, 1)

        # 3. Bottom Contextual Drawer / Inspector
        self.inspector = ContextualInspector(self.client, self)
        self.inspector.channel_color_changed.connect(self._on_channel_color_updated)
        main_layout.addWidget(self.inspector)

        # Build dynamic widgets
        self._build_channel_strips()
        self._build_pots()
        self._build_pad_grid()

    def _create_header_bar(self) -> QFrame:
        header = QFrame()
        header.setFixedHeight(48)
        header.setStyleSheet(
            f"background-color: {BG_PANEL}; border: 1px solid {BORDER_SUBTLE}; border-radius: 8px; padding: 2px 10px;"
        )
        h_layout = QHBoxLayout(header)
        h_layout.setContentsMargins(8, 0, 8, 0)
        h_layout.setSpacing(12)

        # App Brand Title
        lbl_app = QLabel("RØDECASTER COMPANION")
        lbl_app.setStyleSheet(f"color: {ACCENT_CYAN}; font-weight: 800; font-size: 13px; letter-spacing: 1px;")
        h_layout.addWidget(lbl_app)

        # Status Pill
        self.lbl_status = QLabel("● Connecting to RØDECaster...")
        self.lbl_status.setStyleSheet(f"color: {TEXT_MUTED}; font-weight: 600; font-size: 12px;")
        h_layout.addWidget(self.lbl_status)

        h_layout.addStretch()

        # Master Emergency Mute Icon Button (Point 5: sleek icon button)
        self.btn_master_mute = QPushButton("🔇")
        self.btn_master_mute.setCheckable(True)
        self.btn_master_mute.setFixedSize(36, 32)
        self.btn_master_mute.setToolTip("Master Emergency Mute (Killswitch)")
        self.btn_master_mute.setStyleSheet(
            f"""
            QPushButton {{
                background-color: {BG_INPUT};
                color: {TEXT_MUTED};
                border: 1px solid {BORDER_SUBTLE};
                border-radius: 6px;
                font-size: 15px;
            }}
            QPushButton:checked {{
                background-color: {ACCENT_RED};
                color: #FFFFFF;
                border: 1px solid {ACCENT_RED};
            }}
            """
        )
        self.btn_master_mute.toggled.connect(self._on_master_mute_toggled)
        h_layout.addWidget(self.btn_master_mute)

        # Presets Button (Point 6: Save & Load configuration)
        btn_presets = QPushButton("📁 Presets ▾")
        btn_presets.setFixedHeight(32)
        menu_presets = QMenu(self)
        act_save = menu_presets.addAction("Save Configuration Preset...")
        act_save.triggered.connect(self._on_save_preset)
        act_load = menu_presets.addAction("Load Configuration Preset...")
        act_load.triggered.connect(self._on_load_preset)
        btn_presets.setMenu(menu_presets)
        h_layout.addWidget(btn_presets)

        # USB Storage Transfer Mode Toggle Button
        self.btn_transfer_mode = QPushButton("💾 eMMC Mode")
        self.btn_transfer_mode.setCheckable(True)
        self.btn_transfer_mode.setFixedHeight(32)
        self.btn_transfer_mode.setToolTip("Switch USB to eMMC Storage Mode for Pad Audio Uploads")
        self.btn_transfer_mode.setStyleSheet(
            f"""
            QPushButton:checked {{
                background-color: {ACCENT_ORANGE};
                color: #FFFFFF;
                border: 1px solid {ACCENT_ORANGE};
            }}
            """
        )
        self.btn_transfer_mode.toggled.connect(self._on_transfer_mode_toggled)
        h_layout.addWidget(self.btn_transfer_mode)

        # About Button (Point 11: modal with description and MIT License)
        btn_about = QPushButton("ℹ️ About")
        btn_about.setFixedHeight(32)
        btn_about.clicked.connect(self._on_about_clicked)
        h_layout.addWidget(btn_about)

        return header

    def _create_mixer_container(self) -> QWidget:
        widget = QWidget()
        lay = QVBoxLayout(widget)
        lay.setContentsMargins(0, 0, 8, 0)
        lay.setSpacing(8)

        # Top Bar: Submix Selector
        bar_submix = QHBoxLayout()
        lbl = QLabel("Submix:")
        lbl.setStyleSheet("font-weight: 700; color: #FFFFFF; font-size: 11px;")
        bar_submix.addWidget(lbl)

        self.cmb_submix = QComboBox()
        self.cmb_submix.setFixedWidth(220)
        for mix_id, label in SUBMIX_OPTIONS:
            self.cmb_submix.addItem(label, mix_id)
        self.cmb_submix.currentIndexChanged.connect(self._on_submix_changed)
        bar_submix.addWidget(self.cmb_submix)

        bar_submix.addStretch()
        lay.addLayout(bar_submix)

        # Channel Strips Scroll Area
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet("background: transparent;")

        strips_widget = QWidget()
        self.strips_layout = QHBoxLayout(strips_widget)
        self.strips_layout.setContentsMargins(0, 0, 0, 0)
        self.strips_layout.setSpacing(8)
        self.strips_layout.setAlignment(Qt.AlignmentFlag.AlignLeft)

        scroll.setWidget(strips_widget)
        lay.addWidget(scroll, 1)

        return widget

    def _create_right_container(self) -> QWidget:
        widget = QWidget()
        lay = QVBoxLayout(widget)
        lay.setContentsMargins(8, 0, 0, 0)
        lay.setSpacing(10)

        # 1. Output Pots Box (Point 8: exactly 2 pots on Duo, 4 on Pro II)
        grp_pots = QGroupBox("Headphone & Monitor Outputs")
        grp_pots.setStyleSheet("QGroupBox { font-size: 11px; font-weight: 700; color: #A0A5B2; }")
        lay_pots = QHBoxLayout(grp_pots)
        lay_pots.setContentsMargins(10, 8, 10, 8)
        lay_pots.setSpacing(16)
        lay_pots.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.pots_layout = lay_pots
        lay.addWidget(grp_pots)

        # 2. SMART Pads Container
        grp_pads = QGroupBox("SMART Pads Matrix")
        grp_pads.setStyleSheet("QGroupBox { font-size: 11px; font-weight: 700; color: #A0A5B2; }")
        lay_pads = QVBoxLayout(grp_pads)
        lay_pads.setContentsMargins(8, 8, 8, 8)
        lay_pads.setSpacing(8)

        # Bank Navigation Bar & Edit Mode Toggle (Point 9)
        bank_bar = QHBoxLayout()
        bank_bar.setSpacing(6)

        btn_prev = QPushButton("◀")
        btn_prev.setFixedSize(28, 28)
        btn_prev.clicked.connect(self._on_prev_bank)
        bank_bar.addWidget(btn_prev)

        lbl_bank = QLabel("Bank:")
        lbl_bank.setStyleSheet("font-weight: 700; color: #FFFFFF; font-size: 11px;")
        bank_bar.addWidget(lbl_bank)

        self.bank_btn_layout = QHBoxLayout()
        self.bank_btn_layout.setSpacing(4)
        self.bank_btn_group = QButtonGroup(self)
        self.bank_btn_group.idClicked.connect(self._on_bank_clicked)
        bank_bar.addLayout(self.bank_btn_layout)

        btn_next = QPushButton("▶")
        btn_next.setFixedSize(28, 28)
        btn_next.clicked.connect(self._on_next_bank)
        bank_bar.addWidget(btn_next)

        bank_bar.addStretch()

        # Edit Mode Toggle Switch (Point 9)
        self.chk_edit_mode = QPushButton("✏️ Edit Pads")
        self.chk_edit_mode.setCheckable(True)
        self.chk_edit_mode.setFixedHeight(28)
        self.chk_edit_mode.setToolTip("Toggle Edit Mode: Click to select pad for editing, double-click to play.")
        self.chk_edit_mode.setStyleSheet(
            f"""
            QPushButton {{
                background-color: {BG_INPUT};
                color: {TEXT_MUTED};
                border: 1px solid {BORDER_SUBTLE};
                border-radius: 4px;
                padding: 2px 10px;
                font-weight: 700;
                font-size: 11px;
            }}
            QPushButton:checked {{
                background-color: {ACCENT_CYAN};
                color: {BG_DARKEST};
                border: 1px solid {ACCENT_CYAN};
            }}
            """
        )
        self.chk_edit_mode.toggled.connect(self._on_edit_mode_toggled)
        bank_bar.addWidget(self.chk_edit_mode)

        lay_pads.addLayout(bank_bar)

        # Pad Grid (Square buttons)
        grid_container = QWidget()
        self.grid_layout = QGridLayout(grid_container)
        self.grid_layout.setContentsMargins(0, 4, 0, 4)
        self.grid_layout.setSpacing(8)
        self.grid_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay_pads.addWidget(grid_container, 1)

        lay.addWidget(grp_pads, 1)
        return widget

    # --- Build UI Components ---

    def _build_channel_strips(self) -> None:
        """Create channel strip widgets matching the 7 active fader channels."""
        for s in self.strips:
            s.deleteLater()
        self.strips.clear()

        # De-duplicate channels by channelInputSource
        with self.client.lock:
            root = self.client.root
            if not root:
                return

            channels = [c for c in root.children if c.type_name == "CHANNEL"]
            phys_count = self.client.profile.physical_faders

            # Read source colors from INPUTSOURCE
            source_colors: dict[int, str] = {}
            for path, node in root.find_all("INPUTSOURCE"):
                src_id = int(node.props.get("inputId", -1))
                col_argb = str(node.props.get("inputColour", ""))
                if src_id != -1 and len(col_argb) == 8:
                    source_colors[src_id] = f"#{col_argb[2:]}"

            seen_sources: set[int] = set()
            active_strips_data: list[tuple[int, int, str, str, bool]] = []

            for ch_idx, ch_node in enumerate(channels):
                src_id = int(ch_node.props.get("channelInputSource", -1))
                if src_id != -1 and src_id not in seen_sources:
                    seen_sources.add(src_id)
                    src_name = INPUT_SOURCE_NAMES.get(src_id, f"IN {src_id}")
                    col_hex = source_colors.get(src_id, "#00E5FF")
                    is_phys = (len(active_strips_data) < phys_count)
                    active_strips_data.append((ch_idx, src_id, src_name, col_hex, is_phys))

        for disp_idx, (ch_idx, src_id, src_name, col_hex, is_phys) in enumerate(active_strips_data):
            strip = ChannelStripWidget(
                channel_idx=ch_idx,
                source_id=src_id,
                source_name=src_name,
                color_hex=col_hex,
                is_physical=is_phys,
                parent=self,
            )
            strip.fader_changed.connect(self._on_strip_fader_changed)
            strip.mute_toggled.connect(self._on_strip_mute_toggled)
            strip.solo_toggled.connect(self._on_strip_solo_toggled)
            strip.strip_selected.connect(self._on_strip_selected)

            self.strips.append(strip)
            self.strips_layout.addWidget(strip)

            # Divider between physical faders and virtual faders
            if disp_idx == phys_count - 1:
                sep = QFrame()
                sep.setFrameShape(QFrame.Shape.VLine)
                sep.setStyleSheet(f"color: {BORDER_SUBTLE}; margin: 8px 2px;")
                self.strips_layout.addWidget(sep)

    def _build_pots(self) -> None:
        """Create headphone and monitor pots (2 for Duo, 4 for Pro II)."""
        for p in self.pots:
            p.deleteLater()
        self.pots.clear()

        # On RØDECaster Duo, there are physically only 2 knobs: HP 1 & HP 2!
        pot_count = self.client.profile.headphone_pots  # 2 for Duo, 4 for Pro II
        labels = ["HP 1", "HP 2", "HP 3", "HP 4"]

        for idx in range(pot_count):
            pot = PotKnobWidget(pot_idx=idx, label=labels[idx], parent=self)
            pot.pot_changed.connect(self._on_pot_changed)
            self.pots.append(pot)
            self.pots_layout.addWidget(pot)

    def _build_pad_grid(self) -> None:
        """Create square SMART Pad buttons."""
        for p in self.pad_buttons:
            p.deleteLater()
        self.pad_buttons.clear()

        prof = self.client.profile
        pads_per_bank = prof.pads_per_bank

        self._rebuild_bank_buttons()

        for slot in range(pads_per_bank):
            pad_idx = self.current_bank * pads_per_bank + slot
            btn = SmartPadButton(slot_in_bank=slot, pad_idx=pad_idx, parent=self)
            btn.set_edit_mode(self.edit_mode)
            btn.pad_triggered.connect(self._on_pad_triggered)
            btn.pad_selected.connect(self._on_pad_selected)

            row, col = prof.pad_slot_to_coords(slot)
            self.grid_layout.addWidget(btn, row, col)
            self.pad_buttons.append(btn)

    def _rebuild_bank_buttons(self) -> None:
        while self.bank_btn_layout.count() > 0:
            item = self.bank_btn_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        for b in range(self.visible_banks):
            btn = QPushButton(str(b + 1))
            btn.setFixedSize(28, 28)
            btn.setCheckable(True)
            if b == self.current_bank:
                btn.setChecked(True)
            self.bank_btn_group.addButton(btn, b)
            self.bank_btn_layout.addWidget(btn)

    # --- Live Refresh Loop ---

    def _on_tick(self) -> None:
        connected = self.client.is_connected
        if connected:
            self.lbl_status.setText(
                f"● Connected: {self.client.system_name} (FW {self.client.firmware_version} • {self.client.serial_number})"
            )
            self.lbl_status.setStyleSheet(f"color: {ACCENT_GREEN}; font-weight: 600; font-size: 12px;")
        else:
            self.lbl_status.setText("● Offline (Device not detected)")
            self.lbl_status.setStyleSheet(f"color: {ACCENT_RED}; font-weight: 600; font-size: 12px;")
            return

        with self.client.lock:
            root = self.client.root
            if not root:
                return

            channels = [c for c in root.children if c.type_name == "CHANNEL"]
            mixes = [c for c in root.children if c.type_name == "MIX"]
            phys = root.resolve_path([0])
            pots = [c for c in phys.children if c.type_name in ("POT", "YPOT")] if phys else []

            emerg_path = PathResolver.resolve_path(root, "EMERGENCYMUTE")
            emerg_node = root.resolve_path(emerg_path) if emerg_path else None
            emerg_mute = bool(emerg_node.props.get("emergencyMuteActive", False)) if emerg_node else False

            sys_path = PathResolver.resolve_path(root, "SYSTEM")
            sys_node = root.resolve_path(sys_path) if sys_path else None
            transfer_mode = int(sys_node.props.get("transferModeType", 0)) if sys_node else 0

            pads_path = PathResolver.resolve_path(root, "SOUNDPADS")
            pads_root = root.resolve_path(pads_path) if pads_path else None
            all_pads = [c for c in pads_root.children if c.type_name == "PAD"] if pads_root else []

        # Master emergency mute button
        if self.btn_master_mute.isChecked() != emerg_mute:
            self.btn_master_mute.blockSignals(True)
            self.btn_master_mute.setChecked(emerg_mute)
            self.btn_master_mute.blockSignals(False)

        # Transfer mode toggle
        is_emmc = (transfer_mode == 2)
        if self.btn_transfer_mode.isChecked() != is_emmc:
            self.btn_transfer_mode.blockSignals(True)
            self.btn_transfer_mode.setChecked(is_emmc)
            self.btn_transfer_mode.blockSignals(False)

        # Update Faders from MIX nodes
        submix_id = self.cmb_submix.currentData() or 13
        mix_col = 1 if submix_id == 13 else max(0, min(int(submix_id), 12))

        for strip in self.strips:
            ch_idx = strip.channel_idx
            src_id = strip.source_id

            if ch_idx < len(channels):
                ch_node = channels[ch_idx]
                strip.set_mute(bool(ch_node.props.get("channelOutputMute", False)))
                strip.set_solo(bool(ch_node.props.get("channelCueEnable", False)))

            # Read level from MIX node
            mix_idx = src_id * 13 + mix_col
            if 0 <= mix_idx < len(mixes):
                mix_node = mixes[mix_idx]
                ratio = parse_mix_level(mix_node.props.get("mixLevelWithAnchor", 0.0))
                level_127 = int(round(ratio * 127.0))
                strip.set_level(level_127)

        # Update Pots
        for idx, pot in enumerate(self.pots):
            if idx < len(pots):
                pot.set_level(int(pots[idx].props.get("potLevel", 0)))

        # Update Pads
        pads_by_idx = {int(p.props.get("padIdx", -1)): p for p in all_pads}
        prof = self.client.profile
        pads_per_bank = prof.pads_per_bank

        for slot, btn in enumerate(self.pad_buttons):
            target_idx = self.current_bank * pads_per_bank + slot
            pnode = pads_by_idx.get(target_idx)

            if pnode is None:
                btn.update_state(
                    pad_name=f"Pad {slot + 1}",
                    pad_type=1,
                    color_index=-1,
                    is_active=False,
                    progress=0.0,
                    is_occupied=False,
                )
            else:
                pname = str(pnode.props.get("padName") or f"Pad {slot + 1}")
                ptype = int(pnode.props.get("padType", 1))
                pcolor = int(pnode.props.get("padColourIndex", 0))
                pactive = bool(pnode.props.get("padActive", False))
                prog = float(pnode.props.get("padProgress", 0.0) or 0.0)
                pmode = int(pnode.props.get("padPlayMode", 0))

                btn.update_state(
                    pad_name=pname,
                    pad_type=ptype,
                    color_index=pcolor,
                    is_active=pactive,
                    progress=prog,
                    play_mode=pmode,
                    is_occupied=True,
                )

    # --- Interaction Events ---

    def _on_strip_fader_changed(self, ch_idx: int, level: int) -> None:
        """When a user drags a fader, update the live MIX level and FADER level."""
        ratio = max(0.0, min(1.0, level / 127.0))
        mix_str = f"{ratio:.6f}|{ratio:.6f}"

        submix_id = self.cmb_submix.currentData() or 13
        mix_col = 1 if submix_id == 13 else max(0, min(int(submix_id), 12))

        with self.client.lock:
            root = self.client.root
            if not root:
                return

            channels = [c for c in root.children if c.type_name == "CHANNEL"]
            if ch_idx >= len(channels):
                return
            src_id = int(channels[ch_idx].props.get("channelInputSource", -1))
            if src_id == -1:
                return

            # Find root child index of this MIX node
            mix_pairs = [(i, child) for i, child in enumerate(root.children) if child.type_name == "MIX"]
            target_mix_idx = src_id * 13 + mix_col
            if target_mix_idx < len(mix_pairs):
                root_mix_pos = mix_pairs[target_mix_idx][0]
                self.client.set_property([root_mix_pos], "mixLevelWithAnchor", mix_str, type_tag=VarType.STRING)

            # Also update PHYSICALINTERFACE FADER if channel has one
            phys = root.resolve_path([0])
            if phys:
                fader_pairs = [(i, child) for i, child in enumerate(phys.children) if child.type_name == "FADER"]
                if ch_idx < len(fader_pairs):
                    child_pos = fader_pairs[ch_idx][0]
                    self.client.set_property([0, child_pos], "faderLevel", level, type_tag=VarType.INT32)

    def _on_strip_mute_toggled(self, ch_idx: int, muted: bool) -> None:
        with self.client.lock:
            root = self.client.root
            if not root:
                return
            channels = [c for c in root.children if c.type_name == "CHANNEL"]
            if ch_idx < len(channels):
                for c_pos, ch in enumerate(root.children):
                    if ch is channels[ch_idx]:
                        self.client.set_channel_mute(c_pos, muted)
                        break

    def _on_strip_solo_toggled(self, ch_idx: int, soloed: bool) -> None:
        with self.client.lock:
            root = self.client.root
            if not root:
                return
            channels = [c for c in root.children if c.type_name == "CHANNEL"]
            if ch_idx < len(channels):
                for c_pos, ch in enumerate(root.children):
                    if ch is channels[ch_idx]:
                        self.client.set_channel_solo(c_pos, soloed)
                        break

    def _on_strip_selected(self, ch_idx: int) -> None:
        self.selected_strip_idx = ch_idx
        self.selected_pad_idx = None

        # Highlight strip
        for s in self.strips:
            s.set_selected(s.channel_idx == ch_idx)

        # Unhighlight pads
        for p in self.pad_buttons:
            p.set_selected(False)

        # Open Channel in bottom inspector
        strip = next((s for s in self.strips if s.channel_idx == ch_idx), None)
        if strip:
            self.inspector.show_channel(ch_idx, strip.source_id, strip.source_name, strip.color_hex)

    def _on_channel_color_updated(self, source_id: int, hex_color: str) -> None:
        for s in self.strips:
            if s.source_id == source_id:
                s.set_color(hex_color)

    def _on_pot_changed(self, pot_idx: int, level: int) -> None:
        with self.client.lock:
            root = self.client.root
            if not root:
                return
            phys = root.resolve_path([0])
            if not phys:
                return
            pot_children = [i for i, c in enumerate(phys.children) if c.type_name in ("POT", "YPOT")]
            if pot_idx < len(pot_children):
                path = [0, pot_children[pot_idx]]
                self.client.set_property(path, "potLevel", level, type_tag=VarType.INT32)

    def _on_pad_triggered(self, slot_in_bank: int) -> None:
        self.client.trigger_pad_button(slot_in_bank)

    def _on_pad_selected(self, pad_idx: int, slot_in_bank: int) -> None:
        self.selected_pad_idx = pad_idx
        self.selected_strip_idx = None

        for s in self.strips:
            s.set_selected(False)

        for p in self.pad_buttons:
            p.set_selected(p.slot_in_bank == slot_in_bank)

        self.inspector.show_pad(pad_idx, slot_in_bank, self.current_bank)

    def _on_edit_mode_toggled(self, checked: bool) -> None:
        self.edit_mode = checked
        for p in self.pad_buttons:
            p.set_edit_mode(checked)

    def _on_prev_bank(self) -> None:
        if self.current_bank > 0:
            self._switch_bank(self.current_bank - 1)

    def _on_next_bank(self) -> None:
        prof = self.client.profile
        if self.current_bank < prof.max_user_banks - 1:
            self._switch_bank(self.current_bank + 1)

    def _on_bank_clicked(self, bank_id: int) -> None:
        self._switch_bank(bank_id)

    def _switch_bank(self, bank: int) -> None:
        self.current_bank = bank
        btn = self.bank_btn_group.button(bank)
        if btn:
            btn.setChecked(True)
        self.client.set_selected_bank(bank)
        self._build_pad_grid()

    def _on_submix_changed(self, index: int) -> None:
        submix_id = self.cmb_submix.currentData()
        if submix_id is not None:
            with self.client.lock:
                if self.client.root:
                    sys_path = PathResolver.resolve_path(self.client.root, "SYSTEM") or [15]
                    self.client.set_property(sys_path, "systemMixSelected", int(submix_id), type_tag=VarType.INT32)

    def _on_master_mute_toggled(self, checked: bool) -> None:
        self.client.set_emergency_mute(checked)

    def _on_transfer_mode_toggled(self, checked: bool) -> None:
        target_mode = 2 if checked else 0

        def _worker() -> None:
            try:
                if target_mode == 2:
                    self.mount_mgr.enter_emmc_and_mount()
                else:
                    self.mount_mgr.unmount_and_exit()
            except Exception as exc:
                QTimer.singleShot(0, lambda err=str(exc): QMessageBox.critical(self, "Transfer Mode Error", str(err)))

        threading.Thread(target=_worker, daemon=True).start()

    def _on_save_preset(self) -> None:
        fpath, _ = QFileDialog.getSaveFileName(
            self,
            "Save Configuration Preset",
            "rodecaster_preset.json",
            "Preset Files (*.json *.rodepreset);;All Files (*)",
        )
        if fpath:
            try:
                export_preset(self.client, Path(fpath))
                QMessageBox.information(self, "Preset Saved", f"Successfully saved configuration preset to:\n{fpath}")
            except Exception as exc:
                QMessageBox.critical(self, "Save Error", str(exc))

    def _on_load_preset(self) -> None:
        fpath, _ = QFileDialog.getOpenFileName(
            self,
            "Load Configuration Preset",
            "",
            "Preset Files (*.json *.rodepreset);;All Files (*)",
        )
        if fpath:
            try:
                import_preset(self.client, Path(fpath))
                self._build_channel_strips()
                self._build_pad_grid()
                QMessageBox.information(self, "Preset Loaded", "Successfully restored configuration to RØDECaster!")
            except Exception as exc:
                QMessageBox.critical(self, "Load Error", str(exc))

    def _on_about_clicked(self) -> None:
        dlg = AboutDialog(self.client, self)
        dlg.exec()

    def closeEvent(self, event) -> None:
        self.poll_timer.stop()
        self.client.close()
        super().closeEvent(event)
