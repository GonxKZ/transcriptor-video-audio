"""The editor that shows the transcription."""

import pytest
from pytestqt.qtbot import QtBot

from transcriptor.ui.editor import Segment, TranscriptionEditor, Word


@pytest.fixture
def editor(qtbot: QtBot) -> TranscriptionEditor:
    """An editor that shows one segment of two words."""
    editor = TranscriptionEditor()
    qtbot.addWidget(editor)
    words = [Word("Hello", 0.0, 0.5, 0.95), Word("world", 0.5, 1.0, 0.98)]
    editor.load_transcription([Segment(0, 0.0, 1.0, words, "Hello world")])
    return editor


def test_shows_every_word_in_the_text_and_in_the_tree(
    editor: TranscriptionEditor,
) -> None:
    segment = editor.segments_tree.topLevelItem(0)

    assert editor.get_transcription_text().strip() == "Hello world"
    assert segment is not None
    assert segment.text(4) == "Hello world"
    assert [segment.child(i).text(4) for i in range(segment.childCount())] == [
        "Hello",
        "world",
    ]


@pytest.mark.parametrize(
    ("vtt_format", "expected"), [(False, "01:01:01,123"), (True, "01:01:01.123")]
)
def test_writes_the_times_as_each_format_wants(
    editor: TranscriptionEditor, vtt_format: bool, expected: str
) -> None:
    assert editor.format_timestamp(3661.123, vtt_format=vtt_format) == expected
