"""Where the engine works: on an NVIDIA card or on the processor.

The functions import CTranslate2 when they are called. With PyTorch installed, it brings
PyTorch along, and the application has to open without waiting for that.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Device:
    """A device, with the name and the number that CTranslate2 expects."""

    name: str  # "cuda" or "cpu"
    index: int = 0


def choose(backend: str) -> Device:
    """Return the device of a setting: "auto", "cpu", "cuda" or, for a second card,
    "cuda:1".

    Without that card, it is the processor.
    """
    import ctranslate2

    name, _, index = backend.partition(":")
    card = Device("cuda", int(index or 0))
    cards = int(ctranslate2.get_cuda_device_count())  # pyright: ignore[reportUnknownMemberType, reportUnknownArgumentType]
    return card if name != "cpu" and card.index < cards else Device("cpu")


def compute_type(wanted: str, device: str) -> str:
    """Return how to calculate on a device: the way that was asked for, if it has it.

    For "auto", and instead of one that it lacks, it is the most exact that runs well.
    """
    import ctranslate2

    possible = set[str](ctranslate2.get_supported_compute_types(device))  # pyright: ignore[reportUnknownMemberType, reportUnknownArgumentType]
    if wanted in possible:
        return wanted
    return "float16" if device == "cuda" and "float16" in possible else "float32"
