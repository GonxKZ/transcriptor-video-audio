"""What the application asks from faster-whisper, checked without any model."""

import inspect
import wave
from collections.abc import Iterator
from pathlib import Path
from typing import Any, cast

import faster_whisper
import numpy as np
import pytest
from faster_whisper.transcribe import (
    Segment,
    TranscriptionInfo,
    TranscriptionOptions,
    WhisperModel,
    Word,
)
from faster_whisper.vad import VadOptions

from transcriptor.transcription import EngineError, devices
from transcriptor.transcription.devices import Device
from transcriptor.transcription.faster_whisper import FasterWhisperTranscriber

RATE = 16000
NO_LIBRARY = "Library libcublas.so.12 is not found or cannot be loaded"


def segment(start: float, end: float, text: str) -> Segment:
    """A sentence as faster-whisper gives it, whose words begin with a space."""
    words = text.split()
    step = (end - start) / len(words) if words else 0
    return Segment(
        id=1,
        seek=0,
        start=start,
        end=end,
        text=f" {text}",
        tokens=[],
        avg_logprob=0.0,
        compression_ratio=1.0,
        no_speech_prob=0.0,
        words=[
            Word(start + step * i, start + step * (i + 1), f" {word}", 0.5)
            for i, word in enumerate(words)
        ],
        temperature=0.0,
    )


class FakeWhisper:
    """Takes the place of ``WhisperModel`` and writes down what is asked of it."""

    sentences: tuple[Segment, ...] = ()
    speech = 1.0  # seconds
    fails_when = ""  # "loading", "starting" or "halfway", and only on a card

    loaded: list[str]
    asked: list[tuple[Any, dict[str, Any]]]

    def __init__(self, folder: str, *, device: str, **options: Any) -> None:
        inspect.signature(WhisperModel).bind(folder, device=device, **options)
        self.device = device
        self.loaded.append(device)
        self._fail("loading")

    def _fail(self, moment: str) -> None:
        if moment == self.fails_when and self.device == "cuda":
            raise RuntimeError(NO_LIBRARY)

    def transcribe(
        self, samples: Any, **options: Any
    ) -> tuple[Iterator[Segment], TranscriptionInfo]:
        real = inspect.signature(WhisperModel.transcribe)  # pyright: ignore[reportUnknownArgumentType, reportUnknownMemberType]
        arguments = real.bind(self, samples, **options)
        arguments.apply_defaults()
        self.asked.append((samples, arguments.arguments))
        self._fail("starting")
        info = TranscriptionInfo(
            language="es",
            language_probability=0.9,
            duration=len(samples) / RATE,
            duration_after_vad=self.speech,
            all_language_probs=None,
            transcription_options=cast(TranscriptionOptions, None),
            vad_options=VadOptions(),
        )
        return self._segments(), info

    def _segments(self) -> Iterator[Segment]:
        for number, sentence in enumerate(self.sentences):
            if number:
                self._fail("halfway")
            yield sentence


@pytest.fixture
def whisper(monkeypatch: pytest.MonkeyPatch) -> type[FakeWhisper]:
    """The stand-in for the model, which each test sets up."""

    class Whisper(FakeWhisper):
        loaded: list[str] = []
        asked: list[tuple[Any, dict[str, Any]]] = []

    def exact(_wanted: str, _device: str) -> str:
        return "float32"

    monkeypatch.setattr(faster_whisper, "WhisperModel", Whisper)
    # On a computer without a card, asking what the card can do is already an error
    monkeypatch.setattr(devices, "compute_type", exact)
    return Whisper


@pytest.fixture
def wav(tmp_path: Path) -> Path:
    """Ten seconds of sound, each sample different from the ones around it."""
    path = tmp_path / "audio.wav"
    samples = np.arange(10 * RATE) % 2000 * 16 - 16000
    with wave.open(str(path), "wb") as file:
        file.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
        file.writeframes(samples.astype("<i2").tobytes())
    return path


def make_engine(tmp_path: Path, device: str = "cpu") -> FasterWhisperTranscriber:
    return FasterWhisperTranscriber(tmp_path, "tiny", Device(device), "float32")


def test_gives_each_sentence_with_its_words(
    whisper: type[FakeWhisper], wav: Path, tmp_path: Path
) -> None:
    whisper.sentences = (segment(1, 2, "Buenos días."), segment(4, 5, "Adiós."))

    found = make_engine(tmp_path).transcribe(wav)

    assert (found.language, found.duration) == ("es", 10)
    assert list(found.segments) == [
        {
            "start": 1.0,
            "end": 2.0,
            "text": "Buenos días.",
            "words": [
                {"word": "Buenos", "start": 1.0, "end": 1.5, "score": 0.5},
                {"word": "días.", "start": 1.5, "end": 2.0, "score": 0.5},
            ],
        },
        {
            "start": 4.0,
            "end": 5.0,
            "text": "Adiós.",
            "words": [{"word": "Adiós.", "start": 4.0, "end": 5.0, "score": 0.5}],
        },
    ]


def test_skips_the_silences_and_asks_for_the_times_of_the_words(
    whisper: type[FakeWhisper], wav: Path, tmp_path: Path
) -> None:
    """Without one of the two, a sentence takes the time of the silence before it."""
    make_engine(tmp_path).transcribe(wav, language="es", beam_size=3)

    samples, options = whisper.asked[0]
    assert options["vad_filter"]
    assert options["word_timestamps"]
    assert (options["language"], options["beam_size"]) == ("es", 3)
    # What it does by itself: more freedom each time that a sentence comes out badly
    assert options["temperature"] == [0.0, 0.2, 0.4, 0.6, 0.8, 1.0]
    np.testing.assert_allclose(samples, faster_whisper.decode_audio(str(wav)))


@pytest.mark.parametrize(
    ("silence", "sentences"),
    [
        (1.9, [(1.0, 5.9, "Hola. Buenos días.")]),
        (2.0, [(1.0, 2.0, "Hola."), (4.0, 6.0, "Buenos días.")]),
    ],
)
def test_no_sentence_has_a_long_silence_inside(
    silence: float,
    sentences: list[tuple[float, float, str]],
    whisper: type[FakeWhisper],
    wav: Path,
    tmp_path: Path,
) -> None:
    """The filter hides it from Whisper, which can join what there is on both sides."""
    joined = segment(1, 4, "Hola. Buenos días.")
    joined.end += silence
    assert joined.words
    for word in joined.words[1:]:
        word.start += silence
        word.end += silence
    whisper.sentences = (joined,)

    found = list(make_engine(tmp_path).transcribe(wav).segments)

    assert [(s["start"], s["end"], s["text"]) for s in found] == sentences
    words = [word["word"] for sentence in found for word in sentence["words"]]
    assert words == ["Hola.", "Buenos", "días."]


def test_goes_on_from_a_second(
    whisper: type[FakeWhisper], wav: Path, tmp_path: Path
) -> None:
    whisper.sentences = (segment(0.5, 1.5, "Adiós."),)

    found = make_engine(tmp_path).transcribe(wav, start_at=4.25)
    sentences = list(found.segments)

    assert len(whisper.asked[0][0]) == 5.75 * RATE
    assert found.duration == 10
    assert (sentences[0]["start"], sentences[0]["end"]) == (4.75, 5.75)
    assert sentences[0]["words"][0]["start"] == 4.75


def test_without_speech_there_is_no_language(
    whisper: type[FakeWhisper], wav: Path, tmp_path: Path
) -> None:
    """Whisper always gives one, and for a silence it means nothing."""
    whisper.speech = 0.0

    found = make_engine(tmp_path).transcribe(wav)

    assert found.language is None
    assert list(found.segments) == []


@pytest.mark.parametrize("moment", ["loading", "starting", "halfway"])
def test_the_processor_replaces_a_card_that_fails(
    moment: str, whisper: type[FakeWhisper], wav: Path, tmp_path: Path
) -> None:
    whisper.sentences = (segment(1, 2, "Buenos días."), segment(4, 5, "Adiós."))
    whisper.fails_when = moment

    engine = make_engine(tmp_path, "cuda")
    texts = [sentence["text"] for sentence in engine.transcribe(wav).segments]

    assert whisper.loaded == ["cuda", "cpu"]
    assert engine.device == "cpu"
    assert len(engine.warnings) == 1
    assert NO_LIBRARY in engine.warnings[0]
    if moment == "halfway":
        # The processor starts where the card stopped, two seconds after the beginning
        samples, options = whisper.asked[1]
        assert (len(samples), options["language"]) == (8 * RATE, "es")
        assert texts == ["Buenos días.", "Buenos días.", "Adiós."]
    else:
        assert texts == ["Buenos días.", "Adiós."]


def test_says_that_the_model_does_not_load(
    whisper: type[FakeWhisper], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def run_out_of_memory(*_: Any, **__: Any) -> None:
        raise MemoryError("std::bad_alloc")

    monkeypatch.setattr(whisper, "__init__", run_out_of_memory)

    with pytest.raises(EngineError, match="The model tiny could not be loaded"):
        make_engine(tmp_path)
