"""Files with a real voice, from the moment when they are added until their text.

Nothing is fake here: these tests need the model ``tiny``, which they download.
"""

import json
import re
import time
import wave
from collections.abc import Iterable, Iterator
from itertools import pairwise
from pathlib import Path

import jiwer
import numpy as np
import pytest
from faster_whisper import WhisperModel
from numpy.typing import NDArray

from transcriptor.pipeline.streaming import ProcessingState, StreamingPipeline
from transcriptor.transcription import Sentence, models
from transcriptor.transcription.devices import Device
from transcriptor.transcription.faster_whisper import FasterWhisperTranscriber
from transcriptor.utils.config import AppSettings

from .fakes.voice import RATE, save

pytestmark = pytest.mark.model

SPEECH = Path(__file__).parent / "media" / "speech"
KENNEDY = (
    "and so my fellow americans ask not what your country can do for you "
    "ask what you can do for your country"
)


@pytest.fixture
def notices() -> list[ProcessingState]:
    """What the window would hear."""
    return []


@pytest.fixture
def pipeline(
    tmp_path: Path, notices: list[ProcessingState]
) -> Iterator[StreamingPipeline]:
    settings = AppSettings(model_size="tiny", backend="cpu")
    pipeline = StreamingPipeline(tmp_path / "jobs", settings)
    pipeline.set_progress_callback(notices.append)
    yield pipeline
    pipeline.stop_workers()


@pytest.fixture
def tiny() -> Path:
    """The folder of the model."""

    def say_nothing(_message: str, _done: float) -> None:
        pass

    return models.download("tiny", say_nothing)


def silence(seconds: float) -> NDArray[np.float64]:
    return np.zeros(round(seconds * RATE))


def kennedy() -> NDArray[np.float64]:
    """Eleven seconds of voice, which start with the first word."""
    with wave.open(str(SPEECH / "kennedy.wav")) as audio:
        samples = np.frombuffer(audio.readframes(audio.getnframes()), dtype="<i2")
    return samples / 32768


def plain(texts: Iterable[str]) -> str:
    """Leave only the words, which is what counts as an error or not."""
    return " ".join(re.sub(r"[^\w\s]", " ", " ".join(texts).lower()).split())


def says_all(sentences: list[Sentence]) -> bool:
    """Tell whether both halves of the sentence of Kennedy are there, and only once.

    The smallest model confuses some words, and not the same ones on each processor.
    With a half missing or repeated, more than a third of them would be wrong.
    """
    return jiwer.wer(KENNEDY, plain(s["text"] for s in sentences)) < 0.3


def test_what_is_said_after_a_silence_keeps_its_time(
    pipeline: StreamingPipeline, tiny: Path, tmp_path: Path
) -> None:
    """Kennedy starts at the second 5, and says the same again at the second 26."""
    pieces = [silence(5), kennedy(), silence(10), kennedy()]
    path = save(tmp_path / "speech.wav", np.concatenate(pieces))

    sentences = pipeline.process_file(path)

    for sentence, following in pairwise(sentences):
        assert sentence["start"] < sentence["end"] <= following["start"]
    first = [sentence for sentence in sentences if sentence["start"] < 16]
    second = [sentence for sentence in sentences if sentence["start"] > 16]
    for start, part in (5, first), (26, second):
        assert part[0]["start"] == pytest.approx(start, abs=0.5)
        assert part[-1]["end"] <= start + 11
        assert says_all(part), part
        for sentence in part:
            assert plain(w["word"] for w in sentence["words"]) == plain(
                [sentence["text"]]
            )

    # Whoever goes on after the first part finds the second one, and at the same time
    engine = FasterWhisperTranscriber(tiny, "tiny", Device("cpu"))
    wav = pipeline.job_dir(path) / "audio.wav"
    rest = engine.transcribe(wav, language="en", start_at=first[-1]["end"])
    found: list[Sentence] = list(rest.segments)
    assert says_all(found), found
    assert found[0]["start"] == pytest.approx(second[0]["start"], abs=0.5)


def test_an_interview_keeps_its_short_answers(
    pipeline: StreamingPipeline, tiny: Path
) -> None:
    """Twelve sentences, and four of them are a single word."""
    path = SPEECH / "interview.wav"
    said = json.loads((SPEECH / "interview.json").read_text(encoding="utf-8"))
    truth = plain(sentence["text"] for sentence in said)

    sentences = pipeline.process_file(str(path))

    assert len(sentences) == len(said) == 12
    whisper = WhisperModel(str(tiny), device="cpu", compute_type="float32")
    alone, _ = whisper.transcribe(str(path))  # pyright: ignore[reportUnknownMemberType]
    ours = plain(sentence["text"] for sentence in sentences)
    assert jiwer.wer(truth, ours) <= jiwer.wer(truth, plain(s.text for s in alone))


@pytest.mark.parametrize("seconds", [12, 0.05, 0])
def test_a_file_without_voice_ends_well(
    seconds: float,
    pipeline: StreamingPipeline,
    notices: list[ProcessingState],
    tmp_path: Path,
) -> None:
    path = save(tmp_path / "silence.wav", silence(seconds))

    assert pipeline.process_file(path) == []

    assert (notices[-1].status, notices[-1].message) == ("completed", "No speech found")


def test_the_real_engine_stops_in_the_middle_of_a_calculation(
    pipeline: StreamingPipeline, notices: list[ProcessingState], tmp_path: Path
) -> None:
    path = save(tmp_path / "speech.wav", np.tile(kennedy(), 12))
    pipeline.start_workers()
    pipeline.start_processing(path)
    limit = time.monotonic() + 600
    while not any(state.message == "Transcribing" for state in notices):
        assert time.monotonic() < limit, notices
        time.sleep(0.01)

    start = time.monotonic()
    pipeline.stop_workers()

    assert time.monotonic() - start < 2
    assert notices[-1].status == "cancelled"
