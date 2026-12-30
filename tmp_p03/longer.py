"""A packet with two sounds, the second without time and with another shape: is the time before it given twice?"""
import collections, sys
from pathlib import Path
import av, numpy as np
from common import *
from tests.media.containers.samples import Track, write
O = Path("lab/longer"); O.mkdir(parents=True, exist_ok=True); rate = 44100
for f in sorted(Path(sys.argv[2]).glob("*")): print(f.name, listen(f, O/"a.wav"), "the program:", program(f, O/"p.wav"), flush=True)
s = np.random.default_rng(1).normal(0, .02, 12*rate).astype(np.float32); s[:2*rate] = whistle(rate=rate); s[9*rate:11*rate] = falling_whistle(rate=rate)
print("--- a few bytes between two frames of an MP3")
whole = write(O/"x.mp3", Track([(0, s)], "libmp3lame", rate, layout="stereo"), options={"write_xing": "0", "id3v2_version": "0"}).read_bytes()
frames = []; k = 0
while k + 4 < len(whole) and whole[k] == 0xff:
    kbps = (0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320)[whole[k+2] >> 4]; frames.append(k); k += 144*kbps*1000//rate + (whole[k+2] >> 1 & 1)
print(len(frames), "frames"); dice = np.random.default_rng(3); found = 0; tried = 0
for n in range(4000):
    size = int(dice.integers(4, 40)); extra = dice.bytes(size) if n % 2 else b"\xff" + bytes([int(dice.integers(0xe2, 0x100))]) + dice.bytes(size-2)
    at = frames[len(frames)*2//3]; b = whole[:at] + extra + whole[at:]; f = O/"y.mp3"; f.write_bytes(b); tried += 1; odd = None
    with av.open(f) as c:
        for p in c.demux(c.streams.audio[0]):
            try: got = p.decode()
            except av.FFmpegError: continue
            if any(x.pts is None for x in got): odd = [(x.pts, x.samples, x.layout.name, x.sample_rate) for x in got]
    if odd:
        found += 1
        if found <= 6: print(n, extra.hex(), odd, listen(f, O/"a.wav"), flush=True)
print("found", found, "of", tried)
print("--- random damage of 12 seconds")
for ext, codec in ((".mp4", "libmp3lame"), (".mkv", "libmp3lame"), (".flv", "libmp3lame"), (".avi", "libmp3lame"), (".mp3", "libmp3lame"), (".mkv", "aac"), (".mp4", "aac"), (".mkv", "ac3"), (".ts", "aac"), (".wma", "wmav2")):
    whole = write(O/f"x{ext}", Track([(0, s)], codec, rate)).read_bytes(); dice = np.random.default_rng(4); count = collections.Counter(); worst = []
    for n in range(int(sys.argv[1])):
        b = bytearray(whole)
        for k in dice.integers(3000, int(len(b)*.9), size=int(dice.integers(1, 200))): b[k] = int(dice.integers(256))
        f = O/f"y{ext}"; f.write_bytes(b)
        try: a = extract_audio(f, O/"a.wav")
        except ExtractionError: count["error"] += 1; continue
        key = "longer" if a.duration > 13 else "shorter" if a.duration < 11 else "same"; count[key + (" warned" if a.warnings else " silent")] += 1; worst.append((round(a.duration, 2), n))
    print(ext, codec, dict(count), "longest", sorted(worst)[-3:], flush=True)
