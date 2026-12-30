"""The outline of a recording, compared with all of its samples."""

import os
import sys
import wave
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf
from numpy.typing import NDArray

from transcriptor.audio.peaks import (
    BLOCK_SAMPLES,
    MOST_STRETCHES,
    Peaks,
    PeaksError,
    read_peaks,
)

RATE = 16000
FULL_SCALE = 2**15


def noise(length: int, channels: int = 1) -> NDArray[np.int16]:
    """Samples of 16 bits that use the whole scale, one row for each instant."""
    rng = np.random.default_rng(length)
    return rng.integers(-FULL_SCALE, FULL_SCALE, (length, channels), dtype=np.int16)


def save(path: Path, samples: NDArray[np.int16]) -> Path:
    with wave.open(str(path), "wb") as file:
        file.setparams((samples.shape[1], 2, RATE, 0, "NONE", "not compressed"))
        file.writeframes(samples.astype("<i2").tobytes())
    return path


@pytest.mark.parametrize(
    ("length", "channels"),
    [
        (1, 1),
        (BLOCK_SAMPLES - 1, 1),
        (BLOCK_SAMPLES, 1),
        (BLOCK_SAMPLES + 1, 1),
        (3 * BLOCK_SAMPLES + 7, 1),
        (BLOCK_SAMPLES + 1, 2),
    ],
)
def test_tells_the_lowest_and_highest_sample_of_each_stretch(
    tmp_path: Path, length: int, channels: int
) -> None:
    samples = noise(length, channels)

    peaks = read_peaks(save(tmp_path / "audio.wav", samples))

    assert peaks is not None
    assert peaks.duration == length / RATE
    size = round(peaks.stretch * RATE)
    # The last stretch may be shorter: repeating its last sample changes neither end
    padding = ((0, -length % size), (0, 0))
    stretches = np.pad(samples, padding, mode="edge").reshape(-1, size * channels)
    assert len(stretches) <= MOST_STRETCHES
    np.testing.assert_array_equal(peaks.lowest * FULL_SCALE, stretches.min(axis=1))
    np.testing.assert_array_equal(peaks.highest * FULL_SCALE, stretches.max(axis=1))


def test_an_empty_recording_has_no_stretches(tmp_path: Path) -> None:
    peaks = read_peaks(save(tmp_path / "audio.wav", noise(0)))

    assert peaks is not None
    assert peaks.duration == 0
    assert peaks.lowest.size == peaks.highest.size == 0


@pytest.mark.parametrize("extension", ["wav", "mp3"])
def test_a_recording_that_was_cut_short_ends_where_its_sound_does(
    tmp_path: Path, extension: str
) -> None:
    """Its header still promises ten seconds, and libsndfile believes the MP3."""
    whole = tmp_path / f"whole.{extension}"
    sf.write(whole, noise(10 * RATE), RATE)
    cut = tmp_path / f"cut.{extension}"
    cut.write_bytes(whole.read_bytes()[: whole.stat().st_size // 2])

    peaks = read_peaks(cut)

    assert peaks is not None
    assert peaks.duration == pytest.approx(5, abs=0.2)
    assert peaks.lowest.size == peaks.highest.size == round(peaks.duration * RATE)


def test_stops_reading_when_nobody_wants_it_any_more(tmp_path: Path) -> None:
    path = save(tmp_path / "audio.wav", noise(4 * BLOCK_SAMPLES))
    answers = iter([False, True])

    assert read_peaks(path, cancelled=lambda: next(answers)) is None


@pytest.mark.parametrize(
    ("content", "reason"),
    [(None, "missing"), (b"", "not audio"), (b"plain text" * 100, "not audio")],
)
def test_tells_why_a_file_has_no_outline(
    tmp_path: Path, content: bytes | None, reason: str
) -> None:
    path = tmp_path / "interview.wav"
    if content is not None:
        path.write_bytes(content)

    with pytest.raises(PeaksError, match=rf"interview\.wav.* {reason}"):
        read_peaks(path)


@pytest.mark.skipif(sys.platform != "linux", reason="Only Linux has such names")
def test_reads_a_file_whose_name_is_not_text(tmp_path: Path) -> None:
    """It may come from an old disk, with the accents of another time."""
    path = save(tmp_path / os.fsdecode(b"entrevista-mam\xe1.wav"), noise(RATE))

    peaks = read_peaks(path)

    assert peaks is not None
    assert peaks.duration == 1


def test_a_broken_sample_is_drawn_as_silence(tmp_path: Path) -> None:
    """Only a file of decimals can have one, and Qt cannot draw something endless."""
    path = tmp_path / "audio.wav"
    samples = np.array([0.5, np.nan, np.inf, -np.inf], dtype=np.float32)
    sf.write(path, samples, RATE, subtype="FLOAT")

    peaks = read_peaks(path)

    assert peaks is not None
    assert peaks.lowest.tolist() == peaks.highest.tolist() == [0.5, 0, 1, -1]


@pytest.mark.parametrize("columns", [1, 7, 100])
@pytest.mark.parametrize("spike", [0, 1, 57, 99])
def test_a_spike_shows_in_the_column_of_its_moment(spike: int, columns: int) -> None:
    level = np.zeros(100, dtype=np.float32)
    level[spike] = 1
    peaks = Peaks(lowest=-level, highest=level, stretch=0.5, duration=50)
    edges = np.linspace(0, 50, columns + 1)

    lowest, highest = peaks.between(edges)

    assert lowest.size == highest.size == columns
    (column,) = np.flatnonzero(highest)
    assert edges[column] < (spike + 1) * 0.5
    assert spike * 0.5 <= edges[column + 1]
    np.testing.assert_array_equal(lowest, -highest)


@pytest.mark.parametrize(
    ("edges", "levels"),
    [
        ([1, 1.5, 2, 2.5, 3], [2, 2, 3, 3]),
        # The view ends before the recording
        ([0, 1, 2], [1, 2]),
        # The first and the last pixel may be, almost whole, out of it
        ([-2.5, 0], [1]),
        ([4, 6.5], [4]),
    ],
)
def test_a_column_tells_only_the_stretches_that_it_touches(
    edges: list[float], levels: list[float]
) -> None:
    level = np.array([1, 2, 3, 4], dtype=np.float32)
    peaks = Peaks(lowest=-level, highest=level, stretch=1, duration=4)

    lowest, highest = peaks.between(np.array(edges))

    assert highest.tolist() == levels
    assert (-lowest).tolist() == levels
