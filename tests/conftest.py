"""What every test gets: a home folder of its own, no network and no screen."""

import gc
import os
import shutil
import socket
import subprocess
from pathlib import Path
from typing import TYPE_CHECKING, Any

import ffmpeg
import pytest
from pytestqt.qtbot import QtBot

if TYPE_CHECKING:
    from transcriptor.ui.main_window import MainWindow

# Before Qt starts, so that no window appears on the screen of whoever runs the tests
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

# Python collects garbage in whatever thread it is running. In one of the pipeline's, it
# destroys what is left of the window of another test, and PySide6 can then block the
# whole process. The application has a single window, which lasts until it ends
gc.disable()

# Where a socket connects: a host and a port, or a file of this computer
type Address = tuple[Any, ...] | str | bytes


def uses_models(request: pytest.FixtureRequest) -> bool:
    """Tell the tests that download a model from the rest."""
    return request.node.get_closest_marker("model") is not None


@pytest.fixture(autouse=True)
def home(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path_factory: pytest.TempPathFactory,
    request: pytest.FixtureRequest,
) -> Path:
    """A user who has just installed the application: no settings and no models.

    The tests that use a model find the ones that the real user has downloaded.
    """
    home = tmp_path_factory.mktemp("home")
    monkeypatch.setenv("TRANSCRIPTOR_HOME", str(home / ".transcriptor"))
    if not uses_models(request):
        monkeypatch.setenv("HOME", str(home))
        monkeypatch.setenv("USERPROFILE", str(home))
        for variable in ("HF_HOME", "TORCH_HOME", "XDG_CACHE_HOME"):
            monkeypatch.delenv(variable, raising=False)
        # The engine works in another process, where refused_hosts does not reach
        monkeypatch.setenv("HF_HUB_OFFLINE", "1")
    return home


@pytest.fixture(autouse=True)
def refused_hosts(
    monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest
) -> list[str]:
    """Refuse what goes out to the network, and write down where it was going."""
    refused: list[str] = []
    if uses_models(request):
        return refused

    connect, connect_ex = socket.socket.connect, socket.socket.connect_ex
    getaddrinfo = socket.getaddrinfo

    def check(host: str) -> None:
        if host not in {"localhost", "127.0.0.1", "::1"}:
            refused.append(host)
            raise OSError(f"The tests cannot use the network, and this needs {host}")

    def guarded_connect(self: socket.socket, address: Address) -> None:
        if isinstance(address, tuple):
            check(address[0])
        connect(self, address)

    def guarded_connect_ex(self: socket.socket, address: Address) -> int:
        if isinstance(address, tuple):
            check(address[0])
        return connect_ex(self, address)

    def guarded_getaddrinfo(host: str, *args: Any, **kwargs: Any) -> Any:
        check(host)
        return getaddrinfo(host, *args, **kwargs)

    monkeypatch.setattr(socket.socket, "connect", guarded_connect)
    monkeypatch.setattr(socket.socket, "connect_ex", guarded_connect_ex)
    monkeypatch.setattr(socket, "getaddrinfo", guarded_getaddrinfo)
    return refused


@pytest.fixture
def video(tmp_path: Path) -> Path:
    """One second of a test card with a tone, whose peaks reach an eighth of the scale.

    FFmpeg makes it, so the tests that ask for it are skipped where it is missing.
    """
    program = shutil.which("ffmpeg")
    if not (program and shutil.which("ffprobe")):
        pytest.skip("FFmpeg is not installed")
    path = tmp_path / "interview.mp4"
    one_second = "-f lavfi -i testsrc -f lavfi -i sine -t 1 -c:v mpeg4 -c:a aac"
    subprocess.run([program, "-v", "error", *one_second.split(), path], check=True)
    return path


@pytest.fixture
def complaint_in_latin_1(monkeypatch: pytest.MonkeyPatch) -> None:
    """An FFmpeg that finds the audio of any file and then fails.

    It repeats the title of the file just as it is stored, and old ones are in Latin-1.
    """

    def find_audio(_source: str) -> dict[str, list[dict[str, str]]]:
        return {"streams": [{"codec_type": "audio"}]}

    def fail(*_args: Any, **_options: Any) -> None:
        raise ffmpeg.Error("ffmpeg", b"", "title: Declaración".encode("latin-1"))

    monkeypatch.setattr(ffmpeg, "probe", find_audio)
    monkeypatch.setattr(ffmpeg, "run", fail)


@pytest.fixture
def window(qtbot: QtBot, monkeypatch: pytest.MonkeyPatch) -> "MainWindow":
    """The main window, without the threads that work on the files."""
    from transcriptor.pipeline.streaming import StreamingPipeline
    from transcriptor.ui.main_window import MainWindow

    def start_nothing(_pipeline: StreamingPipeline) -> None:
        pass

    monkeypatch.setattr(StreamingPipeline, "start_workers", start_nothing)
    window = MainWindow()
    qtbot.addWidget(window)
    return window
