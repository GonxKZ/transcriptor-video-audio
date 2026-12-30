# pyright: basic
"""Only in this push: what the drawing costs with the code of main and with this one.

The machines of GitHub have to say it, because the laptop where this was written has
its processor limited. The next commit takes this file away.
"""

import platform
import statistics
import time
import wave
from pathlib import Path

import numpy as np
import pyqtgraph as pg
import pytest
import soundfile as sf
from PySide6.QtWidgets import QApplication, QVBoxLayout, QWidget

from transcriptor.audio.peaks import read_peaks
from transcriptor.ui.waveform_widget import WaveformWidget

RATE = 16000


class EverySample(QWidget):
    """What main does: a curve of pyqtgraph with all the samples."""

    def __init__(self) -> None:
        super().__init__()
        self.plot = pg.PlotWidget()
        self.item = self.plot.getPlotItem()
        self.item.setMouseEnabled(x=True, y=False)
        self.item.setLimits(yMin=-1, yMax=1)
        self.item.hideAxis("left")
        self.cursor = pg.InfiniteLine(angle=90, pen=pg.mkPen("r", width=2))
        self.plot.addItem(self.cursor, ignoreBounds=True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.plot)

    def points(self, path: str) -> tuple[np.ndarray, np.ndarray]:
        samples, rate = sf.read(path)
        return np.linspace(0, len(samples) / rate, len(samples)), samples

    def load_audio(self, path: str) -> None:
        moments, levels = self.points(path)
        self.plot.plot(moments, levels, pen=pg.mkPen("c", width=1.5))
        self.item.setXRange(0, moments[-1])

    def set_cursor_position(self, second: float) -> None:
        self.cursor.setPos(second)


class SummaryAsACurve(EverySample):
    """The same curve with 8,000 points, two for each stretch."""

    def points(self, path: str) -> tuple[np.ndarray, np.ndarray]:
        peaks = read_peaks(path)
        assert peaks is not None
        edges = np.linspace(0, peaks.duration, 4001)
        return edges[:-1].repeat(2), np.stack(peaks.between(edges), axis=1).ravel()


def memory() -> float:
    pages = Path("/proc/self/statm")
    return int(pages.read_text().split()[1]) * 4096 / 1e6 if pages.exists() else 0


def measure(kind: type[QWidget], path: Path, seconds: int) -> tuple[float, ...]:
    app = QApplication.instance()
    assert app is not None
    # As the widget of main left it for the whole program
    pg.setConfigOptions(antialias=kind is not WaveformWidget)
    widget = kind()
    widget.resize(700, 300)
    widget.show()
    app.processEvents()
    loaded: list[float] = []
    if isinstance(widget, WaveformWidget):
        widget.loaded.connect(loaded.append)
    else:
        loaded.append(seconds)
    before, wall, cpu = memory(), time.perf_counter(), time.thread_time()
    widget.load_audio(str(path))  # pyright: ignore
    last, longest, most, drawn = wall, 0.0, before, False
    while not drawn:
        drawn = bool(loaded)
        app.processEvents()
        longest = max(longest, time.perf_counter() - last)
        last, most = time.perf_counter(), max(most, memory())
        time.sleep(0 if drawn else 0.001)
    seen, load = time.perf_counter() - wall, time.thread_time() - cpu

    moves, start, cpu = 0, time.perf_counter(), time.thread_time()
    while moves < 200 and time.perf_counter() - start < 3:
        widget.set_cursor_position(seconds * moves / 200)  # pyright: ignore
        app.processEvents()
        moves += 1
    move = (time.thread_time() - cpu) / moves
    widget.close()
    widget.deleteLater()
    app.processEvents()
    return seen, longest, load, most - before, move


@pytest.mark.usefixtures("qapp")
def test_numbers(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    lines = [f"{platform.platform()}, Python {platform.python_version()}"]
    lines.append(
        "drawing | audio | seen after | longest wait | CPU | memory | per move"
    )
    for kind, seconds in (
        (EverySample, 1),
        (EverySample, 4),
        (SummaryAsACurve, 3600),
        (WaveformWidget, 1),
        (WaveformWidget, 4),
        (WaveformWidget, 3600),
    ):
        path = tmp_path / f"{seconds}.wav"
        if not path.exists():
            rng = np.random.default_rng(0)
            noise = rng.uniform(-32767, 32767, RATE)
            with wave.open(str(path), "wb") as file:
                file.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
                for loudness in rng.random(seconds):
                    file.writeframes((loudness * noise).astype("<i2").tobytes())
        runs = [measure(kind, path, seconds) for _ in range(3)]
        seen, longest, load, most, move = map(
            statistics.median, zip(*runs, strict=True)
        )
        lines.append(
            f"{kind.__name__} | {seconds} s | {seen:.2f} s | {longest * 1000:.0f} ms | "
            f"{load * 1000:.0f} ms | {most:.0f} MB | {move * 1000:.2f} ms"
        )
    with capsys.disabled():
        print("", *lines, sep="\n")
