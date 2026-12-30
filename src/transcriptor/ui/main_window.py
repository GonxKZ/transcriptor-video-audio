"""The main window: it puts the parts of the application together and connects them."""

from dataclasses import replace
from pathlib import Path
from typing import Any, cast

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QAction, QActionGroup, QCloseEvent, QIcon, QResizeEvent
from PySide6.QtWidgets import QLabel, QMainWindow, QSplitter, QToolBar

from ..audio.player import AudioPlayer
from ..pipeline.streaming import ProcessingState, StreamingPipeline
from ..utils.config import AppSettings, ConfigManager
from ..utils.paths import jobs_dir
from .document_actions import DocumentActions
from .editor import TranscriptionEditor
from .fluent_design import FluentDesignSystem
from .help import explain, show_about
from .pipeline_bridge import Pipeline, PipelineBridge, describe
from .process_panel import ProcessPanel
from .project_panel import ProjectArea
from .settings_dialog import SettingsDialog
from .theme import ThemeManager
from .tour import ContextualHelp, TourManager
from .windows_effects import WindowsFluentEffects

NAME = "Transcriptor"
THEMES = {"auto": "Same as the system", "light": "Light theme", "dark": "Dark theme"}


class MainWindow(QMainWindow):
    """Shows one file: its sound, its transcription and how its job is going.

    The last file that was added is the one that is seen. The others go on in the
    pipeline, and what happens to them only reaches the status bar.
    """

    def __init__(
        self,
        config: ConfigManager | None = None,
        pipeline: Pipeline | None = None,
        player: AudioPlayer | None = None,
    ) -> None:
        super().__init__()
        self.config_manager = config or ConfigManager()
        settings = self.config_manager.settings
        self.pipeline: Pipeline = pipeline or StreamingPipeline(
            workspace_dir=str(jobs_dir()), settings=settings
        )
        self.audio_player = player or AudioPlayer()
        self.themes = ThemeManager(settings.theme, self)
        self.bridge = PipelineBridge(self.pipeline, self)
        self.current_file: str | None = None

        self.project_area = ProjectArea()
        self.process_panel = ProcessPanel()
        self.transcription_editor = TranscriptionEditor()
        self.document_actions = DocumentActions(
            self, self.transcription_editor, self.audio_player, self.pipeline
        )
        self.tour_manager = TourManager(self)
        self.contextual_help = ContextualHelp()

        self.setWindowTitle(f"{NAME}[*]")
        self._place_panels()
        self._add_menus()
        self._add_toolbar()
        self._add_status_bar()
        self._connect_parts()
        self._renew_effects()

        explain(
            self.tour_manager,
            self.contextual_help,
            self.project_area,
            self.process_panel,
            self.transcription_editor,
        )
        if settings.show_guided_tours:
            # Given the window, the timer dies with it
            QTimer.singleShot(2000, self, self.tour_manager.start_tour)

        self.pipeline.start_workers()

    def _place_panels(self) -> None:
        """Put the panels side by side, in a window that fits in the screen."""
        screen = self.screen().availableGeometry()
        width = min(int(screen.width() * 0.8), 1400)
        height = min(int(screen.height() * 0.8), 900)
        self.resize(width, height)
        self.move((screen.width() - width) // 2, (screen.height() - height) // 2)

        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setHandleWidth(FluentDesignSystem.get_spacing("md"))
        self.splitter.addWidget(self.project_area)
        self.splitter.addWidget(self.process_panel)
        self.splitter.addWidget(self.transcription_editor)
        self._share_width(width, project=max(200, int(width * 0.2)), process=0.4)
        self.setCentralWidget(self.splitter)

    def _share_width(self, width: int, project: int, process: float) -> None:
        """Give each panel its part of the width. The editor takes what is left."""
        middle = int(width * process)
        self.splitter.setSizes([project, middle, width - project - middle])

    def _add_menus(self) -> None:
        file_menu = self.menuBar().addMenu("&File")
        file_menu.addAction(
            "&Import Audio/Video...", "Ctrl+I", self.project_area.add_file
        )
        self.document_actions.populate(file_menu)
        file_menu.addSeparator()
        file_menu.addAction("E&xit", "Ctrl+Q", self.close)

        edit_menu = self.menuBar().addMenu("&Edit")
        edit_menu.addAction("&Settings...", self.open_settings_dialog)

        view_menu = self.menuBar().addMenu("&View")
        self.theme_choices = QActionGroup(self)
        for theme, text in THEMES.items():
            action = self.theme_choices.addAction(text)
            action.setCheckable(True)
            action.setChecked(theme == self.themes.choice)
            action.setData(theme)
            view_menu.addAction(action)

        help_menu = self.menuBar().addMenu("&Help")
        help_menu.addAction("&About", lambda: show_about(self, NAME))

    def _add_toolbar(self) -> None:
        toolbar = QToolBar("Main Toolbar")
        toolbar.setMovable(False)
        toolbar.setIconSize(QSize(16, 16))
        toolbar.addAction(
            QIcon.fromTheme("document-open"), "Import", self.project_area.add_file
        )
        self.addToolBar(toolbar)

    def _add_status_bar(self) -> None:
        self.status_bar = self.statusBar()
        self.status_bar.showMessage("Ready")
        # What has happened to the files that are not being seen, the last one the last
        self._news: dict[str, str] = {}
        self._last_news = QLabel()
        # The name of a file can look like HTML
        self._last_news.setTextFormat(Qt.TextFormat.PlainText)
        self.status_bar.addPermanentWidget(self._last_news)

    def _connect_parts(self) -> None:
        self.project_area.file_added.connect(self.add_file)
        self.theme_choices.triggered.connect(self._choose_theme)
        self.themes.changed.connect(self._renew_effects)

        self.bridge.progress_updated.connect(self._show_progress)
        self.bridge.audio_ready.connect(self._show_audio)
        self.bridge.processing_finished.connect(self._show_result)
        self.bridge.processing_stopped.connect(self._show_reason)

        panel, player = self.process_panel, self.audio_player
        panel.play_btn.clicked.connect(player.play)
        panel.pause_btn.clicked.connect(player.pause)
        panel.stop_btn.clicked.connect(player.stop)
        panel.waveform.position_clicked.connect(self._move_sound)
        player.position_changed.connect(self._follow_sound)

    # The files

    def add_file(self, file_path: str) -> None:
        """Show a file, and ask the pipeline for its transcription."""
        if file_path == self.current_file and file_path in self.bridge.jobs:
            return
        if self.document_actions.confirm_close():
            self.show_file(file_path)
            self.status_bar.showMessage(
                f"Starting processing for: {Path(file_path).name}"
            )
            self.bridge.start(file_path)

    def show_file(self, file_path: str) -> None:
        """Get ready to show a file. Nothing of the one before is left."""
        self.current_file = file_path
        name = Path(file_path).name
        # Qt writes there the mark of what is not saved. Twice, it is part of the name
        self.setWindowTitle(f"{name.replace('[*]', '[*][*]')}[*] - {NAME}")
        self.audio_player.stop()
        self.project_area.show_file(name)
        self.process_panel.clear()
        self.document_actions.close()
        self._tell_news(file_path, "")

    def _show_progress(self, state: ProcessingState) -> None:
        if state.file_path == self.current_file:
            self.process_panel.show_state(state)
            self.status_bar.showMessage(describe(state))

    def _show_audio(self, file_path: str, wav: str) -> None:
        if file_path == self.current_file:
            self.audio_player.load(wav)
            self.process_panel.show_audio(wav)

    def _show_result(
        self, file_path: str, segments: list[dict[str, Any]], details: dict[str, Any]
    ) -> None:
        if file_path != self.current_file:
            self._tell_news(file_path, " is ready. Add it again to open it.")
            return
        self.process_panel.finish()
        self.document_actions.open_result(file_path, segments, details)
        if segments:
            self.status_bar.showMessage("Transcription loaded")
        if not self.process_panel.has_audio:
            # The result was saved, and its sound may have to be extracted again
            self.pipeline.prepare_audio(file_path)

    def _show_reason(self, file_path: str, reason: str) -> None:
        """Say why the job of a file has not ended."""
        if file_path == self.current_file:
            self.status_bar.showMessage(reason)
        else:
            self._tell_news(file_path, f": {reason}")

    def _tell_news(self, file_path: str, news: str) -> None:
        """Leave in the status bar what has happened to a file that is not seen."""
        self._news.pop(file_path, None)
        if news:
            metrics, mode = self._last_news.fontMetrics(), Qt.TextElideMode
            name = metrics.elidedText(Path(file_path).name, mode.ElideMiddle, 150)
            # A longer text would not let the window be as narrow as it can be now
            text = metrics.elidedText(f"{name}{news}", mode.ElideRight, 450)
            self._news[file_path] = text
        self._last_news.setText(next(reversed(self._news.values()), ""))

    def _move_sound(self, seconds: float) -> None:
        self.audio_player.seek(int(seconds * 1000))

    def _follow_sound(self, position_ms: int) -> None:
        """Move the line of the waveform and mark the word that sounds."""
        seconds = position_ms / 1000
        self.process_panel.waveform.set_cursor_position(seconds)
        self.transcription_editor.highlight_word_at_time(seconds)

    # The settings

    def open_settings_dialog(self) -> None:
        """Let the user change the settings. The files in the queue stay there."""
        # Its annotations still speak of a dictionary
        dialog = cast(Any, SettingsDialog)(self.config_manager.settings, self)
        if dialog.exec():
            self._use(dialog.get_settings())

    def _choose_theme(self, choice: QAction) -> None:
        self._use(replace(self.config_manager.settings, theme=choice.data()))

    def _use(self, settings: AppSettings) -> None:
        """Save the settings and give them to those who depend on them."""
        self.config_manager.settings = settings
        saved = self.config_manager.save_settings()
        self.pipeline.set_settings(settings)
        self.themes.choose(settings.theme)
        for action in self.theme_choices.actions():
            action.setChecked(action.data() == self.themes.choice)
        self.status_bar.showMessage(
            "Settings saved"
            if saved
            else "The settings could not be saved: they last until the program closes"
        )

    def _renew_effects(self) -> None:
        """Ask Windows for the material of the window, which depends on the theme."""
        effects = cast(Any, WindowsFluentEffects)  # it has no types yet
        if effects.is_supported():
            effects.apply_mica_effect(self)

    # The window itself

    def resizeEvent(self, event: QResizeEvent) -> None:
        """Share the width out again when the window is small or large."""
        super().resizeEvent(event)
        width = self.width()
        if width < 1000:
            self._share_width(width, project=max(150, int(width * 0.15)), process=0.35)
        elif width > 1600:
            self._share_width(width, project=min(300, int(width * 0.15)), process=0.35)

    def closeEvent(self, event: QCloseEvent) -> None:
        """Stop the pipeline, unless the user wants to stay."""
        if self.document_actions.confirm_close():
            self.pipeline.stop_workers()
            event.accept()
        else:
            event.ignore()
