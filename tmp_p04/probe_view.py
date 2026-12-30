"""What the review says that happens at a972b1b: a theme chosen in View writes the whole file."""

import json

import pytest
from PySide6.QtGui import QAction

from transcriptor.utils.paths import settings_file

FILES = {
    "a comma is missing": '{\n  "version": 1,\n  "model_size": "tiny"\n  "language": "es"\n}\n',
    "an old one with a token": json.dumps({"model_size": "tiny", "language": "es", "hf_token": "the old token"}),
}


@pytest.mark.parametrize("name", FILES)
def test_probe(name, request, caplog):
    settings_file().parent.mkdir(parents=True)
    settings_file().write_text(FILES[name])
    window = request.getfixturevalue("window")
    assert settings_file().read_text() == FILES[name], "opening the window has changed it"
    print("\n==", name, "\n-- the notice:", caplog.records[-1].getMessage())
    [dark] = [a for a in window.findChildren(QAction) if a.text() == "Dark theme"]
    print("-- menus with that entry:", [type(o).__name__ + " " + o.title() for o in dark.associatedObjects()])
    dark.trigger()
    print("-- after choosing the dark theme:", json.dumps(json.loads(settings_file().read_text())))
