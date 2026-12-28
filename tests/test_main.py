"""Starting the application from the command line."""

import subprocess
import sys
from importlib.metadata import version
from pathlib import Path

VERSION = version("transcriptor-video-audio")


def test_module_prints_its_version():
    run = subprocess.run(
        [sys.executable, "-m", "transcriptor", "--version"],
        capture_output=True,
        text=True,
        timeout=60,
    )

    assert (run.returncode, run.stdout) == (0, f"transcriptor {VERSION}\n"), run.stderr


def test_installed_command_answers_to_version():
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
