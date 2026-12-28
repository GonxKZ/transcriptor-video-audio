"""Turn video and audio into text without anything leaving the computer."""

import os

# onnxruntime tells Microsoft how it is used, pyannote.audio tells pyannoteAI and
# huggingface_hub tells Hugging Face. They only look at these variables when they are
# imported, and this module always goes before
os.environ.setdefault("ORT_DISABLE_TELEMETRY", "1")
os.environ.setdefault("PYANNOTE_METRICS_ENABLED", "false")
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
