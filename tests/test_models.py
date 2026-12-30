"""The speech models: which ones there are and how they are downloaded."""

import errno
import hashlib
import re
from collections.abc import Iterator
from pathlib import Path

import pytest
from huggingface_hub import constants, file_download

from transcriptor.transcription import EngineError, models
from transcriptor.transcription.models import MODELS, PROFILES, default_profile

from .fakes.engine_hub import FILES, MODEL, Hub, serve_hub


def use_server(url: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """Do what HF_ENDPOINT does, which only works before importing huggingface_hub."""
    monkeypatch.setattr(constants, "ENDPOINT", url)
    template = f"{url}/{{repo_id}}/resolve/{{revision}}/{{filename}}"
    monkeypatch.setattr(file_download, "HUGGINGFACE_CO_URL_TEMPLATE", template)


@pytest.fixture
def hub(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[Hub]:
    """A server with the model "fake", and an empty folder for what is downloaded."""
    monkeypatch.setitem(MODELS, "fake", MODEL)
    monkeypatch.setattr(constants, "HF_HUB_CACHE", str(tmp_path))
    with serve_hub() as hub:
        use_server(hub.url, monkeypatch)
        yield hub


def say_nothing(_text: str, _done: float) -> None:
    """For the tests that do not look at the progress."""


def test_each_model_is_pinned_to_a_commit() -> None:
    """A branch would let somebody else change what the application downloads."""
    for model in MODELS.values():
        assert re.fullmatch("[0-9a-f]{40}", model.revision)


def test_every_profile_uses_a_model_that_exists() -> None:
    assert {profile.model for profile in PROFILES} <= MODELS.keys()
    for device in ("cpu", "cuda"):
        assert default_profile(device) in PROFILES


def test_downloads_a_model_and_tells_how_it_goes(hub: Hub) -> None:
    told: list[tuple[str, float]] = []

    folder = models.download("fake", lambda text, done: told.append((text, done)))

    assert {file.name for file in folder.iterdir()} == FILES.keys() - {"README.md"}
    assert (folder / "model.bin").read_bytes() == FILES["model.bin"]
    assert {text for text, _ in told} == {"Downloading model fake (39 MB)"}
    progress = [done for _, done in told]
    assert progress == sorted(progress)
    assert (progress[0], progress[-1]) == (0.0, 1.0)


def test_a_model_that_is_already_here_needs_no_network(hub: Hub) -> None:
    folder = models.download("fake", say_nothing)
    hub.requests.clear()
    told: list[str] = []

    assert models.download("fake", lambda text, _: told.append(text)) == folder
    assert hub.requests == []
    assert told == []


def test_a_download_that_was_cut_goes_on_where_it_stopped(
    hub: Hub, tmp_path: Path
) -> None:
    blobs = tmp_path / "models--tests--whisper" / "blobs"
    blobs.mkdir(parents=True)
    name = hashlib.sha256(FILES["model.bin"]).hexdigest()
    (blobs / f"{name}.incomplete").write_bytes(FILES["model.bin"][:30_000_000])
    told: list[float] = []

    folder = models.download("fake", lambda _, done: told.append(done))

    assert (folder / "model.bin").read_bytes() == FILES["model.bin"]
    asked = [part for _, path, part in hub.requests if path.endswith("model.bin")]
    assert asked == [None, "bytes=30000000-"]  # its size, and then what is missing
    assert told[0] == pytest.approx(30_000_000 / MODEL.size, abs=0.001)


def test_without_network_it_says_what_could_not_be_downloaded(
    hub: Hub, monkeypatch: pytest.MonkeyPatch
) -> None:
    use_server("http://127.0.0.1:1", monkeypatch)

    with pytest.raises(EngineError, match=r"The model fake \(39 MB\) could not be"):
        models.download("fake", say_nothing)


def test_half_a_model_without_network_is_not_taken_for_a_whole_one(
    hub: Hub, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = models.download("fake", say_nothing)
    (folder / "model.bin").unlink()
    use_server("http://127.0.0.1:1", monkeypatch)

    with pytest.raises(EngineError, match="could not be downloaded"):
        models.download("fake", say_nothing)


def test_a_full_disk_has_its_own_message(
    hub: Hub, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fill_the_disk(*_: object, **__: object) -> None:
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(file_download, "http_get", fill_the_disk)

    with pytest.raises(EngineError, match="The disk is full"):
        models.download("fake", say_nothing)


@pytest.mark.model
def test_the_sizes_are_those_of_the_real_files() -> None:
    """The application takes a model for complete when it has these many bytes."""
    folder = models.download("tiny", say_nothing)

    assert sum(file.stat().st_size for file in folder.iterdir()) == MODELS["tiny"].size
