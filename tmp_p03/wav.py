"""WAV headers: big-endian, RF64, more than 2 GB, sizes that lie, chunks after the sound."""
import sys, struct
from pathlib import Path
import numpy as np
import transcriptor.audio.extraction as X
from tests.media.containers.samples import read, whistle, find
O = Path(sys.argv[1]); O.mkdir(parents=True, exist_ok=True)
rate = 16000
pcm = (whistle(30)*32767).astype("<i2").tobytes()
def riff(data=pcm, riff_size=None, data_size=None, magic=b"RIFF", order="<", extra=b"", before=b"", fmt=None, body=None):
    fmt = fmt or struct.pack(order+"HHIIHH", 1, 1, rate, rate*2, 2, 16)
    body = data if body is None else body
    chunks = b"WAVE" + b"fmt " + struct.pack(order+"I", len(fmt)) + fmt + before + b"data" + struct.pack(order+"I", len(data) if data_size is None else data_size) + body + extra
    return magic + struct.pack(order+"I", len(chunks) if riff_size is None else riff_size) + chunks
def say(name, content):
    f = O/name; f.write_bytes(content)
    try: a = X.extract_audio(f, O/"a.wav"); print(f"{name:44} {a.duration:8.2f} s {a.warnings}", flush=True)
    except X.ExtractionError as e: print(f"{name:44} ERROR {e}", flush=True)
say("normal.wav", riff())
big = (whistle(30)*32767).astype(">i2").tobytes()
say("rifx.wav", riff(big, magic=b"RIFX", order=">"))
say("rifx-1mb.wav", riff((whistle(33)*32767).astype(">i2").tobytes(), magic=b"RIFX", order=">"))
# a recording of 3 GB cut after 960 kB: the header is right
say("cut 3GB header.wav", riff(riff_size=3_000_000_036, data_size=3_000_000_000))
say("cut 1GB header.wav", riff(riff_size=1_000_000_036, data_size=1_000_000_000))
ds64 = lambda n: b"ds64" + struct.pack("<IQQQI", 28, n+80, n, n//2, 0)
fmt = struct.pack("<HHIIHH", 1, 1, rate, rate*2, 2, 16)
def rf64(n):
    return b"RF64\xff\xff\xff\xffWAVE" + ds64(n) + b"fmt " + struct.pack("<I", 16) + fmt + b"data\xff\xff\xff\xff" + pcm
say("rf64 whole.wav", rf64(len(pcm)))
say("rf64 cut.wav", rf64(len(pcm)*2))
say("unknown size ffffffff.wav", riff(riff_size=0xffffffff, data_size=0xffffffff))
say("unknown size 0.wav", riff(riff_size=0, data_size=0))
say("unknown size 7ffff000 (sox).wav", riff(riff_size=0x7ffff024, data_size=0x7ffff000))
say("unknown size 7fffffff.wav", riff(riff_size=0x7fffffff, data_size=0x7fffffff-36))
say("unknown size 80000000.wav", riff(riff_size=0x80000024, data_size=0x80000000))
say("arecord 7fffff00.wav", riff(riff_size=0x7fffff24, data_size=0x7fffff00))
say("LIST after.wav", riff(extra=b"LIST"+struct.pack("<I", 200000)+bytes(200000)))
say("LIST after, cut there.wav", riff(extra=b"LIST"+struct.pack("<I", 200000)+bytes(200000))[:-150000])
say("big LIST before.wav", riff(before=b"LIST"+struct.pack("<I", 3_000_000)+bytes(3_000_000)))
say("data twice.wav", riff(extra=b"data"+struct.pack("<I", len(pcm))+pcm))
say("junk after.wav", riff()+bytes(100000))
say("riff size too big, data right.wav", riff(riff_size=len(pcm)+36+200000))
say("rate 1.wav", riff(fmt=struct.pack("<HHIIHH", 1, 1, 1, 2, 2, 16)))
say("rate 0.wav", riff(fmt=struct.pack("<HHIIHH", 1, 1, 0, 0, 2, 16)))
say("rate 2^31-1.wav", riff(fmt=struct.pack("<HHIIHH", 1, 1, 2**31-1, 2**31-1, 2, 16)))
say("rate 4000000.wav", riff(fmt=struct.pack("<HHIIHH", 1, 1, 4000000, 8000000, 2, 16)))
say("channels 0.wav", riff(fmt=struct.pack("<HHIIHH", 1, 0, rate, rate*2, 2, 16)))
say("channels 65535.wav", riff(fmt=struct.pack("<HHIIHH", 1, 65535, rate, rate*2, 2, 16)))
say("channels 100.wav", riff(fmt=struct.pack("<HHIIHH", 1, 100, rate, rate*200, 200, 16)))
say("channels 1000.wav", riff(fmt=struct.pack("<HHIIHH", 1, 1000, rate, rate*2000, 2000, 16)))
for n, mask in ((32, 0xffffffff), (24, 0xffffff), (18, 0x3ffff), (12, 0xfff), (8, 0xff), (6, 0x3f), (4, 0xf), (3, 0x7), (16, 0xffff), (31, 0x7fffffff)):
    ext = struct.pack("<HHIIHHHHI", 0xFFFE, n, rate, rate*2*n, 2*n, 16, 22, 16, mask) + bytes.fromhex("0100000000001000800000aa00389b71")
    x = np.zeros((rate*3, n), "<i2"); x[:, n-1] = 8000*np.sign(np.sin(np.arange(rate*3)/20))
    (O/"a.wav").unlink(missing_ok=True)
    say(f"extensible {n} channels mask {mask:x}.wav", riff(x.tobytes(), fmt=ext))
    if (O/"a.wav").exists(): print("      loudest", round(float(np.abs(read(O/"a.wav")).max()), 4), "of", round(8000/32768, 3))
