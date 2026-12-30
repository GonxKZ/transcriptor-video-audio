"""What the experiments share."""
import subprocess, sys
from pathlib import Path
import numpy as np
from transcriptor.audio.extraction import ExtractionError, extract_audio
from tests.media.containers.samples import falling_whistle, find, read, whistle

RISE, FALL = whistle(), falling_whistle()

def ffmpeg(*args):
    """Run the program of the system. It is only here to make files and to compare."""
    r = subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y", *map(str, args)], capture_output=True, text=True)
    if r.returncode: raise RuntimeError(r.stderr.strip()[-300:])

def where(sound, samples):
    try: return round(find(sound, samples), 3)
    except AssertionError as e: return "LOST " + str(e)[-6:-1]

def listen(source, target, **options):
    """Return (duration, second of each whistle, warnings) or the error."""
    try: a = extract_audio(source, target, **options)
    except ExtractionError as e: return None, None, None, f"ERROR {e}"
    s = read(a.path)
    return round(a.duration, 3), where(RISE, s), where(FALL, s), a.warnings

def program(source, target, *extra):
    """What the program of FFmpeg would do, filling the holes from the start of the file."""
    try: ffmpeg("-i", source, "-map", "0:a:0", "-ac", 1, "-ar", 16000, *extra, "-c:a", "pcm_s16le", "-f", "wav", target)
    except RuntimeError as e: return None, None, None, f"ERROR {e}"
    s = read(Path(target)); return round(len(s)/16000, 3), where(RISE, s), where(FALL, s), ()
