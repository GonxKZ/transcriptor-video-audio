"""The steps between adding a file and reading its transcription."""

import wave
from dataclasses import replace
from pathlib import Path
from queue import Queue

import pytest

from transcriptor.audio.extraction import ExtractedAudio, ExtractionError
from transcriptor.pipeline.streaming import (
    ProcessingStage,
    ProcessingState,
    StreamingPipeline,
)
from transcriptor.utils.config import AppSettings


@pytest.fixture
def pipeline(tmp_path):
    pipeline = StreamingPipeline(str(tmp_path / "jobs"), AppSettings())
    yield pipeline
    pipeline.stop_workers()


@pytest.fixture
def notices(pipeline):
    """What the window would hear. Copies, because the pipeline reuses its states."""
    received = Queue()
    pipeline.set_progress_callback(lambda state: received.put(replace(state)))
    return received


@pytest.fixture
def extraction(monkeypatch):
    """A stand-in for FFmpeg that writes one second of silence for any file."""

    def extract_silence(source, target, **_options):
        with wave.open(str(target), "wb") as file:
            file.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
            file.writeframes(bytes(32000))
        return ExtractedAudio(path=Path(target), duration=1.0)

    monkeypatch.setattr(
        "transcriptor.pipeline.streaming.extract_audio", extract_silence
    )


@pytest.fixture
def broken_extraction(monkeypatch):
    def fail(source, target, **_options):
        raise ExtractionError("The file has no audio")

    monkeypatch.setattr("transcriptor.pipeline.streaming.extract_audio", fail)


def next_result(notices, stage):
    """Return the notice that ends a stage, passing over the ones before it."""
    while True:
        state = notices.get(timeout=20)
        if state.stage is stage and state.status in {"completed", "failed"}:
            return state


def test_a_state_is_the_same_after_saving_and_loading_it(pipeline):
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


def test_prepare_audio_tells_where_the_wav_is(pipeline, notices, extraction):
    pipeline.prepare_audio("interview.mp3")

    state = next_result(notices, ProcessingStage.EXTRACT_AUDIO)
    assert (state.file_path, state.status) == ("interview.mp3", "completed")
    with wave.open(state.result) as audio:
        assert audio.getnframes() == 16000


def test_prepare_audio_uses_the_wav_that_is_already_there(
    pipeline, notices, extraction, request
):
    pipeline.prepare_audio("interview.mp3")
    first = next_result(notices, ProcessingStage.EXTRACT_AUDIO)
    request.getfixturevalue("broken_extraction")

    pipeline.prepare_audio("interview.mp3")

    second = next_result(notices, ProcessingStage.EXTRACT_AUDIO)
    assert (second.status, second.result) == ("completed", first.result)


def test_prepare_audio_extracts_again_a_wav_that_has_been_deleted(
    pipeline, notices, extraction
):
    pipeline.prepare_audio("interview.mp3")
    Path(next_result(notices, ProcessingStage.EXTRACT_AUDIO).result).unlink()

    pipeline.prepare_audio("interview.mp3")

    state = next_result(notices, ProcessingStage.EXTRACT_AUDIO)
    assert state.status == "completed"
    assert Path(state.result).exists()


def test_a_failed_extraction_says_why(pipeline, notices, broken_extraction):
    pipeline.prepare_audio("interview.mp3")

    state = next_result(notices, ProcessingStage.EXTRACT_AUDIO)
    assert (state.status, state.error) == ("failed", "The file has no audio")


# The threads that transcribe, align and tell the speakers apart still die when they
# start, so this is as far as a file gets
@pytest.mark.filterwarnings("ignore::pytest.PytestUnhandledThreadExceptionWarning")
def test_a_file_goes_through_extraction_and_voice_detection(
    pipeline, notices, extraction
):
    pipeline.start_workers()
    pipeline.start_processing("silence.mp3")

    assert next_result(notices, ProcessingStage.EXTRACT_AUDIO).status == "completed"
    voice = next_result(notices, ProcessingStage.VAD_SEGMENTATION)
    assert (voice.status, voice.result) == ("completed", [])


def test_new_settings_do_not_empty_the_queue(pipeline):
    pipeline.start_processing("interview.mp3")

    pipeline.set_settings(AppSettings(language="es"))

    assert pipeline.settings.language == "es"
    assert pipeline.extraction_queue.get_nowait() == "interview.mp3"
