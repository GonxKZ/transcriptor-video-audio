"""The two panels on the left of the window: the files and the work on them."""

from enum import Enum
from typing import Any, cast

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QFileDialog
from pytestqt.qtbot import QtBot

from transcriptor.audio.extraction import MEDIA_EXTENSIONS
from transcriptor.pipeline.streaming import ProcessingStage, ProcessingState
from transcriptor.ui.process_panel import ProcessPanel
from transcriptor.ui.project_panel import ProjectArea

from .fakes.pipeline import NewStage


def notice(
    overall: float | None = None,
    status: str = "running",
    stage: Enum = ProcessingStage.TRANSCRIPTION,
) -> ProcessingState:
    """Build what the pipeline says of a file."""
    stage = cast(ProcessingStage, stage)
    return ProcessingState("talk.mp4", stage, status, 0.0, overall=overall)


@pytest.fixture
def panel(qtbot: QtBot) -> ProcessPanel:
    panel = ProcessPanel()
    qtbot.addWidget(panel)
    return panel


@pytest.fixture
def area(qtbot: QtBot) -> ProjectArea:
    area = ProjectArea()
    qtbot.addWidget(area)
    return area


def is_moving(panel: ProcessPanel) -> bool:
    """Tell whether the bar moves without saying how much is done."""
    return panel.progress.minimum() == panel.progress.maximum()


def test_the_bar_only_gives_a_percentage_when_someone_knows_it(
    panel: ProcessPanel,
) -> None:
    assert not is_moving(panel)

    panel.show_state(notice())
    assert is_moving(panel)
    assert panel.progress.text() == ""

    panel.show_state(notice(overall=0.0))
    assert not is_moving(panel)
    assert panel.progress.text() == "0%"

    panel.show_state(notice(overall=0.42))
    assert panel.progress.text() == "42%"


@pytest.mark.parametrize("stage", [*ProcessingStage, NewStage.POLISH])
@pytest.mark.parametrize(
    "status", ["pending", "running", "paused", "completed", "failed", "cancelled"]
)
def test_the_bar_never_goes_back(panel: ProcessPanel, stage: Enum, status: str) -> None:
    panel.show_state(notice(overall=0.5))

    for overall in (None, 0.2, float("nan"), -1.0, 0.5):
        panel.show_state(notice(overall, status, stage))
        assert not is_moving(panel)
        assert panel.progress.value() == 50

    panel.show_state(notice(7.0, status, stage))
    assert panel.progress.value() == 100


@pytest.mark.parametrize("status", ["completed", "failed", "cancelled", "paused"])
def test_the_bar_rests_when_there_is_nothing_to_wait_for(
    panel: ProcessPanel, status: str
) -> None:
    panel.show_state(notice())
    panel.show_state(notice(status=status))

    assert not is_moving(panel)


def test_the_bar_is_full_at_the_end_even_if_nobody_measured_the_work(
    panel: ProcessPanel,
) -> None:
    panel.show_state(notice())
    panel.finish()

    assert panel.progress.text() == "100%"


def test_another_file_begins_again(panel: ProcessPanel) -> None:
    panel.show_state(notice(overall=0.9))
    panel.clear()

    assert panel.progress.text() == "0%"
    panel.show_state(notice())
    assert is_moving(panel)


def test_there_is_nothing_to_play_until_the_audio_arrives(
    panel: ProcessPanel, monkeypatch: pytest.MonkeyPatch
) -> None:
    drawn: list[str] = []
    monkeypatch.setattr(panel.waveform, "load_audio", drawn.append)
    buttons = (panel.play_btn, panel.pause_btn, panel.stop_btn)
    panel.show()
    assert not any(button.isEnabled() for button in buttons)

    panel.show_audio("one.wav")
    assert drawn == ["one.wav"]
    assert panel.waveform.isVisible()
    assert all(button.isEnabled() for button in buttons)

    # The drawing of a file must not be taken for that of the next one
    panel.clear()
    assert not panel.waveform.isVisible()
    assert not any(button.isEnabled() for button in buttons)


def test_the_button_adds_the_file_that_the_user_chooses(
    area: ProjectArea, monkeypatch: pytest.MonkeyPatch
) -> None:
    offered: list[str] = []
    answers = iter(["/media/talk.mp4", ""])

    def choose(_parent: Any, _title: str, _folder: str, names: str) -> tuple[str, str]:
        offered.append(names)
        return next(answers), names

    monkeypatch.setattr(QFileDialog, "getOpenFileName", choose)
    added: list[str] = []
    area.file_added.connect(added.append)

    QTest.mouseClick(area.add_file_btn, Qt.MouseButton.LeftButton)
    QTest.mouseClick(area.add_file_btn, Qt.MouseButton.LeftButton)  # and gives up

    assert added == ["/media/talk.mp4"]
    assert all(f"*{extension}" in offered[0] for extension in MEDIA_EXTENSIONS)


def test_a_name_is_only_cut_where_there_is_no_room_for_it(area: ProjectArea) -> None:
    least = area.minimumSizeHint().width()
    area.resize(least, 400)
    area.show()
    assert area.file_list.text() == "No files added yet"

    name = "a recording with a very long name, from the third of May.mp4"
    area.show_file(name)
    assert area.minimumSizeHint().width() == least
    assert "…" in area.file_list.text()
    assert area.file_list.text().endswith("mp4")

    area.resize(1000, 400)
    assert area.file_list.text() == name
    area.resize(least, 400)
    assert "…" in area.file_list.text()
