"""The JSON file, which opens again as the transcript that it was."""

import json
import shutil
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from transcriptor.export import ExportError, export, load_json
from transcriptor.transcript import Segment, Transcript, Word

# A letter with a problem: half an emoji, which UTF-8 does not have. Linux gives it for
# the names of files that are not in UTF-8
HALF = "\udcf1"


@pytest.mark.parametrize("folder", ["", "otra carpeta"], ids=["same", "other"])
@pytest.mark.parametrize("speaker", ["Ana", None])
def test_a_transcript_comes_back_as_it_was(
    tmp_path: Path, folder: str, speaker: str | None
) -> None:
    words = (Word("En", 4.94, 5.2, 0.98, speaker), Word("2014.", 5.2, 7.1))
    transcript = Transcript(
        [Segment(4.94, 7.1, "En 2014.", words, speaker), Segment(8, 8, " ")],
        language="es",
        model="small",
        source=tmp_path / folder / f"charla{HALF}.mp4",
    )

    export(transcript, tmp_path / "charla.json", "json")

    assert load_json(tmp_path / "charla.json") == transcript


# Any letter, and the halves that Linux gives
letters = st.characters(codec="utf-8") | st.characters(
    min_codepoint=0xDC80, max_codepoint=0xDCFF
)
texts = st.text(letters)
names = st.none() | texts
scores = st.none() | st.floats(0, 1)
times = st.floats(0, 1e9, exclude_max=True) | st.integers(0, 10**9 - 1)
spans = st.tuples(times, times).map(lambda span: (min(span), max(span)))


@st.composite
def phrases(draw: st.DrawFn) -> Segment:
    words = [
        Word(draw(texts), *draw(spans), draw(scores), draw(names))
        for _ in range(draw(st.integers(0, 5)))
    ]
    return Segment(*draw(spans), draw(texts), tuple(words), draw(names))


@settings(deadline=None)  # it writes in the disk
@given(st.builds(Transcript, st.lists(phrases(), max_size=5), names, names))
def test_nothing_is_lost(
    tmp_path_factory: pytest.TempPathFactory, transcript: Transcript
) -> None:
    path = tmp_path_factory.getbasetemp() / "cualquiera.json"

    export(transcript, path, "json")

    assert load_json(path) == transcript


def test_finds_the_audio_when_both_move_together(tmp_path: Path) -> None:
    before, after = tmp_path / "antes", tmp_path / "después"
    before.mkdir()
    transcript = Transcript([], source=before / "charla.mp4")
    export(transcript, before / "charla.json", "json")

    shutil.move(before, after)

    assert load_json(after / "charla.json").source == after / "charla.mp4"


def test_finds_the_audio_of_a_file_that_is_opened_from_its_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    export(Transcript([], source=tmp_path / "charla.mp4"), "charla.json", "json")

    assert load_json("charla.json").source == tmp_path / "charla.mp4"


def test_says_where_the_audio_is_only_if_it_is_in_another_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)

    def written(source: str | None) -> Any:
        export(Transcript.from_segments([], source=source), "charla.json", "json")
        return json.loads(Path("charla.json").read_bytes())["source"]

    assert written("charla.mp4") == "charla.mp4"
    assert written("../charla.mp4") == str(tmp_path / ".." / "charla.mp4")
    assert written(None) is None


@pytest.mark.parametrize(
    ("version", "shown"),
    [(2, "2"), ("1", "'1'"), ("9" * 10**6, "'9999")],
    ids=["the next one", "a text", "a very long text"],
)
def test_says_when_a_file_is_from_another_version(
    tmp_path: Path, version: int | str, shown: str
) -> None:
    path = tmp_path / "charla.json"
    export(Transcript([]), path, "json")
    content = json.loads(path.read_bytes()) | {"version": version}
    path.write_text(json.dumps(content))

    with pytest.raises(ExportError) as error:
        load_json(path)

    message = str(error.value)
    assert message.startswith(f"charla.json is in version {shown}")
    assert message.endswith("can only read version 1")
    assert len(message) < 200


PHRASE: dict[str, Any] = {"start": 1, "end": 2, "text": "Hola."}
WRONG_PHRASES: dict[str, Any] = {
    "phrases that are not a list": {},
    "phrases that are a text": "",
    "phrases that are not phrases": ["Hola."],
    "a time before the start": [PHRASE | {"start": -1}],
    "a time that is not a number": [PHRASE | {"end": float("nan")}],
    "no time": [{"text": "Hola."}],
    "a text that is not one": [PHRASE | {"text": 5}],
    "a speaker that is not one": [PHRASE | {"speaker": 5}],
    "words that are not words": [PHRASE | {"words": "Hola."}],
    "a score that is not one": [
        PHRASE | {"words": [{"word": "a", "start": 1, "end": 2, "score": "x"}]}
    ],
}


@pytest.mark.parametrize(
    "content",
    [
        pytest.param("", id="empty"),
        pytest.param("\0\x1b", id="not JSON"),
        pytest.param('{"version": 1, "segments": [{"start": 0', id="half written"),
        pytest.param("[" * 100_000, id="too deep"),
        pytest.param("[]", id="a list"),
        pytest.param('{"text": "Hola.", "segments": []}', id="from Whisper"),
        pytest.param('{"version": 1}', id="without phrases"),
        *(
            pytest.param(json.dumps({"version": 1, "segments": phrases}), id=name)
            for name, phrases in WRONG_PHRASES.items()
        ),
        *(
            pytest.param(json.dumps({"version": 1, "segments": [], key: 5}), id=key)
            for key in ("source", "language", "model")
        ),
        # No system has it in the name of a file, and what opens it would not expect it
        pytest.param(
            '{"version": 1, "segments": [], "source": "a\\u0000b.mp4"}',
            id="a null character in the source",
        ),
    ],
)
def test_says_when_a_file_is_not_a_transcript(tmp_path: Path, content: str) -> None:
    path = tmp_path / "charla.json"
    path.write_text(content)

    with pytest.raises(ExportError, match=r"charla\.json is not a transcript"):
        load_json(path)


def test_says_when_it_cannot_read_the_file(tmp_path: Path) -> None:
    with pytest.raises(ExportError, match=r"Could not read .*charla\.json"):
        load_json(tmp_path / "charla.json")
