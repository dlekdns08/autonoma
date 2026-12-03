"""Settings introspection: grouping, the generated reference, and drift checks."""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

from autonoma import config_meta
from autonoma.config import Settings

ROOT = Path(__file__).resolve().parent.parent


def test_every_setting_lands_in_exactly_one_group() -> None:
    groups = config_meta.setting_groups()
    names = [s.name for g in groups for s in g.settings]
    assert sorted(names) == sorted(Settings.model_fields)
    assert len(names) == len(set(names))
    # The section headers in config.py are picked up, not lumped together.
    titles = {g.title for g in groups}
    assert "Other" not in titles
    assert len(titles) > 10


def test_field_comments_are_attached() -> None:
    by_name = {s.name: s for g in config_meta.setting_groups() for s in g.settings}
    assert "admin login" in by_name["admin_password"].comment
    assert by_name["admin_password"].env == "AUTONOMA_ADMIN_PASSWORD"


def test_unknown_env_names(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "# AUTONOMA_COMMENTED_OUT=1\n"
        "AUTONOMA_VIEWER_BETING_ENABLED=true\n"
        "export AUTONOMA_PROVIDER=anthropic\n"
        "HF_TOKEN=x\n"
    )
    environ = {
        "AUTONOMA_MODEL": "m",
        "AUTONOMA_NOT_A_THING": "1",
        "AUTONOMA_AGENT_GH_TOKEN_BEAR": "t",
        "PATH": "/bin",
    }
    assert config_meta.unknown_env_names(environ, env_file) == [
        "AUTONOMA_NOT_A_THING",
        "AUTONOMA_VIEWER_BETING_ENABLED",
    ]
    assert config_meta.unknown_env_names({}, tmp_path / "missing") == []


def test_enabled_features_lists_only_true_switches() -> None:
    s = Settings(_env_file=None, viewer_betting_enabled=True, inspire_enabled=False)  # type: ignore[call-arg]
    on = config_meta.enabled_features(s)
    assert "viewer_betting" in on and "inspire" not in on
    assert on == sorted(on)


def test_env_example_names_no_stale_settings() -> None:
    text = (ROOT / ".env.example").read_text(encoding="utf-8")
    names = set(re.findall(r"^#?\s*(AUTONOMA_[A-Z0-9_]+)=", text, re.MULTILINE))
    assert len(names) > 50
    assert config_meta.unknown_env_names(dict.fromkeys(names, "")) == []


def test_configuration_reference_is_current() -> None:
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "gen_config_docs.py"), "--check"],
        capture_output=True,
        text=True,
        cwd=ROOT,
    )
    assert result.returncode == 0, result.stderr
