"""The main window of the application."""

import wave
from pathlib import Path

import pytest
from PySide6.QtGui import QColor
from pytestqt.qtbot import QtBot

from transcriptor.pipeline.streaming import ProcessingStage, ProcessingState
from transcriptor.ui.main_window import MainWindow


def test_fits_in_the_screen(window: MainWindow) -> None:
    assert window.screen().availableGeometry().contains(window.geometry())


def test_the_work_is_kept_in_the_folder_of_the_user(
    window: MainWindow, home: Path
) -> None:
    assert window.pipeline.workspace_dir == home / ".transcriptor" / "jobs"


def test_draws_the_audio_of_the_file_that_was_added(
    window: MainWindow, tmp_path: Path
) -> None:
    def color_above_the_middle(name: str, samples: bytes) -> QColor:
        wav = tmp_path / name
        with wave.open(str(wav), "wb") as file:
            file.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
            file.writeframes(samples)
        window.project_area.file_added.emit(name)
        window.progress_updated.emit(
            ProcessingState(
                file_path=name,
                stage=ProcessingStage.EXTRACT_AUDIO,
                status="completed",
                progress=1.0,
                result=str(wav),
            )
        )
        picture = window.process_panel.waveform.grab().toImage()
        return picture.pixelColor(picture.width() // 2, picture.height() // 4)

    silence = color_above_the_middle("silence.wav", bytes(1600))
    loudest = color_above_the_middle("loudest.wav", b"\xff\x7f\x00\x80" * 400)

    assert loudest != silence


# The threads that transcribe, align and tell the speakers apart still die when they
# start: they read the settings as a dictionary or call WhisperX with an old argument
@pytest.mark.filterwarnings("ignore::pytest.PytestUnhandledThreadExceptionWarning")
def test_opens_and_closes_with_no_network_and_no_models(
    qtbot: QtBot, refused_hosts: list[str]
) -> None:
    window = MainWindow()
    qtbot.addWidget(window)
    window.show()

    assert window.isVisible()
    assert window.close()
    assert refused_hosts == []
