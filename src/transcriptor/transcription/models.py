"""The speech models: which ones there are and how they reach this computer."""

import errno
import os
import threading
from collections.abc import Callable, Generator, Iterable
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from pathlib import Path

from . import EngineError, Report, devices

# The files of a repository that faster-whisper reads. Some have one and others another
FILES = (
    "config.json",
    "model.bin",
    "preprocessor_config.json",
    "tokenizer.json",
    "vocabulary.*",
)

# Only large-v3 knows the last one, Cantonese
WHISPER_LANGUAGES = """
en zh de es ru ko fr ja pt tr pl ca nl ar sv it id hi fi vi he uk el ms cs ro da hu ta
no th ur hr bg lt la mi ml cy sk te fa lv bn sr az sl kn et mk br eu is hy ne mn bs kk
sq sw gl mr pa si km sn yo so af oc ka be tg sd gu am yi lo uz fo ht ps tk nn mt sa lb
my bo tl mg as tt haw ln ha ba jw su yue"""
LANGUAGES = tuple(WHISPER_LANGUAGES.split())


@dataclass(frozen=True)
class Model:
    """A model of Hugging Face."""

    repository: str
    revision: str  # a commit: a branch would let others change what is downloaded
    size: int  # of the files that it needs, in bytes
    languages: tuple[str, ...] = LANGUAGES[:-1]


@dataclass(frozen=True)
class Profile:
    """A choice for whoever does not want to know about models."""

    name: str
    model: str
    compute_type: str  # "auto" is the one that suits each device


MODELS = {
    "tiny": Model(
        "Systran/faster-whisper-tiny",
        "d90ca5fe260221311c53c58e660288d3deb8d356",
        78_203_619,
    ),
    "base": Model(
        "Systran/faster-whisper-base",
        "ebe41f70d5b6dfa9166e2c581c45c9c0cfc57b66",
        147_882_941,
    ),
    "small": Model(
        "Systran/faster-whisper-small",
        "536b0662742c02347bc0e980a01041f333bce120",
        486_212_372,
    ),
    "medium": Model(
        "Systran/faster-whisper-medium",
        "08e178d48790749d25932bbc082711ddcfdfbc4f",
        1_530_571_735,
    ),
    "large-v3": Model(
        "Systran/faster-whisper-large-v3",
        "edaa852ec7e145841d8ffdb056a99866b5f0a478",
        3_090_835_702,
        LANGUAGES,
    ),
}

# Provisional: nobody has measured yet which one suits each computer
PROFILES = (
    Profile("Fast", "base", "auto"),
    Profile("Balanced", "small", "auto"),
    Profile("Best", "medium", "auto"),
)


def default_profile(device: str) -> Profile:
    """Return what "auto" means on a device, which is "cuda" or "cpu"."""
    return PROFILES[1]


def choose(wanted: str, backend: str) -> str:
    """Return the model of a setting: "auto" is the one that suits the device."""
    if wanted != "auto":
        return wanted
    return default_profile(devices.choose(backend).name).model


def download(name: str, report: Report) -> Path:
    """Return the folder of a model, after downloading whatever is missing.

    A complete model needs no network, and a download that was cut goes on where it
    stopped.
    """
    # The other protocol, Xet, writes the file in jumps and starts it again after a cut.
    # huggingface_hub looks at this variable only when it is imported
    os.environ.setdefault("HF_HUB_DISABLE_XET", "1")
    from huggingface_hub.utils.tqdm import disable_progress_bars

    model = MODELS[name]
    if folder := _find(model):
        return folder

    title = f"model {name} ({model.size / 2**20:.0f} MB)"
    advice = "Check the internet connection and try again."
    disable_progress_bars()
    try:
        with _progress(model, lambda done: report(f"Downloading {title}", done)):
            _snapshot(model)
        folder = _find(model)
    except OSError as error:
        if error.errno == errno.ENOSPC:
            advice = "The disk is full. Free some space and try again."
        raise EngineError(f"The {title} could not be downloaded. {advice}") from error
    # Without network, huggingface_hub gives any folder that it has, even half empty
    if not folder:
        raise EngineError(f"The {title} could not be downloaded. {advice}")
    return folder


def _find(model: Model) -> Path | None:
    """Return the folder of a model if all its files are on this computer."""
    from huggingface_hub.errors import LocalEntryNotFoundError

    try:
        folder = _snapshot(model, only_here=True)
    except LocalEntryNotFoundError:
        return None
    files = [file for name in FILES for file in folder.glob(name)]
    return folder if _size(files) == model.size else None


def _snapshot(model: Model, only_here: bool = False) -> Path:
    """Return the folder of a model, which huggingface_hub keeps in its own cache."""
    from huggingface_hub import snapshot_download  # pyright: ignore[reportUnknownVariableType]

    folder = snapshot_download(
        model.repository,
        revision=model.revision,
        allow_patterns=[*FILES],
        local_files_only=only_here,
    )
    return Path(folder)


@contextmanager
def _progress(model: Model, tell: Callable[[float], None]) -> Generator[None]:
    """Tell, twice a second, how much of a model is on the disk.

    The progress bar of huggingface_hub 0.36 counts files, and one of them is nearly the
    whole model.
    """
    from huggingface_hub import constants

    name = f"models--{model.repository.replace('/', '--')}"
    folder = Path(constants.HF_HUB_CACHE, name)
    finished = threading.Event()

    def watch() -> None:
        while not finished.is_set():
            # A complete file is also in another folder, with a link
            files = (file for file in folder.rglob("*") if not file.is_symlink())
            tell(min(1.0, _size(files) / model.size))
            finished.wait(0.5)

    watcher = threading.Thread(target=watch, daemon=True)
    watcher.start()
    try:
        yield
    finally:
        finished.set()
        watcher.join()
    tell(1.0)


def _size(files: Iterable[Path]) -> int:
    """Add up the bytes of some files."""
    total = 0
    for file in files:
        # A file changes its name when it is complete, and this may see it halfway
        with suppress(FileNotFoundError):
            if file.is_file():
                total += file.stat().st_size
    return total
