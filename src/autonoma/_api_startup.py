"""Process start-up work: account/policy bootstrap, the startup log and model warm-ups.

Extracted from ``autonoma.api`` and re-exported there.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

from autonoma._api_cookies import _cookie_samesite
from autonoma._api_persist import (  # noqa: F401 — re-exported
    _insert_file_history,
    _record_run_summary,
    _upsert_checkpoint,
)
from autonoma.auth import (
    hash_password,
)
from autonoma.config import settings
from autonoma.db.users import (
    create_user,
    get_user_by_username,
)

logger = logging.getLogger(__name__)


async def _bootstrap_admin_user() -> None:
    """Create the default admin user on startup if conditions are met.

    Fires iff ``settings.admin_password`` is set AND there is no user
    named ``admin`` in the DB. We intentionally gate on the username
    (not on "any admin-role user") so an operator who has already
    created named admin accounts doesn't get a stray ``admin`` row.
    """
    from autonoma.db.engine import init_db as _init_db

    if not settings.admin_password:
        return
    # Make sure the users table exists before we query.
    await _init_db()
    existing = await get_user_by_username("admin")
    if existing is not None:
        return
    try:
        await create_user(
            username="admin",
            password_hash=hash_password(settings.admin_password),
            role="admin",
            status="active",
        )
        logger.info("[auth] bootstrap admin user created from AUTONOMA_ADMIN_PASSWORD")
    except Exception as exc:
        # Don't take the whole app down if somebody raced us.
        logger.warning("[auth] bootstrap admin user create failed: %s", exc)


async def _bootstrap_default_harness_policy() -> None:
    """Seed the system-default harness preset on startup.

    Idempotent — ``ensure_default_policy`` checks for an existing default
    before inserting, so this is safe on every boot.
    """
    from autonoma.db.harness_policies import ensure_default_policy

    try:
        await ensure_default_policy()
        logger.info("[harness] default policy ensured")
    except Exception as exc:
        # Non-fatal: a missing default preset is recoverable at first use.
        logger.warning("[harness] default policy bootstrap failed: %s", exc)


def _log_startup_summary() -> None:
    """One-line bootstrap summary. Makes "why is auth misbehaving" take
    ten seconds to diagnose instead of ten minutes.
    """
    logger.info(
        "[startup] admin_bootstrap=%s session_secret=%s cookie_samesite=%s provider=%s",
        "configured" if settings.admin_password else "skipped",
        "configured" if settings.session_secret else "ephemeral",
        _cookie_samesite(),
        settings.provider,
    )
    # 2026-05 feature pack — surface which optional surfaces are on so
    # operators can sanity-check from the very first log line. Each is
    # a one-tag "feature=on/off" entry rather than a paragraph so the
    # log stays scannable.
    logger.info(
        "[startup:2026-05] mcp=%s vmc=%s otel=%s prom=%s betting=%s "
        "anomaly=%s ci_loop=%s retirement=%s highlights=%s inspire=%s "
        "memoir_every=%s",
        "on" if settings.mcp_server_enabled else "off",
        "on" if settings.vmc_bridge_enabled else "off",
        "on" if settings.otel_endpoint else "off",
        "on" if settings.prometheus_metrics_enabled else "off",
        "on" if settings.viewer_betting_enabled else "off",
        "on" if settings.anomaly_detection_enabled else "off",
        "on" if settings.ci_loop_enabled else "off",
        "on" if settings.retirement_enabled else "off",
        "on" if settings.highlights_enabled else "off",
        "on" if settings.inspire_enabled else "off",
        settings.memoir_compact_every_rounds or "off",
    )
    from autonoma.config_meta import enabled_features, unknown_env_names

    logger.info("[startup] enabled switches: %s", ", ".join(enabled_features(settings)) or "none")
    unknown = unknown_env_names(os.environ, Path(".env"))
    if unknown:
        # ``Settings`` ignores extras, so a misspelt flag is otherwise
        # dropped silently and the feature just stays at its default.
        logger.warning(
            "[startup] %d AUTONOMA_* variable(s) match no setting and are ignored: %s "
            "(see docs/configuration.md)",
            len(unknown),
            ", ".join(unknown),
        )


async def _warmup_omnivoice() -> None:
    """Kick off the configured TTS model load at startup.

    Multi-GB models otherwise pay the first-request 30–60 s cold-load
    cost in front of nginx's default 60 s read timeout, which surfaces
    as a 504 to the user. Gated on ``settings.tts_provider`` so a
    TTS-disabled deploy avoids the resident-memory cost.

    Renamed-but-not-renamed: the function is still ``_warmup_omnivoice``
    so the existing ``lifespan`` callsite doesn't churn, but it now
    dispatches by provider so VibeVoice gets the same treatment.
    """
    provider = settings.tts_provider
    if provider == "omnivoice":
        try:
            from autonoma.tts_omnivoice import warmup_shared_client
        except ImportError:
            return
        await warmup_shared_client()
    elif provider == "omnivoice-mlx":
        try:
            from autonoma.tts_omnivoice_mlx import warmup_shared_client
        except ImportError:
            return
        await warmup_shared_client()
    elif provider == "vibevoice":
        try:
            from autonoma.tts_vibevoice import warmup_shared_client
        except ImportError:
            return
        await warmup_shared_client()


async def _warmup_asr() -> None:
    """Kick off Cohere ASR model load in the background at startup.

    Same rationale as ``_warmup_omnivoice``: the first push-to-talk
    otherwise pays HuggingFace download (multi-GB on a cold cache) and
    model load — together easily over a minute. Gated on
    ``settings.voice_asr_provider`` so ASR-disabled deploys skip both
    the bandwidth and resident memory cost.
    """
    if getattr(settings, "voice_asr_provider", "cohere") == "none":
        return
    try:
        from autonoma.voice.asr import warmup_asr_provider
    except ImportError:
        return
    await warmup_asr_provider()
