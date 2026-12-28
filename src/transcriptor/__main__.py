"""Open Transcriptor, as ``python -m transcriptor`` or the ``transcriptor`` command."""

import argparse
import multiprocessing
from importlib.metadata import version


def main() -> None:
    """Read the command line and open the window."""
    parser = argparse.ArgumentParser(
        prog="transcriptor", description="Open the Transcriptor window."
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {version('transcriptor-video-audio')}",
    )
    # Anything else is for Qt, which reads its own options from sys.argv
    parser.parse_known_args()

    # Not at the top: a child process imports this module again, and it does not
    # need Qt
    from transcriptor.main import main as open_window

    open_window()


if __name__ == "__main__":
    multiprocessing.freeze_support()
    main()
