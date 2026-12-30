"""A long damaged part (zeros over the same bytes): does what follows stay at its second?"""
import sys, time
from pathlib import Path
import numpy as np
import transcriptor.audio.extraction as X
from tests.media.containers.samples import Track, falling_whistle, find, read, whistle, write
O = Path(sys.argv[1]); O.mkdir(parents=True, exist_ok=True)
def tone(sec, rate): return np.zeros(sec*rate, np.float32)
def make(ext, codec, rate, br, total=60, video=0, options=None):
    # whistle at 2 s, falling at 50 s, some noise in between so that it takes bytes
    rng = np.random.default_rng(1)
    s = (rng.normal(0, .02, total*rate)).astype(np.float32)
    w, f = whistle(rate=rate), falling_whistle(rate=rate)
    s[2*rate:4*rate] = w; s[50*rate:52*rate] = f
    return write(O/f"x{ext}", Track([(0, s)], codec, rate, bit_rate=br), video=video, options=options)
cases = [(".ogg","libopus",48000,64000,0),(".ogg","libvorbis",48000,64000,0),(".ts","aac",48000,64000,0),(".m4a","aac",48000,64000,0),(".mkv","aac",48000,64000,0),(".webm","libopus",48000,64000,0),(".flv","aac",44100,64000,0),(".wma","wmav2",44100,64000,0),(".flac","flac",16000,64000,0),(".wav","pcm_s16le",16000,0,0),(".mp3","libmp3lame",16000,64000,0),(".aac","aac",48000,64000,0),(".avi","libmp3lame",48000,64000,0)]
only = sys.argv[2:] 
for ext, codec, rate, br, video in cases:
    if only and ext not in only: continue
    f = make(ext, codec, rate, br or 64000, video=video)
    whole = f.read_bytes()
    for seconds in (5, 20):
        a, b = int(len(whole)*10/60), int(len(whole)*(10+seconds)/60)
        for kind in ("zeros", "noise"):
            hole = bytes(b-a) if kind == "zeros" else np.random.default_rng(3).bytes(b-a)
            f.write_bytes(whole[:a] + hole + whole[b:])
            t = time.monotonic()
            try:
                r = X.extract_audio(f, O/"a.wav"); s = read(O/"a.wav")
                try: e = f"falling at {find(falling_whistle(), s):6.2f} (should be 50)"
                except AssertionError as er: e = f"LOST ({er})"
                print(f"{ext:6}{codec:11}{seconds:3} s of {kind:6}{len(whole):8} B dur {r.duration:6.2f} {e} | {r.warnings} {time.monotonic()-t:.1f}s", flush=True)
            except X.ExtractionError as er: print(ext, codec, seconds, kind, "ERROR", er, flush=True)
