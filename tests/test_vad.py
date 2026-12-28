"""Finding where somebody speaks in a recording."""

import wave

import numpy as np
import pytest

# torchaudio announces what 2.9 will change, but whisperx keeps it in 2.8
pytestmark = pytest.mark.filterwarnings("ignore:In 2.9, this function:UserWarning")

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
def detector(empty_home, no_network):
    pytest.importorskip("silero_vad")
    from transcriptor.audio.vad import SileroVAD

    return SileroVAD()


def spoken_vowels():
    """Say "a, e, i, o, u" in one second, with a voice of 120 Hz."""
    time = np.arange(RATE // 5) / RATE
    harmonics = 120 * np.arange(1, 33)[:, None]
    voices = np.sin(2 * np.pi * harmonics * time)
    vowels = [
        sum(1 / (1 + ((harmonics - peak) / 100) ** 2) for peak in peaks) * voices
        for peaks in VOWELS.values()
    ]
    fade = np.sqrt(np.sin(np.pi * time / time[-1]).clip(0))
    speech = np.concatenate([fade * vowel.sum(axis=0) for vowel in vowels])
    return 0.5 * speech / np.abs(speech).max()


def save(path, samples):
    with wave.open(str(path), "wb") as file:
        file.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
        file.writeframes((samples * 32767).astype("<i2").tobytes())
    return str(path)


def test_finds_the_voice_between_two_silences(detector, tmp_path):
    silence = np.zeros(RATE)
    recording = np.concatenate([silence, spoken_vowels(), silence])

    speech = detector.detect_speech(save(tmp_path / "vowels.wav", recording))

    assert speech == [
        {
            "start": pytest.approx(1.0, abs=0.1),
            "end": pytest.approx(2.0, abs=0.1),
        }
    ]


def test_finds_nothing_in_silence(detector, tmp_path):
    """An empty list: None would mean that the detector has failed."""
    silence = np.zeros(2 * RATE)

    assert detector.detect_speech(save(tmp_path / "silence.wav", silence)) == []
