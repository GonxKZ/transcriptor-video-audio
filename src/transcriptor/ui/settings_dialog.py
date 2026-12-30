"""The dialog where the user changes the settings."""

from dataclasses import replace

from PySide6.QtCore import QLocale
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QWidget,
)

from ..utils.config import AppSettings, choices

# What is shown and in which order, with the letter that goes to each control and what
# it is for. A list that depends on another goes after it
CONTROLS = {
    "model_size": (
        "&Model:",
        "A larger model makes fewer mistakes, but it is slower and it takes longer to "
        "download the first time.",
    ),
    "language": (
        "&Language:",
        "The one that is spoken in the recording. Choose it if Transcriptor takes it "
        "for another.",
    ),
    "backend": (
        "&Device:",
        "What does the calculations. An NVIDIA graphics card is usually faster than "
        "the processor.",
    ),
    "compute_type": (
        "&Precision:",
        "How the numbers of the model are kept. The ones with int8 need less memory.",
    ),
    "beam_size": (
        "&Beam size:",
        "How many ways of writing each sentence are compared before choosing one. "
        "With more, it is slower.",
    ),
    "theme": ("&Theme:", "The colors of the window."),
    "normalize_loudness": (
        "&Even out the volume of the recording",
        "It can help the smallest models with a very quiet recording. Preparing the "
        "audio takes much longer.",
    ),
    "show_guided_tours": (
        "Show the &guided tour when Transcriptor opens",
        "It goes through the parts of the window and says what they are for.",
    ),
}
# The values that are not shown just as they are kept in the file
NAMES: dict[tuple[str, str | int | None], str] = {
    ("model_size", "auto"): "Automatic",
    ("language", None): "Detect automatically",
    ("backend", "auto"): "Automatic",
    ("backend", "cuda"): "Graphics card (CUDA)",
    ("backend", "cpu"): "Processor",
    ("compute_type", "auto"): "Automatic",
    ("theme", "auto"): "Same as the system",
    ("theme", "light"): "Light",
    ("theme", "dark"): "Dark",
}


class SettingsDialog(QDialog):
    """Shows the settings and lets the user choose others.

    The ones it is given never change: `get_settings` returns another object.
    """

    def __init__(self, settings: AppSettings, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Settings")
        self._settings = settings
        self.lists: dict[str, QComboBox] = {}
        self.boxes: dict[str, QCheckBox] = {}

        form = QFormLayout(self)
        for name, (label, explanation) in CONTROLS.items():
            value = getattr(settings, name)
            if isinstance(value, bool):
                control = self.boxes[name] = QCheckBox(label)
                control.setChecked(value)
                form.addRow(control)
            else:
                control = QComboBox()
                self._fill(control, name, value)
                self.lists[name] = control
                form.addRow(label, control)
            control.setAccessibleName(label.replace("&", "").removesuffix(":"))
            control.setAccessibleDescription(explanation)
            control.setToolTip(explanation)
            control.setWhatsThis(explanation)  # Shift+F1 shows it without the mouse
        self._follow("language", "model_size")
        self._follow("compute_type", "backend")

        standard = QDialogButtonBox.StandardButton
        buttons = QDialogButtonBox(standard.Ok | standard.Cancel)
        for button in buttons.buttons():
            button.setAccessibleName(button.text().replace("&", ""))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def get_settings(self) -> AppSettings:
        """Return the settings with what the dialog shows now."""
        lists = {name: control.currentData() for name, control in self.lists.items()}
        boxes = {name: control.isChecked() for name, control in self.boxes.items()}
        return replace(self._settings, **lists, **boxes)

    def _follow(self, name: str, other: str) -> None:
        """Offer other values in a list when the user changes the one it depends on."""
        control = self.lists[name]
        self.lists[other].currentIndexChanged.connect(
            lambda: self._fill(control, name, control.currentData())
        )

    def _fill(self, control: QComboBox, name: str, chosen: str | int | None) -> None:
        """Offer what goes with the rest, and keep what was chosen if it still does."""
        values = choices(self.get_settings())[name]
        items = [(_text(name, value), value) for value in values]
        if name == "language":
            items[1:] = sorted(items[1:])
        control.clear()
        for text, value in items:
            control.addItem(text, value)
        # The first one leaves it to the program
        control.setCurrentIndex(max(0, control.findData(chosen)))


def _text(name: str, value: str | int | None) -> str:
    if name == "language" and value:
        # Whisper calls Javanese by a code that nobody else uses any more
        code = str(value).replace("jw", "jv")
        return QLocale.languageToString(QLocale.codeToLanguage(code))
    return NAMES.get((name, value), str(value))
