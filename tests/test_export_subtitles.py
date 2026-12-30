"""SRT and VTT: what a player shows, and when."""

import html
import io
import re
import unicodedata
from dataclasses import replace
from itertools import pairwise
from pathlib import Path
from typing import NamedTuple

import av
import pytest
from av.container import InputContainer
from av.subtitles.subtitle import AssSubtitle
from hypothesis import given, settings
from hypothesis import strategies as st

from transcriptor.export import load_json
from transcriptor.export.subtitles import to_srt, to_vtt
from transcriptor.transcript import Segment, Transcript, Word

MEDIA = Path(__file__).parent / "media" / "subtitles"

both_formats = pytest.mark.parametrize("format", ["srt", "webvtt"])
LONG_NAME = "María del Carmen de los Ángeles Fernández de Córdoba"


class Subtitle(NamedTuple):
    start: int
    end: int
    written: str
    shown: str


def write(format: str, *phrases: Segment) -> str:
    transcript = Transcript(list(phrases))
    return to_srt(transcript) if format == "srt" else to_vtt(transcript)


def play(format: str, *phrases: Segment) -> list[Subtitle]:
    text = write(format, *phrases)
    if not text.removeprefix("WEBVTT\n\n"):
        return []  # FFmpeg does not open an SRT without subtitles
    with av.open(io.BytesIO(text.encode()), "r", format=format) as player:
        return watch(player)


def watch(player: InputContainer) -> list[Subtitle]:
    """Read the subtitles with FFmpeg, as many players do.

    What it shows has no tags and no word joiners, which are invisible.
    """
    return [
        Subtitle(
            packet.pts,
            packet.pts + packet.duration,
            bytes(packet).decode(),
            subtitle.dialogue.decode().replace("\u2060", ""),
        )
        for packet in player.demux(player.streams.subtitles[0])
        if packet.pts is not None and packet.duration is not None
        for subtitle in packet.decode()
        if isinstance(subtitle, AssSubtitle)
    ]


def said(*parts: tuple[str, float, float]) -> Segment:
    """Make a phrase out of its parts. The words of each one share its time equally."""
    words: list[Word] = []
    for text, start, end in parts:
        length = (end - start) / len(text.split())
        for number, word in enumerate(text.split()):
            begins = start + number * length
            # faster-whisper gives them with the space that goes before
            words.append(Word(f" {word}", begins, begins + length))
    text = " ".join(text for text, _, _ in parts)
    return Segment(parts[0][1], parts[-1][2], text, tuple(words))


@pytest.mark.parametrize("name", ["interview.srt", "interview.vtt"])
def test_a_player_opens_the_file_and_finds_each_phrase(name: str) -> None:
    with av.open(MEDIA / name) as player:
        subtitles = watch(player)

    for phrase in load_json(MEDIA / "interview.json").segments:
        start, end = round(phrase.start * 1000), round(phrase.end * 1000)
        parts = [s for s in subtitles if start <= s.start < end]
        text = " ".join(s.shown.removeprefix(f"{phrase.speaker}: ") for s in parts)
        assert (parts[0].start, parts[-1].end) == (start, end)
        assert text.replace("\n", " ") == phrase.text


@pytest.mark.parametrize(
    ("format", "times"),
    [
        ("srt", "01:01:02,000 --> 01:01:02,500"),
        ("webvtt", "01:01:02.000 --> 01:01:02.500"),
    ],
)
def test_rounds_the_times_instead_of_cutting_them(format: str, times: str) -> None:
    text = write(format, Segment(3661.9996, 3662.5, "Ya."))

    assert times in text.splitlines()


@both_formats
@settings(deadline=None)
@given(start=st.integers(0, 10**9), length=st.integers(1, 7000))
def test_does_not_lose_a_millisecond(format: str, start: int, length: int) -> None:
    end = start + length

    [subtitle] = play(format, Segment(start / 1000, end / 1000, "Ya."))

    assert (subtitle.start, subtitle.end) == (start, end)


# Ten difficult texts. Several of them broke the subtitles of the old editor
HARD_TEXTS: dict[str, list[str]] = {
    " Hola, «qué tal»": ["Hola, «qué tal»"],
    'Dijo: "no"': ['Dijo: "no"'],
    "primera línea\nsegunda línea": ["primera línea\nsegunda línea"],
    "antes\n\n99\n00:09:00,000 --> 00:09:05,000\ninyectado": [
        "antes 99 00:09:00,000 --> 00:09:05,000\ninyectado"
    ],
    "si a < b & c > d": ["si a < b & c > d"],
    "<script>alerta</script> y sigue": ["<script>alerta</script> y sigue"],
    "flecha --> aquí": ["flecha --> aquí"],
    "日本語 العربية 🎤 e\u0301": ["日本語 العربية 🎤 e\u0301"],
    "": [],
    "   ": [],
}


@both_formats
@pytest.mark.parametrize("text", HARD_TEXTS)
def test_shows_a_hard_text_as_it_is(format: str, text: str) -> None:
    before, after = Segment(0, 1, "Antes."), Segment(4, 5, "Después.")

    shown = [s.shown for s in play(format, before, Segment(2, 3, text), after)]

    assert shown == ["Antes.", *HARD_TEXTS[text], "Después."]


@both_formats
@pytest.mark.parametrize("text", ["-->", "a ---> b", "a ------> b"])
def test_no_text_has_the_arrow_of_the_times(format: str, text: str) -> None:
    assert write(format, Segment(0, 1, text)).count("-->") == 1


@both_formats
@pytest.mark.parametrize(
    ("text", "shown"),
    [
        # The players that use FFmpeg start a line at \N and put a space at \h
        (r"C:\Users\Natalia\hola", r"C:\Users\Natalia\hola"),
        ("a\0b\x1bc\x7fd\x9fe\ufffef", "abcdef"),
        ("uno\x0bdos\x1ctres\x85cuatro", "uno dos tres cuatro"),
    ],
)
def test_no_letter_breaks_a_player(format: str, text: str, shown: str) -> None:
    [subtitle] = play(format, Segment(0, 1, text))

    assert subtitle.shown == shown


def test_srt_has_no_braces_because_players_hide_what_is_inside() -> None:
    [subtitle] = play("srt", Segment(0, 1, r"{\an8}Hola, {buenas} tardes."))

    assert subtitle.shown == r"(\an8)Hola, (buenas) tardes."


@pytest.mark.parametrize("text", ["a<b ", "a\\b ", "--> "])
def test_the_invisible_characters_of_srt_have_room_in_the_line(text: str) -> None:
    for subtitle in play("srt", Segment(0, 1, text * 20)):
        assert max(map(len, subtitle.written.split("\n"))) <= 42


def test_srt_says_who_speaks_before_the_text() -> None:
    phrase = Segment(0, 1, "Buenos días.", speaker="R&D <jefa>\nde obra")

    assert write("srt", phrase) == (
        "1\n00:00:00,000 --> 00:00:01,000\nR&D <\u2060jefa> de obra: Buenos días.\n\n"
    )


def test_vtt_says_who_speaks_in_a_tag() -> None:
    phrase = Segment(0, 1, "Buenos días.", speaker="R&D <jefa>\nde obra")

    assert write("webvtt", phrase) == (
        "WEBVTT\n"
        "\n"
        "00:00:00.000 --> 00:00:01.000\n"
        "<v R&amp;D &lt;jefa&gt; de obra>Buenos días.\n"
        "\n"
    )


def test_srt_shortens_a_name_that_takes_more_than_a_line() -> None:
    [subtitle] = play("srt", Segment(0, 1, "Buenos días.", speaker=LONG_NAME))

    assert subtitle.shown == "María del Carmen de los Ángeles Fernánde…:\nBuenos días."


@both_formats
@pytest.mark.parametrize(
    ("text", "shown"),
    [
        ("Buenos días a todos.", "Buenos días a todos."),
        # After the punctuation mark that is closest to the middle
        (
            "Hoy nos acompaña Marta, que lleva desde 2014 haciendo pan.",
            "Hoy nos acompaña Marta,\nque lleva desde 2014 haciendo pan.",
        ),
        # A closing quote or bracket is one too
        (
            "Contestó «ahora voy» y se quedó sentado en la silla de siempre",
            "Contestó «ahora voy»\ny se quedó sentado en la silla de siempre",
        ),
        (
            "Contestó (a su manera) y se quedó sentado en la silla de siempre",
            "Contestó (a su manera)\ny se quedó sentado en la silla de siempre",
        ),
        # Without any, at the closest space
        (
            "Nadie sabe todavía cuándo va a terminar la obra del puente nuevo",
            "Nadie sabe todavía cuándo va a\nterminar la obra del puente nuevo",
        ),
        # Each line has 42 characters, without the space that was between them
        (
            "Nadie sabe todavía cuándo va a terminar la "
            "obra del puente nuevo que une los pueblos.",
            "Nadie sabe todavía cuándo va a terminar la\n"
            "obra del puente nuevo que une los pueblos.",
        ),
        # A comma at one end would leave a word alone
        (
            "Sí, eso es lo que nos dijeron cuando preguntamos ayer",
            "Sí, eso es lo que nos dijeron\ncuando preguntamos ayer",
        ),
        # An ampersand does not end anything
        (
            "El obrador de la plaza se llama Ruiz & Hijas desde 1998",
            "El obrador de la plaza se\nllama Ruiz & Hijas desde 1998",
        ),
        # Where the user has cut it, although it fits in one line
        ("- ¿Vienes?\n- Ahora mismo.", "- ¿Vienes?\n- Ahora mismo."),
        ("- ¿Vienes?\u2028- Ahora mismo.", "- ¿Vienes?\n- Ahora mismo."),
        # These letters are twice as wide, so only 21 fit in a line
        (
            "今日はいい天気ですね。明日も晴れるでしょうか。",
            "今日はいい天気ですね。\n明日も晴れるでしょうか。",
        ),
    ],
)
def test_puts_a_long_text_in_two_lines(format: str, text: str, shown: str) -> None:
    words = tuple(Word(word, 0, 1) for word in re.findall(r"\w+\W*", text))

    [subtitle] = play(format, Segment(0, 1, text, words))

    assert subtitle.shown == shown


@both_formats
def test_a_language_without_spaces_is_cut_between_two_words(format: str) -> None:
    # I get up at six every morning, go for a walk in the park and then go to work.
    # The middle is inside the word for the walk
    before = ["私は", "毎朝", "六時に", "起きて"]
    texts = [*before, "公園を散歩してから", "会社に", "行きます"]
    words = tuple(Word(text, n, n + 1) for n, text in enumerate(texts))

    [subtitle] = play(format, Segment(0, 7, "".join(texts), words))

    assert subtitle.shown == "私は毎朝六時に起きて\n公園を散歩してから会社に行きます"


SPEECH = said(
    ("And so my fellow Americans,", 0.3, 2.1),
    ("ask not", 3.3, 4.3),
    ("what your country can do for you,", 5.4, 7.6),
    ("ask what you can do for your country.", 8.2, 10.5),
)


@both_formats
def test_cuts_a_long_phrase_at_its_commas_and_follows_the_voice(format: str) -> None:
    assert [(s.start, s.end, s.shown) for s in play(format, SPEECH)] == [
        (300, 2100, "And so my fellow Americans,"),
        (3300, 7600, "ask not what your country can do for you,"),
        (8200, 10500, "ask what you can do for your country."),
    ]


@both_formats
@pytest.mark.parametrize("place", range(22))
def test_correcting_a_word_does_not_move_the_subtitles(format: str, place: int) -> None:
    words = SPEECH.text.split()
    words[place] = re.sub(r"\w", "x", words[place])

    subtitles = play(format, replace(SPEECH, text=" ".join(words)))

    times = [(s.start, s.end) for s in subtitles]
    assert times == [(300, 2100), (3300, 7600), (8200, 10500)]
    assert " ".join(s.shown for s in subtitles).split() == words


@both_formats
@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("Creció un 25%", "y vendimos 1500 unidades."),
        # As the user corrects it, with more words than there were and with fewer
        ("Creció un 25 %.", "Y vendimos 1500 unidades."),
        ("Creció mucho,", "y vendimos 1500 unidades."),
        ("Creció un 25%", "salieron 1500 unidades."),
    ],
)
def test_cuts_where_the_voice_stops_for_long(
    format: str, before: str, after: str
) -> None:
    # Whisper gives a single phrase, with the silence inside
    phrase = said(
        ("Creció un 25%", 13.31, 15.29), ("y vendimos 1500 unidades.", 20.54, 23.08)
    )

    subtitles = play(format, replace(phrase, text=f"{before} {after}"))

    assert [(s.start, s.end, s.shown) for s in subtitles] == [
        (13310, 15290, before),
        (20540, 23080, after),
    ]


@both_formats
@pytest.mark.parametrize(
    ("silence", "shown"), [(1.5, "Bueno,"), (1.4, "Bueno, hoy vamos a hablar")]
)
def test_a_silence_counts_from_a_second_and_a_half(
    format: str, silence: float, shown: str
) -> None:
    phrase = said(
        ("Bueno,", 0, 0.5),
        ("hoy vamos a hablar del pan y del horno.", 0.5 + silence, 8),
    )

    assert play(format, phrase)[0].shown == shown


@both_formats
def test_a_word_before_a_silence_can_be_read(format: str) -> None:
    phrase = said(("Vale,", 3, 3.2), ("empezamos con la reunión de hoy.", 9, 11))

    assert [(s.start, s.end, s.shown) for s in play(format, phrase)] == [
        (3000, 4000, "Vale,"),
        (9000, 11000, "empezamos con la reunión de hoy."),
    ]


@both_formats
def test_cuts_a_phrase_with_more_silences_than_anyone_makes(format: str) -> None:
    # Each one is longer than the one before, so the phrase loses a word at a time
    starts = [10 * number + number**2 / 1000 for number in range(1200)]
    words = tuple(Word("no", start, start + 1) for start in starts)
    phrase = Segment(0, words[-1].end, " ".join(["no"] * len(words)), words)

    assert write(format, phrase).count("-->") == len(words)


@both_formats
def test_waits_for_the_voice_if_it_comes_too_late(format: str) -> None:
    phrase = Segment(14.88, 28, "Vale.", (Word("Vale.", 26.42, 27.5),))

    assert [(s.start, s.end) for s in play(format, phrase)] == [(26420, 28000)]


@both_formats
def test_without_words_the_letters_share_the_time_of_the_phrase(format: str) -> None:
    text = (
        "Primero se amasa todo junto durante diez minutos. "
        "Después se deja reposar toda la noche en la nevera."
    )

    # The phrase has 101 letters, and each one takes a tenth of a second
    assert [
        (s.start, s.end, s.shown) for s in play(format, Segment(0, 10.1, text))
    ] == [
        (0, 4900, "Primero se amasa todo junto\ndurante diez minutos."),
        (5000, 10100, "Después se deja reposar\ntoda la noche en la nevera."),
    ]


@both_formats
@pytest.mark.parametrize(
    ("phrases", "times"),
    [
        pytest.param([(3, 4), (1, 2)], [(1000, 2000), (3000, 4000)], id="unsorted"),
        pytest.param([(0, 5), (3, 6)], [(0, 3000), (3000, 6000)], id="over the next"),
        pytest.param([(4, 6), (4, 6)], [(4000, 6000), (6000, 7000)], id="at once"),
        pytest.param([(0, 1), (0, 9)], [(0, 1000), (1000, 8000)], id="one waits"),
        pytest.param(
            [(4, 6), (4, 6), (6, 6.5), (6.5, 7), (7, 7.5)],
            [(4000, 6000), (6000, 7000), (7000, 7500), (7500, 8000), (8000, 8500)],
            id="the delay does not grow",
        ),
        pytest.param([(5, 5)], [(5000, 6000)], id="no time"),
        pytest.param([(5, 5), (5.4, 6)], [(5000, 5400), (5400, 6000)], id="no room"),
        pytest.param([(0, 30)], [(0, 7000)], id="too long"),
    ],
)
def test_each_subtitle_has_a_time_of_its_own(
    format: str, phrases: list[tuple[float, float]], times: list[tuple[int, int]]
) -> None:
    subtitles = play(format, *(Segment(start, end, "Ya.") for start, end in phrases))

    assert [(s.start, s.end) for s in subtitles] == times


@both_formats
def test_the_time_of_the_phrase_counts_more_than_the_one_of_its_words(
    format: str,
) -> None:
    words = said(("Buenos días.", 5, 7)).words

    corrected = play(format, Segment(4.5, 8, "Buenos días.", words))
    with_a_long_silence = play(format, Segment(5, 30, "Buenos días.", words))

    assert [(s.start, s.end) for s in corrected] == [(4500, 8000)]
    assert [(s.start, s.end) for s in with_a_long_silence] == [(5000, 12000)]


@both_formats
def test_a_phrase_that_the_user_shortens_still_goes_before_the_next_one(
    format: str,
) -> None:
    phrase = said(
        ("Hoy nos acompaña Marta, que lleva media vida", 0, 4),
        ("haciendo pan en el mismo horno de leña de su abuela.", 4, 9),
    )

    subtitles = play(format, replace(phrase, end=3), Segment(3.5, 5, "Gracias."))

    assert [(s.start, s.end, s.shown) for s in subtitles] == [
        (0, 3000, "Hoy nos acompaña Marta,\nque lleva media vida"),
        (3000, 3500, "haciendo pan en el mismo\nhorno de leña de su abuela."),
        (3500, 5000, "Gracias."),
    ]


@both_formats
def test_an_accent_is_never_cut_from_its_letter(format: str) -> None:
    subtitles = play(format, Segment(0, 1, "e\u0301" * 100))

    lines = [line for s in subtitles for line in s.shown.split("\n")]
    assert "".join(lines) == "e\u0301" * 100
    assert not any(line.startswith("\u0301") for line in lines)


@both_formats
@pytest.mark.parametrize("letter", ["e", ""], ids=["a letter", "no letter"])
def test_more_accents_than_fit_in_a_line_are_cut(format: str, letter: str) -> None:
    text = letter + "\u0301" * 100

    subtitles = play(format, Segment(0, 1, text))

    lines = [line for s in subtitles for line in s.shown.split("\n")]
    assert "".join(lines) == text
    assert max(map(len, lines)) == 42


@both_formats
@pytest.mark.parametrize(
    "whole", ["3.5", "10:30", "1,299", "12990", "３．５", "Müller"]
)
def test_a_number_and_a_latin_word_are_never_cut(format: str, whole: str) -> None:
    # The bread of this shop is so popular that people queue from early in the morning
    sentence = "この店のパンは毎朝早くから長い列ができるほど人気です"

    for place in range(len(sentence) + 1):
        text = sentence[:place] + whole + sentence[place:]
        [subtitle] = play(format, Segment(0, 5, text))
        assert any(whole in line for line in subtitle.shown.split("\n"))


@both_formats
def test_a_number_that_does_not_fit_in_a_line_is_cut(format: str) -> None:
    subtitles = play(format, Segment(0, 1, "7" * 100))

    lines = [line for s in subtitles for line in s.shown.split("\n")]
    assert "".join(lines) == "7" * 100
    assert max(map(len, lines)) <= 42


seconds = st.floats(0, 3600)
intervals = st.tuples(seconds, seconds).map(sorted)
# Any letter, and more often the ones that mean something to the formats
letters = st.characters(codec="utf-8") | st.sampled_from(" \n<>&-.,{}\\日")


@st.composite
def phrases(draw: st.DrawFn) -> Segment:
    """Any text, cut in words anywhere, that sound at any time. Then, a correction."""
    text = draw(st.text(letters, max_size=300))
    places = st.integers(0, len(text))
    words: list[Word] = []
    for first, last in pairwise(draw(st.lists(places, max_size=20).map(sorted))):
        start, end = draw(intervals)
        words.append(Word(text[first:last], start, end))
    first, last = draw(st.tuples(places, places).map(sorted))
    text = text[:first] + draw(st.text(letters, max_size=20)) + text[last:]
    start, end = draw(intervals)
    speaker = draw(st.sampled_from([None, "Ana", LONG_NAME]))
    return Segment(start, end, text, tuple(words), speaker)


def what_is_seen(text: str) -> str:
    """Leave out the spaces, which may change, and what is not drawn."""
    text = "".join(text.split()).translate(str.maketrans("{}", "()"))
    return "".join(
        letter
        for letter in text
        if unicodedata.category(letter) != "Cc" and letter not in "\u2060\ufffe\uffff"
    )


@both_formats
@settings(deadline=None)
@given(phrase=phrases())
def test_any_phrase_can_be_read_and_loses_nothing(format: str, phrase: Segment) -> None:
    subtitles = play(format, phrase)

    for subtitle in subtitles:
        text = subtitle.written
        if format == "webvtt":
            text = html.unescape(re.sub("^<v [^>]*>", "", text))
        lines = text.split("\n")
        assert len(lines) <= 2
        assert all(1 <= len(line) <= 42 for line in lines)
    shown = [subtitle.shown for subtitle in subtitles]
    if format == "srt" and phrase.speaker:
        shown = [re.split(r"(?<=:)\s", text, maxsplit=1)[1] for text in shown]
    assert what_is_seen("".join(shown)) == what_is_seen(phrase.text)

    start, end = round(phrase.start * 1000), round(phrase.end * 1000)
    if subtitles:
        first, last = subtitles[0], subtitles[-1]
        # It only waits if it would be gone before its words are heard
        assert first.start == start or first.end > start + 7000
        assert last.start >= end or last.end == min(end, last.start + 7000)


@both_formats
@settings(deadline=None)
@given(several=st.lists(phrases(), min_size=1, max_size=6))
def test_time_never_goes_back(format: str, several: list[Segment]) -> None:
    text = write(format, *several).removeprefix("WEBVTT\n\n")
    blocks = text.split("\n\n")
    assert blocks.pop() == ""

    subtitles = play(format, *several)

    # FFmpeg finds the same subtitles as whoever only looks at the empty lines
    first = 2 if format == "srt" else 1
    assert [s.written for s in subtitles] == [
        "\n".join(block.split("\n")[first:]) for block in blocks
    ]
    assert all(0 < s.end - s.start <= 7000 for s in subtitles)
    assert all(one.end <= other.start for one, other in pairwise(subtitles))
