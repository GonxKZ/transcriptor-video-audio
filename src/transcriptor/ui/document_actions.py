"""What can be done with a transcription. The window only knows when to ask for it."""

from collections.abc import Callable
from pathlib import Path
from typing import Any

from PySide6.QtWidgets import QFileDialog, QMainWindow, QMenu, QMessageBox

from ..audio.player import AudioPlayer
from .editor import Segment, TranscriptionEditor, Word
from .pipeline_bridge import Pipeline


def read_segments(sentences: list[dict[str, Any]]) -> list[Segment]:
    """Turn what the pipeline gives into what the editor shows.

    The pipeline may not say how sure it is of a word, or who says it. Then the editor
    does not know it either.
    """
    segments: list[Segment] = []
    for number, sentence in enumerate(sentences):
        words: list[dict[str, Any]] = sentence.get("words") or []
        segments.append(
            Segment(
                id=number,
                start_time=sentence["start"],
                end_time=sentence["end"],
                text=sentence["text"],
                words=[
                    Word(
                        text=word["word"],
                        start_time=word["start"],
                        end_time=word["end"],
                        confidence=word.get("score"),
                        speaker=word.get("speaker"),
                    )
                    for word in words
                ],
            )
        )
    return segments


class DocumentActions:
    """Opens, closes and exports the transcription that the window shows.

    The player and the pipeline are for what is still to come: playing a part of the
    transcription and opening one that was saved.
    """

    def __init__(
        self,
        window: QMainWindow,
        editor: TranscriptionEditor,
        player: AudioPlayer,
        pipeline: Pipeline,
    ) -> None:
        self._window = window
        self._editor = editor
        self._player = player
        self._pipeline = pipeline
        self._file_path = ""

    def populate(self, menu: QMenu) -> None:
        """Add to a menu what can be done with the transcription."""
        editor = self._editor
        export_menu = menu.addMenu("&Export")
        export_menu.addAction(
            "Export as SRT...",
            lambda: self._export("SRT", "SubRip Subtitle files", editor.export_srt),
        )
        export_menu.addAction(
            "Export as VTT...",
            lambda: self._export("VTT", "WebVTT files", editor.export_vtt),
        )

    def open_result(
        self, file_path: str, segments: list[dict[str, Any]], details: dict[str, Any]
    ) -> None:
        """Show what the pipeline has understood of a file."""
        self._file_path = file_path
        self._editor.load_transcription(read_segments(segments))

    def confirm_close(self) -> bool:
        """Tell whether the transcription can go away.

        It always can: the corrections cannot be saved yet, so there is nothing to ask.
        """
        return True

    def close(self) -> None:
        """Leave the editor empty for another file."""
        self._editor.load_transcription([])

    def _export(self, kind: str, names: str, write: Callable[[str], None]) -> None:
        """Ask where to write the subtitles, and write them there."""
        if not self._editor.segments:
            QMessageBox.warning(
                self._window, "Export Error", "There is no transcription to export."
            )
            return
        extension = kind.lower()
        file_path, _ = QFileDialog.getSaveFileName(
            self._window,
            f"Export {kind}",
            f"{Path(self._file_path).stem}.{extension}",
            f"{names} (*.{extension})",
        )
        if file_path:
            write(file_path)
            self._window.statusBar().showMessage(f"Exported to {file_path}")
