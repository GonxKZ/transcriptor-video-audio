"""The start of the application: one window for each data folder."""

import os
import sys
from contextlib import suppress
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory

from PySide6.QtCore import QLockFile
from PySide6.QtWidgets import QApplication

from .ui.error_dialog import Messenger, show_error
from .utils.config import copy_settings
from .utils.logs import recording, report
from .utils.paths import data_dir, settings_file


def main() -> None:
    """Open the window, unless there is one already, and wait until it is closed."""
    QApplication.setApplicationName("Transcriptor")
    QApplication.setApplicationVersion(version("transcriptor-video-audio"))
    QApplication.setOrganizationName("Gonzalo García Lama")
    app = QApplication(sys.argv)

    folder = data_dir()
    lock = QLockFile(str(folder / "transcriptor.lock"))
    # Qt gives up a lock for lost after 30 seconds, and a window can be open for days.
    # With 0, it only discards the one of a process that has died
    lock.setStaleLockTime(0)
    with suppress(OSError):
        folder.mkdir(parents=True, exist_ok=True)
    if lock.tryLock(0):
        code = _open_window(app)
    elif lock.error() == QLockFile.LockError.LockFailedError:
        show_error(
            None,
            "Transcriptor",
            f"Transcriptor is already open with the data in {folder}. Go to that "
            "window, or close it and try again.\n\n"
            f"If there is no such window, delete {lock.fileName()}. To have two, give "
            "the second another folder in the TRANSCRIPTOR_HOME variable.",
        )
        code = 1
    else:
        code = _open_window_without_saving(app, folder)
    lock.unlock()
    sys.exit(code)


def _open_window(
    app: QApplication,
    notice: str = "",
    reason: OSError | None = None,
    settings: Path | None = None,
) -> int:
    """Show the window until it is closed, and return the exit code.

    `settings` is the file to begin with, if it is not the one of the data folder.
    """
    messenger = Messenger()
    with recording(messenger.tell):
        if notice:
            report(notice, reason)
        if settings:
            copy_settings(settings)
        try:
            # Not at the top, because the log has to tell if a library does not load
            from .ui.main_window import MainWindow

            messenger.window = window = MainWindow()
        except Exception as error:
            report("Transcriptor cannot open its window.", error)
            app.processEvents()  # It ends when the user closes the message
            return 1
        window.show()
        return app.exec()


def _open_window_without_saving(app: QApplication, folder: Path) -> int:
    """Work in a folder that lasts as long as the window, if there is room for it."""
    notice = (
        f"Transcriptor cannot write in {folder}. You can work, but the settings and "
        "the transcriptions will be lost when you close the window. Export what you "
        "want to keep."
    )
    reason = _what_prevents_writing(folder)
    try:
        temporary = TemporaryDirectory(
            prefix="transcriptor-", ignore_cleanup_errors=True
        )
    except OSError:  # It is usually in the same disk, which can be full
        return _open_window(app, notice, reason)
    with temporary:
        real_settings = settings_file()
        os.environ["TRANSCRIPTOR_HOME"] = temporary.name
        return _open_window(app, notice, reason, real_settings)


def _what_prevents_writing(folder: Path) -> OSError | None:
    """Return the answer of the system, because Qt only says that it cannot lock."""
    probe = folder / "transcriptor.probe"
    try:
        folder.mkdir(parents=True, exist_ok=True)
        probe.write_text("Transcriptor deletes this as soon as it can write it.")
    except OSError as error:
        return error
    finally:
        with suppress(OSError):
            probe.unlink()
    return None


if __name__ == "__main__":
    main()
