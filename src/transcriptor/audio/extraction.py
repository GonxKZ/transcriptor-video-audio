"""Turn an audio or video file into the WAV that the rest of the pipeline reads."""

import os
import tempfile
import wave
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from .preprocessor import AudioPreprocessor

# The files that the application offers to open
MEDIA_EXTENSIONS = (
    ".mp3",
    ".wav",
    ".mp4",
    ".mov",
    ".avi",
    ".mkv",
    ".flac",
    ".m4a",
    ".aac",
    ".ogg",
    ".wma",
    ".flv",
    ".webm",
)


class ExtractionError(Exception):
    """The audio could not be extracted. The message is for the user."""


class ExtractionCancelled(Exception):
    """Whoever asked for the audio does not want it any more."""


@dataclass(frozen=True)
class ExtractedAudio:
    """A mono WAV of 16 kHz and 16 bits, with its length in seconds."""

    path: Path
    duration: float
    warnings: tuple[str, ...] = ()


def extract_audio(
    source: str | Path,
    target: str | Path,
    *,
    normalize: bool = False,
    cancelled: Callable[[], bool] = lambda: False,
    on_progress: Callable[[float], None] | None = None,
) -> ExtractedAudio:
    """Write the audio of ``source`` to ``target``, which only appears when complete.

    FFmpeg does the work in one go: ``cancelled`` is asked before and after it, and
    ``on_progress`` gets a single 1.0 at the end.
    """
    target = Path(target)
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=target.parent) as folder:
            if cancelled():
                raise ExtractionCancelled
            written = AudioPreprocessor(folder).process_audio_pipeline(
                str(source), normalize=normalize, output_filename="audio"
            )
            if written is None:
                raise ExtractionError("Audio extraction failed")
            if cancelled():
                raise ExtractionCancelled
            os.replace(written, target)
        with wave.open(str(target)) as audio:
            duration = audio.getnframes() / audio.getframerate()
    except OSError as error:
        raise ExtractionError("Audio extraction failed") from error

    if on_progress:
        on_progress(1.0)
    # When it cannot change the volume, the preprocessor returns the file it had
    same_volume = normalize and Path(written).name == "audio.wav"
    return ExtractedAudio(
        path=target,
        duration=duration,
        warnings=("The volume could not be normalized",) if same_volume else (),
    )
