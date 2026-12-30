"""A damaged part over the sound of a minute: does what follows stay at its second, and does it warn?"""
import sys, time
from pathlib import Path
import numpy as np
from common import *
from tests.media.containers.samples import write_wav
O = Path("lab/hole"); O.mkdir(parents=True, exist_ok=True)
def source(rate):
    s = np.random.default_rng(1).normal(0, .02, 60*rate).astype(np.float32)
    s[2*rate:4*rate] = whistle(rate=rate); s[50*rate:52*rate] = falling_whistle(rate=rate)
    return write_wav(O/f"src{rate}.wav", s[:, None], rate)
V = ["-f", "lavfi", "-i", "testsrc=size=64x48:rate=10:duration=60"]
cases = [("opus 64k.ogg", 48000, "-c:a libopus -b:a 64k"), ("opus 24k.ogg", 48000, "-c:a libopus -b:a 24k"), ("opus 16k.ogg", 48000, "-c:a libopus -b:a 16k"), ("vorbis.ogg", 48000, "-c:a libvorbis -b:a 64k"), ("aac.ts", 48000, "-c:a aac -b:a 64k"),
 ("aac.m4a", 48000, "-c:a aac -b:a 64k"), ("aac.mkv", 48000, "-c:a aac -b:a 64k"), ("opus.webm", 48000, "-c:a libopus -b:a 64k"), ("aac.flv", 44100, "-c:a aac -b:a 64k"), ("wma2.wma", 44100, "-c:a wmav2 -b:a 64k"), ("flac.flac", 16000, "-c:a flac"), ("pcm.wav", 16000, "-c:a pcm_s16le"),
 ("cbr.mp3", 16000, "-c:a libmp3lame -b:a 64k"), ("vbr.mp3", 44100, "-c:a libmp3lame -q:a 4"), ("adts.aac", 48000, "-c:a aac -b:a 64k"), ("mp3.avi", 48000, "-c:a libmp3lame -b:a 64k"),
 ("video.mp4", 48000, "V -c:v mpeg4 -c:a aac -b:a 64k"), ("video.mkv", 48000, "V -c:v mpeg4 -c:a aac -b:a 64k"), ("video.avi", 48000, "V -c:v mpeg4 -c:a libmp3lame -b:a 64k"), ("video.flv", 44100, "V -c:v flv -c:a aac -b:a 64k")]
for name, rate, how in cases:
    f = O/name; video = how.startswith("V ")
    try: ffmpeg(*(V if video else []), "-i", source(rate), *(["-map", "0:v", "-map", "1:a"] if video else []), *how.removeprefix("V ").split(), f)
    except RuntimeError as e: print(name, "not made", str(e)[-90:]); continue
    whole = f.read_bytes(); d0, r0, l0, w0 = listen(f, O/"a.wav")
    for seconds in (1, 2, 5, 12, 20):
        a, b = int(len(whole)*10/60), int(len(whole)*(10+seconds)/60); out = []
        for kind in ("zeros", "noise"):
            f.write_bytes(whole[:a] + (bytes(b-a) if kind == "zeros" else np.random.default_rng(3).bytes(b-a)) + whole[b:])
            d, r, l, w = listen(f, O/"a.wav")
            out.append(f"{kind}: " + (f"{l if isinstance(l, str) else round(l-l0, 2):>6} of {d:6.2f} {'WARNS' if w else 'silent'}" if d is not None else w[:60]))
        print(f"{name:14}{len(whole):8} B, {seconds:2} s = {b-a:7} B | later by  {'  |  '.join(out)}", flush=True)
