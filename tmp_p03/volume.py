"""Normalizing must not move the sounds nor change how long it lasts. And how much it costs."""
import time
from pathlib import Path
import numpy as np
from common import *
from tests.media.containers.samples import FOLDER, write_wav, Track, write
from tests.test_extraction import loudness
O = Path("lab/volume"); O.mkdir(parents=True, exist_ok=True)
rng = np.random.default_rng(0)
print("--- how long it lasts")
for n in (0, 1, 100, 800, 1600, 8000, 16000, 46400, 47999, 48000, 48001, 49600, 64000, 160000, 160001, 163840):
    f = write_wav(O/"n.wav", (rng.normal(0, .05, n).clip(-1, 1))[:, None]); r = []
    for normalize in (False, True): r.append(len(read(extract_audio(f, O/"a.wav", normalize=normalize).path)))
    print(n, r, "" if r[0] == r[1] == n else "DIFFERENT", flush=True)
print("--- where each sound is, and how loud")
base = rng.normal(0, .002, 60*16000).astype(np.float32); base[2*16000:4*16000] += RISE; base[50*16000:52*16000] += FALL
for name, x in {"loud": base, "quiet": base/16, "very quiet": base/64, "holes": np.where(np.abs(base) > .02, base, 0), "too loud": (base*8).clip(-1, 1)}.items():
    f = write_wav(O/"x.wav", x[:, None])
    for normalize in (False, True):
        r = listen(f, O/"a.wav", normalize=normalize); print(f"{name:12} {normalize!s:6} {r} peak {np.abs(read(O/'a.wav')).max():.3f}", flush=True)
for name, x in {"silence": np.zeros(160000), "a click": np.concatenate([np.zeros(80000), [.5], np.zeros(80000)]), "square": np.sign(np.sin(np.arange(160000)/9))}.items():
    f = write_wav(O/"x.wav", x[:, None]); a = extract_audio(f, O/"a.wav", normalize=True); y = read(O/"a.wav"); print(f"{name:12} {a.duration} peak {np.abs(y).max():.4f} {a.warnings}", flush=True)
print("--- the interview at several volumes")
extract_audio(FOLDER/"interview.mp4", O/"i.wav"); v = read(O/"i.wav")
for g in (4, 1, 1/4, 1/16, 1/64):
    f = write_wav(O/"x.wav", (v*g).clip(-1, 1)[:, None]); extract_audio(f, O/"a.wav", normalize=True); print(g, "before", round(loudness(f), 1), "after", round(loudness(O/"a.wav"), 1), flush=True)
print("--- cost of ten minutes")
x = np.tile(v, 21)[:600*16000]
for f in (write_wav(O/"ten.wav", x[:, None]), write(O/"ten.m4a", Track([(0, x)], "aac", bit_rate=48000)), write(O/"ten.mp3", Track([(0, x)], "libmp3lame", bit_rate=48000))):
    r = {}
    for normalize in (False, True, False, True):
        t = time.process_time(); extract_audio(f, O/"o.wav", normalize=normalize); r.setdefault(normalize, []).append(round(time.process_time()-t, 2))
    print(f.name, r, "times", round(min(r[True])/min(r[False]), 1), flush=True)
