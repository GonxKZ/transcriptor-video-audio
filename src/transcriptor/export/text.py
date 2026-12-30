"""What all the formats do with a time and with a text."""

import re

# Nobody sees them, and one is enough for a player to refuse the whole subtitle. The
# ones that work as a space or as a line break are not here
CONTROL = re.compile(r"[\x00-\x08\x0e-\x1b\x7f-\x84\x86-\x9f\ufffe\uffff]")


def milliseconds(seconds: float) -> int:
    return round(seconds * 1000)


def visible(text: str) -> str:
    """Remove the control characters."""
    return CONTROL.sub("", text)


def one_line(text: str) -> str:
    return " ".join(visible(text).split())
