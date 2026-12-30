"""The way of a file from the moment when it is added until its text is ready.

The pipeline and its processes are the real ones. The files are texts, which a fake
extraction and a fake engine take for sound: ``fakes/engine.py`` explains how.
"""

import errno
import json
import multiprocessing
import os
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import FrozenInstanceError, replace
from pathlib import Path
from typing import Any

import pytest

from transcriptor.pipeline import jobs, streaming
from transcriptor.pipeline.streaming import (
    ProcessingError,
    ProcessingStage,
    ProcessingState,
    StreamingPipeline,
)
from transcriptor.transcription import Sentence
from transcriptor.utils.config import AppSettings

from .fakes.engine import (
    Diary,
    FakeFactory,
    NewSettings,
    extract,
    no_audio,
    two_tracks,
)

SETTINGS = AppSettings(
    model_size="tiny", normalize_loudness=False, use_word_alignment=False
)
AUDIO = ProcessingStage.EXTRACT_AUDIO
TEXT = ProcessingStage.TRANSCRIPTION
EXPORT = ProcessingStage.EXPORT


class Window:
    """What the window would hear."""

    def __init__(self) -> None:
        self.states: list[ProcessingState] = []
        self._changed = threading.Condition()

    def hear(self, state: ProcessingState) -> None:
        with self._changed:
            self.states.append(state)
            self._changed.notify_all()

    def of(self, path: str) -> list[ProcessingState]:
        return [state for state in self.states if state.file_path == path]

    def wait_for(
        self, path: str, *statuses: str, stage: ProcessingStage | None = None
    ) -> ProcessingState:
        """Return the first notice of a file like this, now or when it comes."""

        def find() -> ProcessingState | None:
            for state in self.of(path):
                if state.status in statuses and stage in {None, state.stage}:
                    return state
            return None

        with self._changed:
            state = self._changed.wait_for(find, timeout=60)
        assert state, f"{path} has never been {statuses}: {self.of(path)}"
        return state

    def end_of(self, path: str) -> ProcessingState:
        """Return the notice that ends a job, whether it goes well or not."""
        with self._changed:
            self._changed.wait_for(lambda: self._ends(path), timeout=60)
        assert self._ends(path), f"{path} never ends: {self.of(path)}"
        return self._ends(path)[0]

    def _ends(self, path: str) -> list[ProcessingState]:
        return [
            state
            for state in self.of(path)
            if state.stage is EXPORT or state.status in {"failed", "cancelled"}
        ]


def wait_until(condition: Callable[[], object]) -> None:
    """Wait for something that nobody announces."""
    limit = time.monotonic() + 60
    while not condition():
        assert time.monotonic() < limit, "It has not happened"
        time.sleep(0.01)


@pytest.fixture
def window() -> Window:
    return Window()


@pytest.fixture
def diary(tmp_path: Path) -> Diary:
    """What the engines have done."""
    return Diary(tmp_path / "diary.txt")


type Open = Callable[..., StreamingPipeline]


@pytest.fixture
def open_pipeline(
    tmp_path: Path, window: Window, diary: Diary, monkeypatch: pytest.MonkeyPatch
) -> Iterator[Open]:
    """Open the program, which a test can do several times."""
    opened: list[StreamingPipeline] = []
    monkeypatch.setattr(streaming, "extract_audio", extract)

    def open_it(settings: AppSettings = SETTINGS, **engine: Any) -> StreamingPipeline:
        factory = FakeFactory(diary, **engine)
        pipeline = StreamingPipeline(
            tmp_path / "jobs", settings, engine_factory=factory
        )
        opened.append(pipeline)
        pipeline.set_progress_callback(window.hear)
        pipeline.start_workers()
        return pipeline

    yield open_it
    for pipeline in opened:
        pipeline.stop_workers()


type Record = Callable[..., str]


@pytest.fixture
def record(tmp_path: Path) -> Record:
    """Make a file where somebody says a sentence in each line."""

    def make(*lines: str, name: str = "interview.mp4") -> str:
        path = tmp_path / "files" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(f"{line}\n" for line in lines))
        return str(path)

    return make


def texts(sentences: Any) -> list[str]:
    return [sentence["text"] for sentence in sentences]


def nobody_works() -> bool:
    """Tell whether the threads and the processes of the pipeline have ended."""
    names = {thread.name for thread in threading.enumerate()}
    return not (multiprocessing.active_children() or names & {"reception", "engine"})


# From the file to its text


def test_a_file_ends_in_its_text(
    open_pipeline: Open, window: Window, record: Record
) -> None:
    given: list[tuple[str, Any]] = []
    pipeline = open_pipeline()
    pipeline.set_completion_callback(lambda path, result: given.append((path, result)))
    path = record("Good morning.", "Goodbye.")

    pipeline.start_processing(path)
    end = window.end_of(path)
    wait_until(lambda: given)

    sentences: list[Sentence] = [
        {"start": 0.0, "end": 1.0, "text": "Good morning.", "words": []},
        {"start": 1.0, "end": 2.0, "text": "Goodbye.", "words": []},
    ]
    assert (end.status, end.result) == ("completed", sentences)
    assert given == [(path, sentences)]
    assert end.details == {
        "language": "en",
        "duration": 2.0,
        "model": "tiny",
        "device": "cpu",
        "warnings": [],
    }
    audio = window.wait_for(path, "completed", stage=AUDIO)
    assert audio.result == str(pipeline.job_dir(path) / "audio.wav")


def test_the_window_always_knows_what_is_happening(
    open_pipeline: Open, window: Window, record: Record
) -> None:
    pipeline = open_pipeline()
    path = record("Good morning.", "Goodbye.")

    pipeline.start_processing(path)
    window.end_of(path)

    notices = window.of(path)
    assert [(state.status, state.message) for state in notices] == [
        ("pending", "Waiting for its turn"),
        ("running", "Extracting the audio"),
        ("completed", "The audio is ready"),
        ("running", "Preparing the transcription"),
        ("running", "Downloading the model tiny"),
        ("running", "Loading the model tiny"),
        ("running", "Transcribing"),  # it has heard nothing yet
        ("running", "Transcribing"),
        ("running", "Transcribing"),
        ("completed", "Transcription finished"),
    ]
    overall = [state.overall or 0 for state in notices]
    assert overall == sorted(overall)
    assert (overall[0], overall[-1]) == (0, 1)
    for stage in AUDIO, TEXT:
        progress = [state.progress for state in notices if state.stage is stage]
        assert progress == sorted(progress)
    with pytest.raises(FrozenInstanceError):
        notices[0].status = "completed"  # pyright: ignore[reportAttributeAccessIssue]


def test_two_files_with_the_same_name_get_each_one_its_text(
    open_pipeline: Open, window: Window, record: Record
) -> None:
    pipeline = open_pipeline()
    for turn in range(10):
        spring = record(f"It rains, {turn}.", name=f"spring-{turn}/interview.mp4")
        summer = record(f"It is hot, {turn}.", name=f"summer-{turn}/interview.mp4")

        pipeline.start_processing(spring)
        pipeline.start_processing(summer)

        assert texts(window.end_of(spring).result) == [f"It rains, {turn}."]
        assert texts(window.end_of(summer).result) == [f"It is hot, {turn}."]


def test_a_file_without_voice_ends_well(
    open_pipeline: Open, window: Window, record: Record
) -> None:
    pipeline = open_pipeline()
    path = record()

    pipeline.start_processing(path)

    end = window.end_of(path)
    assert (end.status, end.result) == ("completed", [])
    assert end.message == "No speech found"


@pytest.mark.skipif(sys.platform != "linux", reason="Only Linux allows these names")
def test_the_name_of_a_file_can_be_in_another_encoding(
    open_pipeline: Open, record: Record, diary: Diary
) -> None:
    pipeline = open_pipeline()
    path = record("Good morning.", "WAIT", name=os.fsdecode(b"canci\xf3n.mp3"))
    pipeline.start_processing(path)
    wait_until(diary.beat.exists)
    pipeline.stop_workers()

    pipeline = open_pipeline()

    assert pipeline.unfinished() == [path]
    assert texts(pipeline.process_file(path)) == ["Good morning."]


# What is already done


@pytest.mark.parametrize("change", ["content", "language"])
def test_another_content_or_another_language_is_another_job(
    change: str, open_pipeline: Open, record: Record, diary: Diary
) -> None:
    pipeline = open_pipeline()
    path = record("Good morning.")
    pipeline.process_file(path)

    if change == "content":
        assert record("Good evening.") == path
    else:
        pipeline.set_settings(replace(SETTINGS, language="es"))
    result = pipeline.process_file(path)

    expected = "Good evening." if change == "content" else "Good morning."
    assert texts(result) == [expected]
    assert len([line for line in diary.read() if "transcribe" in line]) == 2


def test_what_was_done_another_day_needs_no_engine(
    open_pipeline: Open, window: Window, record: Record, diary: Diary
) -> None:
    path = record("Good morning.")
    pipeline = open_pipeline(warnings=("The card is broken.",))
    result = pipeline.process_file(path)
    pipeline.stop_workers()
    done = diary.read()
    before = window.end_of(path)
    window.states.clear()

    def ask_for_the_sound_too(state: ProcessingState) -> None:
        window.hear(state)
        if state.stage is EXPORT:
            pipeline.prepare_audio(path)

    pipeline = open_pipeline()
    pipeline.set_progress_callback(ask_for_the_sound_too)
    pipeline.start_processing(path)

    # The sound was deleted, and the text does not wait for it
    audio = window.wait_for(path, "completed", stage=AUDIO)
    assert Path(str(audio.result)).exists()
    with pytest.raises(ProcessingError):
        pipeline.process_file("missing.mp4")  # when it answers, nothing else is left
    completed = [s.stage for s in window.of(path) if s.status == "completed"]
    assert completed == [EXPORT, AUDIO]
    end = window.end_of(path)
    assert (end.result, end.details) == (result, before.details)
    assert end.details
    assert end.details["warnings"] == ["The card is broken."]
    assert diary.read() == done


def test_a_file_that_is_added_twice_is_done_once(
    open_pipeline: Open, window: Window, record: Record, diary: Diary
) -> None:
    pipeline = open_pipeline(pace=0.02)
    path = record("Good morning.", "Goodbye.")

    pipeline.start_processing(path)
    pipeline.start_processing(path)
    window.end_of(path)
    # Now it is asked for again, and the first two went together
    assert texts(pipeline.process_file(path)) == ["Good morning.", "Goodbye."]

    assert diary.read() == ["load tiny", "transcribe in None from 0 with beam 5"]
    assert len([s for s in window.of(path) if s.stage is EXPORT]) == 2


def test_the_audio_that_was_deleted_is_extracted_again_without_the_engine(
    open_pipeline: Open, window: Window, record: Record, diary: Diary
) -> None:
    pipeline = open_pipeline()
    path = record("Good morning.")
    pipeline.process_file(path)
    done = diary.read()
    wav = pipeline.job_dir(path) / "audio.wav"
    wav.unlink()
    window.states.clear()

    pipeline.prepare_audio(path)

    assert window.wait_for(path, "completed", stage=AUDIO).result == str(wav)
    assert wav.exists()
    assert diary.read() == done


@pytest.mark.parametrize(
    ("extraction", "error", "warnings"),
    [
        (no_audio, "The file has no audio.", []),
        (two_tracks, None, ["The file has two tracks."]),
    ],
)
def test_getting_the_audio_again_leaves_the_journal_to_the_engine(
    extraction: Callable[..., Any],
    error: str | None,
    warnings: list[str],
    interrupted: str,
    open_pipeline: Open,
    window: Window,
    diary: Diary,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """If two threads wrote in it, each one would break what the other has written."""
    pipeline = open_pipeline()
    pipeline.start_processing(interrupted)
    wait_until(diary.beat.exists)
    folder = pipeline.job_dir(interrupted)
    saved = (folder / jobs.JOURNAL).read_bytes()
    (folder / jobs.WAV).unlink()
    window.states.clear()
    monkeypatch.setattr(streaming, "extract_audio", extraction)

    pipeline.prepare_audio(interrupted)

    end = window.wait_for(interrupted, "completed", "failed", stage=AUDIO)
    assert end.error == error
    assert (end.details or {})["warnings"] == warnings
    assert (folder / jobs.JOURNAL).read_bytes() == saved


@pytest.fixture
def done_and_halfway(
    open_pipeline: Open, window: Window, record: Record, diary: Diary
) -> str:
    """A file that is done, and that was left halfway in another language."""
    path = record("Good morning.")
    pipeline = open_pipeline()
    pipeline.process_file(path)
    pipeline.stop_workers()
    pipeline = open_pipeline(replace(SETTINGS, language="es"), stays="loading")
    pipeline.start_processing(path)
    wait_until(diary.beat.exists)
    pipeline.stop_workers()
    assert pipeline.unfinished() == [path]
    window.states.clear()
    return path


def test_a_file_that_is_done_is_not_offered_again(
    done_and_halfway: str, open_pipeline: Open
) -> None:
    pipeline = open_pipeline()

    pipeline.process_file(done_and_halfway)
    pipeline.stop_workers()

    assert pipeline.unfinished() == []


def test_a_file_that_is_done_when_its_turn_comes_is_not_offered_again(
    done_and_halfway: str, open_pipeline: Open, window: Window
) -> None:
    pipeline = open_pipeline(replace(SETTINGS, language="fr"))
    pipeline.pause()
    pipeline.start_processing(done_and_halfway)
    window.wait_for(done_and_halfway, "paused")

    pipeline.set_settings(SETTINGS)
    pipeline.resume()

    assert window.end_of(done_and_halfway).status == "completed"
    pipeline.stop_workers()
    assert pipeline.unfinished() == []


def test_a_full_disk_lets_a_file_that_is_done_be_read(
    done_and_halfway: str, open_pipeline: Open, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(_: jobs.Job, **record: Any) -> None:
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(jobs.Job, "write", fail)
    pipeline = open_pipeline()

    assert texts(pipeline.process_file(done_and_halfway)) == ["Good morning."]
    pipeline.cancel(done_and_halfway)  # the window does not expect an error


def test_opening_deletes_only_the_audio_of_the_jobs_that_ended(
    open_pipeline: Open, record: Record, diary: Diary
) -> None:
    pipeline = open_pipeline()
    finished = record("Goodbye.", name="finished.mp4")
    halfway = record("Good morning.", "WAIT", name="halfway.mp4")
    pipeline.process_file(finished)
    pipeline.start_processing(halfway)
    wait_until(diary.beat.exists)
    pipeline.stop_workers()
    old = pipeline.job_dir(finished) / "audio.wav"
    needed = pipeline.job_dir(halfway) / "audio.wav"
    assert old.exists()

    pipeline = open_pipeline()

    wait_until(lambda: not old.exists())
    assert needed.exists()
    assert texts(pipeline.process_file(finished)) == ["Goodbye."]


# Failures


def test_each_failure_has_its_words_and_the_next_file_goes_on(
    open_pipeline: Open,
    window: Window,
    record: Record,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    write = jobs.Job.write

    def write_until_the_disk_is_full(job: jobs.Job, **record: Any) -> None:
        if record.get("sentence", {}).get("text") == "Too much.":
            raise OSError(errno.ENOSPC, "No space left on device")
        write(job, **record)

    monkeypatch.setattr(jobs.Job, "write", write_until_the_disk_is_full)
    pipeline = open_pipeline(fails=True)
    failures = {
        str(tmp_path / "missing.mp4"): "The file does not exist.",
        record("NO AUDIO", name="1.mp4"): "The file has no audio.",
        record("BROKEN AUDIO", name="2.mp4"): "The extraction of the audio stopped",
        record("One.", name="3.mp4"): "The model tiny could not be downloaded.",
        record("Too much.", name="4.mp4"): "The disk is full.",
        record("BREAK", name="5.mp4"): "The speech engine stopped unexpectedly",
        record("FAIL", name="6.mp4"): "Something unexpected has gone wrong",
    }
    fine = record("Goodbye.", name="fine.mp4")

    for path in (*failures, fine):
        pipeline.start_processing(path)

    assert texts(window.end_of(fine).result) == ["Goodbye."]
    for path, words in failures.items():
        end = window.end_of(path)
        assert end.status == "failed"
        assert (end.error or "").startswith(words)
        # And in a second time it goes on, if what was wrong is not in the file
        if path.endswith(("3.mp4", "5.mp4", "6.mp4")):
            pipeline.process_file(path)
    assert pipeline.unfinished() == []


NOT_ON_WINDOWS = pytest.mark.skipif(
    sys.platform == "win32", reason="Windows has no such files"
)


@pytest.mark.parametrize("kind", ["folder", pytest.param("pipe", marks=NOT_ON_WINDOWS)])
def test_what_is_not_a_file_does_not_stop_the_queue(
    kind: str, open_pipeline: Open, window: Window, record: Record, tmp_path: Path
) -> None:
    path = str(tmp_path / "interview.mp4")
    if kind == "folder":
        os.mkdir(path)
    else:
        os.mkfifo(path)  # whoever opens it waits until somebody writes in it
    pipeline = open_pipeline()

    pipeline.start_processing(path)

    end = window.end_of(path)
    assert end.error == "This is not a file, but a folder or a device."
    assert texts(pipeline.process_file(record("Goodbye."))) == ["Goodbye."]
    with pytest.raises(OSError, match="not a regular file"):
        pipeline.job_dir(path)


def test_a_file_can_be_asked_for_again_as_soon_as_it_fails(
    open_pipeline: Open, window: Window, record: Record, diary: Diary
) -> None:
    def ask_again(state: ProcessingState) -> None:
        window.hear(state)
        if state.status == "failed":
            pipeline.start_processing(state.file_path)

    pipeline = open_pipeline()
    pipeline.set_progress_callback(ask_again)
    path = record("FAIL", "Good morning.")

    pipeline.start_processing(path)

    end = window.wait_for(path, "completed", stage=EXPORT)
    assert texts(end.result) == ["Good morning."]
    # Nobody knows how the engine that failed was left, so there is another one
    assert diary.read().count("load tiny") == 2


def test_says_that_the_card_has_failed_halfway(
    open_pipeline: Open, window: Window, record: Record
) -> None:
    pipeline = open_pipeline(device="cuda")
    path = record("Good morning.", "LOSE THE CARD", "Goodbye.")

    pipeline.start_processing(path)

    end = window.end_of(path)
    assert texts(end.result) == ["Good morning.", "Goodbye."]
    heard = [state.details or {} for state in window.of(path)]
    devices = [details["device"] for details in heard if "device" in details]
    # Before the first sentence, after each one and at the end
    assert devices == ["cuda", "cuda", "cuda", "cpu"]
    assert heard[-1]["warnings"] == ["The card has failed."]
    # And the same another day
    pipeline.stop_workers()
    window.states.clear()
    open_pipeline().start_processing(path)
    assert window.end_of(path).details == end.details


def test_whoever_waits_for_a_file_gets_its_text_or_its_error(
    open_pipeline: Open, record: Record
) -> None:
    pipeline = open_pipeline()

    assert texts(pipeline.process_file(record("Good morning."))) == ["Good morning."]
    with pytest.raises(ProcessingError, match="The file has no audio"):
        pipeline.process_file(record("NO AUDIO", name="other.mp4"))


@pytest.mark.parametrize(
    ("change", "words"),
    [
        ({"model_size": "enormous"}, "There is no model called enormous"),
        ({"language": "español"}, '"español" is not the code of a language'),
    ],
)
def test_the_settings_that_cannot_be_are_explained(
    change: dict[str, str], words: str, open_pipeline: Open, record: Record
) -> None:
    pipeline = open_pipeline(replace(SETTINGS, **change))

    with pytest.raises(ProcessingError, match=words):
        pipeline.process_file(record("Good morning."))


def test_says_what_the_settings_ask_for_and_nobody_does_yet(
    open_pipeline: Open, window: Window, record: Record
) -> None:
    settings = replace(SETTINGS, use_word_alignment=True, use_diarization=True)
    pipeline = open_pipeline(settings)
    path = record("Good morning.")

    pipeline.start_processing(path)

    end = window.end_of(path)
    assert texts(end.result) == ["Good morning."]
    words, speakers = (end.details or {})["warnings"]
    assert "align the words" in words
    assert "tell the speakers apart" in speakers


def test_a_window_that_fails_does_not_stop_the_work(
    open_pipeline: Open, record: Record, caplog: pytest.LogCaptureFixture
) -> None:
    def fail(_: ProcessingState) -> None:
        raise RuntimeError("the window is broken")

    pipeline = open_pipeline()
    pipeline.set_progress_callback(fail)

    assert texts(pipeline.process_file(record("Good morning."))) == ["Good morning."]
    assert "the window is broken" in caplog.text


# Stopping and going on

# What the process is doing: the file and the engine that keep it there
PHASES: dict[str, tuple[list[str], dict[str, Any]]] = {
    "extraction": (["ENDLESS AUDIO"], {}),
    "download": (["Good morning."], {"stays": "downloading"}),
    "load": (["Good morning."], {"stays": "loading"}),
    "transcription": (["Good morning.", "WAIT"], {}),
}


@pytest.mark.parametrize("phase", PHASES)
@pytest.mark.parametrize("order", ["cancel", "close"])
def test_stopping_takes_less_than_two_seconds(
    phase: str,
    order: str,
    open_pipeline: Open,
    window: Window,
    record: Record,
    diary: Diary,
) -> None:
    lines, engine = PHASES[phase]
    path = record(*lines)
    pipeline = open_pipeline(**engine)
    pipeline.start_processing(path)
    place = Diary(Path(path)) if phase == "extraction" else diary
    wait_until(place.beat.exists)

    start = time.monotonic()
    if order == "cancel":
        pipeline.cancel(path)
    else:
        pipeline.stop_workers()
        assert nobody_works()
    window.wait_for(path, "cancelled")
    assert time.monotonic() - start < 2

    assert multiprocessing.active_children() == []
    left = {file.name for file in pipeline.job_dir(path).iterdir()}
    assert left <= {"job.jsonl", "audio.wav"}
    if order == "cancel":
        assert pipeline.unfinished() == []
        other = record("Goodbye.", name="other.mp4")
        assert texts(pipeline.process_file(other)) == ["Goodbye."]
    else:
        assert pipeline.unfinished() == [path]


def test_a_file_can_be_cancelled_while_its_process_starts(
    open_pipeline: Open, window: Window, record: Record
) -> None:
    """Until that process takes its end of the pipe, on Windows, the program has it."""
    pipeline = open_pipeline()
    path = record("ENDLESS AUDIO")
    pipeline.start_processing(path)
    wait_until(multiprocessing.active_children)

    pipeline.cancel(path)

    window.wait_for(path, "cancelled")
    other = record("Goodbye.", name="other.mp4")
    assert texts(pipeline.process_file(other)) == ["Goodbye."]


def test_a_process_that_ends_while_it_starts_does_not_stop_the_queue(
    open_pipeline: Open, window: Window, record: Record
) -> None:
    pipeline = open_pipeline()
    path = record("ENDLESS AUDIO")
    pipeline.start_processing(path)
    wait_until(multiprocessing.active_children)
    [process] = multiprocessing.active_children()

    process.kill()

    words = "The extraction of the audio stopped unexpectedly"
    assert (window.wait_for(path, "failed").error or "").startswith(words)
    other = record("Goodbye.", name="other.mp4")
    assert texts(pipeline.process_file(other)) == ["Goodbye."]


def test_a_file_that_waits_can_be_cancelled(
    open_pipeline: Open, window: Window, record: Record, diary: Diary
) -> None:
    pipeline = open_pipeline()
    first = record("Good morning.", "WAIT", name="first.mp4")
    second = record("Goodbye.", name="second.mp4")
    pipeline.start_processing(first)
    pipeline.start_processing(second)
    wait_until(diary.beat.exists)
    window.wait_for(second, "pending")

    pipeline.cancel(second)

    assert window.end_of(second).status == "cancelled"
    assert pipeline.unfinished() == []  # the first one is not halfway: it goes on
    assert len(multiprocessing.active_children()) == 1


def test_a_file_can_be_cancelled_between_the_two_queues(
    open_pipeline: Open, window: Window, record: Record, diary: Diary
) -> None:
    def cancel_at_once(state: ProcessingState) -> None:
        window.hear(state)
        if state.file_path == second and state.status == "pending":
            pipeline.cancel(second)

    pipeline = open_pipeline()
    pipeline.set_progress_callback(cancel_at_once)
    first = record("Good morning.", "WAIT", name="first.mp4")
    second = record("Goodbye.", name="second.mp4")
    pipeline.start_processing(first)
    wait_until(diary.beat.exists)

    pipeline.start_processing(second)

    # Without waiting for the first one, which never ends
    assert window.end_of(second).status == "cancelled"


def test_cancelling_the_audio_leaves_the_journal_to_the_engine(
    interrupted: str, open_pipeline: Open, window: Window, record: Record, diary: Diary
) -> None:
    found: list[bytes] = []

    def read_the_journal(state: ProcessingState) -> None:
        if state.status == "cancelled":
            found.append(journal.read_bytes())
        window.hear(state)

    pipeline = open_pipeline()
    pipeline.start_processing(interrupted)
    wait_until(diary.beat.exists)
    journal = pipeline.job_dir(interrupted) / jobs.JOURNAL
    saved = journal.read_bytes()
    pipeline.prepare_audio(record("ENDLESS AUDIO", name="other.mp4"))
    pipeline.prepare_audio(interrupted)  # it waits, because the other never ends
    pipeline.set_progress_callback(read_the_journal)

    pipeline.cancel(interrupted)

    window.wait_for(interrupted, "cancelled", stage=TEXT)
    assert found[0] == saved
    assert pipeline.unfinished() == []


def test_a_file_that_was_halfway_can_be_cancelled(
    interrupted: str, open_pipeline: Open, record: Record, diary: Diary
) -> None:
    pipeline = open_pipeline()
    pipeline.start_processing(interrupted)
    wait_until(diary.beat.exists)
    pipeline.stop_workers()
    pipeline = open_pipeline()
    # Somebody listens to it, and that alone does not make it go on
    pipeline.prepare_audio(record("ENDLESS AUDIO", name="other.mp4"))
    pipeline.prepare_audio(interrupted)
    assert pipeline.unfinished() == [interrupted]

    pipeline.cancel(interrupted)

    assert pipeline.unfinished() == []


def test_a_pause_comes_when_the_sentence_ends(
    open_pipeline: Open, window: Window, record: Record, diary: Diary
) -> None:
    sentences = [f"Sentence {number}." for number in range(20)]
    path = record(*sentences)
    pipeline = open_pipeline(pace=0.05)
    pipeline.start_processing(path)
    window.wait_for(path, "running", stage=TEXT)

    pipeline.pause()
    window.wait_for(path, "paused")
    heard, recognized = len(window.states), diary.last.read_text()
    time.sleep(0.5)
    assert len(window.states) == heard
    assert diary.last.read_text() == recognized, "The engine goes on by itself"

    pipeline.resume()
    assert texts(window.end_of(path).result) == sentences


def test_a_pause_in_the_extraction_comes_before_the_engine(
    open_pipeline: Open, window: Window, record: Record, diary: Diary
) -> None:
    def pause_at_the_extraction(state: ProcessingState) -> None:
        if state.message == "Extracting the audio":
            pipeline.pause()
        window.hear(state)

    pipeline = open_pipeline()
    pipeline.set_progress_callback(pause_at_the_extraction)
    path = record("Good morning.")
    pipeline.start_processing(path)

    window.wait_for(path, "paused")
    assert diary.read() == []

    pipeline.resume()
    assert texts(window.end_of(path).result) == ["Good morning."]


def test_a_paused_file_can_be_cancelled(
    open_pipeline: Open, window: Window, record: Record
) -> None:
    pipeline = open_pipeline()
    path = record("Good morning.")
    pipeline.pause()
    pipeline.start_processing(path)
    window.wait_for(path, "paused")

    pipeline.cancel(path)

    window.wait_for(path, "cancelled")


@pytest.fixture
def interrupted(record: Record) -> str:
    """A file where the engine stops after two sentences."""
    return record("One.", "Two.", "WAIT", "Three.", "Four.")


def test_goes_on_from_the_last_sentence_if_somebody_kills_the_engine(
    interrupted: str, open_pipeline: Open, window: Window, diary: Diary
) -> None:
    pipeline = open_pipeline()
    pipeline.start_processing(interrupted)
    wait_until(diary.beat.exists)
    [engine] = multiprocessing.active_children()

    engine.kill()

    assert window.end_of(interrupted).status == "failed"
    result = pipeline.process_file(interrupted)
    assert texts(result) == ["One.", "Two.", "Three.", "Four."]
    # From the end of the second one, and in the language that was found
    assert "transcribe in en from 2 with beam 5" in diary.read()


# It waits for a file. While a program waits for its input, on Windows, the processes
# that it starts do not get to run
PROGRAM = """
import sys, time
from pathlib import Path

from tests.fakes.engine import Diary, FakeFactory, extract
from transcriptor.pipeline import streaming
from transcriptor.utils.config import AppSettings

jobs, diary, file, close = sys.argv[1:]
streaming.extract_audio = extract
pipeline = streaming.StreamingPipeline(
    jobs,
    AppSettings(model_size="tiny", normalize_loudness=False, use_word_alignment=False),
    engine_factory=FakeFactory(Diary(Path(diary))),
)
pipeline.start_workers()
pipeline.start_processing(file)
while not Path(close).exists():
    time.sleep(0.05)
pipeline.stop_workers()
"""


@pytest.fixture
def program(
    interrupted: str, tmp_path: Path, diary: Diary
) -> Iterator[subprocess.Popen[bytes]]:
    """Another program, in the middle of a file."""
    files = tmp_path / "jobs", diary.path, interrupted, tmp_path / "close"
    with subprocess.Popen(
        [sys.executable, "-c", PROGRAM, *files],
        cwd=Path(__file__).parents[1],
        stderr=subprocess.PIPE,
    ) as program:
        try:
            wait_until(diary.beat.exists)
            yield program
        finally:
            program.kill()


def has_stopped(diary: Diary) -> bool:
    """Tell whether the process that was waiting is not there any more."""
    last = diary.beat.read_text()
    time.sleep(0.5)
    return diary.beat.read_text() == last


def test_goes_on_from_the_last_sentence_if_somebody_kills_the_program(
    interrupted: str,
    program: subprocess.Popen[bytes],
    open_pipeline: Open,
    diary: Diary,
) -> None:
    beat = diary.beat.read_text()
    wait_until(lambda: diary.beat.read_text() != beat)

    program.kill()
    program.wait()

    time.sleep(1)
    assert has_stopped(diary), "The engine goes on without the program"
    pipeline = open_pipeline()
    assert pipeline.unfinished() == [interrupted]
    result = pipeline.process_file(interrupted)
    assert texts(result) == ["One.", "Two.", "Three.", "Four."]
    assert "transcribe in en from 2 with beam 5" in diary.read()
    assert pipeline.unfinished() == []


def test_the_program_closes_well_in_the_middle_of_a_file(
    program: subprocess.Popen[bytes], tmp_path: Path, diary: Diary
) -> None:
    (tmp_path / "close").touch()

    # Until nobody is left who can write. Python looks for what the processes have left
    # behind when the program has already ended
    _, written = program.communicate(timeout=60)

    assert (program.returncode, written.decode()) == (0, "")
    assert has_stopped(diary)


def test_starting_again_with_other_settings_replaces_what_was_halfway(
    interrupted: str, open_pipeline: Open, diary: Diary
) -> None:
    pipeline = open_pipeline()
    pipeline.start_processing(interrupted)
    wait_until(diary.beat.exists)
    pipeline.stop_workers()

    pipeline = open_pipeline(replace(SETTINGS, language="es"))
    result = pipeline.process_file(interrupted)

    assert texts(result) == ["One.", "Two.", "Three.", "Four."]
    assert "transcribe in es from 0 with beam 5" in diary.read()
    assert pipeline.unfinished() == []


# The program around the jobs


def test_new_settings_are_for_the_next_job(
    open_pipeline: Open, window: Window, record: Record, diary: Diary
) -> None:
    pipeline = open_pipeline(pace=0.05)
    first = record(*(f"Sentence {n}." for n in range(10)), name="first.mp4")
    second = record("Goodbye.", name="second.mp4")
    pipeline.start_processing(first)
    pipeline.start_processing(second)
    window.wait_for(first, "running", stage=TEXT)

    new = {"language": " ES ", "beam_size": 1, "normalize_loudness": True}
    pipeline.set_settings(replace(SETTINGS, model_size="base", **new))

    ends = [window.end_of(path) for path in (first, second)]
    assert [texts(end.result)[-1] for end in ends] == ["Sentence 9.", "GOODBYE."]
    details = [end.details or {} for end in ends]
    assert [(end["model"], end["language"]) for end in details] == [
        ("tiny", "en"),
        ("base", "es"),
    ]
    assert diary.read() == [
        "load tiny",
        "transcribe in None from 0 with beam 5",
        "load base",
        "transcribe in es from 0 with beam 1",
    ]
    # Its text is kept with the settings that made it
    pipeline.process_file(second)
    assert len(diary.read()) == 4


@pytest.mark.parametrize("change", [{"backend": "cpu"}, {"compute_type": "int8"}])
def test_another_device_or_calculation_needs_another_engine(
    change: dict[str, str], open_pipeline: Open, record: Record, diary: Diary
) -> None:
    settings = NewSettings(
        model_size="tiny", normalize_loudness=False, use_word_alignment=False
    )
    pipeline = open_pipeline(settings)
    pipeline.process_file(record("One.", name="1.mp4"))

    pipeline.set_settings(replace(settings, **change))
    pipeline.process_file(record("Two.", name="2.mp4"))

    assert diary.read().count("load tiny") == 2


def test_the_engine_stays_for_the_next_file_and_then_leaves(
    open_pipeline: Open, record: Record, diary: Diary, monkeypatch: pytest.MonkeyPatch
) -> None:
    pipeline = open_pipeline()
    pipeline.process_file(record("One.", name="1.mp4"))
    monkeypatch.setattr(streaming, "IDLE", 0.1)
    pipeline.process_file(record("Two.", name="2.mp4"))
    assert diary.read().count("load tiny") == 1

    wait_until(lambda: not multiprocessing.active_children())

    assert texts(pipeline.process_file(record("Three.", name="3.mp4"))) == ["Three."]
    assert diary.read().count("load tiny") == 2


def test_deleting_the_work_respects_the_job_in_progress(
    open_pipeline: Open, record: Record, diary: Diary
) -> None:
    pipeline = open_pipeline()
    finished = record("Goodbye.", name="finished.mp4")
    halfway = record("Good morning.", "WAIT", name="halfway.mp4")
    pipeline.process_file(finished)
    pipeline.start_processing(halfway)
    wait_until(diary.beat.exists)
    size = pipeline.workspace_size()

    freed = pipeline.clear_workspace()

    assert 0 < freed == size - pipeline.workspace_size()
    assert not pipeline.job_dir(finished).exists()
    assert (pipeline.job_dir(halfway) / "audio.wav").exists()


def test_at_rest_it_does_nothing_and_writes_nothing_in_the_log(
    open_pipeline: Open, caplog: pytest.LogCaptureFixture
) -> None:
    pipeline = open_pipeline()
    time.sleep(1)
    assert multiprocessing.active_children() == []
    assert not nobody_works()

    pipeline.stop_workers()

    assert nobody_works()
    assert caplog.records == []


OPEN = """
import json, sys, time

connections = []

def listen(event, _):
    if event.startswith("socket."):
        connections.append(event)

sys.addaudithook(listen)

from transcriptor.pipeline.streaming import StreamingPipeline
from transcriptor.utils.config import AppSettings

pipeline = StreamingPipeline(sys.argv[1], AppSettings())
pipeline.start_workers()
time.sleep(1)
libraries = {"torch", "ctranslate2", "faster_whisper", "huggingface_hub", "PySide6"}
print(json.dumps([sorted(libraries & sys.modules.keys()), connections]))
pipeline.stop_workers()
"""


def test_opening_loads_no_engine_and_no_connection(tmp_path: Path) -> None:
    opened = subprocess.run(
        [sys.executable, "-c", OPEN, tmp_path / "jobs"],
        capture_output=True,
        text=True,
        timeout=120,
    )

    assert opened.returncode == 0, opened.stderr
    assert json.loads(opened.stdout) == [[], []]
