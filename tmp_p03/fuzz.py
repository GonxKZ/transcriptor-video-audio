"""Thousands of damaged files, each worker in its own process: crashes, other errors, slowness, memory, leftovers.

fuzz.py SECONDS SEED: the same seed makes the same files."""
import base64, collections, json, os, resource, signal, struct, subprocess, sys, time, traceback, wave
from pathlib import Path
import numpy as np
O = Path("lab/fuzz"); O.mkdir(parents=True, exist_ok=True)
FOLDER = Path("tests/media/containers")
def samples():
    from tests.media.containers.samples import Track, falling_whistle, whistle, write
    found = {p.name: p.read_bytes() for p in sorted(FOLDER.glob("whistle.*"))}
    two = [(0, whistle(1)), (2, falling_whistle(1))]
    for name, codec, rate, video, options in (("frag.mp4", "aac", 16000, 3, {"movflags": "frag_keyframe+empty_moov"}), ("fast.m4a", "aac", 44100, 0, {"movflags": "faststart"}), ("opus.mkv", "libopus", 48000, 3, {}), ("flac.mkv", "flac", 16000, 0, {}),
        ("vorbis.webm", "libvorbis", 48000, 0, {}), ("opus.ogg", "libopus", 48000, 0, {}), ("a.ts", "aac", 48000, 3, {}), ("mp3.avi", "libmp3lame", 44100, 3, {}), ("pcm.mov", "pcm_s16be", 16000, 3, {}), ("alac.m4a", "alac", 44100, 0, {}), ("mp3.flv", "libmp3lame", 44100, 3, {}), ("wmav1.wma", "wmav1", 44100, 0, {}), ("adpcm.wav", "adpcm_ms", 16000, 0, {}), ("pcm.mkv", "pcm_s16le", 16000, 0, {})):
        try: found[name] = write(O/f"{os.getpid()}_{name}", Track(two, codec, rate), video=video, options=options).read_bytes()
        except Exception as e: print("not made", name, e)
    return found
MAGIC = [b"\xff\xff\xff\xff", b"\x7f\xff\xff\xff", b"\xff\xff\xff\x7f", b"\0\0\0\0", b"\0\0\0\1", b"\1\0\0\0", b"\x80\0\0\0", b"\0\0\0\x80", b"\xff\xff", b"\0\0", b"\0\1", b"\1\0", b"\xff"*8, b"\0"*8]
def damage(whole, dice):
    b = bytearray(whole); how = int(dice.integers(8)); head = min(len(b), 4000)
    if how == 0:
        for k in dice.integers(len(b), size=int(dice.integers(1, 40))): b[k] ^= int(dice.integers(1, 256))
    elif how == 1:
        for k in dice.integers(head, size=int(dice.integers(1, 6))): b[k] = int(dice.integers(256))
    elif how == 2: b = b[:int(dice.integers(1, len(b)))]
    elif how == 3: i, j = sorted(map(int, dice.integers(len(b), size=2))); del b[i:j]
    elif how in (4, 5):
        for _ in range(int(dice.integers(1, 4))): m = MAGIC[int(dice.integers(len(MAGIC)))]; k = int(dice.integers(max(1, head - 8))); b[k:k+len(m)] = m
    elif how == 6: k = int(dice.integers(max(1, len(b)-40))); b[k:k+40] = b[int(dice.integers(max(1, len(b)-40))):][:40]
    else:
        # the index of an MP4 may be at the end
        k = whole.find(b"moov"); k = k if k > 0 else 0; p = k + int(dice.integers(max(1, min(2500, len(b)-k-4)))); m = MAGIC[int(dice.integers(len(MAGIC)))]; b[p:p+len(m)] = m
    return bytes(b)
def worker(seed, seconds):
    from transcriptor.audio.extraction import ExtractionError, extract_audio
    dice = np.random.default_rng(seed); found = samples(); count = collections.Counter(); bad = []; end = time.monotonic() + seconds; n = 0
    folder = O/str(seed); folder.mkdir(exist_ok=True); now = folder/"now"
    top = 0
    while time.monotonic() < end:
        for name, whole in found.items():
            n += 1; b = damage(whole, dice) or b"x"; f = folder/f"x{Path(name).suffix}"; f.write_bytes(b); normalize = n % 9 == 0
            now.write_text(json.dumps([n, name, normalize])); t0 = time.monotonic(); target = folder/"out"/"a.wav"
            r0 = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
            try:
                a = extract_audio(f, target, normalize=normalize)
                with wave.open(str(target)) as w: assert abs(w.getnframes()/16000 - a.duration) < 1e-6
                count["audio, warned" if a.warnings else "audio, silent"] += 1
                if a.duration > 60: count["longer than a minute"] += 1
                target.unlink()
            except ExtractionError as e: count[str(e)[:44]] += 1
            except BaseException as e: bad.append((seed, n, name, normalize, repr(e)[:200], traceback.format_exc().splitlines()[-6:-1])); (O/f"bad_{seed}_{n}_{name}").write_bytes(b)
            took = time.monotonic() - t0; grew = (resource.getrusage(resource.RUSAGE_SELF).ru_maxrss - r0)//1024
            if took > 5 or grew > 150: bad.append((seed, n, name, normalize, f"SLOW {took:.1f} s or MEMORY +{grew} MB")); (O/f"slow_{seed}_{n}_{name}").write_bytes(b)
            left = [x.name for x in target.parent.iterdir()] if target.parent.exists() else []
            if left: bad.append((seed, n, name, "LEFT", left)); [x.unlink() for x in target.parent.iterdir()]
    print(json.dumps({"n": n, "count": count, "bad": bad, "rss": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss//1024}))
if len(sys.argv) == 4: worker(int(sys.argv[1]), float(sys.argv[2])); sys.exit()
seconds, first = float(sys.argv[1]), int(sys.argv[2]); total = collections.Counter(); cases = 0; end = time.monotonic() + seconds; running = {}; seed = first
def start(s): return subprocess.Popen([sys.executable, "-X", "faulthandler", __file__, str(s), str(max(5, min(100, end - time.monotonic()))), "w"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True), time.monotonic()
while running or time.monotonic() < end:
    while len(running) < 4 and time.monotonic() < end - 5: running[seed] = start(seed); seed += 1
    for s, (p, t) in list(running.items()):
        now = O/str(s)/"now"
        stuck = now.exists() and time.time() - now.stat().st_mtime > 90
        if stuck: p.kill()
        if p.poll() is None and not stuck: continue
        out, err = p.communicate(); del running[s]
        if p.returncode or stuck:
            what = now.read_text() if now.exists() else "?"; n, name, _ = json.loads(what); f = O/str(s)/f"x{Path(name).suffix}"
            print("CRASH" if not stuck else "STUCK", "seed", s, "case", what, "code", p.returncode, err[-700:], flush=True); data = f.read_bytes()
            if len(data) < 60000: print("FILE", f.name, base64.b64encode(data).decode()[:90000], flush=True)
            continue
        r = json.loads(out.strip().splitlines()[-1]); cases += r["n"]; total.update(r["count"])
        for b in r["bad"][:20]: print("BAD", *b, flush=True)
    time.sleep(.3)
print("cases", cases, *total.most_common(), sep="\n")
for f in sorted(O.glob("bad_*"))[:12] + sorted(O.glob("slow_*"))[:12]:
    if f.stat().st_size < 40000: print("FILE", f.name, base64.b64encode(f.read_bytes()).decode(), flush=True)
