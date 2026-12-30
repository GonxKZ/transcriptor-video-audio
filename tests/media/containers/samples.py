"""The whistle that the files of this folder hold, and how the tests make other files.

Every instant of the whistle sounds different, so comparing it with what comes out of a
file tells at what second it starts.
"""

import wave
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import Any

import av
import numpy as np
from av.stream import Disposition
from numpy.typing import NDArray

FOLDER = Path(__file__).parent
# The WAV that comes out of the extraction, in samples per second
RATE = 16000

type Samples = NDArray[np.float32]


def whistle(seconds: float = 2.0, rate: int = RATE) -> Samples:
    """Rise from 300 to 3000 Hz, at a quarter of the scale."""
    time = np.arange(round(seconds * rate)) / rate
    turns = 300 * time + (3000 - 300) / (2 * seconds) * time**2
    return (0.25 * np.sin(2 * np.pi * turns)).astype(np.float32)


def falling_whistle(seconds: float = 2.0, rate: int = RATE) -> Samples:
    """The same whistle played backwards, to tell two sounds of a file apart."""
    return whistle(seconds, rate)[::-1].copy()


@dataclass(frozen=True)
class Track:
    """The sounds of a track, each with the second at which it starts."""

    sounds: Sequence[tuple[float, Samples]]
    codec: str = "pcm_s16le"
    rate: int = RATE
    bit_rate: int = 64000
    layout: str = "mono"
    language: str = ""
    title: str = ""
    default: bool = False


def create(path: Path, **options: str) -> Any:
    """Open a file to write in it. PyAV does not publish all the types of that part."""
    return av.open(path, "w", options=options)


def _packets(stream: Any, sounds: Sequence[tuple[float, Samples]]) -> Iterator[Any]:
    stream.codec_context.open(strict=False)
    size = stream.frame_size or 1024
    for start, samples in sounds:
        whole = np.pad(samples, (0, -len(samples) % size))
        convert = av.AudioResampler(stream.format, stream.layout, stream.rate)
        for first in range(0, len(whole), size):
            piece = whole[None, first : first + size].copy()
            frame = av.AudioFrame.from_ndarray(piece, "flt", "mono")
            frame.sample_rate = stream.rate
            frame.time_base = Fraction(1, stream.rate)
            frame.pts = round(start * stream.rate) + first
            for ready in convert.resample(frame):
                yield from stream.encode(ready)
    yield from stream.encode(None)


def write(
    path: Path,
    *tracks: Track,
    video: float = 0,
    options: dict[str, str] | None = None,
) -> Path:
    """Write the tracks in a file, with that many seconds of a black video."""
    codec = {".webm": "libvpx", ".flv": "flv"}.get(path.suffix, "mpeg4")
    # All the video is written before the audio, but in the file they go side by side
    options = {"max_interleave_delta": "0"} | (options or {})
    with create(path, **options) as file:
        picture = file.add_stream(codec, rate=10) if video else None
        streams: list[Any] = []
        for track in tracks:
            stream = file.add_stream(
                track.codec,
                rate=track.rate,
                options={"strict": "experimental"},
                layout=track.layout,
                bit_rate=track.bit_rate,
            )
            stream.time_base = Fraction(1, track.rate)
            stream.metadata.update({"language": track.language, "title": track.title})
            if track.default:
                stream.disposition = Disposition.default
            streams.append(stream)
        if picture:
            picture.width, picture.height, picture.pix_fmt = 64, 48, "yuv420p"
            black = np.zeros((48, 64, 3), np.uint8)
            for number in range(round(video * 10)):
                frame = av.VideoFrame.from_ndarray(black)
                frame.pts, frame.time_base = number, Fraction(1, 10)
                file.mux(picture.encode(frame))
            file.mux(picture.encode(None))
        for stream, track in zip(streams, tracks, strict=True):
            for packet in _packets(stream, track.sounds):
                file.mux(packet)
    return path


def write_wav(
    path: Path, channels: NDArray[np.floating[Any]], rate: int = RATE
) -> Path:
    """Write one column for each microphone, without saying where each one was."""
    with wave.open(str(path), "wb") as file:
        file.setparams((channels.shape[1], 2, rate, 0, "NONE", "not compressed"))
        file.writeframes((channels * 32767).astype("<i2").tobytes())
    return path


def read(path: Path) -> Samples:
    """Read the only kind of WAV that the extraction may leave."""
    with wave.open(str(path)) as file:
        assert file.getparams()[:3] == (1, 2, RATE)
        samples = np.frombuffer(file.readframes(file.getnframes()), "<i2")
    return (samples / 32768).astype(np.float32)


def find(sound: Samples, recording: Samples) -> float:
    """Tell at what second a sound starts; before zero if its beginning is missing."""
    before = np.pad(recording, (len(sound), 0))
    size = len(before) + len(sound)
    likeness = np.fft.irfft(
        np.fft.rfft(before, size) * np.fft.rfft(sound, size).conj(), size
    )
    first = int(likeness[: len(before)].argmax())
    there = before[first : first + len(sound)]
    alike = there @ sound[: len(there)] / np.linalg.norm(there) / np.linalg.norm(sound)
    assert alike > 0.8, f"The sound is not in the recording (likeness {alike:.2f})"
    return first / RATE - len(sound) / RATE
