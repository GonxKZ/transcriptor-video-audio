"""The real window with Enter, the faults of the end, and every order of the tests."""

import shutil
import sys
from itertools import permutations
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from breaking import HERE, REVIEWED, copy, load_libraries, run, summary

LOGS, CONFIG = "src/transcriptor/utils/logs.py", "src/transcriptor/utils/config.py"
ERRORS = "src/transcriptor/ui/error_dialog.py"
SETTINGS = "src/transcriptor/ui/settings_dialog.py"
FAULTS = {
    "Enter copies the details": (
        ERRORS,
        "    buttons.button(QDialogButtonBox.StandardButton.Close).setDefault(True)\n",
        "",
        "tests/test_error_dialog.py",
    ),
    "Enter copies them, by its name": (
        ERRORS,
        "    buttons.button(QDialogButtonBox.StandardButton.Close).setDefault(True)\n",
        "    if details:\n        copy.setDefault(True)\n",
        "tests/test_error_dialog.py",
    ),
    "the lines of Windows are lost": (
        LOGS, "line.rstrip().rpartition", "line.rpartition", "tests/test_logs.py",
    ),
    "nobody can turn on the alignment": (
        CONFIG,
        '"use_word_alignment": (False, True)',
        '"use_word_alignment": (False, False)',
        "tests/test_config.py",
    ),
    "the button to cancel does nothing": (
        SETTINGS,
        "        buttons.rejected.connect(self.reject)\n",
        "",
        "tests/test_settings_dialog.py",
    ),
    "the spaces around HF_TOKEN count": (
        LOGS,
        'os.environ.get("HF_TOKEN", "").strip()',
        'os.environ.get("HF_TOKEN", "")',
        "tests/test_logs.py",
    ),
    "an endless line keeps its beginning": (
        LOGS, "rest[-LONGEST:]", "rest", "tests/test_logs.py",
    ),
    "nothing is said of a thread that leaves": (
        LOGS, "            hooks[1](args)\n", "            pass\n", "tests/test_logs.py",
    ),
    "the draft stays in the memory of Python": (
        CONFIG, "                file.flush()\n", "", "tests/test_config.py",
    ),
    "the draft stays in the memory of Linux": (
        CONFIG,
        "                os.fsync(file.fileno())\n",
        "",
        "tests/test_config.py",
    ),
}

load_libraries()
trees = {"a972b1b": copy("old", REVIEWED), "now": copy("new")}

print("== Enter in the error dialog of the real window")
for name, root in trees.items():
    shutil.copy(HERE / "probe_enter.py", root / "tests/test_probe_enter.py")
    result = run(root, "tests/test_probe_enter.py", "-s")
    lines = [line for line in result[1].splitlines() if "-- " in line]
    print(name, summary(result))
    print("\n".join(f"    {line}" for line in lines), flush=True)
    (root / "tests/test_probe_enter.py").unlink()

print("== Faults, with the tests of a972b1b and with the ones of now")
for fault, (module, before, after, tests) in FAULTS.items():
    for name, root in trees.items():
        source = (root / module).read_text("utf-8")
        if source.count(before) != 1:
            print(f"{fault:42} {name:8} is not in this code: {source.count(before)}")
            continue
        (root / module).write_text(source.replace(before, after), "utf-8")
        print(f"{fault:42} {name:8} {summary(run(root, tests))}", flush=True)
        (root / module).write_text(source, "utf-8")

print("== Every order of the four files")
files = [f"tests/test_{name}.py" for name in ["config", "error_dialog", "logs", "settings_dialog"]]
for name, root in trees.items():
    results = {order: run(root, *order) for order in permutations(files)}
    bad = {order: result for order, result in results.items() if result[0]}
    print(f"{name}: {len(bad)} of {len(results)} orders fail", flush=True)
    for order, result in list(bad.items())[:3]:
        print("   ", " ".join(each[11:-3] for each in order), summary(result))
    print("    the last one:", summary(result if bad else results[order]) if bad else summary(list(results.values())[-1]))
