"""Small files that ask for a lot: memory and time in a process of its own."""
import re, struct, subprocess, sys, time
from pathlib import Path
import numpy as np
O = Path("lab/hostile"); O.mkdir(parents=True, exist_ok=True)
def crc(data, poly, bits):
    r = 0
    for b in data:
        r ^= b << (bits - 8)
        for _ in range(8): r = ((r << 1) ^ poly if r >> (bits-1) else r << 1) & ((1 << bits) - 1)
    return r
def flac(rate, frames, size=65535, value=100, channels=1):
    """Constant pieces: each one takes a dozen bytes whatever it lasts."""
    info = struct.pack(">HH", size, size) + bytes(6) + ((rate << 44) | ((channels-1) << 41) | (15 << 36) | (size*frames)).to_bytes(8, "big") + bytes(16)
    out = [b"fLaC", bytes([0x80, 0, 0, 34]), info]
    def number(n):
        if n < 128: return bytes([n])
        if n < 2048: return bytes([0xC0 | n >> 6, 0x80 | n & 63])
        return bytes([0xE0 | n >> 12, 0x80 | n >> 6 & 63, 0x80 | n & 63])
    for n in range(frames):
        head = bytes([0xFF, 0xF8, 0x70, (channels-1) << 4 | 0x08]) + number(n) + struct.pack(">H", size-1)
        head += bytes([crc(head, 0x07, 8)])
        body = head + b"".join(bytes([0]) + struct.pack(">h", value) for _ in range(channels))
        out.append(body + struct.pack(">H", crc(body, 0x8005, 16)))
    return b"".join(out)
def wav(rate, seconds_of_bytes=100000, channels=1):
    data = np.random.default_rng(0).integers(-9000, 9000, seconds_of_bytes, dtype="<i2").tobytes()
    fmt = struct.pack("<HHIIHH", 1, channels, rate, rate*2*channels, 2*channels, 16)
    body = b"WAVEfmt " + struct.pack("<I", 16) + fmt + b"data" + struct.pack("<I", len(data)) + data
    return b"RIFF" + struct.pack("<I", len(body)) + body
code = """
import re, sys, time, resource
from transcriptor.audio.extraction import extract_audio, ExtractionError
def rss(): return int(re.search(r"VmHWM:\\s+(\\d+)", open("/proc/self/status").read())[1]) // 1000
resource.setrlimit(resource.RLIMIT_AS, (9_000_000_000, 9_000_000_000))
before, t = rss(), time.monotonic()
try: a = extract_audio(sys.argv[1], sys.argv[2], normalize=len(sys.argv) > 3); r = f"{a.duration:.1f} s {a.warnings}"
except ExtractionError as e: r = f"ERROR {e}"
except BaseException as e: r = f"!!!!! {type(e).__name__} {e}"
print(f"+{rss() - before} MB in {time.monotonic() - t:.1f} s | {r}")
"""
def say(name, content, *more):
    f = O/name; f.write_bytes(content)
    r = subprocess.run([sys.executable, "-c", code, f, O/"a.wav", *more], capture_output=True, text=True, timeout=1000)
    out = O/"a.wav"; size = out.stat().st_size if out.exists() else 0; out.unlink(missing_ok=True); left = [x.name for x in O.glob("*.part")]
    print(f"{name:26}{len(content):8} bytes -> {r.stdout.strip()[:200]} {r.stderr[-200:]} wav {size/1e6:.0f} MB {left or ''} {r.returncode or ''}", flush=True)
say("normal.flac", flac(16000, 20))
for rate in (8000, 1000, 100, 10, 1): say(f"one block {rate} Hz.flac", flac(rate, 1))
say("two blocks 1 Hz.flac", flac(1, 2)); say("8 channels 1 Hz.flac", flac(1, 1, channels=8))
for rate in (1000, 100, 10, 1): say(f"{rate} Hz.wav", wav(rate))
say("hour of nothing.flac", flac(16000, 880)); say("8000 blocks.flac", flac(16000, 8000))
say("normal normalized.flac", flac(16000, 20), "normalize")
