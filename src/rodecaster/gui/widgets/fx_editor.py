"""
RØDECaster Linux Companion - Voice Effects DSP Editor.
Inspector for real-time DSP parameters (Pitch Shift, Robot, Megaphone, Reverb, Echo).
MIT License - PySide6 LGPLv3 core only.
"""

from __future__ import annotations

from typing import Any, Optional
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from rodecaster.core.binary import VarType
from rodecaster.core.client import RodecasterClient
from rodecaster.core.schema import PathResolver
from rodecaster.gui.theme import ACCENT_CYAN, STUDIO_STYLESHEET, TEXT_MUTED, TEXT_PRIMARY


class VoiceEffectsEditorWidget(QWidget):
    """
    Editor for custom Voice Effect DSP parameters stored under PADEFFECTS.
    """

    fx_property_changed = Signal(str, object, int)  # (prop_name, value, type_tag)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._updating = False
        self._setup_ui()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        # 1. Pitch Shift Group
        grp_pitch = QGroupBox("Pitch Shift")
        lay_pitch = QVBoxLayout(grp_pitch)
        self.chk_pitch = QCheckBox("Enable Pitch Shift")
        self.chk_pitch.toggled.connect(lambda v: self._emit("pitchShiftOn", v, VarType.BOOL_TRUE if v else VarType.BOOL_FALSE))
        lay_pitch.addWidget(self.chk_pitch)

        row_pitch = QHBoxLayout()
        row_pitch.addWidget(QLabel("Semitones:"))
        self.slider_pitch = QSlider(Qt.Orientation.Horizontal)
        self.slider_pitch.setRange(-12, 12)
        self.slider_pitch.setValue(0)
        self.lbl_pitch_val = QLabel("0 st")
        self.lbl_pitch_val.setFixedWidth(45)
        self.slider_pitch.valueChanged.connect(self._on_pitch_changed)
        row_pitch.addWidget(self.slider_pitch)
        row_pitch.addWidget(self.lbl_pitch_val)
        lay_pitch.addLayout(row_pitch)
        layout.addWidget(grp_pitch)

        # 2. Robot & Voice Disguise Group
        grp_robot = QGroupBox("Robot & Disguise")
        lay_robot = QVBoxLayout(grp_robot)
        row_toggles = QHBoxLayout()
        self.chk_robot = QCheckBox("Robot")
        self.chk_robot.toggled.connect(lambda v: self._emit("robotOn", v, VarType.BOOL_TRUE if v else VarType.BOOL_FALSE))
        self.chk_disguise = QCheckBox("Voice Disguise")
        self.chk_disguise.toggled.connect(lambda v: self._emit("voiceDisguiseOn", v, VarType.BOOL_TRUE if v else VarType.BOOL_FALSE))
        row_toggles.addWidget(self.chk_robot)
        row_toggles.addWidget(self.chk_disguise)
        lay_robot.addLayout(row_toggles)

        row_rmix = QHBoxLayout()
        row_rmix.addWidget(QLabel("Robot Mix:"))
        self.slider_rmix = QSlider(Qt.Orientation.Horizontal)
        self.slider_rmix.setRange(0, 100)
        self.slider_rmix.setValue(50)
        self.slider_rmix.valueChanged.connect(lambda v: self._emit("robotMix", v / 100.0, VarType.FLOAT64))
        row_rmix.addWidget(self.slider_rmix)
        lay_robot.addLayout(row_rmix)
        layout.addWidget(grp_robot)

        # 3. Distortion / Megaphone Group
        grp_dist = QGroupBox("Megaphone / Distortion")
        lay_dist = QVBoxLayout(grp_dist)
        self.chk_dist = QCheckBox("Enable Distortion")
        self.chk_dist.toggled.connect(lambda v: self._emit("distortionOn", v, VarType.BOOL_TRUE if v else VarType.BOOL_FALSE))
        lay_dist.addWidget(self.chk_dist)

        row_dist = QHBoxLayout()
        row_dist.addWidget(QLabel("Intensity:"))
        self.slider_dist = QSlider(Qt.Orientation.Horizontal)
        self.slider_dist.setRange(0, 100)
        self.slider_dist.setValue(30)
        self.slider_dist.valueChanged.connect(lambda v: self._emit("distortionIntensity", v / 100.0, VarType.FLOAT64))
        row_dist.addWidget(self.slider_dist)
        lay_dist.addLayout(row_dist)
        layout.addWidget(grp_dist)

        # 4. Reverb Group
        grp_verb = QGroupBox("Reverb")
        lay_verb = QVBoxLayout(grp_verb)
        self.chk_verb = QCheckBox("Enable Reverb")
        self.chk_verb.toggled.connect(lambda v: self._emit("reverbOn", v, VarType.BOOL_TRUE if v else VarType.BOOL_FALSE))
        lay_verb.addWidget(self.chk_verb)

        row_vmix = QHBoxLayout()
        row_vmix.addWidget(QLabel("Reverb Mix:"))
        self.slider_vmix = QSlider(Qt.Orientation.Horizontal)
        self.slider_vmix.setRange(0, 100)
        self.slider_vmix.setValue(30)
        self.slider_vmix.valueChanged.connect(lambda v: self._emit("reverbMix", v / 100.0, VarType.FLOAT64))
        row_vmix.addWidget(self.slider_vmix)
        lay_verb.addLayout(row_vmix)
        layout.addWidget(grp_verb)

        # 5. Echo / Delay Group
        grp_echo = QGroupBox("Echo / Delay")
        lay_echo = QVBoxLayout(grp_echo)
        self.chk_echo = QCheckBox("Enable Echo")
        self.chk_echo.toggled.connect(lambda v: self._emit("echoOn", v, VarType.BOOL_TRUE if v else VarType.BOOL_FALSE))
        lay_echo.addWidget(self.chk_echo)

        row_emix = QHBoxLayout()
        row_emix.addWidget(QLabel("Echo Mix:"))
        self.slider_emix = QSlider(Qt.Orientation.Horizontal)
        self.slider_emix.setRange(0, 100)
        self.slider_emix.setValue(30)
        self.slider_emix.valueChanged.connect(lambda v: self._emit("echoMix", v / 100.0, VarType.FLOAT64))
        row_emix.addWidget(self.slider_emix)
        lay_echo.addLayout(row_emix)

        row_delay = QHBoxLayout()
        row_delay.addWidget(QLabel("Delay Time:"))
        self.slider_delay = QSlider(Qt.Orientation.Horizontal)
        self.slider_delay.setRange(50, 1000)
        self.slider_delay.setValue(250)
        self.slider_delay.valueChanged.connect(lambda v: self._emit("echoDelay", v / 1000.0, VarType.FLOAT64))
        row_delay.addWidget(self.slider_delay)
        lay_echo.addLayout(row_delay)
        layout.addWidget(grp_echo)

    def load_props(self, props: dict[str, Any]) -> None:
        """Populate controls with current DSP settings."""
        self._updating = True
        try:
            self.chk_pitch.setChecked(bool(props.get("pitchShiftOn", False)))
            st = int(round(float(props.get("pitchShiftSemitones", 0.0))))
            self.slider_pitch.setValue(st)
            self.lbl_pitch_val.setText(f"{st:+d} st")

            self.chk_robot.setChecked(bool(props.get("robotOn", False)))
            self.chk_disguise.setChecked(bool(props.get("voiceDisguiseOn", False)))
            self.slider_rmix.setValue(int(round(float(props.get("robotMix", 0.5)) * 100)))

            self.chk_dist.setChecked(bool(props.get("distortionOn", False)))
            self.slider_dist.setValue(int(round(float(props.get("distortionIntensity", 0.3)) * 100)))

            self.chk_verb.setChecked(bool(props.get("reverbOn", False)))
            self.slider_vmix.setValue(int(round(float(props.get("reverbMix", 0.3)) * 100)))

            self.chk_echo.setChecked(bool(props.get("echoOn", False)))
            self.slider_emix.setValue(int(round(float(props.get("echoMix", 0.3)) * 100)))
            self.slider_delay.setValue(int(round(float(props.get("echoDelay", 0.25)) * 1000)))
        finally:
            self._updating = False

    def _on_pitch_changed(self, val: int) -> None:
        self.lbl_pitch_val.setText(f"{val:+d} st")
        self._emit("pitchShiftSemitones", float(val), VarType.FLOAT64)

    def _emit(self, prop_name: str, val: Any, type_tag: int) -> None:
        if not self._updating:
            self.fx_property_changed.emit(prop_name, val, type_tag)


class VoiceEffectsDialog(QDialog):
    """
    Modal dialog wrapping VoiceEffectsEditorWidget for a specific padIdx.
    """

    def __init__(self, client: RodecasterClient, pad_idx: int, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.client = client
        self.pad_idx = pad_idx
        self.setWindowTitle(f"Voice Effects DSP - SMART Pad #{pad_idx + 1}")
        self.resize(380, 520)
        self.setStyleSheet(STUDIO_STYLESHEET)

        lay = QVBoxLayout(self)
        self.editor = VoiceEffectsEditorWidget(self)
        self.editor.fx_property_changed.connect(self._on_fx_changed)
        lay.addWidget(self.editor)

        btn_close = QPushButton("Done")
        btn_close.setFixedHeight(30)
        btn_close.setStyleSheet(f"background-color: {ACCENT_CYAN}; color: #12141A; font-weight: 800;")
        btn_close.clicked.connect(self.accept)
        lay.addWidget(btn_close)

        # Load initial props
        fx_child_pos = self.client.ensure_pad_effect_node(pad_idx)
        if fx_child_pos is not None:
            with self.client.lock:
                root = self.client.root
                if root:
                    fx_path = PathResolver.resolve_path(root, "PADEFFECTS") or [668]
                    fx_root = root.resolve_path(fx_path)
                    if fx_root and fx_child_pos < len(fx_root.children):
                        self.editor.load_props(fx_root.children[fx_child_pos].props)

    def _on_fx_changed(self, prop_name: str, val: Any, type_tag: int) -> None:
        fx_child_pos = self.client.ensure_pad_effect_node(self.pad_idx)
        if fx_child_pos is not None:
            with self.client.lock:
                root = self.client.root
                fx_path = PathResolver.resolve_path(root, "PADEFFECTS") or [668] if root else [668]
            self.client.set_property(fx_path + [fx_child_pos], prop_name, val, type_tag=type_tag)


# Backwards compatibility alias
VoiceFxEditorWidget = VoiceEffectsDialog
