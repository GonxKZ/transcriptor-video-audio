"""The damaged files whose clock jumps hours: how long is what they give, how long does it take, and what does it say?"""
import signal, sys, time
from pathlib import Path
from common import *
O = Path("lab/clock"); O.mkdir(parents=True, exist_ok=True)
def late(*_): raise TimeoutError
signal.signal(signal.SIGALRM, late)
for f in sorted((Path(__file__).parent/"stuck").iterdir()):
    out = []
    for normalize in (False, True):
        signal.alarm(20); t = time.monotonic()
        try: d, r, l, w = listen(f, O/"a.wav", normalize=normalize); out.append(f"{d} s of sound in {time.monotonic()-t:.1f} s, rise {r}, fall {l}, {[x[:60] for x in w] if d is not None else w[:60]}")
        except TimeoutError: out.append("more than 20 s")
        finally: signal.alarm(0)
    print(f"{f.name:28}", " | normalized: ".join(out), flush=True)
