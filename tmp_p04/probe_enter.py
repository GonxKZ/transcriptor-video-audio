"""Press Enter in the dialogs of the real window, where the focus is."""

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QAction
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QPushButton

from transcriptor.ui.error_dialog import Messenger
from transcriptor.utils.logs import recording


def press_enter(window, qapp, seen):
    dialog = QApplication.activeModalWidget()
    dialog.activateWindow()
    assert QTest.qWaitForWindowActive(dialog)
    focus = QApplication.focusWidget()
    default = [b.text() for b in dialog.findChildren(QPushButton) if b.isDefault()]
    name = focus.accessibleName() or type(focus).__name__
    QTest.keyClick(focus, Qt.Key.Key_Return)
    seen.append(
        f"over the window: {dialog.parent() is window} | default: {default} | focus: {name}"
        f" | after Enter: {'open' if dialog.isVisible() else 'closed'}"
        f", accepted {dialog.result() == QDialog.DialogCode.Accepted}"
        f" | clipboard: {qapp.clipboard().text()[:26]!r}"
    )
    dialog.close()


def test_the_error_dialog(window, qtbot, qapp):
    seen = []
    qapp.clipboard().setText("what the person had copied")
    messenger = Messenger()
    messenger.window = window
    window.show()
    with recording(messenger.tell):
        QTimer.singleShot(0, lambda: 1 / 0)
        QTimer.singleShot(300, lambda: press_enter(window, qapp, seen))
        qtbot.waitUntil(lambda: seen != [], timeout=20000)
    print("-- error:", *seen)


def test_the_settings_dialog(window, qtbot, qapp):
    seen = []
    qapp.clipboard().setText("what the person had copied")
    window.show()
    [entry] = [a for a in window.findChildren(QAction) if a.text() == "&Settings..."]
    QTimer.singleShot(300, lambda: press_enter(window, qapp, seen))
    entry.trigger()
    print("-- settings:", *seen)
