"""Several holes, some with a little sound between them: is what comes after the last one still read?"""
import collections, sys
from pathlib import Path
import numpy as np
from common import *
from tests.media.containers.samples import write_wav
O = Path("lab/bursts"); O.mkdir(parents=True, exist_ok=True); trials = int(sys.argv[1])
rate, T = 48000, 240
s = np.random.default_rng(1).normal(0, .02, T*rate).astype(np.float32); s[2*rate:4*rate] = whistle(rate=rate); s[230*rate:232*rate] = falling_whistle(rate=rate)
write_wav(O/"src.wav", s[:, None], rate)
cases = {"x.ogg": "-c:a libopus -b:a 64k", "v.ogg": "-c:a libvorbis -b:a 64k", "x.mp3": "-c:a libmp3lame -b:a 64k", "x.aac": "-c:a aac -b:a 64k", "x.m4a": "-c:a aac -b:a 64k -movflags +faststart", "x.mkv": "-c:a aac -b:a 64k", "x.webm": "-c:a libopus -b:a 64k", "x.flv": "-c:a aac -ar 44100 -b:a 64k", "x.wma": "-c:a wmav2 -ar 44100 -b:a 64k", "x.avi": "-c:a libmp3lame -b:a 64k", "x.flac": "-c:a flac -ar 16000", "x.ts": "-c:a aac -b:a 64k", "x.wav": "-c:a pcm_s16le -ar 16000"}
for name, how in cases.items():
    f = O/name; ffmpeg("-i", O/"src.wav", *how.split(), f); whole = f.read_bytes(); dice = np.random.default_rng(7); count = collections.Counter(); examples = []
    for n in range(trials):
        b = bytearray(whole); k = int(len(b)*dice.uniform(.1, .5)); holes = int(dice.integers(2, 8)); shape = []
        for _ in range(holes):
            size = int(dice.integers(40_000, 200_000)); size = min(size, max(0, int(len(b)*.9) - k)); b[k:k+size] = bytes(size) if n % 2 else dice.bytes(size); gap = int(dice.choice([200, 1000, 4000, 20_000, 40_000])); shape.append((size, gap)); k += size + gap
        g = O/f"y{f.suffix}"; g.write_bytes(b); d, r, l, w = listen(g, O/"a.wav")
        key = "ERROR" if d is None else "LOST" if isinstance(l, str) else "found"; key += " warned" if w and key != "ERROR" else ""; count[key] += 1
        if "found" not in key and len(examples) < 3: examples.append((n, d, l, shape, str(w)[:90]))
    print(f"{name:7}{len(whole):9} B", dict(count), flush=True)
    for e in examples: print("       ", *e, flush=True)
