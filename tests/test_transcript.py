"""The transcript that the editor corrects and the exporters write."""

from dataclasses import replace
from itertools import count, islice
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from transcriptor.transcript import Segment, Transcript, Word, find_words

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


@pytest.mark.parametrize(
    ("text", "name"),
    [
        (" No sé si\nvendrá. ", "No sé si vendrá."),
        ("Nadie sabe " * 10, "Nadie sabe Nadie sabe Nadie sabe Nadie…"),
        # Nothing separates these words
        ("今日はいい天気です" * 10, "今日はいい天気です" * 4 + "今日は…"),
    ],
)
def test_the_message_says_which_phrase_it_is(text: str, name: str) -> None:
    with pytest.raises(ValueError, match="time: -1$") as error:
        Segment(-1, 2, text)

    assert str(error.value) == f'"{name}" has an impossible time: -1'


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


@pytest.mark.parametrize(
    ("words", "text"),
    [
        # What is written in place of a word is heard when the word was
        ("No |se |si", "No |sé |si"),
        ("con |mi |tío |y", "con |una |vecina |y"),
        # Although the letters of a word are also inside another
        ("en |la |fuente", "de |la |fuente"),
        # What has been added has no word, and the words that are gone have no part
        ("Vale, ||empezamos", "Vale, |hoy |empezamos"),
        ("eh, |y |dos |en |dos", "|Y |dos |en |dos"),
        # If their number changes, the letters say where each one begins
        ("como |por |que |no", "como |por|que |no"),
        ("dos |mesas, ||sillas |y", "dos |mesa. |Una |silla |y"),
        ("Eh, |esta |no", "|Ésta |no"),
        ("la |mesa, |¿vale?", "la |mesa.|"),
        # A sentence that is cut in two. The full stop is not in place of a word, nor
        # is the end of another
        ("un |25% |y |creció", "un |25 %. ||Creció"),
        ("la |venta |y |luego", "las |ventas. ||Luego"),
        ("- |Fue |a |ver", "- |Fue. |A |ver"),
        # In French, a space goes before some of them
        ("25 |pour |cent", "25 % !||"),
        # In the languages that do not separate the words, any letter can begin one
        ("彼|は|来た", "私|は|行った"),
        ("今年|の|売上|は||減った", "今年|の|利益|は|また|減った"),
        ("彼|は、|まあ、|来た", "彼|は、||来た"),
        ("今日|は|iPhone|を", "今日|は|iPad|を"),
        # And if they do not say it, several words share a part
        ("con |mi tío |y", "con |ella o su hija |y"),
        ("voy |a ver |si", "voy |haber |si"),
        ("Hola", ""),
    ],
)
def test_finds_the_words_in_a_text_that_has_been_corrected(
    words: str, text: str
) -> None:
    """The bars separate the words, and the part of the text of each one."""
    pairs = zip(words.split("|"), text.split("|"), strict=True)
    expected = [(a.split(), b.strip()) for a, b in pairs if a and b]
    said, written = words.replace("|", " ").split(), text.replace("|", "")

    found = [(said[those], written[part]) for those, part in find_words(said, written)]

    assert found == expected


def test_a_long_phrase_without_spaces_keeps_its_words() -> None:
    # Each letter is in many words
    letters = str.maketrans("0123456789", "あいうえおかきくけこ")
    words = [f"{number:03}".translate(letters) for number in range(100)]
    corrected = [*words[:50], "ほか", *words[51:]]
    text = "".join(corrected)

    found = [(words[those], text[part]) for those, part in find_words(words, text)]

    assert found == [([a], b) for a, b in zip(words, corrected, strict=True)]


def test_a_long_phrase_keeps_a_word_that_is_everywhere() -> None:
    words = " de ".join(map(str, range(120))).split()
    corrected = [*words[:100], "otros dos", "de", "nada", *words[103:]]
    text = " ".join(corrected)

    found = [(words[those], text[part]) for those, part in find_words(words, text)]

    assert found == [([a], b) for a, b in zip(words, corrected, strict=True)]


@given(st.data())
def test_correcting_a_word_does_not_move_the_others(data: st.DataObject) -> None:
    # Many are the same, as in "no, no, no", and the lower case of İ takes two letters
    texts = st.from_regex("[noİ]{1,3},?", fullmatch=True)
    words = data.draw(st.lists(texts, min_size=2, max_size=20))
    corrected = words.copy()
    corrected[data.draw(st.integers(0, len(words) - 1))] = data.draw(texts)
    text = " ".join(corrected)

    found = [(words[those], text[part]) for those, part in find_words(words, text)]

    assert found == [([a], b) for a, b in zip(words, corrected, strict=True)]


# The place of a word, whether it stays, and how many are written after it
corrections = st.dictionaries(
    st.integers(0, 19), st.tuples(st.booleans(), st.integers(0, 2)), max_size=6
)


@given(corrections)
def test_no_correction_moves_the_words_that_stay(
    corrections: dict[int, tuple[bool, int]],
) -> None:
    words = [f"{number:03}" for number in range(20)]
    others = (f"{number:03}" for number in count(20))
    written: list[str] = []
    stay: list[str] = []
    for place, word in enumerate(words):
        stays, added = corrections.get(place, (True, 0))
        if stays:
            stay.append(word)
            written.append(word)
        written += islice(others, added)
    text = " ".join(written)
    said = [f" {word}" for word in words]  # as some engines give them

    found = [(words[those], text[part]) for those, part in find_words(said, text)]

    assert [pair for pair in found if pair[1] in stay] == [([w], w) for w in stay]
