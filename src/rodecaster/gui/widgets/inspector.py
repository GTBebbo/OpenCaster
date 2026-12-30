"""
RØDECaster Linux Companion - Contextual Inspector Panel.
Docked in the bottom-left of the main studio window.
Single-column vertical layout for editing Channel Faders and SMART Pads.
Includes opaque color dropdown swatches, functional stereo pan slider, and pad management.
MIT License - PySide6 LGPLv3 core only.
"""

from __future__ import annotations

import os
import threading
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from rodecaster.core.binary import VarType
from rodecaster.core.client import RodecasterClient
from rodecaster.core.schema import PAD_COLOR_PALETTE, PAD_TYPES, PLAY_MODES, PathResolver
from rodecaster.core.storage import TransferMountManager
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
    TEXT_MUTED,
    TEXT_PRIMARY,
)
from rodecaster.gui.widgets.fx_editor import VoiceFxEditorWidget


def make_color_icon(hex_color: str, size: int = 16) -> QIcon:
    """Create a crisp circular color swatch icon for dropdowns."""
    pix = QPixmap(size, size)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setBrush(QColor(hex_color))
    p.setPen(QColor(BORDER_SUBTLE))
    p.drawEllipse(1, 1, size - 2, size - 2)
    p.end()
    return QIcon(pix)


class ColorDropdown(QComboBox):
    """
    Opaque dropdown box displaying a color swatch + color name for the 12 LED palette colors.
    """

    color_selected = Signal(int, str)  # (color_idx, hex_str)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setFixedHeight(30)
        self.setStyleSheet(
            f"""
            QComboBox {{
                background-color: {BG_INPUT};
                color: {TEXT_PRIMARY};
                border: 1px solid {BORDER_SUBTLE};
                border-radius: 4px;
                padding: 4px 8px;
                font-weight: 600;
                font-size: 11px;
            }}
            QComboBox:focus {{
                border-color: {ACCENT_CYAN};
            }}
            QComboBox QAbstractItemView {{
                background-color: {BG_PANEL};
                color: {TEXT_PRIMARY};
                border: 1px solid {ACCENT_CYAN};
                selection-background-color: {BG_HOVER};
                selection-color: {ACCENT_CYAN};
                outline: none;
            }}
            """
        )
        if self.view() and self.view().window():
            self.view().window().setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, False)

        # Populate with 12 colors
        for c in PAD_COLOR_PALETTE:
            idx = int(c["index"])
            name = str(c["name"])
            hex_str = str(c["hex"])
            icon = make_color_icon(hex_str)
            self.addItem(icon, f"  {name}", (idx, hex_str))

        self.currentIndexChanged.connect(self._on_index_changed)

    def _on_index_changed(self, index: int) -> None:
        data = self.currentData()
        if data:
            self.color_selected.emit(data[0], data[1])

    def set_color_index(self, idx: int) -> None:
        if 0 <= idx < self.count():
            self.blockSignals(True)
            self.setCurrentIndex(idx)
            self.blockSignals(False)

    def set_color_hex(self, hex_str: str) -> None:
        target = hex_str.lower()
        for i in range(self.count()):
            data = self.itemData(i)
            if data and data[1].lower() == target:
                self.blockSignals(True)
                self.setCurrentIndex(i)
                self.blockSignals(False)
                return


class ContextualInspector(QWidget):
    """
    Bottom-left contextual drawer providing single-column editing controls for the selected item.
    """

    channel_color_changed = Signal(int, str)  # (source_id, hex_color)

    def __init__(self, client: RodecasterClient, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.client = client
        self.mount_mgr = TransferMountManager(client)

        self.current_channel_pos_in_root: Optional[int] = None
        self.current_channel_src_id: Optional[int] = None
        self.current_pad_idx: Optional[int] = None
        self.current_bank_idx: int = 0

        self.setFixedHeight(300)
        self.setStyleSheet(
            f"""
            ContextualInspector {{
                background-color: {BG_PANEL};
                border: 1px solid {BORDER_SUBTLE};
                border-radius: 8px;
            }}
            """
        )

        self._setup_ui()
        self.show_empty()

    def _setup_ui(self) -> None:
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(10, 8, 10, 8)
        main_layout.setSpacing(6)

        # Header Title Bar
        header = QHBoxLayout()
        self.lbl_title = QLabel("INSPECTOR")
        self.lbl_title.setStyleSheet(f"font-size: 11px; font-weight: 800; color: {ACCENT_CYAN}; letter-spacing: 0.5px;")
        header.addWidget(self.lbl_title)
        header.addStretch()

        self.btn_close = QPushButton("✕")
        self.btn_close.setFixedSize(22, 22)
        self.btn_close.setToolTip("Close Inspector")
        self.btn_close.setStyleSheet(
            f"background: transparent; color: {TEXT_MUTED}; border: none; font-weight: bold;"
        )
        self.btn_close.clicked.connect(self.show_empty)
        header.addWidget(self.btn_close)
        main_layout.addLayout(header)

        # Scroll area for single-column content (no horizontal scrollbar!)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setStyleSheet("background: transparent;")

        self.content_widget = QWidget()
        self.content_layout = QVBoxLayout(self.content_widget)
        self.content_layout.setContentsMargins(0, 0, 4, 0)
        self.content_layout.setSpacing(8)

        scroll.setWidget(self.content_widget)
        main_layout.addWidget(scroll, 1)

        # Create sub-panels
        self._build_empty_panel()
        self._build_channel_panel()
        self._build_pad_panel()

    def _build_empty_panel(self) -> None:
        self.empty_widget = QWidget()
        lay = QVBoxLayout(self.empty_widget)
        lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl = QLabel("Click any Channel Fader or SMART Pad [✎] to edit settings.")
        lbl.setStyleSheet(f"color: {TEXT_MUTED}; font-size: 11px; font-style: italic;")
        lay.addWidget(lbl)
        self.content_layout.addWidget(self.empty_widget)

    # --- Channel Inspector Panel (Single Column) ---

    def _build_channel_panel(self) -> None:
        self.channel_widget = QWidget()
        lay = QVBoxLayout(self.channel_widget)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)

        # Row 1: Source & Color Dropdown
        row_color = QHBoxLayout()
        row_color.setSpacing(8)
        lbl_c = QLabel("Channel Color:")
        lbl_c.setStyleSheet("font-size: 11px; font-weight: 700; color: #FFFFFF;")
        row_color.addWidget(lbl_c)

        self.cmb_channel_color = ColorDropdown(self)
        self.cmb_channel_color.color_selected.connect(self._on_channel_color_selected)
        row_color.addWidget(self.cmb_channel_color, 1)
        lay.addLayout(row_color)

        # Row 2: Stereo Pan Balance Slider
        grp_pan = QFrame()
        grp_pan.setStyleSheet(f"background-color: {BG_INPUT}; border-radius: 6px; padding: 6px;")
        lay_pan = QVBoxLayout(grp_pan)
        lay_pan.setSpacing(4)

        row_pan_header = QHBoxLayout()
        lbl_p = QLabel("Stereo Pan:")
        lbl_p.setStyleSheet("font-size: 11px; font-weight: 700; color: #FFFFFF;")
        row_pan_header.addWidget(lbl_p)

        self.lbl_pan_val = QLabel("Center (0)")
        self.lbl_pan_val.setStyleSheet(f"font-size: 10px; font-weight: 700; color: {ACCENT_CYAN};")
        row_pan_header.addWidget(self.lbl_pan_val, 0, Qt.AlignmentFlag.AlignRight)
        lay_pan.addLayout(row_pan_header)

        self.sld_pan = QSlider(Qt.Orientation.Horizontal)
        self.sld_pan.setRange(-100, 100)
        self.sld_pan.setValue(0)
        self.sld_pan.valueChanged.connect(self._on_pan_changed)
        lay_pan.addWidget(self.sld_pan)

        row_pan_labels = QHBoxLayout()
        lbl_l = QLabel("L 100%")
        lbl_l.setStyleSheet(f"font-size: 9px; color: {TEXT_MUTED};")
        row_pan_labels.addWidget(lbl_l)
        row_pan_labels.addStretch()
        lbl_r = QLabel("R 100%")
        lbl_r.setStyleSheet(f"font-size: 9px; color: {TEXT_MUTED};")
        row_pan_labels.addWidget(lbl_r)
        lay_pan.addLayout(row_pan_labels)
        lay.addWidget(grp_pan)

        # Row 3: Actions
        row_act = QHBoxLayout()
        row_act.setSpacing(8)

        btn_center = QPushButton("Center Pan")
        btn_center.setFixedHeight(26)
        btn_center.clicked.connect(lambda: self.sld_pan.setValue(0))
        row_act.addWidget(btn_center)

        btn_unity = QPushButton("Set Fader to Unity (0 dB)")
        btn_unity.setFixedHeight(26)
        btn_unity.setStyleSheet(f"background-color: {ACCENT_CYAN}; color: {BG_DARKEST}; font-weight: 800;")
        btn_unity.clicked.connect(self._on_unity_clicked)
        row_act.addWidget(btn_unity, 1)

        lay.addLayout(row_act)
        self.content_layout.addWidget(self.channel_widget)

    # --- Pad Inspector Panel (Single Column) ---

    def _build_pad_panel(self) -> None:
        self.pad_widget = QWidget()
        lay = QVBoxLayout(self.pad_widget)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)

        # Row 1: Name LineEdit
        row_name = QHBoxLayout()
        row_name.setSpacing(8)
        lbl_n = QLabel("Pad Name:")
        lbl_n.setStyleSheet("font-size: 11px; font-weight: 700; color: #FFFFFF;")
        row_name.addWidget(lbl_n)

        self.txt_pad_name = QLineEdit()
        self.txt_pad_name.setFixedHeight(28)
        self.txt_pad_name.textChanged.connect(self._on_pad_name_changed)
        row_name.addWidget(self.txt_pad_name, 1)
        lay.addLayout(row_name)

        # Row 2: Type Dropdown & Color Dropdown
        row_props = QHBoxLayout()
        row_props.setSpacing(8)

        lbl_t = QLabel("Type:")
        lbl_t.setStyleSheet("font-size: 11px; font-weight: 700; color: #FFFFFF;")
        row_props.addWidget(lbl_t)

        self.cmb_pad_type = QComboBox()
        self.cmb_pad_type.setFixedHeight(28)
        self.cmb_pad_type.setStyleSheet(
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
        if self.cmb_pad_type.view() and self.cmb_pad_type.view().window():
            self.cmb_pad_type.view().window().setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, False)

        for tid, tname in PAD_TYPES.items():
            self.cmb_pad_type.addItem(tname, tid)
        self.cmb_pad_type.currentIndexChanged.connect(self._on_pad_type_changed)
        row_props.addWidget(self.cmb_pad_type, 1)

        lbl_pc = QLabel("LED:")
        lbl_pc.setStyleSheet("font-size: 11px; font-weight: 700; color: #FFFFFF;")
        row_props.addWidget(lbl_pc)

        self.cmb_pad_color = ColorDropdown(self)
        self.cmb_pad_color.color_selected.connect(self._on_pad_color_selected)
        row_props.addWidget(self.cmb_pad_color, 1)
        lay.addLayout(row_props)

        # Row 3: Play Mode (Opaque!) & Gain Slider
        row_mode_gain = QHBoxLayout()
        row_mode_gain.setSpacing(8)

        lbl_m = QLabel("Mode:")
        lbl_m.setStyleSheet("font-size: 11px; font-weight: 700; color: #FFFFFF;")
        row_mode_gain.addWidget(lbl_m)

        self.cmb_play_mode = QComboBox()
        self.cmb_play_mode.setFixedHeight(28)
        self.cmb_play_mode.setStyleSheet(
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
        if self.cmb_play_mode.view() and self.cmb_play_mode.view().window():
            self.cmb_play_mode.view().window().setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, False)

        for mid, mname in PLAY_MODES.items():
            self.cmb_play_mode.addItem(mname, mid)
        self.cmb_play_mode.currentIndexChanged.connect(self._on_play_mode_changed)
        row_mode_gain.addWidget(self.cmb_play_mode, 1)

        self.chk_loop = QCheckBox("Loop")
        self.chk_loop.toggled.connect(self._on_loop_toggled)
        row_mode_gain.addWidget(self.chk_loop)

        self.chk_replay = QCheckBox("Retrigger")
        self.chk_replay.toggled.connect(self._on_replay_toggled)
        row_mode_gain.addWidget(self.chk_replay)

        lay.addLayout(row_mode_gain)

        # Row 4: Gain Slider (-30 to +12 dB)
        grp_gain = QFrame()
        grp_gain.setStyleSheet(f"background-color: {BG_INPUT}; border-radius: 6px; padding: 4px 8px;")
        lay_g = QHBoxLayout(grp_gain)
        lay_g.setSpacing(8)

        lbl_gain = QLabel("Gain:")
        lbl_gain.setStyleSheet("font-size: 11px; font-weight: 700; color: #FFFFFF;")
        lay_g.addWidget(lbl_gain)

        self.sld_gain = QSlider(Qt.Orientation.Horizontal)
        self.sld_gain.setRange(-30, 12)
        self.sld_gain.setValue(0)
        self.sld_gain.valueChanged.connect(self._on_gain_changed)
        lay_g.addWidget(self.sld_gain, 1)

        self.lbl_gain_val = QLabel("0.0 dB")
        self.lbl_gain_val.setFixedWidth(50)
        self.lbl_gain_val.setStyleSheet(f"font-size: 10px; font-weight: 700; color: {ACCENT_CYAN};")
        lay_g.addWidget(self.lbl_gain_val)
        lay.addWidget(grp_gain)

        # Row 5: Audio Upload & FX Editor & Delete
        row_actions = QHBoxLayout()
        row_actions.setSpacing(8)

        self.btn_upload = QPushButton("Upload Audio...")
        self.btn_upload.setFixedHeight(28)
        self.btn_upload.setStyleSheet(f"background-color: {ACCENT_CYAN}; color: {BG_DARKEST}; font-weight: 800;")
        self.btn_upload.clicked.connect(self._on_upload_clicked)
        row_actions.addWidget(self.btn_upload, 1)

        self.btn_fx = QPushButton("Voice FX...")
        self.btn_fx.setFixedHeight(28)
        self.btn_fx.clicked.connect(self._on_open_fx_editor)
        row_actions.addWidget(self.btn_fx)

        btn_delete = QPushButton("Delete Pad")
        btn_delete.setFixedHeight(28)
        btn_delete.setStyleSheet(f"color: {ACCENT_RED}; border-color: {ACCENT_RED};")
        btn_delete.clicked.connect(self._on_delete_pad_clicked)
        row_actions.addWidget(btn_delete)

        lay.addLayout(row_actions)
        self.content_layout.addWidget(self.pad_widget)

    # --- Mode Switchers ---

    def show_empty(self) -> None:
        self.lbl_title.setText("INSPECTOR")
        self.empty_widget.setVisible(True)
        self.channel_widget.setVisible(False)
        self.pad_widget.setVisible(False)
        self.current_channel_pos_in_root = None
        self.current_pad_idx = None

    def show_channel(self, channel_pos_in_root: int, source_id: int, source_name: str, color_hex: str) -> None:
        self.current_channel_pos_in_root = channel_pos_in_root
        self.current_channel_src_id = source_id
        self.current_pad_idx = None

        self.lbl_title.setText(f"CHANNEL: {source_name} (ID {source_id})")
        self.empty_widget.setVisible(False)
        self.channel_widget.setVisible(True)
        self.pad_widget.setVisible(False)

        # Set active color
        self.cmb_channel_color.set_color_hex(color_hex)

        # Read pan from channel
        with self.client.lock:
            root = self.client.root
            if root and channel_pos_in_root < len(root.children):
                ch_node = root.children[channel_pos_in_root]
                pan_val = float(ch_node.props.get("channelPan", 0.5))
            else:
                pan_val = 0.5

        slider_val = int(round((pan_val - 0.5) * 200.0))
        self.sld_pan.blockSignals(True)
        self.sld_pan.setValue(slider_val)
        self.sld_pan.blockSignals(False)
        self._update_pan_label(slider_val)

    def show_pad(self, pad_idx: int, slot_in_bank: int, bank_idx: int) -> None:
        self.current_pad_idx = pad_idx
        self.current_bank_idx = bank_idx
        self.current_channel_pos_in_root = None

        self.lbl_title.setText(f"SMART PAD #{slot_in_bank + 1} (Bank {bank_idx + 1})")
        self.empty_widget.setVisible(False)
        self.channel_widget.setVisible(False)
        self.pad_widget.setVisible(True)

        with self.client.lock:
            root = self.client.root
            pads_path = PathResolver.resolve_path(root, "SOUNDPADS") if root else None
            pads_root = root.resolve_path(pads_path) if (root and pads_path) else None
            pnode = None
            if pads_root:
                for p in pads_root.children:
                    if int(p.props.get("padIdx", -1)) == pad_idx:
                        pnode = p
                        break

        if pnode:
            pname = str(pnode.props.get("padName") or f"Pad #{slot_in_bank + 1}")
            ptype = int(pnode.props.get("padType", 1))
            pcol = int(pnode.props.get("padColourIndex", 0))
            pmode = int(pnode.props.get("padPlayMode", 0))
            pgain = float(pnode.props.get("padGain", 0.0))
            ploop = bool(pnode.props.get("padLoop", False))
            preplay = bool(pnode.props.get("padReplay", True))
        else:
            pname = f"Pad #{slot_in_bank + 1}"
            ptype = 1
            pcol = slot_in_bank % 12
            pmode = 0
            pgain = 0.0
            ploop = False
            preplay = True

        self.txt_pad_name.blockSignals(True)
        self.txt_pad_name.setText(pname)
        self.txt_pad_name.blockSignals(False)

        self.cmb_pad_type.blockSignals(True)
        idx = self.cmb_pad_type.findData(ptype)
        if idx >= 0:
            self.cmb_pad_type.setCurrentIndex(idx)
        self.cmb_pad_type.blockSignals(False)

        self.cmb_pad_color.set_color_index(pcol)

        self.cmb_play_mode.blockSignals(True)
        pidx = self.cmb_play_mode.findData(pmode)
        if pidx >= 0:
            self.cmb_play_mode.setCurrentIndex(pidx)
        self.cmb_play_mode.blockSignals(False)

        self.sld_gain.blockSignals(True)
        self.sld_gain.setValue(int(round(pgain)))
        self.lbl_gain_val.setText(f"{pgain:+.1f} dB")
        self.sld_gain.blockSignals(False)

        self.chk_loop.blockSignals(True)
        self.chk_loop.setChecked(ploop)
        self.chk_loop.blockSignals(False)

        self.chk_replay.blockSignals(True)
        self.chk_replay.setChecked(preplay)
        self.chk_replay.blockSignals(False)

        self.btn_fx.setVisible(ptype == 2)
        self.btn_upload.setVisible(ptype == 1)

    # --- Channel Handlers ---

    def _on_channel_color_selected(self, color_idx: int, hex_str: str) -> None:
        if self.current_channel_src_id is not None:
            # Format as ARGB string (e.g. ff00e5ff)
            argb_str = f"ff{hex_str.lstrip('#').lower()}"
            with self.client.lock:
                root = self.client.root
                if root:
                    for path, node in root.find_all("INPUTSOURCE"):
                        if int(node.props.get("inputId", -2)) == self.current_channel_src_id:
                            self.client.set_property(path, "inputColour", argb_str, type_tag=VarType.STRING)
                            break
            self.channel_color_changed.emit(self.current_channel_src_id, hex_str)

    def _on_pan_changed(self, value: int) -> None:
        self._update_pan_label(value)
        # Convert -100..100 to 0.0..1.0
        pan_val = (value + 100) / 200.0
        if self.current_channel_pos_in_root is not None:
            self.client.set_channel_pan(self.current_channel_pos_in_root, pan_val)

    def _update_pan_label(self, value: int) -> None:
        if value == 0:
            self.lbl_pan_val.setText("Center (0)")
        elif value < 0:
            self.lbl_pan_val.setText(f"L {abs(value)}%")
        else:
            self.lbl_pan_val.setText(f"R {value}%")

    def _on_unity_clicked(self) -> None:
        if self.current_channel_pos_in_root is not None:
            with self.client.lock:
                root = self.client.root
                ch_node = root.children[self.current_channel_pos_in_root] if (root and self.current_channel_pos_in_root < len(root.children)) else None
                src_id = int(ch_node.props.get("channelInputSource", -1)) if ch_node else -1

            if src_id != -1:
                mix_idx = src_id * 13 + 1
                with self.client.lock:
                    mix_pairs = [(i, c) for i, c in enumerate(self.client.root.children) if c.type_name == "MIX"]
                    if mix_idx < len(mix_pairs):
                        root_mix_pos = mix_pairs[mix_idx][0]
                        # Unity gain is approx 0.716535 (~100/127)
                        self.client.set_property([root_mix_pos], "mixLevelWithAnchor", "0.716535|0.716535", type_tag=VarType.STRING)

    # --- Pad Handlers ---

    def _get_current_pad_path(self) -> Optional[list[int]]:
        if self.current_pad_idx is None:
            return None
        with self.client.lock:
            root = self.client.root
            if not root:
                return None
            pads_path = PathResolver.resolve_path(root, "SOUNDPADS") or [666]
            pads_root = root.resolve_path(pads_path)
            if not pads_root:
                return None
            for pos, p in enumerate(pads_root.children):
                if int(p.props.get("padIdx", -1)) == self.current_pad_idx:
                    return pads_path + [pos]
        return None

    def _on_pad_name_changed(self, text: str) -> None:
        path = self._get_current_pad_path()
        if path:
            self.client.set_property(path, "padName", text, type_tag=VarType.STRING)
        elif self.current_pad_idx is not None and text.strip():
            self.client.add_pad_node(self.current_pad_idx, text)

    def _on_pad_type_changed(self, index: int) -> None:
        ptype = self.cmb_pad_type.currentData()
        if ptype is not None:
            path = self._get_current_pad_path()
            if path:
                self.client.set_property(path, "padType", int(ptype), type_tag=VarType.INT32)
                self.btn_fx.setVisible(ptype == 2)
                self.btn_upload.setVisible(ptype == 1)

    def _on_pad_color_selected(self, color_idx: int, hex_str: str) -> None:
        path = self._get_current_pad_path()
        if path:
            self.client.set_property(path, "padColourIndex", int(color_idx), type_tag=VarType.INT32)

    def _on_play_mode_changed(self, index: int) -> None:
        mode = self.cmb_play_mode.currentData()
        if mode is not None:
            path = self._get_current_pad_path()
            if path:
                self.client.set_property(path, "padPlayMode", int(mode), type_tag=VarType.INT32)

    def _on_loop_toggled(self, checked: bool) -> None:
        path = self._get_current_pad_path()
        if path:
            self.client.set_property(path, "padLoop", checked, type_tag=VarType.BOOL_TRUE if checked else VarType.BOOL_FALSE)

    def _on_replay_toggled(self, checked: bool) -> None:
        path = self._get_current_pad_path()
        if path:
            self.client.set_property(path, "padReplay", checked, type_tag=VarType.BOOL_TRUE if checked else VarType.BOOL_FALSE)

    def _on_gain_changed(self, value: int) -> None:
        self.lbl_gain_val.setText(f"{value:+.1f} dB")
        path = self._get_current_pad_path()
        if path:
            self.client.set_property(path, "padGain", float(value), type_tag=VarType.FLOAT64)

    def _on_upload_clicked(self) -> None:
        if self.current_pad_idx is None:
            return

        fpath, _ = QFileDialog.getOpenFileName(
            self,
            "Select Audio File for SMART Pad",
            "",
            "Audio Files (*.wav *.mp3 *.flac *.ogg *.m4a *.aac);;All Files (*)",
        )
        if not fpath:
            return

        pad_idx = self.current_pad_idx
        local_path = Path(fpath)

        def _worker() -> None:
            try:
                dest_file, safe_stem = self.mount_mgr.upload_pad_audio(pad_idx, local_path)
                path = self._get_current_pad_path()
                if path:
                    self.client.set_property(path, "padFilePath", dest_file, type_tag=VarType.STRING)
                    self.client.set_property(path, "padName", safe_stem, type_tag=VarType.STRING)
                    self.client.set_property(path, "padType", 1, type_tag=VarType.INT32)
                else:
                    self.client.add_pad_node(pad_idx, safe_stem, dest_file, pad_type=1)

                QTimer.singleShot(0, lambda: self._on_upload_success(pad_idx, safe_stem))
            except Exception as exc:
                err = str(exc)
                QTimer.singleShot(0, lambda: QMessageBox.critical(self, "Upload Error", f"Failed to upload audio:\n{err}"))

        threading.Thread(target=_worker, daemon=True).start()

    def _on_upload_success(self, pad_idx: int, safe_stem: str) -> None:
        if self.current_pad_idx == pad_idx:
            self.txt_pad_name.blockSignals(True)
            self.txt_pad_name.setText(safe_stem)
            self.txt_pad_name.blockSignals(False)
        QMessageBox.information(
            self,
            "Upload Complete",
            f"Successfully uploaded audio to SMART Pad #{pad_idx + 1}!\nName set to: {safe_stem}",
        )

    def _on_open_fx_editor(self) -> None:
        if self.current_pad_idx is None:
            return
        dlg = VoiceFxEditorWidget(self.client, self.current_pad_idx, self)
        dlg.exec()

    def _on_delete_pad_clicked(self) -> None:
        if self.current_pad_idx is None:
            return

        res = QMessageBox.question(
            self,
            "Delete SMART Pad",
            f"Are you sure you want to clear and delete SMART Pad #{self.current_pad_idx + 1}?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if res == QMessageBox.StandardButton.Yes:
            self.client.remove_pad_node(self.current_pad_idx)
            self.show_empty()
