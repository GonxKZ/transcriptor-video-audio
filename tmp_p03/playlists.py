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
def external(mp4, p):
    # the description of where the sound is says that it is in another file
    i = mp4.index(b"url \0\0\0\1"); target = p.encode() + b".mp4\0"
    return mp4[:i] + b"url \0\0\0\0" + mp4[i+8:]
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
cases["hls data"] = hls("data:audio/aac;base64,AAAA#")
cases["vobsub"] = "# VobSub index file, v7 (do not modify this line!)\nsize: 720x480\nid: es, index: 0\ntimestamp: 00:00:01:000, filepos: 000000000\n"
cases["mlv"] = mlv()
cases["imf"] = '<?xml version="1.0" encoding="UTF-8"?>\n<CompositionPlaylist xmlns="http://www.smpte-ra.org/schemas/2067-3/2016"><Id>urn:uuid:8713c020-2489-45f5-a9f7-87be539e20b5</Id></CompositionPlaylist>\n'
code = "import sys\nfrom transcriptor.audio.extraction import *\nprint('START', flush=True); open('/dev/null').close()\ntry: a = extract_audio(sys.argv[1], sys.argv[2]); print('AUDIO', a.duration)\nexcept ExtractionError as e: print('ERROR', e)\nopen('/dev/null').close()"
bad = 0
for ext in (".mp4", ".wav"):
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
