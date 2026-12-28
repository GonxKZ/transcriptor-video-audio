"""The FFmpeg commands that prepare the audio."""

from pathlib import Path

import pytest

from transcriptor.audio.preprocessor import AudioPreprocessor


def test_creates_the_folder_where_it_writes(tmp_path: Path) -> None:
    folder = tmp_path / "jobs" / "temp"

    AudioPreprocessor(str(folder))

    assert folder.is_dir()


@pytest.mark.usefixtures("complaint_in_latin_1")
@pytest.mark.parametrize(
    "step", ["extract_audio", "normalize_loudness", "apply_noise_suppression"]
)
def test_a_complaint_that_is_not_utf_8_is_a_failure_like_any_other(
    step: str, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    recording = tmp_path / "interview.wav"
    recording.touch()

    assert getattr(AudioPreprocessor(str(tmp_path)), step)(str(recording)) is None
    assert "title: Declaraci\N{REPLACEMENT CHARACTER}n" in caplog.text
