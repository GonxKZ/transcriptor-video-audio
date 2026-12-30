"""The player, heard by nobody: what it plays here is silence."""

import statistics
import time
import wave
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from PySide6.QtMultimedia import (
    QAudioDevice,
    QAudioOutput,
    QMediaDevices,
    QMediaPlayer,
)
from pytestqt.qtbot import QtBot

from transcriptor.audio.player import AudioPlayer

RATE = 16000
PLAYING = QMediaPlayer.PlaybackState.PlayingState
PAUSED = QMediaPlayer.PlaybackState.PausedState
STOPPED = QMediaPlayer.PlaybackState.StoppedState

# What a person may do in the middle of a range
TAKE_OVER: dict[str, Callable[[AudioPlayer], object]] = {
    "pause": lambda player: (player.pause(), player.play()),
    "stop": lambda player: (player.stop(), player.play()),
    "play": lambda player: player.play(),
    "seek": lambda player: player.seek(600),
}


class Speakers(QAudioDevice):
    """An audio output that is there, whatever the computer of the tests has."""

    def isNull(self) -> bool:
        return False


@pytest.fixture
def player(qtbot: QtBot, monkeypatch: pytest.MonkeyPatch) -> Iterator[AudioPlayer]:
    monkeypatch.setattr(QMediaDevices, "defaultAudioOutput", Speakers)
    player = AudioPlayer()
    yield player
    player.stop()


@pytest.fixture
def errors(player: AudioPlayer) -> list[str]:
    """What the player has complained about."""
    errors: list[str] = []
    player.error_occurred.connect(errors.append)
    return errors


@pytest.fixture
def positions(player: AudioPlayer) -> list[int]:
    """Where the player has been, in milliseconds."""
    positions: list[int] = []
    player.position_changed.connect(positions.append)
    return positions


def record(path: Path, seconds: float) -> str:
    """Write a recording that has no sound."""
    with wave.open(str(path), "wb") as file:
        file.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
        file.writeframes(bytes(2 * int(seconds * RATE)))
    return str(path)


@pytest.fixture
def recording(tmp_path: Path) -> str:
    return record(tmp_path / "audio.wav", 6)


def test_plays_pauses_goes_on_and_stops(
    qtbot: QtBot,
    player: AudioPlayer,
    recording: str,
    positions: list[int],
    errors: list[str],
) -> None:
    durations: list[int] = []
    states: list[QMediaPlayer.PlaybackState] = []
    player.duration_changed.connect(durations.append)
    player.state_changed.connect(states.append)

    player.load(recording)
    player.play()
    qtbot.waitUntil(lambda: bool(positions) and positions[-1] > 200)
    player.pause()
    paused = positions[-1]
    qtbot.wait(200)
    assert positions[-1] == paused
    player.play()
    qtbot.waitUntil(lambda: positions[-1] > paused + 200)
    player.stop()

    assert states == [PLAYING, PAUSED, PLAYING, STOPPED]
    assert positions[-1] == 0
    assert durations == [player.duration] == [6000]
    assert errors == []


@pytest.mark.parametrize(("rate", "end"), [(1.0, 2.0), (2.0, 3.0), (0.5, 1.5)])
def test_a_range_begins_and_ends_where_it_was_asked(
    qtbot: QtBot,
    player: AudioPlayer,
    recording: str,
    positions: list[int],
    rate: float,
    end: float,
) -> None:
    states: list[QMediaPlayer.PlaybackState] = []
    begun: list[float] = []
    stopped: list[float] = []

    def follow(position: int) -> None:
        # The sound begins a while after the player says that it plays, and the
        # positions come late: the soonest of these moments is the good one
        if position > 1000:
            begun.append(time.perf_counter() - (position / 1000 - 1) / rate)

    def note(state: QMediaPlayer.PlaybackState) -> None:
        states.append(state)
        if state == PAUSED:
            stopped.append(1 + (time.perf_counter() - min(begun)) * rate)

    player.position_changed.connect(follow)
    player.state_changed.connect(note)
    player.load(recording)
    player.set_rate(rate)

    # The first one does not wait for the file
    for _ in range(3):
        begun.clear()
        positions.clear()
        player.play_range(1, end)
        qtbot.waitUntil(lambda: player.state == PAUSED, timeout=20_000)
        qtbot.waitUntil(lambda: positions[-1] == end * 1000)
        assert min(positions) >= 1000
        player.stop()

    assert states == [PLAYING, PAUSED, STOPPED] * 3
    assert statistics.median(stopped) == pytest.approx(end, abs=0.05)


@pytest.mark.parametrize(("before", "after"), [(0.5, 2), (2, 0.5)])
def test_a_range_follows_a_change_of_speed(
    qtbot: QtBot,
    player: AudioPlayer,
    recording: str,
    positions: list[int],
    before: float,
    after: float,
) -> None:
    player.load(recording)
    player.set_rate(before)
    player.play_range(0, 2)
    qtbot.waitUntil(lambda: bool(positions) and positions[-1] > 500)

    left = 2 - positions[-1] / 1000
    start = time.perf_counter()
    player.set_rate(after)
    qtbot.waitUntil(lambda: player.state == PAUSED)

    assert time.perf_counter() - start == pytest.approx(left / after, abs=0.4)


def test_the_end_of_a_range_has_time_to_be_heard(
    qtbot: QtBot, player: AudioPlayer, recording: str
) -> None:
    """Qt throws away the sound that is on its way when the position changes."""
    moments: dict[object, float] = {}

    def note(change: object) -> None:
        moments.setdefault(change, time.perf_counter())

    player.state_changed.connect(note)
    player.position_changed.connect(note)
    player.load(recording)
    player.play_range(0.5, 1)
    qtbot.waitUntil(lambda: 1000 in moments)

    assert moments[1000] - moments[PAUSED] > 0.04


def test_a_change_of_speed_at_the_last_moment_does_not_move_the_end(
    qtbot: QtBot, player: AudioPlayer, recording: str, positions: list[int]
) -> None:
    def change(state: QMediaPlayer.PlaybackState) -> None:
        if state == PAUSED:
            player.set_rate(2)

    player.state_changed.connect(change)
    player.load(recording)
    player.play_range(0.5, 1)

    qtbot.waitUntil(lambda: player.state == PAUSED)
    qtbot.waitUntil(lambda: positions[-1] == 1000)


def test_what_plays_as_soon_as_a_range_ends_is_not_cut(
    qtbot: QtBot, player: AudioPlayer, recording: str, positions: list[int]
) -> None:
    def go_on(state: QMediaPlayer.PlaybackState) -> None:
        if state == PAUSED:
            player.seek(3000)
            player.play()

    player.state_changed.connect(go_on)
    player.load(recording)
    player.play_range(0.5, 1)

    qtbot.waitUntil(lambda: bool(positions) and positions[-1] > 3200)
    assert 1000 not in positions


@pytest.mark.parametrize("end", [5.97, 6, 60])
def test_after_the_last_range_the_recording_plays_again_from_the_beginning(
    qtbot: QtBot,
    player: AudioPlayer,
    recording: str,
    positions: list[int],
    end: float,
) -> None:
    player.load(recording)
    player.play_range(5.5, end)
    qtbot.waitUntil(lambda: player.state == PLAYING)
    qtbot.waitUntil(lambda: player.state == STOPPED)
    assert positions[-1] == 6000

    player.play()

    qtbot.waitUntil(lambda: 0 < positions[-1] < 1000)


@pytest.mark.parametrize("take_over", TAKE_OVER.values(), ids=TAKE_OVER.keys())
def test_who_takes_over_a_range_does_not_find_its_end(
    qtbot: QtBot,
    player: AudioPlayer,
    recording: str,
    positions: list[int],
    take_over: Callable[[AudioPlayer], object],
) -> None:
    player.load(recording)
    player.play_range(0.5, 1.0)
    qtbot.waitUntil(lambda: player.state == PLAYING and positions[-1] > 500)

    take_over(player)
    qtbot.waitUntil(lambda: positions[-1] > 1200)

    assert player.state == PLAYING


def test_a_position_chosen_while_the_file_opens_is_not_lost(
    qtbot: QtBot,
    player: AudioPlayer,
    recording: str,
    positions: list[int],
    tmp_path: Path,
) -> None:
    player.load(recording)
    player.seek(3000)
    player.play()
    qtbot.waitUntil(lambda: bool(positions) and positions[-1] > 3000)
    assert min(positions) == 3000

    # Until another file comes, or somebody stops this one
    other = record(tmp_path / "other.wav", 6)
    for change_of_mind in (lambda: player.load(recording), player.stop):
        player.load(other)
        player.seek(2000)
        change_of_mind()
        positions.clear()
        player.play()
        qtbot.waitUntil(lambda: bool(positions) and positions[-1] > 100)
        assert max(positions) < 2000


@pytest.mark.parametrize(
    ("content", "reason"), [(None, "missing"), (b"This is not audio.", "damaged")]
)
def test_tells_why_a_file_does_not_play_each_time_that_somebody_tries(
    qtbot: QtBot,
    player: AudioPlayer,
    errors: list[str],
    tmp_path: Path,
    content: bytes | None,
    reason: str,
) -> None:
    path = tmp_path / "talk.wav"
    if content is not None:
        path.write_bytes(content)

    player.load(str(path))
    qtbot.waitUntil(lambda: bool(errors))
    player.play()
    player.play_range(0, 1)

    assert len(errors) == 3
    assert set(errors) == {errors[0]}
    assert "talk.wav" in errors[0]
    assert reason in errors[0]


def test_a_file_that_was_put_right_plays_when_it_is_loaded_again(
    qtbot: QtBot,
    player: AudioPlayer,
    errors: list[str],
    positions: list[int],
    tmp_path: Path,
) -> None:
    path = tmp_path / "audio.wav"
    for expected in (1, 2):
        player.load(str(path))
        qtbot.waitUntil(lambda count=expected: len(errors) == count)

    player.load(record(path, 1))
    player.play()

    qtbot.waitUntil(lambda: bool(positions) and positions[-1] > 0)
    assert len(errors) == 2


def test_tells_that_there_is_nothing_to_play(
    player: AudioPlayer, errors: list[str]
) -> None:
    player.play()

    assert len(errors) == 1
    assert "recording" in errors[0]


def test_tells_that_there_are_no_speakers_and_goes_on(
    qtbot: QtBot,
    player: AudioPlayer,
    recording: str,
    errors: list[str],
    positions: list[int],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(QMediaDevices, "defaultAudioOutput", QAudioDevice)
    player.load(recording)
    assert errors == []

    player.play()
    qtbot.waitUntil(lambda: bool(positions) and positions[-1] > 100)
    assert len(errors) == 1
    assert "speakers" in errors[0]

    player.play_range(1, 2)
    assert errors[1:] == errors[:1]


def test_changes_the_volume(player: AudioPlayer) -> None:
    output = player.findChild(QAudioOutput)
    assert output is not None

    for volume in (0.25, 0, 1):
        player.set_volume(volume)
        assert output.volume() == pytest.approx(volume)
