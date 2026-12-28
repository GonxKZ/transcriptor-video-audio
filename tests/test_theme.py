"""The light and dark looks of the application."""

from collections.abc import Iterator

import pytest
from PySide6.QtWidgets import QApplication

from transcriptor.ui.main_window import ThemeManager


@pytest.fixture
def app(qapp: QApplication) -> Iterator[QApplication]:
    """The application, which goes back to its first look after the test."""
    palette, style = qapp.palette(), qapp.styleSheet()
    yield qapp
    qapp.setPalette(palette)
    qapp.setStyleSheet(style)


@pytest.mark.parametrize(("theme", "is_dark"), [("light", False), ("dark", True)])
def test_the_text_stands_out_from_the_background(
    app: QApplication, theme: str, is_dark: bool
) -> None:
    ThemeManager.apply_theme(app, theme)

    background = app.palette().window().color().lightness()
    text = app.palette().windowText().color().lightness()
    assert abs(background - text) > 128
    assert (background < text) == is_dark
