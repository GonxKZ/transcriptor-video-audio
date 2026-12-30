"""A little damage in a minute of sound: is what comes after it lost, moved or silent about it?"""
import collections, sys
from pathlib import Path
import numpy as np
from common import *
from tests.media.containers.samples import Track, write
O = Path("lab/loss"); O.mkdir(parents=True, exist_ok=True)
trials = int(sys.argv[1]) if len(sys.argv) > 1 else 60
def sound(rate):
    s = np.random.default_rng(1).normal(0, .02, 60*rate).astype(np.float32); s[2*rate:4*rate] = whistle(rate=rate); s[50*rate:52*rate] = falling_whistle(rate=rate); return s
for ext, codec, rate, video in ((".mp3","libmp3lame",44100,0),(".aac","aac",44100,0),(".ogg","libvorbis",44100,0),(".ogg","libopus",48000,0),(".m4a","aac",44100,0),(".mp4","aac",44100,60),(".mkv","aac",44100,60),(".webm","libopus",48000,60),(".flv","aac",44100,60),(".wma","wmav2",44100,0),(".avi","libmp3lame",44100,60),(".flac","flac",16000,0),(".ts","aac",44100,60)):
    whole = np.frombuffer(write(O/f"x{ext}", Track([(0, sound(rate))], codec, rate, bit_rate=64000), video=video).read_bytes(), np.uint8)
    dice = np.random.default_rng(5); count = collections.Counter(); examples = []
    for n in range(trials):
        b = whole.copy(); how = n % 4
        if how == 0: k = dice.integers(5000, len(b)*.7, size=3); b[k] ^= dice.integers(1, 256, size=3, dtype=np.uint8); kind = "3 bytes"
        elif how == 1: k = int(dice.integers(5000, len(b)*.7)); b[k:k+64] = dice.integers(256, size=64, dtype=np.uint8); kind = "64 bytes"
        elif how == 2: k = int(dice.integers(5000, len(b)*.7)); b[k:k+4096] = 0; kind = "4 kB of zeros"
        else:
            for k in dice.integers(5000, len(b)*.7, size=20): b[k:k+16] = dice.integers(256, size=16, dtype=np.uint8)
            kind = "20 places"
        f = O/f"y{ext}"; b.tofile(f); d, r, l, w = listen(f, O/"a.wav")
        if d is None: what = "ERROR"
        elif isinstance(l, str): what = "LOST"
        elif abs(l-50) > .5: what = f"MOVED"
        elif d > 61: what = "LONGER"
        else: what = "ok"
        key = (kind, what, "warned" if w else "silent"); count[key] += 1
        if what != "ok" and len(examples) < 8: examples.append((n, kind, d, r, l, str(w)[:160]))
    print(f"== {ext} {codec} {len(whole)} B")
    for k, v in sorted(count.items()): print("    ", *k, v)
    for e in examples: print("       e.g.", *e)
    sys.stdout.flush()
