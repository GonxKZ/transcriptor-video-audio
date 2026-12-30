"""Turning any audio or video file into the WAV that the engine reads."""

import gc
import json
import re
import struct
import sys
from pathlib import Path

import av
import av.filter
import numpy as np
import pytest
from av.filter import Graph

from transcriptor.audio.extraction import MEDIA_EXTENSIONS, extract_audio

from .media.containers.samples import (
    FOLDER,
    Samples,
    Track,
    create,
    falling_whistle,
    find,
    read,
    whistle,
    write,
    write_wav,
)


@pytest.fixture(autouse=True)
def no_programs(monkeypatch: pytest.MonkeyPatch) -> None:
    """A computer where no FFmpeg is installed."""
    monkeypatch.setenv("PATH", "")


@pytest.fixture
def target(tmp_path: Path) -> Path:
    """A WAV in a folder that does not exist yet."""
    return tmp_path / "work" / "audio.wav"


@pytest.mark.parametrize("extension", MEDIA_EXTENSIONS)
def test_every_accepted_format_gives_its_sound(target: Path, extension: str) -> None:
    audio = extract_audio(FOLDER / f"whistle{extension}", target)

    assert audio.path == target
    assert audio.warnings == ()
    assert audio.duration == pytest.approx(2.25, abs=0.15)
    assert len(read(target)) == round(audio.duration * 16000)
    assert find(whistle(), read(target)) == pytest.approx(0, abs=0.1)
    assert [file.name for file in target.parent.iterdir()] == ["audio.wav"]


def test_the_guide_lists_the_same_formats() -> None:
    guide = Path(__file__).parents[1] / "docs" / "formatos-de-entrada.md"
    listed = re.findall(r"^\| `(\.\w+)` \|", guide.read_text(encoding="utf-8"), re.M)

    assert sorted(listed) == sorted(MEDIA_EXTENSIONS)


def test_the_progress_only_goes_forward_and_ends_at_one(
    tmp_path: Path, target: Path
) -> None:
    source = write(tmp_path / "talk.mp4", Track([(0, whistle(30))]), video=30)
    progress: list[float] = []

    extract_audio(source, target, on_progress=progress.append)

    assert progress == sorted(progress)
    assert progress[0] < 0.2
    assert progress[-1] == 1.0
    # Enough to move a bar, but not one for each of the 470 pieces of the file
    assert 10 < len(progress) <= 101


def test_the_default_track_is_used_and_told(tmp_path: Path, target: Path) -> None:
    source = write(
        tmp_path / "film.mkv",
        Track([(0, falling_whistle())], language="eng"),
        Track([(0, whistle())], language="spa", title="Doblaje", default=True),
        video=2,
    )

    audio = extract_audio(source, target)

    assert find(whistle(), read(target)) == pytest.approx(0, abs=0.01)
    assert audio.warnings == (
        'The file has 2 audio tracks, and only track 2 (spa, "Doblaje") was used.',
    )


def test_the_first_track_is_used_if_none_is_the_default(
    tmp_path: Path, target: Path
) -> None:
    source = write(
        tmp_path / "screen.mkv",
        Track([(0, whistle())]),
        Track([(0, falling_whistle())]),
        video=2,
        options={"default_mode": "passthrough"},
    )

    audio = extract_audio(source, target)

    assert find(whistle(), read(target)) == pytest.approx(0, abs=0.01)
    assert audio.warnings == (
        "The file has 2 audio tracks, and only track 1 was used.",
    )


def test_a_track_that_nobody_can_read_is_passed_over(
    tmp_path: Path, target: Path
) -> None:
    """The latest phones also record the sound in a format of their own."""
    source = write(
        tmp_path / "phone.mp4",
        Track([(0, falling_whistle())], codec="aac", default=True),
        Track([(0, whistle())], codec="aac"),
        video=2,
    )
    video, name, rest = source.read_bytes().partition(b"mp4a")
    assert name
    source.write_bytes(video + b"apac" + rest.replace(b"esds", b"dapa", 1))

    audio = extract_audio(source, target)

    assert find(whistle(), read(target)) == pytest.approx(0, abs=0.1)
    assert audio.warnings == (
        "The file has 2 audio tracks, and only track 2 was used.",
    )


@pytest.mark.parametrize(
    ("extension", "codec"),
    [(".mp4", "aac"), (".mkv", "aac"), (".flv", "aac"), (".webm", "libopus")],
)
def test_each_sound_stays_at_its_second_of_the_video(
    tmp_path: Path, target: Path, extension: str, codec: str
) -> None:
    sounds = [(2, whistle()), (6, falling_whistle())]
    source = write(tmp_path / f"call{extension}", Track(sounds, codec), video=8)

    audio = extract_audio(source, target)

    assert find(whistle(), read(target)) == pytest.approx(2, abs=0.1)
    assert find(falling_whistle(), read(target)) == pytest.approx(6, abs=0.1)
    assert audio.warnings == ()


@pytest.mark.parametrize(
    ("extension", "codec", "rate"),
    [(".mp3", "libmp3lame", 16000), (".webm", "libopus", 48000)],
)
def test_what_an_encoder_adds_at_the_beginning_is_not_a_delay(
    tmp_path: Path, target: Path, extension: str, codec: str, rate: int
) -> None:
    """It is 0.069 seconds in this MP3, and 0.013 in the WebM."""
    track = Track([(0, whistle(rate=rate))], codec, rate)

    extract_audio(write(tmp_path / f"voice{extension}", track), target)

    assert find(whistle(), read(target)) == pytest.approx(0, abs=0.005)


@pytest.mark.parametrize("clock", ["starts again", "jumps an hour"])
def test_the_clock_of_a_broadcast_can_change(
    tmp_path: Path, target: Path, clock: str
) -> None:
    """A recording made of pieces, each with its own clock, is heard without holes."""
    source = tmp_path / "broadcast.ts"
    if clock == "starts again":
        first = write(tmp_path / "1.ts", Track([(0, whistle())], "aac"))
        second = write(tmp_path / "2.ts", Track([(0, falling_whistle())], "aac"))
        source.write_bytes(first.read_bytes() + second.read_bytes())
    else:
        write(source, Track([(0, whistle()), (3600, falling_whistle())], "aac"))

    audio = extract_audio(source, target)

    assert audio.duration == pytest.approx(4.2, abs=0.2)
    assert find(whistle(), read(target)) == pytest.approx(0, abs=0.1)
    assert find(falling_whistle(), read(target)) == pytest.approx(2.1, abs=0.1)


def test_a_broadcast_whose_sound_starts_late_keeps_the_delay(
    tmp_path: Path, target: Path
) -> None:
    """More than ten seconds are another clock in the middle, but not at the start."""
    source = write(tmp_path / "late.ts", Track([(12, whistle())], "aac"), video=14)

    extract_audio(source, target)

    assert find(whistle(), read(target)) == pytest.approx(12, abs=0.1)


@pytest.mark.parametrize("normalize", [False, True])
@pytest.mark.parametrize("seconds", [0, 0.05])
def test_a_recording_with_almost_nothing_is_not_a_failure(
    tmp_path: Path, target: Path, seconds: float, normalize: bool
) -> None:
    click = whistle()[: round(seconds * 16000), None]
    source = write_wav(tmp_path / "click.wav", click)

    audio = extract_audio(source, target, normalize=normalize)

    assert audio.duration == pytest.approx(seconds, abs=0.001)
    assert len(read(target)) == round(audio.duration * 16000)
    assert audio.warnings == ()


def test_a_song_that_has_lost_its_beginning_is_still_read(
    tmp_path: Path, target: Path
) -> None:
    """A download that stopped can leave zeros where something is missing."""
    song = Track([(0, whistle(10))], "libmp3lame", bit_rate=128000)
    source = write(tmp_path / "song.mp3", song)
    # FFmpeg only looks at the first megabyte to know what it is
    source.write_bytes(bytes(1_200_000) + source.read_bytes())

    audio = extract_audio(source, target)

    assert find(whistle(10), read(target)) == pytest.approx(0, abs=0.1)
    [warning] = audio.warnings
    assert "is damaged" in warning


on_linux = pytest.mark.skipif(
    sys.platform != "linux", reason="Other systems do not allow this name"
)


@pytest.mark.parametrize(
    "name",
    [
        "«Entrevista» de Íñigo y Zoë, 'final' 🎤 日本.mp4",
        pytest.param('dice "hola".mp4', marks=on_linux),
        # Latin-1, as in the disks that old cameras and computers wrote
        pytest.param("grabaci\udcf3n.mp4", marks=on_linux),
        # What FFmpeg would take for an address or for a series of files
        pytest.param("concat:one.mp4|two.mp4", marks=on_linux),
        pytest.param("%03d.mp4", marks=on_linux),
    ],
    ids=["accents", "quotes", "not-utf-8", "protocol", "pattern"],
)
def test_the_name_of_the_file_does_not_matter(
    tmp_path: Path, target: Path, name: str
) -> None:
    source = tmp_path / name
    source.write_bytes((FOLDER / "whistle.mp4").read_bytes())

    extract_audio(source, target)

    assert find(whistle(), read(target)) == pytest.approx(0, abs=0.1)


def test_a_title_in_an_old_encoding_does_not_matter(
    tmp_path: Path, target: Path
) -> None:
    source = tmp_path / "statement.wav"
    title = "Declaración".encode("latin-1") + b"\0"
    tag = b"INFOINAM" + struct.pack("<I", len(title)) + title
    whole = (FOLDER / "whistle.wav").read_bytes()
    whole += b"LIST" + struct.pack("<I", len(tag)) + tag
    source.write_bytes(whole[:4] + struct.pack("<I", len(whole) - 8) + whole[8:])

    extract_audio(source, target)

    assert find(whistle(), read(target)) == pytest.approx(0, abs=0.1)


@pytest.mark.parametrize(("microphones", "used"), [(3, 3), (6, 4), (10, 10)])
def test_every_microphone_of_a_recorder_is_heard(
    tmp_path: Path, target: Path, microphones: int, used: int
) -> None:
    channels = np.zeros((32000, microphones), np.float32)
    channels[:, used - 1] = whistle()

    extract_audio(write_wav(tmp_path / "table.wav", channels), target)

    loudest = np.abs(read(target)).max()
    assert loudest == pytest.approx(0.25 / microphones, rel=0.05)


def record(
    path: Path, codec: str, layout: str, channels: Samples, **options: str
) -> Path:
    """Write one column for each channel, saying where the sound of each comes from."""
    frame = av.AudioFrame.from_ndarray(channels.reshape(1, -1), "flt", layout)
    frame.sample_rate = 48000
    with create(path) as file:
        stream = file.add_stream(codec, 48000, options=options, layout=layout)
        file.mux(stream.encode(frame))
        file.mux(stream.encode(None))
    return path


def test_microphones_in_places_that_make_no_sense_are_heard(
    tmp_path: Path, target: Path
) -> None:
    """FFmpeg refuses to mix the first five of a cinema, which lack one at the back."""
    channels = np.zeros((96000, 5), np.float32)
    channels[:, 4] = whistle(rate=48000)
    source = tmp_path / "table.wav"
    record(source, "pcm_s16le", "FL+FR+FC+LFE+BL", channels)

    extract_audio(source, target)

    assert np.abs(read(target)).max() == pytest.approx(0.25 / 5, rel=0.05)


def test_a_video_in_360_degrees_is_heard_all_around(
    tmp_path: Path, target: Path
) -> None:
    channels = np.zeros((4 * 48000, 6), np.float32)
    # Somebody behind the camera. The first channel hears all around, and the fourth
    # hears the front, so there it is the opposite
    channels[:96000, 0] = whistle(rate=48000)
    channels[:96000, 3] = -channels[:96000, 0]
    # Then somebody tells what is seen, in the two channels that follow the sphere
    channels[96000:, 4:] = falling_whistle(rate=48000)[:, None]

    source = tmp_path / "sphere.webm"
    record(source, "libopus", "ambisonic 1+stereo", channels, mapping_family="2")

    extract_audio(source, target)

    assert find(whistle(), read(target)) == pytest.approx(0, abs=0.01)
    assert find(falling_whistle(), read(target)) == pytest.approx(2, abs=0.01)


def test_a_recording_that_turns_into_stereo_is_read_to_the_end(
    tmp_path: Path, target: Path
) -> None:
    plain = {"write_xing": "0", "id3v2_version": "0"}
    first = Track([(0, whistle())], codec="libmp3lame")
    second = Track([(0, falling_whistle())], codec="libmp3lame", layout="stereo")
    mono = write(tmp_path / "mono.mp3", first, options=plain)
    stereo = write(tmp_path / "stereo.mp3", second, options=plain)
    source = tmp_path / "joined.mp3"
    source.write_bytes(mono.read_bytes() + stereo.read_bytes())

    extract_audio(source, target)

    assert find(whistle(), read(target)) == pytest.approx(0, abs=0.1)
    assert find(falling_whistle(), read(target)) == pytest.approx(2.1, abs=0.15)


def loudness(path: Path) -> float:
    """Measure the loudness of a whole file as EBU R 128 says, in LUFS."""
    with av.open(path) as file:
        measured = av.filter.loudnorm.stats(
            "I=-16:TP=-1.5:LRA=11:print_format=json", file.streams.audio[0]
        )
    return float(json.loads(measured)["input_i"])


def test_nothing_of_a_normalization_stays_in_memory(target: Path) -> None:
    """It takes 27 MB. The garbage collector is off in the tests, so it cannot help."""

    def graphs() -> int:
        return sum(type(thing) is Graph for thing in gc.get_objects())

    before = graphs()

    extract_audio(FOLDER / "whistle.wav", target, normalize=True)

    assert graphs() == before


@pytest.mark.parametrize("normalize", [True, False])
def test_only_normalizing_raises_the_voice_of_a_quiet_interview(
    tmp_path: Path, target: Path, normalize: bool
) -> None:
    extract_audio(FOLDER / "interview.mp4", target)
    quiet = write_wav(tmp_path / "quiet.wav", read(target)[:, None] / 16)
    assert loudness(quiet) == pytest.approx(-39.4, abs=1)

    audio = extract_audio(quiet, target, normalize=normalize)

    assert loudness(target) == pytest.approx(-16 if normalize else -39.4, abs=1)
    assert audio.duration == pytest.approx(29.0, abs=0.1)
