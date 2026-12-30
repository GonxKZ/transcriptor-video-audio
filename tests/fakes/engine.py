"""An engine without a model, for the tests that work with the process of the real one.

The sound of a file is its own text: ``extract`` puts its letters in a WAV, in capitals
if it has to raise the volume, and the engine gives back each line as a sentence that
lasts a second. A test cannot change any of this with ``monkeypatch``, because it runs
in another process. Instead, some texts are orders, and the ones for the engine are
obeyed only the first time:

    WAIT           stay here, as in a long calculation, until somebody ends the process
    BREAK          end the process
    FAIL           raise an error that nobody expects
    LOSE THE CARD  go on with the processor

    NO AUDIO       at the start of a file: it cannot be extracted
    BROKEN AUDIO   at the start of a file: extracting it ends the process
    ENDLESS AUDIO  at the start of a file: extracting it never ends
"""

import os
import sys
import time
import wave
from collections.abc import Callable, Iterator
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import numpy as np
from tqdm import tqdm

from transcriptor.audio.extraction import ExtractedAudio, ExtractionError
from transcriptor.transcription import (
    Engine,
    EngineError,
    Report,
    Sentence,
    Transcription,
)
from transcriptor.utils.config import AppSettings


@dataclass(frozen=True)
class Diary:
    """What the engine does, a line for each thing, written from the other process."""

    path: Path

    def write(self, event: str) -> None:
        with self.path.open("a") as file:
            file.write(f"{event}\n")

    def read(self) -> list[str]:
        return self.path.read_text().splitlines() if self.path.exists() else []

    def is_first(self, event: str) -> bool:
        """Write something down and tell whether it had never happened."""
        first = event not in self.read()
        self.write(event)
        return first

    @property
    def beat(self) -> Path:
        """A file that changes all the time while a process waits."""
        return self.path.with_suffix(".beat")

    @property
    def last(self) -> Path:
        """The last sentence that has been recognized, whether it is saved or not."""
        return self.path.with_suffix(".last")

    def wait(self) -> None:
        """Do nothing for ever, but let the test know that the process is alive."""
        while True:
            self.beat.write_text(str(time.time()))
            time.sleep(0.05)


@dataclass
class NewSettings(AppSettings):
    """The settings when they can also say how to calculate."""

    compute_type: str = "auto"


@dataclass
class FakeEngine:
    """Reads the text that the fake extraction has put in the WAV."""

    model: str
    device: str
    warnings: list[str]
    diary: Diary
    pace: float

    def transcribe(
        self,
        path: Path,
        *,
        language: str | None = None,
        beam_size: int = 5,
        start_at: float = 0.0,
    ) -> Transcription:
        with wave.open(str(path)) as audio:
            letters = np.frombuffer(audio.readframes(audio.getnframes()), dtype="<i2")
        lines = letters.astype(np.uint8).tobytes().decode().splitlines()
        self.diary.write(
            f"transcribe in {language} from {start_at:g} with beam {beam_size}"
        )
        return Transcription(
            language=language or ("en" if lines else None),
            duration=float(len(lines)),
            segments=self._speak(lines, int(start_at)),
        )

    def _speak(self, lines: list[str], start: int) -> Iterator[Sentence]:
        for second, line in enumerate(lines[start:], start):
            time.sleep(self.pace)
            if line in {"WAIT", "BREAK", "FAIL", "LOSE THE CARD"}:
                self._obey(line)
            else:
                self.diary.last.write_text(line)
                yield {
                    "start": float(second),
                    "end": second + 1.0,
                    "text": line,
                    "words": [],
                }

    def _obey(self, order: str) -> None:
        if not self.diary.is_first(order):
            return
        if order == "WAIT":
            self.diary.wait()
        if order == "BREAK":
            os._exit(3)
        if order == "FAIL":
            raise RuntimeError("the calculation has no solution")
        self.device = "cpu"
        self.warnings.append("The card has failed.")


@dataclass(frozen=True)
class FakeFactory:
    """Creates the engine, and can stay in a step or fail, as the real one."""

    diary: Diary
    stays: str = ""  # "downloading" or "loading", and only the first time
    fails: bool = False  # as if there was no network, and only the first time
    device: str = "cpu"
    warnings: tuple[str, ...] = ()
    pace: float = 0.0  # seconds for each sentence

    def __call__(self, settings: AppSettings, report: Report) -> Engine:
        # faster-whisper always makes a progress bar, even if nobody is going to see it
        tqdm(disable=True)
        model = settings.model_size
        for step in "downloading", "loading":
            report(f"{step.capitalize()} the model {model}", 1.0)
            if step == self.stays and self.diary.is_first(step):
                self.diary.wait()
        if self.fails and self.diary.is_first("no network"):
            raise EngineError(f"The model {model} could not be downloaded.")
        self.diary.write(f"load {model}")
        warnings = [*self.warnings]
        return FakeEngine(model, self.device, warnings, self.diary, self.pace)


def tell_what_is_loaded(settings: AppSettings, report: Report) -> Engine:
    """Take the place of a factory to look inside the process."""
    heavy = {"PySide6", "torch", "tests.conftest"} & sys.modules.keys()
    raise EngineError(f"Loaded: {', '.join(sorted(heavy)) or 'nothing'}")


def extract(
    source: str | Path,
    target: str | Path,
    *,
    normalize: bool = False,
    cancelled: Callable[[], bool] = lambda: False,
    on_progress: Callable[[float], None] | None = None,
) -> ExtractedAudio:
    """Take the place of ``extract_audio`` with files of text."""
    source, target = Path(source), Path(target)
    text = source.read_bytes()
    if text.startswith(b"NO AUDIO"):
        raise ExtractionError("The file has no audio.")
    if text.startswith(b"BROKEN AUDIO"):
        os._exit(3)
    if text.startswith(b"ENDLESS AUDIO"):
        target.with_suffix(".half").touch()
        if on_progress:
            on_progress(0.5)
        Diary(source).wait()
    letters = np.frombuffer(text.upper() if normalize else text, dtype=np.uint8)
    with wave.open(str(target), "wb") as audio:
        audio.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
        audio.writeframes(letters.astype("<i2").tobytes())
    return ExtractedAudio(target, len(letters) / 16000)


def no_audio(source: str | Path, target: str | Path, **options: Any) -> None:
    """Take the place of ``extract_audio`` when it fails, whatever the file is."""
    raise ExtractionError("The file has no audio.")


def two_tracks(
    source: str | Path, target: str | Path, **options: Any
) -> ExtractedAudio:
    """Take the place of ``extract_audio`` when it has something to say."""
    audio = extract(source, target, **options)
    return replace(audio, warnings=("The file has two tracks.",))
