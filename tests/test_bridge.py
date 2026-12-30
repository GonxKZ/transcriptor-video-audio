"""What the pipeline says from its threads reaches the window as signals of Qt."""

from enum import Enum
from threading import Thread
from typing import Any, cast

import pytest
from PySide6.QtCore import QThread
from pytestqt.qtbot import QtBot

from transcriptor.pipeline.streaming import ProcessingStage, ProcessingState
from transcriptor.ui.pipeline_bridge import PipelineBridge, describe

from .fakes.pipeline import FakePipeline, NewStage

TALK = "talk.mp4"
SENTENCES = [{"start": 0.0, "end": 1.0, "text": "Hello."}]


class Heard:
    """Writes down what a bridge says, with the name of each signal."""

    def __init__(self, bridge: PipelineBridge) -> None:
        self.said: list[tuple[Any, ...]] = []
        self.threads: set[QThread] = set()
        for name in ("audio_ready", "processing_finished", "processing_stopped"):
            getattr(bridge, name).connect(self._writer(name))

    def _writer(self, name: str) -> Any:
        def write(*values: Any) -> None:
            self.said.append((name, *values))
            self.threads.add(QThread.currentThread())

        return write


@pytest.fixture
def pipeline() -> FakePipeline:
    return FakePipeline()


@pytest.fixture
def bridge(qtbot: QtBot, pipeline: FakePipeline) -> PipelineBridge:
    return PipelineBridge(pipeline)


@pytest.fixture
def heard(bridge: PipelineBridge) -> Heard:
    return Heard(bridge)


def test_a_job_that_ends_well(
    qtbot: QtBot, pipeline: FakePipeline, bridge: PipelineBridge, heard: Heard
) -> None:
    # The pipeline works in another thread, and only that of the window can draw
    with qtbot.waitSignal(bridge.processing_finished):
        Thread(
            target=pipeline.finish,
            args=(TALK, SENTENCES, "talk.wav"),
            kwargs={"language": "en"},
        ).start()

    assert heard.said == [
        ("audio_ready", TALK, "talk.wav"),
        ("processing_finished", TALK, SENTENCES, {"language": "en"}),
    ]
    assert heard.threads == {bridge.thread()}


@pytest.mark.parametrize(
    ("status", "error", "reason"),
    [
        ("failed", "The file has no audio", "The file has no audio"),
        ("failed", None, "Transcription: failed"),
        ("cancelled", None, "Transcription: cancelled"),
    ],
)
def test_a_job_that_does_not_end_well(
    pipeline: FakePipeline, heard: Heard, status: str, error: str | None, reason: str
) -> None:
    pipeline.tell(TALK, ProcessingStage.TRANSCRIPTION, status, error=error)

    assert heard.said == [("processing_stopped", TALK, reason)]


def test_a_job_that_goes_on_is_not_started_again(
    pipeline: FakePipeline, bridge: PipelineBridge, heard: Heard
) -> None:
    """What was said while the window looked at another file is said again."""
    progress: list[ProcessingState] = []
    bridge.start(TALK)
    pipeline.tell(TALK, ProcessingStage.EXTRACT_AUDIO, "completed", result="talk.wav")
    pipeline.tell(TALK, ProcessingStage.TRANSCRIPTION, overall=0.2)
    pipeline.tell(TALK, ProcessingStage.TRANSCRIPTION, overall=0.4)
    heard.said.clear()
    bridge.progress_updated.connect(progress.append)

    bridge.start(TALK)

    assert pipeline.added == [TALK]
    assert heard.said == [("audio_ready", TALK, "talk.wav")]
    assert [state.overall for state in progress] == [None, 0.4]


@pytest.mark.parametrize("ending", ["completed", "failed", "cancelled"])
def test_a_job_that_has_ended_can_be_started_again(
    pipeline: FakePipeline, bridge: PipelineBridge, ending: str
) -> None:
    bridge.start(TALK)
    pipeline.tell(TALK, ProcessingStage.EXPORT, ending)

    bridge.start(TALK)

    assert pipeline.added == [TALK, TALK]


def test_the_sound_of_a_saved_result_is_not_progress(
    pipeline: FakePipeline, bridge: PipelineBridge, heard: Heard
) -> None:
    progress: list[ProcessingState] = []
    bridge.progress_updated.connect(progress.append)
    bridge.start(TALK)
    pipeline.tell(TALK, ProcessingStage.EXPORT, "completed", result=SENTENCES)

    pipeline.prepare_audio(TALK)

    assert [state.stage for state in progress] == [ProcessingStage.EXPORT]
    assert heard.said[-1] == ("audio_ready", TALK, "audio.wav")


def test_each_notice_stays_as_it_was_said(
    qtbot: QtBot, pipeline: FakePipeline, bridge: PipelineBridge
) -> None:
    """The pipeline uses one state for a whole stage, and does not wait for anyone."""
    statuses: list[str] = []

    def write(state: ProcessingState) -> None:
        statuses.append(state.status)

    bridge.progress_updated.connect(write)
    bridge.start(TALK)
    state = ProcessingState(TALK, ProcessingStage.EXTRACT_AUDIO, "running", 0.0)

    def extract() -> None:
        pipeline.say(state)
        object.__setattr__(state, "status", "completed")  # it may be frozen
        pipeline.say(state)

    thread = Thread(target=extract)
    thread.start()
    thread.join()
    qtbot.waitUntil(lambda: len(statuses) == 2)

    assert statuses == ["running", "completed"]


def test_describes_each_notice_with_its_own_words_if_it_brings_them() -> None:
    def notice(stage: Enum, message: str | None = None) -> str:
        stage = cast(ProcessingStage, stage)
        return describe(ProcessingState(TALK, stage, "running", 0.0, message=message))

    assert notice(ProcessingStage.EXTRACT_AUDIO) == "Extract audio: running"
    assert notice(NewStage.POLISH) == "Polish text: running"
    assert notice(ProcessingStage.TRANSCRIPTION, "Downloading model small") == (
        "Downloading model small"
    )
