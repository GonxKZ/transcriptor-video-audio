"""The transcript that the editor corrects and the exporters write. It needs no Qt."""

from bisect import bisect_left
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from difflib import SequenceMatcher
from itertools import accumulate, pairwise
from operator import eq
from pathlib import Path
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
    what ``dataclasses.replace`` returns. The words can stay as they were, because
    ``find_words`` pairs them with the new text.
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


def find_words(words: Sequence[str], text: str) -> Iterator[tuple[slice, slice]]:
    """Pair the words of a phrase with the parts of its text, even after a correction.

    The words that are still there keep their place, and what is written in place of
    others is theirs. Several words share a part if it is not clear where one ends.
    What has been added is in no part, and what has been removed has none.
    """
    said = ["".join(_plain(word).split()) for word in words]
    written = _plain(text).split()
    matcher = SequenceMatcher(None, said, written, autojunk=False)
    runs = [run[1:] for run in matcher.get_opcodes()]
    same = sum(block.size for block in matcher.get_matching_blocks())
    if len(said) == len(written) and sum(map(eq, said, written)) >= same:
        runs = [(0, len(said), 0, len(said))]  # "no, no, no" can be paired in more ways

    # Where each word begins, counted in words and in letters of the text
    edges: list[tuple[int, int]] = []
    spaces = [0, *accumulate(map(len, written))]
    for first, last, start, end in runs:
        for word, place in _find_edges(said[first:last], written[start:end]):
            edges.append((first + word, spaces[start] + place))
    edges.append((len(said), spaces[-1]))
    # A full stop is not written in place of a word: it goes with what is before it
    new = "".join(written)
    for n in reversed(range(len(edges) - 1)):
        (first, start), (last, end) = edges[n : n + 2]
        if _has_letters("".join(said[first:last])) and not _has_letters(new[start:end]):
            edges[n] = (first, end)

    letters = [place for place, letter in enumerate(text) if not letter.isspace()]
    for (first, start), (last, end) in pairwise(edges):
        if first < last and start < end:
            yield slice(first, last), slice(letters[start], letters[end - 1] + 1)


def _find_edges(said: list[str], written: list[str]) -> Iterator[tuple[int, int]]:
    """Say after how many letters of the text each word begins, if it can be known.

    If something has been added before a word, it has two places: where the word before
    it ends, and where it begins.
    """
    spaces = [0, *accumulate(map(len, written))]
    if len(said) == len(written):
        yield from enumerate(spaces[:-1])  # one by one
        return
    yield 0, 0
    # There are more words than before, or fewer, or the language does not separate
    # them, so the letters that are still there have to say it
    old, new = "".join(said), "".join(written)
    blocks = SequenceMatcher(None, old, new, autojunk=False).get_matching_blocks()
    same = [(one + n, other + n) for one, other, size in blocks for n in range(size)]
    if 3 * len(same) < len(new):
        return  # it is another text, and some letters are the same by chance
    same = [(-1, -1), *same, (len(old), len(new))]
    for word, edge in enumerate(accumulate(map(len, said[:-1])), 1):
        # After the last letter before it that is still there, but not after the next
        number = bisect_left(same, (edge, 0))
        (before, left), (after, right) = same[number - 1], same[number]
        room = range(left + 1, right + 1)
        places = [space for space in spaces[1:-1] if space in room]
        around = new[max(left, 0) : right + 1]
        if not places and (len(room) == 1 or _can_go_together(around)):
            places += [left + 1] if before == edge - 1 else []
            places += [right] if after == edge else []
        if not places:  # one of the two is gone
            places += [end for end in (0, len(new)) if end in room]
        yield from ((word, place) for place in places)


def _can_go_together(letters: str) -> bool:
    """Say if a word can begin here without a space, as in Chinese or in Japanese.

    The languages that have capitals always separate their words.
    """
    return any(letter.isalpha() and letter.upper() == letter for letter in letters)


def _has_letters(text: str) -> bool:
    return any(map(str.isalnum, text))


def _plain(text: str) -> str:
    """Leave out the capitals, and nothing else: in lower case, "İ" has two letters."""
    return "".join(letter.lower()[0] for letter in text)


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
    for time in (start, end):
        if not _is_number(time):
            raise ValueError(f'"{_shorten(text)}" has an impossible time: {time}')
    if end < start:
        name = _shorten(text)
        raise ValueError(f'"{name}" ends at {end} s, before it starts at {start} s')


def _shorten(text: str) -> str:
    """Leave the first letters. Not whole words: some languages do not separate them."""
    text = " ".join(text.split())
    return text if len(text) <= 40 else f"{text[:39].rstrip()}…"


def _is_number(value: object) -> bool:
    return isinstance(value, int | float) and 0 <= value < LIMIT
