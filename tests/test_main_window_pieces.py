"""The window with a fake pipeline, which says what each test wants, when it wants."""

from collections.abc import Iterator
from dataclasses import replace
from typing import Any, cast

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFileDialog,
    QLabel,
    QMenu,
    QMenuBar,
    QMessageBox,
    QToolBar,
    QWidget,
)
from pytestqt.qtbot import QtBot

from transcriptor.audio.player import AudioPlayer
from transcriptor.pipeline.streaming import ProcessingStage
from transcriptor.ui import main_window
from transcriptor.ui.editor import Segment, TranscriptionEditor
from transcriptor.ui.main_window import MainWindow
from transcriptor.ui.waveform_widget import WaveformWidget
from transcriptor.ui.windows_effects import WindowsFluentEffects
from transcriptor.utils.config import AppSettings, ConfigManager

from .fakes.pipeline import FakePipeline, NewStage, Sentences
from .test_theme import (
    DARK,
    LIGHT,
    delete_closed_windows,
    is_dark,
    system_turns,
)

ANA, LESSON = "/media/ana.mp4", "/media/lesson.wav"


class QuietPlayer(AudioPlayer):
    """A player that writes down what it is asked for, and makes no sound."""

    def __init__(self) -> None:
        super().__init__()
        self.asked: list[str] = []

    def load(self, file_path: str) -> None:
        self.asked.append(f"load {file_path}")

    def play(self) -> None:
        self.asked.append("play")

    def pause(self) -> None:
        self.asked.append("pause")

    def stop(self) -> None:
        self.asked.append("stop")

    def seek(self, position_ms: int) -> None:
        self.asked.append(f"seek {position_ms}")


@pytest.fixture(autouse=True)
def no_other_window(qapp: QApplication) -> None:
    """The windows of other tests would also follow the theme."""
    delete_closed_windows()


@pytest.fixture
def pipeline() -> FakePipeline:
    return FakePipeline()


@pytest.fixture
def player(qapp: QApplication) -> QuietPlayer:
    return QuietPlayer()


@pytest.fixture
def loads(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Write down every text that the editor loads and every sound that is drawn."""
    written: list[str] = []
    load_transcription = TranscriptionEditor.load_transcription

    def load_text(editor: TranscriptionEditor, segments: list[Segment]) -> None:
        if segments:
            written.append(" ".join(segment.text for segment in segments))
        load_transcription(editor, segments)

    def load_audio(_waveform: WaveformWidget, file_path: str) -> None:
        written.append(file_path)

    monkeypatch.setattr(TranscriptionEditor, "load_transcription", load_text)
    monkeypatch.setattr(WaveformWidget, "load_audio", load_audio)
    return written


@pytest.fixture
def config() -> ConfigManager:
    """The settings of someone who has already seen the guided tour."""
    config = ConfigManager()
    config.settings.show_guided_tours = False
    return config


@pytest.fixture
def quiet_window(
    qtbot: QtBot,
    config: ConfigManager,
    pipeline: FakePipeline,
    player: QuietPlayer,
    loads: list[str],
) -> MainWindow:
    window = MainWindow(config, pipeline, player)
    qtbot.addWidget(window)
    return window


def says(*words: str) -> Sentences:
    """One sentence, as the pipeline gives it, with a second for each word."""
    times = [
        {"word": word, "start": float(start), "end": start + 1.0}
        for start, word in enumerate(words)
    ]
    end = float(len(words))
    return [{"start": 0.0, "end": end, "text": " ".join(words), "words": times}]


def text_of(window: MainWindow) -> str:
    return window.transcription_editor.get_transcription_text().strip()


def picture_of(widget: QWidget) -> QImage:
    return widget.grab().toImage()


def status_of(window: MainWindow) -> str:
    """Read the whole status bar."""
    bar = window.statusBar()
    labels = [each.text() for each in bar.findChildren(QLabel) if not each.isHidden()]
    return " | ".join([bar.currentMessage(), *labels])


def entries(menu: QMenuBar | QMenu) -> Iterator[QAction]:
    """Find every entry of a menu and of the ones inside it."""
    for action in menu.actions():
        inside = cast(QMenu | None, action.menu())
        if inside:
            yield from entries(inside)
        elif not action.isSeparator():
            yield action


def entry(window: MainWindow, text: str) -> QAction:
    """Find an entry of the menus by what it says."""
    named = {each.text().replace("&", ""): each for each in entries(window.menuBar())}
    return named[text]


# One result for one file


def test_a_job_that_ends_is_loaded_once(
    quiet_window: MainWindow,
    pipeline: FakePipeline,
    player: QuietPlayer,
    loads: list[str],
) -> None:
    quiet_window.project_area.file_added.emit(ANA)
    pipeline.finish(ANA, says("I", "am", "Ana."), "ana.wav")

    assert text_of(quiet_window) == "I am Ana."
    assert loads == ["ana.wav", "I am Ana."]
    assert player.asked.count("load ana.wav") == 1
    assert quiet_window.process_panel.progress.value() == 100


def test_the_result_of_another_file_waits_in_the_pipeline(
    quiet_window: MainWindow, pipeline: FakePipeline, loads: list[str]
) -> None:
    quiet_window.project_area.file_added.emit(ANA)
    quiet_window.project_area.file_added.emit(LESSON)
    before = picture_of(quiet_window.splitter)

    pipeline.tell(ANA, ProcessingStage.TRANSCRIPTION, overall=0.5)
    pipeline.finish(ANA, says("I", "am", "Ana."), "ana.wav")

    assert picture_of(quiet_window.splitter) == before
    assert loads == []
    assert "ana.mp4 is ready" in status_of(quiet_window)
    assert quiet_window.windowTitle().startswith("lesson.wav")

    # The notices of the file that is being seen do not hide that one
    pipeline.finish(LESSON, says("Good", "morning."), "lesson.wav")
    assert text_of(quiet_window) == "Good morning."
    assert "ana.mp4 is ready" in status_of(quiet_window)

    quiet_window.project_area.file_added.emit(ANA)
    assert text_of(quiet_window) == "I am Ana."
    # What was saved is seen at once, and its sound when the pipeline has it ready
    assert loads == ["lesson.wav", "Good morning.", "I am Ana.", "ana.wav"]
    assert quiet_window.windowTitle().startswith("ana.mp4")
    assert "is ready" not in status_of(quiet_window)


def test_exports_the_text_that_is_seen_under_its_own_name(
    quiet_window: MainWindow, pipeline: FakePipeline, monkeypatch: pytest.MonkeyPatch
) -> None:
    proposed: list[str] = []
    warned: list[str] = []

    def save(_parent: Any, _title: str, name: str, names: str) -> tuple[str, str]:
        proposed.append(name)
        return "", names

    def warn(_parent: Any, _title: str, text: str) -> None:
        warned.append(text)

    monkeypatch.setattr(QFileDialog, "getSaveFileName", save)
    monkeypatch.setattr(QMessageBox, "warning", warn)

    entry(quiet_window, "Export as SRT...").trigger()
    quiet_window.project_area.file_added.emit(ANA)
    pipeline.finish(ANA, says("I", "am", "Ana."))
    entry(quiet_window, "Export as SRT...").trigger()
    entry(quiet_window, "Export as VTT...").trigger()
    # While the next file is on its way, there is nothing that could take its name
    quiet_window.project_area.file_added.emit(LESSON)
    entry(quiet_window, "Export as SRT...").trigger()

    assert proposed == ["ana.srt", "ana.vtt"]
    assert warned == ["There is no transcription to export."] * 2


def test_what_a_result_does_not_say_is_not_made_up(
    quiet_window: MainWindow, pipeline: FakePipeline
) -> None:
    quiet_window.project_area.file_added.emit(ANA)
    pipeline.finish(ANA, says("In", "2014"))

    editor = quiet_window.transcription_editor
    words = [word for segment in editor.segments for word in segment.words]
    assert [(word.confidence, word.speaker) for word in words] == [(None, None)] * 2
    everywhere = Qt.MatchFlag.MatchContains | Qt.MatchFlag.MatchRecursive
    assert editor.segments_tree.findItems("UNKNOWN", everywhere, 3) == []


@pytest.mark.parametrize("nothing", [[], None])
def test_a_result_without_sentences_leaves_the_editor_empty(
    quiet_window: MainWindow, pipeline: FakePipeline, nothing: Any
) -> None:
    quiet_window.project_area.file_added.emit(ANA)
    pipeline.tell(
        ANA,
        ProcessingStage.EXPORT,
        "completed",
        result=nothing,
        message="No speech found",
    )

    assert text_of(quiet_window) == ""
    assert "No speech found" in status_of(quiet_window)
    assert quiet_window.process_panel.progress.value() == 100


def test_a_file_that_fails_says_why(
    quiet_window: MainWindow, pipeline: FakePipeline
) -> None:
    quiet_window.project_area.file_added.emit(ANA)
    quiet_window.project_area.file_added.emit(LESSON)
    pipeline.tell(LESSON, ProcessingStage.TRANSCRIPTION, overall=0.6)

    pipeline.fail(ANA, "The file has no audio")
    assert "ana.mp4: The file has no audio" in status_of(quiet_window)
    assert quiet_window.process_panel.progress.value() == 60

    pipeline.fail(LESSON, "The disk is full")
    assert "The disk is full" in status_of(quiet_window)
    assert quiet_window.process_panel.progress.value() == 60


def test_coming_back_to_a_file_that_goes_on_shows_what_there_is_of_it(
    quiet_window: MainWindow, pipeline: FakePipeline, loads: list[str]
) -> None:
    quiet_window.project_area.file_added.emit(ANA)
    quiet_window.project_area.file_added.emit(LESSON)
    pipeline.tell(
        ANA, ProcessingStage.EXTRACT_AUDIO, "completed", result="ana.wav", overall=0.1
    )
    pipeline.tell(ANA, ProcessingStage.TRANSCRIPTION, overall=0.3)
    assert loads == []

    quiet_window.project_area.file_added.emit(ANA)

    assert pipeline.added == [ANA, LESSON]
    assert loads == ["ana.wav"]
    assert quiet_window.process_panel.progress.value() == 30
    assert "Transcription: running" in status_of(quiet_window)


def test_adding_the_same_file_while_it_is_being_worked_on_changes_nothing(
    quiet_window: MainWindow, pipeline: FakePipeline, loads: list[str]
) -> None:
    quiet_window.project_area.file_added.emit(ANA)
    pipeline.tell(
        ANA, ProcessingStage.EXTRACT_AUDIO, "completed", result="ana.wav", overall=0.1
    )

    quiet_window.project_area.file_added.emit(ANA)

    assert pipeline.added == [ANA]
    assert loads == ["ana.wav"]
    assert not quiet_window.process_panel.waveform.isHidden()
    assert quiet_window.process_panel.progress.value() == 10


def test_no_notice_takes_the_bar_back(
    quiet_window: MainWindow, pipeline: FakePipeline
) -> None:
    quiet_window.project_area.file_added.emit(ANA)
    bar = quiet_window.process_panel.progress
    values: list[int] = []

    stages = [stage for stage in ProcessingStage if stage != ProcessingStage.EXPORT]
    stages += [cast(ProcessingStage, NewStage.POLISH), ProcessingStage.EXPORT]
    for step, stage in enumerate(stages):
        for status in ("pending", "running", "paused", "completed"):
            for overall in (step / len(stages), None, 0.0):
                pipeline.tell(ANA, stage, status, overall=overall)
                values.append(bar.value())

    assert values == sorted(values)
    assert values[-1] == 100


# The sound


def test_the_sound_moves_the_line_and_the_word(
    quiet_window: MainWindow,
    pipeline: FakePipeline,
    player: QuietPlayer,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    line: list[float] = []
    waveform, editor = (
        quiet_window.process_panel.waveform,
        quiet_window.transcription_editor,
    )
    monkeypatch.setattr(waveform, "set_cursor_position", line.append)
    quiet_window.project_area.file_added.emit(ANA)

    # The sound arrives long before the text
    player.position_changed.emit(500)
    pipeline.finish(ANA, says("I", "am", "Ana."))
    player.position_changed.emit(1500)

    assert line == [0.5, 1.5]
    assert editor.current_highlighted_word is not None
    assert editor.current_highlighted_word.text == "am"


def test_the_buttons_and_the_drawing_command_the_sound(
    quiet_window: MainWindow, pipeline: FakePipeline, player: QuietPlayer
) -> None:
    quiet_window.project_area.file_added.emit(ANA)
    pipeline.finish(ANA, says("I", "am", "Ana."))
    player.asked.clear()

    panel = quiet_window.process_panel
    for button in (panel.play_btn, panel.pause_btn, panel.stop_btn):
        QTest.mouseClick(button, Qt.MouseButton.LeftButton)
    panel.waveform.position_clicked.emit(1.5)

    assert player.asked == ["play", "pause", "stop", "seek 1500"]


def test_another_file_silences_the_one_before(
    quiet_window: MainWindow, pipeline: FakePipeline, player: QuietPlayer
) -> None:
    quiet_window.project_area.file_added.emit(ANA)
    pipeline.finish(ANA, says("I", "am", "Ana."))
    player.asked.clear()

    quiet_window.project_area.file_added.emit(LESSON)

    assert player.asked == ["stop"]
    assert not quiet_window.process_panel.play_btn.isEnabled()


# The menus


def test_no_menu_is_empty(quiet_window: MainWindow) -> None:
    menus = [cast(QMenu, each.menu()) for each in quiet_window.menuBar().actions()]

    assert [menu.title() for menu in menus] == ["&File", "&Edit", "&View", "&Help"]
    assert all(list(entries(menu)) for menu in menus)


def test_keeps_the_shortcuts(quiet_window: MainWindow) -> None:
    shortcuts = {
        each.text().replace("&", ""): each.shortcut().toString()
        for each in entries(quiet_window.menuBar())
        if each.shortcut().toString()
    }

    assert shortcuts == {"Import Audio/Video...": "Ctrl+I", "Exit": "Ctrl+Q"}


def test_every_way_of_importing_opens_the_same_dialog(
    quiet_window: MainWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    opened: list[tuple[Any, ...]] = []

    def choose(*what: Any) -> tuple[str, str]:
        opened.append(what)
        return ANA, ""

    monkeypatch.setattr(QFileDialog, "getOpenFileName", choose)
    toolbar = quiet_window.findChild(QToolBar)
    assert toolbar is not None

    QTest.mouseClick(quiet_window.project_area.add_file_btn, Qt.MouseButton.LeftButton)
    entry(quiet_window, "Import Audio/Video...").trigger()
    toolbar.actions()[0].trigger()

    assert len(opened) == 3
    assert opened[0] == opened[1] == opened[2]
    assert quiet_window.windowTitle().startswith("ana.mp4")


def test_the_title_says_which_file_is_seen(
    qtlog: Any, quiet_window: MainWindow
) -> None:
    def seen() -> str:
        """Read the title as it is seen, where Qt puts the mark of what is not saved."""
        handle = quiet_window.windowHandle()
        assert handle is not None
        return handle.title()

    quiet_window.show()
    assert seen() == "Transcriptor"

    quiet_window.project_area.file_added.emit(ANA)
    assert seen() == "ana.mp4 - Transcriptor"

    quiet_window.setWindowModified(True)
    assert seen() == "ana.mp4* - Transcriptor"

    # What Qt replaces can also be part of a name
    quiet_window.project_area.file_added.emit("/media/take[*]2.wav")
    quiet_window.setWindowModified(False)
    assert seen() == "take[*]2.wav - Transcriptor"
    assert not [each for each in qtlog.records if "placeholder" in each.message]


def test_help_says_what_the_program_is(
    quiet_window: MainWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    shown: list[str] = []

    def about(_parent: Any, title: str, text: str) -> None:
        shown.extend([title, text])

    monkeypatch.setattr(QMessageBox, "about", about)
    entry(quiet_window, "About").trigger()

    assert shown[0] == "About Transcriptor"
    assert shown[1].startswith("Transcriptor\n")


def test_each_part_of_the_window_can_be_asked_about(quiet_window: MainWindow) -> None:
    editor, panel = quiet_window.transcription_editor, quiet_window.process_panel
    parts = [
        quiet_window.project_area.add_file_btn,
        panel.waveform,
        panel.progress,
        editor.segments_tree,
        editor.text_editor,
    ]

    assert all(part.whatsThis() for part in parts)


# The settings and the theme


class AcceptedDialog:
    """A settings dialog where someone has changed two things and accepted."""

    def __init__(self, settings: AppSettings, _parent: QWidget) -> None:
        self._settings = replace(settings, theme="dark", model_size="small")

    def exec(self) -> int:
        return QDialog.DialogCode.Accepted.value

    def get_settings(self) -> AppSettings:
        return self._settings


class RejectedDialog(AcceptedDialog):
    def exec(self) -> int:
        return QDialog.DialogCode.Rejected.value


def test_accepting_the_settings_keeps_the_queue(
    qapp: QApplication,
    quiet_window: MainWindow,
    pipeline: FakePipeline,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def never(**_settings: Any) -> None:
        pytest.fail("The window has made another pipeline")

    monkeypatch.setattr(main_window, "StreamingPipeline", never)
    monkeypatch.setattr(main_window, "SettingsDialog", AcceptedDialog)
    quiet_window.project_area.file_added.emit(ANA)
    quiet_window.project_area.file_added.emit(LESSON)

    entry(quiet_window, "Settings...").trigger()

    assert quiet_window.pipeline is pipeline
    assert pipeline.working
    assert pipeline.settings is not None
    assert pipeline.settings.model_size == "small"
    assert is_dark(qapp)
    assert entry(quiet_window, "Dark theme").isChecked()
    assert ConfigManager().settings.theme == "dark"
    assert ConfigManager().settings.model_size == "small"

    pipeline.finish(ANA, says("I", "am", "Ana."))
    pipeline.finish(LESSON, says("Good", "morning."))
    assert "ana.mp4 is ready" in status_of(quiet_window)
    assert text_of(quiet_window) == "Good morning."


def test_cancelling_the_settings_changes_nothing(
    qapp: QApplication,
    quiet_window: MainWindow,
    pipeline: FakePipeline,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(main_window, "SettingsDialog", RejectedDialog)

    entry(quiet_window, "Settings...").trigger()

    assert pipeline.settings is None
    assert not is_dark(qapp)
    assert ConfigManager().settings.model_size == AppSettings().model_size


def test_says_that_the_settings_could_not_be_saved(
    quiet_window: MainWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(_config: ConfigManager) -> bool:
        return False

    monkeypatch.setattr(ConfigManager, "save_settings", fail)

    entry(quiet_window, "Dark theme").trigger()

    assert "could not be saved" in status_of(quiet_window)


def test_the_theme_chosen_in_view_is_saved_and_wins_over_the_system(
    qapp: QApplication, quiet_window: MainWindow
) -> None:
    themes = ["Same as the system", "Light theme", "Dark theme"]
    assert [entry(quiet_window, each).isChecked() for each in themes] == [
        True,
        False,
        False,
    ]

    entry(quiet_window, "Dark theme").trigger()
    system_turns(qapp, LIGHT)

    assert is_dark(qapp)
    assert ConfigManager().settings.theme == "dark"
    assert [entry(quiet_window, each).isChecked() for each in themes] == [
        False,
        False,
        True,
    ]


def test_a_change_of_the_system_changes_the_whole_window(
    qapp: QApplication, qtbot: QtBot
) -> None:
    """It ends up like another one that has never been different."""

    def open_window(theme: str) -> MainWindow:
        config = ConfigManager()
        config.settings.theme = theme
        config.settings.show_guided_tours = False
        pipeline = FakePipeline()
        window = MainWindow(config, pipeline)
        qtbot.addWidget(window)
        window.project_area.file_added.emit(ANA)
        sentences = says("sure", "hesitant", "lost")
        for score, word in zip((0.9, 0.7, 0.2), sentences[0]["words"], strict=True):
            word.update(score=score, speaker="SPEAKER_00")
        pipeline.finish(ANA, sentences)
        window.transcription_editor.highlight_word_at_time(1.5)
        return window

    window = open_window("auto")
    system_turns(qapp, LIGHT)
    light = picture_of(window)
    system_turns(qapp, DARK)
    dark = picture_of(window)
    system_turns(qapp, LIGHT)
    light_again = picture_of(window)

    assert light_again == light
    assert dark == picture_of(open_window("dark"))
    assert light == picture_of(open_window("light"))


def test_the_effect_of_windows_is_renewed_with_the_theme(
    qtbot: QtBot, pipeline: FakePipeline, monkeypatch: pytest.MonkeyPatch
) -> None:
    given: list[QWidget] = []
    monkeypatch.setattr(WindowsFluentEffects, "is_supported", lambda: True)
    monkeypatch.setattr(WindowsFluentEffects, "apply_mica_effect", given.append)
    window = MainWindow(pipeline=pipeline)
    qtbot.addWidget(window)
    assert given == [window]

    entry(window, "Dark theme").trigger()

    assert given == [window, window]


# Opening and closing


def test_opening_brings_no_complaint_from_qt(
    qtbot: QtBot, qtlog: Any, pipeline: FakePipeline
) -> None:
    window = MainWindow(pipeline=pipeline)
    qtbot.addWidget(window)
    window.show()
    window.tour_manager.start_tour()
    entry(window, "Dark theme").trigger()

    complaints = [
        record.message
        for record in qtlog.records
        if record.log_type_name not in ("QtDebugMsg", "QtInfoMsg")
        # The plugin that draws without a screen says it of any window
        and "propagateSizeHints" not in record.message
    ]
    assert complaints == []


def test_no_part_brings_its_own_style(quiet_window: MainWindow) -> None:
    """One that did would stay as it is when the theme changes."""
    parts = quiet_window.findChildren(QWidget)

    assert len(parts) > 10
    assert [part for part in parts if part.styleSheet()] == []


def test_closing_stops_the_pipeline(
    quiet_window: MainWindow, pipeline: FakePipeline
) -> None:
    assert pipeline.working

    assert quiet_window.close()

    assert not pipeline.working


def test_the_document_can_keep_the_window_as_it_is(
    quiet_window: MainWindow, pipeline: FakePipeline, monkeypatch: pytest.MonkeyPatch
) -> None:
    quiet_window.project_area.file_added.emit(ANA)
    pipeline.finish(ANA, says("I", "am", "Ana."))
    monkeypatch.setattr(quiet_window.document_actions, "confirm_close", lambda: False)

    assert not quiet_window.close()
    quiet_window.project_area.file_added.emit(LESSON)

    assert pipeline.working
    assert pipeline.added == [ANA]
    assert text_of(quiet_window) == "I am Ana."
    assert quiet_window.windowTitle().startswith("ana.mp4")
