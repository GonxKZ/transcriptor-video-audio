"""Press Enter in the error dialog of the real window."""

from PySide6.QtCore import Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QPushButton

from transcriptor.ui.error_dialog import Messenger
from transcriptor.utils.logs import recording


def test_probe(window, qtbot, qapp):
    qapp.clipboard().setText("what the person had copied")
    messenger = Messenger()
    messenger.window = window
    window.show()

    def press_enter():
        dialog = QApplication.activeModalWidget()
        default = [b.text() for b in dialog.findChildren(QPushButton) if b.isDefault()]
        QTest.keyClick(dialog, Qt.Key.Key_Return)
        copied = qapp.clipboard().text()
        print("-- parent is the window:", dialog.parent() is window, "| default:", default)
        print("-- after Enter: open", dialog.isVisible(), "| clipboard:", repr(copied[:34]))
        dialog.close()

    with recording(messenger.tell):
        QTimer.singleShot(0, lambda: 1 / 0)
        QTimer.singleShot(300, press_enter)
        qtbot.wait(700)
