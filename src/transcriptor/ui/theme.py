"""The light and dark looks of the application, and who chooses between them."""

from typing import cast

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QColor, QGuiApplication, QPalette
from PySide6.QtWidgets import QApplication, QWidget

from .fluent_design import FluentDesignSystem

SCHEMES = {"light": Qt.ColorScheme.Light, "dark": Qt.ColorScheme.Dark}


def theme_of(palette: QPalette) -> str:
    """Tell whether some colors are the "light" ones or the "dark" ones."""
    return "dark" if palette.window().color().lightness() < 128 else "light"


def colors_of(widget: QWidget) -> dict[str, QColor]:
    """Give the colors of the theme that a widget has now."""
    return FluentDesignSystem.get_theme_colors(theme_of(widget.palette()))


def make_palette(theme: str) -> QPalette:
    """Choose the colors of everything that the stylesheet says nothing about."""
    colors = FluentDesignSystem.get_theme_colors(theme)
    # From these two, Qt works out the ones of the edges and the shadows
    palette = QPalette(colors["surface"], colors["background"])
    role = QPalette.ColorRole
    for part, name in {
        role.WindowText: "on_surface",
        role.Base: "surface",
        role.AlternateBase: "surface_variant",
        role.ToolTipBase: "surface",
        role.ToolTipText: "on_surface",
        role.PlaceholderText: "on_surface_variant",
        role.Text: "on_surface",
        role.ButtonText: "on_surface",
        role.BrightText: "error",
        role.Accent: "primary",
        role.Highlight: "primary",
        role.HighlightedText: "on_primary",
        # As a text, the primary color itself does not stand out enough
        role.Link: "primary_pressed",
        role.LinkVisited: "primary_pressed",
    }.items():
        palette.setColor(part, colors[name])
    for part in (role.WindowText, role.Text, role.ButtonText):
        palette.setColor(
            QPalette.ColorGroup.Disabled, part, colors["on_surface_variant"]
        )
    return palette


def make_stylesheet(theme: str) -> str:
    """Write the only stylesheet: a part with its own would not change with the theme.

    Qt has no transitions, transforms or shadows, and complains if it finds them here.
    """
    color = {
        name: value.name()
        for name, value in FluentDesignSystem.get_theme_colors(theme).items()
    }
    # The guided tour is dark in both themes, to stand out from the window
    tour = {
        name: value.name()
        for name, value in FluentDesignSystem.get_theme_colors("dark").items()
    }
    space = FluentDesignSystem.SPACING
    radius = FluentDesignSystem.BORDER_RADIUS
    size = {
        name: font.pointSize() for name, font in FluentDesignSystem.TYPOGRAPHY.items()
    }

    return f"""
        QToolTip {{
            background-color: {color["surface"]};
            color: {color["on_surface"]};
            border: 1px solid {color["outline"]};
            border-radius: {radius["md"]}px;
            padding: {space["md"]}px;
            font-size: 12px;
        }}

        QMenuBar, QMenu {{
            background-color: {color["surface"]};
            font-size: {size["body_medium"]}pt;
        }}
        QMenuBar::item {{
            background-color: transparent;
            color: {color["on_surface"]};
            padding: {space["md"]}px {space["lg"]}px;
        }}
        QMenuBar::item:selected {{
            background-color: {color["secondary"]};
        }}
        QMenuBar::item:pressed {{
            background-color: {color["primary"]};
            color: {color["on_primary"]};
        }}
        QMenu {{
            border: 1px solid {color["outline"]};
            border-radius: {radius["md"]}px;
            padding: {space["md"]}px 0;
        }}
        QMenu::item {{
            color: {color["on_surface"]};
            padding: {space["md"]}px {space["lg"]}px;
        }}
        QMenu::item:selected {{
            background-color: {color["secondary"]};
        }}
        QMenu::item:disabled {{
            color: {color["on_surface_variant"]};
        }}
        QMenu::separator {{
            background-color: {color["outline"]};
            height: 1px;
            margin: {space["md"]}px 0;
        }}

        QToolBar {{
            background-color: {color["surface"]};
            border: none;
            padding: {space["sm"]}px;
            spacing: {space["sm"]}px;
        }}
        QToolButton {{
            background-color: transparent;
            color: {color["on_surface"]};
            border: none;
            border-radius: {radius["sm"]}px;
            padding: {space["sm"]}px;
        }}
        QToolButton:hover {{
            background-color: {color["secondary"]};
        }}
        QToolButton:pressed {{
            background-color: {color["primary"]};
            color: {color["on_primary"]};
        }}

        QPushButton {{
            background-color: {color["primary"]};
            color: {color["on_primary"]};
            border: none;
            border-radius: {radius["md"]}px;
            padding: {space["md"]}px {space["lg"]}px;
            min-height: 32px;
            font-size: 14px;
            font-weight: 600;
        }}
        QPushButton:hover {{
            background-color: {color["primary_hover"]};
            color: {color["on_primary_hover"]};
        }}
        QPushButton:pressed {{
            background-color: {color["primary_pressed"]};
        }}
        QPushButton:disabled {{
            background-color: {color["secondary"]};
            color: {color["on_surface_variant"]};
        }}

        QPushButton#pause, QPushButton#stop {{
            background-color: {color["secondary"]};
            color: {color["on_surface"]};
            border: 1px solid {color["outline"]};
        }}
        QPushButton#pause:hover {{
            background-color: {color["surface_variant"]};
        }}
        QPushButton#pause:pressed {{
            background-color: {color["primary"]};
            color: {color["on_primary"]};
        }}
        QPushButton#stop:hover {{
            background-color: {color["error"]};
            color: {color["on_error"]};
        }}
        QPushButton#pause:disabled, QPushButton#stop:disabled {{
            color: {color["on_surface_variant"]};
        }}

        QLabel#panel-title {{
            color: {color["on_surface"]};
            border-bottom: 1px solid {color["outline"]};
            padding: {space["md"]}px 0;
            font-size: 16px;
            font-weight: 600;
        }}
        QLabel#file-list {{
            background-color: {color["surface_variant"]};
            color: {color["on_surface_variant"]};
            border: 2px dashed {color["outline"]};
            border-radius: {radius["md"]}px;
            padding: {space["xl"]}px;
            font-size: {size["body_medium"]}pt;
        }}

        QProgressBar {{
            background-color: {color["secondary"]};
            color: {color["on_surface"]};
            border: 1px solid {color["outline"]};
            border-radius: {radius["md"]}px;
            height: 20px;
            text-align: center;
            font-size: {size["caption"]}pt;
        }}
        QProgressBar::chunk {{
            background-color: {color["primary"]};
            border-radius: {radius["md"] - 1}px;
        }}

        QSplitter::handle {{
            background-color: {color["outline"]};
        }}
        QSplitter::handle:hover {{
            background-color: {color["primary"]};
        }}

        QTreeWidget {{
            background-color: {color["surface"]};
            color: {color["on_surface"]};
            border: 1px solid {color["outline"]};
            border-radius: {radius["md"]}px;
            padding: {space["sm"]}px;
        }}
        QTreeWidget::item {{
            border-radius: {radius["sm"]}px;
            padding: {space["sm"]}px;
        }}
        QTreeWidget::item:hover {{
            background-color: {color["secondary"]};
        }}
        QTreeWidget::item:selected {{
            background-color: {color["primary"]};
            color: {color["on_primary"]};
        }}
        QHeaderView::section {{
            background-color: {color["surface_variant"]};
            color: {color["on_surface"]};
            border: 1px solid {color["outline"]};
            padding: {space["sm"]}px;
            font-weight: 600;
        }}

        QTextEdit {{
            background-color: {color["surface"]};
            color: {color["on_surface"]};
            border: 1px solid {color["outline"]};
            border-radius: {radius["md"]}px;
            padding: {space["md"]}px;
        }}
        QTextEdit:focus {{
            border: 2px solid {color["primary"]};
        }}

        QScrollBar {{
            background-color: {color["secondary"]};
            border: none;
        }}
        QScrollBar:vertical {{
            width: 14px;
        }}
        QScrollBar:horizontal {{
            height: 14px;
        }}
        QScrollBar::handle {{
            background-color: {color["outline"]};
            border-radius: 7px;
        }}
        QScrollBar::handle:vertical {{
            min-height: 20px;
        }}
        QScrollBar::handle:horizontal {{
            min-width: 20px;
        }}
        QScrollBar::handle:hover {{
            background-color: {color["primary"]};
        }}
        QScrollBar::add-line, QScrollBar::sub-line {{
            width: 0;
            height: 0;
        }}
        QScrollBar::add-page, QScrollBar::sub-page {{
            background: none;
        }}

        QStatusBar {{
            background-color: {color["surface"]};
            color: {color["on_surface"]};
            border-top: 1px solid {color["outline"]};
            padding: {space["sm"]}px;
        }}
        QStatusBar::item {{
            border: none;
        }}
        QStatusBar, QStatusBar QLabel {{
            font-size: {size["caption"]}pt;
        }}
        QStatusBar QLabel {{
            color: {color["on_surface_variant"]};
        }}

        QWidget#tour-card {{
            background-color: {tour["surface_variant"]};
            border: 1px solid {tour["outline"]};
            border-radius: {radius["lg"]}px;
        }}
        QLabel#tour-title {{
            color: {tour["on_surface"]};
            margin-bottom: {space["md"]}px;
        }}
        QLabel#tour-text {{
            color: {tour["on_surface_variant"]};
            margin-bottom: {space["lg"]}px;
        }}
        QPushButton#tour-skip {{
            background-color: transparent;
            color: {tour["on_surface_variant"]};
        }}
        QPushButton#tour-skip:hover {{
            background-color: {tour["secondary"]};
            color: {tour["on_surface"]};
        }}
        QPushButton#tour-next {{
            background-color: {tour["primary"]};
            color: {tour["on_primary"]};
        }}
        QPushButton#tour-next:hover {{
            background-color: {tour["primary_hover"]};
            color: {tour["on_primary_hover"]};
        }}
        QPushButton#tour-next:pressed {{
            background-color: {tour["primary_pressed"]};
        }}
    """


class ThemeManager(QObject):
    """Gives the application the look of the system or the one that the user chooses."""

    changed = Signal(str)  # the new one, "light" or "dark"

    def __init__(self, choice: str = "auto", parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.choice = "auto"
        self._theme: str | None = None
        self._system = QGuiApplication.styleHints()
        self._system.colorSchemeChanged.connect(self._follow_system)
        # The styles of Windows draw some parts without asking the palette
        QApplication.setStyle("Fusion")
        self.choose(choice)

    def choose(self, choice: str) -> None:
        """Take "light" or "dark". With anything else, do as the system does."""
        if choice in SCHEMES:
            self.choice = choice
            # For what Qt leaves to the system, such as the title bar
            self._system.setColorScheme(SCHEMES[choice])
            self._wear(choice)
        else:
            self.choice = "auto"
            self._system.unsetColorScheme()
            self._follow_system(self._system.colorScheme())

    def _follow_system(self, scheme: Qt.ColorScheme) -> None:
        if self.choice == "auto":
            self._wear("dark" if scheme == Qt.ColorScheme.Dark else "light")

    def _wear(self, theme: str) -> None:
        if theme == self._theme:
            return
        self._theme = theme
        QApplication.setPalette(make_palette(theme))
        cast(QApplication, QApplication.instance()).setStyleSheet(
            make_stylesheet(theme)
        )
        self.changed.emit(theme)
