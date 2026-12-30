"""The way of a file from the moment when it is added until its text is ready.

Two threads do it, and each one leaves the heavy work to a process of its own. The
first answers at once if the file is already done, and the second transcribes the rest,
one after another. The window only gives orders and listens, so it never waits.
"""

import errno
import logging
import shutil
import tempfile
import threading
import time
import traceback
from collections import deque
from collections.abc import Callable, Generator, Iterable
from contextlib import closing, contextmanager, suppress
from dataclasses import asdict, dataclass, field, replace
from enum import Enum
from pathlib import Path
from typing import Any

from ..audio.extraction import ExtractedAudio, extract_audio
from ..transcription import Sentence, models
from ..transcription.worker import (
    EngineFactory,
    Extract,
    Heard,
    Listening,
    Progress,
    Task,
    TaskCancelled,
    TaskError,
    Transcribe,
    Worker,
    create_engine,
)
from ..utils.config import AppSettings
from . import jobs

logger = logging.getLogger(__name__)

IDLE = 5 * 60  # seconds that a process stays with nothing to do
EXTRACTION = 0.05  # how much of the whole job it is
LOADING = 0.1  # how much of the transcription it is to get the model


class ProcessingStage(Enum):
    """Stages of a job. Nobody does all of them yet."""

    EXTRACT_AUDIO = "extract_audio"
    VAD_SEGMENTATION = "vad_segmentation"
    TRANSCRIPTION = "transcription"
    ALIGNMENT = "alignment"
    DIARIZATION = "diarization"
    MERGE_SEGMENTS = "merge_segments"
    EXPORT = "export"


@dataclass(frozen=True)
class ProcessingState:
    """How a file is going at some moment."""

    file_path: str
    stage: ProcessingStage
    status: str  # pending, running, paused, completed, failed or cancelled
    progress: float  # of the stage, from 0 to 1
    result: Any | None = None  # the WAV of the extraction, the sentences of the export
    error: str | None = None  # what has happened and what to do, for the user
    timestamp: float = 0.0
    overall: float | None = None  # of the whole job, from 0 to 1. It never goes back
    message: str | None = None  # for the user
    # Any of language, model, device, duration, warnings and traceback
    details: dict[str, Any] | None = None


class ProcessingError(Exception):
    """A file has not been transcribed. The message is for the user."""

    details = ""


@dataclass(eq=False)
class _Request:
    """A file that somebody has asked for."""

    path: str
    only_audio: bool = False  # the journal of its job belongs to the engine
    stage: ProcessingStage = ProcessingStage.EXTRACT_AUDIO
    progress: float = 0.0
    overall: float = 0.0
    details: dict[str, Any] = field(default_factory=dict[str, Any])
    job: jobs.Job | None = None
    cancelled: threading.Event = field(default_factory=threading.Event)
    given_up: bool = False  # cancelled by the user, and not because the program closes
    ended: bool = False
    answered: threading.Event = field(default_factory=threading.Event)
    result: list[Sentence] = field(default_factory=list[Sentence])
    error: str | None = None


class _Lane:
    """A thread that attends one request at a time, in the order in which they come."""

    def __init__(
        self,
        name: str,
        worker: Worker,
        attend: Callable[[_Request, Worker], None],
        begin: Callable[[], None] = lambda: None,
    ) -> None:
        self.worker = worker
        self._name = name
        self._attend = attend
        self._begin = begin
        self._waiting: deque[_Request] = deque()
        self._current: _Request | None = None
        self._changed = threading.Condition()
        self._closing = False
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self._closing = False
        if not (self._thread and self._thread.is_alive()):
            self._thread = threading.Thread(
                target=self._run, name=self._name, daemon=True
            )
            self._thread.start()

    def add(self, request: _Request) -> None:
        with self._changed:
            self._waiting.append(request)
            self._changed.notify()

    def requests(self) -> list[_Request]:
        """Return what is not finished, starting with what is being done."""
        with self._changed:
            current = [self._current] if self._current else []
            return [r for r in (*current, *self._waiting) if not r.ended]

    def remove(self, request: _Request) -> bool:
        """Take a request out of the queue. Return whether it was still there."""
        with self._changed:
            found = request in self._waiting
            if found:
                self._waiting.remove(request)
            return found

    def close(self) -> None:
        """Take no more requests. The one in progress has to be cancelled apart."""
        with self._changed:
            self._closing = True
            self._changed.notify()

    def join(self) -> None:
        """Wait for the thread to end, and end its process."""
        if self._thread:
            self._thread.join(1)
        self.worker.stop()

    def _run(self) -> None:
        self._begin()
        while request := self._next():
            self._attend(request, self.worker)

    def _next(self) -> _Request | None:
        with self._changed:
            self._current = None
            while not (self._waiting or self._closing):
                if not self._changed.wait(IDLE if self.worker.running else None):
                    self.worker.stop()
            if not self._closing:
                self._current = self._waiting.popleft()
            return self._current


class StreamingPipeline:
    """Takes files to their transcription, one by one and without blocking anybody.

    Each sentence is saved when it is recognized, and a job that was left halfway goes
    on from the last one. The callbacks can be called from any thread.
    """

    def __init__(
        self,
        workspace_dir: str | Path,
        settings: AppSettings,
        *,
        engine_factory: EngineFactory | None = None,
    ) -> None:
        self.workspace_dir = Path(workspace_dir)
        self.workspace_dir.mkdir(parents=True, exist_ok=True)
        self.settings = replace(settings)
        create = engine_factory or create_engine
        self._reception = _Lane("reception", Worker(create), self._receive, self._clean)
        self._engine = _Lane("engine", Worker(create), self._transcribe)
        self._lanes = (self._reception, self._engine)  # in the order of a request
        self._folders: dict[str, Path] = {}
        self._paused = False
        self._pause_changed = threading.Condition()
        self._on_progress: Callable[[ProcessingState], None] | None = None
        self._on_completion: Callable[[str, Any], None] | None = None

    # What the window can ask for

    def set_progress_callback(
        self, callback: Callable[[ProcessingState], None]
    ) -> None:
        """Set who hears how the files are going."""
        self._on_progress = callback

    def set_completion_callback(self, callback: Callable[[str, Any], None]) -> None:
        """Set who gets the sentences of each file."""
        self._on_completion = callback

    def set_settings(self, settings: AppSettings) -> None:
        """Change the settings, from the next job on."""
        self.settings = replace(settings)

    def start_workers(self) -> None:
        """Start to attend requests. There is no process until the first file."""
        for lane in self._lanes:
            lane.start()

    def stop_workers(self) -> None:
        """Stop at once. What has been done is saved, to go on another day."""
        for lane in self._lanes:
            lane.close()
        for lane in self._lanes:
            for request in lane.requests():
                self._cancel(lane, request)
        for lane in self._lanes:
            lane.join()

    def start_processing(self, file_path: str) -> None:
        """Transcribe a file when its turn comes, or give what was saved of it."""
        self._ask_for(file_path)

    def process_file(self, file_path: str) -> list[Sentence]:
        """Transcribe a file and wait for its sentences."""
        self.start_workers()
        request = self._ask_for(file_path)
        request.answered.wait()
        if request.error:
            raise ProcessingError(request.error)
        return request.result

    def prepare_audio(self, file_path: str) -> None:
        """Extract the audio of a file if it is not there, and nothing else."""
        self._ask_for_audio(file_path)

    def cancel(self, file_path: str) -> None:
        """Stop working on a file, without offering to go on another day."""
        found = False
        for lane in self._lanes:
            for request in lane.requests():
                if request.path == file_path:
                    request.given_up = not request.only_audio
                    found = found or request.given_up
                    self._cancel(lane, request)
        if not found:
            self._give_up(file_path)

    def pause(self) -> None:
        """Stop when the sentence in progress ends."""
        self._set_pause(True)

    def resume(self) -> None:
        """Go on after a pause."""
        self._set_pause(False)

    def unfinished(self) -> list[str]:
        """Return the files that were left halfway, starting with the oldest job."""
        busy = {request.path for request in self._requests() if not request.only_audio}
        paths = (job.source for job in jobs.unfinished(self.workspace_dir))
        return [path for path in paths if path not in busy and Path(path).is_file()]

    def job_dir(self, file_path: str) -> Path:
        """Return the folder where the work on a file is kept."""
        if file_path in self._folders:
            return self._folders[file_path]
        return self.workspace_dir / jobs.fingerprint(file_path, self._effective())

    def workspace_size(self) -> int:
        """Return how many bytes the audio and the transcriptions take."""
        return jobs.size(self.workspace_dir)

    def clear_workspace(self) -> int:
        """Delete all the work except the one in progress. Return the bytes it frees."""
        busy = {request.job.folder for request in self._requests() if request.job}
        return jobs.clear(self.workspace_dir, busy)

    # The orders

    def _requests(self) -> list[_Request]:
        """Return all that is not finished."""
        return [request for lane in self._lanes for request in lane.requests()]

    def _ask_for(self, path: str) -> _Request:
        """Put a file in the queue, unless it is already on its way."""
        for request in self._requests():
            if request.path == path and not request.only_audio:
                return request
        request = _Request(path)
        self._reception.add(request)
        return request

    def _ask_for_audio(self, path: str, overall: float = 0.0) -> None:
        """Put the audio of a file in the queue, unless somebody has already done it."""
        if not any(r.only_audio and r.path == path for r in self._requests()):
            self._reception.add(_Request(path, only_audio=True, overall=overall))

    def _cancel(self, lane: _Lane, request: _Request) -> None:
        """Take a request out of its lane, or stop it if it is being attended."""
        lane.worker.cancel(request.cancelled)
        with self._pause_changed:
            self._pause_changed.notify_all()
        if lane.remove(request):
            self._drop(request)

    def _set_pause(self, paused: bool) -> None:
        with self._pause_changed:
            self._paused = paused
            self._pause_changed.notify_all()

    # What each thread does

    def _receive(self, request: _Request, worker: Worker) -> None:
        """Give a file that is already done, and leave the others for the engine."""
        with self._answering(request):
            settings = self._effective()
            job = self._open(request, settings)
            if request.only_audio:
                self._extract(request, job, settings, worker)
            elif job.status == "completed":
                self._give_up(request.path, instead=job)
                self._give(request, job)
            else:
                self._tell(request, "pending", "Waiting for its turn")
                self._engine.add(request)
                # Somebody may have cancelled it when it was in neither of the queues
                if request.cancelled.is_set() and self._engine.remove(request):
                    raise TaskCancelled

    def _transcribe(self, request: _Request, worker: Worker) -> None:
        """Do what is left of a job, with the settings that there are now."""
        with self._answering(request):
            self._wait_if_paused(request)
            settings = self._effective()
            job = self._open(request, settings)
            self._give_up(request.path, instead=job)
            if job.status != "completed":
                job.write(status="running", source=request.path)
                self._extract(request, job, settings, worker)
                self._listen(request, job, settings, worker)
                job.write(status="completed")
            self._give(request, job)

    def _clean(self) -> None:
        """Leave the folder of the jobs as somebody who opens the program wants it."""
        try:
            jobs.clean(self.workspace_dir)
        except OSError as error:
            logger.warning("The old audio could not be deleted: %s", error)

    # The steps of a job

    def _open(self, request: _Request, settings: AppSettings) -> jobs.Job:
        """Find what is saved of a file with some settings."""
        try:
            name = jobs.fingerprint(request.path, settings)
        except FileNotFoundError as error:
            raise ProcessingError(
                "The file does not exist. It may have been moved, renamed or deleted."
            ) from error
        except shutil.SpecialFileError as error:
            raise ProcessingError(
                "This is not a file, but a folder or a device."
            ) from error
        except OSError as error:
            raise ProcessingError(
                f"The file cannot be read ({error.strerror}). Check its permissions "
                "and the disk where it is."
            ) from error
        job = request.job = jobs.Job(self.workspace_dir / name)
        self._folders[request.path] = job.folder
        request.details = {"model": settings.model_size, **job.details}
        request.details["warnings"] = [*_missing(settings), *job.warnings]
        return job

    def _extract(
        self, request: _Request, job: jobs.Job, settings: AppSettings, worker: Worker
    ) -> None:
        """Get the audio of a file, unless it is already there."""
        if not job.wav.exists():
            self._tell(request, "running", "Extracting the audio")
            job.folder.mkdir(parents=True, exist_ok=True)
            # In a folder of its own, because the other thread may want the same audio,
            # and because this way nothing is left behind if somebody cancels
            with tempfile.TemporaryDirectory(
                dir=job.folder, ignore_cleanup_errors=True
            ) as folder:
                wav = Path(folder, jobs.WAV)
                louder = settings.normalize_loudness
                task = Extract(extract_audio, request.path, wav, louder)
                self._follow(request, job, worker, task)
                if not job.wav.exists():
                    wav.replace(job.wav)
        self._tell_audio(request, job)

    def _listen(
        self, request: _Request, job: jobs.Job, settings: AppSettings, worker: Worker
    ) -> None:
        """Get the sentences that are left."""
        request.stage, request.progress = ProcessingStage.TRANSCRIPTION, 0.0
        self._wait_if_paused(request)
        self._tell(request, "running", "Preparing the transcription")
        task = Transcribe(
            audio=job.wav,
            settings=settings,
            language=job.details.get("language") or settings.language,
            start_at=job.sentences[-1]["end"] if job.sentences else 0.0,
        )
        self._follow(request, job, worker, task)

    def _follow(
        self, request: _Request, job: jobs.Job, worker: Worker, task: Task
    ) -> None:
        """Have a task done. Save what comes out of it and tell the window."""
        with closing(worker.run(task, request.cancelled)) as notices:
            for notice in notices:
                if isinstance(notice, Progress):
                    whole = LOADING if isinstance(task, Transcribe) else 1.0
                    done = whole * notice.done
                    self._tell(request, "running", notice.message, progress=done)
                elif isinstance(notice, ExtractedAudio):
                    self._warn(request, job, notice.warnings)
                elif isinstance(notice, Listening):
                    details = asdict(notice)
                    job.write(details=details)
                    request.details |= details
                    self._tell_position(request, job)
                elif isinstance(notice, Heard):
                    job.write(sentence=notice.sentence)
                    self._tell_position(request, job)
                    self._wait_if_paused(request)
                else:
                    job.write(details={"device": notice.device})
                    request.details["device"] = notice.device
                    self._warn(request, job, notice.warnings)

    def _give(self, request: _Request, job: jobs.Job) -> None:
        """Hand over the sentences of a finished job."""
        saved_before = request.stage is ProcessingStage.EXTRACT_AUDIO
        if saved_before and job.wav.exists():
            self._tell_audio(request, job)
        if not job.wav.exists():
            # The text does not wait for a sound that was deleted
            self._ask_for_audio(request.path, overall=1.0)
        request.stage = ProcessingStage.EXPORT
        request.result = job.sentences
        message = "Transcription finished" if job.sentences else "No speech found"
        self._tell(request, "completed", message, progress=1.0, result=job.sentences)

    def _give_up(self, path: str, instead: jobs.Job | None = None) -> None:
        """Forget the unfinished jobs of a file, except the one that goes on now.

        A full disk only means that they will be offered again.
        """
        with suppress(OSError):
            for job in jobs.unfinished(self.workspace_dir):
                goes_on = instead and job.folder == instead.folder
                if job.source == path and not goes_on:
                    job.write(status="cancelled")

    def _wait_if_paused(self, request: _Request) -> None:
        if self._paused:
            self._tell(request, "paused", "Paused")
            with self._pause_changed:
                self._pause_changed.wait_for(
                    lambda: not self._paused or request.cancelled.is_set()
                )
            if request.cancelled.is_set():
                raise TaskCancelled
            self._tell(request, "running", "Resuming")

    # The answers

    @contextmanager
    def _answering(self, request: _Request) -> Generator[None]:
        """Say how a request ends when it does not end well, whatever happens."""
        try:
            yield
        except TaskCancelled:
            self._drop(request)
        except (ProcessingError, TaskError) as error:
            self._fail(request, str(error), error.details)
        except OSError as error:
            # The original file has already been read, so this is the folder of the job
            reason = (
                "The disk is full. Free some space"
                if error.errno == errno.ENOSPC
                else f"The work cannot be saved ({error.strerror}). Check the disk"
            )
            message = f"{reason} and add the file again, to go on from the same place."
            self._fail(request, message, traceback.format_exc())
        except Exception as error:
            what = f"{type(error).__name__}: {error}"
            message = f"Something unexpected has gone wrong ({what})."
            self._fail(request, message, traceback.format_exc())

    def _fail(self, request: _Request, message: str, details: str) -> None:
        logger.error("%a failed: %s\n%s", request.path, message, details)
        job = None if request.only_audio else request.job
        if job and job.status == "running":
            with suppress(OSError):
                job.write(status="failed")
        if details:
            request.details["traceback"] = details
        request.error = message
        self._tell(request, "failed", message, error=message)

    def _drop(self, request: _Request) -> None:
        """Say that a request is cancelled, and that nobody wants to go on with it."""
        if request.given_up:
            self._give_up(request.path)
        request.error = "The transcription was cancelled."
        self._tell(request, "cancelled", "Cancelled")

    def _warn(self, request: _Request, job: jobs.Job, warnings: Iterable[str]) -> None:
        """Keep, only once, what the user has to know of a job that goes on."""
        known = request.details["warnings"]
        new = [warning for warning in warnings if warning not in known]
        if new and not request.only_audio:
            job.write(warnings=new)
        request.details["warnings"] = [*known, *new]

    def _tell_audio(self, request: _Request, job: jobs.Job) -> None:
        message, wav = "The audio is ready", str(job.wav)
        self._tell(request, "completed", message, progress=1.0, result=wav)

    def _tell_position(self, request: _Request, job: jobs.Job) -> None:
        """Tell how far the transcription has got."""
        duration = job.details["duration"]
        end = job.sentences[-1]["end"] if job.sentences else 0.0
        heard = min(1.0, end / duration) if duration else 0.0
        done = LOADING + (1 - LOADING) * heard
        self._tell(request, "running", "Transcribing", progress=done)

    def _tell(
        self,
        request: _Request,
        status: str,
        message: str,
        *,
        progress: float | None = None,
        result: Any = None,
        error: str | None = None,
    ) -> None:
        """Tell whoever listens how a request is going."""
        if progress is not None:
            request.progress = progress
        done = request.progress
        if not request.only_audio:
            before, after = {
                ProcessingStage.EXTRACT_AUDIO: (0.0, EXTRACTION),
                ProcessingStage.TRANSCRIPTION: (EXTRACTION, 1.0),
            }.get(request.stage, (1.0, 1.0))
            done = before + (after - before) * done
        request.overall = max(request.overall, done)
        state = ProcessingState(
            file_path=request.path,
            stage=request.stage,
            status=status,
            progress=request.progress,
            result=result,
            error=error,
            timestamp=time.time(),
            overall=request.overall,
            message=message,
            details=dict(request.details),
        )
        exported = status == "completed" and request.stage is ProcessingStage.EXPORT
        # Before telling it: whoever hears it can ask for the same file again
        request.ended = (
            exported
            or status in {"failed", "cancelled"}
            or (request.only_audio and status == "completed")
        )
        _call(self._on_progress, state)
        if exported:
            _call(self._on_completion, request.path, result)
        if request.ended:
            request.answered.set()

    def _effective(self) -> AppSettings:
        """Return the settings that a job would have now, once they are checked."""
        settings = self.settings
        name = models.choose(settings.model_size, settings.backend)
        if name not in models.MODELS:
            raise ProcessingError(
                f"There is no model called {name}. Choose another one in the settings."
            )
        language = (settings.language or "").strip().lower() or None
        if language and language not in models.MODELS[name].languages:
            raise ProcessingError(
                f'"{language}" is not the code of a language that the model knows. '
                "Correct it in the settings, or leave it empty to detect the language."
            )
        return replace(settings, model_size=name, language=language)


def _call(callback: Callable[..., None] | None, *arguments: Any) -> None:
    """Call who listens. If it fails, the rest of the files have to go on."""
    if callback:
        try:
            callback(*arguments)
        except Exception:
            logger.exception("Somebody who listens to the pipeline has failed")


def _missing(settings: AppSettings) -> list[str]:
    """Say what the settings ask for and this version does not do yet."""
    missing: list[str] = []
    if settings.use_word_alignment:
        missing.append(
            "The settings ask to align the words, which this version cannot do yet. "
            "Their times are the ones of the speech engine."
        )
    if settings.use_diarization:
        missing.append(
            "The settings ask to tell the speakers apart, which this version cannot do "
            "yet."
        )
    return missing
