"""Files that point to others. Linux tells, through strace, everything that the process opens."""
import os, re, socket, struct, subprocess, sys, threading
from pathlib import Path
from common import *
from tests.media.containers.samples import FOLDER, Track, write
O = Path("lab/playlists").absolute(); O.mkdir(parents=True, exist_ok=True)
for name in ("secret.wav", "secret.ts", "secret.mp4", "secret.key", "secret.m3u8", "source.sub", "source.M00", "source.idx", "ASSETMAP.xml"):
    (O/name).write_bytes((FOLDER/"whistle.wav").read_bytes())
write(O/"secret.ts", Track([(0, RISE)], "aac")); (O/"secret.mp4").write_bytes((FOLDER/"whistle.mp4").read_bytes())
visits = []
server = socket.create_server(("127.0.0.1", 0)); port = server.getsockname()[1]
def serve():
    while True:
        c, who = server.accept(); visits.append(who); c.close()
threading.Thread(target=serve, daemon=True).start()
places = {"net": f"http://127.0.0.1:{port}/secret", "tcp": f"tcp://127.0.0.1:{port}?x", "relative": "secret", "absolute": str(O/"secret"), "file:": f"file:{O/'secret'}"}
def hls(p, e="ts"): return f"#EXTM3U\n#EXT-X-TARGETDURATION:2\n#EXTINF:2,\n{p}.{e}\n#EXT-X-ENDLIST\n"
def mpd(p): return f'<?xml version="1.0"?>\n<MPD xmlns="urn:mpeg:dash:schema:mpd:2011" type="static" mediaPresentationDuration="PT2S" minBufferTime="PT1S" profiles="urn:mpeg:dash:profile:isoff-on-demand:2011"><Period><AdaptationSet mimeType="audio/mp4"><Representation id="1" bandwidth="1000" codecs="mp4a.40.2"><BaseURL>{p}.mp4</BaseURL></Representation></AdaptationSet></Period></MPD>\n'
def mlv(): return b"MLVI" + struct.pack("<I8sQHHIHHIIII", 52, b"v2.0\0\0\0\0", 1, 0, 2, 0, 1, 1, 0, 0, 25, 1) + b"WAVI" + struct.pack("<IQHHIIHH", 32, 0, 1, 1, 16000, 32000, 2, 16) + bytes(4000)
def external(mov, p):
    """Say that the sound is in another file, as QuickTime did: with the alias of an old Mac."""
    full = ("/disk" + str(Path(p).absolute()) + ".wav").encode() if "/" in p and ":" not in p else p.encode() + b".wav"
    even = lambda t: t + bytes(len(t) % 2)
    alias = bytes(10) + b"\4disk" + bytes(23) + bytes(12) + b"\x0asecret.wav" + bytes(53) + bytes(16) + struct.pack(">HH", 1, 1) + bytes(16)
    alias += struct.pack(">HH", 0, 0) + struct.pack(">HH", 2, len(full)) + even(full) + struct.pack(">HH", 0xffff, 0)
    alias = alias.ljust(200, b"\0")
    i = mov.index(b"alis", mov.index(b"dref")); start = i - 4; size = struct.unpack(">I", mov[start:i])[0]
    record = struct.pack(">I4sI", 12 + len(alias), b"alis", 0) + alias
    out = bytearray(mov[:start] + record + mov[start+size:]); grew = len(record) - size
    for name in (b"dref", b"dinf", b"minf", b"mdia", b"trak", b"moov"):
        k = bytes(out[:start]).rindex(name) - 4; out[k:k+4] = struct.pack(">I", struct.unpack(">I", out[k:k+4])[0] + grew)
    return bytes(out)
cases = {}
for where_, p in places.items():
    cases[f"hls {where_}"] = hls(p); cases[f"hls wav {where_}"] = hls(p, "wav")
    cases[f"hls key {where_}"] = hls("data:,x").replace("#EXTINF", f'#EXT-X-KEY:METHOD=AES-128,URI="{p}.key"\n#EXTINF')
    cases[f"hls map {where_}"] = hls(p, "mp4").replace("#EXTINF", f'#EXT-X-MAP:URI="{p}.mp4"\n#EXTINF')
    cases[f"hls master {where_}"] = f'#EXTM3U\n#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="a",NAME="x",DEFAULT=YES,URI="{p}.m3u8"\n#EXT-X-STREAM-INF:BANDWIDTH=1000,AUDIO="a"\n{p}.m3u8\n'
    cases[f"hls concat {where_}"] = hls(f"concat:{p}"); cases[f"hls crypto {where_}"] = hls(f"crypto+{p}"); cases[f"hls subfile {where_}"] = hls(f"subfile,,start,0,end,9000,,:{p}")
    for v in ("ffconcat version 1.0\n", ""):
        cases[f"concat {len(v)} {where_}"] = f"{v}file '{p}.wav'\n"
        cases[f"concat option {len(v)} {where_}"] = f"{v}file '{p}.wav'\noption protocol_whitelist file,http,tcp\noption safe 0\n"
    cases[f"dash {where_}"] = mpd(p)
    cases[f"sdp {where_}"] = f"v=0\no=- 0 0 IN IP4 127.0.0.1\ns=x\nc=IN IP4 127.0.0.1\nt=0 0\nm=audio {port} RTP/AVP 0\na=control:{p}\n"
    cases[f"mov dref {where_}"] = external((FOLDER/"whistle.mov").read_bytes(), p)
    if b"alis" not in cases[f"mov dref {where_}"]: raise SystemExit("no alias")
cases["hls data"] = hls("data:audio/aac;base64,AAAA#")
cases["vobsub"] = "# VobSub index file, v7 (do not modify this line!)\nsize: 720x480\nid: es, index: 0\ntimestamp: 00:00:01:000, filepos: 000000000\n"
cases["mlv"] = mlv()
cases["imf"] = '<?xml version="1.0" encoding="UTF-8"?>\n<CompositionPlaylist xmlns="http://www.smpte-ra.org/schemas/2067-3/2016"><Id>urn:uuid:8713c020-2489-45f5-a9f7-87be539e20b5</Id></CompositionPlaylist>\n'
code = "import sys\nfrom transcriptor.audio.extraction import *\nprint('START', flush=True); open('/dev/null').close()\ntry: a = extract_audio(sys.argv[1], sys.argv[2]); print('AUDIO', a.duration)\nexcept ExtractionError as e: print('ERROR', e)\nopen('/dev/null').close()"
bad = 0
for ext in (".mp4", ".mov", ".txt"):
    for name, content in cases.items():
        f = O/f"video{ext}"; f.write_bytes(content if isinstance(content, bytes) else content.encode()); visits.clear()
        log = O/"log"; before = visits.copy()
        r = subprocess.run(["strace", "-f", "-o", log, "-e", "trace=open,openat,connect,socket,bind", sys.executable, "-c", code, f, O/"out"/"a.wav"], cwd=O, capture_output=True, text=True, timeout=120)
        text = log.read_text(); text = text.split('"/dev/null"')[1] if text.count('"/dev/null"') > 1 else text
        opened = [l.split(None, 1)[1][:110] for l in text.splitlines() if re.search(r"secret|source\.|ASSETMAP|connect\(|bind\(|socket\(", l)]
        out = r.stdout.strip().splitlines()[-1:] or [r.stderr[-200:]]
        flag = "BAD" if opened or visits or "AUDIO" in out[0] and "dref" not in name else "ok "
        bad += flag == "BAD"
        print(flag, ext, f"{name:28}", out[0][:90], opened[:3], len(visits), flush=True)
print("bad", bad)

# The same alias with the program, which may follow it: so the file does what it says
import shutil
if shutil.which("ffmpeg"):
    f = O/"video.mov"; f.write_bytes(external((FOLDER/"whistle.mov").read_bytes(), str(O/"secret")))
    r = subprocess.run(["strace", "-f", "-o", O/"log", "-e", "trace=open,openat", "ffmpeg", "-nostdin", "-hide_banner", "-use_absolute_path", "1", "-i", f, "-f", "null", "-"], cwd=O, capture_output=True, text=True)
    print("the program opens:", [l.split(None, 1)[1][:100] for l in (O/"log").read_text().splitlines() if "secret" in l][:3], r.stderr[-300:])
