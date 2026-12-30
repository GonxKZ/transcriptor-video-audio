"""The light and dark looks of the application, and who chooses between them."""

from collections.abc import Iterator

import pytest
from PySide6.QtCore import QCoreApplication, QEvent, Qt
from PySide6.QtWidgets import QApplication

from transcriptor.ui.theme import ThemeManager

DARK, LIGHT = Qt.ColorScheme.Dark, Qt.ColorScheme.Light


@pytest.fixture
def app(qapp: QApplication) -> Iterator[QApplication]:
    """The application, which goes back to its first look after the test."""
    palette, style = qapp.palette(), qapp.styleSheet()
    yield qapp
    qapp.styleHints().unsetColorScheme()
    qapp.setPalette(palette)
    qapp.setStyleSheet(style)


def delete_closed_windows() -> None:
    """Delete the windows of other tests, which Qt leaves for when it is idle.

    Until then they follow the system too, and any change of the look redoes them all.
    """
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def system_turns(app: QApplication, scheme: Qt.ColorScheme) -> None:
    """Change the theme of the system, or say that it has changed.

    Without a desktop, Qt ignores the first thing and never does the second.
    """
    delete_closed_windows()
    app.styleHints().setColorScheme(scheme)
    if app.styleHints().colorScheme() != scheme:
        app.styleHints().colorSchemeChanged.emit(scheme)


def is_dark(app: QApplication) -> bool:
    """Tell which look the application has. The text has to stand out in both."""
    background = app.palette().window().color().lightness()
    text = app.palette().windowText().color().lightness()
    assert abs(background - text) > 128
    return background < text


@pytest.mark.parametrize(("theme", "dark"), [("light", False), ("dark", True)])
def test_the_chosen_theme_is_the_one_that_is_seen(
    app: QApplication, theme: str, dark: bool
) -> None:
    themes = ThemeManager(theme)

    assert themes.choice == theme
    assert is_dark(app) == dark


# A file of settings can say anything
@pytest.mark.parametrize("choice", ["auto", "purple", ""])
def test_without_a_choice_it_follows_the_system(app: QApplication, choice: str) -> None:
    themes = ThemeManager(choice)

    system_turns(app, DARK)
    assert is_dark(app)
    system_turns(app, LIGHT)
    assert not is_dark(app)
    assert themes.choice == "auto"


def test_the_choice_of_the_user_wins_over_the_system(app: QApplication) -> None:
    themes = ThemeManager("light")
    system_turns(app, DARK)
    assert not is_dark(app)

    themes.choose("dark")
    system_turns(app, LIGHT)
    assert is_dark(app)

    themes.choose("auto")
    system_turns(app, LIGHT)
    assert not is_dark(app)


def test_tells_only_the_changes(app: QApplication) -> None:
    themes = ThemeManager("light")
    told: list[str] = []
    themes.changed.connect(told.append)

    themes.choose("auto")
    system_turns(app, DARK)
    themes.choose("dark")
    themes.choose("light")

    assert told == ["dark", "light"]
