"""Every standard layout of FFmpeg, each channel alone: is it heard, how loud, does it fail?"""
from fractions import Fraction
import numpy as np, av
import transcriptor.audio.extraction as X
names = ["mono","stereo","2.1","3.0","3.0(back)","4.0","quad","quad(side)","3.1","5.0","5.0(side)","4.1","5.1","5.1(side)","6.0","6.0(front)","3.1.2","hexagonal","6.1","6.1(back)","6.1(front)","7.0","7.0(front)","7.1","7.1(wide)","7.1(wide-side)","5.1.2","5.1.2(back)","octagonal","cube","5.1.4","7.1.2","7.1.4","7.2.3","9.1.4","9.1.6","hexadecagonal","binaural","downmix","22.2","5 channels","ambisonic 1","ambisonic 2","ambisonic 3", "ambisonic 1+stereo", "FL+FR+FC+LFE+BL", "FL", "FR", "LFE", "FC+LFE", "FL+FR+LFE2", "SL+SR", "1 channels", "2 channels", "DL+DR", "UNK+UNK","FL@a+FR@b", "FC@a+FC@b"]
for name in names:
    try: layout = av.AudioLayout(name)
    except Exception as e: print(f"{name:22} not a layout: {e}"); continue
    n = layout.nb_channels; out = []
    fail = None
    for c in range(n):
        a = np.zeros((4800, n), np.float32); a[:, c] = .25*np.sin(2*np.pi*440*np.arange(4800)/48000)
        f = av.AudioFrame.from_ndarray(a.reshape(1,-1), "flt", layout); f.sample_rate = 48000; f.pts = 0; f.time_base = Fraction(1, 48000)
        try:
            o = b"".join(X._samples(g) for g in X._convert([f])); s = np.frombuffer(o, "<i2")/32768
            out.append(round(float(np.abs(s[200:-200]).max())/.25, 2))
        except Exception as e: fail = f"{type(e).__name__}: {str(e)[:100]}"; break
    print(f"{name:22} -> {layout.name:30} {fail or out}", flush=True)
