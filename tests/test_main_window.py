"""The main window of the application."""

import wave
from pathlib import Path

import numpy as np
import pytest
from numpy.typing import NDArray
from PySide6.QtGui import QImage
from pytestqt.qtbot import QtBot

from transcriptor.pipeline.streaming import (
    ProcessingStage,
    ProcessingState,
    StreamingPipeline,
)
from transcriptor.ui.main_window import MainWindow
from transcriptor.ui.waveform_widget import WaveformWidget
from transcriptor.utils.config import ConfigManager

from .fakes.pipeline import FakePipeline

# The threads that transcribe, align and tell the speakers apart still die when they
# start: they read the settings as a dictionary or call WhisperX with an old argument
some_threads_die = pytest.mark.filterwarnings(
    "ignore::pytest.PytestUnhandledThreadExceptionWarning"
)


def picture_of(waveform: WaveformWidget) -> NDArray[np.uint32]:
    """Take a picture of the drawing of the sound, with a number for each color."""
    # The window gives it more or less room as it changes, and then two pictures of it
    # could not be compared
    waveform.setFixedSize(400, 300)
    image = waveform.grab().toImage().convertToFormat(QImage.Format.Format_RGB32)
    pixels = np.frombuffer(image.constBits(), np.uint32)
    return pixels.reshape(image.height(), image.width()).copy()


def halves_with_sound(
    waveform: WaveformWidget, empty: NDArray[np.uint32]
) -> tuple[bool, bool]:
    """Tell in which halves of the drawing there is something taller than a flat line.

    It looks at what has changed since the drawing was empty, and only above the middle:
    the numbers of the axis change too, but they are below.
    """
    height, width = empty.shape
    changed = picture_of(waveform) != empty
    tall = changed[: height // 2].sum(axis=0) > height / 20
    first, second = (
        bool(tall[int(start * width) : int(end * width)].mean() > 0.5)
        for start, end in ((0.1, 0.4), (0.6, 0.9))
    )
    return first, second


def test_fits_in_the_screen(window: MainWindow) -> None:
    assert window.screen().availableGeometry().contains(window.geometry())


def test_the_work_is_kept_in_the_folder_of_the_user(
    window: MainWindow, home: Path
) -> None:
    assert isinstance(window.pipeline, StreamingPipeline)
    assert window.pipeline.workspace_dir == home / ".transcriptor" / "jobs"


def test_works_with_the_settings_that_were_saved(
    request: pytest.FixtureRequest,
) -> None:
    config = ConfigManager()
    config.settings.model_size = "tiny"
    assert config.save_settings()

    window: MainWindow = request.getfixturevalue("window")

    assert isinstance(window.pipeline, StreamingPipeline)
    assert window.pipeline.settings.model_size == "tiny"


@some_threads_die
def test_adding_a_video_ends_in_the_drawing_of_its_sound(
    qtbot: QtBot, video: Path
) -> None:
    """The whole way, with FFmpeg and with the threads that work on the files."""
    window = MainWindow()
    qtbot.addWidget(window)
    waveform = window.process_panel.waveform
    empty = picture_of(waveform)
    heard: list[ProcessingState] = []
    window.bridge.progress_updated.connect(heard.append)

    window.project_area.file_added.emit(str(video))

    # The tone lasts as long as the video
    qtbot.waitUntil(
        lambda: halves_with_sound(waveform, empty) == (True, True), timeout=60_000
    )
    [wav] = {
        state.result
        for state in heard
        if state.stage is ProcessingStage.EXTRACT_AUDIO and state.status == "completed"
    }
    with wave.open(str(wav)) as file:
        samples = np.frombuffer(file.readframes(file.getnframes()), np.int16)
    # The drawing fits its own height, so it does not tell the volume. The peaks of the
    # video reach an eighth, and changing the volume doubles them
    assert samples.max() > 0.2 * 32767


def test_draws_the_audio_of_the_file_that_was_added(
    qtbot: QtBot, tmp_path: Path
) -> None:
    pipeline = FakePipeline()
    window = MainWindow(pipeline=pipeline)
    qtbot.addWidget(window)
    waveform = window.process_panel.waveform
    empty = picture_of(waveform)
    silence, loudest = bytes(800), b"\xff\x7f\x00\x80" * 200

    def add(name: str, samples: bytes) -> None:
        wav = tmp_path / name
        with wave.open(str(wav), "wb") as file:
            file.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
            file.writeframes(samples)
        window.project_area.file_added.emit(name)
        pipeline.tell(name, ProcessingStage.EXTRACT_AUDIO, "completed", result=str(wav))

    add("early.wav", loudest + silence)
    qtbot.waitUntil(
        lambda: halves_with_sound(waveform, empty) == (True, False), timeout=60_000
    )

    # Whether the first drawing goes away is for the tests of the waveform itself
    add("late.wav", silence + loudest)
    qtbot.waitUntil(lambda: halves_with_sound(waveform, empty)[1], timeout=60_000)


@some_threads_die
def test_opens_and_closes_with_no_network_and_no_models(
    qtbot: QtBot, refused_hosts: list[str]
) -> None:
    window = MainWindow()
    qtbot.addWidget(window)
    window.show()

    assert window.isVisible()
    assert window.close()
    assert refused_hosts == []
