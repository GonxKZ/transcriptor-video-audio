"""Writing a transcript in a file, in any of the five formats."""

import errno
import os
import subprocess
import sys
from collections.abc import Callable, Generator
from contextlib import AbstractContextManager, contextmanager
from pathlib import Path
from typing import IO, Any

import pytest

from transcriptor.export import FORMATS, ExportError, export, load_json
from transcriptor.transcript import Segment, Transcript

ROOT = Path(__file__).parents[1]
MEDIA = ROOT / "tests" / "media" / "subtitles"
BEFORE = b"lo que ya estaba"
SHORT = Transcript([Segment(0, 1, "Buenos días.")])

all_formats = pytest.mark.parametrize("format", FORMATS)


@pytest.fixture
def interview(tmp_path: Path) -> Transcript:
    """Two people. The number has no confidence, and the last phrase has no words."""
    transcript = load_json(MEDIA / "interview.json")
    transcript.source = tmp_path / "interview.mp4"
    return transcript


@all_formats
def test_writes_the_five_formats(
    tmp_path: Path, interview: Transcript, format: str
) -> None:
    path = tmp_path / f"interview.{format}"

    export(interview, path, format)

    assert path.read_bytes() == (MEDIA / path.name).read_bytes()


@all_formats
def test_the_documentation_shows_what_is_written(
    tmp_path: Path, interview: Transcript, format: str
) -> None:
    if format == "json":  # with all the phrases it is too long to be read
        interview.segments = interview.segments[-1:]
    path = tmp_path / "example"

    export(interview, path, format)

    example = path.read_text(encoding="utf-8").strip()
    page = (ROOT / "docs" / "formatos-de-salida.md").read_text(encoding="utf-8")
    assert f"```{format}\n{example}\n```" in page


def test_refuses_a_format_that_does_not_exist(tmp_path: Path) -> None:
    with pytest.raises(ExportError, match='"doc".* srt, vtt, json, tsv, txt'):
        export(SHORT, tmp_path / "charla.doc", "doc")

    assert list(tmp_path.iterdir()) == []


@all_formats
def test_half_an_emoji_does_not_stop_anything(tmp_path: Path, format: str) -> None:
    export(Transcript([Segment(0, 1, "a\ud83cb")]), tmp_path / "charla", format)

    assert "a" in (tmp_path / "charla").read_text(encoding="utf-8")


@contextmanager
def no_room(path: Path) -> Generator[None]:
    """Do not let any file grow, as in a disk that is full."""
    import resource

    limits = resource.getrlimit(resource.RLIMIT_FSIZE)
    resource.setrlimit(resource.RLIMIT_FSIZE, (10, limits[1]))
    try:
        yield
    finally:
        resource.setrlimit(resource.RLIMIT_FSIZE, limits)


@contextmanager
def read_only_folder(path: Path) -> Generator[None]:
    path.parent.chmod(0o500)
    try:
        yield
    finally:
        path.parent.chmod(0o700)


@contextmanager
def read_only_file(path: Path) -> Generator[None]:
    path.chmod(0o400)
    try:
        yield
    finally:
        path.chmod(0o600)


@contextmanager
def open_in_another_program(path: Path) -> Generator[None]:
    with path.open("rb"):
        yield


def fail(function: str, error: int) -> Callable[[Path], AbstractContextManager[None]]:
    """Make a function of the system fail, as it does in some folders."""

    def refuse(*_: object) -> None:
        raise OSError(error, os.strerror(error))

    @contextmanager
    def trouble(path: Path) -> Generator[None]:
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(os, function, refuse)
            yield

    return trouble


on_windows = sys.platform == "win32"
is_root = not on_windows and os.geteuid() == 0  # nothing is forbidden to it
not_on_windows = pytest.mark.skipif(on_windows, reason="needs POSIX")


@all_formats
@pytest.mark.parametrize(
    "trouble",
    [
        pytest.param(no_room, marks=not_on_windows),
        pytest.param(
            read_only_folder,
            marks=pytest.mark.skipif(on_windows or is_root, reason="it can write"),
        ),
        pytest.param(
            read_only_file, marks=pytest.mark.skipif(is_root, reason="it can write")
        ),
        pytest.param(
            open_in_another_program,
            marks=pytest.mark.skipif(not on_windows, reason="only Windows minds"),
        ),
        # Some disks only say at the end that there is no room
        pytest.param(fail("fsync", errno.ENOSPC), id="no_room_at_the_end"),
        # Without them, a private text would be open to more people
        pytest.param(fail("chmod", errno.EPERM), id="no_way_to_copy_the_permissions"),
    ],
)
def test_a_failure_keeps_the_file_that_was_there(
    tmp_path: Path, format: str, trouble: Callable[[Path], AbstractContextManager[None]]
) -> None:
    path = tmp_path / "charla.txt"
    path.write_bytes(BEFORE)

    with trouble(path), pytest.raises(ExportError, match=r"Could not write .*charla"):
        export(SHORT, path, format)

    assert path.read_bytes() == BEFORE
    assert list(tmp_path.iterdir()) == [path]


@not_on_windows
@all_formats
def test_never_replaces_a_device_with_a_file(format: str) -> None:
    device = Path("/dev/full")

    with pytest.raises(ExportError, match=r"/dev/full is not a file"):
        export(SHORT, device, format)

    assert device.is_char_device()


@pytest.mark.parametrize("name", ["", "/"], ids=["a folder", "the whole disk"])
def test_never_replaces_a_folder_with_a_file(tmp_path: Path, name: str) -> None:
    with pytest.raises(ExportError, match="is not a file"):
        export(SHORT, tmp_path / name, "srt")

    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize(
    "name",
    ["nada/charla.srt", "a" * 300, "a\0b"],
    ids=["no folder", "too long", "a null character"],
)
def test_says_when_the_name_is_not_valid(tmp_path: Path, name: str) -> None:
    with pytest.raises(ExportError, match="Could not write"):
        export(SHORT, tmp_path / name, "srt")

    assert list(tmp_path.iterdir()) == []


@not_on_windows
def test_a_file_keeps_its_permissions_and_a_new_one_has_the_usual(
    tmp_path: Path,
) -> None:
    private, new, usual = (tmp_path / name for name in ("private", "new", "usual"))
    private.touch(0o600)
    usual.touch()

    export(SHORT, private, "srt")
    export(SHORT, new, "srt")

    assert private.stat().st_mode & 0o777 == 0o600
    assert new.stat().st_mode == usual.stat().st_mode


@not_on_windows
def test_a_private_text_is_never_open_to_others(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "charla.txt"
    path.touch(0o600)
    chmod = os.chmod
    written: list[int] = []

    def watch(draft: Path, mode: int) -> None:
        written.append(draft.stat().st_size)
        chmod(draft, mode)

    monkeypatch.setattr(os, "chmod", watch)
    export(Transcript([Segment(0, 1, "Buenos días. " * 10**5)]), path, "txt")

    assert written == [0]


@not_on_windows
def test_a_link_still_points_to_the_file(tmp_path: Path) -> None:
    file, link = tmp_path / "charla.txt", tmp_path / "enlace.txt"
    link.symlink_to(file)

    export(SHORT, link, "txt")

    assert link.is_symlink()
    assert file.read_text(encoding="utf-8") == "Buenos días.\n"


def test_replaces_a_file_where_there_are_no_permissions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """As in the WebDAV folders that the file manager of GNOME opens."""
    path = tmp_path / "charla.txt"
    path.write_bytes(BEFORE)
    open_ = Path.open

    def open_whole(path: Path, mode: str = "r", **more: Any) -> IO[Any]:
        if "+" in mode:  # to change a part of it
            raise OSError(errno.ENOTSUP, os.strerror(errno.ENOTSUP))
        return open_(path, mode, **more)

    monkeypatch.setattr(Path, "open", open_whole)
    with fail("chmod", errno.ENOTSUP)(path):
        export(SHORT, path, "txt")

    assert path.read_text(encoding="utf-8") == "Buenos días.\n"


def test_does_not_load_qt() -> None:
    command = [sys.executable, "-X", "importtime", "-c", "import transcriptor.export"]

    result = subprocess.run(command, capture_output=True, text=True, check=True)

    assert "transcriptor.export" in result.stderr
    assert "PySide6" not in result.stderr
