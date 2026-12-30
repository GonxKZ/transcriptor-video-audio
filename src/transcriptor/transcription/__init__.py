"""Speech recognition, word times and speakers.

This module says what the pipeline expects from an engine. The tests put another in the
place of the real one, with the same members.
"""

from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import NotRequired, Protocol, TypedDict

# Tells the user what is happening and how much of it is done, from 0 to 1
type Report = Callable[[str, float], None]


class Word(TypedDict):
    """A word of a sentence, without spaces around it. Times are in seconds."""

    word: str
    start: float
    end: float
    score: NotRequired[float]


class Sentence(TypedDict):
    """A piece of the transcription. Times count from the start of the file."""

    start: float
    end: float
    text: str
    words: list[Word]


@dataclass(frozen=True)
class Transcription:
    """What an engine finds in a file. The sentences come out as they are recognized."""

    language: str | None  # None if there is no speech to recognize it from
    duration: float
    segments: Iterator[Sentence]


class Engine(Protocol):
    """A model in memory, on the graphics card or on the processor."""

    model: str
    device: str
    warnings: list[str]

    def transcribe(
        self,
        path: Path,
        *,
        language: str | None = None,
        beam_size: int = 5,
        start_at: float = 0.0,
    ) -> Transcription:
        """Transcribe a WAV from a given second onwards."""
        ...


class EngineError(Exception):
    """The engine cannot do its work. The message is for the user."""
