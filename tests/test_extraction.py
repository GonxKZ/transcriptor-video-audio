"""Turning any audio or video file into the WAV that the pipeline reads."""

import shutil
import wave

import numpy as np
import pytest

from transcriptor.audio.extraction import (
    ExtractionCancelled,
    ExtractionError,
    extract_audio,
)
from transcriptor.audio.preprocessor import AudioPreprocessor

needs_ffmpeg = pytest.mark.skipif(
    not (shutil.which("ffmpeg") and shutil.which("ffprobe")),
    reason="FFmpeg is not installed",
)


@pytest.fixture
def stereo_file(tmp_path):
    """Two seconds of a 440 Hz tone, in stereo and at 44.1 kHz."""
    tone = 0.1 * np.sin(2 * np.pi * 440 * np.arange(2 * 44100) / 44100)
    path = tmp_path / "grabación.wav"
    with wave.open(str(path), "wb") as file:
        file.setparams((2, 2, 44100, 0, "NONE", "not compressed"))
        file.writeframes((tone.repeat(2) * 32767).astype("<i2").tobytes())
    return path


@needs_ffmpeg
@pytest.mark.parametrize("normalize", [False, True])
def test_writes_a_mono_wav_of_16_khz_and_nothing_else(tmp_path, stereo_file, normalize):
    target = tmp_path / "work" / "audio.wav"
    progress = []

    audio = extract_audio(
        stereo_file, target, normalize=normalize, on_progress=progress.append
    )

    with wave.open(str(target)) as file:
        assert file.getparams()[:3] == (1, 2, 16000)
        samples = np.frombuffer(file.readframes(file.getnframes()), "<i2")
    assert audio.path == target
    assert audio.duration == pytest.approx(2.0, abs=0.05)
    assert audio.warnings == ()
    assert progress == [1.0]
    assert [file.name for file in target.parent.iterdir()] == ["audio.wav"]
    # The tone peaks at a tenth of the scale, and normalizing brings it closer
    assert (np.abs(samples).max() > 5000) == normalize


@needs_ffmpeg
def test_a_failed_normalization_is_told_and_keeps_the_audio(
    monkeypatch, tmp_path, stereo_file
):
    monkeypatch.setattr(AudioPreprocessor, "normalize_loudness", lambda *_: None)

    audio = extract_audio(stereo_file, tmp_path / "audio.wav", normalize=True)

    assert audio.duration == pytest.approx(2.0, abs=0.05)
    assert audio.warnings == ("The volume could not be normalized",)


def test_a_file_that_cannot_be_read_leaves_nothing_behind(tmp_path):
    target = tmp_path / "work" / "audio.wav"

    with pytest.raises(ExtractionError, match="^Audio extraction failed$"):
        extract_audio(tmp_path / "missing.mp4", target)

    assert list(target.parent.iterdir()) == []


def test_a_folder_that_cannot_be_written_is_an_extraction_error(tmp_path, stereo_file):
    (tmp_path / "file").touch()

    with pytest.raises(ExtractionError, match="^Audio extraction failed$"):
        extract_audio(stereo_file, tmp_path / "file" / "audio.wav")


def test_a_cancelled_extraction_writes_nothing(tmp_path, stereo_file):
    target = tmp_path / "work" / "audio.wav"

    with pytest.raises(ExtractionCancelled):
        extract_audio(stereo_file, target, cancelled=lambda: True)

    assert not target.exists()
