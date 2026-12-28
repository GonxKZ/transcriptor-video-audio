"""Saving the settings of the application and reading them again."""

from pathlib import Path

import pytest

from transcriptor.utils.config import ConfigManager


def test_the_first_start_leaves_the_model_and_the_device_to_the_program() -> None:
    settings = ConfigManager().settings

    assert (settings.model_size, settings.backend) == ("auto", "auto")


def test_a_saved_setting_is_read_by_the_next_start(home: Path) -> None:
    config = ConfigManager()
    config.settings.model_size = "tiny"
    assert config.save_settings()

    assert ConfigManager().settings.model_size == "tiny"
    data = home / ".transcriptor"
    assert [file.name for file in data.iterdir()] == ["settings.json"]


def test_without_a_place_to_write_the_defaults_are_used(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    (tmp_path / "file").touch()
    monkeypatch.setenv("TRANSCRIPTOR_HOME", str(tmp_path / "file" / "data"))

    config = ConfigManager()

    assert config.settings.theme == "auto"
    assert not config.save_settings()
