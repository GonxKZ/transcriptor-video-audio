"""Large covers, sound for headphones, compressed WAV, subtitles, and some figures of the documents."""
import struct, sys
from pathlib import Path
import av, numpy as np
from common import *
import transcriptor.audio.extraction as X
from tests.media.containers.samples import FOLDER, Track, write, write_wav
O = Path("lab/odd"); O.mkdir(parents=True, exist_ok=True); rate = 48000
s = np.random.default_rng(1).normal(0, .004, 60*rate).astype(np.float32); s[2*rate:4*rate] += whistle(rate=rate); s[50*rate:52*rate] += falling_whistle(rate=rate)
write_wav(O/"src.wav", s[:, None], rate); write_wav(O/"two.wav", np.tile(s[:, None], (1, 2)), rate)
def tag(size):
    picture = b"\0image/jpeg\0\3\0" + b"\xff\xd8\xff\xe0" + np.random.default_rng(2).bytes(size); n = len(picture); syncsafe = lambda n: bytes((n >> k) & 127 for k in (21, 14, 7, 0))
    frame = b"APIC" + syncsafe(n) + b"\0\0" + picture; return b"ID3\4\0\0" + syncsafe(len(frame)) + frame
print("--- a cover of several sizes in front")
for name, how in (("x.mp3", "-c:a libmp3lame -id3v2_version 0"), ("x.flac", "-c:a flac"), ("x.aac", "-c:a aac")):
    ffmpeg("-i", O/"src.wav", *how.split(), O/name); whole = (O/name).read_bytes()
    for size in (300_000, 900_000, 1_100_000, 3_000_000, 8_000_000): (O/f"y{Path(name).suffix}").write_bytes(tag(size) + whole); print(name, size, listen(O/f"y{Path(name).suffix}", O/"a.wav"), flush=True)
print("--- headphones")
for name in ("bin.mov", "bin.m4a", "bin.wav", "bin.flac", "bin.caf", "bin.mkv", "bin.ogg"):
    try: ffmpeg("-i", O/"two.wav", "-af", "aformat=channel_layouts=binaural" if False else "channelmap=map=0|1:channel_layout=binaural", *(["-c:a", "pcm_s16le"] if name.endswith((".mov", ".wav", ".caf", ".mkv")) else ["-c:a", "alac"] if name.endswith(".m4a") else []), O/name)
    except RuntimeError as e: print(name, "not made", str(e)[-100:]); continue
    with av.open(O/name) as c: layout = c.streams.audio[0].layout.name
    print(name, layout, listen(O/name, O/"a.wav"), flush=True)
print("--- what a WAV says, whole and cut")
for name, how in (("ms", "-c:a adpcm_ms"), ("ima", "-c:a adpcm_ima_wav"), ("ms 8k", "-c:a adpcm_ms -ar 8000"), ("pcm", "-c:a pcm_s16le"), ("mp3", "-c:a libmp3lame"), ("vbr mp3", "-c:a libmp3lame -q:a 6"), ("aac", "-c:a aac"), ("gsm", "-c:a libgsm_ms -ar 8000"), ("g722", "-c:a g722 -ar 16000"), ("g726", "-c:a g726 -ar 8000"), ("wmav2", "-c:a wmav2")):
    f = O/f"{name}.wav"
    try: ffmpeg("-i", O/"src.wav", *how.split(), f)
    except RuntimeError as e: print(name, "not made", str(e)[-100:]); continue
    b = f.read_bytes(); average = struct.unpack("<I", b[28:32])[0]
    for cut in (1, 2):
        g = O/"cut.wav"; g.write_bytes(b[:len(b)//cut])
        with g.open("rb") as h:
            r = X._Reader(h, ".wav", lambda: False)
            with av.open(r) as c: t = c.streams.audio[0]; info = (c.duration and c.duration/1e6, t.duration and float(t.duration*t.time_base), t.codec_context.bit_rate, "header", average*8)
        print(f"{name:8} 1/{cut}", info, listen(g, O/"a.wav"), flush=True)
print("--- subtitles")
(O/"subs.srt").write_text("1\n00:00:05,000 --> 00:00:07,000\nhola\n\n2\n00:00:30,000 --> 00:00:31,000\nadios\n")
for name, codec in (("subs.mp4", "mov_text"), ("subs.mkv", "srt")):
    ffmpeg("-f", "lavfi", "-i", "testsrc=size=64x48:rate=10:duration=60", "-i", O/"src.wav", "-i", O/"subs.srt", "-map", 0, "-map", 1, "-map", 2, "-c:v", "mpeg4", "-c:a", "aac", "-c:s", codec, O/name); print(name, listen(O/name, O/"a.wav"), flush=True)
print("--- figures of the documents")
for name, codec, r in (("v.mp3", "libmp3lame", 16000), ("v.webm", "libopus", 48000)):
    with av.open(write(O/name, Track([(0, whistle(rate=r))], codec, r))) as c: print(name, "starts at", c.start_time/1e6)
import subprocess
def lufs(p): return subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-i", p, "-af", "ebur128", "-f", "null", "-"], capture_output=True, text=True).stderr.rsplit("I:", 1)[1].split("LUFS")[0].strip()
from tests.media.containers.samples import read
extract_audio(FOLDER/"interview.mp4", O/"i.wav"); voice = read(O/"i.wav")/16; quiet = np.concatenate([np.zeros(30*16000, np.float32), voice, voice]); write_wav(O/"q.wav", quiet[:, None])
write_wav(O/"q0.wav", voice[:, None]); extract_audio(O/"q.wav", O/"n.wav", normalize=True); n = read(O/"n.wav"); a, b = 30*16000, 30*16000+len(voice)
write_wav(O/"n1.wav", n[a:b, None]); write_wav(O/"n2.wav", n[b:b+len(voice), None]); print("quiet voice", lufs(O/"q0.wav"), "after half a minute of silence", lufs(O/"n1.wav"), "the second time", lufs(O/"n2.wav"))
for layout in ("binaural", "mono", "5.1"): print(layout, "->", X.re.match(r"\d+ channels|ambisonic (\d+)", layout))
