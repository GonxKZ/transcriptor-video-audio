"""The process that works on the files, and how the program talks to it.

It is apart from the program because nothing else can stop a model in the middle of a
calculation, because a crash in there does not take the window with it, and because its
memory goes back to the computer when it ends.
"""

import multiprocessing
import os
import signal
import threading
import traceback
from collections.abc import Callable, Generator
from dataclasses import dataclass
from multiprocessing.connection import Connection, wait
from multiprocessing.context import SpawnProcess
from pathlib import Path

from ..audio.extraction import ExtractedAudio, ExtractionError
from ..utils.config import AppSettings
from . import Engine, EngineError, Report, Sentence, devices, models

type EngineFactory = Callable[[AppSettings, Report], Engine]


@dataclass(frozen=True)
class Extract:
    """The task of getting the audio of a file."""

    extract: Callable[..., ExtractedAudio]  # it travels by its name
    source: str
    target: Path
    normalize: bool


@dataclass(frozen=True)
class Transcribe:
    """The task of turning a WAV into text, from a given second onwards."""

    audio: Path
    settings: AppSettings
    language: str | None
    start_at: float


@dataclass(frozen=True)
class Progress:
    """What the process is doing, and how much of it is done, from 0 to 1."""

    message: str
    done: float


@dataclass(frozen=True)
class Listening:
    """The model is loaded and has started with the audio."""

    language: str | None
    duration: float
    model: str
    device: str


@dataclass(frozen=True)
class Heard:
    """A sentence. The process waits until somebody asks for the next one."""

    sentence: Sentence


@dataclass(frozen=True)
class Finished:
    """The end of a transcription. A card that fails may have changed the device."""

    device: str
    warnings: tuple[str, ...]


@dataclass(frozen=True)
class Failed:
    """A task that has gone wrong, in words for the user, and where it was."""

    message: str
    traceback: str


type Task = Extract | Transcribe
type Notice = Progress | ExtractedAudio | Listening | Heard | Finished


class TaskError(Exception):
    """A task has not been finished. The message is for the user."""

    def __init__(self, message: str, details: str = "") -> None:
        super().__init__(message)
        self.details = details


class TaskCancelled(Exception):
    """Somebody has cancelled a task."""


class Worker:
    """The process, as the rest of the program sees it.

    It starts with the first task and stays for the ones that come later, because the
    model takes long to load.
    """

    def __init__(self, create_engine: EngineFactory) -> None:
        self._create_engine = create_engine
        self._lock = threading.Lock()
        self._process: SpawnProcess | None = None
        self._connection: Connection | None = None
        self._current: threading.Event | None = None

    @property
    def running(self) -> bool:
        return self._process is not None

    def run(self, task: Task, cancelled: threading.Event) -> Generator[Notice]:
        """Give what the process says while it does a task, until it finishes it.

        ``cancelled`` is what ``cancel`` needs to stop this task and no other.
        """
        working = False
        try:
            connection, process = self._send(task, cancelled)
            working = True
            while working:
                # On Windows, the program has a copy of the other end until the process
                # takes it. If the process ends before, recv would wait for ever
                wait([connection, process.sentinel])
                if not connection.poll():
                    raise EOFError
                notice: Notice | Failed = connection.recv()
                working = not isinstance(notice, (ExtractedAudio, Finished, Failed))
                if isinstance(notice, Failed):
                    raise TaskError(notice.message, notice.traceback)
                yield notice
                if isinstance(notice, Heard):
                    connection.send(None)
        except (EOFError, OSError) as error:
            if cancelled.is_set():
                raise TaskCancelled from error
            raise TaskError(self._last_words(task), traceback.format_exc()) from error
        finally:
            with self._lock:
                self._current = None
            if working:
                # It has broken, or it waits for an answer that nobody will give it
                self.stop()

    def cancel(self, cancelled: threading.Event) -> None:
        """Stop a task at once, or do not let it start. Any thread can call this."""
        with self._lock:
            cancelled.set()
            if self._current is cancelled:
                self._kill()

    def stop(self) -> None:
        """End the process, which gives its memory back."""
        with self._lock:
            self._kill()

    def _kill(self) -> None:
        if self._process:
            self._process.kill()
            self._process.join()
        self._process = self._connection = None

    def _send(
        self, task: Task, cancelled: threading.Event
    ) -> tuple[Connection, SpawnProcess]:
        """Give a task to the process, after starting it if there is none."""
        with self._lock:
            if cancelled.is_set():
                raise TaskCancelled
            if not (self._process and self._connection and self._process.is_alive()):
                context = multiprocessing.get_context("spawn")
                connection, other_end = context.Pipe()
                process = context.Process(
                    target=serve, args=(other_end, self._create_engine), daemon=True
                )
                process.start()
                other_end.close()  # the process has its own
                self._process, self._connection = process, connection
            self._current = cancelled
            self._connection.send(task)
            return self._connection, self._process

    def _last_words(self, task: Task) -> str:
        """Explain that the process has died in the middle of a task."""
        code = "unknown"
        with self._lock:
            if self._process:
                self._process.join(1)
                code = str(self._process.exitcode)
        if isinstance(task, Extract):
            return (
                f"The extraction of the audio stopped unexpectedly (code {code}). The "
                "file may be damaged. Try with another copy."
            )
        return (
            f"The speech engine stopped unexpectedly (code {code}). Add the file again "
            "to go on from there. If it happens again, choose a smaller model in the "
            "settings."
        )


def create_engine(settings: AppSettings, report: Report) -> Engine:
    """Load the model of the settings, which is downloaded the first time."""
    from .faster_whisper import FasterWhisperTranscriber

    device = devices.choose(settings.backend)
    folder = models.download(settings.model_size, report)
    report(f"Loading the model {settings.model_size}", 1.0)
    compute_type: str = getattr(settings, "compute_type", "auto")
    engine = FasterWhisperTranscriber(folder, settings.model_size, device, compute_type)
    if settings.backend.startswith("cuda") and device.name == "cpu":
        engine.warnings.append(
            "This computer has no NVIDIA card that can be used, so the processor did "
            "the work."
        )
    return engine


def serve(connection: Connection, create_engine: EngineFactory) -> None:
    """Do the tasks that arrive, one after another. The process does nothing else."""
    # Ctrl+C reaches every process of the terminal, and the program answers for this one
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    threading.Thread(target=_end_with_the_program, daemon=True).start()
    # faster-whisper makes progress bars that nobody sees, and they share a lock of the
    # system. If this process is killed, that lock stays there and Python complains
    from tqdm import tqdm

    tqdm.set_lock(threading.RLock())  # pyright: ignore[reportUnknownMemberType]
    engine: Engine | None = None
    loaded: tuple[str, ...] = ()

    def report(message: str, done: float) -> None:
        connection.send(Progress(message, done))

    def report_extraction(done: float) -> None:
        report("Extracting the audio", done)

    while True:
        try:
            task: Task = connection.recv()
        except EOFError:
            return
        try:
            if isinstance(task, Extract):
                audio = task.extract(
                    task.source,
                    task.target,
                    normalize=task.normalize,
                    on_progress=report_extraction,
                )
                connection.send(audio)
            else:
                asked = (
                    task.settings.model_size,
                    task.settings.backend,
                    getattr(task.settings, "compute_type", "auto"),
                )
                if engine is None or asked != loaded:
                    engine = None  # before loading another, to give its memory back
                    engine = create_engine(task.settings, report)
                    loaded = asked
                _transcribe(engine, task, connection)
        except Exception as error:
            if isinstance(task, Transcribe):
                engine = None  # nobody knows how it has been left
            connection.send(Failed(_explain(error), traceback.format_exc()))


def _transcribe(engine: Engine, task: Transcribe, connection: Connection) -> None:
    """Send the sentences of a WAV, each one when the last one has been saved."""
    found = engine.transcribe(
        task.audio,
        language=task.language,
        beam_size=task.settings.beam_size,
        start_at=task.start_at,
    )
    connection.send(
        Listening(found.language, found.duration, engine.model, engine.device)
    )
    for sentence in found.segments:
        connection.send(Heard(sentence))
        connection.recv()
    connection.send(Finished(engine.device, tuple(engine.warnings)))


def _explain(error: Exception) -> str:
    """Tell the user what has gone wrong and what to do."""
    if isinstance(error, (ExtractionError, EngineError)):
        return str(error)
    if isinstance(error, MemoryError):
        return (
            "This computer has run out of memory. Close other programs or choose a "
            "smaller model in the settings."
        )
    return (
        f"Something unexpected has gone wrong ({type(error).__name__}: {error}). Add "
        "the file again to go on from where it stopped."
    )


def _end_with_the_program() -> None:
    """End this process at once if somebody kills the program.

    Nobody would be left to stop it, and it would go on with a calculation of hours.
    """
    if program := multiprocessing.parent_process():
        wait([program.sentinel])
        os._exit(1)
