#!/usr/bin/env python3
"""Write docs/configuration.md from the Settings class.

uv run python scripts/gen_config_docs.py           # rewrite
uv run python scripts/gen_config_docs.py --check   # exit 1 if stale
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TARGET = ROOT / "docs" / "configuration.md"


def main(argv: list[str]) -> int:
    from autonoma.config_meta import render_markdown

    text = render_markdown()
    if "--check" in argv:
        current = TARGET.read_text(encoding="utf-8") if TARGET.exists() else ""
        if current != text:
            print(
                "docs/configuration.md is out of date; run "
                "`uv run python scripts/gen_config_docs.py`",
                file=sys.stderr,
            )
            return 1
        return 0
    TARGET.write_text(text, encoding="utf-8")
    print(f"wrote {TARGET.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
