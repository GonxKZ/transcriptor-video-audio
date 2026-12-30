"""What the user can choose, and the file where it is kept."""

import json
import logging
import os
from collections.abc import Sequence
from contextlib import suppress
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from typing import Any, cast

from .logs import report
from .paths import settings_file

LOG = logging.getLogger(__name__)

MODEL_SIZES = ("auto", "tiny", "base", "small", "medium", "large-v3")
# The ones that Whisper knows. With a list, each code would take a line
LANGUAGES = (  # noqa: SIM905
    "af am ar as az ba be bg bn bo br bs ca cs cy da de el en es et eu fa fi fo fr gl"
    " gu ha haw he hi hr ht hu hy id is it ja jw ka kk km kn ko la lb ln lo lt lv mg mi"
    " mk ml mn mr ms mt my ne nl nn no oc pa pl ps pt ro ru sa sd si sk sl sn so sq sr"
    " su sv sw ta te tg th tk tl tr tt uk ur uz vi yi yo yue zh"
).split()
BEAM_SIZES = range(1, 11)
THEMES = ("auto", "light", "dark")
# By device. CTranslate2 refuses to work with half precision on a processor
COMPUTE_TYPES = {
    "auto": ("auto", "int8", "int8_float32", "float32"),
    "cuda": ("auto", "int8", "int8_float16", "int8_float32", "float16", "float32"),
    "cpu": ("auto", "int8", "int8_float32", "float32"),
}

# The files from before there was a version carry these values, and nobody chose them
OLD_FACTORY = {
    "model_size": "large-v3",
    "backend": "cuda",
    "normalize_loudness": True,
    "use_word_alignment": True,
}
# The two that did nothing, and the token, which has better places to be
RETIRED = {"apply_noise_suppression", "temperature", "hf_token"}


@dataclass
class AppSettings:
    """What the user can choose, as it comes from the factory."""

    version: int = 1  # of the file
    model_size: str = "auto"
    language: str | None = None  # None to detect it
    beam_size: int = 5
    backend: str = "auto"
    compute_type: str = "auto"
    normalize_loudness: bool = False
    use_word_alignment: bool = False
    use_diarization: bool = False
    theme: str = "auto"
    show_guided_tours: bool = True

    def to_dict(self) -> dict[str, Any]:
        """Return the settings as they are written in the file."""
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "AppSettings":
        """Take what makes sense of a file and leave the rest as in the factory.

        The log gets the names of what is ignored but not their values, because one of
        them could be a token.
        """
        if "version" not in data:
            data = {
                name: value
                for name, value in data.items()
                if name not in OLD_FACTORY or OLD_FACTORY[name] != value
            }
        settings = cls()
        for field in fields(cls):
            if field.name == "version" or field.name not in data:
                continue
            value = data[field.name]
            # The type too, because for Python True is 1 and 5.0 is 5
            if any(
                type(value) is type(choice) and value == choice
                for choice in choices(settings)[field.name]
            ):
                setattr(settings, field.name, value)
            else:
                LOG.warning(
                    "The value of %s in the settings is not possible. It stays as %r",
                    field.name,
                    getattr(settings, field.name),
                )
        for name in data.keys() - settings.to_dict().keys() - RETIRED:
            LOG.warning("There is no setting called %r, so it is ignored", name)
        return settings


def choices(settings: AppSettings) -> dict[str, Sequence[str | int | None]]:
    """Return what each setting accepts, given the ones that go before it."""
    # Only the largest model has a word for Cantonese
    cantonese = settings.model_size == "large-v3"
    languages = [code for code in LANGUAGES if code != "yue" or cantonese]
    return {
        "model_size": MODEL_SIZES,
        "language": (None, *languages),
        "beam_size": BEAM_SIZES,
        "backend": tuple(COMPUTE_TYPES),
        "compute_type": COMPUTE_TYPES[settings.backend],
        "normalize_loudness": (False, True),
        "use_word_alignment": (False, True),
        "use_diarization": (False, True),
        "theme": THEMES,
        "show_guided_tours": (False, True),
    }


class ConfigManager:
    """The settings in use and the file where they are kept."""

    def __init__(self, config_path: str | Path | None = None) -> None:
        """Read the settings, or take the ones from the factory if there are none."""
        self.config_path = Path(config_path) if config_path else settings_file()
        self.settings = AppSettings()
        self.load_settings()

    def load_settings(self) -> None:
        """Read the file. If it makes no sense, it stays there until the next save."""
        data = _read(self.config_path)
        self.settings = AppSettings.from_dict(data)
        if data.get("hf_token"):
            report(
                f"There is a Hugging Face token in {self.config_path}. Transcriptor "
                "does not keep it there any more: it takes the one that the command "
                '"hf auth login" saves, or the one in the HF_TOKEN variable.\n\n'
                "To go on using this one, copy it from the file to that command. It "
                "will be gone from the file as soon as the settings are saved again, "
                "for example when you choose a theme."
            )

    def save_settings(self) -> bool:
        """Write the file, and leave the one before as it was if something fails.

        The user is told about the failure here, so the caller has nothing to add.
        """
        content = json.dumps(self.settings.to_dict(), indent=2) + "\n"
        # Where a link leads, because the new file would take the place of the link
        real_path = Path(os.path.realpath(self.config_path))
        draft = real_path.with_name(real_path.name + ".tmp")
        try:
            draft.parent.mkdir(parents=True, exist_ok=True)
            with open(draft, "w", encoding="utf-8") as file:
                file.write(content)
                file.flush()
                # Without this, a power cut could leave the new name on an empty file
                os.fsync(file.fileno())
            os.replace(draft, real_path)
        except OSError as error:
            with suppress(OSError):
                draft.unlink()
            report(
                f"The settings could not be saved in {self.config_path}. What you have "
                "chosen will be lost when you close Transcriptor.",
                error,
            )
            return False
        return True


def copy_settings(source: Path) -> None:
    """Begin with the settings of a folder where the program cannot write.

    Without the token of an old file. ConfigManager would promise that it will be gone
    from there, and it would only be gone from the copy.
    """
    config = ConfigManager()
    config.settings = AppSettings.from_dict(_read(source))
    config.save_settings()


def _read(path: Path) -> dict[str, Any]:
    """Return what the file has, or nothing if it is not there or makes no sense."""
    try:
        return _parse(path)
    except (FileNotFoundError, NotADirectoryError):
        pass
    except (OSError, ValueError) as error:
        report(
            f"The settings in {path} cannot be read, so Transcriptor starts with the "
            "factory ones.",
            error,
        )
    return {}


def _parse(path: Path) -> dict[str, Any]:
    try:
        # Some editors of Windows begin the file with a mark, which "utf-8" rejects
        data = json.loads(path.read_text("utf-8-sig"))
    except RecursionError as error:
        raise ValueError("There are too many values inside others") from error
    if not isinstance(data, dict):
        raise ValueError("It is not a list of settings with their values")
    return cast(dict[str, Any], data)
