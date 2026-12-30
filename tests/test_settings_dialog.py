"""The dialog where the user changes the settings."""

import json
from collections.abc import Callable
from dataclasses import asdict
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QAction
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFormLayout,
    QLabel,
    QMenu,
    QPushButton,
    QWidget,
)
from pytestqt.qtbot import QtBot

from transcriptor.ui.settings_dialog import SettingsDialog
from transcriptor.utils.config import AppSettings, ConfigManager
from transcriptor.utils.paths import settings_file

if TYPE_CHECKING:
    # It brings the engines, and only the last two tests need them
    from transcriptor.ui.main_window import MainWindow

# Something else than what comes from the factory, for everything that is shown
CHOSEN = {
    "model_size": "large-v3",
    "language": "yue",
    "backend": "cuda",
    "compute_type": "float16",
    "beam_size": 8,
    "theme": "dark",
    "normalize_loudness": True,
    "show_guided_tours": False,
}
# Who reads each setting
PIPELINE = {
    "model_size",
    "language",
    "beam_size",
    "backend",
    "compute_type",
    "normalize_loudness",
    "use_word_alignment",
    "use_diarization",
}
WINDOW = {"theme", "show_guided_tours"}
GUIDE = Path(__file__).parents[1] / "docs" / "ajustes.md"


@pytest.fixture
def dialog(qtbot: QtBot) -> SettingsDialog:
    """The dialog, with the settings from the factory."""
    dialog = SettingsDialog(AppSettings())
    qtbot.addWidget(dialog)
    dialog.show()
    return dialog


def controls(dialog: SettingsDialog) -> dict[str, QComboBox | QCheckBox]:
    return {**dialog.lists, **dialog.boxes}


def values(control: QComboBox) -> list[object]:
    return [control.itemData(row) for row in range(control.count())]


def texts(control: QComboBox) -> list[str]:
    return [control.itemText(row) for row in range(control.count())]


def choose(dialog: SettingsDialog, name: str, value: object) -> None:
    if name in dialog.boxes:
        dialog.boxes[name].setChecked(value is True)
    else:
        dialog.lists[name].setCurrentIndex(values(dialog.lists[name]).index(value))


def with_the_dialog(action: Callable[[QDialog], None]) -> None:
    """Do something with the next dialog, which waits until somebody closes it."""

    def answer() -> None:
        dialog = QApplication.activeModalWidget()
        assert isinstance(dialog, QDialog)
        try:
            action(dialog)
        finally:
            dialog.close()

    QTimer.singleShot(0, answer)


def test_every_choice_is_read_by_the_next_start(dialog: SettingsDialog) -> None:
    for name in controls(dialog):
        choose(dialog, name, CHOSEN[name])
    dialog.accept()

    config = ConfigManager()
    config.settings = dialog.get_settings()
    assert config.save_settings()

    assert asdict(ConfigManager().settings) == asdict(AppSettings()) | CHOSEN


def test_shows_the_settings_in_use(qtbot: QtBot) -> None:
    settings = AppSettings.from_dict({"version": 1} | CHOSEN)
    dialog = SettingsDialog(settings)
    qtbot.addWidget(dialog)

    assert dialog.get_settings() == settings
    assert dialog.lists["language"].currentText() == "Cantonese"


def test_only_shows_settings_that_somebody_reads(dialog: SettingsDialog) -> None:
    assert controls(dialog).keys() == CHOSEN.keys()
    assert CHOSEN.keys() <= PIPELINE | WINDOW
    assert asdict(AppSettings()).keys() == PIPELINE | WINDOW | {"version"}


def test_what_it_does_not_show_stays_as_it_was(qtbot: QtBot) -> None:
    dialog = SettingsDialog(AppSettings(use_diarization=True))
    qtbot.addWidget(dialog)

    assert dialog.get_settings().use_diarization


def test_the_settings_in_use_do_not_change_under_the_pipeline(qtbot: QtBot) -> None:
    in_use = AppSettings()
    dialog = SettingsDialog(in_use)
    qtbot.addWidget(dialog)

    choose(dialog, "model_size", "tiny")

    assert dialog.get_settings().model_size == "tiny"
    assert in_use == AppSettings()


def test_the_precision_is_one_that_the_device_admits(dialog: SettingsDialog) -> None:
    precision = dialog.lists["compute_type"]
    assert "float16" not in values(precision)

    choose(dialog, "backend", "cuda")
    choose(dialog, "compute_type", "int8")
    choose(dialog, "backend", "cpu")
    assert dialog.get_settings().compute_type == "int8"

    choose(dialog, "backend", "cuda")
    choose(dialog, "compute_type", "float16")
    choose(dialog, "backend", "cpu")
    assert dialog.get_settings().compute_type == "auto"
    assert "float16" not in values(precision)


def test_only_the_largest_model_offers_cantonese(dialog: SettingsDialog) -> None:
    language = dialog.lists["language"]
    assert "Cantonese" not in texts(language)

    choose(dialog, "model_size", "large-v3")
    choose(dialog, "language", "yue")
    choose(dialog, "model_size", "small")

    assert dialog.get_settings().language is None
    assert "Cantonese" not in texts(language)


def test_the_languages_go_by_their_names(dialog: SettingsDialog) -> None:
    language = dialog.lists["language"]
    first, *others = texts(language)

    assert first == "Detect automatically"
    assert others == sorted(others)
    assert len(set(others)) == 99
    names = dict(zip(values(language), texts(language), strict=True))
    assert names["es"] == "Spanish"
    assert names["jw"] == "Javanese"


def test_works_with_the_keyboard_alone(dialog: SettingsDialog) -> None:
    in_order = list(controls(dialog).values())
    visited: list[QWidget] = []
    in_order[0].setFocus()
    while (widget := dialog.focusWidget()) not in visited:
        visited.append(widget)
        if isinstance(widget, QCheckBox):
            QTest.keyClick(widget, Qt.Key.Key_Space)
        elif isinstance(widget, QComboBox):
            QTest.keyClick(widget, Qt.Key.Key_Down)
        QTest.keyClick(widget, Qt.Key.Key_Tab)

    assert visited[: len(in_order)] == in_order
    buttons = visited[len(in_order) :]
    assert {widget.accessibleName() for widget in buttons} == {"OK", "Cancel"}
    chosen, factory = asdict(dialog.get_settings()), asdict(AppSettings())
    assert [name for name in CHOSEN if chosen[name] == factory[name]] == []

    QTest.keyClick(in_order[0], Qt.Key.Key_Return)
    assert dialog.result() == QDialog.DialogCode.Accepted


def test_the_button_to_cancel_closes_it(dialog: SettingsDialog) -> None:
    """Escape does too, but that is a matter of Qt."""
    [cancel] = [
        button
        for button in dialog.findChildren(QPushButton)
        if button.accessibleName() == "Cancel"
    ]

    cancel.click()

    assert not dialog.isVisible()
    assert dialog.result() == QDialog.DialogCode.Rejected


def test_every_control_has_its_label(dialog: SettingsDialog) -> None:
    form = dialog.findChild(QFormLayout)
    assert form is not None
    letters: list[str] = []

    for control in controls(dialog).values():
        label = control
        if isinstance(control, QComboBox):
            label = form.labelForField(control)
            assert isinstance(label, QLabel)
            assert label.buddy() is control
        assert isinstance(label, QLabel | QCheckBox)
        before, _, after = label.text().partition("&")
        assert control.accessibleName() == (before + after).removesuffix(":")
        letters.append(after[0].lower())

    # Alt and its letter go to each one. On GNOME, Qt writes &OK and &Cancel too
    assert len({*letters, "o", "c"}) == len(CHOSEN) + 2


def test_the_guide_calls_each_setting_as_the_dialog(dialog: SettingsDialog) -> None:
    guide = GUIDE.read_text("utf-8")

    for name, control in controls(dialog).items():
        assert f"| `{name}` | {control.accessibleName()} |" in guide


def test_takes_its_colors_from_the_theme(dialog: SettingsDialog) -> None:
    assert not any(widget.styleSheet() for widget in dialog.findChildren(QWidget))
    assert dialog.styleSheet() == ""


def entry(window: "MainWindow", text: str) -> QAction:
    """Find an entry of the menus by what it says."""
    [action] = [
        action
        for action in window.findChildren(QAction)
        if action.text().replace("&", "") == text
    ]
    return action


def test_the_menu_of_the_window_opens_it_and_saves(
    window: "MainWindow", qtbot: QtBot
) -> None:
    action = entry(window, "Settings...")

    def change(dialog: QDialog) -> None:
        assert isinstance(dialog, SettingsDialog)
        choose(dialog, "model_size", "tiny")
        [ok] = [b for b in dialog.findChildren(QPushButton) if b.isDefault()]
        ok.click()

    with_the_dialog(change)
    action.trigger()
    saved = settings_file().read_bytes()
    assert json.loads(saved)["model_size"] == "tiny"

    def regret(dialog: QDialog) -> None:
        assert isinstance(dialog, SettingsDialog)
        choose(dialog, "model_size", "base")
        QTest.keyClick(dialog, Qt.Key.Key_Escape)

    with_the_dialog(regret)
    action.trigger()
    assert settings_file().read_bytes() == saved


def test_choosing_a_theme_in_the_menu_saves_everything_and_the_texts_say_so(
    request: pytest.FixtureRequest, caplog: pytest.LogCaptureFixture
) -> None:
    """An old token leaves the file there, so whoever uses it has to copy it before."""
    settings_file().parent.mkdir(parents=True)
    settings_file().write_text('{"hf_token": "an old one", "language": "es"}')
    window: MainWindow = request.getfixturevalue("window")

    theme = entry(window, "Light theme")
    theme.trigger()

    saved = json.loads(settings_file().read_text("utf-8"))
    assert saved == asdict(AppSettings()) | {"language": "es", "theme": "light"}
    assert "for example when you choose a theme" in caplog.text
    [menu] = [each for each in theme.associatedObjects() if isinstance(each, QMenu)]
    place = f"al elegir el tema en «{menu.title().replace('&', '')}»"
    assert place in GUIDE.read_text("utf-8")
