"""Write a file whole, or leave what was there."""

import errno
import os
import shutil
from collections.abc import Generator
from contextlib import contextmanager, suppress
from pathlib import Path
from uuid import uuid4


class ExportError(Exception):
    """A transcript that cannot be written or read. The message is for the user."""


def write(path: Path, content: bytes) -> None:
    """Replace the file when the new one is complete, and not before.

    If there is no room left or the folder cannot be written, what was there stays.
    """
    try:
        # Through the links: the file they point to is the one that changes
        target = Path(os.path.realpath(path))
        if target.exists():
            if not target.is_file():
                raise ExportError(f"{path} is not a file")
            with _if_the_folder_can():
                target.open("r+b").close()  # fails if the file is read only
        _replace(target, content)
    except (OSError, ValueError) as error:  # ValueError if no file can have that name
        reason = getattr(error, "strerror", None) or error
        raise ExportError(f"Could not write {path}: {reason}") from error


def _replace(target: Path, content: bytes) -> None:
    # Next to it, because a file only takes the place of another in the same disk
    draft = target.with_name(f".{uuid4().hex}.tmp")
    try:
        with draft.open("xb") as file:
            if target.exists():
                with _if_the_folder_can():
                    shutil.copymode(target, draft)
            file.write(content)
            file.flush()
            os.fsync(file.fileno())
        draft.replace(target)
    finally:
        with suppress(OSError):
            draft.unlink(missing_ok=True)


@contextmanager
def _if_the_folder_can() -> Generator[None]:
    """Go on without what no file of the folder can do.

    In a network folder opened with the file manager of GNOME there are no permissions,
    and a file may not open to change a part of it. Any other error counts: without
    its permissions, a private text would be open to more people.
    """
    try:
        yield
    except OSError as error:
        if error.errno != errno.ENOTSUP:
            raise
