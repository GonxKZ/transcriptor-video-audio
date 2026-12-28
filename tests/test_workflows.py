"""The workflows that check every change."""

from pathlib import Path

import pytest

WORKFLOWS = Path(__file__).parents[1] / ".github" / "workflows"


@pytest.mark.parametrize("name", sorted(path.name for path in WORKFLOWS.iterdir()))
def test_a_step_stops_if_what_fails_comes_before_a_pipe(name: str) -> None:
    """GitHub turns pipefail on only when the workflow asks for bash by its name."""
    workflow = (WORKFLOWS / name).read_text(encoding="utf-8")

    assert "\ndefaults:\n  run:\n    shell: bash\n" in workflow
