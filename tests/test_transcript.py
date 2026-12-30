"""The transcript that the editor corrects and the exporters write."""

from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from transcriptor.transcript import Segment, Transcript, Word

# What the pipeline gives. The number has no confidence, and the last phrase has neither
# words nor speaker
SEGMENTS: list[dict[str, Any]] = [
    {
        "start": 4.94,
        "end": 7.1,
        "text": "En 2014.",
        "words": [
            {"word": "En", "start": 4.94, "end": 5.2, "score": 0.98, "speaker": "Ana"},
            {"word": "2014.", "start": 5.2, "end": 7.1, "speaker": "Ana"},
        ],
        "speaker": "Ana",
    },
    {"start": 8, "end": 9.5, "text": "Claro.", "words": []},
]


WORD: dict[str, Any] = {"word": "horno", "start": 1.0, "end": 2.0}
PHRASE: dict[str, Any] = {"start": 1.0, "end": 2.0, "text": "El horno."}


def test_reads_what_the_pipeline_gives() -> None:
    transcript = Transcript.from_segments(
        SEGMENTS, language="es", model="small", source="/videos/charla.mp4"
    )

    words = (Word("En", 4.94, 5.2, 0.98, "Ana"), Word("2014.", 5.2, 7.1, None, "Ana"))
    assert transcript == Transcript(
        [Segment(4.94, 7.1, "En 2014.", words, "Ana"), Segment(8, 9.5, "Claro.")],
        language="es",
        model="small",
        source=Path("/videos/charla.mp4"),
    )


def test_gives_the_same_list_back_without_filling_in_what_is_missing() -> None:
    assert Transcript.from_segments(SEGMENTS).to_segments() == SEGMENTS


def test_reads_a_phrase_with_no_words_and_with_keys_it_does_not_know() -> None:
    phrase = {"start": 0.0, "end": 1.0, "text": "Hola.", "avg_logprob": -0.3}

    assert Transcript.from_segments([phrase]).segments == [Segment(0.0, 1.0, "Hola.")]


@pytest.mark.parametrize(
    "time", [-0.5, float("nan"), float("inf"), 1e300, None, "1.5"], ids=str
)
@pytest.mark.parametrize("end", ["start", "end"])
def test_refuses_an_impossible_time(time: Any, end: str) -> None:
    with pytest.raises(ValueError, match='"El horno." has an impossible time: '):
        Transcript.from_segments([PHRASE | {end: time}])
    with pytest.raises(ValueError, match='"horno" has an impossible time: '):
        Transcript.from_segments([PHRASE | {"words": [WORD | {end: time}]}])


@pytest.mark.parametrize(
    "wrong",
    [
        {"text": 5},
        {"speaker": 5},
        {"words": [WORD | {"word": None}]},
        {"words": [WORD | {"speaker": ["Ana"]}]},
        {"words": [WORD | {"score": "mucho"}]},
        {"words": [WORD | {"score": float("nan")}]},
    ],
    ids=str,
)
def test_refuses_what_is_not_a_text_nor_a_score(wrong: dict[str, Any]) -> None:
    with pytest.raises(ValueError, match="^Not a (text|score): "):
        Transcript.from_segments([PHRASE | wrong])


def test_no_word_has_a_score_that_could_not_be_read_again() -> None:
    with pytest.raises(ValueError, match="^Not a score: nan"):
        Word("horno", 1.0, 2.0, score=float("nan"))


def test_refuses_what_ends_before_it_starts_but_not_what_takes_no_time() -> None:
    with pytest.raises(ValueError, match='"Claro." ends at 7.1 s, before it starts'):
        Segment(8.0, 7.1, "Claro.")

    assert Word("a", 8.0, 8.0).end == 8.0


def test_a_correction_goes_through_the_same_checks() -> None:
    transcript = Transcript.from_segments(SEGMENTS)
    phrase = transcript.segments[1]

    transcript.segments[1] = replace(phrase, end=9.0, text="Claro que sí.")

    assert transcript.to_segments()[1] == {
        "start": 8,
        "end": 9.0,
        "text": "Claro que sí.",
        "words": [],
    }
    with pytest.raises(ValueError, match="before it starts"):
        replace(phrase, end=7.0)
