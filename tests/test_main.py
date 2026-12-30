"""Starting the application from the command line."""

import json
import os
import subprocess
import sys
from collections.abc import Iterator
from importlib.metadata import version
from pathlib import Path

import pytest

VERSION = version("transcriptor-video-audio")
# Put together here, so that nobody takes them for real ones
OLD_TOKEN, TOKEN = "hf_" + "a1B2c3" * 6, "hf_" + "d4E5f6" * 6

# A person in front of the application. They note down what each dialog says, as a line
# of JSON, and close it. Then they do what is in use(), which closes the window
PERSON = """
import json, sys, threading
from PySide6.QtCore import QTimer
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QApplication, QDialog, QLabel, QMainWindow

wait_for_the_user, wait_for_the_answer = QApplication.exec, QDialog.exec
notes = []

def note(text):
    notes.append(text)
    with open(sys.argv[1], "a", encoding="utf-8") as file:
        print(json.dumps(text), file=file)

def answer(dialog):
    texts = [label.text() for label in dialog.findChildren(QLabel)]
    note("\\n".join(filter(None, texts)))
    QTimer.singleShot(0, dialog.close)
    return wait_for_the_answer(dialog)

def use():
    QApplication.closeAllWindows()

def sit_down(app):
    # Not at once, because the dialogs of the start come first
    QTimer.singleShot(100, lambda: use())
    return wait_for_the_user()

QApplication.exec, QDialog.exec = sit_down, answer
"""
# The real one brings the engines, which can take a minute to load. The tests where the
# window does not matter use this
EMPTY_WINDOW = """
from types import SimpleNamespace
sys.modules["transcriptor.ui.main_window"] = SimpleNamespace(MainWindow=QMainWindow)
"""
OPEN = """
from transcriptor.__main__ import main
main()
"""


class Person:
    """Uses the application, and remembers what its dialogs have said."""

    def __init__(self, notes: Path) -> None:
        self._notes = notes
        self._notes.touch()

    def command(self, *code: str) -> list[str]:
        return [sys.executable, "-c", "".join([PERSON, *code, OPEN]), str(self._notes)]

    def run(self, *code: str, cwd: Path | None = None) -> int:
        """Open the application, wait until it ends and return its exit code."""
        run = subprocess.run(
            self.command(*code), cwd=cwd, capture_output=True, text=True, timeout=300
        )
        print(run.stdout, run.stderr, sep="\n")  # pytest shows it if the test fails
        return run.returncode

    @property
    def notes(self) -> list[str]:
        """What each dialog has said."""
        return [json.loads(n) for n in self._notes.read_text("utf-8").splitlines()]


@pytest.fixture
def person(tmp_path_factory: pytest.TempPathFactory) -> Person:
    """Somebody in front of the computer."""
    return Person(tmp_path_factory.mktemp("person") / "notes.jsonl")


@pytest.fixture
def data(home: Path) -> Path:
    """The folder where the application keeps its data. It does not exist yet."""
    return home / ".transcriptor"


def log(data: Path) -> str:
    return (data / "logs" / "transcriptor.log").read_text("utf-8")


def files(folder: Path) -> dict[Path, tuple[int, bytes]]:
    """Return what there is in a folder, and when it was changed."""
    return {
        path: (path.stat().st_mtime_ns, b"" if path.is_dir() else path.read_bytes())
        for path in [folder, *folder.rglob("*")]
    }


def test_module_prints_its_version() -> None:
    run = subprocess.run(
        [sys.executable, "-m", "transcriptor", "--version"],
        capture_output=True,
        text=True,
        timeout=60,
    )

    assert (run.returncode, run.stdout) == (0, f"transcriptor {VERSION}\n"), run.stderr


def test_installed_command_answers_to_version() -> None:
    """On Windows it is a window program: it prints nothing, but it has to end well."""
    command = Path(sys.executable).with_name(
        "transcriptor.exe" if sys.platform == "win32" else "transcriptor"
    )

    run = subprocess.run(
        [command, "--version"], capture_output=True, text=True, timeout=60
    )

    assert run.returncode == 0, run.stderr
    if sys.platform != "win32":
        assert run.stdout == f"transcriptor {VERSION}\n"


def test_opens_without_a_console_from_a_folder_where_it_cannot_write(
    person: Person, tmp_path: Path, data: Path
) -> None:
    tmp_path.chmod(0o555)

    assert person.run("sys.stdout = sys.stderr = None", cwd=tmp_path) == 0

    assert f"transcriptor: Transcriptor {VERSION}, Python" in log(data)
    assert (data / "jobs").is_dir()
    assert list(tmp_path.iterdir()) == []


def test_opens_with_a_damaged_file_and_never_writes_a_token(
    person: Person, data: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HF_TOKEN", TOKEN)
    data.mkdir()
    damaged = {"colour": "red", "model_size": "gigantic", "beam_size": "x"}
    (data / "settings.json").write_text(
        json.dumps(damaged | {"hf_token": OLD_TOKEN, "language": "es"})
    )
    accept_the_settings = """
from transcriptor.ui.settings_dialog import SettingsDialog

def accept(dialog):
    QTimer.singleShot(0, dialog.accept)
    return wait_for_the_answer(dialog)

SettingsDialog.exec = accept

def use():
    [window] = [w for w in QApplication.topLevelWidgets() if isinstance(w, QMainWindow)]
    for action in window.findChildren(QAction):
        if action.text().replace("&", "") == "Settings...":
            action.trigger()
    QApplication.closeAllWindows()
"""

    assert person.run(accept_the_settings) == 0

    saved = json.loads((data / "settings.json").read_text("utf-8"))
    assert (saved["language"], saved["model_size"]) == ("es", "auto")
    assert "colour" in log(data)
    [about_the_token] = [note for note in person.notes if "hf auth login" in note]
    for token in [OLD_TOKEN, TOKEN]:
        assert token not in about_the_token
        assert not [path for path, file in files(data).items() if token in str(file)]


@pytest.fixture
def first_window(person: Person) -> Iterator[subprocess.Popen[str]]:
    """A window that stays open until somebody stops its process."""
    stay = "def use(): print('open', flush=True)\n"
    command = person.command(EMPTY_WINDOW, stay)
    with subprocess.Popen(command, stdout=subprocess.PIPE, text=True) as process:
        assert process.stdout is not None
        assert process.stdout.readline() == "open\n"
        yield process
        process.kill()


def test_a_second_window_says_so_and_touches_nothing(
    person: Person, data: Path, first_window: subprocess.Popen[str]
) -> None:
    before = files(data)

    assert person.run(EMPTY_WINDOW) == 1

    [note] = person.notes
    assert "already open" in note
    assert files(data) == before
    assert first_window.poll() is None


def test_opens_after_somebody_kills_the_window_before(
    person: Person, first_window: subprocess.Popen[str]
) -> None:
    first_window.kill()  # Like kill -9, so it cannot tidy up
    first_window.wait()

    assert person.run(EMPTY_WINDOW) == 0
    assert person.notes == []


def test_works_in_a_temporary_folder_when_it_cannot_write_in_its_own(
    person: Person, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With the real window, which makes its folders as soon as it opens."""
    (tmp_path / "file").touch()
    impossible, temporary = tmp_path / "file" / "data", tmp_path / "temporary"
    temporary.mkdir()
    monkeypatch.setenv("TRANSCRIPTOR_HOME", str(impossible))
    for name in ["TMPDIR", "TEMP", "TMP"]:
        monkeypatch.setenv(name, str(temporary))

    assert person.run() == 0

    [note] = [note for note in person.notes if "cannot write" in note]
    assert str(impossible) in note
    assert list(temporary.glob("transcriptor-*")) == []


def test_the_temporary_folder_has_the_settings_but_not_the_token(
    person: Person, data: Path
) -> None:
    """The real file keeps it, so nobody is told that it will be gone from there."""
    data.mkdir()
    settings = {"language": "es", "hf_token": OLD_TOKEN}
    (data / "settings.json").write_text(json.dumps(settings))
    data.chmod(0o555)
    if os.access(data, os.W_OK):  # On Windows, and for the root of Linux
        pytest.skip("this user can write in any folder")
    window_that_reads_them = """
from types import SimpleNamespace
from transcriptor.utils.config import ConfigManager
from transcriptor.utils.paths import settings_file

class Window(QMainWindow):
    def __init__(self):
        super().__init__()
        note(ConfigManager().settings.language)
        note(settings_file().read_text("utf-8"))

sys.modules["transcriptor.ui.main_window"] = SimpleNamespace(MainWindow=Window)
"""

    assert person.run(window_that_reads_them) == 0

    language, copy, notice = person.notes
    assert language == "es"
    assert OLD_TOKEN not in copy
    assert f"cannot write in {data}" in notice
    assert OLD_TOKEN in (data / "settings.json").read_text("utf-8")


def test_opens_even_without_room_for_a_temporary_folder(
    person: Person, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A full disk usually has both folders."""
    (tmp_path / "file").touch()
    monkeypatch.setenv("TRANSCRIPTOR_HOME", str(tmp_path / "file" / "data"))
    full_disk = """
import tempfile

def mkdtemp(*args):
    raise OSError(28, "No space left on device")

tempfile.mkdtemp = mkdtemp
"""

    assert person.run(EMPTY_WINDOW, full_disk) == 0

    assert [note for note in person.notes if "cannot write in" in note]


def test_the_errors_of_any_thread_are_written_and_shown(
    person: Person, data: Path
) -> None:
    """With the real window, because one of its libraries brings its own hook."""
    fail_twice = """
def fail(where):
    raise RuntimeError("it failed in " + where)

def leave_when_both_have_been_shown():
    if sum("it failed in" in note for note in notes) == 2:
        QApplication.closeAllWindows()

clock = QTimer()
clock.timeout.connect(leave_when_both_have_been_shown)

def use():
    clock.start(100)
    QTimer.singleShot(0, lambda: fail("the window"))
    threading.Thread(target=fail, args=["a thread"]).start()
"""

    assert person.run(fail_twice) == 0

    assert log(data).count(", in fail\n") == 2
    for where in ["the window", "a thread"]:
        error = f"RuntimeError: it failed in {where}"
        assert log(data).count(f"\n{error}\n") == 1
        assert len([note for note in person.notes if error in note]) == 1


def test_ends_after_showing_what_failed_while_it_was_closing(person: Person) -> None:
    fails_on_closing = """
from types import SimpleNamespace

def fail():
    raise RuntimeError("it failed on closing")

class Window(QMainWindow):
    def closeEvent(self, event):
        worker = threading.Thread(target=fail)
        worker.start()
        worker.join()

sys.modules["transcriptor.ui.main_window"] = SimpleNamespace(MainWindow=Window)
"""

    assert person.run(fails_on_closing) == 0

    [note] = person.notes
    assert "it failed on closing" in note


def test_a_window_that_cannot_open_says_why(person: Person, data: Path) -> None:
    broken_window = """
from types import SimpleNamespace

def MainWindow():
    raise RuntimeError("there is no window")

sys.modules["transcriptor.ui.main_window"] = SimpleNamespace(MainWindow=MainWindow)
"""

    assert person.run(broken_window) == 1

    [note] = person.notes
    assert "RuntimeError: there is no window" in note
    assert "\nRuntimeError: there is no window\n" in log(data)
