"""The log of the application, and the errors that somebody has to know about."""

import io
import logging
import os
import platform
import re
import sys
import threading
import time
import traceback
from collections.abc import Callable, Generator
from contextlib import contextmanager, suppress
from importlib.metadata import version
from logging.handlers import RotatingFileHandler
from types import TracebackType

from .paths import logs_dir

LOG = logging.getLogger("transcriptor")
CONSOLE = logging.getLogger("transcriptor.console")

MAX_BYTES = 1_000_000  # of each file
OLDER_FILES = 3
LONGEST = 20_000  # characters of one entry
PAUSE = 60  # seconds without an error for it to be shown again

UNEXPECTED = (
    "Something has failed that Transcriptor did not expect. You can go on, but what "
    "you were doing may be unfinished."
)
HUGGING_FACE_TOKEN = re.compile(r"\b(?:hf|api_org)_(?:[a-z]+_)?[A-Za-z0-9]{20,}[\w.-]*")

# Shows a message to the person, with the details that they can copy
type Teller = Callable[[str, str], None]


def report(message: str, error: BaseException | None = None) -> None:
    """Write something down and show it to the person too, from any thread."""
    level = logging.ERROR if error else logging.WARNING
    LOG.log(level, message, exc_info=error, extra={"show": True})


@contextmanager
def recording(tell: Teller) -> Generator[None]:
    """Keep what the program says in a file, and report the errors nobody handles.

    `tell` is called in the thread where each thing happens.
    """
    handlers: list[logging.Handler] = [_Screen(tell)]
    if sys.stderr is not None:
        console = logging.StreamHandler()
        console.setLevel(logging.WARNING)
        handlers.append(console)
    no_file = None
    try:
        logs_dir().mkdir(parents=True, exist_ok=True)
        file = RotatingFileHandler(
            logs_dir() / "transcriptor.log",
            # It counts characters, and each one can take up to four bytes
            maxBytes=MAX_BYTES - 4 * LONGEST,
            backupCount=OLDER_FILES,
            encoding="utf-8",
        )
        handlers.append(file)
    except OSError as error:
        no_file = error

    root = logging.getLogger()
    levels = root.level, LOG.level
    streams = sys.stdout, sys.stderr
    hooks = sys.excepthook, threading.excepthook
    complaints = logging.raiseExceptions
    failures = _Failures()

    def in_a_call(
        kind: type[BaseException], error: BaseException, trace: TracebackType | None
    ) -> None:
        # The main thread, and whatever Qt calls from any of its own
        if isinstance(error, Exception):
            failures.add(error)
        else:  # Ctrl+C and sys.exit()
            hooks[0](kind, error, trace)

    def in_a_thread(args: threading.ExceptHookArgs) -> None:
        if isinstance(args.exc_value, Exception):
            failures.add(args.exc_value)
        else:
            hooks[1](args)

    for handler in handlers:
        handler.setFormatter(_Formatter())
        root.addHandler(handler)
    root.setLevel(logging.WARNING)
    LOG.setLevel(logging.INFO)
    if sys.stderr is None:
        # It would complain about a full disk in a console that ends in the same disk
        logging.raiseExceptions = False
    sys.stdout = sys.stdout or _LogStream(logging.INFO)
    sys.stderr = sys.stderr or _LogStream(logging.WARNING)
    sys.excepthook, threading.excepthook = in_a_call, in_a_thread
    try:
        LOG.info(
            "Transcriptor %s, Python %s, %s",
            version("transcriptor-video-audio"),
            platform.python_version(),
            platform.platform(),
        )
        if no_file:
            report(
                f"Transcriptor cannot write its log in {logs_dir()}. If something "
                "fails, only the screen will say it.",
                no_file,
            )
        yield
    finally:
        sys.excepthook, threading.excepthook = hooks
        sys.stdout, sys.stderr = streams
        logging.raiseExceptions = complaints
        root.setLevel(levels[0])
        LOG.setLevel(levels[1])
        for handler in handlers:
            root.removeHandler(handler)
            with suppress(OSError):  # With the disk full, the last line does not fit
                handler.close()


class _Failures:
    """Reports the errors that nobody handles, but not the same one all the time.

    One in the code that paints the window comes back many times per second.
    """

    def __init__(self) -> None:
        self._seen: dict[tuple[object, ...], tuple[int, float]] = {}

    def add(self, error: Exception) -> None:
        # Not the message, which may carry a different number each time
        steps = traceback.walk_tb(error.__traceback__)
        way = (type(error), *((frame.f_code, line) for frame, line in steps))
        now = time.monotonic()
        times, before = self._seen.get(way, (0, now))
        times = times + 1 if now - before < PAUSE else 1
        self._seen[way] = times, now
        if times == 1:
            report(UNEXPECTED, error)
        elif str(times).strip("0") == "1":  # 10, 100, 1000…
            LOG.error("It has happened %d times: %s", times, _summary(error))


class _Screen(logging.Handler):
    """Shows to the person what comes from `report`, and nothing else."""

    def __init__(self, tell: Teller) -> None:
        super().__init__()
        self._tell = tell

    def emit(self, record: logging.LogRecord) -> None:
        if not hasattr(record, "show"):
            return
        message, details = record.getMessage(), ""
        if record.exc_info and (error := record.exc_info[1]):
            message += f"\n\n{_summary(error)}"
            details = "".join(traceback.format_exception(error))
        self._tell(_clean(message), _clean(details))


class _Formatter(logging.Formatter):
    def __init__(self) -> None:
        super().__init__(
            "%(asctime)s %(levelname)s %(threadName)s %(name)s: %(message)s"
        )

    def format(self, record: logging.LogRecord) -> str:
        return _clean(super().format(record))


class _LogStream(io.TextIOBase):
    """Take the place of a console that does not exist: each line goes to the log.

    On Windows, a program with a window has no console, and the libraries that write
    their progress there fail.
    """

    encoding = "utf-8"

    def __init__(self, level: int) -> None:
        super().__init__()
        self._level = level
        self._unfinished = threading.local()

    def write(self, text: str, /) -> int:
        *lines, rest = (getattr(self._unfinished, "text", "") + text).split("\n")
        self._unfinished.text = rest[-LONGEST:]
        for line in lines:
            # A progress bar writes over itself after each \r
            if visible := line.rstrip().rpartition("\r")[2]:
                CONSOLE.log(self._level, "%s", visible)
        return len(text)


def _summary(error: BaseException) -> str:
    """Return the end of the trace, or how it begins if it is very long."""
    text = "".join(traceback.format_exception_only(error)).strip()
    return text if len(text) <= 300 else f"{text[:300]}…"


def _clean(text: str) -> str:
    """Leave out the tokens and the middle of a very long text."""
    # On Linux, the name of a file can carry bytes that are not text
    text = text.encode("utf-8", "backslashreplace").decode("utf-8")
    text = HUGGING_FACE_TOKEN.sub("***", text)
    # Another server of models can ask for a token that looks like anything
    chosen = os.environ.get("HF_TOKEN", "").strip()
    if len(chosen) >= 8:
        text = text.replace(chosen, "***")
    if len(text) > LONGEST:
        half = LONGEST // 2
        missing = len(text) - 2 * half
        text = f"{text[:half]}\n[{missing} characters left out]\n{text[-half:]}"
    return text
