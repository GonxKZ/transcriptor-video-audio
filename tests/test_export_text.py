"""TSV, for spreadsheets and other programs, and plain text, for people."""

import csv
import io

from hypothesis import given
from hypothesis import strategies as st

from transcriptor.export.plain import to_tsv, to_txt
from transcriptor.transcript import Segment, Transcript


def test_tsv_is_the_same_table_that_whisper_writes() -> None:
    transcript = Transcript(
        [
            Segment(0, 1.2996, " Uno.\tDos\n tres. "),
            Segment(1.5, 2, "   "),
            Segment(3661.9996, 3662.5, 'Dijo: "no".', speaker="Ana"),
        ]
    )

    assert to_tsv(transcript) == (
        'start\tend\ttext\n0\t1300\tUno. Dos tres.\n3662000\t3662500\tDijo: "no".\n'
    )


@given(st.lists(st.text(min_size=1)))
def test_no_text_breaks_the_table(texts: list[str]) -> None:
    transcript = Transcript([Segment(1, 2, f"{text}.") for text in texts])

    table = io.StringIO(to_tsv(transcript), newline="")
    rows = list(csv.DictReader(table, delimiter="\t", quoting=csv.QUOTE_NONE))

    assert [row["start"] for row in rows] == ["1000"] * len(texts)
    assert all(row.keys() == {"start", "end", "text"} for row in rows)


def test_no_control_character_is_written() -> None:
    transcript = Transcript([Segment(0, 1, "a\0b\x1b[31mc")])

    assert to_tsv(transcript) == "start\tend\ttext\n0\t1000\tab[31mc\n"
    assert to_txt(transcript) == "ab[31mc\n"


def test_text_has_a_paragraph_for_each_change_of_speaker() -> None:
    transcript = Transcript(
        [
            Segment(0, 1, " Buenos días.", speaker="Ana"),
            Segment(1, 2, "Hoy viene\nMarta. ", speaker="Ana"),
            Segment(2, 3, " ", speaker="Luis"),
            Segment(2, 3, "Gracias.", speaker="Marta"),
            Segment(3, 4, "(Risas)"),
            Segment(4, 5, "¿Y el secreto?", speaker="Ana"),
        ]
    )

    assert to_txt(transcript) == (
        "Ana: Buenos días. Hoy viene Marta.\n"
        "\n"
        "Marta: Gracias.\n"
        "\n"
        "(Risas)\n"
        "\n"
        "Ana: ¿Y el secreto?\n"
    )


def test_text_without_speakers_has_a_line_for_each_phrase() -> None:
    phrases = [Segment(0, 1, "Buenos días."), Segment(1, 2, "Hoy viene Marta.")]

    assert to_txt(Transcript(phrases)) == "Buenos días.\nHoy viene Marta.\n"


def test_nothing_transcribed_gives_an_empty_text_and_a_table_without_rows() -> None:
    assert to_txt(Transcript([])) == ""
    assert to_tsv(Transcript([])) == "start\tend\ttext\n"
