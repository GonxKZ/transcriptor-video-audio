"""Pieces that several test files share."""

import pytest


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
