"""What the application needs from faster-whisper, checked without any model."""

import wave
from pathlib import Path

import numpy as np
from faster_whisper import decode_audio


def test_faster_whisper_can_read_a_wav(tmp_path: Path) -> None:
    """With PyAV 19 installed, faster-whisper 1.2.1 cannot open any file."""
    tone = 0.5 * np.sin(2 * np.pi * 440 * np.arange(16000) / 16000)
    path = tmp_path / "tone.wav"
    with wave.open(str(path), "wb") as file:
        file.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
        file.writeframes((tone * 32767).astype("<i2").tobytes())

    samples = decode_audio(str(path))

    np.testing.assert_allclose(samples, tone, atol=0.001)
