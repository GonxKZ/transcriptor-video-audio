"""The faults of the review and the ones that look like them, with the old and the new tests."""

import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from breaking import HERE, REVIEWED, copy, load_libraries, run, summary

KEY = "    return (type(error), *lines) if lines else _summary(error)\n"
LINES = "    lines = [(frame.f_code, line) for frame, line in steps]\n"
SHOW = "            show = not failure.open and now - failure.last >= PAUSE\n"
COUNT = "            failure.times = times = 1 if show else failure.times + 1\n"
OPEN = "            failure.open = failure.open or show\n"
CLOSED = """            with self._lock:
                failure.last = time.monotonic()
                failure.open = False
"""


def key(what: str) -> tuple[str, str]:
    return KEY, KEY.replace("(type(error), *lines)", what)


FAULTS = {
    "R1 the key without the type": key("tuple(lines)"),
    "R2 only the first line": key("(type(error), lines[0])"),
    "R3 the count never starts again": (
        COUNT,
        "            failure.times = times = failure.times + 1\n",
    ),
    "04 only the last line": key("(type(error), lines[-1])"),
    "05 only the two ends": key("(type(error), lines[0], lines[-1])"),
    "06 functions without their lines": (
        LINES,
        "    lines = [frame.f_code for frame, _line in steps]\n",
    ),
    "07 lines without their functions": (
        LINES,
        "    lines = [line for _frame, line in steps]\n",
    ),
    "08 the second time forgets the dialog": (
        OPEN,
        "            failure.open = show\n",
    ),
    "09 shown over its own dialog": (
        SHOW,
        "            show = now - failure.last >= PAUSE\n",
    ),
    "10 no pause after the dialog": (SHOW, "            show = not failure.open\n"),
    "11 the pause counts from the closing": ("            failure.last = now\n", ""),
    "12 the pause counts from the last time": (
        CLOSED,
        CLOSED.replace("                failure.last = time.monotonic()\n", ""),
    ),
    "13 closing does nothing": (CLOSED, CLOSED.replace("failure.open = False", "pass")),
    "14 a simple lock": ("threading.RLock()", "threading.Lock()"),
    "15 no lock around the count": (
        "        with self._lock:\n            failure = ",
        "        if self._lock:\n            failure = ",
    ),
    "16 no lock in the closing": (CLOSED, CLOSED.replace("with self", "if self")),
    "17 without lines, only the type": (KEY, KEY.replace("_summary", "type")),
    "18 without lines, only the message": (KEY, KEY.replace("_summary", "str")),
    "19 no pause at all": ("PAUSE = 1  #", "PAUSE = 0  #"),
    "20 a pause of two seconds": ("PAUSE = 1  #", "PAUSE = 2  #"),
    "21 nine times": ("times < 10 or", "times < 9 or"),
}
ELSEWHERE = {
    "the button to cancel does nothing": (
        "src/transcriptor/ui/settings_dialog.py",
        "        buttons.rejected.connect(self.reject)\n",
        "",
        "tests/test_settings_dialog.py",
    ),
    "the spaces around HF_TOKEN count": (
        "src/transcriptor/utils/logs.py",
        'os.environ.get("HF_TOKEN", "").strip()',
        'os.environ.get("HF_TOKEN", "")',
        "tests/test_logs.py",
    ),
    "an endless line keeps its beginning": (
        "src/transcriptor/utils/logs.py",
        "rest[-LONGEST:]",
        "rest",
        "tests/test_logs.py",
    ),
    "nothing is said of a thread that leaves": (
        "src/transcriptor/utils/logs.py",
        "            hooks[1](args)\n",
        "            pass\n",
        "tests/test_logs.py",
    ),
    "the draft stays in the memory of Python": (
        "src/transcriptor/utils/config.py",
        "                file.flush()\n",
        "",
        "tests/test_config.py",
    ),
    "the draft stays in the memory of Linux": (
        "src/transcriptor/utils/config.py",
        "                os.fsync(file.fileno())\n",
        "",
        "tests/test_config.py",
    ),
    "a dialog over a window that is closed": (
        "src/transcriptor/ui/error_dialog.py",
        "self.window if self.window and self.window.isVisible() else None",
        "self.window",
        "tests/test_main.py::test_ends_after_showing_what_failed_while_it_was_closing",
    ),
}
ABOUT_THE_LOG = ["tests/test_logs.py", "tests/test_error_dialog.py"]
TEXTS = (
    "tests/test_settings_dialog.py::"
    "test_choosing_a_theme_in_the_menu_saves_everything_and_the_texts_say_so"
)


def main() -> None:
    new, old = copy("new"), copy("old", REVIEWED)
    load_libraries()

    print(f"== At {REVIEWED}, with the real window and only a theme chosen in View")
    probe = old / "tests/test_probe_view.py"
    shutil.copy(HERE / "probe_view.py", probe)
    result = run(old, "tests/test_probe_view.py", "-s")
    print(result[1])
    probe.unlink()

    print("== The new test with the texts from before")
    notice, guide = "src/transcriptor/utils/config.py", "docs/ajustes.md"
    for label, files in {
        "both": [notice, guide],
        "the notice": [notice],
        "the guide": [guide],
        "none": [],
    }.items():
        right = {name: (new / name).read_bytes() for name in files}
        for name in files:
            shutil.copy(old / name, new / name)
        result = run(new, TEXTS)
        print(f"old texts: {label:12} {summary(result)}")
        reasons = [r for r in result[1].splitlines() if r.startswith("E  ")]
        print("\n".join(f"    {reason[:160]}" for reason in reasons[:3]))
        for name, content in right.items():
            (new / name).write_bytes(content)

    print("== Faults in logs.py")
    outcome: dict[str, list[str]] = {}
    for name, root in {"old": old, "new": new}.items():
        logs = root / "src/transcriptor/utils/logs.py"
        right_code = logs.read_text("utf-8")
        print(f"{name} tests, no fault: {summary(run(root, *ABOUT_THE_LOG))}")
        for fault, (before, after) in FAULTS.items():
            assert right_code.count(before) == 1, fault
            logs.write_text(right_code.replace(before, after), "utf-8")
            result = run(root, *ABOUT_THE_LOG, "-x", seconds=60)
            print(f"{name} tests, {fault:42} {summary(result)}", flush=True)
            outcome.setdefault(fault, []).append("-" if result[0] == 0 else "noticed")
        logs.write_text(right_code, "utf-8")

    print("== Faults that the automatic pass found")
    for name, root in {"old": old, "new": new}.items():
        for fault, (module, before, after, tests) in ELSEWHERE.items():
            right_code = (root / module).read_text("utf-8")
            assert right_code.count(before) == 1, fault
            (root / module).write_text(right_code.replace(before, after), "utf-8")
            result = run(root, tests)
            print(f"{name} tests, {fault:42} {summary(result)}", flush=True)
            outcome.setdefault(fault, []).append("-" if result[0] == 0 else "noticed")
            (root / module).write_text(right_code, "utf-8")


    print(f"\n{'':42} {'old tests':10} new tests")
    for fault, (before, after) in outcome.items():
        print(f"{fault:42} {before:10} {after}")


if __name__ == "__main__":
    main()
