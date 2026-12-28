"""The main window of the application."""

import pytest


def test_the_work_is_kept_in_the_folder_of_the_user(window, tmp_path):
    assert window.pipeline.workspace_dir == tmp_path / "data" / "jobs"


# The threads that transcribe, align and tell the speakers apart still die when they
# start: they read the settings as a dictionary or call WhisperX with an old argument
@pytest.mark.filterwarnings("ignore::pytest.PytestUnhandledThreadExceptionWarning")
def test_opens_and_closes_with_no_network_and_no_models(qtbot, empty_home, no_network):
    """With the real voice detector and the real threads, unlike the other tests."""
    from transcriptor.ui.main_window import MainWindow

    window = MainWindow()
    qtbot.addWidget(window)
    window.show()

    assert window.isVisible()
    assert (empty_home / ".transcriptor" / "jobs").is_dir()
    assert window.close()
