"""Saving the settings of the application and reading them again."""

import json
import os
import re
import subprocess
import sys
from dataclasses import asdict
from pathlib import Path
from typing import Any

import pytest
from faster_whisper import tokenizer
from hypothesis import given
from hypothesis import strategies as st

from transcriptor.utils import config, logs
from transcriptor.utils.config import AppSettings, ConfigManager, copy_settings
from transcriptor.utils.paths import settings_file

FACTORY = {
    "version": 1,
    "model_size": "auto",
    "language": None,
    "beam_size": 5,
    "backend": "auto",
    "compute_type": "auto",
    "normalize_loudness": False,
    "use_word_alignment": False,
    "use_diarization": False,
    "theme": "auto",
    "show_guided_tours": True,
}
# What the program wrote the first time it started, before the files had a version
FIRST_FILE = {
    "normalize_loudness": True,
    "apply_noise_suppression": False,
    "model_size": "large-v3",
    "language": None,
    "beam_size": 5,
    "temperature": 0.0,
    "use_word_alignment": True,
    "use_diarization": False,
    "hf_token": None,
    "backend": "cuda",
    "theme": "auto",
    "show_guided_tours": True,
}
SECOND_FILE = FIRST_FILE | {"model_size": "auto", "backend": "auto"}
# Put together here, so that nobody takes it for a real one
TOKEN = "hf_" + "a1B2c3" * 6
GUIDE = Path(__file__).parents[1] / "docs" / "ajustes.md"

json_values = st.recursive(
    st.none() | st.booleans() | st.integers() | st.floats() | st.text(),
    lambda values: st.lists(values) | st.dictionaries(st.text(), values),
    max_leaves=5,
)


def write(content: dict[str, Any] | bytes) -> None:
    """Leave a settings file there before the application starts."""
    if not isinstance(content, bytes):
        content = json.dumps(content).encode()
    settings_file().parent.mkdir(parents=True, exist_ok=True)
    settings_file().write_bytes(content)


def test_the_first_start_leaves_the_choices_to_the_program(home: Path) -> None:
    assert asdict(ConfigManager().settings) == FACTORY
    assert not (home / ".transcriptor").exists()


def test_a_saved_setting_is_read_by_the_next_start(home: Path) -> None:
    config = ConfigManager()
    config.settings.model_size = "tiny"
    assert config.save_settings()

    assert ConfigManager().settings.model_size == "tiny"
    assert json.loads(settings_file().read_text("utf-8"))["version"] == 1
    data = home / ".transcriptor"
    assert [file.name for file in data.iterdir()] == ["settings.json"]


def test_what_is_wrong_in_the_file_does_not_lose_the_rest(
    caplog: pytest.LogCaptureFixture,
) -> None:
    good = {"version": 1, "language": "es", "theme": "dark"}
    good |= {"use_word_alignment": True, "use_diarization": True}
    write(good | {"colour": "red", "model_size": "gigantic", "beam_size": "x"})

    assert asdict(ConfigManager().settings) == FACTORY | good
    for name in ["colour", "model_size", "beam_size"]:
        assert name in caplog.text


@pytest.mark.parametrize(
    ("name", "value"),
    [
        *(("model_size", "large"), ("model_size", 3), ("model_size", ["tiny"])),
        *(("language", "klingon"), ("language", ""), ("language", 0)),
        *(("beam_size", 0), ("beam_size", 11), ("beam_size", True), ("beam_size", 5.0)),
        *(("backend", "tpu"), ("compute_type", "int3"), ("theme", None)),
        *(("normalize_loudness", 1), ("use_word_alignment", "no")),
        *(("use_diarization", {}), ("show_guided_tours", 0)),
    ],
)
def test_an_impossible_value_becomes_the_one_from_the_factory(
    name: str, value: object, caplog: pytest.LogCaptureFixture
) -> None:
    write({"version": 1, name: value})

    chosen = asdict(ConfigManager().settings)
    assert (chosen[name], type(chosen[name])) == (FACTORY[name], type(FACTORY[name]))
    assert name in caplog.text


@pytest.mark.parametrize(
    ("chosen", "kept"),
    [
        ({"backend": "cuda", "compute_type": "float16"}, True),
        ({"backend": "cpu", "compute_type": "float16"}, False),
        ({"backend": "auto", "compute_type": "float16"}, False),
        ({"model_size": "large-v3", "language": "yue"}, True),
        ({"model_size": "small", "language": "yue"}, False),
    ],
)
def test_two_values_that_cannot_go_together(chosen: dict[str, str], kept: bool) -> None:
    write({"version": 1} | chosen)

    dropped = {"compute_type": "auto", "language": None}
    expected = FACTORY | chosen | ({} if kept else dropped)
    assert asdict(ConfigManager().settings) == expected


@pytest.mark.parametrize("old_file", [FIRST_FILE, SECOND_FILE])
def test_an_old_file_only_keeps_what_somebody_changed(
    old_file: dict[str, Any], caplog: pytest.LogCaptureFixture
) -> None:
    write(old_file)
    assert asdict(ConfigManager().settings) == FACTORY

    by_hand = {"language": "es", "beam_size": 8, "model_size": "tiny"}
    write(old_file | by_hand)
    assert asdict(ConfigManager().settings) == FACTORY | by_hand
    assert caplog.text == ""


def test_the_token_of_an_old_file_is_told_once_and_leaves_it_when_it_is_saved() -> None:
    write(FIRST_FILE | {"hf_token": TOKEN, "language": "es"})
    told: list[str] = []

    with logs.recording(lambda message, _details, _closed: told.append(message)):
        config = ConfigManager()
        assert config.settings.language == "es"
        assert TOKEN in settings_file().read_text("utf-8")  # Until they copy it
        assert config.save_settings()
        ConfigManager()

    [message] = told
    assert "hf auth login" in message
    assert "HF_TOKEN" in message
    assert TOKEN not in message
    assert ConfigManager().settings.language == "es"
    for file in settings_file().parent.rglob("*"):
        assert file.is_dir() or TOKEN not in file.read_text("utf-8")


def test_the_settings_go_to_another_folder_without_the_token(tmp_path: Path) -> None:
    """Nobody is told about it: it would be to say that it will leave the copy."""
    source = tmp_path / "settings.json"
    source.write_text(json.dumps(FIRST_FILE | {"hf_token": TOKEN, "language": "es"}))
    told: list[str] = []

    with logs.recording(lambda message, _details, _closed: told.append(message)):
        copy_settings(source)

        assert asdict(ConfigManager().settings) == FACTORY | {"language": "es"}
    assert told == []
    assert TOKEN not in settings_file().read_text("utf-8")
    assert TOKEN in source.read_text("utf-8")


def test_a_file_that_cannot_be_copied_is_called_by_its_name(tmp_path: Path) -> None:
    """The folder of the copy will not be there when somebody goes and looks."""
    source = tmp_path / "settings.json"
    source.write_text("{")
    told: list[str] = []

    with logs.recording(lambda message, _details, _closed: told.append(message)):
        copy_settings(source)

        assert asdict(ConfigManager().settings) == FACTORY
    [message] = told
    assert f"The settings in {source} cannot be read" in message


@pytest.mark.parametrize(
    "content",
    [b"", b"{", b"[]", b"null", b'"text"', b"\xff\x00", b"[" * 100_000, b"9" * 5000],
    ids=["empty", "cut", "list", "null", "text", "binary", "nested", "long number"],
)
def test_a_file_that_is_not_understood_is_left_as_it_is(
    content: bytes, caplog: pytest.LogCaptureFixture
) -> None:
    write(content)

    assert asdict(ConfigManager().settings) == FACTORY
    assert settings_file().read_bytes() == content
    assert "settings.json" in caplog.text


def test_reads_what_the_editors_of_windows_write() -> None:
    write(b"\xef\xbb\xbf" + json.dumps({"version": 1, "theme": "dark"}).encode())

    assert ConfigManager().settings.theme == "dark"


@given(
    st.dictionaries(st.sampled_from([*FACTORY, "hf_token"]) | st.text(), json_values)
)
def test_nothing_in_the_file_can_give_impossible_settings(data: dict[str, Any]) -> None:
    settings = asdict(AppSettings.from_dict(data))

    assert asdict(AppSettings.from_dict(settings)) == settings


def test_the_languages_are_the_ones_of_the_engine() -> None:
    assert sorted(config.LANGUAGES) == sorted(vars(tokenizer)["_LANGUAGE_CODES"])


def test_without_a_place_to_write_the_defaults_are_used(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    (tmp_path / "file").touch()
    monkeypatch.setenv("TRANSCRIPTOR_HOME", str(tmp_path / "file" / "data"))

    config = ConfigManager()

    assert config.settings.theme == "auto"
    assert caplog.text == ""  # There is no file, so nobody has to know that it is bad
    assert not config.save_settings()


@pytest.mark.skipif(
    not Path("/dev/full").exists(), reason="there is no device that is always full"
)
def test_a_full_disk_leaves_the_old_settings_whole() -> None:
    told: list[str] = []
    config = ConfigManager()
    assert config.save_settings()
    before = settings_file().read_bytes()
    draft = settings_file().with_name("settings.json.tmp")
    draft.symlink_to("/dev/full")

    config.settings.theme = "dark"
    with logs.recording(lambda message, _details, _closed: told.append(message)):
        assert not config.save_settings()

    assert settings_file().read_bytes() == before
    assert not draft.is_symlink()
    [message] = told
    assert "settings" in message
    assert "[Errno 28]" in message


def test_the_disk_has_the_new_settings_before_the_old_ones_go(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Otherwise, a power cut could leave an empty file in their place."""
    config = ConfigManager()
    assert config.save_settings()
    before = settings_file().read_bytes()
    draft = settings_file().with_name("settings.json.tmp")
    in_the_disk: list[tuple[bytes, bytes]] = []
    write_to_the_disk = os.fsync

    def note(file: int) -> None:
        write_to_the_disk(file)
        in_the_disk.append((draft.read_bytes(), settings_file().read_bytes()))

    monkeypatch.setattr(os, "fsync", note)
    config.settings.theme = "dark"
    assert config.save_settings()

    assert in_the_disk == [(settings_file().read_bytes(), before)]


def link(path: Path, target: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        path.symlink_to(target)
    except OSError:
        pytest.skip("Windows only lets an administrator make links")


@pytest.mark.parametrize("exists", [True, False])
def test_a_link_leads_to_the_file_that_changes(exists: bool, tmp_path: Path) -> None:
    """Such as the one of somebody who keeps the settings of every program together."""
    real = tmp_path / "dotfiles" / "transcriptor.json"
    if exists:
        real.parent.mkdir()
        real.write_text(json.dumps({"version": 1, "language": "es"}))
    link(settings_file(), real)
    config = ConfigManager()

    config.settings.theme = "dark"
    assert config.save_settings()

    language = "es" if exists else None
    changed = FACTORY | {"language": language, "theme": "dark"}
    assert json.loads(real.read_text("utf-8")) == changed
    assert settings_file().is_symlink()
    assert [file.name for file in real.parent.iterdir()] == ["transcriptor.json"]


def test_links_that_go_round_in_circles_do_not_prevent_saving() -> None:
    other = settings_file().with_name("other.json")
    link(settings_file(), other)
    link(other, settings_file())
    config = ConfigManager()

    config.settings.theme = "dark"
    assert config.save_settings()

    assert ConfigManager().settings.theme == "dark"


def test_the_guide_shows_the_file_as_it_comes_from_the_factory() -> None:
    [example] = re.findall(r"```json\n(.*?)```", GUIDE.read_text("utf-8"), re.DOTALL)

    assert json.loads(example) == FACTORY


def test_the_guide_explains_every_setting_and_its_values() -> None:
    rows = re.findall(r"^\| `(\w+)` \|(.*)$", GUIDE.read_text("utf-8"), re.MULTILINE)
    explained = dict(rows)

    accepted = config.choices(AppSettings(backend="cuda"))
    assert explained.keys() == accepted.keys()
    for name in ["model_size", "backend", "compute_type", "theme"]:
        for value in accepted[name]:
            assert f"`{value}`" in explained[name]
    first, *_, last = accepted["beam_size"]
    assert f"del `{first}` al `{last}`" in explained["beam_size"]


def test_the_guide_says_how_much_the_log_takes() -> None:
    text = GUIDE.read_text("utf-8")

    assert f"No pasa de {logs.MAX_BYTES // 10**6} MB" in text
    older = re.findall(r"transcriptor\.log\.(\d+)", text)
    assert max(int(number) for number in older) == logs.OLDER_FILES


def test_the_guide_gives_the_second_window_another_folder() -> None:
    """With the order for the system of the test, because each one has its own."""
    windows = sys.platform == "win32"
    shell = ["powershell", "-NoProfile", "-c"] if windows else ["bash", "-c"]
    orders = rf"```{shell[0]}\n(.*?)\n```"
    [order] = re.findall(orders, GUIDE.read_text("utf-8"), re.DOTALL)

    # The same, with a program that only says which folder it would use
    ask = "from transcriptor.utils.paths import data_dir; print(data_dir())"
    program = f'"{sys.executable}" -c "{ask}"'
    start = "uv run python -m transcriptor"
    assert order.count(start) == 1
    order = order.replace(start, f"& {program}" if windows else program)
    run = subprocess.run([*shell, order], capture_output=True, text=True, timeout=120)

    folder = Path(run.stdout.strip())
    assert folder.is_absolute(), run.stderr
    assert folder.name == "otra-carpeta"
