"""
Tests for the ONNX backend.
"""

from unittest.mock import patch

import pytest

from transcriptor.transcription.onnx_backend import (
    ONNXTranscriber,
    check_directml_availability,
    get_available_providers,
)


class TestONNXBackend:
    """Test the ONNX backend."""

    def test_check_directml_availability(self):
        """Test checking DirectML availability."""
        # Test with onnxruntime available
        with patch("transcriptor.transcription.onnx_backend.ort") as mock_ort:
            mock_ort.get_available_providers.return_value = [
                "DmlExecutionProvider",
                "CPUExecutionProvider",
            ]
            assert check_directml_availability()

            mock_ort.get_available_providers.return_value = ["CPUExecutionProvider"]
            assert not check_directml_availability()

    def test_get_available_providers(self):
        """Test getting available providers."""
        # Test with onnxruntime available
        with patch("transcriptor.transcription.onnx_backend.ort") as mock_ort:
            mock_ort.get_available_providers.return_value = ["CPUExecutionProvider"]
            providers = get_available_providers()
            assert providers == ["CPUExecutionProvider"]

    def test_onnx_transcriber_import_error(self):
        """Test ONNXTranscriber import error handling."""
        # Test with onnxruntime not available
        with (
            patch(
                "transcriptor.transcription.onnx_backend.ONNXRUNTIME_AVAILABLE", False
            ),
            pytest.raises(ImportError),
        ):
            ONNXTranscriber("test_model.onnx")
