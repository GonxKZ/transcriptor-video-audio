"""The editor that shows the transcription."""

import pytest
from PySide6.QtCore import Qt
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
    any_row = Qt.MatchFlag.MatchWildcard | Qt.MatchFlag.MatchRecursive
    rows = editor.segments_tree.findItems("*", any_row, 4)

    assert editor.get_transcription_text().strip() == "Hello world"
    assert [row.text(4) for row in rows] == ["Hello world", "Hello", "world"]


@pytest.mark.parametrize(
    ("vtt_format", "expected"), [(False, "01:01:01,123"), (True, "01:01:01.123")]
)
def test_writes_the_times_as_each_format_wants(
    editor: TranscriptionEditor, vtt_format: bool, expected: str
) -> None:
    assert editor.format_timestamp(3661.123, vtt_format=vtt_format) == expected
