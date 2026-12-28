#!/bin/bash
# Test runner script for the Transcriptor application

echo "Running Transcriptor tests..."

# Activate virtual environment
source .venv/bin/activate

# Run the tests
python -m pytest -v

echo "Tests completed."