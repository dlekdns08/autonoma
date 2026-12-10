"""Introspection over ``autonoma.config.Settings``.

``Settings`` is one flat class with ~140 fields. The env names stay flat
(renaming them would break every deployed ``.env``), so the structure
lives here instead:

* ``setting_groups()`` — the fields grouped by the ``# ── Section ──``
  headers already in ``config.py``, with each field's comment. Source of
  ``docs/configuration.md`` (``scripts/gen_config_docs.py``).
* ``unknown_env_names()`` — ``AUTONOMA_*`` variables that match no
  setting. ``Settings`` uses ``extra="ignore"`` so a typo such as
  ``AUTONOMA_VIEWER_BETING_ENABLED=true`` is otherwise dropped without a
  word and the feature just stays off.
* ``enabled_features()`` — which opt-in switches are on, for the startup
  log.
"""

from __future__ import annotations

import inspect
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from autonoma.config import Settings

PREFIX = "AUTONOMA_"

# Variables read outside ``Settings`` because their names are dynamic
# (one per agent role; see ``autonoma.agents.tools.git_pr``).
DYNAMIC_ENV_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"^AUTONOMA_AGENT_GH_(NAME|EMAIL|TOKEN)_[A-Z0-9_]+$"),
)

_SECTION = re.compile(r"^\s{4}# ─+ (?P<title>.+?) ─*\s*$")
_FIELD = re.compile(r"^\s{4}(?P<name>[a-z_][a-z0-9_]*)\s*:")
_COMMENT = re.compile(r"^\s{4}# ?(?P<text>.*)$")


@dataclass(frozen=True)
class SettingDoc:
    name: str
    type: str
    default: Any
    comment: str

    @property
    def env(self) -> str:
        return PREFIX + self.name.upper()


@dataclass
class SettingGroup:
    title: str
    settings: list[SettingDoc] = field(default_factory=list)


def _type_name(annotation: Any) -> str:
    text = getattr(annotation, "__name__", None) if isinstance(annotation, type) else None
    text = text or str(annotation)
    return text.replace("typing.", "").replace("pathlib.", "").replace("NoneType", "None")


def setting_groups() -> list[SettingGroup]:
    """Every setting, grouped by the section header it sits under in config.py."""
    lines = inspect.getsource(Settings).splitlines()
    fields = Settings.model_fields
    groups: list[SettingGroup] = [SettingGroup("General")]
    pending: list[str] = []
    for line in lines:
        if m := _SECTION.match(line):
            groups.append(SettingGroup(m["title"].strip()))
            pending = []
        elif (m := _FIELD.match(line)) and m["name"] in fields:
            info = fields[m["name"]]
            groups[-1].settings.append(
                SettingDoc(
                    name=m["name"],
                    type=_type_name(info.annotation),
                    default=info.default,
                    comment=" ".join(t for t in pending if t).strip(),
                )
            )
            pending = []
        elif m := _COMMENT.match(line):
            pending.append(m["text"].strip())
        elif not line.strip():
            pending = []
    seen = {s.name for g in groups for s in g.settings}
    missing = set(fields) - seen
    if missing:  # a field the line parser could not place: never drop it
        groups.append(
            SettingGroup(
                "Other",
                [
                    SettingDoc(n, _type_name(fields[n].annotation), fields[n].default, "")
                    for n in sorted(missing)
                ],
            )
        )
    return [g for g in groups if g.settings]


def _env_file_names(path: Path) -> set[str]:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return set()
    names: set[str] = set()
    for raw in text.splitlines():
        line = raw.strip().removeprefix("export ").strip()
        if line and not line.startswith("#") and "=" in line:
            names.add(line.split("=", 1)[0].strip())
    return names


def unknown_env_names(
    environ: Mapping[str, str],
    env_file: Path | None = None,
) -> list[str]:
    """``AUTONOMA_*`` names set in the environment or ``.env`` that nothing reads."""
    known = {PREFIX + name.upper() for name in Settings.model_fields}
    names = {k for k in environ if k.upper().startswith(PREFIX)}
    if env_file is not None:
        names |= {k for k in _env_file_names(env_file) if k.upper().startswith(PREFIX)}
    return sorted(
        n
        for n in names
        if n.upper() not in known and not any(p.match(n.upper()) for p in DYNAMIC_ENV_PATTERNS)
    )


def enabled_features(s: Settings) -> list[str]:
    """Names of the boolean ``*_enabled`` switches that are on."""
    return sorted(
        name.removesuffix("_enabled")
        for name, info in Settings.model_fields.items()
        if name.endswith("_enabled") and getattr(s, name) is True
    )


def _fmt_default(value: Any) -> str:
    if value is None:
        return "*(unset)*"
    if isinstance(value, bool):
        return f"`{str(value).lower()}`"
    if isinstance(value, str):
        return "*(empty)*" if value == "" else f"`{value}`"
    return f"`{value}`"


def render_markdown() -> str:
    """The body of ``docs/configuration.md``."""
    groups = setting_groups()
    total = sum(len(g.settings) for g in groups)
    out = [
        "# Configuration reference",
        "",
        "<!-- Generated by scripts/gen_config_docs.py from src/autonoma/config.py. Do not edit. -->",
        "",
        f"Autonoma reads {total} settings from the environment or a `.env` file in the",
        "working directory. Each is the field name upper-cased with an `AUTONOMA_`",
        "prefix. A variable with that prefix that matches no setting is ignored, and",
        "the API logs a warning naming it at startup.",
        "",
        "`.env.example` is the curated starting point; this page is the complete list.",
        "`ANTHROPIC_API_KEY` and `OPENAI_API_KEY` are also accepted without the prefix.",
        "Per-agent Git identities (`AUTONOMA_AGENT_GH_NAME_<ROLE>`, `_EMAIL_`, `_TOKEN_`)",
        "and `GH_TOKEN` / `GH_TOKEN_FILE` are read directly by the Git tooling.",
        "",
    ]
    for g in groups:
        out += [f"## {g.title}", "", "| Variable | Type | Default | Notes |", "|---|---|---|---|"]
        for s in g.settings:
            note = s.comment.replace("|", "\\|").replace("``", "`")
            typ = s.type.replace("|", "\\|")
            out.append(f"| `{s.env}` | `{typ}` | {_fmt_default(s.default)} | {note} |")
        out.append("")
    return "\n".join(out)
