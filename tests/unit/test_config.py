"""T0.2 — config loading: YAML + .env layering, clear errors for missing/invalid keys."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
import yaml

from fultos.core.config import (
    ConfigError,
    ModelEntry,
    Settings,
    load_models,
    load_settings,
    models_by_role,
    require_env,
)


def test_default_settings_load() -> None:
    s = load_settings()
    assert s.agent.max_steps == 40
    assert s.security.mode == "normal"
    assert s.security.confirm_timeout_s == 120
    assert s.api.host == "127.0.0.1"
    assert s.cursor.speed == "fast"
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
    assert s.agent.max_steps == 40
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


# --- T1.1: models.json loader (13 §1 schema, validated by core/config.py) ----

GOOD_MODELS = {
    "models": [
        {"name": "fast-main", "model_id": "prov/fast", "task": "fast",
         "base_url": "https://x.invalid/v1", "api_key_env": "K_FAST",
         "fallbacks": ["reasoning-main"], "supports_vision": False, "timeout_s": 30.0},
        {"name": "reasoning-main", "model_id": "prov/big", "task": "reasoning",
         "base_url": "https://x.invalid/v1", "api_key_env": "K_REASON",
         "extra_body": {"thinking": {"type": "enabled"}}},
    ]
}


def test_load_models_shipped_file() -> None:
    models = load_models()  # repo-root models.json
    assert [m.name for m in models] == ["fast-main", "reasoning-main", "vision-main"]
    assert all(m.is_placeholder for m in models)  # owner fills real ids
    assert all(m.api_key_env.startswith("NVIDIA_API_KEY_") for m in models)
    assert models[0].timeout_s == 60.0 and models[0].supports_tools is True  # defaults


def test_load_models_from_custom_path(tmp_path: Path) -> None:
    path = tmp_path / "models.json"
    path.write_text(json.dumps(GOOD_MODELS), encoding="utf-8")
    models = load_models(path)
    assert len(models) == 2
    fast = models[0]
    assert isinstance(fast, ModelEntry)
    assert fast.timeout_s == 30.0 and fast.fallbacks == ["reasoning-main"]
    assert models[1].extra_body == {"thinking": {"type": "enabled"}}
    assert models[1].timeout_s == 60.0  # schema default
    assert fast.is_placeholder is False


def test_models_by_role_keeps_file_order() -> None:
    path_models = [ModelEntry.model_validate(m) for m in GOOD_MODELS["models"]]
    grouped = models_by_role(path_models)
    assert list(grouped) == ["fast", "reasoning"]
    assert [m.name for m in grouped["fast"]] == ["fast-main"]


def test_load_models_errors_are_clear(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="models file not found"):
        load_models(tmp_path / "missing.json")
    bad_json = tmp_path / "bad.json"
    bad_json.write_text("{nope", encoding="utf-8")
    with pytest.raises(ConfigError, match="not valid JSON"):
        load_models(bad_json)
    empty = tmp_path / "empty.json"
    empty.write_text('{"models": []}', encoding="utf-8")
    with pytest.raises(ConfigError, match="models"):
        load_models(empty)
    wrong_role = tmp_path / "role.json"
    wrong_role.write_text(json.dumps(
        {"models": [{**GOOD_MODELS["models"][0], "task": "banana"}]}), encoding="utf-8")
    with pytest.raises(ConfigError, match="task"):
        load_models(wrong_role)
