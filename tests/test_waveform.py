"""The drawing of a recording, seen and clicked as a person would."""

import statistics
import sys
import threading
import time
import wave
from collections.abc import Callable, Iterator
from itertools import pairwise
from pathlib import Path
from typing import Any

import numpy as np
import pyqtgraph as pg
import pytest
from numpy.typing import ArrayLike, NDArray
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt, QTimer
from PySide6.QtGui import QColor, QImage, QMouseEvent, QPalette, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMenu, QWidget
from pytestqt.qtbot import QtBot

from transcriptor.audio.peaks import Peaks
from transcriptor.ui import waveform_widget
from transcriptor.ui.waveform_widget import WaveformWidget

RATE = 16000
LEFT, MIDDLE = Qt.MouseButton.LeftButton, Qt.MouseButton.MiddleButton
RIGHT = Qt.MouseButton.RightButton
WAVE, LINE = QPalette.ColorRole.Highlight, QPalette.ColorRole.Text


def write(path: Path, samples: ArrayLike) -> Path:
    """Save samples that go from -1 to 1."""
    with wave.open(str(path), "wb") as file:
        file.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
        file.writeframes((np.asarray(samples) * 32767).astype("<i2").tobytes())
    return path


def save(path: Path, *seconds: float) -> Path:
    """Write a tone with this loudness, from 0 to 1, in each of its seconds."""
    tone = np.sin(2 * np.pi * 440 * np.arange(RATE) / RATE)
    return write(path, np.concatenate([loudness * tone for loudness in seconds]))


def dress(widget: QWidget, base: str, wave: str, line: str) -> None:
    """Give it plain colors, because those of some systems are translucent."""
    palette = QPalette(widget.palette())
    palette.setColor(QPalette.ColorRole.Base, QColor(base))
    palette.setColor(WAVE, QColor(wave))
    palette.setColor(LINE, QColor(line))
    widget.setPalette(palette)


@pytest.fixture
def widget(qtbot: QtBot) -> WaveformWidget:
    widget = WaveformWidget()
    qtbot.addWidget(widget)
    dress(widget, "#ffffff", "#0000ff", "#000000")
    widget.resize(700, 300)
    with qtbot.waitExposed(widget):
        widget.show()
    return widget


@pytest.fixture(scope="module")
def hour(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    """One hour of sound, which takes 115 MB."""
    path = tmp_path_factory.mktemp("hour") / "audio.wav"
    rng = np.random.default_rng(0)
    loudness = rng.random(60).repeat(RATE)
    minute = (loudness * rng.uniform(-32767, 32767, 60 * RATE)).astype("<i2").tobytes()
    with wave.open(str(path), "wb") as file:
        file.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
        for _ in range(60):
            file.writeframes(minute)
    yield path
    path.unlink()


def load(qtbot: QtBot, widget: WaveformWidget, path: Path) -> float:
    """Wait for the drawing of a file, and tell the length that the widget gives."""
    durations: list[float] = []
    widget.loaded.connect(durations.append)
    widget.load_audio(str(path))
    qtbot.waitUntil(lambda: bool(durations), timeout=60_000)
    widget.grab()
    return durations[0]


def painted(
    widget: QWidget, role: QPalette.ColorRole, density: float = 1
) -> NDArray[np.bool_]:
    """The pixels that have this color of the palette, on a screen of this density."""
    image = QImage(widget.size() * density, QImage.Format.Format_RGB32)
    image.setDevicePixelRatio(density)
    widget.render(image)
    colors = np.frombuffer(image.constBits(), np.uint32)
    color = widget.palette().color(QPalette.ColorGroup.Active, role)
    return colors.reshape(image.height(), -1) == color.rgb()


def columns(drawing: NDArray[np.bool_], height: float) -> NDArray[np.intp]:
    """Where a drawing takes at least this part of the height of the widget."""
    return np.flatnonzero(drawing.mean(axis=0) >= height)


def target(widget: WaveformWidget, x: int, y: int) -> tuple[QWidget, QPoint]:
    """The part of the widget that gets what the mouse does at this point."""
    part = widget.childAt(x, y)
    assert part is not None
    return part, part.mapFrom(widget, QPoint(x, y))


def click(widget: WaveformWidget, x: int, button: Qt.MouseButton = LEFT) -> None:
    """Click in the middle of the height, and close the menu if one opens."""
    part, point = target(widget, x, widget.height() // 2)
    QTest.mouseClick(part, button, pos=point)
    while menu := QApplication.activePopupWidget():
        menu.close()


def hover(widget: WaveformWidget, x: int, y: int) -> None:
    """Tell the widget that the mouse is there.

    Without a button down, QTest moves the mouse of the computer and leaves the rest to
    the system, which in Windows does not tell it in time.
    """
    part, point = target(widget, x, y)
    event = QMouseEvent(
        QEvent.Type.MouseMove,
        QPointF(point),
        QPointF(part.mapToGlobal(point)),
        Qt.MouseButton.NoButton,
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
    )
    QApplication.sendEvent(part, event)


def zoom(widget: WaveformWidget, x: int, notches: int) -> None:
    """Turn the wheel of the mouse over this column."""
    part, point = target(widget, x, widget.height() // 2)
    event = QWheelEvent(
        QPointF(point),
        QPointF(part.mapToGlobal(point)),
        QPoint(),
        QPoint(0, 120 * notches),
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.NoScrollPhase,
        False,
    )
    QApplication.sendEvent(part, event)


def drag(qtbot: QtBot, widget: WaveformWidget, start: int, end: int) -> None:
    """Move the mouse from one column to another with the left button down."""
    height = widget.height() // 2
    part, point = target(widget, start, height)
    QTest.mousePress(part, LEFT, pos=point)
    for x in np.linspace(start, end, 5, dtype=int):
        # pyqtgraph looks at the mouse a hundred times a second at most
        qtbot.wait(20)
        QTest.mouseMove(part, part.mapFrom(widget, QPoint(int(x), height)))
    QTest.mouseRelease(part, LEFT, pos=part.mapFrom(widget, QPoint(end, height)))


def test_draws_each_sound_in_its_place(
    qtbot: QtBot, widget: WaveformWidget, tmp_path: Path
) -> None:
    clicked: list[float] = []
    widget.position_clicked.connect(clicked.append)

    duration = load(qtbot, widget, save(tmp_path / "audio.wav", 0, 0, 0, 1, 0, 0))

    assert duration == 6
    drawing = painted(widget, WAVE)
    loud = columns(drawing, 0.7)
    assert loud.size == loud[-1] - loud[0] + 1
    click(widget, int(loud[0]))
    click(widget, int(loud[-1]))
    assert clicked == pytest.approx([3, 4], abs=0.02)
    # Silence is a line of one pixel
    silence = np.delete(drawing, np.s_[loud[0] - 1 : loud[-1] + 2], axis=1)
    assert set(silence.sum(axis=0)) == {0, 1}


@pytest.mark.parametrize(
    ("loudness", "shortest", "tallest"), [(0, 1, 1), (0.001, 2, 60), (0.02, 210, 300)]
)
def test_a_low_voice_fills_the_height_but_the_noise_of_a_silence_does_not(
    qtbot: QtBot,
    widget: WaveformWidget,
    tmp_path: Path,
    loudness: float,
    shortest: int,
    tallest: int,
) -> None:
    load(qtbot, widget, save(tmp_path / "audio.wav", loudness))

    heights = painted(widget, WAVE).sum(axis=0)

    assert np.count_nonzero(heights) > 600
    assert shortest <= heights.max() <= tallest


def test_the_drawing_has_no_gaps(
    qtbot: QtBot, widget: WaveformWidget, tmp_path: Path
) -> None:
    """Each sample takes several columns here, and none of them has two samples."""
    samples = np.random.default_rng(0).uniform(-1, 1, 50)
    load(qtbot, widget, write(tmp_path / "audio.wav", samples))

    drawing = painted(widget, WAVE)

    drawing = drawing[:, drawing.any(axis=0)]
    top, height = drawing.argmax(axis=0), drawing.sum(axis=0)
    assert np.ptp(top) > 100
    assert (top[1:] <= top[:-1] + height[:-1]).all()
    assert (top[:-1] <= top[1:] + height[1:]).all()


@pytest.mark.parametrize("density", [1, 1.5, 2])
def test_uses_every_pixel_of_a_dense_screen(
    qtbot: QtBot, widget: WaveformWidget, tmp_path: Path, density: float
) -> None:
    samples = np.zeros(RATE)
    samples[80::160] = 1
    load(qtbot, widget, write(tmp_path / "audio.wav", samples))

    spikes = columns(painted(widget, WAVE, density), 0.4)

    # A single sample is never wider than one pixel
    assert spikes.size == 100
    assert np.diff(spikes).min() > 1


@pytest.mark.parametrize("in_a_hurry", [True, False])
def test_of_three_files_only_the_last_is_drawn(
    qtbot: QtBot, widget: WaveformWidget, tmp_path: Path, in_a_hurry: bool
) -> None:
    durations: list[float] = []
    widget.loaded.connect(durations.append)
    loud = save(tmp_path / "loud.wav", 1, 1, 1)
    quiet = save(tmp_path / "quiet.wav", 0.5, 0.2)
    last = save(tmp_path / "last.wav", 0, 1, 0, 0.3)

    for path in (loud, quiet):
        if in_a_hurry:
            widget.load_audio(str(path))
        else:
            load(qtbot, widget, path)
    load(qtbot, widget, last)

    assert durations == ([4] if in_a_hurry else [3, 2, 4])
    alone = WaveformWidget()
    qtbot.addWidget(alone)
    alone.setPalette(widget.palette())
    alone.resize(widget.size())
    load(qtbot, alone, last)
    np.testing.assert_array_equal(painted(widget, WAVE), painted(alone, WAVE))


def test_a_file_that_was_just_read_is_not_drawn_if_another_one_is_asked_for(
    qtbot: QtBot, widget: WaveformWidget, tmp_path: Path
) -> None:
    durations: list[float] = []
    widget.loaded.connect(durations.append)
    others = set(threading.enumerate())

    widget.load_audio(str(save(tmp_path / "first.wav", 1)))
    for reader in set(threading.enumerate()) - others:
        reader.join(10)
    widget.load_audio(str(save(tmp_path / "second.wav", 1, 1)))
    qtbot.waitUntil(lambda: bool(durations))
    qtbot.wait(100)

    assert durations == [2]


@pytest.mark.parametrize("change", ["another file", "clear"])
def test_stops_reading_a_file_that_nobody_waits_for(
    monkeypatch: pytest.MonkeyPatch, widget: WaveformWidget, change: str
) -> None:
    stopped = threading.Event()

    def read_without_end(path: str, *, cancelled: Callable[[], bool]) -> Peaks | None:
        if path == "first.wav":
            while not cancelled():
                time.sleep(0.001)
            stopped.set()
        return None

    monkeypatch.setattr(waveform_widget, "read_peaks", read_without_end)
    widget.load_audio("first.wav")
    assert not stopped.wait(0.05)

    if change == "clear":
        widget.clear()
    else:
        widget.load_audio("second.wav")

    assert stopped.wait(5)


@pytest.mark.filterwarnings("error::pytest.PytestUnhandledThreadExceptionWarning")
def test_the_window_can_close_while_a_file_is_read(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    closed = threading.Event()

    def read_after_closing(_path: str, *, cancelled: Callable[[], bool]) -> Peaks:
        assert closed.wait(5)
        level = np.ones(1, dtype=np.float32)
        return Peaks(lowest=-level, highest=level, stretch=1, duration=1)

    monkeypatch.setattr(waveform_widget, "read_peaks", read_after_closing)
    others = set(threading.enumerate())
    widget = WaveformWidget()
    widget.load_audio("audio.wav")
    (reader,) = set(threading.enumerate()) - others

    widget.deleteLater()
    QApplication.sendPostedEvents(widget, QEvent.Type.DeferredDelete)
    closed.set()

    reader.join(5)
    assert not reader.is_alive()
    qtbot.wait(100)


def test_clearing_leaves_no_drawing_and_the_line_at_the_beginning(
    qtbot: QtBot, widget: WaveformWidget, tmp_path: Path
) -> None:
    durations: list[float] = []
    clicked: list[float] = []
    path = save(tmp_path / "audio.wav", 1, 1)
    load(qtbot, widget, path)
    beginning = columns(painted(widget, LINE), 0.7)
    # The line is seen over the sound
    widget.set_cursor_position(1.5)
    assert columns(painted(widget, LINE), 0.7)[0] > beginning[0]
    widget.loaded.connect(durations.append)
    widget.position_clicked.connect(clicked.append)

    widget.load_audio(str(path))
    widget.clear()
    qtbot.wait(200)

    assert durations == []
    assert not painted(widget, WAVE).any()
    np.testing.assert_array_equal(columns(painted(widget, LINE), 0.7), beginning)
    click(widget, 300)
    assert clicked == []


def test_a_file_that_cannot_be_read_is_told_and_takes_the_drawing_away(
    qtbot: QtBot, widget: WaveformWidget, tmp_path: Path
) -> None:
    messages: list[str] = []
    widget.failed.connect(messages.append)
    good = save(tmp_path / "good.wav", 1)
    load(qtbot, widget, good)

    widget.load_audio(str(tmp_path / "missing.wav"))
    qtbot.waitUntil(lambda: bool(messages))

    assert "missing.wav" in messages[0]
    assert not painted(widget, WAVE).any()
    assert load(qtbot, widget, good) == 1
    assert painted(widget, WAVE).any()
    assert len(messages) == 1


def test_a_recording_without_sound_is_loaded_and_draws_nothing(
    qtbot: QtBot, widget: WaveformWidget, tmp_path: Path
) -> None:
    clicked: list[float] = []
    widget.position_clicked.connect(clicked.append)

    assert load(qtbot, widget, write(tmp_path / "empty.wav", [])) == 0

    assert not painted(widget, WAVE).any()
    click(widget, 300)
    assert clicked == []


def test_only_the_left_button_chooses_a_position(
    qtbot: QtBot, widget: WaveformWidget, tmp_path: Path
) -> None:
    clicked: list[float] = []
    widget.position_clicked.connect(clicked.append)
    load(qtbot, widget, save(tmp_path / "audio.wav", 1, 1))
    line = painted(widget, LINE)

    click(widget, 300, RIGHT)
    click(widget, 300, MIDDLE)

    assert clicked == []
    np.testing.assert_array_equal(painted(widget, LINE), line)
    click(widget, 300)
    assert len(clicked) == 1


def test_a_moment_can_be_chosen_again_at_once(
    qtbot: QtBot, widget: WaveformWidget, tmp_path: Path
) -> None:
    """To hear a word again, somebody clicks twice where it is."""
    clicked: list[float] = []
    widget.position_clicked.connect(clicked.append)
    load(qtbot, widget, save(tmp_path / "audio.wav", 1, 1))
    part, point = target(widget, 300, 100)

    QTest.mouseClick(part, LEFT, pos=point)
    QTest.mouseDClick(part, LEFT, pos=point)
    QTest.mouseRelease(part, LEFT, pos=point)

    assert len(clicked) == 2
    assert clicked[0] == clicked[1]


def test_the_menu_has_no_options_without_effect(
    qtbot: QtBot, widget: WaveformWidget, tmp_path: Path
) -> None:
    """Those of pyqtgraph for its curves do nothing to this drawing."""
    load(qtbot, widget, save(tmp_path / "audio.wav", 1))
    part, point = target(widget, 300, 100)

    QTest.mouseClick(part, RIGHT, pos=point)

    menu = QApplication.activePopupWidget()
    assert isinstance(menu, QMenu)
    options = [action.text() for action in menu.actions()]
    menu.close()
    assert "View All" in options
    assert "Plot Options" not in options


def test_a_click_beside_the_recording_goes_to_its_nearest_end(
    qtbot: QtBot, widget: WaveformWidget, tmp_path: Path
) -> None:
    clicked: list[float] = []
    widget.position_clicked.connect(clicked.append)
    load(qtbot, widget, save(tmp_path / "audio.wav", 1, 1))

    click(widget, 2)
    click(widget, widget.width() - 3)

    assert clicked == [0, 2]


def test_the_wheel_brings_the_sound_closer_until_another_file_comes(
    qtbot: QtBot, widget: WaveformWidget, tmp_path: Path
) -> None:
    clicked: list[float] = []
    widget.position_clicked.connect(clicked.append)
    path = save(tmp_path / "audio.wav", 0, 0, 0, 1, 0, 0)
    load(qtbot, widget, path)
    whole = painted(widget, WAVE)
    loud = columns(whole, 0.7)

    zoom(widget, int(loud.mean()), 3)

    closer = columns(painted(widget, WAVE), 0.7)
    assert closer.size > 2 * loud.size
    click(widget, int(closer[0]))
    assert clicked == pytest.approx([3], abs=0.01)
    load(qtbot, widget, path)
    np.testing.assert_array_equal(painted(widget, WAVE), whole)


def test_the_button_that_shows_everything_again_does_not_choose_a_position(
    qtbot: QtBot, widget: WaveformWidget, tmp_path: Path
) -> None:
    clicked: list[float] = []
    widget.position_clicked.connect(clicked.append)
    load(qtbot, widget, save(tmp_path / "audio.wav", 0, 1, 0, 0, 0, 0))
    whole = painted(widget, WAVE)
    zoom(widget, 350, 3)
    assert not np.array_equal(painted(widget, WAVE), whole)

    # It is in the lower left corner, and only while the mouse is over the drawing
    part, corner = target(widget, 7, widget.height() - 7)
    hover(widget, 7, widget.height() - 7)
    QTest.mouseClick(part, LEFT, pos=corner)

    np.testing.assert_array_equal(painted(widget, WAVE), whole)
    assert clicked == []


def test_the_sound_can_be_moved_out_of_the_view_and_back(
    qtbot: QtBot, widget: WaveformWidget, tmp_path: Path
) -> None:
    clicked: list[float] = []
    widget.position_clicked.connect(clicked.append)
    load(qtbot, widget, save(tmp_path / "audio.wav", 1))
    whole = painted(widget, WAVE)

    drag(qtbot, widget, 10, 640)
    assert 0 < columns(painted(widget, WAVE), 0.7).size < 100
    drag(qtbot, widget, 10, 640)
    assert not painted(widget, WAVE).any()
    drag(qtbot, widget, 640, 10)
    drag(qtbot, widget, 640, 10)

    back = columns(painted(widget, WAVE), 0.7)
    assert back.size == pytest.approx(columns(whole, 0.7).size, abs=2)
    # To move the drawing is not to choose a position
    assert clicked == []


def test_nothing_is_drawn_when_the_sound_is_just_out_of_the_view(
    qtbot: QtBot, widget: WaveformWidget, tmp_path: Path
) -> None:
    """Qt still asks for the drawing when it is a couple of pixels away."""
    load(qtbot, widget, save(tmp_path / "audio.wav", 1))
    plot = widget.findChild(pg.PlotWidget)
    assert plot is not None
    view: Any = plot.getViewBox()

    for away in range(4):
        # In seconds, and each of them takes a hundred pixels
        start = 1 + away / 100
        view.setXRange(start, start + view.width() / 100, padding=0)
        assert not painted(widget, WAVE).any()


@pytest.fixture(params=["", "QLabel { color: red }"], ids=["plain", "styled"])
def style(request: pytest.FixtureRequest, qapp: QApplication) -> Iterator[None]:
    """With a style sheet, Qt does not pass the palette on to what a widget has."""
    before = qapp.styleSheet()
    qapp.setStyleSheet(request.param)
    yield
    qapp.setStyleSheet(before)


@pytest.mark.usefixtures("style")
def test_takes_its_colors_from_the_palette_and_follows_its_changes(
    qtbot: QtBot, widget: WaveformWidget, tmp_path: Path
) -> None:
    load(qtbot, widget, save(tmp_path / "audio.wav", 1, 0))

    for colors in (
        ("#ffffff", "#0000ff", "#000000"),
        ("#202020", "#00ff00", "#ff0000"),
    ):
        dress(widget, *colors)

        assert painted(widget, QPalette.ColorRole.Base).mean() > 0.4
        assert columns(painted(widget, WAVE), 0.7).size > 200
        assert columns(painted(widget, LINE), 0.7).size > 0


def own_time() -> float:
    """Tell the time without what this thread has waited for other programs.

    Only Linux says how long it has been ready to go on and without a processor.
    """
    waits = Path("/proc/thread-self/schedstat")
    waited = int(waits.read_text().split()[1]) / 1e9 if waits.exists() else 0
    return time.perf_counter() - waited


def watch_the_loading(
    qtbot: QtBot, widget: WaveformWidget, path: Path, look: Callable[[], float]
) -> list[float]:
    """Load a file and draw it, and keep what is seen every ten milliseconds."""
    seen = [look()]
    timer = QTimer(interval=10, timerType=Qt.TimerType.PreciseTimer)
    timer.timeout.connect(lambda: seen.append(look()))
    timer.start()
    load(qtbot, widget, path)
    qtbot.wait(200)
    timer.stop()
    return seen


def test_the_window_answers_while_it_loads_an_hour(
    qtbot: QtBot, widget: WaveformWidget, hour: Path
) -> None:
    longest: list[float] = []
    for _ in range(5):
        ticks = watch_the_loading(qtbot, widget, hour, own_time)
        assert painted(widget, WAVE).any()
        longest.append(max(after - before for before, after in pairwise(ticks)))

    assert statistics.median(longest) < 0.1


@pytest.mark.skipif(sys.platform != "linux", reason="Only Linux has /proc")
def test_an_hour_takes_less_than_50_mb(
    qtbot: QtBot, widget: WaveformWidget, hour: Path, tmp_path: Path
) -> None:
    def memory() -> float:
        """The megabytes that the process has in memory, in pages of 4 KB."""
        return int(Path("/proc/self/statm").read_text().split()[1]) * 4096 / 1e6

    # What the libraries keep from the first time does not depend on the recording
    load(qtbot, widget, save(tmp_path / "short.wav", 1))
    seen = watch_the_loading(qtbot, widget, hour, memory)

    assert max(seen) - seen[0] < 50


def test_moving_the_line_over_an_hour_is_cheap(
    qtbot: QtBot, widget: WaveformWidget, hour: Path
) -> None:
    load(qtbot, widget, hour)
    drawing = painted(widget, WAVE)
    means: list[float] = []

    for _ in range(5):
        start = time.thread_time()
        for second in np.linspace(0, 3600, 200):
            widget.set_cursor_position(float(second))
            QApplication.processEvents()
        means.append((time.thread_time() - start) / 200)

    assert statistics.median(means) < 0.005
    line = columns(painted(widget, LINE), 0.7)
    assert line.max() == pytest.approx(np.flatnonzero(drawing.any(axis=0)).max(), abs=2)
