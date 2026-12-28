"""The FFmpeg commands that prepare the audio."""

from pathlib import Path

from transcriptor.audio.preprocessor import AudioPreprocessor


def test_creates_the_folder_where_it_writes(tmp_path: Path) -> None:
    folder = tmp_path / "jobs" / "temp"

    AudioPreprocessor(str(folder))

    assert folder.is_dir()
