"""Real files, those with which FFmpeg tests itself: compare with its program."""
import json, os, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
R = Path(sys.argv[1]); O = Path("lab/fate").absolute(); O.mkdir(parents=True, exist_ok=True)
offered = {".mp3", ".wav", ".mp4", ".mov", ".avi", ".mkv", ".flac", ".m4a", ".aac", ".ogg", ".wma", ".flv", ".webm"}
code = """
import sys, json, wave
from transcriptor.audio.extraction import extract_audio, ExtractionError
try: a = extract_audio(sys.argv[1], sys.argv[2]); r = [a.duration, list(a.warnings), None]
except ExtractionError as e: r = [None, [], str(e)]
except BaseException as e: r = [None, [], f"!!!!! {type(e).__name__} {e}"]
print(json.dumps(r))
"""
def one(p):
    i = abs(hash(str(p))); mine, theirs = O/f"{i}.wav", O/f"{i}_p.wav"
    try:
        r = subprocess.run([sys.executable, "-c", code, p, mine], capture_output=True, text=True, timeout=300); got = json.loads(r.stdout.strip().splitlines()[-1]) if r.returncode == 0 and r.stdout.strip() else [None, [], f"!!!!! code {r.returncode} {r.stderr[-200:]}"]
    except subprocess.TimeoutExpired: got = [None, [], "!!!!! more than 300 s"]
    try:
        q = subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y", "-i", p, "-map", "0:a:0", "-ac", "1", "-ar", "16000", "-af", "aresample=async=1:first_pts=0", "-c:a", "pcm_s16le", "-f", "wav", theirs], capture_output=True, text=True, timeout=300)
        size = theirs.stat().st_size if theirs.exists() else 0; their = (size - 78)/32000 if size > 78 else None
    except subprocess.TimeoutExpired: their = None
    probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration,start_time,format_name:stream=codec_type,codec_name,channels,channel_layout,sample_rate,start_time,duration", "-of", "json", p], capture_output=True, text=True)
    try: about = json.loads(probe.stdout)
    except ValueError: about = {}
    for f in (mine, theirs): f.unlink(missing_ok=True)
    return p, got, their, about
files = sorted(p for p in R.rglob("*") if p.is_file() and p.stat().st_size < 60_000_000)
print(len(files), "files")
with ThreadPoolExecutor(4) as pool:
    same = 0
    for p, (d, warnings, error), their, about in pool.map(one, files):
        streams = about.get("streams", []); audio = [s for s in streams if s.get("codec_type") == "audio"]; fmt = about.get("format", {})
        if d is None and not audio and "!!!!!" not in error: continue
        strange = (error and ("!!!!!" in error or (their or 0) > .1)) or warnings or (d is not None and abs(d - (their or 0)) > .3)
        if not strange: same += 1; continue
        print("OFFERED" if p.suffix.lower() in offered else "other  ", p.relative_to(R), "| mine", d if d is None else round(d, 2), "| program", their if their is None else round(their, 2), "|", fmt.get("duration"), "from", fmt.get("start_time"), [(s.get("codec_name"), s.get("channels"), s.get("channel_layout"), s.get("sample_rate"), s.get("start_time"), s.get("duration")) for s in audio][:3], len(streams), "|", warnings or error or "", flush=True)
    print("the same", same)
