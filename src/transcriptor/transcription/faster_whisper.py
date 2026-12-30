"""Speech recognition with faster-whisper, which runs Whisper on CTranslate2."""

import logging
import wave
from collections.abc import Iterable, Iterator
from dataclasses import replace
from itertools import chain, pairwise
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np
import numpy.typing as npt

from . import EngineError, Sentence, Transcription, devices
from .devices import Device

if TYPE_CHECKING:
    from faster_whisper.transcribe import Segment, TranscriptionInfo

RATE = 16000  # samples per second of the WAV, and the only rate that Whisper takes
SILENCE = 2.0  # seconds: the shortest silence that the filter takes out

type Samples = npt.NDArray[np.float32]

logger = logging.getLogger(__name__)


class FasterWhisperTranscriber:
    """A Whisper model in memory, on an NVIDIA card or on the processor.

    If the card fails, the processor does what is left.
    """

    def __init__(
        self, folder: Path, model: str, device: Device, compute_type: str = "auto"
    ) -> None:
        self.model = model
        self.device = device.name
        self.warnings: list[str] = []
        self._folder = folder
        self._compute_type = compute_type
        try:
            self._load(device)
        except RuntimeError as error:
            self._leave_the_card(error)

    def transcribe(
        self,
        path: Path,
        *,
        language: str | None = None,
        beam_size: int = 5,
        start_at: float = 0.0,
    ) -> Transcription:
        """Transcribe a WAV of 16 kHz and 16 bits from a given second onwards."""
        samples = _read(path)
        segments, info = self._begin(samples, language, beam_size, start_at)
        return Transcription(
            # In a silence, Whisper gives a language that means nothing
            language=info.language if info.duration_after_vad else language,
            duration=len(samples) / RATE,
            segments=self._sentences(
                segments, samples, info.language, beam_size, start_at
            ),
        )

    def _load(self, device: Device) -> None:
        """Bring the model to the memory of a device."""
        from faster_whisper import WhisperModel

        try:
            self._whisper = WhisperModel(
                str(self._folder),
                device=device.name,
                device_index=device.index,
                compute_type=devices.compute_type(self._compute_type, device.name),
            )
        except (RuntimeError, MemoryError) as error:
            if device.name == "cuda":
                raise
            raise EngineError(
                f"The model {self.model} could not be loaded ({error}). If this "
                "computer has little memory, choose a smaller model."
            ) from error

    def _leave_the_card(self, error: RuntimeError) -> None:
        """Give the work to the processor, unless it is the one that has failed."""
        if self.device == "cpu":
            raise error
        logger.warning("The graphics card has failed: %s", error)
        self.warnings.append(
            f"The graphics card could not be used ({error}), so the processor did the "
            "work. It takes longer."
        )
        self.device = "cpu"
        self._load(Device("cpu"))

    def _begin(
        self, samples: Samples, language: str | None, beam_size: int, start_at: float
    ) -> "tuple[Iterable[Segment], TranscriptionInfo]":
        """Look for the speech from a second onwards, and for its language."""
        try:
            return self._whisper.transcribe(  # pyright: ignore[reportUnknownMemberType]
                samples[round(start_at * RATE) :],
                language=language,
                beam_size=beam_size,
                # One without the other gives wrong times to what follows a silence
                vad_filter=True,
                word_timestamps=True,
            )
        except RuntimeError as error:
            self._leave_the_card(error)
            return self._begin(samples, language, beam_size, start_at)

    def _sentences(
        self,
        segments: "Iterable[Segment]",
        samples: Samples,
        language: str,
        beam_size: int,
        start_at: float,
    ) -> Iterator[Sentence]:
        """Give the sentences one by one, with their times in the whole file."""
        done = start_at
        try:
            for segment in chain.from_iterable(map(_separate, segments)):
                sentence = _translate(segment, start_at)
                if sentence["text"]:
                    yield sentence
                done = sentence["end"]
        except RuntimeError as error:
            self._leave_the_card(error)
            segments, _ = self._begin(samples, language, beam_size, done)
            yield from self._sentences(segments, samples, language, beam_size, done)


def _read(path: Path) -> Samples:
    """Read a WAV as the numbers from -1 to 1 that Whisper takes."""
    with wave.open(str(path)) as audio:
        samples = np.frombuffer(audio.readframes(audio.getnframes()), dtype="<i2")
    return samples * np.float32(1 / 32768)


def _separate(segment: "Segment") -> "Iterator[Segment]":
    """Cut a sentence where it has a long silence inside.

    Whisper does not hear the silences that the filter takes out, so it can join the end
    of a sentence with the start of another that comes much later.
    """
    words = segment.words or []
    cuts = [
        number
        for number, (word, following) in enumerate(pairwise(words), 1)
        if following.start - word.end >= SILENCE
    ]
    if not cuts:
        yield segment
        return
    for first, last in pairwise([0, *cuts, len(words)]):
        part = words[first:last]
        text = "".join(word.word for word in part)
        yield replace(
            segment, start=part[0].start, end=part[-1].end, text=text, words=part
        )


def _translate(segment: "Segment", start_at: float) -> Sentence:
    """Give a sentence its times in the whole file and the form that is saved."""

    def moment(seconds: float) -> float:
        return round(float(seconds) + start_at, 2)

    return {
        "start": moment(segment.start),
        "end": moment(segment.end),
        "text": segment.text.strip(),
        "words": [
            {
                "word": word.word.strip(),
                "start": moment(word.start),
                "end": moment(word.end),
                "score": round(float(word.probability), 3),
            }
            for word in segment.words or ()
            if word.word.strip()
        ],
    }
