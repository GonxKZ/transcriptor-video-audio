"""The steps between adding a file and reading its transcription."""

import wave
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from queue import Queue
from typing import Any

import numpy as np
import pytest
from numpy.typing import NDArray

from transcriptor.audio.extraction import (
    ExtractedAudio,
    ExtractionError,
    extract_audio,
)
from transcriptor.pipeline.streaming import (
    ProcessingStage,
    ProcessingState,
    StreamingPipeline,
)
from transcriptor.utils.config import AppSettings

from .fakes.voice import RATE, save, spoken_vowels

# The threads that transcribe, align and tell the speakers apart still die when they
# start: they read the settings as a dictionary or call WhisperX with an old argument
some_threads_die = pytest.mark.filterwarnings(
    "ignore::pytest.PytestUnhandledThreadExceptionWarning"
)


@pytest.fixture
def pipeline(tmp_path: Path) -> Iterator[StreamingPipeline]:
    pipeline = StreamingPipeline(str(tmp_path / "jobs"), AppSettings())
    yield pipeline
    pipeline.stop_workers()


@pytest.fixture
def notices(pipeline: StreamingPipeline) -> Queue[ProcessingState]:
    """What the window would hear. Copies, because the pipeline reuses its states."""
    received: Queue[ProcessingState] = Queue()

    def listen(state: ProcessingState) -> None:
        received.put(replace(state))

    pipeline.set_progress_callback(listen)
    return received


def always_extract(
    samples: NDArray[np.float64], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Put in the place of FFmpeg something that finds the same sound in any file."""

    def extract(source: str, target: Path, **_: Any) -> ExtractedAudio:
        save(target, samples)
        return ExtractedAudio(path=target, duration=len(samples) / RATE)

    monkeypatch.setattr("transcriptor.pipeline.streaming.extract_audio", extract)


@pytest.fixture
def extraction(monkeypatch: pytest.MonkeyPatch) -> None:
    """A stand-in for FFmpeg that writes one second of silence for any file."""
    always_extract(np.zeros(RATE), monkeypatch)


@pytest.fixture
def broken_extraction(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(source: str, target: Path, **_: Any) -> ExtractedAudio:
        raise ExtractionError("The file has no audio")

    monkeypatch.setattr("transcriptor.pipeline.streaming.extract_audio", fail)


def next_result(
    notices: Queue[ProcessingState], stage: ProcessingStage
) -> ProcessingState:
    """Return the notice that ends a stage, passing over the ones before it."""
    while True:
        state = notices.get(timeout=20)
        if state.stage is stage and state.status in {"completed", "failed"}:
            return state


def test_a_state_is_the_same_after_saving_and_loading_it(
    pipeline: StreamingPipeline,
) -> None:
    state = ProcessingState(
        file_path="interview.mp3",
        stage=ProcessingStage.TRANSCRIPTION,
        status="running",
        progress=0.5,
        result=[{"text": "Buenos días."}],
        timestamp=1766900000.0,
        overall=0.7,
        message="Downloading model small (464 MB)",
        details={"model": "small", "warnings": []},
    )

    pipeline.save_state(state)

    assert pipeline.load_state("interview.mp3", ProcessingStage.TRANSCRIPTION) == state
    assert pipeline.load_state("interview.mp3", ProcessingStage.EXPORT) is None


@pytest.mark.usefixtures("extraction")
def test_prepare_audio_tells_where_the_wav_is(
    pipeline: StreamingPipeline, notices: Queue[ProcessingState]
) -> None:
    pipeline.prepare_audio("interview.mp3")

    state = next_result(notices, ProcessingStage.EXTRACT_AUDIO)
    assert (state.file_path, state.status) == ("interview.mp3", "completed")
    with wave.open(str(state.result)) as audio:
        assert audio.getnframes() == 16000


@pytest.mark.usefixtures("extraction")
def test_prepare_audio_uses_the_wav_that_is_already_there(
    pipeline: StreamingPipeline,
    notices: Queue[ProcessingState],
    request: pytest.FixtureRequest,
) -> None:
    pipeline.prepare_audio("interview.mp3")
    first = next_result(notices, ProcessingStage.EXTRACT_AUDIO)
    request.getfixturevalue("broken_extraction")

    pipeline.prepare_audio("interview.mp3")

    second = next_result(notices, ProcessingStage.EXTRACT_AUDIO)
    assert (second.status, second.result) == ("completed", first.result)


@pytest.mark.usefixtures("extraction")
def test_prepare_audio_extracts_again_a_wav_that_has_been_deleted(
    pipeline: StreamingPipeline, notices: Queue[ProcessingState]
) -> None:
    pipeline.prepare_audio("interview.mp3")
    wav = Path(str(next_result(notices, ProcessingStage.EXTRACT_AUDIO).result))
    wav.unlink()

    pipeline.prepare_audio("interview.mp3")

    assert next_result(notices, ProcessingStage.EXTRACT_AUDIO).status == "completed"
    assert wav.exists()


@pytest.mark.usefixtures("broken_extraction")
def test_a_failed_extraction_says_why(
    pipeline: StreamingPipeline, notices: Queue[ProcessingState]
) -> None:
    pipeline.prepare_audio("interview.mp3")

    state = next_result(notices, ProcessingStage.EXTRACT_AUDIO)
    assert (state.status, state.error) == ("failed", "The file has no audio")


@pytest.mark.usefixtures("complaint_in_latin_1")
def test_prepare_audio_repeats_what_the_real_extraction_says(
    pipeline: StreamingPipeline, notices: Queue[ProcessingState], tmp_path: Path
) -> None:
    """Whatever it says: its own tests decide the words for each failure."""
    recording = tmp_path / "interview.wav"
    recording.touch()
    with pytest.raises(ExtractionError) as failure:
        extract_audio(recording, tmp_path / "audio.wav")

    pipeline.prepare_audio(str(recording))

    state = next_result(notices, ProcessingStage.EXTRACT_AUDIO)
    assert str(failure.value)
    assert (state.status, state.error) == ("failed", str(failure.value))


@some_threads_die
@pytest.mark.usefixtures("extraction")
def test_a_file_goes_through_extraction_and_voice_detection(
    pipeline: StreamingPipeline, notices: Queue[ProcessingState]
) -> None:
    """Which is as far as it gets for now."""
    pipeline.start_workers()
    pipeline.start_processing("silence.mp3")

    assert next_result(notices, ProcessingStage.EXTRACT_AUDIO).status == "completed"
    voice = next_result(notices, ProcessingStage.VAD_SEGMENTATION)
    assert (voice.status, voice.result) == ("completed", [])


@some_threads_die
def test_the_silence_around_the_voice_is_left_out(
    pipeline: StreamingPipeline,
    notices: Queue[ProcessingState],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    silence = np.zeros(2 * RATE)
    always_extract(np.concatenate([silence, spoken_vowels(), silence]), monkeypatch)
    pipeline.start_workers()

    pipeline.start_processing("vowels.mp3")

    voice = next_result(notices, ProcessingStage.VAD_SEGMENTATION)
    assert voice.result
    [segment] = voice.result
    with wave.open(segment) as audio:
        seconds = audio.getnframes() / audio.getframerate()
    # The vowels last one second, and the segment keeps some silence at each side
    assert 1.0 < seconds < 2.0


@some_threads_die
@pytest.mark.usefixtures("extraction")
def test_new_settings_do_not_empty_the_queue(
    pipeline: StreamingPipeline, notices: Queue[ProcessingState]
) -> None:
    pipeline.start_processing("interview.mp3")

    pipeline.set_settings(AppSettings(language="es"))
    pipeline.start_workers()

    assert pipeline.settings.language == "es"
    assert next_result(notices, ProcessingStage.EXTRACT_AUDIO).status == "completed"
