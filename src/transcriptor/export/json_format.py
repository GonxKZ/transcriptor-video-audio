"""The JSON format, which keeps everything and can be opened again."""

import json
from pathlib import Path
from reprlib import repr as shorten
from typing import Any

from transcriptor.export.files import ExportError
from transcriptor.transcript import Transcript

# It only grows if a program that reads this one could not read the next
VERSION = 1


def to_json(transcript: Transcript, path: Path) -> str:
    """Write the transcript as it will be in that file."""
    content = {
        "version": VERSION,
        "source": _seen_from(path, transcript.source),
        "language": transcript.language,
        "model": transcript.model,
        "segments": transcript.to_segments(),
    }
    text = json.dumps(content, ensure_ascii=False, indent=2)
    # Half an emoji does not exist in UTF-8, but JSON can write it as \ud83c
    return text.encode(errors="backslashreplace").decode() + "\n"


def load_json(path: str | Path) -> Transcript:
    """Read a transcript that was exported to JSON."""
    path = Path(path)
    try:
        content = json.loads(path.read_bytes())
        version = content["version"]
        if version != VERSION:
            raise ExportError(
                f"{path.name} is in version {shorten(version)} of the format, and this "
                f"Transcriptor can only read version {VERSION}"
            )
        return _read(content, path.absolute().parent)
    except OSError as error:
        reason = error.strerror or error
        raise ExportError(f"Could not read {path}: {reason}") from error
    except (AttributeError, KeyError, RecursionError, TypeError, ValueError) as error:
        raise ExportError(
            f"{path.name} is not a transcript of Transcriptor, or it is damaged"
        ) from error


def _read(content: dict[str, Any], folder: Path) -> Transcript:
    source, language, model = map(content.get, ("source", "language", "model"))
    if not all(isinstance(value, str | None) for value in (source, language, model)):
        raise TypeError("The source, the language and the model are texts")
    if source and "\0" in source:
        raise ValueError("No file has a null character in its name")
    if isinstance(content["segments"], str | dict):  # empty, they look like a list
        raise TypeError("The phrases are a list")
    return Transcript.from_segments(
        content["segments"],
        language=language,
        model=model,
        source=folder / source if source else None,
    )


def _seen_from(path: Path, source: Path | None) -> str | None:
    """Say where the audio is. Next to the file, its name is enough: both can move.

    It does not look for it. The source may come from the file of someone else, and
    Windows says who the user is to any server that is in a path.
    """
    if source is None:
        return None
    source = source.absolute()
    return source.name if source.parent == path.absolute().parent else str(source)
