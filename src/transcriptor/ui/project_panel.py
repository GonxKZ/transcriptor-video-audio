"""The panel on the left, where the files are added."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFileDialog, QLabel, QPushButton, QWidget

from ..audio.extraction import MEDIA_EXTENSIONS
from .fluent_design import panel_layout

MEDIA_FILTER = f"Audio/Video Files ({' '.join(f'*{e}' for e in MEDIA_EXTENSIONS)})"


class ProjectArea(QWidget):
    """Says which file is open and lets the user add another one."""

    file_added = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        layout = panel_layout(self, "Project Files")

        self.file_list = QLabel("No files added yet")
        self.file_list.setObjectName("file-list")
        self.file_list.setAlignment(Qt.AlignmentFlag.AlignCenter)
        # The name of a file can look like HTML
        self.file_list.setTextFormat(Qt.TextFormat.PlainText)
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
        """Say which file is open. A long name would widen the panel."""
        metrics = self.file_list.fontMetrics()
        self.file_list.setText(
            metrics.elidedText(name, Qt.TextElideMode.ElideMiddle, 130)
        )
