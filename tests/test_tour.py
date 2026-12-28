"""The guided tour that new users see, walked as they would: "Next" until it is over."""

import pytest
from PySide6.QtCore import Qt

from transcriptor.pipeline.streaming import StreamingPipeline


@pytest.fixture
def window(qtbot, monkeypatch):
    """The main window, without the voice detector or the pipeline's threads."""
    monkeypatch.setattr("transcriptor.pipeline.streaming.SileroVAD", lambda: None)
    monkeypatch.setattr(StreamingPipeline, "start_workers", lambda self: None)

    from transcriptor.ui.main_window import MainWindow

    window = MainWindow()
    qtbot.addWidget(window)
    return window


def test_next_goes_through_the_four_steps(qtbot, window):
    tour = window.tour_manager
    qtbot.waitUntil(lambda: tour.active_coach_mark is not None)

    titles = []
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
