"""The transcript that the editor corrects and the exporters write. It needs no Qt."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from textwrap import shorten
from typing import Any, Self

# In seconds, about thirty years. No recording gets there, and infinity does not pass
LIMIT = 1e9


@dataclass(frozen=True)
class Word:
    """A word, with its punctuation and without spaces around it. Times in seconds."""

    text: str
    start: float
    end: float
    score: float | None = None  # how sure the engine is, from 0 to 1, if it says so
    speaker: str | None = None

    def __post_init__(self) -> None:
        _check_times(self.text, self.start, self.end)
        if self.score is not None and not _is_number(self.score):
            raise ValueError(f"Not a score: {self.score!r}")


@dataclass(frozen=True)
class Segment:
    """A phrase. What counts is its text: the words only say when each part is heard.

    It cannot change, so its times are always valid. To correct one, put in its place
    what ``dataclasses.replace`` returns.
    """

    start: float
    end: float
    text: str
    words: tuple[Word, ...] = ()
    speaker: str | None = None

    def __post_init__(self) -> None:
        _check_times(self.text, self.start, self.end)


@dataclass
class Transcript:
    """The phrases of a recording, and where they come from."""

    segments: list[Segment]
    language: str | None = None
    model: str | None = None
    source: Path | None = None  # the file that was transcribed

    @classmethod
    def from_segments(
        cls,
        segments: Iterable[Mapping[str, Any]],
        *,
        language: str | None = None,
        model: str | None = None,
        source: str | Path | None = None,
    ) -> Self:
        """Read the list that the pipeline gives, whatever other keys it has."""
        return cls(
            [_read_segment(segment) for segment in segments],
            language,
            model,
            None if source is None else Path(source),
        )

    def to_segments(self) -> list[dict[str, Any]]:
        """Return the list of the pipeline, without the keys that have no value."""
        return [
            _known(
                start=segment.start,
                end=segment.end,
                text=segment.text,
                words=[
                    _known(
                        word=word.text,
                        start=word.start,
                        end=word.end,
                        score=word.score,
                        speaker=word.speaker,
                    )
                    for word in segment.words
                ],
                speaker=segment.speaker,
            )
            for segment in self.segments
        ]


def _read_segment(segment: Mapping[str, Any]) -> Segment:
    return Segment(
        segment["start"],
        segment["end"],
        _text(segment["text"]),
        tuple(_read_word(word) for word in segment.get("words") or ()),
        _name(segment.get("speaker")),
    )


def _read_word(word: Mapping[str, Any]) -> Word:
    return Word(
        _text(word["word"]),
        word["start"],
        word["end"],
        word.get("score"),
        _name(word.get("speaker")),
    )


def _name(value: object) -> str | None:
    return None if value is None else _text(value)


def _text(value: object) -> str:
    if not isinstance(value, str):
        raise ValueError(f"Not a text: {value!r}")
    return value


def _known(**fields: Any) -> dict[str, Any]:
    return {key: value for key, value in fields.items() if value is not None}


def _check_times(text: str, start: float, end: float) -> None:
    """Refuse impossible times. The message is for the user."""
    name = shorten(text, 40, placeholder="…")
    for time in (start, end):
        if not _is_number(time):
            raise ValueError(f'"{name}" has an impossible time: {time}')
    if end < start:
        raise ValueError(f'"{name}" ends at {end} s, before it starts at {start} s')


def _is_number(value: object) -> bool:
    return isinstance(value, int | float) and 0 <= value < LIMIT
