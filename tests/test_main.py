"""Starting the application from the command line."""

import subprocess
import sys
from importlib.metadata import version
from pathlib import Path

VERSION = version("transcriptor-video-audio")
OPEN_AND_CLOSE = """
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from transcriptor.__main__ import main

wait_for_the_user = QApplication.exec

def close_the_window(app):
    QTimer.singleShot(0, app.closeAllWindows)
    return wait_for_the_user()

QApplication.exec = close_the_window
main()
"""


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


def test_opens_from_a_folder_where_it_cannot_write(tmp_path: Path, home: Path) -> None:
    tmp_path.chmod(0o555)

    run = subprocess.run(
        [sys.executable, "-c", OPEN_AND_CLOSE],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=300,
    )

    assert run.returncode == 0, run.stderr
    assert (home / ".transcriptor" / "jobs").is_dir()
    assert list(tmp_path.iterdir()) == []
