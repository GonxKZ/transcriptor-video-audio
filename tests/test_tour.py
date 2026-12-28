"""The guided tour that new users see, walked as they would: "Next" until it is over."""

from PySide6.QtCore import Qt
from pytestqt.qtbot import QtBot

from transcriptor.ui.main_window import MainWindow


def test_next_goes_through_the_four_steps(qtbot: QtBot, window: MainWindow) -> None:
    tour = window.tour_manager
    qtbot.waitUntil(lambda: tour.active_coach_mark is not None)

    titles: list[str] = []
    while tour.current_step < len(tour.tour_steps):
        mark = tour.active_coach_mark
        titles.append(mark.title)
        with qtbot.waitSignal(mark.finished):
            qtbot.mouseClick(mark.next_button, Qt.MouseButton.LeftButton)

    assert titles == [
        "Add Files",
        "Audio Processing",
        "Transcription Structure",
        "Transcription Editor",
    ]
