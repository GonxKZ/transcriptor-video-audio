"""Two files of different folders with the same name, at the same time, as the two workers of the window do today."""
import collections, sys, threading
from pathlib import Path
import numpy as np
from common import *
from tests.media.containers.samples import write_wav
O = Path("lab/twice"); (O/"1").mkdir(parents=True, exist_ok=True); (O/"2").mkdir(exist_ok=True); (O/"temp").mkdir(exist_ok=True)
one = np.tile(np.concatenate([whistle(2), np.zeros(16000, np.float32)]), 100); two = np.tile(np.concatenate([np.zeros(16000, np.float32), falling_whistle(2)]), 80)
write_wav(O/"1"/"class.wav", one[:, None]); write_wav(O/"2"/"class.wav", two[:, None]); count = collections.Counter()
extract_audio(O/"1"/"class.wav", O/"a.wav"); extract_audio(O/"2"/"class.wav", O/"b.wav"); whole = {(O/"a.wav").read_bytes(): "all of the first", (O/"b.wav").read_bytes(): "all of the second"}
for n in range(40):
    said = [None, None]; gate = threading.Barrier(2)
    def work(k):
        gate.wait()
        try: said[k] = f"{extract_audio(O/str(k+1)/'class.wav', O/'temp'/'class.wav').duration:.0f} s"
        except Exception as e: said[k] = f"{type(e).__name__}: {e}"[:130]
    t = [threading.Thread(target=work, args=(k,)) for k in (0, 1)]; [x.start() for x in t]; [x.join() for x in t]
    left = O/"temp"/"class.wav"; count[(tuple(said), whole.get(left.read_bytes(), "A MIXTURE") if left.exists() else "nothing", tuple(sorted(p.name for p in (O/"temp").iterdir())))] += 1; left.unlink(missing_ok=True)
for k, v in count.most_common(): print(v, *k, sep="\n     ")
