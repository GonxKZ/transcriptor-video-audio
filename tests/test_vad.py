"""Finding where somebody speaks in a recording."""

from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np
import pytest

from .fakes.voice import RATE, save, spoken_vowels

if TYPE_CHECKING:
    from transcriptor.audio.vad import SileroVAD


@pytest.fixture
def detector() -> "SileroVAD":
    pytest.importorskip("silero_vad")
    from transcriptor.audio.vad import SileroVAD

    return SileroVAD()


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
