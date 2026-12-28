"""The main window of the application."""


def test_the_work_is_kept_in_the_folder_of_the_user(window, tmp_path):
    assert window.pipeline.workspace_dir == tmp_path / "data" / "jobs"
