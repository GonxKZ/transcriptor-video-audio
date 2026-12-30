"""Make the files of this folder again: python -m tests.media.containers.make

It needs GStreamer 1.28 with its good, bad, ugly and libav plugins. The tests do not:
they read what this left here. FFmpeg reads the files in the application, so a program
that does not use it to put the sound in the container makes a better sample.
"""

import subprocess
import sys
import wave
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from .samples import FOLDER, whistle

PICTURE = (
    "videotestsrc num-buffers={frames} pattern=black"
    " ! video/x-raw,width=64,height=48,framerate=10/1 ! videoconvert"
)
H264 = "x264enc tune=zerolatency speed-preset=ultrafast"
MP3 = "lamemp3enc target=bitrate cbr=true bitrate=64"
AAC = "voaacenc bitrate=64000"

# What a program that records would do: rate, channels, encoder, container and picture
RECIPES = {
    ".mp3": (44100, 2, MP3, "xingmux ! id3v2mux", ""),
    ".wav": (22050, 1, "audio/x-raw,format=S16LE", "wavenc", ""),
    ".flac": (22050, 1, "flacenc", "", ""),
    ".m4a": (44100, 2, AAC, "mp4mux", ""),
    ".aac": (44100, 2, AAC, "audio/mpeg,stream-format=adts", ""),
    ".ogg": (44100, 2, "vorbisenc bitrate=64000", "oggmux", ""),
    ".wma": (44100, 2, "avenc_wmav2 bitrate=64000", "asfmux", ""),
    ".mp4": (48000, 2, AAC, "mp4mux", H264),
    ".mov": (16000, 1, "audio/x-raw,format=S16LE", "qtmux", "jpegenc"),
    ".avi": (44100, 2, MP3, "avimux", "avenc_mpeg4"),
    ".mkv": (48000, 2, "avenc_ac3 bitrate=96000", "matroskamux", H264),
    ".flv": (44100, 2, AAC, "flvmux", H264),
    ".webm": (48000, 2, "opusenc bitrate=48000", "webmmux", "vp8enc deadline=1"),
}


def record(
    source: Path,
    target: Path,
    rate: int,
    channels: int,
    encoder: str,
    container: str,
    picture: str,
    seconds: float,
) -> None:
    """Pass a WAV through GStreamer."""
    sound = (
        f"filesrc location={source} ! wavparse ! audioconvert ! audioresample"
        f" ! audio/x-raw,rate={rate},channels={channels} ! audioconvert ! {encoder}"
    )
    if picture:
        frames = PICTURE.format(frames=round(seconds * 10))
        pipeline = (
            f"{container} name=file ! filesink location={target}"
            f" {sound} ! queue ! file. {frames} ! {picture} ! queue ! file."
        )
    else:
        steps = [sound, *filter(None, [container]), f"filesink location={target}"]
        pipeline = " ! ".join(steps)
    command = ["gst-launch-1.0", "-q", *pipeline.split()]
    subprocess.run(command, check=True)


def main() -> None:
    with TemporaryDirectory() as folder:
        source = Path(folder) / "whistle.wav"
        with wave.open(str(source), "wb") as file:
            file.setparams((1, 2, 48000, 0, "NONE", "not compressed"))
            # Some encoders do not finish the last piece: a bit of silence goes there
            sound = np.pad(whistle(rate=48000), (0, 12000))
            file.writeframes((sound * 32767).astype("<i2").tobytes())
        for extension, recipe in RECIPES.items():
            record(source, FOLDER / f"whistle{extension}", *recipe, seconds=2)
    if interview := sys.argv[1:]:
        # The picture of an interview that nobody is going to watch: ten seconds
        recipe = (48000, 1, "voaacenc bitrate=32000", "mp4mux", H264)
        record(Path(interview[0]), FOLDER / "interview.mp4", *recipe, seconds=10)


if __name__ == "__main__":
    main()
