"""Count the error dialogs of the real window before the settings are accepted, and after.

It uses the person of tests/test_main.py, who closes each dialog and notes what it says.
"""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

W = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(W))
sys.dont_write_bytecode = True
from tests.test_main import OPEN, PERSON  # noqa: E402

STAY = """
import time
from transcriptor.ui.settings_dialog import SettingsDialog

def accept(dialog):
    QTimer.singleShot(0, dialog.accept)
    return wait_for_the_answer(dialog)

SettingsDialog.exec = accept
start = time.monotonic()
clock = QTimer()
state = {"accepted": None}

def errors():
    return [n for n in notes if "did not expect" in n]

def look():
    now = time.monotonic()
    if state["accepted"] is None:
        # The three threads have died, or nothing else comes for a long time
        if len(errors()) >= 3 or now - start > 100:
            if state.setdefault("quiet", now) + 5 > now:
                return
            print(f"{now - start:.0f} s: {len(errors())} dialogs before accepting the settings", flush=True)
            [window] = [w for w in QApplication.topLevelWidgets() if isinstance(w, QMainWindow)]
            print("threads:", sorted(t.name for t in threading.enumerate()), flush=True)
            [action] = [a for a in window.findChildren(QAction) if a.text().replace("&", "") == "Settings..."]
            action.trigger()
            state["accepted"] = now
    elif now - state["accepted"] > 20:
        print(f"{now - start:.0f} s: {len(errors())} dialogs 20 s after accepting them", flush=True)
        clock.stop()
        QApplication.closeAllWindows()

clock.timeout.connect(look)

def use():
    clock.start(200)
"""

with tempfile.TemporaryDirectory(prefix="tva-p04-") as folder:
    home, notes = Path(folder) / "home", Path(folder) / "notes.jsonl"
    home.mkdir()
    environment = os.environ | {
        "HOME": str(home), "TRANSCRIPTOR_HOME": str(home / "data"), "QT_QPA_PLATFORM": "offscreen",
        "HF_HUB_OFFLINE": "1", "PYTHONDONTWRITEBYTECODE": "1",
    }
    for name in ("HF_HOME", "TORCH_HOME", "XDG_CACHE_HOME"):
        environment.pop(name, None)
    run = subprocess.run([sys.executable, "-c", PERSON + STAY + OPEN, str(notes)],
                         env=environment, capture_output=True, text=True, timeout=280, cwd=home)
    print("exit code", run.returncode)
    print(run.stdout)
    for number, line in enumerate(notes.read_text("utf-8").splitlines(), 1):
        print(number, json.loads(line).splitlines()[-1][:160])
    print("settings:", (home / "data/settings.json").read_text() if (home / "data/settings.json").exists() else "none")
    log = (home / "data/logs/transcriptor.log").read_text("utf-8")
    print("lines of the log:", log.count("\n"), "| 'Error in extraction worker:' with nothing after:",
          sum(line.endswith("Error in extraction worker: ") or line.endswith("Error in extraction worker:")
              for line in log.splitlines()))
    print("in the log, 'worker' errors by name:")
    names = {}
    for line in log.splitlines():
        if " worker: " in line or line.rstrip().endswith("worker:"):
            key = line.split("ERROR", 1)[-1].strip()
            names[key[:90]] = names.get(key[:90], 0) + 1
    for name, times in sorted(names.items(), key=lambda pair: -pair[1])[:12]:
        print("  ", times, name)
