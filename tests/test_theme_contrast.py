"""Every text of the application can be read, in both themes and in every state."""

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from itertools import product
from typing import Any

import numpy as np
import pytest
from numpy.typing import NDArray
from PySide6.QtCore import (
    QBuffer,
    QEvent,
    QPoint,
    QPointF,
    QRect,
    QRectF,
    Qt,
    QTimer,
    QXmlStreamReader,
)
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetricsF,
    QHoverEvent,
    QImage,
    QMouseEvent,
    QPalette,
    QTransform,
)
from PySide6.QtSvg import QSvgGenerator
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QCheckBox,
    QComboBox,
    QFormLayout,
    QGraphicsOpacityEffect,
    QGroupBox,
    QLabel,
    QLineEdit,
    QMenu,
    QSpinBox,
    QSplitter,
    QToolBar,
    QToolTip,
    QWhatsThis,
    QWidget,
)
from pytestqt.qtbot import QtBot

from transcriptor.ui.help import show_about
from transcriptor.ui.main_window import MainWindow
from transcriptor.ui.theme import colors_of
from transcriptor.utils.config import ConfigManager

from .fakes.pipeline import FakePipeline
from .test_theme import delete_closed_windows

type Pixels = NDArray[np.integer[Any]]

# What WCAG 2.2 asks for the text, in its criterion 1.4.3
ENOUGH = 4.5


@dataclass(frozen=True)
class Text:
    """Something written on the screen, with its color and what is behind it."""

    says: str
    where: str
    color: QColor
    background: QColor

    @property
    def contrast(self) -> float:
        """Compare the two colors as WCAG 2.2 does: from 1, the same, to 21."""
        dark, light = sorted(map(luminance, (self.color, self.background)))
        return (light + 0.05) / (dark + 0.05)

    def __str__(self) -> str:
        colors = f"{self.color.name()} on {self.background.name()}"
        return f"{self.says!r} in {self.where}: {colors}, {self.contrast:.2f}:1"


def luminance(color: QColor) -> float:
    """Tell how bright a color looks, from 0 to 1."""
    red, green, blue = (
        part / 12.92 if part <= 0.04045 else ((part + 0.055) / 1.055) ** 2.4
        for part in (color.redF(), color.greenF(), color.blueF())
    )
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def written_on(window: QWidget, parts: Iterable[QWidget] | None = None) -> list[Text]:
    """Find all that a window, or only some of its parts, has written on it.

    The color of the letters comes from an SVG, where it is exact: in an image, their
    edges are mixed with the background. What is behind them does come from the image.
    """
    image = window.grab().toImage().convertToFormat(QImage.Format.Format_RGB32)
    texts: list[Text] = []
    for widget in parts or [window, *window.findChildren(QWidget)]:
        # A menu that opens from another one is a window apart
        if not widget.isVisible() or widget.window() != window.window():
            continue
        drawing = QBuffer()
        svg = QSvgGenerator()
        svg.setOutputDevice(drawing)
        svg.setViewBox(widget.rect())
        svg.setResolution(widget.logicalDpiX())
        # Without its children, whose turn will come. By its full name, because the
        # graphics views have another function called the same
        QWidget.render(widget, svg, renderFlags=QWidget.RenderFlag(0))

        place = QTransform()
        reader = QXmlStreamReader(drawing.data().toStdString())
        while not reader.atEnd():
            reader.readNext()
            attributes = reader.attributes()
            if not reader.isStartElement():
                continue
            if attributes.hasAttribute("transform"):
                matrix = str(attributes.value("transform"))
                numbers = matrix.removeprefix("matrix(").removesuffix(")").split(",")
                place = QTransform(*map(float, numbers))
            if reader.name() != "text":
                continue
            font = QFont(str(attributes.value("font-family")))
            font.setPixelSize(round(float(attributes.value("font-size"))))
            start = QPointF(float(attributes.value("x")), float(attributes.value("y")))
            color = QColor(str(attributes.value("fill")))
            opacity = float(attributes.value("fill-opacity"))
            says = reader.readElementText()

            box = QFontMetricsF(font).boundingRect(says).translated(start)
            seen = place.mapRect(box).toAlignedRect().adjusted(-2, -2, 2, 2)
            seen &= widget.visibleRegion().boundingRect()
            if says.strip() and not seen.isEmpty():
                seen.translate(widget.mapTo(window, seen.topLeft()) - seen.topLeft())
                where = widget.objectName() or type(widget).__name__
                behind = main_color(image, seen)
                color = mix(color, behind, opacity)
                texts.append(Text(says, where, color, behind))
    return texts


def main_color(image: QImage, area: QRect) -> QColor:
    """Tell which color fills most of an area: behind a text, the background."""
    ratio = image.devicePixelRatio()
    pixels = QRectF(QPointF(area.topLeft()) * ratio, area.size() * ratio).toRect()
    # Beyond the edges, Qt gives black
    assert image.rect().contains(pixels)
    colors, times = colors_in(image.copy(pixels))
    return QColor.fromRgb(int(colors[times.argmax()]))


def colors_in(image: QImage) -> tuple[Pixels, Pixels]:
    """Count how many times each color is in an image."""
    pixels = np.frombuffer(image.constBits(), np.uint32)
    return np.unique(pixels, return_counts=True)


def mix(color: QColor, behind: QColor, opacity: float) -> QColor:
    """Give the color that is seen when another one shows through."""
    front, back = (np.array(each.getRgbF()) for each in (color, behind))
    red, green, blue, _ = front * opacity + back * (1 - opacity)
    return QColor.fromRgbF(red, green, blue)


def hard_to_read(texts: list[Text]) -> list[str]:
    return sorted({str(text) for text in texts if text.contrast < ENOUGH})


def test_measures_what_is_written(qtbot: QtBot) -> None:
    """The tool itself: a gray that passes by a hair and others that do not."""
    window = QWidget()
    qtbot.addWidget(window)
    window.resize(300, 150)
    window.setAutoFillBackground(True)
    window.setPalette(QPalette(QColor("white"), QColor("white")))
    # The last one is black, and half of the white behind shows through
    colors = {"nearly": "#ff767676", "not quite": "#ff777777", "faint": "#80000000"}
    for top, (name, color) in enumerate(colors.items()):
        label = QLabel(name, window)
        palette = label.palette()
        palette.setColor(QPalette.ColorRole.WindowText, QColor(color))
        label.setPalette(palette)
        label.setGeometry(0, 50 * top, 300, 50)
    window.show()

    texts = written_on(window)

    assert [text.says for text in texts] == ["nearly", "not quite", "faint"]
    assert [text.background.name() for text in texts] == ["#ffffff"] * 3
    contrasts = [text.contrast for text in texts]
    assert contrasts == pytest.approx([4.54, 4.48, 3.98], abs=0.05)
    assert len(hard_to_read(texts)) == 2


# How sure the engine is of a word, and who says it
SCORES = (None, 0.9, 0.7, 0.2)
SPEAKERS = (None, "SPEAKER_00", "SPEAKER_01", "SPEAKER_02", "SPEAKER_03")


@pytest.fixture(params=["light", "dark"])
def full_window(qtbot: QtBot, request: pytest.FixtureRequest) -> MainWindow:
    """The window in each theme, with something written in every part of it."""
    delete_closed_windows()
    config = ConfigManager()
    config.settings.theme = request.param
    config.settings.show_guided_tours = False
    pipeline = FakePipeline()
    window = MainWindow(config, pipeline)
    qtbot.addWidget(window)

    words: list[dict[str, object]] = []
    for number, (score, speaker) in enumerate(product(SCORES, SPEAKERS)):
        word: dict[str, object] = {"word": f"word{number}", "start": number * 1.0}
        word["end"] = number + 1.0
        if score is not None:
            word["score"] = score
        if speaker:
            word["speaker"] = speaker
        words.append(word)
    window.project_area.file_added.emit("/media/lesson.wav")
    window.project_area.file_added.emit("/media/ana.mp4")
    pipeline.finish("/media/lesson.wav", [])
    pipeline.finish(
        "/media/ana.mp4",
        [{"start": 0.0, "end": 20.0, "text": "The sentence", "words": words}],
    )

    toolbar = window.findChild(QToolBar)
    tree = window.transcription_editor.segments_tree
    beside = tree.parentWidget()
    assert toolbar
    assert isinstance(beside, QSplitter)
    # Windows has an icon for this button, and then its text is not written
    toolbar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
    # Room for the whole tree. Windows does not let a window be larger than the screen,
    # unless it cannot have any other size
    window.setFixedSize(2000, 1400)
    beside.setSizes([3, 1])
    window.show()
    tree.expandAll()
    for column in range(tree.columnCount()):
        tree.resizeColumnToContents(column)
    return window


def said_in(texts: list[Text]) -> str:
    """Join what has been found. The letter of a shortcut is written on its own."""
    return "".join(text.says for text in texts)


def test_the_window(full_window: MainWindow) -> None:
    texts = written_on(full_window)

    # So that a part that is no longer looked at does not go unnoticed
    said = said_in(texts)
    expected = [
        *("File", "Edit", "View", "Help", "Import", "Project Files", "ana.mp4"),
        *("Add Audio/Video File", "Audio Processing", "100%", "Play", "Pause", "Stop"),
        *("Segment", "Start", "End", "Speaker", "The sentence", "SPEAKER_03", "19.00"),
        *("Transcription loaded", "lesson.wav is ready. Add it again to open it."),
    ]
    assert [each for each in expected if each not in said] == []
    words = written_on(
        full_window, [full_window.transcription_editor.text_editor.viewport()]
    )
    assert "".join(f"word{number}" for number in range(20)) == "".join(
        said_in(words).split()
    )
    assert hard_to_read(texts) == []


def test_the_word_that_is_playing(full_window: MainWindow) -> None:
    editor = full_window.transcription_editor
    texts: list[Text] = []
    for second in (0, 6, 12, 18):  # words of every kind
        editor.highlight_word_at_time(second + 0.5)
        texts += written_on(full_window, [editor.text_editor.viewport()])

    yellow = colors_of(full_window)["playing"].name()
    playing = [text.says for text in texts if text.background.name() == yellow]
    assert playing == ["word0", "word6", "word12", "word18"]
    assert hard_to_read(texts) == []


def test_what_is_selected_in_the_text(full_window: MainWindow) -> None:
    """Qt also writes it in its own colors, and hides that. Only the picture tells."""
    text_editor = full_window.transcription_editor.text_editor
    colors = colors_of(full_window)
    doubts = {colors["doubtful"].rgb(), colors["very_doubtful"].rgb()}

    def seen() -> set[int]:
        picture = text_editor.viewport().grab().toImage()
        found, _ = colors_in(picture.convertToFormat(QImage.Format.Format_RGB32))
        return {int(color) for color in found}

    assert doubts <= seen()
    text_editor.selectAll()
    now = seen()

    assert not doubts & now
    selected = Text("all", "the editor", colors["on_primary"], colors["primary"])
    assert {selected.color.rgb(), selected.background.rgb()} <= now
    assert hard_to_read([selected]) == []


def test_the_rows_of_the_tree(full_window: MainWindow) -> None:
    tree = full_window.transcription_editor.segments_tree
    sentence = tree.topLevelItem(0)
    word = sentence.child(0) if sentence else None
    assert sentence
    assert word
    tree.setCurrentItem(sentence)
    place = QPointF(tree.visualItemRect(word).center())
    hover = QHoverEvent(QEvent.Type.HoverMove, place, place, place)
    QApplication.sendEvent(tree.viewport(), hover)

    texts = written_on(full_window, [tree.viewport()])

    behind = {text.says: text.background.name() for text in texts}
    colors = colors_of(full_window)
    assert behind["The sentence"] == colors["primary"].name()
    assert behind["word0"] == colors["secondary"].name()
    assert behind["word1"] == colors["surface"].name()
    assert hard_to_read(texts) == []


def put_mouse_on(button: QAbstractButton) -> None:
    """Do what Qt does when the mouse gets to a button, and leave the real one alone."""
    button.setAttribute(Qt.WidgetAttribute.WA_UnderMouse)
    place, none = QPointF(button.rect().center()), Qt.MouseButton.NoButton
    keys = Qt.KeyboardModifier.NoModifier
    move = QMouseEvent(
        QEvent.Type.MouseMove, place, button.mapToGlobal(place), none, none, keys
    )
    QApplication.sendEvent(button, move)


def test_every_button_in_every_state(full_window: MainWindow) -> None:
    buttons = [
        button
        for button in full_window.findChildren(QAbstractButton)
        if button.isVisible()
    ]
    backgrounds: dict[str, set[str]] = {}
    texts: list[Text] = []

    def look() -> None:
        found = written_on(full_window, buttons)
        texts.extend(found)
        for text in found:
            backgrounds.setdefault(text.says, set()).add(text.background.name())

    look()
    for button in buttons:
        put_mouse_on(button)
    look()
    for button in buttons:
        button.setDown(True)
    look()
    for button in buttons:
        button.setDown(False)
        button.setEnabled(False)
    look()

    # If the states were not drawn, this would have looked four times at the same
    assert len(backgrounds["Add Audio/Video File"]) == 4
    assert len(backgrounds["Import"]) == 3  # it has no background of its own
    assert hard_to_read(texts) == []


def test_the_menus(full_window: MainWindow) -> None:
    texts: list[Text] = []

    def look(menu: QMenu) -> None:
        menu.popup(QPoint(0, 0))
        texts.extend(written_on(menu))
        for action in menu.actions():
            menu.setActiveAction(action)
            texts.extend(written_on(menu))
        menu.close()

    bar = full_window.menuBar()
    for title in bar.actions():
        bar.setActiveAction(title)  # this opens its menu
        texts += written_on(full_window, [bar])
    for menu in bar.findChildren(QMenu):
        look(menu)
    # This one brings entries that cannot be chosen
    look(full_window.transcription_editor.text_editor.createStandardContextMenu())

    said = said_in(texts)
    expected = [
        *("Import Audio/Video...", "Ctrl+I", "Export as SRT...", "Settings..."),
        *("Dark theme", "About", "Undo", "Select All"),
    ]
    assert [each for each in expected if each not in said] == []
    assert hard_to_read(texts) == []


def bubble(kind: str) -> QWidget:
    """Find the bubble that is open."""
    [bubble] = [
        widget
        for widget in QApplication.topLevelWidgets()
        if widget.metaObject().className() == kind and widget.isVisible()
    ]
    return bubble


@pytest.mark.parametrize(
    ("kind", "say", "hide"),
    [
        ("QTipLabel", QToolTip.showText, QToolTip.hideText),
        ("QWhatsThat", QWhatsThis.showText, QWhatsThis.hideText),
    ],
)
def test_the_bubbles(
    full_window: MainWindow,
    kind: str,
    say: Callable[[QPoint, str, QWidget], None],
    hide: Callable[[], None],
) -> None:
    say(QPoint(100, 100), "What this is for", full_window.project_area.add_file_btn)
    texts = written_on(bubble(kind))
    hide()

    assert [text.says for text in texts] == ["What this is for"]
    assert hard_to_read(texts) == []


def test_the_dialogs(full_window: MainWindow) -> None:
    texts: list[Text] = []

    def look() -> None:
        dialog = QApplication.activeModalWidget()
        assert dialog
        try:
            texts.extend(written_on(dialog))
        finally:
            dialog.close()

    QTimer.singleShot(0, look)
    show_about(full_window, "Transcriptor")

    assert "Transcriptor" in {text.says for text in texts}
    assert hard_to_read(texts) == []


def test_the_fields_of_a_form(full_window: MainWindow) -> None:
    """The stylesheet says nothing about them, so their colors are of the palette."""
    form = QGroupBox("A group", full_window)
    layout = QFormLayout(form)
    token, empty = QLineEdit("some text"), QLineEdit()
    empty.setPlaceholderText("Nothing yet")
    model, size = QComboBox(), QSpinBox()
    model.addItems(["small", "medium"])
    size.setValue(42)
    fields = [token, empty, model, size, QCheckBox("Yes or no")]
    for field in fields:
        layout.addRow("Name", field)
    form.resize(400, 400)
    form.show()

    texts = written_on(form)
    for field in fields:
        field.setEnabled(False)
    texts += written_on(form)

    said = {text.says for text in texts}
    assert {"A group", "Name", "some text", "Nothing yet", "small", "42"} <= said
    assert "Yes or no" in said
    assert hard_to_read(texts) == []


def test_the_guided_tour(qtbot: QtBot, full_window: MainWindow) -> None:
    full_window.tour_manager.start_tour()
    card = full_window.findChild(QWidget, "tour-card")
    assert card
    effect = card.graphicsEffect()
    assert isinstance(effect, QGraphicsOpacityEffect)
    qtbot.waitUntil(lambda: effect.opacity() == 1, timeout=60_000)
    buttons = card.findChildren(QAbstractButton)

    texts = written_on(card)
    for button in buttons:
        put_mouse_on(button)
    texts += written_on(card)
    for button in buttons:
        button.setDown(True)
    texts += written_on(card)

    said = said_in(texts)
    assert [
        each for each in ("Add Files", "Skip Tour", "Next") if each not in said
    ] == []
    assert hard_to_read(texts) == []
