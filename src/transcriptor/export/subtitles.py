"""SRT and WebVTT, the subtitles that video players read."""

import html
import re

from transcriptor.export.cues import Cue, cut
from transcriptor.transcript import Transcript


def to_srt(transcript: Transcript) -> str:
    cues = cut(transcript.segments, names_first=True)
    return "".join(
        f"{number}\n{_times(cue, ',')}\n{_protect(cue.text)}\n\n"
        for number, cue in enumerate(cues, start=1)
    )


def to_vtt(transcript: Transcript) -> str:
    cues = cut(transcript.segments, names_first=False)
    return "WEBVTT\n\n" + "".join(
        f"{_times(cue, '.')}\n{_voice(cue.speaker)}{_escape(cue.text)}\n\n"
        for cue in cues
    )


def _times(cue: Cue, mark: str) -> str:
    return f"{_clock(cue.start, mark)} --> {_clock(cue.end, mark)}"


def _clock(time: int, mark: str) -> str:
    seconds, thousandths = divmod(time, 1000)
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours:02}:{minutes:02}:{seconds:02}{mark}{thousandths:03}"


def _protect(text: str) -> str:
    """Write a text that no player takes for something else.

    SRT cannot escape anything. A word joiner, which is not seen, breaks what looks
    like a tag, a line break or the times of another subtitle. FFmpeg does the same
    after a backslash. The players that draw with libass hide what is between braces,
    so they become parentheses.
    """
    text = text.translate(str.maketrans("{}", "()"))
    return re.sub(r"[<\\]|--(?=>)", "\\g<0>\u2060", text)


def _voice(speaker: str) -> str:
    return f"<v {_escape(speaker)}>" if speaker else ""


def _escape(text: str) -> str:
    return html.escape(text, quote=False)
