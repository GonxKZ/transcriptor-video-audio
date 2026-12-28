"""The guided tour that new users see, walked as they would: "Next" until it is over."""

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from pytestqt.qtbot import QtBot

from transcriptor.ui.main_window import MainWindow


def test_next_goes_through_the_four_steps(qtbot: QtBot, window: MainWindow) -> None:
    tour = window.tour_manager
    qtbot.waitUntil(lambda: tour.active_coach_mark is not None)

    titles: list[str] = []
    while tour.current_step < len(tour.tour_steps):
        mark = tour.active_coach_mark
        assert mark is not None
        assert mark.next_button is not None
        titles.append(mark.title)
        with qtbot.waitSignal(mark.finished):
            QTest.mouseClick(mark.next_button, Qt.MouseButton.LeftButton)

    assert titles == [
        "Add Files",
        "Audio Processing",
        "Transcription Structure",
        "Transcription Editor",
    ]
