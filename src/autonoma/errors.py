"""Make swallowed exceptions visible.

The codebase catches broadly in many places on purpose: one viewer's
bad socket, one agent's malformed reply or one failed DB write must not
end a swarm run. The cost is that a failure which happens every round
looks exactly like one that never happens. Two tools fix that without
turning best-effort code into crash-prone code:

* ``ExceptionCounter`` — a logging handler on the ``autonoma`` logger
  that counts every record carrying an exception (``exc_info=...`` or an
  exception among the format args) into
  ``autonoma_handled_exceptions_total{module,type,level}``. Existing
  ``logger.warning("...: %s", exc)`` call sites are counted as they are.
* ``swallowed`` — for the sites that used to ``pass``: logs at DEBUG
  (so it stays quiet) and counts into the same metric.

A rate on that counter, by module, is the alert that the "best effort"
path has become the normal path.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable
from typing import Any

from autonoma.observability_otel import prom_registry

METRIC = "autonoma_handled_exceptions_total"
_ROOT = "autonoma"


def _count(module: str, exc_type: type[BaseException], level: str) -> None:
    prom_registry.inc(
        METRIC,
        {
            "module": module.removeprefix(_ROOT + ".") or _ROOT,
            "type": exc_type.__name__,
            "level": level.lower(),
        },
    )


class ExceptionCounter(logging.Handler):
    """Counts log records that report an exception. Emits nothing itself."""

    def emit(self, record: logging.LogRecord) -> None:
        try:
            exc_type: type[BaseException] | None = None
            if record.exc_info and record.exc_info[0] is not None:
                exc_type = record.exc_info[0]
            else:
                args = record.args
                candidates = args.values() if isinstance(args, dict) else (args or ())
                for a in candidates:
                    if isinstance(a, BaseException):
                        exc_type = type(a)
                        break
            if exc_type is not None and not getattr(record, "_autonoma_counted", False):
                _count(record.name, exc_type, record.levelname)
        except Exception:  # noqa: BLE001 — a metrics handler must never break logging
            self.handleError(record)


_installed: ExceptionCounter | None = None


def install_exception_counter() -> ExceptionCounter:
    """Attach the counter to the ``autonoma`` logger (idempotent)."""
    global _installed
    if _installed is None:
        _installed = ExceptionCounter(level=logging.DEBUG)
    root = logging.getLogger(_ROOT)
    if _installed not in root.handlers:
        root.addHandler(_installed)
    return _installed


def swallowed(
    logger: logging.Logger,
    what: str,
    exc: BaseException,
    *,
    level: int = logging.DEBUG,
) -> None:
    """Record an exception that is being ignored on purpose.

    Counted even when the logger's level filters the message out, which
    is the usual case at DEBUG — the point is the metric, not the line.
    """
    _count(logger.name, type(exc), logging.getLevelName(level))
    if logger.isEnabledFor(level):
        logger.log(
            level,
            "ignored %s in %s: %s",
            type(exc).__name__,
            what,
            exc,
            extra={"_autonoma_counted": True},
        )


async def reap(task: Awaitable[Any], logger: logging.Logger, what: str) -> None:
    """Await a task that was just cancelled (or is being shut down).

    Cancellation is the expected outcome and is absorbed. Any other
    exception means the task had already failed on its own; that is
    counted and logged at WARNING rather than vanishing with the task.
    """
    try:
        await task
    except asyncio.CancelledError:
        return
    except Exception as exc:
        swallowed(logger, what, exc, level=logging.WARNING)
