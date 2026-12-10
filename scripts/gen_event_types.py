#!/usr/bin/env python3
"""Generate the frontend's event types and the event catalogue.

    uv run python scripts/gen_event_types.py           # rewrite both files
    uv run python scripts/gen_event_types.py --check   # exit 1 if stale

Inputs: ``autonoma.events`` (which names reach a browser) and a static
scan of ``src/autonoma`` for emit sites (which payload keys each event
carries). Outputs:

* ``web/src/lib/generated/events.ts`` — ``ServerEventName`` and
  ``ServerEventPayloads``.
* ``docs/events.md`` — the catalogue.
"""

from __future__ import annotations

import ast
import sys
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src" / "autonoma"
TS_TARGET = ROOT / "web" / "src" / "lib" / "generated" / "events.ts"
MD_TARGET = ROOT / "docs" / "events.md"


@dataclass
class EmitInfo:
    keys: set[str] = field(default_factory=set)
    open_ended: bool = False  # some site passes **kwargs
    sites: set[str] = field(default_factory=set)


def _literal_names(node: ast.expr) -> list[str]:
    """Event names an expression can evaluate to, when that is static.

    Handles a plain string and ``"a" if cond else "b"``.
    """
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return [node.value]
    if isinstance(node, ast.IfExp):
        return _literal_names(node.body) + _literal_names(node.orelse)
    return []


def _call_name(call: ast.Call) -> str:
    f = call.func
    if isinstance(f, ast.Attribute):
        return f.attr
    if isinstance(f, ast.Name):
        return f.id
    return ""


def scan_emits(src: Path = SRC) -> tuple[dict[str, EmitInfo], dict[str, EmitInfo]]:
    """Return ``(bus_emits, direct_sends)`` found in the source tree.

    A bus emit is any call to something named ``emit`` / ``_emit`` /
    ``_spawn_emit`` / ``_fire_event`` etc. whose first argument is a
    static event name. A direct send is ``send_to_ws(ws, "name", {...})``.
    """
    bus: dict[str, EmitInfo] = {}
    direct: dict[str, EmitInfo] = {}
    for path in sorted(src.rglob("*.py")):
        rel = path.relative_to(src).as_posix()
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            name = _call_name(node)
            if name == "send_to_ws" and len(node.args) >= 2:
                for ev in _literal_names(node.args[1]):
                    info = direct.setdefault(ev, EmitInfo())
                    info.sites.add(rel)
                    payload = node.args[2] if len(node.args) > 2 else None
                    if isinstance(payload, ast.Dict):
                        for k in payload.keys:
                            if isinstance(k, ast.Constant) and isinstance(k.value, str):
                                info.keys.add(k.value)
                            else:
                                info.open_ended = True
                    elif payload is not None:
                        info.open_ended = True
            elif ("emit" in name.lower() or name == "_fire_event") and node.args:
                for ev in _literal_names(node.args[0]):
                    if "." not in ev:
                        continue  # not an event name (e.g. logging emit helpers)
                    info = bus.setdefault(ev, EmitInfo())
                    info.sites.add(rel)
                    for kw in node.keywords:
                        if kw.arg is None:
                            info.open_ended = True
                        else:
                            info.keys.add(kw.arg)
    return bus, direct


def _raw_direct_sends(src: Path = SRC) -> set[str]:
    """Names sent as hand-built ``{"event": "x", ...}`` dicts in api.py."""
    names: set[str] = set()
    tree = ast.parse((src / "api.py").read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Dict):
            for k, v in zip(node.keys, node.values):
                if (
                    isinstance(k, ast.Constant)
                    and k.value == "event"
                    and isinstance(v, ast.Constant)
                    and isinstance(v.value, str)
                ):
                    names.add(v.value)
    return names


def _payload_type(info: EmitInfo | None) -> str:
    if info is None or (not info.keys and info.open_ended) or (not info.keys and not info.sites):
        return "Record<string, unknown>"
    if not info.keys:
        return "Record<string, never>"
    body = " ".join(f"{k}?: unknown;" for k in sorted(info.keys))
    return f"{{ {body} }}" + (" & Record<string, unknown>" if info.open_ended else "")


def render() -> tuple[str, str]:
    sys.path.insert(0, str(ROOT / "src"))
    from autonoma import events  # noqa: PLC0415

    bus, direct = scan_emits()
    merged: dict[str, EmitInfo | None] = {}
    for name in events.ALL_SERVER_EVENTS:
        infos = [d[name] for d in (bus, direct) if name in d]
        if not infos:
            merged[name] = None
            continue
        info = EmitInfo()
        for i in infos:
            info.keys |= i.keys
            info.open_ended |= i.open_ended
            info.sites |= i.sites
        merged[name] = info

    ts = [
        "// Generated by scripts/gen_event_types.py from src/autonoma/events.py.",
        "// Do not edit: run `uv run python scripts/gen_event_types.py`.",
        "",
        "/** Every event name the server can send on /api/ws. */",
        "export const SERVER_EVENT_NAMES = [",
        *[f'  "{n}",' for n in events.ALL_SERVER_EVENTS],
        "] as const;",
        "",
        "export type ServerEventName = (typeof SERVER_EVENT_NAMES)[number];",
        "",
        "const NAME_SET: ReadonlySet<string> = new Set(SERVER_EVENT_NAMES);",
        "",
        "export function isServerEventName(name: string): name is ServerEventName {",
        "  return NAME_SET.has(name);",
        "}",
        "",
        "/**",
        " * Payload keys seen at each event's emit sites. Values are `unknown`:",
        " * the server does not declare their types, so narrow before use.",
        " */",
        "export interface ServerEventPayloads {",
        *[f'  "{n}": {_payload_type(merged[n])};' for n in events.ALL_SERVER_EVENTS],
        "}",
        "",
        "export interface ServerMessage<E extends ServerEventName = ServerEventName> {",
        "  event: E;",
        "  data: Record<string, unknown>;",
        "}",
        "",
    ]

    forwarded = set(events.BUS_FORWARDED)
    md = [
        "# WebSocket event catalogue",
        "",
        "<!-- Generated by scripts/gen_event_types.py. Do not edit. -->",
        "",
        f"The {len(events.ALL_SERVER_EVENTS)} events a browser can receive on `/api/ws`, as",
        '`{"event": name, "data": {...}}`. *bus* events are emitted in-process and',
        "bridged to the socket; *direct* events are sent by the endpoint itself. The",
        "list is `src/autonoma/events.py`; payload keys are read from the emit sites.",
        "",
        "| Event | Kind | Payload keys | Emitted in |",
        "|---|---|---|---|",
    ]
    for n in events.ALL_SERVER_EVENTS:
        info = merged[n]
        kind = "bus" if n in forwarded else "direct"
        if n in forwarded and n in events.DIRECT_EVENTS:
            kind = "bus + direct"
        keys = ", ".join(f"`{k}`" for k in sorted(info.keys)) if info and info.keys else "—"
        if info and info.open_ended:
            keys += " (+ dynamic)"
        sites = ", ".join(f"`{s}`" for s in sorted(info.sites)) if info and info.sites else "—"
        md.append(f"| `{n}` | {kind} | {keys} | {sites} |")
    not_forwarded = sorted(set(bus) - forwarded)
    md += [
        "",
        "## Internal bus events",
        "",
        f"{len(not_forwarded)} events are emitted on the bus and not forwarded to browsers. They",
        "drive server-side reactions, traces and metrics. To surface one in the UI,",
        "add it to `BUS_FORWARDED` and regenerate:",
        "",
        ", ".join(f"`{n}`" for n in not_forwarded) + ".",
        "",
    ]
    return "\n".join(ts), "\n".join(md)


def main(argv: list[str]) -> int:
    ts, md = render()
    stale = []
    for target, text in ((TS_TARGET, ts), (MD_TARGET, md)):
        if "--check" in argv:
            if not target.exists() or target.read_text(encoding="utf-8") != text:
                stale.append(target.relative_to(ROOT).as_posix())
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")
            print(f"wrote {target.relative_to(ROOT)}")
    if stale:
        print(
            f"stale: {', '.join(stale)}; run `uv run python scripts/gen_event_types.py`",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
