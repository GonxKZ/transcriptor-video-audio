# Changelog

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Nothing has been released yet.

## Unreleased

### Added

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
- PyTorch is installed without CUDA, which takes 3 GB of disk instead of 8.

### Fixed

- faster-whisper can open files again. It does not work with PyAV 19, which every new installation was getting.
- The application opens with no Internet connection, and from a folder where it cannot write.
- The window says that a file has failed also when its title is in Latin-1. Until now it stayed at "running".

### Removed

- `nuitka` and `onnxruntime-directml` are no longer dependencies. Nothing used the first one, and the second writes over the same files as `onnxruntime`.
- The workflow that built and published an executable that could not start.

### Security

- The voice detector comes from the installed `silero-vad` package. Until now the application downloaded its code from GitHub and ran it every time it started.
- The makers of ONNX Runtime, pyannote.audio and the Hugging Face libraries are not told how the application is used. The three libraries report it unless somebody turns it off.
