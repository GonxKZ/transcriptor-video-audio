"""What each module drags along when it is imported.

The process that runs the engine imports the start-up module again, and the
tools read the settings without opening a window. Neither should wait for Qt or
for the libraries of the models. Some of those libraries report how they are used
if they load before the package has turned it off.
"""

import subprocess
import sys

import pytest

HEAVY = {"PySide6", "torch", "faster_whisper"}
THEY_REPORT = {"huggingface_hub", "onnxruntime", "pyannote"}


@pytest.mark.parametrize(
    "module",
    [
        "transcriptor.__main__",
        "transcriptor.audio.extraction",
        "transcriptor.utils.config",
    ],
)
def test_light_modules_do_not_load_qt_or_the_models(module: str) -> None:
    code = f"import sys, {module}; print(*sys.modules)"
    loaded = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        timeout=120,
        check=True,
    ).stdout.split()

    assert (HEAVY | THEY_REPORT).isdisjoint(loaded)
