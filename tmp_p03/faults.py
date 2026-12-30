"""Break the module in one way each time and see whether any test notices."""
import os, shutil, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
W = Path.cwd(); M = "src/transcriptor/audio/extraction.py"; original = (W/M).read_text()
cases = [
 ("no look after opening", "                reader.check()\n                track", "                track"),
 ("a pipe is opened", "if not stat.S_ISREG(status.st_mode):", "if stat.S_ISDIR(status.st_mode):"),
 ("small holes also filled", "hole = hole if hole > RATE / 20 else 0", "hole = max(hole, 0)"),
 ("holes under a second lost", "hole = hole if hole > RATE / 20 else 0", "hole = hole if hole > RATE else 0"),
 ("a clock that goes back", "if time < previous or (", "if ("),
 ("jumps in any format", "jumps=bool(container.format.flags & Flags.ts_discont.value)", "jumps=True"),
 ("no jumps", "jumps=bool(container.format.flags & Flags.ts_discont.value)", "jumps=False"),
 ("jump of an hour", "hole > 10 * RATE", "hole > 3500 * RATE"),
 ("jump of three seconds", "hole > 10 * RATE", "hole > 3 * RATE"),
 ("MP4 not known", 'rb"....(ftyp|moov|mdat|wide|free|skip)"  # MP4, MOV and M4A\n    rb"|RIFF', 'rb"RIFF'),
 ("RIFF not known", "|RIFF|OggS|fLaC|FLV", "|OggS|fLaC|FLV"), ("Ogg not known", "|RIFF|OggS|fLaC|FLV", "|RIFF|fLaC|FLV"), ("FLAC not known", "|RIFF|OggS|fLaC|FLV", "|RIFF|OggS|FLV"), ("FLV not known", "|RIFF|OggS|fLaC|FLV", "|RIFF|OggS|fLaC"),
 ("MKV not known", r"|\x1a\x45\xdf\xa3|", "|"), ("WMA not known", r"|\x30\x26\xb2\x75", ""), ("MP3 not known", r"|ID3|\xff[\xe2-\xfd]", ""),
 ("MOV without ftyp", "(ftyp|moov|mdat|wide|free|skip)", "(ftyp)"),
 ("progress at every piece", "told + 0.01 <= done < 1", "told < done < 1"),
 ("no last progress", "    if on_progress:\n        on_progress(1.0)\n", ""),
 ("any damage is told", "wrong * heard > right", "wrong"),
 ("ten seconds of damage", "wrong * heard > right", "wrong * heard > 10 * right"),
 ("half right is a failure", "right <= wrong / 10", "right <= wrong"),
 ("a hundredth is enough", "right <= wrong / 10", "right <= wrong / 100"),
 ("WAV of unknown size", "reader.size + second < size < 2**31 - 2**16", "reader.size + second < size"),
 ("WAV: FFmpeg decides", 'if container.format.name == "wav" and second:', "if False:"),
 ("start of the track forgotten", "((track.start_time or 0) + track.duration)", "track.duration"),
 ("start of the file forgotten", "duration = end - (container.start_time or 0) / av.time_base", "duration = end"),
 ("only the container", "if track.duration and track.time_base:", "if False:"),
 ("three seconds missing", "if declared - duration > 1:", "if declared - duration > 3:"),
 ("a tenth missing", "if declared - duration > 1:", "if declared - duration > 0.1:"),
 ("errors of reading as of writing", "    except FFmpegError:\n        # Some are also an OSError, but they come from reading\n        raise\n", ""),
 ("other tracks also read", "stream.discard = Discard.all", "pass"),
 ("any extension", "{extension if extension in MEDIA_EXTENSIONS else ''}", "{extension}"),
 ("seek past the end", "self._file.seek(min(offset, self.size)) if offset >= 0 else -1", "self._file.seek(offset) if offset >= 0 else -1"),
 ("no end of the filters", "chain([first], frames, [None])", "chain([first], frames)"),
 ("samples not trimmed", "bytes(frame.planes[0])[: 2 * frame.samples]", "bytes(frame.planes[0])"),
 ("und as a language", '"" if language == "und" else language', "language"),
 ("long titles", 'shorten(chosen.metadata.get(key, ""), 60, placeholder="…")', 'chosen.metadata.get(key, "")'),
 ("track by order", "tracks.index(chosen) + 1", "readable.index(chosen) + 1"),
 ("number of the stream", "tracks.index(chosen) + 1", "chosen.index + 1"),
 ("full disk like the rest", "if error.errno == errno.ENOSPC:", "if False:"),
 ("folder not made", "target.parent.mkdir(parents=True, exist_ok=True)", "pass"),
 ("written with its name", 'target.with_name(f"{target.name}.part")', "target"),
 ("volume of -14", "I=-16:TP=-1.5:LRA=11", "I=-14:TP=-1.5:LRA=11"),
 ("volume of -17", "I=-16:TP=-1.5:LRA=11", "I=-17:TP=-1.5:LRA=11"),
 ("peak forgotten", "I=-16:TP=-1.5:LRA=11", "I=-16:TP=0:LRA=11"),
 ("narrator forgotten", "used = [0, *range(sphere, layout.nb_channels)]", "used = [0] if sphere > 1 else list(range(layout.nb_channels))"),
 ("sphere mixed", "used = [0, *range(sphere, layout.nb_channels)]", "used = list(range(layout.nb_channels))"),
 ("one filter for all", "yield from _filter(alike, *steps)", "yield from _filter(alike, *steps)\n        return"),
 ("clock without hours", 'f"{minutes // 60}:{minutes % 60:02}:{rest:02}"', 'f"0:{minutes:02}:{rest:02}"'),
 ("text not told apart", r'if not re.search(rb"[\x00-\x08\x0e-\x1f]", start):', "if False:"),
 ("folder not told", '"This is not a file, but a folder or a device."', '"The file is empty."'),
 ("last cancel ignored", "            told = done\n    reader.check()\n", "            told = done\n"),
 ("clock of the first packet", "previous = time\n            hole", "previous = 0.0\n            hole"),
 ("shape without the rate", "return frame.layout, frame.format.name, frame.sample_rate, frame.time_base", "return frame.layout, frame.format.name, 0, frame.time_base"),
 ("shape without the format", "return frame.layout, frame.format.name, frame.sample_rate, frame.time_base", 'return frame.layout, "", frame.sample_rate, frame.time_base'),
 ("mp3: one byte less", "self.size - 1 if", "self.size if"),
 ("a clock that goes back, patched", "if time < previous or broken or (", "if broken or ("),
 ("no limit", "broken = far and position + hole > end * RATE", "broken = False"),
 ("limit without telling", "            reader.damaged = reader.damaged or broken\n", ""),
 ("ogg is a broadcast", 'in ("mpegts", "mpeg")', 'in ("mpegts", "mpeg", "ogg")'),
 ("no jumps, patched", 'broadcast = container.format.name in ("mpegts", "mpeg")', "broadcast = False"),
 ("jumps in any format, patched", 'broadcast = container.format.name in ("mpegts", "mpeg")', "broadcast = True"),
 ("flac of nothing", "if not right and not KNOWN_START.match(reader.start):", "if False:"),
 ("WAV of unknown size, patched", " and not unknown else 0", " else 0"),
 ("WAV big endian", 'reader.start.startswith(b"RIFF") and ', ""),
 ("jump of an hour, patched", "far = hole > 10 * RATE", "far = hole > 3500 * RATE"),
 ("jump of three seconds, patched", "far = hole > 10 * RATE", "far = hole > 3 * RATE"),
 ("mp3 without its size", 'self.size - 1 if self.name.endswith(".mp3") else -1', "-1"),
]
only = sys.argv[1:]
def run(case):
    name, old, new = case
    if original.count(old) != 1: return f"NOT POSSIBLE {original.count(old)} | {name}"
    d = W/"lab"/"faults"/name.replace(" ", "_").replace(":", ""); shutil.rmtree(d, ignore_errors=True); shutil.copytree(W/"src", d/"src", ignore=shutil.ignore_patterns("__pycache__")); (d/M).write_text(original.replace(old, new))
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "--tb=no", "--no-header", "-rf", f"--basetemp={d}/tmp", *map(str, sorted(Path("tests").glob("test_extraction*.py")))], cwd=W, env={**os.environ, "PYTHONPATH": str(d/"src"), "PYTHONDONTWRITEBYTECODE": "1"}, capture_output=True, text=True)
    lines = r.stdout.strip().splitlines(); failed = [l.split("::")[1].split(" - ")[0] for l in lines if l.startswith("FAILED")]
    shutil.rmtree(d, ignore_errors=True)
    return f"{'noticed' if failed else 'ESCAPES'} | {name} | {lines[-1]} | {failed[:3]}"
with ThreadPoolExecutor(4) as pool:
    for line in pool.map(run, [c for c in cases if not only or c[0] in only]): print(line, flush=True)
