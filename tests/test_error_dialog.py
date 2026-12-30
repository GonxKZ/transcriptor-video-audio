"""The dialog that tells the user what has failed."""

import sys
import threading
from collections.abc import Callable, Iterator

import pytest
from PySide6.QtCore import Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QLabel, QPushButton, QWidget
from pytestqt.qtbot import QtBot

from transcriptor.ui.error_dialog import Messenger, show_error
from transcriptor.ui.theme import make_stylesheet
from transcriptor.utils import logs

TRACE = 'Traceback (most recent call last):\n  File "a.py", line 1\nKeyError: 1'


def with_the_dialog(action: Callable[[QDialog], None]) -> None:
    """Do something with the next dialog, which waits until somebody closes it."""

    def answer() -> None:
        dialog = QApplication.activeModalWidget()
        assert isinstance(dialog, QDialog)
        try:
            action(dialog)
        finally:
            dialog.close()

    QTimer.singleShot(0, answer)


def texts(dialog: QWidget) -> list[str]:
    return [label.text() for label in dialog.findChildren(QLabel) if label.text()]


def buttons(dialog: QWidget) -> dict[str, QPushButton]:
    found = dialog.findChildren(QPushButton)
    return {button.text().replace("&", ""): button for button in found}


def test_says_what_has_failed(qtbot: QtBot) -> None:
    seen: list[object] = []

    def look(dialog: QDialog) -> None:
        seen.extend([dialog.windowTitle(), texts(dialog)])

    with_the_dialog(look)
    show_error(None, "Export", "The disk is full.")

    assert seen == ["Export", ["The disk is full."]]


def test_a_message_is_not_read_as_a_web_page(qtbot: QtBot) -> None:
    """It can carry the name of a file, which can be anything."""
    formats: list[Qt.TextFormat] = []

    def look(dialog: QDialog) -> None:
        labels = dialog.findChildren(QLabel)
        formats.extend(label.textFormat() for label in labels if label.text())

    with_the_dialog(look)
    show_error(None, "Import", "<img src='https://example.com/a.png'> cannot be read")

    assert formats == [Qt.TextFormat.PlainText]


def test_the_details_can_be_copied(qtbot: QtBot) -> None:
    clipboard = QApplication.clipboard()
    clipboard.setText("what was there")
    still_open: list[bool] = []

    def copy(dialog: QDialog) -> None:
        buttons(dialog)["Copy details"].click()
        still_open.append(dialog.isVisible())

    with_the_dialog(copy)
    show_error(None, "Transcriptor", "Something failed.", TRACE)

    qtbot.waitUntil(lambda: clipboard.text() == TRACE)
    assert still_open == [True]


def test_the_shortcut_copies_them_on_gnome_too(qtbot: QtBot) -> None:
    """Qt writes &Close there, and a letter that two buttons share does nothing."""
    clipboard = QApplication.clipboard()
    clipboard.setText("what was there")

    def press_the_shortcut(dialog: QDialog) -> None:
        buttons(dialog)["Close"].setText("&Close")
        letter = buttons(dialog)["Copy details"].text().partition("&")[2][0]
        dialog.activateWindow()
        assert QTest.qWaitForWindowActive(dialog)
        QTest.keyClick(dialog, ord(letter.upper()), Qt.KeyboardModifier.AltModifier)
        # The button goes down and up before it does anything
        qtbot.waitUntil(lambda: clipboard.text() == TRACE)

    with_the_dialog(press_the_shortcut)
    show_error(None, "Transcriptor", "Something failed.", TRACE)


def test_without_details_there_is_nothing_to_copy(qtbot: QtBot) -> None:
    seen: list[str] = []
    with_the_dialog(lambda dialog: seen.extend(buttons(dialog)))

    show_error(None, "Transcriptor", "Something failed.")

    assert seen == ["Close"]


def test_the_keyboard_reaches_the_two_buttons(qtbot: QtBot) -> None:
    names: list[str] = []

    def press_tab(dialog: QDialog) -> None:
        for _ in range(2):
            QTest.keyClick(dialog.focusWidget() or dialog, Qt.Key.Key_Tab)
            names.append(dialog.focusWidget().accessibleName())

    with_the_dialog(press_tab)
    show_error(None, "Transcriptor", "Something failed.", TRACE)

    assert sorted(names) == ["Close", "Copy details"]


@pytest.fixture(params=["", make_stylesheet("light")], ids=["bare", "as the window"])
def look(qapp: QApplication, request: pytest.FixtureRequest) -> Iterator[None]:
    """What the application wears before it has a window, and once it has one."""
    before = qapp.styleSheet()
    qapp.setStyleSheet(request.param)
    yield
    qapp.setStyleSheet(before)


@pytest.mark.usefixtures("look")
@pytest.mark.parametrize("reads", [False, True])
@pytest.mark.parametrize("key", [Qt.Key.Key_Return, Qt.Key.Key_Escape])
def test_a_key_closes_it(key: Qt.Key, reads: bool, qtbot: QtBot) -> None:
    """Also when somebody has clicked on the text, which takes the focus."""
    still_open: list[bool] = []

    def press_the_key(dialog: QDialog) -> None:
        dialog.activateWindow()
        assert QTest.qWaitForWindowActive(dialog)
        if reads:
            [text] = [label for label in dialog.findChildren(QLabel) if label.text()]
            QTest.mouseClick(text, Qt.MouseButton.LeftButton)
            assert dialog.focusWidget() == text
        QTest.keyClick(dialog.focusWidget() or dialog, key)
        still_open.append(dialog.isVisible())

    with_the_dialog(press_the_key)
    show_error(None, "Transcriptor", "Something failed.", TRACE)

    assert still_open == [False]


@pytest.fixture
def messages(monkeypatch: pytest.MonkeyPatch) -> list[tuple[object, ...]]:
    """What reaches the dialog, and in which thread, without opening it."""
    messages: list[tuple[object, ...]] = []

    def note(*arguments: object) -> None:
        messages.append((*arguments, threading.current_thread()))

    monkeypatch.setattr("transcriptor.ui.error_dialog.show_error", note)
    return messages


def test_what_fails_in_another_thread_is_shown_in_the_one_of_the_window(
    qtbot: QtBot, messages: list[tuple[object, ...]]
) -> None:
    messenger = Messenger()
    messenger.window = QWidget()
    qtbot.addWidget(messenger.window)
    messenger.window.show()

    told = ("It failed.", TRACE, lambda: None)
    thread = threading.Thread(target=messenger.tell, args=told)
    thread.start()
    thread.join()

    assert messages == []
    qtbot.waitUntil(lambda: messages != [])
    main = threading.main_thread()
    expected = (messenger.window, "Transcriptor", "It failed.", TRACE, main)
    assert messages == [expected]


def test_does_not_open_in_the_middle_of_something(
    qtbot: QtBot, messages: list[tuple[object, ...]]
) -> None:
    """Such as the painting of the window, which the dialog would start again."""
    messenger = Messenger()

    messenger.tell("It failed.", TRACE, lambda: None)

    assert messages == []
    qtbot.waitUntil(lambda: messages != [])


def test_who_tries_again_sees_another_dialog(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The log hears when each one closes. Until then, it does not ask for more."""
    shown: list[str] = []

    def click(name: str) -> None:
        try:
            raise FileNotFoundError(name)
        except FileNotFoundError as error:
            sys.excepthook(type(error), error, error.__traceback__)

    def show_error(_parent: object, _title: str, message: str, _details: str) -> None:
        shown.append(message)
        click("something behind the dialog")

    monkeypatch.setattr("transcriptor.ui.error_dialog.show_error", show_error)
    monkeypatch.setattr(logs, "PAUSE", 0)
    messenger = Messenger()
    with logs.recording(messenger.tell):
        for name in ["first.mp4", "second.mp4"]:
            click(name)
            qtbot.waitUntil(lambda name=name: name in "".join(shown))

    assert len(shown) == 2
