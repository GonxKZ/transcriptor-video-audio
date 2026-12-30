"""Find out why a test of the error dialog fails after the ones of the settings."""

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from breaking import REVIEWED, copy, load_libraries, run, summary

CONFIG, LOGS = "tests/test_config.py", "tests/test_logs.py"
SETTINGS, ERRORS = "tests/test_settings_dialog.py", "tests/test_error_dialog.py"
MENU = f"{SETTINGS}::test_the_menu_of_the_window_opens_it_and_saves"
THEME = f"{SETTINGS}::test_choosing_a_theme_in_the_menu_saves_everything_and_the_texts_say_so"
CANCEL = f"{SETTINGS}::test_the_button_to_cancel_closes_it"
KEYBOARD = f"{SETTINGS}::test_works_with_the_keyboard_alone"
KEY = f"{ERRORS}::test_a_key_closes_it"

load_libraries()
trees = {"old": copy("old", REVIEWED), "new": copy("new")}
orders = {
    "errors alone": [ERRORS],
    "the key alone": [KEY],
    "config logs settings errors": [CONFIG, LOGS, SETTINGS, ERRORS],
    "config errors logs settings": [CONFIG, ERRORS, LOGS, SETTINGS],
    "logs errors": [LOGS, ERRORS],
    "config errors": [CONFIG, ERRORS],
    "settings errors": [SETTINGS, ERRORS],
    "settings key": [SETTINGS, KEY],
    "menu key": [MENU, KEY],
    "keyboard key": [KEYBOARD, KEY],
    "theme key": [THEME, KEY],
    "cancel key": [CANCEL, KEY],
}
shown = 0
for name, files in orders.items():
    for tree, root in trees.items():
        if tree == "old" and (THEME in files or CANCEL in files):
            continue
        results = [run(root, *files) for _ in range(5)]
        bad = [result for result in results if result[0]]
        print(f"{tree} {name:30} {len(bad)} of 5 fail  {summary((bad or results)[0])}", flush=True)
        if bad and shown < 4:
            shown += 1
            parts = re.search(r"^=+ FAILURES =+$.*?(?=^=+ (?:warnings|PASSES|short))", bad[0][1], re.M | re.S)
            print((parts.group(0) if parts else bad[0][1])[:6000], flush=True)
