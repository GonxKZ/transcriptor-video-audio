s|(target.parent / "audio.wav.part").symlink_to("/dev/full")|(target.parent / f"audio.wav.{threading.get_ident()}.part").symlink_to("/dev/full")|
s|^import sys$|import sys\nimport threading|
