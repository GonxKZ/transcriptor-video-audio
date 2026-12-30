"""The folder of each job, where its audio and its sentences are kept.

jobs/<fingerprint>/audio.wav   its sound, which can be extracted again
jobs/<fingerprint>/job.jsonl   what has been done, a line for each thing
"""

import hashlib
import json
import os
import re
import shutil
import stat
from collections.abc import Collection, Iterator
from contextlib import suppress
from pathlib import Path
from typing import Any

from ..transcription import Sentence
from ..utils.config import AppSettings

WAV = "audio.wav"
JOURNAL = "job.jsonl"

# To change when the same settings start to give another text: nobody wants the old one
VERSION = 1
PIECE = 64 * 1024
PIECES = 16


def fingerprint(source: str, settings: AppSettings) -> str:
    """Return the name of the folder for a file and some settings.

    It changes with the file and with what changes its text. Reading a film whole takes
    minutes, so this looks at its size, its date and some pieces along it.
    """
    if not stat.S_ISREG(os.stat(source).st_mode):
        # Whoever opens a pipe waits until somebody writes in it
        raise shutil.SpecialFileError(f"{source} is not a regular file")
    with open(source, "rb") as file:
        status = os.fstat(file.fileno())
        everything = (
            VERSION,
            status.st_size,
            status.st_mtime_ns,
            settings.model_size,
            settings.language,
            settings.beam_size,
            getattr(settings, "compute_type", "auto"),
            settings.normalize_loudness,
        )
        digest = hashlib.sha256(repr(everything).encode())
        for start in range(0, status.st_size, max(PIECE, status.st_size // PIECES)):
            file.seek(start)
            digest.update(file.read(PIECE))
    return digest.hexdigest()[:32]


class Job:
    """What is kept of a job. Each change goes at the end of its journal.

    If the program dies while it writes a line, that line is lost and nothing else is.
    """

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.wav = folder / WAV
        self.status = ""  # nothing done, or "running", "completed", "failed"...
        self.source = ""
        self.sentences: list[Sentence] = []
        self.details: dict[str, Any] = {}  # language, duration, model and device
        self.warnings: list[str] = []
        self._journal = folder / JOURNAL
        self._size = 0  # of the lines that are whole
        with suppress(FileNotFoundError):
            for line in self._journal.read_bytes().splitlines(keepends=True):
                record = _parse(line)
                if record is None:
                    break
                self._size += len(line)
                self._apply(record)

    def write(self, **record: Any) -> None:
        """Save something and only then take it for done."""
        line = json.dumps(record).encode() + b"\n"
        self.folder.mkdir(parents=True, exist_ok=True)
        with self._journal.open("ab") as journal:
            journal.truncate(self._size)
            journal.write(line)
        self._size += len(line)
        self._apply(record)

    def _apply(self, record: dict[str, Any]) -> None:
        self.status = record.get("status", self.status)
        self.source = record.get("source", self.source)
        self.details |= record.get("details", {})
        if "sentence" in record:
            self.sentences.append(record["sentence"])
        # When it goes on another day, it can find the same problems again
        new = [w for w in record.get("warnings", ()) if w not in self.warnings]
        self.warnings += new


def unfinished(workspace: Path) -> list[Job]:
    """Return the jobs that the program left halfway, from the oldest to the newest."""
    halfway = [folder for folder in _folders(workspace) if _is_halfway(folder)]
    halfway.sort(key=lambda folder: (folder / JOURNAL).stat().st_mtime)
    return [Job(folder) for folder in halfway]


def clean(workspace: Path) -> None:
    """Delete the audio of the jobs that ended, and what no job has finished writing."""
    for folder in _folders(workspace):
        needed = {JOURNAL, WAV} if _is_halfway(folder) else {JOURNAL}
        _delete(file for file in folder.iterdir() if file.name not in needed)
        with suppress(OSError):
            folder.rmdir()  # if it is empty


def size(workspace: Path) -> int:
    """Return how many bytes the jobs take."""
    return sum(_size(file) for folder in _folders(workspace) for file in _all(folder))


def clear(workspace: Path, busy: Collection[Path]) -> int:
    """Delete the jobs, except the busy ones. Return how many bytes that frees."""
    before = size(workspace)
    _delete(folder for folder in _folders(workspace) if folder not in busy)
    return before - size(workspace)


def _parse(line: bytes) -> dict[str, Any] | None:
    """Read a line of a journal, unless it is only a part of one."""
    try:
        record: object = json.loads(line) if line.endswith(b"\n") else None
    except ValueError:
        return None
    return record if isinstance(record, dict) else None  # pyright: ignore[reportUnknownVariableType]


def _is_halfway(folder: Path) -> bool:
    """Look only at the end of the journal: whole, a long one has some megabytes."""
    try:
        with (folder / JOURNAL).open("rb") as journal:
            journal.seek(max(0, os.fstat(journal.fileno()).st_size - 100))
            last = journal.read().splitlines(keepends=True)[-1:]
    except FileNotFoundError:
        return False
    record = _parse(last[0]) if last else None
    ends = {"completed", "failed", "cancelled"}
    return record is None or record.get("status") not in ends


def _folders(workspace: Path) -> list[Path]:
    """Return the folders of the jobs. Whatever else is there belongs to somebody."""
    if not workspace.is_dir():
        return []
    is_job = re.compile("[0-9a-f]{32}").fullmatch
    return [folder for folder in workspace.iterdir() if is_job(folder.name)]


def _all(folder: Path) -> Iterator[Path]:
    return (file for file in folder.rglob("*") if file.is_file())


def _size(file: Path) -> int:
    with suppress(FileNotFoundError):  # somebody deletes it at the same time
        return file.stat().st_size
    return 0


def _delete(paths: Iterator[Path]) -> None:
    """Delete files and folders, or leave them for the next time.

    Windows does not let anybody delete a file that some program has open.
    """
    for path in paths:
        if path.is_dir():
            shutil.rmtree(path, ignore_errors=True)
        else:
            with suppress(OSError):
                path.unlink()
