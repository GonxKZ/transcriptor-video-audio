"""Choosing between an NVIDIA card and the processor."""

import ctranslate2
import pytest

from transcriptor.transcription import devices
from transcriptor.transcription.devices import Device

# What CTranslate2 answers in a computer with a recent card
CALCULATIONS = {
    "cpu": {"float32", "int8", "int8_float32"},
    "cuda": {"float32", "float16", "int8", "int8_float16", "int8_float32"},
}


def put_cards(count: int, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ctranslate2, "get_cuda_device_count", lambda: count)


@pytest.mark.parametrize(
    ("backend", "cards", "device"),
    [
        ("auto", 0, Device("cpu")),
        ("auto", 1, Device("cuda")),
        ("cpu", 1, Device("cpu")),
        ("cuda", 1, Device("cuda")),
        # As PyTorch writes them, which the engine does not understand
        ("cuda:0", 1, Device("cuda", 0)),
        ("cuda:1", 2, Device("cuda", 1)),
        # There is no such card
        ("cuda", 0, Device("cpu")),
        ("cuda:1", 1, Device("cpu")),
    ],
)
def test_chooses_the_device_of_the_settings(
    backend: str, cards: int, device: Device, monkeypatch: pytest.MonkeyPatch
) -> None:
    put_cards(cards, monkeypatch)

    assert devices.choose(backend) == device


@pytest.mark.parametrize(
    ("wanted", "device", "chosen"),
    [
        ("auto", "cuda", "float16"),
        ("auto", "cpu", "float32"),
        ("int8", "cpu", "int8"),
        ("int8_float16", "cuda", "int8_float16"),
        # Chosen for a card that does not work: the processor takes over
        ("float16", "cpu", "float32"),
    ],
)
def test_chooses_a_calculation_that_the_device_can_do(
    wanted: str, device: str, chosen: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        ctranslate2, "get_supported_compute_types", CALCULATIONS.__getitem__
    )

    assert devices.compute_type(wanted, device) == chosen


def test_an_old_card_does_without_the_calculation_it_does_not_know(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    old = {"cuda": {"float32", "int8"}}
    monkeypatch.setattr(ctranslate2, "get_supported_compute_types", old.__getitem__)

    assert devices.compute_type("auto", "cuda") == "float32"
