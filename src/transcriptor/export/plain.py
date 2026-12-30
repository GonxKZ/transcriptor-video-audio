"""TSV, for spreadsheets and other programs, and plain text, for people."""

from itertools import groupby

from transcriptor.export.text import milliseconds, one_line
from transcriptor.transcript import Transcript


def to_tsv(transcript: Transcript) -> str:
    """Write a row for each phrase, with its times in milliseconds."""
    rows = [
        (str(milliseconds(segment.start)), str(milliseconds(segment.end)), text)
        for segment in transcript.segments
        if (text := one_line(segment.text))
    ]
    return "".join("\t".join(row) + "\n" for row in [("start", "end", "text"), *rows])


def to_txt(transcript: Transcript) -> str:
    """Write a paragraph each time that someone else speaks.

    If nobody knows who speaks, each phrase has its own line.
    """
    phrases = [
        (one_line(segment.speaker or ""), text)
        for segment in transcript.segments
        if (text := one_line(segment.text))
    ]
    if not any(speaker for speaker, _ in phrases):
        return "".join(f"{text}\n" for _, text in phrases)
    paragraphs = groupby(phrases, key=lambda phrase: phrase[0])
    return "\n".join(
        (f"{speaker}: " if speaker else "") + " ".join(text for _, text in turn) + "\n"
        for speaker, turn in paragraphs
    )
