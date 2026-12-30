"""The drawing of a recording, where a click chooses a moment."""

import threading
from pathlib import Path
from typing import Any

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import QEvent, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPalette, QPixmap, QTransform
from PySide6.QtWidgets import (
    QGraphicsItem,
    QStyleOptionGraphicsItem,
    QVBoxLayout,
    QWidget,
)

from ..audio.peaks import Peaks, PeaksError, read_peaks

# What fills the height, at the least, or the noise of a silence would look like a voice
QUIETEST = 0.01


def color_of(widget: QWidget, role: QPalette.ColorRole) -> QColor:
    """Get a color of the theme, and not the one for when another window is in front."""
    return widget.palette().color(QPalette.ColorGroup.Active, role)


class _Reading(threading.Thread):
    """Reads a recording while the window goes on.

    The window asks whether it has ended. A signal would need an object of Qt, and this
    thread may be the last one to hold it, when only that of the window can destroy it.
    """

    def __init__(self, path: str | Path) -> None:
        super().__init__(name="waveform", daemon=True)
        self.outcome: Peaks | PeaksError | None = None
        self.cancelled = threading.Event()
        self._path = path

    def run(self) -> None:
        try:
            self.outcome = read_peaks(self._path, cancelled=self.cancelled.is_set)
        except PeaksError as error:
            self.outcome = error


class _Outline(QGraphicsItem):
    """The drawing itself, which is worked out once and then only copied.

    It has to appear again under the line each time that this one moves.
    """

    def __init__(self, peaks: Peaks, view: Any, owner: QWidget) -> None:
        super().__init__()
        self._peaks = peaks
        self._view = view
        # The palette of the view is another one when the program has a style sheet
        self._owner = owner
        level = max(-float(peaks.lowest.min()), float(peaks.highest.max()), QUIETEST)
        self._bounds = QRectF(0, -level, peaks.duration, 2 * level)
        self._picture = QPixmap()
        self._drawn_for: tuple[QTransform, QRect, QColor] | None = None

    def boundingRect(self) -> QRectF:
        return self._bounds

    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionGraphicsItem,
        widget: QWidget | None = None,
    ) -> None:
        visible: QRectF = self._bounds & self._view.viewRect()
        if visible.isEmpty():
            return
        # To the pixels of the screen, which may be smaller than those of the window
        transform = painter.deviceTransform()
        area = transform.mapRect(visible).toAlignedRect()
        color = color_of(self._owner, QPalette.ColorRole.Highlight)
        if self._drawn_for != (transform, area, color):
            self._picture = self._draw(transform, area, color)
            self._drawn_for = (transform, area, color)
        painter.setWorldTransform(transform.inverted()[0], combine=True)
        painter.drawPixmap(area.topLeft(), self._picture)

    def _draw(self, transform: QTransform, area: QRect, color: QColor) -> QPixmap:
        """Join the lowest and the highest sample of each column of pixels."""
        edges = area.left() + np.arange(area.width() + 1, dtype=np.float64)
        lowest, highest = self._peaks.between(
            (edges - transform.dx()) / transform.m11()
        )
        # Up to the column before, or a sound seen from close would be loose points
        lowest[1:], highest[1:] = (
            np.minimum(lowest[1:], highest[:-1]),
            np.maximum(highest[1:], lowest[:-1]),
        )
        top, bottom = (
            level * transform.m22() + transform.dy() - area.top()
            for level in (highest, lowest)
        )
        row = np.arange(area.height())[:, None]
        sound = ((top < row + 1) & (row <= bottom)).tobytes()
        image = QImage(
            sound,
            area.width(),
            area.height(),
            area.width(),
            QImage.Format.Format_Indexed8,
        )
        image.setColorTable([0, color.rgba()])
        return QPixmap.fromImage(image)


class WaveformWidget(QWidget):
    """Draws a recording, with a line over the moment that is playing."""

    position_clicked = Signal(float)  # In seconds
    loaded = Signal(float)  # How long the recording is, in seconds
    failed = Signal(str)  # What happened and what to do about it

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._reading: _Reading | None = None
        self._outline: _Outline | None = None
        self._duration = 0.0
        self._timer = QTimer(self, interval=20)
        self._timer.timeout.connect(self._show_what_was_read)

        # pyqtgraph does not publish its types
        self._view: Any = pg.PlotWidget()
        self._plot: Any = self._view.getPlotItem()
        self._plot.setMouseEnabled(x=True, y=False)
        # Its options are for the curves of pyqtgraph, and this drawing is not one
        self._plot.setMenuEnabled(False, enableViewBoxMenu=None)
        self._plot.hideAxis("left")
        self._line: Any = pg.InfiniteLine(angle=90)
        self._line.setZValue(1)
        self._plot.addItem(self._line, ignoreBounds=True)
        self._view.scene().sigMouseClicked.connect(self._choose)
        self._use_palette()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._view)

    def load_audio(self, file_path: str | Path) -> None:
        """Draw a file as soon as it is read, instead of the one before."""
        self.clear()
        self._reading = _Reading(file_path)
        self._reading.start()
        self._timer.start()

    def clear(self) -> None:
        """Take the drawing away, and give up the file that was being read."""
        self._timer.stop()
        if self._reading:
            self._reading.cancelled.set()
            self._reading = None
        if self._outline:
            self._plot.removeItem(self._outline)
            self._outline = None
        self._duration = 0.0
        self.set_cursor_position(0)

    def set_cursor_position(self, position_seconds: float) -> None:
        self._line.setPos(position_seconds)

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.PaletteChange:
            self._use_palette()

    def _use_palette(self) -> None:
        self._view.setBackground(color_of(self, QPalette.ColorRole.Base))
        text = color_of(self, QPalette.ColorRole.Text)
        self._line.setPen(text, width=2)
        axis = self._plot.getAxis("bottom")
        axis.setPen(text)
        axis.setTextPen(text)

    def _show_what_was_read(self) -> None:
        if self._reading is None or self._reading.is_alive():
            return
        outcome = self._reading.outcome
        self._reading = None
        self._timer.stop()
        if isinstance(outcome, PeaksError):
            self.failed.emit(str(outcome))
        elif outcome:
            self._duration = outcome.duration
            if outcome.duration:
                self._outline = _Outline(outcome, self._plot.vb, self)
                self._plot.addItem(self._outline)
                self._plot.enableAutoRange()
            self.loaded.emit(outcome.duration)

    def _choose(self, event: Any) -> None:
        if event.button() != Qt.MouseButton.LeftButton or not self._duration:
            return
        place = event.scenePos()
        # The button that shows the whole recording again is in the same place
        if not self._plot.autoBtn.sceneBoundingRect().contains(place):
            second = self._plot.vb.mapSceneToView(place).x()
            self.position_clicked.emit(min(max(second, 0.0), self._duration))
