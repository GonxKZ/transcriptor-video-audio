# Changelog

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Nothing has been released yet.

## Unreleased

### Added

- The text of a video or an audio reaches the editor, with the time of each sentence and each word. Files wait for their turn and are transcribed one at a time.
- Each sentence is saved as soon as it is recognized. A transcription that was cut goes on from there, and a finished one opens at once.
- The speech model is downloaded with the first file, from a fixed revision and showing its progress. A download that was cut goes on where it stopped.
- The engine tries an NVIDIA card if it finds one, and goes on with the processor if the card fails. `uv sync --extra cuda` installs the libraries of NVIDIA. Nobody has checked yet that this is enough with a real card.
- `python -m transcriptor` and the `transcriptor` command open the window. `--version` prints the version instead.
- `TRANSCRIPTOR_HOME` chooses the folder for the settings and the extracted audio.
- `uv.lock` records the exact version of every dependency.
- Every change is checked on Linux and Windows, from the format of the code to the installed wheel.
- A dependency cannot come in with a licence that is not in `.github/accepted-licences.toml`.

### Changed

- The interface uses PySide6 instead of PyQt6, whose GPL licence would have applied to the whole executable.
- The extracted audio goes to `~/.transcriptor/jobs` and no longer to a `workspace` folder wherever the application was started.
- The settings start with `auto` as the model and the device, in place of `large-v3` and `cuda`.
- Python 3.12 and 3.13 are the only versions accepted, because WhisperX does not support 3.14.
- A normal installation has 31 packages instead of 114. PyTorch, WhisperX and pyannote.audio, which nothing uses yet, are now in the extras `align` and `speakers`, and PyTorch comes without CUDA.

### Fixed

- Closing the window stops the work at once. The engine runs in another process, so if it crashes the window stays open and the next file goes on.
- Two files with the same name no longer write over the audio of each other.
- The times of the sentences count from the start of the file, and short answers such as "yes" are not lost.
- Every file that fails says why and what to do. The next one goes on.
- A recording without speech ends with "No speech found" and not with an error.
- faster-whisper can open files again. It does not work with PyAV 19, which every new installation was getting.
- The application opens with no Internet connection, and from a folder where it cannot write.
- The window says that a file has failed also when its title is in Latin-1. Until now it stayed at "running".

### Removed

- `nuitka` and `onnxruntime-directml` are no longer dependencies. Nothing used the first one, and the second writes over the same files as `onnxruntime`.
- The workflow that built and published an executable that could not start.
- The ONNX Runtime engine for computers without an NVIDIA card. Nothing used it, and it gave an empty transcript whatever the model answered. Those computers use the processor.
- `requirements.txt` and `run_tests.sh`. `uv sync` installs what `uv.lock` says, and `uv run pytest` runs the tests.
- `silero-vad` is no longer a dependency. The speech engine has a filter of its own to skip the silences.

### Security

- The application no longer downloads the code of a voice detector from GitHub to run it every time it starts.
- What a normal installation brings has no published advisories, and the check that looks for them accepts no exceptions there.
- The makers of ONNX Runtime, pyannote.audio and the Hugging Face libraries are not told how the application is used. The three libraries report it unless somebody turns it off.
