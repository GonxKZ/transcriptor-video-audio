"""What the window says about itself: the guided tour, "What's This?" and About."""

from typing import Any, cast

from PySide6.QtWidgets import QMessageBox, QWidget

from .editor import TranscriptionEditor
from .process_panel import ProcessPanel
from .project_panel import ProjectArea
from .tour import ContextualHelp, TourManager


def explain(
    tour: TourManager,
    contextual_help: ContextualHelp,
    project_area: ProjectArea,
    process_panel: ProcessPanel,
    editor: TranscriptionEditor,
) -> None:
    """Explain each part of the window, in the guided tour and in "What's This?"."""
    steps = [
        (
            project_area.add_file_btn,
            "Add Files",
            "Start by adding audio or video files to transcribe. Click this button to "
            "select files from your computer. "
            "The application supports a wide range of formats including MP3, WAV, MP4, "
            "MOV, AVI, and MKV.",
        ),
        (
            process_panel.waveform,
            "Audio Processing",
            "This panel shows the audio waveform and processing progress. You can "
            "play, pause, and stop audio playback here. "
            "The progress bar indicates the transcription status, and the waveform "
            "visualization helps you navigate through the audio.",
        ),
        (
            editor.segments_tree,
            "Transcription Structure",
            "The left panel shows the transcription structure with segments and words. "
            "Each segment has a start and end time, "
            "and you can see which speaker said what. Click on any segment to jump to "
            "that part of the audio.",
        ),
        (
            editor.text_editor,
            "Transcription Editor",
            "The transcription appears here with precise timing. Words are color-coded "
            "by confidence level and speaker. "
            "You can edit the text directly and adjust timing as needed. Right-click "
            "for additional options.",
        ),
    ]
    texts = [
        (
            project_area.add_file_btn,
            "Click to add audio or video files for transcription.\n"
            "Supported formats: MP3, WAV, MP4, MOV, AVI, MKV, FLAC, M4A, AAC, OGG, "
            "WMA, FLV, WEBM",
        ),
        (
            process_panel.waveform,
            "Visualizes the audio waveform and shows processing progress.\n"
            "Click and drag to navigate through the audio. The highlighted area shows "
            "the current playback position.",
        ),
        (
            process_panel.progress,
            "Shows the transcription progress.\n"
            "The bar fills as the transcription completes. Click 'Pause' to "
            "temporarily stop processing.",
        ),
        (
            editor.segments_tree,
            "Shows the transcription structure with segments and words.\n"
            "Each row represents a segment with timing information. Expand segments to "
            "see individual words.",
        ),
        (
            editor.text_editor,
            "Edit the transcription text directly.\n"
            "Words are color-coded by confidence (orange = medium, red = low). "
            "Right-click for playback and editing options.",
        ),
    ]
    # The module of the tour has no types yet
    for step in steps:
        cast(Any, tour).add_step(*step)
    for part, text in texts:
        cast(Any, contextual_help).add_help_text(part, text)


def show_about(parent: QWidget, name: str) -> None:
    """Say what the application is."""
    QMessageBox.about(
        parent,
        f"About {name}",
        f"{name}\n\n"
        "A high-fidelity transcription application using Whisper, PySide6, and "
        "modern AI techniques.\n\n"
        "Features:\n"
        "• Local processing with Whisper Large v3\n"
        "• Word-level alignment with WhisperX\n"
        "• Speaker diarization with pyannote.audio\n"
        "• Audio preprocessing with FFmpeg\n"
        "• Modern Fluent/WinUI interface\n",
    )
