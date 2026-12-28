"""Pieces that several test files share."""

import socket

import pytest


@pytest.fixture
def empty_home(monkeypatch, tmp_path):
    """A user who has just installed the program: no settings and no models."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    for variable in ("TRANSCRIPTOR_HOME", "XDG_CACHE_HOME", "TORCH_HOME", "HF_HOME"):
        monkeypatch.delenv(variable, raising=False)
    return home


@pytest.fixture
def no_network(monkeypatch):
    """Refuse every connection, and fail the test that asks for one."""
    attempts = []

    def refuse(_socket, address):
        attempts.append(address)
        raise OSError(f"the tests cannot use the network: {address}")

    def refuse_name(host, *_args, **_kwargs):
        refuse(None, host)

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket.socket, "connect_ex", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse_name)
    yield
    assert attempts == []


@pytest.fixture
def window(qtbot, monkeypatch, tmp_path):
    """The main window, without the voice detector or the threads of the pipeline."""
    from transcriptor.pipeline.streaming import StreamingPipeline
    from transcriptor.ui.main_window import MainWindow

    monkeypatch.setenv("TRANSCRIPTOR_HOME", str(tmp_path / "data"))
    monkeypatch.setattr("transcriptor.pipeline.streaming.SileroVAD", lambda: None)
    monkeypatch.setattr(StreamingPipeline, "start_workers", lambda self: None)

    window = MainWindow()
    qtbot.addWidget(window)
    return window
