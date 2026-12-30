"""Plays a recording through the speakers of the computer."""

from pathlib import Path

from PySide6.QtCore import QObject, Qt, QTimer, QUrl, Signal
from PySide6.QtMultimedia import QAudioDevice, QAudioOutput, QMediaDevices, QMediaPlayer

# What Qt has already sent to the speakers and is still to be heard, in milliseconds
SOUND_ON_ITS_WAY = 50


class AudioPlayer(QObject):
    """Plays a recording, whole or in part, and says so when it cannot."""

    position_changed = Signal(int)  # In milliseconds
    duration_changed = Signal(int)  # In milliseconds
    state_changed = Signal(QMediaPlayer.PlaybackState)
    error_occurred = Signal(str)  # What happened and what to do about it

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._output = QAudioOutput(self)
        self._player = QMediaPlayer(self)
        self._player.setAudioOutput(self._output)
        self._name = ""
        # Why there is nothing to play, if there is not
        self._problem = "There is nothing to play yet. Add a recording first."
        # Where to go when the file is open, in milliseconds
        self._first_position = 0
        # Where the range that is playing ends, in milliseconds
        self._range_end: int | None = None
        self._end_timer = QTimer(self, singleShot=True)
        self._end_timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._end_timer.timeout.connect(self._end_the_range)

        self._player.positionChanged.connect(self._plan_the_end)
        self._player.positionChanged.connect(self.position_changed.emit)
        self._player.durationChanged.connect(self.duration_changed.emit)
        self._player.playbackStateChanged.connect(self.state_changed.emit)
        self._player.mediaStatusChanged.connect(self._go_to_the_first_position)
        self._player.errorOccurred.connect(self._explain)

    def load(self, file_path: str | Path) -> None:
        """Open a recording. What is asked for meanwhile is done when it is open."""
        self._forget_the_range()
        self._name = Path(file_path).name
        self._problem = ""
        self._first_position = 0
        # Without this, a file that has changed would not be opened again
        self._player.setSource(QUrl())
        self._player.setSource(QUrl.fromLocalFile(str(file_path)))

    def play(self) -> None:
        """Start, or go on from where it was, up to the end of the recording."""
        self._forget_the_range()
        self._start()

    def play_range(self, start: float, end: float) -> None:
        """Play from one second to another, and stay there."""
        self.seek(round(start * 1000))
        self._range_end = round(end * 1000)
        self._start()

    def pause(self) -> None:
        self._forget_the_range()
        self._player.pause()

    def stop(self) -> None:
        """Stop, and go back to the beginning."""
        self._player.stop()
        self.seek(0)

    def seek(self, position_ms: int) -> None:
        self._forget_the_range()
        if self._player.mediaStatus() == QMediaPlayer.MediaStatus.LoadingMedia:
            self._first_position = position_ms
        else:
            self._player.setPosition(position_ms)

    def set_volume(self, volume: float) -> None:
        """Set how loud it plays, from 0 to 1."""
        self._output.setVolume(volume)

    def set_rate(self, factor: float) -> None:
        """Set how fast it plays, where 1 is the speed of the recording."""
        self._player.setPlaybackRate(factor)
        if self._is_playing():
            # The next position tells when the range ends now
            self._end_timer.stop()

    @property
    def state(self) -> QMediaPlayer.PlaybackState:
        return self._player.playbackState()

    @property
    def duration(self) -> int:
        """How long the recording is, in milliseconds."""
        return self._player.duration()

    def _start(self) -> None:
        if self._problem:
            self.error_occurred.emit(self._problem)
            return
        # This is whatever output the system prefers now, which may have changed
        self._output.setDevice(QAudioDevice())
        self._player.play()
        if QMediaDevices.defaultAudioOutput().isNull():
            self.error_occurred.emit(
                "The recording plays without sound because this computer has no "
                "speakers. Connect some, or headphones, and press Play again."
            )

    def _go_to_the_first_position(self, status: QMediaPlayer.MediaStatus) -> None:
        if status == QMediaPlayer.MediaStatus.LoadedMedia and self._first_position:
            position, self._first_position = self._first_position, 0
            self._player.setPosition(position)

    def _plan_the_end(self, position: int) -> None:
        end = self._range_end
        if end is None or not self._is_playing():
            return
        # What is left of the recording is already on its way, and it ends by itself
        if end > self.duration - SOUND_ON_ITS_WAY:
            return
        left = (end - position) / self._player.playbackRate()
        # The positions come up to a tenth of a second late, some more than others. The
        # one that puts the end the soonest is the one that was told in time
        if not self._end_timer.isActive() or left < self._end_timer.remainingTime():
            self._end_timer.start(max(0, round(left)))

    def _end_the_range(self) -> None:
        """Pause at the end, and go exactly there once everything has been heard.

        Qt throws away the sound that is on its way when the position changes.
        """
        if self._is_playing():
            # First, because whoever hears of the pause may play something else
            self._end_timer.start(SOUND_ON_ITS_WAY)
            self._player.pause()
        elif (
            self._range_end is not None
            and self.state == QMediaPlayer.PlaybackState.PausedState
        ):
            self.seek(self._range_end)

    def _is_playing(self) -> bool:
        return self.state == QMediaPlayer.PlaybackState.PlayingState

    def _forget_the_range(self) -> None:
        self._range_end = None
        self._end_timer.stop()

    def _explain(self, error: QMediaPlayer.Error) -> None:
        if error == QMediaPlayer.Error.FormatError:
            reason = "is damaged or is not audio"
        else:
            reason = "is missing or cannot be opened"
        self._problem = (
            f"The sound of {self._name} cannot be played: the file {reason}. "
            "Add the recording again."
        )
        self.error_occurred.emit(self._problem)
