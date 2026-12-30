"""The panel on the left, where the files are added."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QResizeEvent
from PySide6.QtWidgets import QFileDialog, QLabel, QPushButton, QSizePolicy, QWidget

from ..audio.extraction import MEDIA_EXTENSIONS
from .fluent_design import panel_layout

MEDIA_FILTER = f"Audio/Video Files ({' '.join(f'*{e}' for e in MEDIA_EXTENSIONS)})"


class ProjectArea(QWidget):
    """Says which file is open and lets the user add another one."""

    file_added = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        layout = panel_layout(self, "Project Files")

        self._name = "No files added yet"
        self.file_list = QLabel(self._name)
        self.file_list.setObjectName("file-list")
        self.file_list.setAlignment(Qt.AlignmentFlag.AlignCenter)
        # The name of a file can look like HTML
        self.file_list.setTextFormat(Qt.TextFormat.PlainText)
        # There is always room for that text. A longer name does not widen the panel
        self.file_list.setMinimumWidth(self.file_list.sizeHint().width())
        self.file_list.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        layout.addWidget(self.file_list)

        self.add_file_btn = QPushButton("Add Audio/Video File")
        self.add_file_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.add_file_btn.clicked.connect(self.add_file)
        layout.addWidget(self.add_file_btn)

        layout.addStretch()

    def add_file(self) -> None:
        """Ask the user for a file."""
        file_path, _ = QFileDialog.getOpenFileName(
            self, "Select Audio or Video File", "", MEDIA_FILTER
        )
        if file_path:
            self.file_added.emit(file_path)

    def show_file(self, name: str) -> None:
        """Say which file is open."""
        self._name = name
        self._fit_name()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._fit_name()

    def _fit_name(self) -> None:
        """Cut the middle of the name if there is no room for all of it."""
        metrics, mode = self.file_list.fontMetrics(), Qt.TextElideMode.ElideMiddle
        room = self.file_list.contentsRect().width()
        self.file_list.setText(metrics.elidedText(self._name, mode, room))
