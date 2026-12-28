"""Nobody else is told how the application is used."""

import json
import os
import subprocess
import sys
from importlib.metadata import files
from typing import Any

SWITCHES = [
    "HF_HUB_DISABLE_TELEMETRY",
    "ORT_DISABLE_TELEMETRY",
    "PYANNOTE_METRICS_ENABLED",
]
READ_THE_SWITCHES = f"""
import json, os
import transcriptor
print(json.dumps([os.environ.get(name) for name in {SWITCHES}]))
"""
# The window and the engine, and then the libraries. onnxruntime has nobody to ask
ASK_THE_LIBRARIES = """
import json, os
import transcriptor.main
import transcriptor.transcription.faster_whisper
from huggingface_hub import constants
from pyannote.audio.telemetry.metrics import is_metrics_enabled
print(json.dumps({
    "huggingface_hub reports": not constants.HF_HUB_DISABLE_TELEMETRY,
    "ORT_DISABLE_TELEMETRY": os.environ.get("ORT_DISABLE_TELEMETRY"),
    "pyannote.audio reports": is_metrics_enabled(),
}))
"""


def run_clean(code: str, chosen: dict[str, str]) -> Any:
    """Run the code in a new process where the user has only set these switches."""
    others = {name: os.environ[name] for name in os.environ if name not in SWITCHES}
    run = subprocess.run(
        [sys.executable, "-c", code],
        env=others | chosen,
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert run.returncode == 0, run.stderr
    return json.loads(run.stdout.splitlines()[-1])


def test_the_window_and_the_engine_load_with_the_reports_off() -> None:
    assert run_clean(ASK_THE_LIBRARIES, chosen={}) == {
        "huggingface_hub reports": False,
        "ORT_DISABLE_TELEMETRY": "1",
        "pyannote.audio reports": False,
    }


def test_what_the_user_has_chosen_stays() -> None:
    chosen = dict(zip(SWITCHES, ["0", "0", "true"], strict=True))

    assert run_clean(READ_THE_SWITCHES, chosen) == ["0", "0", "true"]


def test_onnxruntime_still_calls_its_switch_the_same() -> None:
    [privacy] = [f for f in files("onnxruntime") or [] if f.name == "Privacy.md"]

    assert "Set `ORT_DISABLE_TELEMETRY=1`" in privacy.read_text()
