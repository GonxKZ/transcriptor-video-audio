"""What is not audio: what does it say with each extension?"""
import sys, collections, zlib, struct, io, zipfile, gzip
from pathlib import Path
import numpy as np
import transcriptor.audio.extraction as X
O = Path(sys.argv[1]); O.mkdir(parents=True, exist_ok=True)
def chunk(t, d): return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 8, 8, 8, 0, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(b"\0" * 72)) + chunk(b"IEND", b"")
z = io.BytesIO()
with zipfile.ZipFile(z, "w") as archive: archive.writestr("a.txt", "hola "*3000)
z = z.getvalue()
html = b"<!DOCTYPE html>\n<html><head><title>404 Not Found</title></head><body><h1>Not Found</h1></body></html>\n"
srt = "".join(f"{i}\n00:00:{i:02},000 --> 00:00:{i+1:02},000\nHola, qu\u00e9 tal\n\n" for i in range(50)).encode()
things = {
 "html": html, "html large": html + b"<p>x</p>\n"*30000, "text": "Acta de la reuni\u00f3n.\n".encode()*100, "text utf-16": "Acta de la reuni\u00f3n.\n".encode("utf-16")*100,
 "text latin-1": "Acta de la reuni\u00f3n.\n".encode("latin-1")*100, "json": b'{"error": "expired"}', "one byte": b"a", "one zero": b"\0", "srt": srt, "vtt": b"WEBVTT\n\n"+srt, "csv": b"a,b,c\n1,2,3\n"*1000,
 "ass": b"[Script Info]\nTitle: x\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\nDialogue: 0,0:00:01.00,0:00:02.00,Default,,0,0,0,,Hola\n",
 "zeros": bytes(500_000), "0xff": b"\xff"*500_000, "png": png, "jpeg start": b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00"+np.random.default_rng(0).bytes(5000), "gif": b"GIF89a\x01\x00\x01\x00\x80\x00\x00\xff\xff\xff\x00\x00\x00!\xf9\x04\x01\x00\x00\x00\x00,\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;",
 "webp": b"RIFF\x24\x00\x00\x00WEBPVP8 \x18\x00\x00\x000\x01\x00\x9d\x01*\x01\x00\x01\x00\x02\x004%\xa4\x00\x03p\x00\xfe\xfb\x94\x00\x00", "zip": z, "gzip": gzip.compress(b"hola"*5000, mtime=0), "pdf": b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n1 0 obj\n<< /Type /Catalog >>\nendobj\n"*50,
 "elf": Path(sys.executable).resolve().read_bytes()[:100_000], "noise": np.random.default_rng(0).bytes(20_000), "noise 1 MB": np.random.default_rng(1).bytes(1_000_000), "sqlite": b"SQLite format 3\0"+bytes(4000),
 "midi": b"MThd\0\0\0\6\0\1\0\1\0\x60MTrk\0\0\0\4\0\xff\x2f\0",
}
seen = collections.defaultdict(list)
for what, content in things.items():
    for ext in (*X.MEDIA_EXTENSIONS, ".txt", ""):
        f = O/f"x{ext}"; f.write_bytes(content)
        try: a = X.extract_audio(f, O/"w"/"a.wav"); r = f"AUDIO {a.duration:.2f} {a.warnings}"
        except X.ExtractionError as e: r = str(e)
        except BaseException as e: r = f"!!!!! {type(e).__name__} {e}"
        seen[what, r].append(ext or "none")
for (what, r), exts in seen.items(): print(f"{what:14} {r[:150]:100} {'' if len(exts)==15 else exts}")
