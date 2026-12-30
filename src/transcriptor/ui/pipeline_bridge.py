"""What goes between the window and the pipeline, which works in other threads."""

from collections.abc import Callable
from dataclasses import replace
from typing import Protocol

from PySide6.QtCore import QObject, Signal

from ..pipeline.streaming import ProcessingStage, ProcessingState
from ..utils.config import AppSettings


class Pipeline(Protocol):
    """What the window asks of the pipeline."""

    def set_progress_callback(
        self, callback: Callable[[ProcessingState], None], /
    ) -> None: ...
    def set_settings(self, settings: AppSettings, /) -> None: ...
    def start_workers(self) -> None: ...
    def stop_workers(self) -> None: ...
    def start_processing(self, file_path: str, /) -> None: ...
    def prepare_audio(self, file_path: str, /) -> None: ...


def describe(state: ProcessingState) -> str:
    """Say in words how a file is going."""
    stage = state.stage.value.replace("_", " ").capitalize()
    return state.message or f"{stage}: {state.status}"


class PipelineBridge(QObject):
    """Turns what the pipeline says into signals for the thread of the window.

    The pipeline works on every file that is added and the window only looks at one, so
    the bridge remembers what has been said of the jobs that have not ended.
    """

    progress_updated = Signal(ProcessingState)  # every notice of a job, as it comes
    audio_ready = Signal(str, str)  # the file and its WAV
    # The file, its sentences and the details. As objects, because Qt would translate a
    # list and a dictionary into its own
    processing_finished = Signal(str, object, object)
    processing_stopped = Signal(str, str)  # the file and why its job has not ended

    _heard = Signal(ProcessingState)

    def __init__(self, pipeline: Pipeline, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._pipeline = pipeline
        # The last notice of each stage of the jobs that have not ended
        self.jobs: dict[str, dict[ProcessingStage, ProcessingState]] = {}
        # Between threads, Qt leaves a signal waiting for the one that receives it
        self._heard.connect(self._tell)
        pipeline.set_progress_callback(self._hear)

    def start(self, file_path: str) -> None:
        """Ask for the transcription of a file, or say again how its job is going."""
        if file_path in self.jobs:
            for state in list(self.jobs[file_path].values()):
                self._tell(state)
        else:
            self.jobs[file_path] = {}
            self._pipeline.start_processing(file_path)

    def _hear(self, state: ProcessingState) -> None:
        # The thread that calls this may change the state before the window looks at it
        self._heard.emit(replace(state))

    def _tell(self, state: ProcessingState) -> None:
        file_path, stage = state.file_path, state.stage
        done = state.status == "completed"
        stopped = state.status in ("failed", "cancelled")
        finished = done and stage == ProcessingStage.EXPORT
        going_on = file_path in self.jobs
        if stopped or finished:
            self.jobs.pop(file_path, None)
        elif going_on:
            self.jobs[file_path][stage] = state

        # After the end only the sound may come, and how the job ended is still true
        if going_on:
            self.progress_updated.emit(state)
        if stopped:
            self.processing_stopped.emit(file_path, state.error or describe(state))
        elif finished:
            self.processing_finished.emit(
                file_path, state.result or [], state.details or {}
            )
        elif done and stage == ProcessingStage.EXTRACT_AUDIO:
            self.audio_ready.emit(file_path, state.result)
