"""Fail if an installed package has a licence that nobody has accepted.

.github/accepted-licences.toml says which ones are. The Security workflow installs the
whole uv.lock before it looks:

    uv run --locked --all-extras --all-groups python tools/licences.py
"""

import re
import sys
import tomllib
from collections.abc import Iterable
from importlib.metadata import Distribution, distributions
from pathlib import Path
from typing import Any

RULES = Path(__file__).parents[1] / ".github" / "accepted-licences.toml"


def declared_by(package: Distribution) -> set[str]:
    """Return every licence that a package names, in its own words.

    If the metadata does not name any, the first line of its licence files does.
    """
    metadata = package.metadata
    expression = metadata.get("License-Expression")
    classifiers = {
        text.rpartition(" :: ")[2]
        for text in metadata.get_all("Classifier") or []
        if text.startswith("License ::")
    } - {"OSI Approved"}
    if classifiers and not expression:
        return classifiers

    texts = [expression or metadata.get("License") or ""]
    if texts == [""]:
        files = metadata.get_all("License-File") or []
        texts = [package.read_text(f"licenses/{file}") or "" for file in files]
    # An expression such as "MIT AND (Apache-2.0 OR 0BSD)" names three
    first_lines = " AND ".join(text.strip().partition("\n")[0] for text in texts)
    names = re.split(r"\b(?:AND|OR|WITH)\b|[()]", first_lines)
    return {name.strip() for name in names} - {""}


def problems(packages: Iterable[Distribution], rules: dict[str, Any]) -> list[str]:
    """Compare what the packages declare with what the rules accept.

    A package that names several licences needs them all, because each one may be for
    a different part of it.
    """
    accepted = set(rules["accepted"])
    exceptions = {
        name: set(exception["declares"])
        for exception in rules["exceptions"]
        for name in exception["packages"]
    }
    installed = {
        re.sub(r"[-_.]+", "-", package.name).lower(): package for package in packages
    }

    def listed(licences: set[str]) -> str:
        return " and ".join(sorted(licences))

    found: list[str] = []
    for name, package in sorted(installed.items()):
        declared = declared_by(package) or {"nothing"}
        expected = exceptions.get(name)
        if expected is None and not declared <= accepted:
            verdict = f"{listed(declared - accepted)}, which nobody has accepted"
        elif expected is not None and declared != expected:
            verdict = f"{listed(declared)}, and its exception is for {listed(expected)}"
        else:
            continue
        found.append(f"{name} {package.version} declares {verdict}")
    for name in sorted(exceptions.keys() - installed.keys()):
        found.append(f"{name} has an exception and is not installed")
    return found


if __name__ == "__main__":
    packages = list(distributions())
    if found := problems(packages, tomllib.loads(RULES.read_text(encoding="utf-8"))):
        sys.exit("\n".join(found))
    count = len({package.name for package in packages})
    print(f"The {count} packages have licences that are accepted")
