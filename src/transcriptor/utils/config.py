"""
Application configuration and settings management.
"""

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from .paths import settings_file


@dataclass
class AppSettings:
    """Application settings data class."""

    # Audio processing settings
    normalize_loudness: bool = True
    apply_noise_suppression: bool = False

    # Transcription settings
    model_size: str = "auto"  # auto, tiny, base, small, medium, large-v3
    language: str | None = None  # None for auto-detection
    beam_size: int = 5
    temperature: float = 0.0
    use_word_alignment: bool = True
    use_diarization: bool = False

    # Diarization settings
    hf_token: str | None = None

    # Backend settings
    backend: str = "auto"  # auto, cuda, cpu

    # UI settings
    theme: str = "auto"  # auto, light, dark
    show_guided_tours: bool = True

    def to_dict(self) -> dict[str, Any]:
        """Convert settings to dictionary."""
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "AppSettings":
        """Create settings from dictionary."""
        return cls(**data)


class ConfigManager:
    """Manages application configuration."""

    def __init__(self, config_path: str | None = None):
        """Initialize configuration manager."""
        self.config_path = Path(config_path) if config_path else settings_file()

        self.settings = AppSettings()
        self.load_settings()

    def load_settings(self) -> bool:
        """Load settings from file."""
        if not self.config_path.exists():
            self.save_settings()  # Create default config
            return False

        try:
            with open(self.config_path) as f:
                data = json.load(f)
                self.settings = AppSettings.from_dict(data)
            return True
        except Exception as e:
            print(f"Error loading settings: {e}")
            return False

    def save_settings(self) -> bool:
        """Save settings to file."""
        try:
            self.config_path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.config_path, "w") as f:
                json.dump(self.settings.to_dict(), f, indent=2)
            return True
        except Exception as e:
            print(f"Error saving settings: {e}")
            return False

    def update_settings(self, **kwargs: Any) -> bool:
        """Update settings with provided values."""
        for key, value in kwargs.items():
            if hasattr(self.settings, key):
                setattr(self.settings, key, value)
        return self.save_settings()
