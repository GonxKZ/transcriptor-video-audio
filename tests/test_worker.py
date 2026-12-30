"""The process where the engine works. The pipeline tests see it at work."""

import inspect
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from transcriptor.audio.extraction import extract_audio
from transcriptor.transcription import Report, devices, faster_whisper, models
from transcriptor.transcription.devices import Device
from transcriptor.transcription.faster_whisper import FasterWhisperTranscriber
from transcriptor.transcription.worker import (
    TaskError,
    Transcribe,
    Worker,
    create_engine,
)
from transcriptor.utils.config import AppSettings

from .fakes.engine import Diary, FakeEngine, FakeFactory, extract, tell_what_is_loaded
from .fakes.engine_hub import serve_hub


@pytest.mark.parametrize(
    ("fake", "real"),
    [
        (FakeEngine.transcribe, FasterWhisperTranscriber.transcribe),
        (FakeFactory(Diary(Path())), create_engine),
        (extract, extract_audio),
    ],
)
def test_the_fakes_are_called_like_the_real_ones(
    fake: Callable[..., Any], real: Callable[..., Any]
) -> None:
    def describe(function: Callable[..., Any]) -> list[object]:
        signature = inspect.signature(function)
        # Two functions that do the same are different, and extract_audio has one
        return [
            signature.return_annotation,
            *(
                (p.name, p.kind, p.annotation, callable(p.default) or p.default)
                for p in signature.parameters.values()
            ),
        ]

    assert describe(fake) == describe(real)


def test_the_process_loads_neither_qt_nor_torch(tmp_path: Path) -> None:
    worker = Worker(tell_what_is_loaded)
    task = Transcribe(tmp_path / "audio.wav", AppSettings(), None, 0.0)

    with pytest.raises(TaskError, match="Loaded: nothing"):
        list(worker.run(task, threading.Event()))

    worker.stop()


def test_the_process_finds_no_network_in_the_tests(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``refused_hosts`` does not reach that process, so ``home`` puts it offline."""
    worker = Worker(create_engine)
    settings = AppSettings(model_size="tiny", backend="cpu")
    task = Transcribe(tmp_path / "audio.wav", settings, None, 0.0)

    with serve_hub() as hub:
        monkeypatch.setenv("HF_ENDPOINT", hub.url)
        with pytest.raises(
            TaskError, match="The model tiny .* could not be downloaded"
        ):
            list(worker.run(task, threading.Event()))
        worker.stop()

    assert hub.requests == []


@dataclass
class NewSettings(AppSettings):
    """The settings when they can also say how to calculate."""

    compute_type: str = "int8"


@pytest.mark.parametrize(
    ("settings", "cards", "device", "compute_type", "warnings"),
    [
        (AppSettings(model_size="tiny"), 0, Device("cpu"), "auto", 0),
        (AppSettings(model_size="tiny"), 1, Device("cuda"), "auto", 0),
        (NewSettings(model_size="tiny", backend="cpu"), 1, Device("cpu"), "int8", 0),
        # Whoever asks for a card has to know that nobody has used it
        (AppSettings(model_size="tiny", backend="cuda:0"), 0, Device("cpu"), "auto", 1),
    ],
)
def test_the_engine_is_the_one_of_the_settings(
    settings: AppSettings,
    cards: int,
    device: Device,
    compute_type: str,
    warnings: int,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    messages: list[str] = []
    created: list[tuple[object, ...]] = []

    class Transcriber:
        def __init__(self, *arguments: object) -> None:
            created.append(arguments)
            self.warnings: list[str] = []

    def download(name: str, report: Report) -> Path:
        report(f"Downloading {name}", 0.5)
        return tmp_path

    monkeypatch.setattr("ctranslate2.get_cuda_device_count", lambda: cards)
    monkeypatch.setattr(models, "download", download)
    monkeypatch.setattr(faster_whisper, "FasterWhisperTranscriber", Transcriber)

    def hear(message: str, done: float) -> None:
        messages.append(message)

    engine = create_engine(settings, hear)

    assert created == [(tmp_path, "tiny", device, compute_type)]
    assert messages == ["Downloading tiny", "Loading the model tiny"]
    assert len(engine.warnings) == warnings


def test_auto_is_the_model_that_suits_the_device(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def profile(device: str) -> models.Profile:
        return models.Profile("", {"cuda": "medium", "cpu": "base"}[device], "auto")

    def choose(backend: str) -> Device:
        return Device("cuda" if backend == "auto" else "cpu")

    monkeypatch.setattr(models, "default_profile", profile)
    monkeypatch.setattr(devices, "choose", choose)

    assert models.choose("auto", "auto") == "medium"
    assert models.choose("auto", "cpu") == "base"
    assert models.choose("tiny", "auto") == "tiny"
