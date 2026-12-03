#!/usr/bin/env python3
"""Print the CHANGELOG.md section for a release tag.

    python scripts/release_notes.py v0.2.0

Fails (exit 1) when the tag does not match ``version`` in pyproject.toml
or CHANGELOG.md has no ``## [X.Y.Z]`` section, so a tag can't be
released with stale metadata. ``--check`` validates without printing.
"""

from __future__ import annotations

import re
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def project_version(root: Path = ROOT) -> str:
    with (root / "pyproject.toml").open("rb") as fh:
        return tomllib.load(fh)["project"]["version"]


def section(changelog: str, version: str) -> str | None:
    """Body of ``## [version]`` up to the next ``## [`` heading."""
    pattern = re.compile(
        rf"^## \[{re.escape(version)}\][^\n]*\n(.*?)(?=^## \[|\Z)", re.DOTALL | re.MULTILINE
    )
    m = pattern.search(changelog)
    return m.group(1).strip() if m else None


def main(argv: list[str]) -> int:
    args = [a for a in argv if a != "--check"]
    if len(args) != 1:
        print(__doc__, file=sys.stderr)
        return 2
    version = args[0].removeprefix("v")
    declared = project_version()
    if version != declared:
        print(f"tag {args[0]} != pyproject version {declared}", file=sys.stderr)
        return 1
    body = section((ROOT / "CHANGELOG.md").read_text(encoding="utf-8"), version)
    if not body:
        print(f"CHANGELOG.md has no non-empty section for [{version}]", file=sys.stderr)
        return 1
    if "--check" not in argv:
        print(body)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
