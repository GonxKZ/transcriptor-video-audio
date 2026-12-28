"""Finding where somebody speaks in a recording."""

import wave
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np
import pytest
from numpy.typing import NDArray

if TYPE_CHECKING:
    from transcriptor.audio.vad import SileroVAD

RATE = 16000
# The three resonances of the mouth, in Hz, that tell each vowel from the others
VOWELS = {
    "a": (730, 1090, 2440),
    "e": (530, 1840, 2480),
    "i": (270, 2290, 3010),
    "o": (570, 840, 2410),
    "u": (300, 870, 2240),
}


@pytest.fixture
def detector() -> "SileroVAD":
    pytest.importorskip("silero_vad")
    from transcriptor.audio.vad import SileroVAD

    return SileroVAD()


def spoken_vowels() -> NDArray[np.float64]:
    """Say "a, e, i, o, u" in one second, with a voice of 120 Hz."""
    time = np.arange(RATE // 5) / RATE
    harmonics = 120 * np.arange(1, 33)[:, None]
    voices = np.sin(2 * np.pi * harmonics * time)
    fade = np.sqrt(np.sin(np.pi * time / time[-1]).clip(0))
    vowels: list[NDArray[np.float64]] = []
    for resonances in VOWELS.values():
        distance = (harmonics[:, None] - np.array(resonances)[:, None]) / 100
        loudness = (1 / (1 + distance**2)).sum(axis=1)
        vowels.append(fade * (loudness * voices).sum(axis=0))
    speech = np.concatenate(vowels)
    return 0.5 * speech / np.abs(speech).max()


def save(path: Path, samples: NDArray[np.float64]) -> str:
    with wave.open(str(path), "wb") as file:
        file.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
        file.writeframes((samples * 32767).astype("<i2").tobytes())
    return str(path)


def test_finds_the_voice_between_two_silences(
    detector: "SileroVAD", tmp_path: Path
) -> None:
    silence = np.zeros(RATE)
    recording = np.concatenate([silence, spoken_vowels(), silence])

    speech = detector.detect_speech(save(tmp_path / "vowels.wav", recording))

    assert speech == [
        {"start": pytest.approx(1.0, abs=0.1), "end": pytest.approx(2.0, abs=0.1)}
    ]


def test_finds_nothing_in_silence(detector: "SileroVAD", tmp_path: Path) -> None:
    """An empty list: None would mean that the detector has failed."""
    silence = np.zeros(2 * RATE)

    assert detector.detect_speech(save(tmp_path / "silence.wav", silence)) == []
