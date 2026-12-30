"""
Fluent Design System for Transcriptor application.
Contains color schemes, typography, and visual elements following Windows 11 Fluent
Design principles.
"""

from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget


class FluentDesignSystem:
    """Fluent Design System implementation for the Transcriptor application."""

    # Windows 11 Fluent Design Colors
    # Based on Microsoft's design guidelines
    COLORS = {
        # Light Theme
        "light": {
            "background": QColor(243, 243, 243),  # #F3F3F3
            "surface": QColor(255, 255, 255),  # #FFFFFF
            "surface_variant": QColor(249, 249, 249),  # #F9F9F9
            "primary": QColor(0, 120, 212),  # #0078D4 (Windows blue)
            "primary_hover": QColor(16, 110, 190),  # #106EBE
            "primary_pressed": QColor(0, 90, 158),  # #005A9E
            "secondary": QColor(240, 240, 240),  # #F0F0F0
            "on_surface": QColor(0, 0, 0),  # #000000
            "on_surface_variant": QColor(96, 96, 96),  # #606060
            "outline": QColor(214, 214, 214),  # #D6D6D6
            "error": QColor(196, 43, 28),  # #C42B1C
            "success": QColor(17, 128, 52),  # #118034
            "warning": QColor(218, 165, 32),  # #DAA520
            # What is written over the colors above
            "on_primary": QColor(255, 255, 255),  # #FFFFFF
            "on_primary_hover": QColor(255, 255, 255),  # #FFFFFF, and when pressed
            "on_error": QColor(255, 255, 255),  # #FFFFFF
            # The words that may be wrong, and what goes behind those of each speaker
            "doubtful": QColor(140, 84, 0),  # #8C5400
            "very_doubtful": QColor(168, 28, 16),  # #A81C10
            "speaker_0": QColor(200, 230, 255),  # #C8E6FF
            "speaker_1": QColor(255, 230, 200),  # #FFE6C8
            "speaker_2": QColor(230, 255, 200),  # #E6FFC8
            "speaker_other": QColor(240, 240, 240),  # #F0F0F0
            "playing": QColor(255, 255, 0),  # #FFFF00
            "on_playing": QColor(0, 0, 0),  # #000000
        },
        # Dark Theme
        "dark": {
            "background": QColor(32, 32, 32),  # #202020
            "surface": QColor(40, 40, 40),  # #282828
            "surface_variant": QColor(45, 45, 45),  # #2D2D2D
            "primary": QColor(0, 120, 212),  # #0078D4 (Windows blue)
            "primary_hover": QColor(30, 140, 220),  # #1E8CD8
            "primary_pressed": QColor(50, 160, 230),  # #32A0E6
            "secondary": QColor(50, 50, 50),  # #323232
            "on_surface": QColor(255, 255, 255),  # #FFFFFF
            "on_surface_variant": QColor(200, 200, 200),  # #C8C8C8
            "outline": QColor(68, 68, 68),  # #444444
            "error": QColor(255, 117, 102),  # #FF7566
            "success": QColor(60, 180, 90),  # #3CB45A
            "warning": QColor(230, 190, 70),  # #E6BE46
            # What is written over the colors above. White cannot be read on the light
            # blues, nor on the red
            "on_primary": QColor(255, 255, 255),  # #FFFFFF
            "on_primary_hover": QColor(0, 0, 0),  # #000000, and when pressed
            "on_error": QColor(0, 0, 0),  # #000000
            # The words that may be wrong, and what goes behind those of each speaker
            "doubtful": QColor(230, 190, 70),  # #E6BE46
            "very_doubtful": QColor(255, 150, 140),  # #FF968C
            "speaker_0": QColor(20, 52, 80),  # #143450
            "speaker_1": QColor(76, 50, 20),  # #4C3214
            "speaker_2": QColor(38, 62, 26),  # #263E1A
            "speaker_other": QColor(60, 60, 60),  # #3C3C3C
            "playing": QColor(255, 255, 0),  # #FFFF00
            "on_playing": QColor(0, 0, 0),  # #000000
        },
    }

    # Typography
    TYPOGRAPHY = {
        "display": QFont("Segoe UI", 28, QFont.Weight.Light),
        "title_large": QFont("Segoe UI", 20, QFont.Weight.DemiBold),
        "title_medium": QFont("Segoe UI", 16, QFont.Weight.DemiBold),
        "title_small": QFont("Segoe UI", 14, QFont.Weight.DemiBold),
        "body_large": QFont("Segoe UI", 14, QFont.Weight.Normal),
        "body_medium": QFont("Segoe UI", 12, QFont.Weight.Normal),
        "body_small": QFont("Segoe UI", 10, QFont.Weight.Normal),
        "caption": QFont("Segoe UI", 10, QFont.Weight.Normal),
        "button": QFont("Segoe UI", 14, QFont.Weight.DemiBold),
    }

    # Spacing scale (in pixels)
    SPACING = {"xs": 4, "sm": 8, "md": 12, "lg": 16, "xl": 24, "xxl": 32, "xxxl": 48}

    # Border radius
    BORDER_RADIUS = {"sm": 4, "md": 8, "lg": 12, "xl": 16, "circle": 999}

    @classmethod
    def get_theme_colors(cls, theme: str = "light"):
        """
        Get color scheme for the specified theme.

        Args:
            theme: Theme name ("light" or "dark")

        Returns:
            Dictionary of colors for the theme
        """
        return cls.COLORS.get(theme, cls.COLORS["light"])

    @classmethod
    def get_font(cls, style: str = "body_medium"):
        """
        Get font for the specified style.

        Args:
            style: Font style name

        Returns:
            QFont object
        """
        return cls.TYPOGRAPHY.get(style, cls.TYPOGRAPHY["body_medium"])

    @classmethod
    def get_spacing(cls, size: str = "md"):
        """
        Get spacing value for the specified size.

        Args:
            size: Spacing size name

        Returns:
            Spacing value in pixels
        """
        return cls.SPACING.get(size, cls.SPACING["md"])

    @classmethod
    def get_border_radius(cls, size: str = "md"):
        """
        Get border radius for the specified size.

        Args:
            size: Border radius size name

        Returns:
            Border radius value in pixels
        """
        return cls.BORDER_RADIUS.get(size, cls.BORDER_RADIUS["md"])


def panel_layout(panel: QWidget, title: str) -> QVBoxLayout:
    """Give a panel of the window its margins and its title."""
    layout = QVBoxLayout(panel)
    margin = FluentDesignSystem.get_spacing("lg")
    layout.setContentsMargins(margin, margin, margin, margin)
    layout.setSpacing(FluentDesignSystem.get_spacing("md"))
    label = QLabel(title)
    label.setObjectName("panel-title")
    layout.addWidget(label)
    return layout
