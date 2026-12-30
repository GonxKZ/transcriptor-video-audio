"""What the extraction says when it cannot give the audio, or not all of it."""

import errno
import io
import os
import socket
import subprocess
import sys
import time
from contextlib import suppress
from itertools import chain, repeat
from pathlib import Path

import numpy as np
import pytest

from transcriptor.audio.extraction import (
    MEDIA_EXTENSIONS,
    ExtractionCancelled,
    ExtractionError,
    extract_audio,
)

from .media.containers.samples import (
    FOLDER,
    Track,
    falling_whistle,
    find,
    read,
    whistle,
    write,
)

MP4 = (FOLDER / "whistle.mp4").read_bytes()
# The spatial audio of the latest phones, with its own name and its own description
APAC = MP4.replace(b"mp4a", b"apac").replace(b"esds", b"dapa")
NOISE = np.random.default_rng(0).bytes(20_000)
# An MP3 that begins with the first sound, without telling how long it lasts
WITHOUT_HEADER = {"write_xing": "0", "id3v2_version": "0"}

on_linux = pytest.mark.skipif(sys.platform != "linux", reason="It is done with Linux")


@pytest.fixture(autouse=True)
def no_programs(monkeypatch: pytest.MonkeyPatch) -> None:
    """A computer where no FFmpeg is installed."""
    monkeypatch.setenv("PATH", "")


@pytest.fixture
def target(tmp_path: Path) -> Path:
    """A WAV in a folder that does not exist yet."""
    return tmp_path / "work" / "audio.wav"


@pytest.mark.parametrize(
    ("name", "content", "message"),
    [
        ("empty.mp3", b"", "is empty"),
        ("noise.mp4", NOISE, "is not an audio or video file"),
        ("noise.mp3", NOISE, "is not an audio or video file"),
        ("minutes.wav", "Acta de la reunión.\n".encode() * 100, "contains text"),
        ("cut.mp4", MP4[: len(MP4) // 2], "is damaged or incomplete"),
        ("new.mp4", APAC, "a format that cannot be read"),
    ],
)
def test_the_error_says_what_is_wrong_with_the_file(
    tmp_path: Path, target: Path, name: str, content: bytes, message: str
) -> None:
    source = tmp_path / name
    source.write_bytes(content)

    with pytest.raises(ExtractionError, match=message):
        extract_audio(source, target)

    assert not target.parent.exists()


def test_a_video_without_audio_is_told(tmp_path: Path, target: Path) -> None:
    source = write(tmp_path / "screen.mp4", video=1)

    with pytest.raises(ExtractionError, match="has no audio"):
        extract_audio(source, target)

    assert not target.parent.exists()


def test_a_file_that_is_not_there_is_told(tmp_path: Path, target: Path) -> None:
    with pytest.raises(ExtractionError, match="does not exist"):
        extract_audio(tmp_path / "missing.mp4", target)
    with pytest.raises(ExtractionError, match="is not a file"):
        extract_audio(tmp_path, target)

    assert not target.parent.exists()


@on_linux
def test_a_full_disk_is_told(target: Path) -> None:
    target.parent.mkdir()
    # Linux answers that there is no space left to whoever writes in this device
    (target.parent / "audio.wav.part").symlink_to("/dev/full")

    with pytest.raises(ExtractionError, match="does not fit on the disk"):
        extract_audio(FOLDER / "whistle.wav", target)

    assert list(target.parent.iterdir()) == []


def test_a_folder_that_cannot_be_written_is_told(tmp_path: Path) -> None:
    (tmp_path / "file").touch()

    with pytest.raises(ExtractionError, match="could not be saved"):
        extract_audio(FOLDER / "whistle.wav", tmp_path / "file" / "audio.wav")


@pytest.mark.parametrize("read_before", [0, 40_000])
def test_a_disk_that_goes_away_is_told(
    monkeypatch: pytest.MonkeyPatch, target: Path, read_before: int
) -> None:
    class Unplugged(io.FileIO):
        def read(self, size: int | None = -1, /) -> bytes:
            if self.tell() >= read_before:
                raise OSError(errno.EIO, "Input/output error")
            return super().read(size) or b""

    def unplug(path: Path, _mode: str) -> Unplugged:
        return Unplugged(path)

    monkeypatch.setattr(Path, "open", unplug)

    with pytest.raises(ExtractionError, match=r"cannot be read \(Input/output error\)"):
        extract_audio(FOLDER / "whistle.wav", target)

    assert list(target.parent.glob("*")) == []


def test_a_recording_with_an_impossible_clock_does_not_fill_the_disk(
    tmp_path: Path, target: Path
) -> None:
    sounds = [(0, whistle()), (1e6, falling_whistle())]
    source = write(tmp_path / "clock.mkv", Track(sounds))

    with pytest.raises(ExtractionError, match="37 hours"):
        extract_audio(source, target)

    assert list(target.parent.iterdir()) == []


def cut_in_half(path: Path) -> Path:
    whole = path.read_bytes()
    path.write_bytes(whole[: len(whole) // 2])
    return path


@pytest.mark.parametrize(
    ("extension", "codec", "video", "options"),
    [
        (".mkv", "aac", 12, {}),
        (".webm", "libopus", 0, {}),
        (".flv", "aac", 12, {}),
        (".avi", "libmp3lame", 12, {}),
        (".mp4", "aac", 0, {"movflags": "faststart"}),
        (".wma", "wmav2", 0, {}),
        (".mp3", "libmp3lame", 0, {}),
        (".flac", "flac", 0, {}),
        (".wav", "pcm_s16le", 0, {}),
    ],
)
def test_a_recording_cut_in_half_is_used_and_told(
    tmp_path: Path,
    target: Path,
    extension: str,
    codec: str,
    video: float,
    options: dict[str, str],
) -> None:
    track = Track([(0, whistle(12))], codec)
    source = write(tmp_path / f"talk{extension}", track, video=video, options=options)

    audio = extract_audio(cut_in_half(source), target)

    assert 3 < audio.duration < 9
    [warning] = audio.warnings
    assert "The file lasts 0:00:12, but its audio ends at 0:00:0" in warning


@pytest.mark.parametrize(
    ("extension", "codec", "options"),
    [
        (".mp3", "libmp3lame", WITHOUT_HEADER),
        (".aac", "aac", {}),
        (".ogg", "libopus", {}),
    ],
)
def test_a_cut_recording_that_never_said_its_length_goes_unnoticed(
    tmp_path: Path, target: Path, extension: str, codec: str, options: dict[str, str]
) -> None:
    """Nobody could know it. docs/formatos-de-entrada.md tells which ones they are."""
    track = Track([(0, whistle(12))], codec)
    source = write(tmp_path / f"talk{extension}", track, options=options)

    audio = extract_audio(cut_in_half(source), target)

    assert 3 < audio.duration < 9
    assert audio.warnings == ()


def test_the_length_that_an_mp3_never_said_is_not_missed(
    tmp_path: Path, target: Path
) -> None:
    """Its size makes it seem twice as long, because the silence takes less room."""
    quiet, loud = np.zeros(16000 * 20, np.float32), whistle(20)
    parts = [
        write(
            tmp_path / f"{rate}.mp3",
            Track([(0, sound)], "libmp3lame", bit_rate=rate),
            options=WITHOUT_HEADER,
        ).read_bytes()
        for sound, rate in ((quiet, 16000), (loud, 128000))
    ]
    source = tmp_path / "talk.mp3"
    source.write_bytes(b"".join(parts))

    audio = extract_audio(source, target)

    assert audio.duration == pytest.approx(40, abs=0.5)
    assert audio.warnings == ()


def test_a_damaged_part_stays_silent_and_is_told(tmp_path: Path, target: Path) -> None:
    track = Track([(0, whistle(6)), (6, falling_whistle())], "aac", bit_rate=64000)
    source = write(tmp_path / "talk.mp4", track, video=8)
    whole = bytearray(source.read_bytes())
    # Each second takes 8000 bytes, so this is two and a half of the first sound
    start = whole.index(b"mdat") + 20_000
    whole[start : start + 20_000] = NOISE
    source.write_bytes(whole)

    audio = extract_audio(source, target)

    assert find(falling_whistle(), read(target)) == pytest.approx(6, abs=0.1)
    [warning] = audio.warnings
    assert "is damaged" in warning


@pytest.mark.parametrize(
    ("name", "codec"), [("talk.ogg", "libopus"), ("talk.mp3", "libmp3lame")]
)
def test_what_comes_after_an_unreadable_part_is_not_lost(
    tmp_path: Path, target: Path, name: str, codec: str
) -> None:
    """FFmpeg gives up after 64 kB without sense, and a failed download leaves more."""
    sounds = [(0, whistle(3, 48000)), (3, falling_whistle(rate=48000))]
    source = write(tmp_path / name, Track(sounds, codec, 48000))
    whole = source.read_bytes()
    hole = len(whole) // 4
    source.write_bytes(whole[:hole] + bytes(300_000) + whole[hole:])

    audio = extract_audio(source, target)

    assert find(falling_whistle(), read(target)) == pytest.approx(3, abs=0.1)
    [warning] = audio.warnings
    assert "is damaged" in warning


def test_a_protected_recording_is_told(tmp_path: Path, target: Path) -> None:
    # Everything is right, except the picture and the sound themselves
    start, end = MP4.index(b"mdat") + 4, MP4.index(b"moov") - 4
    source = tmp_path / "bought.mp4"
    source.write_bytes(MP4[:start] + NOISE[: end - start] + MP4[end:])

    with pytest.raises(ExtractionError, match="protected"):
        extract_audio(source, target)

    assert list(target.parent.iterdir()) == []


@pytest.mark.parametrize("points_to", ["the network", "a file"])
@pytest.mark.parametrize(
    "playlist",
    [
        "#EXTM3U\n#EXT-X-TARGETDURATION:2\n#EXTINF:2,\n{}\n#EXT-X-ENDLIST\n",
        "ffconcat version 1.0\nfile '{}'\n",
    ],
    ids=["hls", "concat"],
)
def test_a_playlist_opens_neither_the_network_nor_other_files(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    target: Path,
    playlist: str,
    points_to: str,
) -> None:
    (tmp_path / "private.wav").write_bytes((FOLDER / "whistle.wav").read_bytes())
    # FFmpeg would look for it from here, because it does not know where the list is
    monkeypatch.chdir(tmp_path)
    source = tmp_path / "video.mp4"

    with socket.create_server(("127.0.0.1", 0)) as server:
        address = f"http://127.0.0.1:{server.getsockname()[1]}/private.wav"
        source.write_text(
            playlist.format(address if points_to == "the network" else "private.wav")
        )
        with pytest.raises(ExtractionError, match="contains text"):
            extract_audio(source, target)

        server.setblocking(False)
        with pytest.raises(BlockingIOError):
            server.accept()


def test_no_file_makes_the_program_listen_to_the_network(
    tmp_path: Path, target: Path
) -> None:
    """An SDP asks for that, and FFmpeg would wait for the sound for 20 seconds."""
    source = tmp_path / "video.mp4"
    source.write_text("v=0\nc=IN IP4 127.0.0.1\nt=0 0\nm=audio 50004 RTP/AVP 0\n")
    start = time.monotonic()

    with pytest.raises(ExtractionError, match="contains text"):
        extract_audio(source, target)

    assert time.monotonic() - start < 5


@pytest.mark.parametrize("extension", MEDIA_EXTENSIONS)
def test_no_corrupted_file_ends_in_an_unknown_error(
    tmp_path: Path, target: Path, extension: str
) -> None:
    dice = np.random.default_rng(0)
    whole = np.fromfile(FOLDER / f"whistle{extension}", np.uint8)
    source = tmp_path / f"corrupted{extension}"
    for _ in range(20):
        corrupted = whole.copy()
        # Half of the changes fall on the first kilobyte, which describes the rest
        places = dice.integers([1000, len(whole)], size=(5, 2)).ravel()
        corrupted[places] = dice.integers(256, size=places.size)
        corrupted.tofile(source)
        with suppress(ExtractionError):
            audio = extract_audio(source, target)
            assert len(read(target)) == round(audio.duration * 16000)
            target.unlink()
        assert list(target.parent.glob("*")) == []


@pytest.fixture(scope="module")
def one_hour(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The same minute of whistle, sixty times."""
    path = tmp_path_factory.mktemp("long") / "talk.mp3"
    minute = Track([(0, whistle(60))], "libmp3lame", bit_rate=32000)
    path.write_bytes(write(path, minute, options=WITHOUT_HEADER).read_bytes() * 60)
    return path


def test_nothing_is_written_if_nobody_wants_it(tmp_path: Path, target: Path) -> None:
    """Also before the first sound, when the file looks as if it had none."""
    late = Track([(8, whistle(rate=48000))], "libopus", 48000)
    other = Track([(0, whistle(8, 48000))], "libopus", 48000, bit_rate=256000)
    source = write(tmp_path / "film.webm", late, other)

    for before in range(10):
        answers = chain(repeat(False, before), repeat(True))
        with pytest.raises(ExtractionCancelled):
            extract_audio(source, target, cancelled=answers.__next__)

    assert list(target.parent.glob("*")) == []


def test_cancelling_an_hour_half_way_is_immediate(one_hour: Path, target: Path) -> None:
    progress: list[float] = []
    asked: list[float] = []

    def cancelled() -> bool:
        if progress and progress[-1] >= 0.5:
            asked.append(time.monotonic())
        return bool(asked)

    with pytest.raises(ExtractionCancelled):
        extract_audio(
            one_hour, target, cancelled=cancelled, on_progress=progress.append
        )

    assert time.monotonic() - asked[0] < 1
    assert progress[-1] < 0.6
    assert list(target.parent.iterdir()) == []


def test_cancelling_also_works_where_there_is_no_sound(
    tmp_path: Path, target: Path
) -> None:
    """A film can have sound only at the beginning, and the rest takes long to read."""
    source = write(tmp_path / "film.ts", Track([(0, whistle())], "aac"))
    nothing = b"\x47\x1f\xff\x10" + b"\xff" * 184
    source.write_bytes(source.read_bytes() + nothing * 40_000)
    answers = chain(repeat(False, 100), repeat(True))

    with pytest.raises(ExtractionCancelled):
        extract_audio(source, target, cancelled=answers.__next__)

    assert list(target.parent.glob("*")) == []


@on_linux
def test_a_picture_that_starts_later_does_not_break_the_reading(
    tmp_path: Path, target: Path
) -> None:
    """PyAV reads past the end of its list of tracks, so here Linux fills the memory."""
    source = write(tmp_path / "a.flv", Track([(0, whistle(8, 44100))], "aac", 44100))
    picture = write(tmp_path / "b.flv", video=2).read_bytes()
    # The header, which only goes at the beginning, takes 13 bytes
    source.write_bytes(source.read_bytes() + picture[13:])
    dirty = {"GLIBC_TUNABLES": "glibc.malloc.tcache_count=0:glibc.malloc.perturb=1"}
    code = (
        "import sys, transcriptor.audio.extraction as e; e.extract_audio(*sys.argv[1:])"
    )

    subprocess.run(
        [sys.executable, "-c", code, source, target],
        env=os.environ | dirty,
        timeout=100,
        check=True,
    )

    assert find(whistle(8), read(target)) == pytest.approx(0, abs=0.1)


@on_linux
def test_an_hour_takes_less_than_100_mb_of_memory(one_hour: Path, target: Path) -> None:
    code = """
import re, sys
from transcriptor.audio.extraction import extract_audio

def most_memory():
    status = open("/proc/self/status").read()
    return int(re.search(r"VmHWM:\\s+(\\d+) kB", status)[1]) / 1000

before = most_memory()
audio = extract_audio(*sys.argv[1:])
print(audio.duration, most_memory() - before)
"""
    run = subprocess.run(
        [sys.executable, "-c", code, one_hour, target],
        capture_output=True,
        text=True,
        timeout=300,
        check=True,
    )
    seconds, megabytes = map(float, run.stdout.split())

    assert seconds == pytest.approx(3600, abs=10)
    assert megabytes < 100
