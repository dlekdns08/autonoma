"""scripts/release_notes.py: changelog section extraction."""

from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location(
    "release_notes", ROOT / "scripts" / "release_notes.py"
)
assert spec and spec.loader
release_notes = importlib.util.module_from_spec(spec)
spec.loader.exec_module(release_notes)

CHANGELOG = """# Changelog

## [Unreleased]

### Added
- pending

## [0.2.0] - 2026-12-01

### Fixed
- a thing

## [0.1.0] - 2026-04-01

- first
"""


def test_section_stops_at_next_version() -> None:
    assert release_notes.section(CHANGELOG, "0.2.0") == "### Fixed\n- a thing"
    assert release_notes.section(CHANGELOG, "0.1.0") == "- first"


def test_missing_section_is_none() -> None:
    assert release_notes.section(CHANGELOG, "9.9.9") is None
    # "0.2.0" must not match as a prefix of another version.
    assert release_notes.section(CHANGELOG.replace("[0.2.0]", "[0.2.01]"), "0.2.0") is None


def test_tag_must_match_pyproject_version(capsys) -> None:  # type: ignore[no-untyped-def]
    assert release_notes.main(["v0.0.0-nope"]) == 1
    assert "!= pyproject version" in capsys.readouterr().err


def test_project_version_is_readable() -> None:
    assert release_notes.project_version().count(".") == 2
