"""Saving the settings of the application and reading them again."""

import pytest

from transcriptor.utils.config import ConfigManager


@pytest.fixture
def data_folder(monkeypatch, tmp_path):
    """A folder for the user's data that does not exist yet."""
    folder = tmp_path / "data"
    monkeypatch.setenv("TRANSCRIPTOR_HOME", str(folder))
    return folder


def test_the_first_start_leaves_the_model_and_the_device_to_the_program(data_folder):
    settings = ConfigManager().settings

    assert (settings.model_size, settings.backend) == ("auto", "auto")


def test_a_saved_setting_is_read_by_the_next_start(data_folder):
    config = ConfigManager()
    config.settings.model_size = "tiny"
    assert config.save_settings()

    assert ConfigManager().settings.model_size == "tiny"
    assert [file.name for file in data_folder.iterdir()] == ["settings.json"]


def test_without_a_place_to_write_the_defaults_are_used(monkeypatch, tmp_path):
    (tmp_path / "file").touch()
    monkeypatch.setenv("TRANSCRIPTOR_HOME", str(tmp_path / "file" / "data"))

    config = ConfigManager()

    assert config.settings.theme == "auto"
    assert not config.save_settings()
