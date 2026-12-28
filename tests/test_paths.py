"""Where the application keeps what it writes."""

import pytest

from transcriptor.utils.paths import data_dir, jobs_dir, logs_dir, settings_file


def test_everything_goes_to_the_folder_that_the_user_chooses(monkeypatch, tmp_path):
    monkeypatch.setenv("TRANSCRIPTOR_HOME", str(tmp_path / "chosen"))

    assert data_dir() == tmp_path / "chosen"
    assert settings_file() == tmp_path / "chosen" / "settings.json"
    assert jobs_dir() == tmp_path / "chosen" / "jobs"
    assert logs_dir() == tmp_path / "chosen" / "logs"


@pytest.mark.parametrize("unset", [True, False], ids=["unset", "empty"])
def test_by_default_everything_goes_to_the_home_folder(monkeypatch, tmp_path, unset):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    if unset:
        monkeypatch.delenv("TRANSCRIPTOR_HOME", raising=False)
    else:
        monkeypatch.setenv("TRANSCRIPTOR_HOME", "")

    assert data_dir() == tmp_path / ".transcriptor"
    assert jobs_dir() == tmp_path / ".transcriptor" / "jobs"


def test_asking_where_a_folder_is_does_not_create_it(monkeypatch, tmp_path):
    monkeypatch.setenv("TRANSCRIPTOR_HOME", str(tmp_path / "chosen"))

    for folder in (data_dir, settings_file, jobs_dir, logs_dir):
        folder()

    assert list(tmp_path.iterdir()) == []
