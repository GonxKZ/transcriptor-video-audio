"""Cut a transcript into subtitles that can be read and that follow the voice."""

import math
import re
import unicodedata
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, replace
from itertools import accumulate, pairwise, zip_longest

from transcriptor.export.text import milliseconds, one_line, visible
from transcriptor.transcript import Segment, find_words

WIDTH = 42  # characters in a line, and there are two lines at most

# Milliseconds, like every time in this module
LONGEST = 7000  # that a subtitle can stay on the screen
BRIEF = 1000  # for what comes too late, and for what goes before a cut
PAUSE = 1500  # of silence that are worth an empty screen

# What stays whole where nothing separates the words: a number, or a word in Latin
# letters. The last three marks of the numbers are as wide as a Chinese letter
UNIT = re.compile(r"[A-Za-zÀ-ɏ\d]+(?:[.,:．，：]\d+)*|.")


@dataclass
class Cue:
    """What is on the screen at once."""

    start: int
    end: int
    text: str  # in one line or in two
    speaker: str = ""


@dataclass(frozen=True)
class _Piece:
    """A part of a phrase that is never cut, usually a word."""

    text: str
    start: int = 0
    end: int = 0
    gap: str = ""  # what goes before it: nothing, a space or a line break
    opens_word: bool = True


def cut(segments: Iterable[Segment], *, names_first: bool) -> list[Cue]:
    """Return the subtitles in order. There is never more than one on the screen.

    When two phrases sound at once, the one that starts later takes over.
    """
    cues = [cue for segment in segments for cue in _cut_phrase(segment, names_first)]
    cues.sort(key=lambda cue: cue.start)
    free = 0  # when the previous subtitle goes
    for cue, following in zip_longest(cues, cues[1:]):
        lasts = cue.end - cue.start
        cue.start = max(cue.start, free)
        if cue.end <= cue.start:
            cue.end = cue.start + min(lasts or BRIEF, BRIEF)
        cue.end = min(cue.end, cue.start + LONGEST)
        if following and following.start > cue.start:
            cue.end = min(cue.end, following.start)
        free = cue.end
    return cues


def _cut_phrase(segment: Segment, names_first: bool) -> list[Cue]:
    pieces = _pieces(segment)
    if not pieces:
        return []
    speaker = one_line(segment.speaker or "")
    label = _as_label(speaker) if speaker and names_first else ""
    cues = [
        Cue(part[0].start, part[-1].end, text, speaker)
        for part, text in _share_out(pieces, label)
    ]
    # The words only say where to cut. The user corrects the times of the phrase, so
    # they count more, unless the subtitle would be gone before its words are heard
    start = milliseconds(segment.start)
    if cues[0].end - start <= LONGEST:
        cues[0].start = start
    cues[-1].end = milliseconds(segment.end)
    for cue in cues[:-1]:
        cue.end = max(cue.end, cue.start + BRIEF)
    return cues


def _pieces(segment: Segment) -> list[_Piece]:
    text = visible(segment.text).strip()
    marks = _find_times(segment, text)
    heard: list[tuple[int, int]] = []  # when each letter starts and ends
    for (first, since), (last, until) in pairwise(marks):
        count = last - first
        if count:
            times = (since + (until - since) * n // count for n in range(count + 1))
            heard += pairwise(times)

    openings = {place for place, _ in marks}
    pieces: list[_Piece] = []
    for token in re.finditer(r"(\s*)(\S+)", text):
        space, place = token[1], token.start(2)
        # Qt writes U+2028 for a line break inside a paragraph
        gap = "\n" if re.search("[\n\u2028]", space) else " " if space else ""
        for letters in _split(token[2]):
            after = place + len(letters)
            start, end = heard[place][0], heard[after - 1][1]
            opens_word = bool(gap) or place in openings
            pieces.append(_Piece(letters, start, end, gap, opens_word))
            place, gap = after, ""
    return pieces


def _find_times(segment: Segment, text: str) -> list[tuple[int, int]]:
    """Say when the voice is at each place of the text where a word begins or ends.

    A word does not count if its time goes back or is outside the phrase. The time
    between two words is for what is between them.
    """
    end = milliseconds(segment.end)
    marks = [(0, milliseconds(segment.start))]
    for those, part in find_words([word.text for word in segment.words], text):
        heard = segment.words[those]
        starts = max(milliseconds(heard[0].start), marks[-1][1])
        ends = min(milliseconds(heard[-1].end), end)
        if starts <= ends:
            marks += [(part.start, starts), (part.stop, ends)]
    return [*marks, (len(text), end)]


def _split(token: str) -> list[str]:
    """Separate the letters of what is wider than a line, each one with its accents."""
    if _width(token) <= WIDTH:
        return [token]
    parts: list[str] = []
    for unit in UNIT.findall(token):
        is_accent = unicodedata.category(unit[0])[0] == "M"
        if is_accent and parts and _width(parts[-1] + unit) <= WIDTH:
            parts[-1] += unit
        elif _width(unit) <= WIDTH:
            parts.append(unit)
        else:
            parts += unit  # letter by letter
    return parts


def _share_out(pieces: list[_Piece], label: str) -> Iterator[tuple[list[_Piece], str]]:
    """Cut the pieces in two, and each half again, until every part fits."""
    parts = [pieces]
    while parts:
        part = parts.pop()
        if text := _lay_out(part, label):
            yield part, text
        else:
            place = _find_pause(part) or _find_middle(part, math.inf)
            parts += reversed(_cut_before(part, place))


def _lay_out(pieces: list[_Piece], label: str) -> str:
    """Write a subtitle in one line or in two, or nothing if the pieces do not fit."""
    if len(pieces) > 1 and pieces[-1].end - pieces[0].start > LONGEST:
        return ""
    if label:
        pieces = [_Piece(label), replace(pieces[0], gap=" "), *pieces[1:]]
    line = _line(pieces)
    if _width(line) <= WIDTH and all(piece.gap != "\n" for piece in pieces):
        return line
    place = _find_middle(pieces, WIDTH)
    return "\n".join(map(_line, _cut_before(pieces, place))) if place else ""


def _find_pause(pieces: list[_Piece]) -> int:
    """Say which piece comes after the longest silence, or 0 if none is long."""
    silences = [after.start - before.end for before, after in pairwise(pieces)]
    longest = max(silences, default=0)
    return silences.index(longest) + 1 if longest >= PAUSE else 0


def _find_middle(pieces: list[_Piece], widest: float) -> int:
    """Say which piece opens the second half, or 0 if a half would be too wide.

    The best place is where the user has cut, then after a punctuation mark, and then
    between two words. Of several, the closest to the middle.
    """
    ends = list(accumulate(_width(piece.gap + piece.text) for piece in pieces))
    whole = ends[-1]

    def order(place: int) -> tuple[int, float]:
        far = abs(ends[place - 1] - whole / 2)
        if pieces[place].gap == "\n":
            return 0, far
        if _closes_clause(pieces[place - 1].text) and far <= whole / 4:
            return 1, far
        return 2 if pieces[place].opens_word else 3, far

    places = [
        place
        for place in range(1, len(pieces))
        if ends[place - 1] <= widest
        and whole - ends[place - 1] - len(pieces[place].gap) <= widest
    ]
    return min(places, key=order, default=0)


def _cut_before(pieces: list[_Piece], place: int) -> list[list[_Piece]]:
    return [pieces[:place], [replace(pieces[place], gap=""), *pieces[place + 1 :]]]


def _closes_clause(text: str) -> bool:
    """Say whether a text ends with a comma, a question mark, a closing quote…"""
    letter = text[-1]
    return unicodedata.category(letter) in ("Po", "Pe", "Pf") and letter not in "&%/@#"


def _line(pieces: list[_Piece]) -> str:
    return "".join(piece.gap + piece.text for piece in pieces).replace("\n", " ")


def _as_label(name: str) -> str:
    """Put a colon after the name, and shorten it if it takes more than a line."""
    if _width(name) < WIDTH:
        return f"{name}:"
    name = name[:WIDTH]
    while _width(name) > WIDTH - 2:
        name = name[:-1]
    return f"{name.rstrip()}…:"


def _width(text: str) -> int:
    """Count the characters. The wide ones, as in Chinese, take the room of two.

    So do the ones that may need an invisible character after them in an SRT.
    """
    return len(text) + sum(
        letter in "<>\\" or unicodedata.east_asian_width(letter) in "WF"
        for letter in text
    )
