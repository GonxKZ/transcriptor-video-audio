"""The panel in the middle: the sound of the file and how far its job has got."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QProgressBar, QPushButton, QWidget

from ..pipeline.streaming import ProcessingState
from .fluent_design import FluentDesignSystem, panel_layout
from .waveform_widget import WaveformWidget


class ProcessPanel(QWidget):
    """Draws the sound of a file, with its controls, above the bar of its job."""

    def __init__(self) -> None:
        super().__init__()
        self.has_audio = False
        self._reached: float | None = None  # of the whole job, from 0 to 1
        layout = panel_layout(self, "Audio Processing")

        self.waveform = WaveformWidget()
        # Hiding it leaves its place empty, and nothing moves
        policy = self.waveform.sizePolicy()
        policy.setRetainSizeWhenHidden(True)
        self.waveform.setSizePolicy(policy)
        layout.addWidget(self.waveform)

        self.progress = QProgressBar()
        layout.addWidget(self.progress)

        controls = QHBoxLayout()
        controls.setSpacing(FluentDesignSystem.get_spacing("md"))
        self.play_btn = QPushButton("▶ Play")
        self.pause_btn = QPushButton("⏸ Pause")
        self.stop_btn = QPushButton("⏹ Stop")
        self._controls = {
            "play": self.play_btn,
            "pause": self.pause_btn,
            "stop": self.stop_btn,
        }
        for name, button in self._controls.items():
            button.setObjectName(name)
            button.setMinimumWidth(100)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            controls.addWidget(button)
        controls.addStretch()
        layout.addLayout(controls)

        self.clear()

    def clear(self) -> None:
        """Get ready for another file."""
        self._reached = None
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self._allow_playing(False)

    def show_state(self, state: ProcessingState) -> None:
        """Move the bar on. While nobody knows how much is left, it only moves."""
        if state.overall is not None:
            # In this order, what is not a number counts as zero
            overall = min(1.0, max(0.0, state.overall))
            self._reached = max(self._reached or 0.0, overall)
        lost = self._reached is None and state.status in ("pending", "running")
        self.progress.setRange(0, 0 if lost else 100)
        self.progress.setValue(int(100 * (self._reached or 0.0)))

    def finish(self) -> None:
        """Fill the bar."""
        self._reached = 1.0
        self.progress.setRange(0, 100)
        self.progress.setValue(100)

    def show_audio(self, file_path: str) -> None:
        """Draw the sound of a WAV and let the user play it."""
        self.waveform.load_audio(file_path)
        self._allow_playing(True)

    def _allow_playing(self, allowed: bool) -> None:
        self.has_audio = allowed
        self.waveform.setVisible(allowed)
        for button in self._controls.values():
            button.setEnabled(allowed)
