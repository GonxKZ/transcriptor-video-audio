"""A pipeline without engines or threads, which says what each test wants."""

from collections.abc import Callable
from enum import Enum
from pathlib import Path
from typing import Any

from transcriptor.pipeline.streaming import ProcessingStage, ProcessingState
from transcriptor.utils.config import AppSettings

# The sentences of a transcription, as the pipeline gives them
type Sentences = list[dict[str, Any]]


class NewStage(Enum):
    """A stage that the window has never heard of."""

    POLISH = "polish_text"


class FakePipeline:
    """Takes the place of ``StreamingPipeline``: the same methods and the same notices.

    It writes down what the window asks for and does nothing else. ``tell``, ``finish``
    and ``fail`` say what the real one would say as it works.
    """

    def __init__(self, workspace_dir: Path = Path("jobs")) -> None:
        self.workspace_dir = workspace_dir
        self.settings: AppSettings | None = None
        self.working = False
        self.paused = False
        self.added: list[str] = []  # each time that a file is added
        self.results: dict[str, tuple[str, Sentences, dict[str, Any]]] = {}
        self._progress: Callable[[ProcessingState], None] | None = None
        self._completion: Callable[[str, Any], None] | None = None

    # What the window can ask for

    def set_progress_callback(
        self, callback: Callable[[ProcessingState], None]
    ) -> None:
        self._progress = callback

    def set_completion_callback(self, callback: Callable[[str, Any], None]) -> None:
        self._completion = callback

    def start_workers(self) -> None:
        self.working = True

    def stop_workers(self) -> None:
        self.working = False

    def set_settings(self, settings: AppSettings) -> None:
        self.settings = settings

    def start_processing(self, file_path: str) -> None:
        """Queue a file or, if it is already done, say its result again."""
        self.added.append(file_path)
        if file_path in self.results:
            self._tell_result(file_path)

    def process_file(self, file_path: str) -> Sentences:
        self.start_processing(file_path)
        return self.results[file_path][1]

    def prepare_audio(self, file_path: str) -> None:
        wav = self.results[file_path][0] if file_path in self.results else "audio.wav"
        self.tell(file_path, ProcessingStage.EXTRACT_AUDIO, "completed", result=wav)

    def cancel(self, file_path: str) -> None:
        self.tell(file_path, ProcessingStage.TRANSCRIPTION, "cancelled")

    def pause(self) -> None:
        self.paused = True

    def resume(self) -> None:
        self.paused = False

    def unfinished(self) -> list[str]:
        return [path for path in self.added if path not in self.results]

    def job_dir(self, file_path: str) -> Path:
        return self.workspace_dir / Path(file_path).stem

    def workspace_size(self) -> int:
        files = (file for file in self.workspace_dir.rglob("*") if file.is_file())
        return sum(file.stat().st_size for file in files)

    def clear_workspace(self) -> int:
        size = self.workspace_size()
        self.results.clear()
        return size

    # What the test makes it say

    def say(self, state: ProcessingState) -> None:
        """Say how a file is going."""
        if self._progress:
            self._progress(state)
        # The real one tells the end of a job twice, once through each callback
        done = state.stage is ProcessingStage.EXPORT and state.status == "completed"
        if done and self._completion:
            self._completion(state.file_path, state.result)

    def tell(
        self,
        file_path: str,
        stage: ProcessingStage,
        status: str = "running",
        **more: Any,
    ) -> None:
        """Say how a file is going, with only what matters to the test."""
        fields: dict[str, Any] = {"progress": 0.0, **more}
        self.say(
            ProcessingState(file_path=file_path, stage=stage, status=status, **fields)
        )

    def finish(
        self,
        file_path: str,
        sentences: Sentences,
        wav: str = "audio.wav",
        **details: Any,
    ) -> None:
        """End the job of a file, whose result is kept for the next time."""
        self.results[file_path] = (wav, sentences, details)
        self.tell(
            file_path,
            ProcessingStage.EXTRACT_AUDIO,
            "completed",
            result=wav,
            overall=0.1,
        )
        self._tell_result(file_path)

    def fail(self, file_path: str, error: str) -> None:
        self.tell(file_path, ProcessingStage.TRANSCRIPTION, "failed", error=error)

    def _tell_result(self, file_path: str) -> None:
        _, sentences, details = self.results[file_path]
        self.tell(
            file_path,
            ProcessingStage.EXPORT,
            "completed",
            result=sentences,
            overall=1.0,
            details=details,
        )
