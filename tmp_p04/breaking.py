"""Run tests on copies of the code, each one in a child of this process.

The slow libraries are loaded once. Nothing is written in the repository.
"""

import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import traceback
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
sys.dont_write_bytecode = True

HERE = Path(__file__).resolve().parent
WORK = HERE.parent
BASE = Path(tempfile.mkdtemp(prefix="tva-p04-"))
REVIEWED = "a972b1b"


def copy(name: str, commit: str | None = None) -> Path:
    target = BASE / name
    target.mkdir(parents=True)
    if commit:
        what = ["src", "tests", "docs", "pyproject.toml"]
        packed = subprocess.run(
            ["git", "-C", WORK, "archive", commit, *what], check=True, stdout=-1
        ).stdout
        subprocess.run(["tar", "-x", "-C", target], input=packed, check=True)
    else:
        for each in ["src", "tests", "docs"]:
            leave_out = shutil.ignore_patterns("__pycache__", "*.egg-info")
            shutil.copytree(WORK / each, target / each, ignore=leave_out)
        shutil.copy(WORK / "pyproject.toml", target)
    return target


def load_libraries() -> None:
    import hypothesis  # noqa: F401
    import pyqtgraph.exceptionHandling  # noqa: F401
    import PySide6.QtTest  # noqa: F401
    import PySide6.QtWidgets  # noqa: F401
    import pytest  # noqa: F401
    import pytestqt.plugin  # noqa: F401

    import transcriptor.ui.main_window  # noqa: F401


def run(root: Path, *args: str, seconds: int = 120) -> tuple[int, str, float]:
    log = BASE / "log.txt"
    start = time.monotonic()
    sys.stdout.flush()
    child = os.fork()
    if child == 0:
        code = 99
        try:
            output = os.open(log, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o644)
            os.dup2(output, 1)
            os.dup2(output, 2)
            os.chdir(root)
            ours = {"", str(HERE), str(WORK), str(WORK / "src")}
            sys.path[:] = [str(root / "src"), *(p for p in sys.path if p not in ours)]
            os.environ["PYTHONPATH"] = str(root / "src")
            for name in list(sys.modules):
                if name.split(".")[0] in {"transcriptor", "tests"}:
                    del sys.modules[name]
            signal.alarm(seconds)
            import pytest

            import transcriptor

            assert Path(str(transcriptor.__file__)).is_relative_to(root)
            options = ["-p", "no:cacheprovider", "--tb=short", "-rA"]
            code = int(pytest.main([*options, *args]))
        except BaseException:
            traceback.print_exc()
        finally:
            sys.stdout.flush()
            sys.stderr.flush()
            os._exit(code)
    _, status = os.waitpid(child, 0)
    text = log.read_text("utf-8", "replace")
    return os.waitstatus_to_exitcode(status), text, time.monotonic() - start


def summary(result: tuple[int, str, float]) -> str:
    code, text, seconds = result
    failed = re.findall(r"^(?:FAILED|ERROR) \S+?::(\S+)", text, re.MULTILINE)
    last = [line for line in text.splitlines() if line.strip()][-1:] or [""]
    what = ", ".join(dict.fromkeys(failed)) or last[0]
    return f"code {code:3} {seconds:5.1f}s  {what[:170]}"
