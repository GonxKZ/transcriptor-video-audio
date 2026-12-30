"""The log of the application, and the errors that nobody expects."""

import logging
import operator
import re
import sys
import threading
import time
from collections.abc import Callable, Iterator
from functools import partial
from importlib.metadata import version
from itertools import product
from pathlib import Path
from typing import NamedTuple

import pytest
from hypothesis import assume, example, given, settings
from hypothesis import strategies as st
from pyqtgraph.exceptionHandling import ExceptionHandler

from transcriptor.utils import logs
from transcriptor.utils.logs import recording, report
from transcriptor.utils.paths import logs_dir

# Put together here, so that nobody takes it for a real one
TOKEN = "hf_" + "a1B2c3" * 6
needs_dev_full = pytest.mark.skipif(
    not Path("/dev/full").exists(), reason="there is no device that is always full"
)


class Dialog(NamedTuple):
    """What the person sees, until they call `close`."""

    message: str
    details: str
    close: Callable[[], None]


type Told = list[Dialog]


@pytest.fixture
def told() -> Iterator[Told]:
    """What a running log has asked to show to the person."""
    told: Told = []

    def tell(message: str, details: str, closed: Callable[[], None]) -> None:
        told.append(Dialog(message, details, closed))

    with recording(tell):
        yield told


class Clock:
    """The time for the log, which only goes by when the test says."""

    seconds = 0.0

    def monotonic(self) -> float:
        return self.seconds


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    clock = Clock()
    monkeypatch.setattr(logs, "time", clock)
    return clock


@pytest.fixture(autouse=True)
def usual_hooks(monkeypatch: pytest.MonkeyPatch) -> None:
    """Put back the hooks of this process when each test ends."""
    monkeypatch.setattr(sys, "excepthook", sys.excepthook)
    monkeypatch.setattr(threading, "excepthook", threading.excepthook)


def tell_nobody(_message: str, _details: str, _closed: object) -> None:
    pass


def written() -> str:
    return (logs_dir() / "transcriptor.log").read_text("utf-8")


def fail(message: str = "lost") -> None:
    raise KeyError(message)


def in_this_thread(action: Callable[[], object]) -> None:
    try:
        action()
    except BaseException as error:
        # What Python and Qt do
        sys.excepthook(type(error), error, error.__traceback__)


def in_another_thread(action: Callable[[], object]) -> None:
    thread = threading.Thread(target=action)
    thread.start()
    thread.join()


def test_keeps_what_the_application_says_and_the_warnings_of_the_rest(
    told: Told,
) -> None:
    logging.getLogger("transcriptor.pipeline").info("Extracting the audio")
    logging.getLogger("library").info("a detail of a library")
    logging.getLogger("library").warning("a warning of a library")

    assert "INFO MainThread transcriptor.pipeline: Extracting the audio" in written()
    assert "a detail of a library" not in written()
    assert "a warning of a library" in written()
    assert told == []


def test_begins_with_the_versions(told: Told) -> None:
    first_line = written().splitlines()[0]

    assert f"Transcriptor {version('transcriptor-video-audio')}" in first_line
    assert f"Python {sys.version_info.major}.{sys.version_info.minor}" in first_line


def test_what_is_reported_is_written_and_told(told: Told) -> None:
    report("There is a token in the settings.")
    try:
        fail()
    except KeyError as error:
        report("The settings could not be saved.", error)

    assert told[0][:2] == ("There is a token in the settings.", "")
    message, details, _ = told[1]
    assert message == "The settings could not be saved.\n\nKeyError: 'lost'"
    assert details.startswith("Traceback (most recent call last)")
    assert "WARNING MainThread transcriptor: There is a token" in written()
    assert "ERROR MainThread transcriptor: The settings could not" in written()
    assert details.strip() in written()


@pytest.mark.parametrize("run", [in_this_thread, in_another_thread])
def test_an_error_nobody_expects_is_written_with_its_trace_and_told_once(
    run: Callable[[Callable[[], None]], None], told: Told
) -> None:
    run(fail)

    [(message, details, _)] = told
    assert "KeyError: 'lost'" in message
    assert "in fail" in details
    assert written().count("Traceback (most recent call last)") == 1
    assert written().rstrip().endswith("KeyError: 'lost'")


@pytest.mark.parametrize("pyqtgraph_loads", ["before", "after"])
@pytest.mark.parametrize("run", [in_this_thread, in_another_thread])
def test_an_error_is_told_once_with_the_hooks_of_pyqtgraph(
    run: Callable[[Callable[[], None]], None], pyqtgraph_loads: str
) -> None:
    """Its console puts them around the ones it finds. The window does not open it."""
    told: list[str] = []
    if pyqtgraph_loads == "before":
        ExceptionHandler()

    with recording(lambda message, _details, _closed: told.append(message)):
        if pyqtgraph_loads == "after":
            ExceptionHandler()
        run(fail)

    assert len(told) == 1
    assert written().count("Traceback (most recent call last)") == 1


def test_the_same_failure_in_two_threads_is_two_errors(told: Told) -> None:
    in_this_thread(fail)
    in_another_thread(fail)

    assert len(told) == 2


def test_an_error_that_comes_back_all_the_time_is_told_once(told: Told) -> None:
    for number in range(1000):
        in_this_thread(lambda number=number: fail(f"position {number}"))
    in_this_thread(lambda: 1 / 0)

    first, second = told
    assert "position 0" in first.message
    assert "ZeroDivisionError" in second.message
    assert written().count("Traceback (most recent call last)") == 2
    assert "1000 times: KeyError: 'position 999'" in written()


def test_the_log_has_each_one_of_the_first_times(told: Told) -> None:
    """Three files that fail in the same place are three names, with a single dialog."""
    for number in range(1000):
        in_this_thread(lambda number=number: fail(f"{number}.mp4"))

    names = re.findall(r"KeyError: '(\d+)\.mp4'", written())
    assert names == [str(number) for number in [*range(10), 99, 999]]


def test_the_first_times_are_written_again_after_each_dialog(
    told: Told, clock: Clock
) -> None:
    for number in range(40):
        in_this_thread(lambda number=number: fail(f"{number}.mp4"))
        if number % 20 == 19:  # Somebody closes the dialog, and it goes on later
            told[-1].close()
            clock.seconds += 5

    names = re.findall(r"KeyError: '(\d+)\.mp4'", written())
    assert names == [str(number) for number in [*range(10), *range(20, 30)]]


def test_the_type_and_every_line_tell_an_error_from_the_rest(told: Told) -> None:
    """One that is taken for another waits behind its dialog, and nobody knows of it."""

    def fail_in_one_of_two_lines(kind: type[Exception], first: bool) -> None:
        if first:
            raise kind("lost")
        raise kind("lost")

    def go_one_way(kind: type[Exception], first: bool) -> None:
        fail_in_one_of_two_lines(kind, first)

    def go_another_way(kind: type[Exception], first: bool) -> None:
        fail_in_one_of_two_lines(kind, first)

    ways = [go_one_way, go_another_way]
    different = list(product(ways, [KeyError, OSError], [True, False]))
    for way, kind, first in different:
        in_this_thread(partial(way, kind, first))

    assert len(told) == len(different)


def test_who_tries_again_is_told_again(told: Told, clock: Clock) -> None:
    """Every half a minute, or as soon as they close the dialog and move the mouse."""
    for number, wait in enumerate([30.0] * 10 + [1.5] * 10):
        in_this_thread(lambda number=number: fail(f"attempt {number}"))
        clock.seconds += 5
        told[-1].close()
        clock.seconds += wait

    assert len(told) == 20
    for number, dialog in enumerate(told):
        assert f"attempt {number}'" in dialog.message
        assert f"attempt {number}'" in written()


def test_a_window_that_cannot_paint_itself_is_told_once(
    told: Told, clock: Clock
) -> None:
    """It tries again when the dialog in front of it closes, and does not stop there."""
    in_this_thread(fail)
    for _ in range(3):
        clock.seconds += 5
        in_this_thread(fail)  # Somebody has moved the dialog
    clock.seconds += 5
    told[0].close()
    for _ in range(200):
        clock.seconds += 0.05
        in_this_thread(fail)
    assert len(told) == 1

    clock.seconds += 5  # It has nothing to paint for a while
    in_this_thread(fail)
    assert len(told) == 2


class SlowTime(float):
    """A time that lets the other threads go on in the middle of a subtraction."""

    def __sub__(self, other: float) -> float:
        time.sleep(0.001)
        return float(self) - other


def test_the_same_error_in_many_threads_is_told_once(told: Told, clock: Clock) -> None:
    clock.seconds = SlowTime()
    everybody = threading.Barrier(8)

    def fail_together() -> None:
        everybody.wait()
        fail()

    threads = [threading.Thread(target=fail_together) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert len(told) == 1
    assert written().count("KeyError: 'lost'") == 8


def test_an_error_in_the_middle_of_another_does_not_block_the_program(
    told: Told, clock: Clock
) -> None:
    """Python can destroy an object of Qt at any time, and what that calls can fail."""

    class InterruptedTime(float):
        def __sub__(self, other: float) -> float:
            clock.seconds = 0.0  # Only once
            in_this_thread(lambda: 1 / 0)
            return float(self) - other

    clock.seconds = InterruptedTime()
    thread = threading.Thread(target=in_this_thread, args=[fail], daemon=True)
    thread.start()
    thread.join(timeout=10)

    assert not thread.is_alive()
    assert len(told) == 2


def test_two_errors_without_a_line_of_python_are_two_errors(told: Told) -> None:
    """Such as the ones of Qt when it calls a function with too few arguments."""
    for name in ["play()", "stop()", "stop()"]:
        error = TypeError(f"{name} missing 1 required positional argument: 'file'")
        sys.excepthook(TypeError, error, None)

    play, stop = told
    assert "play()" in play.message
    assert "stop()" in stop.message
    assert written().count("stop()") == 2


@pytest.mark.parametrize("run", [in_this_thread, in_another_thread])
@pytest.mark.parametrize("stop", [KeyboardInterrupt, SystemExit])
def test_leaving_the_program_is_not_an_error(
    stop: type[BaseException],
    run: Callable[[Callable[[], None]], None],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    passed_on: list[type[BaseException]] = []
    told: list[str] = []

    def usual_hook(kind: type[BaseException], *_: object) -> None:
        passed_on.append(kind)

    def usual_hook_of_threads(args: threading.ExceptHookArgs) -> None:
        passed_on.append(args.exc_type)

    monkeypatch.setattr(sys, "excepthook", usual_hook)
    monkeypatch.setattr(threading, "excepthook", usual_hook_of_threads)

    def leave() -> None:
        raise stop

    with recording(lambda message, _details, _closed: told.append(message)):
        run(leave)

    assert passed_on == [stop]
    assert told == []
    assert "Traceback" not in written()


# Whoever downloads the models from another server has a token with another look
@pytest.mark.parametrize("token", [TOKEN, "a-token-of-my-company"])
def test_the_token_is_not_written_or_shown(
    token: str, told: Told, monkeypatch: pytest.MonkeyPatch
) -> None:
    if token != TOKEN:
        # Whoever sends it leaves out the spaces, so the errors have it without them
        monkeypatch.setenv("HF_TOKEN", f" {token} ")

    logging.getLogger("library").warning("Authorization: Bearer %s", token)
    in_this_thread(lambda: fail(f"{token} in hf_hub_download"))

    assert token not in written()
    assert token not in told[0].message + told[0].details
    assert "Authorization: Bearer " in written()
    assert "*** in hf_hub_download" in told[0].message


# Up to 500 characters, because the dialog only shows the first 300 of an error
around = st.builds(operator.mul, st.text(max_size=5), st.integers(0, 100))


def test_nothing_around_a_token_lets_somebody_see_a_part_of_it(
    told: Told, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(logs, "LONGEST", 100)

    @example(before="Bearer\\n", after="")  # As repr() writes a line that ends
    @example(before="?token%3D", after="&page=1")
    @example(before="HF_TOKEN_", after="")
    @example(before="x" * 270 + " ", after=" is not valid")  # Where the dialog cuts
    @example(before="x" * 20 + " ", after=" x" * 100)  # And both ends of the hole that
    @example(before="x " * 100, after=" " + "x" * 30)  # a very long text has in the log
    @given(before=around, after=around)
    @settings(deadline=None)
    def look(before: str, after: str) -> None:
        assume("a1B2c3" not in before + after)
        report("It failed.", ValueError(before + TOKEN + after))
        assert "a1B2c3" not in told[-1].message + told[-1].details

    look()
    assert "a1B2c3" not in written()


def test_does_not_grow_over_its_limit(told: Told) -> None:
    logger = logging.getLogger("transcriptor")
    logger.warning("the first line")
    logger.warning("界" * 3 * logs.MAX_BYTES)
    for number in range(500):
        logger.warning("%d: %s", number, "界" * 9000)

    sizes = {file.name: file.stat().st_size for file in logs_dir().iterdir()}
    names = [f".{number}" for number in range(1, logs.OLDER_FILES + 1)]
    assert sorted(sizes) == ["transcriptor.log" + name for name in ["", *names]]
    assert max(sizes.values()) <= logs.MAX_BYTES
    assert written().rstrip().endswith("界")


def test_a_very_long_message_keeps_its_two_ends(told: Told) -> None:
    in_this_thread(lambda: fail(f"start {'x' * 100_000} end"))

    assert "KeyError: 'start xxx" in written()
    assert "xxx end'" in written()
    assert len(written()) < 50_000
    assert len(told[0].message) < 1000


def test_a_name_that_is_not_text_does_not_stop_the_log(told: Told) -> None:
    """Linux lets a file have any bytes for a name, and Python reads them like this."""

    def lose_the_file() -> None:
        raise OSError("declaraci\udcf3n.mp4 is lost")

    in_this_thread(lose_the_file)

    assert "declaraci\\udcf3n.mp4 is lost" in written()
    assert "declaraci\\udcf3n.mp4 is lost" in told[0].message


def test_without_a_console_what_is_printed_goes_to_the_log(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(sys, "stderr", None)

    with recording(tell_nobody):
        print("Error exporting", "SRT")
        print("The lines of Windows end in another way", end="\r\n")
        sys.stderr.write("\r 10%|#   ")
        sys.stderr.flush()
        sys.stderr.write("\r100%|####\n")

    assert sys.stdout is None
    assert "INFO MainThread transcriptor.console: Error exporting SRT" in written()
    assert "The lines of Windows end in another way" in written()
    assert "WARNING MainThread transcriptor.console: 100%|####" in written()
    assert "10%" not in written()


def test_a_line_that_never_ends_does_not_leave_half_a_token(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """What is not a whole line yet waits, and only its last part is kept."""
    monkeypatch.setattr(sys, "stderr", None)

    with recording(tell_nobody):
        sys.stderr.write(f"Bearer {TOKEN} ")
        sys.stderr.write("." * (logs.LONGEST - 20))
        sys.stderr.write(" done\n")

    assert "Bearer" not in written()
    assert "a1B2c3" not in written()
    assert "***" not in written()  # Nor the place where a whole one was
    assert ".... done" in written()


def test_with_a_console_the_errors_are_also_there(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with recording(tell_nobody):
        logging.getLogger("transcriptor").info("a detail")
        in_this_thread(fail)

    console = capsys.readouterr().err
    assert console.count("KeyError: 'lost'") == 1
    assert "a detail" not in console


def test_a_folder_where_nobody_can_write_does_not_stop_the_program() -> None:
    logs_dir().parent.mkdir(parents=True)
    logs_dir().touch()
    told: list[str] = []

    with recording(lambda message, _details, _closed: told.append(message)):
        in_this_thread(fail)

    about_the_log, unexpected = told
    assert str(logs_dir()) in about_the_log
    assert "KeyError: 'lost'" in unexpected


@needs_dev_full
def test_a_full_disk_does_not_stop_the_program(monkeypatch: pytest.MonkeyPatch) -> None:
    logs_dir().mkdir(parents=True)
    (logs_dir() / "transcriptor.log").symlink_to("/dev/full")
    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(sys, "stderr", None)
    told: list[str] = []

    with recording(lambda message, _details, _closed: told.append(message)):
        print("a line that does not fit")
        in_this_thread(fail)

    assert len(told) == 1


def test_leaves_everything_as_it_was() -> None:
    def state() -> list[object]:
        root = logging.getLogger()
        return [
            *(sys.stdout, sys.stderr, sys.excepthook, threading.excepthook),
            *(root.handlers[:], root.level, logging.raiseExceptions),
            logging.getLogger("transcriptor").level,
        ]

    before = state()
    with recording(tell_nobody):
        assert state() != before

    assert state() == before
    (logs_dir() / "transcriptor.log").unlink()  # Windows refuses if it is still open
