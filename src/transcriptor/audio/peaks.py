"""The outline of a recording: how far its sound goes up and down at each moment."""

import math
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import soundfile as sf
from numpy.typing import NDArray

# An hour at 16 kHz gets one every 3.4 ms, and no recording takes more than 8 MB
MOST_STRETCHES = 2**20
# What is read at a time, counting every channel: 4 MB
BLOCK_SAMPLES = 2**20


class PeaksError(Exception):
    """The audio could not be read. The message is for the user."""


@dataclass(frozen=True)
class Peaks:
    """The lowest and the highest sample of each stretch, where full scale is 1."""

    lowest: NDArray[np.float32]
    highest: NDArray[np.float32]
    # In seconds, both. The last stretch may be shorter than the others
    stretch: float
    duration: float

    def between(
        self, edges: NDArray[np.float64]
    ) -> tuple[NDArray[np.float32], NDArray[np.float32]]:
        """Sum up what sounds between each of these seconds and the next one.

        Where there is less than one stretch, that one is repeated.
        """
        places = edges / self.stretch
        starts = np.clip(places[:-1], 0, self.lowest.size - 1).astype(np.intp)
        # Without an end, the last column would sum up the rest of the recording
        end = max(int(starts[-1]) + 1, math.ceil(places[-1]))
        return (
            np.minimum.reduceat(self.lowest[:end], starts),
            np.maximum.reduceat(self.highest[:end], starts),
        )


def read_peaks(
    path: str | Path, *, cancelled: Callable[[], bool] = lambda: False
) -> Peaks | None:
    """Read a recording of any length a little at a time.

    ``cancelled`` is asked before each block, and nothing comes back if it says yes.
    """
    lowest = [np.empty(0, np.float32)]
    highest = [np.empty(0, np.float32)]
    length = 0
    name = Path(path).name
    try:
        # libsndfile does not tell a file that is missing from one that is damaged, and
        # it only finds those whose name is text
        with Path(path).open("rb") as stream, sf.SoundFile(stream) as file:
            rate = file.samplerate
            size = max(1, math.ceil(file.frames / MOST_STRETCHES))
            # A block has whole stretches, so none is shared by two of them
            frames = max(1, BLOCK_SAMPLES // (size * file.channels)) * size
            # Not file.blocks(): when the file ends too soon, it makes up the rest
            while len(block := file.read(frames, dtype="float32", always_2d=True)):
                if cancelled():
                    return None
                starts = np.arange(0, len(block), size)
                lowest.append(np.minimum.reduceat(block, starts).min(axis=1))
                highest.append(np.maximum.reduceat(block, starts).max(axis=1))
                length += len(block)
    except OSError as error:
        raise PeaksError(
            f"The sound of {name} cannot be drawn: the file is missing or cannot be "
            "opened. Add the recording again."
        ) from error
    except sf.SoundFileError as error:
        raise PeaksError(
            f"The sound of {name} cannot be drawn: the file is damaged or is not audio."
            " Add the recording again."
        ) from error
    return Peaks(
        lowest=np.nan_to_num(np.concatenate(lowest), nan=0, posinf=1, neginf=-1),
        highest=np.nan_to_num(np.concatenate(highest), nan=0, posinf=1, neginf=-1),
        stretch=size / rate,
        duration=length / rate,
    )
