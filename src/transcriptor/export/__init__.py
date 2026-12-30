"""Write a transcript in a file, and open it again. It needs no Qt."""

from pathlib import Path

from transcriptor.export.files import ExportError, write
from transcriptor.export.json_format import load_json, to_json
from transcriptor.export.plain import to_tsv, to_txt
from transcriptor.export.subtitles import to_srt, to_vtt
from transcriptor.transcript import Transcript

__all__ = ["FORMATS", "ExportError", "export", "load_json"]

FORMATS = ("srt", "vtt", "json", "tsv", "txt")


def export(transcript: Transcript, path: str | Path, format: str) -> None:
    """Write the transcript in one of the formats.

    If it cannot, the file that was there stays as it was and ExportError says why.
    """
    path = Path(path)
    match format:
        case "srt":
            text = to_srt(transcript)
        case "vtt":
            text = to_vtt(transcript)
        case "json":
            text = to_json(transcript, path)
        case "tsv":
            text = to_tsv(transcript)
        case "txt":
            text = to_txt(transcript)
        case _:
            raise ExportError(
                f'"{format}" is not one of the formats: {", ".join(FORMATS)}'
            )
    # Half an emoji does not exist in UTF-8. A question mark takes its place
    write(path, text.encode(errors="replace"))
