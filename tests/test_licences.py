"""The check that stops a dependency whose licence nobody has accepted."""

from importlib.metadata import Distribution
from pathlib import Path
from typing import Any

import pytest

from tools.licences import problems

GPL = "GNU General Public License v2 (GPLv2)"
RULES: dict[str, Any] = {
    "accepted": ["Apache-2.0", "Apache Software License", "MIT", "MIT License"],
    "exceptions": [{"packages": ["builder"], "declares": [GPL], "reason": "A tool"}],
}
BUILDER = f"Classifier: License :: OSI Approved :: {GPL}"


def install(
    folder: Path, name: str, metadata: str, licence_file: str = ""
) -> Distribution:
    """Leave what an installer writes about a package."""
    info = folder / f"{name}-1.0.dist-info"
    (info / "licenses").mkdir(parents=True)
    (info / "licenses" / "LICENSE").write_text(licence_file, encoding="utf-8")
    header = f"Metadata-Version: 2.4\nName: {name}\nVersion: 1.0\n"
    (info / "METADATA").write_text(f"{header}{metadata}\n", encoding="utf-8")
    return Distribution.at(info)


@pytest.fixture
def builder(tmp_path: Path) -> Distribution:
    return install(tmp_path, "Builder", BUILDER)


@pytest.mark.parametrize(
    ("metadata", "licence_file"),
    [
        ("License-Expression: MIT", ""),
        ("License-Expression: (MIT OR Apache-2.0) AND MIT", ""),
        ("Classifier: License :: OSI Approved :: MIT License", ""),
        (
            "Classifier: License :: OSI Approved\n"
            "Classifier: License :: OSI Approved :: MIT License",
            "",
        ),
        ("License: MIT", ""),
        ("License-File: LICENSE", "\nMIT License\n\nCopyright (c) 2020 Somebody\n"),
    ],
)
def test_an_accepted_licence_passes(
    builder: Distribution, tmp_path: Path, metadata: str, licence_file: str
) -> None:
    package = install(tmp_path, "library", metadata, licence_file)

    assert problems([builder, package], RULES) == []


@pytest.mark.parametrize(
    ("metadata", "licence_file", "declared"),
    [
        ("License-Expression: GPL-3.0-only", "", "GPL-3.0-only"),
        ("License-Expression: MIT AND GPL-3.0-only", "", "GPL-3.0-only"),
        ("License: GPL v3", "", "GPL v3"),
        (
            "Classifier: License :: OSI Approved :: Apache Software License\n"
            f"Classifier: License :: OSI Approved :: {GPL}",
            "",
            GPL,
        ),
        (
            "License-File: LICENSE",
            "GNU GENERAL PUBLIC LICENSE\nVersion 3, 29 June 2007\n",
            "GNU GENERAL PUBLIC LICENSE",
        ),
        # The GPL is one of the many that the Open Source Initiative has approved
        ("Classifier: License :: OSI Approved", "", "nothing"),
        ("Summary: It says nothing", "", "nothing"),
    ],
)
def test_any_other_licence_is_a_problem(
    builder: Distribution,
    tmp_path: Path,
    metadata: str,
    licence_file: str,
    declared: str,
) -> None:
    package = install(tmp_path, "library", metadata, licence_file)

    assert problems([builder, package], RULES) == [
        f"library 1.0 declares {declared}, which nobody has accepted"
    ]


def test_an_exception_ends_when_the_licence_changes(tmp_path: Path) -> None:
    builder = install(tmp_path, "builder", "License-Expression: MIT")

    assert problems([builder], RULES) == [
        f"builder 1.0 declares MIT, and its exception is for {GPL}"
    ]


def test_an_exception_that_no_package_needs_has_to_go() -> None:
    """So the check also fails if it is run where nothing is installed."""
    assert problems([], RULES) == ["builder has an exception and is not installed"]
