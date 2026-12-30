"""
RØDECaster Linux Companion - Contextual Bottom Inspector Panel.
Displays contextual configuration options for either the currently selected
Fader Channel Strip or SMART Pad.
MIT License - PySide6 LGPLv3 core only.
"""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any, Optional

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QColor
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
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSlider,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from rodecaster.core.binary import VarType
from rodecaster.core.client import RodecasterClient
from rodecaster.core.schema import (
    PAD_COLOR_PALETTE,
    PAD_TYPES,
    PLAY_MODES,
    PathResolver,
)
from rodecaster.core.storage import TransferMountManager, prepare_wav_48k
from rodecaster.core.tree import ValueTree
from rodecaster.gui.theme import (
    ACCENT_CYAN,
    ACCENT_GREEN,
    ACCENT_ORANGE,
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
from rodecaster.gui.widgets.fx_editor import VoiceEffectsEditorWidget


class ContextualInspector(QFrame):
    """
    Bottom drawer inspector switching dynamically between Channel settings and Pad settings.
    """

    channel_color_changed = Signal(int, str)  # (source_id, hex_color)

    def __init__(self, client: RodecasterClient, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.client = client
        self.mount_mgr = TransferMountManager(client)

        self._active_channel_idx: Optional[int] = None
        self._active_source_id: Optional[int] = None
        self._active_pad_idx: Optional[int] = None
        self._active_slot_in_bank: Optional[int] = None
        self._active_bank: int = 0
        self._updating = False

        self.setFixedHeight(230)
        self.setStyleSheet(
            f"""
            ContextualInspector {{
                background-color: {BG_PANEL};
                border-top: 1px solid {BORDER_SUBTLE};
            }}
            """
        )

        self._setup_ui()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.setSpacing(6)

        self.stack = QStackedWidget()

        # Page 0: Empty prompt
        self.page_empty = QWidget()
        lay_emp = QVBoxLayout(self.page_empty)
        lbl_hint = QLabel("Select a Fader or SMART Pad above to view and edit its parameters.")
        lbl_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl_hint.setStyleSheet(f"color: {TEXT_MUTED}; font-size: 13px; font-weight: 600;")
        lay_emp.addWidget(lbl_hint)
        self.stack.addWidget(self.page_empty)

        # Page 1: Channel Strip Inspector
        self.page_channel = QWidget()
        self._setup_channel_page()
        self.stack.addWidget(self.page_channel)

        # Page 2: SMART Pad Inspector
        self.page_pad = QWidget()
        self._setup_pad_page()
        self.stack.addWidget(self.page_pad)

        layout.addWidget(self.stack)

    # --- Channel Inspector Page ---

    def _setup_channel_page(self) -> None:
        lay = QHBoxLayout(self.page_channel)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.setSpacing(14)

        # Column 1: Info & Color Swatches
        col1 = QVBoxLayout()
        self.lbl_ch_title = QLabel("CHANNEL SETTINGS")
        self.lbl_ch_title.setStyleSheet(f"color: {ACCENT_CYAN}; font-size: 13px; font-weight: 800;")
        col1.addWidget(self.lbl_ch_title)

        lbl_col = QLabel("Channel Label Color:")
        lbl_col.setStyleSheet(f"color: {TEXT_MUTED}; font-size: 11px;")
        col1.addWidget(lbl_col)

        # 12-color grid for Channel Header
        color_grid = QGridLayout()
        color_grid.setSpacing(4)
        self.ch_color_group = QButtonGroup(self)
        self.ch_color_group.idClicked.connect(self._on_channel_color_picked)

        for col_def in PAD_COLOR_PALETTE:
            idx = int(col_def["index"])
            hex_code = str(col_def["hex"])
            btn_col = QPushButton()
            btn_col.setFixedSize(24, 24)
            btn_col.setCheckable(True)
            btn_col.setToolTip(str(col_def["name"]))
            btn_col.setStyleSheet(
                f"""
                QPushButton {{
                    background-color: {hex_code};
                    border: 1px solid {BORDER_SUBTLE};
                    border-radius: 4px;
                }}
                QPushButton:checked {{
                    border: 2px solid #FFFFFF;
                }}
                """
            )
            self.ch_color_group.addButton(btn_col, idx)
            row = idx // 6
            c = idx % 6
            color_grid.addWidget(btn_col, row, c)

        col1.addLayout(color_grid)
        col1.addStretch()
        lay.addLayout(col1)

        # Column 2: Mute, Solo & Pan
        col2 = QVBoxLayout()
        col2.addWidget(QLabel("Routing & Pan:"))

        row_toggles = QHBoxLayout()
        self.chk_ch_mute = QCheckBox("Output Mute")
        self.chk_ch_mute.toggled.connect(self._on_ch_mute_toggled)
        self.chk_ch_solo = QCheckBox("Solo / Cue (PFL)")
        self.chk_ch_solo.toggled.connect(self._on_ch_solo_toggled)
        row_toggles.addWidget(self.chk_ch_mute)
        row_toggles.addWidget(self.chk_ch_solo)
        col2.addLayout(row_toggles)

        row_pan = QHBoxLayout()
        row_pan.addWidget(QLabel("Pan:"))
        self.slider_pan = QSlider(Qt.Orientation.Horizontal)
        self.slider_pan.setRange(-50, 50)
        self.slider_pan.setValue(0)
        self.lbl_pan_val = QLabel("Center")
        self.lbl_pan_val.setFixedWidth(50)
        self.slider_pan.valueChanged.connect(self._on_pan_changed)
        row_pan.addWidget(self.slider_pan)
        row_pan.addWidget(self.lbl_pan_val)
        col2.addLayout(row_pan)

        btn_reset_fader = QPushButton("Set Fader to Unity (0 dB)")
        btn_reset_fader.clicked.connect(self._on_fader_unity)
        col2.addWidget(btn_reset_fader)

        col2.addStretch()
        lay.addLayout(col2)
        lay.addStretch()

    # --- SMART Pad Inspector Page ---

    def _setup_pad_page(self) -> None:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet("background: transparent;")

        content = QWidget()
        lay = QHBoxLayout(content)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.setSpacing(14)

        # Col 1: Identity & LED Palette
        col1 = QVBoxLayout()
        self.lbl_pad_title = QLabel("PAD SETTINGS")
        self.lbl_pad_title.setStyleSheet(f"color: {ACCENT_CYAN}; font-size: 13px; font-weight: 800;")
        col1.addWidget(self.lbl_pad_title)

        row_name = QHBoxLayout()
        row_name.addWidget(QLabel("Name:"))
        self.txt_pad_name = QLineEdit()
        self.txt_pad_name.setFixedWidth(130)
        self.txt_pad_name.editingFinished.connect(self._on_pad_name_edited)
        row_name.addWidget(self.txt_pad_name)
        col1.addLayout(row_name)

        row_type = QHBoxLayout()
        row_type.addWidget(QLabel("Type:"))
        self.cmb_pad_type = QComboBox()
        self.cmb_pad_type.setFixedWidth(130)
        for t_id, t_label in PAD_TYPES.items():
            self.cmb_pad_type.addItem(t_label, t_id)
        self.cmb_pad_type.currentIndexChanged.connect(self._on_pad_type_changed)
        row_type.addWidget(self.cmb_pad_type)
        col1.addLayout(row_type)

        # 12-color grid for Pad LED
        color_grid = QGridLayout()
        color_grid.setSpacing(4)
        self.pad_color_group = QButtonGroup(self)
        self.pad_color_group.idClicked.connect(self._on_pad_color_picked)

        for col_def in PAD_COLOR_PALETTE:
            idx = int(col_def["index"])
            hex_code = str(col_def["hex"])
            btn_col = QPushButton()
            btn_col.setFixedSize(22, 22)
            btn_col.setCheckable(True)
            btn_col.setToolTip(str(col_def["name"]))
            btn_col.setStyleSheet(
                f"""
                QPushButton {{
                    background-color: {hex_code};
                    border: 1px solid {BORDER_SUBTLE};
                    border-radius: 4px;
                }}
                QPushButton:checked {{
                    border: 2px solid #FFFFFF;
                }}
                """
            )
            self.pad_color_group.addButton(btn_col, idx)
            row = idx // 6
            c = idx % 6
            color_grid.addWidget(btn_col, row, c)

        col1.addLayout(color_grid)
        lay.addLayout(col1)

        # Col 2: Playback & Gain
        col2 = QVBoxLayout()
        col2.addWidget(QLabel("Playback & Gain:"))

        row_mode = QHBoxLayout()
        row_mode.addWidget(QLabel("Mode:"))
        self.cmb_play_mode = QComboBox()
        for pm_id, pm_label in PLAY_MODES.items():
            self.cmb_play_mode.addItem(pm_label, pm_id)
        self.cmb_play_mode.currentIndexChanged.connect(self._on_play_mode_changed)
        row_mode.addWidget(self.cmb_play_mode)
        col2.addLayout(row_mode)

        row_chk = QHBoxLayout()
        self.chk_loop = QCheckBox("Loop")
        self.chk_loop.toggled.connect(lambda v: self._set_pad_prop("padLoop", v, VarType.BOOL_TRUE if v else VarType.BOOL_FALSE))
        self.chk_replay = QCheckBox("Retrigger")
        self.chk_replay.toggled.connect(lambda v: self._set_pad_prop("padReplay", v, VarType.BOOL_TRUE if v else VarType.BOOL_FALSE))
        row_chk.addWidget(self.chk_loop)
        row_chk.addWidget(self.chk_replay)
        col2.addLayout(row_chk)

        row_gain = QHBoxLayout()
        row_gain.addWidget(QLabel("Gain:"))
        self.slider_gain = QSlider(Qt.Orientation.Horizontal)
        self.slider_gain.setRange(-30, 12)
        self.slider_gain.setValue(0)
        self.lbl_gain_val = QLabel("0.0 dB")
        self.lbl_gain_val.setFixedWidth(50)
        self.slider_gain.valueChanged.connect(self._on_gain_changed)
        row_gain.addWidget(self.slider_gain)
        row_gain.addWidget(self.lbl_gain_val)
        col2.addLayout(row_gain)

        btn_upload = QPushButton("Upload Audio...")
        btn_upload.setStyleSheet(f"background-color: {ACCENT_CYAN}; color: {BG_DARKEST}; font-weight: 800; border-radius: 4px; padding: 4px 10px;")
        btn_upload.clicked.connect(self._on_upload_audio)
        col2.addWidget(btn_upload)

        btn_delete = QPushButton("Delete Pad")
        btn_delete.setStyleSheet(f"color: {ACCENT_RED}; border: 1px solid {ACCENT_RED}; border-radius: 4px; padding: 4px 10px;")
        btn_delete.clicked.connect(self._on_delete_pad)
        col2.addWidget(btn_delete)

        lay.addLayout(col2)

        # Col 3: Voice Effects DSP Editor (Embedded)
        self.fx_editor = VoiceEffectsEditorWidget(self)
        self.fx_editor.fx_property_changed.connect(self._on_fx_property_changed)
        lay.addWidget(self.fx_editor)

        scroll.setWidget(content)
        main_lay = QVBoxLayout(self.page_pad)
        main_lay.setContentsMargins(0, 0, 0, 0)
        main_lay.addWidget(scroll)

    # --- Public View Selection Methods ---

    def show_channel(self, channel_idx: int, source_id: int, source_name: str, color_hex: str) -> None:
        self._active_channel_idx = channel_idx
        self._active_source_id = source_id
        self._active_pad_idx = None

        self._updating = True
        try:
            self.lbl_ch_title.setText(f"CHANNEL: {source_name} (Source #{source_id})")

            # Check if source color matches palette
            for col_def in PAD_COLOR_PALETTE:
                if col_def["hex"].lower() == color_hex.lower():
                    btn = self.ch_color_group.button(int(col_def["index"]))
                    if btn:
                        btn.setChecked(True)
                    break

            # Load mute & solo from channel
            with self.client.lock:
                root = self.client.root
                if root:
                    channels = [c for c in root.children if c.type_name == "CHANNEL"]
                    if channel_idx < len(channels):
                        ch_node = channels[channel_idx]
                        self.chk_ch_mute.setChecked(bool(ch_node.props.get("channelOutputMute", False)))
                        self.chk_ch_solo.setChecked(bool(ch_node.props.get("channelCueEnable", False)))
                        pan = float(ch_node.props.get("channelPan", 0.5))
                        self.slider_pan.setValue(int(round((pan - 0.5) * 100)))
                        self._update_pan_label(self.slider_pan.value())

            self.stack.setCurrentIndex(1)
        finally:
            self._updating = False

    def show_pad(self, pad_idx: int, slot_in_bank: int, bank: int) -> None:
        self._active_pad_idx = pad_idx
        self._active_slot_in_bank = slot_in_bank
        self._active_bank = bank
        self._active_channel_idx = None

        self._updating = True
        try:
            self.lbl_pad_title.setText(f"PAD #{slot_in_bank + 1} (Bank {bank + 1} • Global Slot #{pad_idx + 1})")

            with self.client.lock:
                root = self.client.root
                pnode = None
                if root:
                    pads_path = PathResolver.resolve_path(root, "SOUNDPADS")
                    pads_root = root.resolve_path(pads_path) if pads_path else None
                    if pads_root:
                        for p in pads_root.children:
                            if int(p.props.get("padIdx", -1)) == pad_idx:
                                pnode = p
                                break

            if pnode is None:
                self.txt_pad_name.setText("")
                self.cmb_pad_type.setCurrentIndex(0)
                self.cmb_play_mode.setCurrentIndex(0)
                self.chk_loop.setChecked(False)
                self.chk_replay.setChecked(True)
                self.slider_gain.setValue(0)
                self.lbl_gain_val.setText("0.0 dB")
                self.fx_editor.setVisible(False)
            else:
                self.txt_pad_name.setText(str(pnode.props.get("padName", "")))
                ptype = int(pnode.props.get("padType", 1))
                idx = self.cmb_pad_type.findData(ptype)
                if idx >= 0:
                    self.cmb_pad_type.setCurrentIndex(idx)

                pcolor = int(pnode.props.get("padColourIndex", 0))
                btn_col = self.pad_color_group.button(pcolor)
                if btn_col:
                    btn_col.setChecked(True)

                pmode = int(pnode.props.get("padPlayMode", 0))
                pm_idx = self.cmb_play_mode.findData(pmode)
                if pm_idx >= 0:
                    self.cmb_play_mode.setCurrentIndex(pm_idx)

                self.chk_loop.setChecked(bool(pnode.props.get("padLoop", False)))
                self.chk_replay.setChecked(bool(pnode.props.get("padReplay", True)))

                gain = float(pnode.props.get("padGain", 0.0))
                self.slider_gain.setValue(int(round(gain)))
                self.lbl_gain_val.setText(f"{gain:+.1f} dB")

                if ptype == 2:
                    self.fx_editor.setVisible(True)
                    self._load_fx_params(pad_idx)
                else:
                    self.fx_editor.setVisible(False)

            self.stack.setCurrentIndex(2)
        finally:
            self._updating = False

    def clear_selection(self) -> None:
        self._active_channel_idx = None
        self._active_pad_idx = None
        self.stack.setCurrentIndex(0)

    # --- Internal Event Handlers ---

    def _on_channel_color_picked(self, color_idx: int) -> None:
        if self._updating or self._active_source_id is None:
            return

        col_def = PAD_COLOR_PALETTE[color_idx]
        hex_rgb = col_def["hex"].lstrip("#")
        argb_hex = f"ff{hex_rgb}"  # e.g. ffd43580

        # Update INPUTSOURCE node
        with self.client.lock:
            root = self.client.root
            if root:
                for path, node in root.find_all("INPUTSOURCE"):
                    if int(node.props.get("inputId", -99)) == self._active_source_id:
                        self.client.set_property(path, "inputColour", argb_hex, type_tag=VarType.STRING)
                        break

        self.channel_color_changed.emit(self._active_source_id, col_def["hex"])

    def _on_ch_mute_toggled(self, checked: bool) -> None:
        if not self._updating and self._active_channel_idx is not None:
            with self.client.lock:
                root = self.client.root
                if root:
                    channels = [c for c in root.children if c.type_name == "CHANNEL"]
                    if self._active_channel_idx < len(channels):
                        for c_idx, ch in enumerate(root.children):
                            if ch is channels[self._active_channel_idx]:
                                self.client.set_channel_mute(c_idx, checked)
                                break

    def _on_ch_solo_toggled(self, checked: bool) -> None:
        if not self._updating and self._active_channel_idx is not None:
            with self.client.lock:
                root = self.client.root
                if root:
                    channels = [c for c in root.children if c.type_name == "CHANNEL"]
                    if self._active_channel_idx < len(channels):
                        for c_idx, ch in enumerate(root.children):
                            if ch is channels[self._active_channel_idx]:
                                self.client.set_channel_solo(c_idx, checked)
                                break

    def _on_pan_changed(self, val: int) -> None:
        self._update_pan_label(val)
        if not self._updating and self._active_channel_idx is not None:
            pan_val = (val / 100.0) + 0.5  # 0.0 to 1.0
            with self.client.lock:
                root = self.client.root
                if root:
                    channels = [c for c in root.children if c.type_name == "CHANNEL"]
                    if self._active_channel_idx < len(channels):
                        for c_idx, ch in enumerate(root.children):
                            if ch is channels[self._active_channel_idx]:
                                self.client.set_property([c_idx], "channelPan", pan_val, type_tag=VarType.FLOAT64)
                                break

    def _update_pan_label(self, val: int) -> None:
        if val < 0:
            self.lbl_pan_val.setText(f"{abs(val)}% L")
        elif val > 0:
            self.lbl_pan_val.setText(f"{val}% R")
        else:
            self.lbl_pan_val.setText("Center")

    def _on_fader_unity(self) -> None:
        if self._active_channel_idx is not None:
            self.client.set_channel_fader(self._active_channel_idx, 90)

    # Pad handlers
    def _on_pad_name_edited(self) -> None:
        name = self.txt_pad_name.text().strip()
        if name:
            self._set_pad_prop("padName", name, VarType.STRING)

    def _on_pad_type_changed(self, index: int) -> None:
        ptype = self.cmb_pad_type.currentData()
        if ptype is not None:
            self._set_pad_prop("padType", int(ptype), VarType.INT32)
            if ptype == 2 and self._active_pad_idx is not None:
                self.client.ensure_pad_effect_node(self._active_pad_idx)
                self.fx_editor.setVisible(True)
                self._load_fx_params(self._active_pad_idx)
            else:
                self.fx_editor.setVisible(False)

    def _on_pad_color_picked(self, color_idx: int) -> None:
        self._set_pad_prop("padColourIndex", color_idx, VarType.INT32)

    def _on_play_mode_changed(self, index: int) -> None:
        mode = self.cmb_play_mode.currentData()
        if mode is not None:
            self._set_pad_prop("padPlayMode", int(mode), VarType.INT32)

    def _on_gain_changed(self, val: int) -> None:
        self.lbl_gain_val.setText(f"{val:+.1f} dB")
        if not self._updating:
            self._set_pad_prop("padGain", float(val), VarType.FLOAT64)

    def _set_pad_prop(self, prop_name: str, value: object, type_tag: int) -> None:
        if self._updating or self._active_pad_idx is None:
            return

        with self.client.lock:
            root = self.client.root
            if not root:
                return
            pads_path = PathResolver.resolve_path(root, "SOUNDPADS")
            pads_root = root.resolve_path(pads_path) if pads_path else None
            if not pads_root:
                return

            child_pos = None
            for pos, node in enumerate(pads_root.children):
                if int(node.props.get("padIdx", -1)) == self._active_pad_idx:
                    child_pos = pos
                    break

        if child_pos is None:
            name = self.txt_pad_name.text().strip() or f"Pad {self._active_slot_in_bank or 1}"
            child_pos = self.client.add_pad_node(self._active_pad_idx, name=name)

        if pads_path:
            target_path = pads_path + [child_pos]
            self.client.set_property(target_path, prop_name, value, type_tag=type_tag)

    def _load_fx_params(self, pad_idx: int) -> None:
        with self.client.lock:
            root = self.client.root
            if not root:
                return
            fx_path = PathResolver.resolve_path(root, "PADEFFECTS")
            fx_root = root.resolve_path(fx_path) if fx_path else None
            if not fx_root:
                return
            for node in fx_root.children:
                if int(node.props.get("padIdx", node.props.get("effectsIdx", -1))) == pad_idx:
                    self.fx_editor.load_props(node.props)
                    break

    def _on_fx_property_changed(self, prop_name: str, val: object, type_tag: int) -> None:
        if self._active_pad_idx is None:
            return
        with self.client.lock:
            root = self.client.root
            if not root:
                return
            fx_path = PathResolver.resolve_path(root, "PADEFFECTS")
            fx_root = root.resolve_path(fx_path) if fx_path else None
            if not fx_root:
                return

            fx_child_pos = None
            for pos, node in enumerate(fx_root.children):
                if int(node.props.get("padIdx", node.props.get("effectsIdx", -1))) == self._active_pad_idx:
                    fx_child_pos = pos
                    break

        if fx_child_pos is not None and fx_path is not None:
            target_path = fx_path + [fx_child_pos]
            self.client.set_property(target_path, prop_name, val, type_tag=type_tag)

    def _on_upload_audio(self) -> None:
        if self._active_pad_idx is None:
            return
        fpath, _ = QFileDialog.getOpenFileName(
            self,
            "Select Audio File for Pad",
            "",
            "Audio Files (*.wav *.mp3 *.flac *.ogg *.m4a *.aac);;All Files (*)",
        )
        if fpath:
            self._start_upload(Path(fpath), self._active_pad_idx)

    def _start_upload(self, local_audio: Path, pad_idx: int) -> None:
        def _worker() -> None:
            try:
                mp = self.mount_mgr.enter_emmc_and_mount()
                safe_stem = "".join(c if (c.isalnum() or c in "-_") else "_" for c in local_audio.stem).strip("_") or f"pad_{pad_idx + 1}"
                target_filename = f"{safe_stem}.wav"
                slot_num = pad_idx + 1
                slot_dir = mp / "pads" / str(slot_num)
                slot_dir.mkdir(parents=True, exist_ok=True)

                for old in slot_dir.glob("*"):
                    if old.is_file():
                        old.unlink()

                dst_wav = slot_dir / target_filename
                prepare_wav_48k(local_audio, dst_wav)
                self.mount_mgr.unmount_and_exit()

                dev_path = f"/Application/emmc-data/pads/{slot_num}/{target_filename}"
                with self.client.lock:
                    root = self.client.root
                    child_pos = None
                    if root:
                        pads_path = PathResolver.resolve_path(root, "SOUNDPADS")
                        pads_root = root.resolve_path(pads_path) if pads_path else None
                        if pads_root:
                            for pos, p in enumerate(pads_root.children):
                                if int(p.props.get("padIdx", -1)) == pad_idx:
                                    child_pos = pos
                                    break

                if child_pos is None:
                    self.client.add_pad_node(pad_idx, safe_stem, dev_path, pad_type=1)
                else:
                    path = pads_path + [child_pos]
                    self.client.set_property(path, "padType", 1, type_tag=VarType.INT32)
                    self.client.set_property(path, "padName", safe_stem, type_tag=VarType.STRING)
                    self.client.set_property(path, "padFilePath", dev_path, type_tag=VarType.STRING)

                QTimer.singleShot(0, lambda: QMessageBox.information(self, "Upload Complete", f"Successfully uploaded {target_filename} to Pad #{slot_num}!"))
            except Exception as exc:
                QTimer.singleShot(0, lambda err=str(exc): QMessageBox.critical(self, "Upload Error", str(err)))

        threading.Thread(target=_worker, daemon=True).start()

    def _on_delete_pad(self) -> None:
        if self._active_pad_idx is None:
            return
        res = QMessageBox.question(
            self,
            "Delete SMART Pad",
            f"Are you sure you want to delete SMART Pad #{self._active_pad_idx + 1}?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if res == QMessageBox.StandardButton.Yes:
            with self.client.lock:
                root = self.client.root
                if not root:
                    return
                pads_path = PathResolver.resolve_path(root, "SOUNDPADS")
                pads_root = root.resolve_path(pads_path) if pads_path else None
                if not pads_root:
                    return

                child_pos = None
                for pos, node in enumerate(pads_root.children):
                    if int(node.props.get("padIdx", -1)) == self._active_pad_idx:
                        child_pos = pos
                        break

            if child_pos is not None:
                active_mp = self.mount_mgr.active_mount_path()
                self.client.delete_pad_node(self._active_pad_idx, child_pos, mount_root=active_mp)
                self.clear_selection()
