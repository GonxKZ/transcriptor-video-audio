"""Turn an audio or video file into the WAV that the rest of the pipeline reads.

PyAV carries the libraries of FFmpeg inside, so nobody has to install the program.
"""

import errno
import gc
import os
import re
import stat
import wave
from collections.abc import Callable, Iterable, Iterator
from contextlib import suppress
from dataclasses import dataclass
from itertools import chain, groupby
from pathlib import Path
from textwrap import shorten
from typing import BinaryIO, cast

import av
from av.audio.frame import AudioFrame
from av.audio.layout import AudioLayout
from av.audio.stream import AudioStream
from av.container import InputContainer
from av.error import FFmpegError
from av.filter import Graph
from av.format import Flags
from av.stream import Discard, Disposition

# The files that the application offers to open
MEDIA_EXTENSIONS = (
    ".mp3",
    ".wav",
    ".mp4",
    ".mov",
    ".avi",
    ".mkv",
    ".flac",
    ".m4a",
    ".aac",
    ".ogg",
    ".wma",
    ".flv",
    ".webm",
)

# Samples per second of the WAV, which has one channel and two bytes in each sample
RATE = 16000
TO_WAV = ("aformat", f"sample_fmts=s16:sample_rates={RATE}:channel_layouts=mono")
# A WAV writes its size with 32 bits, and that includes 36 bytes of its header
MOST_SAMPLES = (2**32 - 1 - 36) // 2

# How the files of each format start, to tell a damaged one from something else
KNOWN_START = re.compile(
    rb"....(ftyp|moov|mdat|wide|free|skip)"  # MP4, MOV and M4A
    rb"|RIFF|OggS|fLaC|FLV"
    rb"|\x1a\x45\xdf\xa3|\x30\x26\xb2\x75"  # MKV and WebM, WMA
    rb"|ID3|\xff[\xe2-\xfd]",  # MP3 and AAC
    re.DOTALL,
)


class ExtractionError(Exception):
    """The audio could not be extracted. The message is for the user."""


class ExtractionCancelled(Exception):
    """Whoever asked for the audio does not want it any more."""


@dataclass(frozen=True)
class ExtractedAudio:
    """A mono WAV of 16 kHz and 16 bits, with its length in seconds."""

    path: Path
    duration: float
    warnings: tuple[str, ...] = ()


def extract_audio(
    source: str | Path,
    target: str | Path,
    *,
    normalize: bool = False,
    cancelled: Callable[[], bool] = lambda: False,
    on_progress: Callable[[float], None] | None = None,
) -> ExtractedAudio:
    """Write the audio of ``source`` to ``target``, which only appears when complete.

    Each sound keeps its second of the video, with silence where the file has none.
    ``normalize`` raises the voice of a quiet recording and takes 25 times as long.
    ``cancelled`` is asked all the time, and ``on_progress`` gets how much of the file
    has been read, from 0 to 1.
    """
    source, target = Path(source), Path(target)
    warnings: list[str] = []
    with _open(source) as file:
        reader = _Reader(file, source.suffix.lower(), cancelled)
        # A playlist could take FFmpeg to the network or to any other file
        nowhere_else = {"protocol_whitelist": ""}
        try:
            with av.open(
                reader, "r", options=nowhere_else, metadata_errors="replace"
            ) as container:
                reader.check()
                track = _choose_track(container, warnings)
                pieces = _place(
                    _convert(_decode(container, track, reader, warnings)),
                    container.start_time,
                    jumps=bool(container.format.flags & Flags.ts_discont.value),
                )
                if normalize:
                    pieces = _normalize(pieces)
                duration = _write(_watch(pieces, reader, on_progress), target)
                declared = _declared_duration(container, track, reader)
        except FFmpegError as error:
            reader.check()
            raise ExtractionError(_explain(reader.start)) from error

    if declared - duration > 1:
        warnings.append(
            f"The file lasts {_clock(declared)}, but its audio ends at"
            f" {_clock(duration)}. It may be incomplete."
        )
    if on_progress:
        on_progress(1.0)
    return ExtractedAudio(target, duration, tuple(warnings))


class _Reader:
    """The file as FFmpeg gets it: something to read from, without a path.

    With the path, it would take some names for an address or for a series of pictures,
    and it could not open those that are not in UTF-8.
    """

    def __init__(
        self, file: BinaryIO, extension: str, cancelled: Callable[[], bool]
    ) -> None:
        self._file = file
        self._cancelled = cancelled
        self._stopped = False
        self._error: OSError | None = None
        # An MP3 that has lost its beginning is only known by its extension. With
        # others, such as .txt, FFmpeg would see pictures in any text
        self.name = f"source{extension if extension in MEDIA_EXTENSIONS else ''}"
        self.size = os.fstat(file.fileno()).st_size
        self.start = self.read(1024)
        file.seek(0)

    def read(self, size: int) -> bytes:
        """Read, or say that the file ends here: FFmpeg goes on after an exception."""
        self._stopped = self._stopped or self._cancelled()
        if self._stopped or self._error:
            return b""
        try:
            return self._file.read(size)
        except OSError as error:
            self._error = error
            return b""

    def seek(self, offset: int, whence: int) -> int:
        """Move, or keep quiet if FFmpeg wants to know how big the file is.

        It would correct with that the duration that the file declares, and then a cut
        recording looks like a short one. An MP3 is the only one that needs it.
        """
        if whence == os.SEEK_END:
            # What it asks for is the place of the last byte
            return self.size - 1 if self.name.endswith(".mp3") else -1
        return self._file.seek(min(offset, self.size)) if offset >= 0 else -1

    def tell(self) -> int:
        return self._file.tell()

    def check(self) -> None:
        """Raise what ``read`` could not."""
        if self._stopped or self._cancelled():
            raise ExtractionCancelled
        if self._error:
            raise ExtractionError(_unreadable(self._error)) from self._error


def _open(source: Path) -> BinaryIO:
    try:
        status = source.stat()
        # Opening a pipe would wait until somebody writes in it
        if not stat.S_ISREG(status.st_mode):
            raise ExtractionError("This is not a file, but a folder or a device.")
        if not status.st_size:
            raise ExtractionError(
                "The file is empty. Its recording, its copy or its download may have"
                " failed."
            )
        return source.open("rb")
    except FileNotFoundError as error:
        raise ExtractionError(
            "The file does not exist. It may have been moved, renamed or deleted."
        ) from error
    except OSError as error:
        raise ExtractionError(_unreadable(error)) from error


def _unreadable(error: OSError) -> str:
    return (
        f"The file cannot be read ({error.strerror}). Check its permissions and the"
        " disk where it is."
    )


def _explain(start: bytes) -> str:
    """Tell why FFmpeg cannot read a file that starts like this."""
    if KNOWN_START.match(start):
        return (
            "The file is damaged or incomplete, or it is protected against copying."
            " Try with another copy."
        )
    if not re.search(rb"[\x00-\x08\x0e-\x1f]", start):
        return (
            "This file contains text, not audio or video. If it comes from a website,"
            " its download may have failed."
        )
    return "This is not an audio or video file, or its format is not known."


def _choose_track(container: InputContainer, warnings: list[str]) -> AudioStream:
    """Take the default track, or the first one, among those that can be read."""
    tracks = container.streams.audio
    if not tracks:
        raise ExtractionError("This file has no audio, so there is nothing to extract.")
    # Whatever its type says, a track has no context if nothing can decode it
    readable = [track for track in tracks if track.codec_context]
    if not readable:
        raise ExtractionError(
            "The audio of this file has a format that cannot be read. Convert it to"
            " MP3 or WAV with another program."
        )
    chosen = next(
        (track for track in readable if track.disposition & Disposition.default),
        readable[0],
    )
    if len(tracks) > 1:
        language, title = (
            shorten(chosen.metadata.get(key, ""), 60, placeholder="…")
            for key in ("language", "title")
        )
        details = ["" if language == "und" else language, title and f'"{title}"']
        known = ", ".join(filter(None, details))
        warnings.append(
            f"The file has {len(tracks)} audio tracks, and only track"
            f" {tracks.index(chosen) + 1}{f' ({known})' if known else ''} was used."
        )
    for stream in container.streams:
        if stream is not chosen:
            stream.discard = Discard.all
    return chosen


def _decode(
    container: InputContainer, track: AudioStream, reader: _Reader, warnings: list[str]
) -> Iterator[AudioFrame]:
    """Read the track as far as possible, and pass over what is damaged."""
    failure: FFmpegError | None = None
    damaged = False
    # The seconds that sound, and the bytes that can and cannot be decoded
    heard, right, wrong = 0.0, 0, 0
    place = -1
    while place < reader.tell():
        place = reader.tell()
        try:
            for packet in container.demux(track):
                try:
                    frames = packet.decode()
                except FFmpegError as error:
                    failure = error
                    wrong += packet.size
                    continue
                right += packet.size
                for frame in frames:
                    heard += frame.samples / frame.sample_rate
                    yield frame
            break
        except FFmpegError as error:
            # It gives up after 64 kB without sense, such as those that a download has
            # left empty. Asked again it goes on from there, so ask while it advances
            failure, damaged = error, True
        except IndexError:
            # PyAV stumbles at the very end if a track has appeared on the way
            break
    # In a protected recording, a piece seems to be right now and then
    if failure and right <= wrong / 10:
        raise failure
    # A second or more, by its bytes: a damaged packet does not say how long it lasts
    if damaged or wrong * heard > right:
        warnings.append(
            "Part of the file is damaged, so some of the audio may be missing."
        )


def _convert(frames: Iterable[AudioFrame]) -> Iterator[AudioFrame]:
    """Turn any sound into the one of the WAV, even if it changes half way."""

    def shape(frame: AudioFrame) -> tuple[AudioLayout, str, int, object]:
        return frame.layout, frame.format.name, frame.sample_rate, frame.time_base

    for (layout, *_), alike in groupby(frames, shape):
        steps = [TO_WAV]
        if unusual := re.match(r"\d+ channels|ambisonic (\d+)", layout.name):
            # FFmpeg only mixes the usual layouts. It refuses others, or guesses where
            # each microphone was and leaves some out, so here all of them count the
            # same. In a video in 360 degrees, the first channel hears all around and
            # the rest of the sphere adds nothing. After it there can be a narrator
            sphere = (int(unusual[1] or 0) + 1) ** 2
            used = [0, *range(sphere, layout.nb_channels)]
            mix = "+".join(f"c{channel}" for channel in used)
            steps = [("pan", f"mono|c0<{mix}"), TO_WAV]
        yield from _filter(alike, *steps)


def _filter(
    frames: Iterable[AudioFrame], *steps: tuple[str, str]
) -> Iterator[AudioFrame]:
    """Pass some frames, all of them alike, through some filters of FFmpeg."""
    frames = iter(frames)
    first = next(frames, None)
    if first is None:
        return
    graph = Graph()
    entrance = graph.add_abuffer(
        sample_rate=first.sample_rate,
        format=first.format,
        layout=first.layout,
        time_base=first.time_base,
    )
    filters = [graph.add(name, arguments) for name, arguments in steps]
    graph.link_nodes(entrance, *filters, graph.add("abuffersink")).configure()
    try:
        for frame in chain([first], frames, [None]):
            graph.push(frame)
            # This is how it says that it needs more, or that there is nothing left
            with suppress(BlockingIOError, EOFError):
                while True:
                    yield cast(AudioFrame, graph.pull())
    finally:
        # The graph and its filters hold each other, so their memory, 27 MB when it
        # normalizes, would wait for the garbage collector. PyAV 19.2 solves it
        for links in gc.get_referents(graph):
            if isinstance(links, dict | list):
                links.clear()


def _place(
    frames: Iterable[AudioFrame], start: int | None, *, jumps: bool
) -> Iterator[bytes]:
    """Put each piece at its second, counting from the ``start`` of the file.

    That one is in microseconds, and is seldom zero: many encoders put something before
    the sound. No piece is ever cut, not even if its time says that it overlaps another.
    """
    origin = position = 0
    previous: float | None = None
    for frame in frames:
        hole = 0
        if (time := frame.time) is not None:
            if previous is None:
                origin = time if start is None else min(time, start / av.time_base)
                previous = time
            hole = round((time - origin) * RATE) - position
            # Where two recordings have been joined, the clock goes back or, in some
            # formats, anywhere. The ffmpeg program also allows them ten seconds
            if time < previous or (jumps and position and hole > 10 * RATE):
                origin += hole / RATE
                hole = 0
            previous = time
        # Less than that is only what each program rounds
        hole = hole if hole > RATE / 20 else 0
        position += hole + frame.samples
        if position > MOST_SAMPLES:
            raise ExtractionError(
                "The recording is longer than 37 hours, which is the most that can be"
                " extracted. Cut it into parts."
            )
        for done in range(0, hole, RATE):
            yield bytes(2 * min(RATE, hole - done))
        yield _samples(frame)


def _normalize(pieces: Iterable[bytes]) -> Iterator[bytes]:
    """Bring the voice to -16 LUFS, as Apple asks of a podcast, in one pass."""

    def frames() -> Iterator[AudioFrame]:
        for piece in pieces:
            frame = AudioFrame("s16", "mono", len(piece) // 2)
            frame.planes[0].update(piece)
            frame.sample_rate = RATE
            yield frame

    return map(
        _samples, _filter(frames(), ("loudnorm", "I=-16:TP=-1.5:LRA=11"), TO_WAV)
    )


def _samples(frame: AudioFrame) -> bytes:
    # The plane can be longer than what it holds
    return bytes(frame.planes[0])[: 2 * frame.samples]


def _watch(
    pieces: Iterable[bytes],
    reader: _Reader,
    on_progress: Callable[[float], None] | None,
) -> Iterator[bytes]:
    """Stop if nobody wants the audio, and tell each hundredth of the file."""
    told = 0.0
    for piece in pieces:
        reader.check()
        yield piece
        done = reader.tell() / reader.size
        if on_progress and told + 0.01 <= done < 1:
            on_progress(done)
            told = done
    reader.check()


def _write(pieces: Iterable[bytes], target: Path) -> float:
    """Save the pieces, with another name until they are all there. Tell the seconds."""
    partial = target.with_name(f"{target.name}.part")
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            with wave.open(str(partial), "wb") as wav:
                wav.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
                for piece in pieces:
                    wav.writeframesraw(piece)
                samples = wav.getnframes()
            os.replace(partial, target)
        finally:
            partial.unlink(missing_ok=True)
    except FFmpegError:
        # Some are also an OSError, but they come from reading
        raise
    except OSError as error:
        if error.errno == errno.ENOSPC:
            raise ExtractionError(
                "The audio does not fit on the disk: it takes 115 MB for each hour."
                " Free some space and try again."
            ) from error
        raise ExtractionError(
            f"The audio could not be saved in {target.parent} ({error.strerror})."
        ) from error
    return samples / RATE


def _declared_duration(
    container: InputContainer, track: AudioStream, reader: _Reader
) -> float:
    """Tell how long the audio should last, or zero if the file does not say it."""
    duration = (container.duration or 0) / av.time_base
    if track.duration and track.time_base:
        end = float(((track.start_time or 0) + track.duration) * track.time_base)
        duration = end - (container.start_time or 0) / av.time_base
    # The bytes of a second
    second = (track.codec_context.bit_rate or 0) / 8
    if container.format.name == "wav" and second:
        # FFmpeg only counts what there is. The header says what there should be, except
        # if whoever wrote it did not know it yet: then it is zero, or more than 2 GB
        size = int.from_bytes(reader.start[4:8], "little") + 8
        return size / second if reader.size + second < size < 2**31 - 2**16 else 0
    if container.format.name == "mp3" and duration * second < reader.size + second:
        # Nothing is missing, or it has no header and FFmpeg has guessed from the size
        return 0
    return duration


def _clock(seconds: float) -> str:
    minutes, rest = divmod(round(seconds), 60)
    return f"{minutes // 60}:{minutes % 60:02}:{rest:02}"
