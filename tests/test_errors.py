"""Swallowed exceptions are counted, not invisible."""

from __future__ import annotations

import logging

import pytest

from autonoma import errors
from autonoma.observability_otel import prom_registry


def _value(module: str, exc: str, level: str) -> float:
    for line in prom_registry.render().splitlines():
        if (
            line.startswith(errors.METRIC + "{")
            and f'module="{module}"' in line
            and f'type="{exc}"' in line
            and f'level="{level}"' in line
        ):
            return float(line.rsplit(" ", 1)[1])
    return 0.0


@pytest.fixture
def log() -> logging.Logger:
    errors.install_exception_counter()
    return logging.getLogger("autonoma.test_errors_probe")


def test_exc_info_records_are_counted(log: logging.Logger) -> None:
    before = _value("test_errors_probe", "KeyError", "warning")
    try:
        raise KeyError("k")
    except KeyError:
        log.warning("lookup failed", exc_info=True)
    assert _value("test_errors_probe", "KeyError", "warning") == before + 1


def test_exception_passed_as_format_arg_is_counted(log: logging.Logger) -> None:
    before = _value("test_errors_probe", "ValueError", "error")
    log.error("bad thing: %s", ValueError("v"))
    assert _value("test_errors_probe", "ValueError", "error") == before + 1


def test_plain_records_are_not_counted(log: logging.Logger) -> None:
    before = prom_registry.render().count(errors.METRIC + "{")
    log.warning("nothing to see: %s", "text")
    assert prom_registry.render().count(errors.METRIC + "{") == before


def test_swallowed_counts_once_even_when_debug_is_enabled(log: logging.Logger) -> None:
    log.setLevel(logging.DEBUG)
    try:
        before = _value("test_errors_probe", "OSError", "debug")
        errors.swallowed(log, "closing socket", OSError("gone"))
        assert _value("test_errors_probe", "OSError", "debug") == before + 1
    finally:
        log.setLevel(logging.NOTSET)


def test_swallowed_counts_when_debug_is_filtered(log: logging.Logger) -> None:
    log.setLevel(logging.WARNING)
    try:
        before = _value("test_errors_probe", "RuntimeError", "debug")
        errors.swallowed(log, "best effort", RuntimeError("x"))
        assert _value("test_errors_probe", "RuntimeError", "debug") == before + 1
    finally:
        log.setLevel(logging.NOTSET)


def test_install_is_idempotent() -> None:
    a = errors.install_exception_counter()
    b = errors.install_exception_counter()
    assert a is b
    assert logging.getLogger("autonoma").handlers.count(a) == 1


async def test_reap_absorbs_cancellation_and_counts_failures(log: logging.Logger) -> None:
    import asyncio

    async def forever() -> None:
        await asyncio.sleep(3600)

    async def boom() -> None:
        raise LookupError("already dead")

    t = asyncio.create_task(forever())
    await asyncio.sleep(0)
    t.cancel()
    await errors.reap(t, log, "a cancelled task")  # must not raise

    before = _value("test_errors_probe", "LookupError", "warning")
    await errors.reap(asyncio.create_task(boom()), log, "a failed task")
    assert _value("test_errors_probe", "LookupError", "warning") == before + 1
