"""A voice made of sine waves, so that no test needs the recording of a person."""

import wave
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

RATE = 16000
# The three resonances of the mouth, in Hz, that tell each vowel from the others
VOWELS = {
    "a": (730, 1090, 2440),
    "e": (530, 1840, 2480),
    "i": (270, 2290, 3010),
    "o": (570, 840, 2410),
    "u": (300, 870, 2240),
}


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
    """Write the mono WAV of 16 kHz and 16 bits that the extraction would leave."""
    with wave.open(str(path), "wb") as file:
        file.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
        file.writeframes((samples * 32767).astype("<i2").tobytes())
    return str(path)
