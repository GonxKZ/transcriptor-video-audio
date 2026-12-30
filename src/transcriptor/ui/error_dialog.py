"""The dialog that tells the user what has failed."""

from collections.abc import Callable

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QStyle,
    QVBoxLayout,
    QWidget,
)


def show_error(
    parent: QWidget | None, title: str, message: str, details: str = ""
) -> None:
    """Show what has failed and wait until the user closes it.

    The details are for whoever has to find the cause: the user can copy them.
    """
    dialog = QDialog(parent)
    dialog.setWindowTitle(title)

    icon = QLabel()
    size = dialog.style().pixelMetric(QStyle.PixelMetric.PM_MessageBoxIconSize)
    warning = QStyle.StandardPixmap.SP_MessageBoxWarning
    icon.setPixmap(dialog.style().standardIcon(warning).pixmap(size))
    text = QLabel(message)
    # A message can carry the name of a file, and it must not be read as HTML
    text.setTextFormat(Qt.TextFormat.PlainText)
    text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    text.setWordWrap(True)
    text.setMinimumWidth(400)
    row = QHBoxLayout()
    row.addWidget(icon, alignment=Qt.AlignmentFlag.AlignTop)
    row.addWidget(text, stretch=1)

    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
    buttons.rejected.connect(dialog.reject)
    if details:
        # Not with the C, which on GNOME belongs to the button that Qt calls &Close
        copy = buttons.addButton(
            "Copy &details", QDialogButtonBox.ButtonRole.ActionRole
        )
        copy.clicked.connect(lambda: QApplication.clipboard().setText(details))
    for button in buttons.buttons():
        button.setAccessibleName(button.text().replace("&", ""))

    layout = QVBoxLayout(dialog)
    layout.addLayout(row)
    layout.addWidget(buttons)
    # Enter presses this one, also after a click on the text. With the style sheet of
    # the window, Qt would choose the one on the left, which copies the details
    close = buttons.button(QDialogButtonBox.StandardButton.Close)
    close.setDefault(True)
    close.setFocus()
    dialog.exec()
    dialog.deleteLater()  # Its parent would keep it


class Messenger(QObject):
    """Shows in the thread of the window what is told from any other."""

    _told = Signal(str, str, object)

    def __init__(self) -> None:
        super().__init__()
        self.window: QWidget | None = None
        # Always later: a dialog that opens while the window is being painted would
        # paint it again before the first time has ended
        self._told.connect(self._show, Qt.ConnectionType.QueuedConnection)

    def tell(self, message: str, details: str, closed: Callable[[], None]) -> None:
        """Show a message as soon as the window has nothing else to do.

        `closed` is called when the user closes it.
        """
        self._told.emit(message, details, closed)

    def _show(self, message: str, details: str, closed: Callable[[], None]) -> None:
        # With a parent that is already closed, Qt would show the dialog and then go on
        # for ever without any window
        parent = self.window if self.window and self.window.isVisible() else None
        show_error(parent, "Transcriptor", message, details)
        closed()
