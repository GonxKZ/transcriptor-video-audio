"""The files of FFmpeg where this module and the program do not agree."""
import json, subprocess, sys
from pathlib import Path
import av
from common import *
O = Path("lab/real").absolute(); O.mkdir(parents=True, exist_ok=True)
for f in sorted(Path(sys.argv[1]).rglob("*")):
    if not f.is_file(): continue
    print("=====", f.name, f.stat().st_size, listen(f, O/"a.wav"))
    for more in ((), ("-af", "aresample=async=1:first_pts=0")): print("   program", more, program(f, O/"p.wav", *more))
    with av.open(f) as c:
        t = c.streams.audio[0]; print("   declared", c.duration and c.duration/1e6, t.duration and float(t.duration*t.time_base), "start", c.start_time and c.start_time/1e6, t.codec_context.name, t.codec_context.sample_rate, t.layout.name); n = 0; total = 0; end = None; gaps = []; first = []
        for p in c.demux(t):
            try: frames = p.decode()
            except av.FFmpegError as e: print("   ", repr(e)[:80]); continue
            if len(first) < 12: first.append((p.pts and round(float(p.pts*p.time_base), 3), p.duration and round(float(p.duration*p.time_base), 3), p.size, [(round(x.time, 3) if x.time is not None else None, x.samples, x.sample_rate) for x in frames][:3]))
            for x in frames:
                n += 1; total += x.samples/x.sample_rate
                if end is not None and x.time is not None and abs(x.time-end) > .03: gaps.append((round(end, 3), round(x.time, 3)))
                if x.time is not None: end = x.time + x.samples/x.sample_rate
        print("   frames", n, "sound", round(total, 3), "gaps", len(gaps), gaps[:6]); [print("      ", x) for x in first]
