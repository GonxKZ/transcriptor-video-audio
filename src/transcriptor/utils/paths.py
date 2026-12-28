"""Where the application keeps what it writes.

None of these functions creates anything: that is up to whoever writes there.
"""

import os
from pathlib import Path


def data_dir() -> Path:
    """Return ``TRANSCRIPTOR_HOME`` or, if it is not set, ``~/.transcriptor``."""
    chosen = os.environ.get("TRANSCRIPTOR_HOME")
    return Path(chosen) if chosen else Path.home() / ".transcriptor"


def settings_file() -> Path:
    """Return the file with the settings of the user."""
    return data_dir() / "settings.json"


def jobs_dir() -> Path:
    """Return the folder with the extracted audio and the transcriptions."""
    return data_dir() / "jobs"


def logs_dir() -> Path:
    """Return the folder with the log files."""
    return data_dir() / "logs"
