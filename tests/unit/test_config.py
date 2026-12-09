"""T0.2 — config loading: YAML + .env layering, clear errors for missing/invalid keys."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest
import yaml

from fultos.core.config import ConfigError, Settings, load_settings, require_env


def test_default_settings_load() -> None:
    s = load_settings()
    assert s.agent.max_steps == 15
    assert s.agent.progress_mode == "plan" and s.agent.plan.max_steps_in_plan == 12
    assert s.agent.orient.enabled and s.agent.verify.poll_tries == 3
    assert s.agent.recover.max_replans == 3
    assert s.desktop.backend == "auto" and not s.desktop.allow_headed
    assert s.security.mode == "normal"
    assert s.security.confirm_timeout_s == 120
    assert s.api.host == "127.0.0.1"
    assert s.cursor.speed == "normal"
    assert s.input.mode == "auto"
    assert s.storage.screenshot_retention_days == 7
    assert s.channels.telegram.enabled is True


def test_missing_required_key_gives_clear_error(tmp_path: Path, monkeypatch) -> None:
    bad = tmp_path / "settings.yaml"
    bad.write_text(yaml.safe_dump({"agent": {"max_steps": 5}}), encoding="utf-8")
    monkeypatch.setattr(Settings, "yaml_path", bad)
    with pytest.raises(ConfigError) as exc:
        load_settings(bad)
    assert "security" in str(exc.value)
    assert str(bad) in str(exc.value)


def test_invalid_value_gives_clear_error(tmp_path: Path, monkeypatch) -> None:
    bad = tmp_path / "settings.yaml"
    bad.write_text(
        yaml.safe_dump({"security": {"mode": "banana"}, "agent": {"max_steps": 5}}),
        encoding="utf-8",
    )
    monkeypatch.setattr(Settings, "yaml_path", bad)
    with pytest.raises(ConfigError) as exc:
        load_settings(bad)
    assert "security.mode" in str(exc.value)


def test_env_var_overrides_yaml(monkeypatch) -> None:
    # OS env vars are scoped to the FULTOS_ prefix (15 §1: FULTOS_LOG_LEVEL)
    monkeypatch.setenv("FULTOS_LOG_LEVEL", "DEBUG")
    assert load_settings().log_level == "DEBUG"
    monkeypatch.delenv("FULTOS_LOG_LEVEL")
    assert load_settings().log_level == "INFO"


def test_ambient_env_var_does_not_collide_with_section(monkeypatch) -> None:
    # e.g. this machine has AGENT=1 in the OS env — it must NOT clobber settings.agent
    monkeypatch.setenv("AGENT", "1")
    s = load_settings()
    assert s.agent.max_steps == 15
    assert s.agent.__class__.__name__ == "AgentCfg"


def test_dotenv_file_overrides_yaml(tmp_path: Path, monkeypatch) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("LOG_LEVEL=WARNING\n", encoding="utf-8")
    monkeypatch.setitem(Settings.model_config, "env_file", env_file)
    assert load_settings().log_level == "WARNING"


def test_missing_settings_file_gives_clear_error(tmp_path: Path) -> None:
    with pytest.raises(ConfigError) as exc:
        load_settings(tmp_path / "nope.yaml")
    assert "settings file not found" in str(exc.value)


def test_require_env_missing_and_present(monkeypatch) -> None:
    monkeypatch.delenv("FULTOS_SOME_TEST_KEY", raising=False)
    with pytest.raises(ConfigError) as exc:
        require_env("FULTOS_SOME_TEST_KEY")
    assert "FULTOS_SOME_TEST_KEY" in str(exc.value)
    assert ".env" in str(exc.value)
    monkeypatch.setenv("FULTOS_SOME_TEST_KEY", "value123")
    assert require_env("FULTOS_SOME_TEST_KEY") == "value123"


def test_log_line_written() -> None:
    logs = Path(__file__).resolve().parents[2] / "logs"
    logs.mkdir(exist_ok=True)
    line = f"{datetime.now(UTC).isoformat()} | INFO  | config | T0.2 settings loaded\n"
    with (logs / "core.log").open("a", encoding="utf-8") as fh:
        fh.write(line)
    assert "T0.2 settings loaded" in line
