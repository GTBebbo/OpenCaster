"""
RØDECaster Linux Companion - Unified Studio Main Window.
Hardware-matched console interface:
- Standard Desktop Menu Bar (File, Tools, Help)
- Top Bar: Brand, Status Pill, Headphone Rotary Pots, and Vector Master Mute
- Left Column:
    - Top: Mixer Console (Physical & Virtual Channel Faders)
    - Bottom: Contextual Editor Panel (Single-column layout for selected Fader or Pad)
- Right Column:
    - Extends all the way to the bottom
    - Top: Large SMART Pad Matrix (160x160 tactile silicone pads)
    - Bottom: 2-tier Pagination Controls (< Prev, Next >, Bank numbers) directly underneath the pads
MIT License - PySide6 LGPLv3 core only.
"""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QAction, QColor, QFont, QKeySequence
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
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
from rodecaster.gui.icons import make_mute_icon
from rodecaster.gui.theme import (
    ACCENT_CYAN,
    ACCENT_GREEN,
    ACCENT_RED,
    BG_DARKEST,
    BG_HOVER,
    BG_INPUT,
    BG_PANEL,
    BORDER_FOCUS,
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
    Main studio companion window with unified layout and two-way hardware synchronization.
    """

    def __init__(self, client: RodecasterClient) -> None:
        super().__init__()
        self.client = client
        self.mount_mgr = TransferMountManager(client)

        self.setWindowTitle("RØDECaster Companion")
        self.resize(1260, 920)
        # Prevent window from being too short to display all pads
        self.setMinimumSize(1120, 830)
        self.setStyleSheet(STUDIO_STYLESHEET)

        # State tracking
        self.current_bank = 0
        self.visible_banks = self.client.profile.max_user_banks
        self.selected_strip_pos: Optional[int] = None
        self.selected_pad_idx: Optional[int] = None

        self.strips: list[ChannelStripWidget] = []
        self.pad_buttons: list[SmartPadButton] = []
        self.pots: list[PotKnobWidget] = []

        self._setup_menu_bar()
        self._setup_ui()

        # 30fps refresh & hardware sync loop
        self.poll_timer = QTimer(self)
        self.poll_timer.setInterval(33)
        self.poll_timer.timeout.connect(self._on_tick)
        self.poll_timer.start()

    def _setup_menu_bar(self) -> None:
        """Create standard application window menu bar (File, Tools, Help)."""
        menu_bar = self.menuBar()

        # --- File Menu ---
        file_menu = menu_bar.addMenu("File")

        act_save = QAction("Save Configuration Preset...", self)
        act_save.setShortcut(QKeySequence("Ctrl+S"))
        act_save.triggered.connect(self._on_save_preset)
        file_menu.addAction(act_save)

        act_load = QAction("Load Configuration Preset...", self)
        act_load.setShortcut(QKeySequence("Ctrl+O"))
        act_load.triggered.connect(self._on_load_preset)
        file_menu.addAction(act_load)

        file_menu.addSeparator()

        act_exit = QAction("Exit", self)
        act_exit.setShortcut(QKeySequence("Ctrl+Q"))
        act_exit.triggered.connect(self.close)
        file_menu.addAction(act_exit)

        # --- Tools Menu ---
        tools_menu = menu_bar.addMenu("Tools")

        self.act_emmc_mode = QAction("eMMC Transfer Mode (Pad Audio Upload)", self)
        self.act_emmc_mode.setCheckable(True)
        self.act_emmc_mode.triggered.connect(self._on_transfer_mode_action)
        tools_menu.addAction(self.act_emmc_mode)

        act_normal_mode = QAction("Normal Console Mode", self)
        act_normal_mode.triggered.connect(lambda: self.client.set_transfer_mode(0))
        tools_menu.addAction(act_normal_mode)

        # --- Help Menu ---
        help_menu = menu_bar.addMenu("Help")

        act_about = QAction("About RØDECaster Companion...", self)
        act_about.triggered.connect(self._on_about_clicked)
        help_menu.addAction(act_about)

    def _setup_ui(self) -> None:
        central = QWidget(self)
        self.setCentralWidget(central)
        main_layout = QVBoxLayout(central)
        main_layout.setContentsMargins(12, 8, 12, 10)
        main_layout.setSpacing(8)

        # 1. Top Header Bar (Brand, Status, Headphone Pots, Master Mute)
        header = self._create_header_bar()
        main_layout.addWidget(header)

        # 2. Main Studio Workspace Splitter
        # Left: Mixer Console (Top) + Edit Inspector (Bottom-Left)
        # Right: Large SMART Pads Matrix extending all the way to the bottom
        studio_splitter = QSplitter(Qt.Orientation.Horizontal)
        studio_splitter.setStyleSheet("QSplitter::handle { background-color: #2A2E38; width: 2px; }")

        # --- LEFT COLUMN (Mixer on Top, Inspector on Bottom) ---
        left_column = self._create_left_column()
        studio_splitter.addWidget(left_column)

        # --- RIGHT COLUMN (SMART Pads extending all the way to bottom) ---
        pads_column = self._create_pads_container()
        studio_splitter.addWidget(pads_column)

        studio_splitter.setStretchFactor(0, 6)
        studio_splitter.setStretchFactor(1, 4)
        studio_splitter.setSizes([720, 480])
        main_layout.addWidget(studio_splitter, 1)

        # Build dynamic widgets
        self._build_channel_strips()
        self._build_pots()
        self._build_pad_grid()

    def _create_header_bar(self) -> QFrame:
        """Top bar housing brand, status pill, headphone pots, and master mute."""
        header = QFrame()
        header.setFixedHeight(72)
        header.setStyleSheet(
            f"background-color: {BG_PANEL}; border: none; border-radius: 8px; padding: 2px 12px;"
        )
        h_layout = QHBoxLayout(header)
        h_layout.setContentsMargins(6, 0, 6, 0)
        h_layout.setSpacing(16)

        # App Brand Title & Status Pill
        v_brand = QVBoxLayout()
        v_brand.setSpacing(2)
        v_brand.setAlignment(Qt.AlignmentFlag.AlignVCenter)

        lbl_app = QLabel("RØDECASTER COMPANION")
        lbl_app.setStyleSheet(
            f"color: {ACCENT_CYAN}; font-weight: 900; font-size: 17px; letter-spacing: 1px; border: none; background: transparent;"
        )
        v_brand.addWidget(lbl_app)

        # Status row with status label and Re-check Device button
        h_status = QHBoxLayout()
        h_status.setSpacing(10)
        h_status.setAlignment(Qt.AlignmentFlag.AlignVCenter)

        self.lbl_status = QLabel("● Connecting to RØDECaster...")
        self.lbl_status.setStyleSheet(
            f"color: {TEXT_MUTED}; font-weight: 600; font-size: 11px; border: none; background: transparent;"
        )
        h_status.addWidget(self.lbl_status)

        self.btn_recheck = QPushButton("Re-check Device")
        self.btn_recheck.setFixedHeight(22)
        self.btn_recheck.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_recheck.setStyleSheet(
            f"""
            QPushButton {{
                background-color: {BG_INPUT};
                color: {ACCENT_CYAN};
                border: 1px solid {ACCENT_CYAN};
                border-radius: 4px;
                padding: 1px 8px;
                font-size: 10px;
                font-weight: 700;
            }}
            QPushButton:hover {{
                background-color: {BG_HOVER};
            }}
            QPushButton:disabled {{
                color: {TEXT_MUTED};
                border-color: {BORDER_SUBTLE};
            }}
            """
        )
        self.btn_recheck.setVisible(False)
        self.btn_recheck.clicked.connect(self._on_recheck_device_clicked)
        h_status.addWidget(self.btn_recheck)

        v_brand.addLayout(h_status)
        h_layout.addLayout(v_brand)

        h_layout.addStretch()

        # Headphone & Monitor Pots (HP 1, HP 2) placed on top right
        self.pots_layout = QHBoxLayout()
        self.pots_layout.setSpacing(10)
        self.pots_layout.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        h_layout.addLayout(self.pots_layout)

        # Separator
        sep = QFrame()
        sep.setFrameShape(QFrame.Shape.VLine)
        sep.setStyleSheet(f"color: {BORDER_SUBTLE}; margin: 12px 4px;")
        h_layout.addWidget(sep)

        # Master Emergency Mute Button with clean vector icon
        self.btn_master_mute = QPushButton()
        self.btn_master_mute.setCheckable(True)
        self.btn_master_mute.setFixedSize(38, 38)
        self.btn_master_mute.setIconSize(QSize(22, 22))
        self.btn_master_mute.setIcon(
            make_mute_icon(QColor(TEXT_MUTED), QColor("#FFFFFF"), size=26)
        )
        self.btn_master_mute.setToolTip("Master Emergency Mute (Global Audio Killswitch)")
        self.btn_master_mute.setStyleSheet(
            f"""
            QPushButton {{
                background-color: {BG_INPUT};
                border: 1px solid {BORDER_SUBTLE};
                border-radius: 6px;
            }}
            QPushButton:hover {{
                border-color: {ACCENT_RED};
            }}
            QPushButton:checked {{
                background-color: {ACCENT_RED};
                border: 1px solid {ACCENT_RED};
            }}
            """
        )
        self.btn_master_mute.toggled.connect(self._on_master_mute_toggled)
        h_layout.addWidget(self.btn_master_mute)

        return header

    def _create_left_column(self) -> QWidget:
        """Left workspace column: Mixer on top, Contextual Inspector on bottom (Point 8)."""
        widget = QWidget()
        lay = QVBoxLayout(widget)
        lay.setContentsMargins(0, 0, 8, 0)
        lay.setSpacing(8)

        # --- Top Half: Mixer Console ---
        grp_mixer = QGroupBox("Mixer Console")
        grp_mixer.setStyleSheet("QGroupBox { font-size: 12px; font-weight: 700; color: #A0A5B2; }")
        lay_mixer = QVBoxLayout(grp_mixer)
        lay_mixer.setContentsMargins(8, 8, 8, 8)
        lay_mixer.setSpacing(6)

        # Submix Selector
        bar_submix = QHBoxLayout()
        lbl = QLabel("Submix:")
        lbl.setStyleSheet("font-weight: 700; color: #FFFFFF; font-size: 11px;")
        bar_submix.addWidget(lbl)

        self.cmb_submix = QComboBox()
        self.cmb_submix.setFixedWidth(220)
        self.cmb_submix.setStyleSheet(
            f"""
            QComboBox {{
                background-color: {BG_INPUT};
                color: {TEXT_PRIMARY};
                border: 1px solid {BORDER_SUBTLE};
                border-radius: 4px;
                padding: 4px 8px;
            }}
            QComboBox QAbstractItemView {{
                background-color: {BG_PANEL};
                color: {TEXT_PRIMARY};
                border: 1px solid {ACCENT_CYAN};
            }}
            """
        )
        if self.cmb_submix.view() and self.cmb_submix.view().window():
            self.cmb_submix.view().window().setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, False)

        for mix_id, label in SUBMIX_OPTIONS:
            self.cmb_submix.addItem(label, mix_id)
        self.cmb_submix.currentIndexChanged.connect(self._on_submix_changed)
        bar_submix.addWidget(self.cmb_submix)

        bar_submix.addStretch()
        lay_mixer.addLayout(bar_submix)

        # Channel Strips Scroll Area (Both horizontal and fallback vertical scrolling supported)
        self.strips_scroll = QScrollArea()
        self.strips_scroll.setWidgetResizable(True)
        self.strips_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.strips_scroll.setStyleSheet("background: transparent;")
        self.strips_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.strips_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.strips_scroll.setMinimumHeight(260)

        self.strips_widget = QWidget()
        self.strips_widget.setMinimumHeight(380)
        self.strips_layout = QHBoxLayout(self.strips_widget)
        self.strips_layout.setContentsMargins(0, 0, 0, 16)
        self.strips_layout.setSpacing(10)
        self.strips_layout.setAlignment(Qt.AlignmentFlag.AlignLeft)

        self.strips_scroll.setWidget(self.strips_widget)
        lay_mixer.addWidget(self.strips_scroll, 1)

        self.grp_mixer = grp_mixer
        lay.addWidget(self.grp_mixer, 1)

        # --- Bottom Half: Contextual Inspector (Single-column layout) ---
        self.inspector = ContextualInspector(self.client, self)
        self.inspector.channel_color_changed.connect(self._on_channel_color_updated)
        lay.addWidget(self.inspector)

        return widget

    def _create_pads_container(self) -> QWidget:
        """Right column: Large SMART Pads extending all the way to bottom (Points 1 & 8)."""
        widget = QWidget()
        lay = QVBoxLayout(widget)
        lay.setContentsMargins(8, 0, 0, 0)
        lay.setSpacing(8)

        grp_pads = QGroupBox("SMART Pads Matrix")
        grp_pads.setStyleSheet("QGroupBox { font-size: 12px; font-weight: 700; color: #A0A5B2; }")
        lay_pads = QVBoxLayout(grp_pads)
        lay_pads.setContentsMargins(12, 10, 12, 10)
        lay_pads.setSpacing(10)

        # 1. Pad Grid (Pads on Top!)
        grid_container = QWidget()
        grid_container.setMinimumSize(340, 510)  # Prevent pads from squishing or overlapping (Point 2)
        self.grid_layout = QGridLayout(grid_container)
        self.grid_layout.setContentsMargins(0, 0, 0, 0)
        self.grid_layout.setSpacing(12)
        self.grid_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay_pads.addWidget(grid_container, 1)

        # 2. Pagination Controls (Directly Underneath the Pads! - Point 1)
        pag_container = QFrame()
        pag_container.setFixedHeight(72)
        pag_container.setStyleSheet(
            f"background-color: {BG_PANEL}; border: 1px solid {BORDER_SUBTLE}; border-radius: 6px; padding: 4px 8px;"
        )
        pag_lay = QVBoxLayout(pag_container)
        pag_lay.setContentsMargins(6, 4, 6, 4)
        pag_lay.setSpacing(4)

        # Row 1: < Prev, Bank Title, Next >
        row1 = QHBoxLayout()
        row1.setSpacing(10)

        self.btn_prev_bank = QPushButton("< Prev")
        self.btn_prev_bank.setFixedSize(90, 26)
        self.btn_prev_bank.setFont(QFont("Arial", 9, QFont.Weight.Bold))
        self.btn_prev_bank.clicked.connect(self._on_prev_bank)
        row1.addWidget(self.btn_prev_bank)

        self.lbl_bank_title = QLabel(f"Bank {self.current_bank + 1} of {self.visible_banks}")
        self.lbl_bank_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_bank_title.setStyleSheet("font-size: 11px; font-weight: 800; color: #FFFFFF;")
        row1.addWidget(self.lbl_bank_title, 1)

        self.btn_next_bank = QPushButton("Next >")
        self.btn_next_bank.setFixedSize(90, 26)
        self.btn_next_bank.setFont(QFont("Arial", 9, QFont.Weight.Bold))
        self.btn_next_bank.clicked.connect(self._on_next_bank)
        row1.addWidget(self.btn_next_bank)

        pag_lay.addLayout(row1)

        # Row 2 (Underneath): Numerical Bank Buttons
        self.bank_btn_layout = QHBoxLayout()
        self.bank_btn_layout.setSpacing(6)
        self.bank_btn_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.bank_btn_group = QButtonGroup(self)
        self.bank_btn_group.idClicked.connect(self._on_bank_clicked)
        pag_lay.addLayout(self.bank_btn_layout)

        lay_pads.addWidget(pag_container)

        self.grp_pads = grp_pads
        lay.addWidget(self.grp_pads, 1)
        return widget

    # --- Build UI Components ---

    def _build_channel_strips(self) -> None:
        """Create channel strip widgets matching the active fader channels."""
        while self.strips_layout.count() > 0:
            item = self.strips_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self.strips.clear()

        with self.client.lock:
            root = self.client.root
            if not root:
                return

            phys_count = self.client.profile.physical_faders

            source_colors: dict[int, str] = {}
            for path, node in root.find_all("INPUTSOURCE"):
                src_id = int(node.props.get("inputId", -1))
                col_argb = str(node.props.get("inputColour", ""))
                if src_id != -1 and len(col_argb) == 8:
                    source_colors[src_id] = f"#{col_argb[2:]}"

            seen_sources: set[int] = set()
            active_strips_data: list[tuple[int, int, str, str, bool]] = []

            for c_pos, ch_node in enumerate(root.children):
                if ch_node.type_name == "CHANNEL":
                    src_id = int(ch_node.props.get("channelInputSource", -1))
                    if src_id != -1 and src_id not in seen_sources:
                        seen_sources.add(src_id)
                        src_name = INPUT_SOURCE_NAMES.get(src_id, f"IN {src_id}")
                        col_hex = source_colors.get(src_id, "#00E5FF")
                        is_phys = (len(active_strips_data) < phys_count)
                        active_strips_data.append((c_pos, src_id, src_name, col_hex, is_phys))

        for disp_idx, (c_pos, src_id, src_name, col_hex, is_phys) in enumerate(active_strips_data):
            strip = ChannelStripWidget(
                channel_idx=c_pos,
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

            if disp_idx == phys_count - 1:
                sep = QFrame()
                sep.setFrameShape(QFrame.Shape.VLine)
                sep.setStyleSheet(f"color: {BORDER_SUBTLE}; margin: 8px 2px;")
                self.strips_layout.addWidget(sep)

    def _build_pots(self) -> None:
        """Create headphone and monitor pots (2 for Duo, 4 for Pro II) in the top bar."""
        while self.pots_layout.count() > 0:
            item = self.pots_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self.pots.clear()

        pot_count = self.client.profile.headphone_pots
        labels = ["HP 1", "HP 2", "HP 3", "HP 4"]

        for idx in range(pot_count):
            pot = PotKnobWidget(pot_idx=idx, label=labels[idx], parent=self)
            pot.pot_changed.connect(self._on_pot_changed)
            self.pots.append(pot)
            self.pots_layout.addWidget(pot)

    def _build_pad_grid(self) -> None:
        """Create large square SMART Pad buttons."""
        for p in self.pad_buttons:
            p.deleteLater()
        self.pad_buttons.clear()

        prof = self.client.profile
        pads_per_bank = prof.pads_per_bank

        self._update_pagination_ui()

        for slot in range(pads_per_bank):
            pad_idx = self.current_bank * pads_per_bank + slot
            btn = SmartPadButton(slot_in_bank=slot, pad_idx=pad_idx, parent=self)
            btn.pad_triggered.connect(self._on_pad_triggered)
            btn.pad_selected.connect(self._on_pad_selected)
            btn.pad_create_requested.connect(self._on_pad_create_requested)

            row, col = prof.pad_slot_to_coords(slot)
            self.grid_layout.addWidget(btn, row, col)
            self.pad_buttons.append(btn)

    def _update_pagination_ui(self) -> None:
        """Refresh < Prev / Next > states and numerical bank buttons."""
        self.lbl_bank_title.setText(f"Bank {self.current_bank + 1} of {self.visible_banks}")
        self.btn_prev_bank.setEnabled(self.current_bank > 0)
        self.btn_next_bank.setEnabled(self.current_bank < self.visible_banks - 1)

        while self.bank_btn_layout.count() > 0:
            item = self.bank_btn_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        for b in range(self.visible_banks):
            btn = QPushButton(str(b + 1))
            btn.setFixedSize(32, 24)
            btn.setCheckable(True)
            is_active = (b == self.current_bank)
            btn.setChecked(is_active)

            if is_active:
                btn.setStyleSheet(
                    f"""
                    QPushButton {{
                        background-color: {ACCENT_CYAN};
                        color: {BG_DARKEST};
                        border: 2px solid {ACCENT_CYAN};
                        border-radius: 4px;
                        font-weight: 800;
                        font-size: 10px;
                    }}
                    """
                )
            else:
                btn.setStyleSheet(
                    f"""
                    QPushButton {{
                        background-color: {BG_INPUT};
                        color: {TEXT_MUTED};
                        border: 1px solid {BORDER_SUBTLE};
                        border-radius: 4px;
                        font-weight: 600;
                        font-size: 10px;
                    }}
                    QPushButton:hover {{
                        color: #FFFFFF;
                        border-color: {ACCENT_CYAN};
                    }}
                    """
                )

            self.bank_btn_group.addButton(btn, b)
            self.bank_btn_layout.addWidget(btn)

    def _set_controls_enabled(self, enabled: bool) -> None:
        """Enable or grey out editable UI controls depending on connection status."""
        if hasattr(self, "grp_mixer"):
            self.grp_mixer.setEnabled(enabled)
        if hasattr(self, "grp_pads"):
            self.grp_pads.setEnabled(enabled)
        if hasattr(self, "inspector"):
            self.inspector.setEnabled(enabled)
        if hasattr(self, "btn_master_mute"):
            self.btn_master_mute.setEnabled(enabled)
        if hasattr(self, "cmb_submix"):
            self.cmb_submix.setEnabled(enabled)
        for pot in self.pots:
            pot.setEnabled(enabled)

    def _on_recheck_device_clicked(self) -> None:
        """Attempt to detect and reconnect to the RØDECaster."""
        if getattr(self, "_recheck_in_progress", False):
            return
        self._recheck_in_progress = True
        self.btn_recheck.setEnabled(False)
        self.btn_recheck.setText("Checking (5s)...")
        self.lbl_status.setText("● Searching for RØDECaster...")
        self.lbl_status.setStyleSheet(
            f"color: {ACCENT_CYAN}; font-weight: 600; font-size: 11px; border: none; background: transparent;"
        )

        def _worker() -> None:
            ok = False
            try:
                ok = bool(self.client.connect(timeout=5.0))
            except Exception:
                ok = False

            def _on_done() -> None:
                self._recheck_in_progress = False
                self.btn_recheck.setEnabled(True)
                self.btn_recheck.setText("Re-check Device")
                if ok and self.client.is_connected and (self.client.root is not None):
                    self.lbl_status.setText(
                        f"● Connected: {self.client.system_name} (FW {self.client.firmware_version})"
                    )
                    self.lbl_status.setStyleSheet(
                        f"color: {ACCENT_GREEN}; font-weight: 600; font-size: 11px; border: none; background: transparent;"
                    )
                    self.btn_recheck.setVisible(False)
                    self._set_controls_enabled(True)
                    self._build_channel_strips()
                    self._build_pots()
                    self._build_pad_grid()
                else:
                    self.lbl_status.setText("● Offline (Device not detected)")
                    self.lbl_status.setStyleSheet(
                        f"color: {ACCENT_RED}; font-weight: 600; font-size: 11px; border: none; background: transparent;"
                    )
                    self.btn_recheck.setVisible(True)
                    self._set_controls_enabled(False)

            QTimer.singleShot(0, _on_done)

        threading.Thread(target=_worker, daemon=True, name="rc-recheck").start()

    # --- Live Refresh Loop ---

    def _on_tick(self) -> None:
        connected = self.client.is_connected and (self.client.root is not None)
        if connected:
            self._recheck_in_progress = False
            self.lbl_status.setText(
                f"● Connected: {self.client.system_name} (FW {self.client.firmware_version} • {self.client.serial_number})"
            )
            self.lbl_status.setStyleSheet(
                f"color: {ACCENT_GREEN}; font-weight: 600; font-size: 11px; border: none; background: transparent;"
            )
            self.btn_recheck.setVisible(False)
            self._set_controls_enabled(True)
            # Self-healing: if connected but strips or pots are not yet built, build them immediately
            if len(self.strips) == 0:
                self._build_channel_strips()
            if len(self.pots) == 0:
                self._build_pots()
        else:
            if not getattr(self, "_recheck_in_progress", False):
                self.lbl_status.setText("● Offline (Device not detected)")
                self.lbl_status.setStyleSheet(
                    f"color: {ACCENT_RED}; font-weight: 600; font-size: 11px; border: none; background: transparent;"
                )
                self.btn_recheck.setText("Re-check Device")
                self.btn_recheck.setEnabled(True)
                self.btn_recheck.setVisible(True)
            self._set_controls_enabled(False)
            return

        with self.client.lock:
            root = self.client.root
            if not root:
                return

            mixes = [c for c in root.children if c.type_name == "MIX"]
            phys = root.resolve_path([0])
            pots = [c for c in phys.children if c.type_name in ("POT", "YPOT")] if phys else []

            emerg_path = PathResolver.resolve_path(root, "EMERGENCYMUTE")
            emerg_node = root.resolve_path(emerg_path) if emerg_path else None
            emerg_mute = bool(emerg_node.props.get("emergencyMuteActive", False)) if emerg_node else False

            sys_path = PathResolver.resolve_path(root, "SYSTEM")
            sys_node = root.resolve_path(sys_path) if sys_path else None
            transfer_mode = int(sys_node.props.get("transferModeType", 0)) if sys_node else 0

            gui_path = PathResolver.resolve_path(root, "GUI") or [7]
            gui_node = root.resolve_path(gui_path)
            hw_bank = int(gui_node.props.get("selectedBank", 0)) if gui_node else 0

            pads_path = PathResolver.resolve_path(root, "SOUNDPADS")
            pads_root = root.resolve_path(pads_path) if pads_path else None
            all_pads = [c for c in pads_root.children if c.type_name == "PAD"] if pads_root else []

        # Synchronize hardware bank if changed on console touchscreen
        if hw_bank != self.current_bank:
            self.current_bank = hw_bank
            self._build_pad_grid()

        # Master emergency mute icon button
        if self.btn_master_mute.isChecked() != emerg_mute:
            self.btn_master_mute.blockSignals(True)
            self.btn_master_mute.setChecked(emerg_mute)
            self.btn_master_mute.blockSignals(False)

        # eMMC Transfer Mode Menu Action
        is_emmc = (transfer_mode == 2)
        if self.act_emmc_mode.isChecked() != is_emmc:
            self.act_emmc_mode.blockSignals(True)
            self.act_emmc_mode.setChecked(is_emmc)
            self.act_emmc_mode.blockSignals(False)

        # Update Faders from active Submix MIX nodes
        submix_id = self.cmb_submix.currentData() or 13
        mix_col = 1 if submix_id == 13 else max(0, min(int(submix_id), 12))

        for strip in self.strips:
            c_pos = strip.channel_idx
            src_id = strip.source_id

            with self.client.lock:
                if self.client.root and c_pos < len(self.client.root.children):
                    ch_node = self.client.root.children[c_pos]
                    strip.set_mute(bool(ch_node.props.get("channelOutputMute", False)))
                    strip.set_solo(bool(ch_node.props.get("channelCueEnable", False)))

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

        # Update SMART Pads
        pads_by_idx = {int(p.props.get("padIdx", -1)): p for p in all_pads}
        prof = self.client.profile
        pads_per_bank = prof.pads_per_bank

        for slot, btn in enumerate(self.pad_buttons):
            target_idx = self.current_bank * pads_per_bank + slot
            pnode = pads_by_idx.get(target_idx)

            if pnode is None:
                btn.update_state(
                    pad_name=f"Pad #{slot + 1}",
                    pad_type=1,
                    color_index=-1,
                    is_active=False,
                    progress=0.0,
                    is_occupied=False,
                )
            else:
                pname = str(pnode.props.get("padName") or f"Pad #{slot + 1}")
                ptype = int(pnode.props.get("padType", 1))
                pcolor = int(pnode.props.get("padColourIndex", 0))
                pactive = bool(pnode.props.get("padActive", False))
                prog = float(pnode.props.get("padProgress", 0.0) or 0.0)
                pmode = int(pnode.props.get("padPlayMode", 0))
                pgain = float(pnode.props.get("padGain", 0.0))

                btn.update_state(
                    pad_name=pname,
                    pad_type=ptype,
                    color_index=pcolor,
                    is_active=pactive,
                    progress=prog,
                    play_mode=pmode,
                    gain_db=pgain,
                    is_occupied=True,
                )

    # --- Interaction Events ---

    def _on_strip_fader_changed(self, c_pos: int, level: int) -> None:
        ratio = max(0.0, min(1.0, level / 127.0))
        submix_id = self.cmb_submix.currentData() or 13
        mix_col = 1 if submix_id == 13 else max(0, min(int(submix_id), 12))

        with self.client.lock:
            root = self.client.root
            if not root or c_pos >= len(root.children):
                return
            src_id = int(root.children[c_pos].props.get("channelInputSource", -1))
            if src_id == -1:
                return

            mix_pairs = [(i, child) for i, child in enumerate(root.children) if child.type_name == "MIX"]
            target_mix_idx = src_id * 13 + mix_col
            if target_mix_idx < len(mix_pairs):
                root_mix_pos = mix_pairs[target_mix_idx][0]
                mix_str = f"{ratio:.6f}|{ratio:.6f}"
                self.client.set_property([root_mix_pos], "mixLevelWithAnchor", mix_str, type_tag=VarType.STRING)

            phys = root.resolve_path([0])
            if phys:
                fader_pairs = [(i, child) for i, child in enumerate(phys.children) if child.type_name == "FADER"]
                # Match by channel index in list
                ch_idx = [i for i, s in enumerate(self.strips) if s.channel_idx == c_pos]
                if ch_idx and ch_idx[0] < len(fader_pairs):
                    child_pos = fader_pairs[ch_idx[0]][0]
                    self.client.set_property([0, child_pos], "faderLevel", level, type_tag=VarType.INT32)

    def _on_strip_mute_toggled(self, c_pos: int, muted: bool) -> None:
        self.client.set_channel_mute(c_pos, muted)

    def _on_strip_solo_toggled(self, c_pos: int, soloed: bool) -> None:
        self.client.set_channel_solo(c_pos, soloed)

    def _on_strip_selected(self, c_pos: int) -> None:
        self.selected_strip_pos = c_pos
        self.selected_pad_idx = None

        for s in self.strips:
            s.set_selected(s.channel_idx == c_pos)

        for p in self.pad_buttons:
            p.set_selected(False)

        strip = next((s for s in self.strips if s.channel_idx == c_pos), None)
        if strip:
            self.inspector.show_channel(c_pos, strip.source_id, strip.source_name, strip.color_hex)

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

    def _on_pad_triggered(self, pad_idx: int) -> None:
        """Trigger accurate playback for this specific pad index across any bank."""
        self.client.trigger_pad(pad_idx)

    def _on_pad_selected(self, pad_idx: int, slot_in_bank: int) -> None:
        """Select pad for editing in the bottom-left inspector."""
        self.selected_pad_idx = pad_idx
        self.selected_strip_pos = None

        for s in self.strips:
            s.set_selected(False)

        for p in self.pad_buttons:
            p.set_selected(p.slot_in_bank == slot_in_bank)

        self.inspector.show_pad(pad_idx, slot_in_bank, self.current_bank)

    def _on_pad_create_requested(self, pad_idx: int, slot_in_bank: int) -> None:
        """Create a new SMART Pad on the console and select it in the inspector (Point 7)."""
        pad_name = f"Pad #{slot_in_bank + 1}"
        self.client.add_pad_node(pad_idx, pad_name)
        self._build_pad_grid()
        self._on_pad_selected(pad_idx, slot_in_bank)

    def _on_prev_bank(self) -> None:
        if self.current_bank > 0:
            self._switch_bank(self.current_bank - 1)

    def _on_next_bank(self) -> None:
        if self.current_bank < self.visible_banks - 1:
            self._switch_bank(self.current_bank + 1)

    def _on_bank_clicked(self, bank_id: int) -> None:
        self._switch_bank(bank_id)

    def _switch_bank(self, bank: int) -> None:
        self.current_bank = bank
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

    def _on_transfer_mode_action(self, checked: bool) -> None:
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
