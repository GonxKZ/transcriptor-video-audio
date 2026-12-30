"""The folder where each job keeps its audio and its sentences."""

import os
import time
from dataclasses import replace
from pathlib import Path

import pytest

from transcriptor.pipeline import jobs
from transcriptor.pipeline.jobs import Job
from transcriptor.transcription import Sentence

from .fakes.engine import NewSettings

SETTINGS = NewSettings(model_size="tiny", normalize_loudness=False)
NAME = "0123456789abcdef" * 2


def sentence(text: str) -> Sentence:
    return {"start": 0.0, "end": 1.0, "text": text, "words": []}


@pytest.fixture
def job(tmp_path: Path) -> Job:
    """A job that has heard two sentences of a file."""
    job = Job(tmp_path / NAME)
    job.write(status="running", source="interview.mp4")
    job.write(details={"language": "es", "duration": 9.0})
    job.write(sentence=sentence("Buenos días."))
    job.write(sentence=sentence("¿Qué tal?"))
    return job


def test_what_is_written_is_there_another_day(job: Job) -> None:
    job.write(warnings=["The card is broken."])
    job.write(warnings=["The card is broken.", "The file is cut."])

    found = Job(job.folder)

    assert (found.status, found.source) == ("running", "interview.mp4")
    assert [s["text"] for s in found.sentences] == ["Buenos días.", "¿Qué tal?"]
    assert found.details == {"language": "es", "duration": 9.0}
    assert found.warnings == ["The card is broken.", "The file is cut."]


@pytest.mark.parametrize("cut", [1, 20])
def test_a_line_that_was_left_halfway_is_written_again(job: Job, cut: int) -> None:
    """The program can die at any moment, even just before the end of the line."""
    journal = job.folder / jobs.JOURNAL
    journal.write_bytes(journal.read_bytes()[:-cut])

    found = Job(job.folder)
    assert [s["text"] for s in found.sentences] == ["Buenos días."]
    found.write(sentence=sentence("Adiós."))

    found = Job(job.folder)
    assert [s["text"] for s in found.sentences] == ["Buenos días.", "Adiós."]


def test_only_what_has_no_end_is_unfinished(tmp_path: Path, job: Job) -> None:
    for number, status in enumerate(["completed", "failed", "cancelled"]):
        other = Job(tmp_path / f"{number:032}")
        other.write(status="running", source=f"{status}.mp4")
        other.write(status=status)
    (tmp_path / "somebody else's").mkdir()

    assert [found.source for found in jobs.unfinished(tmp_path)] == ["interview.mp4"]

    job.write(status="completed")
    assert jobs.unfinished(tmp_path) == []


def test_cleaning_leaves_what_a_job_needs_to_go_on(tmp_path: Path, job: Job) -> None:
    finished = Job(tmp_path / f"{0:032}")
    finished.write(status="completed")
    only_audio = tmp_path / f"{1:032}"
    only_audio.mkdir()
    for folder in job.folder, finished.folder, only_audio:
        (folder / jobs.WAV).touch()
        (folder / "tmp1234").mkdir()
        (folder / "tmp1234" / jobs.WAV).touch()
    other = tmp_path / "somebody else's" / jobs.WAV
    other.parent.mkdir()
    other.touch()

    jobs.clean(tmp_path)

    left = {path.relative_to(tmp_path) for path in tmp_path.rglob("*")}
    assert left == {
        Path(job.folder.name),
        Path(job.folder.name, jobs.JOURNAL),
        Path(job.folder.name, jobs.WAV),
        Path(finished.folder.name),
        Path(finished.folder.name, jobs.JOURNAL),
        Path("somebody else's"),
        Path("somebody else's", jobs.WAV),
    }


def test_what_windows_does_not_let_delete_waits_for_the_next_time(
    tmp_path: Path, job: Job, monkeypatch: pytest.MonkeyPatch
) -> None:
    job.write(status="completed")
    job.wav.touch()

    def refuse(path: Path, missing_ok: bool = False) -> None:
        raise PermissionError(13, "The file is being used by another process")

    with monkeypatch.context() as windows:
        windows.setattr(Path, "unlink", refuse)
        jobs.clean(tmp_path)
    assert job.wav.exists()

    jobs.clean(tmp_path)
    assert not job.wav.exists()


def test_the_size_counts_only_the_jobs(tmp_path: Path, job: Job) -> None:
    job.wav.write_bytes(bytes(1000))
    (tmp_path / "somebody else's").write_bytes(bytes(1000))
    size = 1000 + (job.folder / jobs.JOURNAL).stat().st_size

    assert jobs.size(tmp_path) == size
    assert jobs.clear(tmp_path, {job.folder}) == 0
    assert jobs.clear(tmp_path, set()) == size
    assert [path.name for path in tmp_path.iterdir()] == ["somebody else's"]


@pytest.mark.parametrize(
    "change",
    [
        {"model_size": "base"},
        {"language": "es"},
        {"beam_size": 1},
        {"compute_type": "int8"},
        {"normalize_loudness": True},
    ],
)
def test_what_changes_the_text_changes_the_folder(
    tmp_path: Path, change: dict[str, object]
) -> None:
    file = tmp_path / "interview.mp4"
    file.write_text("Good morning.")

    before = jobs.fingerprint(str(file), SETTINGS)
    after = jobs.fingerprint(str(file), replace(SETTINGS, **change))  # pyright: ignore[reportArgumentType]

    assert before != after
    # The rest of the settings are for the window
    dark = replace(SETTINGS, theme="dark", backend="cpu")
    assert jobs.fingerprint(str(file), dark) == before


def test_a_film_does_not_have_to_be_read_whole(tmp_path: Path) -> None:
    film = tmp_path / "film.mkv"
    with film.open("wb") as file:
        file.truncate(4 * 2**30)

    start = time.monotonic()
    jobs.fingerprint(str(film), SETTINGS)
    assert time.monotonic() - start < 2

    film.unlink()


def test_another_content_with_the_same_size_and_date_is_another_job(
    tmp_path: Path,
) -> None:
    file = tmp_path / "interview.mp4"
    file.write_bytes(bytes(2**22))
    status = file.stat()
    before = jobs.fingerprint(str(file), SETTINGS)

    with file.open("r+b") as interview:
        interview.seek(2**21)
        interview.write(b"in the middle")
    os.utime(file, ns=(status.st_atime_ns, status.st_mtime_ns))

    assert jobs.fingerprint(str(file), SETTINGS) != before
