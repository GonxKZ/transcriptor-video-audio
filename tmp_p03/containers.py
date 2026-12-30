"""Files as other programs make them, whole and cut in half: where each sound ends up and what it warns."""
import sys, traceback
from pathlib import Path
import numpy as np
from common import *
from tests.media.containers.samples import write_wav
O = Path("lab/containers"); O.mkdir(parents=True, exist_ok=True)
T = 60
rng = np.random.default_rng(1); rate = 48000
s = rng.normal(0, .004, T*rate).astype(np.float32)
s[2*rate:4*rate] += whistle(rate=rate); s[50*rate:52*rate] += falling_whistle(rate=rate)
write_wav(O/"src.wav", s[:, None], rate)
write_wav(O/"six.wav", np.tile(s[:, None], (1, 6)), rate)
V = ["-f", "lavfi", "-i", f"testsrc=size=64x48:rate=10:duration={T}"]
A = ["-i", O/"src.wav"]
ffmpeg("-f", "lavfi", "-i", "color=red:size=200x200", "-frames:v", 1, O/"cover.png")
ffmpeg("-f", "lavfi", "-i", "color=red:size=200x200", "-frames:v", 1, O/"cover.jpg")
(O/"chapters.txt").write_text(";FFMETADATA1\ntitle=x\n" + "".join(f"[CHAPTER]\nTIMEBASE=1/1000\nSTART={a}\nEND={b}\ntitle=c{a}\n" for a, b in ((0, 20000), (20000, 60000))))
(O/"subs.srt").write_text("1\n00:00:05,000 --> 00:00:07,000\nhola\n\n2\n00:00:30,000 --> 00:00:31,000\nadios\n")
cases = {}
def case(name, *args, rise=2.0, fall=50.0, total=60.0): cases[name] = (args, rise, fall, total)
av_ = [*V, *A, "-map", "0:v", "-map", "1:a"]
case("end.mp4", *av_, "-c:v", "mpeg4", "-c:a", "aac")
case("faststart.mp4", *av_, "-c:v", "mpeg4", "-c:a", "aac", "-movflags", "+faststart")
case("frag.mp4", *av_, "-c:v", "mpeg4", "-g", 10, "-c:a", "aac", "-movflags", "frag_keyframe+empty_moov")
case("frag_default_base.mp4", *av_, "-c:v", "mpeg4", "-g", 10, "-c:a", "aac", "-movflags", "frag_keyframe+empty_moov+default_base_moof")
case("frag_moov.mp4", *av_, "-c:v", "mpeg4", "-g", 10, "-c:a", "aac", "-movflags", "frag_keyframe")
case("sidx.mp4", *av_, "-c:v", "mpeg4", "-g", 10, "-c:a", "aac", "-movflags", "frag_keyframe+empty_moov+global_sidx+default_base_moof")
case("dash_audio.m4a", *A, "-c:a", "aac", "-movflags", "frag_keyframe+empty_moov+default_base_moof", "-frag_duration", 1000000)
case("alac.m4a", *A, "-c:a", "alac")
case("aac8k.m4a", *A, "-c:a", "aac", "-ar", 8000)
case("aac96k.m4a", *A, "-c:a", "aac", "-ar", 96000)
case("opus.mp4", *A, "-c:a", "libopus")
case("flac.mp4", *A, "-c:a", "flac", "-strict", "-2")
case("mp3.mp4", *A, "-c:a", "libmp3lame")
case("ac3.mp4", *A, "-c:a", "ac3")
case("cover.m4a", *A, "-i", O/"cover.jpg", "-map", "0:a", "-map", "1:v", "-c:a", "aac", "-c:v", "copy", "-disposition:v:0", "attached_pic")
case("chapters.m4a", *A, "-i", O/"chapters.txt", "-map_metadata", 1, "-c:a", "aac")
case("tmcd.mov", *av_, "-c:v", "mpeg4", "-c:a", "aac", "-timecode", "01:00:00:00")
case("subs.mp4", *av_, "-i", O/"subs.srt", "-map", "2:s", "-c:v", "mpeg4", "-c:a", "aac", "-c:s", "mov_text")
case("subs.mkv", *av_, "-i", O/"subs.srt", "-map", "2:s", "-c:v", "mpeg4", "-c:a", "aac", "-c:s", "srt")
case("s24be.mov", *av_, "-c:v", "mjpeg", "-c:a", "pcm_s24be")
case("alaw.mov", *av_, "-c:v", "mjpeg", "-c:a", "pcm_alaw")
for br in ("", "-q:a 2", "-write_xing 0", "-q:a 2 -write_xing 0", "-write_id3v1 1", "-ar 16000 -b:a 32k", "-ar 8000", "-ar 22050 -b:a 24k", "-id3v2_version 0"):
    case(f"mp3 {br}.mp3", *A, "-c:a", "libmp3lame", *br.split())
case("cover 44100.mp3", *A, "-i", O/"cover.jpg", "-map", "0:a", "-map", "1:v", "-c:a", "libmp3lame", "-ar", 44100, "-c:v", "copy", "-disposition:v:0", "attached_pic")
case("cover 16000.mp3", *A, "-i", O/"cover.jpg", "-map", "0:a", "-map", "1:v", "-c:a", "libmp3lame", "-ar", 16000, "-c:v", "copy", "-disposition:v:0", "attached_pic")
case("cover 8000.mp3", *A, "-i", O/"cover.jpg", "-map", "0:a", "-map", "1:v", "-c:a", "libmp3lame", "-ar", 8000, "-c:v", "copy", "-disposition:v:0", "attached_pic")
case("cover.flac", *A, "-i", O/"cover.png", "-map", "0:a", "-map", "1:v", "-c:a", "flac", "-c:v", "copy", "-disposition:v:0", "attached_pic")
case("s24.flac", *A, "-c:a", "flac", "-sample_fmt", "s32")
case("adts.aac", *A, "-c:a", "aac")
case("adts id3.aac", *A, "-c:a", "aac", "-write_id3v2", 1, "-metadata", "title=x")
case("adts ape.aac", *A, "-c:a", "aac", "-write_apetag", 1, "-metadata", "title=x")
case("vorbis.ogg", *A, "-c:a", "libvorbis"); case("opus.ogg", *A, "-c:a", "libopus"); case("flac.ogg", *A, "-c:a", "flac"); case("speex.ogg", *A, "-c:a", "libspeex", "-ar", 16000)
case("opus voip 16k.ogg", *A, "-c:a", "libopus", "-b:a", "16k", "-application", "voip", "-ar", 16000)
for c in ("pcm_u8", "pcm_s24le", "pcm_f32le", "pcm_f64le", "pcm_s32le", "pcm_alaw", "pcm_mulaw", "adpcm_ms", "adpcm_ima_wav", "libmp3lame", "ac3"):
    case(f"{c}.wav", *A, "-c:a", c)
case("gsm.wav", *A, "-c:a", "libgsm_ms", "-ar", 8000)
case("rf64.wav", *A, "-c:a", "pcm_s16le", "-rf64", "always"); case("bext.wav", *A, "-c:a", "pcm_s16le", "-write_bext", 1, "-metadata", "description=x"); case("peak.wav", *A, "-c:a", "pcm_s16le", "-write_peak", "on")
case("wmav1.wma", *A, "-c:a", "wmav1", "-ar", 44100); case("wmav2.wma", *A, "-c:a", "wmav2"); case("wmv.wma", *av_, "-c:v", "wmv2", "-c:a", "wmav2", "-f", "asf")
case("pcm.avi", *av_, "-c:v", "mpeg4", "-c:a", "pcm_s16le"); case("vbr.avi", *av_, "-c:v", "mpeg4", "-c:a", "libmp3lame", "-q:a", 2); case("ac3.avi", *av_, "-c:v", "mpeg4", "-c:a", "ac3"); case("aac.avi", *av_, "-c:v", "mpeg4", "-c:a", "aac")
for c in ("flac", "pcm_s16le", "eac3", "ac3", "libopus", "libvorbis", "alac", "libmp3lame", "mp2", "truehd", "dca", "wmav2", "aac"):
    case(f"{c}.mkv", *av_, "-c:v", "mpeg4", "-c:a", c, "-strict", "-2")
case("live.mkv", *av_, "-c:v", "mpeg4", "-c:a", "aac", "-live", 1); case("live.webm", *av_, "-c:v", "libvpx", "-b:v", "50k", "-c:a", "libopus", "-live", 1, "-f", "webm")
case("vorbis.webm", *av_, "-c:v", "libvpx", "-b:v", "50k", "-c:a", "libvorbis"); case("opus.webm", *A, "-c:a", "libopus")
case("cover.mkv", *av_, "-attach", O/"cover.jpg", "-metadata:s:t", "mimetype=image/jpeg", "-c:v", "mpeg4", "-c:a", "aac")
case("mp3.flv", *av_, "-c:v", "flv", "-c:a", "libmp3lame", "-ar", 44100); case("aac.flv", *av_, "-c:v", "flv", "-c:a", "aac"); case("speex.flv", *av_, "-c:v", "flv", "-c:a", "libspeex", "-ar", 16000)
case("aac.ts", *av_, "-c:v", "mpeg2video", "-c:a", "aac"); case("mp2.mpg", *av_, "-c:v", "mpeg2video", "-r", 25, "-c:a", "mp2"); case("x.aiff", *A, "-c:a", "pcm_s16be"); case("x.w64", *A); case("x.caf", *A, "-c:a", "pcm_s16be"); case("x.au", *A, "-c:a", "pcm_s16be"); case("x.opus", *A, "-c:a", "libopus"); case("x.mka", *A, "-c:a", "aac")
for c in ("aac", "ac3", "flac", "libvorbis"):
    case(f"six {c}.mkv", "-i", O/"six.wav", "-c:a", c)
case("six aac.m4a", "-i", O/"six.wav", "-c:a", "aac"); case("six opus.ogg", "-i", O/"six.wav", "-c:a", "libopus")
# Every track of the file starts at 100 seconds
for ext, vc, ac in ((".mkv", "mpeg4", "aac"), (".webm", "libvpx", "libopus"), (".mp4", "mpeg4", "aac"), (".mov", "mpeg4", "aac"), (".ts", "mpeg2video", "aac"), (".flv", "flv", "aac"), (".avi", "mpeg4", "libmp3lame"), (".wma", "wmv2", "wmav2")):
    case(f"offset100{ext}", *av_, "-c:v", vc, "-b:v", "50k", "-c:a", ac, "-output_ts_offset", 100, *(["-f", "asf"] if ext == ".wma" else []))
# The sound starts 3 s after the picture, or before
for ext, vc, ac in ((".mkv", "mpeg4", "aac"), (".webm", "libvpx", "libopus"), (".mp4", "mpeg4", "aac"), (".mov", "mjpeg", "pcm_s16le"), (".ts", "mpeg2video", "aac"), (".flv", "flv", "aac"), (".avi", "mpeg4", "libmp3lame"), (".wma", "wmv2", "wmav2"), (".mpg", "mpeg2video", "mp2")):
    more = ["-f", "asf"] if ext == ".wma" else ["-r", 25] if ext == ".mpg" else []
    case(f"audio3{ext}", *V, "-itsoffset", 3, *A, "-map", "0:v", "-map", "1:a", "-c:v", vc, "-b:v", "50k", "-c:a", ac, *more, rise=5.0, fall=53.0, total=63.0)
    case(f"video3{ext}", *A, "-itsoffset", 3, *V, "-map", "1:v", "-map", "0:a", "-c:v", vc, "-b:v", "50k", "-c:a", ac, *more)
bad = 0
for name, (args, rise, fall, total) in cases.items():
    f = O/name
    try: ffmpeg(*args, f)
    except RuntimeError as e: print(f"{name:32} not made: {e.args[0][-90:]!r}", flush=True); continue
    try:
        progress = []
        d, r, l, w = listen(f, O/"a.wav", on_progress=progress.append)
        right = d is not None and not isinstance(r, str) and not isinstance(l, str) and abs(r-rise) < .1 and abs(l-fall) < .1 and abs(d-total) < .3 and w == () and progress == sorted(progress) and progress[-1] == 1
        if not right: bad += 1
        print(f"{'ok ' if right else 'BAD'} {name:32} {d} rise {r} ({rise}) fall {l} ({fall}) {w or ''}", flush=True)
        whole = f.read_bytes(); g = O/f"cut{f.suffix}"; g.write_bytes(whole[:len(whole)//2])
        d, r, l, w = listen(g, O/"a.wav"); print(f"        cut: {d} rise {r} | {w or 'NO WARNING'}", flush=True); g.unlink()
    except Exception: bad += 1; print("BAD", name, traceback.format_exc()[-600:], flush=True)
print("bad", bad, "of", len(cases))
# Trimmed without encoding again: the program and this module must put the sounds in the same place as a player
print("--- trimmed copies: whistle at 2 and 50, cut from 1.3")
for name in ("end.mp4", "subs.mkv", "aac.flv", "vbr.avi", "aac.ts", "vorbis.webm", "alac.m4a", "mp3 .mp3", "opus.ogg", "adts.aac", "s24be.mov", "wmav2.wma"):
    f = O/name
    if not f.exists(): continue
    g = O/f"trim{f.suffix}"
    try: ffmpeg("-ss", 1.3, "-i", f, "-map", "0", "-c", "copy", g)
    except RuntimeError as e: print(name, "not trimmed", str(e)[-80:]); continue
    print(f"{name:20} module {listen(g, O/'a.wav')}  program {program(g, O/'p.wav', '-af', 'aresample=async=1:first_pts=0')}", flush=True)
